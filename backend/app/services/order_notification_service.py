import logging
from datetime import datetime, timedelta, timezone
from html import escape

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core import config
from app.core.config import BUSINESS_EMAIL
from app.models.order import Order
from app.models.order_notification import OrderNotificationOutbox
from app.services.email_service import EmailService
from app.services.invoice_service import render_order_email
from app.services.notification_service import NotificationService
from app.services.sms_service import SMSService
from app.ops.monitoring import report_message

logger = logging.getLogger("app.orders.notifications")
MAX_ATTEMPTS = 8
LEASE_DURATION = timedelta(minutes=5)
MAX_RETRY_DELAY = timedelta(hours=6)


def enqueue_order_notifications(db: Session, order: Order, event: str) -> tuple[list[int], dict[str, str]]:
    initial_delivery: dict[str, str] = {}
    if config.APP_ENV == "test":
        initial_delivery.update(email="test_suppressed", sms="test_suppressed")
        outbox_ids: list[int] = []
    else:
        email = order.user.email if order.user else order.customer_email
        phone = order.user.mobile_number if order.user else order.customer_phone
        profile = order.user.customer_profile if order.user else None
        email_enabled = profile is None or profile.order_email_notifications
        sms_enabled = profile is None or profile.order_sms_notifications
        title = f"Order #{order.id}: {event}"
        if all(item.unit_price is not None for item in order.items):
            title, html_body = render_order_email(order, event)
        else:
            html_body = (
                f"<p>Hello {escape(order.customer_name or 'Customer')},</p>"
                f"<p>Your order <strong>#{order.id}</strong> is now <strong>{escape(event)}</strong>.</p>"
                f"<p>Payment status: {escape(order.payment_status)}. "
                "A priced receipt is not available yet; the kitchen will provide it once pricing is configured.</p>"
            )
        plain_body = (
            f"Order #{order.id}: {event}. Payment status: {order.payment_status}. "
            f"From {BUSINESS_EMAIL or 'Sri Annapoorani Veg Delight'}."
        )
        outbox_ids = []
        if email and email_enabled:
            row = OrderNotificationOutbox(
                order_id=order.id,
                channel="email",
                recipient=email,
                subject=title,
                body=plain_body,
                html_body=html_body,
            )
            db.add(row)
            db.flush()
            outbox_ids.append(row.id)
            initial_delivery["email"] = "queued"
        else:
            initial_delivery["email"] = "disabled" if email and not email_enabled else "no_recipient"
        from_whatsapp = (order.source or "website") == "whatsapp"
        if from_whatsapp and phone:
            # WhatsApp orders get their updates in the same chat (free inside
            # the 24-hour window). The bot already sent the bill on "received".
            if not event.startswith("received"):
                from app.services.whatsapp_service import order_update_text

                row = OrderNotificationOutbox(
                    order_id=order.id,
                    channel="whatsapp",
                    recipient="".join(ch for ch in phone if ch.isdigit()),
                    body=order_update_text(order, event),
                )
                db.add(row)
                db.flush()
                outbox_ids.append(row.id)
                initial_delivery["whatsapp"] = "queued"
        elif phone and sms_enabled:
            row = OrderNotificationOutbox(
                order_id=order.id,
                channel="sms",
                recipient=phone,
                body=f"Annapoorani order #{order.id}: {event}. Payment: {order.payment_status}.",
            )
            db.add(row)
            db.flush()
            outbox_ids.append(row.id)
            initial_delivery["sms"] = "queued"
        else:
            initial_delivery["sms"] = "disabled" if phone and not sms_enabled else "no_recipient"

    if order.user_id:
        NotificationService.create_alert(
            db,
            user_id=order.user_id,
            category="order",
            title=f"Order #{order.id} update",
            message=f"Your order is now {event}. Payment status: {order.payment_status}.",
            entity_type="order",
            entity_id=order.id,
            commit=False,
        )
    return outbox_ids, initial_delivery


