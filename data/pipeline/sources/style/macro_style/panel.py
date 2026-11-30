"""面板: 行情、股票范围、换仓日历与全部定版特征的原始值 (月末 × 股票)。

只读两类输入: matrix (经 ``quant_core.matrix.MatrixAdapter``) 与标准因子得分
(``quant_core.runtime.paths.factor_result_root()/<code>/score.parquet``)。

口径逐行复刻研究现行生成链里的特征计算 (style_lib.build_cache / add_pool_descriptors /
selfbuilt_micro / refresh_financial_descriptors / add_gap_descriptors, value_lib.build_new,
nation_lib.nation_features), 只保留定版池用到的特征; 研究里的候选特征、Barra 其余五维、
指数行情、估值漂移等评估用量全部不算。数值上逐位一致是硬要求 (见 tests/ 的对账脚本),
所以浮点运算的顺序与 dtype (float32 / float64) 一律照搬, 不做"等价改写"。

月末信号、次月首个交易日收盘换仓 (项目铁律 P13; SPEC.3 风格指数)。
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter
from quant_core.runtime.paths import factor_result_root

from . import constants as K

warnings.filterwarnings("ignore", message=r".*时间一致性警告.*")


class _Ctx:
    """一次面板构建的上下文: matrix 读取器、数据截止日、交易日历、来源接替日志。"""

    def __init__(self, asof: str | None):
        self.a = MatrixAdapter()
        self.end = asof or "2099-12-31"
        self.cal: pd.DatetimeIndex | None = None
        self.splice_log: dict[str, str] = {}


# ════════════════════════ 取数与 PIT 工具 ════════════════════════


def _daily(a: MatrixAdapter, name: str) -> pd.DataFrame:
    df = a.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    return df[df.index.notna()].sort_index()


def _mat(c: _Ctx, name: str, start: str = K.LOAD_START) -> pd.DataFrame:
    """日频 matrix; 在接替表内的, 旧来源最后一个有值日之后接上接替来源 (SPEC.4.45)。"""
    df = _daily(c.a, name)
    if name in K.SPLICE_DAILY:
        ext = _daily(c.a, K.SPLICE_DAILY[name])
        ext = ext.loc[ext.index > df.index.max()]
        if len(ext):
            c.splice_log[name] = str(ext.index.min().date())
            df = pd.concat([df, ext]).sort_index()
    return df.loc[start:c.end]


def _stale_dates(c: _Ctx, df: pd.DataFrame, dates, limit: int) -> list:
    """来源已停更时, 距它最后一个有值日超过 limit 个交易日的取值日 (SPEC.4.45 容忍天数按交易日执行)。"""
    if not (limit > 0 and c.cal is not None and len(df.index)):
        return []
    has = df.notna().any(axis=1)
    if not has.any():
        return list(dates)
    last = has[has].index.max()
    n0 = int(c.cal.searchsorted(last, side="right"))
    return [d for d in dates if d > last and int(c.cal.searchsorted(d, side="right")) - n0 > limit]


def _at(c: _Ctx, df: pd.DataFrame, dates, cols, limit: int = K.FFILL_LIMIT) -> pd.DataFrame:
    """日频表 → 月末 × 股票 (float32); 允许沿用最近值 limit 行, 来源停更超出容忍的记缺失。"""
    out = df.reindex(df.index.union(dates)).sort_index()
    if limit > 0:
        out = out.ffill(limit=limit)
    out = out.reindex(dates).reindex(columns=cols).astype("float32")
    stale = _stale_dates(c, df, dates, limit)
    if stale:
        out.loc[stale] = np.nan
    return out


def _score(c: _Ctx, code: str) -> pd.DataFrame:
    """标准因子得分 (raw score); 在接替表内的, 得分最后一日之后接上米筐一致预期 (SPEC.4.45)。"""
    df = pd.read_parquet(factor_result_root() / code / "score.parquet")
    df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    if code in K.SPLICE_SCORE:
        name, how = K.SPLICE_SCORE[code]
        ext = _daily(MatrixAdapter(), name)
        if how == "chg60":
            ext = ext.ffill().pct_change(60, fill_method=None).replace([np.inf, -np.inf], np.nan)
        ext = ext.loc[ext.index > df.index.max()]
        if len(ext):
            c.splice_log[code] = str(ext.index.min().date())
            df = pd.concat([df, ext]).sort_index()
    return df.loc[K.LOAD_START:c.end]


class _QGrid:
    """季度网格 (报告期 → 行号)。终点只需覆盖数据里最晚的报告期, 取值与终点无关。"""

    def __init__(self):
        end = f"{pd.Timestamp.today().year + 2}-12-31"
        self.grid = pd.date_range(K.QGRID_START, end, freq="QE")
        self.pos = {d: i for i, d in enumerate(self.grid)}
        self.qn = np.array([d.month // 3 for d in self.grid])


class _AsOf:
    """带公告日的财务 matrix → 按信号日顺序推进的「当时可见的 报告期 × 股票 表」(style_lib._AsOf)。

    同一报告期后到的修订覆盖先到的; ``latest`` 记每只股票最新报告期的值 (报告期不规则的表用)。
    原始记录按公告日稳定排序后以稀疏形式保存 (只存有值的格子), 推进语义与研究实现逐位一致。
    """

    def __init__(self, c: _Ctx, name: str, cols, Q: _QGrid):
        df = c.a.get_matrix(name, keep_ann=True).reindex(columns=cols)
        if name in K.SPLICE_PIT:                       # 公告日晚于旧来源最后公告日的记录由接替来源补上
            ext = c.a.get_matrix(K.SPLICE_PIT[name], keep_ann=True).reindex(columns=cols)
            last = pd.DatetimeIndex(df.index.get_level_values(0)).max()
            ext = ext[pd.DatetimeIndex(ext.index.get_level_values(0)) > last]
            if len(ext):
                c.splice_log[name] = str(pd.DatetimeIndex(ext.index.get_level_values(0)).min().date())
                ext.index = ext.index.set_names(df.index.names)
                df = pd.concat([df, ext])
        ann = pd.DatetimeIndex(df.index.get_level_values(0)).normalize()
        biz = pd.DatetimeIndex(df.index.get_level_values(1)).normalize()
        o = np.argsort(ann.values, kind="stable")
        self.ann, biz = ann.values[o], biz[o]
        self.biz64 = biz.values
        self.bpos = [Q.pos.get(b) for b in biz]
        val = df.values[o]
        del df
        ok = ~np.isnan(val)
        self.ptr = np.concatenate([[0], np.cumsum(ok.sum(axis=1))])
        self.cidx = np.nonzero(ok)[1]
        self.cval = val[ok].astype("float64")
        del val, ok
        n = len(cols)
        self.cur = np.full((len(Q.grid), n), np.nan)
        self.latest, self.latest_biz = np.full(n, np.nan), np.full(n, np.datetime64("1900-01-01"))
        self.i = 0

    def advance(self, T) -> np.ndarray:
        t64 = np.datetime64(T)
        while self.i < len(self.ann) and self.ann[self.i] <= t64:
            s, e = self.ptr[self.i], self.ptr[self.i + 1]
            ci, v = self.cidx[s:e], self.cval[s:e]
            b = self.bpos[self.i]
            if b is not None:
                self.cur[b, ci] = v
            newer = self.biz64[self.i] >= self.latest_biz[ci]
            self.latest[ci[newer]] = v[newer]
            self.latest_biz[ci[newer]] = self.biz64[self.i]
            self.i += 1
        return self.cur


def _ttm_rows(F: np.ndarray, rows, qn: np.ndarray) -> np.ndarray:
    """年内累计口径 → 近十二个月: 本期累计 + 上年全年 − 上年同期累计 (年报季直接取)。"""
    out = np.full((len(rows), F.shape[1]), np.nan)
    for i, q in enumerate(rows):
        out[i] = F[q] if qn[q] == 4 else F[q] + F[q - qn[q]] - F[q - 4]
    return out


def _lastvalid(A: np.ndarray) -> np.ndarray:
    v = ~np.isnan(A)
    pos = A.shape[0] - 1 - np.argmax(v[::-1], axis=0)
    return np.where(v.any(axis=0), A[pos, np.arange(A.shape[1])], np.nan)


def _cv(A, min_n=12):
    cnt = (~np.isnan(A)).sum(0)
    with np.errstate(all="ignore"):
        m, s = np.nanmean(A, axis=0), np.nanstd(A, axis=0, ddof=1)
    return np.where((cnt >= min_n) & (np.abs(m) > 0), s / np.abs(m), np.nan)


def _slope_over_mean(A, min_n=12):
    t = np.arange(A.shape[0], dtype=float)[:, None] * np.ones_like(A)
    ok = ~np.isnan(A)
    cnt = ok.sum(0)
    tm = np.where(ok, t, 0).sum(0) / np.maximum(cnt, 1)
    xm = np.where(ok, A, 0).sum(0) / np.maximum(cnt, 1)
    cov = np.where(ok, (t - tm) * (A - xm), 0).sum(0)
    var = np.where(ok, (t - tm) ** 2, 0).sum(0)
    return np.where((cnt >= min_n) & (var > 0) & (np.abs(xm) > 0),
                    cov / np.where(var > 0, var, 1) / np.where(np.abs(xm) > 0, np.abs(xm), 1), np.nan)


def _frame(rows: list, sig, cols) -> pd.DataFrame:
    return pd.DataFrame(np.array(rows, dtype="float32"), index=sig, columns=cols).replace([np.inf, -np.inf], np.nan)


# ════════════════════════ 面板主体 ════════════════════════


def build_panel(asof: str | None = None, log=print) -> dict:
    """→ P: days/cols/sig/entry/exit/px/univ/mv/ret/ind 与特征原始值 D (各为 月末 × 股票 float32)。

    asof: 数据截止日 (含); None = 用 matrix 里的全部数据。信号月末只取已走完的月份 (其后至少有一个
    次月交易日); 最后一期持有期未走完时, 以截止日暂作期末 (SPEC.4.45)。
    """
    c = _Ctx(asof)
    a = c.a
    log("[panel] 行情与股票范围 ...")
    px = _mat(c, K.MX_CLOSE_ADJ, K.LISTED_COUNT_START)
    listed = px.notna().cumsum().loc[K.LOAD_START:]
    px = px.loc[K.LOAD_START:].ffill().astype("float32")
    cols, days = px.columns, px.index
    c.cal = days
    amt = _mat(c, K.MX_TURNOVER).reindex(columns=cols)
    amt20 = amt.rolling(20, min_periods=10).mean()
    mv = _mat(c, K.MX_NEG_MV).reindex(columns=cols)
    st = _mat(c, K.MX_ST).reindex(columns=cols)
    susp = _mat(c, K.MX_SUSPENDED).reindex(columns=cols)

    # 信号月末 = 每月最后一个交易日; 换仓日 = 次月首个交易日 (收盘成交)
    ser = pd.Series(days, index=days)
    mlast = ser.groupby([days.year, days.month]).last()
    eall = pd.DatetimeIndex(ser.groupby([days.year, days.month]).first().values)
    sig = pd.DatetimeIndex(mlast[mlast >= K.SIG_START].values)
    sig = sig[[bool((eall > d).any()) for d in sig]]           # 只取已走完的月末
    entry = pd.DatetimeIndex([eall[eall > d][0] for d in sig])
    nxt = eall[eall > entry[-1]]
    last_exit = nxt[0] if len(nxt) else days[-1]
    if last_exit <= entry[-1]:                                 # 换仓日就是截止日: 这一期还没有持有期, 去掉
        sig, entry = sig[:-1], entry[:-1]
        last_exit = eall[eall > entry[-1]][0]
    exit_ = pd.DatetimeIndex(list(entry[1:]) + [last_exit])
    last_complete = bool(last_exit in set(eall))               # 末期持有期是否已走完 (期末 = 真实的下一个换仓日)

    mv_s = _at(c, mv, sig, cols)
    univ = ((_at(c, listed, sig, cols, 0) >= K.MIN_LISTED_DAYS) & _at(c, st, sig, cols, 0).isna() & _at(c, susp, sig, cols, 0).isna()
            & (_at(c, amt, sig, cols, 0) > 0) & mv_s.notna() & (mv_s > 0))
    ret = pd.DataFrame(px.reindex(exit_).values / px.reindex(entry).values - 1, index=sig, columns=cols)
    del listed, st, susp, mv
    sw = _mat(c, K.MX_SW1, "2005-01-01").reindex(columns=cols)
    ind = _at(c, sw, sig, cols, K.INDUSTRY_FFILL_LIMIT)
    del sw

    log("[panel] Barra 暴露 (5 个) ...")
    B = {k: _at(c, _mat(c, K.MX_BARRA.format(k)).reindex(columns=cols), sig, cols) for k in K.BARRA_USED}
    D: dict[str, pd.DataFrame] = {}
    log("[panel] 行情类与标准因子类特征 ...")
    D["L1"] = _at(c, _mat(c, K.MX_DIV_YIELD).reindex(columns=cols), sig, cols).fillna(0.0)
    D["L2"], D["L3"] = B["residual_volatility"], B["beta"]
    D["M1"] = B["size"]
    D["M2"] = np.log(_at(c, amt20, sig, cols).where(lambda x: x > 0))
    D["G1"] = B["growth"]
    D["L8"], D["L13"] = B["size"], B["liquidity"]
    del amt, amt20
    for k, (code, lim) in K.FACTOR_FEATURES.items():
        D[k] = _at(c, _score(c, code), sig, cols, lim)
    D["V15"] = D["V15"].abs()                                  # 毛利率波动 = |毛利率同比变化|
    D["M4"] = D["G4"].isna().astype("float32")                 # 无分析师覆盖 = 本年度预期净利增速缺失

    log("[panel] 总资产同比 (按公告日切片) ...")
    rows = []
    for d in sig:
        t = a.get_matrix(K.FIN_TTM_SOURCES["ta"], T=d.strftime("%Y-%m-%d"))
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

    log("[panel] 分红持续性 ...")
    dy = _mat(c, K.MX_DIV_YIELD, "2004-01-01").reindex(columns=cols)
    dym = dy.resample("ME").last()
    paid = (dym > 0).astype(float).where(dym.notna())
    D["L10"] = _at(c, paid.rolling(60, min_periods=24).mean(), sig, cols, 5)
    del dy, dym, paid

    log("[panel] 小微自建特征 (非流动性、散户交易占比; SPEC.4.50–4.51) ...")
    D.update(_selfbuilt_micro(c, sig, cols))

    log("[panel] 季报财务特征 (按公告日可见) ...")
    Q = _QGrid()
    D.update(_financial(c, sig, cols, Q, log))
    D.update(_nation(c, sig, cols, Q, log))
    return {"days": days, "cols": cols, "sig": sig, "entry": entry, "exit": exit_, "last_complete": last_complete,
            "px": px, "univ": univ, "mv": mv_s, "ret": ret, "ind": ind, "D": D, "splice_log": dict(c.splice_log)}


def _selfbuilt_micro(c: _Ctx, sig, cols) -> dict[str, pd.DataFrame]:
    """M6 非流动性 = 过去 5 个交易日 |日收益| ÷ 成交额 的平均 (至少 3 天; 成交额为 0 不计; 后复权收盘价);
    M8 散户交易占比 = 过去 20 个交易日 (小单 + 中单) 买卖额之和的一半 ÷ 流通市值的平均 (至少 10 天)。"""
    px = _mat(c, K.MX_CLOSE_ADJ).reindex(columns=cols)
    amt = _mat(c, K.MX_TURNOVER).reindex(columns=cols)
    mvd = _mat(c, K.MX_NEG_MV).reindex(columns=cols)
    days = px.index
    il = (px.pct_change(fill_method=None).abs() / amt.where(amt > 0)).replace([np.inf, -np.inf], np.nan) * 1e8
    del px, amt
    m6 = _at(c, il.rolling(5, min_periods=3).mean(), sig, cols, 5)
    del il
    cf = []
    for side in ("buy", "sell"):
        for sz in ("s", "m"):
            m = _daily(c.a, K.MX_CAPFLOW.format(side=side, size=sz))
            cf.append(m[~m.index.duplicated(keep="last")].reindex(index=days, columns=cols))
    sm = cf[0] + cf[1] + cf[2] + cf[3]
    del cf
    turn = sm.rolling(20, min_periods=10).sum() / 2 / mvd.where(mvd > 0).rolling(20, min_periods=10).mean()
    return {"M6": m6, "M8": _at(c, turn, sig, cols, 5)}


def _financial(c: _Ctx, sig, cols, Q: _QGrid, log) -> dict[str, pd.DataFrame]:
    """季报口径特征 (SPEC.3 财务描述符的口径; SPEC.4.30–4.32):
    L4 盈利波动 / L5 净资产增长稳定性 / V8 资产毛利率 / G6 收入五年增长 / G7 研发强度 / G8 在建工程占比
    (style_lib.refresh_financial_descriptors), L9 第一大股东国有 / V16 自由现金流占总资产 (add_gap_descriptors),
    V13n 类现金资产占比 = 货币资金 ÷ 总资产 (value_lib.build_new)。"""
    qn = Q.qn
    src = dict(K.FIN_TTM_SOURCES)
    src.update({"cfo": K.GD + "fininfo_cf_pit_netoperatecashflow", "capex": K.GD + "fininfo_cf_pit_fixintanotherassetacquicash",
                "soe": K.GD + "mainsh_pit_top1_state_owned", "cash": K.RQ + "fin_bs_all_cash_equivalent"})
    S = {}
    for k, n in src.items():
        S[k] = _AsOf(c, n, cols, Q)
        log(f"  [季报] {n}: {len(S[k].ann)} 条 (公告日 × 报告期) 记录")
    out = {k: [] for k in ("L4", "L5", "V8", "G6", "G7", "G8", "L9", "V16", "V13n")}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T in sig:
            cur = {k: s.advance(T) for k, s in S.items()}
            g = int(np.flatnonzero((~np.isnan(cur["ta"])).any(axis=1)).max())
            rows20, rows6 = list(range(g - 19, g + 1)), list(range(g - 5, g + 1))
            rev20, np20 = _ttm_rows(cur["rev"], rows20, qn), _ttm_rows(cur["np"], rows20, qn)
            rev6, cogs6, rnd6 = rev20[-6:], _ttm_rows(cur["cogs"], rows6, qn), _ttm_rows(cur["rnd"], rows6, qn)
            ta6, cip6 = cur["ta"][rows6], cur["cip"][rows6]
            out["L4"].append(_cv(np20))
            out["G6"].append(_slope_over_mean(rev20))
            eqp = cur["eq"][[r - 4 for r in rows20]]
            eqg = np.clip(cur["eq"][rows20] / np.where(eqp > 0, eqp, np.nan) - 1, -1, 5)
            cnt = (~np.isnan(eqg)).sum(0)
            m_, s_ = np.nanmean(eqg, axis=0), np.nanstd(eqg, axis=0, ddof=1)
            out["L5"].append(np.where((cnt >= 12) & (s_ > 0), m_ / np.where(s_ > 0, s_, 1), np.nan))
            out["V8"].append(_lastvalid((rev6 - cogs6) / np.where(ta6 > 0, ta6, np.nan)))
            rd = _lastvalid(rnd6 / np.where(rev6 > 0, rev6, np.nan))
            dec = [r for r in range(g - 7, g + 1) if qn[r] == 4]           # 季度研发未披露时退回最近的年报
            rd_fy = _lastvalid(cur["rnd"][dec] / np.where(cur["rev"][dec] > 0, cur["rev"][dec], np.nan))
            has_rev = ~np.isnan(_lastvalid(rev6)) | ~np.isnan(_lastvalid(cur["rev"][dec]))
            out["G7"].append(np.where(~np.isnan(rd), rd, np.where(~np.isnan(rd_fy), rd_fy, np.where(has_rev, 0.0, np.nan))))
            has_ta = ~np.isnan(ta6)
            out["G8"].append(_lastvalid(np.where(has_ta, np.nan_to_num(cip6) / np.where(ta6 > 0, ta6, np.nan), np.nan)))
            # 自由现金流占总资产 = (近十二个月经营现金流 − 购建长期资产支付的现金) ÷ 总资产
            cfo, capex = _ttm_rows(cur["cfo"], rows6, qn), _ttm_rows(cur["capex"], rows6, qn)
            out["V16"].append(_lastvalid((cfo - np.nan_to_num(capex)) / np.where(ta6 > 0, ta6, np.nan)))
            out["L9"].append(S["soe"].latest.copy())
            out["V13n"].append(_lastvalid(cur["cash"][rows6] / np.where(ta6 > 0, ta6, np.nan)))
    return {k: _frame(v, sig, cols) for k, v in out.items()}


def _nation(c: _Ctx, sig, cols, Q: _QGrid, log) -> dict[str, pd.DataFrame]:
    """国家风格三项原始值 (SPEC.4.33; nation_lib.nation_features), 均按公告日可见:
    N1 境外收入规模 (折成全年, 未披露记 0); N2 占用上下游资金净额 = 应付票据及应付账款 + 预收与合同负债
    − 应收票据及应收账款 − 预付; N3 = N2 ÷ 近十二个月收入。"""
    qn = Q.qn
    src = {"ovs": K.GD + "mainoper_pit_overseas_income_annualized", "ta": K.RQ + "fin_bs_all_total_assets",
           "ap": K.RQ + "fin_bs_all_accts_payable", "np_": K.RQ + "fin_bs_all_notes_payable",
           "adv": K.RQ + "fin_bs_all_advance_from_customers", "cl": K.RQ + "fin_bs_all_contract_liabilities",
           "bar": K.RQ + "fin_bs_all_bill_accts_receivable", "ar": K.RQ + "fin_bs_all_net_accts_receivable",
           "br": K.RQ + "fin_bs_all_bill_receivable", "pre": K.RQ + "fin_bs_all_prepayment", "rev": K.RQ + "fin_is_all_revenue"}
    S = {}
    for k, n in src.items():
        S[k] = _AsOf(c, n, cols, Q)
        log(f"  [国家] {n}: {len(S[k].ann)} 条记录")
    out = {k: [] for k in ("N1", "N2", "N3")}
    nz = np.nan_to_num
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T in sig:
            C = {k: s.advance(T) for k, s in S.items()}
            g = int(np.flatnonzero((~np.isnan(C["ta"])).any(axis=1)).max())
            r6 = list(range(g - 5, g + 1))
            has = ~np.isnan(C["ta"])
            rev = _ttm_rows(C["rev"], r6, qn)
            revp = np.where(rev > 0, rev, np.nan)
            ap = np.where(has, nz(C["ap"]) + nz(C["np_"]), np.nan)[r6]
            adv = np.where(has, nz(C["adv"]) + nz(C["cl"]), np.nan)[r6]
            ar = np.where(~np.isnan(C["bar"]), C["bar"], np.where(has, nz(C["ar"]) + nz(C["br"]), np.nan))[r6]
            net = ap + adv - ar - np.where(has, nz(C["pre"]), np.nan)[r6]
            go = int(np.flatnonzero((~np.isnan(C["ovs"])).any(axis=1)).max())
            out["N1"].append(nz(_lastvalid(C["ovs"][list(range(go - 5, go + 1))])))
            out["N2"].append(_lastvalid(net))
            out["N3"].append(_lastvalid(net / revp))
    # nation_lib 以 float64 保存 (非有限值记缺失), 不经 float32
    return {k: pd.DataFrame(np.where(np.isfinite(np.array(v, dtype="float64")), np.array(v, dtype="float64"), np.nan),
                            index=sig, columns=cols) for k, v in out.items()}
