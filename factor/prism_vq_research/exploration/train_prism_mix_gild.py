#!/usr/bin/env python3
"""PRISM-VQ r10 纯阿里云聚源 + IPO365 标准股票池 MIX 训练器 (d1 / w5 / 预留 m30)。

完全忠实于 PRISM-VQ MIX (SPEC.4.37 / 4.42: r5_n_fd2_h20eq + r8_w5 + 未来 m30):
  - 模型: E2EFactorModel(beta_from="state", detach_common=True, feature_dropout=0.2, n_aux=2)
  - 标签: PIT 申万一级行业内去均值 + 截面百分位秩 ((pct - 0.5) * 3.46), 主目标 20d (h=19), 辅助目标 5d/10d (h=4,9), aux_w=2.0
  - 损失: l_r2 + 1.0 * mse(alpha, y_rank) + 2.0 * l_extra + 0.5 * l_corr + 0.01 * aux + vq
  - 优化与早停: AdamW(lr=3e-5, wd=1e-5), warmup_cosine(0.05), max_epochs=40, patience=15, min_delta=1e-5,
               grad_clip=1.0, 早停指标 = 验证集按截面样本数加权的 -alpha_rank_ic
  - 滚动冷启动: 2016..2026 每年冷启动, 训练 [2010-02-02, (Y-2)-12-31] 去末 20 日, 验证 Y-1 去末 20 日, 测试 Y 全年;
               小截面门槛 MIN_N=100; 5 种子 0..4; 零先验文件依赖、零米筐依赖。

严格满足 dl-train 全部工程与数据门禁:
  1. 启动强制校验 meta.json 的 complete==True 及 universe_rules (exclude_suspended/exclude_st/min_listing_days_calendar>=365/
     label_masked_to_member==True), 并断言 labels[~member] 全为 NaN;
  2. 全 GPU 常驻 (逐列稳健标准化防爆显存, 分块原地应用, 零主机往返 batch());
  3. 逐轮原子断点 `<ckpt>.resume.pt` (含模型/优化器/调度器/早停/best_state/4类 RNG), 正式落盘含 norm/universe_rules/code_sha256 后立删断点;
  4. 训练循环内零步内同步 (每轮仅 1 次 .cpu() 同步); 推理强制 model.eval() + torch.no_grad(), 先原子写 .parquet 再写 .done.json;
  5. 自带本地 CPU `selftest` (证明冷启动 + 1轮中断续训与直跑2轮权重逐值一致) 与 `real-smoke` (供 aqh-gpu smoke)。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prism_vq_factor as PF  # noqa: E402
import prism_vq_model as PM  # noqa: E402
from prism_vq_factor import E2EFactorModel, alpha_loss, e2e_terms  # noqa: E402

EPS = 1e-12
TRAIN_START_DEFAULT = "2010-02-02"
MIN_N_DEFAULT = 100
TARGET_H = 19          # 20d 主目标 (C_{t+20}/C_{t+1} - 1)
EXTRA_H = (4, 9)       # 5d / 10d 辅助头
EMBARGO_DAYS = 20      # 训练/验证段末隔离带 >= 最大标签跨度 20 日
W_ALPHA = 1.0
W_EXTRA = 2.0
W_DEC = 0.5
W_AUX = 0.01

HP_MIX: dict[str, Any] = {
    "seq_len": 20,
    "lr": 3e-5,
    "weight_decay": 1e-5,
    "max_epochs": 40,
    "patience": 15,
    "min_delta": 1e-5,
    "grad_clip": 1.0,
    "warmup_frac": 0.05,
    "feature_dropout": 0.2,
    "dropout": 0.1,
    "beta_from": "state",
    "detach_common": True,
}


def log(msg: str) -> None:
    print(f"[prism-mix-gild {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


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
        Path(PF.__file__).name: _sha256_file(Path(PF.__file__).resolve()),
        Path(PM.__file__).name: _sha256_file(Path(PM.__file__).resolve()),
    }


def _atomic_torch_save(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def atomic_json(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def _capture_rng() -> dict[str, Any]:
    return {
        "python": random.getstate(),
        "numpy": np.random.get_state(),
        "torch_cpu": torch.get_rng_state().cpu(),
        "torch_cuda": [s.cpu() for s in torch.cuda.get_rng_state_all()] if torch.cuda.is_available() else None,
    }


def _restore_rng(snap: dict[str, Any]) -> None:
    random.setstate(snap["python"])
    np.random.set_state(snap["numpy"])
    torch.set_rng_state(snap["torch_cpu"].cpu().to(torch.uint8))
    if torch.cuda.is_available() and snap.get("torch_cuda") is not None:
        torch.cuda.set_rng_state_all([s.cpu().to(torch.uint8) for s in snap["torch_cuda"]])


def _group_demean_np(v: np.ndarray, g: np.ndarray) -> np.ndarray:
    _, inv = np.unique(g, return_inverse=True)
    return v - (np.bincount(inv, weights=v) / np.bincount(inv))[inv]


def _robust_stats_1d(col: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    med = torch.nanmedian(col)
    mad = torch.nanmedian((col - med).abs())
    return med, (mad + EPS) * 1.4826


def _fit_robust_columnwise(feat: torch.Tensor, fit_mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    n_feat = feat.shape[-1]
    med = torch.empty(n_feat, device=feat.device, dtype=feat.dtype)
    scale = torch.empty_like(med)
    for f in range(n_feat):
        m, s = _robust_stats_1d(feat[:, :, f][fit_mask])
        med[f], scale[f] = m, s
    return med, scale


def _apply_robust_inplace(feat: torch.Tensor, med: torch.Tensor, scale: torch.Tensor, chunk: int = 256) -> None:
    for lo in range(0, feat.shape[0], chunk):
        hi = min(lo + chunk, feat.shape[0])
        blk = ((feat[lo:hi] - med) / scale).clamp_(-3.0, 3.0)
        feat[lo:hi] = torch.nan_to_num(blk, nan=0.0)


def _rank_ic_t(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    ra = a.argsort().argsort().double()
    rb = b.argsort().argsort().double()
    ra = ra - ra.mean()
    rb = rb - rb.mean()
    return (ra * rb).sum() / (ra.norm() * rb.norm()).clamp_min(1e-12)


def _zscore_t(r: torch.Tensor) -> torch.Tensor:
    return (r - r.mean()) / r.std().clamp_min(1e-8)


def _warmup_cosine_lambda(total_steps: int, warmup_frac: float):
    warm = int(warmup_frac * total_steps)

    def fn(step: int) -> float:
        if step < warm:
            return float(step) / max(1, warm)
        prog = float(step - warm) / float(max(1, total_steps - warm))
        return 0.5 * (1.0 + math.cos(math.pi * min(prog, 1.0)))

    return fn


# ---------------------------------------------------------------------------
# GPU 常驻数据包 (强制标准股票池三项硬约束校验 + 行业内标签排序 + 逐列标准化)
# ---------------------------------------------------------------------------
class GpuPackMixGild:
    """支持从云上三层 /lakebase/panyue/private/{features,pools}/ 消费的纯聚源 IPO365 全 GPU 常驻包。

    数据分离规范:
      - features_root: 特征目录 (不区分 pool), 如 /lakebase/panyue/private/features/gild_cn_eq_stock_1d_alpha158_v20261209
      - labels_dir   : 标签与行业目录, 如 /lakebase/panyue/private/features/gild_cn_eq_stock_1d_fwd_ret_close_1to20d_v20261209
      - pool_path    : 股票池 parquet, 如 /lakebase/panyue/private/pools/ALL.parquet (全A标准池: 非停牌&非ST&上市满365自然日)
    """

    def __init__(
        self,
        feat_dir: Path,
        labels_dir: Path,
        pool_path: Path,
        arm: str,
        year: int,
        device: torch.device,
        *,
        seq_len: int = 20,
        min_n: int = MIN_N_DEFAULT,
        train_start: str = TRAIN_START_DEFAULT,
        embargo: int = EMBARGO_DAYS,
    ) -> None:
        assert arm in ("d1", "w5", "m30"), f"不支持的 arm={arm}"
        self.arm = arm
        self.year = year
        self.device = device
        self.seq_len = int(seq_len)
        self.min_n = int(min_n)

        f_meta = json.loads((feat_dir / "meta.json").read_text(encoding="utf-8"))
        l_meta = json.loads((labels_dir / "meta.json").read_text(encoding="utf-8"))
        assert f_meta.get("complete") is True, f"特征包未完整落盘: {feat_dir}"
        assert l_meta.get("complete") is True, f"标签包未完整落盘: {labels_dir}"
        assert f_meta["dates"] == l_meta["dates"] and f_meta["symbols"] == l_meta["symbols"], "特征包与标签包的日期/股票轴不一致"

        # 硬门禁: 强制校验停牌 + ST + 上市满 365 自然日 + 标签按成员掩码隔离
        ur = l_meta.get("universe_rules", {})
        assert int(ur.get("min_listing_days_calendar", 0)) >= 365, f"拒绝训练: 未满足上市满365自然日约束! {ur}"
        assert ur.get("exclude_st") is True and ur.get("exclude_suspended") is True, f"拒绝训练: 缺 ST/停牌约束! {ur}"
        assert ur.get("label_masked_to_member") is True, f"拒绝训练: 标签未按标准股票池掩码隔离! {ur}"
        self.universe_rules = ur
        self.universe_matrix = l_meta.get("universe_matrix")

        self.dates = pd.to_datetime(l_meta["dates"])
        self.symbols = list(l_meta["symbols"])
        D, S = len(self.dates), len(self.symbols)

        # 从 pools/<POOL>.parquet 加载股票池并严格对齐日期×股票轴
        pool_df = pd.read_parquet(pool_path)
        if isinstance(pool_df.index, pd.MultiIndex):
            pool_df = pool_df.droplevel(0)
        pool_df.index = pd.to_datetime(pool_df.index)
        member = pool_df.reindex(index=self.dates, columns=self.symbols, fill_value=False).to_numpy(dtype=bool, copy=True)

        labels = np.ascontiguousarray(np.load(labels_dir / "labels.npy"), dtype=np.float32)
        sw1 = np.ascontiguousarray(np.load(labels_dir / "sw1_code.npy"), dtype=np.int16)
        assert member.shape == (D, S) and sw1.shape == (D, S)
        assert labels.shape[0] == D and labels.shape[1] == S and labels.shape[2] > TARGET_H
        # 无论 pool 是全A还是子池, 训练前一律强制把非 pool 成员标签置 NaN
        labels[~member] = np.nan
        assert not np.isfinite(labels[~member]).any(), "BUG: labels 非标准股票池格内存在有限值!"

        # 加载特征轴 (d1 / w5 / m30)
        feat_file = feat_dir / ("feat_raw.npy" if (feat_dir / "feat_raw.npy").exists() else "feat_bars.npy")
        fidx_file = feat_dir / ("first_idx.npy" if (feat_dir / "first_idx.npy").exists() else "first_idx_bar.npy")
        host = np.load(feat_file, mmap_mode="r")
        first_idx = np.ascontiguousarray(np.load(fidx_file), dtype=np.int64)
        self.bars_per_day = int(f_meta.get("bars_per_day", 1))
        self.bar_step = int(f_meta.get("step_days", 1))
        self.feature_names = list(f_meta["feature_names"])

        self.n_feat = int(host.shape[2])
        self.model_seq_len = self.seq_len * self.bars_per_day

        # 滚动切分: 训练 [train_start, (Y-2)-12-31] 去末 embargo 日; 验证 Y-1 去末 embargo 日; 测试 Y 全年
        start_ts = pd.Timestamp(train_start)

        def _seg(lo: pd.Timestamp, hi: pd.Timestamp, emb: int) -> np.ndarray:
            idx = np.flatnonzero((self.dates >= lo) & (self.dates <= hi))
            return idx[: max(0, len(idx) - emb)] if emb > 0 else idx

        tr_days = _seg(start_ts, pd.Timestamp(f"{year - 2}-12-31"), embargo)
        va_days = _seg(pd.Timestamp(f"{year - 1}-01-01"), pd.Timestamp(f"{year - 1}-12-31"), embargo)
        te_days = _seg(pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31"), 0)
        assert len(tr_days) > 0 and len(va_days) > 0, f"Y{year} 训练/验证段为空"
        self.segments = {
            "train": (str(self.dates[tr_days[0]].date()), str(self.dates[tr_days[-1]].date())),
            "valid": (str(self.dates[va_days[0]].date()), str(self.dates[va_days[-1]].date())),
            "test": (str(self.dates[te_days[0]].date()), str(self.dates[te_days[-1]].date())) if len(te_days) else None,
        }

        # 构造每日样本下标与行业内去均值截面排序标签 (严格在 member==True 且 sw1>=0 集合内计算)
        t_axis = np.arange(D)[:, None]
        first_day = first_idx // max(1, self.bars_per_day)
        base_valid = member & (t_axis >= first_day[None, :]) & (t_axis >= self.seq_len - 1)

        y_main_rank = np.full((D, S), np.nan, dtype=np.float32)
        y_main_raw = np.full((D, S), np.nan, dtype=np.float32)
        y_extra_rank = np.full((D, S, len(EXTRA_H)), np.nan, dtype=np.float32)
        y_test_ret20 = labels[:, :, TARGET_H].copy()  # 测试段保留原始 20d 收益供评估 IC

        self.day_index: dict[str, list[tuple[int, np.ndarray]]] = {}
        self.skipped: dict[str, int] = {}

        for split_name, days in (("train", tr_days), ("valid", va_days), ("test", te_days)):
            rows = []
            skip_cnt = 0
            seg_end = int(days[-1]) + embargo if len(days) else 0
            for d in days:
                if split_name == "test":
                    s_idx = np.flatnonzero(base_valid[d])
                    if len(s_idx) < 2:
                        skip_cnt += 1
                        continue
                    rows.append((int(d), s_idx))
                    continue
                # 训练/验证: 要求标准股票池成员 + 有 SW1 行业归属 + 主目标 20d 收益有限 + 截面 >= min_n
                v_main = labels[d, :, TARGET_H].astype(np.float64)
                sel = base_valid[d] & (sw1[d] >= 0) & np.isfinite(v_main)
                s_idx = np.flatnonzero(sel)
                if len(s_idx) < self.min_n:
                    skip_cnt += 1
                    continue
                vn = _group_demean_np(v_main[s_idx], sw1[d, s_idx])
                rk = pd.Series(vn).rank(pct=True).to_numpy()
                y_main_rank[d, s_idx] = ((rk - 0.5) * 3.46).astype(np.float32)
                y_main_raw[d, s_idx] = vn.astype(np.float32)

                for j, hh in enumerate(EXTRA_H):
                    if d + hh + 1 > seg_end:
                        continue
                    vx = labels[d, s_idx, hh].astype(np.float64)
                    ok = np.isfinite(vx)
                    if int(ok.sum()) > 10:
                        vxn = _group_demean_np(vx[ok], sw1[d, s_idx[ok]])
                        rx = pd.Series(vxn).rank(pct=True).to_numpy()
                        y_extra_rank[d, s_idx[ok], j] = ((rx - 0.5) * 3.46).astype(np.float32)
                rows.append((int(d), s_idx))
            self.day_index[split_name] = rows
            self.skipped[split_name] = skip_cnt

        # 一次性全特征上卡 + 仅训练期且标准股票池成员的逐列稳健标准化
        t0 = time.time()
        fit_days = np.flatnonzero((self.dates >= start_ts) & (self.dates <= pd.Timestamp(f"{year - 2}-12-31")))
        fit_mask_np = np.zeros((D, S), dtype=bool)
        fit_mask_np[int(fit_days[0]) : int(fit_days[-1]) + 1] = member[int(fit_days[0]) : int(fit_days[-1]) + 1]

        feat_t = torch.from_numpy(np.array(host, dtype=np.float32, copy=True)).to(device)
        fit_mask_t = torch.from_numpy(fit_mask_np).to(device)
        if self.bars_per_day > 1:
            fit_mask_t = fit_mask_t.repeat_interleave(self.bars_per_day, dim=0)
        med, scale = _fit_robust_columnwise(feat_t, fit_mask_t)
        _apply_robust_inplace(feat_t, med, scale)

        self.feat = feat_t
        self.y_main_rank = torch.from_numpy(y_main_rank).to(device)
        self.y_main_raw = torch.from_numpy(y_main_raw).to(device)
        self.y_extra_rank = torch.from_numpy(y_extra_rank).to(device)
        self.y_test_ret20 = torch.from_numpy(y_test_ret20).to(device)
        self.first_idx = torch.from_numpy(first_idx).to(device)
        self.steps = torch.arange(-self.model_seq_len + 1, 1, dtype=torch.long, device=device) * self.bar_step
        self.idx_dev = {
            k: [(d, torch.from_numpy(s.astype(np.int64)).to(device)) for d, s in v]
            for k, v in self.day_index.items()
        }

        self.norm = {
            "arm": arm,
            "bars_per_day": self.bars_per_day,
            "step_days": self.bar_step,
            "fit_rows": int(fit_mask_t.sum().item()),
            "feature_median": med.cpu().tolist(),
            "feature_scale": scale.cpu().tolist(),
            "clip": 3.0,
            "universe_matrix": self.universe_matrix,
            "universe_rules": self.universe_rules,
        }
        log(
            f"Y{year} [{arm}] 上卡 {time.time() - t0:.1f}s: "
            f"train={len(self.idx_dev['train'])}d valid={len(self.idx_dev['valid'])}d test={len(self.idx_dev['test'])}d "
            f"(fit_rows={self.norm['fit_rows']:,}, feat={self.feat.nbytes / 2**30:.2f}GiB)"
        )

    def batch(self, split: str, i: int):
        """纯显存内高级索引取当日全截面窗口，零主机往返。"""
        d, s = self.idx_dev[split][i]
        end = d * self.bars_per_day + (self.bars_per_day - 1)
        raw_idx = end + self.steps[None, :]
        first = self.first_idx[s][:, None]
        if self.bar_step > 1:
            bidx = torch.where(raw_idx < first, first + torch.remainder(end - first, self.bar_step), raw_idx)
        else:
            bidx = torch.maximum(raw_idx, first)
        x = self.feat[bidx, s[:, None]]
        if split == "test":
            return d, s, x, None, self.y_test_ret20[d, s], None
        return d, s, x, self.y_main_rank[d, s], self.y_main_raw[d, s], self.y_extra_rank[d, s]


# ---------------------------------------------------------------------------
# 训练循环 (全 GPU / 每轮原子断点 + 4 类 RNG / 每轮 1 次主机同步)
# ---------------------------------------------------------------------------
def _e2e_train_loss(model: E2EFactorModel, x: torch.Tensor, y_rank: torch.Tensor, y_raw: torch.Tensor, y_extra: torch.Tensor):
    alpha, beta, zq, vq, aux, _, _ = model(x)
    aux_out = model.alpha_aux
    l_r2, l_c, _, _ = e2e_terms(alpha, beta, zq, _zscore_t(y_raw))
    l_main = F.mse_loss(alpha, y_rank)
    l_x = alpha.new_zeros(())
    if aux_out is not None and y_extra is not None and y_extra.shape[1] > 0:
        n_ex = y_extra.shape[1]
        zeros = torch.zeros_like(alpha)
        for j in range(n_ex):
            col = y_extra[:, j]
            ok = torch.isfinite(col)
            cnt = ok.sum()
            diff_sq = torch.where(ok, (aux_out[:, j] - torch.nan_to_num(col, nan=0.0)) ** 2, zeros)
            loss_j = torch.where(cnt > 10, diff_sq.sum() / cnt.clamp_min(1), alpha.new_zeros(()))
            l_x = l_x + loss_j / n_ex
    total = l_r2 + W_ALPHA * l_main + W_EXTRA * l_x + W_DEC * l_c + W_AUX * aux + vq
    return total, l_r2, l_main, l_c


def fit_with_resume(
    model: E2EFactorModel,
    gp: GpuPackMixGild,
    *,
    ckpt_path: Path,
    log_path: Path,
    hp: dict[str, Any],
    extra_meta: dict[str, Any],
    interrupt_after_epoch: int = 0,
) -> dict[str, Any]:
    lr_v, wd_v, wf_v = hp["lr"], hp["weight_decay"], hp["warmup_frac"]
    max_ep, pat, min_d, gclip = int(hp["max_epochs"]), int(hp["patience"]), hp["min_delta"], hp["grad_clip"]
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=lr_v, weight_decay=wd_v)
    n_train = len(gp.idx_dev["train"])
    total_steps = n_train * max_ep
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda=_warmup_cosine_lambda(total_steps, wf_v))

    resume_path = ckpt_path.with_name(ckpt_path.name + ".resume.pt")
    state: dict[str, Any] = {
        "epoch": 0,
        "best": math.inf,
        "best_epoch": -1,
        "bad": 0,
        "best_state": None,
        "history": [],
    }
    if resume_path.exists():
        saved = torch.load(resume_path, map_location=gp.device, weights_only=False)
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        scheduler.load_state_dict(saved["scheduler"])
        state = saved["state"]
        _restore_rng(saved["rng"])
        log(f"{ckpt_path.stem}: 从断点续训, 已完成 {state['epoch']} 轮, best={state['best']:.5f}@{state['best_epoch']}")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    n_valid = len(gp.idx_dev["valid"])

    while state["epoch"] < max_ep and state["bad"] < pat:
        ep = state["epoch"] + 1
        t0 = time.time()
        model.train()
        order = np.random.permutation(n_train)
        loss_acc = torch.zeros(4, device=gp.device)
        for i in order:
            _, _, x, y_rank, y_raw, y_extra = gp.batch("train", int(i))
            loss, l_r2, l_main, l_c = _e2e_train_loss(model, x, y_rank, y_raw, y_extra)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable, gclip)
            optimizer.step()
            scheduler.step()
            loss_acc += torch.stack([loss.detach(), l_r2.detach(), l_main.detach(), l_c.detach()])

        # 验证集评估: 按截面样本数加权的 alpha_rank_ic (全程 GPU 累加, 末次同步)
        model.eval()
        val_ic_sum = torch.zeros((), device=gp.device, dtype=torch.float64)
        val_r2_sum = torch.zeros((), device=gp.device, dtype=torch.float64)
        val_w = 0
        with torch.no_grad():
            for i in range(n_valid):
                _, s, x, _, y_raw, _ = gp.batch("valid", i)
                alpha, beta, zq, _, _, _, _ = model(x)
                l_r2, _, _, _ = e2e_terms(alpha, beta, zq, _zscore_t(y_raw))
                ic = _rank_ic_t(alpha, y_raw)
                w = len(s)
                val_ic_sum += ic * w
                val_r2_sum += l_r2.double() * w
                val_w += w

        # 每轮结束仅同步一次主机
        tr_vals = (loss_acc / max(1, n_train)).cpu().tolist()
        val_pair = torch.stack([val_ic_sum / max(1, val_w), val_r2_sum / max(1, val_w)]).cpu().tolist()
        val_ic, val_r2 = val_pair[0], val_pair[1]
        crit = -val_ic

        if crit < state["best"] - min_d:
            state["best"] = crit
            state["best_epoch"] = ep
            state["bad"] = 0
            state["best_state"] = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            state["bad"] += 1
        state["epoch"] = ep

        rec = {
            "epoch": ep,
            "train_loss": round(tr_vals[0], 6),
            "train_r2": round(tr_vals[1], 6),
            "train_mse": round(tr_vals[2], 6),
            "train_corr": round(tr_vals[3], 6),
            "val_alpha_ic": round(val_ic, 6),
            "val_one_minus_r2": round(val_r2, 6),
            "lr": scheduler.get_last_lr()[0],
            "best_epoch": state["best_epoch"],
            "sec": round(time.time() - t0, 2),
        }
        state["history"].append(rec)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        _atomic_torch_save(
            {
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "scheduler": scheduler.state_dict(),
                "state": state,
                "rng": _capture_rng(),
            },
            resume_path,
        )
        if interrupt_after_epoch > 0 and ep >= interrupt_after_epoch:
            return state

    assert state["best_state"] is not None, "训练未能产出有效 best_state"
    _atomic_torch_save(
        {
            "model": state["best_state"],
            "best_val_alpha_ic": -state["best"],
            "best_epoch": state["best_epoch"],
            "epochs_run": state["epoch"],
            "history": state["history"],
            "norm": gp.norm,
            "hp": hp,
            "universe_rules": gp.universe_rules,
            "code_sha256": _code_sha256(),
            **extra_meta,
        },
        ckpt_path,
    )
    resume_path.unlink(missing_ok=True)
    model.load_state_dict({k: v.to(gp.device) for k, v in state["best_state"].items()})
    return state


@torch.no_grad()
def predict_test(model: E2EFactorModel, gp: GpuPackMixGild) -> pd.DataFrame:
    model.eval()
    frames = []
    for i in range(len(gp.idx_dev["test"])):
        d, s, x, _, ret20, _ = gp.batch("test", i)
        alpha, beta, zq, _, _, idx, _ = model(x)
        common = (beta * zq).sum(dim=1)
        aux_out = model.alpha_aux
        s_np = s.cpu().numpy()
        df = pd.DataFrame(
            {
                "date": gp.dates[d],
                "symbol": [gp.symbols[j] for j in s_np],
                "pred": alpha.float().cpu().numpy(),
                "common": common.float().cpu().numpy(),
                "ret20": ret20.float().cpu().numpy(),
                "code": idx.cpu().numpy(),
            }
        )
        if aux_out is not None:
            for j, h in enumerate(EXTRA_H):
                df[f"pred_h{h}"] = aux_out[:, j].float().cpu().numpy()
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["date", "symbol", "pred", "common", "ret20", "code"])
    out = pd.concat(frames, ignore_index=True)
    assert np.isfinite(out["pred"].to_numpy()).all(), "预测包含 NaN/Inf!"
    assert not out.duplicated(["date", "symbol"]).any(), "预测含重复 (date, symbol)!"
    return out


def _daily_rank_ic(df: pd.DataFrame, col: str = "pred", ret_col: str = "ret20") -> float:
    vals = []
    for _, grp in df.groupby("date", sort=False):
        sub = grp[[col, ret_col]].dropna()
        if len(sub) >= 20:
            vals.append(float(sub[col].rank().corr(sub[ret_col].rank())))
    return float(np.mean(vals)) if vals else float("nan")


# ---------------------------------------------------------------------------
# 子命令: train-seed / ensemble-arm / ensemble-mix / real-smoke / selftest
# ---------------------------------------------------------------------------
def cmd_train_seed(args: argparse.Namespace) -> int:
    arm = args.arm
    year = int(args.year)
    seed = int(args.seed)
    dev = torch.device(args.device)

    arm_dir = args.round_dir / f"arm_{arm}"
    ckpt_path = arm_dir / "checkpoints" / f"Y{year}" / f"s{seed}.pt"
    log_path = arm_dir / "logs" / f"Y{year}" / f"s{seed}.jsonl"
    pred_path = arm_dir / "preds" / f"Y{year}" / f"s{seed}.parquet"
    done_path = arm_dir / "preds" / f"Y{year}" / f"s{seed}.done.json"

    if done_path.exists() and pred_path.exists() and ckpt_path.exists():
        log(f"[{arm}/Y{year}/s{seed}] 已完成，跳过")
        return 0

    seed_all(seed)
    gp = GpuPackMixGild(
        args.feat_dir,
        args.labels_dir,
        args.pool_path,
        arm,
        year,
        dev,
        seq_len=HP_MIX["seq_len"],
        min_n=args.min_n,
        train_start=args.train_start,
    )
    model = E2EFactorModel(
        gp.n_feat,
        seq_len=gp.model_seq_len,
        pred_len=gp.model_seq_len,
        beta_from=HP_MIX["beta_from"],
        detach_common=HP_MIX["detach_common"],
        dropout=HP_MIX["dropout"],
        feature_dropout=HP_MIX["feature_dropout"],
        n_aux=len(EXTRA_H),
    ).to(dev)

    hp = dict(HP_MIX)
    if args.max_epochs > 0:
        hp["max_epochs"] = args.max_epochs

    if ckpt_path.exists() and not ckpt_path.with_name(ckpt_path.name + ".resume.pt").exists():
        ckpt = torch.load(ckpt_path, map_location=dev, weights_only=False)
        model.load_state_dict(ckpt["model"])
        best_epoch = int(ckpt.get("best_epoch", -1))
        best_val_ic = float(ckpt.get("best_val_alpha_ic", float("nan")))
    else:
        st = fit_with_resume(
            model,
            gp,
            ckpt_path=ckpt_path,
            log_path=log_path,
            hp=hp,
            extra_meta={"arm": arm, "year": year, "seed": seed, "segments": gp.segments},
        )
        best_epoch = int(st["best_epoch"])
        best_val_ic = float(-st["best"])

    pred_df = predict_test(model, gp)
    _atomic_parquet(pred_df, pred_path)
    test_ic = _daily_rank_ic(pred_df, "pred", "ret20")
    done_obj = {
        "arm": arm,
        "year": year,
        "seed": seed,
        "best_epoch": best_epoch,
        "best_val_alpha_ic": round(best_val_ic, 6),
        "test_rank_ic_20d": round(test_ic, 6) if np.isfinite(test_ic) else None,
        "rows": int(len(pred_df)),
        "days": int(pred_df["date"].nunique()) if len(pred_df) else 0,
        "pred_sha256": _sha256_file(pred_path),
        "ckpt_sha256": _sha256_file(ckpt_path),
        "universe_rules": gp.universe_rules,
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    atomic_json(done_obj, done_path)
    log(f"✅ [{arm}/Y{year}/s{seed}] best_ep={best_epoch} val_ic={best_val_ic:.4f} test_ic20={test_ic:.4f} rows={len(pred_df):,}")
    return 0


def cmd_ensemble_arm(args: argparse.Namespace) -> int:
    arm = args.arm
    years = [int(y) for y in args.years.split(",") if y.strip()]
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    arm_dir = args.round_dir / f"arm_{arm}"
    yearly_frames = []
    for y in years:
        parts = []
        for s in seeds:
            pq = arm_dir / "preds" / f"Y{y}" / f"s{s}.parquet"
            dn = arm_dir / "preds" / f"Y{y}" / f"s{s}.done.json"
            assert pq.exists() and dn.exists(), f"缺失 {arm}/Y{y}/s{s}"
            parts.append(pd.read_parquet(pq, columns=["date", "symbol", "pred", "ret20"]).set_index(["date", "symbol"]))
        ranks = [p["pred"].groupby(level="date").rank(pct=True) for p in parts]
        ens_y = pd.DataFrame({"pred": pd.concat(ranks, axis=1).mean(axis=1), "ret20": parts[0]["ret20"]}).reset_index()
        _atomic_parquet(ens_y, arm_dir / "preds" / f"Y{y}" / "ensemble.parquet")
        yearly_frames.append(ens_y)
    full = pd.concat(yearly_frames, ignore_index=True).sort_values(["date", "symbol"]).reset_index(drop=True)
    assert np.isfinite(full["pred"].to_numpy()).all() and not full.duplicated(["date", "symbol"]).any()
    out_pq = arm_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(full, out_pq)
    ic_full = _daily_rank_ic(full, "pred", "ret20")
    ic_2020 = _daily_rank_ic(full[full["date"] >= "2020-01-01"], "pred", "ret20")
    summary = {
        "arm": arm,
        "years": years,
        "seeds": seeds,
        "rows": int(len(full)),
        "start": str(full["date"].min().date()),
        "end": str(full["date"].max().date()),
        "oos_rank_ic_20d_full": round(ic_full, 6),
        "oos_rank_ic_20d_2020": round(ic_2020, 6),
        "sha256": _sha256_file(out_pq),
    }
    atomic_json(summary, arm_dir / "preds" / "oos_ensemble.done.json")
    log(f"✅ [ensemble-arm {arm}] {summary['start']}~{summary['end']} rows={len(full):,} IC20(full)={ic_full:.4f} IC20(2020+)={ic_2020:.4f}")
    return 0


def cmd_ensemble_mix(args: argparse.Namespace) -> int:
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    parts = []
    for arm in arms:
        pq = args.round_dir / f"arm_{arm}" / "preds" / "oos_ensemble.parquet"
        assert pq.exists(), f"缺失臂集成打分: {pq}"
        df = pd.read_parquet(pq, columns=["date", "symbol", "pred", "ret20"]).set_index(["date", "symbol"])
        parts.append((arm, df))
    common_idx = parts[0][1].index
    for _, df in parts[1:]:
        common_idx = common_idx.intersection(df.index)
    ranks = [df.reindex(common_idx)["pred"].groupby(level="date").rank(pct=True) for _, df in parts]
    mix_df = pd.DataFrame(
        {
            "pred": pd.concat(ranks, axis=1).mean(axis=1),
            "ret20": parts[0][1].reindex(common_idx)["ret20"],
        }
    ).reset_index()
    assert np.isfinite(mix_df["pred"].to_numpy()).all() and not mix_df.duplicated(["date", "symbol"]).any()
    out_pq = args.round_dir / "scores" / f"PRISM_VQ_MIX_allA_gild_ipo365_{'_'.join(arms)}.parquet"
    _atomic_parquet(mix_df[["date", "symbol", "pred"]], out_pq)
    ic_full = _daily_rank_ic(mix_df, "pred", "ret20")
    ic_2020 = _daily_rank_ic(mix_df[mix_df["date"] >= "2020-01-01"], "pred", "ret20")
    summary = {
        "arms": arms,
        "rows": int(len(mix_df)),
        "start": str(mix_df["date"].min().date()),
        "end": str(mix_df["date"].max().date()),
        "oos_rank_ic_20d_full": round(ic_full, 6),
        "oos_rank_ic_20d_2020": round(ic_2020, 6),
        "sha256": _sha256_file(out_pq),
    }
    atomic_json(summary, out_pq.with_suffix(".done.json"))
    log(f"✅ [ensemble-mix {'+'.join(arms)}] -> {out_pq.name} IC20(full)={ic_full:.4f} IC20(2020+)={ic_2020:.4f}")
    return 0


def cmd_real_smoke(args: argparse.Namespace) -> int:
    """供 aqh-gpu smoke 执行: 用云上三层 private/{features,pools} 真实数据在 GPU 上各跑 1 轮 (Y2026 s0)。"""
    dev = torch.device(args.device)
    arm_map = dict(kv.split("=", 1) for kv in args.arm_feats.split(",") if kv.strip())
    tmp_dir = Path(tempfile.mkdtemp(prefix="prism_mix_real_smoke_"))
    try:
        for arm, fdir_s in arm_map.items():
            t0 = time.time()
            seed_all(0)
            gp = GpuPackMixGild(Path(fdir_s), args.labels_dir, args.pool_path, arm, 2026, dev)
            model = E2EFactorModel(
                gp.n_feat,
                seq_len=gp.model_seq_len,
                pred_len=gp.model_seq_len,
                beta_from=HP_MIX["beta_from"],
                detach_common=HP_MIX["detach_common"],
                dropout=HP_MIX["dropout"],
                feature_dropout=HP_MIX["feature_dropout"],
                n_aux=len(EXTRA_H),
            ).to(dev)
            hp = {**HP_MIX, "max_epochs": 1}
            ckpt = tmp_dir / f"{arm}_s0.pt"
            fit_with_resume(model, gp, ckpt_path=ckpt, log_path=tmp_dir / f"{arm}.jsonl", hp=hp, extra_meta={"smoke": True})
            pred = predict_test(model, gp)
            peak_mib = torch.cuda.max_memory_allocated(dev) / (1024**2) if dev.type == "cuda" else 0.0
            log(f"[real-smoke {arm}] 1 epoch PASS: rows={len(pred):,}, peak_gpu={peak_mib:.0f} MiB, {time.time() - t0:.1f}s")
            del model, gp
            if dev.type == "cuda":
                torch.cuda.empty_cache()
                torch.cuda.reset_peak_memory_stats(dev)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return 0


def cmd_selftest(_args: argparse.Namespace) -> int:
    """本地 CPU 合成数据自测: 验证 IPO365 门禁 / 冷启动 2 轮 / 1 轮中断续训逐值一致 / 推理无 NaN。"""
    rng = np.random.default_rng(7)
    D, S, Fdim = 560, 48, 24
    tmp = Path(tempfile.mkdtemp(prefix="prism_mix_gild_selftest_"))
    try:
        dates = [str(d.date()) for d in pd.bdate_range("2014-01-02", periods=D)]
        syms = [f"{i:06d}.XSHG" for i in range(S)]
        d1_dir = tmp / "features" / "d1"
        w5_dir = tmp / "features" / "w5"
        lab_dir = tmp / "features" / "labels"
        pool_dir = tmp / "pools"
        for d in (d1_dir, w5_dir, lab_dir, pool_dir):
            d.mkdir(parents=True)

        feat = rng.normal(0.0, 2.0, size=(D, S, Fdim)).astype(np.float32)
        feat[rng.random(feat.shape) < 0.02] = np.nan
        member = rng.random((D, S)) > 0.05
        member[:60, :6] = False  # 模拟上市不满 365d 新股
        labels = rng.normal(0.0, 0.04, size=(D, S, 20)).astype(np.float32)
        labels[-22:] = np.nan
        labels[~member] = np.nan
        sw1 = rng.integers(0, 6, size=(D, S), dtype=np.int16)
        sw1[:, :2] = -1
        first_idx = np.zeros(S, dtype=np.int32)

        np.save(d1_dir / "feat_raw.npy", feat)
        np.save(d1_dir / "first_idx.npy", first_idx)
        np.save(lab_dir / "labels.npy", labels)
        np.save(lab_dir / "sw1_code.npy", sw1)
        dt_idx = pd.DatetimeIndex(pd.to_datetime(dates))
        pool_df = pd.DataFrame(member, index=dt_idx, columns=syms)
        pool_df.index = pd.MultiIndex.from_arrays([dt_idx, dt_idx], names=["ann_date", "biz_date"])
        pool_path = pool_dir / "ALL.parquet"
        pool_df.to_parquet(pool_path)
        ur = {
            "exclude_suspended": True,
            "exclude_st": True,
            "min_listing_days_calendar": 365,
            "label_masked_to_member": True,
        }
        d1_meta = {
            "source": "synthetic",
            "dates": dates,
            "symbols": syms,
            "feature_names": [f"f{i}" for i in range(Fdim)],
            "bars_per_day": 1,
            "step_days": 1,
            "complete": True,
        }
        atomic_json(d1_meta, d1_dir / "meta.json")
        atomic_json(
            {
                "source": "synthetic",
                "universe_matrix": "gild_cn_eq_stock_universe_1d_tradable_ipo365_member",
                "universe_rules": ur,
                "dates": dates,
                "symbols": syms,
                "n_labels": 20,
                "complete": True,
            },
            lab_dir / "meta.json",
        )

        np.save(w5_dir / "feat_bars.npy", feat * 0.9)
        np.save(w5_dir / "first_idx_bar.npy", first_idx)
        atomic_json(
            {
                **d1_meta,
                "freq": "w5",
                "bars_per_day": 1,
                "step_days": 5,
            },
            w5_dir / "meta.json",
        )

        # 1) 验证冷启动 2 轮 vs 1 轮中断后原地续训到第 2 轮逐值一致
        hp_test = {**HP_MIX, "max_epochs": 2, "patience": 5}
        for arm, fdir in (("d1", d1_dir), ("w5", w5_dir)):
            dev = torch.device("cpu")
            seed_all(123)
            gp1 = GpuPackMixGild(fdir, lab_dir, pool_path, arm, 2016, dev, min_n=10, train_start="2014-03-01", embargo=20)
            m1 = E2EFactorModel(Fdim, seq_len=20, pred_len=20, beta_from="state", detach_common=True, feature_dropout=0.2, n_aux=2)
            ck1 = tmp / f"direct_{arm}.pt"
            fit_with_resume(m1, gp1, ckpt_path=ck1, log_path=tmp / f"direct_{arm}.jsonl", hp=hp_test, extra_meta={"arm": arm})
            assert not ck1.with_name(ck1.name + ".resume.pt").exists(), "正式落盘后未删除断点"

            seed_all(123)
            gp2 = GpuPackMixGild(fdir, lab_dir, pool_path, arm, 2016, dev, min_n=10, train_start="2014-03-01", embargo=20)
            m2 = E2EFactorModel(Fdim, seq_len=20, pred_len=20, beta_from="state", detach_common=True, feature_dropout=0.2, n_aux=2)
            ck2 = tmp / f"resumed_{arm}.pt"
            fit_with_resume(
                m2, gp2, ckpt_path=ck2, log_path=tmp / f"resumed_{arm}.jsonl", hp=hp_test, extra_meta={"arm": arm}, interrupt_after_epoch=1
            )
            assert ck2.with_name(ck2.name + ".resume.pt").exists(), "中断后未生成断点"
            # 模拟全新进程: 故意打乱随机种子, 从断点恢复
            seed_all(999)
            m3 = E2EFactorModel(Fdim, seq_len=20, pred_len=20, beta_from="state", detach_common=True, feature_dropout=0.2, n_aux=2)
            fit_with_resume(m3, gp2, ckpt_path=ck2, log_path=tmp / f"resumed_{arm}.jsonl", hp=hp_test, extra_meta={"arm": arm})
            assert not ck2.with_name(ck2.name + ".resume.pt").exists()

            s_dir = torch.load(ck1, map_location="cpu", weights_only=False)
            s_res = torch.load(ck2, map_location="cpu", weights_only=False)
            for k in s_dir["model"]:
                assert torch.allclose(s_dir["model"][k], s_res["model"][k], atol=1e-6), f"{arm} 续训权重不一致: {k}"
            p_dir = predict_test(m1, gp1)
            p_res = predict_test(m3, gp2)
            assert np.allclose(p_dir["pred"].to_numpy(), p_res["pred"].to_numpy(), atol=1e-6)

        log("SELFTEST PASS (d1/w5 IPO365门禁 + 2轮直跑==1轮中断续训逐值一致 + 断点清理 + 预测有限无重复)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PRISM-VQ 纯聚源 + IPO365 MIX 训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-seed")
    p_tr.add_argument("--arm", required=True, choices=("d1", "w5", "m30"))
    p_tr.add_argument("--year", type=int, required=True)
    p_tr.add_argument("--seed", type=int, required=True)
    p_tr.add_argument("--feat-dir", type=Path, required=True)
    p_tr.add_argument("--labels-dir", type=Path, required=True)
    p_tr.add_argument("--pool-path", type=Path, required=True)
    p_tr.add_argument("--round-dir", type=Path, required=True)
    p_tr.add_argument("--device", default="cuda:0")
    p_tr.add_argument("--min-n", type=int, default=MIN_N_DEFAULT)
    p_tr.add_argument("--train-start", default=TRAIN_START_DEFAULT)
    p_tr.add_argument("--max-epochs", type=int, default=0)

    p_ea = sub.add_parser("ensemble-arm")
    p_ea.add_argument("--arm", required=True, choices=("d1", "w5", "m30"))
    p_ea.add_argument("--round-dir", type=Path, required=True)
    p_ea.add_argument("--years", default=",".join(str(y) for y in range(2016, 2027)))
    p_ea.add_argument("--seeds", default="0,1,2,3,4")

    p_em = sub.add_parser("ensemble-mix")
    p_em.add_argument("--arms", default="d1,w5")
    p_em.add_argument("--round-dir", type=Path, required=True)

    p_sm = sub.add_parser("real-smoke")
    p_sm.add_argument("--arm-feats", required=True, help="如 d1=/path/d1,w5=/path/w5")
    p_sm.add_argument("--labels-dir", type=Path, required=True)
    p_sm.add_argument("--pool-path", type=Path, required=True)
    p_sm.add_argument("--device", default="cuda:0")

    sub.add_parser("selftest")

    args = ap.parse_args(argv)
    return {
        "train-seed": cmd_train_seed,
        "ensemble-arm": cmd_ensemble_arm,
        "ensemble-mix": cmd_ensemble_mix,
        "real-smoke": cmd_real_smoke,
        "selftest": cmd_selftest,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
