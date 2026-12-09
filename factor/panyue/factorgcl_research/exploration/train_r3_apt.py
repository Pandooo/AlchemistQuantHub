#!/usr/bin/env python3
"""FactorGCL r3 资产定价理论 (APT) 升级训练/推理/集成/自测脚本 (P14 完备)。

支持三种受控研究臂 (全部严格 2016–2026 每年冷启动 × 0–4 五种子):
  - w5_apt  : 6 维原始量价滑动周线 (20 根=100日) + APT 四项升级 (精确行业正交/隐因子 L_orth/去1日噪声/行业内特质监督)
  - d1_apt  : 6 维原始量价日线 (60 根=60日) + 同套 APT 四项升级 (验证结构修正能否挽救日线)
  - w5_a158 : 158 维周线 Alpha158 截面特征 (IPCA 条件资产定价工具变量, 复用于 PRISM-VQ r8_bars/mainmix_allA_w5_ext) + 同套 APT 升级

每次推理同时落盘三路 APT 分解列:
  - pred_5d / pred_10d / pred_20d         : 完整预测 y_total = y_prior + y_hidden + y_alpha
  - ex_prior_5d / ex_prior_10d / ex_prior_20d : 剔除先验行业项 y_hidden + y_alpha
  - alpha_5d / alpha_10d / alpha_20d      : 纯行业内特质项 y_alpha

严格满足 P14 与 dl-train 12 项规范 (GPU 全常驻、全显存实时切片、逐轮原子断点含 RNG、关闭 TF32 严守 FP32、完成标志最后写)。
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
import factor_r3_apt as FMA  # noqa: E402
from factor_r3_apt import (  # noqa: E402
    FactorGCLAPT,
    FactorGCLAPTConfig,
    compute_apt_loss,
)

PROJECT = Path(__file__).resolve().parents[1]

ARM_CFG: dict[str, dict[str, Any]] = {
    "w5_apt": {
        "kind": "w5_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 20,
        "fut_len_bars": 4,
        "step_days": 5,
        "feat_drop": 0.10,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 1e-4,
        "max_epochs": 100,
        "patience": 20,
    },
    "d1_apt": {
        "kind": "d1_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 60,
        "fut_len_bars": 20,
        "step_days": 1,
        "feat_drop": 0.10,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 1e-4,
        "max_epochs": 100,
        "patience": 20,
    },
    "w5_a158": {
        "kind": "w5_a158",
        "in_dim": 158,
        "hidden_dim": 64,
        "seq_len_bars": 20,
        "fut_len_bars": 4,
        "step_days": 5,
        "feat_drop": 0.20,
        "use_input_bn": False,
        "lr": 5e-4,
        "weight_decay": 1e-4,
        "max_epochs": 80,
        "patience": 15,
    },
}

HP_COMMON: dict[str, Any] = {
    "rnn_layers": 2,
    "num_hidden_factors": 32,
    "horizons": (5, 10, 20),       # 剔除 1d 微观噪声
    "horizon_cols": (1, 2, 3),     # 对应 labels_std.npy 的列下标
    "leaky_relu_slope": 0.01,
    "rnn_dropout": 0.0,
    "contrastive_tau": 0.1,
    "contrastive_gamma": 0.1,
    "orth_lambda": 0.10,
    "alpha_ind_lambda": 0.50,
    "adam_betas": (0.9, 0.999),
    "min_delta": 0.0,
    "grad_clip_norm": 1.0,
    "price_clip_hi": 10.0,
    "volume_clip_hi": 20.0,
    "purge_gap_idx": 22,
}


def log(msg: str) -> None:
    print(f"[factorgcl-r3 {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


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
    files = (Path(__file__).resolve(), Path(FMA.__file__).resolve(), Path(FM1.__file__).resolve())
    return {p.name: _sha256_file(p) for p in files}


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


def _compute_r2_splits(dates: list[str], purge_gap_idx: int = HP_COMMON["purge_gap_idx"]) -> dict[str, dict[str, Any]]:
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
        assert va_si - tr_ei >= purge_gap_idx and te_si - va_ei >= purge_gap_idx
        assert tr_ei + 21 < va_si and va_ei + 21 < te_si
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


def compute_sw2_ind_rank_labels(
    labels_std: np.ndarray,
    sw2_code: np.ndarray,
    member: np.ndarray,
    horizon_cols: tuple[int, ...] = HP_COMMON["horizon_cols"],
    min_group_size: int = 5,
) -> np.ndarray:
    """构建逐日申万二级行业内截面去均值排序标签 [D, S, 3] (单位方差 ~ [-1.732, +1.732], 零跨日泄露)。"""
    d_len, s_len, _ = labels_std.shape
    h_len = len(horizon_cols)
    out = np.full((d_len, s_len, h_len), np.nan, dtype=np.float32)
    scale = math.sqrt(12.0)

    for d in range(d_len):
        act = member[d]
        if not act.any():
            continue
        act_idx = np.flatnonzero(act)
        codes = sw2_code[d, act_idx]
        for hi, hc in enumerate(horizon_cols):
            y = labels_std[d, act_idx, hc]
            ok = np.isfinite(y)
            n_ok = int(ok.sum())
            if n_ok < 10:
                continue
            ok_pos = act_idx[ok]
            yv = y[ok].astype(np.float64)
            cv = codes[ok]
            mkt_mean = float(yv.mean())
            resid = yv - mkt_mean
            # 按申万二级行业去均值 (样本数 >= min_group_size)
            uniq_c, inv, cnts = np.unique(cv, return_inverse=True, return_counts=True)
            sums = np.bincount(inv, weights=yv)
            means = sums / np.maximum(cnts, 1)
            use_ind = (uniq_c >= 0) & (cnts >= min_group_size)
            ind_m = np.where(use_ind[inv], means[inv], mkt_mean)
            resid = yv - ind_m

            # 平均秩映射到单位方差均匀分布 (rank_pct - 0.5) * sqrt(12)
            order = np.argsort(resid, kind="mergesort")
            ranks = np.empty(n_ok, dtype=np.float64)
            ranks[order] = (np.arange(n_ok, dtype=np.float64) + 0.5) / float(n_ok)
            out[d, ok_pos, hi] = ((ranks - 0.5) * scale).astype(np.float32)
    return out


# ---------------------------------------------------------------------------
# GPU 常驻训练包 (支持 6 维 w5/d1 与 158 维周线 Alpha158)
# ---------------------------------------------------------------------------
class _GpuPackAPT:
    """将输入面板、三周期原始与行业内标签、可投掩码与 SW2 行业常驻 GPU (零磁盘回读)。"""

    def __init__(
        self,
        arm: str,
        base_pack: Path,
        device: torch.device,
        mf_pack: Path | None = None,
        a158_dir: Path | None = None,
        split_for_norm: dict[str, Any] | None = None,
    ) -> None:
        assert arm in ARM_CFG, f"未知 arm={arm}"
        self.arm = arm
        self.acfg = ARM_CFG[arm]
        self.kind = self.acfg["kind"]
        self.device = device
        self.base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
        self.dates: list[str] = self.base_meta["dates"]
        self.symbols: list[str] = self.base_meta["symbols"]
        self.n_days = len(self.dates)
        self.n_symbols = len(self.symbols)

        lab_full = np.ascontiguousarray(np.load(base_pack / "labels_std.npy"), dtype=np.float32)
        member_np = np.ascontiguousarray(np.load(base_pack / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(base_pack / "sw2_code.npy"), dtype=np.int64)

        hcols = HP_COMMON["horizon_cols"]
        lab_raw_3h = np.ascontiguousarray(lab_full[:, :, hcols], dtype=np.float32)
        lab_ind_3h = compute_sw2_ind_rank_labels(lab_full, sw2_np, member_np, horizon_cols=hcols)

        self.member_np = member_np
        self.sw2_np = sw2_np
        self.labels_raw_np = lab_raw_3h
        self.labels_ind_np = lab_ind_3h

        self.labels_raw = torch.from_numpy(lab_raw_3h).to(device)
        self.labels_ind = torch.from_numpy(lab_ind_3h).to(device)
        self.labels_mask = torch.isfinite(self.labels_raw) & torch.isfinite(self.labels_ind)
        self.labels_raw_safe = torch.where(self.labels_mask, self.labels_raw, torch.zeros_like(self.labels_raw))
        self.labels_ind_safe = torch.where(self.labels_mask, self.labels_ind, torch.zeros_like(self.labels_ind))
        self.sw2_code = torch.from_numpy(sw2_np).to(device)
        self.day_nodes: list[torch.Tensor] = [
            torch.from_numpy(np.flatnonzero(member_np[d]).astype(np.int64)).to(device)
            for d in range(self.n_days)
        ]

        step = int(self.acfg["step_days"])
        seq_l = int(self.acfg["seq_len_bars"])
        fut_l = int(self.acfg["fut_len_bars"])
        self.hist_offsets = torch.arange(-(seq_l - 1) * step, 1, step, device=device, dtype=torch.long)
        self.fut_offsets = torch.arange(step, fut_l * step + 1, step, device=device, dtype=torch.long)

        self.norm_stats: dict[str, Any] = {}
        self.base_pack_sha256 = _sha256_file(base_pack / "meta.json")
        self.pack_sha256 = self.base_pack_sha256

        if self.kind == "d1_6ch":
            self.base_offset = 0
            feat_np = np.ascontiguousarray(np.load(base_pack / "feat_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
            self.feat_is_prenorm = False
        elif self.kind == "w5_6ch":
            assert mf_pack is not None, "w5_apt 必须提供 --mf-pack"
            mf_meta = json.loads((mf_pack / "meta.json").read_text(encoding="utf-8"))
            assert mf_meta["dates"] == self.dates and mf_meta["symbols"] == self.symbols
            self.base_offset = int(mf_meta.get("base_offset", 0))
            self.pack_sha256 = _sha256_file(mf_pack / "meta.json")
            feat_np = np.ascontiguousarray(np.load(mf_pack / "feat_w5_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
            self.feat_is_prenorm = False
        elif self.kind == "w5_a158":
            assert a158_dir is not None, "w5_a158 必须提供 --a158-dir"
            assert split_for_norm is not None, "w5_a158 必须提供 split 用于严格训练期稳健标准化 (防泄露)"
            self.pack_sha256 = _sha256_file(a158_dir / "meta.json")
            self._load_and_norm_a158(a158_dir, split_for_norm)
            self.feat_is_prenorm = True
        else:
            raise ValueError(f"不支持 kind={self.kind}")

    def _load_and_norm_a158(self, a158_dir: Path, split: dict[str, Any]) -> None:
        """载入 PRISM-VQ 全 A 周线 Alpha158 并严格仅用训练期 [tr_si..tr_ei] 活跃股做中位数/MAD 稳健标准化 -> GPU float16。"""
        t0 = time.time()
        ameta = json.loads((a158_dir / "meta.json").read_text(encoding="utf-8"))
        a_dates: list[str] = ameta["dates"]
        a_syms: list[str] = ameta["symbols"]
        d_map = {dt: i for i, dt in enumerate(a_dates)}
        s_map = {sy: i for i, sy in enumerate(a_syms)}

        # 需要从 base dates[0] 往前多留 100 天预热给 20*5=100 日周线窗口
        first_base_idx_in_a = d_map[self.dates[0]]
        pre_days = min(first_base_idx_in_a, 105)
        start_a = first_base_idx_in_a - pre_days
        end_a = d_map[self.dates[-1]]
        assert a_dates[first_base_idx_in_a : end_a + 1] == self.dates, "Alpha158 日期段与 base_pack 不一致!"
        self.base_offset = pre_days
        d_slice_len = end_a - start_a + 1

        # 构建股票映射: base 5505 股对齐到 a158 5467 股 (缺失新股置 NaN -> 标准化后填 0)
        matched_base_idx = []
        matched_a_idx = []
        for bi, sy in enumerate(self.symbols):
            ai = s_map.get(sy)
            if ai is not None:
                matched_base_idx.append(bi)
                matched_a_idx.append(ai)
        mb = np.asarray(matched_base_idx, dtype=np.int64)
        ma = np.asarray(matched_a_idx, dtype=np.int64)

        mm = np.load(a158_dir / "feat_bars.npy", mmap_mode="r")  # [4597, 5467, 158] float32
        n_feat = int(mm.shape[2])
        assert n_feat == 158

        # 严格仅在训练期 [tr_si .. tr_ei] 抽样计算每列中位数与 MAD (步长 5 抽样以加速且保持全训练期覆盖)
        tr_si = int(split["train_start_idx"])
        tr_ei = int(split["train_end_idx"])
        sample_days = np.arange(tr_si, tr_ei + 1, 5, dtype=np.int64)
        med = np.zeros(n_feat, dtype=np.float32)
        scale = np.ones(n_feat, dtype=np.float32)

        # 读取抽样训练期数据计算稳健统计量
        tr_rows = []
        for d in sample_days:
            act_m = self.member_np[d, mb]
            if not act_m.any():
                continue
            blk = np.asarray(mm[start_a + self.base_offset + d, ma[act_m], :], dtype=np.float32)
            tr_rows.append(blk)
        tr_cat = np.concatenate(tr_rows, axis=0)  # [~700k, 158]
        for f in range(n_feat):
            col = tr_cat[:, f]
            col = col[np.isfinite(col)]
            if col.size > 100:
                m_val = float(np.median(col))
                mad = float(np.median(np.abs(col - m_val))) * 1.4826
                if not np.isfinite(mad) or mad < 1e-6:
                    mad = float(np.std(col))
                if not np.isfinite(mad) or mad < 1e-6:
                    mad = 1.0
                med[f] = m_val
                scale[f] = mad
        del tr_rows, tr_cat

        # 逐块读取、稳健标准化、截断 ±3、缺失填 0 并转为 float16 一次搬入 GPU (约 7.4 GiB)
        out_fp16 = np.zeros((d_slice_len, self.n_symbols, n_feat), dtype=np.float16)
        chunk = 256
        inv_scale = (1.0 / scale).astype(np.float32)
        for i0 in range(0, d_slice_len, chunk):
            i1 = min(d_slice_len, i0 + chunk)
            raw = np.asarray(mm[start_a + i0 : start_a + i1, :, :], dtype=np.float32)
            raw = raw[:, ma, :]
            z = (raw - med) * inv_scale
            z = np.where(np.isfinite(z), np.clip(z, -3.0, 3.0), 0.0)
            out_fp16[i0:i1, mb, :] = z.astype(np.float16)

        self.feat_raw = torch.from_numpy(out_fp16).to(self.device)
        self.norm_stats = {
            "type": "train_only_robust_median_mad_clip3_fp16",
            "matched_symbols": int(len(mb)),
            "train_span": [split["train_start"], split["train_end"]],
            "med_sha16": hashlib.sha256(med.tobytes()).hexdigest()[:16],
        }
        log(
            f"[w5_a158 {split['name']}] Alpha158 载入并仅训练期标准化完成 ({time.time()-t0:.1f}s) | "
            f"shape={tuple(self.feat_raw.shape)}, matched={len(mb)}/{self.n_symbols}, VRAM={self.feat_raw.nbytes/1024**3:.2f} GiB"
        )


def _normalize_6ch_gpu(win: torch.Tensor, price_clip_hi: float, volume_clip_hi: float) -> tuple[torch.Tensor, torch.Tensor]:
    """6 维原始量价窗口无量纲化 (与 r1/r2 逐位一致)。"""
    px = win[:, :, :5]
    vol = win[:, :, 5]
    cl = win[:, :, 3]
    cl_ok = torch.isfinite(cl) & (cl > 0)
    win_valid = cl_ok.any(dim=1)

    step_idx = torch.arange(win.shape[1], device=win.device).unsqueeze(0)
    last_pos = torch.where(cl_ok, step_idx, torch.full_like(step_idx, -1)).max(dim=1).values
    safe_pos = last_pos.clamp_min(0)
    anchor_close = cl.gather(1, safe_pos.unsqueeze(1)).squeeze(1)
    anchor_ok = win_valid & torch.isfinite(anchor_close) & (anchor_close > 0)
    safe_anchor = torch.where(anchor_ok, anchor_close.clamp_min(1e-12), torch.ones_like(anchor_close)).view(-1, 1, 1)

    px_valid = torch.isfinite(px)
    px_clean = torch.where(px_valid, px, torch.zeros_like(px))
    px_norm = torch.where(px_valid & anchor_ok.view(-1, 1, 1), px_clean / safe_anchor, torch.zeros_like(px)).clamp(0.0, price_clip_hi)

    vol_valid = torch.isfinite(vol) & (vol > 0)
    vol_clean = torch.where(vol_valid, vol, torch.zeros_like(vol))
    vol_cnt = vol_valid.sum(dim=1, keepdim=True).to(win.dtype).clamp_min(1.0)
    vol_mean = vol_clean.sum(dim=1, keepdim=True) / vol_cnt
    vol_norm = torch.where(vol_valid, vol_clean / (vol_mean + 1e-12), torch.zeros_like(vol)).clamp(0.0, volume_clip_hi).unsqueeze(-1)

    out = torch.cat([px_norm, vol_norm], dim=-1)
    out = torch.where(win_valid.view(-1, 1, 1), out, torch.zeros_like(out))
    return out, win_valid


def _batch_gpu(
    gp: _GpuPackAPT,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor, torch.Tensor]:
    """全 GPU 实时切片多频/多特征 batch (函数内零主机-显存往返)。"""
    nodes = gp.day_nodes[day_idx]
    n_nodes = nodes.shape[0]
    anchor_bar = day_idx + gp.base_offset
    h_idx = anchor_bar + gp.hist_offsets
    win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_hist = win_h.float()
    else:
        x_hist, _ = _normalize_6ch_gpu(win_h, HP_COMMON["price_clip_hi"], HP_COMMON["volume_clip_hi"])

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

    y_raw = gp.labels_raw_safe[day_idx, nodes]
    y_ind = gp.labels_ind_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]

    if not need_fut:
        return x_hist, beta_prior, None, None, y_raw, y_ind, y_mask

    f_idx = anchor_bar + gp.fut_offsets
    win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_fut = win_f.float()
        fut_valid = (x_fut.abs().sum(dim=(1, 2)) > 0)
    else:
        x_fut, fut_valid = _normalize_6ch_gpu(win_f, HP_COMMON["price_clip_hi"], HP_COMMON["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_raw, y_ind, y_mask


def _evaluate_val(model: FactorGCLAPT, gp: _GpuPackAPT, val_days: list[int]) -> tuple[float, float]:
    """验证集评估: 返回 (val_loss = L_tot + alpha_ind_lambda * L_alp, val_ic_20d_alpha)。"""
    model.eval()
    tot_loss = 0.0
    n_ok = 0
    ic_list: list[float] = []
    with torch.no_grad():
        for d in val_days:
            if gp.day_nodes[d].shape[0] < 10:
                continue
            x_h, bp, _, _, y_raw, y_ind, y_m = _batch_gpu(gp, d, need_fut=False)
            y_tot, _, y_alp = model.forward_infer_decomp(x_h, bp)
            l_tot = FM1.masked_mse_loss(y_tot, y_raw, y_m)
            l_alp = FM1.masked_mse_loss(y_alp, y_ind, y_m)
            val_obj = l_tot + HP_COMMON["alpha_ind_lambda"] * l_alp
            if torch.isfinite(val_obj):
                tot_loss += float(val_obj.item())
                n_ok += 1
            # 监控 20d 预测皮尔逊 IC (仅日志诊断, 不参与早停)
            m20 = y_m[:, 2]
            if int(m20.sum()) >= 30:
                p = y_tot[m20, 2]
                t = y_raw[m20, 2]
                pc = p - p.mean()
                tc = t - t.mean()
                denom = (pc.pow(2).sum().sqrt() * tc.pow(2).sum().sqrt()).clamp_min(1e-12)
                ic_list.append(float((pc * tc).sum().item() / denom.item()))
    val_loss = tot_loss / max(n_ok, 1)
    val_ic = float(np.mean(ic_list)) if ic_list else 0.0
    return val_loss, val_ic


def train_one(gp: _GpuPackAPT, split: dict[str, Any], seed: int, ckpt_path: Path) -> Path:
    """训练单个 (arm, split, seed) 并逐轮原子写断点 (含 RNG), 结束后删除 resume。"""
    seed_all(seed)
    acfg = gp.acfg
    cfg = FactorGCLAPTConfig(
        in_dim=acfg["in_dim"],
        hidden_dim=acfg["hidden_dim"],
        rnn_layers=HP_COMMON["rnn_layers"],
        num_hidden_factors=HP_COMMON["num_hidden_factors"],
        num_horizons=len(HP_COMMON["horizons"]),
        leaky_relu_slope=HP_COMMON["leaky_relu_slope"],
        rnn_dropout=HP_COMMON["rnn_dropout"],
        feat_drop=acfg["feat_drop"],
        contrastive_tau=HP_COMMON["contrastive_tau"],
        contrastive_gamma=HP_COMMON["contrastive_gamma"],
        orth_lambda=HP_COMMON["orth_lambda"],
        alpha_ind_lambda=HP_COMMON["alpha_ind_lambda"],
        use_input_bn=acfg["use_input_bn"],
    )
    model = FactorGCLAPT(cfg).to(gp.device)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=acfg["lr"],
        betas=HP_COMMON["adam_betas"],
        weight_decay=acfg["weight_decay"],
    )

    tr_si, tr_ei = split["train_start_idx"], split["train_end_idx"]
    va_si, va_ei = split["val_start_idx"], split["val_end_idx"]
    min_anchor = (acfg["seq_len_bars"] - 1) * acfg["step_days"] - gp.base_offset
    train_days = [d for d in range(max(tr_si, min_anchor), tr_ei + 1) if gp.day_nodes[d].shape[0] >= 10]
    val_days = [d for d in range(max(va_si, min_anchor), va_ei + 1) if gp.day_nodes[d].shape[0] >= 10]
    assert train_days and val_days, f"{gp.arm}/{split['name']}: 训练或验证日为空!"
    assert max(train_days) + 21 < min(val_days), "训-验 20d 隔离带断言失败!"

    resume = ckpt_path.with_suffix(".resume.pt")
    start_epoch = 0
    best_val = float("inf")
    best_epoch = -1
    bad_epochs = 0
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
        log(f"[{gp.arm} {split['name']} s{seed}] 从断点恢复 ep={start_epoch} best={best_val:.6f}@{best_epoch}")

    max_ep = int(acfg["max_epochs"])
    patience = int(acfg["patience"])

    for epoch in range(start_epoch, max_ep):
        t_ep = time.time()
        model.train()
        order = list(train_days)
        random.shuffle(order)

        s_tot = torch.zeros((), device=gp.device)
        s_mse = torch.zeros((), device=gp.device)
        s_alp = torch.zeros((), device=gp.device)
        s_cl = torch.zeros((), device=gp.device)
        s_orth = torch.zeros((), device=gp.device)
        n_steps = 0
        for d in order:
            x_h, bp, x_f, f_ok, y_raw, y_ind, y_m = _batch_gpu(gp, d, need_fut=True)
            if not y_m.any():
                continue
            optimizer.zero_grad(set_to_none=True)
            y_tot, y_alp, z_h, z_f, beta_h = model.forward_train(x_h, bp, x_f)
            loss, l_tot, l_alp, l_cl, l_orth = compute_apt_loss(
                y_tot,
                y_alp,
                y_raw,
                y_ind,
                y_m,
                z_h,
                z_f,
                f_ok,
                beta_h,
                tau=cfg.contrastive_tau,
                gamma=cfg.contrastive_gamma,
                orth_lambda=cfg.orth_lambda,
                alpha_ind_lambda=cfg.alpha_ind_lambda,
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP_COMMON["grad_clip_norm"])
            optimizer.step()
            s_tot = s_tot + loss.detach()
            s_mse = s_mse + l_tot.detach()
            s_alp = s_alp + l_alp.detach()
            s_cl = s_cl + l_cl.detach()
            s_orth = s_orth + l_orth.detach()
            n_steps += 1

        denom = max(n_steps, 1)
        v_tot, v_mse, v_alp, v_cl, v_orth = (
            torch.stack([s_tot, s_mse, s_alp, s_cl, s_orth]).div(float(denom)).cpu().tolist()
        )
        if not math.isfinite(v_tot):
            raise RuntimeError(f"[{gp.arm} {split['name']} s{seed}] ep={epoch} loss 非有限!")

        ep_val, ep_ic = _evaluate_val(model, gp, val_days)
        improved = ep_val < (best_val - HP_COMMON["min_delta"])
        if improved:
            best_val = ep_val
            best_epoch = epoch
            bad_epochs = 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad_epochs += 1

        history.append({
            "epoch": epoch,
            "tr_loss": round(v_tot, 6),
            "tr_tot": round(v_mse, 6),
            "tr_alp": round(v_alp, 6),
            "tr_cl": round(v_cl, 6),
            "tr_orth": round(v_orth, 6),
            "val_loss": round(ep_val, 6),
            "val_ic20": round(ep_ic, 5),
            "sec": round(time.time() - t_ep, 2),
        })
        if epoch == 0 or (epoch + 1) % 5 == 0 or improved or bad_epochs >= patience:
            log(
                f"[{gp.arm} {split['name']} s{seed}] ep={epoch:03d} "
                f"tr={v_tot:.4f} (tot={v_mse:.4f} alp={v_alp:.4f} "
                f"cl={v_cl:.3f} orth={v_orth:.4f}) "
                f"val={ep_val:.5f} ic20={ep_ic:.4f} best={best_val:.5f}@{best_epoch} bad={bad_epochs}/{patience}"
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
            log(f"[{gp.arm} {split['name']} s{seed}] 早停 ep={epoch} (best={best_val:.6f}@{best_epoch})")
            break

    if best_state is None:
        best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    payload = {
        "model": {k: v.cpu() for k, v in best_state.items()},
        "cfg": cfg.__dict__,
        "arm": gp.arm,
        "arm_cfg": acfg,
        "hp_common": HP_COMMON,
        "split": split,
        "seed": seed,
        "best_epoch": best_epoch,
        "best_val_loss": best_val,
        "history": history,
        "norm": gp.norm_stats if gp.norm_stats else {"type": f"{gp.kind}_window_relative"},
        "purge_gap_verified": True,
        "pack_sha256": gp.pack_sha256,
        "base_pack_sha256": gp.base_pack_sha256,
        "code_sha256": _code_sha256(),
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _atomic_torch_save(payload, ckpt_path)
    resume.unlink(missing_ok=True)
    log(f"[{gp.arm} {split['name']} s{seed}] 正式检查点已保存 -> {ckpt_path}")
    return ckpt_path


def predict_one(gp: _GpuPackAPT, split: dict[str, Any], seed: int, ckpt_path: Path, pred_path: Path) -> Path:
    """严格样本外推理, 同时输出 pred_* (total)、ex_prior_* (hidden+alpha)、alpha_* 三路 APT 分解列。"""
    assert split["val_end_idx"] + 21 < split["test_start_idx"], "推理日触碰验证集隔离带!"
    ckpt = torch.load(ckpt_path, map_location=gp.device, weights_only=False)
    cfg = FactorGCLAPTConfig(**ckpt["cfg"])
    model = FactorGCLAPT(cfg).to(gp.device)
    model.load_state_dict(ckpt["model"])
    model.eval()

    rows: list[pd.DataFrame] = []
    with torch.no_grad():
        for d in range(split["test_start_idx"], split["test_end_idx"] + 1):
            nodes_t = gp.day_nodes[d]
            if nodes_t.shape[0] == 0:
                continue
            x_h, bp, _, _, _, _, _ = _batch_gpu(gp, d, need_fut=False)
            y_tot, y_ex, y_alp = model.forward_infer_decomp(x_h, bp)
            yt = y_tot.cpu().numpy()
            ye = y_ex.cpu().numpy()
            ya = y_alp.cpu().numpy()
            node_ids = nodes_t.cpu().numpy()
            rows.append(
                pd.DataFrame(
                    {
                        "date": gp.dates[d],
                        "symbol": [gp.symbols[i] for i in node_ids],
                        "pred_5d": yt[:, 0].astype(np.float32),
                        "pred_10d": yt[:, 1].astype(np.float32),
                        "pred_20d": yt[:, 2].astype(np.float32),
                        "ex_prior_5d": ye[:, 0].astype(np.float32),
                        "ex_prior_10d": ye[:, 1].astype(np.float32),
                        "ex_prior_20d": ye[:, 2].astype(np.float32),
                        "alpha_5d": ya[:, 0].astype(np.float32),
                        "alpha_10d": ya[:, 1].astype(np.float32),
                        "alpha_20d": ya[:, 2].astype(np.float32),
                    }
                )
            )
    df = pd.concat(rows, ignore_index=True)
    for c in ("pred_20d", "ex_prior_20d", "alpha_20d"):
        assert np.isfinite(df[c].to_numpy()).all(), f"{gp.arm}/{split['name']} s{seed} {c} 含非有限值!"
    _atomic_parquet(df, pred_path)
    atomic_json(
        {
            "arm": gp.arm,
            "split": split["name"],
            "seed": seed,
            "n_rows": int(len(df)),
            "date_min": str(df["date"].min()),
            "date_max": str(df["date"].max()),
            "pred_sha256": _sha256_file(pred_path),
            "ckpt_sha256": _sha256_file(ckpt_path),
        },
        pred_path.with_suffix(".done.json"),
    )
    log(f"[{gp.arm} {split['name']} s{seed}] 推理完成 ({len(df)} 行) -> {pred_path}")
    return pred_path


def ensemble_arm(arm: str, seeds: list[int], base_pack: Path, round_dir: Path) -> Path:
    """5 种子截面百分位等权集成 (三路 APT 分解列分别集成), 并统计未年化日频皮尔逊 IC/ICIR。"""
    splits = [f"y{y}" for y in range(2016, 2027)]
    score_cols = (
        "pred_5d", "pred_10d", "pred_20d",
        "ex_prior_5d", "ex_prior_10d", "ex_prior_20d",
        "alpha_5d", "alpha_10d", "alpha_20d",
    )

    seed_dfs: dict[int, pd.DataFrame] = {}
    for s in seeds:
        parts = []
        for sp in splits:
            p = round_dir / "preds" / f"oos_{sp}_s{s}.parquet"
            if not p.exists():
                raise FileNotFoundError(f"缺少预测文件: {p}")
            parts.append(pd.read_parquet(p))
        df_s = pd.concat(parts, ignore_index=True).sort_values(["date", "symbol"]).reset_index(drop=True)
        seed_dfs[s] = df_s

    base = seed_dfs[seeds[0]][["date", "symbol"]].copy()
    for s in seeds[1:]:
        assert (seed_dfs[s]["date"].values == base["date"].values).all()
        assert (seed_dfs[s]["symbol"].values == base["symbol"].values).all()

    ens_rank = base.copy()
    ens_raw = base.copy()
    for c in score_cols:
        acc_rk = np.zeros(len(base), dtype=np.float64)
        acc_rw = np.zeros(len(base), dtype=np.float64)
        for s in seeds:
            df_s = seed_dfs[s]
            acc_rk += df_s.groupby("date", sort=False)[c].rank(pct=True).to_numpy(dtype=np.float64)
            acc_rw += df_s[c].to_numpy(dtype=np.float64)
        ens_rank[c] = (acc_rk / len(seeds)).astype(np.float32)
        ens_raw[c] = (acc_rw / len(seeds)).astype(np.float32)

    out_ens = round_dir / "preds" / "oos_ensemble.parquet"
    out_raw = round_dir / "preds" / "oos_raw_mean.parquet"
    _atomic_parquet(ens_rank, out_ens)
    _atomic_parquet(ens_raw, out_raw)

    # 计算 20d 原始标准化收益上的未年化日频皮尔逊 IC / ICIR (三路对比)
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    lab = np.load(base_pack / "labels_std.npy")
    d_map = {dt: i for i, dt in enumerate(base_meta["dates"])}
    s_map = {sy: i for i, sy in enumerate(base_meta["symbols"])}
    di = ens_raw["date"].map(d_map).to_numpy(dtype=np.int64)
    si = ens_raw["symbol"].map(s_map).to_numpy(dtype=np.int64)
    y20 = lab[di, si, 3]
    y10 = lab[di, si, 2]
    y5 = lab[di, si, 1]

    def _ic_stat(vals: np.ndarray, y: np.ndarray) -> tuple[float, float]:
        tmp = pd.DataFrame({"date": ens_raw["date"].values, "p": vals, "y": y}).dropna()
        ics = []
        for _, g in tmp.groupby("date", sort=False):
            if len(g) >= 20 and g["p"].std() > 1e-12 and g["y"].std() > 1e-12:
                ics.append(float(g["p"].corr(g["y"])))
        arr = np.asarray(ics, dtype=np.float64)
        return round(float(arr.mean()), 6), round(float(arr.mean() / max(arr.std(ddof=1), 1e-12)), 6)

    metrics = {}
    for prefix in ("pred", "ex_prior", "alpha"):
        ic5, ir5 = _ic_stat(ens_raw[f"{prefix}_5d"].to_numpy(), y5)
        ic10, ir10 = _ic_stat(ens_raw[f"{prefix}_10d"].to_numpy(), y10)
        ic20, ir20 = _ic_stat(ens_raw[f"{prefix}_20d"].to_numpy(), y20)
        metrics[prefix] = {
            "ic_5d": ic5, "icir_5d": ir5,
            "ic_10d": ic10, "icir_10d": ir10,
            "ic_20d": ic20, "icir_20d": ir20,
        }

    summary = {
        "arm": arm,
        "seeds": seeds,
        "n_rows": int(len(ens_rank)),
        "date_range": [str(ens_rank["date"].min()), str(ens_rank["date"].max())],
        "metrics_raw_mean_pearson": metrics,
        "out_ensemble_sha256": _sha256_file(out_ens),
        "out_raw_mean_sha256": _sha256_file(out_raw),
    }
    atomic_json(summary, round_dir / "metrics" / "ic_summary.json")
    log(
        f"[{arm}] 5 种子集成完成 ({len(ens_rank)} 行) | "
        f"total_ic20={metrics['pred']['ic_20d']:.4f} "
        f"ex_prior_ic20={metrics['ex_prior']['ic_20d']:.4f} "
        f"alpha_ic20={metrics['alpha']['ic_20d']:.4f}"
    )
    return out_ens


def run_selftest(device_str: str = "auto") -> None:
    """合成数据端到端自测: 校验行业严格正交、L_orth 有限、断点续训逐位一致、三路分解恒等式。"""
    device = torch.device("cuda:0" if (device_str == "auto" and torch.cuda.is_available()) else ("cpu" if device_str == "auto" else device_str))
    seed_all(42)
    n, t_h, t_f, f_in, k = 64, 20, 4, 6, 8
    x_h = torch.randn(n, t_h, f_in, device=device)
    x_f = torch.randn(n, t_f, f_in, device=device)
    ind = torch.randint(0, k, (n,), device=device)
    bp = torch.zeros((n, k), device=device)
    bp[torch.arange(n, device=device), ind] = 1.0
    bp[0, :] = 0.0  # 零度节点测试

    # 1) 验证精确行业投影正交性
    e_dummy = torch.randn(n, 32, device=device)
    e_r = e_dummy - FMA.exact_industry_projection(e_dummy, bp)
    ind_means = bp.T @ e_r
    assert float(ind_means.abs().max().item()) < 1e-5, f"行业正交误差过大: {ind_means.abs().max()}"
    assert float((e_r[0] - e_dummy[0]).abs().max().item()) < 1e-6, "零度行被意外改动!"

    # 2) 验证三路分解恒等式 & 梯度有限性 (6ch & 158ch)
    for in_d, use_bn in ((6, True), (158, False)):
        cfg = FactorGCLAPTConfig(in_dim=in_d, hidden_dim=32, use_input_bn=use_bn, feat_drop=0.1)
        m = FactorGCLAPT(cfg).to(device)
        xh = torch.randn(n, t_h, in_d, device=device)
        xf = torch.randn(n, t_f, in_d, device=device)
        y_raw = torch.randn(n, 3, device=device)
        y_ind = torch.randn(n, 3, device=device)
        ym = torch.ones((n, 3), dtype=torch.bool, device=device)
        fok = torch.ones((n,), dtype=torch.bool, device=device)

        m.train()
        yt, ya, zh, zf, bh = m.forward_train(xh, bp, xf)
        loss, lt, la, lc, lo = compute_apt_loss(yt, ya, y_raw, y_ind, ym, zh, zf, fok, bh)
        assert torch.isfinite(loss), f"in_dim={in_d} loss 非有限!"
        loss.backward()
        for nm, p in m.named_parameters():
            if p.grad is not None:
                assert torch.isfinite(p.grad).all(), f"参数 {nm} 梯度含 NaN!"

        m.eval()
        with torch.no_grad():
            yt_i, ye_i, ya_i = m.forward_infer_decomp(xh, bp)
            assert torch.isfinite(yt_i).all() and torch.isfinite(ye_i).all() and torch.isfinite(ya_i).all()

    # 3) 验证同设备断点续训逐位一致
    with tempfile.TemporaryDirectory() as td:
        seed_all(7)
        cfg = FactorGCLAPTConfig(in_dim=6, hidden_dim=16, use_input_bn=True, feat_drop=0.1)
        m1 = FactorGCLAPT(cfg).to(device)
        opt1 = torch.optim.AdamW(m1.parameters(), lr=1e-3, weight_decay=1e-4)
        y_raw = torch.randn(n, 3, device=device)
        y_ind = torch.randn(n, 3, device=device)
        ym = torch.ones((n, 3), dtype=torch.bool, device=device)
        fok = torch.ones((n,), dtype=torch.bool, device=device)

        # 跑 1 步保存断点再跑 1 步
        for step in range(2):
            opt1.zero_grad(set_to_none=True)
            yt, ya, zh, zf, bh = m1.forward_train(x_h, bp, x_f)
            l, *_ = compute_apt_loss(yt, ya, y_raw, y_ind, ym, zh, zf, fok, bh)
            l.backward()
            opt1.step()
            if step == 0:
                _atomic_torch_save({"m": m1.state_dict(), "o": opt1.state_dict(), "rng": _rng_state_snapshot()}, Path(td) / "r.pt")

        # 恢复断点重跑第 2 步
        m2 = FactorGCLAPT(cfg).to(device)
        opt2 = torch.optim.AdamW(m2.parameters(), lr=1e-3, weight_decay=1e-4)
        st = torch.load(Path(td) / "r.pt", map_location=device, weights_only=False)
        m2.load_state_dict(st["m"])
        opt2.load_state_dict(st["o"])
        _restore_rng_state(st["rng"])
        opt2.zero_grad(set_to_none=True)
        yt, ya, zh, zf, bh = m2.forward_train(x_h, bp, x_f)
        l, *_ = compute_apt_loss(yt, ya, y_raw, y_ind, ym, zh, zf, fok, bh)
        l.backward()
        opt2.step()

        max_diff = max(float((p1 - p2).abs().max().item()) for p1, p2 in zip(m1.parameters(), m2.parameters()))
        assert max_diff == 0.0, f"断点续训权重差异非零: {max_diff}"

    log(f"selftest PASS (device={device}, orth<1e-5, 6ch+158ch grad finite, resume_diff=0.00e+00)")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r3 APT 资产定价升级训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-pred", help="训练单个 (arm, split, seed) 并紧接样本外推理")
    p_tr.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_tr.add_argument("--split", required=True)
    p_tr.add_argument("--seed", type=int, required=True)
    p_tr.add_argument("--base-pack", type=Path, required=True)
    p_tr.add_argument("--mf-pack", type=Path, default=None)
    p_tr.add_argument("--a158-dir", type=Path, default=None)
    p_tr.add_argument("--round-dir", type=Path, required=True)
    p_tr.add_argument("--device", default="cuda:0")

    p_ens = sub.add_parser("ensemble", help="按 0-4 五种子集成某研究臂全部 11 年预测")
    p_ens.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_ens.add_argument("--seeds", default="0,1,2,3,4")
    p_ens.add_argument("--base-pack", type=Path, required=True)
    p_ens.add_argument("--round-dir", type=Path, required=True)

    p_st = sub.add_parser("selftest", help="合成数据自测")
    p_st.add_argument("--device", default="auto")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest(args.device)
        return
    if args.cmd == "ensemble":
        seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
        ensemble_arm(args.arm, seeds, args.base_pack, args.round_dir)
        return

    base_meta = json.loads((args.base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = _compute_r2_splits(base_meta["dates"])
    if args.split not in splits:
        raise ValueError(f"未知 split={args.split}")
    sp = splits[args.split]

    ckpt_path = args.round_dir / "checkpoints" / f"{sp['name']}_s{args.seed}.pt"
    pred_path = args.round_dir / "preds" / f"oos_{sp['name']}_s{args.seed}.parquet"
    done_path = pred_path.with_suffix(".done.json")
    if done_path.exists() and pred_path.exists() and ckpt_path.exists():
        log(f"[{args.arm} {sp['name']} s{args.seed}] 已存在完成标志, 跳过")
        return

    device = torch.device(args.device)
    gp = _GpuPackAPT(
        arm=args.arm,
        base_pack=args.base_pack,
        device=device,
        mf_pack=args.mf_pack,
        a158_dir=args.a158_dir,
        split_for_norm=sp,
    )
    if not ckpt_path.exists():
        train_one(gp, sp, args.seed, ckpt_path)
    predict_one(gp, sp, args.seed, ckpt_path, pred_path)


if __name__ == "__main__":
    main()
