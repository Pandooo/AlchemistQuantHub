"""营业部深挖 (§4.34 / E33, 用户 2026-11-19: 「找一些周期比较长、表现比较好的营业部, 看一下都有什么特征」)。

读 r18 (沪深300 · 每月 · 20 组) 的营业部因子回测产物与因子值, 加上龙虎榜营业部事件表, 回答四件事:
  1. ic      每个因子的月度 IC (每月最后一个交易日, 不重叠) 逐年均值 / 前三年与后两年 → 选出「长周期 + 逐年同向」的营业部
  2. oos     样本外: 只用 2022–2024 选, 看 2025–2026 是否延续 (对照: 没被选上的)
  3. lhb     营业部画像: 每家营业部在龙虎榜上的交易特征 (上榜频率 / 金额 / 沪深300 占比 / 市值分位 / 板块 / 上榜前涨幅 / 上榜后超额 / 快进快出)
  4. style   选中因子的风格暴露 (市值 / 动量 / 波动 / 换手 / 三个群体因子) 与扣掉这些之后剩下的 IC

从项目根运行:  .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/branch_deep.py [ic|oos|lhb|style|all]
产物: logs/runs/lhb_l2_trial/branch_deep/*.parquet
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
R18 = HERE.parent / "rounds" / "r18" / "factors"
R1 = HERE.parent / "rounds" / "r1" / "factors"
META = Path(".data/factor/result/research/panyue/lhb_l2_fingerprint/branch/branches.parquet")
OUT = Path("logs/runs/lhb_l2_trial/branch_deep")
LO, HI = "2022-01-04", "2026-10-22"
YEARS = list(range(2022, 2027))
EV_LO = "2020-01-01"            # 画像统计区间 (与营业部强度训练区间同起点)
FWD = 20                        # 上榜后收益: T+1 收盘买入, 持有 20 个交易日 (与 IC 的收益窗口一致)
Q = "ricequant_cn_eq_stock_quote_1d_"


def tstat(s: pd.Series) -> float:
    s = s.dropna()
    return float(s.mean() / s.std(ddof=1) * np.sqrt(len(s))) if len(s) > 3 and s.std() > 0 else np.nan


def monthly_ic(code: str) -> pd.Series:
    ic = pd.read_parquet(R18 / code / "ic_series.parquet").iloc[:, 0].dropna()
    me = ic.groupby(ic.index.to_period("M")).last()
    me.index = me.index.to_timestamp()
    return me


def parse(code: str) -> tuple[str, str, int]:
    _, bid, kind, n = code.split("_")
    return bid, kind, int(n[1:])


# ---------------------------------------------------------------- 1. IC 表
def ic_table() -> pd.DataFrame:
    meta = pd.read_parquet(META).set_index("编号")
    rows = []
    for fd in sorted(R18.iterdir()):
        if not (fd / "ic_series.parquet").exists():
            continue
        me = monthly_ic(fd.name)
        if len(me) < 6:
            continue
        bid, kind, n = parse(fd.name)
        r = {"code": fd.name, "bid": bid, "branch": meta.loc[bid, "营业部"], "kind": kind, "n": n, "months": len(me), "ic": me.mean(), "t": tstat(me)}
        for y in YEARS:
            s = me[me.index.year == y]
            r[f"y{y}"] = s.mean() if len(s) >= 6 else np.nan     # 某年有模型的月份不足 6 个视为该年没有
        a, b = me[me.index.year <= 2024], me[me.index.year >= 2025]
        r.update(ic_a=a.mean() if len(a) >= 12 else np.nan, t_a=tstat(a), n_a=len(a), ic_b=b.mean() if len(b) >= 12 else np.nan, t_b=tstat(b), n_b=len(b))
        rows.append(r)
    df = pd.DataFrame(rows).set_index("code")
    ys = [f"y{y}" for y in YEARS]
    df["n_years"] = df[ys].notna().sum(axis=1)
    df["agree"] = np.sign(df[ys]).eq(np.sign(df["ic"]), axis=0).sum(axis=1)       # 逐年 IC 与全期同号的年数
    ya = [f"y{y}" for y in (2022, 2023, 2024)]
    df["n_years_a"] = df[ya].notna().sum(axis=1)
    df["agree_a"] = np.sign(df[ya]).eq(np.sign(df["ic_a"]), axis=0).sum(axis=1)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "ic_table.parquet")
    L = df[df.n_years >= 4]
    exp = (L.n_years.map({4: 2 / 16, 5: 2 / 32})).sum()
    print(f"因子 {len(df)}; 至少 4 年有模型 {len(L)}; 逐年全同号 {int((L.agree == L.n_years).sum())} (若 IC 为 0 且各年独立, 应有 {exp:.1f})")
    return df


# ---------------------------------------------------------------- 2. 样本外
def oos() -> pd.DataFrame:
    df = pd.read_parquet(OUT / "ic_table.parquet")
    L = df[(df.n_years_a == 3) & df.ic_b.notna()].copy()           # 2022–2024 三年都有模型、2025–2026 也有
    L["sel"] = (L.agree_a == 3) & (L.t_a.abs() >= 1.5)
    L["ic_b_dir"] = L.ic_b * np.sign(L.ic_a)                       # 后段 IC 按前段方向取号: >0 = 方向延续
    rows = []
    for kind_grp, g in [("全部", L)] + [(k, g) for k, g in L.groupby(L.kind.str.replace("R$", "R", regex=True))]:
        rho = g[["ic_a", "ic_b"]].corr(method="spearman").iloc[0, 1]
        s, ns = g[g.sel], g[~g.sel]
        rows.append({"组": kind_grp, "因子数": len(g), "前后段IC秩相关": rho, "选中数": len(s), "选中_后段同向IC": s.ic_b_dir.mean(), "选中_后段同向占比": (s.ic_b_dir > 0).mean(),
                     "未选中_后段同向IC": ns.ic_b_dir.mean(), "未选中_后段同向占比": (ns.ic_b_dir > 0).mean()})
    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "oos.parquet")
    L.to_parquet(OUT / "oos_detail.parquet")
    print(res.round(3).to_string())
    return res


# ---------------------------------------------------------------- 3. 龙虎榜画像
def _wide(ad, name: str, lo: str, hi: str) -> pd.DataFrame:
    m = ad.get_matrix(name, start=lo, end=hi).copy()
    m.index = pd.to_datetime(m.index.get_level_values(0))
    return m[~m.index.duplicated(keep="last")]


def lhb() -> pd.DataFrame:
    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    ad = MatrixAdapter()
    meta = pd.read_parquet(META)
    names = set(meta["营业部"])
    ev = ad.get_matrix("ricequant_cn_eq_stock_abnormal_seat_branch_event")
    ev["date"] = pd.to_datetime(ev["date"])
    ev = ev[(ev.date >= EV_LO) & (ev.date <= HI) & ev.branch.isin(names)].reset_index(drop=True)
    hi_px = (pd.Timestamp(HI) + pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    close = _wide(ad, Q + "close", "2019-10-01", hi_px)
    adj = _wide(ad, Q + "adj_factor", "2019-10-01", hi_px).reindex(index=close.index, columns=close.columns).ffill()
    px = close * adj
    shares = _wide(ad, "ricequant_cn_eq_stock_shares_1d_circulation_a", "2019-10-01", hi_px).reindex(index=close.index, columns=close.columns).ffill()
    cap_pct = (close * shares).rank(axis=1, pct=True)                                   # 流通市值在当日全 A 中的分位 (1 = 最大)
    turn = _wide(ad, Q + "total_turnover", "2019-10-01", hi_px).reindex(index=close.index, columns=close.columns)
    mem = _wide(ad, "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", "2019-10-01", hi_px).reindex(index=close.index, columns=close.columns).fillna(0) > 0
    bm = _wide(ad, "ricequant_cn_eq_index_quote_1d_close", "2019-10-01", hi_px)["000985.XSHG"].reindex(close.index).ffill()
    print(f"数据载入 {time.time() - t0:.0f}s; 事件 {len(ev)}", flush=True)

    di = close.index.get_indexer(ev.date)
    ci = close.columns.get_indexer(ev.secu_code)
    ok = (di >= 0) & (ci >= 0)
    ev = ev[ok].reset_index(drop=True)
    di, ci = di[ok], ci[ok]
    P, B, n = px.to_numpy(float), bm.to_numpy(float), len(close.index)

    def at(off: int) -> np.ndarray:
        j = np.clip(di + off, 0, n - 1)
        v = P[j, ci]
        v[(di + off >= n) | (di + off < 0)] = np.nan
        return v

    def bat(off: int) -> np.ndarray:
        j = np.clip(di + off, 0, n - 1)
        v = B[j].copy()
        v[(di + off >= n) | (di + off < 0)] = np.nan
        return v

    ev["ret5_before"] = at(0) / at(-5) - 1
    ev["ex_next1"] = (at(1) / at(0)) - (bat(1) / bat(0))
    ev["ex_fwd20"] = (at(1 + FWD) / at(1)) - (bat(1 + FWD) / bat(1))                 # T+1 收盘进, 持有 20 日, 减中证全指
    ev["cap_pct"] = cap_pct.to_numpy(float)[di, ci]
    ev["in_hs300"] = mem.to_numpy()[di, ci]
    ev["amt_share"] = ev.amount.to_numpy(float) / turn.to_numpy(float)[di, ci]
    code6 = ev.secu_code.str[:3]
    ev["board"] = np.select([code6.isin(["300", "301"]), code6 == "688"], ["创业板", "科创板"], "主板")
    # 快进快出: 买入上榜后 5 个交易日内, 同一营业部在同一只股票的卖出榜出现
    s = ev[ev.side == "sell"][["branch", "secu_code"]].assign(d=di[(ev.side == "sell").to_numpy()])
    sell_days = s.groupby(["branch", "secu_code"])["d"].apply(np.sort).to_dict()
    is_buy = (ev.side == "buy").to_numpy()
    rt = np.full(len(ev), np.nan)
    for k in np.flatnonzero(is_buy):
        a = sell_days.get((ev.branch.iat[k], ev.secu_code.iat[k]))
        if a is None:
            rt[k] = 0.0
            continue
        p = np.searchsorted(a, di[k], side="right")
        rt[k] = float(p < len(a) and a[p] <= di[k] + 5)
    ev["roundtrip5"] = rt
    ev.to_parquet(OUT / "lhb_events.parquet")

    def agg(g: pd.DataFrame) -> pd.Series:
        yrs = (g.date.max() - g.date.min()).days / 365.25 + 1e-9
        x = g.ex_fwd20.dropna()
        return pd.Series({"上榜次数": len(g), "每年上榜": len(g) / max(yrs, 1.0), "金额中位_万": g.amount.median() / 1e4, "占当日成交中位": g.amt_share.median(),
                          "沪深300占比": g.in_hs300.mean(), "市值分位中位": g.cap_pct.median(), "创业板占比": (g.board == "创业板").mean(), "科创板占比": (g.board == "科创板").mean(),
                          "上榜前5日涨幅中位": g.ret5_before.median(), "次日超额均值": g.ex_next1.mean(), "后20日超额均值": x.mean(), "后20日超额t": tstat(x),
                          "后20日超额胜率": (x > 0).mean(), "5日内反手卖出占比": g.roundtrip5.mean()})
    prof = ev.groupby(["branch", "side"])[ev.columns.drop(["branch", "side"])].apply(agg).reset_index()
    prof = prof.merge(meta[["编号", "营业部"]].rename(columns={"营业部": "branch"}), on="branch")
    prof.to_parquet(OUT / "lhb_profile.parquet")
    print(f"画像完成 {len(prof)} 个营业部-侧, {time.time() - t0:.0f}s")
    return prof


# ---------------------------------------------------------------- 4. 风格暴露与剩余 IC
def daily_controls(ad, board: bool = False, lo: str = "2021-10-01", hi: str = "2026-12-31") -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """逐日风格变量 (只用当日及以前): 流通市值 (对数) / 近 20 日涨跌 / 近 20 日波动 / 近 20 日换手 [+ 创业板 / 科创板哑变量]。
    返回 (收盘价, 后复权价, {名: [交易日 × 股票]})。§4.34 扣风格与 §4.36 中性化共用。"""
    close = _wide(ad, Q + "close", lo, hi)
    adj = _wide(ad, Q + "adj_factor", lo, hi).reindex(index=close.index, columns=close.columns).ffill()
    px = close * adj
    shares = _wide(ad, "ricequant_cn_eq_stock_shares_1d_circulation_a", lo, hi).reindex(index=close.index, columns=close.columns).ffill()
    tr = _wide(ad, "ricequant_cn_eq_stock_turnover_1d_today", lo, hi).reindex(index=close.index, columns=close.columns)
    r1 = px.pct_change(fill_method=None)
    ctrl = {"市值": np.log(close * shares), "近20日涨跌": px / px.shift(20) - 1, "近20日波动": r1.rolling(20, min_periods=15).std(),
            "近20日换手": tr.rolling(20, min_periods=15).mean()}
    if board:
        cc = close.columns.str[:3]
        for nm, pre in [("创业板", ("300", "301")), ("科创板", ("688", "689"))]:
            ctrl[nm] = pd.DataFrame(np.broadcast_to(np.isin(cc, pre).astype(float), close.shape), index=close.index, columns=close.columns)
    return close, px, ctrl


def style(codes: list[str] | None = None, src: Path = R18, out: str = "style.parquet", uni: str = "000300", board: bool = False) -> pd.DataFrame:
    """src / out 可换: §4.35 (E34) 外资投行因子用 rounds/r21/factors → style_fx*.parquet。
    uni = 指数代码 (成分内截面) 或 "all" (全部有值股票); board = 控制变量加创业板 / 科创板两个哑变量。"""
    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    ad = MatrixAdapter()
    df = pd.read_parquet(OUT / "ic_table.parquet")
    if codes is None:
        codes = df[df.n_years >= 4].index.tolist()                     # 全部长周期因子 (至少 4 年有模型), 便于和选中的比
    close, px, ctrl_d = daily_controls(ad, board=board)
    if uni == "all":
        mem = close.notna()
    else:
        mem = _wide(ad, f"ricequant_cn_eq_stock_universe_1d_index_{uni}_xshg_member", "2021-10-01", "2026-12-31").reindex(index=close.index, columns=close.columns).fillna(0) > 0
    sig = pd.DatetimeIndex(sorted(set(close.loc[LO:HI].index.to_series().groupby(close.loc[LO:HI].index.to_period("M")).max())))
    pos = close.index.get_indexer(sig)
    fwd = pd.DataFrame(px.to_numpy()[np.minimum(pos + 1 + FWD, len(px) - 1)] / px.to_numpy()[pos + 1] - 1, index=sig, columns=px.columns)   # 次日起 20 日 (同 IC)
    ctrl = {k: v.loc[sig] for k, v in ctrl_d.items()}
    for nm, c in [("北向买卖差", "LHBFP_CONNECT_NET_N5"), ("机构买卖差", "LHBFP_INST_NET_N5"), ("量化通道买入", "LHBFP_QUANT_BUY_N5")]:
        g = pd.read_parquet(R1 / c / "score.parquet")
        g.index = pd.to_datetime(g.index)                              # 群体因子值文件的日期索引是字符串
        ctrl[nm] = g.reindex(index=sig, columns=px.columns)
    print(f"控制变量就绪 {time.time() - t0:.0f}s", flush=True)
    rk = lambda m: m.where(mem.loc[sig]).rank(axis=1, pct=True)          # noqa: E731  当日成分内截面分位
    C = {k: rk(v) for k, v in ctrl.items()}
    F = rk(fwd)
    rows = []
    for code in codes:
        s = pd.read_parquet(src / code / "score.parquet")
        s.index = pd.to_datetime(s.index)
        s = rk(s.reindex(index=sig, columns=px.columns))
        r = {"code": code}
        for k, c in C.items():
            r[f"相关_{k}"] = s.corrwith(c, axis=1).mean()
        raw, res, dd = [], [], []
        for d in sig:
            y, x = F.loc[d], s.loc[d]
            Z = pd.concat([C[k].loc[d] for k in C], axis=1)
            m = y.notna() & x.notna() & Z.notna().all(axis=1)
            if m.sum() < 60:
                continue
            raw.append(np.corrcoef(x[m], y[m])[0, 1])
            Zm = np.column_stack([np.ones(m.sum()), Z[m].to_numpy()])
            e = x[m].to_numpy() - Zm @ np.linalg.lstsq(Zm, x[m].to_numpy(), rcond=None)[0]   # 秩空间回归取残差
            res.append(np.corrcoef(e, y[m])[0, 1])
            dd.append(d)
        raw, res = pd.Series(raw, index=dd), pd.Series(res, index=dd)
        ra, rb = res[res.index.year <= 2024], res[res.index.year >= 2025]
        r.update(月数=len(raw), 原IC=raw.mean(), 原t=tstat(raw), 扣风格IC=res.mean(), 扣风格t=tstat(res),
                 扣风格IC_前三年=ra.mean() if len(ra) >= 12 else np.nan, 扣风格t_前三年=tstat(ra), 扣风格IC_后两年=rb.mean() if len(rb) >= 12 else np.nan)
        rows.append(r)
    res_df = pd.DataFrame(rows).set_index("code")
    if src == R18:
        res_df = res_df.join(df[["branch", "kind", "n", "n_years", "agree", "ic", "t"]])
    res_df.to_parquet(OUT / out)
    print(f"风格暴露完成 {len(res_df)} 个, {time.time() - t0:.0f}s")
    return res_df


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    OUT.mkdir(parents=True, exist_ok=True)
    if step in ("ic", "all"):
        ic_table()
    if step in ("oos", "all"):
        oos()
    if step in ("lhb", "all"):
        lhb()
    if step in ("style", "all"):
        style()
    if step == "style_fx":
        r21 = HERE.parent / "rounds" / "r21" / "factors"
        fx_codes = sorted(d.name for d in r21.iterdir() if d.name.startswith("LHBFX_"))
        style(fx_codes, src=r21, out="style_fx.parquet")
        style(fx_codes, src=r21, out="style_fx_000852.parquet", uni="000852", board=True)
        style(fx_codes, src=r21, out="style_fx_all.parquet", uni="all", board=True)
