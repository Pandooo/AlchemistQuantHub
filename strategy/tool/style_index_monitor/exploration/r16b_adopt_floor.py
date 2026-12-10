"""第十六轮之二 (SPEC.4.49): 以加规模下限的风格指数替换现行风格指数文件 rounds/r13/results/style_index_ret_daily.csv (冻结与延伸各一份)。
用现行引擎 (style_lib.Engine 已默认加可选池) 重建六条指数, 与第十六轮产物 style_index_ret_daily_floor.csv 逐位核对后, 先写临时文件再替换。
替换前的文件已备份在 logs/runs/backup_before_size_floor_20261125/。
用法 (项目根目录):
  PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r16b_adopt_floor.py
  STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r16b_adopt_floor.py"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

assert L.POOL_COVER == 0.975, L.POOL_COVER
P = L.build_cache(); sig, cols = P["sig"], P["cols"]
S, _ = N.five_style(P)
S["big"] = pd.read_parquet(N.R13 / "style_score_big.parquet").reindex(index=sig, columns=cols)
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
E = L.Engine(P)
NEW = pd.DataFrame({s: E.index(E.picks(S[s])) for s in STY}).assign(bench=E.bench)
ref = pd.read_csv(L.PROJ / "rounds" / "r16" / "results" / "style_index_ret_daily_floor.csv", index_col=0, parse_dates=True)
assert list(ref.columns) == list(NEW.columns) and ref.index.equals(NEW.index)
d = float((ref[STY] - NEW[STY]).abs().max().max()); print(f"{'延伸' if L.LIVE else '冻结'}样本: 六条风格指数与第十六轮产物的最大差 {d:.1e}")
assert d < 1e-12, d
f = N.R13 / "style_index_ret_daily.csv"
old = pd.read_csv(f, index_col=0, parse_dates=True)
assert list(old.columns) == list(NEW.columns) and old.index.equals(NEW.index), (old.columns, NEW.columns)
db = float((old["bench"] - NEW["bench"]).abs().max()); assert db < 1e-8, db      # 基准与下限无关: 沿用旧文件的基准列 (重算有 1e-9 量级的浮点差)
NEW["bench"] = old["bench"].values
tmp = f.with_suffix(".csv.tmp"); NEW.to_csv(tmp, encoding="utf-8")
chk = pd.read_csv(tmp, index_col=0, parse_dates=True); assert float((chk - NEW).abs().max().max()) < 1e-15
os.replace(tmp, f)
ch = {s: float((old[s] - NEW[s]).abs().max()) for s in STY}
print("已替换", f, "| 各列与旧文件的最大日收益差:", {k: round(v, 4) for k, v in ch.items()})
print("DONE")