def _claim_order_notifications(
    db: Session,
    *,
    outbox_ids: list[int] | None = None,
    channels: list[str] | None = None,
    limit: int = 100,
) -> list[tuple[int, str, str, str | None, str, str | None, int]]:
    now = datetime.now(timezone.utc)
    due = or_(
        and_(
            OrderNotificationOutbox.status == "pending",
            OrderNotificationOutbox.next_attempt_at <= now,
        ),
        and_(
            OrderNotificationOutbox.status == "sending",
            OrderNotificationOutbox.locked_until.is_not(None),
            OrderNotificationOutbox.locked_until <= now,
        ),
    )
    query = db.query(OrderNotificationOutbox).filter(due)
    if channels is not None:
        query = query.filter(OrderNotificationOutbox.channel.in_(channels))
    if outbox_ids is not None:
        if not outbox_ids:
            return []
        query = query.filter(OrderNotificationOutbox.id.in_(outbox_ids))
    rows = (
        query.order_by(OrderNotificationOutbox.id.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
        .all()
    )
    claimed = []
    for row in rows:
        row.status = "sending"
        row.locked_until = now + LEASE_DURATION
        row.attempts += 1
        claimed.append(
            (
                row.id,
                row.channel,
                row.recipient,
                row.subject,
                row.body,
                row.html_body,
                row.attempts,
            )
        )
    if rows:
        db.commit()
    return claimed


def _send_notification(
    channel: str,
    recipient: str,
    subject: str | None,
    body: str,
    html_body: str | None,
) -> None:
    if channel == "email":
        EmailService.send_email(
            recipient=recipient,
            subject=subject or "Order update",
            body=body,
            html_body=html_body,
        )
    elif channel == "sms":
        SMSService.send_message(recipient, body)
    elif channel == "whatsapp":
        import asyncio

        from app.services import whatsapp_service

        asyncio.run(whatsapp_service.send_messages([whatsapp_service.text(recipient, body)]))
    else:
        raise ValueError(f"Unsupported order notification channel: {channel}")


def _process_claimed(
    db: Session,
    claimed: list[tuple[int, str, str, str | None, str, str | None, int]],
) -> dict[int, str]:
    result: dict[int, str] = {}
    for outbox_id, channel, recipient, subject, body, html_body, attempts in claimed:
        row = db.get(OrderNotificationOutbox, outbox_id)
        if row is None:
            continue
        try:
            _send_notification(channel, recipient, subject, body, html_body)
        except Exception as exc:
            row.last_error = type(exc).__name__
            row.locked_until = None
            if attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                report_message(
                    "Order notification exhausted its retry attempts.",
                    {"order_id": str(row.order_id), "outbox_id": str(row.id), "channel": row.channel},
                )
                logger.error(
                    "Order notification permanently failed order_id=%s outbox_id=%s channel=%s error_type=%s",
                    row.order_id,
                    row.id,
                    row.channel,
                    type(exc).__name__,
                )
            else:
                row.status = "pending"
                delay = min(timedelta(seconds=30 * (2 ** (attempts - 1))), MAX_RETRY_DELAY)
                row.next_attempt_at = datetime.now(timezone.utc) + delay
                logger.warning(
                    "Order notification queued for retry order_id=%s outbox_id=%s channel=%s error_type=%s",
                    row.order_id,
                    row.id,
                    row.channel,
                    type(exc).__name__,
                )
        else:
            row.status = "sent"
            row.sent_at = datetime.now(timezone.utc)
            row.last_error = None
            row.locked_until = None
        db.commit()
        result[outbox_id] = row.status
    return result


def dispatch_order_notifications(db: Session, outbox_ids: list[int]) -> dict[str, str]:
    claimed = _claim_order_notifications(db, outbox_ids=outbox_ids, limit=len(outbox_ids))
    _process_claimed(db, claimed)
    rows = (
        db.query(OrderNotificationOutbox)
        .filter(OrderNotificationOutbox.id.in_(outbox_ids))
        .all()
    ) if outbox_ids else []
    return {
        row.channel: "sent" if row.status == "sent" else "failed" if row.status == "failed" else "queued"
        for row in rows
    }


def dispatch_due_order_notifications(db: Session, limit: int = 100) -> dict[str, int]:
    claimed = _claim_order_notifications(db, limit=limit)
    processed = _process_claimed(db, claimed)
    statuses = list(processed.values())
    return {
        "claimed": len(claimed),
        "sent": statuses.count("sent"),
        "retrying": statuses.count("pending"),
        "failed": statuses.count("failed"),
    }


async def dispatch_due_order_notifications_cloudflare(db: Session, worker_env) -> dict[str, int]:
    claimed = _claim_order_notifications(db, channels=["email", "sms", "whatsapp"], limit=10)
    processed: dict[int, str] = {}
    for outbox_id, _, recipient, subject, body, html_body, attempts in claimed:
        row = db.get(OrderNotificationOutbox, outbox_id)
        if row is None:
            continue
        try:
            if row.channel == "email":
                await EmailService.send_email_async(
                    recipient=recipient,
                    subject=subject or "Order update",
                    body=body,
                    html_body=html_body,
                    worker_env=worker_env,
                )
            elif row.channel == "sms":
                await SMSService.send_message_async(recipient, body, worker_env)
            elif row.channel == "whatsapp":
                from app.services import whatsapp_service

                await whatsapp_service.send_messages([whatsapp_service.text(recipient, body)])
            else:
                raise ValueError(f"Unsupported order notification channel: {row.channel}")
        except Exception as exc:
            row.last_error = type(exc).__name__
            row.locked_until = None
            if attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                report_message(
                    "Order notification exhausted its retry attempts.",
                    {"order_id": str(row.order_id), "outbox_id": str(row.id), "channel": row.channel},
                )
            else:
                row.status = "pending"
                delay = min(timedelta(seconds=30 * (2 ** (attempts - 1))), MAX_RETRY_DELAY)
                row.next_attempt_at = datetime.now(timezone.utc) + delay
        else:
            row.status = "sent"
            row.sent_at = datetime.now(timezone.utc)
            row.last_error = None
            row.locked_until = None
        db.commit()
        processed[outbox_id] = row.status
    statuses = list(processed.values())
    return {
        "claimed": len(claimed),
        "sent": statuses.count("sent"),
        "retrying": statuses.count("pending"),
        "failed": statuses.count("failed"),
    }
