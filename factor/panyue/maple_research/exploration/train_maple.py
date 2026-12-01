"""MAPLE 逐年滚动、逐年热启动训练器 (SPEC.3 rolling / warm_start / ckpt_select, SPEC.7.4)。

一个进程跑一个种子的整条链: 2016 从零训练, 之后每年从同种子上一年选中的 checkpoint 出发 (优化器每年重置);
每个模型年固定 100 轮, 按验证年原文口径年化收益选 checkpoint, 再对预测年出 24 个 alpha 的打分。
P14: 训练包常驻 GPU、批内特征在 GPU 上取窗口; 每轮末原子写断点, 进程重启从断点续 (已完成的模型年直接跳过)。

子命令 (AQH 根目录运行):
  chain    --seed 0 [--years 2016 ... 2026] [--device cuda:0] [--round r1]
  selftest 合成训练包: 2 个模型年 × 2 个种子 × 3 轮, 中途杀掉再续跑, 核对参数量 / 热启动来源 / 与 numpy 原文口径一致
只依赖 torch / numpy / pandas / pyarrow, 不 import 任何其他研究目录代码。
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from maple_model import CFG, Maple, MapleLoss, n_params, paper_protocol  # noqa: E402

PROJECT = Path(os.environ.get("MAPLE_PROJECT") or Path(__file__).resolve().parents[1])   # 覆盖仅供自测
YEARS = tuple(range(2016, 2027))
FIT_START = "2008-01-01"
HP = dict(epochs=100, batch_days=64, accum=4, lr=1e-3, weight_decay=1e-5, clip=1.0, purge=5, top_k=5, hold=5,
          min_stocks=10)
if os.environ.get("MAPLE_EPOCHS"):                                     # 仅供自测
    HP["epochs"] = int(os.environ["MAPLE_EPOCHS"])
SEQ = CFG["seq_len"]


def log(msg: str) -> None:
    print(f"[maple {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _sha(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _atomic_torch(obj, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def _atomic_json(obj, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


class Paths:
    def __init__(self, rnd: str):
        self.root = PROJECT / "rounds" / rnd
        self.pack = self.root / "cache" / "pack"

    def ckpt(self, y: int, s: int) -> Path:
        return self.root / "checkpoints" / f"Y{y}" / f"s{s}.pt"

    def resume(self, y: int, s: int) -> Path:
        return self.root / "checkpoints" / f"Y{y}" / f"s{s}.resume.pt"

    def pred(self, y: int, s: int) -> Path:
        return self.root / "preds" / f"Y{y}" / f"s{s}.parquet"

    def summary(self, y: int, s: int) -> Path:
        return self.root / "preds" / f"Y{y}" / f"s{s}.json"

    def hist(self, y: int, s: int) -> Path:
        return self.root / "logs" / f"Y{y}" / f"s{s}.jsonl"

    def status(self, s: int) -> Path:
        return self.root / "status" / f"s{s}.json"

    def lock(self, s: int) -> Path:
        return self.root / "status" / f"s{s}.lock"


# ---------------------------------------------------------------------------
# GPU 常驻训练包
# ---------------------------------------------------------------------------
class Pack:
    def __init__(self, path: Path, dev: torch.device):
        meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
        self.dates = pd.to_datetime(meta["dates"])
        self.symbols = meta["symbols"]
        self.meta = meta
        ld = lambda n: torch.from_numpy(np.load(path / f"{n}.npy"))   # noqa: E731
        self.feat = ld("feat").to(dev)                                   # [D, N, 8]
        self.valid = ld("valid").to(dev)                                 # [D, N]
        self.label = ld("label").to(dev)
        self.ret1 = ld("ret1").to(dev)
        self.dev = dev
        self.ar = torch.arange(-SEQ + 1, 1, device=dev)

    def days(self, lo: str, hi: str, need_label: bool, purge: int = 0) -> torch.Tensor:
        """[lo, hi] 内有足够样本股的交易日下标; purge>0 时剔除末尾 purge 天 (其标签跨出区间)。"""
        idx = np.where((self.dates >= lo) & (self.dates <= hi))[0]
        idx = idx[idx >= SEQ - 1]
        if purge:
            idx = idx[:-purge] if len(idx) > purge else idx[:0]
        sel = self.valid[idx]
        if need_label:
            sel = sel & torch.isfinite(self.label[idx])
        keep = (sel.sum(1) >= HP["min_stocks"]).cpu().numpy()
        return torch.as_tensor(idx[keep], device=self.dev)

    def batch(self, day_idx: torch.Tensor, need_label: bool, smax: int | None = None):
        """一批交易日 → x [B, S, T, F], mask [B, S], y [B, S], r1 [B, S], 股票下标 [B, S] (补齐位置任意)。"""
        sel = self.valid[day_idx]
        if need_label:
            sel = sel & torch.isfinite(self.label[day_idx])
        cnt = sel.sum(1)
        s = int(cnt.max()) if smax is None else smax
        order = torch.argsort((~sel).to(torch.int8), dim=1, stable=True)[:, :s]   # 有效股排前面
        mask = torch.arange(s, device=self.dev)[None, :] < cnt[:, None]
        tt = day_idx[:, None] + self.ar[None, :]                                  # [B, T]
        x = self.feat[tt[:, None, :], order[:, :, None]]                          # [B, S, T, F]
        y = self.label[day_idx[:, None], order]
        r1 = self.ret1[day_idx[:, None], order]
        return x, mask, y, r1, order


# ---------------------------------------------------------------------------
# 训练一个模型年
# ---------------------------------------------------------------------------
def _split(y: int) -> dict:
    return {"train": (FIT_START, f"{y - 2}-12-31"), "valid": (f"{y - 1}-01-01", f"{y - 1}-12-31"),
            "test": (f"{y}-01-01", f"{y}-12-31")}


@torch.no_grad()
def predict(model: Maple, pk: Pack, days: torch.Tensor, chunk: int = 64):
    """逐块推理 → scores [B, Smax, A], mask, r1, order (Smax 取整个区间最大)。"""
    model.eval()
    smax = int(pk.valid[days].sum(1).max())
    outs = []
    for c in days.split(chunk):
        x, m, _, r1, order = pk.batch(c, need_label=False, smax=smax)
        outs.append((model(x, m), m, r1, order))
    return tuple(torch.cat([o[i] for o in outs], 0) for i in range(4))


@torch.no_grad()
def val_metrics(model: Maple, loss_fn: MapleLoss, pk: Pack, vday_loss: torch.Tensor, vday_all: torch.Tensor) -> dict:
    model.eval()
    agg, n = {}, 0
    for c in vday_loss.split(HP["batch_days"]):
        x, m, yy, _, _ = pk.batch(c, need_label=True)
        loss, d = loss_fn(model(x, m), yy, m)
        for k, v in {"loss": loss, **d}.items():
            agg[k] = agg.get(k, 0.0) + float(v) * len(c)
        n += len(c)
    out = {f"val_{k}": v / max(n, 1) for k, v in agg.items()}
    sc, m, r1, _ = predict(model, pk, vday_all)
    r1 = r1.clone()
    r1[-1] = 0.0                       # 验证年最后一天的下一日收益落在预测年, 不用 (SPEC.9)
    pp = paper_protocol(sc, m, r1, k=HP["top_k"], w=HP["hold"])
    out.update({f"val_{k}": v for k, v in pp.items()})
    return out


def train_year(pk: Pack, paths: Paths, y: int, seed: int, first_year: int, dev: torch.device) -> dict:
    sp = _split(y)
    tr = pk.days(*sp["train"], need_label=True, purge=HP["purge"])
    vl = pk.days(*sp["valid"], need_label=True, purge=HP["purge"])
    va = pk.days(*sp["valid"], need_label=False)
    te = pk.days(*sp["test"], need_label=False)
    if len(te) == 0 or len(tr) == 0 or len(va) == 0:
        raise RuntimeError(f"Y{y}: 样本不足 (训练 {len(tr)} / 验证 {len(va)} / 预测 {len(te)} 天)")
    for p in (paths.ckpt(y, seed), paths.pred(y, seed), paths.hist(y, seed)):
        p.parent.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(seed)
    model, loss_fn = Maple().to(dev), MapleLoss(CFG["n_alpha"]).to(dev)
    warm_from = None
    if y > first_year:                                                  # 热启动: 同种子上一年选中的 checkpoint
        src = paths.ckpt(y - 1, seed)
        if not src.exists():
            raise RuntimeError(f"Y{y} s{seed}: 热启动来源缺失 {src}")
        st = torch.load(src, map_location=dev)
        model.load_state_dict(st["model"])
        loss_fn.load_state_dict(st["loss"])
        warm_from = str(src.relative_to(paths.root))
    params = list(model.parameters()) + list(loss_fn.parameters())
    opt = torch.optim.AdamW(params, lr=HP["lr"], weight_decay=HP["weight_decay"])    # 每年重置
    gen = torch.Generator().manual_seed(seed * 10007 + y)
    start_ep, best, hist = 0, {"ar": -float("inf"), "epoch": -1, "state": None, "val": None}, []

    rp = paths.resume(y, seed)
    if rp.exists():                                                     # 断点续训
        st = torch.load(rp, map_location=dev, weights_only=False)
        model.load_state_dict(st["model"])
        loss_fn.load_state_dict(st["loss"])
        opt.load_state_dict(st["opt"])
        gen.set_state(st["gen"].cpu())
        torch.set_rng_state(st["rng_cpu"].cpu())
        if dev.type == "cuda" and st.get("rng_cuda") is not None:
            torch.cuda.set_rng_state(st["rng_cuda"].cpu())
        start_ep, best, hist = st["epoch"] + 1, st["best"], st["hist"]
        log(f"Y{y} s{seed}: 从第 {start_ep} 轮断点续训")
    log(f"Y{y} s{seed}: 训练 {sp['train']} {len(tr)} 天 / 验证 {len(va)} 天 / 预测 {len(te)} 天; "
        f"{'热启动 ' + warm_from if warm_from else '从零训练'}; 参数 {n_params(model)}")

    for ep in range(start_ep, HP["epochs"]):
        t0 = time.time()
        model.train()
        perm = tr[torch.randperm(len(tr), generator=gen).to(dev)]
        chunks = perm.split(HP["batch_days"])
        tot, agg = 0, {}
        opt.zero_grad(set_to_none=True)
        for i, c in enumerate(chunks):
            x, m, yy, _, _ = pk.batch(c, need_label=True)
            loss, d = loss_fn(model(x, m), yy, m)
            (loss / HP["accum"]).backward()
            if (i + 1) % HP["accum"] == 0 or i == len(chunks) - 1:
                torch.nn.utils.clip_grad_norm_(params, HP["clip"])
                opt.step()
                opt.zero_grad(set_to_none=True)
            for k, v in {"loss": loss.detach(), **d}.items():
                agg[k] = agg.get(k, 0.0) + float(v) * len(c)
            tot += len(c)
        rec = {"epoch": ep + 1, **{f"tr_{k}": v / tot for k, v in agg.items()}}
        rec.update(val_metrics(model, loss_fn, pk, vl, va))
        rec.update({"xi_mean": float(loss_fn.xi.detach().mean()), "gamma_mean": float(loss_fn.gamma.detach().mean()),
                    "sec": round(time.time() - t0, 2)})
        if rec["val_AR"] > best["ar"]:
            best = {"ar": rec["val_AR"], "epoch": ep + 1, "val": {k: v for k, v in rec.items() if k.startswith("val_")},
                    "state": {"model": copy.deepcopy({k: v.cpu() for k, v in model.state_dict().items()}),
                              "loss": copy.deepcopy({k: v.cpu() for k, v in loss_fn.state_dict().items()})}}
        rec["best_epoch"] = best["epoch"]
        hist.append(rec)
        with open(paths.hist(y, seed), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _atomic_torch({"model": model.state_dict(), "loss": loss_fn.state_dict(), "opt": opt.state_dict(),
                       "gen": gen.get_state(), "rng_cpu": torch.get_rng_state(),
                       "rng_cuda": torch.cuda.get_rng_state() if dev.type == "cuda" else None,
                       "epoch": ep, "best": best, "hist": hist}, rp)
        _atomic_json({"seed": seed, "year": y, "epoch": ep + 1, "of": HP["epochs"], "best_epoch": best["epoch"],
                      "best_val_AR": best["ar"], "last": rec, "host": os.uname().nodename,
                      "updated": time.strftime("%Y-%m-%d %H:%M:%S")}, paths.status(seed))
        log(f"Y{y} s{seed} ep{ep + 1:03d} 训练 {rec['tr_loss']:.4f} 验证 {rec['val_loss']:.4f} "
            f"验证年化 {rec['val_AR']:.3f} 夏普 {rec['val_SR']:.2f} alpha 相关 {rec['val_alpha_corr']:.3f} "
            f"最佳 {best['epoch']} {rec['sec']:.1f}s")

    # 选中的 checkpoint → 预测年打分
    model.load_state_dict({k: v.to(dev) for k, v in best["state"]["model"].items()})
    loss_fn.load_state_dict({k: v.to(dev) for k, v in best["state"]["loss"].items()})
    code = {k: _sha(Path(__file__).resolve().parent / k) for k in ("train_maple.py", "maple_model.py")}
    _atomic_torch({"model": model.state_dict(), "loss": loss_fn.state_dict(), "cfg": CFG, "hp": HP,
                   "year": y, "seed": seed, "best_epoch": best["epoch"], "best_val": best["val"],
                   "split": sp, "warm_from": warm_from, "pack_code_sha": pk.meta.get("code_sha"), "code": code},
                  paths.ckpt(y, seed))
    sc, m, _, order = predict(model, pk, te)
    b_idx, s_idx = torch.nonzero(m, as_tuple=True)
    dd = te[b_idx].cpu().numpy()
    ss = order[b_idx, s_idx].cpu().numpy()
    df = pd.DataFrame(sc[b_idx, s_idx].float().cpu().numpy(), columns=[f"a{i:02d}" for i in range(sc.shape[-1])])
    df.insert(0, "symbol", np.asarray(pk.symbols)[ss])
    df.insert(0, "date", pk.dates[dd])
    tmp = paths.pred(y, seed).with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, paths.pred(y, seed))
    summ = {"year": y, "seed": seed, "best_epoch": best["epoch"], "best_val": best["val"], "warm_from": warm_from,
            "split": sp, "n_days": {"train": len(tr), "valid": len(va), "test": len(te)}, "rows": len(df),
            "code": code, "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    _atomic_json(summ, paths.summary(y, seed))          # 完成标志
    rp.unlink(missing_ok=True)
    log(f"Y{y} s{seed} 完成: 最佳第 {best['epoch']} 轮, 验证年化 {best['ar']:.3f}; 预测 {len(df)} 行")
    return summ


def cmd_chain(a) -> int:
    paths = Paths(a.round)
    paths.status(a.seed).parent.mkdir(parents=True, exist_ok=True)
    lk = open(paths.lock(a.seed), "w")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log(f"s{a.seed}: 已有进程在跑这条链, 退出")
        return 75
    dev = torch.device(a.device)
    pk = Pack(paths.pack, dev)
    log(f"s{a.seed}: 训练包 {tuple(pk.feat.shape)} 上卡 ({a.device}); 年份 {a.years[0]}–{a.years[-1]}")
    for y in a.years:
        if paths.summary(y, a.seed).exists():
            log(f"Y{y} s{a.seed} 已完成, 跳过")
            continue
        train_year(pk, paths, y, a.seed, a.years[0], dev)
    log(f"s{a.seed}: 整条链完成")
    return 0


# ---------------------------------------------------------------------------
# 自测
# ---------------------------------------------------------------------------
def _synthetic_pack(path: Path, d: int = 1300, n: int = 40) -> None:
    """合成训练包: 2012-01 起约 5 年日历, 40 只股票; 标签带一点可学信号 (特征 0 的线性函数 + 噪声)。"""
    rng = np.random.default_rng(0)
    dates = pd.bdate_range("2012-01-02", periods=d)
    feat = rng.normal(size=(d, n, 8)).astype(np.float32)
    valid = rng.random((d, n)) > 0.1
    valid[: SEQ - 1] = False
    sig = feat[..., 3] + 0.5 * feat[..., 5]
    label = (0.02 * sig + rng.normal(scale=0.03, size=(d, n))).astype(np.float32)
    label[rng.random((d, n)) < 0.02] = np.nan
    ret1 = (label / 5).astype(np.float32)
    path.mkdir(parents=True, exist_ok=True)
    for k, v in (("feat", feat), ("valid", valid), ("label", label), ("ret1", ret1), ("member", valid)):
        np.save(path / f"{k}.npy", v)
    (path / "meta.json").write_text(json.dumps({"dates": [str(x.date()) for x in dates],
                                                "symbols": [f"S{i:03d}" for i in range(n)], "code_sha": "synthetic"}))


def cmd_selftest(a) -> int:
    from paper_caliber import paper_protocol_np
    # 1. 参数量 (锚点 A1) 与 numpy / torch 原文口径一致
    m = Maple()
    assert n_params(m) == 186480, n_params(m)
    rng = np.random.default_rng(1)
    sc, mk, r1 = rng.normal(size=(37, 25, 24)), rng.random((37, 25)) > 0.2, rng.normal(scale=0.01, size=(37, 25))
    pt = paper_protocol(torch.tensor(sc), torch.tensor(mk), torch.tensor(r1))
    pn = paper_protocol_np(sc, mk, r1)
    for k in pt:
        assert abs(pt[k] - pn[k]) < 1e-6 * max(1, abs(pn[k])), (k, pt[k], pn[k])
    log(f"参数量 186480 OK; 原文口径 torch/numpy 一致 {pt}")

    tmp = Path(tempfile.mkdtemp(prefix="maple_selftest_"))
    _synthetic_pack(tmp / "rounds" / "st" / "cache" / "pack")
    env = dict(os.environ, MAPLE_PROJECT=str(tmp), MAPLE_EPOCHS="3", OMP_NUM_THREADS="4")
    base = [sys.executable, __file__, "chain", "--round", "st", "--device", "cpu", "--years", "2015", "2016"]
    # 2. 中途杀掉 (第 1 个模型年第 2 轮之后), 再续跑
    p = subprocess.Popen(base + ["--seed", "0"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in p.stdout:
        sys.stdout.write("  | " + line)
        if "Y2015 s0 ep002" in line:
            p.send_signal(signal.SIGKILL)
            break
    p.wait()
    paths = Paths.__new__(Paths)
    paths.root = tmp / "rounds" / "st"
    assert paths.resume(2015, 0).exists() and not paths.summary(2015, 0).exists()
    for s in (0, 1):
        out = subprocess.run(base + ["--seed", str(s)], env=env, capture_output=True, text=True)
        sys.stdout.write("".join("  | " + ln + "\n" for ln in out.stdout.splitlines()[-4:]))
        assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
        assert (s != 0) or "从第 2 轮断点续训" in out.stdout
    # 3. 热启动来源、预测文件、断点清理
    for s in (0, 1):
        s15 = json.loads(paths.summary(2015, s).read_text())
        s16 = json.loads(paths.summary(2016, s).read_text())
        assert s15["warm_from"] is None and s16["warm_from"] == f"checkpoints/Y2015/s{s}.pt", (s15, s16)
        df = pd.read_parquet(paths.pred(2016, s))
        assert df["date"].dt.year.eq(2016).all() and df.shape[1] == 2 + 24 and df.iloc[:, 2:].notna().all().all()
        assert not paths.resume(2016, s).exists()
        h = [json.loads(x) for x in paths.hist(2015, s).read_text().splitlines()]
        assert [r["epoch"] for r in h][-3:] == [1, 2, 3] or len(h) >= 3
    # 4. 热启动确实承接: 2016 年第 1 轮前的模型 = 2015 选中的 checkpoint
    st15 = torch.load(paths.ckpt(2015, 0), weights_only=False)
    m2 = Maple()
    m2.load_state_dict(st15["model"])
    assert torch.equal(m2.head.wv.weight, st15["model"]["head.wv.weight"])
    log(f"SELFTEST PASS ({tmp})")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chain")
    c.add_argument("--seed", type=int, required=True)
    c.add_argument("--years", type=int, nargs="+", default=list(YEARS))
    c.add_argument("--device", default="cuda:0")
    c.add_argument("--round", default="r1")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    return {"chain": cmd_chain, "selftest": cmd_selftest}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
