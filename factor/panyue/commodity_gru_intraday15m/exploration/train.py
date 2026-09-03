from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import contextlib
from datetime import datetime
import json
import os
from pathlib import Path
import random
import socket
import time

import numpy as np
import pandas as pd
import torch

import config as CFG
import data_pack as DP
from model import (
    CommodityGRUConfig,
    CommodityIntradayGRU,
    alpha_risk_loss,
    masked_r2,
    masked_zscore_target,
    rank_ic,
)


@contextlib.contextmanager
def _path_lock(path: Path, *, stale_seconds: float = 600.0):
    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "pid": os.getpid(),
                        "host": socket.gethostname(),
                        "created_at": datetime.now().isoformat(timespec="seconds"),
                    },
                    f,
                    ensure_ascii=False,
                )
            break
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                age = 0.0
            if age > stale_seconds:
                lock.unlink(missing_ok=True)
                continue
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _json_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))


def _log(round_name: str, message: str) -> None:
    ts = datetime.now().isoformat(timespec="seconds")
    line = f"[{ts}] {message}"
    print(line, flush=True)
    log_path = CFG.round_dir(round_name) / "logs" / "train.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with _path_lock(log_path):
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def _append_metric(round_name: str, payload: dict) -> None:
    path = CFG.round_dir(round_name) / "logs" / "train_metrics.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with _path_lock(path):
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _checkpoint_is_compatible(ckpt: Path) -> bool:
    if not ckpt.exists() or ckpt.stat().st_size <= 0:
        return False
    try:
        payload = torch.load(ckpt, map_location="cpu", weights_only=False)
    except Exception:
        return False
    model_config = payload.get("model_config") or {}
    manifest = payload.get("manifest") or {}
    return (
        int(manifest.get("checkpoint_version", 0)) == CFG.CHECKPOINT_VERSION
        and int(manifest.get("horizon_days", -1)) == CFG.HORIZON_DAYS
        and str(manifest.get("feature_set", "full")) == CFG.FEATURE_SET
        and int(model_config.get("d_in", -1)) == CFG.D_IN
        and int(model_config.get("n_alpha_heads", -1)) == CFG.ALPHA_HEADS
        and int(model_config.get("n_risk_heads", -1)) == CFG.RISK_HEADS
    )


