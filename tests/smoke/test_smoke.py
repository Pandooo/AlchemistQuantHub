"""工作区冒烟: 本地 matrix 镜像 → demo 因子 (MOM20) → IC 输出。

研究员 onboarding 的最后一关 (aqh smoke), 验证全链路:
matrix 镜像可读 → quant_core FactorRunner 可跑 → IC 评价可算。
依赖 `aqh data pull --core` 已拉取核心 matrix; 镜像缺失时 skip (不算失败)。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"

_missing = [n for n in (CLOSE, ADJ) if not (ROOT / ".data" / "matrix" / f"{n}.parquet").exists()]
pytestmark = pytest.mark.skipif(
    bool(_missing), reason=f"核心 matrix 镜像缺失 {_missing} — 先跑 aqh data pull --core"
)


def _demo_factor():
    from quant_core.factor import BaseFactor, Dependency

    class SmokeMom20(BaseFactor):
        """20 日动量 (复权), 工作区冒烟专用。"""

        factor_code = "SMOKE_MOM20"
        factor_name = "冒烟动量20"
        author = "smoke"
        version = "0.0.1"
        category = "other"
        market = "CN_STOCK"
        frequency = "D"
        origin = "self_built"
        description = "adj_close.pct_change(20) 冒烟因子, 不入库"
        dependencies = (Dependency(CLOSE, window=21), Dependency(ADJ, window=21))

        def calc(self, data: dict) -> pd.Series:
            adj_close = data[CLOSE] * data[ADJ]
            sig = adj_close.iloc[-1] / adj_close.iloc[0] - 1.0
            sig.name = self.factor_code
            return sig

    return SmokeMom20


def test_smoke_matrix_to_ic(tmp_path):
    from quant_core.data.adapter import MatrixAdapter
    from quant_core.factor import FactorRunner

    adapter = MatrixAdapter()
    close = adapter.get_matrix(CLOSE, warn_stale=False)
    assert not close.empty, "close matrix 为空"
    dates = close.index[-30:]
    start, end = str(dates[0].date()), str(dates[-1].date())
    print(f"\n[smoke] matrix OK: close {close.shape}, 评测区间 {start} ~ {end}")

    runner = FactorRunner(close_field=CLOSE, adj_factor_field=ADJ)
    result = runner.run(
        factor=_demo_factor(),
        start=start,
        end=end,
        save_cache=False,
    )
    score = result.factor_values
    assert not score.empty, "因子值为空"
    coverage = float(score.notna().mean(axis=1).mean())
    assert coverage > 0.3, f"覆盖率过低: {coverage:.2%}"
    print(f"[smoke] factor OK: score {score.shape}, 覆盖率 {coverage:.1%}")

    # IC: score 与 5 日 forward return 的截面 spearman (内联评价, 不依赖 backtest 管线)
    adj = adapter.get_matrix(ADJ, warn_stale=False)
    adj_close = (close * adj).reindex(columns=score.columns)
    fwd = adj_close.shift(-5) / adj_close - 1.0
    ics = []
    for dt in score.index[:-5]:
        s, f = score.loc[dt], fwd.loc[dt]
        pair = pd.concat([s, f], axis=1).dropna()
        if len(pair) > 100:
            ics.append(pair.iloc[:, 0].corr(pair.iloc[:, 1], method="spearman"))
    assert ics, "无可计算 IC 的截面"
    ic_mean = float(pd.Series(ics).mean())
    assert pd.notna(ic_mean), "IC 均值为 NaN"
    print(f"[smoke] IC OK: {len(ics)} 个截面, ic_mean={ic_mean:+.4f} → 全链路打通 ✅")
