"""StateIndex 数据库初始化与连接管理.

统一状态库 (2026-06-10): settings `state_db.url` 决定后端 —
- PostgreSQL (主仓库/数据池侧): `postgresql+psycopg://localhost/aqh_state`
  因子/策略/raw/matrix 四类快照 + raw_registry/matrix_contracts 注册声明统一收口
- SQLite (研究员工作区 fallback): url 留空时落 `.data/state_index.sqlite`
  (dist 零 PG 依赖也能跑; 团队化后工作区本地 research 状态不上中央)

独立于 common/db_connection.py (业务数据库)。状态库可随时从文件系统重建 (P2):
`python -m quant_core.state_index rebuild` + `registry-sync`。
"""

from __future__ import annotations

from pathlib import Path

import yaml
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = _PROJECT_ROOT / ".data" / "state_index.sqlite"  # sqlite fallback 落点

_engine: Engine | None = None
_session_factory: sessionmaker | None = None


class Base(DeclarativeBase):
    pass


def _configured_url() -> str:
    """读取 settings `state_db.url`; 留空 → sqlite fallback。"""
    merged: dict = {}
    for fname in ("settings.example.yaml", "settings.yaml"):
        p = _PROJECT_ROOT / "config" / fname
        if not p.exists():
            continue
        cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        section = cfg.get("state_db") or {}
        if isinstance(section, dict):
            merged.update({k: v for k, v in section.items() if v is not None})
    url = str(merged.get("url") or "").strip()
    if url:
        return url
    return f"sqlite:///{DB_PATH}"


def backend() -> str:
    """当前后端: 'postgresql' / 'sqlite' (doctor / 文档提示用)。"""
    return "sqlite" if _configured_url().startswith("sqlite") else "postgresql"


def _get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = _configured_url()
        if url.startswith("sqlite"):
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            _engine = create_engine(url, connect_args={"check_same_thread": False})

            # WAL mode + foreign keys
            @event.listens_for(_engine, "connect")
            def _set_sqlite_pragma(dbapi_conn, _):
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()
        else:
            _engine = create_engine(url, pool_pre_ping=True)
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
