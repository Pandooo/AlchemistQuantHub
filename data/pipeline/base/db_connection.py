"""
数据库连接管理。

基于 SQLAlchemy 2.x，提供：
  - 全局 Engine 单例（连接池）
  - Session 工厂（同步）
  - 上下文管理器 get_session()，自动提交/回滚
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, Engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from data.pipeline.base.config import get_config


_engine: Engine | None = None
_SessionFactory: sessionmaker | None = None


def get_engine() -> Engine:
    """返回全局 Engine 单例，首次调用时按配置初始化。"""
    global _engine
    if _engine is None:
        cfg = get_config()
        db_cfg = cfg.database
        url = cfg.db_url
        if url.startswith("sqlite"):
            from sqlalchemy.pool import StaticPool
            _engine = create_engine(
                url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
                echo=db_cfg.get("echo", False),
            )
        else:
            _engine = create_engine(
                url,
                pool_size=db_cfg.get("pool_size", 5),
                max_overflow=db_cfg.get("max_overflow", 10),
                echo=db_cfg.get("echo", False),
            )
    return _engine


def get_session_factory() -> sessionmaker:
    global _SessionFactory
    if _SessionFactory is None:
        _SessionFactory = sessionmaker(bind=get_engine(), autocommit=False, autoflush=False)
    return _SessionFactory


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Session 上下文管理器。

    用法：
        with get_session() as session:
            session.add(obj)
    """
    factory = get_session_factory()
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ping() -> bool:
    """检查数据库连接是否正常。"""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


class Base(DeclarativeBase):
    """所有 ORM Model 的基类，在此统一注册元数据。"""
    pass


def create_all_tables() -> None:
    """根据已导入的 Model 创建所有表（适合开发环境，生产推荐用 Alembic）。"""
    Base.metadata.create_all(bind=get_engine())
