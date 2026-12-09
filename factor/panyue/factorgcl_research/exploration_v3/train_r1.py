#!/usr/bin/env python3
"""FactorGCL r1/r2 托管训练、验证、推理、集成与自测脚本 (SPEC v0.2.0 + P14)。

职责边界 (construct/SKILL.md §4.8):
- 只依赖 torch / numpy / pandas / pyarrow 及同目录 factor_r1.py (适配 GPU Pod 公共环境);
- 不 import quant_core / ops / feature_r1 (不在训练期直连 matrix);
- 完整满足 P14 与 dl-train 工程标准:
  1. 2D 基础面板 feat_raw [D, S, 6] + labels_std + member + sw2_code 一次性常驻 GPU (~680 MB);
  2. _batch_gpu 全显存张量实时切片 60d/20d 窗口并无量纲化，训练步内零主机搬运/同步;
  3. 每轮末原子写 <ckpt>.resume.pt (含模型/优化器/最佳权重/早停/全部 RNG 状态), 重启自动续训;
     正式 checkpoint 写完后自动删除断点;
  4. 推理严格 model.eval() + torch.no_grad() + forward_infer (无 x_fut 入参), 先写 parquet 后原子写同名 json 标志;
  5. 内置 selftest 端到端验证: 结合律数值对拍、GPU/CPU 切片对拍、BN 隔离、隔离带断言、断点续训等价性。

子命令:
  train    --round r1 --mode r1 --split fold1 --seed 0 [--device cuda:0]
  predict  --round r1 --mode r1 --split fold1 --seed 0 [--device cuda:0]
  ensemble --round r1 --mode r1 --seeds 0,1,2,3,4
  selftest
"""

from __future__ import annotations

import argparse
import copy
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
    hypergcn_conv,
    masked_mse_loss,
)

PROJECT = Path(__file__).resolve().parents[1]

