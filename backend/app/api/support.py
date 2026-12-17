import os
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.order import Order
from app.models.support import SupportTicket, TicketAttachment, TicketMessage
from app.models.user import User
from app.services.notification_service import NotificationService
from app.services.email_service import EmailService
from app.ops.monitoring import report_message
from app.core.config import APP_ENV
from app.core.permissions import require_permission as role_has_permission

router = APIRouter()
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TICKET_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 4
IMAGE_SIGNATURES = {
    "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/webp": lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
}


class TicketFeedback(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    feedback: str = Field(..., min_length=3, max_length=3000)


def _can_manage_tickets(user: User) -> bool:
    return bool(user.role and role_has_permission(user.role.name, "tickets"))


async def _email_ticket_update(ticket: SupportTicket, subject: str, message: str, worker_env=None) -> str:
    email = ticket.user.email if ticket.user else None
    if APP_ENV == "test":
        return "test_suppressed"
    if not email:
        return "no_recipient"
    if not EmailService.is_configured_for_request(worker_env):
        return "not_configured"
    try:
        await EmailService.send_email_async(
            recipient=email,
            subject=subject,
            body=message,
            worker_env=worker_env,
        )
        return "sent"
    except Exception as exc:
        report_message(
            "Support ticket email delivery failed.",
            {"ticket_id": str(ticket.id), "error_type": type(exc).__name__},
        )
        return "failed"


async def _email_new_ticket_admins(db: Session, ticket: SupportTicket, worker_env=None) -> str:
    if APP_ENV == "test":
        return "test_suppressed"
    if not EmailService.is_configured_for_request(worker_env):
        return "not_configured"
    admins = db.query(User).filter(User.is_active.is_(True)).all()
    recipients = [
        admin.email
        for admin in admins
        if _can_manage_tickets(admin) and admin.email
    ]
    if not recipients:
        return "no_recipients"
    customer_name = ticket.user.full_name if ticket.user else "A customer"
    order_line = f"Related order: #{ticket.order_id}\n" if ticket.order_id else ""
    body = (
        f"A new customer support ticket was submitted.\n\n"
        f"Ticket: #{ticket.id}\n"
        f"Subject: {ticket.subject}\n"
        f"Category: {ticket.category}\n"
        f"Customer: {customer_name}\n"
        f"{order_line}"
        f"Open the admin support queue to review the conversation and any attachments."
    )
    sent = 0
    for recipient in recipients:
        try:
            await EmailService.send_email_async(
                recipient=recipient,
                subject=f"New support ticket #{ticket.id}: {ticket.subject}",
                body=body,
                worker_env=worker_env,
            )
            sent += 1
        except Exception as exc:
            report_message(
                "New support ticket admin email failed.",
                {"ticket_id": str(ticket.id), "error_type": type(exc).__name__},
            )
    if sent == len(recipients):
        return "sent"
    return "partial" if sent else "failed"


async def _read_attachments(files: list[UploadFile]) -> list[dict]:
    if len(files) > MAX_ATTACHMENTS:
        raise HTTPException(status_code=413, detail=f"You may attach up to {MAX_ATTACHMENTS} images.")
    attachments = []
    total_size = 0
    for uploaded in files:
        content_type = (uploaded.content_type or "").lower()
        signature_check = IMAGE_SIGNATURES.get(content_type)
        if signature_check is None:
            raise HTTPException(status_code=415, detail="Only JPEG, PNG, and WebP image attachments are allowed.")
        data = await uploaded.read(MAX_FILE_BYTES + 1)
        total_size += len(data)
        if len(data) > MAX_FILE_BYTES or total_size > MAX_TICKET_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Attachments must be 5 MB each and 10 MB total or less.")
        if not signature_check(data):
            raise HTTPException(status_code=415, detail="An attachment does not match its declared image type.")
        name = os.path.basename((uploaded.filename or "proof-image").replace("\\", "/"))
        safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")[:200] or "proof-image"
        attachments.append({"file_name": safe_name, "content_type": content_type, "content": data})
    return attachments


def _create_message(
    db: Session,
    ticket: SupportTicket,
    *,
    sender: User,
    message: str,
    attachments: list[dict],
) -> TicketMessage:
    if not message.strip():
        raise HTTPException(status_code=422, detail="A non-empty message is required.")
    row = TicketMessage(
        ticket_id=ticket.id,
        sender_user_id=sender.id,
        sender_role=sender.role.name if sender.role else "customer",
        message=message.strip(),
    )
    db.add(row)
    db.flush()
    for attachment in attachments:
        db.add(TicketAttachment(message_id=row.id, **attachment))
    ticket.updated_at = datetime.now(timezone.utc)
    return row


def _ticket_detail(ticket: SupportTicket) -> dict:
    return {
        "id": ticket.id,
        "subject": ticket.subject,
        "category": ticket.category,
        "status": ticket.status,
        "order_id": ticket.order_id,
        "customer": {
            "id": ticket.user_id,
            "name": ticket.user.full_name if ticket.user else "Deleted customer",
            "email": ticket.user.email if ticket.user else None,
            "phone": ticket.user.mobile_number if ticket.user else None,
        },
        "created_at": ticket.created_at.isoformat(),
        "updated_at": ticket.updated_at.isoformat(),
        "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
        "closed_at": ticket.closed_at.isoformat() if ticket.closed_at else None,
        "feedback_rating": ticket.feedback_rating,
        "feedback": ticket.feedback,
        "messages": [
            {
                "id": message.id,
                "sender_role": message.sender_role,
                "sender_name": message.sender.full_name if message.sender_user_id and message.sender else message.sender_role.title(),
                "message": message.message,
                "created_at": message.created_at.isoformat(),
                "attachments": [
                    {
                        "id": attachment.id,
                        "file_name": attachment.file_name,
                        "content_type": attachment.content_type,
                        "url": f"/api/support/attachments/{attachment.id}",
                    }
                    for attachment in message.attachments
                ],
            }
            for message in ticket.messages
        ],
    }


def _ticket_summary(ticket: SupportTicket) -> dict:
    return {
        "id": ticket.id,
        "subject": ticket.subject,
        "category": ticket.category,
        "status": ticket.status,
        "order_id": ticket.order_id,
        "customer": {
            "id": ticket.user_id,
            "name": ticket.user.full_name if ticket.user else "Deleted customer",
            "email": ticket.user.email if ticket.user else None,
            "phone": ticket.user.mobile_number if ticket.user else None,
        },
        "created_at": ticket.created_at.isoformat(),
        "updated_at": ticket.updated_at.isoformat(),
        "feedback_rating": ticket.feedback_rating,
        "feedback": ticket.feedback,
    }


def _load_ticket(db: Session, ticket_id: int) -> SupportTicket | None:
    return (
        db.query(SupportTicket)
        .options(
            joinedload(SupportTicket.user),
            joinedload(SupportTicket.messages).joinedload(TicketMessage.attachments),
            joinedload(SupportTicket.messages).joinedload(TicketMessage.sender),
        )
        .filter(SupportTicket.id == ticket_id)
        .first()
    )


@router.post("/tickets")
async def create_ticket(
    request: Request,
    subject: str = Form(..., min_length=4, max_length=160),
    category: Literal["order", "payment", "delivery", "product", "general"] = Form("general"),
    message: str = Form(..., min_length=5, max_length=5000),
    order_id: int | None = Form(default=None, gt=0),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not current_user.role or current_user.role.name != "customer":
        raise HTTPException(status_code=403, detail="Support tickets are available to customer accounts.")
    if len(subject.strip()) < 4:
        raise HTTPException(status_code=422, detail="A ticket subject must contain at least four non-space characters.")
    order = None
    if order_id is not None:
        order = db.query(Order).filter(Order.id == order_id, Order.user_id == current_user.id).first()
        if order is None:
            raise HTTPException(status_code=404, detail="The selected order was not found in your account.")
    attachments = await _read_attachments(files)
    now = datetime.now(timezone.utc)
    ticket = SupportTicket(
        user_id=current_user.id,
        order_id=order_id,
        subject=subject.strip(),
        category=category,
        status="open",
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.flush()
    _create_message(db, ticket, sender=current_user, message=message, attachments=attachments)
    admin_users = db.query(User).filter(User.is_active.is_(True)).all()
    notified_admins = 0
    for admin_user in admin_users:
        if _can_manage_tickets(admin_user):
            NotificationService.create_alert(
                db,
                user_id=admin_user.id,
                category="support",
                title=f"New support ticket #{ticket.id}",
                message=f"{current_user.full_name} submitted a ticket: {ticket.subject}",
                entity_type="support_ticket",
                entity_id=ticket.id,
                commit=False,
            )
            notified_admins += 1
    db.commit()
    db.refresh(ticket)
    detail = _load_ticket(db, ticket.id)
    admin_email_status = await _email_new_ticket_admins(db, detail, request.scope.get("env"))
    return {
        "ticket": _ticket_detail(detail),
        "admin_notified": notified_admins,
        "admin_email_status": admin_email_status,
    }


@router.get("/tickets/mine")
def my_tickets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not current_user.role or current_user.role.name != "customer":
        raise HTTPException(status_code=403, detail="Customer accounts only.")
    tickets = (
        db.query(SupportTicket)
        .options(joinedload(SupportTicket.user), joinedload(SupportTicket.messages))
        .filter(SupportTicket.user_id == current_user.id)
        .order_by(SupportTicket.updated_at.desc())
        .all()
    )
    return {"tickets": [_ticket_detail(ticket) for ticket in tickets]}


@router.get("/tickets")
def admin_tickets(
    status: Literal["open", "in_progress", "awaiting_feedback", "closed"] | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("tickets")),
):
    query = db.query(SupportTicket)
    if status:
        query = query.filter(SupportTicket.status == status)
    else:
        query = query.filter(SupportTicket.status != "closed")
    total = query.count()
    tickets = (
        query.options(joinedload(SupportTicket.user))
        .order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "tickets": [_ticket_summary(ticket) for ticket in tickets],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


@router.get("/tickets/{ticket_id}")
def ticket_detail(
    ticket_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = _load_ticket(db, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if ticket.user_id != current_user.id and not _can_manage_tickets(current_user):
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return {"ticket": _ticket_detail(ticket)}


@router.post("/tickets/{ticket_id}/messages")
async def reply_ticket(
    ticket_id: int,
    request: Request,
    message: str = Form(..., min_length=1, max_length=5000),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if ticket is None or (ticket.user_id != current_user.id and not _can_manage_tickets(current_user)):
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if ticket.status in {"awaiting_feedback", "closed"}:
        raise HTTPException(status_code=409, detail="This ticket is awaiting customer feedback or is already closed.")
    if not _can_manage_tickets(current_user) and (not current_user.role or current_user.role.name != "customer"):
        raise HTTPException(status_code=403, detail="Only the ticket customer or an administrator can reply.")
    attachments = await _read_attachments(files)
    _create_message(db, ticket, sender=current_user, message=message, attachments=attachments)
    if _can_manage_tickets(current_user):
        ticket.status = "in_progress"
        NotificationService.create_alert(
            db,
            user_id=ticket.user_id,
            category="support",
            title=f"Support replied to ticket #{ticket.id}",
            message=f"A reply was added to your ticket: {ticket.subject}",
            entity_type="support_ticket",
            entity_id=ticket.id,
            commit=False,
        )
    db.commit()
    ticket = _load_ticket(db, ticket.id)
    delivery = await _email_ticket_update(
        ticket,
        f"Reply on support ticket #{ticket.id}",
        f"Our support team replied to ticket #{ticket.id} ({ticket.subject}). Sign in to your account to view and reply.",
        request.scope.get("env"),
    ) if _can_manage_tickets(current_user) else "not_applicable"
    return {"ticket": _ticket_detail(ticket), "email_delivery": delivery}


@router.post("/tickets/{ticket_id}/resolve")
async def resolve_ticket(
    ticket_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tickets")),
):
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if ticket.status == "closed":
        raise HTTPException(status_code=409, detail="Closed tickets cannot be resolved again.")
    if ticket.status == "awaiting_feedback":
        raise HTTPException(status_code=409, detail="This ticket is already waiting for customer feedback.")
    ticket.status = "awaiting_feedback"
    ticket.resolved_at = datetime.now(timezone.utc)
    ticket.updated_at = ticket.resolved_at
    NotificationService.create_alert(
        db,
        user_id=ticket.user_id,
        category="support",
        title=f"Feedback requested for ticket #{ticket.id}",
        message="Your support issue is marked resolved. Please rate the support to close this ticket.",
        entity_type="support_ticket",
        entity_id=ticket.id,
        commit=False,
    )
    db.commit()
    ticket = _load_ticket(db, ticket.id)
    delivery = await _email_ticket_update(
        ticket,
        f"Feedback requested for ticket #{ticket.id}",
        f"Ticket #{ticket.id} ({ticket.subject}) is marked resolved. Sign in to Support to rate the help and close your ticket.",
        request.scope.get("env"),
    )
    return {"ticket": _ticket_detail(ticket), "email_delivery": delivery}


@router.post("/tickets/{ticket_id}/feedback")
def submit_ticket_feedback(
    ticket_id: int,
    payload: TicketFeedback,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = db.query(SupportTicket).filter(
        SupportTicket.id == ticket_id,
        SupportTicket.user_id == current_user.id,
    ).first()
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if ticket.status != "awaiting_feedback":
        raise HTTPException(status_code=409, detail="Feedback is available after the administrator resolves the ticket.")
    ticket.feedback_rating = payload.rating
    ticket.feedback = payload.feedback.strip()
    ticket.status = "closed"
    ticket.closed_at = datetime.now(timezone.utc)
    ticket.updated_at = ticket.closed_at
    db.commit()
    return {"ticket": _ticket_detail(_load_ticket(db, ticket.id))}


@router.get("/attachments/{attachment_id}")
def get_ticket_attachment(
    attachment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    attachment = (
        db.query(TicketAttachment)
        .join(TicketMessage)
        .join(SupportTicket)
        .filter(TicketAttachment.id == attachment_id)
        .first()
    )
    if attachment is None:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    if attachment.message.ticket.user_id != current_user.id and not _can_manage_tickets(current_user):
        raise HTTPException(status_code=404, detail="Attachment not found.")
    return Response(
        content=attachment.content,
        media_type=attachment.content_type,
        headers={
            "Content-Disposition": f'inline; filename="{attachment.file_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )