"""宏观量与「风格 × 宏观量」多时滞检验的公共部件 (总课题 SPEC.4.17 的口径)。
从 r9_macro_mapping.py 抽出 (r9 本身是脚本, import 会重跑并覆盖其产物, 所以 r9 保持原样不改); 口径逐项相同:
3 个月超额对宏观量 3 个月变化; 时滞 −6 … +6 个月 (k > 0 = 市场领先); 判「成立」的时点只在 {0, 1, 3, 6};
Newey–West t (5 阶); 前后两段 (2018 年为界, 2018 年才有的序列以 2022 年为界) 同号。只用月频宏观量。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

HERE = Path(__file__).resolve()
A = MatrixAdapter()
KS = [-6, -3, -1, 0, 1, 3, 6]
ALLOW = {0, 1, 3, 6}
E_ = "mkt_cn_macro_edb_"
DY = HERE.parents[5] / ".data" / "cache" / "panyue_macro_datayes"


def load(name):
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()].sort_index()
    return df[~df.index.duplicated(keep="last")]


def mon(s):
    return s.dropna().asfreq("ME")


def fill_jan(s):
    s = mon(s).copy()
    for y in sorted(set(s.index.year)):
        j, f = pd.Timestamp(y, 1, 31), pd.Timestamp(y, 2, 1) + pd.offsets.MonthEnd(0)
        if j in s.index and f in s.index and pd.isna(s[j]) and pd.notna(s[f]):
            s[j] = s[f]
    return s


def ma3(s):
    return s.rolling(3, min_periods=2).mean()


def yoy(s):
    return mon(s).pct_change(12) * 100


def load_ext(group):
    df = load(E_ + group + "_indicator")
    p = DY / f"ext_{group}.parquet"
    if not p.exists():
        return df
    e = pd.read_parquet(p); e.index = pd.to_datetime(e.index)
    out = df.reindex(df.index.union(e.index)).sort_index()
    for col in e.columns:
        if col in out.columns:
            out[col] = out[col].combine_first(e[col])
    return out


def macro_monthly() -> tuple[dict, set]:
    """→ ({键: (月度序列, 中文名)}, 2018 年才有的键)。与 r9 的 MM 同名同算法, 另加住户存款同比。"""
    cred, act, odc = (load_ext(n) for n in ("credit_1m", "activity_1m", "odc_bs_1m"))
    y10 = load("ricequant_cn_macro_yield_1d_tenor")["10Y"].dropna().resample("ME").last() * 100
    shibor = load("ricequant_cn_macro_shibor_1d_tenor")["3M"].dropna().resample("ME").mean()
    gov = pd.read_parquet(DY / "tsf_gov_bond_stock.parquet").iloc[:, 0]
    gov.index = pd.to_datetime(gov.index) + pd.offsets.MonthEnd(0)
    tsf = mon(cred["tsf_stock"]); tsf_unit = 1.0 if tsf.dropna().iloc[-1] < 5000 else 1e-4
    tsf_ex = (tsf * tsf_unit - gov).dropna()
    m1y, m2y, tsfy = mon(cred["m1_yoy"]), mon(cred["m2_yoy"]), mon(cred["tsf_stock_yoy"])
    ta = mon(odc["total_assets"])
    mm = {
        "m1_yoy": (m1y, "M1 同比"), "m1_m2": (m1y - m2y, "M1 减 M2"), "idle_share": (mon(odc["claims_on_nonbank_fin"]) / ta * 100, "资金空转占比"),
        "excess_liq": (m2y - tsfy, "剩余流动性 (M2 减社融)"), "excess_liq2": (m2y - tsf_ex.pct_change(12) * 100, "剩余流动性 (M2 减社融剔除政府债) [通联]"),
        "pmi": (ma3(mon(act["pmi_manufacturing"])), "制造业 PMI (3 月均)"), "shibor3m": (shibor, "3 个月 SHIBOR"), "y10": (y10, "10 年国债收益率"),
        "hh_dep_yoy": (yoy(cred["household_deposits"]), "住户存款同比"), "hh_mlt_yoy": (yoy(cred["household_mlt_loans"]), "居民中长期贷款余额同比"),
    }
    return mm, {"excess_liq2"}


def hac_corr(y, x, lag=5):
    ok = ~(np.isnan(y) | np.isnan(x)); y, x = y[ok], x[ok]; n = len(y)
    if n < 30 or x.std() == 0:
        return np.nan, np.nan, n
    ys, xs = (y - y.mean()) / y.std(), (x - x.mean()) / x.std()
    b = float((xs * ys).mean()); u = xs * (ys - b * xs)
    s = float((u * u).sum())
    for j in range(1, lag + 1):
        s += 2 * (1 - j / (lag + 1)) * float((u[j:] * u[:-j]).sum())
    se = np.sqrt(max(s, 1e-12)) / float((xs * xs).sum())
    return b, b / se, n


def test_pairs(hyp: list, LX: pd.DataFrame, mm: dict, short: set) -> pd.DataFrame:
    """hyp: [(风格列, 逻辑, 宏观键, 预期方向 ±1)]; LX: 风格的月度对数超额 (月末索引)。判定规则同 r9。"""
    Y3 = LX.rolling(3).sum()
    X = pd.DataFrame({k: v[0].reindex(pd.date_range("2008-01-31", "2026-12-31", freq="ME")) for k, v in mm.items()})
    DX = X - X.shift(3)
    rows = []
    for s, logic, key, sgn in hyp:
        y, dx = Y3[s], DX[key]
        split = "2022" if key in short else "2018"
        rec = {"style": s, "logic": logic, "macro": key, "macro_name": mm[key][1], "expect": "+" if sgn > 0 else "−"}
        best, hit, anti = None, False, False
        for k in KS:
            xs = dx.shift(-k).reindex(y.index)
            r, t, n = hac_corr(y.values.astype(float), xs.values.astype(float))
            rec[f"r{k:+d}"], rec[f"t{k:+d}"] = r, t
            if np.isnan(r) or k not in ALLOW:
                continue
            a_, b_ = y.loc[:str(int(split) - 1)], y.loc[split:]
            h1 = hac_corr(a_.values.astype(float), dx.shift(-k).reindex(a_.index).values.astype(float))[0]
            h2 = hac_corr(b_.values.astype(float), dx.shift(-k).reindex(b_.index).values.astype(float))[0]
            same = bool(np.sign(h1) == np.sign(h2) == np.sign(r)) if not (np.isnan(h1) or np.isnan(h2)) else False
            if np.sign(r) == sgn and abs(t) >= 2 and same:
                hit = True
            if np.sign(r) == -sgn and abs(t) >= 2 and same:
                anti = True
            if best is None or r * sgn > best[1] * sgn:
                best = (k, r, t)
        rec["best_k"], rec["best_r"], rec["best_t"] = best if best else (np.nan, np.nan, np.nan)
        rec["verdict"] = "成立" if hit else ("反向" if anti else ("方向一致" if best and np.sign(best[1]) == sgn else "未获支持"))
        rows.append(rec)
    return pd.DataFrame(rows)
