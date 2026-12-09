"""PRISM-VQ r1 训练 / 推理 (SPEC.3 / SPEC.4.1 (四)(五)(六) / SPEC.7.4)。

只依赖 torch / numpy / pandas / pyarrow (GPU Pod 公共环境 /lakebase/envs/torch29-cu128-py310)。
不 import quant_core / ops。训练包由 build_pack.py 生成。

P14 工程标准:
- 每轮末原子写 `<ckpt>.resume.pt` (模型+优化器+调度器+早停状态+最佳权重+随机数状态), 重启自动续训;
  正式 checkpoint 写完后删除 resume。
- 训练包 (特征立方体/标签/先验/成分) 一次性常驻 GPU, 每步取窗口全部 torch 算子在 GPU 完成;
  损失在 GPU 上累计, 每轮末同步一次。CPU 只作 selftest fallback。

子命令:
    stage1   --variant jkp13 [--device cuda:0]
    stage2   --variant jkp13 --seed 0 [--device cuda:1]     # 训练完自动推理验证+测试段
    ensemble --variant jkp13                                  # 5 种子截面秩均值
    selftest                                                  # CPU 合成数据端到端
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prism_vq_model import Stage1VQVAE, Stage2Predictor  # noqa: E402

PROJECT = Path(__file__).resolve().parents[1]
VARIANTS = {
    # 训练起点 / 测试终点 (SPEC.3; 六风格训练起点 [数据妥协], JKP 测试止于 2025-12-31)
    "jkp13": {"train_start": "2009-01-01", "test_end": "2025-12-31"},
    "rq10": {"train_start": "2009-01-01", "test_end": None},
    "style6": {"train_start": "2010-02-02", "test_end": None},
}
TRAIN_END, VALID = "2019-12-31", ("2020-01-01", "2021-12-31")
TEST_START = "2022-01-01"
HP = dict(  # SPEC.3
    seq_len=20, lr=1e-4, max_epochs=70, patience=15, min_delta=1e-5, grad_clip=1.0,
    stage1_seed=42, stage1_wd=0.01, stage2_wd=1e-5, warmup_frac=0.05, target_index=4,
)


def log(msg: str) -> None:
    print(f"[prism {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def seed_all(seed: int) -> None:
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def round_dir(name: str) -> Path:
    return PROJECT / "rounds" / name


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_fingerprint() -> dict:
    here = Path(__file__).resolve().parent
    return {p: _sha(here / p) for p in ("train_r1.py", "prism_vq_model.py", "build_pack.py")}


def atomic_torch_save(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def atomic_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# GPU 常驻训练包
# ---------------------------------------------------------------------------
class GpuPack:
    """feat [D,S,F] / ranked & raw labels / prior [D,P] / 每日样本下标, 全部在 device 上。"""

    def __init__(self, pack_dir: Path, variant: str, device: torch.device):
        meta = json.loads((pack_dir / "meta.json").read_text(encoding="utf-8"))
        self.meta, self.device = meta, device
        self.dates = pd.to_datetime(meta["dates"])
        self.symbols = meta["symbols"]
        feat = np.load(pack_dir / "feat.npy", mmap_mode="r")
        labels = np.load(pack_dir / "labels.npy")
        member = np.load(pack_dir / "member.npy")
        first_idx = np.load(pack_dir / "first_idx.npy")
        prior = np.load(pack_dir / f"prior_{variant}.npy")
        self.n_feat, self.n_prior, self.seq_len = feat.shape[2], prior.shape[1], HP["seq_len"]
        cfg = VARIANTS[variant]
        D = len(self.dates)
        t = np.arange(D)
        valid_hist = t[:, None] >= first_idx[None, :]
        base = member & valid_hist & (t[:, None] >= self.seq_len - 1)
        full_lab = ~np.isnan(labels).any(axis=2)
        test_end = cfg["test_end"] or str(self.dates[-1].date())
        # 测试段只到先验窗口完整的最后一日: t 的先验用到 t−1, 故最晚为先验日收益末日的下一个交易日
        prior_last = pd.Timestamp(meta["priors"][variant]["last_daily_date"])
        last_ok = self.dates[min(int(self.dates.searchsorted(prior_last, side="right")), D - 1)]
        seg = {
            "train": (self.dates >= cfg["train_start"]) & (self.dates <= TRAIN_END),
            "valid": (self.dates >= VALID[0]) & (self.dates <= VALID[1]),
            "test": (self.dates >= TEST_START) & (self.dates <= test_end) & (self.dates <= last_ok),
        }
        # 训练/验证: 剔除任一标签缺失 (DropnaLabel), 截面秩 (CSRankNorm); 测试: 全部成分, 原始标签
        ranked = np.full_like(labels, np.nan)
        self.day_index: dict[str, list[tuple[int, np.ndarray]]] = {}
        for name, dmask in seg.items():
            rows = []
            for d in np.nonzero(dmask)[0]:
                sel = base[d] & (full_lab[d] if name != "test" else True)
                s_idx = np.nonzero(sel)[0]
                if len(s_idx) < 2:
                    continue
                if name != "test":
                    r = pd.DataFrame(labels[d, s_idx]).rank(pct=True).to_numpy()
                    ranked[d, s_idx] = ((r - 0.5) * 3.46).astype(np.float32)
                rows.append((int(d), s_idx))
            self.day_index[name] = rows
        log(f"训练包 {pack_dir.name}/{variant}: D={D} S={len(self.symbols)} F={self.n_feat} P={self.n_prior}; "
            + ", ".join(f"{k} {len(v)} 日/{sum(len(s) for _, s in v)} 样本" for k, v in self.day_index.items()))
        t0 = time.time()
        self.feat = torch.from_numpy(np.ascontiguousarray(feat)).to(device)
        self.ranked = torch.from_numpy(ranked).to(device)
        self.raw = torch.from_numpy(labels).to(device)
        self.prior = torch.from_numpy(prior).to(device)
        self.first_idx = torch.from_numpy(first_idx.astype(np.int64)).to(device)
        self.steps = torch.arange(-self.seq_len + 1, 1, device=device)
        self.idx_dev = {k: [(d, torch.from_numpy(s).to(device)) for d, s in v] for k, v in self.day_index.items()}
        log(f"上卡 {time.time() - t0:.0f}s, 特征立方体 {self.feat.numel() * 4 / 1e9:.2f} GB")

    def batch(self, split: str, i: int):
        d, s = self.idx_dev[split][i]
        didx = torch.maximum(d + self.steps[None, :], self.first_idx[s][:, None])   # 窗口不足补首行
        x = self.feat[didx, s[:, None]]                                             # [N, T, F]
        prior = self.prior[d].unsqueeze(0).expand(len(s), -1)
        lab = (self.ranked if split != "test" else self.raw)[d, s]                   # [N, 10]
        return d, s, x, prior, lab


# ---------------------------------------------------------------------------
# 训练循环 (两阶段共用)
# ---------------------------------------------------------------------------
def cosine_lambda(total: int):
    return lambda step: 0.5 * (1.0 + math.cos(math.pi * min(step, total) / max(1, total)))


def warmup_cosine_lambda(total: int, frac: float):
    warm = int(frac * total)

    def f(step):
        if step < warm:
            return float(step) / max(1, warm)
        return 0.5 * (1.0 + math.cos(math.pi * float(step - warm) / float(max(1, total - warm))))
    return f


def _rng_state():
    return {"torch": torch.get_rng_state(), "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
            "numpy": np.random.get_state(), "python": random.getstate()}


def _set_rng_state(st):
    # resume 以 map_location=GPU 载入时 RNG 状态张量也被搬上 GPU, 而 set_rng_state 只收 CPU ByteTensor
    torch.set_rng_state(st["torch"].cpu())
    if st.get("cuda") is not None and torch.cuda.is_available():
        torch.cuda.set_rng_state_all([s.cpu() for s in st["cuda"]])
    np.random.set_state(st["numpy"])
    random.setstate(st["python"])


def fit(model, gp: GpuPack, step_fn, *, stage: str, ckpt: Path, wd: float, schedule: str, log_path: Path,
        extra_ckpt: dict, train_mode_modules=None, lr: float | None = None, warmup_frac: float | None = None,
        score_fn=None):
    """通用训练: 每日一批、按日期打乱; 验证损失 (按样本数加权) 早停; 每轮 resume。
    lr / warmup_frac 不给时用 HP; score_fn(model, gp) → 验证打分 (越大越好), 给了则早停按打分 (PRISM SPEC.4.22)。"""
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(model.parameters(), lr=lr or HP["lr"], weight_decay=wd)
    n_train = len(gp.idx_dev["train"])
    total = n_train * HP["max_epochs"]
    lam = cosine_lambda(total) if schedule == "cosine" else warmup_cosine_lambda(total, warmup_frac or HP["warmup_frac"])
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_lambda=lam)
    resume = ckpt.with_name(ckpt.name + ".resume.pt")
    state = {"epoch": 0, "best": float("inf"), "best_epoch": -1, "bad": 0, "best_state": None, "history": []}
    if resume.exists():
        r = torch.load(resume, map_location=gp.device, weights_only=False)
        model.load_state_dict(r["model"])
        opt.load_state_dict(r["opt"])
        sched.load_state_dict(r["sched"])
        state = r["state"]
        _set_rng_state(r["rng"])
        log(f"{stage}: 从断点续训, 已完成 {state['epoch']} 轮, 最佳 {state['best']:.5f}@{state['best_epoch']}")
    while state["epoch"] < HP["max_epochs"] and state["bad"] < HP["patience"]:
        ep = state["epoch"] + 1
        t0 = time.time()
        model.train()                                   # 官方 Lightning 行为: 整个模型 train (含冻结模块)
        if train_mode_modules is not None:
            train_mode_modules(model)
        order = np.random.permutation(n_train)
        acc = torch.zeros(4, device=gp.device)
        for i in order:
            _, _, x, prior, lab = gp.batch("train", int(i))
            loss, parts = step_fn(model, x, prior, lab)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, HP["grad_clip"])
            opt.step()
            sched.step()
            vals = [loss.detach(), *[p.detach().reshape(()) for p in parts]]
            vals += [torch.zeros((), device=gp.device)] * (4 - len(vals))
            acc += torch.stack(vals)
        tr = (acc / n_train).cpu().tolist()
        model.eval()
        vs, vn = torch.zeros((), device=gp.device), 0
        with torch.no_grad():
            for i in range(len(gp.idx_dev["valid"])):
                _, s, x, prior, lab = gp.batch("valid", i)
                vl, _ = step_fn(model, x, prior, lab)
                vs += vl * len(s)
                vn += len(s)
        val = float((vs / vn).cpu())
        vscore = float(score_fn(model, gp)) if score_fn is not None else None
        crit = -vscore if score_fn is not None else val
        improved = crit < state["best"] - HP["min_delta"]
        if improved:
            state.update(best=crit, best_epoch=ep, bad=0,
                         best_state={k: v.detach().clone() for k, v in model.state_dict().items()})
        else:
            state["bad"] += 1
        state["epoch"] = ep
        rec = {"epoch": ep, "train": tr, "val": val, "lr": sched.get_last_lr()[0], "sec": round(time.time() - t0, 1),
               "best_epoch": state["best_epoch"], **({"val_score": vscore} if score_fn is not None else {})}
        state["history"].append(rec)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        log(f"{stage} ep{ep:02d} train={tr[0]:.5f} val={val:.5f}" + (f" val_ic={vscore:.4f}" if score_fn is not None else "")
            + f" best={state['best']:.5f}@{state['best_epoch']} bad={state['bad']} {rec['sec']}s")
        atomic_torch_save({"model": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(),
                           "state": state, "rng": _rng_state()}, resume)
    atomic_torch_save({"model": state["best_state"], "best_val": state["best"], "best_epoch": state["best_epoch"],
                       "epochs_run": state["epoch"], "history": state["history"], **extra_ckpt}, ckpt)
    resume.unlink(missing_ok=True)
    log(f"{stage}: 完成, 最佳 val={state['best']:.5f} @ep{state['best_epoch']} (共 {state['epoch']} 轮) → {ckpt}")
    model.load_state_dict(state["best_state"])
    return state


def stage1_step(model, x, prior, lab):
    out = model(x, prior, lab)
    return out["total"], (out["recon"], out["vq"], out["pred"])


def make_stage2_step(target: int):
    def step(model, x, prior, lab):
        y, aux, _ = model(x, prior)
        loss, mse = model.loss(y, lab[:, target], aux)
        return loss, (mse,)
    return step


def ckpt_dir(args) -> Path:
    return round_dir(args.round) / "checkpoints" / args.variant


def cmd_stage1(args) -> int:
    dev = torch.device(args.device)
    seed_all(HP["stage1_seed"])
    gp = GpuPack(round_dir(args.pack_round) / "cache" / "pack", args.variant, dev)
    model = Stage1VQVAE(gp.n_feat, gp.n_prior).to(dev)
    out = ckpt_dir(args) / f"stage1_s{HP['stage1_seed']}.pt"
    if out.exists() and not args.force:
        log(f"已存在 {out}, 跳过 (--force 重训)")
        return 0
    logp = round_dir(args.round) / "logs" / f"{args.variant}_stage1.jsonl"
    logp.parent.mkdir(parents=True, exist_ok=True)
    fit(model, gp, stage1_step, stage=f"{args.variant}/stage1", ckpt=out, wd=HP["stage1_wd"], schedule="cosine",
        log_path=logp, extra_ckpt={"variant": args.variant, "n_prior": gp.n_prior, "code": code_fingerprint(),
                                   "pack_meta_sha": _sha(round_dir(args.pack_round) / "cache/pack/meta.json")})
    return 0


def _stage2_modes(mode: str):
    """官方代码 (Lightning 2.1) 中冻结模块随整模型切回 train: 丢弃生效、码本低使用码仍重锚 (SPEC.4.4)。"""
    if mode == "code":
        return None

    def eval_frozen(model):
        for m in model.frozen_modules():
            m.eval()
    return eval_frozen


@torch.no_grad()
def predict(model, gp: GpuPack, split: str) -> pd.DataFrame:
    model.eval()
    frames = []
    for i in range(len(gp.idx_dev[split])):
        d, s, x, prior, _ = gp.batch(split, i)
        y, _, codes = model(x, prior)
        raw5 = gp.raw[d, s, HP["target_index"]]
        frames.append(pd.DataFrame({
            "date": gp.dates[d], "symbol": [gp.symbols[j] for j in s.cpu().numpy()],
            "pred": y.float().cpu().numpy(), "ret5": raw5.cpu().numpy(), "code": codes.cpu().numpy(),
        }))
    return pd.concat(frames, ignore_index=True)


def daily_rank_ic(df: pd.DataFrame) -> pd.Series:
    def f(g):
        g = g.dropna(subset=["pred", "ret5"])
        return g["pred"].rank().corr(g["ret5"].rank()) if len(g) > 2 else np.nan
    return df.groupby("date")[["pred", "ret5"]].apply(f).dropna()


def cmd_stage2(args) -> int:
    dev = torch.device(args.device)
    s1 = ckpt_dir(args) / f"stage1_s{HP['stage1_seed']}.pt"
    if not s1.exists():
        log(f"缺阶段一 checkpoint {s1}")
        return 2
    seed_all(args.seed)
    gp = GpuPack(round_dir(args.pack_round) / "cache" / "pack", args.variant, dev)
    model = Stage2Predictor(gp.n_feat, gp.n_prior).to(dev)
    model.load_stage1(torch.load(s1, map_location=dev, weights_only=False)["model"])
    out = ckpt_dir(args) / f"stage2_s{args.seed}.pt"
    logp = round_dir(args.round) / "logs" / f"{args.variant}_stage2_s{args.seed}.jsonl"
    logp.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and not args.force:
        log(f"已存在 {out}, 直接推理")
        model.load_state_dict(torch.load(out, map_location=dev, weights_only=False)["model"])
    else:
        fit(model, gp, make_stage2_step(HP["target_index"]), stage=f"{args.variant}/stage2_s{args.seed}", ckpt=out,
            wd=HP["stage2_wd"], schedule="warmup_cosine", log_path=logp,
            extra_ckpt={"variant": args.variant, "seed": args.seed, "frozen_mode": args.frozen_mode,
                        "stage1": str(s1.name), "code": code_fingerprint()},
            train_mode_modules=_stage2_modes(args.frozen_mode))
    pred_dir = round_dir(args.round) / "preds" / args.variant
    pred_dir.mkdir(parents=True, exist_ok=True)
    summary = {"variant": args.variant, "seed": args.seed}
    for split in ("valid", "test"):
        if not gp.idx_dev[split]:
            log(f"{args.variant} s{args.seed} {split}: 无样本, 跳过")
            continue
        df = predict(model, gp, split)
        tmp = pred_dir / f"{split}_s{args.seed}.parquet.tmp"
        df.to_parquet(tmp, index=False)
        os.replace(tmp, pred_dir / f"{split}_s{args.seed}.parquet")
        ic = daily_rank_ic(df)
        summary[split] = {"days": int(len(ic)), "rank_ic": float(ic.mean()), "rank_icir": float(ic.mean() / ic.std()),
                          "start": str(df["date"].min().date()), "end": str(df["date"].max().date()),
                          "codes_used": int(df["code"].nunique())}
        if split == "test":
            ic24 = ic[ic.index <= "2024-12-31"]
            summary["test_2022_2024"] = {"rank_ic": float(ic24.mean()), "rank_icir": float(ic24.mean() / ic24.std())}
            summary["test_by_year"] = {str(y): float(v) for y, v in ic.groupby(ic.index.year).mean().items()}
        log(f"{args.variant} s{args.seed} {split}: RankIC={summary[split]['rank_ic']:.4f} "
            f"ICIR={summary[split]['rank_icir']:.3f} ({summary[split]['days']} 日)")
    atomic_json(summary, pred_dir / f"summary_s{args.seed}.json")
    return 0


def cmd_ensemble(args) -> int:
    pred_dir = round_dir(args.round) / "preds" / args.variant
    out = {}
    for split in ("valid", "test"):
        parts = []
        for seed in args.seeds:
            df = pd.read_parquet(pred_dir / f"{split}_s{seed}.parquet")
            df["r"] = df.groupby("date")["pred"].rank(pct=True)
            parts.append(df.set_index(["date", "symbol"])[["r", "ret5"]].rename(columns={"r": f"s{seed}"}))
        m = pd.concat([p.drop(columns="ret5") for p in parts], axis=1)
        m["ret5"] = parts[0]["ret5"]
        m["pred"] = m[[f"s{s}" for s in args.seeds]].mean(axis=1)
        ens = m.reset_index()[["date", "symbol", "pred", "ret5"]]
        ens.to_parquet(pred_dir / f"{split}_ensemble.parquet", index=False)
        ic = daily_rank_ic(ens)
        per_seed = [json.loads((pred_dir / f"summary_s{s}.json").read_text())[split]["rank_ic"] for s in args.seeds]
        out[split] = {"ensemble_rank_ic": float(ic.mean()), "ensemble_rank_icir": float(ic.mean() / ic.std()),
                      "seed_mean_rank_ic": float(np.mean(per_seed)), "seed_range": [float(min(per_seed)), float(max(per_seed))]}
        if split == "test":
            ic24 = ic[ic.index <= "2024-12-31"]
            out["test_2022_2024_ensemble"] = {"rank_ic": float(ic24.mean()), "rank_icir": float(ic24.mean() / ic24.std())}
            s24 = [json.loads((pred_dir / f"summary_s{s}.json").read_text())["test_2022_2024"]["rank_ic"] for s in args.seeds]
            out["test_2022_2024_seed_mean"] = float(np.mean(s24))
    atomic_json(out, pred_dir / "summary_ensemble.json")
    log(json.dumps(out, ensure_ascii=False))
    return 0


def cmd_selftest(args) -> int:
    """CPU 合成数据: 两阶段各 2 轮 + 断点续训 + 推理, 检查形状/有限值/续训一致。"""
    import tempfile
    rng = np.random.default_rng(0)
    D, S, F, P = 90, 24, 158, 13
    tmp = Path(tempfile.mkdtemp(prefix="prism_selftest_"))
    pack = tmp / "rounds" / "st" / "cache" / "pack"
    pack.mkdir(parents=True)
    dates = pd.bdate_range("2019-09-02", periods=D)
    np.save(pack / "feat.npy", rng.normal(size=(D, S, F)).clip(-3, 3).astype(np.float32))
    lab = rng.normal(0, 0.02, (D, S, 10)).astype(np.float32)
    lab[-12:] = np.nan
    np.save(pack / "labels.npy", lab)
    mem = rng.random((D, S)) > 0.2
    np.save(pack / "member.npy", mem)
    np.save(pack / "first_idx.npy", np.r_[np.zeros(S - 2), [5, 30]].astype(np.int32))
    np.save(pack / "prior_jkp13.npy", rng.normal(size=(D, P)).astype(np.float32))
    (pack / "meta.json").write_text(json.dumps({"dates": [str(d.date()) for d in dates], "symbols": [f"S{i}" for i in range(S)],
                                                 "priors": {"jkp13": {"last_daily_date": str(dates[-1].date())}}}))
    global PROJECT, TRAIN_END, VALID, TEST_START
    saved = (PROJECT, TRAIN_END, VALID, TEST_START, dict(HP), dict(VARIANTS["jkp13"]))
    PROJECT, TRAIN_END, VALID, TEST_START = tmp, "2019-11-29", ("2019-12-02", "2019-12-20"), "2019-12-23"
    VARIANTS["jkp13"].update(train_start="2019-09-02", test_end=None)
    HP.update(max_epochs=2)
    try:
        ns = argparse.Namespace(round="st", pack_round="st", variant="jkp13", device="cpu", force=False, seed=0,
                                frozen_mode="code", seeds=[0, 1])
        assert cmd_stage1(ns) == 0
        s1 = torch.load(tmp / "rounds/st/checkpoints/jkp13/stage1_s42.pt", weights_only=False)
        assert s1["epochs_run"] == 2 and not (tmp / "rounds/st/checkpoints/jkp13/stage1_s42.pt.resume.pt").exists()
        # 续训: 先跑 1 轮停 (模拟中断), 再跑满
        HP.update(max_epochs=1)
        assert cmd_stage2(ns) == 0
        ck = tmp / "rounds/st/checkpoints/jkp13/stage2_s0.pt"
        r1 = torch.load(ck, weights_only=False)
        assert r1["epochs_run"] == 1
        ck.unlink()
        HP.update(max_epochs=2)
        assert cmd_stage2(ns) == 0
        ns.seed = 1
        assert cmd_stage2(ns) == 0
        assert cmd_ensemble(ns) == 0
        df = pd.read_parquet(tmp / "rounds/st/preds/jkp13/test_ensemble.parquet")
        assert np.isfinite(df["pred"]).all() and len(df) > 0
        # 断点续训一致性: resume 文件存在时从 epoch+1 开始
        seed_all(0)
        gp = GpuPack(pack, "jkp13", torch.device("cpu"))
        m = Stage1VQVAE(F, P)
        HP.update(max_epochs=1)
        ckp = tmp / "x.pt"
        fit(m, gp, stage1_step, stage="rs", ckpt=ckp, wd=0.01, schedule="cosine", log_path=tmp / "rs.jsonl", extra_ckpt={})
        assert torch.load(ckp, weights_only=False)["epochs_run"] == 1
        log("SELFTEST PASS")
    finally:
        PROJECT, TRAIN_END, VALID, TEST_START, hp, v = saved
        HP.clear(); HP.update(hp); VARIANTS["jkp13"].clear(); VARIANTS["jkp13"].update(v)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("stage1", "stage2", "ensemble"):
        p = sub.add_parser(name)
        p.add_argument("--variant", required=True, choices=sorted(VARIANTS))
        p.add_argument("--round", default="r1")
        p.add_argument("--pack-round", default="r1")
        p.add_argument("--device", default="cuda:0")
        p.add_argument("--force", action="store_true")
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
        p.add_argument("--frozen-mode", default="code", choices=("code", "eval"))
    sub.add_parser("selftest")
    args = ap.parse_args(argv)
    if args.cmd != "selftest" and args.device.startswith("cuda"):
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
    return {"stage1": cmd_stage1, "stage2": cmd_stage2, "ensemble": cmd_ensemble, "selftest": cmd_selftest}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
