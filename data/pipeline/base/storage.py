"""数据持久化 基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from common.config import get_config
from common.constants import StorageBackend


class BaseStorage(ABC):
    """
    数据持久化基类。

    职责：将 Structurer 输出的标准记录持久化到存储介质（本地文件 or 数据库）。

    通过工厂方法 BaseStorage.create(source_name) 按配置自动选择后端实现，
    无需在业务代码中硬编码存储类型。
    """

    def __init__(self, source_name: str, config: dict[str, Any] | None = None) -> None:
        self.source_name = source_name
        self.config: dict[str, Any] = config or {}

    @abstractmethod
    def save(self, records: list[dict[str, Any]], **kwargs: Any) -> int:
        """
        持久化记录。

        :param records: 标准记录列表（来自 Structurer）
        :returns:       实际写入/更新的记录数
        """

    @abstractmethod
    def load(self, **kwargs: Any) -> list[dict[str, Any]]:
        """
        读取已持久化的记录。

        :returns: 记录列表
        """

    @abstractmethod
    def clear(self, **kwargs: Any) -> None:
        """清空存储（谨慎使用）。"""

    # ── 工厂方法 ──────────────────────────────────────────────────

    @classmethod
    def create(cls, source_name: str, override_backend: str | None = None) -> "BaseStorage":
        """
        按配置创建对应的存储后端实例。

        :param source_name:       数据源名称
        :param override_backend:  强制指定后端（local | database），忽略配置
        """
        from data.pipeline.storage.local_storage import LocalStorage
        from data.pipeline.storage.db_storage import DBStorage

        cfg = get_config()
        backend = override_backend or cfg.storage_backend

        if backend == StorageBackend.LOCAL:
            return LocalStorage(source_name)
        elif backend == StorageBackend.DATABASE:
            return DBStorage(source_name)
        else:
            raise ValueError(f"未知的存储后端: {backend!r}，可选值: local | database")


class StorageError(Exception):
    """数据持久化失败时抛出。"""
