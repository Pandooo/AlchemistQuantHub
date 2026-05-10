"""NavFrame — 策略净值 + 派生指标 (cum_return / drawdown / sharpe / calmar)。"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd


@dataclass
class NavFrame:
    """date → nav 的 Series + 派生指标。"""

    nav: pd.Series  # 累计净值 (起点 1.0)
    benchmark_nav: pd.Series | None = None
    annualizer: int = 252

    @property
    def returns(self) -> pd.Series:
        return self.nav.pct_change().fillna(0.0)

    @property
    def cum_return(self) -> float:
        if not len(self.nav):
            return 0.0
        return float(self.nav.iloc[-1] / self.nav.iloc[0] - 1)

    @property
    def annualized_return(self) -> float:
        n = len(self.nav)
        if n < 2:
            return 0.0
        return float((1 + self.cum_return) ** (self.annualizer / max(n - 1, 1)) - 1)

    @property
    def annualized_vol(self) -> float:
        rets = self.returns.iloc[1:]
        if len(rets) < 2:
            return 0.0
        return float(rets.std(ddof=1) * math.sqrt(self.annualizer))

    @property
    def sharpe(self) -> float:
        vol = self.annualized_vol
        if vol == 0:
            return 0.0
        return self.annualized_return / vol

    @property
    def drawdown(self) -> pd.Series:
        running_max = self.nav.cummax()
        return self.nav / running_max - 1

    @property
    def max_drawdown(self) -> float:
        return float(self.drawdown.min()) if len(self.nav) else 0.0

    @property
    def calmar(self) -> float:
        mdd = abs(self.max_drawdown)
        if mdd < 1e-12:
            return float("inf") if self.annualized_return > 0 else 0.0
        return self.annualized_return / mdd

    def summary(self) -> dict[str, float]:
        return {
            "cum_return": self.cum_return,
            "annualized_return": self.annualized_return,
            "annualized_vol": self.annualized_vol,
            "sharpe": self.sharpe,
            "max_drawdown": self.max_drawdown,
            "calmar": self.calmar,
        }

    @classmethod
    def from_returns(
        cls,
        returns: pd.Series,
        *,
        benchmark: pd.Series | None = None,
        annualizer: int = 252,
    ) -> "NavFrame":
        rets = returns.fillna(0.0)
        nav = (1 + rets).cumprod()
        bench_nav = None
        if benchmark is not None:
            bench_nav = (1 + benchmark.fillna(0.0)).cumprod()
        return cls(nav=nav, benchmark_nav=bench_nav, annualizer=annualizer)
