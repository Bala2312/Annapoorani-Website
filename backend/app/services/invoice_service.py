import json
from decimal import Decimal
from html import escape
from zoneinfo import ZoneInfo

from sqlalchemy.orm import object_session

from app.core.config import (
    APP_NAME,
    BUSINESS_ADDRESS,
    BUSINESS_CURRENCY,
    BUSINESS_EMAIL,
    BUSINESS_FSSAI,
    BUSINESS_GSTIN,
    BUSINESS_PHONE,
    BUSINESS_TIMEZONE,
    EMAIL_FROM_NAME,
)
from app.core.pricing import round_rupees
from app.models.business_config import BusinessSetting
from app.models.order import Order

# The name customers know. APP_NAME is the internal system title.
BUSINESS_NAME = EMAIL_FROM_NAME or APP_NAME


def _business_contact(order: Order) -> tuple[str, str, str]:
    """Address, phone and email: Settings first, then the deployment values."""
    saved = {}
    db = object_session(order)
    if db is not None:
        row = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
        try:
            saved = json.loads(row.value) if row else {}
        except json.JSONDecodeError:
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
    return (
        str(saved.get("kitchen_address") or BUSINESS_ADDRESS or ""),
        str(saved.get("business_phone") or BUSINESS_PHONE or ""),
        str(saved.get("business_email") or BUSINESS_EMAIL or ""),
    )


def _money(value: Decimal | float | int | None) -> str:
    amount = round_rupees(value or 0)
    currency = BUSINESS_CURRENCY or "INR"
    return f"{currency} {amount:,.2f}"


