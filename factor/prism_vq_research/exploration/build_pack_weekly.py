"""PRISM-VQ r8 周线 Alpha158 特征构建 (SPEC.4.30)。

在跳板机 quant01 (CPU / 大内存) 运行。经 MatrixAdapter 读日线行情 (开 / 高 / 低 / 收 / 复权因子 / 成交量 / 成交额 / 停牌),
先逐日复权并按日线口径置空, 再把 "以每个交易日为终点的 N 个交易日" 聚合成一根 K 线 (N = 5: 周线)。按 "交易日序号除以 N 的余数"
分成 N 条互不重叠的周线序列 (锚点相位), 各自用与日线训练包同一份公式代码 (build_pack.alpha158_block) 逐根计算 158 个特征,
再按终点日放回一张表。日期与股票轴取自既有日线训练包 (--base-round), 样本、标签、成分、先验都沿用该训练包:

    rounds/r8_bars/<名字>/
      feat_bars.npy        float32 [D, S, 158]  未标准化 (缺失为 NaN); 第 d 行 = 以第 d 个交易日为终点的那根 K 线
      first_idx_bar.npy    int32   [S]          该股首个有行情日的下标 (训练器按同一相位补首根)
      meta.json            日期 / 代码 / 每根日数 (step_days) / 覆盖率 / 代码指纹

训练器 (train_r4.py, bars_root = r8_bars) 对 t 日取表中 t, t−N, …, t−N·(L−1) 这 L 行 (同一相位) 作为输入序列。

K 线聚合 (SPEC.4.30, 只用有效日 = 未停牌且有成交且收盘不缺): 开 = 首个有效日的开, 高 = 有效日最高的最大值, 低 = 有效日最低的最小值,
收 = 末个有效日的收, 成交量 = 有效日复权成交量之和, 均价 = 有效日成交额之和 ÷ 复权成交量之和; 窗口内全无有效日 → 六个输入置空。
滚动窗口按根数 (5 / 10 / 20 / 30 / 60 根)。N = 1 时与日线训练包的特征逐位相同 (对账用)。

用法 (AQH 根目录, PYTHONPATH=项目根):
    python factor/panyue/prism_vq_research/exploration/build_pack_weekly.py --name w5 --bar-days 5 --workers 28
    python .../build_pack_weekly.py --name d1chk --bar-days 1 --max-symbols 40 --check-against r2   # 与日线训练包对账
    python .../build_pack_weekly.py selftest          # 合成数据自测 (不读 matrix)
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
from numpy.lib.stride_tricks import sliding_window_view

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pack as BP  # noqa: E402  (只引用公式与取数辅助函数, 不改动)

PROJECT = Path(__file__).resolve().parents[1]
DAILY = {k: BP.M[k] for k in ("open", "high", "low", "close", "adj_factor", "volume", "turnover", "suspended")}
_G: dict = {}


def daily_inputs(g: dict[str, np.ndarray]):
    """日线 → 逐日复权并置空的 (o, h, l, c, 复权成交量, 成交额), 各 [D, S] float64。口径同 build_pack.main。"""
    adj = g["adj_factor"]
    o, h, l, c = (g[k] * adj for k in ("open", "high", "low", "close"))
    vol, amt = g["volume"], g["turnover"].copy()
    dead = (np.nan_to_num(g["suspended"], nan=0.0) > 0.5) | ~(vol > 0) | np.isnan(c)
    with np.errstate(invalid="ignore", divide="ignore"):
        v_adj = vol / adj
    for x in (o, h, l, c, v_adj, amt):
        x[dead] = np.nan
    return o, h, l, c, v_adj, amt, dead


def aggregate(o, h, l, c, v, amt, n: int):
    """以每个交易日为终点的 n 日 K 线 (只用有效日) → (o, h, l, c, v, vwap), 各 [D, S]。有效日 = 收盘不缺 (置空后)。"""
    D, S = c.shape

    def win(x):
        pad = np.vstack([np.full((n - 1, S), np.nan), x])
        return sliding_window_view(pad, n, axis=0)          # [D, S, n], 最后一维按时间先后

    cw = win(c)
    valid = np.isfinite(cw)
    anyv = valid.any(-1)
    first = valid.argmax(-1)
    last = n - 1 - valid[..., ::-1].argmax(-1)
    take = lambda x, pos: np.take_along_axis(win(x), pos[..., None], axis=-1)[..., 0]   # noqa: E731
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ow, cl = take(o, first), take(c, last)
        hw, lw = np.nanmax(win(h), axis=-1), np.nanmin(win(l), axis=-1)
        vw = np.nansum(np.where(valid, win(v), np.nan), axis=-1)
        aw = np.nansum(np.where(valid, win(amt), np.nan), axis=-1)
        vwap = aw / vw
    out = [ow, hw, lw, cl, vw, vwap]
    for x in out:
        x[~anyv] = np.nan
    return out


def phase_features(o, h, l, c, v, vwap, n: int) -> np.ndarray:
    """n 条锚点相位各算 Alpha158, 按终点日放回 → [D, S, 158] float32。"""
    D, S = c.shape
    out = np.full((D, S, len(BP.FEATURE_NAMES)), np.nan, dtype=np.float32)
    for p in range(n):
        rows = np.arange(p, D, n)
        if not len(rows):
            continue
        cp = c[rows]
        has = np.isfinite(cp)
        fi = np.where(has.any(0), has.argmax(0), len(rows)).astype(np.int32)
        out[rows] = BP.alpha158_block(o[rows], h[rows], l[rows], cp, v[rows], vwap[rows], fi)
    return out


def _job(blk: tuple[int, int]):
    i, j = blk
    t1 = time.time()
    g, n = _G, _G["n"]
    agg = aggregate(*(g[k][:, i:j] for k in ("o", "h", "l", "c", "v", "amt")), n)
    return i, j, time.time() - t1, phase_features(*agg, n)


def compute_features(daily: tuple, n: int, workers: int, block: int) -> np.ndarray:
    o, h, l, c, v, amt = daily
    D, S = c.shape
    feat = np.empty((D, S, len(BP.FEATURE_NAMES)), dtype=np.float32)
    blocks = [(i, min(S, i + block)) for i in range(0, S, block)]
    _G.update(o=o, h=h, l=l, c=c, v=v, amt=amt, n=n)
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
    ap.add_argument("--name", required=True, help="产物目录名 rounds/r8_bars/<name>/ (如 w5)")
    ap.add_argument("--bar-days", type=int, default=5, help="每根 K 线的交易日数 (5 = 周线; 1 = 日线, 只作对账)")
    ap.add_argument("--base-round", default="r2", help="提供日期 / 股票轴的日线训练包轮次")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--block", type=int, default=16, help="每批计算的股票数 (控内存)")
    ap.add_argument("--max-symbols", type=int, default=0, help="冒烟: 只取前 N 只")
    ap.add_argument("--check-against", default=None, help="对账: 与该轮次训练包的未标准化特征 feat_raw.npy 逐位比较 (须 --bar-days 1)")
    args = ap.parse_args(argv)

    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    n = args.bar_days
    base = PROJECT / "rounds" / args.base_round / "cache" / "pack"
    meta0 = json.loads((base / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta0["dates"])
    symbols = list(meta0["symbols"])
    member = np.load(base / "member.npy")
    if args.max_symbols:
        symbols, member = symbols[: args.max_symbols], member[:, : args.max_symbols]
    D, S = len(dates), len(symbols)
    out = PROJECT / "rounds" / "r8_bars" / args.name
    out.mkdir(parents=True, exist_ok=True)
    BP._log(f"轴取自 {args.base_round}: 日期 {D} ({dates[0].date()}~{dates[-1].date()}), 股票 {S}; 每根 {n} 个交易日, {n} 个锚点相位")

    ad = MatrixAdapter()
    lo, hi = str(dates[0].date()), str(dates[-1].date())

    def grid(name: str) -> np.ndarray:
        try:
            m = ad.get_matrix(name, start=lo, end=hi, columns=symbols)
        except TypeError:
            m = ad.get_matrix(name)
        m = BP._flat(m)
        return m.reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)

    g = {k: grid(v) for k, v in DAILY.items()}
    BP._log("日线 matrix 载入 " + ", ".join(f"{k} 有值 {np.isfinite(x).mean():.1%}" for k, x in g.items()) + f" ({time.time() - t0:.0f}s)")
    o, h, l, c, v, amt, dead = daily_inputs(g)
    del g
    has = ~np.isnan(c)
    first_idx = np.where(has.any(0), has.argmax(0), D).astype(np.int32)
    BP._log(f"停牌 / 零成交置空 {dead.mean():.2%} 格; 无行情股票 {(first_idx >= D).sum()}")

    t1 = time.time()
    feat = compute_features((o, h, l, c, v, amt), n, args.workers, args.block)
    BP._log(f"Alpha158 完成 {time.time() - t1:.0f}s; 特征有值占比 {np.isfinite(feat).mean():.1%}")

    # 覆盖统计: 成分股当日那根 K 线里有效日的个数
    cnt = sliding_window_view(np.vstack([np.zeros((n - 1, S)), has.astype(np.int8)]), n, axis=0).sum(-1)
    live = member & has
    full_share = pd.Series(((cnt == n) & member).sum(1) / np.maximum(member.sum(1), 1), index=dates).groupby(dates.year).mean().round(4).to_dict()
    mean_days = float(cnt[member].mean())
    BP._log(f"成分股当日那根 K 线的有效日数均值 {mean_days:.3f} / {n}; {n} 日全有效的比例 (逐年): {full_share}")

    recon = None
    if args.check_against:
        assert n == 1, "对账只在 --bar-days 1 时有意义"
        ref = np.load(PROJECT / "rounds" / args.check_against / "cache" / "pack" / "feat_raw.npy", mmap_mode="r")
        ref_fi = np.load(PROJECT / "rounds" / args.check_against / "cache" / "pack" / "first_idx.npy")
        r = np.asarray(ref[:, :S], dtype=np.float32)
        same_nan = np.isnan(r) == np.isnan(feat)
        diff = np.abs(np.nan_to_num(r) - np.nan_to_num(feat))
        recon = {"缺失位置一致比例": float(same_nan.mean()), "最大绝对差": float(diff.max()),
                 "逐位相同比例": float(((diff == 0) & same_nan).mean()), "首日下标一致": bool((ref_fi[:S] == first_idx).all())}
        BP._log(f"与 {args.check_against} 日线特征对账 (成分股 {int(live.sum())} 格): {recon}")

    t1 = time.time()
    np.save(out / "feat_bars.tmp.npy", feat)
    (out / "feat_bars.tmp.npy").replace(out / "feat_bars.npy")
    np.save(out / "first_idx_bar.npy", first_idx)
    here = Path(__file__).resolve().parent
    (out / "meta.json").write_text(json.dumps({
        "dates": [str(d.date()) for d in dates], "symbols": symbols, "bars_per_day": 1, "step_days": n,
        "feature_names": list(BP.FEATURE_NAMES), "windows_in_bars": list(BP.WINDOWS), "base_round": args.base_round,
        "shape": list(feat.shape), "dead_share": float(dead.mean()), "member_mean_valid_days": mean_days,
        "member_full_bar_share_by_year": full_share, "reconcile_daily": recon, "matrices": DAILY,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "code": {"build_pack_weekly.py": _sha(here / "build_pack_weekly.py"), "build_pack.py": _sha(here / "build_pack.py")},
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    BP._log(f"写盘 {feat.nbytes / 2**30:.1f} GiB {time.time() - t1:.0f}s → {out}; 总计 {time.time() - t0:.0f}s")
    return 0


def selftest() -> int:
    """合成数据: ① 聚合口径逐项手算 (部分停牌 / 全周停牌 / 上市首周 / 除权); ② n = 1 与日线公式逐位相同;
    ③ 相位布局: 表中第 t 行 = 手工按相位切出的周线序列上的 Alpha158; ④ 按根数的窗口; ⑤ 并行与串行一致。"""
    rng = np.random.default_rng(0)
    D, S = 400, 6
    px = 10 * np.exp(np.cumsum(rng.normal(0, 0.01, (D, S)), axis=0))
    op = px * (1 + rng.normal(0, 0.003, px.shape))
    hi, lo = np.maximum(px, op) * 1.01, np.minimum(px, op) * 0.99
    vol = rng.integers(1000, 9000, px.shape).astype(float)
    tov = vol * (hi + lo) / 2
    susp = np.zeros((D, S))
    susp[100, 1] = 1.0                          # 股票 1: 周内一天停牌
    susp[200:205, 2] = 1.0                      # 股票 2: 整周停牌 (终点 204 的那根全空)
    vol[150, 3] = 0.0                           # 股票 3: 一天零成交
    adj = np.ones((D, S))
    adj[120:, 0] = 2.0                          # 股票 0: 第 120 天除权, 复权因子翻倍
    g = {"open": op, "high": hi, "low": lo, "close": px, "adj_factor": adj, "volume": vol, "turnover": tov, "suspended": susp}
    g = {k: x.copy() for k, x in g.items()}
    for k in ("open", "high", "low", "close", "volume", "turnover"):
        g[k][:30, 5] = np.nan                   # 股票 5: 第 30 天上市
    o, h, l, c, v, amt, dead = daily_inputs(g)
    assert dead[100, 1] and dead[150, 3] and dead[:30, 5].all() and not dead[30, 5]

    # ① 聚合口径
    ow, hw, lw, cw, vw, vwap = aggregate(o, h, l, c, v, amt, 5)
    t, s = 102, 1                               # 覆盖 98..102, 其中 100 停牌
    ok = [98, 99, 101, 102]
    assert np.isclose(ow[t, s], op[98, s]) and np.isclose(cw[t, s], px[102, s])
    assert np.isclose(hw[t, s], hi[ok, s].max()) and np.isclose(lw[t, s], lo[ok, s].min())
    assert np.isclose(vw[t, s], vol[ok, s].sum()) and np.isclose(vwap[t, s], tov[ok, s].sum() / vol[ok, s].sum())
    t, s = 100, 1                               # 终点日本身停牌: 收 = 末个有效日 99
    assert np.isclose(cw[t, s], px[99, s]) and np.isclose(vw[t, s], vol[96:100, s].sum())
    assert all(np.isnan(x[204, 2]) for x in (ow, hw, lw, cw, vw, vwap)) and np.isfinite(cw[205, 2]) and np.isclose(vw[205, 2], vol[205, 2])
    assert np.isclose(vw[152, 3], vol[[148, 149, 151, 152], 3].sum())          # 零成交日不计入
    assert np.isnan(cw[29, 5]) and np.isclose(cw[31, 5], px[31, 5]) and np.isclose(ow[31, 5], op[30, 5]) and np.isclose(vw[31, 5], vol[30:32, 5].sum())
    t, s = 122, 0                               # 跨除权日: 118, 119 复权因子 1, 120..122 为 2 → 先逐日复权再聚合
    assert np.isclose(ow[t, s], op[118, s]) and np.isclose(cw[t, s], px[122, s] * 2)
    assert np.isclose(vw[t, s], vol[118:120, s].sum() + vol[120:123, s].sum() / 2)
    assert np.isclose(vwap[t, s], tov[118:123, s].sum() / vw[t, s])
    assert np.isclose(hw[t, s], max(hi[118:120, s].max(), 2 * hi[120:123, s].max()))

    # ② n = 1 与日线公式逐位相同 (日线 vwap = 成交额 ÷ 复权成交量)
    has = ~np.isnan(c)
    fi = np.where(has.any(0), has.argmax(0), D).astype(np.int32)
    with np.errstate(invalid="ignore", divide="ignore"):
        ref = BP.alpha158_block(o, h, l, c, v, amt / v, fi)
    f1 = compute_features((o, h, l, c, v, amt), 1, workers=1, block=4)
    assert np.array_equal(np.isnan(ref), np.isnan(f1)) and np.array_equal(np.nan_to_num(ref), np.nan_to_num(f1))

    # ③ 相位布局 + ④ 按根数窗口
    f5 = compute_features((o, h, l, c, v, amt), 5, workers=1, block=4)
    names = list(BP.FEATURE_NAMES)
    for t in (233, 234, 237):
        rows = np.arange(t % 5, D, 5)           # t 所在相位的全部终点日
        k = int(np.nonzero(rows == t)[0][0])
        agg = [x[rows] for x in aggregate(o, h, l, c, v, amt, 5)]
        hp = np.isfinite(agg[3])
        manual = BP.alpha158_block(*agg, np.where(hp.any(0), hp.argmax(0), len(rows)).astype(np.int32))
        assert np.array_equal(np.nan_to_num(manual[k]), np.nan_to_num(f5[t]))
    t, s = 300, 4
    assert abs(f5[t, s, names.index("ROC5")] - cw[t - 25, s] / cw[t, s]) < 1e-6           # 5 根之前 = 25 个交易日前
    assert abs(f5[t, s, names.index("MA60")] - cw[t - 295: t + 1: 5, s].mean() / cw[t, s]) < 1e-5
    assert abs(f5[t, s, names.index("KMID")] - (cw[t, s] - ow[t, s]) / ow[t, s]) < 1e-6
    assert abs(f5[t, s, names.index("VWAP0")] - vwap[t, s] / cw[t, s]) < 1e-6
    # 整周停牌那根: K 线形态与除以收盘的特征为空 (滚动计数类与日线停牌日同口径, 可有值); 上市前全空
    assert np.isnan(f5[204, 2, [names.index(x) for x in ("KMID", "OPEN0", "MA5", "ROC5")]]).all()
    assert np.isnan(f5[:30, 5]).all() and np.isfinite(f5[30, 5, names.index("KMID")])

    # ⑤ 并行与串行一致
    fp = compute_features((o, h, l, c, v, amt), 5, workers=2, block=2)
    assert np.array_equal(np.nan_to_num(fp), np.nan_to_num(f5)) and np.array_equal(np.isnan(fp), np.isnan(f5))
    print("SELFTEST PASS (周线聚合口径 / 日线逐位一致 / 相位布局 / 窗口按根数 / 并行与串行一致)")
    return 0


if __name__ == "__main__":
    raise SystemExit(selftest() if sys.argv[1:2] == ["selftest"] else main())
