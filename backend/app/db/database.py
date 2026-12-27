from contextvars import ContextVar

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import CLOUDFLARE_WORKERS, DATABASE_URL

connect_args = {}
pool_options = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
else:
    # Room for a lunch rush; a request that still finds no connection fails fast.
    pool_options = {"pool_size": 10, "max_overflow": 20, "pool_timeout": 10}

engine = (
    None
    if CLOUDFLARE_WORKERS
    else create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=connect_args, **pool_options)
)
_worker_database_url: ContextVar[str | None] = ContextVar("worker_database_url", default=None)
_worker_engine = None
_worker_engine_url: str | None = None
Base = declarative_base()


def bind_hyperdrive(binding):
    if not CLOUDFLARE_WORKERS:
        raise RuntimeError("Hyperdrive bindings are available only in Cloudflare Workers.")
    connection_string = getattr(binding, "connectionString", None)
    if not connection_string:
        raise RuntimeError("The Cloudflare Hyperdrive binding is unavailable.")
    url = make_url(str(connection_string))
    if url.get_backend_name() not in {"postgres", "postgresql"} or not url.host or not url.database:
        raise RuntimeError("The Cloudflare Hyperdrive binding did not provide a valid PostgreSQL connection.")
    url = url.set(drivername="postgresql+pg8000", query={})
    return _worker_database_url.set(url.render_as_string(hide_password=False))


def reset_hyperdrive(token) -> None:
    _worker_database_url.reset(token)


def get_engine():
    if not CLOUDFLARE_WORKERS:
        return engine
    database_url = _worker_database_url.get()
    if not database_url:
        raise RuntimeError("The Cloudflare Hyperdrive binding is unavailable for this request.")
    global _worker_engine, _worker_engine_url
    if _worker_engine is None or _worker_engine_url != database_url:
        if _worker_engine is not None:
            _worker_engine.dispose()
        _worker_engine = create_engine(
            database_url,
            poolclass=NullPool,
            connect_args={"ssl_context": None},
        )
        _worker_engine_url = database_url
    return _worker_engine


def SessionLocal():
    return sessionmaker(autocommit=False, autoflush=True, bind=get_engine())()
