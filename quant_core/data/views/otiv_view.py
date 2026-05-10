"""OTIVView — 多 indicator 财报数据查询 helper。

OTIV: indicators 已被拆到 matrix 名 (e.g., ricequant_cn_eq_stock_fundamental_income_revenue);
本 view 把 base_name + indicator 列表组合, 提供:
- indicator(name, date_range=...) → DataFrame (单 indicator 的 OTV)
- panel(indicators=...) → dict[indicator → OTV]
- latest_per_asset(indicator) → Series (每只资产最新一期值)
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from quant_core.data.adapter.matrix_query import MatrixAdapter


class OTIVView:
    def __init__(
        self,
        base_name: str,
        indicators: list[str],
        *,
        matrix_root: str | Path = ".data/matrix",
        adapter: MatrixAdapter | None = None,
    ) -> None:
        """
        Args:
            base_name: 不含 indicator 段的前缀 (e.g., 'ricequant_cn_eq_stock_fundamental_income')
                       完整 matrix 名 = base_name + '_' + indicator
            indicators: 已知 indicator list
        """
        self.base_name = base_name
        self.indicators = list(indicators)
        self._adapter = adapter or MatrixAdapter(matrix_root=matrix_root)

    def indicator(
        self, name: str, *, start: str | None = None, end: str | None = None
    ) -> pd.DataFrame:
        if name not in self.indicators:
            raise ValueError(f"未知 indicator: {name!r}; 已知: {self.indicators}")
        full_name = f"{self.base_name}_{name}"
        return self._adapter.get_matrix(full_name, start=start, end=end)

    def panel(
        self,
        indicators: list[str] | None = None,
        *,
        start: str | None = None,
        end: str | None = None,
    ) -> dict[str, pd.DataFrame]:
        target = indicators or self.indicators
        return {n: self.indicator(n, start=start, end=end) for n in target}

    def latest_per_asset(self, name: str) -> pd.Series:
        df = self.indicator(name)
        if df.empty:
            return pd.Series(dtype=float)
        # 每列最后一个非 NaN
        return df.bfill().iloc[-1].rename("latest")

    @classmethod
    def discover(
        cls,
        base_name: str,
        *,
        matrix_root: str | Path = ".data/matrix",
    ) -> "OTIVView":
        """从 matrix_root 自动发现 base_name 前缀的所有 indicator。"""
        root = Path(matrix_root)
        prefix = f"{base_name}_"
        indicators = []
        for p in root.glob(f"{base_name}_*.parquet"):
            ind = p.stem[len(prefix):]
            if ind:
                indicators.append(ind)
        return cls(base_name, sorted(indicators), matrix_root=root)