def render_order_invoice(
    order: Order,
    recipient_name: str | None = None,
    *,
    include_print_action: bool = True,
) -> str:
    subtotal = sum(
        (Decimal(str(item.unit_price or 0)) * item.quantity for item in order.items),
        Decimal("0"),
    )
    subtotal = round_rupees(subtotal)
    gst_rate = Decimal(str(order.gst_rate_percent if order.gst_rate_percent is not None else 18))
    gst = round_rupees(subtotal * gst_rate / Decimal("100"))
    delivery_fee = Decimal(str(order.delivery_fee or 0)).quantize(Decimal("0.01"))
    other_fees = Decimal(str(order.other_fees or 0)).quantize(Decimal("0.01"))
    total = subtotal + gst + delivery_fee + other_fees
    kitchen_address, kitchen_phone, kitchen_email = _business_contact(order)
    contact_line = " · ".join(
        part for part in (
            f"Phone: {kitchen_phone}" if kitchen_phone else "",
            f"Email: {kitchen_email}" if kitchen_email else "",
        ) if part
    )
    placed = order.placed_at
    if placed is not None:
        if placed.tzinfo is None:
            placed = placed.replace(tzinfo=ZoneInfo("UTC"))
        placed = placed.astimezone(ZoneInfo(BUSINESS_TIMEZONE))
        date_text = placed.strftime("%d %b %Y")
        time_text = placed.strftime("%I:%M %p %Z")
    else:
        date_text = "Not recorded"
        time_text = "Not recorded"

    customer_name = recipient_name or order.customer_name or "Customer"
    customer_email = order.customer_email or (order.user.email if order.user else None)
    customer_phone = order.customer_phone or (order.user.mobile_number if order.user else None)
    address = order.delivery_address or "No delivery address provided"
    rows = "".join(
        f"<tr><td>{escape(item.dish.name)}</td><td>{item.quantity}</td>"
        f"<td>{_money(item.unit_price)}</td>"
        f"<td>{_money(Decimal(str(item.unit_price or 0)) * item.quantity)}</td></tr>"
        for item in order.items
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Order receipt #{order.id} - {escape(BUSINESS_NAME)}</title>
<style>
  *{{box-sizing:border-box}} body{{margin:0;background:#f3f5f2;color:#25332d;font:14px/1.5 Arial,sans-serif}}
  .sheet{{max-width:820px;margin:32px auto;background:#fff;padding:44px 48px;box-shadow:0 12px 40px #173f3414}}
  .top{{display:flex;justify-content:space-between;gap:24px;border-bottom:2px solid #2e7a5d;padding-bottom:24px}}
  h1{{margin:0;color:#173f34;font-size:26px}} h2{{font-size:14px;text-transform:uppercase;letter-spacing:.08em;color:#527166}}
  .muted{{color:#64716a}} .meta,.parties{{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin:26px 0}}
  .meta p,.parties p{{margin:4px 0}} table{{width:100%;border-collapse:collapse;margin:22px 0}}
  th{{background:#edf4ef;text-align:left;color:#294c3d}} th,td{{padding:11px 10px;border-bottom:1px solid #e4e9e5}}
  td:nth-child(2),td:nth-child(n+3),th:nth-child(2),th:nth-child(n+3){{text-align:right}}
  .totals{{width:min(360px,100%);margin-left:auto}} .total{{display:flex;justify-content:space-between;padding:6px 0}}
  .grand{{border-top:2px solid #173f34;margin-top:8px;padding-top:12px;font-size:18px;font-weight:700}}
  .status{{display:inline-block;border-radius:20px;padding:4px 12px;background:#edf4ef;color:#173f34;font-weight:700}}
  .footer{{border-top:1px solid #e4e9e5;margin-top:30px;padding-top:18px;text-align:center;color:#64716a}}
  .actions{{max-width:820px;margin:0 auto 30px;text-align:right}} button{{border:0;border-radius:6px;padding:11px 18px;background:#2e7a5d;color:#fff;font-weight:700;cursor:pointer}}
  @media(max-width:600px){{.sheet{{margin:0;padding:24px 18px}}.top{{flex-direction:column}}.meta,.parties{{grid-template-columns:1fr;gap:12px}}}}
  @media print{{body{{background:#fff}}.sheet{{margin:0;max-width:none;box-shadow:none;padding:16mm}}.actions{{display:none}}}}
</style></head>
<body>{'<div class="actions"><button id="printInvoice" type="button">Print / Save as PDF</button></div>' if include_print_action else ''}
<main class="sheet">
  <div class="top"><div><h1>{escape(BUSINESS_NAME)}</h1><p class="muted">{escape(kitchen_address)}</p>
    <p class="muted">{escape(contact_line)}</p>
    <p class="muted">FSSAI Reg. No. {escape(BUSINESS_FSSAI)}</p>
    <p class="muted">{f"GSTIN: {escape(BUSINESS_GSTIN)}" if BUSINESS_GSTIN else ""}</p></div>
    <div><h1>Order Receipt</h1><p class="muted">Invoice / Order No. <strong>ORD-{order.id:06d}</strong></p><span class="status">{escape(order.status.replace("_", " ").title())}</span></div></div>
  <section class="meta"><div><h2>Order details</h2><p><strong>Date:</strong> {escape(date_text)}</p><p><strong>Time:</strong> {escape(time_text)}</p>
    <p><strong>Payment:</strong> {escape(order.payment_status.replace("_", " ").title())}</p>
    <p><strong>Payment reference:</strong> {escape(order.payment_reference or "—")}</p></div>
    <div><h2>Bill to</h2><p><strong>{escape(customer_name)}</strong></p>
    <p>{escape(customer_email or "")}</p><p>{escape(customer_phone or "")}</p></div></section>
  <section><h2>Delivery address</h2><p>{escape(address)}</p></section>
  <table><thead><tr><th>Item</th><th>Qty</th><th>Unit price</th><th>Amount</th></tr></thead><tbody>{rows}</tbody></table>
  <section class="totals"><div class="total"><span>Subtotal</span><strong>{_money(subtotal)}</strong></div>
    <div class="total"><span>GST ({gst_rate}%)</span><strong>{_money(gst)}</strong></div>
    <div class="total"><span>Delivery fee</span><strong>{_money(delivery_fee)}</strong></div>
    <div class="total"><span>Other fees</span><strong>{_money(other_fees)}</strong></div>
    <div class="total grand"><span>Total</span><strong>{_money(total)}</strong></div></section>
  <p class="muted">Payment status: <strong>{escape(order.payment_status.replace("_", " ").title())}</strong>. This receipt reflects the order record and does not indicate payment when the status is unpaid.</p>
  <footer class="footer">Thank you for ordering from {escape(BUSINESS_NAME)}.</footer>
</main>{'<script src="/js/invoice.js"></script>' if include_print_action else ''}</body></html>"""


def render_order_email(order: Order, event: str) -> tuple[str, str]:
    title = f"Order #{order.id}: {event}"
    return title, render_order_invoice(order, include_print_action=False)
