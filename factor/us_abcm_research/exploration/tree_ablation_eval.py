#!/usr/bin/env python3
"""树超参消融评估 (SPEC 0.4.5): 每个变体的短树 / 长树 → 单独用 + 与 weekly raw 固定权重合成, 两域回测。

评估口径与 blend_sweep 一致: 10 组 / 多头 Top20 / 20 日调仓; 全市场对 ^IXIC, S&P 500 (PIT) 对 ^SP500TR。
固定权重点取 0.4.4 平台附近: (0.9, 0.1, 0) 短树 10% · (0.9, 0, 0.1) 长树 10% · (0.85, 0.05, 0.10) · (0.8, 0.1, 0.1)。
另报 S&P 逐年最差超额 (稳定性) 与正年数。

用法: python tree_ablation_eval.py --tags base64,L15,... [--ref xpath]  (ref 为 0.4.4 的 192 特征树, 作对照)
"""

from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import blend_sweep as B  # noqa: E402
import ensemble_group_backtest as E  # noqa: E402
import index_domain_backtest as IDB  # noqa: E402
from gild_vs_fmp_backtest import _wide  # noqa: E402

O = Path("factor/panyue/us_abcm_research/rounds/r3/stage2_tree")
POINTS = [(0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (0.9, 0.1, 0.0), (0.9, 0.0, 0.1), (0.85, 0.05, 0.10), (0.8, 0.1, 0.1)]
NAMES = ["短树单独", "长树单独", "raw.9+短.1", "raw.9+长.1", ".85/.05/.10", ".8/.1/.1"]


def files(tag: str) -> tuple[Path, Path]:
    if tag == "base64":
        return O / "tree_score_all_market_cs_zscore_h20_agg64_h20_L31.parquet", O / "tree_score_all_market_cs_zscore_h20_agg64_long_y1.parquet"
    if tag == "xpath":
        return O / "tree_score_all_market_cs_zscore_h20_xpath_h20_L31.parquet", O / "tree_score_all_market_cs_zscore_h20_xpath_long_y1.parquet"
    if tag == "pooled96":
        return O / "tree_score_all_market_cs_zscore_h20_pooled_h20_L31.parquet", O / "tree_score_all_market_cs_zscore_h20_pooled_long_y1.parquet"
    return O / f"tree_score_all_market_cs_zscore_h20_abl_{tag}_short.parquet", O / f"tree_score_all_market_cs_zscore_h20_abl_{tag}_long.parquet"


def main() -> int:
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tags", required=True, help="逗号分隔变体名; base64 / xpath / pooled96 为内置对照")
    ap.add_argument("--output", default=str(O / "ablation_eval.parquet"))
    a = ap.parse_args()
    import torch

    E.GROUP_COUNT, E.LEG_SIZE = B.N_GROUPS, B.TOP_N
    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
             * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
    raw, _ = E.load_ensemble_scores(); idx = raw.index
    RW = B.rank_pct(raw.reindex(columns=symbols))
    sp_mask, _ = IDB.membership_mask(IDB.sp500_snapshots(), dates, symbols)
    masks = {"all_market": None, "sp500": pd.DataFrame(sp_mask, index=dates, columns=symbols).reindex(index=idx).to_numpy()}
    probe = E.simulate(raw.reindex(columns=symbols), dates, symbols, close, step=B.STEP); ev = probe["ls_nav"].index
    benches = {"all_market": IDB.index_returns("^IXIC", ev)[0], "sp500": IDB.index_returns("^SP500TR", ev)[0]}

    def load(p: Path) -> np.ndarray:
        d = pd.read_parquet(p); d.index = pd.DatetimeIndex(pd.to_datetime(d.index)).normalize()
        return B.rank_pct(d.reindex(index=idx, columns=symbols))

    def yearly_sp(score: np.ndarray) -> pd.Series:
        sc = pd.DataFrame(score, index=idx, columns=symbols).where(masks["sp500"])
        r = E.simulate(sc, dates, symbols, close, step=B.STEP); lr = r["ls_returns"]["long"]
        b = benches["sp500"].reindex(lr.index).fillna(0)
        return pd.Series({y: (1 + g).prod() - 1 - ((1 + b.reindex(g.index)).prod() - 1) for y, g in lr.groupby(lr.index.year)})

    rows = []
    for tag in a.tags.split(","):
        fs, fl = files(tag)
        if not (fs.is_file() and fl.is_file()):
            print(f"  ✗ {tag}: 缺文件 {fs.name if not fs.is_file() else fl.name}"); continue
        S, L = load(fs), load(fl)
        row = {"variant": tag}
        for (w, name) in zip(POINTS, NAMES, strict=True):
            r = B.evaluate(B.blend([RW, S, L], w), idx, dates, symbols, close, masks, benches)
            row[f"{name} 全市场"] = r["all_market"]["excess"] * 100
            row[f"{name} S&P"] = r["sp500"]["excess"] * 100
            if name == "raw.9+长.1":
                y = yearly_sp(B.blend([RW, S, L], w)); row["长.1 S&P最差年"] = y.min() * 100; row["长.1 S&P正年"] = int((y > 0).sum())
        rows.append(row)
        print(f"  {tag:12s} 短独 {row['短树单独 全市场']:+6.1f}/{row['短树单独 S&P']:+5.1f}  长独 {row['长树单独 全市场']:+6.1f}/{row['长树单独 S&P']:+5.1f}  "
              f"| raw.9+短.1 {row['raw.9+短.1 全市场']:+5.1f}/{row['raw.9+短.1 S&P']:+5.1f}  raw.9+长.1 {row['raw.9+长.1 全市场']:+5.1f}/{row['raw.9+长.1 S&P']:+5.1f} "
              f"(最差年 {row['长.1 S&P最差年']:+5.1f}, {row['长.1 S&P正年']}/7)  .85/.05/.10 {row['.85/.05/.10 全市场']:+5.1f}/{row['.85/.05/.10 S&P']:+5.1f}", flush=True)
    df = pd.DataFrame(rows)
    df.to_parquet(a.output)
    print(f"\n写出 {a.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
