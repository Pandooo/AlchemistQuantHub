"""第十五轮 (SPEC.4.46): 单独加「大市值」风格。增量产物, 不改任何既有产物:
  - rounds/r13/results/style_score_big.parquet   大市值得分 (流通市值越大越高, 股票范围内等权标准化)
  - rounds/r13/results/style_index_ret_daily.csv 原地追加一列 big (得分最高 10%, 流通市值平方根加权; 原有列逐位不动)
冻结样本与延伸样本各跑一次 (延伸样本: STYLE_LIVE=1; 也挂在 live_update.py 的生成链上)。
用法 (项目根目录):
  PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r15_bigcap_style.py
  STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r15_bigcap_style.py"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r13" / "results"
P = L.build_cache()
S = L._standardize(P["D"]["M1"], P["univ"], P["mv"])                      # M1 = Barra 规模暴露; 越大越高
S.astype("float32").to_parquet(OUT / "style_score_big.parquet")
E = L.Engine(P)
big = E.index(E.picks(S), "sqrt_mv").rename("big")

f = OUT / "style_index_ret_daily.csv"
old = pd.read_csv(f, index_col=0, parse_dates=True)
if "big" in old.columns:
    old = old.drop(columns="big")                                          # 幂等: 只重写本列, 其余列不动
assert old.index.equals(big.index), (old.index[[0, -1]], big.index[[0, -1]])
new = old.copy()
cols = [c for c in new.columns if c != "bench"] + ["big", "bench"]
new["big"] = big.values
new = new[cols]
tmp = f.with_suffix(".csv.tmp")
new.to_csv(tmp, encoding="utf-8")
chk = pd.read_csv(tmp, index_col=0, parse_dates=True)
for c in old.columns:                                                      # 原有列逐位不动
    assert np.array_equal(chk[c].values, old[c].values, equal_nan=True) or np.allclose(chk[c].values, old[c].values, rtol=0, atol=1e-15, equal_nan=True), c
os.replace(tmp, f)
lx = np.log1p(new[["big", "micro", "lvd"]]).sub(np.log1p(new["bench"]), axis=0)
m = lx.groupby(pd.Grouper(freq="ME")).sum()
n_pick = np.mean([len(p) for p in E.picks(S)])
print(f"{'延伸' if L.LIVE else '冻结'}样本: {new.index[0].date()} ~ {new.index[-1].date()}, 每期成分约 {n_pick:.0f} 只; "
      f"大市值年化超额 {m['big'].mean() * 1200:.2f}%, 与小微月超额相关 {m['big'].corr(m['micro']):.3f}, 与低波红利 {m['big'].corr(m['lvd']):.3f}")
print("DONE")
