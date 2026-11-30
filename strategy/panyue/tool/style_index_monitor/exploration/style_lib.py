"""四风格研究的共用库: 面板缓存 / 描述符库 / Barra 式预处理与合成 / 三种结构 / 九项判据评估。

规约: ../SPEC.md (0.1.0)。只读 matrix 与标准因子得分; 月末信号、次月首个交易日收盘换仓。
缓存落 rounds/cache/ (运行产物, 不入版本)。
"""
from __future__ import annotations

import math
import os
import pickle
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[5]
REAL_PROJ = Path(__file__).resolve().parents[1]
#: 延伸模式 (SPEC.4.45): STYLE_LIVE=1 时样本延到最近一个已走完的月末, 所有缓存与产物落 live/rounds/, 冻结样本的产物不动
LIVE = os.environ.get("STYLE_LIVE") == "1"
PROJ = REAL_PROJ / "live" if LIVE else REAL_PROJ
CACHE = PROJ / "rounds" / "cache"
SIG_START, SIG_END = "2009-12-01", ("2099-12-31" if LIVE else "2026-05-31")
LOAD_START, LOAD_END = "2009-06-01", ("2099-12-31" if LIVE else "2026-07-10")
MIN_LISTED_DAYS, TOP_PCT, RESID_THRESHOLD = 120, 0.10, 0.5
POOL_COVER = 0.975          # 风格指数成分的规模下限: 流通市值从大到小累计覆盖可投股票流通市值的比例 (SPEC.4.47–4.49); None = 不设下限 (2026-11-25 之前的定义)


def pick_pool(univ: np.ndarray, mv: np.ndarray, cover: float | None = POOL_COVER) -> np.ndarray:
    """风格指数的可选池 (期 × 股票): 可投股票按流通市值从大到小, 累计占比 ≤ cover 的股票加上越过 cover 的那一只。"""
    if cover is None:
        return univ.copy()
    pool = np.zeros_like(univ, dtype=bool)
    for k in range(univ.shape[0]):
        ix = np.flatnonzero(univ[k] & ~np.isnan(mv[k]))
        if not len(ix):
            continue
        o = ix[np.argsort(-mv[k, ix], kind="stable")]
        cs = np.cumsum(mv[k, o]) / mv[k, o].sum()
        pool[k, o[:int(np.searchsorted(cs, cover, side="left")) + 1]] = True
    return pool
STYLES = ["lvd", "micro", "valq", "growth"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}
BARRA = ["size", "beta", "momentum", "residual_volatility", "non_linear_size", "book_to_price", "liquidity", "earnings_yield", "growth", "leverage"]
# 延伸模式的来源接替 (SPEC.4.45 接替表): 只在旧来源最后一个有值日之后生效
_RQ = "ricequant_cn_eq_stock_"
SPLICE_DAILY = {"gild_cn_eq_stock_valuation_1d_negotiablemv": _RQ + "valuation_1d_a_share_market_val_in_circulation",
                "gild_cn_eq_stock_valuation_1d_totalmv": _RQ + "valuation_1d_market_cap", "gild_cn_eq_stock_valuation_1d_pb": _RQ + "valuation_1d_pb_ratio_lf",
                **{f"mkt_cn_eq_stock_barra_cne5_1d_{k}": _RQ + f"risk_style_1d_{k}" for k in BARRA}}
SPLICE_PIT = {"gild_cn_eq_stock_fininfo_cf_pit_netoperatecashflow": _RQ + "fin_cf_all_cash_flow_from_operating_activities",
              "gild_cn_eq_stock_fininfo_cf_pit_fixintanotherassetacquicash": _RQ + "fin_cf_all_cash_paid_for_asset"}
#: 标准因子得分 → (接替数据表, 变换): "level" 直接取值; "chg60" 取 60 个交易日变化率
SPLICE_SCORE = {"forecast_np_yoy_fy1": (_RQ + "consensus_comp_1d_con_net_profit_growth_ratio_t1", "level"),
                "forecast_np_yoy_fy2": (_RQ + "consensus_comp_1d_con_net_profit_growth_ratio_t2", "level"),
                "forecast_op_yoy_fy1": (_RQ + "consensus_comp_1d_con_operating_revenue_growth_ratio_t1", "level"),
                "con_forecast_np_3mchg": (_RQ + "consensus_comp_1d_con_net_profit_ftm", "chg60")}
SPLICE_LOG: dict[str, str] = {}                      # 名称 → 接替起始日 (更新日志用)
BROAD = {"000300.XSHG": "沪深300", "000905.XSHG": "中证500", "000852.XSHG": "中证1000", "932000.INDX": "中证2000", "399006.XSHE": "创业板指"}
ANCH = {"lvd": {"H30269.XSHG": "中证红利低波", "399986.XSHE": "中证银行"}, "micro": {"932000.INDX": "中证2000"},
        "valq": {"000932.XSHG": "中证消费", "399997.XSHE": "中证白酒"}, "growth": {"399006.XSHE": "创业板指", "399370.XSHE": "国证成长"}}
PRIOR_IND = {801780: ("银行", "lvd"), 801120: ("食品饮料", "valq"), 801110: ("家用电器", "valq"),
             801080: ("电子", "growth"), 801730: ("电力设备", "growth"), 801750: ("计算机", "growth")}
# 总课题 SPEC.4.2.1 先验风格阶段表 (原样沿用, 不得改)
STAGES = [
    (1, "2010-01-01", "2010-11-30", ["micro", "growth"], ["lvd"]), (2, "2011-01-01", "2011-12-31", ["lvd"], ["micro"]),
    (3, "2013-01-01", "2014-02-28", ["growth"], ["lvd"]), (4, "2014-11-01", "2014-12-31", ["lvd"], ["growth"]),
    (5, "2015-01-01", "2015-05-31", ["growth", "micro"], ["lvd"]), (6, "2017-01-01", "2017-12-31", ["valq", "lvd"], ["micro"]),
    (7, "2018-02-01", "2018-10-31", ["lvd"], ["growth", "micro"]), (8, "2019-01-01", "2021-02-28", ["valq", "growth"], ["lvd", "micro"]),
    (9, "2021-03-01", "2021-11-30", ["micro"], ["valq"]), (10, "2022-01-01", "2022-10-31", ["lvd"], ["growth", "valq"]),
    (11, "2023-02-01", "2023-12-31", ["lvd", "micro"], ["growth", "valq"]), (12, "2024-01-01", "2024-02-05", ["lvd"], ["micro"]),
    (13, "2024-02-06", "2024-09-23", ["lvd"], ["micro", "growth"]), (14, "2024-09-24", "2024-12-31", ["growth", "micro"], ["lvd"]),
    (15, "2025-04-01", "2025-09-30", ["growth", "micro"], ["valq"]),
]

# ════════════════════════ 面板与描述符缓存 ════════════════════════


def _daily(a, name):
    df = a.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    return df[df.index.notna()].sort_index()


def _mat(a, name, start=LOAD_START, end=LOAD_END):
    df = _daily(a, name)
    if LIVE and name in SPLICE_DAILY:
        ext = _daily(a, SPLICE_DAILY[name])
        ext = ext.loc[ext.index > df.index.max()]
        if len(ext):
            SPLICE_LOG[name] = str(ext.index.min().date())
            df = pd.concat([df, ext]).sort_index()
    return df.loc[start:end]


_CAL: pd.DatetimeIndex | None = None                # 交易日历 (延伸模式判断来源是否停更用; build_cache 里设置)


