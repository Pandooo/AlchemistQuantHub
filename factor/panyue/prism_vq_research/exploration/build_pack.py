"""PRISM-VQ r1 训练包构建 (SPEC.4.1 (一)(二)(三), SPEC.5.1)。

在跳板机 quant01 (CPU/大内存) 运行, 经 MatrixAdapter 读 matrix、读先验 cache, 产出:

    rounds/<round>/cache/pack/
      feat.npy          float32 [D, S, 158]  Alpha158 稳健标准化后 (截断 ±3, 缺失 0)
      labels.npy        float32 [D, S, 10]   原始远期收益 RET_1D..RET_10D (缺失为 NaN)
      member.npy        bool    [D, S]       当日沪深300 成分
      first_idx.npy     int32   [S]          该股首个有行情的日期下标 (窗口不足时补首行)
      prior_<v>.npy     float32 [D, P_v]     先验 20 日累计 → 稳健标准化 (截断 ±3, 缺失 0)
      meta.json         日期 / 代码 / 特征名 / 先验列 / 标准化统计量 / 代码指纹

Alpha158 公式照 Qlib (qlib.contrib.data.handler.Alpha158 默认配置: kbar + price[OPEN,HIGH,LOW,VWAP]
窗口 0 + rolling 29 种 × {5,10,20,30,60}); 滚动统计最少 1 个有效值 (Qlib min_periods=1)。

用法 (AQH 根目录):
    python factor/panyue/prism_vq_research/exploration/build_pack.py --round r1 --end 2026-08-17
    # 冒烟: 只取前 N 只股票 / 截短日期
    python .../build_pack.py --round r1_smoke --max-symbols 40 --start 2017-01-01 --end 2020-12-31
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[4]
PROJECT = ROOT / "factor/panyue/prism_vq_research"
WINDOWS = (5, 10, 20, 30, 60)
ROLL_OPS = ("ROC", "MA", "STD", "BETA", "RSQR", "RESI", "MAX", "MIN", "QTLU", "QTLD", "RANK", "RSV",
            "IMAX", "IMIN", "IMXD", "CORR", "CORD", "CNTP", "CNTN", "CNTD", "SUMP", "SUMN", "SUMD",
            "VMA", "VSTD", "WVMA", "VSUMP", "VSUMN", "VSUMD")
KBAR = ("KMID", "KLEN", "KMID2", "KUP", "KUP2", "KLOW", "KLOW2", "KSFT", "KSFT2")
PRICE = ("OPEN0", "HIGH0", "LOW0", "VWAP0")
FEATURE_NAMES = KBAR + PRICE + tuple(f"{op}{d}" for op in ROLL_OPS for d in WINDOWS)
assert len(FEATURE_NAMES) == 158
N_LABELS = 10
FIT_START, FIT_END = "2009-01-01", "2019-12-31"      # 📖 代码 fit_start_time / fit_end_time
PRIOR_WINDOW = 20
PRIOR_CACHE = "panyue_factor_prism_vq_priors"         # export_priors.py → factor result/research
PRIOR_SETS = {"jkp13": "prior_jkp13", "rq10": "prior_rq10", "style6": "prior_style6_excess"}
M = {
    # 复权价 = 原始价 × 复权因子 (与 *_adj matrix 的派生公式相同; 云端未建 *_adj, 直接按定义算)
    "open": "ricequant_cn_eq_stock_quote_1d_open",
    "high": "ricequant_cn_eq_stock_quote_1d_high",
    "low": "ricequant_cn_eq_stock_quote_1d_low",
    "close": "ricequant_cn_eq_stock_quote_1d_close",
    "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
    "volume": "ricequant_cn_eq_stock_quote_1d_volume",
    "turnover": "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
    "member": "gild_cn_eq_stock_universe_1d_hs300_member",
}
EPS = 1e-12


def _log(msg: str) -> None:
    print(f"[pack {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _flat(m: pd.DataFrame) -> pd.DataFrame:
    if isinstance(m.index, pd.MultiIndex):
        m = m.droplevel([n for n in m.index.names if n != "biz_date"])
    m.index = pd.to_datetime(m.index)
    m = m[~m.index.duplicated(keep="last")].sort_index()
    m.columns = [str(c) for c in m.columns]
    return m


# ---------------------------------------------------------------------------
# rolling helpers on [D, S] float64 arrays (NaN-aware, min_periods=1)
# ---------------------------------------------------------------------------
def _win(x: np.ndarray, d: int) -> np.ndarray:
    pad = np.full((d - 1, x.shape[1]), np.nan)
    return sliding_window_view(np.vstack([pad, x]), d, axis=0)      # [D, S, d] view


def _df(x: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame(x)


def r_mean(x, d):
    return _df(x).rolling(d, min_periods=1).mean().to_numpy()


def r_std(x, d):
    return _df(x).rolling(d, min_periods=1).std().to_numpy()        # ddof=1


def r_sum(x, d):
    s = _df(x).rolling(d, min_periods=1).sum().to_numpy()
    cnt = _df(~np.isnan(x)).rolling(d, min_periods=1).sum().to_numpy()
    s[cnt == 0] = np.nan                                             # pandas 全缺返回 0, Qlib 为 NaN
    return s


def r_max(x, d):
    return _df(x).rolling(d, min_periods=1).max().to_numpy()


def r_min(x, d):
    return _df(x).rolling(d, min_periods=1).min().to_numpy()


def r_quantile(x, d, q):
    return _df(x).rolling(d, min_periods=1).quantile(q).to_numpy()


def r_rank(x, d):
    out = _df(x).rolling(d, min_periods=1).rank(pct=True).to_numpy()
    out[np.isnan(x)] = np.nan
    return out


def r_corr(a, b, d):
    wa, wb = _win(a, d), _win(b, d)
    valid = ~(np.isnan(wa) | np.isnan(wb))
    n = valid.sum(-1).astype(float)
    xa, xb = np.where(valid, wa, 0.0), np.where(valid, wb, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        ma, mb = xa.sum(-1) / n, xb.sum(-1) / n
        da, db = np.where(valid, wa - ma[..., None], 0.0), np.where(valid, wb - mb[..., None], 0.0)
        cov = (da * db).sum(-1)
        va, vb = (da * da).sum(-1), (db * db).sum(-1)
        out = cov / np.sqrt(va * vb)
    out[(n < 2) | (va <= 1e-20) | (vb <= 1e-20)] = np.nan
    return out


def r_regression(y, d):
    """slope / r² / 末点残差: 窗口内对位置 0..d-1 做 OLS (只用有效点, 至少 2 个)。"""
    w = _win(y, d)
    valid = ~np.isnan(w)
    pos = np.arange(d, dtype=float)
    n = valid.sum(-1).astype(float)
    yv = np.where(valid, w, 0.0)
    xv = np.where(valid, pos, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx, my = xv.sum(-1) / n, yv.sum(-1) / n
        dx = np.where(valid, pos - mx[..., None], 0.0)
        dy = np.where(valid, w - my[..., None], 0.0)
        sxx, sxy, syy = (dx * dx).sum(-1), (dx * dy).sum(-1), (dy * dy).sum(-1)
        slope = sxy / sxx
        r2 = sxy * sxy / (sxx * syy)
        intercept = my - slope * mx
        resi = y - (intercept + slope * (d - 1))
    bad = (n < 2) | (sxx <= 0)
    slope[bad] = np.nan
    resi[bad] = np.nan
    r2[bad | (syy <= 1e-20)] = np.nan
    return slope, r2, resi


def r_idx(x, d, first_idx, fn):
    """IdxMax/IdxMin: 1 起的窗口内位置, 窗口起点按上市首日截断 (Qlib 序列从首日开始)。"""
    w = _win(x, d)
    allnan = np.isnan(w).all(-1)
    filled = np.where(np.isnan(w), -np.inf if fn == "max" else np.inf, w)
    pos = (filled.argmax(-1) if fn == "max" else filled.argmin(-1)).astype(float)
    t = np.arange(x.shape[0])[:, None]
    lead = np.clip(first_idx[None, :] - (t - d + 1), 0, None)
    out = pos + 1.0 - lead
    out[allnan] = np.nan
    return out


def _nan_before_first(x: np.ndarray, first_idx: np.ndarray) -> np.ndarray:
    t = np.arange(x.shape[0])[:, None]
    return np.where(t < first_idx[None, :], np.nan, x)


def alpha158_block(o, h, l, c, v, vwap, first_idx) -> np.ndarray:
    """一组股票的 Alpha158 → [D, S, 158] float32。输入 float64 [D, S], 停牌/上市前为 NaN。"""
    feats: dict[str, np.ndarray] = {}
    hl = h - l + EPS
    feats["KMID"] = (c - o) / o
    feats["KLEN"] = (h - l) / o
    feats["KMID2"] = (c - o) / hl
    feats["KUP"] = (h - np.fmax(o, c)) / o
    feats["KUP2"] = (h - np.fmax(o, c)) / hl
    feats["KLOW"] = (np.fmin(o, c) - l) / o
    feats["KLOW2"] = (np.fmin(o, c) - l) / hl
    feats["KSFT"] = (2 * c - h - l) / o
    feats["KSFT2"] = (2 * c - h - l) / hl
    feats["OPEN0"], feats["HIGH0"], feats["LOW0"], feats["VWAP0"] = o / c, h / c, l / c, vwap / c

    c1 = np.vstack([np.full((1, c.shape[1]), np.nan), c[:-1]])
    v1 = np.vstack([np.full((1, v.shape[1]), np.nan), v[:-1]])
    dc = c - c1
    dv = v - v1
    up = _nan_before_first(np.where(np.isnan(dc), np.nan, np.fmax(dc, 0.0)), first_idx)
    dn = _nan_before_first(np.where(np.isnan(dc), np.nan, np.fmax(-dc, 0.0)), first_idx)
    absdc = np.abs(dc)
    vup = np.where(np.isnan(dv), np.nan, np.fmax(dv, 0.0))
    vdn = np.where(np.isnan(dv), np.nan, np.fmax(-dv, 0.0))
    absdv = np.abs(dv)
    # Qlib 比较算子对 NaN 返回 False (0); 上市前没有行 → NaN
    with np.errstate(invalid="ignore"):
        gt = _nan_before_first((c > c1).astype(float), first_idx)
        lt = _nan_before_first((c < c1).astype(float), first_idx)
        logv = np.log(v + 1)
        ret1 = c / c1
        logvr = np.log(v / v1 + 1)
        wv = np.abs(c / c1 - 1) * v

    for d in WINDOWS:
        feats[f"ROC{d}"] = np.vstack([np.full((d, c.shape[1]), np.nan), c[:-d]]) / c
        feats[f"MA{d}"] = r_mean(c, d) / c
        feats[f"STD{d}"] = r_std(c, d) / c
        slope, r2, resi = r_regression(c, d)
        feats[f"BETA{d}"], feats[f"RSQR{d}"], feats[f"RESI{d}"] = slope / c, r2, resi / c
        hmax, lmin = r_max(h, d), r_min(l, d)
        feats[f"MAX{d}"], feats[f"MIN{d}"] = hmax / c, lmin / c
        feats[f"QTLU{d}"] = r_quantile(c, d, 0.8) / c
        feats[f"QTLD{d}"] = r_quantile(c, d, 0.2) / c
        feats[f"RANK{d}"] = r_rank(c, d)
        feats[f"RSV{d}"] = (c - lmin) / (hmax - lmin + EPS)
        imax, imin = r_idx(h, d, first_idx, "max"), r_idx(l, d, first_idx, "min")
        feats[f"IMAX{d}"], feats[f"IMIN{d}"], feats[f"IMXD{d}"] = imax / d, imin / d, (imax - imin) / d
        feats[f"CORR{d}"] = r_corr(c, logv, d)
        feats[f"CORD{d}"] = r_corr(ret1, logvr, d)
        cntp, cntn = r_mean(gt, d), r_mean(lt, d)
        feats[f"CNTP{d}"], feats[f"CNTN{d}"], feats[f"CNTD{d}"] = cntp, cntn, cntp - cntn
        sabs = r_sum(absdc, d) + EPS
        sp, sn = r_sum(up, d), r_sum(dn, d)
        feats[f"SUMP{d}"], feats[f"SUMN{d}"], feats[f"SUMD{d}"] = sp / sabs, sn / sabs, (sp - sn) / sabs
        feats[f"VMA{d}"] = r_mean(v, d) / (v + EPS)
        feats[f"VSTD{d}"] = r_std(v, d) / (v + EPS)
        feats[f"WVMA{d}"] = r_std(wv, d) / (r_mean(wv, d) + EPS)
        vabs = r_sum(absdv, d) + EPS
        vsp, vsn = r_sum(vup, d), r_sum(vdn, d)
        feats[f"VSUMP{d}"], feats[f"VSUMN{d}"], feats[f"VSUMD{d}"] = vsp / vabs, vsn / vabs, (vsp - vsn) / vabs

    out = np.stack([feats[n] for n in FEATURE_NAMES], axis=-1).astype(np.float32)
    out[~np.isfinite(out)] = np.nan
    t = np.arange(out.shape[0])[:, None]
    out[t < first_idx[None, :]] = np.nan
    return out


def robust_fit(x: np.ndarray, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Qlib RobustZScoreNorm.fit: 中位数 + 1.4826·(MAD + EPS)。x [N, F]。"""
    sample = x[rows]
    med = np.nanmedian(sample, axis=0)
    mad = np.nanmedian(np.abs(sample - med), axis=0)
    return med, (mad + EPS) * 1.4826


