"""grid_search.py — 两仪四象 N1/N2 参数网格搜索 (SPEC §3.1)

对每个宽基 ETF × 网格 (N1∈{8,10,12,15,20} × N2∈{10,15,20,25}) 跑多/平长头回测
(同一 RQAlphaPlusRunner 引擎, P13 单边千1.5), 收集:
  - 策略全期: 年化 / 夏普 / 最大回撤 / 卡玛 / 翻向次数
  - 超额买入持有: 年化超额 + 超额收益序列夏普 (Memmel 口径前置量)
  - 样本内/外稳健性: train 2015-2021 / test 2022-2025 (中证1000 自上市起)

目的: 不取单点峰值, 定位夏普/卡玛在网格上连成片的稳健高地 (经验 backtest_metric_rigor).
研究脚本 (非标准产物); 定版参数后回填 strategy.py, 再走标准 backtest。

用法: .venv/bin/python3 strategy/panyue/timing/liangyi_sixiang_cta/exploration/grid_search.py
输出: exploration/grid_results/{ETF}_grid.csv + 控制台稳健高地摘要
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from quant_core.data.matrix import MatrixAdapter  # noqa: E402
from quant_core.strategy import BacktestConstraints, StrategyRunner  # noqa: E402
from quant_core.strategy import StrategyBase  # noqa: E402
from strategy import _LiangyiSixiangMixin  # noqa: E402

CLOSE_MATRIX = "ricequant_cn_etf_quote_1d_close"
START = "2015-01-01"
END = "2025-12-31"
SPLIT = "2022-01-01"          # train < SPLIT <= test
N1_GRID = [8, 10, 12, 15, 20]
N2_GRID = [10, 15, 20, 25]
ETFS = {"HS300": "510300.XSHG", "CSI500": "510500.XSHG", "CSI1000": "512100.XSHG"}
TRADING_DAYS = 252
COST_RT = 0.003              # 一次完整调仓 round-trip 成本 (单边千1.5 ×2)

OUT = Path(__file__).resolve().parent / "grid_results"
OUT.mkdir(exist_ok=True)


def _ann_sharpe_mdd(daily_ret: pd.Series) -> tuple[float, float, float, float]:
    """从日收益序列算 年化 / 夏普 / 最大回撤(负) / 卡玛."""
    daily_ret = daily_ret.dropna()
    if len(daily_ret) < 20:
        return float("nan"), float("nan"), float("nan"), float("nan")
    nav = (1 + daily_ret).cumprod()
    n = len(daily_ret)
    ann = nav.iloc[-1] ** (TRADING_DAYS / n) - 1
    vol = daily_ret.std() * np.sqrt(TRADING_DAYS)
    sharpe = (daily_ret.mean() * TRADING_DAYS) / vol if vol > 1e-12 else float("nan")
    mdd = (nav / nav.cummax() - 1).min()
    calmar = ann / abs(mdd) if mdd < -1e-9 else float("nan")
    return ann, sharpe, mdd, calmar


def main() -> None:
    ma = MatrixAdapter(str(ROOT / ".data/matrix"))
    close_panel = ma.load_panel(CLOSE_MATRIX)
    runner = StrategyRunner()
    stock_fields = {"close": CLOSE_MATRIX, "volume": "ricequant_cn_etf_quote_1d_volume"}

    for tag, obid in ETFS.items():
        bh_close = close_panel[obid].dropna()
        bh_ret_full = bh_close.pct_change()
        rows = []
        for n1 in N1_GRID:
            for n2 in N2_GRID:
                cls = type(
                    f"G_{tag}_{n1}_{n2}",
                    (_LiangyiSixiangMixin, StrategyBase),
                    {
                        "strategy_code": f"LIANGYI_{tag}_N{n1}_N{n2}",
                        "strategy_name": f"两仪四象·{tag}·N1={n1}N2={n2}",
                        "description": f"grid {tag} N1={n1} N2={n2}",
                        "OBID": obid,
                        "N1": n1,
                        "N2": n2,
                    },
                )
                res = runner.run(
                    cls, start_date=START, end_date=END, initial_cash=1_000_000,
                    benchmark=None, universe=[obid], stock_fields=stock_fields,
                    constraints=BacktestConstraints.optimistic(),
                    matrix_root=str(ROOT / ".data/matrix"), log_level="error",
                )
                nav = res.nav.nav.copy()
                nav.index = pd.to_datetime(nav.index)
                sret = nav.pct_change()
                # 策略全期/样本内/外
                a, sh, mdd, cal = _ann_sharpe_mdd(sret)
                a_tr, sh_tr, _, cal_tr = _ann_sharpe_mdd(sret[sret.index < SPLIT])
                a_te, sh_te, _, cal_te = _ann_sharpe_mdd(sret[sret.index >= SPLIT])
                # 超额 (vs 买入持有, 同区间对齐)
                bh = bh_ret_full.reindex(sret.index)
                exc = (sret - bh).dropna()
                ann_strat, *_ = _ann_sharpe_mdd(sret)
                ann_bh, sh_bh, mdd_bh, _ = _ann_sharpe_mdd(bh.dropna())
                exc_sharpe = (exc.mean() * TRADING_DAYS) / (exc.std() * np.sqrt(TRADING_DAYS)) \
                    if exc.std() > 1e-12 else float("nan")
                trades = len(res.trades)
                rows.append({
                    "N1": n1, "N2": n2,
                    "ann": round(a, 4), "sharpe": round(sh, 3), "mdd": round(mdd, 3),
                    "calmar": round(cal, 3) if cal == cal else np.nan,
                    "ann_bh": round(ann_bh, 4), "sharpe_bh": round(sh_bh, 3),
                    "excess_ann": round(a - ann_bh, 4), "excess_sharpe": round(exc_sharpe, 3),
                    "sh_train": round(sh_tr, 3), "sh_test": round(sh_te, 3),
                    "trades": trades, "flips_yr": round(trades / (len(sret) / TRADING_DAYS), 1),
                })
                print(f"{tag} N1={n1:2d} N2={n2:2d} | ann={a:+.1%} sh={sh:+.2f} mdd={mdd:.1%} "
                      f"exANN={a-ann_bh:+.1%} exSH={exc_sharpe:+.2f} sh_tr={sh_tr:+.2f} sh_te={sh_te:+.2f} tr={trades}")
        df = pd.DataFrame(rows)
        df.to_csv(OUT / f"{tag}_grid.csv", index=False)
        # 稳健高地: excess_sharpe 同时 train/test 夏普为正的格子
        robust = df[(df.excess_sharpe > 0) & (df.sh_train > 0) & (df.sh_test > 0)]
        print(f"\n=== {tag} 买入持有: ann={ann_bh:+.1%} sharpe={sh_bh:+.2f} ===")
        print(f"=== {tag} 稳健格 (超额夏普>0 且 样本内外夏普均>0): {len(robust)}/{len(df)} ===")
        if len(robust):
            print(robust.sort_values("excess_sharpe", ascending=False)
                  [["N1", "N2", "ann", "sharpe", "excess_ann", "excess_sharpe", "sh_train", "sh_test", "flips_yr"]]
                  .head(8).to_string(index=False))
        else:
            best = df.sort_values("excess_sharpe", ascending=False).head(5)
            print("(无稳健格 — 该 ETF 上趋势择时未稳定跑赢买入持有; 最佳5格供参考:)")
            print(best[["N1", "N2", "ann", "sharpe", "excess_ann", "excess_sharpe", "sh_train", "sh_test", "flips_yr"]]
                  .to_string(index=False))
        print()


if __name__ == "__main__":
    main()
