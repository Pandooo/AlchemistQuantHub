"""StateIndex 数据库初始化与连接管理.

独立于 common/db_connection.py (业务数据库), 使用项目内 .data/state_index.sqlite.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, Engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = _PROJECT_ROOT / ".data" / "state_index.sqlite"

_engine: Engine | None = None
_session_factory: sessionmaker | None = None


class Base(DeclarativeBase):
    pass


def _get_engine() -> Engine:
    global _engine
    if _engine is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{DB_PATH}"
        _engine = create_engine(url, connect_args={"check_same_thread": False})
        # WAL mode + foreign keys
        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, _):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return _engine


def get_session_factory() -> sessionmaker:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=_get_engine(), autocommit=False, autoflush=False,
        )
    return _session_factory


def get_session() -> Session:
    return get_session_factory()()


def ensure_db() -> None:
    """建表 (如果不存在). 幂等."""
    Base.metadata.create_all(bind=_get_engine())


def rebuild_db() -> None:
    """删库重建. 数据库损坏时的恢复手段."""
    engine = _get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
