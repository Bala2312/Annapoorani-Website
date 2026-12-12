from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.policy import PolicyDocument
from app.models.user import User

router = APIRouter()
ALLOWED_POLICY_TYPES = {"application/pdf": ".pdf"}
MAX_POLICY_BYTES = 10 * 1024 * 1024


class PolicyUpdate(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    text_content: str = Field(default="", max_length=100000)
    is_published: bool = True


@router.get("")
def public_policies(db: Session = Depends(get_db)):
    rows = db.query(PolicyDocument).filter(PolicyDocument.is_published.is_(True)).order_by(PolicyDocument.title.asc()).all()
    return {
        "policies": [
            {
                "slug": row.slug,
                "title": row.title,
                "content_type": row.content_type,
                "text_content": row.text_content,
                "file_name": row.file_name,
                "file_path": row.file_path,
            }
            for row in rows
        ]
    }


@router.get("/admin")
def admin_policies(
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("settings")),
):
    rows = db.query(PolicyDocument).order_by(PolicyDocument.title.asc()).all()
    return {
        "policies": [
            {
                "id": row.id,
                "slug": row.slug,
                "title": row.title,
                "content_type": row.content_type,
                "text_content": row.text_content,
                "file_name": row.file_name,
                "file_path": row.file_path,
                "is_published": row.is_published,
                "updated_at": row.updated_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.put("/{slug}")
def upsert_policy(
    slug: str,
    payload: PolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: object = Depends(require_permission("settings")),
):
    slug = slug.strip().lower()
    if not slug or len(slug) > 80:
        raise HTTPException(status_code=422, detail="A valid policy slug is required.")
    row = db.query(PolicyDocument).filter(PolicyDocument.slug == slug).first()
    if row is None:
        row = PolicyDocument(slug=slug, title=payload.title)
        db.add(row)
    row.title = payload.title
    row.text_content = payload.text_content
    row.content_type = "text"
    row.is_published = payload.is_published
    row.updated_by = current_user.id
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return {"status": "saved", "slug": row.slug, "title": row.title}


@router.post("/{slug}/pdf")
async def upload_policy_pdf(
    slug: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: object = Depends(require_permission("settings")),
):
    slug = slug.strip().lower()
    extension = ALLOWED_POLICY_TYPES.get((file.content_type or "").lower())
    if extension is None:
        raise HTTPException(status_code=422, detail="Only PDF policy documents are allowed.")
    contents = await file.read(MAX_POLICY_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=422, detail="The policy PDF is empty.")
    if len(contents) > MAX_POLICY_BYTES:
        raise HTTPException(status_code=422, detail="The policy PDF must be 10 MB or smaller.")

    policy_dir = Path(__file__).resolve().parents[3] / "frontend" / "assets" / "policies"
    policy_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"{slug}-{uuid4().hex}.pdf"
    destination = policy_dir / file_name
    destination.write_bytes(contents)
    row = db.query(PolicyDocument).filter(PolicyDocument.slug == slug).first()
    if row is None:
        row = PolicyDocument(slug=slug, title=slug.replace("-", " ").title())
        db.add(row)
    row.content_type = "pdf"
    row.file_name = file.filename
    row.file_path = f"/assets/policies/{file_name}"
    row.updated_by = current_user.id
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return {"status": "uploaded", "slug": row.slug, "file_path": row.file_path}
