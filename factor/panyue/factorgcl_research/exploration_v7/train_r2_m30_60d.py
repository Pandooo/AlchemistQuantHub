#!/usr/bin/env python3
"""FactorGCL 60 日 30 分钟线 (480 根 -> 日内卷积汇聚 60 步进 GRU) 训练/推理/集成/自测脚本 (P14 完备)。

单一变量消融对照:
  - 严格复用原版 r2_m30 零缺口 30 分钟底包 (33512 x 5505 x 6, 4.2 GiB GPU 常驻) 与 r1 标签/掩码/SW2 行业;
  - 历史窗口从原版 60 根 (7.5 交易日) 扩展为 480 根 (60 交易日, 严格 <= 82 日预热头, 起点不变 2010-01-04);
  - 训练期未来对比窗口扩展为 160 根 (20 交易日, 精准对齐原版日线 T'=20 与周线 4 根=20 日, 严守 22 日隔离带);
  - 其余超参 (lr=1e-3, wd=0.0, 4 周期 MSE + gamma=0.1 InfoNCE, 早停耐心 20, 0-4 五种子, 每年冷启动) 与原版 r2 逐项一致。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_r1 as FM1  # noqa: E402
import factor_r2_m30_60d as FM60  # noqa: E402
import train_r2_mf as TMF  # noqa: E402
from factor_r2_m30_60d import (  # noqa: E402
    FactorGCLM30L60,
    FactorGCLM30L60Config,
    compute_factorgcl_loss,
    masked_mse_loss,
)

HP: dict[str, Any] = {
    "in_dim": 6,
    "bars_per_day": 8,
    "seq_days": 60,              # 60 交易日 = 480 根 30 分钟 K 线
    "fut_days": 20,              # 20 交易日 = 160 根 30 分钟 K 线 (对齐日线/周线 T'=20)
    "conv_channels": 16,
    "hidden_dim": 32,
    "rnn_layers": 2,
    "num_hidden_factors": 32,
    "horizons": (1, 5, 10, 20),
    "leaky_relu_slope": 0.01,
    "rnn_dropout": 0.0,
    "contrastive_tau": 0.1,
    "contrastive_gamma": 0.1,
    "lr": 1e-3,
    "weight_decay": 0.0,
    "adam_betas": (0.9, 0.999),
    "max_epochs": 100,
    "early_stop_patience": 20,
    "min_delta": 0.0,
    "grad_clip_norm": 1.0,
    "price_clip_hi": 10.0,
    "volume_clip_hi": 20.0,
    "purge_gap_idx": 22,
}


def log(msg: str) -> None:
    print(f"[factorgcl-m30-60d {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def seed_all(seed: int) -> None:
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    if torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_torch_save(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def atomic_json(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def _rng_state_snapshot() -> dict[str, Any]:
    snap: dict[str, Any] = {
        "python": random.getstate(),
        "numpy": np.random.get_state(),
        "torch_cpu": torch.get_rng_state().cpu(),
    }
    if torch.cuda.is_available():
        snap["torch_cuda"] = [s.cpu() for s in torch.cuda.get_rng_state_all()]
    return snap


def _restore_rng_state(snap: dict[str, Any]) -> None:
    random.setstate(snap["python"])
    np.random.set_state(snap["numpy"])
    torch.set_rng_state(snap["torch_cpu"].cpu().to(torch.uint8))
    if torch.cuda.is_available() and "torch_cuda" in snap:
        torch.cuda.set_rng_state_all([s.cpu().to(torch.uint8) for s in snap["torch_cuda"]])


class _GpuPackM30L60:
    """将 30 分钟底包 (4.2 GiB) 与日线标签/成员/行业常驻 GPU。"""

    def __init__(self, base_pack: Path, mf_pack: Path, device: torch.device) -> None:
        self.device = device
        self.base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
        self.mf_meta = json.loads((mf_pack / "meta.json").read_text(encoding="utf-8"))
        self.dates: list[str] = self.base_meta["dates"]
        self.symbols: list[str] = self.base_meta["symbols"]
        assert self.mf_meta["dates"] == self.dates and self.mf_meta["symbols"] == self.symbols
        self.n_days = len(self.dates)
        self.n_symbols = len(self.symbols)

        feat_np = np.ascontiguousarray(np.load(mf_pack / "feat_m30_raw.npy"), dtype=np.float32)
        lab_np = np.ascontiguousarray(np.load(base_pack / "labels_std.npy"), dtype=np.float32)
        member_np = np.ascontiguousarray(np.load(base_pack / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(base_pack / "sw2_code.npy"), dtype=np.int64)

        self.feat_raw = torch.from_numpy(feat_np).to(device)
        self.labels_std = torch.from_numpy(lab_np).to(device)
        self.labels_mask = torch.isfinite(self.labels_std)
        self.labels_std_safe = torch.where(self.labels_mask, self.labels_std, torch.zeros_like(self.labels_std))
        self.sw2_code = torch.from_numpy(sw2_np).to(device)
        self.day_nodes: list[torch.Tensor] = [
            torch.from_numpy(np.flatnonzero(member_np[d]).astype(np.int64)).to(device)
            for d in range(self.n_days)
        ]

        seq_bars = HP["seq_days"] * HP["bars_per_day"]  # 480
        fut_bars = HP["fut_days"] * HP["bars_per_day"]  # 160
        self.hist_offsets = torch.arange(-(seq_bars - 1), 1, device=device, dtype=torch.long)
        self.fut_offsets = torch.arange(1, fut_bars + 1, device=device, dtype=torch.long)
        self.pack_sha256 = _sha256_file(mf_pack / "meta.json")
        self.base_pack_sha256 = _sha256_file(base_pack / "meta.json")


def _batch_gpu(
    gp: _GpuPackM30L60,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    nodes = gp.day_nodes[day_idx]
    n_nodes = nodes.shape[0]
    anchor_bar = day_idx * 8 + 7
    h_idx = anchor_bar + gp.hist_offsets
    win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]
    x_hist, _ = TMF._normalize_window_gpu(win_h, HP["price_clip_hi"], HP["volume_clip_hi"])

    codes = gp.sw2_code[day_idx, nodes]
    valid_c = codes >= 0
    if valid_c.any():
        uniq_c, inv = torch.unique(codes[valid_c], sorted=True, return_inverse=True)
        beta_prior = torch.zeros((n_nodes, uniq_c.shape[0]), device=gp.device, dtype=x_hist.dtype)
        row_ids = torch.nonzero(valid_c, as_tuple=False).squeeze(-1)
        beta_prior[row_ids, inv] = 1.0
    else:
        beta_prior = torch.zeros((n_nodes, 0), device=gp.device, dtype=x_hist.dtype)

    y_true = gp.labels_std_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]
    if not need_fut:
        return x_hist, beta_prior, None, None, y_true, y_mask

    f_idx = anchor_bar + gp.fut_offsets
    win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]
    x_fut, fut_valid = TMF._normalize_window_gpu(win_f, HP["price_clip_hi"], HP["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_true, y_mask


def _evaluate_val(model: FactorGCLM30L60, gp: _GpuPackM30L60, val_days: list[int]) -> float:
    model.eval()
    tot = 0.0
    n_ok = 0
    with torch.no_grad():
        for d in val_days:
            if gp.day_nodes[d].shape[0] < 10:
                continue
            x_h, bp, _, _, y_t, y_m = _batch_gpu(gp, d, need_fut=False)
            y_hat = model.forward_infer(x_h, bp)
            l_mse = masked_mse_loss(y_hat, y_t, y_m)
            if torch.isfinite(l_mse):
                tot += float(l_mse.item())
                n_ok += 1
    return tot / max(n_ok, 1)


def train_one(gp: _GpuPackM30L60, split: dict[str, Any], seed: int, ckpt_path: Path) -> Path:
    seed_all(seed)
    cfg = FactorGCLM30L60Config(
        in_dim=HP["in_dim"],
        bars_per_day=HP["bars_per_day"],
        conv_channels=HP["conv_channels"],
        hidden_dim=HP["hidden_dim"],
        rnn_layers=HP["rnn_layers"],
        num_hidden_factors=HP["num_hidden_factors"],
        num_horizons=len(HP["horizons"]),
        leaky_relu_slope=HP["leaky_relu_slope"],
        rnn_dropout=HP["rnn_dropout"],
        contrastive_tau=HP["contrastive_tau"],
        contrastive_gamma=HP["contrastive_gamma"],
    )
    model = FactorGCLM30L60(cfg).to(gp.device)
    optimizer = torch.optim.Adam(
        model.parameters(), lr=HP["lr"], betas=HP["adam_betas"], weight_decay=HP["weight_decay"]
    )

    min_day = HP["seq_days"] - 1  # 59 (2010-01-04 下标 82 >= 59, 零截断!)
    train_days = [d for d in range(max(split["train_start_idx"], min_day), split["train_end_idx"] + 1) if gp.day_nodes[d].shape[0] >= 10]
    val_days = [d for d in range(max(split["val_start_idx"], min_day), split["val_end_idx"] + 1) if gp.day_nodes[d].shape[0] >= 10]
    assert max(train_days) + 21 < min(val_days), "训-验 20d 隔离带断言失败!"

    resume = ckpt_path.with_suffix(".resume.pt")
    start_epoch, best_val, best_epoch, bad_epochs = 0, float("inf"), -1, 0
    best_state: dict[str, torch.Tensor] | None = None
    history: list[dict[str, Any]] = []

    if resume.exists():
        st = torch.load(resume, map_location=gp.device, weights_only=False)
        model.load_state_dict(st["model"])
        optimizer.load_state_dict(st["optimizer"])
        start_epoch = int(st["epoch"]) + 1
        best_val = float(st["best_val"])
        best_epoch = int(st["best_epoch"])
        bad_epochs = int(st["bad_epochs"])
        best_state = st["best_state"]
        history = list(st["history"])
        _restore_rng_state(st["rng"])
        log(f"[m30_60d {split['name']} s{seed}] 从断点恢复 ep={start_epoch} best={best_val:.6f}@{best_epoch}")

    max_ep, patience = int(HP["max_epochs"]), int(HP["early_stop_patience"])
    for epoch in range(start_epoch, max_ep):
        t_ep = time.time()
        model.train()
        order = list(train_days)
        random.shuffle(order)

        s_tot = torch.zeros((), device=gp.device)
        s_mse = torch.zeros((), device=gp.device)
        s_cl = torch.zeros((), device=gp.device)
        n_steps = 0
        for d in order:
            x_h, bp, x_f, f_ok, y_t, y_m = _batch_gpu(gp, d, need_fut=True)
            if not y_m.any():
                continue
            optimizer.zero_grad(set_to_none=True)
            y_hat, z_h, z_f = model.forward_train(x_h, bp, x_f)
            loss, l_mse, l_cl = compute_factorgcl_loss(
                y_hat, y_t, y_m, z_h, z_f, f_ok,
                tau=cfg.contrastive_tau, gamma=cfg.contrastive_gamma,
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP["grad_clip_norm"])
            optimizer.step()
            s_tot = s_tot + loss.detach()
            s_mse = s_mse + l_mse.detach()
            s_cl = s_cl + l_cl.detach()
            n_steps += 1

        v_tot, v_mse, v_cl = torch.stack([s_tot, s_mse, s_cl]).div(float(max(n_steps, 1))).cpu().tolist()
        if not math.isfinite(v_tot):
            raise RuntimeError(f"[m30_60d {split['name']} s{seed}] ep={epoch} loss 非有限!")

        ep_val = _evaluate_val(model, gp, val_days)
        improved = ep_val < (best_val - HP["min_delta"])
        if improved:
            best_val, best_epoch, bad_epochs = ep_val, epoch, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad_epochs += 1

        history.append({
            "epoch": epoch, "train_loss": round(v_tot, 6), "train_mse": round(v_mse, 6),
            "train_cl": round(v_cl, 6), "val_mse_4h": round(ep_val, 6), "sec": round(time.time() - t_ep, 2),
        })
        if epoch == 0 or (epoch + 1) % 5 == 0 or improved or bad_epochs >= patience:
            log(f"[m30_60d {split['name']} s{seed}] ep={epoch:03d} tr={v_tot:.5f}(mse={v_mse:.5f} cl={v_cl:.4f}) val={ep_val:.5f} best={best_val:.5f}@{best_epoch} bad={bad_epochs}/{patience}")

        _atomic_torch_save({
            "epoch": epoch, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
            "best_val": best_val, "best_epoch": best_epoch, "bad_epochs": bad_epochs,
            "best_state": best_state, "history": history, "rng": _rng_state_snapshot(),
        }, resume)
        if bad_epochs >= patience:
            log(f"[m30_60d {split['name']} s{seed}] 早停 ep={epoch} (best={best_val:.6f}@{best_epoch})")
            break

    if best_state is None:
        best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
    _atomic_torch_save({
        "model": {k: v.cpu() for k, v in best_state.items()},
        "cfg": cfg.__dict__, "hp": HP, "split": split, "seed": seed,
        "best_epoch": best_epoch, "best_val_mse_4h": best_val, "history": history,
        "norm": {
            "type": "m30_60d_window_relative_close_and_mean_vol",
            "price_clip_hi": HP["price_clip_hi"], "volume_clip_hi": HP["volume_clip_hi"],
            "bn_hist_running_mean": best_state["feat_hist.bn.running_mean"].cpu().tolist(),
            "bn_hist_running_var": best_state["feat_hist.bn.running_var"].cpu().tolist(),
        },
        "purge_gap_verified": True, "pack_sha256": gp.pack_sha256, "base_pack_sha256": gp.base_pack_sha256,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ckpt_path)
    resume.unlink(missing_ok=True)
    return ckpt_path


def predict_one(gp: _GpuPackM30L60, split: dict[str, Any], seed: int, ckpt_path: Path, pred_path: Path) -> Path:
    assert split["val_end_idx"] + 21 < split["test_start_idx"]
    ckpt = torch.load(ckpt_path, map_location=gp.device, weights_only=False)
    model = FactorGCLM30L60(FactorGCLM30L60Config(**ckpt["cfg"])).to(gp.device)
    model.load_state_dict(ckpt["model"])
    model.eval()

    rows: list[pd.DataFrame] = []
    with torch.no_grad():
        for d in range(split["test_start_idx"], split["test_end_idx"] + 1):
            nodes_t = gp.day_nodes[d]
            if nodes_t.shape[0] == 0:
                continue
            x_h, bp, _, _, _, _ = _batch_gpu(gp, d, need_fut=False)
            yh = model.forward_infer(x_h, bp).cpu().numpy()
            node_ids = nodes_t.cpu().numpy()
            rows.append(pd.DataFrame({
                "date": gp.dates[d],
                "symbol": [gp.symbols[i] for i in node_ids],
                "pred_1d": yh[:, 0].astype(np.float32),
                "pred_5d": yh[:, 1].astype(np.float32),
                "pred_10d": yh[:, 2].astype(np.float32),
                "pred_20d": yh[:, 3].astype(np.float32),
            }))
    df = pd.concat(rows, ignore_index=True)
    assert np.isfinite(df["pred_20d"].to_numpy()).all()
    _atomic_parquet(df, pred_path)
    atomic_json({
        "freq": "m30_60d", "split": split["name"], "seed": seed, "n_rows": int(len(df)),
        "pred_sha256": _sha256_file(pred_path), "ckpt_sha256": _sha256_file(ckpt_path),
    }, pred_path.with_suffix(".done.json"))
    log(f"[m30_60d {split['name']} s{seed}] 推理完成 ({len(df)} 行)")
    return pred_path


def ensemble_m30_60d(round_dir: Path, seeds: list[int], base_pack: Path) -> None:
    """5 种子截面百分位等权集成并输出 1/5/10/20 日未年化日频皮尔逊 IC / ICIR。"""
    meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = list(TMF._compute_r2_splits(meta["dates"]).keys())
    per_seed: dict[int, pd.DataFrame] = {}
    for s in seeds:
        parts = []
        for sp in splits:
            pp = round_dir / "preds" / f"oos_{sp}_s{s}.parquet"
            if not pp.exists() or not pp.with_suffix(".done.json").exists():
                raise FileNotFoundError(f"缺少已完成预测: {pp}")
            parts.append(pd.read_parquet(pp))
        df_s = pd.concat(parts, ignore_index=True).sort_values(["date", "symbol"]).reset_index(drop=True)
        assert not df_s.duplicated(["date", "symbol"]).any()
        per_seed[s] = df_s

    base = per_seed[seeds[0]][["date", "symbol"]].copy()
    for s in seeds[1:]:
        assert base.equals(per_seed[s][["date", "symbol"]])

    pred_cols = ("pred_1d", "pred_5d", "pred_10d", "pred_20d")
    raw_df = base.copy()
    ens_df = base.copy()
    for c in pred_cols:
        raw_df[c] = np.stack([per_seed[s][c].to_numpy(dtype=np.float64) for s in seeds], axis=0).mean(axis=0).astype(np.float32)
        rk = [per_seed[s].groupby("date", sort=False)[c].rank(pct=True).to_numpy(dtype=np.float64) for s in seeds]
        ens_df[c] = np.stack(rk, axis=0).mean(axis=0).astype(np.float32)

    out_raw = round_dir / "preds" / "oos_raw_mean_m30_60d.parquet"
    out_ens = round_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(raw_df, out_raw)
    _atomic_parquet(ens_df, out_ens)

    lab = np.load(base_pack / "labels_std.npy")
    d2i = {d: i for i, d in enumerate(meta["dates"])}
    s2i = {s: i for i, s in enumerate(meta["symbols"])}
    di = raw_df["date"].map(d2i).to_numpy(dtype=np.int64)
    si = raw_df["symbol"].map(s2i).to_numpy(dtype=np.int64)

    metrics: dict[str, Any] = {}
    for hi, h in enumerate(HP["horizons"]):
        pcol = f"pred_{h}d"
        tmp = pd.DataFrame({"date": raw_df["date"].values, "p": raw_df[pcol].to_numpy(), "y": lab[di, si, hi]}).dropna()
        ics = []
        for _, g in tmp.groupby("date", sort=False):
            if len(g) >= 20 and g["p"].std() > 1e-12 and g["y"].std() > 1e-12:
                ics.append(float(g["p"].corr(g["y"])))
        arr = np.asarray(ics, dtype=np.float64)
        metrics[f"ic_{h}d"] = round(float(arr.mean()), 6)
        metrics[f"icir_{h}d"] = round(float(arr.mean() / max(arr.std(ddof=1), 1e-12)), 6)
        metrics[f"n_days_{h}d"] = int(len(arr))

    summary = {
        "freq": "m30_60d",
        "seeds": seeds,
        "n_rows": int(len(ens_df)),
        "date_range": [str(ens_df["date"].min()), str(ens_df["date"].max())],
        "metrics": metrics,
        "out_ensemble_sha256": _sha256_file(out_ens),
        "out_raw_mean_sha256": _sha256_file(out_raw),
    }
    atomic_json(summary, round_dir / "metrics" / "ic_summary.json")
    log(
        f"[m30_60d] 5 种子集成完成 ({len(ens_df)} 行) | "
        f"ic1d={metrics['ic_1d']:.4f} ic5d={metrics['ic_5d']:.4f} "
        f"ic10d={metrics['ic_10d']:.4f} ic20d={metrics['ic_20d']:.4f} (icir20={metrics['icir_20d']:.4f})"
    )


def run_selftest(device_str: str = "auto") -> None:
    device = torch.device("cuda:0" if (device_str == "auto" and torch.cuda.is_available()) else ("cpu" if device_str == "auto" else device_str))
    seed_all(42)
    n, k = 64, 8
    xh = torch.randn(n, 480, 6, device=device)
    xf = torch.randn(n, 160, 6, device=device)
    bp = torch.zeros((n, k), device=device)
    bp[torch.arange(n, device=device), torch.randint(0, k, (n,), device=device)] = 1.0
    bp[0, :] = 0.0
    yt = torch.randn(n, 4, device=device)
    ym = torch.ones((n, 4), dtype=torch.bool, device=device)
    fo = torch.ones((n,), dtype=torch.bool, device=device)

    with tempfile.TemporaryDirectory() as td:
        seed_all(7)
        cfg = FactorGCLM30L60Config()
        m1 = FactorGCLM30L60(cfg).to(device)
        opt1 = torch.optim.Adam(m1.parameters(), lr=1e-3)
        for st_i in range(2):
            opt1.zero_grad(set_to_none=True)
            yh, zh, zf = m1.forward_train(xh, bp, xf)
            l, *_ = compute_factorgcl_loss(yh, yt, ym, zh, zf, fo)
            assert torch.isfinite(l)
            l.backward()
            opt1.step()
            if st_i == 0:
                _atomic_torch_save({"m": m1.state_dict(), "o": opt1.state_dict(), "rng": _rng_state_snapshot()}, Path(td) / "r.pt")
        m2 = FactorGCLM30L60(cfg).to(device)
        opt2 = torch.optim.Adam(m2.parameters(), lr=1e-3)
        sv = torch.load(Path(td) / "r.pt", map_location=device, weights_only=False)
        m2.load_state_dict(sv["m"]); opt2.load_state_dict(sv["o"]); _restore_rng_state(sv["rng"])
        opt2.zero_grad(set_to_none=True)
        yh, zh, zf = m2.forward_train(xh, bp, xf)
        l, *_ = compute_factorgcl_loss(yh, yt, ym, zh, zf, fo)
        l.backward()
        opt2.step()
        diff = max(float((p1 - p2).abs().max().item()) for p1, p2 in zip(m1.parameters(), m2.parameters()))
        assert diff < 1e-6, f"resume_diff={diff}"
    log(f"selftest PASS (device={device}, 480->60 patch conv + 160->20 fut finite, resume_diff={diff:.2e})")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL 60 日 30 分钟卷积压缩消融训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-pred")
    p_tr.add_argument("--split", required=True)
    p_tr.add_argument("--seed", type=int, required=True)
    p_tr.add_argument("--base-pack", type=Path, required=True)
    p_tr.add_argument("--mf-pack", type=Path, required=True)
    p_tr.add_argument("--round-dir", type=Path, required=True)
    p_tr.add_argument("--device", default="cuda:0")

    p_ens = sub.add_parser("ensemble")
    p_ens.add_argument("--seeds", default="0,1,2,3,4")
    p_ens.add_argument("--base-pack", type=Path, required=True)
    p_ens.add_argument("--round-dir", type=Path, required=True)

    p_st = sub.add_parser("selftest")
    p_st.add_argument("--device", default="auto")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest(args.device)
        return
    if args.cmd == "ensemble":
        seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
        ensemble_m30_60d(args.round_dir, seeds, args.base_pack)
        return

    base_meta = json.loads((args.base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = TMF._compute_r2_splits(base_meta["dates"])
    sp = splits[args.split]
    ckpt_path = args.round_dir / "checkpoints" / f"{sp['name']}_s{args.seed}.pt"
    pred_path = args.round_dir / "preds" / f"oos_{sp['name']}_s{args.seed}.parquet"
    done_path = pred_path.with_suffix(".done.json")
    if done_path.exists() and pred_path.exists() and ckpt_path.exists():
        log(f"[m30_60d {sp['name']} s{args.seed}] 已完成, 跳过")
        return

    gp = _GpuPackM30L60(args.base_pack, args.mf_pack, torch.device(args.device))
    if not ckpt_path.exists():
        train_one(gp, sp, args.seed, ckpt_path)
    predict_one(gp, sp, args.seed, ckpt_path, pred_path)


if __name__ == "__main__":
    main()
