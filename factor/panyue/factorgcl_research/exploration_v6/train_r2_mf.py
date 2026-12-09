#!/usr/bin/env python3
"""FactorGCL r2 多频率 (滑动周线 w5 / 30 分钟线 m30) 6 维原始量价 GPU 训练/推理/集成/自测 (SPEC v0.3.0 + P14)。

职责边界 (construct/SKILL.md §4.8):
- 复用 factor_r1.py 的 FactorGCL 完整级联残差超图 + 原文式 (10) 对比学习架构 (in_dim=6);
- 只依赖 torch / numpy / pandas / pyarrow (适配 GPU Pod Python 3.10 环境, 不 import quant_core);
- 支持两种多频模式:
  * w5  (滑动 5 日周线): 历史同相位 20 根 (100 交易日), 训练期未来同相位 4 根 (20 交易日), 常驻 ~0.95 GiB;
  * m30 (30 分钟固定时钟): 历史连续 60 根 (7.5 交易日), 训练期未来 40 根 (5 交易日), 常驻 ~4.5 GiB;
- 完整满足 P14 与 dl-train 全部 12 项静态门禁 (GPU 全常驻、全显存实时切片、逐轮原子断点含 RNG、完成标志最后写、关闭 TF32 严守 FP32)。

子命令:
  train    --freq w5|m30 --split y2016 --seed 0 --base-pack ... --mf-pack ... --round-dir ... [--device cuda:0]
  predict  --freq w5|m30 --split y2016 --seed 0 --base-pack ... --mf-pack ... --round-dir ... [--device cuda:0]
  ensemble --freq w5|m30 --seeds 0,1,2,3,4 --base-pack ... --round-dir ...
  combine3 --d1-ens ... --w5-ens ... --m30-ens ... --out-dir ...
  selftest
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
import factor_r1 as FM  # noqa: E402
from factor_r1 import (  # noqa: E402
    FactorGCL,
    FactorGCLConfig,
    compute_factorgcl_loss,
    masked_mse_loss,
)

PROJECT = Path(__file__).resolve().parents[1]

FREQ_CFG: dict[str, dict[str, int]] = {
    "w5": {
        "seq_len_bars": 20,     # 20 根同相位 5 日滑动周线 = 100 交易日 (对齐 PRISM_VQ 周线)
        "fut_len_bars": 4,      # 4 根同相位未来周线 = 20 交易日 ([t+1, t+20])
        "step_days": 5,
        "bars_per_day": 1,
    },
    "m30": {
        "seq_len_bars": 60,     # 60 根 30 分钟 K 线 = 7.5 交易日 (对齐原文 T=60)
        "fut_len_bars": 40,     # 40 根 30 分钟 K 线 = 5 交易日 ([t+1, t+5], 严守隔离带)
        "step_days": 1,
        "bars_per_day": 8,
    },
}

HP: dict[str, Any] = {
    "in_dim": 6,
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
    print(f"[factorgcl-mf {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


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


def _code_sha256() -> dict[str, str]:
    p_train = Path(__file__).resolve()
    p_model = Path(FM.__file__).resolve()
    return {
        p_train.name: _sha256_file(p_train),
        p_model.name: _sha256_file(p_model),
    }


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


def _compute_r2_splits(
    dates: list[str], purge_gap_idx: int = HP["purge_gap_idx"]
) -> dict[str, dict[str, Any]]:
    cal = pd.DatetimeIndex(pd.to_datetime(dates))

    def _first_ge(dt: str) -> int:
        idx = int(cal.searchsorted(pd.Timestamp(dt), side="left"))
        if idx >= len(cal):
            raise ValueError(f"日期 {dt} 超出日历末端 {cal[-1].date()}")
        return idx

    def _last_le(dt: str) -> int:
        idx = int(cal.searchsorted(pd.Timestamp(dt), side="right")) - 1
        if idx < 0:
            raise ValueError(f"日期 {dt} 早于日历起点 {cal[0].date()}")
        return idx

    out: dict[str, dict[str, Any]] = {}
    for y in range(2016, 2027):
        name = f"y{y}"
        tr_si = _first_ge("2010-01-04")
        va_si = _first_ge(f"{y - 1}-01-01")
        te_si = _first_ge(f"{y}-01-01")
        te_ei = _last_le(f"{y}-12-31" if y < 2026 else str(cal[-1].date()))
        tr_ei = va_si - purge_gap_idx
        va_ei = te_si - purge_gap_idx

        assert va_si - tr_ei >= purge_gap_idx, f"{name}: 训-验隔离带不足"
        assert te_si - va_ei >= purge_gap_idx, f"{name}: 验-测隔离带不足"
        assert tr_ei + 21 < va_si, f"{name}: 训-验 20d 标签越界"
        assert va_ei + 21 < te_si, f"{name}: 验-测 20d 标签越界"

        out[name] = {
            "name": name,
            "train_start_idx": tr_si,
            "train_end_idx": tr_ei,
            "val_start_idx": va_si,
            "val_end_idx": va_ei,
            "test_start_idx": te_si,
            "test_end_idx": te_ei,
            "train_start": str(cal[tr_si].date()),
            "train_end": str(cal[tr_ei].date()),
            "val_start": str(cal[va_si].date()),
            "val_end": str(cal[va_ei].date()),
            "test_start": str(cal[te_si].date()),
            "test_end": str(cal[te_ei].date()),
        }
    return out


# ---------------------------------------------------------------------------
# GPU 常驻多频训练包 (P14)
# ---------------------------------------------------------------------------
class _GpuPackMF:
    """将多频 6 维基础面板 (w5: 0.56 GiB / m30: 4.12 GiB) + 底包标签/成员/行业常驻 GPU。"""

    def __init__(
        self, base_pack: Path, mf_pack: Path, freq: str, device: torch.device
    ) -> None:
        assert freq in FREQ_CFG, f"未知 freq={freq}"
        self.freq = freq
        self.fcfg = FREQ_CFG[freq]
        self.device = device
        self.base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
        self.mf_meta = json.loads((mf_pack / "meta.json").read_text(encoding="utf-8"))
        self.dates: list[str] = self.base_meta["dates"]
        self.symbols: list[str] = self.base_meta["symbols"]
        assert self.mf_meta["dates"] == self.dates, "多频包与底包日期轴不一致!"
        assert self.mf_meta["symbols"] == self.symbols, "多频包与底包股票轴不一致!"

        self.n_days = len(self.dates)
        self.n_symbols = len(self.symbols)
        self.base_offset = int(self.mf_meta.get("base_offset", 0))

        feat_file = "feat_w5_raw.npy" if freq == "w5" else "feat_m30_raw.npy"
        feat_np = np.ascontiguousarray(np.load(mf_pack / feat_file), dtype=np.float32)
        lab_std_np = np.ascontiguousarray(np.load(base_pack / "labels_std.npy"), dtype=np.float32)
        member_np = np.ascontiguousarray(np.load(base_pack / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(base_pack / "sw2_code.npy"), dtype=np.int64)

        self.feat_np = feat_np
        self.labels_std_np = lab_std_np
        self.member_np = member_np
        self.sw2_np = sw2_np

        self.feat_raw = torch.from_numpy(feat_np).to(device)
        self.labels_std = torch.from_numpy(lab_std_np).to(device)
        self.labels_mask = torch.isfinite(self.labels_std)
        self.labels_std_safe = torch.where(
            self.labels_mask, self.labels_std, torch.zeros_like(self.labels_std)
        )
        self.sw2_code = torch.from_numpy(sw2_np).to(device)
        self.day_nodes: list[torch.Tensor] = [
            torch.from_numpy(np.flatnonzero(member_np[d]).astype(np.int64)).to(device)
            for d in range(self.n_days)
        ]

        if freq == "w5":
            step = self.fcfg["step_days"]
            self.hist_offsets = torch.arange(
                -(self.fcfg["seq_len_bars"] - 1) * step, 1, step, device=device, dtype=torch.long
            )
            self.fut_offsets = torch.arange(
                step, self.fcfg["fut_len_bars"] * step + 1, step, device=device, dtype=torch.long
            )
        else:
            # m30: 交易日 d 末根下标为 d * 8 + 7
            self.hist_offsets = torch.arange(
                -(self.fcfg["seq_len_bars"] - 1), 1, device=device, dtype=torch.long
            )
            self.fut_offsets = torch.arange(
                1, self.fcfg["fut_len_bars"] + 1, device=device, dtype=torch.long
            )

        self.pack_sha256 = _sha256_file(mf_pack / "meta.json")
        self.base_pack_sha256 = _sha256_file(base_pack / "meta.json")


def _normalize_window_gpu(
    win: torch.Tensor,
    price_clip_hi: float,
    volume_clip_hi: float,
) -> tuple[torch.Tensor, torch.Tensor]:
    """全 GPU 窗口无量纲化: 取窗口内最后有效收盘价为锚 (兼容末根 30m 零成交或停牌回退)。"""
    px = win[:, :, :5]                                            # [N, L, 5]
    vol = win[:, :, 5]                                            # [N, L]
    cl = win[:, :, 3]                                             # [N, L]
    cl_ok = torch.isfinite(cl) & (cl > 0)
    win_valid = cl_ok.any(dim=1)                                  # [N]

    step_idx = torch.arange(win.shape[1], device=win.device).unsqueeze(0)
    last_pos = torch.where(cl_ok, step_idx, torch.full_like(step_idx, -1)).max(dim=1).values
    safe_pos = last_pos.clamp_min(0)
    anchor_close = cl.gather(1, safe_pos.unsqueeze(1)).squeeze(1)
    anchor_ok = win_valid & torch.isfinite(anchor_close) & (anchor_close > 0)
    safe_anchor = torch.where(
        anchor_ok, anchor_close.clamp_min(1e-12), torch.ones_like(anchor_close)
    ).view(-1, 1, 1)

    px_valid = torch.isfinite(px)
    px_clean = torch.where(px_valid, px, torch.zeros_like(px))
    px_norm = torch.where(
        px_valid & anchor_ok.view(-1, 1, 1), px_clean / safe_anchor, torch.zeros_like(px)
    ).clamp(0.0, price_clip_hi)

    vol_valid = torch.isfinite(vol) & (vol > 0)
    vol_clean = torch.where(vol_valid, vol, torch.zeros_like(vol))
    vol_cnt = vol_valid.sum(dim=1, keepdim=True).to(win.dtype).clamp_min(1.0)
    vol_mean = vol_clean.sum(dim=1, keepdim=True) / vol_cnt
    vol_norm = torch.where(
        vol_valid, vol_clean / (vol_mean + 1e-12), torch.zeros_like(vol)
    ).clamp(0.0, volume_clip_hi).unsqueeze(-1)

    out = torch.cat([px_norm, vol_norm], dim=-1)
    out = torch.where(win_valid.view(-1, 1, 1), out, torch.zeros_like(out))
    return out, win_valid


def _batch_gpu(
    gp: _GpuPackMF,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    """全 GPU 实时切片多频 batch (函数内零主机/显存往返)。"""
    nodes = gp.day_nodes[day_idx]
    n_nodes = nodes.shape[0]

    anchor_bar = (day_idx + gp.base_offset) if gp.freq == "w5" else (day_idx * 8 + 7)
    h_idx = anchor_bar + gp.hist_offsets                           # [L_hist]
    win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]    # [N_t, L_hist, 6]
    x_hist, _ = _normalize_window_gpu(win_h, HP["price_clip_hi"], HP["volume_clip_hi"])

    codes = gp.sw2_code[day_idx, nodes]
    valid_c = codes >= 0
    if valid_c.any():
        uniq_codes, inv = torch.unique(codes[valid_c], sorted=True, return_inverse=True)
        k_t = uniq_codes.shape[0]
        beta_prior = torch.zeros((n_nodes, k_t), device=gp.device, dtype=x_hist.dtype)
        row_ids = torch.nonzero(valid_c, as_tuple=False).squeeze(-1)
        beta_prior[row_ids, inv] = 1.0
    else:
        beta_prior = torch.zeros((n_nodes, 0), device=gp.device, dtype=x_hist.dtype)

    y_true = gp.labels_std_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]

    if not need_fut:
        return x_hist, beta_prior, None, None, y_true, y_mask

    f_idx = anchor_bar + gp.fut_offsets                            # [L_fut]
    win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]    # [N_t, L_fut, 6]
    x_fut, fut_valid = _normalize_window_gpu(win_f, HP["price_clip_hi"], HP["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_true, y_mask


def _batch_numpy(
    gp: _GpuPackMF,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None, np.ndarray, np.ndarray]:
    """独立 numpy 参考实现 (仅用于 selftest 逐位对拍)。"""
    nodes = np.flatnonzero(gp.member_np[day_idx])
    n_nodes = len(nodes)
    anchor_bar = (day_idx + gp.base_offset) if gp.freq == "w5" else (day_idx * 8 + 7)
    step = gp.fcfg["step_days"]

    def _norm_np(win: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        cl = win[:, :, 3]
        c_ok = np.isfinite(cl) & (cl > 0)
        wv = c_ok.any(axis=1)
        anchor = np.ones(n_nodes, dtype=np.float32)
        for i in range(n_nodes):
            if wv[i]:
                anchor[i] = cl[i, int(np.flatnonzero(c_ok[i])[-1])]
        px = win[:, :, :5]
        px_ok = np.isfinite(px)
        px_clean = np.where(px_ok, px, 0.0)
        px_norm = np.where(px_ok & wv[:, None, None], px_clean / np.maximum(anchor[:, None, None], 1e-12), 0.0)
        px_norm = np.clip(px_norm, 0.0, HP["price_clip_hi"])
        vol = win[:, :, 5]
        v_ok = np.isfinite(vol) & (vol > 0)
        v_clean = np.where(v_ok, vol, 0.0)
        v_mean = v_clean.sum(axis=1, keepdims=True) / np.maximum(v_ok.sum(axis=1, keepdims=True), 1.0)
        v_norm = np.where(v_ok, v_clean / (v_mean + 1e-12), 0.0)
        v_norm = np.clip(v_norm, 0.0, HP["volume_clip_hi"])[:, :, None]
        out = np.concatenate([px_norm, v_norm], axis=-1).astype(np.float32)
        out[~wv] = 0.0
        return out, wv

    h_idx = np.arange(anchor_bar - (gp.fcfg["seq_len_bars"] - 1) * step, anchor_bar + 1, step)
    win_h = gp.feat_np[h_idx][:, nodes, :].transpose(1, 0, 2)
    x_hist, _ = _norm_np(win_h)

    codes = gp.sw2_np[day_idx, nodes]
    valid_c = codes >= 0
    if valid_c.any():
        uniq = np.unique(codes[valid_c])
        beta_prior = np.zeros((n_nodes, len(uniq)), dtype=np.float32)
        c2i = {int(c): j for j, c in enumerate(uniq)}
        for r_i, c in enumerate(codes):
            if c >= 0:
                beta_prior[r_i, c2i[int(c)]] = 1.0
    else:
        beta_prior = np.zeros((n_nodes, 0), dtype=np.float32)

    y_raw = gp.labels_std_np[day_idx, nodes]
    y_mask = np.isfinite(y_raw)
    y_true = np.where(y_mask, y_raw, 0.0).astype(np.float32)
    if not need_fut:
        return x_hist, beta_prior, None, None, y_true, y_mask

    f_idx = np.arange(anchor_bar + step, anchor_bar + gp.fcfg["fut_len_bars"] * step + 1, step)
    win_f = gp.feat_np[f_idx][:, nodes, :].transpose(1, 0, 2)
    x_fut, fv = _norm_np(win_f)
    return x_hist, beta_prior, x_fut, fv, y_true, y_mask


def _ckpt_path(round_dir: Path, freq: str, split_name: str, seed: int) -> Path:
    return round_dir / "checkpoints" / freq / f"{split_name}_seed{seed}.pt"


def _resume_path(ckpt: Path) -> Path:
    return ckpt.with_name(ckpt.name + ".resume.pt")


def _pred_path(round_dir: Path, freq: str, split_name: str, seed: int) -> Path:
    return round_dir / "preds" / freq / f"{split_name}_seed{seed}.parquet"


def _evaluate_val(model: FactorGCL, gp: _GpuPackMF, val_indices: list[int]) -> torch.Tensor:
    model.eval()
    loss_sum = torch.zeros((), device=gp.device, dtype=torch.float32)
    cnt = 0
    with torch.no_grad():
        for d in val_indices:
            if gp.day_nodes[d].shape[0] < 2:
                continue
            x_hist, beta_prior, _, _, y_true, y_mask = _batch_gpu(gp, d, need_fut=False)
            if not y_mask.any():
                continue
            y_hat = model.forward_infer(x_hist, beta_prior)
            loss_sum = loss_sum + masked_mse_loss(y_hat, y_true, y_mask)
            cnt += 1
    return loss_sum / max(cnt, 1)


def train_one(
    gp: _GpuPackMF,
    split: dict[str, Any],
    seed: int,
    ckpt_path: Path,
    max_epochs: int = HP["max_epochs"],
    patience: int = HP["early_stop_patience"],
    min_delta: float = HP["min_delta"],
) -> Path:
    assert split["val_start_idx"] - split["train_end_idx"] >= HP["purge_gap_idx"]
    assert split["test_start_idx"] - split["val_end_idx"] >= HP["purge_gap_idx"]
    assert split["train_end_idx"] + 21 < split["val_start_idx"]
    assert split["val_end_idx"] + 21 < split["test_start_idx"]

    seed_all(seed)
    cfg = FactorGCLConfig(
        in_dim=HP["in_dim"],
        hidden_dim=HP["hidden_dim"],
        rnn_layers=HP["rnn_layers"],
        num_hidden_factors=HP["num_hidden_factors"],
        num_horizons=len(HP["horizons"]),
        leaky_relu_slope=HP["leaky_relu_slope"],
        rnn_dropout=HP["rnn_dropout"],
        contrastive_tau=HP["contrastive_tau"],
        contrastive_gamma=HP["contrastive_gamma"],
    )
    model = FactorGCL(cfg).to(gp.device)
    optimizer = torch.optim.Adam(
        model.parameters(), lr=HP["lr"], betas=HP["adam_betas"], weight_decay=HP["weight_decay"]
    )

    train_days = [
        d for d in range(split["train_start_idx"], split["train_end_idx"] + 1)
        if gp.day_nodes[d].shape[0] >= 2
    ]
    val_days = [
        d for d in range(split["val_start_idx"], split["val_end_idx"] + 1)
        if gp.day_nodes[d].shape[0] >= 2
    ]
    if not train_days or not val_days:
        raise RuntimeError(f"{gp.freq}/{split['name']}: 训/验日为空")

    resume = _resume_path(ckpt_path)
    start_epoch = 0
    best_val = math.inf
    best_epoch = -1
    bad_epochs = 0
    best_state: dict[str, torch.Tensor] | None = None
    history: list[dict[str, float]] = []

    if resume.exists():
        ckpt_r = torch.load(resume, map_location=gp.device, weights_only=False)
        model.load_state_dict(ckpt_r["model"])
        optimizer.load_state_dict(ckpt_r["optimizer"])
        start_epoch = int(ckpt_r["epoch"]) + 1
        best_val = float(ckpt_r["best_val"])
        best_epoch = int(ckpt_r["best_epoch"])
        bad_epochs = int(ckpt_r["bad_epochs"])
        best_state = ckpt_r["best_state"]
        history = list(ckpt_r["history"])
        _restore_rng_state(ckpt_r["rng"])
        log(f"[{gp.freq} {split['name']} s{seed}] 从断点恢复: epoch={start_epoch}, best={best_val:.6f}@{best_epoch}")

    for epoch in range(start_epoch, max_epochs):
        t_ep = time.time()
        model.train()
        order = list(train_days)
        random.shuffle(order)

        tr_tot = torch.zeros((), device=gp.device, dtype=torch.float32)
        tr_mse = torch.zeros((), device=gp.device, dtype=torch.float32)
        tr_cl = torch.zeros((), device=gp.device, dtype=torch.float32)
        n_steps = 0

        for d in order:
            x_hist, beta_prior, x_fut, fut_valid, y_true, y_mask = _batch_gpu(gp, d, need_fut=True)
            optimizer.zero_grad(set_to_none=True)
            y_hat, z_hist, z_fut = model.forward_train(x_hist, beta_prior, x_fut)
            loss, l_mse, l_cl = compute_factorgcl_loss(
                y_hat, y_true, y_mask, z_hist, z_fut, fut_valid,
                tau=HP["contrastive_tau"], gamma=HP["contrastive_gamma"],
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP["grad_clip_norm"])
            optimizer.step()
            tr_tot = tr_tot + loss.detach()
            tr_mse = tr_mse + l_mse.detach()
            tr_cl = tr_cl + l_cl.detach()
            n_steps += 1

        val_mse_t = _evaluate_val(model, gp, val_days)
        stats = torch.stack([
            tr_tot / max(n_steps, 1),
            tr_mse / max(n_steps, 1),
            tr_cl / max(n_steps, 1),
            val_mse_t,
        ]).cpu().tolist()
        ep_tot, ep_mse, ep_cl, ep_val = stats[0], stats[1], stats[2], stats[3]

        improved = ep_val < (best_val - min_delta)
        if improved:
            best_val = ep_val
            best_epoch = epoch
            bad_epochs = 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad_epochs += 1

        history.append({
            "epoch": epoch,
            "train_loss": round(ep_tot, 6),
            "train_mse": round(ep_mse, 6),
            "train_cl": round(ep_cl, 6),
            "val_mse_4h": round(ep_val, 6),
            "sec": round(time.time() - t_ep, 2),
        })
        if epoch == 0 or (epoch + 1) % 5 == 0 or improved or bad_epochs >= patience:
            log(
                f"[{gp.freq} {split['name']} s{seed}] ep={epoch:03d} "
                f"tr={ep_tot:.5f} (mse={ep_mse:.5f} cl={ep_cl:.4f}) "
                f"val={ep_val:.5f} best={best_val:.5f}@{best_epoch} bad={bad_epochs}/{patience}"
            )

        _atomic_torch_save(
            {
                "epoch": epoch,
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "best_val": best_val,
                "best_epoch": best_epoch,
                "bad_epochs": bad_epochs,
                "best_state": best_state,
                "history": history,
                "rng": _rng_state_snapshot(),
            },
            resume,
        )
        if bad_epochs >= patience:
            log(f"[{gp.freq} {split['name']} s{seed}] 早停 ep={epoch} (best={best_val:.6f}@{best_epoch})")
            break

    if best_state is None:
        best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    payload = {
        "model": {k: v.cpu() for k, v in best_state.items()},
        "cfg": cfg.__dict__,
        "freq": gp.freq,
        "freq_cfg": gp.fcfg,
        "hp": HP,
        "split": split,
        "seed": seed,
        "best_epoch": best_epoch,
        "best_val_mse_4h": best_val,
        "history": history,
        "norm": {
            "type": f"{gp.freq}_window_relative_close_and_mean_vol",
            "price_clip_hi": HP["price_clip_hi"],
            "volume_clip_hi": HP["volume_clip_hi"],
            "bn_hist_running_mean": best_state["feat_hist.bn.running_mean"].cpu().tolist(),
            "bn_hist_running_var": best_state["feat_hist.bn.running_var"].cpu().tolist(),
        },
        "symbol_universe_asof": gp.dates[-1],
        "purge_gap_verified": True,
        "pack_sha256": gp.pack_sha256,
        "base_pack_sha256": gp.base_pack_sha256,
        "code_sha256": _code_sha256(),
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _atomic_torch_save(payload, ckpt_path)
    resume.unlink(missing_ok=True)
    log(f"[{gp.freq} {split['name']} s{seed}] 正式检查点已保存 -> {ckpt_path}")
    return ckpt_path


def predict_one(
    gp: _GpuPackMF,
    split: dict[str, Any],
    seed: int,
    ckpt_path: Path,
    pred_path: Path,
) -> Path:
    assert split["val_end_idx"] + 21 < split["test_start_idx"], "推理日触碰验证集隔离带!"
    ckpt = torch.load(ckpt_path, map_location=gp.device, weights_only=False)
    cfg = FactorGCLConfig(**ckpt["cfg"])
    model = FactorGCL(cfg).to(gp.device)
    model.load_state_dict(ckpt["model"])
    model.eval()

    rows: list[pd.DataFrame] = []
    with torch.no_grad():
        for d in range(split["test_start_idx"], split["test_end_idx"] + 1):
            nodes_t = gp.day_nodes[d]
            if nodes_t.shape[0] == 0:
                continue
            x_hist, beta_prior, _, _, _, _ = _batch_gpu(gp, d, need_fut=False)
            y_hat = model.forward_infer(x_hist, beta_prior).cpu().numpy()
            node_ids = nodes_t.cpu().numpy()
            rows.append(
                pd.DataFrame(
                    {
                        "date": gp.dates[d],
                        "symbol": [gp.symbols[i] for i in node_ids],
                        "pred_1d": y_hat[:, 0].astype(np.float32),
                        "pred_5d": y_hat[:, 1].astype(np.float32),
                        "pred_10d": y_hat[:, 2].astype(np.float32),
                        "pred_20d": y_hat[:, 3].astype(np.float32),
                    }
                )
            )

    df = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["date", "symbol", "pred_1d", "pred_5d", "pred_10d", "pred_20d"]
    )
    _atomic_parquet(df, pred_path)
    atomic_json(
        {
            "freq": gp.freq,
            "split": split["name"],
            "seed": seed,
            "test_start": split["test_start"],
            "test_end": split["test_end"],
            "n_rows": int(len(df)),
            "n_dates": int(df["date"].nunique()) if len(df) else 0,
            "ckpt_sha256": _sha256_file(ckpt_path),
            "pack_sha256": gp.pack_sha256,
            "pred_sha256": _sha256_file(pred_path),
            "code_sha256": _code_sha256(),
            "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        pred_path.with_suffix(".json"),
    )
    log(f"[{gp.freq} {split['name']} s{seed}] 推理完成 -> {pred_path} ({len(df)} 行)")
    return pred_path


def _pearson_ic_series(df: pd.DataFrame, pred_col: str, y_col: str) -> pd.Series:
    sub = df[["date", pred_col, y_col]].dropna()
    ics: dict[str, float] = {}
    for dt, grp in sub.groupby("date"):
        if len(grp) < 5:
            continue
        p = grp[pred_col].to_numpy(dtype=np.float64)
        y = grp[y_col].to_numpy(dtype=np.float64)
        if np.std(p) < 1e-12 or np.std(y) < 1e-12:
            continue
        ics[str(dt)] = float(np.corrcoef(p, y)[0, 1])
    return pd.Series(ics).sort_index()


def run_ensemble(round_dir: Path, freq: str, seeds: list[int], base_pack: Path) -> None:
    meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = _compute_r2_splits(meta["dates"])
    split_names = list(splits.keys())

    per_seed_dfs: dict[int, pd.DataFrame] = {}
    for s in seeds:
        parts = []
        for sp_name in split_names:
            pp = _pred_path(round_dir, freq, sp_name, s)
            if not pp.exists() or not pp.with_suffix(".json").exists():
                raise FileNotFoundError(f"缺少已完成预测: {pp}")
            parts.append(pd.read_parquet(pp))
        df_s = pd.concat(parts, ignore_index=True)
        assert not df_s.duplicated(subset=["date", "symbol"]).any()
        per_seed_dfs[s] = df_s.sort_values(["date", "symbol"]).reset_index(drop=True)

    base = per_seed_dfs[seeds[0]][["date", "symbol"]].copy()
    for s in seeds[1:]:
        assert base.equals(per_seed_dfs[s][["date", "symbol"]])

    pred_cols = ["pred_1d", "pred_5d", "pred_10d", "pred_20d"]
    raw_mean_df = base.copy()
    rank_ens_df = base.copy()
    for col in pred_cols:
        raw_mean_df[col] = np.stack(
            [per_seed_dfs[s][col].to_numpy(dtype=np.float64) for s in seeds], axis=0
        ).mean(axis=0).astype(np.float32)
        rank_list = [
            per_seed_dfs[s][["date", col]].groupby("date")[col].rank(pct=True, ascending=True).to_numpy(dtype=np.float64)
            for s in seeds
        ]
        rank_ens_df[col] = np.stack(rank_list, axis=0).mean(axis=0).astype(np.float32)

    out_raw = round_dir / "preds" / f"oos_raw_mean_{freq}.parquet"
    out_ens = round_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(raw_mean_df, out_raw)
    _atomic_parquet(rank_ens_df, out_ens)

    labels_std = np.load(base_pack / "labels_std.npy")
    d2i = {d: i for i, d in enumerate(meta["dates"])}
    s2i = {s: i for i, s in enumerate(meta["symbols"])}
    d_idx = raw_mean_df["date"].map(d2i).to_numpy()
    s_idx = raw_mean_df["symbol"].map(s2i).to_numpy()

    summary: dict[str, Any] = {
        "freq": freq,
        "seeds": seeds,
        "n_rows": int(len(rank_ens_df)),
        "date_range": [str(rank_ens_df["date"].min()), str(rank_ens_df["date"].max())],
        "metrics": {},
    }
    for h_i, dt in enumerate(HP["horizons"]):
        y_col, p_col = f"y_{dt}d", f"pred_{dt}d"
        raw_mean_df[y_col] = labels_std[d_idx, s_idx, h_i]
        ic_s = _pearson_ic_series(raw_mean_df, p_col, y_col)
        ic_m = float(ic_s.mean()) if len(ic_s) else float("nan")
        ic_sd = float(ic_s.std(ddof=1)) if len(ic_s) > 1 else float("nan")
        summary["metrics"][f"ic_{dt}d"] = round(ic_m, 6)
        summary["metrics"][f"icir_{dt}d"] = round(ic_m / ic_sd if ic_sd and ic_sd > 1e-12 else float("nan"), 6)
        summary["metrics"][f"n_days_{dt}d"] = int(len(ic_s))

    summary["out_ensemble_sha256"] = _sha256_file(out_ens)
    summary["out_raw_mean_sha256"] = _sha256_file(out_raw)
    atomic_json(summary, round_dir / "metrics" / "ic_summary.json")
    atomic_json(
        {"freq": freq, "seeds": seeds, "out_ensemble_sha256": summary["out_ensemble_sha256"], "completed_at": time.strftime("%Y-%m-%d %H:%M:%S")},
        out_ens.with_suffix(".json"),
    )
    log(f"[{freq}] 集成完成 -> {out_ens} | 20d Pearson IC={summary['metrics']['ic_20d']:.4f}, ICIR={summary['metrics']['icir_20d']:.4f}")


def combine_three_freqs(d1_path: Path, w5_path: Path, m30_path: Path, out_dir: Path) -> None:
    """日线 + 滑动周线 + 30 分钟线三频截面百分位等权合成 (FACTORGCL_MIX)。"""
    dfs = []
    for tag, p in (("d1", d1_path), ("w5", w5_path), ("m30", m30_path)):
        df = pd.read_parquet(p).sort_values(["date", "symbol"]).reset_index(drop=True)
        dfs.append((tag, df))

    base = dfs[0][1][["date", "symbol"]].copy()
    for tag, df in dfs[1:]:
        assert base.equals(df[["date", "symbol"]]), f"{tag} 键值与 d1 不一致!"

    pred_cols = ["pred_1d", "pred_5d", "pred_10d", "pred_20d"]
    mix = base.copy()
    for col in pred_cols:
        ranks = [
            df[["date", col]].groupby("date")[col].rank(pct=True, ascending=True).to_numpy(dtype=np.float64)
            for _, df in dfs
        ]
        mix[col] = np.stack(ranks, axis=0).mean(axis=0).astype(np.float32)

    out_p = out_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(mix, out_p)
    atomic_json(
        {
            "components": {"d1": str(d1_path), "w5": str(w5_path), "m30": str(m30_path)},
            "n_rows": int(len(mix)),
            "date_range": [str(mix["date"].min()), str(mix["date"].max())],
            "out_ensemble_sha256": _sha256_file(out_p),
            "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        out_p.with_suffix(".json"),
    )
    log(f"三频合成完成 -> {out_p} ({len(mix)} 行)")


def run_selftest() -> None:
    log("开始运行 FactorGCL 多频 (w5 & m30) selftest...")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    seed_all(0)

    with tempfile.TemporaryDirectory(prefix="factorgcl_mf_st_") as tmp_s:
        tmp = Path(tmp_s)
        d_len, s_len = 160, 20
        pre_len = 110
        dates = pd.bdate_range("2020-01-02", periods=d_len).strftime("%Y-%m-%d").tolist()
        symbols = [f"{i:06d}.XSHE" for i in range(1, s_len + 1)]
        rng = np.random.default_rng(123)

        base_dir = tmp / "base"
        base_dir.mkdir()
        labels_std = rng.normal(0, 1, size=(d_len, s_len, 4)).astype(np.float32)
        member = np.ones((d_len, s_len), dtype=bool)
        member[:20, :] = False
        sw2 = np.tile(np.arange(s_len, dtype=np.int32) % 5, (d_len, 1))
        sw2[:, -1] = -1
        np.save(base_dir / "labels_std.npy", labels_std)
        np.save(base_dir / "member.npy", member)
        np.save(base_dir / "sw2_code.npy", sw2)
        atomic_json({"dates": dates, "symbols": symbols, "n_labels": 4}, base_dir / "meta.json")

        for freq in ("w5", "m30"):
            mf_dir = tmp / freq
            mf_dir.mkdir()
            if freq == "w5":
                arr = np.exp(rng.normal(0, 0.02, size=(d_len + pre_len, s_len, 6))).astype(np.float32) * 10.0
                arr[pre_len + 60 : pre_len + 85, 1, :] = np.nan  # 未来全缺测试
                np.save(mf_dir / "feat_w5_raw.npy", arr)
                atomic_json({"dates": dates, "symbols": symbols, "base_offset": pre_len}, mf_dir / "meta.json")
            else:
                arr = np.exp(rng.normal(0, 0.01, size=(d_len * 8, s_len, 6))).astype(np.float32) * 10.0
                arr[(55 * 8 + 8) : (60 * 8 + 8), 1, :] = np.nan  # 未来 5 日 30m 全缺测试
                np.save(mf_dir / "feat_m30_raw.npy", arr)
                atomic_json({"dates": dates, "symbols": symbols, "bars_per_day": 8}, mf_dir / "meta.json")

            gp = _GpuPackMF(base_dir, mf_dir, freq, device)
            xh_g, bp_g, xf_g, fv_g, _, _ = _batch_gpu(gp, 55, need_fut=True)
            xh_n, bp_n, xf_n, fv_n, _, _ = _batch_numpy(gp, 55, need_fut=True)
            diff = max(
                float(np.abs(xh_g.cpu().numpy() - xh_n).max()),
                float(np.abs(bp_g.cpu().numpy() - bp_n).max()),
                float(np.abs(xf_g.cpu().numpy() - xf_n).max()),
            )
            assert diff < 1e-5, f"{freq} GPU/CPU 取样偏差过大: {diff}"
            assert bool(fv_g[1].item()) is False and xh_g.shape[0] == s_len

            split = {
                "name": f"st_{freq}",
                "train_start_idx": 30, "train_end_idx": 45,
                "val_start_idx": 67, "val_end_idx": 78,
                "test_start_idx": 100, "test_end_idx": 104,
                "train_start": dates[30], "train_end": dates[45],
                "val_start": dates[67], "val_end": dates[78],
                "test_start": dates[100], "test_end": dates[104],
            }
            ckpt_a = tmp / f"{freq}_a.pt"
            train_one(gp, split, seed=1, ckpt_path=ckpt_a, max_epochs=3, patience=10)

            ckpt_b = tmp / f"{freq}_b.pt"
            res_b = _resume_path(ckpt_b)
            saved = tmp / f"{freq}_ep0.resume.pt"
            orig_replace = os.replace

            def _hook(src, dst):
                orig_replace(src, dst)
                if str(dst) == str(res_b):
                    saved.write_bytes(Path(dst).read_bytes())

            os.replace = _hook
            try:
                train_one(gp, split, seed=1, ckpt_path=ckpt_b, max_epochs=1, patience=10)
            finally:
                os.replace = orig_replace

            ckpt_b.unlink(missing_ok=True)
            res_b.write_bytes(saved.read_bytes())
            train_one(gp, split, seed=1, ckpt_path=ckpt_b, max_epochs=3, patience=10)

            ca = torch.load(ckpt_a, map_location="cpu", weights_only=False)
            cb = torch.load(ckpt_b, map_location="cpu", weights_only=False)
            wdiff = max(float((ca["model"][k] - cb["model"][k]).abs().max().item()) for k in ca["model"])
            assert wdiff < 1e-6, f"{freq} 断点续训偏差: {wdiff}"

            pp = tmp / f"{freq}_pred.parquet"
            predict_one(gp, split, seed=1, ckpt_path=ckpt_b, pred_path=pp)
            assert pp.exists() and pp.with_suffix(".json").exists()
            log(f"  [PASS] {freq}: GPU/CPU diff={diff:.2e}, resume_weight_diff={wdiff:.2e}, predict OK")

    log("✅ 多频 selftest (w5 + m30) 全部通过!")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL 多频 (w5 / m30) 6 维训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for cname in ("train", "predict"):
        p = sub.add_parser(cname)
        p.add_argument("--freq", choices=("w5", "m30"), required=True)
        p.add_argument("--split", required=True)
        p.add_argument("--seed", type=int, required=True)
        p.add_argument("--base-pack", type=Path, required=True)
        p.add_argument("--mf-pack", type=Path, required=True)
        p.add_argument("--round-dir", type=Path, required=True)
        p.add_argument("--device", default="cuda:0" if torch.cuda.is_available() else "cpu")
        if cname == "train":
            p.add_argument("--max-epochs", type=int, default=HP["max_epochs"])
            p.add_argument("--patience", type=int, default=HP["early_stop_patience"])
            p.add_argument("--skip-predict", action="store_true")

    pe = sub.add_parser("ensemble")
    pe.add_argument("--freq", choices=("w5", "m30"), required=True)
    pe.add_argument("--seeds", default="0,1,2,3,4")
    pe.add_argument("--base-pack", type=Path, required=True)
    pe.add_argument("--round-dir", type=Path, required=True)

    pc = sub.add_parser("combine3")
    pc.add_argument("--d1-ens", type=Path, required=True)
    pc.add_argument("--w5-ens", type=Path, required=True)
    pc.add_argument("--m30-ens", type=Path, required=True)
    pc.add_argument("--out-dir", type=Path, required=True)

    sub.add_parser("selftest")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest()
        return
    if args.cmd == "combine3":
        combine_three_freqs(args.d1_ens, args.w5_ens, args.m30_ens, args.out_dir)
        return
    if args.cmd == "ensemble":
        seeds = [int(x.strip()) for x in args.seeds.split(",") if x.strip()]
        run_ensemble(args.round_dir, args.freq, seeds, args.base_pack)
        return

    device = torch.device(args.device)
    gp = _GpuPackMF(args.base_pack, args.mf_pack, args.freq, device)
    splits = _compute_r2_splits(gp.dates)
    if args.split not in splits:
        raise ValueError(f"split={args.split} 不在 {list(splits.keys())}")
    sp = splits[args.split]
    ckpt = _ckpt_path(args.round_dir, args.freq, args.split, args.seed)
    pred = _pred_path(args.round_dir, args.freq, args.split, args.seed)

    if args.cmd == "train":
        if ckpt.exists() and not _resume_path(ckpt).exists():
            log(f"[{args.freq} {args.split} s{args.seed}] 已完成, 跳过训练")
        else:
            train_one(gp, sp, args.seed, ckpt, max_epochs=args.max_epochs, patience=args.patience)
        if not args.skip_predict:
            if pred.exists() and pred.with_suffix(".json").exists():
                log(f"[{args.freq} {args.split} s{args.seed}] 已完成, 跳过推理")
            else:
                predict_one(gp, sp, args.seed, ckpt, pred)
    elif args.cmd == "predict":
        predict_one(gp, sp, args.seed, ckpt, pred)


if __name__ == "__main__":
    main()
