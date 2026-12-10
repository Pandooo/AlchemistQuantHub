#!/usr/bin/env python3
"""us_cmm_research r1 — 训练 / 验证 / 推理 (construct SKILL §4.8 三文件之 train_r{N}.py).

SPEC: factor/panyue/us_cmm_research/SPEC.md (v0.1.1) §3.3 / §3.4 / §3.5

职责: 扩窗批次训练 (Adam + 早停) / P14 ep 级 resume / P14 设备全调度 (_GpuPack) / checkpoint +
manifest 读写 / pack 路径推理 (诊断用) / selftest。
不该出现的东西: matrix 直接装载、特征构造逻辑、BaseFactor 类。

用法:
  .venv/bin/python3 train_r1.py selftest
  .venv/bin/python3 train_r1.py train [--pack PATH] [--ckpt-root PATH] [--vintages all|2009-12,2011-12] [--seeds 990201,...]
                                       [--device auto|cpu|mps|cuda] [--max-epochs N]
  .venv/bin/python3 train_r1.py infer [--pack PATH] [--ckpt-root PATH] [--out rounds/r1/results/pack_infer_score.parquet]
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
import torch

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import factor_r1 as FM  # noqa: E402

RESEARCH_DIR = HERE.parent
DEFAULT_ROUND_DIR = FM.resolve_round_dir(RESEARCH_DIR)                    # SPEC.3.5 ROUND_DIR (env > 最新轮次 > r1)
DEFAULT_PACK = FM.resolve_pack_path(RESEARCH_DIR, DEFAULT_ROUND_DIR)     # SPEC.3.5 PACK_REUSE (当前轮次 → 更早轮次)
DEFAULT_VARIANT = "ma"                                                    # SPEC.3.5 VARIANTS: 0.3.0 主线 US_CMM_MA
DEFAULT_CKPT_ROOT = DEFAULT_ROUND_DIR / "checkpoints" / f"us_cmm_{DEFAULT_VARIANT}"


def ckpt_root_for(variant: str, round_dir: Path = DEFAULT_ROUND_DIR) -> Path:
    """SPEC.3.5 VARIANTS: checkpoint 根 <ROUND_DIR>/checkpoints/us_cmm_<variant>。"""
    if variant not in FM.VARIANT_CHARS:
        raise ValueError(f"未知变体 {variant!r}, 可选 {sorted(FM.VARIANT_CHARS)}")
    return Path(round_dir) / "checkpoints" / f"us_cmm_{variant}"


def _log(msg: str) -> None:
    print(f"[train_r1 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def pick_device(name: str = "auto") -> torch.device:
    if name != "auto":
        return torch.device(name)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


# ---------------------------------------------------------------------------
# P14 ②: 设备全调度 — pack 常驻设备, per-step 采样全在设备上完成
# ---------------------------------------------------------------------------
def rank_normal_labels(y: torch.Tensor, month_id: torch.Tensor) -> torch.Tensor:
    """SPEC.3.3 TARGET_NORM=rank_normal (0.2.0 主线; r1 时为 A8 消融 M1b): 逐月把标签换成秩 → 标准正态分位
    Φ⁻¹((rank − 0.5)/N), 平均秩处理并列; 只在有限值处计算, 保持逐月截面对齐 (pack 内 y 为 z-score, 秩不变)。"""
    import math

    out = torch.full_like(y, float("nan"))
    yn = y.cpu().numpy(); mn = month_id.cpu().numpy(); res = np.full_like(yn, np.nan, dtype=np.float32)
    from scipy.stats import norm, rankdata
    for m in np.unique(mn):
        sel = (mn == m) & np.isfinite(yn)
        n = int(sel.sum())
        if n < 5:
            continue
        rk = rankdata(yn[sel])                      # 1..n
        res[sel] = norm.ppf((rk - 0.5) / n).astype(np.float32)
    out.copy_(torch.from_numpy(res).to(y.device))
    return out


class _GpuPack:
    """pack 张量一次性搬到设备 (cuda/mps); CPU 设备时保持在 host (selftest fallback)。"""

    def __init__(self, pack: dict, device: torch.device, label_transform: str = FM.TARGET_NORM,
                 variant: str | None = None) -> None:
        self.device = device
        names = list(pack.get("char_names", FM.CHAR_NAMES))
        x = pack["x"]
        if variant is not None:                       # SPEC.3.5 VARIANTS: 从同一 pack 切出变体特征列
            cols = FM.variant_column_index(names, variant)
            if cols != list(range(x.shape[1])):
                x = x[:, cols].contiguous()
            names = [names[i] for i in cols]
        self.variant = variant
        self.char_list = tuple(names)
        self.x = x.to(device)
        self.r = pack["r"].to(device)
        self.mask = pack["mask"].to(device)
        y = pack["y"]
        if label_transform == "rank_normal":
            y = rank_normal_labels(y, pack["month_id"])
        elif label_transform != "zscore":
            raise ValueError(f"未知 label_transform={label_transform!r}")
        self.label_transform = label_transform
        self.y = y.to(device)
        self.month_id = pack["month_id"].to(device)
        self.months = pd.to_datetime(pack["months"]).to_period("M")

    def sample_index(self, months: list[pd.Period], require_label: bool = True) -> torch.Tensor:
        month_ids = torch.tensor([i for i, m in enumerate(self.months) if m in set(months)],
                                 device=self.device, dtype=torch.int32)
        sel = torch.isin(self.month_id, month_ids)
        if require_label:
            sel &= torch.isfinite(self.y)
        return torch.nonzero(sel, as_tuple=False).squeeze(1)


def _batch_gpu(gp: _GpuPack, idx: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """按索引取 batch (全设备张量, 无 host 传输)。"""
    return gp.x[idx], gp.r[idx], gp.mask[idx], gp.y[idx]


def _batch_numpy(pack: dict, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """CPU/numpy 参考路径 (selftest 对拍)。"""
    return (pack["x"].numpy()[idx], pack["r"].numpy()[idx], pack["mask"].numpy()[idx], pack["y"].numpy()[idx])


# ---------------------------------------------------------------------------
# P14 ①: ep 级中继保护
# ---------------------------------------------------------------------------
def _ckpt_path(ckpt_root: Path, cutoff: pd.Period, seed: int) -> Path:
    return ckpt_root / FM.vintage_dirname(cutoff) / f"seed_{seed}.pt"


def _resume_path(ckpt_root: Path, cutoff: pd.Period, seed: int) -> Path:
    return _ckpt_path(ckpt_root, cutoff, seed).with_suffix(".resume.pt")


def _atomic_save(obj: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def _save_resume(path: Path, model: torch.nn.Module, opt: torch.optim.Optimizer, epoch: int,
                 best_state: dict | None, best_val: float, best_epoch: int, patience_left: int,
                 history: list[dict]) -> None:
    _atomic_save({
        "epoch": epoch,
        "model": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "opt": opt.state_dict(),
        "best_state": best_state,
        "best_val": best_val,
        "best_epoch": best_epoch,
        "patience_left": patience_left,
        "history": history,
        "torch_rng": torch.get_rng_state(),
    }, path)


def _load_resume(path: Path, model: torch.nn.Module, opt: torch.optim.Optimizer, device: torch.device) -> dict | None:
    if not path.exists():
        return None
    state = torch.load(path, map_location="cpu", weights_only=False)
    model.load_state_dict(state["model"])
    model.to(device)
    opt.load_state_dict(state["opt"])
    torch.set_rng_state(state["torch_rng"])
    return state


# ---------------------------------------------------------------------------
# 训练
# ---------------------------------------------------------------------------
def _eval_loss(model: torch.nn.Module, gp: _GpuPack, idx: torch.Tensor, batch: int) -> float:
    """验证损失: 设备上逐 batch 求和 (float32), host 侧 float64 累积 (MPS 无 float64)。"""
    model.eval()
    total = 0.0
    n = 0
    with torch.no_grad():
        for s in range(0, idx.numel(), batch):
            x, r, m, y = _batch_gpu(gp, idx[s: s + batch])
            pred = FM.cmm_signal(model(x), r, m)
            total += float(torch.sum((y - pred) ** 2).cpu())
            n += int(y.numel())
    model.train()
    return total / max(n, 1)


def train_one(gp: _GpuPack, cutoff: pd.Period, seed: int, ckpt_root: Path, *, max_epochs: int = FM.MAX_EPOCHS,
              patience: int = FM.PATIENCE, lr: float = FM.LR, batch: int = FM.BATCH_SIZE,
              l1: float = FM.L1_PENALTY, pack_meta: dict | None = None, min_epochs: int = 1,
              force: bool = False, zhat_scale: float = FM.ZHAT_SCALE, loss_kind: str = "mse") -> dict:
    device = gp.device
    ckpt = _ckpt_path(ckpt_root, cutoff, seed)
    if ckpt.exists() and not force:
        _log(f"skip existing checkpoint {ckpt}")
        return torch.load(ckpt, map_location="cpu", weights_only=False)["manifest"]

    lo, hi = FM.training_month_range(cutoff)
    months = [m for m in gp.months if lo <= m <= hi]
    months = sorted(set(months))
    train_m, val_m = FM.split_train_val(months)
    idx_tr = gp.sample_index(train_m)
    idx_va = gp.sample_index(val_m)
    if idx_tr.numel() < 1000 or idx_va.numel() < 200:
        raise RuntimeError(f"{cutoff} seed {seed}: 训练/验证样本不足 ({idx_tr.numel()}/{idx_va.numel()})")

    torch.manual_seed(seed)
    np.random.seed(seed)
    model = FM.CMMNet(n_in=int(gp.x.shape[1]), zhat_scale=zhat_scale).to(device)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    resume = _resume_path(ckpt_root, cutoff, seed)
    state = _load_resume(resume, model, opt, device)
    start_epoch = 1
    best_state: dict | None = None
    best_val = float("inf")
    best_epoch = 0
    patience_left = patience
    history: list[dict] = []
    if state is not None:
        start_epoch = int(state["epoch"]) + 1
        best_state, best_val = state["best_state"], float(state["best_val"])
        best_epoch, patience_left, history = int(state["best_epoch"]), int(state["patience_left"]), list(state["history"])
        _log(f"resume {cutoff} seed {seed} from epoch {start_epoch} (best_val={best_val:.6f} @ep{best_epoch})")

    gen = torch.Generator(device="cpu")
    gen.manual_seed(seed * 1000 + 7)
    n_tr = idx_tr.numel()
    t0 = time.time()
    model.train()
    for epoch in range(start_epoch, max_epochs + 1):
        perm = torch.randperm(n_tr, generator=gen).to(device)
        loss_sum = torch.zeros((), device=device)
        n_steps = 0
        for s in range(0, n_tr, batch):
            bidx = idx_tr[perm[s: s + batch]]
            if bidx.numel() < 2:
                continue
            x, r, m, y = _batch_gpu(gp, bidx)
            loss = FM.cmm_loss(model, x, r, m, y, l1_penalty=l1, loss_kind=loss_kind)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            loss_sum = loss_sum + loss.detach()
            n_steps += 1
        train_loss = float((loss_sum / max(n_steps, 1)).cpu())
        val_loss = _eval_loss(model, gp, idx_va, batch)
        history.append({"epoch": epoch, "train_mse": train_loss, "val_mse": val_loss})
        improved = val_loss < best_val - 1e-12
        if improved:
            best_val, best_epoch = val_loss, epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            patience_left = patience
        elif epoch >= min_epochs:
            patience_left -= 1
        _save_resume(resume, model, opt, epoch, best_state, best_val, best_epoch, patience_left, history)
        if epoch % 5 == 0 or epoch == start_epoch:
            _log(f"{cutoff} seed {seed} ep{epoch} train={train_loss:.6f} val={val_loss:.6f} best={best_val:.6f}@{best_epoch} "
                 f"patience_left={patience_left} {time.time() - t0:.0f}s")
        if patience_left <= 0:
            break

    if best_state is None:
        raise RuntimeError("训练未产生任何有效 epoch")
    manifest = {
        "schema_version": FM.CHECKPOINT_SCHEMA_VERSION,
        "pack_variant": FM.VARIANT,
        "variant": getattr(gp, "variant", None) or "mkt",           # SPEC.3.5 VARIANTS (mkt / ma)
        "train_start": FM.TRAIN_START_MONTH,                          # SPEC.3.4 日程标识 (r1/r2 权重无此字段 → 互斥)
        "vintage": str(cutoff),
        "label_cutoff": str(cutoff),
        "serving_start": str(cutoff),
        "serving_end": str(cutoff + FM.REFIT_EVERY_MONTHS - 1),
        "seed": seed,
        "train_months": [str(train_m[0]), str(train_m[-1]), len(train_m)],
        "val_months": [str(val_m[0]), str(val_m[-1]), len(val_m)],
        "n_train_samples": int(n_tr),
        "n_val_samples": int(idx_va.numel()),
        "best_epoch": best_epoch,
        "val_mse": best_val,
        "epochs_run": history[-1]["epoch"] if history else 0,
        "hyper": {"lr": lr, "batch": batch, "max_epochs": max_epochs, "patience": patience, "l1": l1,
                  "layers": list(FM.FFN_LAYERS), "activation": "GELU", "batch_norm": True, "zhat_scale": zhat_scale,
                  "loss_kind": loss_kind, "label_transform": getattr(gp, "label_transform", "zscore")},
        "char_list": list(getattr(gp, "char_list", FM.CHAR_NAMES)),
        "universe_policy": FM.UNIVERSE_POLICY_ID,
        "code_sha256": FM.code_sha256(),
        "pack_sha256": (pack_meta or {}).get("pack_sha256"),
        "pack_data_end": (pack_meta or {}).get("data_end"),
        "device": str(device),
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "history": history,
    }
    _atomic_save({"state_dict": best_state, "manifest": manifest}, ckpt)
    resume.unlink(missing_ok=True)
    _log(f"saved {ckpt} best_epoch={best_epoch} val_mse={best_val:.6f} epochs={manifest['epochs_run']} {time.time() - t0:.0f}s")
    return manifest


def write_vintage_manifest(ckpt_root: Path, cutoff: pd.Period) -> Path:
    vdir = ckpt_root / FM.vintage_dirname(cutoff)
    seeds = {}
    for seed in FM.SEEDS:
        p = _ckpt_path(ckpt_root, cutoff, seed)
        if p.exists():
            m = torch.load(p, map_location="cpu", weights_only=False)["manifest"]
            seeds[str(seed)] = {k: m[k] for k in ("best_epoch", "val_mse", "epochs_run", "n_train_samples", "n_val_samples")}
            variant, n_in = m.get("variant"), len(m.get("char_list", []))
    doc = {"vintage": str(cutoff), "label_cutoff": str(cutoff), "serving_start": str(cutoff),
           "variant": locals().get("variant"), "n_chars": locals().get("n_in"), "train_start": FM.TRAIN_START_MONTH,
           "serving_end": str(cutoff + FM.REFIT_EVERY_MONTHS - 1), "seeds": seeds, "n_seeds_expected": len(FM.SEEDS),
           "complete": len(seeds) == len(FM.SEEDS), "code_sha256": FM.code_sha256(), "written_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    out = vdir / "manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def cmd_train(args: argparse.Namespace) -> None:
    from feature_r1 import load_pack

    device = pick_device(args.device)
    pack = load_pack(Path(args.pack))
    ckpt_root = Path(args.ckpt_root) if args.ckpt_root else ckpt_root_for(args.variant)
    _log(f"pack {args.pack} samples={pack['x'].shape[0]:,} months={len(pack['months'])} device={device} "
         f"variant={args.variant} label_transform={args.label_transform} loss={args.loss} ckpt_root={ckpt_root}")
    gp = _GpuPack(pack, device, label_transform=args.label_transform, variant=args.variant)
    last_month = pd.Period(pack["months"][-1], freq="M")
    cutoffs = FM.vintage_cutoffs(last_month)
    if args.vintages != "all":
        want = {pd.Period(v, freq="M") for v in args.vintages.split(",")}
        cutoffs = [c for c in cutoffs if c in want]
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else list(FM.SEEDS)
    _log(f"vintages={[str(c) for c in cutoffs]} seeds={seeds} n_chars={gp.x.shape[1]}")
    for c in cutoffs:
        for seed in seeds:
            train_one(gp, c, seed, ckpt_root, max_epochs=args.max_epochs, patience=args.patience, lr=args.lr, batch=args.batch,
                      pack_meta={"pack_sha256": pack["pack_sha256"], "data_end": pack["data_end"]}, force=args.force,
                      zhat_scale=args.zhat_scale, loss_kind=args.loss)
        write_vintage_manifest(ckpt_root, c)
    _log("train done")


# ---------------------------------------------------------------------------
# 推理 (pack 路径, 诊断用; 正式 score 由 backtest 阶段 FactorRunner 经 factor.py 产出)
# ---------------------------------------------------------------------------
def load_models(ckpt_root: Path, cutoff: pd.Period, device: torch.device) -> list[torch.nn.Module]:
    models = []
    for seed in FM.SEEDS:
        p = _ckpt_path(ckpt_root, cutoff, seed)
        if not p.exists():
            raise FileNotFoundError(f"缺 checkpoint: {p}")
        obj = torch.load(p, map_location="cpu", weights_only=False)
        model = FM.CMMNet(n_in=len(obj["manifest"].get("char_list", FM.CHAR_NAMES)))
        model.load_state_dict(obj["state_dict"])
        model.to(device).eval()
        models.append(model)
    return models


def cmd_infer(args: argparse.Namespace) -> None:
    from feature_r1 import load_pack

    device = pick_device(args.device)
    pack = load_pack(Path(args.pack))
    gp = _GpuPack(pack, device, variant=args.variant)
    ckpt_root = Path(args.ckpt_root) if args.ckpt_root else ckpt_root_for(args.variant)
    cutoffs = sorted(c for c in (FM.parse_vintage_dirname(p.name) for p in ckpt_root.glob("vintage_*")) if c is not None)
    symbols = np.asarray(pack["symbols"], dtype=object)
    months = pd.to_datetime(pack["months"])
    rows = {}
    with torch.no_grad():
        for k, T in enumerate(months):
            c = FM.select_vintage(T, cutoffs)
            if c is None:
                continue
            models = load_models(ckpt_root, c, device)
            idx = torch.nonzero(gp.month_id == k, as_tuple=False).squeeze(1)
            x, r, m, _ = _batch_gpu(gp, idx)
            sig = torch.stack([FM.cmm_signal(mod(x), r, m) for mod in models]).mean(0).cpu().numpy()
            sid = pack["sym_id"].numpy()[idx.cpu().numpy()]
            rows[T] = pd.Series(sig, index=symbols[sid])
    score = pd.DataFrame(rows).T.sort_index()
    out = Path(args.out) if args.out else DEFAULT_ROUND_DIR / "results" / f"pack_infer_score_{args.variant}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    score.to_parquet(out)
    _log(f"infer[{args.variant}]: {score.shape} → {out} (months served {len(rows)}/{len(months)})")


# ---------------------------------------------------------------------------
# selftest (P14 CP2 扩展: resume 读写 + 设备/numpy 路径对拍 + 信号恒等式)
# ---------------------------------------------------------------------------
def cmd_selftest(args: argparse.Namespace) -> None:
    import tempfile

    rng = np.random.default_rng(0)
    n_sym, n_months = 400, 30
    months = pd.period_range(FM.TRAIN_START_MONTH, periods=n_months, freq="M")
    X = rng.uniform(-1, 1, size=(n_sym * n_months, FM.N_CHARS)).astype(np.float32)
    R = (rng.standard_normal((n_sym * n_months, FM.N_FORMATION)) * 0.02).astype(np.float32)
    M = rng.uniform(size=R.shape) > 0.05
    M[:, :3] = True
    R = np.where(M, R, 0.0).astype(np.float32)
    zhat_true = X[:, 0] * 30.0
    Y = FM.cmm_signal_numpy(zhat_true, R, M) * 50 + rng.standard_normal(n_sym * n_months) * 0.5
    Y = ((Y - Y.mean()) / Y.std()).astype(np.float32)
    pack = {"x": torch.from_numpy(X), "r": torch.from_numpy(R), "mask": torch.from_numpy(M), "y": torch.from_numpy(Y),
            "month_id": torch.from_numpy(np.repeat(np.arange(n_months, dtype=np.int32), n_sym)),
            "months": [str((m.to_timestamp(how="end")).date()) for m in months], "symbols": [f"s{i}" for i in range(n_sym)]}

    # 1) 信号恒等式: ẑ=0 → SM; numpy vs torch 对拍
    z0 = np.zeros(n_sym)
    sm = FM.sm_signal(R[:n_sym], M[:n_sym])
    cmm0 = FM.cmm_signal_numpy(z0, R[:n_sym], M[:n_sym])
    assert np.nanmax(np.abs(sm - cmm0)) < 1e-6, "ẑ=0 的 CMM 应等于 SM"
    zt = torch.from_numpy(zhat_true[:n_sym])
    diff = np.abs(FM.cmm_signal(zt, torch.from_numpy(R[:n_sym]), torch.from_numpy(M[:n_sym])).numpy()
                  - FM.cmm_signal_numpy(zhat_true[:n_sym], R[:n_sym], M[:n_sym])).max()
    assert diff < 1e-5, f"torch/numpy CMM 不一致 {diff}"
    print(f"[1] 信号恒等式 PASS (ẑ=0→SM, torch vs numpy max diff {diff:.2e})")

    # 2) 设备路径 vs numpy 路径 (P14 ②)
    device = pick_device(args.device)
    gp = _GpuPack(pack, device)
    idx = torch.arange(0, 512, device=device)
    xg, rg, mg, yg = _batch_gpu(gp, idx)
    xn, rn, mn, yn = _batch_numpy(pack, np.arange(0, 512))
    model = FM.CMMNet().to(device).eval()
    with torch.no_grad():
        pg = FM.cmm_signal(model(xg), rg, mg).cpu().numpy()
        pn = FM.cmm_signal_numpy(model(torch.from_numpy(xn).to(device)).cpu().numpy(), rn, mn)
    d2 = float(np.max(np.abs(pg - pn)))
    assert d2 < 1e-5, f"设备路径与 numpy 路径不一致 {d2}"
    print(f"[2] 设备({device})/numpy 采样路径对拍 PASS (max diff {d2:.2e})")

    # 3) 训练 + 早停 + resume 续训 (P14 ①)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cutoff = pd.Period(FM.TRAIN_START_MONTH, freq="M") + 29          # 合成 30 个月的末月作标签截止
        FM_TRAIN_START = FM.TRAIN_START_MONTH
        man = train_one(gp, cutoff, 1, root, max_epochs=3, patience=5, batch=1024)
        assert man["epochs_run"] == 3 and _ckpt_path(root, cutoff, 1).exists() and not _resume_path(root, cutoff, 1).exists()
        # 模拟中断: 只跑 2 个 epoch (resume 留在盘上), 再以 max_epochs=4 重启, 应从 ep3 续到 ep4
        seed = 2
        model2 = FM.CMMNet().to(device); opt2 = torch.optim.Adam(model2.parameters(), lr=FM.LR)
        _save_resume(_resume_path(root, cutoff, seed), model2, opt2, epoch=2, best_state={k: v.cpu() for k, v in model2.state_dict().items()},
                     best_val=1.0, best_epoch=2, patience_left=5, history=[{"epoch": 1, "train_mse": 1, "val_mse": 1}, {"epoch": 2, "train_mse": 1, "val_mse": 1}])
        man2 = train_one(gp, cutoff, seed, root, max_epochs=4, patience=5, batch=1024)
        epochs = [h["epoch"] for h in man2["history"]]
        assert epochs == [1, 2, 3, 4], f"resume 后 epoch 序列应连续: {epochs}"
        assert not _resume_path(root, cutoff, seed).exists(), "正式 checkpoint 落盘后 resume 应删除"
        # 梯度有效: 有信号的合成数据上 val 应低于常数预测 (=1.0 方差)
        assert man["val_mse"] < 1.0, f"val_mse {man['val_mse']} 未低于常数基线"
        print(f"[3] resume 续训 PASS (epoch 序列 {epochs}); 早停/checkpoint/manifest 写读 PASS; 合成数据 val_mse={man['val_mse']:.4f} < 1.0")
        first = pd.Period(FM.FIRST_LABEL_CUTOFF, freq="M")
        t_first = first.to_timestamp(how="end").normalize(); t_prev = (first - 1).to_timestamp(how="end").normalize()
        cuts = FM.vintage_cutoffs("2026-08")
        print("[4] 批次契约:", [str(c) for c in cuts], f"→ T={t_first.date()} 选", FM.select_vintage(t_first, cuts), f"; T={t_prev.date()} 选", FM.select_vintage(t_prev, cuts))
        assert str(FM.select_vintage(t_first, cuts)) == FM.FIRST_LABEL_CUTOFF
        assert FM.select_vintage(t_prev, cuts) is None
        assert str(FM.select_vintage(pd.Timestamp("2026-08-31"), cuts)) == str(cuts[-1])
        lo, hi = FM.training_month_range(first)
        assert str(lo) == FM_TRAIN_START and hi == first - 1
        tr, va = FM.split_train_val(list(pd.period_range(lo, hi, freq="M")))
        print(f"    首批次训练月 {lo}..{tr[-1]} ({len(tr)}), 验证月 {va[0]}..{va[-1]} ({len(va)})")
    print("SELFTEST PASS")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest"); s.add_argument("--device", default="auto")
    t = sub.add_parser("train")
    t.add_argument("--pack", default=str(DEFAULT_PACK)); t.add_argument("--ckpt-root", default=None, help="默认 <ROUND_DIR>/checkpoints/us_cmm_<variant>")
    t.add_argument("--variant", default=DEFAULT_VARIANT, choices=sorted(FM.VARIANT_CHARS), help="SPEC.3.5 VARIANTS: mkt = US_CMM_MKT (26 特征) / ma = US_CMM_MA (76 特征)")
    t.add_argument("--vintages", default="all"); t.add_argument("--seeds", default=None)
    t.add_argument("--device", default="auto"); t.add_argument("--max-epochs", type=int, default=FM.MAX_EPOCHS)
    t.add_argument("--patience", type=int, default=FM.PATIENCE); t.add_argument("--force", action="store_true")
    t.add_argument("--lr", type=float, default=FM.LR); t.add_argument("--batch", type=int, default=FM.BATCH_SIZE)
    t.add_argument("--zhat-scale", type=float, default=FM.ZHAT_SCALE, help="ẑ 输出尺度 κ (默认 1.0 = 论文字面); 随 checkpoint 落盘")
    t.add_argument("--label-transform", default=FM.TARGET_NORM, choices=["zscore", "rank_normal"],
                   help=f"SPEC.3.3 TARGET_NORM 标签截面变换 (默认 = factor_r1.TARGET_NORM = {FM.TARGET_NORM}); 另一读法仅作 A8 对照, 不入正式 checkpoint 根")
    t.add_argument("--loss", default="mse", choices=["mse", "corr"], help="A8 消融 M2: mse = 论文字面; corr = 预测 batch 内标准化后的 MSE (尺度无关对照)")
    i = sub.add_parser("infer")
    i.add_argument("--pack", default=str(DEFAULT_PACK)); i.add_argument("--ckpt-root", default=None)
    i.add_argument("--variant", default=DEFAULT_VARIANT, choices=sorted(FM.VARIANT_CHARS))
    i.add_argument("--out", default=None, help="默认 <ROUND_DIR>/results/pack_infer_score_<variant>.parquet"); i.add_argument("--device", default="auto")
    args = ap.parse_args()
    {"selftest": cmd_selftest, "train": cmd_train, "infer": cmd_infer}[args.cmd](args)


if __name__ == "__main__":
    main()
