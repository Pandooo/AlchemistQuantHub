"""数据结构化 基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseStructurer(ABC):
    """
    数据结构化器基类。

    职责：将 Recognizer 输出的半结构化中间结果转换为
    规范的结构化数据（通常是 dict / list[dict]），
    对应最终落库或落文件的数据模型。

    子类通常需要：
      1. 定义目标数据模型（dataclass 或 Pydantic Model）
      2. 实现字段映射、数据清洗、类型转换
      3. 可选：调用 LLM 进行信息提取（如从非结构化文本中抽取字段）
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = config or {}

    @abstractmethod
    def structure(self, recognized_data: Any, **kwargs: Any) -> list[dict[str, Any]]:
        """
        将识别后的数据结构化为标准记录列表。

        :param recognized_data: Recognizer.recognize() 的返回值
        :returns:               标准记录列表，每个元素是一个 dict
        """


class StructureError(Exception):
    """数据结构化失败时抛出。"""
