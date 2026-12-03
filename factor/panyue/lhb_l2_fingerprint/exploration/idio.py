"""跨日季节性滤波 (SPEC §4.19 三): 第二层的半小时特征 → 相对该股票自己过去 60 日同一时段的特异波动。

只读本地第二层 (.data/tmp/lhbfp_grid/feat/), 不读 NAS。对每个 (股票, 方向, 特征, 半小时块):
    参照窗 = 此前 60 个交易日 (不含当日) 同一块的取值, 有效天数 ≥ 20;  q20 / q50 / q80 = 参照窗分位
    特异波动 u = (x − q50) ÷ max(q80 − q20, 下限), 截尾 ±5;  下限 = 当日全市场各股票 (q80 − q20) 的 5% 分位 (分位只用过去数据)
x 缺失 (该块委托不足 30 笔) 或参照窗不足 → u 记缺失, 下游按 0 (= 正常) 处理。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/idio.py build SZ [起始日 截止日]
产出 (试验缓存, 非持久, 不入 git): logs/runs/lhb_l2_trial/idio/idio_<市场>.npy  [交易日, 股票, 16 = 方向 × 半小时块, 特征]  + idio_<市场>.json (各轴)
"""
from __future__ import annotations

import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).parent))
import dagg as D  # noqa: E402
import intraday as I  # noqa: E402

OUT = I.OUT / "idio"
START, END = "20221201", "20241231"           # 2024 年试验: 训练最早用到 2023-04, 再往前留 60 个交易日的参照窗
REF, MIN_REF, CLIP, FLOOR_Q = 60, 20, 5.0, 0.05
SIDES = ("buy", "sell")
NB = len(I.HALF)                               # 8 个半小时块
EXTRA = ["ln_n_ord", "ln_w_amt", "fill_ratio"]  # 活跃度量: ln 委托笔数、ln 委托金额、成交金额 ÷ 委托金额
FEATS = I.FEATS + EXTRA
NJ, NF = len(SIDES) * NB, len(FEATS)
PROCS = 6


def days(market: str, lo: str, hi: str) -> list[str]:
    ds = sorted(f.stem.split("_")[2] for f in (D.C.GRID / "feat").glob(f"feat_{market}_*.parquet"))
    return [d for d in ds if lo <= d <= hi]


def read_day(date: str, market: str) -> pd.DataFrame:
    t = pq.read_table(D.feat_file(date, market), columns=["thscode", "side", "w", "n_ord", "w_amt", "w_fill"] + I.FEATS, filters=[("w", ">=", I.HALF[0]), ("w", "<=", I.HALF[-1])]).to_pandas()
    t["ln_n_ord"] = np.log(t["n_ord"].where(t["n_ord"] > 0))
    t["ln_w_amt"] = np.log(t["w_amt"].where(t["w_amt"] > 0))
    t["fill_ratio"] = (t["w_fill"] / t["w_amt"]).where(t["w_amt"] > 0)
    few = t["n_ord"] < I.MIN_ORDERS            # 委托不足 30 笔的块整行缺失 (与第二层其余特征的口径一致)
    t.loc[few, FEATS] = np.nan
    return t


def _panel(args: tuple) -> tuple[int, int, float]:
    """一个 (方向 × 块, 特征) 面板 [交易日 × 股票] 的滤波。"""
    path_x, path_u, shape, j, f = args
    x = pd.DataFrame(np.array(np.load(path_x, mmap_mode="r")[:, :, j, f], dtype=np.float64))
    roll = x.shift(1).rolling(REF, min_periods=MIN_REF)
    q20, q50, q80 = roll.quantile(0.2), roll.quantile(0.5), roll.quantile(0.8)
    spread = (q80 - q20).to_numpy()
    with np.errstate(all="ignore"):
        floor = np.nanquantile(np.where(spread > 0, spread, np.nan), FLOOR_Q, axis=1, keepdims=True)   # 逐日: 全市场 5% 分位
        floor = np.where(np.isfinite(floor), floor, np.nan)
        u = (x.to_numpy() - q50.to_numpy()) / np.maximum(spread, floor)
    u = np.clip(u, -CLIP, CLIP).astype(np.float32)
    out = np.load(path_u, mmap_mode="r+")
    out[:, :, j, f] = u
    out.flush()
    return j, f, float(np.isfinite(u).mean())


def build(market: str, lo: str = START, hi: str = END) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ds = days(market, lo, hi)
    t0 = time.time()
    codes: set[str] = set()
    for d in ds:
        codes.update(pq.read_table(D.feat_file(d, market), columns=["thscode"]).column("thscode").unique().to_pylist())
    codes = sorted(codes)
    ci = pd.Index(codes)
    shape = (len(ds), len(codes), NJ, NF)
    px, pu = OUT / f"raw_{market}.npy", OUT / f"idio_{market}.npy.tmp"
    x = np.lib.format.open_memmap(px, mode="w+", dtype=np.float32, shape=shape)
    x[:] = np.nan
    sidx = {s: k for k, s in enumerate(SIDES)}
    for k, d in enumerate(ds):
        t = read_day(d, market)
        i = ci.get_indexer(t["thscode"])
        j = t["side"].map(sidx).to_numpy() * NB + (t["w"].to_numpy() - I.HALF[0])
        x[k, i, j, :] = t[FEATS].to_numpy(dtype=np.float32)
        if k % 100 == 0:
            print(f"  读入 {d} ({k + 1}/{len(ds)}), {time.time() - t0:.0f}s", flush=True)
    x.flush(); del x
    u = np.lib.format.open_memmap(pu, mode="w+", dtype=np.float32, shape=shape)
    u[:] = np.nan
    u.flush(); del u
    print(f"[{market}] {len(ds)} 天 × {len(codes)} 只 × {NJ} × {NF}; 读入用时 {time.time() - t0:.0f}s; 开始滤波", flush=True)
    jobs = [(str(px), str(pu), shape, j, f) for j in range(NJ) for f in range(NF)]
    cover = np.zeros((NJ, NF))
    with Pool(PROCS) as pool:
        for n, (j, f, c) in enumerate(pool.imap_unordered(_panel, jobs, chunksize=4)):
            cover[j, f] = c
            if n % 100 == 0:
                print(f"  滤波 {n + 1}/{len(jobs)}, {time.time() - t0:.0f}s", flush=True)
    pu.replace(OUT / f"idio_{market}.npy")
    px.unlink()
    meta = {"market": market, "days": ds, "codes": codes, "sides": list(SIDES), "blocks": I.HALF, "feats": FEATS, "ref": REF, "min_ref": MIN_REF, "clip": CLIP,
            "layout": "[day, code, side*8+block, feat]", "cover_by_feat": dict(zip(FEATS, np.round(cover.mean(axis=0), 4).tolist()))}
    (OUT / f"idio_{market}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"[{market}] 完成, 用时 {time.time() - t0:.0f}s; 有值占比 (全部交易日, 含参照窗未满的头 20 日) {cover.mean():.3f}", flush=True)


def load(market: str) -> tuple[np.ndarray, dict]:
    meta = json.loads((OUT / f"idio_{market}.json").read_text(encoding="utf-8"))
    return np.load(OUT / f"idio_{market}.npy", mmap_mode="r"), meta


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "build":
        build(sys.argv[2], *(sys.argv[3:5] if len(sys.argv) >= 5 else ()))
    else:
        print(__doc__)
