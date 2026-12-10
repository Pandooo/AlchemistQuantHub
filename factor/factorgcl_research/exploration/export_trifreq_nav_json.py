#!/usr/bin/env python3
"""导出 r5_trifreq 云端回测净值曲线（紧凑 JSON，用于交互式可视化看板）。"""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path("/lakebase/panyue/workspace/aqh/factor/panyue/factorgcl_research/rounds/r5_trifreq/eval")
BT_DIR = ROOT / "bt"
OUT_PATH = ROOT / "trifreq_nav_cloud.json"

MODES = ["p21", "mef", "rl2"]
POOLS = ["all_market", "hs300", "csi500", "csi1000"]
MODELS = [
    "quad_p20",
    "trifreq_p20",
    "trifreq_mix_ap20",
    "trifreq_a20",
    "w5_l30__p20",
    "d1_l60__p20",
    "m30_l480__p20",
]


def _round_list(arr: np.ndarray, ndigits: int = 4) -> list[float]:
    return [round(float(x), ndigits) if np.isfinite(x) else 1.0 for x in arr]


def main() -> None:
    report = json.loads((ROOT / "r5_trifreq_gild_report.json").read_text())
    out: dict = {
        "modes": MODES,
        "pools": POOLS,
        "models": MODELS,
        "dates": {},
        "series": {},
        "metrics": {},
        "ic_ir_summary": report.get("ic_ir_summary", {}),
        "yearly_rankic_20d": report.get("yearly_rankic_20d", {}),
    }

    for mode in MODES:
        out["dates"][mode] = {}
        out["series"][mode] = {}
        out["metrics"][mode] = {}
        bt_mode_report = report.get("backtest", {}).get(mode, {})
        for pool in POOLS:
            out["series"][mode][pool] = {}
            out["metrics"][mode][pool] = {}
            ref_dates: list[str] | None = None
            for model in MODELS:
                p = BT_DIR / mode / pool / model / "long_nav.parquet"
                if not p.exists():
                    continue
                df = pd.read_parquet(p)
                df = df.sort_index()
                dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in df.index]
                if ref_dates is None:
                    ref_dates = dates
                    out["dates"][mode][pool] = ref_dates
                elif dates != ref_dates:
                    df = df.reindex(pd.to_datetime(ref_dates)).ffill().bfill()

                t30 = df["top30_relative_nav"].to_numpy(dtype=float)
                g10 = df["group_top_relative_nav"].to_numpy(dtype=float)
                # 归一化到起点=1.0
                if np.isfinite(t30[0]) and t30[0] > 0:
                    t30 = t30 / t30[0]
                if np.isfinite(g10[0]) and g10[0] > 0:
                    g10 = g10 / g10[0]

                out["series"][mode][pool][model] = {
                    "top30": _round_list(t30, 4),
                    "g10": _round_list(g10, 4),
                }
                if model in bt_mode_report.get(pool, {}):
                    out["metrics"][mode][pool][model] = bt_mode_report[pool][model]

    OUT_PATH.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(f"WROTE {OUT_PATH} ({OUT_PATH.stat().st_size / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
