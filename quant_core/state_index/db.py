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


def rel_to_project(path: Path | str) -> str:
    """实体快照路径字段的统一序列化: 项目根内 → 相对路径 (既有格式),
    根外 (worktree / paths.* 配绝对路径的数据池) → 绝对路径字符串。

    历史教训 (2026-06-11): scanner/drift 直接 relative_to(_PROJECT_ROOT) 在
    .data 指向项目外时抛 ValueError, 扫描中途崩溃可能把共享状态库的实体快照
    清掉一半 — 路径序列化必须对项目外数据池容错。
    """
    try:
        return str(Path(path).relative_to(_PROJECT_ROOT))
    except ValueError:
        return str(path)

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


# schema 演进的轻量列迁移 (create_all 不给存量表加列; 双后端通用 DDL)
# draft contracts 是本地库唯一非派生数据 — 演进必须走迁移, 不可 drop 重建
_SCHEMA_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    ("matrix_contract", "stage",
     "ALTER TABLE matrix_contract ADD COLUMN stage TEXT NOT NULL DEFAULT 'published'"),
    ("entity", "form",
     "ALTER TABLE entity ADD COLUMN form TEXT"),
)


def ensure_db() -> None:
    """建表 (如果不存在) + 演进列迁移. 幂等."""
    engine = _get_engine()
    Base.metadata.create_all(bind=engine)
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    for table, column, ddl in _SCHEMA_MIGRATIONS:
        if table in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns(table)}
            if column not in cols:
                with engine.begin() as conn:
                    conn.execute(text(ddl))


def rebuild_db() -> None:
    """删库重建. 数据库损坏时的恢复手段.

    ★ 会丢失 draft contracts (本地库唯一非派生数据) — 执行前先
    `registry-export` 或 `export_draft_contracts` 备份。
    """
    engine = _get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