@contextlib.contextmanager
def _checkpoint_lock(ckpt: Path, *, round_name: str, asof_year: int, seed: int):
    lock = Path(str(ckpt) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    host = socket.gethostname()
    while True:
        if ckpt.exists() and ckpt.stat().st_size > 0:
            if _checkpoint_is_compatible(ckpt):
                _log(round_name, f"skip existing checkpoint asof_year={asof_year} seed={seed} path={ckpt}")
                yield False
                return
            raise RuntimeError(
                f"incompatible checkpoint exists for alpha/risk v2: {ckpt}. "
                "Archive old scalar-head checkpoints before retraining."
            )
        payload = {
            "pid": os.getpid(),
            "host": host,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "asof_year": int(asof_year),
            "seed": int(seed),
            "checkpoint": str(ckpt),
        }
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            break
        except FileExistsError:
            try:
                old = json.loads(lock.read_text(encoding="utf-8"))
            except Exception:
                old = {}
            old_pid = int(old.get("pid") or 0)
            old_host = str(old.get("host") or "")
            if old_host == host and old_pid and not _pid_alive(old_pid):
                lock.unlink(missing_ok=True)
                _log(round_name, f"remove stale lock {lock}")
                continue
            _log(round_name, f"wait active checkpoint lock {lock}")
            time.sleep(30)
    try:
        yield True
    finally:
        lock.unlink(missing_ok=True)


def _save_resume(path: Path, model: CommodityIntradayGRU, opt: torch.optim.Optimizer, epoch: int, best_state: dict, best_val: float, patience_left: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    torch.save(
        {
            "checkpoint_version": CFG.CHECKPOINT_VERSION,
            "model_config": model.cfg.to_dict(),
            "model": {k: v.detach().cpu() for k, v in model.state_dict().items()},
            "opt": opt.state_dict(),
            "epoch": int(epoch),
            "best_state": best_state,
            "best_val": float(best_val),
            "patience_left": int(patience_left),
        },
        tmp,
    )
    os.replace(tmp, path)


def _load_resume(path: Path, model: CommodityIntradayGRU, opt: torch.optim.Optimizer, device: torch.device) -> tuple[int, dict | None, float, int] | None:
    if not path.exists():
        return None
    payload = torch.load(path, map_location=device, weights_only=False)
    model_config = payload.get("model_config") or {}
    if (
        int(payload.get("checkpoint_version", 0)) != CFG.CHECKPOINT_VERSION
        or int(model_config.get("d_in", -1)) != CFG.D_IN
        or int(model_config.get("n_alpha_heads", -1)) != CFG.ALPHA_HEADS
        or int(model_config.get("n_risk_heads", -1)) != CFG.RISK_HEADS
    ):
        raise RuntimeError(f"incompatible resume cache for commodity GRU r2: {path}")
    model.load_state_dict(payload["model"], strict=True)
    opt.load_state_dict(payload["opt"])
    return int(payload["epoch"]) + 1, payload.get("best_state"), float(payload.get("best_val", -np.inf)), int(payload.get("patience_left", 0))


def _split_train_val(indices: list[int]) -> tuple[list[int], list[int]]:
    if len(indices) < 2:
        return indices, []
    split = max(1, int(round(len(indices) * (1.0 - CFG.VALID_RATIO))))
    split = min(split, len(indices) - 1)
    return indices[:split], indices[split:]


def _mean(values: list[float]) -> float:
    return float(np.mean(values)) if values else float("nan")


def _evaluate(model: CommodityIntradayGRU, pack: DP.CommodityIntradayPack, indices: list[int], scaler: dict, device: torch.device) -> dict:
    model.eval()
    losses: list[float] = []
    alpha_mses: list[float] = []
    risk_r2s: list[float] = []
    orths: list[float] = []
    train_rankics: list[float] = []
    r2s: list[float] = []
    ics: list[float] = []
    with torch.no_grad():
        for end_idx in indices:
            x, mask, y, _asset_idx, ymask = DP.window_sample(pack, end_idx, scaler=scaler, require_label=True)
            if len(y) < 3 or not bool(np.asarray(ymask).any()):
                continue
            xt = torch.from_numpy(x).to(device)
            mt = torch.from_numpy(mask).to(device)
            yt = torch.from_numpy(y).to(device)
            vt = torch.from_numpy(ymask).to(device)
            outputs = model.factor_outputs(xt, mt)
            pred = outputs["score"]
            loss, parts = alpha_risk_loss(
                outputs,
                yt,
                vt,
                risk_r2_weight=CFG.RISK_R2_LOSS_WEIGHT,
                orth_weight=CFG.ORTH_LOSS_WEIGHT,
                rankic_weight=CFG.RANKIC_LOSS_WEIGHT,
                soft_rank_tau=CFG.SOFT_RANK_TAU,
            )
            target_z = masked_zscore_target(yt, vt)
            r2 = masked_r2(pred, target_z, vt)
            ic = rank_ic(pred, yt, vt)
            losses.append(float(loss.detach().cpu()))
            alpha_mses.append(float(parts["alpha_mse"].detach().cpu()))
            risk_r2s.append(float(parts["risk_r2"].detach().cpu()))
            orths.append(float(parts["orth"].detach().cpu()))
            train_rankics.append(float(parts["rankic"].detach().cpu()))
            if torch.isfinite(r2):
                r2s.append(float(r2.detach().cpu()))
            if torch.isfinite(ic):
                ics.append(float(ic.detach().cpu()))
    return {
        "loss": _mean(losses),
        "alpha_mse": _mean(alpha_mses),
        "risk_r2": _mean(risk_r2s),
        "orth": _mean(orths),
        "loss_rankic": _mean(train_rankics),
        "r2": _mean(r2s),
        "rankic": _mean(ics),
        "dates": int(len(indices)),
    }


def _train_epoch(
    model: CommodityIntradayGRU,
    pack: DP.CommodityIntradayPack,
    indices: list[int],
    scaler: dict,
    device: torch.device,
    opt: torch.optim.Optimizer,
    rng: np.random.Generator,
    *,
    max_dates: int = 0,
) -> dict:
    model.train()
    order = np.asarray(indices, dtype=np.int64)
    rng.shuffle(order)
    if max_dates and len(order) > max_dates:
        order = order[:max_dates]
    losses: list[float] = []
    alpha_mses: list[float] = []
    risk_r2s: list[float] = []
    orths: list[float] = []
    train_rankics: list[float] = []
    r2s: list[float] = []
    for end_idx in order.tolist():
        x, mask, y, _asset_idx, ymask = DP.window_sample(pack, int(end_idx), scaler=scaler, require_label=True)
        if len(y) < 3 or not bool(np.asarray(ymask).any()):
            continue
        xt = torch.from_numpy(x).to(device)
        mt = torch.from_numpy(mask).to(device)
        yt = torch.from_numpy(y).to(device)
        vt = torch.from_numpy(ymask).to(device)
        outputs = model.factor_outputs(xt, mt)
        pred = outputs["score"]
        loss, parts = alpha_risk_loss(
            outputs,
            yt,
            vt,
            risk_r2_weight=CFG.RISK_R2_LOSS_WEIGHT,
            orth_weight=CFG.ORTH_LOSS_WEIGHT,
            rankic_weight=CFG.RANKIC_LOSS_WEIGHT,
            soft_rank_tau=CFG.SOFT_RANK_TAU,
        )
        if not torch.isfinite(loss):
            continue
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), CFG.GRAD_CLIP_NORM)
        opt.step()
        losses.append(float(loss.detach().cpu()))
        alpha_mses.append(float(parts["alpha_mse"].detach().cpu()))
        risk_r2s.append(float(parts["risk_r2"].detach().cpu()))
        orths.append(float(parts["orth"].detach().cpu()))
        train_rankics.append(float(parts["rankic"].detach().cpu()))
        target_z = masked_zscore_target(yt, vt)
        r2 = masked_r2(pred.detach(), target_z, vt)
        if torch.isfinite(r2):
            r2s.append(float(r2.detach().cpu()))
    return {
        "loss": _mean(losses),
        "alpha_mse": _mean(alpha_mses),
        "risk_r2": _mean(risk_r2s),
        "orth": _mean(orths),
        "loss_rankic": _mean(train_rankics),
        "r2": _mean(r2s),
        "dates": int(len(order)),
        "batches": int(len(losses)),
    }


