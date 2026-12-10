"""r17a (SPEC.4.32 之一): 全部在库因子按月滚动的风格标签, 重做到 7 月底。
先从因子月末排序分位缓存算每个因子在全市场的月度秩相关与头尾 10% 超额, 在冻结窗口内与第三轮的缓存核对; 再按 SPEC.4.20 的算法滚动打标。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r17a_rolling_labels.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, EL, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r17" / "results"
OUT.mkdir(parents=True, exist_ok=True)
FROZEN = Path(__file__).resolve().parents[1] / "rounds"
C = PL.Ctx(); FA = EL.Factors()
TS, TR = RL.cut_index(C.sig)
sig = C.sig
print(f"信号月末 {TS} 个 (至 {sig[TS - 1].date()}); 已实现持有期 {TR} 期 (最后一期了结于 {C.exit[TR - 1].date()})", flush=True)
assert FA.T == C.T and FA.n == C.n

IC, TOP, BOT = RL.factor_monthly(C, FA, TR)
SX = RL.style_hold_excess(C, TR)
np.savez_compressed(OUT / "factor_monthly.npz", IC=IC, TOP=TOP, BOT=BOT, SX=SX, codes=FA.codes.astype(str), sig=np.array([str(d.date()) for d in sig]))

# 与第三轮缓存 (按原始得分算, 冻结 198 期) 核对
fm = pd.read_parquet(FROZEN / "r3" / "results" / "factor_monthly.parquet")
chk = {}
pos = {c: i for i, c in enumerate(FA.codes)}
for col, A in (("ic", IC), ("top_ex", TOP), ("bot_ex", BOT)):
    W = fm.pivot(index="date", columns="code", values=col)
    W = W.reindex(index=sig[:198])
    cs = []
    for c in W.columns:
        if c not in pos:
            continue
        a, b = A[pos[c], :198], W[c].values
        ok = ~np.isnan(a) & ~np.isnan(b)
        if ok.sum() >= 36:
            cs.append(np.corrcoef(a[ok], b[ok])[0, 1])
    cs = np.array(cs)
    chk[col] = {"因子数": int(len(cs)), "逐因子序列相关的中位数": float(np.median(cs)), "5% 分位": float(np.quantile(cs, 0.05)), "最低": float(cs.min())}
print("与第三轮缓存核对:", json.dumps(chk, ensure_ascii=False), flush=True)
assert all(v["逐因子序列相关的中位数"] >= 0.99 for v in chk.values()), "与第三轮缓存不一致, 先排查"

LAB = RL.rolling_labels(IC, TOP, BOT, SX, TS)
np.savez_compressed(OUT / "rolling_labels.npz", **LAB)
# 长表: 每个因子 × 每个月的标签
rows = []
name = {k: CN[s] for k, s in enumerate(STY)} | {-1: "残差型", -9: "数据不足"}
for t in range(RL.T0, TS):
    d = pd.DataFrame({"date": sig[t], "code": FA.codes, "标签": [name[int(x)] for x in LAB["lab"][t]], "标签方向": LAB["sgn"][t].astype(int), "因子方向": LAB["dir"][t].astype(int), "解释比例": LAB["R2"][t].round(4)})
    for k, s in enumerate(STY):
        d[f"系数_{CN[s]}"] = LAB["B"][t][:, k].round(4)
    rows.append(d)
LT = pd.concat(rows, ignore_index=True)
LT.to_parquet(OUT / "factor_style_labels_monthly.parquet")
cur = LT[LT["date"] == sig[TS - 1]].merge(FA.meta[["code", "category", "origin", "model_type"]], on="code", how="left")
cur.to_csv(OUT / "factor_style_labels_latest.csv", index=False, encoding="utf-8")

# 标签稳定性 (带方向一致率) 与分布
enc = np.where(LAB["lab"] >= 0, LAB["lab"] * 2 + (LAB["sgn"] > 0), LAB["lab"])
agree = {}
for h in (1, 12):
    a_, l_ = [], []
    for t in range(RL.T0, TS - h):
        m = (enc[t] > -9) & (enc[t + h] > -9)
        if m.sum() < 50:
            continue
        x, z = enc[t][m], enc[t + h][m]
        a_.append((x == z).mean())
        px, pz = pd.Series(x).value_counts(normalize=True), pd.Series(z).value_counts(normalize=True)
        l_.append(sum(px.get(k, 0) * pz.get(k, 0) for k in set(px.index) | set(pz.index)))
    agree[f"{h} 个月后"] = {"一致率": float(np.mean(a_)), "纯运气": float(np.mean(l_))}
cnt = pd.DataFrame({name[k]: (LAB["lab"][RL.T0:TS] == k).sum(axis=1) for k in (*range(len(STY)), -1, -9)}, index=sig[RL.T0:TS])
cnt.to_csv(OUT / "label_counts_by_month.csv", encoding="utf-8")
signed_now = {f"{CN[STY[k]]}{'正向' if p else '反向'}": int(((LAB["lab"][TS - 1] == k) & ((LAB["sgn"][TS - 1] > 0) == bool(p))).sum()) for k in range(len(STY)) for p in (1, 0)} | {
    "残差型": int((LAB["lab"][TS - 1] == -1).sum()), "数据不足": int((LAB["lab"][TS - 1] == -9).sum())}
summ = {"sig_last": str(sig[TS - 1].date()), "n_sig": TS, "n_realized": TR, "check_vs_r3": chk, "agree": agree, "latest_counts": signed_now,
        "r2_median_latest": float(np.nanmedian(LAB["R2"][TS - 1])), "factors_with_value_last2": {str(sig[t].date()): int((~np.isnan(np.asarray(FA.R[:, t], dtype=np.float32))).any(axis=1).sum()) for t in (TS - 2, TS - 1)}}
(OUT / "r17a_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
COL = PL.COL | {"残差型": "#c9cdd2"}
fig, ax = plt.subplots(figsize=(13, 5.2))
cols = [CN[s] for s in STY] + ["残差型"]
ax.stackplot(cnt.index, [cnt[c].values for c in cols], labels=cols, colors=[PL.COL[s] for s in STY] + ["#c9cdd2"], alpha=0.9)
ax.set_title(f"603 个在库因子按月滚动的风格标签: 各标签的因子个数 (60 个月窗口, 只用已走完的持有期; 至 {sig[TS - 1].date()})", loc="left", fontsize=12.5)
ax.legend(ncol=6, frameon=False, loc="upper left", fontsize=10); ax.grid(alpha=0.25); ax.set_ylabel("因子个数")
fig.tight_layout(); fig.savefig(OUT / "label_counts.png", dpi=110)
print(json.dumps(summ, ensure_ascii=False, indent=1))
print(cnt.iloc[[0, len(cnt) // 2, -2, -1]].to_string())
print("DONE")