def _stale_dates(df, dates, limit):
    """延伸模式 (SPEC.4.45): 来源已经停更时, 距它最后一个有值日超过 limit 个交易日的那些日期。
    ffill 的 limit 数的是「来源日期 ∪ 取值日期」里的行数; 来源停更后这个并集里只剩月末, limit=5 会把旧值带过 5 个月末。
    冻结样本里各来源都覆盖到样本末尾, 不受影响; 这里只处理来源最后一个有值日之后的日期, 之前的行为不变。"""
    if not (LIVE and limit > 0 and _CAL is not None and len(df.index)):
        return []
    has = df.notna().any(axis=1)
    if not has.any():
        return list(dates)
    last = has[has].index.max()
    n0 = int(_CAL.searchsorted(last, side="right"))
    return [d for d in dates if d > last and int(_CAL.searchsorted(d, side="right")) - n0 > limit]


def _at(df, dates, cols, limit=5):
    out = df.reindex(df.index.union(dates)).sort_index()
    if limit > 0:
        out = out.ffill(limit=limit)
    out = out.reindex(dates).reindex(columns=cols).astype("float32")
    stale = _stale_dates(df, dates, limit)
    if stale:
        out.loc[stale] = np.nan
    return out


def _score(code):
    df = pd.read_parquet(ROOT / ".data" / "factor" / "result" / code / "score.parquet")
    df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    if LIVE and code in SPLICE_SCORE:
        name, how = SPLICE_SCORE[code]
        ext = _daily(MatrixAdapter(), name)
        if how == "chg60":
            ext = ext.ffill().pct_change(60, fill_method=None).replace([np.inf, -np.inf], np.nan)
        ext = ext.loc[ext.index > df.index.max()]
        if len(ext):
            SPLICE_LOG[code] = str(ext.index.min().date())
            df = pd.concat([df, ext]).sort_index()
    return df.loc[LOAD_START:LOAD_END]