def train_one_year(
    pack: DP.CommodityIntradayPack,
    *,
    asof_year: int,
    seed: int,
    round_name: str,
    max_epochs: int,
    patience: int,
    max_dates_per_epoch: int = 0,
    device: torch.device | None = None,
) -> dict:
    task = CFG.train_task(asof_year)
    device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    _set_seed(seed + asof_year * 100)
    all_train = DP.sample_end_indices(pack, start=task.train_start, end=task.train_end, require_label=True)
    train_idx, val_idx = _split_train_val(all_train)
    if not train_idx or not val_idx:
        raise RuntimeError(f"asof_year={asof_year} train/valid 为空: train={len(train_idx)} valid={len(val_idx)}")

    scaler = DP.fit_scaler(pack, train_idx)
    model_cfg = CommodityGRUConfig()
    model = CommodityIntradayGRU(model_cfg).to(device)
    opt = torch.optim.Adam(model.parameters(), lr=CFG.LEARNING_RATE)
    rng = np.random.default_rng(seed + asof_year)
    ckpt = CFG.checkpoint_path(asof_year, seed, round_name)
    resume = CFG.resume_path(asof_year, seed, round_name)
    best_state: dict | None = None
    best_val = -np.inf
    patience_left = patience
    start_epoch = 1
    resumed = _load_resume(resume, model, opt, device)
    if resumed is not None:
        start_epoch, best_state, best_val, patience_left = resumed
        _log(round_name, f"resume asof_year={asof_year} seed={seed} from epoch={start_epoch}")

    for epoch in range(start_epoch, max_epochs + 1):
        train_metrics = _train_epoch(
            model,
            pack,
            train_idx,
            scaler,
            device,
            opt,
            rng,
            max_dates=max_dates_per_epoch,
        )
        val_metrics = _evaluate(model, pack, val_idx, scaler, device)
        val_score = val_metrics["rankic"]
        if np.isfinite(val_score) and val_score > best_val:
            best_val = float(val_score)
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            patience_left = patience
        else:
            patience_left -= 1
        payload = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "asof_year": int(asof_year),
            "seed": int(seed),
            "epoch": int(epoch),
            "train_loss": train_metrics["loss"],
            "train_alpha_mse": train_metrics["alpha_mse"],
            "train_risk_r2_loss": train_metrics["risk_r2"],
            "train_orth_loss": train_metrics["orth"],
            "train_loss_rankic": train_metrics["loss_rankic"],
            "train_r2": train_metrics["r2"],
            "train_batches": train_metrics["batches"],
            "val_loss": val_metrics["loss"],
            "val_alpha_mse": val_metrics["alpha_mse"],
            "val_risk_r2_loss": val_metrics["risk_r2"],
            "val_orth_loss": val_metrics["orth"],
            "val_loss_rankic": val_metrics["loss_rankic"],
            "val_r2": val_metrics["r2"],
            "val_rankic": val_metrics["rankic"],
            "best_val_rankic": float(best_val),
            "early_stop_metric": CFG.EARLY_STOP_METRIC,
            "patience_left": int(patience_left),
            "horizon_days": CFG.HORIZON_DAYS,
            "feature_set": CFG.FEATURE_SET,
            "alpha_heads": CFG.ALPHA_HEADS,
            "risk_heads": CFG.RISK_HEADS,
        }
        _append_metric(round_name, payload)
        _log(
            round_name,
            f"train asof={asof_year} seed={seed} ep={epoch}/{max_epochs} "
            f"loss={payload['train_loss']:.5f} val_r2={payload['val_r2']:.5f} "
            f"val_rankic={payload['val_rankic']:.5f} best_rankic={best_val:.5f} pat={patience_left}",
        )
        _save_resume(resume, model, opt, epoch, best_state or {}, best_val, patience_left)
        if patience_left <= 0:
            break

    if best_state:
        model.load_state_dict(best_state, strict=True)
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    tmp = ckpt.with_name(ckpt.name + ".tmp")
    torch.save(
        {
            "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
            "model_config": model_cfg.to_dict(),
            "scaler": scaler,
            "metrics": {
                "best_val_rankic": float(best_val),
                "epochs_ran": int(epoch),
                "early_stop_metric": CFG.EARLY_STOP_METRIC,
            },
            "manifest": {
                "factor_code": CFG.FACTOR_CODE,
                "checkpoint_version": CFG.CHECKPOINT_VERSION,
                "model_architecture": "commodity_masked_gru_alpha_risk",
                "score_output": "alpha_factors.mean(dim=1)",
                "alpha_heads": CFG.ALPHA_HEADS,
                "risk_heads": CFG.RISK_HEADS,
                "loss": "alpha_mse + risk_r2_loss + orth_loss - rankic_loss",
                "risk_r2_loss_weight": CFG.RISK_R2_LOSS_WEIGHT,
                "orth_loss_weight": CFG.ORTH_LOSS_WEIGHT,
                "rankic_loss_weight": CFG.RANKIC_LOSS_WEIGHT,
                "soft_rank_tau": CFG.SOFT_RANK_TAU,
                "asof_year": int(asof_year),
                "seed": int(seed),
                "train_start": task.train_start,
                "train_asof": task.train_end,
                "label_cutoff": task.train_end,
                "serving_year": int(asof_year + 1),
                "serving_start": f"{asof_year + 1}-01-01",
                "serving_end": f"{asof_year + 1}-12-31",
                "train_window_years": CFG.TRAIN_WINDOW_YEARS,
                "valid_split": task.valid_split,
                "lookback_days": CFG.LOOKBACK_DAYS,
                "bar_size_minutes": CFG.BAR_SIZE_MINUTES,
                "horizon_days": CFG.HORIZON_DAYS,
                "data_version": CFG.VERSION,
                "feature_set": CFG.FEATURE_SET,
                "feature_names": list(CFG.FEATURE_NAMES),
                "price_adjustment": "ratio back-adjusted continuous main contract",
                "main_switch_lag_days": 2,
                "universe": "dynamic commodity futures; no dense all-history membership",
                "scaler_path": "embedded:checkpoint.scaler",
            },
        },
        tmp,
    )
    os.replace(tmp, ckpt)
    resume.unlink(missing_ok=True)
    return {"asof_year": int(asof_year), "seed": int(seed), "checkpoint": str(ckpt), "best_val_rankic": float(best_val)}


