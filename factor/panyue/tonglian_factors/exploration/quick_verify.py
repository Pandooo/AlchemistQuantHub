"""快速验证 (SPEC §4.4 口径消融): 月末样本上比较各口径的截面秩相关与月度 Rank IC。

只读本地第一层 (正式格子表 + 研究用主动/被动拆分表), 不读 NAS。月度 IC 口径:
信号日 T = 月末最后一个交易日, 收益 = T+1 收盘 → 下一个信号日的 T+1 收盘 (米筐后复权收盘), 全市场 (有因子值且有收益的股票)。
这是口径之间的相对比较, 不替代平台回测 (平台另有 ST / 停牌 / 涨跌停剔除)。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/quick_verify.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
L1 = ROOT / ".data/raw/derived/cn_eq_stock_l2_tail_small_order"
AG = ROOT / ".data/tmp/l2tail_aggr"
OUT = Path(__file__).resolve().parents[1] / "rounds" / "quick_verify"

# 口径: (因子, 口径名) → (表, 方向, 小单条件, 额外条件, 分子条件, 计数列)
SMALL = "szb IN (0,1)"
VARIANTS = {
    "LCVOLES1": {"dir": -1, "side": 1, "hit": "prel = -1", "rows": [
        ("A 主口径", "l1", SMALL, "TRUE", "n"),
        ("①B 单笔成交<2万", "l1", "tsm = 1", "TRUE", "n"),
        ("① 委托<1万", "l1", "szb = 0", "TRUE", "n"),
        ("① 委托<5万", "l1", "szb IN (0,1,2)", "TRUE", "n"),
        ("②B 只算主动方", "ag", SMALL, "aggr = 1", "n"),
        ("② 只算被动方", "ag", SMALL, "aggr = 0", "n"),
        ("③B 不含收盘集合竞价", "l1", SMALL, "prel <> 2", "n"),
        ("⑤B 按委托数", "l1", SMALL, "TRUE", "n_ord")]},
    "HCVOLES2": {"dir": 1, "side": 0, "hit": "prel = 1", "rows": [
        ("A 主口径", "l1", SMALL, "TRUE", "n"),
        ("①B 单笔成交<2万", "l1", "tsm = 1", "TRUE", "n"),
        ("① 委托<1万", "l1", "szb = 0", "TRUE", "n"),
        ("① 委托<5万", "l1", "szb IN (0,1,2)", "TRUE", "n"),
        ("②B 只算主动方", "ag", SMALL, "aggr = 1", "n"),
        ("② 只算被动方", "ag", SMALL, "aggr = 0", "n"),
        ("③B 不含收盘集合竞价", "l1", SMALL, "prel <> 2", "n"),
        ("⑤B 按委托数", "l1", SMALL, "TRUE", "n_ord")]},
}


def _glob(kind: str) -> str:
    return f"{L1}/*.parquet" if kind == "l1" else f"{AG}/*.parquet"


def ratio_variant(con, kind, side, small, extra, hit, cnt) -> pd.DataFrame:
    q = f"""
        SELECT strptime(regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1), '%Y%m%d')::DATE AS date, thscode,
               sum(CASE WHEN {hit} THEN {cnt} ELSE 0 END)::DOUBLE / sum({cnt}) AS v
        FROM read_parquet('{_glob(kind)}', filename=true)
        WHERE side = {side} AND ({small}) AND ({extra})
        GROUP BY 1, 2 HAVING sum({cnt}) > 0"""
    return con.execute(q).df()


def lcpes_variant(con, weight: str) -> pd.DataFrame:
    num, den = ("qdev", "qty") if weight == "qty" else ("adev", "amt")
    q = f"""
        SELECT strptime(regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1), '%Y%m%d')::DATE AS date, thscode,
               sum({num}) / sum({den}) AS v
        FROM read_parquet('{_glob("l1")}', filename=true)
        WHERE side = 1 AND {SMALL} AND prel = -1 GROUP BY 1, 2 HAVING sum({den}) > 0"""
    return con.execute(q).df()


def to_wide(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["symbol"] = df["thscode"].str[:6] + np.where(df["thscode"].str.endswith("SH"), ".XSHG", ".XSHE")
    df["date"] = pd.to_datetime(df["date"])
    return df.pivot(index="date", columns="symbol", values="v")


def month_ends(dates) -> pd.DatetimeIndex:
    """只留每月最后一个交易日 (单日试算的 2025-06-05 等非月末日剔除)。"""
    from quant_core.matrix import MatrixAdapter
    cal = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close", start=f"{pd.Timestamp(dates[0]):%Y-%m-%d}").index
    cal = pd.DatetimeIndex(cal.get_level_values(-1) if isinstance(cal, pd.MultiIndex) else cal)
    me = set(pd.Series(cal, index=cal).groupby(cal.to_period("M")).max())
    return pd.DatetimeIndex([d for d in dates if pd.Timestamp(d) in me])


def forward_returns(dates: pd.DatetimeIndex) -> pd.DataFrame:
    from quant_core.matrix import MatrixAdapter
    px = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close_adj", start=f"{dates[0]:%Y-%m-%d}")
    if isinstance(px.index, pd.MultiIndex):
        px.index = px.index.get_level_values(-1)
    cal = px.index
    entry = [cal[cal.searchsorted(d, side="right")] if cal.searchsorted(d, side="right") < len(cal) else pd.NaT for d in dates]
    rows = {}
    for i, d in enumerate(dates[:-1]):
        e0, e1 = entry[i], entry[i + 1]
        if pd.isna(e0) or pd.isna(e1):
            continue
        rows[d] = px.loc[e1] / px.loc[e0] - 1
    return pd.DataFrame(rows).T


def ic_stats(fac: pd.DataFrame, ret: pd.DataFrame, direction: int) -> dict:
    ics = []
    for d in ret.index.intersection(fac.index):
        x, y = fac.loc[d], ret.loc[d]
        m = x.notna() & y.notna()
        if m.sum() > 100:
            ics.append(direction * x[m].rank().corr(y[m].rank()))
    s = pd.Series(ics)
    return {"月数": len(s), "RankIC均值": s.mean(), "IC胜率": (s > 0).mean(), "t值": s.mean() / s.std() * np.sqrt(len(s))}


def mean_cs_corr(a: pd.DataFrame, b: pd.DataFrame) -> float:
    vals = []
    for d in a.index.intersection(b.index):
        x, y = a.loc[d], b.loc[d]
        m = x.notna() & y.notna()
        if m.sum() > 100:
            vals.append(x[m].rank().corr(y[m].rank()))
    return float(np.mean(vals)) if vals else np.nan


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET threads=8")
    res, wides = [], {}
    for fac, spec in VARIANTS.items():
        base = None
        for name, kind, small, extra, cnt in spec["rows"]:
            w = to_wide(ratio_variant(con, kind, spec["side"], small, extra, spec["hit"], cnt))
            wides[(fac, name)] = w
            base = w if base is None else base
            res.append({"因子": fac, "口径": name, "与主口径秩相关": mean_cs_corr(base, w), "覆盖股票数(月均)": w.notna().sum(1).mean(), "_w": w, "_dir": spec["dir"]})
    for name, weight in (("A 主口径 (股数加权)", "qty"), ("⑥B 金额加权", "amt")):
        w = to_wide(lcpes_variant(con, weight))
        base = w if weight == "qty" else wides[("LCPES", "A 主口径 (股数加权)")]
        wides[("LCPES", name)] = w
        res.append({"因子": "LCPES", "口径": name, "与主口径秩相关": mean_cs_corr(base, w), "覆盖股票数(月均)": w.notna().sum(1).mean(), "_w": w, "_dir": 1})
    dates = month_ends(sorted(set().union(*[r["_w"].index for r in res])))
    ret = forward_returns(dates)
    for r in res:
        r.update(ic_stats(r.pop("_w"), ret, r.pop("_dir")))
    tab = pd.DataFrame(res)
    a = wides[("LCVOLES1", "A 主口径")]
    b = wides[("HCVOLES2", "A 主口径")]
    c = wides[("LCPES", "A 主口径 (股数加权)")]
    cross = pd.DataFrame({"LCVOLES1~HCVOLES2": [mean_cs_corr(a, b)], "LCVOLES1~LCPES": [mean_cs_corr(a, c)], "HCVOLES2~LCPES": [mean_cs_corr(b, c)]})
    pd.set_option("display.width", 200)
    print(tab.round(4).to_string(index=False))
    print("\n三因子主口径两两截面秩相关 (月均):")
    print(cross.round(3).to_string(index=False))
    tab.to_csv(OUT / "variant_ic.csv", index=False)
    cross.to_csv(OUT / "cross_corr.csv", index=False)


if __name__ == "__main__":
    main()
