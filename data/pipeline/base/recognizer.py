"""数据识别 基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseRecognizer(ABC):
    """
    数据识别器基类。

    职责：对 Fetcher 返回的原始数据进行识别与预处理：
      - 识别数据格式（HTML、PDF、图片、JSON 等）
      - 提取关键内容区域（去噪、去广告等）
      - 可选：调用 AI（OCR、LLM）进行内容理解
      - 输出"半结构化"中间结果，供 Structurer 进一步处理

    如果数据本身已经是结构化（如 JSON API 返回），
    Recognizer 可以是直通（passthrough），直接返回原始数据。
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = config or {}

    @abstractmethod
    def recognize(self, raw_data: Any, **kwargs: Any) -> Any:
        """
        识别并预处理原始数据。

        :param raw_data: Fetcher.fetch() 的返回值
        :returns:        半结构化中间结果
        """


class RecognizeError(Exception):
    """数据识别失败时抛出。"""
