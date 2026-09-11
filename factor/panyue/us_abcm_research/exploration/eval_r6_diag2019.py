#!/usr/bin/env python3
"""us_abcm r6 —— 2019 development set 上的五变体横向诊断。

★★ 重大限制 (必须随任何结论一起陈述): **2019 是模型年 2019 的验证年**
(2009-2018 训练 + 2019 验证), SPEC 3.4.1 防线③ 将其固定标为 **development set**
—— 它反复参与选参, 故本脚本的结果**不是 out-of-sample 证据**。
它只回答一个问题: **五个标签变体之间, 谁在同一 dev set 上更好** (同口径横向可比)。
真正的 OOS 判断必须等 2020-2025 的 serving score。

产物来源: `rounds/r6/results/stage1_diagnostic/<variant>/2019/seed_990203_score.parquet`
(SPEC 允许的 pre-roll 后验通道; 标记 selected_seed, 不具 formal 资格)。

评价口径仍是标准六件套 + 风格剥净, 与 r4/r5 的评价完全同源, 便于跨轮比较。

【以下为 r5 版原说明】
us_abcm r5「风格增强」验收 —— SPEC 0.6.0 的 A7 / A8 / A9 / A10。

★ 评价口径一律用**标准六件套** (用户 2026-09-07 明确要求, memory: factor-analysis-standard-set):
    ① IC 均值   ② IC 胜率
    ③ 10 组多头: 绝对年化 + 绝对最大回撤 · 相对年化 + 相对最大回撤
    ④ 20 组多头: 同上四项
    ⑤ 多头净值时序      ⑥ 分组累计收益柱状图 (全组) + 多头相对基准走势
  **弃用**: 族均值 / Spearman ρ 作主排序 / 多相位 / 剔年份子样本 / 平台-尖点热力图。
  ρ 只作柱状图的辅助注记, 不作筛选或结论依据。

回测口径 (P13, 与 stage2_timing_eval 完全一致, 复用其 `_daily_paths` 不另写):
  月末最后交易日出信号 → T+1 收盘建仓 → 持有到下个信号日 T+1; 组内等权;
  单边千 1.5 按换手计, 首建仓与期末清算各计一次; 基准 ^SP500TR (全收益)。

用法:
    python eval_r5_sixpack.py --round r5 --variant us_abcm_weekly_r5_style14_liq1m
    python eval_r5_sixpack.py --round r4 --variant us_abcm_weekly_r4_ohlcv_ohlc4_liq1m   # A7 基线
    python eval_r5_sixpack.py --pair                                                     # A7 配对对比
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage2_timing_eval import _daily_paths, COST, BENCH  # noqa: E402  复用 P13 计费口径与基准
import index_domain_backtest as IDB                        # noqa: E402  复用基准 matrix 常量

ROOT = Path(__file__).resolve().parents[4]
RESEARCH = HERE.parent
# MatrixAdapter 按**相对路径** `.data/matrix` 解析, 故必须在项目根运行
# (CLAUDE.md 运维测试: 始终在 AQH 工作目录运行)。这里自己切过去, 使脚本可从任意 cwd 调用;
# 本文件所有输出路径都是绝对路径 (RESEARCH / ...), 不受 chdir 影响。
import os
os.chdir(ROOT)
SEED = 990203

MX_CLOSE = "gild_us_eq_stock_1d_close"
MX_ADJ = "gild_us_eq_stock_1d_adj_factor"
MX_SP500 = "fmp_us_eq_index_1d_sp500_member"
MX_NDX100 = "fmp_us_eq_index_1d_ndx100_member"
BENCH_MATRIX = IDB.BENCH_MATRIX   # fmp_global_benchmark_eod_1d_close; ^SP500TR 本身即全收益指数
FWD_H = 20          # SPEC: IC 对 fwd20


def _log(m: str) -> None:
    print(m, flush=True)


# ══════════════════════════════════════════════════════════════════════════
# 数据装载
# ══════════════════════════════════════════════════════════════════════════

def load_scores(round_name: str, variant: str, seed: int = SEED,
                stage: str = "stage1_serving",
                years: tuple[int, ...] | None = None) -> pd.DataFrame:
    """拼接各年 score → (T, N) DataFrame。stage 可选 stage1_serving / stage1_diagnostic。

    years 给定时只取这些年份 —— 逐年对比必须限定, 否则 r3 会把 2020-2026 全拼进来,
    与只有一年的 r6 变体不同期, 对比即失效。
    """
    root = RESEARCH / "rounds" / round_name / "results" / stage / variant
    if not root.is_dir():
        raise FileNotFoundError(f"serving 目录不存在: {root}")
    frames = []
    for ydir in sorted(root.iterdir()):
        if years is not None and (not ydir.name.isdigit() or int(ydir.name) not in years):
            continue
        f = ydir / f"seed_{seed}_score.parquet"
        if f.is_file():
            frames.append(pd.read_parquet(f))
    if not frames:
        raise FileNotFoundError(f"未找到 seed_{seed} 的 serving score: {root}")
    out = pd.concat(frames).sort_index()
    if out.index.has_duplicates:
        raise ValueError("serving score 日期轴有重复")
    _log(f"  score {round_name}/{variant}: {out.shape} {out.index[0].date()} -> {out.index[-1].date()}")
    return out


def load_panel(dates: pd.DatetimeIndex, cols: list[str]) -> dict:
    """复权价 + 四个域 mask + 基准, 全部对齐到 (dates, cols)。"""
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()

    def w(name):
        return ad.get_matrix(name).reindex(index=dates, columns=cols)

    close = (w(MX_CLOSE).to_numpy(dtype="float64")
             * w(MX_ADJ).to_numpy(dtype="float64"))
    finite = np.isfinite(close) & (close > 0)

    def mask(name):
        m = w(name).to_numpy(dtype="float64")
        return np.isfinite(m) & (m > 0.5)

    doms = {
        "宽域(全可建模池)": finite,
        "S&P500": mask(MX_SP500) & finite,
        "NDX100": mask(MX_NDX100) & finite,
    }
    bs = ad.get_matrix(BENCH_MATRIX)[BENCH].dropna().reindex(dates, method="ffill")
    for k, v in doms.items():
        _log(f"  域 {k:16s} 日均 {v.sum(axis=1).mean():7.1f} 只")
    return {"close": close, "doms": doms, "bench": bs, "_dates": dates}


# ══════════════════════════════════════════════════════════════════════════
# 六件套
# ══════════════════════════════════════════════════════════════════════════

def _fwd_returns(close: np.ndarray, h: int) -> np.ndarray:
    """out[t] = close[t+h+1]/close[t+1] - 1 (与 train_r1._forward_returns 同口径)。"""
    T = close.shape[0]
    out = np.full_like(close, np.nan)
    if T > h + 1:
        out[: T - h - 1] = close[h + 1:] / close[1:T - h] - 1.0
    return out


def _rank_ic(score: np.ndarray, fwd: np.ndarray, dom: np.ndarray) -> pd.Series:
    """逐日截面 RankIC (Spearman)。"""
    T = score.shape[0]
    ic = np.full(T, np.nan)
    for t in range(T):
        m = dom[t] & np.isfinite(score[t]) & np.isfinite(fwd[t])
        n = int(m.sum())
        if n < 30:
            continue
        a = pd.Series(score[t][m]).rank().to_numpy()
        b = pd.Series(fwd[t][m]).rank().to_numpy()
        sa, sb = a.std(), b.std()
        if sa > 0 and sb > 0:
            ic[t] = float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb))
    return pd.Series(ic)


def _mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1.0).min() * 100)


def _ann(nav: pd.Series) -> float:
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return float((nav.iloc[-1] ** (1 / yrs) - 1) * 100) if yrs > 0 else float("nan")


def _month_end_signals(dates: pd.DatetimeIndex, T: int) -> np.ndarray:
    s = pd.Series(np.arange(T), index=dates)
    sig = s.groupby(dates.to_period("M")).max().to_numpy()
    return sig[sig + 1 < T]


def group_nav(score: np.ndarray, close: np.ndarray, dates: pd.DatetimeIndex,
              dom: np.ndarray, n_groups: int) -> dict:
    """域内按分数升序分 n_groups 组 (G01 最低 → Gn 最高), 组内等权, P13 口径。"""
    T, N = close.shape
    sig = _month_end_signals(dates, T)
    ent = sig + 1
    ext = np.r_[ent[1:], T - 1]
    keep = ext > ent
    sig, ent, ext = sig[keep], ent[keep], ext[keep]
    WG = [[] for _ in range(n_groups)]
    WEW: list[np.ndarray] = []
    for sp, ep in zip(sig, ent, strict=True):
        s = score[sp]
        ok = dom[sp] & np.isfinite(s) & np.isfinite(close[ep]) & (close[ep] > 0)
        idx = np.flatnonzero(ok)
        ws = [np.zeros(N) for _ in range(n_groups)]
        ew = np.zeros(N)
        if len(idx) >= n_groups:
            order = idx[np.argsort(s[idx], kind="stable")]
            for g, mem in enumerate(np.array_split(order, n_groups)):
                if len(mem):
                    ws[g][mem] = 1.0 / len(mem)
        if len(idx):
            ew[idx] = 1.0 / len(idx)
        for g in range(n_groups):
            WG[g].append(ws[g])
        WEW.append(ew)
    axis = dates[ent[0]:ext[-1] + 1]
    out = {}
    for g in range(n_groups):
        nav, _ = _daily_paths(close, WG[g], ent, ext, COST)
        out[f"G{g + 1:02d}"] = pd.Series(nav, index=axis)
    nav_ew, _ = _daily_paths(close, WEW, ent, ext, COST)
    out["EW"] = pd.Series(nav_ew, index=axis)
    return out


def six_pack(score_df: pd.DataFrame, panel: dict, dom_name: str) -> dict:
    """标准六件套。返回指标 dict + 画图所需序列。"""
    dates = score_df.index
    score = score_df.to_numpy(dtype="float64")
    close = panel["close"]
    dom = panel["doms"][dom_name]
    bench = panel["bench"]

    # ①② IC 均值 / 胜率
    fwd = _fwd_returns(close, FWD_H)
    ic = _rank_ic(score, fwd, dom)
    ic_v = ic.dropna()
    res = {
        "域": dom_name,
        "IC均值": round(float(ic_v.mean()), 4),
        "IC胜率": round(float((ic_v > 0).mean()), 4),
        "IC有效日": int(ic_v.size),
    }

    # ③④ 10 组 / 20 组多头的绝对与相对年化 + 回撤
    series = {}
    for ng in (10, 20):
        navs = group_nav(score, close, dates, dom, ng)
        top = navs[f"G{ng:02d}"]
        bm = bench.reindex(top.index, method="ffill")
        bm = bm / bm.iloc[0]
        rel = top / bm
        res[f"{ng}组多头_绝对年化%"] = round(_ann(top), 2)
        res[f"{ng}组多头_绝对回撤%"] = round(_mdd(top), 2)
        res[f"{ng}组多头_相对年化%"] = round(_ann(top) - _ann(bm), 2)
        res[f"{ng}组多头_相对回撤%"] = round(_mdd(rel), 2)
        series[ng] = {"navs": navs, "bench": bm, "rel": rel}
    return {"metrics": res, "series": series}


# ══════════════════════════════════════════════════════════════════════════
# A9 风格剥净
# ══════════════════════════════════════════════════════════════════════════

def style_residual(score_df: pd.DataFrame, panel: dict, dom_name: str) -> pd.DataFrame:
    """逐日截面把 score 对 vol/beta/size/mom 四风格回归, 取残差 (A9 核心)。"""
    import factor_r1 as FM
    from quant_core.matrix import MatrixAdapter
    dates, cols = score_df.index, list(score_df.columns)
    ad = MatrixAdapter()

    def w(n):
        return ad.get_matrix(n).reindex(index=dates, columns=cols).to_numpy(dtype="float64")

    cn = w(MX_CLOSE)
    ca = cn * w(MX_ADJ)
    dom = panel["doms"][dom_name]
    st, _ = FM.build_style_channels(
        ca, cn, w("gild_us_eq_stock_1d_volume"),
        w("gild_us_eq_stock_1d_market_cap"), w("gild_us_eq_stock_1d_adv252"),
        dom, log=None)
    # SPEC A9: 剥离 vol / beta / size / mom 四风格
    keep = [FM.STYLE_FIELDS.index(k) for k in ("vol", "beta", "size", "mom")]
    X_all = st[:, :, keep]
    s = score_df.to_numpy(dtype="float64")
    out = np.full_like(s, np.nan)
    for t in range(s.shape[0]):
        m = dom[t] & np.isfinite(s[t])
        n = int(m.sum())
        if n < 50:
            continue
        y = s[t][m]
        X = np.column_stack([np.ones(n), X_all[t][m]])
        try:
            beta, *_ = np.linalg.lstsq(X, y, rcond=None)
            out[t][m] = y - X @ beta
        except np.linalg.LinAlgError:
            continue
    return pd.DataFrame(out, index=dates, columns=cols)


def style_baseline_score(score_df: pd.DataFrame, panel: dict, dom_name: str) -> pd.DataFrame:
    """A9 对照组: ⑪ 定型的纯风格基线 = (vol + beta) 逐日截面对 size 残差化。

    ⑪ 的结论是该组合在 S&P 500 域 Top20 全期 +15.38% (旧口径, 含已弃用的多相位/剔年份),
    是当时"衡量模型价值"的基准线。这里用**六件套同口径**重算, 使其可与 r4 / r5 直接比大小 ——
    旧口径数字不可直接横向比较 (SPEC A9 注)。
    """
    import factor_r1 as FM
    from quant_core.matrix import MatrixAdapter
    dates, cols = score_df.index, list(score_df.columns)
    ad = MatrixAdapter()

    def w(n):
        return ad.get_matrix(n).reindex(index=dates, columns=cols).to_numpy(dtype="float64")

    cn = w(MX_CLOSE)
    dom = panel["doms"][dom_name]
    st, _ = FM.build_style_channels(
        cn * w(MX_ADJ), cn, w("gild_us_eq_stock_1d_volume"),
        w("gild_us_eq_stock_1d_market_cap"), w("gild_us_eq_stock_1d_adv252"),
        dom, log=None)
    i_vol = FM.STYLE_FIELDS.index("vol")
    i_beta = FM.STYLE_FIELDS.index("beta")
    i_size = FM.STYLE_FIELDS.index("size")
    raw = st[:, :, i_vol] + st[:, :, i_beta]
    size = st[:, :, i_size]
    out = np.full(raw.shape, np.nan)
    for t_i in range(raw.shape[0]):
        m = dom[t_i] & np.isfinite(raw[t_i]) & np.isfinite(size[t_i])
        n = int(m.sum())
        if n < 50:
            continue
        y = raw[t_i][m]
        X = np.column_stack([np.ones(n), size[t_i][m]])
        try:
            b, *_ = np.linalg.lstsq(X, y, rcond=None)
            out[t_i][m] = y - X @ b
        except np.linalg.LinAlgError:
            continue
    return pd.DataFrame(out, index=dates, columns=cols)


# ══════════════════════════════════════════════════════════════════════════
# A10 填充伪信号监控 / A7 同 seed 配对检验
# ══════════════════════════════════════════════════════════════════════════

def a10_fill_signal(score_df: pd.DataFrame, panel: dict, dom_name: str) -> dict:
    """A10: `size`/`turn` 因 market_cap 缺失而被填 0 的位置, 是否本身携带预测力。

    这两个通道依赖 market_cap, 训练域内覆盖约 80.9%-90.7%; 缺失位置在截面 rank->zscore
    后统一填 0 (= 截面中位)。该填充使「有无市值数据」成为一个隐含的二值通道 ——
    **它不是前视** (数据可得性在 t 时点已知), 但可能编码「上市时长 / 数据商覆盖偏好」
    等与收益相关的非风格信息。判据同 SPEC ⑭ 对伪特征的检验: t 值贴零即无预测力。
    """
    from quant_core.matrix import MatrixAdapter
    dates, cols = score_df.index, list(score_df.columns)
    mc = MatrixAdapter().get_matrix("gild_us_eq_stock_1d_market_cap") \
        .reindex(index=dates, columns=cols).to_numpy(dtype="float64")
    filled = (~np.isfinite(mc)) | (mc <= 0)          # 这些位置的 size/turn 被填 0
    dom = panel["doms"][dom_name]
    fwd = _fwd_returns(panel["close"], FWD_H)
    ic = _rank_ic(filled.astype("float64"), fwd, dom).dropna()
    n = int(ic.size)
    tstat = float(ic.mean() / ic.std() * np.sqrt(n)) if n > 1 and ic.std() > 0 else float("nan")
    rate = float((filled & dom).sum() / max(int(dom.sum()), 1))
    return {"域": dom_name, "填充占比": round(rate, 4),
            "填充指示_IC均值": round(float(ic.mean()), 5),
            "填充指示_t值": round(tstat, 2), "有效日": n,
            "判定": "无预测力(合格)" if abs(tstat) < 2 else "★有预测力(需重新归因 size/turn 贡献)"}


def a7_pair(r5_df: pd.DataFrame, r4_df: pd.DataFrame, panel: dict, dom_name: str,
            n_boot: int = 2000, block: int = 21, seed: int = 0) -> dict:
    """A7: r5 与 r4 同 seed 逐日配对比较 IC, 用 block bootstrap 给差值区间。

    SPEC 3.4.1 统计防线: 用连续交易日 block bootstrap 估计差值区间,
    **不以单个均值的小幅上升宣称改进**。
    """
    idx = r5_df.index.intersection(r4_df.index)
    cols = [c for c in r5_df.columns if c in set(r4_df.columns)]
    dom = panel["doms"][dom_name]
    pos = pd.Index(panel["_dates"]).get_indexer(idx)
    fwd = _fwd_returns(panel["close"], FWD_H)
    a = _rank_ic(r5_df.loc[idx, cols].to_numpy("float64"), fwd[pos], dom[pos])
    b = _rank_ic(r4_df.loc[idx, cols].to_numpy("float64"), fwd[pos], dom[pos])
    d = (a - b).dropna().to_numpy()
    n = d.size
    rng = np.random.default_rng(seed)
    nb = max(1, n // block)
    boot = np.empty(n_boot)
    for i in range(n_boot):
        starts = rng.integers(0, max(1, n - block), size=nb)
        boot[i] = np.concatenate([d[s:s + block] for s in starts]).mean()
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return {"域": dom_name, "r5_IC": round(float(a.mean()), 4), "r4_IC": round(float(b.mean()), 4),
            "IC差均值": round(float(d.mean()), 4),
            "block_bootstrap_95CI": [round(float(lo), 4), round(float(hi), 4)],
            "配对日数": int(n),
            "判定": "改进显著" if lo > 0 else ("变差显著" if hi < 0 else "不显著(区间跨零)")}


# ══════════════════════════════════════════════════════════════════════════

VARIANTS = ("A", "B", "C", "D", "E")
BASE = "r3"
VARIANT_DESC = {
    "r3": "r3 基线(原始收益率标签)",
    "A": "市值中性化(标签对log市值取残差)",
    "B": "事前Sharpe(除以过去60日波动率)",
    "C": "事前波动率残差",
    "D": "未来Sharpe(除以未来同期波动率)",
    "E": "未来波动率残差",
}


# 每年一套通道: r6 的产物阶段 / r3 基线的产物阶段。
# 2019 走 pre-roll 后验通道 (diagnostic), 2020 起走正式 serving。
YEAR_CHANNEL = {
    2019: {"r6_stage": "stage1_diagnostic", "r3_stage": "stage1_serving_preroll"},
    2020: {"r6_stage": "stage1_serving", "r3_stage": "stage1_serving"},
}


def run_year(out_dir: Path, year: int = 2019) -> dict:
    """五变体在指定年份上的横向对比 + r3 同期同 seed 对照。"""
    ch = YEAR_CHANNEL[year]
    _log(f"=== 装载五变体的 {year} score ({ch['r6_stage']}) ===")
    scores = {}
    for v in VARIANTS:
        try:
            scores[v] = load_scores(
                "r6", f"us_abcm_weekly_r6_label_{v}", stage=ch["r6_stage"], years=(year,))
        except FileNotFoundError as exc:
            _log(f"  [{v}] 缺失: {exc}")
    if not scores:
        raise SystemExit(f"没有任何变体的 {year} score, 先在远端跑推理")

    # ★ r3 基线对照 —— 同 seed / 同 weekly 路径 / 同年。
    # 没有它就只能比出"五变体谁更好", 回答不了用户问的"模型是否有改善"。
    _log(f"=== 装载 r3 基线 (同 seed 990203, weekly, {year}) ===")
    try:
        scores[BASE] = load_scores(
            "r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri", stage=ch["r3_stage"], years=(year,))
    except FileNotFoundError as exc:
        _log(f"  [{BASE}] 缺失, 本次无基线对照: {exc}")

    ref = scores["A"] if "A" in scores else next(iter(scores.values()))
    panel = load_panel(ref.index, list(ref.columns))
    # 各 score 统一对齐到 panel 的 (日期, 列) 轴 —— r3 与 r6 的 universe 理论同为全域,
    # 但两轮独立落盘, 不假定列序与列集完全一致。
    for k in list(scores):
        scores[k] = scores[k].reindex(index=ref.index, columns=ref.columns)
    rows, resid_rows = [], []
    for v, sc in scores.items():
        for dom in panel["doms"]:
            r = six_pack(sc, panel, dom)["metrics"]
            r["变体"] = f"{v} {VARIANT_DESC[v]}"
            rows.append(r)
            _log(f"  [{v}] {dom:16s} IC {r['IC均值']:+.4f} 胜率 {r['IC胜率']:.3f} "
                 f"| 20组多头 绝对 {r['20组多头_绝对年化%']:+.2f}% 相对 {r['20组多头_相对年化%']:+.2f}%")
        # 风格剥净残余 (S&P500 域) —— 判断增益是否只是风格暴露
        resid = style_residual(sc, panel, "S&P500")
        rr = six_pack(resid, panel, "S&P500")["metrics"]
        rr["变体"] = f"{v} [风格剥净残余]"
        resid_rows.append(rr)
        _log(f"  [{v}] 风格剥净残余    IC {rr['IC均值']:+.4f} 胜率 {rr['IC胜率']:.3f} "
             f"| 20组多头 相对 {rr['20组多头_相对年化%']:+.2f}%")

    tab = pd.DataFrame(rows + resid_rows)
    cols = ["变体", "域", "IC均值", "IC胜率", "IC有效日",
            "10组多头_绝对年化%", "10组多头_绝对回撤%", "10组多头_相对年化%", "10组多头_相对回撤%",
            "20组多头_绝对年化%", "20组多头_绝对回撤%", "20组多头_相对年化%", "20组多头_相对回撤%"]
    tab = tab[[c for c in cols if c in tab.columns]]
    out_dir.mkdir(parents=True, exist_ok=True)
    tab.to_parquet(out_dir / f"diag{year}_sixpack.parquet")
    (out_dir / f"diag{year}_sixpack.json").write_text(
        json.dumps(tab.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    _log("\n" + tab.to_string(index=False))
    _log(f"\n产物: {out_dir}/diag{year}_sixpack.{{parquet,json}}")
    if year == 2019:
        _log("\n★★ 提醒: 2019 是 pre-roll 冷启动年 (formal_eligible=false),")
        _log("   本表只用于**五变体横向比较**; 其样本外资格见 SPEC 与年份语义核查。")
    else:
        _log(f"\n★ {year} 是正式年 (stage1_serving); 但仍只有一年,")
        _log("   约 11 个月末调仓期, 单年年化数字噪声大, 需与后续年份合并再定论。")
    return {"table": tab}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--year", type=int, default=2019, choices=sorted(YEAR_CHANNEL))
    a = ap.parse_args()
    out = Path(a.out) if a.out else RESEARCH / "rounds" / "r6" / "eval"
    run_year(out, a.year)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
