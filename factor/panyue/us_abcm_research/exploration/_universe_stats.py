#!/usr/bin/env python3
"""统计当前 universe 口径下逐年标的样本量 (只读 pack, 不重算)。

口径 = pack.identity_support, 已包含:
  当前普通股非 ADR + listed/delisted 支持区间 + 253 排除清单
  + SPEC 0.3.32 S2 门 (nominal close > $5 且 market_cap > $2亿), 逐日施加。
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd, torch

pk = sys.argv[1] if len(sys.argv) > 1 else (
    "factor/panyue/us_abcm_research/rounds/r3/cache/h10_ablation_v0333"
    "/lookback_30/pack_us_abcm_daily_r3_ohlcv_ohlc4_ex_atri.pt")
p = torch.load(pk, map_location="cpu", weights_only=False)
dates = pd.DatetimeIndex(pd.to_datetime(p["dates"])).normalize()
sup = np.asarray(p["identity_support"], dtype=bool)
mask = np.asarray(p["base_train_mask"], dtype=bool)
print(f"pack: {sup.shape[0]} 日 x {sup.shape[1]} symbol   symbols_total={len(p['symbols'])}")
rows = []
for y in sorted(set(dates.year)):
    m = dates.year == y
    d = sup[m]                       # 逐日 universe
    t = mask[m]                      # 可训练 (再叠 KNN/特征可用)
    per_day = d.sum(axis=1)
    rows.append({
        "年": y, "交易日": int(m.sum()),
        "日均标的": round(float(per_day.mean()), 1),
        "最少": int(per_day.min()), "最多": int(per_day.max()),
        "全年出现过": int((d.any(axis=0)).sum()),
        "全年始终在池": int((d.all(axis=0)).sum()),
        "可训练日均": round(float(t.sum(axis=1).mean()), 1),
        "股票-日": int(d.sum()),
    })
df = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(df.to_string(index=False))
print(f"\n合计股票-日 = {df['股票-日'].sum():,}")
