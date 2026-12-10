#!/usr/bin/env python3
"""FactorGCL r5: BiGRU + 标准时序直入 + 多周期定价损失 (MSE+R²+corr+InfoNCE) P14/dl-train 优化版训练器。

dl-train 工程优化项:
  1. 零步内同步: 在 _GpuPackR5.__init__ 一次性预计算每日 SW2 超图索引 (row_ids, col_ids, k) 与验证集有效掩码下标,
     训练步与验证步全程零 .item() / .any() / torch.unique / torch.nonzero 主机同步, 每轮仅同步一次写日志;
  2. 同 (arm, split) 5 种子共享常驻显存 (train-split 模式): 每个年度分片仅读盘与标准化 1 次即顺序跑完 5 种子,
     PolarFS 读盘与 158 维中位数/MAD 拟合次数降低 80% (55 次 -> 11 次);
  3. 严守 dl-train §1 精度红线: Alpha158 全程 float32 常驻 (14.1 GiB, 72 GiB 黑井卡余量 >55 GiB),
     消除 fp16 截断漂移与每步 .float() 转换开销, 并将 feature_median / feature_scale 固化进正式检查点;
  4. 内存保留 best_state + 每轮单次原子 resume.pt (含 4 类 RNG) + 训练结束单次落盘 best.pt 后立即删断点;
  5. AdamW (6ch wd=0 与 Adam 等价, Alpha158 wd=1e-4 解耦权重衰减) + 全量本地/GPU smoke 门禁支持。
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
    "w5_l60_6ch": {
        "kind": "w5_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 60,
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
    "w5_l60_a158": {
        "kind": "w5_a158",
        "in_dim": 158,
        "hidden_dim": 64,
        "seq_len_bars": 60,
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
    # 同回看窗口、同超参三频 Alpha158 套件 (严格对齐 w5_l30_6ch / d1_l60_6ch / m30_l480_6ch 回看窗口与 w5_l20_a158 超参)
    "w5_l30_a158": {
        "kind": "w5_a158",
        "in_dim": 158,
        "hidden_dim": 64,
        "seq_len_bars": 30,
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
    "d1_l60_a158": {
        "kind": "d1_a158",
        "in_dim": 158,
        "hidden_dim": 64,
        "seq_len_bars": 60,
        "fut_len_bars": 20,
        "step_days": 1,
        "bars_per_day": 1,
        "feat_drop": 0.20,
        "use_input_bn": False,
        "lr": 5e-4,
        "weight_decay": 1e-4,
        "max_epochs": 80,
        "patience": 15,
    },
    "m30_l480_a158": {
        "kind": "m30_a158",
        "in_dim": 158,
        "hidden_dim": 64,
        "seq_len_bars": 480,
        "fut_len_bars": 160,
        "step_days": 1,
        "bars_per_day": 8,
        "feat_drop": 0.20,
        "use_input_bn": False,
        "lr": 5e-4,
        "weight_decay": 1e-4,
        "max_epochs": 80,
        "patience": 15,
    },
    # 日线 60 日 6ch (基于周线 r5 模型调整, 保持 60 日回看 + 20 日未来窗, 纯聚源 GILD)
    "d1_l60_6ch": {
        "kind": "d1_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 60,
        "fut_len_bars": 20,
        "step_days": 1,
        "bars_per_day": 1,
        "feat_drop": 0.0,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 0.0,
        "max_epochs": 100,
        "patience": 20,
    },
    # Item 2: 30m 支路改为标准时序 NB=60*8=480, [N,480,6] 直入 BN->BiGRU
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


def _code_sha256() -> dict[str, str]:
    return {
        Path(__file__).name: _sha256_file(Path(__file__).resolve()),
        Path(FM5.__file__).name: _sha256_file(Path(FM5.__file__).resolve()),
        Path(FM1.__file__).name: _sha256_file(Path(FM1.__file__).resolve()),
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


def _clone_state_cpu(model: torch.nn.Module) -> dict[str, torch.Tensor]:
    return {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}


class _TimeShardedA158:
    """float32 按不重叠时间行常驻多卡 (专用于 m30_a158 116.6 GiB), 支持零主机同步连续时间窗切片。"""

    def __init__(
        self,
        shards: list[tuple[int, int, torch.Tensor]],
        compute_device: torch.device,
        total_rows: int,
    ) -> None:
        self.shards = shards  # [(lo, hi, tensor[hi-lo, S, F] on dev), ...]
        self.device = compute_device
        self.total_rows = int(total_rows)
        self.shape = (self.total_rows, int(shards[0][2].shape[1]), int(shards[0][2].shape[2]))

    def slice_window(self, start_bar: int, end_bar_excl: int, nodes: torch.Tensor) -> torch.Tensor:
        """取连续时间窗 [start_bar, end_bar_excl) 对应 nodes 的 [N, T, F] 张量 (零主机同步, 仅搬所需切片)。"""
        parts: list[torch.Tensor] = []
        for lo, hi, tensor in self.shards:
            ov_lo = max(start_bar, lo)
            ov_hi = min(end_bar_excl, hi)
            if ov_lo >= ov_hi:
                continue
            nd = nodes if tensor.device == nodes.device else nodes.to(tensor.device, non_blocking=True)
            # tensor[ov_lo-lo : ov_hi-lo] 视图零拷贝 -> index_select(1, nd) 连续切片 -> 搬主卡
            seg = tensor[ov_lo - lo : ov_hi - lo].index_select(1, nd)
            if seg.device != self.device:
                seg = seg.to(self.device)
            parts.append(seg)
        if len(parts) == 1:
            return parts[0].transpose(0, 1).contiguous()
        return torch.cat(parts, dim=0).transpose(0, 1).contiguous()

    @property
    def total_nbytes(self) -> int:
        return sum(int(t.nbytes) for _, _, t in self.shards)


class _GpuPackR5:
    """全常驻 float32 GPU 训练包 + 静态先验超图与验证掩码预计算 (零步内主机同步)。"""

    def __init__(
        self,
        arm: str,
        base_pack: Path,
        device: torch.device,
        mf_pack: Path | None = None,
        a158_dir: Path | None = None,
        split_for_norm: dict[str, Any] | None = None,
        bar_devices: list[torch.device] | None = None,
        smoke_fast_io: bool = False,
    ) -> None:
        self.arm = arm
        self.acfg = ARM_CFG[arm]
        self.kind = self.acfg["kind"]
        self.device = device
        self.bar_devices = bar_devices
        self.smoke_fast_io = bool(smoke_fast_io)
        self.feat_sharded: _TimeShardedA158 | None = None
        self.base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
        urules = self.base_meta.get("universe_rules") or {}
        assert int(urules.get("min_listing_days_calendar", 0)) >= 365, f"未满足上市满365自然日硬约束: {urules}"
        assert urules.get("exclude_st") is True and urules.get("exclude_suspended") is True, f"未满足非ST/非停牌约束: {urules}"
        assert urules.get("label_masked_to_member") is True, f"标签未按标准股票池隔离: {urules}"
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

        # 预计算每日节点下标、静态 SW2 超图坐标 (row_ids, col_ids, k) 及 20d/10d 有效标签下标 -> 训练/验证零 CUDA 同步!
        self.day_nodes: list[torch.Tensor] = []
        self.day_n_nodes: list[int] = []
        self.day_sw2_rows: list[torch.Tensor] = []
        self.day_sw2_cols: list[torch.Tensor] = []
        self.day_sw2_k: list[int] = []
        self.day_val_idx20: list[torch.Tensor] = []
        self.day_val_idx10: list[torch.Tensor] = []

        empty_l = torch.empty((0,), dtype=torch.long, device=device)
        for d in range(self.n_days):
            nodes_np = np.flatnonzero(member_np[d]).astype(np.int64)
            n_d = int(nodes_np.size)
            self.day_n_nodes.append(n_d)
            self.day_nodes.append(torch.from_numpy(nodes_np).to(device))
            if n_d == 0:
                self.day_sw2_rows.append(empty_l)
                self.day_sw2_cols.append(empty_l)
                self.day_sw2_k.append(0)
                self.day_val_idx20.append(empty_l)
                self.day_val_idx10.append(empty_l)
                continue

            c_np = sw2_np[d, nodes_np]
            r_np = np.flatnonzero(c_np >= 0).astype(np.int64)
            if r_np.size > 0:
                uniq_c, inv_np = np.unique(c_np[r_np], return_inverse=True)
                self.day_sw2_rows.append(torch.from_numpy(r_np).to(device))
                self.day_sw2_cols.append(torch.from_numpy(inv_np.astype(np.int64)).to(device))
                self.day_sw2_k.append(int(uniq_c.size))
            else:
                self.day_sw2_rows.append(empty_l)
                self.day_sw2_cols.append(empty_l)
                self.day_sw2_k.append(0)

            ok20 = np.flatnonzero(np.isfinite(lab_full[d, nodes_np, 3])).astype(np.int64)
            ok10 = np.flatnonzero(np.isfinite(lab_full[d, nodes_np, 2])).astype(np.int64)
            self.day_val_idx20.append(torch.from_numpy(ok20).to(device))
            self.day_val_idx10.append(torch.from_numpy(ok10).to(device))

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

        if self.kind == "d1_6ch":
            self.base_offset = 0
            feat_np = np.ascontiguousarray(np.load(base_pack / "feat_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
            self.feat_is_prenorm = False
            self.norm = {"type": "d1_6ch_window_relative"}
        elif self.kind == "w5_6ch":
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
        elif self.kind in ("w5_a158", "d1_a158"):
            assert a158_dir is not None and split_for_norm is not None
            self._load_and_norm_a158(a158_dir, split_for_norm)
            self.feat_is_prenorm = True
        elif self.kind == "m30_a158":
            assert a158_dir is not None and split_for_norm is not None
            self._load_and_norm_m30_a158(a158_dir, split_for_norm)
            self.feat_is_prenorm = True
        else:
            raise ValueError(f"未知 kind={self.kind}")

    def _load_and_norm_a158(self, a158_dir: Path, split: dict[str, Any]) -> None:
        """全程 float32 逐列稳健标准化 (严守 dl-train §1 精度红线, 72 GiB 卡余量 >55 GiB)。"""
        t0 = time.time()
        ameta = json.loads((a158_dir / "meta.json").read_text(encoding="utf-8"))
        a_dates: list[str] = ameta["dates"]
        a_syms: list[str] = ameta["symbols"]
        d_map = {dt: i for i, dt in enumerate(a_dates)}
        s_map = {sy: i for i, sy in enumerate(a_syms)}

        first_base_idx_in_a = d_map[self.dates[0]]
        pre_days = min(first_base_idx_in_a, 310)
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

        a158_npy = (a158_dir / "feat_bars.npy") if (a158_dir / "feat_bars.npy").exists() else (a158_dir / "feat_raw.npy")
        mm = np.load(a158_npy, mmap_mode="r")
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

        # 先检查目标 GPU 可用显存再分配全 float32 张量
        need_bytes = d_slice_len * self.n_symbols * n_feat * 4
        if self.device.type == "cuda":
            free_b, _ = torch.cuda.mem_get_info(self.device)
            assert free_b > need_bytes + 10 * 1024**3, (
                f"显存不足以 float32 常驻 Alpha158: need={need_bytes/1024**3:.2f} GiB + 10 GiB, free={free_b/1024**3:.2f} GiB"
            )

        out_fp32 = np.zeros((d_slice_len, self.n_symbols, n_feat), dtype=np.float32)
        inv_scale = (1.0 / scale).astype(np.float32)
        for i0 in range(0, d_slice_len, 256):
            i1 = min(d_slice_len, i0 + 256)
            raw = np.asarray(mm[start_a + i0 : start_a + i1, :, :], dtype=np.float32)[:, ma_arr, :]
            z = (raw - med) * inv_scale
            z = np.where(np.isfinite(z), np.clip(z, -3.0, 3.0), 0.0)
            out_fp32[i0:i1, mb_arr, :] = z

        self.feat_raw = torch.from_numpy(out_fp32).to(self.device)
        del out_fp32
        self.norm = {
            "type": "train_only_robust_median_mad_clip3_fp32",
            "matched_symbols": int(len(mb_arr)),
            "train_span": [split["train_start"], split["train_end"]],
            "feature_median": med.tolist(),
            "feature_scale": scale.tolist(),
            "med_sha16": hashlib.sha256(med.tobytes()).hexdigest()[:16],
        }
        log(f"[{self.arm} {split['name']}] Alpha158 float32 载入完成 ({time.time()-t0:.1f}s) VRAM={self.feat_raw.nbytes/1024**3:.2f} GiB")

    def _load_and_norm_m30_a158(self, a158_dir: Path, split: dict[str, Any]) -> None:
        """30 分钟 Alpha158 (108.55 GiB float32) 顺序读盘 + 多卡时间分片常驻 + GPU 原地标准化 (严守 dl-train §1 精度红线)。"""
        t0 = time.time()
        ameta = json.loads((a158_dir / "meta.json").read_text(encoding="utf-8"))
        assert ameta["dates"] == self.dates and ameta["symbols"] == self.symbols, "m30_a158 轴与 base_pack 不一致"
        assert int(ameta.get("bars_per_day", 8)) == self.bars_per_day
        self.base_offset = 0

        npy_path = a158_dir / "feat_bars.npy"
        mm = np.load(npy_path, mmap_mode="r")
        total_bars_file, n_sym, n_feat = int(mm.shape[0]), int(mm.shape[1]), int(mm.shape[2])
        assert n_sym == self.n_symbols and n_feat == int(self.acfg["in_dim"])
        data_offset = int(mm._mmap.tell()) if hasattr(mm, "_mmap") else 128
        # 用标准 numpy header 读取精确字节偏移 (避免 mmap 随机页错误)
        with open(npy_path, "rb") as fh_hdr:
            ver = np.lib.format.read_magic(fh_hdr)
            if ver == (1, 0):
                np.lib.format.read_array_header_1_0(fh_hdr)
            else:
                np.lib.format.read_array_header_2_0(fh_hdr)
            data_offset = fh_hdr.tell()
        del mm

        # 按当前分片裁剪所需最大 bar 行 (y2016 仅 ~46 GiB, y2026 为全量 108.55 GiB)
        bpd = self.bars_per_day
        fut_days = math.ceil(int(self.acfg["fut_len_bars"]) / float(bpd))
        need_max_day = min(
            self.n_days - 1,
            max(int(split["train_end_idx"]) + fut_days + 2, int(split["val_end_idx"]), int(split["test_end_idx"])),
        )
        need_bars = min(total_bars_file, (need_max_day + 1) * bpd)

        devs = list(self.bar_devices) if self.bar_devices else [self.device]
        assert devs[0] == self.device, f"bar_devices[0] 必须等于主计算卡 {self.device}, got {devs}"
        bytes_per_row = self.n_symbols * n_feat * 4
        need_bytes = need_bars * bytes_per_row

        # 按每张卡可用余量自适应分配时间行 (主计算卡预留 18 GiB 给模型/BiGRU 激活/优化器, 存储卡预留 2.5 GiB)
        if self.device.type == "cuda":
            usable: list[float] = []
            for di, dv in enumerate(devs):
                free_b, _ = torch.cuda.mem_get_info(dv)
                res_b = (18.0 if di == 0 else 2.5) * (1024 ** 3)
                u = max(0.0, float(free_b) - res_b)
                usable.append(u)
            tot_u = sum(usable)
            assert tot_u >= need_bytes, (
                f"多卡可用显存不足以 float32 常驻 {self.arm} {split['name']}: "
                f"need={need_bytes/1024**3:.2f} GiB vs usable={[round(u/1024**3,2) for u in usable]} (sum={tot_u/1024**3:.2f} GiB)"
            )
            if len(devs) == 1 or usable[0] >= need_bytes + 4.0 * (1024 ** 3):
                bounds = [(devs[0], 0, need_bars)]
            else:
                fracs = [u / tot_u for u in usable]
                bounds = []
                cur = 0
                for di, dv in enumerate(devs):
                    hi = need_bars if di == len(devs) - 1 else min(need_bars, cur + int(round(need_bars * fracs[di])))
                    if hi > cur:
                        bounds.append((dv, cur, hi))
                    cur = hi
        else:
            bounds = []
            for di, dv in enumerate(devs):
                lo = need_bars * di // len(devs)
                hi = need_bars * (di + 1) // len(devs)
                if hi > lo:
                    bounds.append((dv, lo, hi))

        # 1) 纯顺序流式读盘上卡 (零 PolarFS 随机 seek, 零 CPU numpy 运算)
        # smoke_fast_io=True 时仍分配完整 y2026 双卡显存张量以实测最坏显存峰值, 仅真实读取末端 2400 根 bar (覆训练+验证冒烟日) 避免 300s 冒烟超时
        shards: list[tuple[int, int, torch.Tensor]] = []
        chunk = 512
        host_buf = np.empty((chunk, self.n_symbols, n_feat), dtype=np.float32)
        smoke_real_lo = max(0, (int(split["train_end_idx"]) - 90) * bpd) if self.smoke_fast_io else 0
        smoke_real_hi = min(need_bars, (int(split["val_start_idx"]) + 15) * bpd) if self.smoke_fast_io else need_bars
        with open(npy_path, "rb", buffering=16 * 1024 * 1024) as fh:
            for dv, lo, hi in bounds:
                t_sh = torch.zeros((hi - lo, self.n_symbols, n_feat), dtype=torch.float32, device=dv)
                r_lo = max(lo, smoke_real_lo)
                r_hi = min(hi, smoke_real_hi)
                if r_lo < r_hi:
                    fh.seek(data_offset + r_lo * bytes_per_row)
                    for i0 in range(r_lo, r_hi, chunk):
                        i1 = min(r_hi, i0 + chunk)
                        rows_k = i1 - i0
                        view = host_buf[:rows_k]
                        n_read = fh.readinto(memoryview(view).cast("B"))
                        assert n_read == rows_k * bytes_per_row, f"顺序读盘不足: {n_read} vs {rows_k * bytes_per_row}"
                        t_sh[i0 - lo : i1 - lo].copy_(torch.from_numpy(view), non_blocking=False)
                shards.append((lo, hi, t_sh))
        del host_buf
        t_io = time.time() - t0

        # 2) 从已上卡分片直接采样训练期统计量 (仅训练期, 零未来泄漏, <0.5s)
        tr_si, tr_ei = int(split["train_start_idx"]), int(split["train_end_idx"])
        min_samp_d = max(tr_si, (smoke_real_lo + bpd - 1) // bpd) if self.smoke_fast_io else tr_si
        sample_days = np.arange(min_samp_d, tr_ei + 1, 5, dtype=np.int64)
        if sample_days.size == 0:
            sample_days = np.asarray([tr_ei], dtype=np.int64)
        tr_rows_cpu: list[np.ndarray] = []
        for d in sample_days:
            act_m = self.member_np[d]
            if not act_m.any():
                continue
            nd_np = np.flatnonzero(act_m).astype(np.int64)
            for slot in (0, bpd - 1):
                bar_i = int(d * bpd + slot)
                for lo, hi, t_sh in shards:
                    if lo <= bar_i < hi:
                        nd_t = torch.from_numpy(nd_np).to(t_sh.device)
                        tr_rows_cpu.append(t_sh[bar_i - lo].index_select(0, nd_t).cpu().numpy())
                        break
        tr_cat = np.concatenate(tr_rows_cpu, axis=0)
        med = np.zeros(n_feat, dtype=np.float32)
        scale = np.ones(n_feat, dtype=np.float32)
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
        del tr_rows_cpu, tr_cat

        # 3) 全 GPU 原地标准化 (0.3s, 零额外显存, 纯 float32)
        inv_scale = (1.0 / scale).astype(np.float32)
        for lo, hi, t_sh in shards:
            dv = t_sh.device
            med_g = torch.from_numpy(med).to(dv)
            inv_g = torch.from_numpy(inv_scale).to(dv)
            n_r = t_sh.shape[0]
            for i0 in range(0, n_r, 512):
                seg = t_sh[i0 : min(n_r, i0 + 512)]
                seg.sub_(med_g).mul_(inv_g).clamp_(-3.0, 3.0)
                torch.nan_to_num(seg, nan=0.0, posinf=0.0, neginf=0.0, out=seg)
            if dv.type == "cuda":
                torch.cuda.synchronize(dv)

        self.feat_sharded = _TimeShardedA158(shards, self.device, need_bars)
        self.feat_raw = self.feat_sharded  # type: ignore[assignment]
        shard_desc = [{"device": str(t.device), "rows": [lo, hi], "gib": round(t.nbytes / 1024**3, 2)} for lo, hi, t in shards]
        self.norm = {
            "type": "train_only_robust_median_mad_clip3_fp32_sharded",
            "matched_symbols": int(self.n_symbols),
            "need_bars": int(need_bars),
            "shards": shard_desc,
            "train_span": [split["train_start"], split["train_end"]],
            "feature_median": med.tolist(),
            "feature_scale": scale.tolist(),
            "med_sha16": hashlib.sha256(med.tobytes()).hexdigest()[:16],
        }
        log(f"[{self.arm} {split['name']}] m30 Alpha158 float32 分片载入完成 (io={t_io:.1f}s, total={time.time()-t0:.1f}s) shards={shard_desc}")


def _batch_gpu(
    gp: _GpuPackR5,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    """全 GPU 零主机同步实时切片 (使用预计算 SW2 超图坐标)。"""
    nodes = gp.day_nodes[day_idx]
    n_nodes = gp.day_n_nodes[day_idx]
    anchor_bar = (day_idx + gp.base_offset) if gp.bars_per_day == 1 else (day_idx * gp.bars_per_day + gp.bars_per_day - 1)
    if gp.feat_sharded is not None:
        seq_l = int(gp.acfg["seq_len_bars"])
        win_h = gp.feat_sharded.slice_window(anchor_bar - seq_l + 1, anchor_bar + 1, nodes)
    else:
        h_idx = anchor_bar + gp.hist_offsets
        win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_hist = win_h
    else:
        x_hist, _ = TMF._normalize_window_gpu(win_h, HP5["price_clip_hi"], HP5["volume_clip_hi"])

    k_sw2 = gp.day_sw2_k[day_idx]
    beta_prior = torch.zeros((n_nodes, k_sw2), device=gp.device, dtype=x_hist.dtype)
    if k_sw2 > 0:
        beta_prior[gp.day_sw2_rows[day_idx], gp.day_sw2_cols[day_idx]] = 1.0

    y_std = gp.labels_std_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]

    if not need_fut:
        return x_hist, beta_prior, None, None, y_std, y_mask

    if gp.feat_sharded is not None:
        fut_l = int(gp.acfg["fut_len_bars"])
        win_f = gp.feat_sharded.slice_window(anchor_bar + 1, anchor_bar + fut_l + 1, nodes)
    else:
        f_idx = anchor_bar + gp.fut_offsets
        win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_fut = win_f
        fut_valid = (x_fut.abs().sum(dim=(1, 2)) > 0)
    else:
        x_fut, fut_valid = TMF._normalize_window_gpu(win_f, HP5["price_clip_hi"], HP5["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_std, y_mask


def _spearman_indexed_gpu(pred: torch.Tensor, target: torch.Tensor, idx: torch.Tensor) -> torch.Tensor:
    """基于预计算有效下标的零同步 GPU Spearman RankIC。"""
    p = pred.index_select(0, idx)
    y = target.index_select(0, idx)
    n = p.shape[0]
    rp = torch.empty_like(p)
    ry = torch.empty_like(y)
    ranks = torch.arange(n, device=pred.device, dtype=pred.dtype)
    rp.scatter_(0, torch.argsort(p), ranks)
    ry.scatter_(0, torch.argsort(y), ranks)
    rp = rp - rp.mean()
    ry = ry - ry.mean()
    return (rp * ry).sum() / (rp.norm() * ry.norm()).clamp_min(1e-12)


@torch.no_grad()
def _evaluate_val(model: FactorGCLPricing, gp: _GpuPackR5, val_days: list[int]) -> dict[str, float]:
    """零步内同步验证集评估: 仅在末尾同步 1 次到主机。"""
    model.eval()
    ic20_s = torch.zeros((), device=gp.device)
    ic20_n = 0
    ic10_s = torch.zeros((), device=gp.device)
    ic10_n = 0
    r2_20_s = torch.zeros((), device=gp.device)

    for d in val_days:
        if gp.day_n_nodes[d] < 20:
            continue
        xh, bp, _, _, ys, _ = _batch_gpu(gp, d, need_fut=False)
        ya, _, yp, yh = model.forward_infer_decomp(xh, bp)

        idx20 = gp.day_val_idx20[d]
        if idx20.shape[0] >= 20:
            ic20_s = ic20_s + _spearman_indexed_gpu(ya[:, 3], ys[:, 3], idx20)
            r20 = ys[:, 3].index_select(0, idx20)
            c20 = (yp[:, 3] + yh[:, 3]).index_select(0, idx20)
            sst = ((r20 - r20.mean()) ** 2).sum().clamp_min(1e-12)
            r2_20_s = r2_20_s + (1.0 - ((r20 - c20) ** 2).sum() / sst)
            ic20_n += 1

        idx10 = gp.day_val_idx10[d]
        if idx10.shape[0] >= 20:
            ic10_s = ic10_s + _spearman_indexed_gpu(ya[:, 2], ys[:, 2], idx10)
            ic10_n += 1

    metrics_cpu = torch.stack([
        ic20_s / float(max(ic20_n, 1)),
        ic10_s / float(max(ic10_n, 1)),
        r2_20_s / float(max(ic20_n, 1)),
    ]).cpu()
    return {
        "val_alpha_ic20": float(metrics_cpu[0]),
        "val_alpha_ic10": float(metrics_cpu[1]),
        "val_common_r2_20": float(metrics_cpu[2]),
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


def fit_with_resume(
    gp: _GpuPackR5,
    arm: str,
    split_name: str,
    seed: int,
    sp: dict[str, Any],
    round_dir: Path,
) -> Path:
    """在已常驻显存的 _GpuPackR5 上完成单种子全流程训练 + 原子断点续训 + 样本外推理。"""
    done_path = round_dir / "preds" / f"oos_{split_name}_s{seed}.done.json"
    out_pq = round_dir / "preds" / f"oos_{split_name}_s{seed}.parquet"
    if done_path.exists() and out_pq.exists():
        log(f"[{arm} {split_name} s{seed}] 已完成，跳过")
        return out_pq

    device = gp.device
    seed_all(seed)
    acfg = ARM_CFG[arm]

    min_d = _min_valid_day(acfg, gp.base_offset)
    max_fut_d = _max_valid_fut_day(acfg, gp.n_days, gp.base_offset, int(gp.feat_raw.shape[0]))
    tr_start = max(int(sp["train_start_idx"]), min_d)
    tr_end = min(int(sp["train_end_idx"]), max_fut_d)
    train_days = [d for d in range(tr_start, tr_end + 1) if gp.day_n_nodes[d] >= 20]
    val_days = [d for d in range(max(int(sp["val_start_idx"]), min_d), int(sp["val_end_idx"]) + 1) if gp.day_n_nodes[d] >= 20]
    test_days = [d for d in range(max(int(sp["test_start_idx"]), min_d), int(sp["test_end_idx"]) + 1) if gp.day_n_nodes[d] > 0]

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
    optimizer = torch.optim.AdamW(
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
    best_state: dict[str, torch.Tensor] | None = None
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
        best_state = ck.get("best_state")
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

        acc_gpu = torch.zeros((5,), device=device)  # [tot, r2, mse, corr, cl]
        n_steps = 0
        for d in order:
            xh, bp, xf, fo, ys, ym = _batch_gpu(gp, d, need_fut=True)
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
            acc_gpu = acc_gpu + torch.stack([loss.detach(), l_r2.detach(), l_mse.detach(), l_cor.detach(), l_cl.detach()])
            n_steps += 1

        # 每轮仅 1 次主机同步
        tr_vals = (acc_gpu / max(n_steps, 1)).cpu().tolist()
        val_m = _evaluate_val(model, gp, val_days)
        val_ic20 = val_m["val_alpha_ic20"]

        improved = math.isfinite(val_ic20) and (val_ic20 > best_val_ic + HP5["min_delta"])
        if improved or best_state is None:
            if improved:
                best_val_ic = val_ic20
                best_ep = ep
                bad_epochs = 0
            best_state = _clone_state_cpu(model)
        else:
            bad_epochs += 1

        rec = {
            "epoch": ep,
            "tr_loss": round(tr_vals[0], 5),
            "tr_r2": round(tr_vals[1], 5),
            "tr_mse": round(tr_vals[2], 5),
            "tr_corr": round(tr_vals[3], 5),
            "tr_cl": round(tr_vals[4], 5),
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
                "best_state": best_state,
                "history": history,
            },
            resume,
        )

        if ep == 0 or improved or (ep + 1) % 5 == 0 or bad_epochs >= patience:
            log(
                f"[{arm} {split_name} s{seed}] ep={ep:03d} ({rec['sec']:.1f}s) "
                f"tr={rec['tr_loss']:.4f}(r2={rec['tr_r2']:.4f} mse={rec['tr_mse']:.4f} cor={rec['tr_corr']:.4f} cl={rec['tr_cl']:.3f}) "
                f"val_aIC20={val_ic20:.5f} aIC10={rec['val_alpha_ic10']:.5f} cR2={rec['val_common_r2_20']:.4f} "
                f"best={best_val_ic:.5f}@{best_ep} bad={bad_epochs}/{patience}"
            )

        if bad_epochs >= patience:
            break

    assert best_state is not None
    # 训练结束单次落盘正式检查点 (含固化 norm 统计量、代码哈希与完整训练历史)
    _atomic_torch_save(
        {
            "arm": arm,
            "split": split_name,
            "seed": seed,
            "best_epoch": best_ep,
            "best_val_alpha_ic20": best_val_ic,
            "model": best_state,
            "norm": gp.norm,
            "code_sha256": _code_sha256(),
            "history": history,
        },
        best_pt,
    )
    model.load_state_dict({k: v.to(device) for k, v in best_state.items()})
    model.eval()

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
            xh, bp, _, _, _, _ = _batch_gpu(gp, d, need_fut=False)
            ya, yt, _, _ = model.forward_infer_decomp(xh, bp)
            rows_d.append(np.full(nodes_np.size, gp.dates[d], dtype=object))
            rows_s.append(sym_arr[nodes_np])
            rows_a.append(ya.detach().cpu().numpy().astype(np.float32))
            rows_t.append(yt.detach().cpu().numpy().astype(np.float32))

    mat_a = np.concatenate(rows_a, axis=0)
    mat_t = np.concatenate(rows_t, axis=0)
    assert np.isfinite(mat_a).all() and np.isfinite(mat_t).all(), f"推理输出含非有限值: {arm} {split_name} s{seed}"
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
        "norm_type": gp.norm.get("type"),
        "out_sha256": _sha256_file(out_pq),
        "best_pt_sha256": _sha256_file(best_pt),
    }
    atomic_json(done_meta, done_path)
    resume.unlink(missing_ok=True)
    log(f"[{arm} {split_name} s{seed}] 完成 best_aIC20={best_val_ic:.5f}@{best_ep}, rows={len(df_out)}, {done_meta['elapsed_sec']}s")
    return out_pq


def _parse_bar_devices(bar_devices_str: str | None, device: torch.device) -> list[torch.device] | None:
    if not bar_devices_str:
        return None
    if device.type != "cuda":
        return [device for _ in bar_devices_str.split(",") if _.strip()]
    return [torch.device(tok.strip()) for tok in bar_devices_str.split(",") if tok.strip()]


def train_split_seeds(
    arm: str,
    split_name: str,
    seeds: list[int],
    base_pack: Path,
    round_dir: Path,
    device_str: str,
    mf_pack: Path | None = None,
    a158_dir: Path | None = None,
    bar_devices_str: str | None = None,
) -> None:
    """加载 1 次 _GpuPackR5 常驻显存，顺序跑完该 (arm, split) 的全部未完成种子。"""
    pending = [
        sd for sd in seeds
        if not ((round_dir / "preds" / f"oos_{split_name}_s{sd}.done.json").exists()
                and (round_dir / "preds" / f"oos_{split_name}_s{sd}.parquet").exists())
    ]
    if not pending:
        log(f"[{arm} {split_name}] 全 {len(seeds)} 种子均已完成，跳过")
        return

    device = torch.device(device_str if torch.cuda.is_available() else "cpu")
    bar_devs = _parse_bar_devices(bar_devices_str, device)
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
        bar_devices=bar_devs,
    )
    for sd in pending:
        fit_with_resume(gp, arm, split_name, sd, sp, round_dir)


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


def run_real_smoke(
    base_pack: Path,
    arms: list[str],
    w5_pack: Path | None = None,
    m30_pack: Path | None = None,
    a158_dir: Path | None = None,
    device_str: str = "cuda:0",
    bar_devices_str: str | None = None,
    d1_a158_dir: Path | None = None,
    w5_a158_dir: Path | None = None,
) -> None:
    """AQH_GPU_JOB_KIND=smoke 专用真实数据冒烟: 验证各臂真实读包、前/反向有限值、实测峰值显存与吞吐。"""
    device = torch.device(device_str if torch.cuda.is_available() else "cpu")
    bar_devs = _parse_bar_devices(bar_devices_str, device)
    run_selftest(str(device))
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    all_splits = TMF._compute_r2_splits(base_meta["dates"], HP5["purge_gap_idx"])

    for arm in arms:
        t0 = time.time()
        acfg = ARM_CFG[arm]
        kind = acfg["kind"]
        # m30_a158 用最大年度分片 y2026 (全量 33512 bars & 最大截面 ~5000 股) 做最坏显存压力冒烟!
        sp_key = "y2026"
        sp = all_splits[sp_key]
        if device.type == "cuda":
            for dv in (bar_devs or [device]):
                torch.cuda.reset_peak_memory_stats(dv)
        mf_p = w5_pack if kind == "w5_6ch" else (m30_pack if kind == "m30_6ch" else None)
        gp = _GpuPackR5(
            arm=arm,
            base_pack=base_pack,
            device=device,
            mf_pack=mf_p,
            a158_dir=(d1_a158_dir or a158_dir) if kind == "d1_a158" else ((w5_a158_dir or a158_dir) if kind == "w5_a158" else (a158_dir if kind == "m30_a158" else None)),
            split_for_norm=sp,
            bar_devices=bar_devs if kind == "m30_a158" else None,
            smoke_fast_io=(kind == "m30_a158"),
        )
        cfg = FactorGCLPricingConfig(
            in_dim=int(acfg["in_dim"]),
            hidden_dim=int(acfg["hidden_dim"]),
            feat_drop=float(acfg["feat_drop"]),
            use_input_bn=bool(acfg["use_input_bn"]),
        )
        model = FactorGCLPricing(cfg).to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=float(acfg["lr"]), weight_decay=float(acfg["weight_decay"]))
        # 对 y2026 挑近末期最大截面日跑 10 步, 精准测真实最大峰值显存
        if sp_key == "y2026":
            d0 = max(int(sp["train_end_idx"]) - 15, _min_valid_day(acfg, gp.base_offset))
        else:
            d0 = max(int(sp["train_start_idx"]), _min_valid_day(acfg, gp.base_offset)) + 5
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        t_step = time.time()
        last_loss = None
        for k in range(10):
            xh, bp, xf, fo, ys, ym = _batch_gpu(gp, d0 + k, need_fut=True)
            assert xf is not None and fo is not None
            opt.zero_grad(set_to_none=True)
            ya, yp, yh, zh, zf = model.forward_train(xh, bp, xf)
            loss, l_r2, l_mse, l_cor, l_cl = compute_pricing_loss(ya, yp, yh, ys, ym, zh, zf, fo)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), float(HP5["grad_clip_norm"]))
            opt.step()
            last_loss = (loss, l_r2, l_mse, l_cor, l_cl)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        ms_per_day = (time.time() - t_step) * 100.0  # 10 steps -> ms/day
        assert last_loss is not None and all(torch.isfinite(x) for x in last_loss)
        val_m = _evaluate_val(model, gp, [int(sp["val_start_idx"]) + k for k in range(5)])
        assert math.isfinite(val_m["val_alpha_ic20"])
        if device.type == "cuda":
            peaks = {str(dv): round(torch.cuda.max_memory_allocated(dv) / (1024 ** 2), 0) for dv in (bar_devs or [device])}
        else:
            peaks = {}
        log(
            f"[REAL-SMOKE PASS] {arm} ({sp_key}): x_hist={tuple(xh.shape)} beta_prior={tuple(bp.shape)} "
            f"loss={float(last_loss[0].item()):.4f} peak_vram_mib={peaks} "
            f"step={ms_per_day:.1f} ms/day ({time.time()-t0:.1f}s)"
        )
        del gp, model, opt
        if device.type == "cuda":
            torch.cuda.empty_cache()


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

    xh_w = torch.randn((n, 30, 6), device=device)
    xf_w = torch.randn((n, 4, 6), device=device)
    with tempfile.TemporaryDirectory() as td:
        seed_all(7)
        cfg = FactorGCLPricingConfig(in_dim=6, hidden_dim=32, use_input_bn=True)
        m1 = FactorGCLPricing(cfg).to(device)
        o1 = torch.optim.AdamW(m1.parameters(), lr=1e-3, weight_decay=0.0)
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
        o2 = torch.optim.AdamW(m2.parameters(), lr=1e-3, weight_decay=0.0)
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

    # 验证 m30_l480_6ch ([N, 480, 6] 直入 BN->BiGRU, Item 2)
    xh_m = torch.randn((24, 480, 6), device=device)
    xf_m = torch.randn((24, 160, 6), device=device)
    m_m30 = FactorGCLPricing(FactorGCLPricingConfig(in_dim=6, hidden_dim=32, use_input_bn=True)).to(device)
    ya, yp, yh, zh, zf = m_m30.forward_train(xh_m, bp[:24], xf_m)
    loss_m, *_ = compute_pricing_loss(ya, yp, yh, yt[:24], ym[:24], zh, zf, fo[:24])
    loss_m.backward()
    assert torch.isfinite(loss_m)

    # 验证 w5_l20_a158 (158 维 LayerNorm + feat_drop=0.20)
    xh_a = torch.randn((n, 20, 158), device=device)
    xf_a = torch.randn((n, 4, 158), device=device)
    m_a = FactorGCLPricing(FactorGCLPricingConfig(in_dim=158, hidden_dim=64, feat_drop=0.20, use_input_bn=False)).to(device)
    ya, yp, yh, zh, zf = m_a.forward_train(xh_a, bp, xf_a)
    loss_a, *_ = compute_pricing_loss(ya, yp, yh, yt, ym, zh, zf, fo)
    loss_a.backward()
    assert torch.isfinite(loss_a)

    # 验证 _TimeShardedA158 跨片连续切片与单张量严格零误差等价
    full_t = torch.randn((120, 32, 158), device=device, dtype=torch.float32)
    sh = _TimeShardedA158([(0, 50, full_t[:50].clone()), (50, 120, full_t[50:].clone())], device, 120)
    nd_test = torch.tensor([0, 3, 7, 15, 28, 31], device=device, dtype=torch.long)
    for lo_s, hi_s in ((5, 45), (30, 80), (60, 110)):
        got = sh.slice_window(lo_s, hi_s, nd_test)
        ref = full_t[lo_s:hi_s].index_select(1, nd_test).transpose(0, 1).contiguous()
        assert float((got - ref).abs().max().item()) == 0.0, f"shard mismatch on [{lo_s},{hi_s})"

    # 验证预计算下标 GPU Spearman RankIC
    idx_all = torch.arange(n, device=device, dtype=torch.long)
    ic_v = _spearman_indexed_gpu(ya[:, 3].detach(), yt[:, 3], idx_all)
    assert torch.isfinite(ic_v)
    log(f"selftest PASS (device={device}, w5_30bar + m30_480bar + a158 + 2-shard exact=0.0, resume_diff={diff:.2e})")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r5 BiGRU + 多周期定价损失训练器 (dl-train 优化版)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-split")
    p_tr.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_tr.add_argument("--split", required=True)
    p_tr.add_argument("--seeds", default="0,1,2,3,4")
    p_tr.add_argument("--base-pack", type=Path, required=True)
    p_tr.add_argument("--mf-pack", type=Path, default=None)
    p_tr.add_argument("--a158-dir", type=Path, default=None)
    p_tr.add_argument("--round-dir", type=Path, required=True)
    p_tr.add_argument("--device", default="cuda:0")
    p_tr.add_argument("--bar-devices", default=None, help="m30_a158 多卡时间分片设备列表, 如 cuda:0,cuda:1")

    p_ens = sub.add_parser("ensemble")
    p_ens.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_ens.add_argument("--seeds", default="0,1,2,3,4")
    p_ens.add_argument("--base-pack", type=Path, required=True)
    p_ens.add_argument("--round-dir", type=Path, required=True)

    p_sm = sub.add_parser("real-smoke")
    p_sm.add_argument("--arms", default="w5_l20_6ch,w5_l30_6ch,w5_l20_a158")
    p_sm.add_argument("--base-pack", type=Path, required=True)
    p_sm.add_argument("--w5-pack", type=Path, default=None)
    p_sm.add_argument("--m30-pack", type=Path, default=None)
    p_sm.add_argument("--a158-dir", type=Path, default=None)
    p_sm.add_argument("--d1-a158-dir", type=Path, default=None)
    p_sm.add_argument("--w5-a158-dir", type=Path, default=None)
    p_sm.add_argument("--device", default="cuda:0")
    p_sm.add_argument("--bar-devices", default=None)

    p_st = sub.add_parser("selftest")
    p_st.add_argument("--device", default="cpu")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest(args.device)
    elif args.cmd == "real-smoke":
        sm_arms = [a.strip() for a in args.arms.split(",") if a.strip()]
        run_real_smoke(args.base_pack, sm_arms, args.w5_pack, args.m30_pack, args.a158_dir, args.device, args.bar_devices, args.d1_a158_dir, args.w5_a158_dir)
    elif args.cmd == "train-split":
        seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
        train_split_seeds(
            arm=args.arm,
            split_name=args.split,
            seeds=seeds,
            base_pack=args.base_pack,
            round_dir=args.round_dir,
            device_str=args.device,
            mf_pack=args.mf_pack,
            a158_dir=args.a158_dir,
            bar_devices_str=args.bar_devices,
        )
    elif args.cmd == "ensemble":
        seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
        ensemble_arm(args.arm, seeds, args.base_pack, args.round_dir)


if __name__ == "__main__":
    main()