def _load_checkpoint(path: Path, device: torch.device) -> tuple[CommodityIntradayGRU, dict, dict]:
    payload = torch.load(path, map_location=device, weights_only=False)
    cfg = CommodityGRUConfig(**payload["model_config"])
    model = CommodityIntradayGRU(cfg).to(device)
    model.load_state_dict(payload["state_dict"], strict=True)
    model.eval()
    return model, payload["scaler"], payload.get("manifest", {})


def infer_year(
    pack: DP.CommodityIntradayPack,
    *,
    infer_year: int,
    seeds: list[int],
    round_name: str,
    device: torch.device | None = None,
) -> Path:
    task = CFG.infer_task(infer_year)
    device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    models: list[tuple[CommodityIntradayGRU, dict, dict]] = []
    for seed in seeds:
        ckpt = CFG.checkpoint_path(task.checkpoint_asof_year, seed, round_name)
        if not ckpt.exists():
            _log(
                round_name,
                f"infer skip missing checkpoint infer_year={infer_year} "
                f"asof_year={task.checkpoint_asof_year} seed={seed}: {ckpt}",
            )
            continue
        models.append(_load_checkpoint(ckpt, device))
    if not models:
        raise FileNotFoundError(f"infer_year={infer_year} asof_year={task.checkpoint_asof_year} 没有可用 checkpoint")

    rows: dict[pd.Timestamp, pd.Series] = {}
    infer_idx = DP.sample_end_indices(pack, start=task.infer_start, end=task.infer_end, require_label=False)
    with torch.no_grad():
        for end_idx in infer_idx:
            signal_date = pd.Timestamp(DP.signal_date_for_end_idx(pack, end_idx))
            seed_scores: list[pd.Series] = []
            for model, scaler, _manifest in models:
                x, mask, _y, asset_idx, _ymask = DP.window_sample(pack, end_idx, scaler=scaler, require_label=False)
                if len(asset_idx) == 0:
                    continue
                pred = model(torch.from_numpy(x).to(device), torch.from_numpy(mask).to(device))
                arr = pred.detach().cpu().numpy().astype(np.float32)
                seed_scores.append(pd.Series(arr, index=[pack.underlyings[i] for i in asset_idx]))
            if seed_scores:
                rows[signal_date] = pd.concat(seed_scores, axis=1).mean(axis=1)
    score = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    score.index.name = "date"
    out = CFG.score_path(infer_year, round_name)
    out.parent.mkdir(parents=True, exist_ok=True)
    score.to_parquet(out)
    _json_write(
        out.with_suffix(".meta.json"),
        {
            "factor_code": CFG.FACTOR_CODE,
            "infer_year": int(infer_year),
            "checkpoint_asof_year": int(task.checkpoint_asof_year),
            "seeds": list(seeds),
            "score_path": str(out),
            "rows": int(score.shape[0]),
            "cols": int(score.shape[1]),
            "serving_start": task.infer_start,
            "serving_end": task.infer_end,
            "note": "推理年加载上一年 asof checkpoint；2025 只推理，最后训练 checkpoint 为 asof_year=2024。",
        },
    )
    return out


