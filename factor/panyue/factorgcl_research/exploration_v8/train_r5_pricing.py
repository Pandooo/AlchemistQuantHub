#!/usr/bin/env python3
"""FactorGCL r5: BiGRU + 标准时序直入 + 多周期定价损失 (MSE+R²+corr+InfoNCE) P14 训练器。

支持四套研究臂 (全部严格 2016–2026 每年冷启动 × 0–4 五种子, 原版 r2 申万二级行业先验):
  - w5_l20_6ch   : 周线 20 根 (100 日) 6 通道原始量价
  - w5_l30_6ch   : 周线 30 根 (150 日) 6 通道原始量价
  - w5_l20_a158  : 周线 20 根 (100 日) Alpha158 158 维特征
  - m30_l480_6ch : 30 分钟线 60*8=480 根 [N,480,6] 直入 BN->BiGRU (已改造待训练)

核心契约:
  - 损失: 全 4 周期 [1d, 5d, 10d, 20d] 联合 L = 1.0*L_R2 + 1.0*L_MSE(alpha) + 0.5*L_corr + 0.1*L_cl;
  - 早停: 最大化验证集 20 日特质收益 α 的日均截面 RankIC;
  - 因子: 5 种子截面秩集成, 输出 alpha_{1,5,10,20}d (主因子) 及 pred_{1,5,10,20}d (总预测对照)。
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
import factor_r5_pricing as FM5  # noqa: E402
import train_r2_mf as TMF  # noqa: E402
from factor_r5_pricing import (  # noqa: E402
    FactorGCLPricing,
    FactorGCLPricingConfig,
    compute_pricing_loss,
)

ARM_CFG: dict[str, dict[str, Any]] = {
    "w5_l20_6ch": {
        "kind": "w5_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 20,
        "fut_len_bars": 4,
        "step_days": 5,
        "bars_per_day": 1,
        "feat_drop": 0.0,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 0.0,
        "max_epochs": 100,
        "patience": 20,
    },
    "w5_l30_6ch": {
        "kind": "w5_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 30,
        "fut_len_bars": 4,
        "step_days": 5,
        "bars_per_day": 1,
        "feat_drop": 0.0,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 0.0,
        "max_epochs": 100,
        "patience": 20,
    },
    "w5_l20_a158": {
        "kind": "w5_a158",
        "in_dim": 158,
        "hidden_dim": 64,
        "seq_len_bars": 20,
        "fut_len_bars": 4,
        "step_days": 5,
        "bars_per_day": 1,
        "feat_drop": 0.20,
        "use_input_bn": False,
        "lr": 5e-4,
        "weight_decay": 1e-4,
        "max_epochs": 80,
        "patience": 15,
    },
    # Item 2: 30m 支路改为标准时序 NB=60*8=480, [N,480,6] 直入 BN->BiGRU (已改造待训练)
    "m30_l480_6ch": {
        "kind": "m30_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 480,
        "fut_len_bars": 160,
        "step_days": 1,
        "bars_per_day": 8,
        "feat_drop": 0.0,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 0.0,
        "max_epochs": 100,
        "patience": 20,
    },
}

HP5: dict[str, Any] = {
    "rnn_layers": 2,
    "num_hidden_factors": 32,
    "horizons": (1, 5, 10, 20),
    "leaky_relu_slope": 0.01,
    "rnn_dropout": 0.0,
    "contrastive_tau": 0.1,
    "contrastive_gamma": 0.1,
    "w_r2": 1.0,
    "w_mse": 1.0,
    "w_corr": 0.5,
    "adam_betas": (0.9, 0.999),
    "min_delta": 1e-4,
    "grad_clip_norm": 1.0,
    "price_clip_hi": 10.0,
    "volume_clip_hi": 20.0,
    "purge_gap_idx": 22,
}


def log(msg: str) -> None:
    print(f"[factorgcl-r5 {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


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


class _GpuPackR5:
    """全常驻 GPU 训练包 (支持 w5_6ch / w5_a158 / m30_6ch, 仅 SW2 先验, 全 4 周期标签)。"""

    def __init__(
        self,
        arm: str,
        base_pack: Path,
        device: torch.device,
        mf_pack: Path | None = None,
        a158_dir: Path | None = None,
        split_for_norm: dict[str, Any] | None = None,
    ) -> None:
        self.arm = arm
        self.acfg = ARM_CFG[arm]
        self.kind = self.acfg["kind"]
        self.device = device
        self.base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
        self.dates: list[str] = self.base_meta["dates"]
        self.symbols: list[str] = self.base_meta["symbols"]
        self.n_days = len(self.dates)
        self.n_symbols = len(self.symbols)

        lab_full = np.ascontiguousarray(np.load(base_pack / "labels_std.npy"), dtype=np.float32)  # [D, S, 4]
        member_np = np.ascontiguousarray(np.load(base_pack / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(base_pack / "sw2_code.npy"), dtype=np.int64)

        self.member_np = member_np
        self.labels_std = torch.from_numpy(lab_full).to(device)
        self.labels_mask = torch.isfinite(self.labels_std)
        self.labels_std_safe = torch.where(self.labels_mask, self.labels_std, torch.zeros_like(self.labels_std))
        self.sw2_code = torch.from_numpy(sw2_np).to(device)
        self.day_nodes: list[torch.Tensor] = [
            torch.from_numpy(np.flatnonzero(member_np[d]).astype(np.int64)).to(device)
            for d in range(self.n_days)
        ]

        seq_l = int(self.acfg["seq_len_bars"])
        fut_l = int(self.acfg["fut_len_bars"])
        step = int(self.acfg["step_days"])
        self.bars_per_day = int(self.acfg["bars_per_day"])
        if self.bars_per_day == 1:
            self.hist_offsets = torch.arange(-(seq_l - 1) * step, 1, step, device=device, dtype=torch.long)
            self.fut_offsets = torch.arange(step, fut_l * step + 1, step, device=device, dtype=torch.long)
        else:
            self.hist_offsets = torch.arange(-(seq_l - 1), 1, device=device, dtype=torch.long)
            self.fut_offsets = torch.arange(1, fut_l + 1, device=device, dtype=torch.long)

        self.norm: dict[str, Any] = {}
        self.base_pack_sha256 = _sha256_file(base_pack / "meta.json")

        if self.kind == "w5_6ch":
            assert mf_pack is not None
            mf_meta = json.loads((mf_pack / "meta.json").read_text(encoding="utf-8"))
            assert mf_meta["dates"] == self.dates and mf_meta["symbols"] == self.symbols
            self.base_offset = int(mf_meta.get("base_offset", 0))
            feat_np = np.ascontiguousarray(np.load(mf_pack / "feat_w5_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
            self.feat_is_prenorm = False
            self.norm = {"type": "w5_6ch_window_relative", "base_offset": self.base_offset}
        elif self.kind == "m30_6ch":
            assert mf_pack is not None
            mf_meta = json.loads((mf_pack / "meta.json").read_text(encoding="utf-8"))
            assert mf_meta["dates"] == self.dates and mf_meta["symbols"] == self.symbols
            self.base_offset = 0
            feat_np = np.ascontiguousarray(np.load(mf_pack / "feat_m30_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
            self.feat_is_prenorm = False
            self.norm = {"type": "m30_6ch_window_relative"}
        elif self.kind == "w5_a158":
            assert a158_dir is not None and split_for_norm is not None
            self._load_and_norm_a158(a158_dir, split_for_norm)
            self.feat_is_prenorm = True
        else:
            raise ValueError(f"未知 kind={self.kind}")

    def _load_and_norm_a158(self, a158_dir: Path, split: dict[str, Any]) -> None:
        t0 = time.time()
        ameta = json.loads((a158_dir / "meta.json").read_text(encoding="utf-8"))
        a_dates: list[str] = ameta["dates"]
        a_syms: list[str] = ameta["symbols"]
        d_map = {dt: i for i, dt in enumerate(a_dates)}
        s_map = {sy: i for i, sy in enumerate(a_syms)}

        first_base_idx_in_a = d_map[self.dates[0]]
        pre_days = min(first_base_idx_in_a, 155)
        start_a = first_base_idx_in_a - pre_days
        end_a = d_map[self.dates[-1]]
        assert a_dates[first_base_idx_in_a : end_a + 1] == self.dates
        self.base_offset = pre_days
        d_slice_len = end_a - start_a + 1

        mb, ma = [], []
        for bi, sy in enumerate(self.symbols):
            ai = s_map.get(sy)
            if ai is not None:
                mb.append(bi)
                ma.append(ai)
        mb_arr = np.asarray(mb, dtype=np.int64)
        ma_arr = np.asarray(ma, dtype=np.int64)

        mm = np.load(a158_dir / "feat_bars.npy", mmap_mode="r")
        n_feat = int(mm.shape[2])
        tr_si, tr_ei = int(split["train_start_idx"]), int(split["train_end_idx"])
        sample_days = np.arange(tr_si, tr_ei + 1, 5, dtype=np.int64)
        med = np.zeros(n_feat, dtype=np.float32)
        scale = np.ones(n_feat, dtype=np.float32)

        tr_rows = []
        for d in sample_days:
            act_m = self.member_np[d, mb_arr]
            if act_m.any():
                tr_rows.append(np.asarray(mm[start_a + self.base_offset + d, ma_arr[act_m], :], dtype=np.float32))
        tr_cat = np.concatenate(tr_rows, axis=0)
        for f in range(n_feat):
            col = tr_cat[:, f]
            col = col[np.isfinite(col)]
            if col.size > 100:
                mv = float(np.median(col))
                mad = float(np.median(np.abs(col - mv))) * 1.4826
                if not np.isfinite(mad) or mad < 1e-6:
                    mad = float(np.std(col))
                if not np.isfinite(mad) or mad < 1e-6:
                    mad = 1.0
                med[f] = mv
                scale[f] = mad
        del tr_rows, tr_cat

        out_fp16 = np.zeros((d_slice_len, self.n_symbols, n_feat), dtype=np.float16)
        inv_scale = (1.0 / scale).astype(np.float32)
        for i0 in range(0, d_slice_len, 256):
            i1 = min(d_slice_len, i0 + 256)
            raw = np.asarray(mm[start_a + i0 : start_a + i1, :, :], dtype=np.float32)[:, ma_arr, :]
            z = (raw - med) * inv_scale
            z = np.where(np.isfinite(z), np.clip(z, -3.0, 3.0), 0.0)
            out_fp16[i0:i1, mb_arr, :] = z.astype(np.float16)

        self.feat_raw = torch.from_numpy(out_fp16).to(self.device)
        self.norm = {
            "type": "train_only_robust_median_mad_clip3_fp16",
            "matched_symbols": int(len(mb_arr)),
            "train_span": [split["train_start"], split["train_end"]],
            "med_sha16": hashlib.sha256(med.tobytes()).hexdigest()[:16],
        }
        log(f"[{self.arm} {split['name']}] Alpha158 载入完成 ({time.time()-t0:.1f}s) VRAM={self.feat_raw.nbytes/1024**3:.2f} GiB")


def _batch_gpu_r5(
    gp: _GpuPackR5,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    """全 GPU 实时切片: 仅 SW2 先验超图 + 标准 [N, NB, F] 历史/未来序列。"""
    nodes = gp.day_nodes[day_idx]
    n_nodes = nodes.shape[0]
    anchor_bar = (day_idx + gp.base_offset) if gp.bars_per_day == 1 else (day_idx * gp.bars_per_day + gp.bars_per_day - 1)
    h_idx = anchor_bar + gp.hist_offsets
    win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_hist = win_h.float()
    else:
        x_hist, _ = TMF._normalize_window_gpu(win_h, HP5["price_clip_hi"], HP5["volume_clip_hi"])

    codes = gp.sw2_code[day_idx, nodes]
    valid_c = codes >= 0
    if valid_c.any():
        uniq_c, inv = torch.unique(codes[valid_c], sorted=True, return_inverse=True)
        beta_prior = torch.zeros((n_nodes, uniq_c.shape[0]), device=gp.device, dtype=x_hist.dtype)
        row_ids = torch.nonzero(valid_c, as_tuple=False).squeeze(-1)
        beta_prior[row_ids, inv] = 1.0
    else:
        beta_prior = torch.zeros((n_nodes, 0), device=gp.device, dtype=x_hist.dtype)

    y_std = gp.labels_std_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]

    if not need_fut:
        return x_hist, beta_prior, None, None, y_std, y_mask

    f_idx = anchor_bar + gp.fut_offsets
    win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_fut = win_f.float()
        fut_valid = (x_fut.abs().sum(dim=(1, 2)) > 0)
    else:
        x_fut, fut_valid = TMF._normalize_window_gpu(win_f, HP5["price_clip_hi"], HP5["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_std, y_mask


def _spearman_1d_gpu(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """全 GPU 截面 Spearman RankIC (零主机同步, 返回 (ic_val, is_valid_float))。"""
    p = pred[mask]
    y = target[mask]
    n = p.shape[0]
    if n < 20:
        z = pred.new_zeros(())
        return z, z
    rp = torch.empty_like(p)
    ry = torch.empty_like(y)
    idx_p = torch.argsort(p)
    idx_y = torch.argsort(y)
    ranks = torch.arange(n, device=pred.device, dtype=pred.dtype)
    rp.scatter_(0, idx_p, ranks)
    ry.scatter_(0, idx_y, ranks)
    rp = rp - rp.mean()
    ry = ry - ry.mean()
    denom = (rp.norm() * ry.norm()).clamp_min(1e-12)
    return (rp * ry).sum() / denom, pred.new_ones(())


@torch.no_grad()
def _evaluate_val(model: FactorGCLPricing, gp: _GpuPackR5, val_days: list[int]) -> dict[str, float]:
    """验证集评估: 返回 alpha 20d RankIC (早停主指标)、10d RankIC、总预测 20d RankIC 与平均 20d R²。"""
    model.eval()
    ic20_s = torch.zeros((), device=gp.device)
    ic20_n = torch.zeros((), device=gp.device)
    ic10_s = torch.zeros((), device=gp.device)
    ic10_n = torch.zeros((), device=gp.device)
    r2_20_s = torch.zeros((), device=gp.device)
    r2_20_n = torch.zeros((), device=gp.device)
    mse20_s = torch.zeros((), device=gp.device)
    mse20_n = torch.zeros((), device=gp.device)

    for d in val_days:
        if gp.day_nodes[d].shape[0] < 20:
            continue
        xh, bp, _, _, ys, ym = _batch_gpu_r5(gp, d, need_fut=False)
        ya, _, yp, yh = model.forward_infer_decomp(xh, bp)

        ic20, ok20 = _spearman_1d_gpu(ya[:, 3], ys[:, 3], ym[:, 3])
        ic20_s = ic20_s + ic20 * ok20
        ic20_n = ic20_n + ok20

        ic10, ok10 = _spearman_1d_gpu(ya[:, 2], ys[:, 2], ym[:, 2])
        ic10_s = ic10_s + ic10 * ok10
        ic10_n = ic10_n + ok10

        m20 = ym[:, 3]
        if int(m20.sum().item()) >= 20:
            r20 = ys[m20, 3]
            c20 = (yp[m20, 3] + yh[m20, 3])
            a20 = ya[m20, 3]
            sst = ((r20 - r20.mean()) ** 2).sum().clamp_min(1e-12)
            r2_20_s = r2_20_s + (1.0 - ((r20 - c20) ** 2).sum() / sst)
            r2_20_n = r2_20_n + 1.0
            mse20_s = mse20_s + ((a20 - r20) ** 2).mean()
            mse20_n = mse20_n + 1.0

    return {
        "val_alpha_ic20": float((ic20_s / ic20_n.clamp_min(1.0)).item()),
        "val_alpha_ic10": float((ic10_s / ic10_n.clamp_min(1.0)).item()),
        "val_common_r2_20": float((r2_20_s / r2_20_n.clamp_min(1.0)).item()),
        "val_alpha_mse20": float((mse20_s / mse20_n.clamp_min(1.0)).item()),
    }


def _min_valid_day(acfg: dict[str, Any], base_offset: int) -> int:
    if int(acfg["bars_per_day"]) == 1:
        need_pre = (int(acfg["seq_len_bars"]) - 1) * int(acfg["step_days"])
        return max(0, need_pre - base_offset)
    bpd = int(acfg["bars_per_day"])
    return max(0, math.ceil((int(acfg["seq_len_bars"]) - bpd) / float(bpd)))


def _max_valid_fut_day(acfg: dict[str, Any], n_days: int, base_offset: int, feat_len: int) -> int:
    if int(acfg["bars_per_day"]) == 1:
        fut_span = int(acfg["fut_len_bars"]) * int(acfg["step_days"])
        return min(n_days - 1, feat_len - 1 - fut_span - base_offset)
    bpd = int(acfg["bars_per_day"])
    fut_days = math.ceil(int(acfg["fut_len_bars"]) / float(bpd))
    return n_days - 1 - fut_days


def train_and_predict_one(
    arm: str,
    split_name: str,
    seed: int,
    base_pack: Path,
    round_dir: Path,
    device_str: str,
    mf_pack: Path | None = None,
    a158_dir: Path | None = None,
) -> Path:
    done_path = round_dir / "preds" / f"oos_{split_name}_s{seed}.done.json"
    out_pq = round_dir / "preds" / f"oos_{split_name}_s{seed}.parquet"
    if done_path.exists() and out_pq.exists():
        log(f"[{arm} {split_name} s{seed}] 已完成，跳过")
        return out_pq

    device = torch.device(device_str if torch.cuda.is_available() else "cpu")
    seed_all(seed)
    acfg = ARM_CFG[arm]
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = TMF._compute_r2_splits(base_meta["dates"], HP5["purge_gap_idx"])
    sp = splits[split_name]

    gp = _GpuPackR5(
        arm=arm,
        base_pack=base_pack,
        device=device,
        mf_pack=mf_pack,
        a158_dir=a158_dir,
        split_for_norm=sp,
    )

    min_d = _min_valid_day(acfg, gp.base_offset)
    max_fut_d = _max_valid_fut_day(acfg, gp.n_days, gp.base_offset, int(gp.feat_raw.shape[0]))
    tr_start = max(int(sp["train_start_idx"]), min_d)
    tr_end = min(int(sp["train_end_idx"]), max_fut_d)
    train_days = [d for d in range(tr_start, tr_end + 1) if gp.day_nodes[d].shape[0] >= 20]
    val_days = [d for d in range(max(int(sp["val_start_idx"]), min_d), int(sp["val_end_idx"]) + 1) if gp.day_nodes[d].shape[0] >= 20]
    test_days = [d for d in range(max(int(sp["test_start_idx"]), min_d), int(sp["test_end_idx"]) + 1) if gp.day_nodes[d].shape[0] > 0]
    log(
        f"[{arm} {split_name} s{seed}] min_d={min_d} (tr_start={gp.dates[tr_start]}), "
        f"train={len(train_days)}d, val={len(val_days)}d, test={len(test_days)}d"
    )

    cfg = FactorGCLPricingConfig(
        in_dim=int(acfg["in_dim"]),
        hidden_dim=int(acfg["hidden_dim"]),
        rnn_layers=HP5["rnn_layers"],
        num_hidden_factors=HP5["num_hidden_factors"],
        num_horizons=len(HP5["horizons"]),
        leaky_relu_slope=HP5["leaky_relu_slope"],
        rnn_dropout=HP5["rnn_dropout"],
        feat_drop=float(acfg["feat_drop"]),
        use_input_bn=bool(acfg["use_input_bn"]),
        contrastive_tau=HP5["contrastive_tau"],
        contrastive_gamma=HP5["contrastive_gamma"],
        w_r2=HP5["w_r2"],
        w_mse=HP5["w_mse"],
        w_corr=HP5["w_corr"],
    )
    model = FactorGCLPricing(cfg).to(device)
    optimizer = torch.optim.Adam(
        model.parameters(),
        lr=float(acfg["lr"]),
        betas=HP5["adam_betas"],
        weight_decay=float(acfg["weight_decay"]),
    )

    ckpt_dir = round_dir / "checkpoints" / f"{split_name}_s{seed}"
    resume = ckpt_dir / "resume.pt"
    best_pt = ckpt_dir / "best.pt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    start_ep = 0
    best_val_ic = -1e9
    best_ep = -1
    bad_epochs = 0
    history: list[dict[str, float]] = []

    if resume.exists():
        ck = torch.load(resume, map_location=device, weights_only=False)
        model.load_state_dict(ck["model"])
        optimizer.load_state_dict(ck["optimizer"])
        _restore_rng_state(ck["rng"])
        start_ep = int(ck["epoch"]) + 1
        best_val_ic = float(ck["best_val_ic"])
        best_ep = int(ck["best_epoch"])
        bad_epochs = int(ck["bad_epochs"])
        history = list(ck.get("history", []))
        log(f"[{arm} {split_name} s{seed}] 断点恢复 ep={start_ep}, best_ic20={best_val_ic:.5f}@{best_ep}")

    t_train = time.time()
    max_ep = int(acfg["max_epochs"])
    patience = int(acfg["patience"])

    for ep in range(start_ep, max_ep):
        t_ep = time.time()
        model.train()
        order = list(train_days)
        random.shuffle(order)

        tr_tot = torch.zeros((), device=device)
        tr_r2 = torch.zeros((), device=device)
        tr_mse = torch.zeros((), device=device)
        tr_cor = torch.zeros((), device=device)
        tr_cl = torch.zeros((), device=device)
        n_steps = 0

        for d in order:
            xh, bp, xf, fo, ys, ym = _batch_gpu_r5(gp, d, need_fut=True)
            assert xf is not None and fo is not None
            optimizer.zero_grad(set_to_none=True)
            ya, yp, yh, zh, zf = model.forward_train(xh, bp, xf)
            loss, l_r2, l_mse, l_cor, l_cl = compute_pricing_loss(
                ya, yp, yh, ys, ym, zh, zf, fo,
                w_r2=cfg.w_r2,
                w_mse=cfg.w_mse,
                w_corr=cfg.w_corr,
                tau=cfg.contrastive_tau,
                gamma=cfg.contrastive_gamma,
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP5["grad_clip_norm"])
            optimizer.step()

            tr_tot = tr_tot + loss.detach()
            tr_r2 = tr_r2 + l_r2.detach()
            tr_mse = tr_mse + l_mse.detach()
            tr_cor = tr_cor + l_cor.detach()
            tr_cl = tr_cl + l_cl.detach()
            n_steps += 1

        denom = max(n_steps, 1)
        val_m = _evaluate_val(model, gp, val_days)
        val_ic20 = val_m["val_alpha_ic20"]

        improved = np.isfinite(val_ic20) and (val_ic20 > best_val_ic + HP5["min_delta"])
        if improved:
            best_val_ic = val_ic20
            best_ep = ep
            bad_epochs = 0
            _atomic_torch_save({"model": model.state_dict(), "epoch": ep, "val_alpha_ic20": best_val_ic}, best_pt)
        else:
            bad_epochs += 1

        rec = {
            "epoch": ep,
            "tr_loss": round(float((tr_tot / denom).item()), 5),
            "tr_r2": round(float((tr_r2 / denom).item()), 5),
            "tr_mse": round(float((tr_mse / denom).item()), 5),
            "tr_corr": round(float((tr_cor / denom).item()), 5),
            "tr_cl": round(float((tr_cl / denom).item()), 5),
            "val_alpha_ic20": round(val_ic20, 5),
            "val_alpha_ic10": round(val_m["val_alpha_ic10"], 5),
            "val_common_r2_20": round(val_m["val_common_r2_20"], 5),
            "sec": round(time.time() - t_ep, 2),
        }
        history.append(rec)

        _atomic_torch_save(
            {
                "epoch": ep,
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "rng": _rng_state_snapshot(),
                "best_val_ic": best_val_ic,
                "best_epoch": best_ep,
                "bad_epochs": bad_epochs,
                "history": history,
            },
            resume,
        )

        if ep == 0 or improved or (ep + 1) % 5 == 0 or bad_epochs >= patience:
            log(
                f"[{arm} {split_name} s{seed}] ep={ep:03d} tr={rec['tr_loss']:.4f}"
                f"(r2={rec['tr_r2']:.4f} mse={rec['tr_mse']:.4f} cor={rec['tr_corr']:.4f} cl={rec['tr_cl']:.3f}) "
                f"val_aIC20={val_ic20:.5f} aIC10={rec['val_alpha_ic10']:.5f} cR2={rec['val_common_r2_20']:.4f} "
                f"best={best_val_ic:.5f}@{best_ep} bad={bad_epochs}/{patience}"
            )

        if bad_epochs >= patience:
            break

    assert best_pt.exists(), f"未找到 best.pt: {best_pt}"
    ck_best = torch.load(best_pt, map_location=device, weights_only=False)
    model.load_state_dict(ck_best["model"])
    model.eval()

    # 样本外推理: 同时输出 4 周期 α (主因子) 与 4 周期总预测 (归因对照)
    rows_d: list[np.ndarray] = []
    rows_s: list[np.ndarray] = []
    rows_a: list[np.ndarray] = []
    rows_t: list[np.ndarray] = []
    sym_arr = np.asarray(gp.symbols, dtype=object)

    with torch.no_grad():
        for d in test_days:
            nodes_np = np.flatnonzero(gp.member_np[d])
            if nodes_np.size == 0:
                continue
            xh, bp, _, _, _, _ = _batch_gpu_r5(gp, d, need_fut=False)
            ya, yt, _, _ = model.forward_infer_decomp(xh, bp)
            rows_d.append(np.full(nodes_np.size, gp.dates[d], dtype=object))
            rows_s.append(sym_arr[nodes_np])
            rows_a.append(ya.detach().cpu().numpy().astype(np.float32))
            rows_t.append(yt.detach().cpu().numpy().astype(np.float32))

    mat_a = np.concatenate(rows_a, axis=0)
    mat_t = np.concatenate(rows_t, axis=0)
    df_out = pd.DataFrame(
        {
            "date": np.concatenate(rows_d, axis=0),
            "symbol": np.concatenate(rows_s, axis=0),
            "alpha_1d": mat_a[:, 0],
            "alpha_5d": mat_a[:, 1],
            "alpha_10d": mat_a[:, 2],
            "alpha_20d": mat_a[:, 3],
            "pred_1d": mat_t[:, 0],
            "pred_5d": mat_t[:, 1],
            "pred_10d": mat_t[:, 2],
            "pred_20d": mat_t[:, 3],
        }
    )
    _atomic_parquet(df_out, out_pq)

    done_meta = {
        "arm": arm,
        "split": split_name,
        "seed": seed,
        "best_epoch": best_ep,
        "best_val_alpha_ic20": round(best_val_ic, 6),
        "n_rows": int(len(df_out)),
        "elapsed_sec": round(time.time() - t_train, 2),
        "norm": gp.norm,
        "out_sha256": _sha256_file(out_pq),
    }
    atomic_json(done_meta, done_path)
    resume.unlink(missing_ok=True)
    log(f"[{arm} {split_name} s{seed}] 完成 best_aIC20={best_val_ic:.5f}@{best_ep}, rows={len(df_out)}, {done_meta['elapsed_sec']}s")
    return out_pq


def _eval_ic_pair(df: pd.DataFrame, col: str, lab_mat: np.ndarray, d_map: dict[str, int], s_map: dict[str, int], h_idx: int) -> dict[str, float]:
    d_idx = df["date"].map(d_map).to_numpy(dtype=np.int64)
    s_idx = df["symbol"].map(s_map).to_numpy(dtype=np.int64)
    y = lab_mat[d_idx, s_idx, h_idx]
    p = df[col].to_numpy(dtype=np.float64)
    tmp = pd.DataFrame({"date": df["date"].to_numpy(), "p": p, "y": y})
    tmp = tmp[np.isfinite(tmp["p"]) & np.isfinite(tmp["y"])]
    p_ics, r_ics = [], []
    for _, g in tmp.groupby("date", sort=False):
        if len(g) >= 20 and g["p"].std() > 1e-12 and g["y"].std() > 1e-12:
            p_ics.append(float(g["p"].corr(g["y"], method="pearson")))
            r_ics.append(float(g["p"].corr(g["y"], method="spearman")))
    pa = np.asarray(p_ics, dtype=np.float64)
    ra = np.asarray(r_ics, dtype=np.float64)
    return {
        "pearson_ic": round(float(pa.mean()), 6) if pa.size else float("nan"),
        "pearson_icir": round(float(pa.mean() / (pa.std(ddof=1) + 1e-12)), 6) if pa.size > 1 else float("nan"),
        "rank_ic": round(float(ra.mean()), 6) if ra.size else float("nan"),
        "rank_icir": round(float(ra.mean() / (ra.std(ddof=1) + 1e-12)), 6) if ra.size > 1 else float("nan"),
        "n_days": int(pa.size),
    }


def ensemble_arm(arm: str, seeds: list[int], base_pack: Path, round_dir: Path) -> Path:
    t0 = time.time()
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = [f"y{y}" for y in range(2016, 2027)]
    cols = ["alpha_1d", "alpha_5d", "alpha_10d", "alpha_20d", "pred_1d", "pred_5d", "pred_10d", "pred_20d"]

    per_split_frames = []
    for sp in splits:
        base_df = None
        rank_acc = None
        for sd in seeds:
            pq = round_dir / "preds" / f"oos_{sp}_s{sd}.parquet"
            dn = round_dir / "preds" / f"oos_{sp}_s{sd}.done.json"
            assert pq.exists() and dn.exists(), f"缺失 {arm} {sp} s{sd}"
            df = pd.read_parquet(pq)
            ranks = df.groupby("date", sort=False)[cols].rank(pct=True).to_numpy(dtype=np.float64)
            if base_df is None:
                base_df = df[["date", "symbol"]].copy()
                rank_acc = ranks
            else:
                assert len(df) == len(base_df), f"行数不一致: {sp} s{sd}"
                rank_acc = rank_acc + ranks
        assert base_df is not None and rank_acc is not None
        rank_mean = (rank_acc / float(len(seeds))).astype(np.float32)
        for ci, c in enumerate(cols):
            base_df[c] = rank_mean[:, ci]
        per_split_frames.append(base_df)

    df_ens = pd.concat(per_split_frames, ignore_index=True)
    out_ens = round_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(df_ens, out_ens)

    lab_std = np.load(base_pack / "labels_std.npy")
    d_map = {d: i for i, d in enumerate(base_meta["dates"])}
    s_map = {s: i for i, s in enumerate(base_meta["symbols"])}
    h_names = ("1d", "5d", "10d", "20d")
    metrics: dict[str, Any] = {"alpha": {}, "pred_total": {}}
    for hi, hn in enumerate(h_names):
        metrics["alpha"][hn] = _eval_ic_pair(df_ens, f"alpha_{hn}", lab_std, d_map, s_map, hi)
        metrics["pred_total"][hn] = _eval_ic_pair(df_ens, f"pred_{hn}", lab_std, d_map, s_map, hi)

    summary = {
        "arm": arm,
        "seeds": seeds,
        "n_rows": int(len(df_ens)),
        "date_range": [str(df_ens["date"].min()), str(df_ens["date"].max())],
        "metrics": metrics,
        "out_ensemble_sha256": _sha256_file(out_ens),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    atomic_json(summary, round_dir / "metrics" / "ic_summary.json")
    a10 = metrics["alpha"]["10d"]
    a20 = metrics["alpha"]["20d"]
    log(
        f"[{arm}] 5 种子集成完成 ({len(df_ens)} 行) | "
        f"alpha10d IC={a10['pearson_ic']:.4f} rIC={a10['rank_ic']:.4f} (rICIR={a10['rank_icir']:.3f}) | "
        f"alpha20d IC={a20['pearson_ic']:.4f} rIC={a20['rank_ic']:.4f} (rICIR={a20['rank_icir']:.3f})"
    )
    return out_ens


def run_selftest(device_str: str = "cpu") -> None:
    device = torch.device(device_str if (device_str != "cpu" and torch.cuda.is_available()) else "cpu")
    seed_all(7)
    n, k = 48, 6
    bp = torch.zeros((n, k), device=device)
    for i in range(n):
        bp[i, i % k] = 1.0
    yt = torch.randn((n, 4), device=device)
    ym = torch.ones((n, 4), dtype=torch.bool, device=device)
    fo = torch.ones((n,), dtype=torch.bool, device=device)

    # 1) 测试 w5_l30_6ch (30 根) + 断点续训等价性
    xh_w = torch.randn((n, 30, 6), device=device)
    xf_w = torch.randn((n, 4, 6), device=device)
    with tempfile.TemporaryDirectory() as td:
        seed_all(7)
        cfg = FactorGCLPricingConfig(in_dim=6, hidden_dim=32, use_input_bn=True)
        m1 = FactorGCLPricing(cfg).to(device)
        o1 = torch.optim.Adam(m1.parameters(), lr=1e-3)
        for step_i in range(2):
            o1.zero_grad(set_to_none=True)
            ya, yp, yh, zh, zf = m1.forward_train(xh_w, bp, xf_w)
            loss, l_r2, l_mse, l_cor, l_cl = compute_pricing_loss(ya, yp, yh, yt, ym, zh, zf, fo)
            assert all(torch.isfinite(x) for x in (loss, l_r2, l_mse, l_cor, l_cl))
            loss.backward()
            o1.step()
            if step_i == 0:
                _atomic_torch_save({"m": m1.state_dict(), "o": o1.state_dict(), "rng": _rng_state_snapshot()}, Path(td) / "r.pt")
        m2 = FactorGCLPricing(cfg).to(device)
        o2 = torch.optim.Adam(m2.parameters(), lr=1e-3)
        sv = torch.load(Path(td) / "r.pt", map_location=device, weights_only=False)
        m2.load_state_dict(sv["m"])
        o2.load_state_dict(sv["o"])
        _restore_rng_state(sv["rng"])
        o2.zero_grad(set_to_none=True)
        ya, yp, yh, zh, zf = m2.forward_train(xh_w, bp, xf_w)
        loss, *_ = compute_pricing_loss(ya, yp, yh, yt, ym, zh, zf, fo)
        loss.backward()
        o2.step()
        diff = max(float((p1 - p2).abs().max().item()) for p1, p2 in zip(m1.parameters(), m2.parameters()))
        assert diff < 1e-6, f"resume_diff={diff}"

    # 2) 测试 m30_l480_6ch ([N, 480, 6] 直入 BN->BiGRU, Item 2 验证)
    xh_m = torch.randn((24, 480, 6), device=device)
    xf_m = torch.randn((24, 160, 6), device=device)
    bp_m = bp[:24]
    m_m30 = FactorGCLPricing(FactorGCLPricingConfig(in_dim=6, hidden_dim=32, use_input_bn=True)).to(device)
    ya, yp, yh, zh, zf = m_m30.forward_train(xh_m, bp_m, xf_m)
    loss_m, *_ = compute_pricing_loss(ya, yp, yh, yt[:24], ym[:24], zh, zf, fo[:24])
    loss_m.backward()
    assert torch.isfinite(loss_m)

    # 3) 测试 w5_l20_a158 (158 维 LayerNorm + feat_drop=0.20)
    xh_a = torch.randn((n, 20, 158), device=device)
    xf_a = torch.randn((n, 4, 158), device=device)
    m_a = FactorGCLPricing(FactorGCLPricingConfig(in_dim=158, hidden_dim=64, feat_drop=0.20, use_input_bn=False)).to(device)
    ya, yp, yh, zh, zf = m_a.forward_train(xh_a, bp, xf_a)
    loss_a, *_ = compute_pricing_loss(ya, yp, yh, yt, ym, zh, zf, fo)
    loss_a.backward()
    assert torch.isfinite(loss_a)

    # 4) 测试 GPU Spearman RankIC
    ic_v, ok_v = _spearman_1d_gpu(ya[:, 3].detach(), yt[:, 3], ym[:, 3])
    assert torch.isfinite(ic_v) and float(ok_v.item()) == 1.0
    log(f"selftest PASS (device={device}, w5_30bar + m30_480bar + a158_20bar all finite, resume_diff={diff:.2e})")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r5 BiGRU + 多周期定价损失训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-pred")
    p_tr.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_tr.add_argument("--split", required=True)
    p_tr.add_argument("--seed", type=int, required=True)
    p_tr.add_argument("--base-pack", type=Path, required=True)
    p_tr.add_argument("--mf-pack", type=Path, default=None)
    p_tr.add_argument("--a158-dir", type=Path, default=None)
    p_tr.add_argument("--round-dir", type=Path, required=True)
    p_tr.add_argument("--device", default="cuda:0")

    p_ens = sub.add_parser("ensemble")
    p_ens.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_ens.add_argument("--seeds", default="0,1,2,3,4")
    p_ens.add_argument("--base-pack", type=Path, required=True)
    p_ens.add_argument("--round-dir", type=Path, required=True)

    p_st = sub.add_parser("selftest")
    p_st.add_argument("--device", default="cpu")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest(args.device)
    elif args.cmd == "train-pred":
        train_and_predict_one(
            arm=args.arm,
            split_name=args.split,
            seed=args.seed,
            base_pack=args.base_pack,
            round_dir=args.round_dir,
            device_str=args.device,
            mf_pack=args.mf_pack,
            a158_dir=args.a158_dir,
        )
    elif args.cmd == "ensemble":
        seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
        ensemble_arm(args.arm, seeds, args.base_pack, args.round_dir)


if __name__ == "__main__":
    main()
