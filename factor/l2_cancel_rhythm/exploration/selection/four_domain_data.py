"""三域对照导出: 三轮网格 1264 因子 × {全市场, 沪深300, 中证1000} 的回测指标 → CSV/JSON。
复用 vg_data.read() (多空价差/单调性/多头相对年化的口径与三轮报告完全一致); 域→轮次按因子前缀分派。
"""
import os, sys, re, json, pathlib
os.environ.setdefault("VG_GRID", "c5")
sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
import pandas as pd, numpy as np
from vg_data import read
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds")
# 2026-09-20 用户裁定: 中证2000 不跑 (与中证1000 特征差别不大), 三域对照
DOMS = {"全市场": {"L2C3_VG_": "r55", "L2C4_": "r57", "L2C5_": "r59"},
        "沪深300": {"L2C3_VG_": "r56", "L2C4_": "r58", "L2C5_": "r60"},
        "中证1000": {"*": "r61"}}
PREF = ("L2C3_VG_", "L2C4_", "L2C5_")
src = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor.py").read_text()
NAMES = dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', src))
codes = sorted(d.name for d in (FD / "r61" / "factors").iterdir() if d.is_dir() and d.name.startswith("L2C"))
print(f"因子 {len(codes)}, 有中文名 {sum(c in NAMES for c in codes)}")
def rd(code):
    for p in PREF:
        if code.startswith(p): return p
    return None
rows = []
for i, c in enumerate(codes, 1):
    p = rd(c); r = {"code": c, "round": {"L2C3_VG_": "第三轮", "L2C4_": "第四轮", "L2C5_": "第五轮"}[p], "name": NAMES.get(c, c)}
    for dom, mp in DOMS.items():
        rnd = mp.get(p) or mp.get("*")
        d = FD / rnd / "factors" / c
        rec = read(d, series=False, dom_label=dom)
        for k in ("ls", "ann_rel", "ic", "ic_win", "mono", "mdd_abs", "cov", "sparse", "nobt"):
            r[f"{dom}|{k}"] = rec.get(k)
    rows.append(r)
    if i % 200 == 0: print(f"  {i}/{len(codes)}", flush=True)
df = pd.DataFrame(rows)
df.to_csv("logs/runs/four_domain.csv", index=False)
json.dump(rows, open("logs/runs/four_domain.json", "w"), ensure_ascii=False)
print(f"写 four_domain.csv/json: {df.shape}")
for dom in DOMS:
    ok = df[f"{dom}|ls"].notna().sum(); sp = df[f"{dom}|sparse"].sum()
    print(f"  {dom}: 有多空价差 {ok} · 样本过稀 {sp}")