def _fy(a, name, cols):
    """年报 matrix → 财年 × 股票 (12 月行; 年内累计口径下即全年值)。"""
    df = a.get_matrix("ricequant_cn_eq_stock_" + name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df.sort_index().reindex(columns=cols)
    df = df[df.index.month == 12]
    df.index = df.index.year
    return df.astype(float)


def _roll_slope_over_mean(F: pd.DataFrame, n=5, min_n=3) -> pd.DataFrame:
    """近 n 个财年对时间的回归斜率 ÷ 均值的绝对值 (缺失年份跳过)。"""
    out = pd.DataFrame(np.nan, index=F.index, columns=F.columns)
    V = F.values
    for i in range(len(F)):
        w = V[max(0, i - n + 1): i + 1]
        t = np.arange(len(w), dtype=float)[:, None] * np.ones_like(w)
        ok = ~np.isnan(w)
        cnt = ok.sum(axis=0)
        tm = np.where(ok, t, 0).sum(axis=0) / np.maximum(cnt, 1)
        xm = np.where(ok, w, 0).sum(axis=0) / np.maximum(cnt, 1)
        cov = np.where(ok, (t - tm) * (w - xm), 0).sum(axis=0)
        var = np.where(ok, (t - tm) ** 2, 0).sum(axis=0)
        sl = np.where((cnt >= min_n) & (var > 0), cov / np.where(var > 0, var, 1), np.nan)
        out.iloc[i] = sl / np.where(np.abs(xm) > 0, np.abs(xm), np.nan)
    return out


def _fy_to_sig(F: pd.DataFrame, sig, cols) -> pd.DataFrame:
    """财年 Y 的值自 Y+1 年 5 月的信号日起可用。"""
    rows = []
    for d in sig:
        y = d.year - 1 if d.month >= 5 else d.year - 2
        rows.append(F.loc[y].values if y in F.index else np.full(len(cols), np.nan))
    return pd.DataFrame(np.array(rows, dtype="float32"), index=sig, columns=cols)


def build_cache(force=False) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    global _CAL
    f = CACHE / "panel.pkl"
    if f.exists() and not force:
        P = pickle.loads(f.read_bytes())
        _CAL = P["days"]
        return P
    a = MatrixAdapter()
    print("[cache] 行情与域 ...", flush=True)
    px = _mat(a, "ricequant_cn_eq_stock_quote_1d_close_adj", "2000-01-01")
    listed = px.notna().cumsum().loc[LOAD_START:]
    px = px.loc[LOAD_START:].ffill().astype("float32")
    cols, days = px.columns, px.index
    _CAL = days
    amt = _mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(columns=cols)
    amt20 = amt.rolling(20, min_periods=10).mean()
    mv = _mat(a, "gild_cn_eq_stock_valuation_1d_negotiablemv").reindex(columns=cols)
    st = _mat(a, "ricequant_cn_cs_st").reindex(columns=cols)
    susp = _mat(a, "ricequant_cn_eq_stock_quote_1d_suspended").reindex(columns=cols)
    ser = pd.Series(days, index=days)
    mlast = ser.groupby([days.year, days.month]).last()
    eall = pd.DatetimeIndex(ser.groupby([days.year, days.month]).first().values)
    sig = pd.DatetimeIndex(mlast[(mlast >= SIG_START) & (mlast <= SIG_END)].values)
    if LIVE:                                              # 只取已走完的月末 (其后至少有一个次月交易日); 最后一期未走完时以最新交易日暂作期末
        sig = sig[[bool((eall > d).any()) for d in sig]]
    entry = pd.DatetimeIndex([eall[eall > d][0] for d in sig])
    nxt = eall[eall > entry[-1]]
    last_exit = nxt[0] if len(nxt) else days[-1]
    if last_exit <= entry[-1]:                           # 换仓日就是最新交易日: 这一期还没有持有期, 去掉
        sig, entry = sig[:-1], entry[:-1]
        last_exit = eall[eall > entry[-1]][0]
    exit_ = pd.DatetimeIndex(list(entry[1:]) + [last_exit])
    mv_s = _at(mv, sig, cols)
    univ = ((_at(listed, sig, cols, 0) >= MIN_LISTED_DAYS) & _at(st, sig, cols, 0).isna() & _at(susp, sig, cols, 0).isna()
            & (_at(amt, sig, cols, 0) > 0) & mv_s.notna() & (mv_s > 0))
    ret = pd.DataFrame(px.reindex(exit_).values / px.reindex(entry).values - 1, index=sig, columns=cols)
    pb = _mat(a, "gild_cn_eq_stock_valuation_1d_pb").reindex(columns=cols).ffill(limit=10)
    pe_, px_ = pb.reindex(entry), pb.reindex(exit_)
    dlnpb = pd.DataFrame(np.log(px_.where(px_ > 0).values / pe_.where(pe_ > 0).values), index=sig, columns=cols).astype("float32")
    sw = _mat(a, "ricequant_cn_eq_stock_industry_sw1_firstindustrycode", "2005-01-01").reindex(columns=cols)
    ind = _at(sw, sig, cols, 400)
    idx_px = _mat(a, "ricequant_cn_eq_index_quote_1d_close").ffill()
    sw_codes = sorted({int(c) for c in pd.unique(sw.values.ravel()) if not np.isnan(c)})
    keep = [c for c in list(BROAD) + [f"{c}.INDX" for c in sw_codes] + [k for v in ANCH.values() for k in v] + ["000985.XSHG", "H00985.INDX"] if c in idx_px.columns]
    idx_px = idx_px[sorted(set(keep))]
    print("[cache] Barra 暴露 ...", flush=True)
    B = {k: _at(_mat(a, f"mkt_cn_eq_stock_barra_cne5_1d_{k}").reindex(columns=cols), sig, cols) for k in BARRA}
    D: dict[str, pd.DataFrame] = {}
    print("[cache] 行情类与标准因子类描述符 ...", flush=True)
    D["L1"] = _at(_mat(a, "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm").reindex(columns=cols), sig, cols).fillna(0.0)
    D["L2"], D["L3"] = B["residual_volatility"], B["beta"]
    D["M1"], D["M5"] = B["size"], B["liquidity"]
    D["M2"] = np.log(_at(amt20, sig, cols).where(lambda x: x > 0))
    D["G1"], D["G2"] = B["growth"], B["book_to_price"]
    sf = {"L6": "div_ratio2", "L7": "expected_dividend_yield", "V1": "roe_ttm", "V2": "gpm_ttm", "V3": "roe_rank_stb_3y", "V4": "roic_ttm",
          "V5": "cash_of_np_ttm", "V7": "idoa", "V9": "fix_const_in_prog", "G4": "forecast_np_yoy_fy1", "G5": "op_ttm_yoy",
          "G9": "forecast_op_yoy_fy1", "G10": "np_ttm_yoy"}
    for k, code in sf.items():
        D[k] = _at(_score(code), sig, cols, 25 if k == "L7" else 5)
    D["M4"] = D["G4"].isna().astype("float32")
    print("[cache] 年报类描述符 ...", flush=True)
    rev, npf, cogs = _fy(a, "fin_is_all_revenue", cols), _fy(a, "fin_is_all_net_profit_parent_company", cols), _fy(a, "fin_is_all_cost_of_goods_sold", cols)
    rnd, ta, eq, cip = _fy(a, "fin_is_all_r_n_d", cols), _fy(a, "fin_bs_all_total_assets", cols), _fy(a, "fin_bs_all_equity_parent_company", cols), _fy(a, "fin_bs_all_construction_in_progress", cols)
    r5 = lambda F: F.rolling(5, min_periods=3)  # noqa: E731
    g_eq = (eq / eq.shift(1).where(eq.shift(1) > 0) - 1).clip(-1, 5)
    fy = {"L4": r5(npf).std() / r5(npf).mean().abs().replace(0, np.nan), "L5": r5(g_eq).mean() / r5(g_eq).std().replace(0, np.nan),
          "V6": r5(rev).std() / r5(rev).mean().abs().replace(0, np.nan), "V8": (rev - cogs) / ta.where(ta > 0),
          "V10": _roll_slope_over_mean(ta), "G6": _roll_slope_over_mean(rev),
          "G7": (rnd.reindex(rev.index) / rev.where(rev > 0)).where(rev.notna()).fillna(0.0).where(rev.notna()),
          "G8": (cip / ta.where(ta > 0)).where(ta.notna()).fillna(0.0).where(ta.notna())}
    for k, F in fy.items():
        D[k] = _fy_to_sig(F.replace([np.inf, -np.inf], np.nan), sig, cols)
    print("[cache] 总资产同比 (按公告日切片) ...", flush=True)
    rows = []
    for d in sig:
        t = a.get_matrix("ricequant_cn_eq_stock_fin_bs_all_total_assets", T=d.strftime("%Y-%m-%d"))
        if t.index.nlevels > 1:
            t = t.droplevel([n for n in t.index.names if n != "biz_date"])
        arr = t.sort_index().reindex(columns=cols).values[-10:].astype(float)
        valid = ~np.isnan(arr)
        pos = arr.shape[0] - 1 - np.argmax(valid[::-1], axis=0)
        jj = np.arange(arr.shape[1])
        now = np.where(valid.any(axis=0), arr[pos, jj], np.nan)
        prev = np.where(pos - 4 >= 0, arr[np.clip(pos - 4, 0, None), jj], np.nan)
        rows.append(now / prev - 1)
    D["G3"] = pd.DataFrame(np.array(rows, dtype="float32"), index=sig, columns=cols).replace([np.inf, -np.inf], np.nan)
    P = {"days": days, "cols": cols, "sig": sig, "entry": entry, "exit": exit_, "px": px, "univ": univ, "mv": mv_s, "ret": ret,
         "dlnpb": dlnpb, "ind": ind, "idx_px": idx_px, "B": B, "D": D, "sw_codes": sw_codes}
    f.write_bytes(pickle.dumps(P, protocol=4))
    print(f"[cache] 完成: {f} ({f.stat().st_size / 1e6:.0f} MB)", flush=True)
    return P


def add_pool_descriptors(P: dict) -> dict:
    """第四轮候选池新增的 12 个特征 (SPEC.4.10); 与 r4_weighting.py 开头的代码块逐行一致 (那里是第四轮的记录, 保持原样)。"""
    if "L10" in P["D"]:
        return P
    a = MatrixAdapter()
    D, sig, cols = P["D"], P["sig"], P["cols"]
    D["L8"], D["L13"] = P["B"]["size"], P["B"]["liquidity"]
    dy = _mat(a, "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm", "2004-01-01").reindex(columns=cols)
    dym = dy.resample("ME").last()
    paid = (dym > 0).astype(float).where(dym.notna())
    D["L10"] = _at(paid.rolling(60, min_periods=24).mean(), sig, cols, 5)
    for k, code, lim in [("V11", "takeup", 5), ("V12", "advooper", 5),
                         ("V13", "cash_equi", 5), ("V15", "gpm_ttm_yoy", 5), ("G12", "con_forecast_np_3mchg", 5), ("G13", "np_ttm_acceleration", 5),
                         ("G15", "forecast_np_yoy_fy2", 5)]:
        D[k] = _at(_score(code), sig, cols, lim)
    D["V15"] = D["V15"].abs()
    return refresh_selfbuilt_micro(P)                                                    # 非流动性、散户交易占比: 原始数据自建 (SPEC.4.50)


def selfbuilt_micro(P: dict) -> dict[str, pd.DataFrame]:
    """小微的两个特征, 只用原始数据 (SPEC.4.50; 外部因子只作拟合目标, 不再读取):
    M6 非流动性 = 过去 5 个交易日 |日收益| ÷ 成交额 的平均 (至少 3 天; 成交额为 0 的日子不计; 日收益用后复权收盘价);
    M8 散户交易占比 = 过去 20 个交易日 (小单 + 中单) 买卖额之和的一半 ÷ 流通市值的平均 (至少 10 天; 聚源资金流向, 小单 < 5 万、中单 5–30 万)。"""
    a = MatrixAdapter()
    sig, cols = P["sig"], P["cols"]
    px = _mat(a, "ricequant_cn_eq_stock_quote_1d_close_adj").reindex(columns=cols)
    amt = _mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(columns=cols)
    mvd = _mat(a, "gild_cn_eq_stock_valuation_1d_negotiablemv").reindex(columns=cols)
    days = px.index
    il = (px.pct_change(fill_method=None).abs() / amt.where(amt > 0)).replace([np.inf, -np.inf], np.nan) * 1e8
    cf = []
    for side in ("buy", "sell"):
        for sz in ("s", "m"):
            m = _daily(a, f"gild_cn_eq_stock_capflow_1d_{side}_value_{sz}")
            cf.append(m[~m.index.duplicated(keep="last")].reindex(index=days, columns=cols))
    sm = cf[0] + cf[1] + cf[2] + cf[3]
    turn = sm.rolling(20, min_periods=10).sum() / 2 / mvd.where(mvd > 0).rolling(20, min_periods=10).mean()
    return {"M6": _at(il.rolling(5, min_periods=3).mean(), sig, cols, 5), "M8": _at(turn, sig, cols, 5)}


def refresh_selfbuilt_micro(P: dict) -> dict:
    """把面板里的 M6、M8 换成原始数据自建的版本并存盘 (只动这两列)。"""
    P["D"].update(selfbuilt_micro(P))
    P["micro_selfbuilt"] = True
    (CACHE / "panel.pkl").write_bytes(pickle.dumps(P, protocol=4))
    return P


# ════════════════════════ 预处理 / 合成 / 结构 ════════════════════════
DESC_SIGN = {"L1": 1, "L2": -1, "L3": -1, "L4": -1, "L5": 1, "L6": 1, "L7": 1, "M1": -1, "M2": -1, "M3": 1, "M4": 1, "M5": 1,
             "V1": 1, "V2": 1, "V3": 1, "V4": 1, "V5": 1, "V6": -1, "V7": -1, "V8": 1, "V9": -1, "V10": -1,
             "G1": 1, "G2": -1, "G3": 1, "G4": 1, "G5": 1, "G6": 1, "G7": 1, "G8": 1, "G9": 1, "G10": 1}
DESC_CN = {"L1": "股息率", "L2": "残差波动", "L3": "Beta", "L4": "盈利波动", "L5": "净资产增长稳定性", "L6": "分红比率", "L7": "预期股息率",
           "M1": "流通市值", "M2": "成交额", "M3": "残差波动", "M4": "无分析师覆盖", "M5": "换手率",
           "V1": "ROE", "V2": "毛利率", "V3": "ROE稳定性", "V4": "投入资本回报率", "V5": "净利润现金含量", "V6": "收入波动", "V7": "带息负债占比",
           "V8": "资产毛利率", "V9": "重资产占比", "V10": "总资产五年增速",
           "G1": "Barra成长", "G2": "账面市值比", "G3": "总资产同比", "G4": "预期净利增速", "G5": "收入增速", "G6": "收入五年增长",
           "G7": "研发强度", "G8": "在建工程占比", "G9": "预期收入增速", "G10": "净利增速"}
# 候选设计: 风格 → 子类列表 (每个子类一组描述符; 单层等权 = 每个描述符自成一组)
_one = lambda *ks: [[k] for k in ks]  # noqa: E731
DESIGNS = {
    "D0": {"lvd": _one("L1", "L2", "L3"), "micro": _one("M1", "M2", "M3"), "valq": _one("V1", "V2", "V3"), "growth": _one("G1", "G2", "G3", "G4")},
    "D1": {"lvd": _one("L1", "L2", "L3", "L4", "L5"), "micro": _one("M1", "M2", "M3", "M4"), "valq": _one("V1", "V2", "V3", "V5", "V6", "V7"),
           "growth": _one("G1", "G3", "G4", "G5", "G7", "G8")},
    "D2": {"lvd": [["L1", "L7"], ["L2", "L3"]], "micro": [["M1"], ["M2"]], "valq": [["V1", "V2", "V4", "V8"], ["V5"], ["L4", "V6"], ["V7"]],
           "growth": [["G5", "G6", "G10"], ["G4", "G9"], ["G1"]]},
    "D3": {"lvd": _one("L1", "L2"), "micro": _one("M1", "M2"), "valq": _one("V1", "V5"), "growth": _one("G3", "G4", "G5")},
}
DESIGN_CN = {"D0": "初版", "D1": "假设驱动", "D2": "Barra式大类", "D3": "精简"}
STRUCT_CN = {"ind": "独立", "axis": "主轴加残差", "excl": "互斥归属", "ind_sn": "独立+规模分层"}
DESIGNS_R2 = {
    "E1": {"lvd": _one("L1", "L2", "L3"), "micro": _one("M1", "M2", "M3"), "valq": _one("V1", "V2", "V3"), "growth": _one("G3", "G4", "G5", "G7", "G9")},
    "E2": {"lvd": _one("L1", "L2", "L3"), "micro": _one("M1", "M2", "M3"), "valq": _one("V1", "V2", "V3", "V7", "V8"), "growth": _one("G3", "G4", "G5", "G7", "G9")},
    "E3": {"lvd": _one("L1", "L7", "L2", "L3"), "micro": _one("M1", "M2", "M3"), "valq": _one("V1", "V2", "V3", "V7", "V8"), "growth": _one("G3", "G4", "G5", "G7", "G9")},
    "E4": {"lvd": _one("L1", "L7", "L2", "L3"), "micro": _one("M1", "M2"), "valq": _one("V1", "V2", "V3", "V7", "V8"), "growth": _one("G3", "G4", "G5", "G7", "G9")},
}


def get_desc(P, key):
    return P["D"]["L2"] if key == "M3" else P["D"][key]


def winsor_z(x: pd.DataFrame, mask: pd.DataFrame, k=3.0) -> pd.DataFrame:
    x = x.where(mask)
    med = x.median(axis=1)
    mad = x.sub(med, axis=0).abs().median(axis=1)
    x = x.clip(lower=med - k * mad, upper=med + k * mad, axis=0)
    return x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)


