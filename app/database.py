import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def database_url():
    value = os.environ.get("KAANIX_CLOUD_DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("KAANIX_CLOUD_DATABASE_URL is required")
    return value


def create_database_engine(url=None):
    url = url or database_url()
    kwargs = {"pool_pre_ping": True, "pool_recycle": _pool_setting("KAANIX_DB_POOL_RECYCLE", 300, 30, 3600)}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Always ask psycopg for decoded Unicode.  This is harmless for normal
        # UTF-8 production databases and is essential for the disposable
        # Windows acceptance cluster, whose server encoding is SQL_ASCII.
        # Without it PostgreSQL's version() result can be returned as bytes and
        # SQLAlchemy's dialect initialization fails before the first query.
        kwargs["connect_args"] = {"client_encoding": "utf8"}
        # Passenger creates one engine (and therefore one pool) per worker process.
        # Conservative defaults keep a shared-hosting account from multiplying a
        # large connection pool by its worker count. Operators may tune these only
        # after confirming the PostgreSQL connection ceiling.
        kwargs.update({
            "pool_size": _pool_setting("KAANIX_DB_POOL_SIZE", 1, 1, 10),
            "max_overflow": _pool_setting("KAANIX_DB_MAX_OVERFLOW", 1, 0, 10),
            "pool_timeout": _pool_setting("KAANIX_DB_POOL_TIMEOUT", 10, 1, 60),
        })
    return create_engine(url, **kwargs)


def _pool_setting(name, default, minimum, maximum):
    try:
        value = int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        raise RuntimeError(name + " must be an integer")
    if value < minimum or value > maximum:
        raise RuntimeError(name + f" must be between {minimum} and {maximum}")
    return value


def session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
