#!/usr/bin/env python3
"""把申万 TMT 板块成分 matrix 导出成回测可直接吃的 target-universe-file。

为什么走文件而不是 `--backtest-universe tmt`:
  `quant_core.data.universe` 的池名注册表 (LEGACY_INDEX_ALIASES) 只认指数代码,
  而 TMT 是行业口径的板块聚合、没有对应指数代码。给它加别名属于 quant_core 改动
  (要走 improve + align 两道门), 而回测本身已提供 `--target-universe-file` 这个
  通用入口 —— 数据资产该落 matrix 的已经落了 (gild_cn_eq_stock_universe_1d_sw_tmt_member),
  这里只做「matrix → 回测入参」的一次投影, 不在脚本里私藏成分定义。

输出: 单层交易日索引 × 股票列的 0/1 矩阵, 轴与目标 score 完全对齐
      (run_backtest._load_explicit_target_universe 要求能完整覆盖 score)。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.matrix import MatrixAdapter  # noqa: E402

TMT_MATRIX = "gild_cn_eq_stock_universe_1d_sw_tmt_member"
ROUNDS = ROOT / "factor/panyue/abcm_research/rounds"
# 轴锚定在 r6 分数上; r5/V3 的分数列是它的子集或同集, reindex 后一致
ANCHOR_SCORE = ROUNDS / "r6/factors/ABCM_R6_GROWTH_TILT/score.parquet"
OUT = ROUNDS / "r6/universe/sw_tmt_member.parquet"


def main() -> int:
    if not ANCHOR_SCORE.exists():
        print(f"[FAIL] 锚定分数缺失: {ANCHOR_SCORE}")
        return 1
    score = pd.read_parquet(ANCHOR_SCORE)
    score.index = pd.to_datetime(score.index)

    try:
        m = MatrixAdapter().get_matrix(TMT_MATRIX)
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] {TMT_MATRIX} 不可用: {exc}")
        print("       先跑: .venv/bin/python3 -m quant_core.matrix build "
              f"{TMT_MATRIX}")
        return 1
    if isinstance(m.index, pd.MultiIndex):
        m = m.droplevel("biz_date")
    m.index = pd.to_datetime(m.index)
    m = m[~m.index.duplicated(keep="last")].sort_index()

    missing_dates = score.index.difference(m.index)
    if len(missing_dates):
        print(f"[warn] TMT matrix 缺 {len(missing_dates)} 个 score 日期 "
              f"({missing_dates.min().date()} → {missing_dates.max().date()}); "
              "这些日期将按最近一个已知成分状态前向填充")
        m = m.reindex(index=m.index.union(score.index)).ffill()

    uni = m.reindex(index=score.index, columns=score.columns).fillna(0.0)
    uni = (uni > 0.5).astype("int8")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    uni.to_parquet(OUT)

    n = uni.sum(axis=1)
    have_score = score.notna()
    both = (uni.astype(bool) & have_score).sum(axis=1)
    print(f"[OK] {OUT}")
    print(f"     {uni.shape[0]} 日 × {uni.shape[1]} 股")
    print(f"     池内股票数: 中位 {int(n.median())}, 最小 {int(n.min())}, 最大 {int(n.max())}")
    print(f"     池内且有分数: 中位 {int(both.median())}, 最小 {int(both.min())}")
    print(f"     逐年池内中位数: "
          f"{n.groupby(n.index.year).median().astype(int).to_dict()}")
    if int(both.min()) < 40:
        print("[warn] 某些日子池内可打分股票不足 40 只 —— 20 组分层每组不到 2 只, "
              "分组收益将以噪声为主")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
