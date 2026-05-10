"""数据获取基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseFetcher(ABC):
    """
    数据获取器基类。

    职责：从数据源（API、网页、文件等）原始拉取数据，
    不做任何识别或结构化，只负责"取回原始内容"。

    子类实现 fetch() 方法，返回值类型不限（bytes、str、dict、list 均可），
    后续由 Recognizer 处理。
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = config or {}

    @abstractmethod
    def fetch(self, **kwargs: Any) -> Any:
        """
        执行数据获取。

        :returns: 原始数据，类型由具体实现决定
        :raises: FetchError 或任意异常，Pipeline 会捕获并记录
        """

    def validate_config(self) -> None:
        """
        可选：在 fetch() 前校验配置是否完整。
        子类可覆盖，抛出 ValueError 表示配置缺失。
        """


class FetchError(Exception):
    """数据获取失败时抛出。"""
