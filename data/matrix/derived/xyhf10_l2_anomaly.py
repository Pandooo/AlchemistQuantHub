"""兴业高频十 · L2 分钟维度自研扩展的 10 个日频原始值 (owner: XYHF10_L2_ANOMALY)。

研究项目: ``factor/panyue/xy_hf10_anomaly_dispersion`` (SPEC §10, 自研扩展, 预登记)。
上游 (都在本地, 不读 NAS):
  ① raw ``cn_eq_stock_l2_minute_flow`` (L2 分钟流量表) ``.data/raw/derived/cn_eq_stock_l2_minute_flow/<yyyymmdd>.parquet``
     (管线 ``data/pipeline/sources/ugreen/l2_minute_flow``, 从 NAS al2_store 成交配对 / 撤单对逐日汇总; 2021-07-23 起;
     ★ 只存 NAS, 本地副本用时 ``pull``, 用完 ``prune``)
  ② 原文复现日级缓存 v3 的逐分钟状态 ``<cache>/panyue_matrix_xyhf10_minute_anomaly/v3_minute/<日期>.parquet``
     (分钟收益 / 分歧状态 / 原文放量标记; 由 ``matrix/derived/xyhf10_minute_anomaly.py`` 产出)

逐股逐日 (全市场一批):
  · L2 分钟序列 主动买 TB / 主动卖 TS / 新增委托 NO / 撤单 CX / 10 秒内撤单 FX, 各自除以当日分钟均值
  · 条件分位数回归 (同原文: 自变量 [1, r, 上一分钟相对量, 开盘 30 分钟, 收盘 30 分钟]) 得异常放大分钟
  · 异常之后 5 分钟的分歧命中率 (贝叶斯收缩) / 放量按主动方向拆分 / 分歧分钟内的 L2 构成 / 撤单与委托的上下分位残差相关
逐日结果先落日级缓存 (断点续跑), 再拼成 10 个 matrix:
    .venv/bin/python3 matrix/derived/xyhf10_l2_anomaly.py stage --workers 2
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data.matrix.derived.xyhf10_minute_anomaly import (
    BAYES_MIN_N_CONTROL, BAYES_MIN_N_EVENT, CLOSE_DUMMY_MINUTES, CORR_MIN_PAIRS, DISPERSION_FIRST_MINUTE, N_MINUTES,
    ONSET_HORIZON, OPEN_DUMMY_MINUTES, _mem_level, _row_corr, bayes_posterior, minute_state_dir, qr_batched,
)
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

L2_STAGE_VERSION = "v1"
# 上游 (AlchemistLevel2 trade_pair) 部分时段缺失的交易日 (SPEC §10.1, 用户 2026-11-19 裁定 L2 单日值置空):
# L2 成交额 (主动 + 集合竞价) ÷ 米筐日线成交额 0.71-0.96, 正常中位 0.9999。上游修复后删掉对应日期并 stage --force 重算这几天。
L2_UPSTREAM_GAP_DAYS = frozenset(pd.Timestamp(d) for d in (
    "2021-08-04", "2021-10-25", "2022-01-06", "2025-09-30", "2025-12-15", "2026-08-26"))
_L2MIN = ".data/raw/derived/cn_eq_stock_l2_minute_flow"
_PREFIX = "xyhf10_cn_eq_stock_l2anomaly_1d_"
FIRST_DAY = pd.Timestamp("2021-07-23")       # SPEC §10.1 第一层首日 (上交所逐笔委托首日)
DISP_MIN_N = 3                                # SPEC §10.3: L6-L8 分歧分钟数下限

L2_FIELDS = (
    "takerbuy_onset", "takersell_onset", "neworder_onset", "cancel_onset",
    "highvol_buy_minus_sell_onset",
    "disp_taker_imbalance", "disp_cancel_ratio", "disp_fastcancel_share",
    "cancel_quantile_resid_corr", "neworder_quantile_resid_corr",
)
_SERIES = {"tb": ("taker_b_vol",), "ts": ("taker_s_vol",), "no": ("new_b_vol", "new_s_vol"),
           "cx": ("cxl_b_vol", "cxl_s_vol"), "fx": ("cxlfast_b_vol", "cxlfast_s_vol")}


# ═════════════════════════ 单日计算 ═════════════════════════

def _load_day(day: pd.Timestamp, root: Path):
    """→ (codes, L2 序列 dict(S,240), r(S,240), disp(S,240) int8, h80(S,240) int8); 股票 = 逐分钟状态 ∩ 第一层。"""
    ms = pd.read_parquet(minute_state_dir() / f"{day:%Y-%m-%d}.parquet")
    disp_col = "disp" if DISPERSION_FIRST_MINUTE == "B" else "disp_fma"
    codes = ms["secu_code"].to_numpy()[::N_MINUTES]
    S = codes.size
    r = ms["r"].to_numpy(np.float64).reshape(S, N_MINUTES)
    disp = ms[disp_col].to_numpy(np.int8).reshape(S, N_MINUTES)
    h80 = ms["h80"].to_numpy(np.int8).reshape(S, N_MINUTES)
    l2 = pd.read_parquet(root / _L2MIN / f"{day:%Y%m%d}.parquet")
    l2 = l2[(l2["k"] >= 0) & (l2["k"] < N_MINUTES)]
    row = pd.Index(codes).get_indexer(l2["thscode"])
    keep = row >= 0
    row, k = row[keep], l2["k"].to_numpy()[keep]
    has_l2 = np.zeros(S, bool)
    has_l2[np.unique(row)] = True
    ser = {}
    for name, cols in _SERIES.items():
        a = np.zeros((S, N_MINUTES))
        a[row, k] = l2[list(cols)].to_numpy(np.float64)[keep].sum(axis=1)
        ser[name] = a
    sel = has_l2
    return codes[sel], {n: a[sel] for n, a in ser.items()}, r[sel], disp[sel], h80[sel]


def _qr_resid(X: np.ndarray, r: np.ndarray, qs: tuple[float, ...]) -> dict[float, np.ndarray]:
    """X 的相对量 (÷ 当日均值) 做条件分位数回归 (同 SPEC §4.1.2), 返回 {q: 残差 (S,240)}; 均值为 0 或无解的股票整行缺失。"""
    S, T = X.shape
    mean = X.mean(axis=1)
    sub = np.flatnonzero(mean > 0)
    out = {q: np.full((S, T), np.nan) for q in qs}
    if sub.size == 0:
        return out
    rel = X[sub] / mean[sub, None]
    d_open = np.zeros(T); d_open[:OPEN_DUMMY_MINUTES] = 1
    d_close = np.zeros(T); d_close[T - CLOSE_DUMMY_MINUTES:] = 1
    n = sub.size
    Xq = np.stack([np.ones((n, T - 1)), r[sub, 1:], rel[:, :-1],
                   np.broadcast_to(d_open[1:], (n, T - 1)), np.broadcast_to(d_close[1:], (n, T - 1))], axis=2)
    for q in qs:
        _, res, ok = qr_batched(Xq, rel[:, 1:], q)
        res[~ok] = np.nan
        out[q][sub, 1:] = res
    return out


def _counts(A: np.ndarray, E: np.ndarray, fut: np.ndarray):
    m = A & E
    return m.sum(1).astype(float), (m & fut).sum(1).astype(float)


def compute_l2_day(day: pd.Timestamp, root: Path) -> pd.DataFrame | None:
    import warnings
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return _compute_l2_day(day, root)


def _compute_l2_day(day: pd.Timestamp, root: Path) -> pd.DataFrame | None:
    codes, X, r, disp, h80 = _load_day(day, root)
    S, T = r.shape
    if S < 50:
        return None
    out: dict = {"secu_code": codes}
    eps = {"tb": _qr_resid(X["tb"], r, (0.8,)), "ts": _qr_resid(X["ts"], r, (0.8,)),
           "no": _qr_resid(X["no"], r, (0.2, 0.8)), "cx": _qr_resid(X["cx"], r, (0.2, 0.8))}

    D = disp > 0
    fut = np.zeros_like(D)
    for k in range(1, ONSET_HORIZON + 1):
        fut[:, : T - k] |= D[:, k:]
    t_idx = np.arange(T)
    base = (disp <= 0) & (t_idx[None, :] >= 1) & (t_idx[None, :] <= T - 1 - ONSET_HORIZON)

    # L1-L4: L2 异常放大之后 5 分钟的分歧命中 (事件组 = ε^{X,0.8}>0, 对照组 = 其余有效分钟)
    for name, field in (("tb", "takerbuy_onset"), ("ts", "takersell_onset"), ("no", "neworder_onset"), ("cx", "cancel_onset")):
        e80 = eps[name][0.8]
        A = base & np.isfinite(e80)
        E = e80 > 0
        nE, hE = _counts(A, E, fut)
        nC, hC = _counts(A, ~E, fut)
        pE, _ = bayes_posterior(nE, hE)
        pC, _ = bayes_posterior(nC, hC)
        gate = (nE >= BAYES_MIN_N_EVENT) & (nC >= BAYES_MIN_N_CONTROL)
        out[field] = np.where(gate, np.log(pC) - np.log(pE), np.nan)
        out[f"diag_n_event_{name}"] = nE

    # L5: 原文放量分钟按主动方向拆分
    A = base & (h80 >= 0)
    H = h80 == 1
    nB, hB = _counts(A, H & (X["tb"] > X["ts"]), fut)
    nS, hS = _counts(A, H & (X["ts"] > X["tb"]), fut)
    pB, _ = bayes_posterior(nB, hB)
    pS, _ = bayes_posterior(nS, hS)
    gate = (nB >= BAYES_MIN_N_EVENT) & (nS >= BAYES_MIN_N_EVENT)
    out["highvol_buy_minus_sell_onset"] = np.where(gate, np.log(pB) - np.log(pS), np.nan)
    out["diag_n_highvol_buy"], out["diag_n_highvol_sell"] = nB, nS

    # L6-L8: 分歧分钟内的 L2 构成, 各减去 (或除以) 全天水平
    nd = D.sum(1)

    def _sum(a, m=None):
        return (a if m is None else np.where(m, a, 0.0)).sum(1)

    tb_d, ts_d, tb_a, ts_a = _sum(X["tb"], D), _sum(X["ts"], D), _sum(X["tb"]), _sum(X["ts"])
    imb = (tb_d - ts_d) / (tb_d + ts_d) - (tb_a - ts_a) / (tb_a + ts_a)
    out["disp_taker_imbalance"] = np.where((nd >= DISP_MIN_N) & (tb_d + ts_d > 0) & (tb_a + ts_a > 0), imb, np.nan)
    cx_d, no_d, cx_a, no_a = _sum(X["cx"], D), _sum(X["no"], D), _sum(X["cx"]), _sum(X["no"])
    ok = (nd >= DISP_MIN_N) & (cx_d > 0) & (no_d > 0) & (cx_a > 0) & (no_a > 0)
    out["disp_cancel_ratio"] = np.where(ok, np.log((cx_d / no_d) / (cx_a / no_a)), np.nan)
    fx_d, fx_a = _sum(X["fx"], D), _sum(X["fx"])
    out["disp_fastcancel_share"] = np.where((nd >= DISP_MIN_N) & (cx_d > 0) & (cx_a > 0), fx_d / cx_d - fx_a / cx_a, np.nan)

    # L9-L10: 撤单 / 新增委托的上下分位残差相关 (线性相关, 同主口径)
    out["cancel_quantile_resid_corr"] = _row_corr(eps["cx"][0.2], eps["cx"][0.8], min_n=CORR_MIN_PAIRS)
    out["neworder_quantile_resid_corr"] = _row_corr(eps["no"][0.2], eps["no"][0.8], min_n=CORR_MIN_PAIRS)
    out["diag_n_disp"] = nd.astype(float)
    for name in ("tb", "ts", "no", "cx"):
        out[f"diag_mean_{name}"] = X[name].mean(1)

    res = pd.DataFrame(out)
    res.insert(1, "date", day)
    num = res.columns.drop(["secu_code", "date"])
    res[num] = res[num].astype("float64").replace([np.inf, -np.inf], np.nan)
    return res


# ═════════════════════════ 日级缓存 ═════════════════════════

def l2_stage_dir() -> Path:
    from quant_core.runtime.paths import misc_cache_root
    # 分歧状态取哪个首分钟口径写进目录名: 口径改了就是另一份缓存, 不混用
    d = misc_cache_root() / "panyue_matrix_xyhf10_l2_anomaly" / f"{L2_STAGE_VERSION}_disp{DISPERSION_FIRST_MINUTE}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _project_root() -> Path:
    p = Path(__file__).resolve()
    for cand in p.parents:
        if (cand / "CLAUDE.md").exists() and (cand / ".data").exists():
            return cand
    return Path.cwd()


def available_days(root: Path) -> list[pd.Timestamp]:
    l2 = {p.stem for p in (root / _L2MIN).glob("*.parquet")}
    ms = {p.stem.replace("-", "") for p in minute_state_dir().glob("*.parquet")}
    return sorted(pd.Timestamp(d) for d in l2 & ms if pd.Timestamp(d) >= FIRST_DAY)


def stage_day(day: pd.Timestamp, root: Path, force: bool = False) -> str:
    fp = l2_stage_dir() / f"{day:%Y-%m-%d}.parquet"
    if day in L2_UPSTREAM_GAP_DAYS:
        fp.unlink(missing_ok=True)
        return "gap"
    if fp.exists() and not force:
        return "skip"
    while _mem_level() < 25:
        time.sleep(30)
    res = compute_l2_day(day, root)
    if res is None:
        return "empty"
    tmp = fp.with_suffix(".parquet.tmp")
    pq.write_table(pa.Table.from_pandas(res, preserve_index=False), tmp, compression="zstd")
    os.replace(tmp, fp)
    return "ok"


def stage_l2(workers: int = 1, root: Path | None = None, force: bool = False,
             start: str | None = None, end: str | None = None) -> dict:
    root = root or _project_root()
    days = [d for d in available_days(root) if (start is None or d >= pd.Timestamp(start)) and (end is None or d <= pd.Timestamp(end))]
    stat = {"days": len(days), "ok": 0, "skip": 0, "empty": 0, "gap": 0}
    t0 = time.time()
    if workers <= 1:
        for d in days:
            stat[stage_day(d, root, force)] += 1
    else:
        import multiprocessing as mp
        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
            for f in as_completed([ex.submit(stage_day, d, root, force) for d in days]):
                stat[f.result()] += 1
    stat["seconds"] = round(time.time() - t0, 1)
    return stat


# ═════════════════════════ matrix 类 ═════════════════════════

_DERIV = {
    "takerbuy_onset": "log p̃_对照 − log p̃_事件; 事件 = 主动买入量 (相对当日均值) 条件分位数回归 q=0.8 残差 > 0 的分钟, 命中 = 之后 5 分钟内出现分歧; 当日截面 Beta 先验收缩",
    "takersell_onset": "同上, 序列 = 主动卖出量",
    "neworder_onset": "同上, 序列 = 新增委托量 (买 + 卖)",
    "cancel_onset": "同上, 序列 = 撤单量 (买 + 卖)",
    "highvol_buy_minus_sell_onset": "log p̃(放量且主动买 > 主动卖) − log p̃(放量且主动卖 > 主动买); 放量 = 原文成交量 q=0.8 残差 > 0",
    "disp_taker_imbalance": "分歧分钟 (主动买 − 主动卖)/(主动买 + 主动卖) − 全天同口径",
    "disp_cancel_ratio": "ln[(分歧分钟撤单量 / 分歧分钟新增委托量) / (全天撤单量 / 全天新增委托量)]",
    "disp_fastcancel_share": "分歧分钟 10 秒内撤单量 / 撤单量 − 全天同口径",
    "cancel_quantile_resid_corr": "线性相关 Corr_t(撤单 q=0.2 残差, 撤单 q=0.8 残差)",
    "neworder_quantile_resid_corr": "线性相关 Corr_t(新增委托 q=0.2 残差, 新增委托 q=0.8 残差)",
}

_KNOWN_LIMITS = (
    "2021-07-23 起 (上交所逐笔委托首日); 上游 raw cn_eq_stock_l2_minute_flow (L2 分钟流量表, 只存 NAS; 本类只读本地副本, 未 pull 的日期不会被逐日缓存补算)",
    "新增委托只覆盖有成交或被撤的委托 (约占官方委托数 94%), 挂到收盘未动的委托缺失; 沪市委托量为进簿量, 两市撤单率口径不同",
    "分钟网格与米筐 1m 相同, 逐分钟成交量与 AL2 分钟线一致, 与米筐 1m 逐分钟相关约 0.998 (边界成交归属差异)",
    "分歧状态与原文放量标记取自原文复现日级缓存 v3 的逐分钟状态; 分歧状态的首分钟口径随 xyhf10_minute_anomaly.DISPERSION_FIRST_MINUTE",
    "因子层再做 10 日均值; 本类是单日原始值; 方向未预设 (SPEC §10.3)",
    "上游成交配对部分时段缺失的 6 天不产出 (置空): 2021-08-04 / 2021-10-25 / 2022-01-06 / 2025-09-30 / 2025-12-15 / 2026-08-26 (SPEC §10.1)",
)


def _out(matrix_name: str) -> MatrixOutput:
    field = matrix_name[len(_PREFIX):]
    return MatrixOutput(
        matrix_name=matrix_name,
        md_overrides={
            "transform_desc": f"OTV (ann==biz=date); L2 分钟流量 × 分歧状态逐股逐日计算 → {field} 单日原始值",
            "derivation": _DERIV[field],
            "raw_path": _L2MIN,
            "extract_snippet": f"compute_l2_day() → {field}; SPEC factor/panyue/xy_hf10_anomaly_dispersion §10",
        },
    )


class Xyhf10L2AnomalyMatrix(BaseMatrix):
    """兴业高频十 L2 扩展 · 10 个日频原始值 (L2 异常后分歧概率 / 放量方向拆分 / 分歧分钟 L2 构成 / 撤单委托分位残差相关)。"""

    matrix_name = "xyhf10_cn_eq_stock_l2anomaly_1d_takerbuy_onset"
    matrix_class = "factor"
    source = "xyhf10"
    author = "panyue"
    owner_code = "XYHF10_L2_ANOMALY"
    rebuild_hint = (
        ".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_minute_flow.cli pull <起> <止> (只存 NAS, 先下载到本地) "
        "&& .venv/bin/python3 matrix/derived/xyhf10_l2_anomaly.py stage --workers 4 "
        "&& .venv/bin/python3 -m quant_core.matrix build xyhf10_cn_eq_stock_l2anomaly_1d_takerbuy_onset"
    )
    matrix_source = "raw cn_eq_stock_l2_minute_flow (L2 分钟流量表, NAS al2_store 成交配对 / 撤单对汇总) + xyhf10 日级缓存 v3 逐分钟状态"
    transform_desc = "OTV (ann==biz=date); L2 分钟流量 × 分歧状态 → 10 个日频原始值"
    derivation = _DERIV["takerbuy_onset"]
    scope = "A 股全市场 (当日分钟线完整且有 L2 记录), 2021-07-23 起"
    adjusted = "不涉及价格 (量与比例)"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    dependencies = (
        MatrixDependency(ref=_L2MIN, ref_type="raw", fields=("thscode", "k", "taker_b_vol", "taker_s_vol", "new_b_vol", "new_s_vol",
                                                              "cxl_b_vol", "cxl_s_vol", "cxlfast_b_vol", "cxlfast_s_vol")),
        MatrixDependency(ref="xyhf10_cn_eq_stock_anomaly_1d_bayes_highvol_onset", ref_type="matrix"),
    )
    # 必须显式内联字面量产出名: AST 分派 / 契约投影只认字面量
    outputs = (
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_takerbuy_onset"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_takersell_onset"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_neworder_onset"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_cancel_onset"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_highvol_buy_minus_sell_onset"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_disp_taker_imbalance"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_disp_cancel_ratio"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_disp_fastcancel_share"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_cancel_quantile_resid_corr"),
        _out("xyhf10_cn_eq_stock_l2anomaly_1d_neworder_quantile_resid_corr"),
    )

    def build(self, ctx):
        from quant_core.matrix.form_handlers.otv_handler import OTVHandler

        root = Path(ctx.project_root)
        since = ctx.since if ctx.since is not None else FIRST_DAY
        workers = int(os.environ.get("XYHF10_STAGE_WORKERS", "1"))
        print(json.dumps(stage_l2(workers=workers, root=root, start=f"{since:%Y-%m-%d}"), ensure_ascii=False), flush=True)
        files = sorted(p for p in l2_stage_dir().glob("*.parquet")
                       if pd.Timestamp(p.stem) >= since and pd.Timestamp(p.stem) not in L2_UPSTREAM_GAP_DAYS)
        if not files:
            raise ValueError(f"日级缓存为空: {l2_stage_dir()}")
        long = pd.concat([pd.read_parquet(p, columns=["secu_code", "date", *L2_FIELDS]) for p in files], ignore_index=True)
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for f in L2_FIELDS:
            sub = long[["date", "secu_code", f]].dropna(subset=[f])
            fitted = handler.fit(sub, {"date_col": "date", "ann_date_col": "date", "biz_date_col": "date",
                                       "symbol_col": "secu_code", "field": f})
            handler.validate(fitted)
            frames[f"{_PREFIX}{f}"] = fitted
        return frames


def _cli() -> None:
    ap = argparse.ArgumentParser(description="xyhf10 L2 扩展日级缓存预计算")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("stage")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--force", action="store_true")
    a = ap.parse_args()
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    print(json.dumps(stage_l2(workers=a.workers, force=a.force, start=a.start, end=a.end), ensure_ascii=False))


if __name__ == "__main__":
    _cli()