def _mean_min(frames: list[pd.DataFrame], min_cnt: int) -> pd.DataFrame:
    stack = np.stack([f.values for f in frames])
    cnt = (~np.isnan(stack)).sum(axis=0)
    with np.errstate(invalid="ignore"):
        m = np.nansum(stack, axis=0) / np.maximum(cnt, 1)
    return pd.DataFrame(np.where(cnt >= min_cnt, m, np.nan), index=frames[0].index, columns=frames[0].columns)


def _standardize(raw: pd.DataFrame, univ: pd.DataFrame, mv: pd.DataFrame) -> pd.DataFrame:
    """等权均值 0、等权标准差 1; 域内缺失填 0, 域外保持缺失。

    ★ 不用 Barra 的流通市值加权中心化 (SPEC 0.1.1): 那是为风险模型回归服务的 (让市值加权组合暴露为 0);
      本项目要在风格之间比较得分 (互斥归属 / 残差归属 / 行业归属), 四个得分必须同一基准。
      市值加权中心化下小微得分对绝大多数股票为正, 首次运行时六个先验行业全部被判成小微。
    """
    raw = raw.where(univ)
    z = raw.sub(raw.mean(axis=1), axis=0).div(raw.std(axis=1).replace(0, np.nan), axis=0)
    return z.fillna(0.0).where(univ)


def style_scores(P, design: dict, zcache: dict | None = None) -> dict[str, pd.DataFrame]:
    zcache = {} if zcache is None else zcache
    univ, mv = P["univ"], P["mv"]

    def z(k):
        if k not in zcache:
            x = get_desc(P, k)
            binary = k in ("M4", "L9")          # 0/1 特征: 绝对中位差为 0, 去极值会把它压成常数, 只做标准化
            zz = (x.where(univ).sub(x.where(univ).mean(axis=1), axis=0).div(x.where(univ).std(axis=1).replace(0, np.nan), axis=0)) if binary else winsor_z(x, univ)
            zcache[k] = DESC_SIGN[k] * zz
        return zcache[k]
    out = {}
    for s, groups in design.items():
        subs = []
        for g in groups:
            if len(g) == 1:
                subs.append(z(g[0]))
            else:
                sub = _mean_min([z(k) for k in g], 1)
                subs.append(sub.sub(sub.mean(axis=1), axis=0).div(sub.std(axis=1).replace(0, np.nan), axis=0))
        out[s] = _standardize(_mean_min(subs, math.ceil(len(subs) / 2)), univ, mv)
    return out


