"""PRISM-VQ r7 日内 K 线 Alpha158 特征构建 (SPEC.4.29, SPEC.5.1)。

在跳板机 quant01 (CPU / 大内存) 运行。经 MatrixAdapter 读 30 分钟固定时钟行情 (6 个字段 × 8 个时段, 米筐 1 分钟线聚合) 与
日线复权因子 / 停牌标记, 合并成每日 B 根 K 线 (B = 8: 30 分钟线; B = 4: 一小时线 = 相邻两个时段合并), 用与日线训练包同一份
公式代码 (build_pack.alpha158_block) 逐根计算 158 个特征。日期与股票轴取自既有日线训练包 (--base-round), 样本、标签、成分、
先验都沿用该训练包, 本脚本只多产出一份特征:

    rounds/r7_bars/<名字>/
      feat_bars.npy        float32 [D × B, S, 158]  未标准化 (缺失为 NaN); 行序 = 日期为主、日内时段为次
      first_idx_bar.npy    int32   [S]              该股首根有行情的 K 线下标 (窗口不足时补首行)
      meta.json            日期 / 代码 / 每日根数 / 时段合并方式 / 覆盖率 / 与日线行情的对账 / 代码指纹

K 线合并 (SPEC.4.29): 开 = 首个有值时段的开, 高 = 各时段高的最大, 低 = 各时段低的最小, 收 = 末个有值时段的收,
成交额 = 各时段之和, 成交量 = 各时段 "成交额 ÷ 均价" 之和 (零成交时段记 0), 均价 = 成交额 ÷ 成交量。
复权与缺失同日线训练包: 价格 × 当日复权因子, 成交量 ÷ 当日复权因子; 当日停牌、或该根成交量为 0、或收盘缺失 → 六个输入置空。
滚动窗口按根数 (5 / 10 / 20 / 30 / 60 根), 跨日与跨午休的相邻两根按相邻处理。

用法 (AQH 根目录, PYTHONPATH=项目根):
    python factor/panyue/prism_vq_research/exploration/build_pack_intraday.py --name h60 --bars-per-day 4 --workers 28
    python .../build_pack_intraday.py --name m30 --bars-per-day 8 --workers 28
    python .../build_pack_intraday.py selftest          # 合成数据自测 (不读 matrix)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pack as BP  # noqa: E402  (只引用公式与取数辅助函数, 不改动)

PROJECT = Path(__file__).resolve().parents[1]
FIELDS = ("open", "high", "low", "close", "amount", "avgprice")
N_SLOT = 8
M30 = "ricequant_cn_cs_quote_30m_{field}_slot{slot}"
DAILY = {"adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor", "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
         "close": "ricequant_cn_eq_stock_quote_1d_close", "high": "ricequant_cn_eq_stock_quote_1d_high",
         "low": "ricequant_cn_eq_stock_quote_1d_low", "volume": "ricequant_cn_eq_stock_quote_1d_volume"}
_G: dict = {}


def slot_groups(bars_per_day: int) -> list[tuple[int, ...]]:
    """每根 K 线由哪些 30 分钟时段合并而成 (上午 4 段、下午 4 段, 不跨午休)。"""
    assert bars_per_day in (2, 4, 8), "每日根数只支持 8 (30 分钟) / 4 (一小时) / 2 (半日)"
    k = N_SLOT // bars_per_day
    return [tuple(range(b * k, (b + 1) * k)) for b in range(bars_per_day)]


def _first_valid(x: np.ndarray) -> np.ndarray:
    """沿时段轴 (axis=1) 取首个非空值; 全空为 NaN。x [D, k, S]。"""
    out = np.full((x.shape[0], x.shape[2]), np.nan)
    for j in range(x.shape[1] - 1, -1, -1):
        out = np.where(np.isnan(x[:, j]), out, x[:, j])
    return out


def _last_valid(x: np.ndarray) -> np.ndarray:
    out = np.full((x.shape[0], x.shape[2]), np.nan)
    for j in range(x.shape[1]):
        out = np.where(np.isnan(x[:, j]), out, x[:, j])
    return out


def merge_bars(slots: dict[str, np.ndarray], bars_per_day: int) -> dict[str, np.ndarray]:
    """slots[字段] [D, 8, S] (不复权) → 每日 B 根 K 线的 open / high / low / close / amount / volume, 各 [D, B, S]。"""
    with np.errstate(invalid="ignore", divide="ignore"):
        ap = slots["avgprice"]
        vol = np.where(ap > 0, slots["amount"] / ap, np.where(slots["amount"] == 0, 0.0, np.nan))   # 零成交时段记 0
    D, _, S = slots["close"].shape
    out = {k: np.full((D, bars_per_day, S), np.nan) for k in ("open", "high", "low", "close", "amount", "volume")}
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)          # 全空时段的 nanmax / nanmin
        for b, g in enumerate(slot_groups(bars_per_day)):
            sl = list(g)
            out["open"][:, b] = _first_valid(slots["open"][:, sl])
            out["close"][:, b] = _last_valid(slots["close"][:, sl])
            out["high"][:, b] = np.nanmax(slots["high"][:, sl], axis=1)
            out["low"][:, b] = np.nanmin(slots["low"][:, sl], axis=1)
            for k, src in (("amount", slots["amount"][:, sl]), ("volume", vol[:, sl])):
                s = np.nansum(src, axis=1)
                s[np.isnan(src).all(axis=1)] = np.nan
                out[k][:, b] = s
    return out


def bar_inputs(bars: dict[str, np.ndarray], adj: np.ndarray, susp: np.ndarray):
    """复权 + 置空 + 展平成 [T = D × B, S] 的六个输入 (o, h, l, c, v, vwap) 与首根下标。"""
    D, B, S = bars["close"].shape
    a = adj[:, None, :]
    o, h, l, c = (bars[k] * a for k in ("open", "high", "low", "close"))
    vol, amt = bars["volume"], bars["amount"]
    dead = (np.nan_to_num(susp, nan=0.0) > 0.5)[:, None, :] | ~(vol > 0) | np.isnan(c)
    with np.errstate(invalid="ignore", divide="ignore"):
        v_adj = vol / a
        vwap = amt / vol * a
    arrs = [o, h, l, c, v_adj, vwap]
    for x in arrs:
        x[np.broadcast_to(dead, x.shape)] = np.nan
    arrs = [x.reshape(D * B, S) for x in arrs]
    has = ~np.isnan(arrs[3])
    first_idx = np.where(has.any(0), has.argmax(0), D * B).astype(np.int32)
    return arrs, first_idx, float(dead.mean())


def _job(blk: tuple[int, int]):
    i, j = blk
    t1 = time.time()
    g = _G
    arr = BP.alpha158_block(g["o"][:, i:j], g["h"][:, i:j], g["l"][:, i:j], g["c"][:, i:j], g["v"][:, i:j],
                            g["vwap"][:, i:j], g["first_idx"][i:j]).astype(np.float32, copy=False)
    return i, j, time.time() - t1, arr


def compute_features(arrs, first_idx, workers: int, block: int) -> np.ndarray:
    o, h, l, c, v, vwap = arrs
    T, S = c.shape
    feat = np.empty((T, S, len(BP.FEATURE_NAMES)), dtype=np.float32)
    blocks = [(i, min(S, i + block)) for i in range(0, S, block)]
    _G.update(o=o, h=h, l=l, c=c, v=v, vwap=vwap, first_idx=first_idx)
    if workers > 1:
        import multiprocessing as mp
        with mp.get_context("fork").Pool(workers) as pool:
            for k, (i, j, sec, arr) in enumerate(pool.imap_unordered(_job, blocks)):
                feat[:, i:j, :] = arr
                if k % 10 == 0 or k == len(blocks) - 1:
                    BP._log(f"Alpha158 {k + 1}/{len(blocks)} 块 (股票 {i}:{j} {sec:.0f}s)")
    else:
        for i, j, sec, arr in map(_job, blocks):
            feat[:, i:j, :] = arr
    return feat


def _sha(*paths: Path) -> str:
    hh = hashlib.sha256()
    for p in paths:
        hh.update(p.read_bytes())
    return hh.hexdigest()[:16]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="产物目录名 rounds/r7_bars/<name>/ (如 h60 / m30)")
    ap.add_argument("--bars-per-day", type=int, required=True, choices=(2, 4, 8))
    ap.add_argument("--base-round", default="r2", help="提供日期 / 股票轴的日线训练包轮次")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--block", type=int, default=8, help="每批计算的股票数 (控内存)")
    ap.add_argument("--max-symbols", type=int, default=0, help="冒烟: 只取前 N 只")
    ap.add_argument("--min-last-coverage", type=float, default=0.8, help="末日成分股有 K 线的比例低于此值即失败 (防止在截断的数据上训练)")
    ap.add_argument("--start-date", default=None, help="SPEC.4.33: 只算该日及之后的日期 (尾段; 滚动窗口最长 60 根, 起点之后约 60 根为预热, "
                    "预热之后与全历史计算相同)。本机只有近段 30 分钟行情、只需延伸段特征时用")
    ap.add_argument("--end-date", default=None, help="SPEC.4.33: 日期轴截到该日 (日内行情没有覆盖到训练包末日时, 与同样截断的训练包配套使用)")
    ap.add_argument("--daily-file", default=None, help="SPEC.4.33: 日线输入 (复权因子 / 停牌 / 开高低收量) 改读 export-daily 导出的文件 "
                    "(云端日线 matrix 没有覆盖到轴末端时用); 与本机 matrix 重叠的部分做逐值核对")
    args = ap.parse_args(argv)

    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    base = PROJECT / "rounds" / args.base_round / "cache" / "pack"
    meta0 = json.loads((base / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta0["dates"])
    symbols = list(meta0["symbols"])
    member = np.load(base / "member.npy")
    if args.max_symbols:
        symbols, member = symbols[: args.max_symbols], member[:, : args.max_symbols]
    if args.end_date:
        keep = np.asarray(dates <= pd.Timestamp(args.end_date))
        assert keep.any() and keep[: keep.sum()].all(), "end-date 须截出日期轴的一个前缀"
        dates, member = dates[keep], member[keep]
    if args.start_date:
        keep = np.asarray(dates >= pd.Timestamp(args.start_date))
        assert keep.any() and keep[-keep.sum():].all(), "start-date 须截出日期轴的一个后缀"
        dates, member = dates[keep], member[keep]
    D, S, B = len(dates), len(symbols), args.bars_per_day
    out = PROJECT / "rounds" / "r7_bars" / args.name
    out.mkdir(parents=True, exist_ok=True)
    BP._log(f"轴取自 {args.base_round}: 日期 {D} ({dates[0].date()}~{dates[-1].date()}), 股票 {S}; 每日 {B} 根, 时段合并 {slot_groups(B)}")

    ad = MatrixAdapter()
    lo, hi = str(dates[0].date()), str(dates[-1].date())

    def grid(name: str) -> np.ndarray:
        try:                                    # 只读需要的日期与股票 (全市场 5000 多列里取几百列)
            m = ad.get_matrix(name, start=lo, end=hi, columns=symbols)
        except TypeError:                       # 旧版 MatrixAdapter 不支持切片参数: 整表读入再裁剪
            m = ad.get_matrix(name)
        m = BP._flat(m)
        return m.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)

    slots = {}
    for f in FIELDS:
        slots[f] = np.stack([grid(M30.format(field=f, slot=k)) for k in range(N_SLOT)], axis=1)       # [D, 8, S]
        BP._log(f"30 分钟行情 {f}: 有值占比 {np.isfinite(slots[f]).mean():.1%} ({time.time() - t0:.0f}s)")
    daily_src = "matrix"
    if args.daily_file:
        z = np.load(args.daily_file, allow_pickle=False)
        assert [str(x) for x in z["symbols"]] == symbols, "日线输入文件的股票轴与训练包不一致"
        fd = pd.to_datetime([str(x) for x in z["dates"]])
        pos = fd.get_indexer(dates)
        assert (pos >= 0).all(), f"日线输入文件缺日期: {[str(d.date()) for d in dates[pos < 0][:5]]}"
        daily = {k: z[k][pos].astype(np.float64) for k in DAILY}
        chk = {}
        for k, name in DAILY.items():                   # 与本机 (运行处) 已有的 matrix 逐值核对重叠部分
            try:
                m = grid(name)
            except Exception as e:  # noqa: BLE001
                chk[k] = f"matrix 读不到 ({type(e).__name__})"
                continue
            both = np.isfinite(m) & np.isfinite(daily[k])
            bad = both & ~np.isclose(m, daily[k], rtol=1e-9, atol=1e-9)
            last = dates[np.nonzero(np.isfinite(m).any(axis=1))[0].max()].date() if np.isfinite(m).any() else None
            chk[k] = {"重叠格": int(both.sum()), "不一致格": int(bad.sum()), "matrix 末日": str(last),
                      "仅文件有值": int((np.isfinite(daily[k]) & ~np.isfinite(m)).sum()), "仅 matrix 有值": int((np.isfinite(m) & ~np.isfinite(daily[k])).sum())}
            assert bad.sum() <= 1e-4 * max(1, both.sum()), f"日线输入文件与 matrix 不一致: {k} {chk[k]}"
        BP._log(f"日线输入取自文件 {args.daily_file}; 与 matrix 核对: {chk}")
        daily_src = {"file": Path(args.daily_file).name, "sha256": _sha(Path(args.daily_file)), "check_vs_matrix": chk}
    else:
        daily = {k: grid(v) for k, v in DAILY.items()}
    last_ok = [int(np.nonzero(np.isfinite(slots["close"][:, k]).any(axis=1))[0].max()) for k in range(N_SLOT)]
    BP._log(f"各时段最后有值日: {[str(dates[i].date()) for i in last_ok]}")

    # 与日线行情对账 (不复权): 末段收盘 = 日收盘, 各段高低的极值 = 日高低, 各段成交量之和 = 日成交量
    with np.errstate(invalid="ignore", divide="ignore"):
        c_last = _last_valid(slots["close"])
        h_max, l_min = np.nanmax(np.where(np.isnan(slots["high"]), -np.inf, slots["high"]), axis=1), \
            np.nanmin(np.where(np.isnan(slots["low"]), np.inf, slots["low"]), axis=1)
        vol_k = np.where(slots["avgprice"] > 0, slots["amount"] / slots["avgprice"], 0.0)
        v_sum = np.nansum(vol_k, axis=1)
        live = member & (daily["volume"] > 0) & np.isfinite(c_last)
        recon = {"收盘一致 (差 ≤ 0.005 元)": float((np.abs(c_last - daily["close"]) <= 0.005)[live].mean()),
                 "最高一致": float((np.abs(h_max - daily["high"]) <= 0.005)[live].mean()),
                 "最低一致": float((np.abs(l_min - daily["low"]) <= 0.005)[live].mean()),
                 "成交量一致 (相对差 ≤ 0.1%)": float((np.abs(v_sum / daily["volume"] - 1) <= 1e-3)[live].mean()),
                 "成分股有成交日里有日内行情的比例": float((member & (daily["volume"] > 0) & np.isfinite(c_last)).sum()
                                             / max(1, (member & (daily["volume"] > 0)).sum()))}
    BP._log("与日线行情对账 (成分股·有成交日): " + ", ".join(f"{k} {v:.2%}" for k, v in recon.items()))

    bars = merge_bars(slots, B)
    del slots
    arrs, first_idx, dead_share = bar_inputs(bars, daily["adj_factor"], daily["suspended"])
    del bars
    has_bar = np.isfinite(arrs[3]).reshape(D, B, S)
    cover = (has_bar.all(axis=1) & member).sum(1) / np.maximum(member.sum(1), 1)          # 当日成分股里 B 根齐全的比例
    cov_year = pd.Series(cover, index=dates).groupby(dates.year).mean().round(4).to_dict()
    BP._log(f"置空 (停牌 / 零成交 / 缺失) {dead_share:.2%} 格; 无行情股票 {(first_idx >= D * B).sum()}; "
            f"成分股当日 K 线齐全比例 (逐年均值): {cov_year}")
    last_cov = float(cover[-1])
    if last_cov < args.min_last_coverage:
        raise SystemExit(f"末日 {dates[-1].date()} 成分股 K 线齐全比例只有 {last_cov:.1%} (< {args.min_last_coverage:.0%}): 日内行情没有覆盖到训练包末日, 先补数据")

    t1 = time.time()
    feat = compute_features(arrs, first_idx, args.workers, args.block)
    BP._log(f"Alpha158 完成 {time.time() - t1:.0f}s; 特征有值占比 {np.isfinite(feat).mean():.1%}")
    t1 = time.time()
    np.save(out / "feat_bars.tmp.npy", feat)
    (out / "feat_bars.tmp.npy").replace(out / "feat_bars.npy")
    np.save(out / "first_idx_bar.npy", first_idx)
    here = Path(__file__).resolve().parent
    (out / "meta.json").write_text(json.dumps({
        "dates": [str(d.date()) for d in dates], "symbols": symbols, "bars_per_day": B, "slot_groups": slot_groups(B),
        "feature_names": list(BP.FEATURE_NAMES), "windows_in_bars": list(BP.WINDOWS), "base_round": args.base_round,
        "shape": list(feat.shape), "dead_share": dead_share, "member_full_bar_coverage_by_year": cov_year,
        "last_day_coverage": last_cov, "slot_last_date": [str(dates[i].date()) for i in last_ok], "daily_reconcile": recon,
        "matrices": {"bars": M30, "daily": DAILY}, "daily_source": daily_src, "end_date": args.end_date, "start_date": args.start_date, "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "code": {"build_pack_intraday.py": _sha(here / "build_pack_intraday.py"), "build_pack.py": _sha(here / "build_pack.py")},
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    BP._log(f"写盘 {feat.nbytes / 2**30:.1f} GiB {time.time() - t1:.0f}s → {out}; 总计 {time.time() - t0:.0f}s")
    return 0


def export_daily(argv) -> int:
    """SPEC.4.33: 把某个训练包日期 × 股票轴上的日线输入 (DAILY 六项, 经 MatrixAdapter 读本机 matrix) 导出成一个文件,
    供日线 matrix 没有覆盖到轴末端的机器 (云端) 构建日内线特征用。"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-round", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from quant_core.matrix import MatrixAdapter
    meta0 = json.loads((PROJECT / "rounds" / a.base_round / "cache" / "pack" / "meta.json").read_text(encoding="utf-8"))
    dates, symbols = pd.to_datetime(meta0["dates"]), list(meta0["symbols"])
    ad = MatrixAdapter()
    arrs = {}
    for k, name in DAILY.items():
        m = BP._flat(ad.get_matrix(name, start=str(dates[0].date()), end=str(dates[-1].date()), columns=symbols))
        arrs[k] = m.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)
        last = dates[np.nonzero(np.isfinite(arrs[k]).any(axis=1))[0].max()].date()
        BP._log(f"{k}: 有值占比 {np.isfinite(arrs[k]).mean():.1%}, 末日 {last}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(a.out, dates=np.array([str(d.date()) for d in dates]), symbols=np.array(symbols), **arrs)
    BP._log(f"日线输入导出 → {a.out} ({Path(a.out).stat().st_size / 2**20:.0f} MiB), 轴 {a.base_round}: {len(dates)} 日 × {len(symbols)} 只")
    return 0


def selftest() -> int:
    """合成数据: ① 每日 1 根时, 合并 + 特征应与日线公式直接作用在日线上逐位相同; ② 一小时线 = 两段合并的口径; ③ 置空规则。"""
    rng = np.random.default_rng(0)
    D, S = 90, 6
    px = 10 * np.exp(np.cumsum(rng.normal(0, 0.004, (D, N_SLOT, S)).reshape(D * N_SLOT, S), axis=0)).reshape(D, N_SLOT, S)
    op = px * (1 + rng.normal(0, 0.001, px.shape))
    hi, lo = np.maximum(px, op) * 1.002, np.minimum(px, op) * 0.998
    vol = rng.integers(1000, 9000, px.shape).astype(float)
    vol[5, 2, 1] = 0.0                                    # 一个零成交时段
    vol[7, :, 3] = 0.0                                    # 一只股票全天零成交
    amt = vol * (hi + lo) / 2
    with np.errstate(invalid="ignore", divide="ignore"):
        ap = np.where(vol > 0, amt / vol, np.nan)
    slots = {"open": op, "high": hi, "low": lo, "close": px, "amount": amt, "avgprice": ap}
    slots = {k: v.copy() for k, v in slots.items()}
    for k in slots:
        slots[k][:3, :, 5] = np.nan                       # 一只股票前 3 天未上市
    adj = np.ones((D, S))
    adj[40:, 0] = 2.0                                     # 第 40 天起复权因子翻倍 (除权)
    susp = np.zeros((D, S))
    susp[20, 2] = 1.0                                     # 一天停牌

    # ② 一小时线合并口径
    b4 = merge_bars(slots, 4)
    assert np.allclose(b4["open"][10, 1, 0], op[10, 2, 0]) and np.allclose(b4["close"][10, 1, 0], px[10, 3, 0])
    assert np.allclose(b4["high"][10, 3, 4], max(hi[10, 6, 4], hi[10, 7, 4])) and np.allclose(b4["low"][10, 0, 4], min(lo[10, 0, 4], lo[10, 1, 4]))
    assert np.allclose(b4["volume"][10, 2, 2], vol[10, 4, 2] + vol[10, 5, 2]) and np.allclose(b4["amount"][10, 2, 2], amt[10, 4, 2] + amt[10, 5, 2])
    assert np.allclose(b4["volume"][5, 1, 1], vol[5, 3, 1])           # 零成交时段记 0, 该根仍有另一段的成交量
    assert np.isnan(b4["close"][0, 0, 5]) and np.isnan(b4["volume"][1, 2, 5])
    b8 = merge_bars(slots, 8)
    vol_exp = vol.copy()
    vol_exp[:3, :, 5] = np.nan                            # 未上市: 成交量缺失 (不是 0)
    assert np.array_equal(np.isnan(b8["volume"]), np.isnan(vol_exp)) and np.allclose(np.nan_to_num(b8["volume"]), np.nan_to_num(vol_exp))
    assert np.allclose(np.nan_to_num(b8["close"]), np.nan_to_num(slots["close"]))

    # ③ 置空: 停牌日、零成交的根、未上市
    arrs, first_idx, _ = bar_inputs(merge_bars(slots, 4), adj, susp)
    c = arrs[3].reshape(D, 4, S)
    assert np.isnan(c[20, :, 2]).all() and np.isnan(c[7, :, 3]).all() and np.isfinite(c[5, 1, 1]) and first_idx[5] == 3 * 4 and first_idx[0] == 0
    assert np.allclose(c[41, 0, 0], px[41, 1, 0] * 2.0) and np.allclose(arrs[4].reshape(D, 4, S)[41, 0, 0], (vol[41, 0, 0] + vol[41, 1, 0]) / 2.0)
    b8in, f8, _ = bar_inputs(merge_bars(slots, 8), adj, susp)
    assert np.isnan(b8in[3].reshape(D, 8, S)[5, 2, 1])                 # 30 分钟线: 零成交的那一根置空

    # ① 每日 2 根 / 4 根的特征 = 同一公式直接作用在合并后的序列上 (并行与串行一致, 分块不改值)
    f_ser = compute_features(arrs, first_idx, workers=1, block=2)
    f_par = compute_features(arrs, first_idx, workers=2, block=4)
    ref = BP.alpha158_block(*arrs, first_idx)
    assert f_ser.shape == (D * 4, S, 158) and np.array_equal(np.nan_to_num(f_ser), np.nan_to_num(f_par))
    assert np.allclose(np.nan_to_num(f_ser), np.nan_to_num(ref), atol=1e-6)
    names = list(BP.FEATURE_NAMES)
    t = 50 * 4 + 2                                        # 第 50 天第 3 根 (股票 4): 逐项手算几个特征
    cc, oo = arrs[3][:, 4], arrs[0][:, 4]
    assert abs(f_ser[t, 4, names.index("KMID")] - (cc[t] - oo[t]) / oo[t]) < 1e-6
    assert abs(f_ser[t, 4, names.index("ROC5")] - cc[t - 5] / cc[t]) < 1e-6                 # 窗口按根数: 5 根之前
    assert abs(f_ser[t, 4, names.index("MA60")] - cc[t - 59: t + 1].mean() / cc[t]) < 1e-5   # 60 根 = 15 个交易日
    assert np.isnan(f_ser[: 3 * 4, 5]).all() and np.isfinite(f_ser[3 * 4 + 1, 5, names.index("KMID")])
    print("SELFTEST PASS (K 线合并口径 / 复权与置空 / 窗口按根数 / 并行与串行一致)")
    return 0


if __name__ == "__main__":
    raise SystemExit(selftest() if sys.argv[1:2] == ["selftest"] else export_daily(sys.argv[2:]) if sys.argv[1:2] == ["export-daily"] else main())
