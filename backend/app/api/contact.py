from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.contact import ContactEnquiry
from app.core.rate_limit import RateLimitBackendUnavailable, RateLimiter, create_rate_limiter
from app.core.config import ADMIN_VERIFICATION_EMAIL
from app.services.email_service import EmailService
from app.ops.monitoring import report_message

router = APIRouter()
contact_limiter: RateLimiter = create_rate_limiter(10, 600, "contact-enquiry")


class ContactEnquiryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(min_length=8, max_length=30)
    request_type: str = Field(min_length=2, max_length=50)
    message: str = Field(min_length=10, max_length=2000)
    website_url: str = Field(default="", max_length=255)


@router.post("")
async def submit_enquiry(payload: ContactEnquiryCreate, request: Request, db: Session = Depends(get_db)):
    if payload.website_url.strip():
        raise HTTPException(status_code=422, detail="Invalid enquiry submission.")
    client_ip = request.client.host if request.client else "unknown"
    try:
        retry_after = contact_limiter.check(client_ip)
    except RateLimitBackendUnavailable as exc:
        raise HTTPException(status_code=503, detail="Enquiry submission is temporarily unavailable.") from exc
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many enquiries. Please wait before trying again.",
            headers={"Retry-After": str(retry_after)},
        )
    enquiry = ContactEnquiry(
        name=payload.name.strip(),
        email=payload.email.lower(),
        phone=payload.phone.strip(),
        request_type=payload.request_type.strip(),
        message=payload.message.strip(),
        status="new",
    )
    db.add(enquiry)
    db.commit()
    db.refresh(enquiry)
    try:
        await EmailService.send_email_async(
            recipient=ADMIN_VERIFICATION_EMAIL,
            subject=f"New {payload.request_type.strip()} enquiry #{enquiry.id}",
            body=(
                f"Name: {enquiry.name}\n"
                f"Email: {enquiry.email}\n"
                f"Phone: {enquiry.phone}\n"
                f"Request: {enquiry.request_type}\n\n"
                f"Message:\n{enquiry.message}\n"
            ),
            worker_env=request.scope.get("env"),
        )
    except RuntimeError:
        report_message(
            "Contact enquiry email delivery is not configured.",
            {"enquiry_id": str(enquiry.id), "job": "contact-enquiry"},
        )
    except Exception as exc:
        report_message(
            "Contact enquiry email delivery failed.",
            {"enquiry_id": str(enquiry.id), "error_type": type(exc).__name__, "job": "contact-enquiry"},
        )
    return {"status": "received", "enquiry_id": enquiry.id}


@router.get("")
def list_enquiries(
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("contact")),
):
    rows = db.query(ContactEnquiry).order_by(ContactEnquiry.created_at.desc()).all()
    return {
        "enquiries": [
            {
                "id": row.id,
                "name": row.name,
                "email": row.email,
                "phone": row.phone,
                "request_type": row.request_type,
                "message": row.message,
                "status": row.status,
                "created_at": row.created_at.isoformat(),
                "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            }
            for row in rows
        ]
    }


@router.post("/{enquiry_id}/review")
def review_enquiry(
    enquiry_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _: object = Depends(require_permission("contact")),
):
    row = db.query(ContactEnquiry).filter(ContactEnquiry.id == enquiry_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Enquiry not found")
    row.status = "reviewed"
    row.reviewed_at = datetime.now(timezone.utc)
    row.reviewed_by = current_user.id
    db.commit()
    db.refresh(row)
    return {"status": "reviewed", "enquiry_id": row.id}
