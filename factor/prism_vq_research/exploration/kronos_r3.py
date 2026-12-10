"""PRISM-VQ r3 对照: Kronos 冻结表征 + 岭回归 (SPEC.4.8)。

三步, 均在 AQH 根目录运行, 产物落 rounds/r3/kronos/ 与 rounds/r3/preds/kronos_<模型>/l120/:

  ohlcv    跳板机 001 (~/.venvs/aqh-cpu, 需 quant_core): 读日线 matrix, 按 r3 训练包的日期 / 股票轴
           导出 kronos/ohlcv.npy  float32 [股票, 日期, 6] (开高低收复权价、复权量、成交额; 停牌 / 零量为 NaN)
  embed    GPU Pod (/lakebase/envs/torch29-cu128-py310, 只需 numpy/pandas/torch): 按股票分片, 每只股票
           对每个可投日取最近 120 根有效日线 → 分词器编码 → 主干最后一根 K 线隐状态
           → kronos/emb/<模型>/shard{i}_of{n}.npz  (emb float16 [N, d], day int32 [N], sym int32 [N])
  readout  跳板机 001 (CPU): 逐模型年岭回归 (标签 / 切分同 r3), 验证年选惩罚系数, 拼接打分
  selftest 本机: 合成训练包上跑 embed + readout, 并逐窗核对批量表征与逐窗直算一致

用法:
  python .../kronos_r3.py ohlcv
  python .../kronos_r3.py embed --model small --shard 0 --n-shards 8 --device cuda:0
  python .../kronos_r3.py readout --model small
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PROJECT = HERE.parent
L = 120                                   # 用户 2026-11-30: 回看 120 根有效日线
H = 5                                     # r3 周度标签: RET_5D = C_{t+5}/C_{t+1} − 1
N_AUX = 10                                # r3 训练行要求 RET_1D..RET_10D 全部有值 (同 train_r2)
TRAIN_START = "2010-02-02"                # r3 训练起点 (SPEC.4.7)
YEARS = list(range(2016, 2027))
C_GRID = (1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0)
MODELS = {"small": "Kronos-small", "base": "Kronos-base"}
CLIP = 5.0


def log(msg: str) -> None:
    print(f"[kronos {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def paths(round_dir: Path) -> dict:
    k = round_dir / "kronos"
    return {"pack": round_dir / "cache" / "pack", "kronos": k, "ohlcv": k / "ohlcv.npy",
            "weights": round_dir / "inputs" / "kronos", "emb": k / "emb", "preds": round_dir / "preds"}


# ---------------------------------------------------------------------------
# ohlcv: matrix → [股票, 日期, 6]
# ---------------------------------------------------------------------------
def cmd_ohlcv(a) -> int:
    sys.path.insert(0, str(HERE))
    import build_pack as bp
    from quant_core.matrix import MatrixAdapter
    p = paths(a.round_dir)
    meta = json.loads((p["pack"] / "meta.json").read_text(encoding="utf-8"))
    dates, symbols = pd.to_datetime(meta["dates"]), meta["symbols"]
    t0 = time.time()
    ad = MatrixAdapter()
    keys = ("open", "high", "low", "close", "adj_factor", "volume", "turnover", "suspended")
    raw = {k: bp._flat(ad.get_matrix(bp.M[k])) for k in keys}
    log(f"matrix 载入 {time.time() - t0:.0f}s")

    def grid(k):
        return raw[k].reindex(index=dates, columns=symbols).to_numpy(dtype=np.float64)

    adj = grid("adj_factor")
    o, h, l, c = (grid(k) * adj for k in ("open", "high", "low", "close"))
    vol, tov = grid("volume"), grid("turnover")
    dead = (np.nan_to_num(grid("suspended"), nan=0.0) > 0.5) | ~(vol > 0) | np.isnan(c)   # 同 build_pack
    with np.errstate(invalid="ignore", divide="ignore"):
        v_adj = vol / adj
    x = np.stack([o, h, l, c, v_adj, tov], axis=-1)                                          # [D, S, 6]
    x[dead] = np.nan
    x[~np.isfinite(x).all(-1)] = np.nan
    out = np.ascontiguousarray(x.transpose(1, 0, 2)).astype(np.float32)                     # [S, D, 6]
    p["kronos"].mkdir(parents=True, exist_ok=True)
    tmp = p["ohlcv"].with_suffix(".tmp.npy")
    np.save(tmp, out)
    os.replace(tmp, p["ohlcv"])
    valid = np.isfinite(out[..., 3])
    (p["kronos"] / "ohlcv_meta.json").write_text(json.dumps({
        "shape": list(out.shape), "axis": "symbol, date, [open, high, low, close, volume_adj, amount]",
        "dates": [str(dates[0].date()), str(dates[-1].date())], "n_symbols": len(symbols),
        "valid_share": float(valid.mean())}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"完成 {out.shape}, 有效 K 线占比 {valid.mean():.2%}, {time.time() - t0:.0f}s")
    return 0


# ---------------------------------------------------------------------------
# embed: 冻结 Kronos 表征
# ---------------------------------------------------------------------------
def stamps(dates: pd.DatetimeIndex) -> np.ndarray:
    """官方 calc_time_stamps: [minute, hour, weekday, day, month]; 日线的分钟 / 小时为 0。"""
    return np.stack([np.zeros(len(dates)), np.zeros(len(dates)), dates.weekday, dates.day, dates.month],
                    axis=-1).astype(np.float32)


def windows_for_symbol(x: np.ndarray, member_col: np.ndarray, start_idx: int):
    """x [D, 6] 一只股票 (停牌为 NaN); 返回 (目标日下标 [n], 窗口内日期下标 [n, L])。
    目标日 = 可投日 (member) 且 ≥ start_idx 且之前 (含当日) 至少 L 根有效 K 线; 窗口 = 最近 L 根有效 K 线。"""
    vidx = np.nonzero(np.isfinite(x).all(1))[0]
    if len(vidx) < L:
        return np.empty(0, np.int64), np.empty((0, L), np.int64)
    win = np.lib.stride_tricks.sliding_window_view(vidx, L)          # [n_valid − L + 1, L], 末列 = 目标日
    day = win[:, -1]
    keep = member_col[day] & (day >= start_idx)
    return day[keep], win[keep]


class Embedder:
    def __init__(self, weights: Path, model: str, device: str):
        import torch
        sys.path.insert(0, str(HERE))
        from kronos import Kronos, KronosTokenizer, load_local
        self.torch = torch
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        self.dev = torch.device(device)
        self.tok = load_local(KronosTokenizer, weights / "Kronos-Tokenizer-base").to(self.dev)
        self.model = load_local(Kronos, weights / MODELS[model]).to(self.dev)
        self.d = self.model.d_model

    def __call__(self, x: np.ndarray, st: np.ndarray) -> np.ndarray:
        """x [B, L, 6] 原始值, st [B, L, 5] → [B, d] float32。预处理照官方 KronosPredictor.predict。"""
        torch = self.torch
        with torch.inference_mode():
            xt = torch.from_numpy(x).to(self.dev)
            mean = xt.mean(1, keepdim=True)
            std = xt.std(1, keepdim=True, unbiased=False)               # np.std 口径
            xt = ((xt - mean) / (std + 1e-5)).clamp(-CLIP, CLIP)
            s1, s2 = self.tok.encode(xt, half=True)
            _, ctx = self.model.decode_s1(s1, s2, torch.from_numpy(st).to(self.dev))
            return ctx[:, -1, :].float().cpu().numpy()


def cmd_embed(a) -> int:
    p = paths(a.round_dir)
    meta = json.loads((p["pack"] / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta["dates"])
    member = np.load(p["pack"] / "member.npy")
    ohlcv = np.load(p["ohlcv"])                                       # [S, D, 6], 全部读入内存 (约 0.6 GB)
    S = ohlcv.shape[0]
    start_idx = int(dates.searchsorted(pd.Timestamp(a.start)))
    st_all = stamps(dates)
    emb = Embedder(p["weights"], a.model, a.device)
    out_dir = p["emb"] / a.model
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"shard{a.shard}_of{a.n_shards}.npz"
    if out.exists():
        log(f"已存在 {out}, 跳过")
        return 0
    syms = list(range(a.shard, S, a.n_shards))
    if a.max_symbols:
        syms = syms[: a.max_symbols]
    bufx, bufs, bufd, bufsym = [], [], [], []
    res_e, res_d, res_s = [], [], []
    n_buf, t0 = 0, time.time()

    def flush():
        nonlocal n_buf
        if not n_buf:
            return
        e = emb(np.concatenate(bufx), np.concatenate(bufs))
        res_e.append(e.astype(np.float16))
        res_d.append(np.concatenate(bufd).astype(np.int32))
        res_s.append(np.concatenate(bufsym).astype(np.int32))
        for b in (bufx, bufs, bufd, bufsym):
            b.clear()
        n_buf = 0

    for k, s in enumerate(syms):
        day, win = windows_for_symbol(ohlcv[s], member[:, s], start_idx)
        for i in range(0, len(day), a.batch):
            w = win[i:i + a.batch]
            bufx.append(ohlcv[s][w])
            bufs.append(st_all[w])
            bufd.append(day[i:i + a.batch])
            bufsym.append(np.full(len(w), s))
            n_buf += len(w)
            if n_buf >= a.batch:
                flush()
        if (k + 1) % 100 == 0:
            n_done = sum(len(r) for r in res_d) + n_buf
            log(f"{a.model} 分片 {a.shard}/{a.n_shards}: 股票 {k + 1}/{len(syms)}, 表征 {n_done}, {time.time() - t0:.0f}s")
    flush()
    e = np.concatenate(res_e) if res_e else np.empty((0, emb.d), np.float16)
    d = np.concatenate(res_d) if res_d else np.empty(0, np.int32)
    sy = np.concatenate(res_s) if res_s else np.empty(0, np.int32)
    tmp = out.with_suffix(".tmp.npz")
    with open(tmp, "wb") as f:                                        # 内存里拼好, 一次顺序写盘
        np.savez(f, emb=e, day=d, sym=sy)
    os.replace(tmp, out)
    log(f"完成 {out.name}: {len(d)} 行 × {emb.d} 维, {time.time() - t0:.0f}s")
    return 0


# ---------------------------------------------------------------------------
# readout: 逐模型年岭回归
# ---------------------------------------------------------------------------
def _rank_ic(pred: np.ndarray, ret: np.ndarray, day: np.ndarray) -> pd.Series:
    df = pd.DataFrame({"day": day, "pred": pred, "ret": ret}).dropna()
    r = df.groupby("day")[["pred", "ret"]].rank()
    r["day"] = df["day"]
    g = r.groupby("day")[["pred", "ret"]]
    return g.apply(lambda x: x["pred"].corr(x["ret"]) if len(x) > 2 else np.nan).dropna()


def _stats(E: np.ndarray, y: np.ndarray, rows: np.ndarray, chunk: int = 1_000_000) -> dict:
    """sufficient statistics (float64): n, Σx, Σxxᵀ, Σx·y, Σy。"""
    d = E.shape[1]
    st = {"n": 0, "sx": np.zeros(d), "sxx": np.zeros((d, d)), "sxy": np.zeros(d), "sy": 0.0}
    for i in range(0, len(rows), chunk):
        r = rows[i:i + chunk]
        x = E[r].astype(np.float64)
        yy = y[r].astype(np.float64)
        st["n"] += len(r)
        st["sx"] += x.sum(0)
        st["sxx"] += x.T @ x
        st["sxy"] += x.T @ yy
        st["sy"] += yy.sum()
    return st


def _sub(a: dict, b: dict) -> dict:
    return {k: a[k] - b[k] for k in a}


def _add(a: dict, b: dict) -> dict:
    return {k: a[k] + b[k] for k in a}


def load_emb(p: dict, model: str):
    files = sorted((p["emb"] / model).glob("shard*_of*.npz"))
    assert files, f"无表征文件 {p['emb'] / model}"
    n_of = {int(f.stem.split("_of")[1]) for f in files}
    assert len(n_of) == 1 and len(files) == n_of.pop(), f"分片不全: {[f.name for f in files]}"
    parts = [np.load(f) for f in files]
    E = np.concatenate([z["emb"] for z in parts])
    day = np.concatenate([z["day"] for z in parts]).astype(np.int64)
    sym = np.concatenate([z["sym"] for z in parts]).astype(np.int64)
    o = np.lexsort((sym, day))
    return E[o], day[o], sym[o]


def cmd_readout(a) -> int:
    p = paths(a.round_dir)
    meta = json.loads((p["pack"] / "meta.json").read_text(encoding="utf-8"))
    dates, symbols = pd.to_datetime(meta["dates"]), np.array(meta["symbols"])
    t0 = time.time()
    E, day, sym = load_emb(p, a.model)
    log(f"{a.model}: 表征 {E.shape} 载入 {time.time() - t0:.0f}s")
    labels = np.load(p["pack"] / "labels.npy")                       # 全读入内存 (约 2 GB), 避免随机读网络盘
    lab = np.asarray(labels[day, sym, :N_AUX], dtype=np.float32)
    del labels
    ret = lab[:, H - 1]
    full = ~np.isnan(lab).any(1)
    # 训练 / 验证目标: 当日截面 (有表征且标签齐全的股票) 内秩, (r − 0.5) × 3.46 (同 train_r2)
    y = np.full(len(day), np.nan, np.float32)
    df = pd.DataFrame({"day": day[full], "ret": ret[full]})
    y[np.nonzero(full)[0]] = ((df.groupby("day")["ret"].rank(pct=True) - 0.5) * 3.46).to_numpy()
    year = dates.year.to_numpy()[day]
    D = len(dates)
    # 每年最后 H 个交易日 (隔离带): 训练 / 验证段末尾剔除
    tail_day = {}
    for yy in np.unique(dates.year):
        idx = np.nonzero(dates.year == yy)[0]
        tail_day[int(yy)] = set(idx[-H:].tolist())
    start = int(dates.searchsorted(pd.Timestamp(TRAIN_START)))
    base_rows = full & (day >= start)
    year_full, year_tail = {}, {}
    for yy in range(dates.year.min(), YEARS[-1]):
        r = np.nonzero(base_rows & (year == yy))[0]
        if not len(r):
            continue
        tail = np.isin(day[r], list(tail_day[yy]))
        year_full[yy] = _stats(E, y, r)
        year_tail[yy] = _stats(E, y, r[tail])
    log(f"逐年统计量 {time.time() - t0:.0f}s")

    out_dir = p["preds"] / f"kronos_{a.model}" / f"l{L}"
    out_dir.mkdir(parents=True, exist_ok=True)
    frames, summary = [], []
    for Y in YEARS:
        tr_years = [yy for yy in year_full if yy <= Y - 2]
        va = np.nonzero(full & (year == Y - 1) & ~np.isin(day, list(tail_day.get(Y - 1, ()))))[0]
        te = np.nonzero(year == Y)[0]
        if not (tr_years and len(va) and len(te)):
            log(f"Y{Y}: 训练 / 验证 / 测试缺一, 跳过")
            continue
        st = year_full[tr_years[0]]
        for yy in tr_years[1:]:
            st = _add(st, year_full[yy])
        st = _sub(st, year_tail[Y - 2])
        n = st["n"]
        m = st["sx"] / n
        cov = st["sxx"] / n - np.outer(m, m)
        sd = np.sqrt(np.clip(np.diag(cov), 1e-12, None))
        ztz = (st["sxx"] - n * np.outer(m, m)) / np.outer(sd, sd)
        zty = (st["sxy"] - m * st["sy"]) / sd
        best = None
        for c in C_GRID:
            beta = np.linalg.solve(ztz + c * n * np.eye(len(m)), zty)
            ic = _rank_ic(((E[va].astype(np.float64) - m) / sd) @ beta, ret[va], day[va]).mean()
            log(f"  Y{Y} c={c:g}: 验证 RankIC {ic:.4f}")
            if best is None or ic > best[0]:
                best = (ic, c, beta)
        ic_va, c, beta = best
        pred = ((E[te].astype(np.float64) - m) / sd) @ beta
        f = pd.DataFrame({"date": dates[day[te]], "symbol": symbols[sym[te]], "pred": pred.astype(np.float32),
                          "ret": ret[te]})
        ic_te = _rank_ic(pred, ret[te], day[te])
        summary.append({"year": Y, "c": c, "train_rows": int(n), "valid_rank_ic": float(ic_va),
                        "test_rank_ic": float(ic_te.mean()), "test_days": int(len(ic_te)),
                        "test_rows": int(len(te))})
        log(f"Y{Y}: 训练 {n} 行, 选 c={c:g} (验证 {ic_va:.4f}), 测试 RankIC {ic_te.mean():.4f} ({len(te)} 行)")
        frames.append(f)
    res = pd.concat(frames, ignore_index=True).sort_values(["date", "symbol"])
    tmp = out_dir / "oos.tmp.parquet"
    res.to_parquet(tmp, index=False)
    os.replace(tmp, out_dir / "oos.parquet")
    pd.DataFrame(summary).to_csv(out_dir / "summary.csv", index=False)
    log(f"完成 {out_dir}/oos.parquet {len(res)} 行, {time.time() - t0:.0f}s")
    return 0


# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------
def cmd_selftest(a) -> int:
    import tempfile
    rng = np.random.default_rng(0)
    D, S = 2400, 12                                                  # 2011-01 起约 9 年: 够 2016 一个模型年以外的切分
    tmp = Path(tempfile.mkdtemp(prefix="kronos_r3_selftest_"))
    rd = tmp / "r3"
    p = paths(rd)
    p["pack"].mkdir(parents=True)
    dates = pd.bdate_range("2009-06-01", periods=D)
    np.save(p["pack"] / "member.npy", rng.random((D, S)) > 0.1)
    np.save(p["pack"] / "labels.npy", rng.normal(0, .05, (D, S, 20)).astype(np.float32))
    (p["pack"] / "meta.json").write_text(json.dumps({"dates": [str(d.date()) for d in dates],
                                                     "symbols": [f"S{i:03d}" for i in range(S)]}))
    c = 10 * np.exp(np.cumsum(rng.normal(0, .02, (S, D)), axis=1))
    x = np.stack([c * (1 + rng.normal(0, .005, (S, D))), c * 1.01, c * .99, c,
                  rng.uniform(1e6, 2e6, (S, D)), c * 1.5e6], axis=-1).astype(np.float32)
    x[rng.random((S, D)) < 0.05] = np.nan                            # 停牌
    x[0, :300] = np.nan                                              # 晚上市
    p["kronos"].mkdir(parents=True)
    np.save(p["ohlcv"], x)
    w = paths(a.round_dir)["weights"]
    p["weights"].parent.mkdir(parents=True, exist_ok=True)
    os.symlink(w, p["weights"])
    for sh in range(2):
        cmd_embed(argparse.Namespace(round_dir=rd, model="small", shard=sh, n_shards=2, device=a.device,
                                     start=TRAIN_START, batch=256, max_symbols=None))
    E, day, sym = load_emb(p, "small")
    # 1) 每行的窗口只含当日及以前、恰好 L 根有效 K 线, 且当日可投
    member = np.load(p["pack"] / "member.npy")
    assert member[day, sym].all()
    # 2) 抽 8 行逐窗直算: 窗口按定义重取 (当日及以前最近 L 根有效 K 线), 预处理用 numpy 照官方
    #    KronosPredictor.predict 重写, 再单窗口过分词器与主干, 与批量结果比
    import torch
    emb = Embedder(p["weights"], "small", a.device)
    st_all = stamps(dates)
    worst = 0.0
    for i in rng.choice(len(day), 8, replace=False):
        s, d = sym[i], day[i]
        v = np.nonzero(np.isfinite(x[s, : d + 1]).all(1))[0][-L:]
        assert len(v) == L and v[-1] == d
        xw = x[s][v].astype(np.float32)
        xn = np.clip((xw - xw.mean(0)) / (xw.std(0) + 1e-5), -CLIP, CLIP).astype(np.float32)
        with torch.inference_mode():
            s1, s2 = emb.tok.encode(torch.from_numpy(xn[None]).to(emb.dev), half=True)
            _, ctx = emb.model.decode_s1(s1, s2, torch.from_numpy(st_all[v][None]).to(emb.dev))
        ref = ctx[0, -1].float().cpu().numpy()
        diff = np.abs(ref - E[i].astype(np.float32)).max() / (np.abs(ref).max() + 1e-9)
        worst = max(worst, diff)
    assert worst < 5e-3, worst
    log(f"逐窗核对通过 (最大相对差 {worst:.1e}, float16 存储误差量级); 表征 {E.shape}")
    # 3) 读出
    cmd_readout(argparse.Namespace(round_dir=rd, model="small"))
    res = pd.read_parquet(p["preds"] / "kronos_small" / f"l{L}" / "oos.parquet")
    assert res["date"].min() >= pd.Timestamp("2016-01-01") and res["pred"].notna().all()
    log(f"SELFTEST PASS ({tmp})")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round-dir", type=Path, default=PROJECT / "rounds" / "r3")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ohlcv")
    e = sub.add_parser("embed")
    e.add_argument("--model", choices=list(MODELS), required=True)
    e.add_argument("--shard", type=int, default=0)
    e.add_argument("--n-shards", type=int, default=1)
    e.add_argument("--device", default="cuda:0")
    e.add_argument("--start", default=TRAIN_START)
    e.add_argument("--batch", type=int, default=2048)
    e.add_argument("--max-symbols", type=int, default=None)
    r = sub.add_parser("readout")
    r.add_argument("--model", choices=list(MODELS), required=True)
    t = sub.add_parser("selftest")
    t.add_argument("--device", default="cpu")
    a = ap.parse_args(argv)
    return {"ohlcv": cmd_ohlcv, "embed": cmd_embed, "readout": cmd_readout, "selftest": cmd_selftest}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