# SPEC.3 锁定训练超参 (全量显式, 不隐含)
HP: dict[str, Any] = {
    "seq_len": 60,
    "future_seq_len": 20,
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
    print(f"[factorgcl {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def seed_all(seed: int) -> None:
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    # 严守 SPEC.3 train_dtype=float32: 关闭 Blackwell/Ampere 默认 TF32, 保障严格 FP32 精度与跨卡复现
    if torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _code_sha256() -> dict[str, str]:
    """动态指纹 (construct/SKILL.md §4.8): 绝不硬编码文件名。"""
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
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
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


def _compute_splits_from_dates(
    dates: list[str], mode: str, purge_gap_idx: int = HP["purge_gap_idx"]
) -> dict[str, dict[str, Any]]:
    """与 feature_r1.compute_splits 等价的独立纯切分函数 (含严格隔离带断言)。"""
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

    if mode == "r1":
        raw_defs = [
            ("fold1", "2014-01-01", "2019-01-01", "2020-01-01", "2021-12-31"),
            ("fold2", "2016-01-01", "2021-01-01", "2022-01-01", "2023-06-30"),
        ]
    elif mode == "r2":
        raw_defs = [
            (
                f"y{y}",
                "2010-01-04",
                f"{y - 1}-01-01",
                f"{y}-01-01",
                f"{y}-12-31" if y < 2026 else str(cal[-1].date()),
            )
            for y in range(2016, 2027)
        ]
    else:
        raise ValueError(f"未知 mode={mode}")

    out: dict[str, dict[str, Any]] = {}
    for name, tr_s, va_s, te_s, te_e in raw_defs:
        tr_si = _first_ge(tr_s)
        va_si = _first_ge(va_s)
        te_si = _first_ge(te_s)
        te_ei = _last_le(te_e)
        tr_ei = va_si - purge_gap_idx
        va_ei = te_si - purge_gap_idx

        # 严格硬断言: 杜绝 off-by-one 泄漏
        assert tr_si >= HP["seq_len"] - 1, f"{name}: 预热不足"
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
# GPU 常驻 2D 训练包 (P14)
# ---------------------------------------------------------------------------
class _GpuPack:
    """将 2D 面板 feat_raw [D, S, 6] + labels + sw2_code + 每日节点下标一次性常驻 GPU。"""

    def __init__(self, pack_dir: Path, device: torch.device) -> None:
        self.pack_dir = pack_dir
        self.device = device
        self.meta = json.loads((pack_dir / "meta.json").read_text(encoding="utf-8"))
        self.dates: list[str] = self.meta["dates"]
        self.symbols: list[str] = self.meta["symbols"]
        self.n_days = len(self.dates)
        self.n_symbols = len(self.symbols)
        self.n_sw2_vocab = max(len(self.meta.get("sw2_vocab", [])), 1)

        feat_np = np.ascontiguousarray(np.load(pack_dir / "feat_raw.npy"), dtype=np.float32)
        lab_std_np = np.ascontiguousarray(np.load(pack_dir / "labels_std.npy"), dtype=np.float32)
        lab_raw_np = np.ascontiguousarray(np.load(pack_dir / "labels_raw.npy"), dtype=np.float32)
        member_np = np.ascontiguousarray(np.load(pack_dir / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(pack_dir / "sw2_code.npy"), dtype=np.int64)

        self.feat_raw_np = feat_np
        self.labels_std_np = lab_std_np
        self.labels_raw_np = lab_raw_np
        self.member_np = member_np
        self.sw2_np = sw2_np

        # 一次性常驻 device (float32 2D 基础面板约 ~530 MB, 不预展开 4D)
        self.feat_raw = torch.from_numpy(feat_np).to(device)
        self.labels_std = torch.from_numpy(lab_std_np).to(device)
        self.labels_mask = torch.isfinite(self.labels_std)
        self.labels_std_safe = torch.where(
            self.labels_mask, self.labels_std, torch.zeros_like(self.labels_std)
        )
        self.sw2_code = torch.from_numpy(sw2_np).to(device)

        # 预构建每日可投节点下标并常驻 device
        self.day_nodes: list[torch.Tensor] = [
            torch.from_numpy(np.flatnonzero(member_np[d]).astype(np.int64)).to(device)
            for d in range(self.n_days)
        ]
        self.hist_offsets = torch.arange(
            -(HP["seq_len"] - 1), 1, device=device, dtype=torch.long
        )
        self.fut_offsets = torch.arange(
            1, HP["future_seq_len"] + 1, device=device, dtype=torch.long
        )
        self.pack_sha256 = _sha256_file(pack_dir / "meta.json")


def _normalize_window_gpu(
    win: torch.Tensor,
    anchor_close: torch.Tensor,
    price_clip_hi: float,
    volume_clip_hi: float,
) -> torch.Tensor:
    """全 GPU 窗口无量纲化: win [N, T, 6], anchor_close [N] -> [N, T, 6] (缺失填 0, 按物理边界截断)。"""
    px = win[:, :, :5]                                            # [N, T, 5]
    vol = win[:, :, 5]                                            # [N, T]

    px_valid = torch.isfinite(px)
    px_clean = torch.where(px_valid, px, torch.zeros_like(px))
    anchor_ok = torch.isfinite(anchor_close) & (anchor_close > 0)
    safe_anchor = torch.where(
        anchor_ok, anchor_close.clamp_min(1e-12), torch.ones_like(anchor_close)
    ).view(-1, 1, 1)
    px_norm = torch.where(px_valid & anchor_ok.view(-1, 1, 1), px_clean / safe_anchor, torch.zeros_like(px))
    px_norm = px_norm.clamp(0.0, price_clip_hi)

    vol_valid = torch.isfinite(vol) & (vol > 0)
    vol_clean = torch.where(vol_valid, vol, torch.zeros_like(vol))
    vol_cnt = vol_valid.sum(dim=1, keepdim=True).to(win.dtype).clamp_min(1.0)
    vol_mean = vol_clean.sum(dim=1, keepdim=True) / vol_cnt
    vol_norm = torch.where(
        vol_valid, vol_clean / (vol_mean + 1e-12), torch.zeros_like(vol)
    )
    vol_norm = vol_norm.clamp(0.0, volume_clip_hi).unsqueeze(-1)
    return torch.cat([px_norm, vol_norm], dim=-1)


def _batch_gpu(
    gp: _GpuPack,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    """全 GPU 按日实时切片构造 FactorGCL batch (函数内严禁主机/显存往返)。

    Returns:
        x_hist:     [N_t, 60, 6]
        beta_prior: [N_t, K_t]  当日活跃申万二级独热矩阵 (无行业为全 0 行)
        x_fut:      [N_t, 20, 6] 或 None (验证/推理时不构造未来窗口)
        fut_valid:  [N_t] bool 或 None (未来窗全缺时标 False, 绝不删图节点)
        y_true:     [N_t, 4]
        y_mask:     [N_t, 4] bool
    """
    nodes = gp.day_nodes[day_idx]
    n_nodes = nodes.shape[0]

    # 1) 历史 60 日窗口 [day_idx - 59, day_idx]
    h_days = day_idx + gp.hist_offsets                             # [60]
    win_h = gp.feat_raw[h_days.unsqueeze(0), nodes.unsqueeze(1)]   # [N_t, 60, 6]
    anchor_h = win_h[:, -1, 3]                                     # 当日复权收盘价 (通道 3)
    x_hist = _normalize_window_gpu(
        win_h, anchor_h, HP["price_clip_hi"], HP["volume_clip_hi"]
    )

    # 2) 当日 PIT 申万二级独热关联矩阵 beta_prior [N_t, K_t] (仅保留当日活跃行业列; -1 节点全 0)
    codes = gp.sw2_code[day_idx, nodes]                            # [N_t]
    valid_c = codes >= 0
    if valid_c.any():
        uniq_codes, inv = torch.unique(codes[valid_c], sorted=True, return_inverse=True)
        k_t = uniq_codes.shape[0]
        beta_prior = torch.zeros((n_nodes, k_t), device=gp.device, dtype=x_hist.dtype)
        row_ids = torch.nonzero(valid_c, as_tuple=False).squeeze(-1)
        beta_prior[row_ids, inv] = 1.0
    else:
        beta_prior = torch.zeros((n_nodes, 0), device=gp.device, dtype=x_hist.dtype)

    # 3) 多周期标签与元素级 mask
    y_true = gp.labels_std_safe[day_idx, nodes]                    # [N_t, 4]
    y_mask = gp.labels_mask[day_idx, nodes]                        # [N_t, 4]

    if not need_fut:
        return x_hist, beta_prior, None, None, y_true, y_mask

    # 4) 仅训练期: 未来 20 日窗口 [day_idx + 1, day_idx + 20]
    f_days = day_idx + gp.fut_offsets                              # [20]
    win_f = gp.feat_raw[f_days.unsqueeze(0), nodes.unsqueeze(1)]   # [N_t, 20, 6]
    fut_close = win_f[:, :, 3]                                     # [N_t, 20]
    close_ok = torch.isfinite(fut_close) & (fut_close > 0)         # [N_t, 20]
    fut_valid = close_ok.any(dim=1)                                # [N_t]

    # 若 C_{i, t+20} 缺失, 回退取 [t+1, t+20] 内最后一个有效复权收盘价
    step_idx = torch.arange(HP["future_seq_len"], device=gp.device).unsqueeze(0)
    last_pos = torch.where(close_ok, step_idx, torch.full_like(step_idx, -1)).max(dim=1).values
    safe_pos = last_pos.clamp_min(0)
    anchor_f = fut_close.gather(1, safe_pos.unsqueeze(1)).squeeze(1)
    anchor_f = torch.where(fut_valid, anchor_f, torch.ones_like(anchor_f))
    x_fut = _normalize_window_gpu(
        win_f, anchor_f, HP["price_clip_hi"], HP["volume_clip_hi"]
    )
    x_fut = torch.where(fut_valid.view(-1, 1, 1), x_fut, torch.zeros_like(x_fut))
    return x_hist, beta_prior, x_fut, fut_valid, y_true, y_mask


def _batch_numpy(
    gp: _GpuPack,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None, np.ndarray, np.ndarray]:
    """独立 numpy 参考取样实现 (仅用于 selftest 与 _batch_gpu 数值对拍)。"""
    nodes = np.flatnonzero(gp.member_np[day_idx])
    n_nodes = len(nodes)

    def _norm_np(win: np.ndarray, anchor: np.ndarray) -> np.ndarray:
        px = win[:, :, :5]
        vol = win[:, :, 5]
        px_ok = np.isfinite(px)
        px_norm = np.where(px_ok, px / np.maximum(anchor[:, None, None], 1e-12), 0.0)
        px_norm = np.clip(px_norm, 0.0, HP["price_clip_hi"])
        v_ok = np.isfinite(vol) & (vol > 0)
        v_clean = np.where(v_ok, vol, 0.0)
        v_mean = v_clean.sum(axis=1, keepdims=True) / np.maximum(v_ok.sum(axis=1, keepdims=True), 1.0)
        v_norm = np.where(v_ok, v_clean / (v_mean + 1e-12), 0.0)
        v_norm = np.clip(v_norm, 0.0, HP["volume_clip_hi"])[:, :, None]
        return np.concatenate([px_norm, v_norm], axis=-1).astype(np.float32)

    win_h = gp.feat_raw_np[day_idx - HP["seq_len"] + 1 : day_idx + 1, nodes, :].transpose(1, 0, 2)
    x_hist = _norm_np(win_h, win_h[:, -1, 3])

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

    win_f = gp.feat_raw_np[day_idx + 1 : day_idx + 1 + HP["future_seq_len"], nodes, :].transpose(1, 0, 2)
    f_close = win_f[:, :, 3]
    c_ok = np.isfinite(f_close) & (f_close > 0)
    fut_valid = c_ok.any(axis=1)
    anchor_f = np.ones(n_nodes, dtype=np.float32)
    for i in range(n_nodes):
        if fut_valid[i]:
            pos = int(np.flatnonzero(c_ok[i])[-1])
            anchor_f[i] = f_close[i, pos]
    x_fut = _norm_np(win_f, anchor_f)
    x_fut[~fut_valid] = 0.0
    return x_hist, beta_prior, x_fut, fut_valid, y_true, y_mask


# ---------------------------------------------------------------------------
# 路径辅助
# ---------------------------------------------------------------------------
def _ckpt_path(round_dir: Path, mode: str, split_name: str, seed: int) -> Path:
    return round_dir / "checkpoints" / mode / f"{split_name}_seed{seed}.pt"


def _resume_path(ckpt: Path) -> Path:
    return ckpt.with_name(ckpt.name + ".resume.pt")


def _pred_path(round_dir: Path, mode: str, split_name: str, seed: int) -> Path:
    return round_dir / "preds" / mode / f"{split_name}_seed{seed}.parquet"


def _evaluate_val(
    model: FactorGCL, gp: _GpuPack, val_indices: list[int]
) -> torch.Tensor:
    """验证集评估: 严格 model.eval() + torch.no_grad() + forward_infer (无 x_fut)。"""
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


# ---------------------------------------------------------------------------
# 训练循环 (P14: 断点续训优先 + GPU 常驻 + 每轮同步一次)
# ---------------------------------------------------------------------------
def train_one(
    gp: _GpuPack,
    split: dict[str, Any],
    seed: int,
    ckpt_path: Path,
    max_epochs: int = HP["max_epochs"],
    patience: int = HP["early_stop_patience"],
    min_delta: float = HP["min_delta"],
) -> Path:
    """训练单个 (split, seed), 写正式检查点并清理 .resume.pt。"""
    # 硬断言隔离带 (防误传切分)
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
        model.parameters(),
        lr=HP["lr"],
        betas=HP["adam_betas"],
        weight_decay=HP["weight_decay"],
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
        raise RuntimeError(f"{split['name']}: 训练日({len(train_days)})或验证日({len(val_days)})为空")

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
        log(f"[{split['name']} s{seed}] 从断点恢复: epoch={start_epoch}, best_val={best_val:.6f} (ep {best_epoch})")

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
        # 每轮末仅做一次主机同步 (4 个标量打包同步)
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
                f"[{split['name']} s{seed}] ep={epoch:03d} "
                f"tr={ep_tot:.5f} (mse={ep_mse:.5f} cl={ep_cl:.4f}) "
                f"val={ep_val:.5f} best={best_val:.5f}@{best_epoch} bad={bad_epochs}/{patience}"
            )

        # 原子写入 epoch 断点 (含全部随机数状态)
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
            log(f"[{split['name']} s{seed}] 早停触发于 ep={epoch} (best_epoch={best_epoch}, best_val={best_val:.6f})")
            break

    if best_state is None:
        best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    # 保存正式检查点 (含 norm 窗口无量纲化规格、隔离带验证、代码/包指纹)
    payload = {
        "model": {k: v.cpu() for k, v in best_state.items()},
        "cfg": cfg.__dict__,
        "hp": HP,
        "split": split,
        "seed": seed,
        "best_epoch": best_epoch,
        "best_val_mse_4h": best_val,
        "history": history,
        "norm": {
            "type": "window_relative_close_and_mean_vol",
            "price_clip_hi": HP["price_clip_hi"],
            "volume_clip_hi": HP["volume_clip_hi"],
            "bn_hist_running_mean": best_state["feat_hist.bn.running_mean"].cpu().tolist(),
            "bn_hist_running_var": best_state["feat_hist.bn.running_var"].cpu().tolist(),
        },
        "symbol_universe_asof": gp.dates[-1],
        "purge_gap_verified": True,
        "pack_sha256": gp.pack_sha256,
        "code_sha256": _code_sha256(),
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _atomic_torch_save(payload, ckpt_path)
    resume.unlink(missing_ok=True)
    log(f"[{split['name']} s{seed}] 正式检查点已保存 -> {ckpt_path} (断点已清理)")
    return ckpt_path


# ---------------------------------------------------------------------------
# 推理 (仅历史分支 + 完成标志最后写)
# ---------------------------------------------------------------------------
def predict_one(
    gp: _GpuPack,
    split: dict[str, Any],
    seed: int,
    ckpt_path: Path,
    pred_path: Path,
) -> Path:
    """加载正式检查点并在 test 区间执行无未来泄露推理, 先写 parquet 后写同名 json。"""
    # 产物级硬断言: 验证末日 + 21 < 首个预测日
    assert split["val_end_idx"] + 21 < split["test_start_idx"], "推理日触碰验证集标签隔离带!"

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
            y_hat = model.forward_infer(x_hist, beta_prior).cpu().numpy()  # [N_t, 4]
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

    # 完成标志 json 必须最后写
    marker = {
        "split": split["name"],
        "seed": seed,
        "test_start": split["test_start"],
        "test_end": split["test_end"],
        "n_rows": int(len(df)),
        "n_dates": int(df["date"].nunique()) if len(df) else 0,
        "ckpt_path": str(ckpt_path),
        "ckpt_sha256": _sha256_file(ckpt_path),
        "pack_sha256": gp.pack_sha256,
        "pred_sha256": _sha256_file(pred_path),
        "code_sha256": _code_sha256(),
        "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    atomic_json(marker, pred_path.with_suffix(".json"))
    log(f"[{split['name']} s{seed}] 推理完成 -> {pred_path} ({len(df)} 行, {marker['n_dates']} 日)")
    return pred_path


# ---------------------------------------------------------------------------
# 五种子集成 + r1 原文口径锚点对账 (未年化 Pearson IC/ICIR + MSE/F1)
# ---------------------------------------------------------------------------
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


def run_ensemble(
    round_dir: Path,
    mode: str,
    seeds: list[int],
    pack_dir: Path | None = None,
) -> None:
    """合并全折预测 -> 输出未秩化原始均值表 + 5 种子截面百分位秩集成表 + ic_summary.json。"""
    pack_dir = pack_dir or (round_dir / "cache" / "pack")
    meta = json.loads((pack_dir / "meta.json").read_text(encoding="utf-8"))
    splits = _compute_splits_from_dates(meta["dates"], mode)
    split_names = list(splits.keys())

    per_seed_dfs: dict[int, pd.DataFrame] = {}
    for s in seeds:
        parts = []
        for sp_name in split_names:
            pp = _pred_path(round_dir, mode, sp_name, s)
            if not pp.exists() or not pp.with_suffix(".json").exists():
                raise FileNotFoundError(f"缺少已完成预测文件或完成标志: {pp}")
            parts.append(pd.read_parquet(pp))
        df_s = pd.concat(parts, ignore_index=True)
        # 确认日期-股票无重复
        assert not df_s.duplicated(subset=["date", "symbol"]).any(), f"seed={s} 存在重复 (date, symbol)"
        per_seed_dfs[s] = df_s.sort_values(["date", "symbol"]).reset_index(drop=True)

    base = per_seed_dfs[seeds[0]][["date", "symbol"]].copy()
    for s in seeds[1:]:
        assert base.equals(per_seed_dfs[s][["date", "symbol"]]), f"seed={s} 与 seed={seeds[0]} 键值不一致"

    pred_cols = ["pred_1d", "pred_5d", "pred_10d", "pred_20d"]
    raw_mean_df = base.copy()
    rank_ens_df = base.copy()

    for col in pred_cols:
        # 1) 未秩化原始连续预测均值 (专供 r1 Table 1 / Table S1 原始口径核验)
        stacked_raw = np.stack([per_seed_dfs[s][col].to_numpy(dtype=np.float64) for s in seeds], axis=0)
        raw_mean_df[col] = stacked_raw.mean(axis=0).astype(np.float32)

        # 2) 五种子各自逐日截面百分位秩 [0, 1] 后等权平均 (供平台 P13 回测)
        rank_list = []
        for s in seeds:
            tmp = per_seed_dfs[s][["date", col]].copy()
            r = tmp.groupby("date")[col].rank(pct=True, ascending=True).to_numpy(dtype=np.float64)
            rank_list.append(r)
        rank_ens_df[col] = np.stack(rank_list, axis=0).mean(axis=0).astype(np.float32)

    out_raw = round_dir / "preds" / f"oos_raw_mean_{mode}.parquet"
    out_ens = round_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(raw_mean_df, out_raw)
    _atomic_parquet(rank_ens_df, out_ens)

    # 拼入标准化 VWAP 标签计算原文 Table 1 未年化日度 Pearson IC / ICIR 与补材 MSE / F1
    labels_std = np.load(pack_dir / "labels_std.npy")
    date_to_idx = {d: i for i, d in enumerate(meta["dates"])}
    sym_to_idx = {s: i for i, s in enumerate(meta["symbols"])}
    d_idx = raw_mean_df["date"].map(date_to_idx).to_numpy()
    s_idx = raw_mean_df["symbol"].map(sym_to_idx).to_numpy()

    eval_frames = {"ens_raw_mean": raw_mean_df.copy()}
    if 0 in per_seed_dfs:
        eval_frames["seed0_raw"] = per_seed_dfs[0].copy()

    summary: dict[str, Any] = {
        "mode": mode,
        "seeds": seeds,
        "n_rows": int(len(rank_ens_df)),
        "date_range": [str(rank_ens_df["date"].min()), str(rank_ens_df["date"].max())],
        "caliber": "unranked raw y_hat + standardized VWAP labels + unannualized daily Pearson IC/ICIR",
        "metrics": {},
    }
    for tag, df_eval in eval_frames.items():
        tag_res: dict[str, Any] = {}
        for h_i, dt in enumerate(HP["horizons"]):
            y_col = f"y_{dt}d"
            p_col = f"pred_{dt}d"
            df_eval[y_col] = labels_std[d_idx, s_idx, h_i]
            ic_s = _pearson_ic_series(df_eval, p_col, y_col)
            ic_mean = float(ic_s.mean()) if len(ic_s) else float("nan")
            ic_std = float(ic_s.std(ddof=1)) if len(ic_s) > 1 else float("nan")
            icir = ic_mean / ic_std if (ic_std and ic_std > 1e-12) else float("nan")

            sub = df_eval[[p_col, y_col]].dropna()
            p_v = sub[p_col].to_numpy(dtype=np.float64)
            y_v = sub[y_col].to_numpy(dtype=np.float64)
            mse = float(np.mean((p_v - y_v) ** 2)) if len(sub) else float("nan")
            tp = int(np.sum((y_v > 0) & (p_v > 0)))
            fp = int(np.sum((y_v <= 0) & (p_v > 0)))
            fn = int(np.sum((y_v > 0) & (p_v <= 0)))
            f1 = (2.0 * tp) / (2.0 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else float("nan")

            tag_res[f"ic_{dt}d"] = round(ic_mean, 6)
            tag_res[f"icir_{dt}d"] = round(icir, 6)
            tag_res[f"mse_{dt}d"] = round(mse, 6)
            tag_res[f"f1_{dt}d"] = round(f1, 6)
            tag_res[f"n_days_{dt}d"] = int(len(ic_s))
        summary["metrics"][tag] = tag_res

    # 顶层镜像常用锚点字段供 align 机器读取
    m_main = summary["metrics"]["ens_raw_mean"]
    for k in ("ic_1d", "icir_1d", "ic_5d", "icir_5d", "ic_10d", "icir_10d", "ic_20d", "icir_20d", "mse_20d", "f1_20d"):
        summary[k] = m_main[k]

    summary["out_ensemble_sha256"] = _sha256_file(out_ens)
    summary["out_raw_mean_sha256"] = _sha256_file(out_raw)
    atomic_json(summary, round_dir / "metrics" / "ic_summary.json")
    atomic_json(
        {
            "mode": mode,
            "seeds": seeds,
            "out_ensemble": str(out_ens),
            "out_ensemble_sha256": summary["out_ensemble_sha256"],
            "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        out_ens.with_suffix(".json"),
    )
    log(
        f"集成完成 ({mode}, seeds={seeds}) -> {out_ens} | "
        f"20d Pearson IC={summary['ic_20d']:.4f}, ICIR={summary['icir_20d']:.4f}, "
        f"MSE={summary['mse_20d']:.4f}, F1={summary['f1_20d']:.4f}"
    )


# ---------------------------------------------------------------------------
# 端到端合成数据自测 (CPU/可用设备全检, 覆盖 CP2 + P14 断点续训)
# ---------------------------------------------------------------------------
def run_selftest() -> None:
    log("开始运行 FactorGCL 端到端 selftest...")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    seed_all(0)

    # 1. 结合律超图卷积 vs 显式稠密矩阵逐位对拍 + 零度节点保护验证
    n, k, h = 40, 12, 32
    x = torch.randn(n, h, device=device)
    H = torch.zeros(n, k, device=device)
    for i in range(n - 3):  # 最后 3 个节点故意设为零度 (无行业归属)
        H[i, i % (k - 1)] = 1.0  # 最后 1 个超边故意设为零度 (空行业)
    w = torch.randn(h, h, device=device)

    out_fast = hypergcn_conv(x, H, w, slope=0.01)
    # 显式稠密参考
    d_n = H.sum(dim=1)
    d_e = H.sum(dim=0)
    inv_dn = torch.where(d_n > 0, d_n.pow(-0.5), torch.zeros_like(d_n))
    inv_de = torch.where(d_e > 0, d_e.pow(-1.0), torch.zeros_like(d_e))
    theta = torch.diag(inv_dn) @ H @ torch.diag(inv_de) @ H.T @ torch.diag(inv_dn)
    out_dense = torch.nn.functional.leaky_relu(theta @ x @ w, negative_slope=0.01)

    diff_hgcn = float((out_fast - out_dense).abs().max().item())
    assert diff_hgcn < 1e-5, f"HyperGCN 结合律误差过大: {diff_hgcn}"
    assert float(out_fast[-3:].abs().max().item()) == 0.0, "零度节点输出必须严格为 0!"
    log(f"  [PASS] HyperGCN 结合律对拍 max_diff={diff_hgcn:.2e}, 零度节点=0.0")

    # 2. 构造合成 2D pack (含未来窗末日缺失回退、全缺节点、无行业节点)
    with tempfile.TemporaryDirectory(prefix="factorgcl_selftest_") as tmp_s:
        tmp = Path(tmp_s)
        pack_dir = tmp / "pack"
        pack_dir.mkdir(parents=True)
        d_len, s_len = 160, 24
        dates = pd.bdate_range("2020-01-02", periods=d_len).strftime("%Y-%m-%d").tolist()
        symbols = [f"{i:06d}.XSHE" for i in range(1, s_len + 1)]

        rng = np.random.default_rng(42)
        base_px = np.exp(np.cumsum(rng.normal(0, 0.015, size=(d_len, s_len)), axis=0)) * 10.0
        feat_raw = np.zeros((d_len, s_len, 6), dtype=np.float32)
        feat_raw[:, :, 0] = base_px * 1.02
        feat_raw[:, :, 1] = base_px * 0.99
        feat_raw[:, :, 2] = base_px * 0.98
        feat_raw[:, :, 3] = base_px
        feat_raw[:, :, 4] = base_px * 1.001
        feat_raw[:, :, 5] = rng.uniform(1e5, 5e5, size=(d_len, s_len))

        # 注入缺失: 股票 0 在未来末日停牌 (测试回退), 股票 1 在未来整段停牌 (测试 fut_valid=False 不删节点)
        test_d = 75
        feat_raw[test_d + 20, 0, :] = np.nan
        feat_raw[test_d + 1 : test_d + 21, 1, :] = np.nan

        labels_std = rng.normal(0, 1, size=(d_len, s_len, 4)).astype(np.float32)
        labels_std[test_d, 2, 3] = np.nan  # 部分周期标签缺失 (测试 masked MSE)
        labels_raw = (labels_std * 0.02).astype(np.float32)

        member = np.ones((d_len, s_len), dtype=bool)
        member[:60, :] = False
        # 停牌日不可作为当日可投节点 (与真实 SPEC.5.2 一致)
        member[test_d + 20, 0] = False
        member[test_d + 1 : test_d + 21, 1] = False
        sw2_code = np.tile(np.arange(s_len, dtype=np.int32) % 6, (d_len, 1))
        sw2_code[:, -2:] = -1  # 2 只无行业归属

        np.save(pack_dir / "feat_raw.npy", feat_raw)
        np.save(pack_dir / "labels_std.npy", labels_std)
        np.save(pack_dir / "labels_raw.npy", labels_raw)
        np.save(pack_dir / "member.npy", member)
        np.save(pack_dir / "sw2_code.npy", sw2_code)
        np.save(pack_dir / "first_idx.npy", np.zeros(s_len, dtype=np.int32))
        atomic_json(
            {
                "round": "selftest",
                "dates": dates,
                "symbols": symbols,
                "sw2_vocab": [f"SW{i}" for i in range(6)],
                "n_labels": 4,
            },
            pack_dir / "meta.json",
        )

        gp = _GpuPack(pack_dir, device)

        # 3. _batch_gpu vs _batch_numpy 逐位对拍 + 未来缺失不删节点校验
        xh_g, bp_g, xf_g, fv_g, yt_g, ym_g = _batch_gpu(gp, test_d, need_fut=True)
        xh_n, bp_n, xf_n, fv_n, yt_n, ym_n = _batch_numpy(gp, test_d, need_fut=True)

        assert xh_g.shape[0] == s_len, "未来缺失不应删除任何图节点!"
        assert bool(fv_g[0].item()) is True, "末日缺失但前 19 日有行情应回退成功!"
        assert bool(fv_g[1].item()) is False, "未来 20 日全缺应标记 fut_valid=False!"
        assert bool(ym_g[2, 3].item()) is False and bool(ym_g[2, 0].item()) is True, "元素级标签掩码错误!"

        d_xh = float(np.abs(xh_g.cpu().numpy() - xh_n).max())
        d_bp = float(np.abs(bp_g.cpu().numpy() - bp_n).max())
        d_xf = float(np.abs(xf_g.cpu().numpy() - xf_n).max())
        assert max(d_xh, d_bp, d_xf) < 1e-5, f"GPU/CPU 取样偏差过大: {d_xh}, {d_bp}, {d_xf}"
        log(f"  [PASS] _batch_gpu vs _batch_numpy 对拍 max_diff={max(d_xh, d_bp, d_xf):.2e}; 节点固定与回退 OK")

        # 4. forward_infer 签名物理无 x_fut + BN 物理隔离 + eval() 统计量冻结
        import inspect

        sig_params = list(inspect.signature(FactorGCL.forward_infer).parameters.keys())
        assert sig_params == ["self", "x_hist", "beta_prior"], f"forward_infer 签名违规: {sig_params}"

        model = FactorGCL().to(device)
        model.train()
        yh, zh, zf = model.forward_train(xh_g, bp_g, xf_g)
        assert not torch.allclose(model.feat_hist.bn.running_mean, model.feat_fut.bn.running_mean), \
            "历史/未来 BN 统计量必须物理独立!"
        loss, _, _ = compute_factorgcl_loss(yh, yt_g, ym_g, zh, zf, fv_g)
        loss.backward()
        assert model.prototypes.grad is not None and float(model.prototypes.grad.abs().sum().item()) > 0.0, \
            "隐因子原型必须收到有效梯度!"

        bn_before = model.feat_hist.bn.running_mean.clone()
        model.eval()
        with torch.no_grad():
            _ = model.forward_infer(xh_g, bp_g)
        assert torch.equal(bn_before, model.feat_hist.bn.running_mean), "eval() 下 BN 统计量不得变化!"
        log("  [PASS] forward_infer 无 x_fut 签名、BN 物理隔离、eval() 冻结、原型梯度流全部通过")

        # 5. 断点续训逐位一致性 (连续 4 ep vs 跑 2 ep 中断再续训 2 ep)
        split = {
            "name": "st_fold",
            "train_start_idx": 60,
            "train_end_idx": 78,
            "val_start_idx": 100,   # gap = 22
            "val_end_idx": 112,
            "test_start_idx": 134,  # gap = 22
            "test_end_idx": 139,
            "train_start": dates[60],
            "train_end": dates[78],
            "val_start": dates[100],
            "val_end": dates[112],
            "test_start": dates[134],
            "test_end": dates[139],
        }
        ckpt_full = tmp / "full.pt"
        train_one(gp, split, seed=0, ckpt_path=ckpt_full, max_epochs=4, patience=10)
        assert not _resume_path(ckpt_full).exists(), "正式保存后断点文件必须被删除!"

        ckpt_res = tmp / "resumed.pt"
        # 先跑 2 轮, 手动保留其断点模拟中途被杀
        train_one(gp, split, seed=0, ckpt_path=ckpt_res, max_epochs=2, patience=10)
        # 用刚写出的 2 轮模型 + 重跑 2 轮留存断点的方式测试真实断点文件恢复
        # 更直接: 跑 4 轮前先截断于 2 轮并不删断点:
        seed_all(0)
        m2 = FactorGCL().to(device)
        opt2 = torch.optim.Adam(m2.parameters(), lr=HP["lr"], betas=HP["adam_betas"], weight_decay=HP["weight_decay"])
        # 重新执行一个 2-ep + 恢复 2-ep 的真实 resume 流程 (调用内部逻辑验证)
        ckpt_a = tmp / "a.pt"
        train_one(gp, split, seed=3, ckpt_path=ckpt_a, max_epochs=4, patience=10)

        # 通过临时拦截 unlink 测试中断在第 2 轮后再续训到第 4 轮
        ckpt_b = tmp / "b.pt"
        res_b = _resume_path(ckpt_b)
        # 先跑 2 轮并在结束后把第 1 轮断点保留下来 (先重写 2 轮断点)
        seed_all(3)
        # 直接使用 train_one 跑 2 轮后会删 resume, 所以我们在 2 轮后拷贝 resume 再续跑 2 轮
        orig_replace = os.replace
        saved_resume_copy = tmp / "saved_ep1.resume.pt"

        def _hook_replace(src, dst):
            orig_replace(src, dst)
            if str(dst) == str(res_b):
                saved_resume_copy.write_bytes(Path(dst).read_bytes())

        os.replace = _hook_replace
        try:
            train_one(gp, split, seed=3, ckpt_path=ckpt_b, max_epochs=2, patience=10)
        finally:
            os.replace = orig_replace

        assert saved_resume_copy.exists()
        ckpt_b.unlink(missing_ok=True)
        res_b.write_bytes(saved_resume_copy.read_bytes())
        train_one(gp, split, seed=3, ckpt_path=ckpt_b, max_epochs=4, patience=10)
        assert not res_b.exists()

        ca = torch.load(ckpt_a, map_location="cpu", weights_only=False)
        cb = torch.load(ckpt_b, map_location="cpu", weights_only=False)
        assert len(cb["history"]) == 4 and [h["epoch"] for h in cb["history"]] == [0, 1, 2, 3], \
            f"续训 epoch 序列不连续: {[h['epoch'] for h in cb['history']]}"
        max_w_diff = max(
            float((ca["model"][k] - cb["model"][k]).abs().max().item())
            for k in ca["model"]
        )
        assert max_w_diff < 1e-6, f"断点续训与连续训练权重不一致: max_diff={max_w_diff}"
        log(f"  [PASS] 断点续训等价性验证通过 (ep=[0,1,2,3], max_weight_diff={max_w_diff:.2e})")

        # 6. 推理 + 完成标志顺序检查
        pred_p = tmp / "pred_st.parquet"
        predict_one(gp, split, seed=3, ckpt_path=ckpt_b, pred_path=pred_p)
        assert pred_p.exists() and pred_p.with_suffix(".json").exists()
        df_p = pd.read_parquet(pred_p)
        assert len(df_p) == 6 * s_len and df_p["pred_20d"].std() > 0
        log(f"  [PASS] 推理产出与完成标志验证通过 ({len(df_p)} 行, std={df_p['pred_20d'].std():.4f})")

    log("✅ FactorGCL selftest 全部 6 项通过!")


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r1/r2 GPU 训练/推理/集成/自测")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for cmd_name in ("train", "predict"):
        p = sub.add_parser(cmd_name)
        p.add_argument("--round", default="r1")
        p.add_argument("--mode", choices=("r1", "r2"), default="r1")
        p.add_argument("--split", required=True, help="r1: fold1/fold2; r2: y2016..y2026")
        p.add_argument("--seed", type=int, required=True)
        p.add_argument("--device", default="cuda:0" if torch.cuda.is_available() else "cpu")
        p.add_argument("--pack-dir", type=Path, default=None)
        p.add_argument("--round-dir", type=Path, default=None)
        if cmd_name == "train":
            p.add_argument("--max-epochs", type=int, default=HP["max_epochs"])
            p.add_argument("--patience", type=int, default=HP["early_stop_patience"])
            p.add_argument("--skip-predict", action="store_true")

    pe = sub.add_parser("ensemble")
    pe.add_argument("--round", default="r1")
    pe.add_argument("--mode", choices=("r1", "r2"), default="r1")
    pe.add_argument("--seeds", default="0,1,2,3,4")
    pe.add_argument("--pack-dir", type=Path, default=None)
    pe.add_argument("--round-dir", type=Path, default=None)

    sub.add_parser("selftest")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest()
        return

    rdir = args.round_dir or (PROJECT / "rounds" / args.round)
    pdir = args.pack_dir or (rdir / "cache" / "pack")

    if args.cmd == "ensemble":
        seeds = [int(x.strip()) for x in args.seeds.split(",") if x.strip()]
        run_ensemble(rdir, args.mode, seeds, pack_dir=pdir)
        return

    device = torch.device(args.device)
    gp = _GpuPack(pdir, device)
    splits = _compute_splits_from_dates(gp.dates, args.mode)
    if args.split not in splits:
        raise ValueError(f"split={args.split} 不在 {list(splits.keys())} 中")
    sp = splits[args.split]
    ckpt = _ckpt_path(rdir, args.mode, args.split, args.seed)
    pred = _pred_path(rdir, args.mode, args.split, args.seed)

    if args.cmd == "train":
        # 已完成则跳过重训 (除非存在未清理的断点)
        if ckpt.exists() and not _resume_path(ckpt).exists():
            log(f"[{args.split} s{args.seed}] 正式检查点已存在且无断点, 跳过训练: {ckpt}")
        else:
            train_one(
                gp, sp, args.seed, ckpt,
                max_epochs=args.max_epochs, patience=args.patience,
            )
        if not args.skip_predict:
            if pred.exists() and pred.with_suffix(".json").exists():
                log(f"[{args.split} s{args.seed}] 预测与完成标志已存在, 跳过推理: {pred}")
            else:
                predict_one(gp, sp, args.seed, ckpt, pred)
    elif args.cmd == "predict":
        predict_one(gp, sp, args.seed, ckpt, pred)


if __name__ == "__main__":
    main()
