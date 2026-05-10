"""数据库存储后端（SQLAlchemy 通用实现）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Table, Column, Integer, String, Text, DateTime, MetaData, inspect, text

from common.db_connection import get_engine, get_session
from data.pipeline.base.storage import BaseStorage, StorageError


class DBStorage(BaseStorage):
    """
    将结构化记录保存到数据库，每个数据源对应一张表。

    表名：pipeline_<source_name>
    表结构：自动根据第一批记录的字段推断（所有字段均存为 TEXT）。
    已存在的表不会重建，新字段不会自动添加（需手动迁移或 Alembic）。

    适合：
      - 数据量较大、需要 SQL 查询的场景
      - 多个数据源聚合查询
    """

    def __init__(self, source_name: str, config: dict[str, Any] | None = None) -> None:
        super().__init__(source_name, config)
        self._table_name = f"pipeline_{source_name}"
        self._metadata = MetaData()
        self._table: Table | None = None
        self._engine = get_engine()

    def _get_or_create_table(self, sample_record: dict[str, Any]) -> Table:
        """根据样本记录字段自动建表（如果表不存在）。"""
        if self._table is not None:
            return self._table

        inspector = inspect(self._engine)
        if inspector.has_table(self._table_name):
            self._table = Table(self._table_name, self._metadata, autoload_with=self._engine)
            return self._table

        columns = [
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("_created_at", DateTime, default=lambda: datetime.now(timezone.utc)),
        ]
        for key in sample_record:
            if key not in ("id", "_created_at"):
                columns.append(Column(key, Text, nullable=True))

        self._table = Table(self._table_name, self._metadata, *columns)
        self._metadata.create_all(self._engine)
        return self._table

    def save(self, records: list[dict[str, Any]], **kwargs: Any) -> int:
        """
        将记录 upsert 到数据库表。

        如果表不存在则自动创建。
        """
        if not records:
            return 0

        table = self._get_or_create_table(records[0])
        rows = [
            {**{col.name: None for col in table.columns if col.name not in ("id",)},
             **{k: str(v) if v is not None else None for k, v in record.items()},
             "_created_at": datetime.now(timezone.utc)}
            for record in records
        ]

        try:
            with get_session() as session:
                session.execute(table.insert(), rows)
            return len(rows)
        except Exception as exc:
            raise StorageError(f"数据库写入失败: {exc}") from exc

    def load(self, limit: int | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        """读取数据库表中的记录。"""
        inspector = inspect(self._engine)
        if not inspector.has_table(self._table_name):
            return []

        table = self._get_or_create_table({})
        query = table.select().order_by(text("id DESC"))
        if limit:
            query = query.limit(limit)

        with self._engine.connect() as conn:
            result = conn.execute(query)
            columns = result.keys()
            return [dict(zip(columns, row)) for row in result.fetchall()]

    def clear(self, **kwargs: Any) -> None:
        """清空数据库表（TRUNCATE）。"""
        inspector = inspect(self._engine)
        if not inspector.has_table(self._table_name):
            return
        table = self._get_or_create_table({})
        with self._engine.connect() as conn:
            conn.execute(table.delete())
            conn.commit()
