"""Runner — deterministic 计算基类

任何 runner 子类继承 Runner 实现 run() 方法; runner 自己决定输出形态 (DataFrame / 数据类等)。

约定:
- runner 是 deterministic 计算落点 (LLM 不直接做计算)
- runner 自行管理 cache 产物 (走 quant_core.runtime.cache_dir 子目录式约定)
- 错误处理: 抛 Python 异常, 调用方按需 try/except
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Runner(ABC):
    runner_name: str = "unnamed"
    version: str = "0.0.0"
    core_version: str = "1.0.0a12"

    @abstractmethod
    def run(self, **kwargs) -> Any:
        """执行 deterministic 计算, 返回 runner 自定义结果。"""
