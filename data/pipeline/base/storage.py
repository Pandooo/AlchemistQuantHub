"""数据持久化 基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseStorage(ABC):
    """
    数据持久化基类。

    职责：将 Structurer 输出的标准记录持久化到存储介质（本地文件 or 数据库）。

    子类实现 save/load/clear；由各 source pipeline 在 __init__ 中直接实例化。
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


class StorageError(Exception):
    """数据持久化失败时抛出。"""
