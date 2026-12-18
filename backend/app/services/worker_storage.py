"""Storage for admin uploads (dish photos, policy PDFs) when they are not local files.

UPLOAD_STORAGE=database keeps the bytes in the stored_files table, so the site
needs no Cloudflare R2 subscription. UPLOAD_STORAGE=r2 uses the R2 bucket bound
to the Worker as UPLOADS.
"""
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import UPLOAD_STORAGE
from app.models.stored_file import StoredFile


def uses_object_storage() -> bool:
    """True when uploads go to the database or R2 rather than local files."""
    return UPLOAD_STORAGE in {"database", "r2"}


async def put_worker_object(
    request: Request,
    key: str,
    contents: bytes,
    content_type: str,
    db: Session | None = None,
) -> None:
    if UPLOAD_STORAGE == "database":
        if db is None:
            raise HTTPException(status_code=503, detail="Upload storage is unavailable.")
        row = db.get(StoredFile, key)
        if row is None:
            row = StoredFile(key=key, content_type=content_type, size=len(contents), data=contents)
            db.add(row)
        else:
            row.content_type = content_type
            row.size = len(contents)
            row.data = contents
        db.flush()
        return

    env = request.scope.get("env")
    bucket = getattr(env, "UPLOADS", None) if env is not None else None
    if bucket is None:
        raise HTTPException(status_code=503, detail="Cloudflare object storage is unavailable.")
    from js import Object
    from pyodide.ffi import to_js

    metadata = to_js(
        {"httpMetadata": {"contentType": content_type}},
        dict_converter=Object.fromEntries,
    )
    await bucket.put(key, to_js(bytearray(contents)), metadata)


async def get_worker_object(
    request: Request,
    key: str,
    db: Session | None = None,
) -> tuple[bytes, str] | None:
    if UPLOAD_STORAGE == "database":
        if db is None:
            raise HTTPException(status_code=503, detail="Upload storage is unavailable.")
        row = db.get(StoredFile, key)
        if row is None:
            return None
        return bytes(row.data), row.content_type

    env = request.scope.get("env")
    bucket = getattr(env, "UPLOADS", None) if env is not None else None
    if bucket is None:
        raise HTTPException(status_code=503, detail="Cloudflare object storage is unavailable.")
    stored = await bucket.get(key)
    if stored is None:
        return None
    contents = bytes((await stored.arrayBuffer()).to_py())
    http_metadata = getattr(stored, "httpMetadata", None)
    content_type = getattr(http_metadata, "contentType", None) or "application/octet-stream"
    return contents, str(content_type)