def cmd_plan(args: argparse.Namespace) -> int:
    schedule = CFG.schedule(args.years)
    print(
        json.dumps(
            {
                **schedule,
                "train_asof_years": [row["asof_year"] for row in schedule["train_tasks"]],
                "infer_years": [row["infer_year"] for row in schedule["infer_tasks"]],
                "no_2025_asof_training": True,
                "no_2026_training": True,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_build_pack(args: argparse.Namespace) -> int:
    underlyings = [x.strip() for x in args.underlyings.split(",") if x.strip()] if args.underlyings else None
    pack = DP.build_pack_from_raw(
        raw_root=Path(args.raw_root),
        start=args.start,
        end=args.end,
        underlyings=underlyings,
        limit_underlyings=args.limit_underlyings,
    )
    DP.save_pack(pack, CFG.pack_path(args.round), CFG.pack_meta_path(args.round))
    _log(args.round, f"pack saved: {CFG.pack_path(args.round)} shape={pack.values.shape}")
    return 0


def cmd_smoke(args: argparse.Namespace) -> int:
    device = torch.device("cpu")
    pack = DP.synthetic_pack(n_dates=args.n_dates, n_assets=args.n_assets, max_bars=args.max_bars)
    train_idx = DP.sample_end_indices(pack, start="2019-01-01", end="2019-12-31", require_label=True)
    if len(train_idx) < 20:
        raise RuntimeError(f"synthetic train samples too small: {len(train_idx)}")
    train_idx, val_idx = _split_train_val(train_idx)
    scaler = DP.fit_scaler(pack, train_idx, sample_every=2)
    model = CommodityIntradayGRU().to(device)
    opt = torch.optim.Adam(model.parameters(), lr=CFG.LEARNING_RATE)
    rng = np.random.default_rng(123)
    for epoch in range(1, args.max_epochs + 1):
        tr = _train_epoch(model, pack, train_idx, scaler, device, opt, rng, max_dates=args.max_dates)
        va = _evaluate(model, pack, val_idx, scaler, device)
        print(f"SMOKE ep={epoch} train_loss={tr['loss']:.5f} val_r2={va['r2']:.5f} val_rankic={va['rankic']:.5f}", flush=True)
    x, mask, y, _asset_idx, ymask = DP.window_sample(pack, train_idx[0], scaler=scaler, require_label=True)
    with torch.no_grad():
        pred = model(torch.from_numpy(x), torch.from_numpy(mask))
    print(json.dumps({"pred_shape": list(pred.shape), "n_targets": int(np.asarray(ymask).sum()), "feature_dim": CFG.D_IN}, ensure_ascii=False))
    return 0


def _train_seed_worker(job: dict) -> dict:
    round_name = str(job["round_name"])
    asof_year = int(job["asof_year"])
    seed = int(job["seed"])
    device_spec = str(job["device"])
    device = torch.device(device_spec if device_spec != "auto" else ("cuda" if torch.cuda.is_available() else "cpu"))
    pack = DP.load_pack(CFG.pack_path(round_name), CFG.pack_meta_path(round_name))
    ckpt = CFG.checkpoint_path(asof_year, seed, round_name)
    with _checkpoint_lock(ckpt, round_name=round_name, asof_year=asof_year, seed=seed) as acquired:
        if not acquired:
            return {
                "asof_year": asof_year,
                "seed": seed,
                "status": "skipped_existing",
                "checkpoint": str(ckpt),
            }
        res = train_one_year(
            pack,
            asof_year=asof_year,
            seed=seed,
            round_name=round_name,
            max_epochs=int(job["max_epochs"]),
            patience=int(job["patience"]),
            max_dates_per_epoch=int(job["max_dates_per_epoch"]),
            device=device,
        )
        _log(round_name, f"train done {res}")
        return {"status": "trained", **res}


def cmd_train(args: argparse.Namespace) -> int:
    if not args.allow_local_train and not os.environ.get("AQH_COMMODITY_GRU_ALLOW_TRAINING"):
        raise SystemExit("正式训练需显式 --allow-local-train 或设置 AQH_COMMODITY_GRU_ALLOW_TRAINING=1")
    asof_years_arg = args.asof_years or args.years or "2019-2024"
    asof_years = CFG.parse_asof_years(asof_years_arg)
    seeds = [int(x) for x in str(args.seeds).split(",") if str(x).strip()]
    if not seeds:
        raise ValueError("--seeds 不能为空")
    device_spec = args.device if args.device != "auto" else ("cuda" if torch.cuda.is_available() else "cpu")

    if int(args.parallel_seeds) > 1:
        workers = max(1, min(int(args.parallel_seeds), len(seeds)))
        for year in asof_years:
            pending: list[dict] = []
            for seed in seeds:
                ckpt = CFG.checkpoint_path(year, seed, args.round)
                if ckpt.exists() and ckpt.stat().st_size > 0:
                    if _checkpoint_is_compatible(ckpt):
                        _log(args.round, f"skip existing checkpoint asof_year={year} seed={seed} path={ckpt}")
                        continue
                    raise RuntimeError(
                        f"incompatible checkpoint exists for alpha/risk v2: {ckpt}. "
                        "Archive old scalar-head checkpoints before retraining."
                    )
                pending.append(
                    {
                        "round_name": args.round,
                        "asof_year": int(year),
                        "seed": int(seed),
                        "max_epochs": int(args.max_epochs),
                        "patience": int(args.patience),
                        "max_dates_per_epoch": int(args.max_dates_per_epoch),
                        "device": device_spec,
                    }
                )
            if not pending:
                continue
            _log(args.round, f"parallel train start asof_year={year} seeds={[x['seed'] for x in pending]} workers={workers}")
            errors: list[str] = []
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_train_seed_worker, job) for job in pending]
                for fut in as_completed(futures):
                    try:
                        res = fut.result()
                        _log(args.round, f"parallel train result {res}")
                    except Exception as exc:
                        errors.append(repr(exc))
                        _log(args.round, f"parallel train error asof_year={year}: {exc!r}")
            if errors:
                raise RuntimeError(f"parallel train failed asof_year={year}: {errors}")
        return 0

    pack = DP.load_pack(CFG.pack_path(args.round), CFG.pack_meta_path(args.round))
    device = torch.device(device_spec)
    for year in asof_years:
        for seed in seeds:
            ckpt = CFG.checkpoint_path(year, seed, args.round)
            with _checkpoint_lock(ckpt, round_name=args.round, asof_year=year, seed=seed) as acquired:
                if not acquired:
                    continue
                res = train_one_year(
                    pack,
                    asof_year=year,
                    seed=seed,
                    round_name=args.round,
                    max_epochs=args.max_epochs,
                    patience=args.patience,
                    max_dates_per_epoch=args.max_dates_per_epoch,
                    device=device,
                )
                _log(args.round, f"train done {res}")
    return 0


def cmd_infer(args: argparse.Namespace) -> int:
    pack = DP.load_pack(CFG.pack_path(args.round), CFG.pack_meta_path(args.round))
    device = torch.device(args.device if args.device != "auto" else ("cuda" if torch.cuda.is_available() else "cpu"))
    seeds = [int(x) for x in str(args.seeds).split(",") if str(x).strip()]
    for year in CFG.parse_years(args.years):
        out = infer_year(pack, infer_year=year, seeds=seeds, round_name=args.round, device=device)
        _log(args.round, f"infer done infer_year={year} score={out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Commodity 15m dynamic-bar GRU training pipeline.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan")
    p.add_argument("--years", default="2020-2025")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("build-pack")
    p.add_argument("--round", default="r1")
    p.add_argument("--raw-root", default=".data/raw/ricequant/cn_fut_contract_quote_1m")
    p.add_argument("--start", default="2010-01-01")
    p.add_argument("--end", default="2025-12-31")
    p.add_argument("--underlyings", default="")
    p.add_argument("--limit-underlyings", type=int, default=0)
    p.set_defaults(func=cmd_build_pack)

    p = sub.add_parser("smoke")
    p.add_argument("--round", default="r1")
    p.add_argument("--n-dates", type=int, default=360)
    p.add_argument("--n-assets", type=int, default=8)
    p.add_argument("--max-bars", type=int, default=18)
    p.add_argument("--max-epochs", type=int, default=1)
    p.add_argument("--max-dates", type=int, default=8)
    p.set_defaults(func=cmd_smoke)

    p = sub.add_parser("train")
    p.add_argument("--round", default="r1")
    p.add_argument("--asof-years", default="")
    p.add_argument("--years", default="", help="兼容旧参数；在 train 子命令中等同 --asof-years")
    p.add_argument("--seeds", default="0,1,2,3,4")
    p.add_argument("--parallel-seeds", type=int, default=1)
    p.add_argument("--max-epochs", type=int, default=CFG.DEFAULT_MAX_EPOCHS)
    p.add_argument("--patience", type=int, default=CFG.DEFAULT_PATIENCE)
    p.add_argument("--max-dates-per-epoch", type=int, default=0)
    p.add_argument("--device", default="auto")
    p.add_argument("--allow-local-train", action="store_true")
    p.set_defaults(func=cmd_train)

    p = sub.add_parser("infer")
    p.add_argument("--round", default="r1")
    p.add_argument("--years", default="2020-2025")
    p.add_argument("--seeds", default="0,1,2,3,4")
    p.add_argument("--device", default="auto")
    p.set_defaults(func=cmd_infer)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
