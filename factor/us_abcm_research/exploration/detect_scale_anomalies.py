#!/usr/bin/env python3
"""US ABCM S1: 全历史尺度异常探测 (只读, 不改任何 matrix)。

判据 (互相独立, 取并集), 全部基于可证伪的物理量:
  A. implied_shares = market_cap_repaired / nominal_close 的**年内**数量级跳变
     真实公司股本年内变动罕见 >3x; >20x 基本只能是单位/尺度错误或极端稀释。
  B. 复权价尺度: adjusted_close 超过 PRICE_CEIL (BRK-A 除外)
  C. 伪巨头: market_cap_repaired 冲进前 N 名, 且隐含股本 (cap/nominal_close)
     越过 500 亿股的物理上限 —— 真实大盘股即使危机年市值剧烈波动也不会越界
  D. 重复证券线: 同日 (market_cap, nominal_close) 完全相同的 symbol 组
输出: JSON + CSV, 供人工裁决 fix / quarantine / exclude。
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np, pandas as pd
from quant_core.data.adapter import MatrixAdapter

MX_CAP_REP = "fmp_us_acs_mkt_cap_1d_market_cap_repaired"
MX_CAP_RAW = "fmp_us_acs_mkt_cap_1d_market_cap"
MX_NOM_CLOSE = "fmp_us_acs_eod_nominal_1d_close"
MX_ADJ_CLOSE = "fmp_us_acs_eod_1d_close_cash_total_return_adj"
MX_COMMON = "fmp_us_security_static_is_primary_common_non_adr"

PRICE_CEIL = 5000.0
SHARES_JUMP = 20.0
MEGA_RANK = 40
# C 判据改用**隐含股本上限**而非市值跳变: 后者在 2008-09 危机年会误伤真实大盘股
# (BAC/C/AIG/WFC 年内市值真实摆动 >3x, MO 2008 分拆 PMI 同理)。
# implied_shares = market_cap / nominal_close 是物理量: 美股历史最大股本约 160 亿股
# (AAPL), BAC ~100 亿, GE ~90 亿; 取 500 亿股为极宽上限, 越过即市值单位错误。
SHARES_CEIL = 5e10

def wide(f):
    o = f.copy()
    if isinstance(o.index, pd.MultiIndex):
        lvl = "biz_date" if "biz_date" in o.index.names else o.index.names[-1]
        o.index = pd.to_datetime(o.index.get_level_values(lvl))
    else:
        o.index = pd.to_datetime(o.index)
    o.index = o.index.normalize()
    o = o[~o.index.duplicated(keep="last")].sort_index()
    o.columns = o.columns.astype(str)
    return o

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix-root", default=".data/matrix")
    ap.add_argument("--start", default="2006-01-01")
    ap.add_argument("--end", default="2019-12-31")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ad = MatrixAdapter(Path(a.matrix_root))
    print("[detect] 载入 matrix", flush=True)
    cap = wide(ad.get_matrix(MX_CAP_REP, T=a.end)).loc[a.start:a.end]
    nom = wide(ad.get_matrix(MX_NOM_CLOSE, T=a.end)).reindex(index=cap.index)
    adj = wide(ad.get_matrix(MX_ADJ_CLOSE, T=a.end)).reindex(index=cap.index)
    com = wide(ad.get_matrix(MX_COMMON)).iloc[-1]
    syms = cap.columns.intersection(nom.columns).intersection(adj.columns)
    syms = syms.intersection(com.index[com.fillna(0).astype(bool)])
    cap, nom, adj = cap[syms], nom[syms], adj[syms]
    print(f"[detect] 普通股轴 symbols={len(syms)} dates={len(cap)}", flush=True)

    capv, nomv = cap.to_numpy("float64"), nom.to_numpy("float64")
    ok = np.isfinite(capv) & (capv > 0) & np.isfinite(nomv) & (nomv > 0)
    shares = np.where(ok, capv / np.where(nomv > 0, nomv, np.nan), np.nan)
    sh = pd.DataFrame(shares, index=cap.index, columns=syms)
    years = cap.index.year
    rows = []
    for y in sorted(set(years)):
        m = years == y
        blk = sh[m]
        cnt = blk.notna().sum()
        lo, hi = blk.min(), blk.max()
        jump = (hi / lo.replace(0, np.nan)).where(cnt >= 20)
        capmax = cap[m].max()
        shares_max = blk.max()
        rank = capmax.rank(ascending=False)
        pxmax = adj[m].max()
        for s in syms:
            j, shmax = jump.get(s, np.nan), shares_max.get(s, np.nan)
            px, rk = pxmax.get(s, np.nan), rank.get(s, np.nan)
            flags = []
            if np.isfinite(j) and j > SHARES_JUMP: flags.append("A_shares_jump")
            if np.isfinite(px) and px > PRICE_CEIL and s != "BRK-A": flags.append("B_price_scale")
            if np.isfinite(rk) and rk <= MEGA_RANK and np.isfinite(shmax) and shmax > SHARES_CEIL: flags.append("C_fake_mega")
            if flags:
                rows.append({"year": int(y), "symbol": s, "flags": "|".join(flags),
                             "shares_jump": float(j) if np.isfinite(j) else None,
                             "implied_shares_max": float(shmax) if np.isfinite(shmax) else None,
                             "cap_max": float(capmax.get(s, np.nan)),
                             "cap_rank": float(rk) if np.isfinite(rk) else None,
                             "adj_px_max": float(px) if np.isfinite(px) else None})
    det = pd.DataFrame(rows)

    print("[detect] 重复证券线", flush=True)
    dup = {}
    for d in cap.index[::21]:
        k = pd.DataFrame({"cap": cap.loc[d], "px": nom.loc[d]}).dropna()
        k = k[k.cap > 0]
        g = k.groupby(["cap", "px"]).groups
        for key, idx in g.items():
            if len(idx) > 1:
                dup.setdefault(tuple(sorted(map(str, idx))), 0)
                dup[tuple(sorted(map(str, idx)))] += 1
    dup_rows = [{"symbols": "|".join(k), "n_dates": v} for k, v in sorted(dup.items(), key=lambda x: -x[1])]
    dup_syms = sorted({s for k in dup for s in k})

    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    if len(det):
        det.to_csv(out / "scale_anomalies_by_year.csv", index=False)
        per = det.groupby("symbol").agg(years=("year", "nunique"), flags=("flags", lambda x: "|".join(sorted(set("|".join(x).split("|"))))),
                                        cap_max=("cap_max", "max"), px_max=("adj_px_max", "max"),
                                        shares_jump_max=("shares_jump", "max")).sort_values("cap_max", ascending=False)
        per.to_csv(out / "scale_anomalies_by_symbol.csv")
    pd.DataFrame(dup_rows).to_csv(out / "duplicate_lines.csv", index=False)
    summary = {"symbols_scanned": int(len(syms)), "dates": int(len(cap)),
               "anomaly_symbols": int(det["symbol"].nunique()) if len(det) else 0,
               "anomaly_symbol_year_rows": int(len(det)),
               "duplicate_groups": len(dup_rows), "duplicate_symbols": len(dup_syms),
               "duplicate_symbol_list": dup_syms,
               "thresholds": {"price_ceil": PRICE_CEIL, "shares_jump": SHARES_JUMP,
                              "mega_rank": MEGA_RANK, "shares_ceil": SHARES_CEIL}}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "duplicate_symbol_list"}, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
