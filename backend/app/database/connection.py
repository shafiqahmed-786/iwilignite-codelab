import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from ..core.config import database_url
from . import context as _rls_context  # noqa: F401  (registers after_begin listener)

_url = database_url()
if _url.startswith("sqlite:///") and ":memory:" not in _url:
    db_path = _url.replace("sqlite:///", "", 1)
    if db_path and not db_path.startswith(":"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

_connect_args = {"check_same_thread": False} if _url.startswith("sqlite") else {}
engine = create_engine(_url, connect_args=_connect_args, pool_pre_ping=True)


@event.listens_for(engine, "connect")
def _sqlite_fk_pragma(dbapi_connection, _record):
    if _url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
