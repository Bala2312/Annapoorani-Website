from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import CLOUDFLARE_WORKERS


def hash_secret(value: str, db: Session | None = None) -> str:
    if CLOUDFLARE_WORKERS:
        if db is None:
            raise RuntimeError("Cloudflare password hashing requires a PostgreSQL session.")
        return str(
            db.execute(
                text("SELECT crypt(:value, gen_salt('bf', 12))"),
                {"value": value},
            ).scalar_one()
        )

    import bcrypt

    return bcrypt.hashpw(value.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_secret(value: str, encoded: str, db: Session | None = None) -> bool:
    if CLOUDFLARE_WORKERS:
        if db is None:
            raise RuntimeError("Cloudflare password verification requires a PostgreSQL session.")
        return bool(
            db.execute(
                text("SELECT crypt(:value, :encoded) = :encoded"),
                {"value": value, "encoded": encoded},
            ).scalar_one()
        )

    import bcrypt

    return bcrypt.checkpw(value.encode("utf-8"), encoded.encode("utf-8"))
