"""BacktestRunner — 回测 runner 抽象 ABC.

实现:
- RQAlphaPlusRunner (主选, 米筐 rqalpha + .data/matrix 数据源)
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class BacktestRunner(ABC):
    runner_name: str = "abstract"

    @abstractmethod
    def run(self, *args, **kwargs):
        """跑回测; 子类签名按引擎需要自定."""


from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner  # noqa: E402

__all__ = ["BacktestRunner", "RQAlphaPlusRunner"]
