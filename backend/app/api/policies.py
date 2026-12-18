from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.policy import PolicyDocument
from app.models.user import User
from app.services.worker_storage import get_worker_object, put_worker_object, uses_object_storage

router = APIRouter()
ALLOWED_POLICY_TYPES = {"application/pdf": ".pdf"}
MAX_POLICY_BYTES = 10 * 1024 * 1024
PolicyAudience = Literal["customer", "staff", "manager", "admin", "all"]
PUBLIC_AUDIENCES = ("customer", "all")
# Higher roles also see the policies written for the roles they supervise.
TEAM_AUDIENCES = {
    "admin": ("all", "admin", "manager", "staff"),
    "manager": ("all", "manager", "staff"),
}
TEAM_AUDIENCE_DEFAULT = ("all", "staff")


def _team_audiences(user: User) -> tuple[str, ...]:
    role_name = (user.role.name if user.role else "").lower()
    if role_name in {"", "customer"}:
        raise HTTPException(status_code=403, detail="Team policies are for kitchen staff only.")
    return TEAM_AUDIENCES.get(role_name, TEAM_AUDIENCE_DEFAULT)


def _worker_policy_path(row: PolicyDocument, *, admin: bool = False) -> str | None:
    if not row.file_path or not row.file_path.startswith("r2://policies/"):
        return row.file_path
    prefix = "/api/policies/admin/files/" if admin else "/api/policies/files/"
    return f"{prefix}{row.file_path.removeprefix('r2://policies/')}"


class PolicyUpdate(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    text_content: str = Field(default="", max_length=100000)
    is_published: bool = True
    audience: PolicyAudience = "customer"


@router.get("")
def public_policies(db: Session = Depends(get_db)):
    rows = (
        db.query(PolicyDocument)
        .filter(PolicyDocument.is_published.is_(True), PolicyDocument.audience.in_(PUBLIC_AUDIENCES))
        .order_by(PolicyDocument.title.asc())
        .all()
    )
    return {
        "policies": [
            {
                "slug": row.slug,
                "title": row.title,
                "content_type": row.content_type,
                "text_content": row.text_content,
                "file_name": row.file_name,
                "file_path": _worker_policy_path(row),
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
                "file_path": _worker_policy_path(row, admin=True),
                "is_published": row.is_published,
                "audience": row.audience or "customer",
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
    row.audience = payload.audience
    row.updated_by = current_user.id
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return {"status": "saved", "slug": row.slug, "title": row.title, "audience": row.audience}


@router.get("/team")
def team_policies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    audiences = _team_audiences(current_user)
    rows = (
        db.query(PolicyDocument)
        .filter(PolicyDocument.is_published.is_(True), PolicyDocument.audience.in_(audiences))
        .order_by(PolicyDocument.title.asc())
        .all()
    )
    return {
        "policies": [
            {
                "slug": row.slug,
                "title": row.title,
                "audience": row.audience,
                "content_type": row.content_type,
                "text_content": row.text_content,
                "file_name": row.file_name,
                "file_path": (
                    f"/api/policies/team/files/{row.file_path.removeprefix('r2://policies/')}"
                    if row.file_path and row.file_path.startswith("r2://policies/")
                    else row.file_path
                ),
            }
            for row in rows
        ]
    }


@router.get("/team/files/{file_name}", include_in_schema=False)
async def team_policy_pdf(
    file_name: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    audiences = _team_audiences(current_user)
    if not file_name.endswith(".pdf") or "/" in file_name or "\\" in file_name:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    row = db.query(PolicyDocument).filter(
        PolicyDocument.file_path == f"r2://policies/{file_name}",
        PolicyDocument.is_published.is_(True),
        PolicyDocument.audience.in_(audiences),
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    return await _read_worker_policy(request, file_name, db)


@router.post("/{slug}/pdf")
async def upload_policy_pdf(
    slug: str,
    request: Request,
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

    file_name = f"{uuid4().hex}.pdf"
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="The file content is not a PDF document.")

    if uses_object_storage():
        await put_worker_object(request, f"policies/{file_name}", contents, "application/pdf", db=db)
        file_path = f"r2://policies/{file_name}"
    else:
        policy_dir = Path(__file__).resolve().parents[3] / "frontend" / "assets" / "policies"
        policy_dir.mkdir(parents=True, exist_ok=True)
        destination = policy_dir / file_name
        destination.write_bytes(contents)
        file_path = f"/assets/policies/{file_name}"
    row = db.query(PolicyDocument).filter(PolicyDocument.slug == slug).first()
    if row is None:
        row = PolicyDocument(slug=slug, title=slug.replace("-", " ").title())
        db.add(row)
    row.content_type = "pdf"
    row.file_name = file.filename
    row.file_path = file_path
    row.updated_by = current_user.id
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return {
        "status": "uploaded",
        "slug": row.slug,
        "file_path": _worker_policy_path(row, admin=not row.is_published),
    }


@router.get("/files/{file_name}", include_in_schema=False)
async def public_policy_pdf(
    file_name: str,
    request: Request,
    db: Session = Depends(get_db),
):
    if not file_name.endswith(".pdf") or "/" in file_name or "\\" in file_name:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    row = db.query(PolicyDocument).filter(
        PolicyDocument.file_path == f"r2://policies/{file_name}",
        PolicyDocument.is_published.is_(True),
        PolicyDocument.audience.in_(PUBLIC_AUDIENCES),
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    return await _read_worker_policy(request, file_name, db)


@router.get("/admin/files/{file_name}", include_in_schema=False)
async def admin_policy_pdf(
    file_name: str,
    request: Request,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("settings")),
):
    if not file_name.endswith(".pdf") or "/" in file_name or "\\" in file_name:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    exists = db.query(PolicyDocument.id).filter(
        PolicyDocument.file_path == f"r2://policies/{file_name}"
    ).first()
    if exists is None:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    return await _read_worker_policy(request, file_name, db)


async def _read_worker_policy(request: Request, file_name: str, db: Session) -> Response:
    stored = await get_worker_object(request, f"policies/{file_name}", db=db)
    if stored is None:
        raise HTTPException(status_code=404, detail="Policy document not found.")
    contents, _ = stored
    return Response(
        content=contents,
        media_type="application/pdf",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
