# -*- coding: utf-8 -*-
"""L3: 风格指数 (REPRO_MANUAL §6)。
- 可选池: 可投按流通市值降序, 累计市值 ≤97.5% + 越过那只。
- 成分: 池内得分最高 n=max(⌊池×10%⌋,20) 只, 同分按代码 (稳定排序)。
- 权重: 流通市值 sqrt 归一; 换仓日收盘买入, 持有期不调权, 后复权收盘算日收益。
- 指数日收益: 换仓日收盘按权重建仓, 次一换仓日收盘换成分。
输出: l3/index_daily.csv (日期 × 六风格日收益, 含基准 000985/h00985), l3/members.csv (每月每风格成分)。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
from data_lib import load_mktinfo, a_share_mask, RAW
L0D = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\l0")
L2D = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\l2")
L3D = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\l3")
L3D.mkdir(parents=True, exist_ok=True)

U = pd.read_parquet(L0D / "univ.parquet")
MV = pd.read_parquet(L0D / "mv_sig.parquet")
cal = pd.read_csv(L0D / "calendar.csv")
codes = list(U.columns)
codes_arr = np.array(codes)

# 日频后复权价 (全 A 网格)
from data_lib import load_mktinfo, a_share_mask
df = load_mktinfo(cols=("TRADE_CODE", "DT", "N_CLOSE", "ADJFACTOR"))
df = df[a_share_mask(df["TRADE_CODE"])]
df["DT"] = df["DT"].astype(str)
df["HFQ"] = df["N_CLOSE"] * df["ADJFACTOR"]
df = df[df["TRADE_CODE"].isin(set(codes))]
days = sorted(df["DT"].unique())
dpos = {d: i for i, d in enumerate(days)}
cidx = {c: k for k, c in enumerate(codes)}
nD, nS = len(days), len(codes)
px = np.full((nD, nS), np.nan, dtype="float32")
di = df["DT"].map(dpos).to_numpy(); ci = df["TRADE_CODE"].map(cidx).to_numpy()
px[di, ci] = df["HFQ"].to_numpy(dtype="float32")
# 前向填充 (停牌日沿用前价; 上市前仍 NaN) — 向量化
pdf = pd.DataFrame(px)
pdf = pdf.ffill()
px = pdf.to_numpy(dtype="float32")
print("价格面板前向填充完成", f"{nD}×{nS}")

# 风格得分
STYLES = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
SCORE = {s: pd.read_parquet(L2D / f"score_{s}.parquet") for s in STYLES}

# 可选池 (每信号月末)
def pool_mask(sig):
    mv = MV.loc[sig]
    inv = U.loc[sig] == 1
    sub = mv[inv]
    sub = sub[sub > 0].sort_values(ascending=False)
    cum = sub.cumsum() / sub.sum()
    thr = sub.cumsum().le(sub.sum() * 0.975)
    # 越过 97.5% 的那只也加入
    over = ~thr
    if over.any():
        first_over = over[over].index[0]
        keep = set(thr[thr].index) | {first_over}
    else:
        keep = set(thr[thr].index)
    m = np.zeros(nS, dtype=bool)
    m[[cidx[c] for c in keep]] = True
    return m

# 每月成分
mem_rows = []
members = {}
for s in U.index:
    pm = pool_mask(s)
    pool_codes = codes_arr[pm]
    n = max(int(len(pool_codes) * 0.10), 20)
    for st in STYLES:
        sc = SCORE[st].loc[s]
        cand = sc.reindex(pool_codes)
        cand = cand.sort_values(ascending=False, kind="stable")  # 同分按代码稳定
        picks = cand.index[:n]
        members[(s, st)] = picks
        mem_rows.append({"sig": s, "style": st, "n_pool": len(pool_codes), "n_pick": len(picks),
                         "codes": ",".join(picks)})
pd.DataFrame(mem_rows).to_csv(L3D / "members.csv", index=False, encoding="utf-8-sig")
print("成分计算完成")

# 指数日收益
sig_list = U.index.tolist()
pos = {s: i for i, s in enumerate(sig_list)}
# 每个风格: 换仓日建仓权重, 持有到下次换仓
idx_ret = {st: np.full(nD, np.nan) for st in STYLES}
for st in STYLES:
    for i in range(len(sig_list) - 1):
        s = sig_list[i]
        picks = members.get((s, st))
        if picks is None or len(picks) == 0:
            continue
        mv = MV.loc[s].reindex(picks)
        mv = mv.fillna(0).clip(lower=0)
        w = mv ** 0.5
        wsum = w.sum()
        if wsum == 0:
            continue
        w = w / wsum
        sel = [cidx[c] for c in picks]
        # 持有区间: 换仓日 entry 起到下次换仓日 entry 之前
        e = dpos[str(cal.loc[pos[s], "entry"])]
        if i + 1 < len(sig_list):
            e2 = dpos[str(cal.loc[pos[sig_list[i + 1]], "entry"])]
        else:
            e2 = nD
        # 每日组合收益: 权重×个股日收益 (价格漂移后权重变化, 用前一日收盘市值权)
        for k in range(e, e2):
            p0 = px[k - 1, sel]; p1 = px[k, sel]
            ok = ~np.isnan(p0) & (p0 > 0) & ~np.isnan(p1)
            if not ok.any():
                continue
            r = np.where(ok, p1 / p0 - 1.0, 0.0)
            # 市值权重 (前一日)
            wv = w.to_numpy()[np.arange(len(sel))]
            wv = np.where(ok, wv * p0, 0.0)
            ws = wv.sum()
            if ws > 0:
                idx_ret[st][k] = (wv * r).sum() / ws
    print("指数", st, "done")

idx = pd.DataFrame(idx_ret, index=pd.Index(days, name="date"))
# 基准
iq = pd.read_parquet(RAW / "index_quote.parquet")
iq["DT"] = iq["DT"].astype(str)
for code, col in (("000985.CSI", "bench_000985"), ("h00985.CSI", "bench_h00985")):
    d = iq[iq["TRADE_CODE"] == code].set_index("DT")["N_CLOSE"]
    r = d.reindex(days).pct_change().rename(col)
    idx[col] = r
idx.to_csv(L3D / "index_daily.csv", encoding="utf-8-sig")
print(idx.notna().sum().to_string())
print("L3 DONE")