def _resid_on(y: pd.DataFrame, x: pd.DataFrame, w: pd.DataFrame, univ) -> pd.DataFrame:
    """逐月截面: y 对 x 做加权回归取残差, 再标准化。"""
    ok = y.notna() & x.notna() & w.notna()
    W = w.where(ok)
    sw_ = W.sum(axis=1)
    xm, ym = (x * W).sum(axis=1) / sw_, (y * W).sum(axis=1) / sw_
    xc, yc = x.sub(xm, axis=0), y.sub(ym, axis=0)
    beta = (xc * yc * W).sum(axis=1) / (xc * xc * W).sum(axis=1)
    r = yc.sub(xc.mul(beta, axis=0)).where(univ)
    return r.div(r.std(axis=1), axis=0)


def apply_structure(P, S: dict, structure: str) -> dict:
    """→ rank (各风格的选股排序分, 缺失 = 不可入选) / expo (截面回归用的暴露) / member (互斥归属标签)。"""
    univ = P["univ"]
    if structure in ("ind", "ind_sn"):
        return {"rank": S, "expo": S, "member": None}
    if structure == "axis":
        axis = (S["lvd"] - S["growth"]) / np.sqrt(2)
        axis = axis.div(axis.where(univ).std(axis=1), axis=0)
        w = np.sqrt(P["mv"])
        mi, va = _resid_on(S["micro"], axis, w, univ), _resid_on(S["valq"], axis, w, univ)
        return {"rank": {"lvd": axis, "micro": mi, "valq": va, "growth": -axis}, "expo": {"axis": axis, "micro": mi, "valq": va}, "member": None}
    if structure == "excl":
        arr = np.stack([S[s].values for s in STYLES])
        mx = np.nanmax(np.where(np.isnan(arr), -np.inf, arr), axis=0)
        am = np.argmax(np.where(np.isnan(arr), -np.inf, arr), axis=0)
        member = np.where(univ.values & (mx >= RESID_THRESHOLD), am, -1)
        member = np.where(univ.values, member, -2)
        rank = {s: S[s].where(member == i) for i, s in enumerate(STYLES)}
        expo = {s: pd.DataFrame((member == i).astype(float), index=univ.index, columns=univ.columns).where(univ) for i, s in enumerate(STYLES)}
        return {"rank": rank, "expo": expo, "member": pd.DataFrame(member, index=univ.index, columns=univ.columns)}
    raise ValueError(structure)


# ════════════════════════ 指数与评估 ════════════════════════


