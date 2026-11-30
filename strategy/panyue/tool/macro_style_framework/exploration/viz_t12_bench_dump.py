"""为「跟踪 12 个月 + 按波动收倾斜」策略的可视化补算中证全指全收益的持有期月收益 (与第五十二轮同口径)。

输出 live/rounds/r52/cache/bench_monthly.csv: 信号日 → 次月持有期基准收益 (与 monthly_excess.csv 的对数超额相加即得策略绝对收益)。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/viz_t12_bench_dump.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import style_index_net as SN  # noqa: E402
import style_lib as L  # noqa: E402

SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
P = L.build_cache(); E = L.Engine(P)
BK = SN.style_books(P, E, SRC, STY)
RD = pd.DataFrame({s: BK[s].gross for s in STY}); RD["bench"] = E.bench.reindex(RD.index)
DAYS = RD.index
SIG = DAYS.to_series().groupby(DAYS.to_period("M")).max()
SIG = pd.DatetimeIndex(SIG[SIG.dt.to_period("M") < DAYS[-1].to_period("M")].to_numpy()); POS = DAYS.get_indexer(SIG)
A_ = RD.to_numpy()
out = {}
for k in range(len(SIG) - 1):
    out[SIG[k]] = float(np.prod(1 + A_[POS[k] + 2: POS[k + 1] + 2, 6]) - 1)
OUT = HERE.parent / "live" / "rounds" / "r52" / "cache"; OUT.mkdir(parents=True, exist_ok=True)
pd.Series(out, name="中证全指全收益 次月").to_csv(OUT / "bench_monthly.csv", encoding="utf-8-sig")
print("done", len(out))
