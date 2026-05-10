"""BacktestRunner — 双引擎抽象 ABC。

实现:
- RQAlphaPlusRunner (主选, M1 用向量化引擎做最小可行版本; 完整 rqalpha API 集成 M2)
- QlibRunner (备选, M1 用同一向量化引擎, 物理迁移 AAQ qlib/engine/unified 留 M2)

M1 双引擎一致性: 共享 _vectorized_engine, 输入 WeightFrame + prices 必产出相同 NavFrame。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from quant_core.strategy._vectorized_engine import CostModel

if TYPE_CHECKING:
    import pandas as pd

    from quant_core.strategy.nav_frame import NavFrame
    from quant_core.strategy.weight_frame import WeightFrame


class BacktestRunner(ABC):
    runner_name: str = "abstract"

    @abstractmethod
    def run(
        self,
        weights: "WeightFrame",
        prices: "pd.DataFrame",
        costs: "CostModel | None" = None,
        **kwargs,
    ) -> "NavFrame":
        """跑回测, 返回 NavFrame; 注: M1 默认走向量化引擎。"""


from quant_core.strategy.qlib_runner import QlibRunner  # noqa: E402
from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner  # noqa: E402

__all__ = ["BacktestRunner", "CostModel", "RQAlphaPlusRunner", "QlibRunner"]