class Engine:
    def __init__(self, P, cover: float | None | str = "default"):
        self.P = P
        self.px = P["px"].values.astype("float64")
        self.days = P["days"]
        self.pos = {d: i for i, d in enumerate(self.days)}
        self.e = [self.pos[d] for d in P["entry"]]
        self.x = [self.pos[d] for d in P["exit"]]
        self.n_univ = P["univ"].sum(axis=1).values
        self.univ = P["univ"].values
        self.mv = P["mv"].values.astype("float64")
        self.pool = pick_pool(self.univ, self.mv, POOL_COVER if cover == "default" else cover)   # 选成分只在可选池里 (SPEC.4.49); cover=None 复现旧定义; 截面回归等仍用全部可投股票
        self.n_pool = self.pool.sum(axis=1)
        self.out_days = self.days[self.e[0] + 1: self.x[-1] + 1]
        idx = P["idx_px"].reindex(self.out_days.insert(0, self.days[self.e[0]]))
        # 基准 = 中证全指全收益 (官方, 含分红, 自由流通加权)。SPEC 0.1.1: 不用自建的流通市值加权组合 ——
        # 流通市值口径会超配自由流通比例低的大型国企, 风格超额因此混入规模倾斜。自建组合留作对照 (self.bench_self)。
        self.bench = idx["H00985.INDX"].pct_change().iloc[1:]
        self.bench_self = self.index_from_mask(self.univ, "mv")
        self.idx_w = idx.groupby(pd.Grouper(freq="W-FRI")).last().dropna(how="all").pct_change()
        self.idx_m = idx.groupby(pd.Grouper(freq="ME")).last().pct_change()
        self.bench_w = self._period(self.bench, "W-FRI")
        self.ref_w = self.idx_w["000985.XSHG"]      # 判据 ②③ 的参照: 中证全指 (被解释对象是官方指数, 两边用同一官方参照)
        self.bench_m = self._period(self.bench, "ME")
        self._barra_r2 = None

    @staticmethod
    def _period(r, freq):
        return (1 + r).groupby(pd.Grouper(freq=freq)).prod() - 1

    def _hold(self, k, pick, w0):
        blk = self.px[self.e[k]: self.x[k] + 1][:, pick]
        val = (blk / blk[0]) @ w0
        return val[1:] / val[:-1] - 1

    def _w(self, k, pick, weight):
        m = self.mv[k, pick]
        w = {"sqrt_mv": np.sqrt(m), "equal": np.ones(len(pick)), "mv": m}[weight]
        return w / w.sum()

    def index_from_mask(self, mask, weight):
        seg = []
        for k in range(len(self.e)):
            pick = np.flatnonzero(mask[k])
            seg.append(self._hold(k, pick, self._w(k, pick, weight)))
        return pd.Series(np.concatenate(seg), index=self.out_days)

    def picks(self, rank: pd.DataFrame, pct=TOP_PCT, size_groups: int = 1):
        """size_groups > 1: 全域按流通市值等分成几组, 每组内各取得分最高 pct (规模分层选股)。"""
        R = rank.values
        out = []
        for k in range(len(self.e)):
            r = R[k]
            ok = np.flatnonzero(~np.isnan(r) & self.pool[k])
            if size_groups <= 1:
                n = min(max(int(self.n_pool[k] * pct), 20), len(ok))
                out.append(ok[np.argsort(r[ok], kind="stable")[-n:]])
                continue
            mvk = self.mv[k]
            cut = np.quantile(mvk[self.pool[k]], np.linspace(0, 1, size_groups + 1)[1:-1])
            grp = np.searchsorted(cut, mvk[ok])
            sel = []
            for g in range(size_groups):
                og = ok[grp == g]
                n = min(max(int((self.pool[k] & (np.searchsorted(cut, mvk) == g)).sum() * pct), 7), len(og))
                sel.append(og[np.argsort(r[og], kind="stable")[-n:]])
            out.append(np.concatenate(sel))
        return out

    def index(self, picks, weight="sqrt_mv"):
        return pd.Series(np.concatenate([self._hold(k, p, self._w(k, p, weight)) for k, p in enumerate(picks)]), index=self.out_days)

    # ── 截面回归 ──
    def xs_r2(self, expo: dict):
        P = self.P
        R, w = P["ret"].values, np.sqrt(self.mv)
        XB = np.stack([P["B"][k].values for k in BARRA], axis=2).astype(float)
        XS = np.stack([e.values for e in expo.values()], axis=2).astype(float)
        dummy = all(set(np.unique(e.values[~np.isnan(e.values)])) <= {0.0, 1.0} for e in expo.values())
        r4, rb = [], []
        for k in range(len(self.e)):
            ok = self.univ[k] & ~np.isnan(R[k]) & ~np.isnan(w[k]) & ~np.isnan(XB[k]).any(axis=1) & ~np.isnan(XS[k]).any(axis=1)
            if ok.sum() < 300:
                r4.append(np.nan); rb.append(np.nan); continue
            y, ww = R[k][ok], w[k][ok]
            one = np.ones((ok.sum(), 1))
            r4.append(_wls_r2(y, np.hstack([one, XS[k][ok]]) if not dummy else np.hstack([one, XS[k][ok]]), ww))
            rb.append(_wls_r2(y, np.hstack([one, XB[k][ok]]), ww))
        return pd.Series(r4, index=P["sig"]), pd.Series(rb, index=P["sig"])

    def ts_r2(self, ex_w: pd.DataFrame):
        out = {}
        for grp, codes in (("broad", list(BROAD)), ("sw1", [f"{c}.INDX" for c in self.P["sw_codes"]])):
            vals = {}
            for c in codes:
                if c not in self.idx_w.columns:
                    continue
                d = pd.concat([(self.idx_w[c] - self.ref_w).rename("y"), ex_w], axis=1).dropna()
                if len(d) < 60:
                    continue
                X = np.hstack([np.ones((len(d), 1)), d[ex_w.columns].values])
                b, *_ = np.linalg.lstsq(X, d["y"].values, rcond=None)
                vals[c] = 1 - (d["y"].values - X @ b).var() / d["y"].var()
            out[grp] = vals
        return out

    def evaluate(self, S: dict, structure: str) -> dict:
        P = self.P
        st = apply_structure(P, S, structure)
        picks = {s: self.picks(st["rank"][s], size_groups=3 if (structure == "ind_sn" and s != "micro") else 1) for s in STYLES}
        idx = pd.DataFrame({s: self.index(picks[s]) for s in STYLES})
        ex_d = idx.sub(self.bench, axis=0)
        ex_m = self._period(idx, "ME").sub(self.bench_m, axis=0)
        ex_w = self._period(idx, "W-FRI").sub(self.bench_w, axis=0)
        r4, rb = self.xs_r2(st["expo"])
        ts = self.ts_r2(self._period(idx, "W-FRI").sub(self.ref_w, axis=0).dropna())
        broad = pd.Series(ts["broad"]); swr = pd.Series(ts["sw1"])
        resid = (1 - r4).rolling(36).mean().dropna()
        pc = ex_m.corr()
        # 行业归属
        ind = P["ind"]
        hits, ind_detail = 0, {}
        for code, (nm, exp) in PRIOR_IND.items():
            m = (ind.values == code) & self.univ
            sc = {s: float(np.nanmean(np.where(m, st["rank"][s].values if structure != "excl" else st["expo"][s].values, np.nan))) for s in STYLES}
            top = max(sc, key=sc.get)
            hits += top == exp
            ind_detail[nm] = {"预期": CN[exp], "实际": CN[top], "命中": bool(top == exp)}
        # 先验阶段
        sh, tot, miss = 0, 0, []
        for i, a, b, win, lose in STAGES:
            if pd.Timestamp(a) < idx.index[0] - pd.Timedelta(days=10):      # 评估窗口之前的阶段不计 (样本外评估时)
                continue
            seg, bc = idx.loc[a:b], float((1 + self.bench.loc[a:b]).prod() - 1)
            exs = {s: float((1 + seg[s]).prod() - 1) - bc for s in STYLES}
            for s in win:
                tot += 1; ok = exs[s] > 0; sh += ok
                if not ok: miss.append(f"{i}:{CN[s]}占优✗({exs[s] * 100:+.1f})")
            for s in lose:
                tot += 1; ok = exs[s] < 0; sh += ok
                if not ok: miss.append(f"{i}:{CN[s]}落后✗({exs[s] * 100:+.1f})")
        # 估值漂移 / 加权一致性
        dl, drift = P["dlnpb"].values, {}
        for s in STYLES:
            acc = []
            for k, p in enumerate(picks[s]):
                w = np.sqrt(self.mv[k, p]); v = dl[k, p]; ok = ~np.isnan(v)
                acc.append(float((v[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else 0.0)
            drift[s] = float(np.sum(acc) / (len(acc) / 12) * 100)
        cons = {}
        for s in STYLES:
            e_ = self._period(self.index(picks[s], "equal"), "ME") - self.bench_m
            m_ = self._period(self.index(picks[s], "mv"), "ME") - self.bench_m
            cons[s] = float(e_.corr(m_))
        # 残差归属
        if structure == "excl":
            resid_share = pd.Series([(self.mv[k][st["member"].values[k] == -1].sum()) / self.mv[k][self.univ[k]].sum() for k in range(len(self.e))])
        else:
            arr = np.stack([np.abs(e.values) if n == "axis" else e.values for n, e in st["expo"].items()])
            low = (np.where(np.isnan(arr), -9, arr) < RESID_THRESHOLD).all(axis=0) & self.univ
            resid_share = pd.Series([self.mv[k][low[k]].sum() / self.mv[k][self.univ[k]].sum() for k in range(len(self.e))])
        anchors = {CN[s]: {nm: round(float((self.idx_m[c] - self.bench_m).corr(ex_m[s])), 2) for c, nm in mp.items() if c in self.idx_m.columns} for s, mp in ANCH.items()}
        perf = {}
        for s in STYLES:
            lx = np.log1p(self._period(idx[s], "ME")) - np.log1p(self.bench_m)
            nav = np.exp(lx.cumsum())
            perf[CN[s]] = {"年化超额": round(float(lx.mean() * 1200), 1), "超额最大回撤": round(float((nav / nav.cummax() - 1).min() * 100), 1)}
        # 辅助: 相对全域的估值漂移 (全域 = 域内全部股票, 流通市值平方根加权)
        ua = []
        for k in range(len(self.e)):
            p_ = np.flatnonzero(self.univ[k]); w = np.sqrt(self.mv[k, p_]); v = dl[k, p_]; ok = ~np.isnan(v)
            ua.append(float((v[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else 0.0)   # 末期市净率未更新时整月为空
        univ_drift = float(np.sum(ua) / (len(ua) / 12) * 100)
        m = {
            "aux_val_drift_vs_universe": {CN[s]: round(v - univ_drift, 1) for s, v in drift.items()}, "universe_val_drift": round(univ_drift, 1),
            "c1_xs_ratio": float(r4.mean() / rb.mean()), "xs_r2_four": float(r4.mean()), "xs_r2_barra": float(rb.mean()),
            "c2_broad_median": float(broad.median()), "broad": {BROAD[k]: round(float(v), 2) for k, v in broad.items()},
            "c3_sw_median": float(swr.median()), "sw_p25_p75": [round(float(swr.quantile(.25)), 2), round(float(swr.quantile(.75)), 2)],
            "c4_resid_cv": float(resid.std() / resid.mean()),
            "c5_max_pair_corr": float(pc.where(~np.eye(len(pc), dtype=bool)).abs().max().max()),
            "pair_corr": {f"{CN[a]}×{CN[b]}": round(float(pc.loc[a, b]), 2) for i, a in enumerate(STYLES) for b in STYLES[i + 1:]},
            "c6_industry_hits": int(hits), "industry": ind_detail,
            "c7_stage_hit": int(sh), "c7_stage_total": int(tot), "c7_stage_rate": float(sh / tot), "stage_miss": miss,
            "c8_min_val_drift": float(min(drift.values())), "val_drift": {CN[s]: round(v, 1) for s, v in drift.items()},
            "c9_min_weight_consistency": float(min(cons.values())), "weight_consistency": {CN[s]: round(v, 2) for s, v in cons.items()},
            "resid_mv_share_mean": float(resid_share.mean()), "resid_mv_share_cv": float(resid_share.std() / resid_share.mean()),
            "anchors": anchors, "perf": perf,
        }
        m["pass"] = {"c1": m["c1_xs_ratio"] >= 0.6, "c2": m["c2_broad_median"] >= 0.7, "c3": m["c3_sw_median"] >= 0.3, "c4": m["c4_resid_cv"] <= 0.25,
                     "c5": m["c5_max_pair_corr"] <= 0.7, "c6": hits == len(PRIOR_IND), "c7": m["c7_stage_rate"] >= 0.8, "c8": m["c8_min_val_drift"] >= -10,
                     "c9": m["c9_min_weight_consistency"] >= 0.7}
        m["n_pass"] = int(sum(m["pass"].values()))
        return {"metrics": m, "idx": idx, "ex_m": ex_m, "picks": picks, "struct": st}


def _wls_r2(y, X, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw_[:, None], y * sw_, rcond=None)
    res = y - X @ b
    return 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


# ════════════════════════ 财务描述符: 季报 + 近十二个月口径, 按公告日可见 (SPEC 0.4.1) ════════════════════════
FIN_KEYS = ("L4", "L5", "V6", "V8", "V10", "G6", "G7", "G8")


def refresh_financial_descriptors(P: dict) -> dict:
    """把 8 个原先按「上一财年、次年 5 月可用」计算的描述符改成季报口径。

    ★ 用户 2026-11-23 指出: 各家风格 (含 Barra) 用的是季报并做近十二个月处理, 年报口径过于滞后。
    做法: 每张财务 matrix 带公告日整表读一次 (keep_ann=True), 按信号日顺序把「公告日 ≤ 信号日」的记录逐条
    并入当前可见的 报告期 × 股票 表 (同一报告期后到的修订覆盖先到的) —— 每个信号日看到的就是当时已披露的季报。
    流量科目是年内累计口径: 近十二个月 = 本期累计 + 上年全年 − 上年同期累计。
    波动与增长类用最近 20 个季度 (5 年) 的近十二个月序列, 至少 12 个季度。原年报版留在 P["D_fy"] 备查。
    """
    a = MatrixAdapter()
    sig, cols = P["sig"], P["cols"]
    names = {"rev": "fin_is_all_revenue", "np": "fin_is_all_net_profit_parent_company", "cogs": "fin_is_all_cost_of_goods_sold", "rnd": "fin_is_all_r_n_d",
             "ta": "fin_bs_all_total_assets", "eq": "fin_bs_all_equity_parent_company", "cip": "fin_bs_all_construction_in_progress"}
    qgrid = pd.date_range("2003-03-31", "2026-12-31", freq="QE")
    qpos = {d: i for i, d in enumerate(qgrid)}
    qn = np.array([d.month // 3 for d in qgrid])
    raw, cur, ptr = {}, {}, {}
    for k, n in names.items():
        df = a.get_matrix("ricequant_cn_eq_stock_" + n, keep_ann=True).reindex(columns=cols)
        ann = pd.DatetimeIndex(df.index.get_level_values(0)).normalize()
        biz = pd.DatetimeIndex(df.index.get_level_values(1)).normalize()
        o = np.argsort(ann.values, kind="stable")
        raw[k] = (ann.values[o], [qpos.get(b) for b in biz[o]], df.values[o].astype("float64"))
        cur[k], ptr[k] = np.full((len(qgrid), len(cols)), np.nan), 0
        print(f"  [季报] {n}: {len(ann)} 条 (公告日 × 报告期) 记录", flush=True)

    def ttm(F, rows):
        out = np.full((len(rows), F.shape[1]), np.nan)
        for i, q in enumerate(rows):
            out[i] = F[q] if qn[q] == 4 else F[q] + F[q - qn[q]] - F[q - 4]
        return out

    def lastvalid(A):
        v = ~np.isnan(A)
        pos = A.shape[0] - 1 - np.argmax(v[::-1], axis=0)
        return np.where(v.any(axis=0), A[pos, np.arange(A.shape[1])], np.nan)

    def cv(A, min_n=12):
        cnt = (~np.isnan(A)).sum(0)
        with np.errstate(all="ignore"):
            m, s = np.nanmean(A, axis=0), np.nanstd(A, axis=0, ddof=1)
        return np.where((cnt >= min_n) & (np.abs(m) > 0), s / np.abs(m), np.nan)

    def slope_over_mean(A, min_n=12):
        t = np.arange(A.shape[0], dtype=float)[:, None] * np.ones_like(A)
        ok = ~np.isnan(A)
        cnt = ok.sum(0)
        tm = np.where(ok, t, 0).sum(0) / np.maximum(cnt, 1)
        xm = np.where(ok, A, 0).sum(0) / np.maximum(cnt, 1)
        cov = np.where(ok, (t - tm) * (A - xm), 0).sum(0)
        var = np.where(ok, (t - tm) ** 2, 0).sum(0)
        return np.where((cnt >= min_n) & (var > 0) & (np.abs(xm) > 0), cov / np.where(var > 0, var, 1) / np.where(np.abs(xm) > 0, np.abs(xm), 1), np.nan)

    out = {k: [] for k in FIN_KEYS}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T in sig:
            t64 = np.datetime64(T)
            for k, (ann, bpos, val) in raw.items():
                i = ptr[k]
                while i < len(ann) and ann[i] <= t64:
                    b = bpos[i]
                    if b is not None:
                        m = ~np.isnan(val[i])
                        cur[k][b, m] = val[i][m]
                    i += 1
                ptr[k] = i
            g = int(np.flatnonzero((~np.isnan(cur["ta"])).any(axis=1)).max())
            rows20, rows6 = list(range(g - 19, g + 1)), list(range(g - 5, g + 1))
            rev20, np20 = ttm(cur["rev"], rows20), ttm(cur["np"], rows20)
            rev6, cogs6, rnd6 = rev20[-6:], ttm(cur["cogs"], rows6), ttm(cur["rnd"], rows6)
            ta6, cip6 = cur["ta"][rows6], cur["cip"][rows6]
            out["L4"].append(cv(np20)); out["V6"].append(cv(rev20)); out["G6"].append(slope_over_mean(rev20))
            out["V10"].append(slope_over_mean(cur["ta"][rows20]))
            eqg = cur["eq"][rows20] / np.where(cur["eq"][[r - 4 for r in rows20]] > 0, cur["eq"][[r - 4 for r in rows20]], np.nan) - 1
            eqg = np.clip(eqg, -1, 5)
            cnt = (~np.isnan(eqg)).sum(0)
            m_, s_ = np.nanmean(eqg, axis=0), np.nanstd(eqg, axis=0, ddof=1)
            out["L5"].append(np.where((cnt >= 12) & (s_ > 0), m_ / np.where(s_ > 0, s_, 1), np.nan))
            out["V8"].append(lastvalid((rev6 - cogs6) / np.where(ta6 > 0, ta6, np.nan)))
            rd = lastvalid(rnd6 / np.where(rev6 > 0, rev6, np.nan))
            dec = [r for r in range(g - 7, g + 1) if qn[r] == 4]                       # 季度研发未披露时退回最近的年报
            rd_fy = lastvalid(cur["rnd"][dec] / np.where(cur["rev"][dec] > 0, cur["rev"][dec], np.nan))
            has_rev = ~np.isnan(lastvalid(rev6)) | ~np.isnan(lastvalid(cur["rev"][dec]))
            out["G7"].append(np.where(~np.isnan(rd), rd, np.where(~np.isnan(rd_fy), rd_fy, np.where(has_rev, 0.0, np.nan))))
            has_ta = ~np.isnan(ta6)
            out["G8"].append(lastvalid(np.where(has_ta, np.nan_to_num(cip6) / np.where(ta6 > 0, ta6, np.nan), np.nan)))
    P.setdefault("D_fy", {})
    for k in FIN_KEYS:
        P["D_fy"].setdefault(k, P["D"][k])
        P["D"][k] = pd.DataFrame(np.array(out[k], dtype="float32"), index=sig, columns=cols).replace([np.inf, -np.inf], np.nan)
    P["fin_ttm"] = True
    (CACHE / "panel.pkl").write_bytes(pickle.dumps(P, protocol=4))
    return P


# ════════════════════════ 缺口数据补齐后的 8 个新特征 (SPEC 0.6.0) ════════════════════════
GAP_KEYS = ("L9", "L11", "L12", "M9", "V16", "V17", "G16", "G17")
_QGRID = pd.date_range("2003-03-31", "2026-12-31", freq="QE")
_QPOS = {d: i for i, d in enumerate(_QGRID)}
_QN = np.array([d.month // 3 for d in _QGRID])


class _AsOf:
    """带公告日的财务 matrix → 按信号日顺序推进的「当时可见的 报告期 × 股票 表」。"""

    def __init__(self, a, name, cols):
        df = a.get_matrix(name, keep_ann=True).reindex(columns=cols)
        if LIVE and name in SPLICE_PIT:                   # 公告日晚于旧来源最后公告日的记录由接替来源补上
            ext = a.get_matrix(SPLICE_PIT[name], keep_ann=True).reindex(columns=cols)
            last = pd.DatetimeIndex(df.index.get_level_values(0)).max()
            ext = ext[pd.DatetimeIndex(ext.index.get_level_values(0)) > last]
            if len(ext):
                SPLICE_LOG[name] = str(pd.DatetimeIndex(ext.index.get_level_values(0)).min().date())
                ext.index = ext.index.set_names(df.index.names)
                df = pd.concat([df, ext])
        ann = pd.DatetimeIndex(df.index.get_level_values(0)).normalize()
        biz = pd.DatetimeIndex(df.index.get_level_values(1)).normalize()
        o = np.argsort(ann.values, kind="stable")
        self.ann, self.biz, self.val = ann.values[o], biz[o], df.values[o].astype("float64")
        self.bpos = [_QPOS.get(b) for b in self.biz]
        self.cur = np.full((len(_QGRID), len(cols)), np.nan)
        self.latest, self.latest_biz = np.full(len(cols), np.nan), np.full(len(cols), np.datetime64("1900-01-01"))
        self.i = 0

    def advance(self, T):
        t64 = np.datetime64(T)
        while self.i < len(self.ann) and self.ann[self.i] <= t64:
            v = self.val[self.i]
            m = ~np.isnan(v)
            b = self.bpos[self.i]
            if b is not None:
                self.cur[b, m] = v[m]
            newer = m & (self.biz[self.i].to_datetime64() >= self.latest_biz)      # 报告期不规则的表: 记最新报告期的值
            self.latest[newer] = v[newer]
            self.latest_biz[newer] = self.biz[self.i].to_datetime64()
            self.i += 1
        return self.cur


def _ttm_rows(F, rows):
    out = np.full((len(rows), F.shape[1]), np.nan)
    for i, q in enumerate(rows):
        out[i] = F[q] if _QN[q] == 4 else F[q] + F[q - _QN[q]] - F[q - 4]
    return out


def _lastvalid(A):
    v = ~np.isnan(A)
    pos = A.shape[0] - 1 - np.argmax(v[::-1], axis=0)
    return np.where(v.any(axis=0), A[pos, np.arange(A.shape[1])], np.nan)


def add_gap_descriptors(P: dict) -> dict:
    """用 2026-11-23 补建的 5 张 matrix (现金流量表三项、第一大股东国有、机构持股比例) 与既有的合同负债、
    预收款、股息率、总市值, 计算 8 个新特征。全部按公告日可见; 流量科目取近十二个月。"""
    a = MatrixAdapter()
    sig, cols = P["sig"], P["cols"]
    G, RQ = "gild_cn_eq_stock_", "ricequant_cn_eq_stock_"
    src = {"cfo": G + "fininfo_cf_pit_netoperatecashflow", "capex": G + "fininfo_cf_pit_fixintanotherassetacquicash", "eqr": G + "fininfo_cf_pit_cashfrominvest",
           "soe": G + "mainsh_pit_top1_state_owned", "inst": G + "holding_stat_institutionsholdprop", "cl": RQ + "fin_bs_all_contract_liabilities",
           "adv": RQ + "fin_bs_all_advance_from_customers", "ta": RQ + "fin_bs_all_total_assets", "rev": RQ + "fin_is_all_revenue"}
    S = {k: _AsOf(a, n, cols) for k, n in src.items()}
    tmv = _mat(a, "gild_cn_eq_stock_valuation_1d_totalmv", "2006-01-01").reindex(columns=cols)
    dy = _mat(a, "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm", "2006-01-01").reindex(columns=cols)
    div = (dy.fillna(0.0) * tmv.reindex(dy.index).ffill(limit=5))                       # 近十二个月分红额 ≈ 股息率 × 总市值
    tmv_s = _at(tmv, sig, cols).values.astype("float64")
    div3 = sum(_at(div, sig - pd.DateOffset(years=k), cols, 10).values.astype("float64") for k in (0, 1, 2))
    out = {k: [] for k in GAP_KEYS}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for j, T in enumerate(sig):
            C = {k: s.advance(T) for k, s in S.items()}
            g = int(np.flatnonzero((~np.isnan(C["ta"])).any(axis=1)).max())
            rows6 = list(range(g - 5, g + 1))
            cfo, capex, rev = (_ttm_rows(C[k], rows6) for k in ("cfo", "capex", "rev"))
            ta = C["ta"][rows6]
            has_cf = ~np.isnan(C["cfo"])
            eqr_f = np.where(has_cf, np.nan_to_num(C["eqr"]), np.nan)                        # 有现金流量表而该科目为空 → 0
            eq3 = sum(_ttm_rows(eqr_f, [r - 4 * k for r in rows6]) for k in (0, 1, 2))      # 近三年吸收投资收到的现金
            fcf = cfo - np.nan_to_num(capex)
            mv = np.where(tmv_s[j] > 0, tmv_s[j], np.nan)
            out["L12"].append(_lastvalid(fcf) / mv)
            out["V16"].append(_lastvalid(fcf / np.where(ta > 0, ta, np.nan)))
            cx = _lastvalid(np.where(~np.isnan(cfo), np.nan_to_num(capex), np.nan) / np.where(ta > 0, ta, np.nan))
            out["V17"].append(cx); out["G17"].append(cx)
            out["L11"].append((div3[j] - _lastvalid(eq3)) / mv)
            inst = _lastvalid(C["inst"][list(range(g - 3, g + 1))])
            out["M9"].append(np.nan_to_num(inst))                                            # 无机构持有记录 → 0
            out["L9"].append(S["soe"].latest.copy())
            clv = np.where(~np.isnan(C["cl"]) | ~np.isnan(C["adv"]), np.nan_to_num(C["cl"]) + np.nan_to_num(C["adv"]), np.nan)
            dcl = clv[rows6] - clv[[r - 4 for r in rows6]]
            out["G16"].append(_lastvalid(dcl / np.where(rev > 0, rev, np.nan)))
    for k in GAP_KEYS:
        P["D"][k] = pd.DataFrame(np.array(out[k], dtype="float32"), index=sig, columns=cols).replace([np.inf, -np.inf], np.nan)
    P["gap_done"] = True
    (CACHE / "panel.pkl").write_bytes(pickle.dumps(P, protocol=4))
    return P
