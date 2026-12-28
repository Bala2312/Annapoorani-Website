"""WhatsApp ordering bot (Meta WhatsApp Cloud API).

Conversation, one customer at a time (state kept in whatsapp_sessions):

    "Hi"  -> live menu as a tap-to-pick list (or "we're closed, we'll tell you")
    dish  -> how many? (1 / 2 / 3 buttons, or type a number)
    qty   -> cart + [Add more] [Place order] [Clear cart]
    Place order -> delivery address -> door / flat number
          -> bill preview + [Confirm order] [Add note] [Cancel]
    Confirm -> order saved (source "whatsapp", payment "upi_link", unpaid)
          -> bill + link to /pay.html (opens the customer's UPI app)
    The kitchen taps "Payment received" on the Orders page; the order is
    confirmed and the customer gets a WhatsApp message.

Everything the bot says is built as Cloud API message payloads by
`WhatsAppBot.handle()`, so the conversation is tested without Meta. Sending is
done by `send_messages()`.

Cost note: every reply here is a "service" message inside the 24-hour window
the customer opened by writing to us. Meta gives 1,000 of those free per
number per month (India, from 1 Oct 2026). Only `notify_waitlist()` may send a
paid marketing template, and only when the admin presses the button.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.core import config as config_module
from app.core.business_time import business_service_date
from app.core.config import public_ordering_is_enabled
from app.core.pricing import round_rupees
from app.models.business_config import BusinessSetting
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order
from app.models.whatsapp import WhatsAppSession

logger = logging.getLogger("app.whatsapp")

SOURCE = "whatsapp"
PROVIDER = "upi_link"
DEFAULT_UPI_ID = "anulavanya2026@oksbi"
DEFAULT_PAYEE = "Sri Annapoorani Veg Delight"
SERVICE_WINDOW = timedelta(hours=24)
# A cart left alone this long is started again on the next "Hi".
CART_LIFETIME = timedelta(hours=6)
ROWS_PER_PAGE = 9  # WhatsApp lists hold 10 rows; one is kept for "More dishes"
MAX_QTY = 50
GREETINGS = {
    "hi", "hii", "hiii", "hello", "hey", "helo", "menu", "start", "order", "resume",
    "vanakkam", "namaste", "hai", "restart",
}


# ---------------------------------------------------------------- settings ---

def operational_settings(db: Session) -> dict:
    row = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
    try:
        saved = json.loads(row.value) if row else {}
    except json.JSONDecodeError:
        return {}
    return saved if isinstance(saved, dict) else {}


def upi_details(saved: dict) -> tuple[str, str]:
    upi_id = (saved.get("upi_id") or DEFAULT_UPI_ID).strip()
    payee = (saved.get("upi_payee_name") or DEFAULT_PAYEE).strip()
    return upi_id, payee


def fees(saved: dict) -> tuple[float, float, float]:
    """(gst %, delivery fee, other fees) as the website checkout uses them."""
    try:
        gst_rate = float(saved.get("gst_rate", 18))
        delivery_fee = float(saved.get("delivery_fee", 0))
        extra = saved.get("extra_fees", {}) if isinstance(saved.get("extra_fees", {}), dict) else {}
        other = sum(float(extra.get(key, 0)) for key in ("packing_fee", "service_fee"))
    except (TypeError, ValueError):
        return 18.0, 0.0, 0.0
    values = (gst_rate, delivery_fee, other)
    if not all(math.isfinite(v) and v >= 0 for v in values) or gst_rate > 100:
        return 18.0, 0.0, 0.0
    return values


def phone_from_wa_id(wa_id: str) -> str:
    digits = "".join(ch for ch in wa_id if ch.isdigit())
    return f"+{digits}" if digits else ""


def upi_link(upi_id: str, payee: str, amount: float, order_id: int) -> str:
    return (
        f"upi://pay?pa={quote(upi_id, safe='@.')}&pn={quote(payee)}"
        f"&am={amount:.2f}&cu=INR&tn={quote(f'Order {order_id}')}"
    )


def pay_page_url(order_id: int) -> str:
    from app.services.payment_service import pay_token

    return f"{config_module.PUBLIC_APP_URL}/pay.html?o={order_id}&t={pay_token(order_id)}"


def signature_ok(body: bytes, header: str) -> bool:
    secret = config_module.WHATSAPP_APP_SECRET
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


# ------------------------------------------------------------ message shapes ---

def text(to: str, body: str) -> dict:
    return {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": body[:4096], "preview_url": True}}


def buttons(to: str, body: str, options: list[tuple[str, str]], header: str | None = None) -> dict:
    interactive = {
        "type": "button",
        "body": {"text": body[:1024]},
        "action": {"buttons": [{"type": "reply", "reply": {"id": key, "title": title[:20]}} for key, title in options[:3]]},
    }
    if header:
        interactive["header"] = {"type": "text", "text": header[:60]}
    return {"messaging_product": "whatsapp", "to": to, "type": "interactive", "interactive": interactive}


def listing(to: str, header: str, body: str, button: str, rows: list[dict], footer: str = "") -> dict:
    interactive = {
        "type": "list",
        "header": {"type": "text", "text": header[:60]},
        "body": {"text": body[:4096]},
        "action": {"button": button[:20], "sections": [{"title": "Menu"[:24], "rows": rows[:10]}]},
    }
    if footer:
        interactive["footer"] = {"text": footer[:60]}
    return {"messaging_product": "whatsapp", "to": to, "type": "interactive", "interactive": interactive}


def rupees(value: float | Decimal) -> str:
    amount = float(value)
    return f"₹{amount:.0f}" if amount == int(amount) else f"₹{amount:.2f}"


# ---------------------------------------------------------------- incoming ---

def parse_webhook(payload: dict) -> list[dict]:
    """Customer messages in a Cloud API webhook: [{id, wa_id, name, kind, value}]."""
    found = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            names = {c.get("wa_id"): ((c.get("profile") or {}).get("name") or "") for c in value.get("contacts") or []}
            for message in value.get("messages") or []:
                wa_id = str(message.get("from") or "")
                kind, answer = "other", ""
                if message.get("type") == "text":
                    kind, answer = "text", ((message.get("text") or {}).get("body") or "").strip()
                elif message.get("type") == "interactive":
                    interactive = message.get("interactive") or {}
                    reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
                    kind, answer = "choice", str(reply.get("id") or "")
                elif message.get("type") == "button":  # quick reply on a template
                    kind, answer = "text", str((message.get("button") or {}).get("payload") or (message.get("button") or {}).get("text") or "")
                if wa_id:
                    found.append({"id": str(message.get("id") or ""), "wa_id": wa_id, "name": names.get(wa_id, ""), "kind": kind, "value": answer})
    return found


# --------------------------------------------------------------------- bot ---

class WhatsAppBot:
    def __init__(self, db: Session):
        self.db = db
        self.saved = operational_settings(db)

    # -- session helpers
    def session_for(self, wa_id: str, name: str) -> WhatsAppSession:
        session = self.db.query(WhatsAppSession).filter(WhatsAppSession.wa_id == wa_id).with_for_update().first()
        if session is None:
            session = WhatsAppSession(wa_id=wa_id, profile_name=(name or "")[:150], cart="{}")
            self.db.add(session)
            self.db.flush()
        elif name:
            session.profile_name = name[:150]
        return session

    @staticmethod
    def cart_of(session: WhatsAppSession) -> dict:
        try:
            data = json.loads(session.cart or "{}")
        except json.JSONDecodeError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("items", {})
        data.setdefault("seen", [])
        return data

    @staticmethod
    def store(session: WhatsAppSession, cart: dict) -> None:
        cart["seen"] = cart.get("seen", [])[-20:]
        session.cart = json.dumps(cart, sort_keys=True)
        session.updated_at = datetime.now(timezone.utc)

    # -- menu helpers
    def open_menu(self) -> DailyMenu | None:
        if not public_ordering_is_enabled(self.saved):
            return None
        menu = (
            self.db.query(DailyMenu)
            .filter(DailyMenu.service_date == business_service_date(), DailyMenu.meal_service == "lunch")
            .first()
        )
        if menu is None or menu.status != "published":
            return None
        return menu

    def menu_items(self, menu: DailyMenu) -> list[DailyMenuItem]:
        rows = (
            self.db.query(DailyMenuItem)
            .filter(DailyMenuItem.daily_menu_id == menu.id)
            .order_by(DailyMenuItem.display_order.asc(), DailyMenuItem.id.asc())
            .all()
        )
        return [row for row in rows if row.unit_price is not None and Decimal(str(row.unit_price)) > 0 and row.dish and row.dish.is_active]

    def cart_lines(self, menu: DailyMenu, cart: dict) -> tuple[list[str], Decimal]:
        by_dish = {item.dish_id: item for item in self.menu_items(menu)}
        lines, subtotal = [], Decimal("0")
        for dish_id, qty in cart["items"].items():
            item = by_dish.get(int(dish_id))
            if item is None:
                continue
            line = Decimal(str(item.unit_price)) * int(qty)
            subtotal += line
            lines.append(f"• {item.dish.name} × {qty} = {rupees(line)}")
        return lines, subtotal

    def bill_text(self, menu: DailyMenu, cart: dict) -> tuple[str, Decimal]:
        lines, subtotal = self.cart_lines(menu, cart)
        gst_rate, delivery_fee, other = fees(self.saved)
        subtotal = round_rupees(subtotal)
        gst = round_rupees(subtotal * Decimal(str(gst_rate)) / Decimal("100"))
        total = subtotal + gst + Decimal(str(delivery_fee)) + Decimal(str(other))
        parts = lines + ["", f"Subtotal: {rupees(subtotal)}"]
        if gst:
            parts.append(f"GST ({gst_rate:g}%): {rupees(gst)}")
        if delivery_fee:
            parts.append(f"Delivery: {rupees(delivery_fee)}")
        if other:
            parts.append(f"Packing/service: {rupees(other)}")
        parts.append(f"*Total: {rupees(total)}*")
        return "\n".join(parts), total

    # -- replies
    def menu_message(self, to: str, menu: DailyMenu, cart: dict, page: int = 0) -> dict:
        items = self.menu_items(menu)
        start = page * ROWS_PER_PAGE
        shown = items[start:start + ROWS_PER_PAGE]
        rows = [
            {
                "id": f"dish:{item.dish_id}",
                "title": item.dish.name[:24],
                "description": (f"{rupees(item.unit_price)} · {item.dish.description or ''}").strip(" ·")[:72],
            }
            for item in shown
        ]
        if start + ROWS_PER_PAGE < len(items):
            rows.append({"id": f"page:{page + 1}", "title": "More dishes ➡️", "description": "See the rest of today's menu"})
        elif page > 0:
            rows.append({"id": "page:0", "title": "⬅️ Back to start", "description": "First page of the menu"})
        in_cart = sum(int(q) for q in cart["items"].values())
        body = "Tap *View menu* and pick a dish. You can add as many dishes as you like."
        if in_cart:
            body += f"\n\n🛒 {in_cart} item(s) in your cart."
        return listing(to, f"Today's {menu.meal_service} menu", body, "View menu", rows, footer="Sri Annapoorani Veg Delight")

    def cart_message(self, to: str, menu: DailyMenu, cart: dict, intro: str = "") -> dict:
        lines, subtotal = self.cart_lines(menu, cart)
        body = (intro + "\n\n" if intro else "") + "🛒 *Your cart*\n" + "\n".join(lines) + f"\n\nItems total: {rupees(subtotal)}"
        return buttons(to, body, [("add_more", "Add more"), ("place_order", "Place order"), ("clear_cart", "Clear cart")])

    def closed_message(self, to: str) -> dict:
        return text(
            to,
            "🙏 Hold on! We're not taking orders right now.\n\n"
            "We'll notify you here when we're live again. You can also send *Hi* any time to check.",
        )

    def confirm_message(self, to: str, menu: DailyMenu, cart: dict, session: WhatsAppSession) -> dict:
        bill, _ = self.bill_text(menu, cart)
        body = (
            "📋 *Please check your order*\n\n" + bill
            + f"\n\n📍 Deliver to: {session.door_number}, {session.address}"
            + (f"\n📝 Note: {session.note}" if session.note else "")
            + "\n\nPayment: UPI (we'll send a pay link)."
        )
        return buttons(to, body, [("confirm_order", "Confirm order"), ("add_note", "Add note"), ("cancel_order", "Cancel")])

    # -- the conversation
    def handle(self, incoming: dict) -> list[dict]:
        to = incoming["wa_id"]
        session = self.session_for(to, incoming.get("name", ""))
        cart = self.cart_of(session)
        if incoming.get("id") and incoming["id"] in cart["seen"]:
            return []  # Meta sent the same message again
        if incoming.get("id"):
            cart["seen"].append(incoming["id"])
        now = datetime.now(timezone.utc)
        session.last_inbound_at = now
        if session.updated_at and _aware(session.updated_at) < now - CART_LIFETIME and session.state not in {"idle", "paid_wait"}:
            cart["items"], session.state = {}, "idle"
        replies = self._step(session, cart, incoming)
        self.store(session, cart)
        return replies

    def _step(self, session: WhatsAppSession, cart: dict, incoming: dict) -> list[dict]:
        to = incoming["wa_id"]
        kind, value = incoming["kind"], (incoming.get("value") or "").strip()
        word = value.lower().strip(" !.?")

        menu = self.open_menu()
        if menu is None:
            # Address/door answers can still be kept, but nothing can be ordered.
            session.waitlisted_at = session.waitlisted_at or datetime.now(timezone.utc)
            session.state = "idle"
            return [self.closed_message(to)]
        session.waitlisted_at = None
        if session.daily_menu_id != menu.id:
            # A new service: old cart dishes may no longer be on the menu.
            cart["items"] = {}
            session.daily_menu_id = menu.id
            if session.state not in {"idle", "paid_wait"}:
                session.state = "idle"

        if kind == "text" and (word in GREETINGS or word.startswith(("hi ", "hello "))):
            if cart["items"]:
                session.state = "cart"
                return [self.cart_message(to, menu, cart, intro="👋 Welcome back! Here's what you picked.")]
            session.state = "menu"
            cart["page"] = 0
            name = session.profile_name.split(" ")[0] if session.profile_name else "there"
            return [
                text(to, f"🙏 Vanakkam {name}! Welcome to *Sri Annapoorani Veg Delight*."),
                self.menu_message(to, menu, cart),
            ]
        if word in {"cancel", "stop"}:
            cart["items"], session.state = {}, "idle"
            return [text(to, "Your cart is cleared. Send *Hi* whenever you want to order.")]

        if kind == "choice":
            return self._choice(session, cart, menu, value)
        return self._typed(session, cart, menu, value)

    def _choice(self, session, cart, menu, value) -> list[dict]:
        to = session.wa_id
        if value.startswith("page:"):
            page = max(0, int(value.split(":", 1)[1] or 0))
            cart["page"] = page
            session.state = "menu"
            return [self.menu_message(to, menu, cart, page)]
        if value.startswith("dish:"):
            dish_id = int(value.split(":", 1)[1])
            item = next((i for i in self.menu_items(menu) if i.dish_id == dish_id), None)
            if item is None:
                session.state = "menu"
                return [text(to, "Sorry, that dish is no longer on today's menu."), self.menu_message(to, menu, cart)]
            cart["pending_dish"] = dish_id
            session.state = "qty"
            return [buttons(
                to,
                f"*{item.dish.name}* · {rupees(item.unit_price)} each\n\nHow many would you like? Tap one, or type a number.",
                [("qty:1", "1"), ("qty:2", "2"), ("qty:3", "3")],
            )]
        if value.startswith("qty:"):
            return self._add_quantity(session, cart, menu, value.split(":", 1)[1])
        if value == "add_more":
            session.state = "menu"
            return [self.menu_message(to, menu, cart, int(cart.get("page", 0)))]
        if value == "clear_cart":
            cart["items"] = {}
            session.state = "menu"
            return [text(to, "🗑️ Cart cleared."), self.menu_message(to, menu, cart)]
        if value == "place_order":
            if not cart["items"]:
                session.state = "menu"
                return [text(to, "Your cart is empty. Pick a dish first."), self.menu_message(to, menu, cart)]
            if session.address and session.door_number:
                session.state = "address_choice"
                return [buttons(
                    to,
                    f"📍 Deliver to your last address?\n\n{session.door_number}, {session.address}",
                    [("use_saved", "Yes, same address"), ("new_address", "New address")],
                )]
            session.state = "address"
            return [text(to, "📍 Please type your *delivery address* (street, area, landmark).")]
        if value == "use_saved" and session.state == "address_choice":
            session.state = "confirm"
            return [self.confirm_message(to, menu, cart, session)]
        if value == "new_address":
            session.state = "address"
            return [text(to, "📍 Please type your *delivery address* (street, area, landmark).")]
        if value == "add_note" and session.state == "confirm":
            session.state = "note"
            return [text(to, "📝 Type your note for the kitchen (for example: less spicy, no onion).")]
        if value == "cancel_order":
            cart["items"], session.state = {}, "idle"
            return [text(to, "Order cancelled and cart cleared. Send *Hi* to start again.")]
        if value == "confirm_order" and session.state == "confirm":
            return self._place_order(session, cart, menu)
        return [text(to, "Send *Hi* to see the menu.")]

    def _typed(self, session, cart, menu, value) -> list[dict]:
        to = session.wa_id
        if session.state == "qty":
            return self._add_quantity(session, cart, menu, value)
        if session.state == "address":
            if len(value) < 8:
                return [text(to, "That looks too short. Please type the full address with street and area.")]
            session.address = value[:900]
            session.state = "door"
            return [text(to, "🚪 And your *door / flat number*?")]
        if session.state == "door":
            if not value:
                return [text(to, "Please type your door or flat number.")]
            session.door_number = value[:100]
            session.state = "confirm"
            return [self.confirm_message(to, menu, cart, session)]
        if session.state == "note":
            session.note = value[:255]
            session.state = "confirm"
            return [self.confirm_message(to, menu, cart, session)]
        if session.state == "paid_wait" and session.last_order_id:
            order = self.db.get(Order, session.last_order_id)
            reference = re.sub(r"[^A-Za-z0-9]", "", re.sub(r"(?i)^\s*(utr|ref|txn)[\s:#-]*", "", value))
            if order and order.payment_status != "paid" and 8 <= len(reference) <= 40 and any(c.isdigit() for c in reference):
                order.payment_reference = f"UTR {reference}"[:150]
                return [text(to, f"🙏 Thanks! We noted UTR {reference} for order #{order.id}. We'll confirm as soon as we see the payment.")]
            return [text(to, f"We've got your order #{session.last_order_id}. Send *Hi* to order again.")]
        if session.state == "confirm":
            return [self.confirm_message(to, menu, cart, session)]
        if session.state == "cart" and cart["items"]:
            return [self.cart_message(to, menu, cart)]
        session.state = "menu"
        return [self.menu_message(to, menu, cart, int(cart.get("page", 0)))]

    def _add_quantity(self, session, cart, menu, raw: str) -> list[dict]:
        to = session.wa_id
        dish_id = cart.get("pending_dish")
        digits = raw.strip()
        if not dish_id:
            session.state = "menu"
            return [self.menu_message(to, menu, cart)]
        if not digits.isdigit() or not 1 <= int(digits) <= MAX_QTY:
            return [text(to, f"Please type a number from 1 to {MAX_QTY}.")]
        key = str(int(dish_id))
        cart["items"][key] = min(MAX_QTY, int(cart["items"].get(key, 0)) + int(digits))
        cart.pop("pending_dish", None)
        session.state = "cart"
        return [self.cart_message(to, menu, cart, intro="✅ Added.")]

    def _place_order(self, session, cart, menu) -> list[dict]:
        from app.services.order_service import OrderService

        to = session.wa_id
        items = [{"dish_id": int(d), "quantity": int(q), "notes": ""} for d, q in cart["items"].items()]
        gst_rate, delivery_fee, other = fees(self.saved)
        name = (session.profile_name or "WhatsApp customer").strip()[:150]
        if len(name) < 2:
            name = "WhatsApp customer"
        try:
            order = OrderService.create_order_with_items(
                self.db,
                daily_menu_id=menu.id,
                user_id=None,
                customer_name=name,
                customer_phone=phone_from_wa_id(session.wa_id),
                notes=session.note,
                items=items,
                require_price=True,
                commit=False,
            )
        except ValueError as exc:
            self.db.rollback()
            # The rollback dropped the session row changes too; reload and reset.
            fresh = self.session_for(session.wa_id, session.profile_name)
            fresh.state = "menu"
            fresh_cart = self.cart_of(fresh)
            fresh_cart["items"] = {}
            self.store(fresh, fresh_cart)
            cart.clear()
            cart.update(fresh_cart)
            return [text(to, f"Sorry, we couldn't place that order: {exc}\nSend *Hi* to see the menu again.")]
        order.source = SOURCE
        order.payment_provider = PROVIDER
        order.delivery_address = f"{session.door_number}, {session.address}"
        order.gst_rate_percent = gst_rate
        order.delivery_fee = delivery_fee
        order.other_fees = other
        self.db.flush()
        self.db.refresh(order)
        total = OrderService._order_totals(order)["total_amount"] or 0
        upi_id, _ = upi_details(self.saved)
        session.last_order_id = order.id
        session.note = ""
        session.state = "paid_wait"
        cart["items"] = {}
        bill = "\n".join(
            f"• {item.dish.name} × {item.quantity} = {rupees(Decimal(str(item.unit_price)) * item.quantity)}"
            for item in order.items
        )
        return [text(
            to,
            f"✅ *Order #{order.id} placed!*\n\n{bill}\n*Total to pay: {rupees(total)}*\n\n"
            f"💳 Pay with any UPI app (GPay, PhonePe, Paytm):\n{pay_page_url(order.id)}\n\n"
            f"Or pay to UPI ID *{upi_id}* with note \"Order {order.id}\".\n\n"
            "After paying, you can reply with the UPI transaction ID (UTR). "
            "We confirm your order as soon as the payment reaches us.",
        )]


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- sending ---

class WhatsAppSendError(RuntimeError):
    pass


async def _post(payload: dict) -> dict:
    url = (
        f"https://graph.facebook.com/{config_module.WHATSAPP_GRAPH_VERSION}/"
        f"{config_module.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    body = json.dumps(payload)
    headers = {"Authorization": f"Bearer {config_module.WHATSAPP_ACCESS_TOKEN}", "Content-Type": "application/json"}
    if config_module.CLOUDFLARE_WORKERS:
        from js import Object, fetch
        from pyodide.ffi import to_js

        response = await fetch(url, to_js({"method": "POST", "headers": headers, "body": body}, dict_converter=Object.fromEntries))
        reply, status = await response.text(), int(response.status)
    else:
        import asyncio
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        def call():
            request = Request(url, data=body.encode(), method="POST", headers=headers)
            try:
                with urlopen(request, timeout=15) as answer:
                    return answer.status, answer.read().decode()
            except HTTPError as exc:
                return exc.code, exc.read().decode(errors="replace")

        status, reply = await asyncio.to_thread(call)
    if status >= 300:
        raise WhatsAppSendError(f"WhatsApp refused the message (HTTP {status}): {reply[:300]}")
    try:
        return json.loads(reply or "{}")
    except json.JSONDecodeError:
        return {}


async def send_messages(messages: list[dict]) -> int:
    """Send in order; stops at the first failure. Returns how many went out."""
    if not config_module.whatsapp_configured():
        raise WhatsAppSendError("WhatsApp is not configured.")
    sent = 0
    for message in messages:
        await _post(message)
        sent += 1
    return sent


def order_update_text(order: Order, event: str) -> str:
    friendly = {
        "confirmed": "✅ Your order is confirmed. We're cooking it now!",
        "payment received; order confirmed": "✅ Payment received! Your order is confirmed and we're cooking it now.",
        "payment paid": "✅ Payment received. Thank you!",
        "preparing": "👩‍🍳 We're preparing your order.",
        "out for delivery": "🛵 Your order is out for delivery. Hunger solved in about 10 minutes!",
        "delivered": "🎉 Delivered! Enjoy your meal. Send *Hi* to order again.",
        "cancelled": "❌ Your order was cancelled. If you already paid, we'll refund you.",
    }
    key = event.replace("; payment pending", "")
    message = friendly.get(event) or friendly.get(key) or f"Your order is now {event}."
    return f"Sri Annapoorani · Order #{order.id}\n{message}"


# ---------------------------------------------------------------- waitlist ---

def waitlist(db: Session) -> list[WhatsAppSession]:
    return db.query(WhatsAppSession).filter(WhatsAppSession.waitlisted_at.isnot(None)).order_by(WhatsAppSession.waitlisted_at).all()


def waitlist_summary(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    people = waitlist(db)
    free = sum(1 for p in people if p.last_inbound_at and _aware(p.last_inbound_at) > now - SERVICE_WINDOW)
    return {
        "waiting": len(people),
        "free_now": free,
        "paid_needed": len(people) - free,
        "template_configured": bool(config_module.WHATSAPP_LIVE_TEMPLATE),
        "approx_cost_inr": round((len(people) - free) * 1.1, 2),
        "whatsapp_configured": config_module.whatsapp_configured(),
    }


async def notify_waitlist(db: Session, include_paid: bool) -> dict:
    """Tell waiting customers the kitchen is open. Free inside 24 h; else a paid template."""
    now = datetime.now(timezone.utc)
    result = {"sent_free": 0, "sent_paid": 0, "skipped": 0, "failed": 0}
    for person in waitlist(db):
        recent = person.last_inbound_at and _aware(person.last_inbound_at) > now - SERVICE_WINDOW
        if recent:
            message = text(person.wa_id, "🎉 We're live! Send *Hi* to see today's menu and order.")
            bucket = "sent_free"
        elif include_paid and config_module.WHATSAPP_LIVE_TEMPLATE:
            message = {
                "messaging_product": "whatsapp",
                "to": person.wa_id,
                "type": "template",
                "template": {"name": config_module.WHATSAPP_LIVE_TEMPLATE, "language": {"code": config_module.WHATSAPP_TEMPLATE_LANGUAGE}},
            }
            bucket = "sent_paid"
        else:
            result["skipped"] += 1
            continue
        try:
            await send_messages([message])
        except Exception as exc:  # keep going; they stay on the list
            logger.warning("Waitlist message failed: %s", type(exc).__name__)
            result["failed"] += 1
            continue
        person.waitlisted_at = None
        result[bucket] += 1
        db.commit()
    return result