def robust_apply(x: np.ndarray, med, scale) -> np.ndarray:
    y = np.clip((x - med) / scale, -3, 3)
    y[np.isnan(y)] = 0.0
    return y.astype(np.float32)


def prior_cumulative(daily: pd.DataFrame, dates: pd.DatetimeIndex, window: int = PRIOR_WINDOW) -> pd.DataFrame:
    """式 B.1: shift(1) → log1p → window 日滚动和 (要求满 window 个) → expm1; 先按本地交易日历对齐。"""
    r = daily.reindex(dates)
    return np.expm1(np.log1p(r.shift(1)).rolling(window, min_periods=window).sum())


_G: dict = {}


def _feat_job(blk: tuple[int, int]) -> tuple[int, int, float, str]:
    i, j = blk
    t1 = time.time()
    g = _G
    arr = alpha158_block(g["o"][:, i:j], g["h"][:, i:j], g["l"][:, i:j], g["c"][:, i:j], g["v"][:, i:j],
                         g["vwap"][:, i:j], g["first_idx"][i:j]).astype(np.float32, copy=False)
    path = f"{g['dir']}/blk_{i:06d}.npy"
    np.save(path, arr)
    return i, j, time.time() - t1, path


def _code_sha() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _save(path: Path, arr: np.ndarray) -> None:
    tmp = path.with_name(path.name + ".tmp.npy")
    np.save(tmp, arr)
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    ap.add_argument("--start", default="2008-01-01")
    ap.add_argument("--end", required=True)
    ap.add_argument("--max-symbols", type=int, default=0, help="冒烟: 只取前 N 只")
    ap.add_argument("--block", type=int, default=120, help="每批计算的股票数 (控内存)")
    ap.add_argument("--prior-root", type=Path, default=None,
                    help="先验日收益目录; 默认 factor 研究结果域 prism_vq_priors (云端该域只读, 用 rounds/<round>/inputs/priors)")
    ap.add_argument("--member-from-inputs", action="store_true",
                    help="沪深300 成分读 <prior-root>/hs300_member.parquet (云端无新版 gild raw)")
    ap.add_argument("--member-file", type=Path, default=None,
                    help="r3 全 A: 训练股票池读该 parquet (bool, 日期 × 股票, 项目根相对路径), 优先于 --member-from-inputs")
    ap.add_argument("--workers", type=int, default=1, help="Alpha158 分块并行进程数 (fork, 各进程写同一 memmap 的不同列块)")
    ap.add_argument("--raw", action="store_true",
                    help="r2 逐年滚动: 存未标准化特征 feat_raw.npy 与未标准化先验 prior_raw_<v>_w<W>.npy, 标准化交给训练器按模型年做")
    ap.add_argument("--n-labels", type=int, default=N_LABELS, help="远期收益标签个数 RET_1D..RET_nD")
    ap.add_argument("--prior-windows", type=int, nargs="+", default=[PRIOR_WINDOW], help="--raw 时先验累计窗口")
    args = ap.parse_args(argv)

    out = PROJECT / "rounds" / args.round / "cache" / "pack"
    out.mkdir(parents=True, exist_ok=True)
    ad = MatrixAdapter()
    t0 = time.time()
    from quant_core.runtime.paths import research_result_dir
    prior_root = args.prior_root or research_result_dir("factor", "panyue", "prism_vq_priors")
    if not prior_root.is_absolute():
        prior_root = ROOT / prior_root
    member_file = (args.member_file if args.member_file is None or args.member_file.is_absolute()
                   else ROOT / args.member_file)
    names = {k: v for k, v in M.items() if not (k == "member" and (args.member_from_inputs or member_file))}
    raw = {k: _flat(ad.get_matrix(v)) for k, v in names.items()}
    if member_file:                 # r3: 全 A 可投股票 (export_r3_inputs.py 本地导出)
        raw["member"] = _flat(pd.read_parquet(member_file).astype("float64"))
    elif args.member_from_inputs:   # 同一 matrix 本地经 MatrixAdapter 导出 (export_priors.py), 随输入包携带
        raw["member"] = _flat(pd.read_parquet(prior_root / "hs300_member.parquet").astype("float64"))
    _log(f"matrix 载入 {time.time() - t0:.0f}s: " + ", ".join(f"{k}{raw[k].shape}" for k in raw))

    dates = raw["close"].index[(raw["close"].index >= args.start) & (raw["close"].index <= args.end)]
    member = raw["member"].reindex(dates).fillna(0) > 0.5
    train_mask = (dates >= FIT_START)
    symbols = sorted(member.columns[member.loc[train_mask].any(axis=0)])
    if args.max_symbols:
        symbols = symbols[: args.max_symbols]
    member = member.reindex(columns=symbols, fill_value=False)
    D, S = len(dates), len(symbols)
    _log(f"日期 {D} ({dates[0].date()}~{dates[-1].date()}), 股票 {S}, 每日成分中位数 {int(member.sum(1).median())}")

    def grid(k):
        return raw[k].reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)

    adj = grid("adj_factor")
    o, h, l, c = (grid(k) * adj for k in ("open", "high", "low", "close"))
    vol, tov = grid("volume"), grid("turnover")
    susp = raw["suspended"].reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)
    dead = (np.nan_to_num(susp, nan=0.0) > 0.5) | ~(vol > 0) | np.isnan(c)
    with np.errstate(invalid="ignore", divide="ignore"):
        v_adj = vol / adj
        vwap = tov / vol * adj
    for arr in (o, h, l, c, v_adj, vwap):
        arr[dead] = np.nan
    has = ~np.isnan(c)
    first_idx = np.where(has.any(0), has.argmax(0), D).astype(np.int32)
    _log(f"停牌/零量置空 {dead.mean():.2%} 格; 无行情股票 {(first_idx >= D).sum()}")

    # labels RET_{h+1}D = C_{t+h+1}/C_{t+1} − 1 (复权收盘, 停牌为 NaN)
    n_labels = args.n_labels
    labels = np.full((D, S, n_labels), np.nan, dtype=np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        for hh in range(n_labels):
            a = np.full_like(c, np.nan)
            b = np.full_like(c, np.nan)
            a[: D - hh - 1] = c[hh + 1:]
            b[: D - 1] = c[1:]
            labels[..., hh] = (a / b - 1).astype(np.float32)

    blocks = [(i, min(S, i + args.block)) for i in range(0, S, args.block)]
    if args.workers > 1:
        # fork 继承行情数组; 各进程把自己的块存临时文件, 主进程在内存里拼成整块后一次顺序写盘。
        # 不直接拼进网络盘上的 memmap: 每块按日期要跨步写 D 次, Lakebase 上实测 3 分钟只拼进 3 块。
        assert args.raw, "并行构建只用于 --raw (r2/r3); 标准化路径要原地改 memmap"
        blk_dir = out / "blocks.tmp"
        blk_dir.mkdir(exist_ok=True)
        full = np.empty((D, S, 158), dtype=np.float32)
        _G.update(o=o, h=h, l=l, c=c, v=v_adj, vwap=vwap, first_idx=first_idx, dir=str(blk_dir))
        import multiprocessing as mp
        with mp.get_context("fork").Pool(args.workers) as pool:
            for k, (i, j, sec, path) in enumerate(pool.imap_unordered(_feat_job, blocks)):
                full[:, i:j, :] = np.load(path)
                os.remove(path)
                if k % 10 == 0 or k == len(blocks) - 1:
                    _log(f"Alpha158 {k + 1}/{len(blocks)} 块 (股票 {i}:{j} {sec:.0f}s)")
        blk_dir.rmdir()
        t1 = time.time()
        np.save(out / "feat.tmp.npy", full)
        _log(f"特征写盘 {full.nbytes / 2**30:.1f} GiB {time.time() - t1:.0f}s")
        feat = full
    else:
        feat = np.lib.format.open_memmap(out / "feat.tmp.npy", mode="w+", dtype=np.float32, shape=(D, S, 158))
        for i, j in blocks:
            t1 = time.time()
            feat[:, i:j, :] = alpha158_block(o[:, i:j], h[:, i:j], l[:, i:j], c[:, i:j], v_adj[:, i:j], vwap[:, i:j],
                                             first_idx[i:j])
            _log(f"Alpha158 股票 {i}:{j} {time.time() - t1:.0f}s")
        feat.flush()
    if args.raw:
        return _finish_raw(args, out, feat, dates, symbols, member, first_idx, labels, prior_root, t0)

    # 稳健标准化: 拟合样本 = 训练期内当日成分股行 (Qlib handler 行即成分行)
    fit_rows_2d = member.to_numpy() & ((dates >= FIT_START) & (dates <= FIT_END))[:, None]
    flat = feat.reshape(D * S, 158)
    med, scale = robust_fit(flat, fit_rows_2d.reshape(-1))
    for i in range(0, D, 256):
        feat[i:i + 256] = robust_apply(feat[i:i + 256], med, scale)
    feat.flush()
    del feat
    os.replace(out / "feat.tmp.npy", out / "feat.npy")
    _log(f"特征标准化完成 (拟合样本 {int(fit_rows_2d.sum())} 行)")

    # priors
    prior_meta = {}
    weights = member.to_numpy().sum(1)
    fit_dates = (dates >= FIT_START) & (dates <= FIT_END)
    for variant, key in PRIOR_SETS.items():
        daily = pd.read_parquet(prior_root / f"{key}.parquet")
        daily.index = pd.to_datetime(daily.index)
        cum = prior_cumulative(daily.astype("float64"), dates)
        arr = cum.to_numpy()
        rows = np.repeat(np.arange(D)[fit_dates], weights[fit_dates])      # 按当日成分数加权 (Qlib 行复制)
        pmed, pscale = robust_fit(arr, rows)
        _save(out / f"prior_{variant}.npy", robust_apply(arr, pmed, pscale))
        first_valid = cum.dropna(how="any").index.min()
        prior_meta[variant] = {"columns": [str(x) for x in cum.columns], "median": pmed.tolist(),
                               "scale": pscale.tolist(),
                               "first_full_date": None if pd.isna(first_valid) else str(first_valid.date()),
                               "last_daily_date": str(daily.index.max().date())}
        _log(f"先验 {variant}: P={arr.shape[1]} 首个完整日 {prior_meta[variant]['first_full_date']} "
             f"日收益末日 {prior_meta[variant]['last_daily_date']}")

    _save(out / "labels.npy", labels)
    _save(out / "member.npy", member.to_numpy())
    _save(out / "first_idx.npy", first_idx)
    meta = {
        "round": args.round, "dates": [str(d.date()) for d in dates], "symbols": symbols,
        "feature_names": list(FEATURE_NAMES), "n_labels": n_labels, "fit": [FIT_START, FIT_END],
        "feature_median": med.tolist(), "feature_scale": scale.tolist(), "priors": prior_meta,
        "matrices": M, "member_from_inputs": bool(args.member_from_inputs), "prior_root": str(prior_root.relative_to(ROOT)) if prior_root.is_relative_to(ROOT) else str(prior_root),
        "build_pack_sha256": _code_sha(), "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    tmp = out / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out / "meta.json")
    _log(f"完成 → {out} ({time.time() - t0:.0f}s)")
    return 0


def _finish_raw(args, out, feat, dates, symbols, member, first_idx, labels, prior_root, t0) -> int:
    """r2: 不做标准化 (每个模型年的统计量只能用它自己的训练期拟合, 由训练器做)。"""
    del feat
    os.replace(out / "feat.tmp.npy", out / "feat_raw.npy")
    prior_meta = {}
    for variant, key in PRIOR_SETS.items():
        daily = pd.read_parquet(prior_root / f"{key}.parquet")
        daily.index = pd.to_datetime(daily.index)
        prior_meta[variant] = {"last_daily_date": str(daily.index.max().date()), "windows": {}}
        for w in args.prior_windows:
            cum = prior_cumulative(daily.astype("float64"), dates, w)
            _save(out / f"prior_raw_{variant}_w{w}.npy", cum.to_numpy().astype(np.float32))
            first_valid = cum.dropna(how="any").index.min()
            prior_meta[variant]["columns"] = [str(x) for x in cum.columns]
            prior_meta[variant]["windows"][str(w)] = None if pd.isna(first_valid) else str(first_valid.date())
        _log(f"先验 {variant}: 完整首日 {prior_meta[variant]['windows']} 日收益末日 {prior_meta[variant]['last_daily_date']}")
    _save(out / "labels.npy", labels)
    _save(out / "member.npy", member.to_numpy())
    _save(out / "first_idx.npy", first_idx)
    meta = {
        "round": args.round, "raw": True, "dates": [str(d.date()) for d in dates], "symbols": symbols,
        "feature_names": list(FEATURE_NAMES), "n_labels": int(labels.shape[2]), "priors": prior_meta,
        "prior_windows": list(args.prior_windows), "matrices": M, "member_from_inputs": bool(args.member_from_inputs),
        "member_file": str(args.member_file) if args.member_file else None,
        "build_pack_sha256": _code_sha(), "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    tmp = out / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out / "meta.json")
    _log(f"完成 (raw) → {out} ({time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
