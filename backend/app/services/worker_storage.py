from fastapi import HTTPException, Request


async def put_worker_object(
    request: Request,
    key: str,
    contents: bytes,
    content_type: str,
) -> None:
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


async def get_worker_object(request: Request, key: str) -> tuple[bytes, str] | None:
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
