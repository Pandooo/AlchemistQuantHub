#!/usr/bin/env python3
"""FactorGCL r6 原版架构 (factor_r1.FactorGCL) + 标准股票池 (非停牌+非ST+上市满365自然日) 多回看窗口训练器。

覆盖四套原版 6ch 模型 (单向 2 层 GRU H=32 + 申万二级软级联超图 + 原版 MSE(y_total)+0.1*InfoNCE + val_mse_4h 早停):
  - orig_d1_l20 : 日线 20d (20 bar)
  - orig_d1_l60 : 日线 60d (60 bar, 论文原版)
  - orig_w5_l20 : 周线 20w (20 bar = 100 交易日, base_w5 原版)
  - orig_w5_l60 : 周线 60w (60 bar = 300 交易日, 需 w5 base_offset >= 300)

严格遵循 dl-train 全部工程与数据门禁:
  - 启动前强制校验 base_pack meta.json 的 universe_rules.min_listing_days_calendar >= 365 及 label_masked_to_member == True;
  - 预计算 SW2 静态超图坐标, 全 GPU 零步内同步;
  - 每轮原子落盘 resume.pt (含 4 类 RNG), 完结后写 best.pt (含 norm/universe_rules/code_sha256) 并清理断点;
  - 推理关闭梯度, 先原子写 parquet 再写 done.json。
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
import train_r2_mf as TMF  # noqa: E402
from factor_r1 import (  # noqa: E402
    FactorGCL,
    FactorGCLConfig,
    compute_factorgcl_loss,
    masked_mse_loss,
)

ARM_CFG: dict[str, dict[str, int | str]] = {
    "orig_d1_l20": {
        "kind": "d1_6ch",
        "seq_len_bars": 20,
        "fut_len_bars": 20,
        "step_days": 1,
    },
    "orig_d1_l60": {
        "kind": "d1_6ch",
        "seq_len_bars": 60,
        "fut_len_bars": 20,
        "step_days": 1,
    },
    "orig_w5_l20": {
        "kind": "w5_6ch",
        "seq_len_bars": 20,
        "fut_len_bars": 4,
        "step_days": 5,
    },
    "orig_w5_l60": {
        "kind": "w5_6ch",
        "seq_len_bars": 60,
        "fut_len_bars": 4,
        "step_days": 5,
    },
}

HP_ORIG: dict[str, Any] = {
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
    "patience": 20,
    "min_delta": 0.0,
    "grad_clip_norm": 1.0,
    "price_clip_hi": 10.0,
    "volume_clip_hi": 20.0,
    "purge_gap_idx": 22,
}


def log(msg: str) -> None:
    print(f"[factorgcl-r6-orig {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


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
        Path(FM.__file__).name: _sha256_file(Path(FM.__file__).resolve()),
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


class _GpuPackOrig:
    """全常驻 float32 GPU 包 + 强制 IPO365 标准股票池校验 + 预计算 SW2 超图下标。"""

    def __init__(
        self,
        arm: str,
        base_pack: Path,
        device: torch.device,
        w5_pack: Path | None = None,
    ) -> None:
        self.arm = arm
        self.acfg = ARM_CFG[arm]
        self.kind = str(self.acfg["kind"])
        self.device = device
        self.base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))

        # 硬门禁: 强制校验离线包已执行上市满 365 自然日 + ST + 停牌三项约束且标签已按成员掩码隔离
        ur = self.base_meta.get("universe_rules", {})
        assert int(ur.get("min_listing_days_calendar", 0)) >= 365, f"拒绝训练: base_pack 未满足上市满365自然日约束! {ur}"
        assert ur.get("exclude_st") is True and ur.get("exclude_suspended") is True, f"拒绝训练: 缺 ST/停牌约束 {ur}"
        assert ur.get("label_masked_to_member") is True, f"拒绝训练: 标签未按标准股票池掩码隔离 {ur}"

        self.dates: list[str] = self.base_meta["dates"]
        self.symbols: list[str] = self.base_meta["symbols"]
        self.n_days = len(self.dates)
        self.n_symbols = len(self.symbols)

        lab_full = np.ascontiguousarray(np.load(base_pack / "labels_std.npy"), dtype=np.float32)
        member_np = np.ascontiguousarray(np.load(base_pack / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(base_pack / "sw2_code.npy"), dtype=np.int64)
        assert not np.isfinite(lab_full[~member_np]).any(), "labels_std 非成员格含有限值!"

        self.member_np = member_np
        self.labels_std = torch.from_numpy(lab_full).to(device)
        self.labels_mask = torch.isfinite(self.labels_std)
        self.labels_std_safe = torch.where(self.labels_mask, self.labels_std, torch.zeros_like(self.labels_std))

        self.day_nodes: list[torch.Tensor] = []
        self.day_n_nodes: list[int] = []
        self.day_sw2_rows: list[torch.Tensor] = []
        self.day_sw2_cols: list[torch.Tensor] = []
        self.day_sw2_k: list[int] = []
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

        seq_l = int(self.acfg["seq_len_bars"])
        fut_l = int(self.acfg["fut_len_bars"])
        step = int(self.acfg["step_days"])
        self.hist_offsets = torch.arange(-(seq_l - 1) * step, 1, step, device=device, dtype=torch.long)
        self.fut_offsets = torch.arange(step, fut_l * step + 1, step, device=device, dtype=torch.long)

        if self.kind == "d1_6ch":
            self.base_offset = 0
            feat_np = np.ascontiguousarray(np.load(base_pack / "feat_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
        elif self.kind == "w5_6ch":
            assert w5_pack is not None
            w5_meta = json.loads((w5_pack / "meta.json").read_text(encoding="utf-8"))
            assert w5_meta["dates"] == self.dates and w5_meta["symbols"] == self.symbols
            self.base_offset = int(w5_meta["base_offset"])
            need_pre = (seq_l - 1) * step
            assert self.base_offset >= need_pre, f"{arm} 需要 base_offset>={need_pre}, 实际 {self.base_offset}"
            feat_np = np.ascontiguousarray(np.load(w5_pack / "feat_w5_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
        else:
            raise ValueError(f"未知 kind={self.kind}")

        self.norm = {
            "type": f"{self.kind}_window_relative_ipo365",
            "universe_matrix": self.base_meta.get("universe_matrix"),
            "universe_rules": ur,
            "base_offset": self.base_offset,
            "seq_len_bars": seq_l,
            "fut_len_bars": fut_l,
            "step_days": step,
        }


def _batch_gpu(
    gp: _GpuPackOrig,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    nodes = gp.day_nodes[day_idx]
    n_nodes = gp.day_n_nodes[day_idx]
    anchor_bar = day_idx + gp.base_offset
    h_idx = anchor_bar + gp.hist_offsets
    win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]
    x_hist, _ = TMF._normalize_window_gpu(win_h, HP_ORIG["price_clip_hi"], HP_ORIG["volume_clip_hi"])

    k_sw2 = gp.day_sw2_k[day_idx]
    beta_prior = torch.zeros((n_nodes, k_sw2), device=gp.device, dtype=x_hist.dtype)
    if k_sw2 > 0:
        beta_prior[gp.day_sw2_rows[day_idx], gp.day_sw2_cols[day_idx]] = 1.0

    y_std = gp.labels_std_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]
    if not need_fut:
        return x_hist, beta_prior, None, None, y_std, y_mask

    f_idx = anchor_bar + gp.fut_offsets
    win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]
    x_fut, fut_valid = TMF._normalize_window_gpu(win_f, HP_ORIG["price_clip_hi"], HP_ORIG["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_std, y_mask


@torch.no_grad()
def _eval_val_mse(model: FactorGCL, gp: _GpuPackOrig, val_days: list[int]) -> float:
    model.eval()
    mse_acc = torch.zeros((), device=gp.device)
    n_days = 0
    for d in val_days:
        if gp.day_n_nodes[d] < 20:
            continue
        xh, bp, _, _, ys, ym = _batch_gpu(gp, d, need_fut=False)
        pred = model.forward_infer(xh, bp)
        mse_acc = mse_acc + masked_mse_loss(pred, ys, ym)
        n_days += 1
    return float((mse_acc / float(max(n_days, 1))).cpu().item())


def fit_with_resume(
    gp: _GpuPackOrig,
    arm: str,
    split_name: str,
    seed: int,
    sp: dict[str, Any],
    round_dir: Path,
) -> Path:
    done_path = round_dir / "preds" / f"oos_{split_name}_s{seed}.done.json"
    out_pq = round_dir / "preds" / f"oos_{split_name}_s{seed}.parquet"
    if done_path.exists() and out_pq.exists():
        log(f"[{arm} {split_name} s{seed}] 已完成，跳过")
        return out_pq

    device = gp.device
    seed_all(seed)
    acfg = ARM_CFG[arm]
    need_pre = (int(acfg["seq_len_bars"]) - 1) * int(acfg["step_days"])
    min_d = max(0, need_pre - gp.base_offset)
    fut_span = int(acfg["fut_len_bars"]) * int(acfg["step_days"])
    max_fut_d = min(gp.n_days - 1, int(gp.feat_raw.shape[0]) - 1 - fut_span - gp.base_offset)

    tr_start = max(int(sp["train_start_idx"]), min_d)
    tr_end = min(int(sp["train_end_idx"]), max_fut_d)
    train_days = [d for d in range(tr_start, tr_end + 1) if gp.day_n_nodes[d] >= 20]
    val_days = [d for d in range(max(int(sp["val_start_idx"]), min_d), int(sp["val_end_idx"]) + 1) if gp.day_n_nodes[d] >= 20]
    test_days = [d for d in range(max(int(sp["test_start_idx"]), min_d), int(sp["test_end_idx"]) + 1) if gp.day_n_nodes[d] > 0]

    cfg = FactorGCLConfig(
        in_dim=HP_ORIG["in_dim"],
        hidden_dim=HP_ORIG["hidden_dim"],
        rnn_layers=HP_ORIG["rnn_layers"],
        num_hidden_factors=HP_ORIG["num_hidden_factors"],
        num_horizons=len(HP_ORIG["horizons"]),
        leaky_relu_slope=HP_ORIG["leaky_relu_slope"],
        rnn_dropout=HP_ORIG["rnn_dropout"],
        contrastive_tau=HP_ORIG["contrastive_tau"],
        contrastive_gamma=HP_ORIG["contrastive_gamma"],
    )
    model = FactorGCL(cfg).to(device)
    optimizer = torch.optim.Adam(
        model.parameters(),
        lr=HP_ORIG["lr"],
        betas=HP_ORIG["adam_betas"],
        weight_decay=HP_ORIG["weight_decay"],
    )

    ckpt_dir = round_dir / "checkpoints" / f"{split_name}_s{seed}"
    resume = ckpt_dir / "resume.pt"
    best_pt = ckpt_dir / "best.pt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    start_ep = 0
    best_val_mse = float("inf")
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
        best_val_mse = float(ck["best_val_mse"])
        best_ep = int(ck["best_epoch"])
        bad_epochs = int(ck["bad_epochs"])
        best_state = ck.get("best_state")
        history = list(ck.get("history", []))
        log(f"[{arm} {split_name} s{seed}] 断点恢复 ep={start_ep}, best_mse={best_val_mse:.5f}@{best_ep}")

    t_train = time.time()
    max_ep = int(HP_ORIG["max_epochs"])
    patience = int(HP_ORIG["patience"])

    for ep in range(start_ep, max_ep):
        t_ep = time.time()
        model.train()
        order = list(train_days)
        random.shuffle(order)

        acc_gpu = torch.zeros((3,), device=device)  # [tot, mse, cl]
        n_steps = 0
        for d in order:
            xh, bp, xf, fo, ys, ym = _batch_gpu(gp, d, need_fut=True)
            assert xf is not None and fo is not None
            optimizer.zero_grad(set_to_none=True)
            pred, zh, zf = model.forward_train(xh, bp, xf)
            loss, l_mse, l_cl = compute_factorgcl_loss(
                pred, ys, ym, zh, zf, fo,
                tau=cfg.contrastive_tau,
                gamma=cfg.contrastive_gamma,
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP_ORIG["grad_clip_norm"])
            optimizer.step()
            acc_gpu = acc_gpu + torch.stack([loss.detach(), l_mse.detach(), l_cl.detach()])
            n_steps += 1

        tr_vals = (acc_gpu / max(n_steps, 1)).cpu().tolist()
        val_mse = _eval_val_mse(model, gp, val_days)

        improved = math.isfinite(val_mse) and (val_mse < best_val_mse - HP_ORIG["min_delta"])
        if improved or best_state is None:
            if improved:
                best_val_mse = val_mse
                best_ep = ep
                bad_epochs = 0
            best_state = _clone_state_cpu(model)
        else:
            bad_epochs += 1

        rec = {
            "epoch": ep,
            "tr_loss": round(tr_vals[0], 5),
            "tr_mse": round(tr_vals[1], 5),
            "tr_cl": round(tr_vals[2], 5),
            "val_mse": round(val_mse, 5),
            "sec": round(time.time() - t_ep, 2),
        }
        history.append(rec)

        _atomic_torch_save(
            {
                "epoch": ep,
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "rng": _rng_state_snapshot(),
                "best_val_mse": best_val_mse,
                "best_epoch": best_ep,
                "bad_epochs": bad_epochs,
                "best_state": best_state,
                "history": history,
            },
            resume,
        )

        if ep == 0 or improved or (ep + 1) % 10 == 0 or bad_epochs >= patience:
            log(
                f"[{arm} {split_name} s{seed}] ep={ep:03d} ({rec['sec']:.1f}s) "
                f"tr={rec['tr_loss']:.4f}(mse={rec['tr_mse']:.4f} cl={rec['tr_cl']:.3f}) "
                f"val_mse={val_mse:.5f} best={best_val_mse:.5f}@{best_ep} bad={bad_epochs}/{patience}"
            )
        if bad_epochs >= patience:
            break

    assert best_state is not None
    _atomic_torch_save(
        {
            "arm": arm,
            "split": split_name,
            "seed": seed,
            "best_epoch": best_ep,
            "best_val_mse": best_val_mse,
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
    rows_p: list[np.ndarray] = []
    sym_arr = np.asarray(gp.symbols, dtype=object)

    with torch.no_grad():
        for d in test_days:
            nodes_np = np.flatnonzero(gp.member_np[d])
            if nodes_np.size == 0:
                continue
            xh, bp, _, _, _, _ = _batch_gpu(gp, d, need_fut=False)
            pred = model.forward_infer(xh, bp)
            rows_d.append(np.full(nodes_np.size, gp.dates[d], dtype=object))
            rows_s.append(sym_arr[nodes_np])
            rows_p.append(pred.detach().cpu().numpy().astype(np.float32))

    mat_p = np.concatenate(rows_p, axis=0)
    assert np.isfinite(mat_p).all(), f"推理含非有限值: {arm} {split_name} s{seed}"
    df_out = pd.DataFrame(
        {
            "date": np.concatenate(rows_d, axis=0),
            "symbol": np.concatenate(rows_s, axis=0),
            "pred_1d": mat_p[:, 0],
            "pred_5d": mat_p[:, 1],
            "pred_10d": mat_p[:, 2],
            "pred_20d": mat_p[:, 3],
        }
    )
    _atomic_parquet(df_out, out_pq)

    done_meta = {
        "arm": arm,
        "split": split_name,
        "seed": seed,
        "best_epoch": best_ep,
        "best_val_mse": round(best_val_mse, 6),
        "n_rows": int(len(df_out)),
        "elapsed_sec": round(time.time() - t_train, 2),
        "norm_type": gp.norm["type"],
        "out_sha256": _sha256_file(out_pq),
        "best_pt_sha256": _sha256_file(best_pt),
    }
    atomic_json(done_meta, done_path)
    resume.unlink(missing_ok=True)
    log(f"[{arm} {split_name} s{seed}] 完成 best_mse={best_val_mse:.5f}@{best_ep}, rows={len(df_out)}, {done_meta['elapsed_sec']}s")
    return out_pq


def train_split_seeds(
    arm: str,
    split_name: str,
    seeds: list[int],
    base_pack: Path,
    round_dir: Path,
    device_str: str,
    w5_pack: Path | None = None,
) -> None:
    pending = [
        sd for sd in seeds
        if not ((round_dir / "preds" / f"oos_{split_name}_s{sd}.done.json").exists()
                and (round_dir / "preds" / f"oos_{split_name}_s{sd}.parquet").exists())
    ]
    if not pending:
        log(f"[{arm} {split_name}] 全 {len(seeds)} 种子已完成，跳过")
        return
    device = torch.device(device_str if torch.cuda.is_available() else "cpu")
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    sp = TMF._compute_r2_splits(base_meta["dates"], HP_ORIG["purge_gap_idx"])[split_name]
    gp = _GpuPackOrig(arm=arm, base_pack=base_pack, device=device, w5_pack=w5_pack)
    for sd in pending:
        fit_with_resume(gp, arm, split_name, sd, sp, round_dir)


def _eval_ic(df: pd.DataFrame, col: str, lab_mat: np.ndarray, d_map: dict[str, int], s_map: dict[str, int], h_idx: int) -> dict[str, float]:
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
    cols = ["pred_1d", "pred_5d", "pred_10d", "pred_20d"]

    frames = []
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
                assert len(df) == len(base_df)
                rank_acc = rank_acc + ranks
        assert base_df is not None and rank_acc is not None
        rm = (rank_acc / float(len(seeds))).astype(np.float32)
        for ci, c in enumerate(cols):
            base_df[c] = rm[:, ci]
        frames.append(base_df)

    df_ens = pd.concat(frames, ignore_index=True)
    out_ens = round_dir / "preds" / "oos_ensemble.parquet"
    _atomic_parquet(df_ens, out_ens)

    lab_std = np.load(base_pack / "labels_std.npy")
    d_map = {d: i for i, d in enumerate(base_meta["dates"])}
    s_map = {s: i for i, s in enumerate(base_meta["symbols"])}
    metrics = {hn: _eval_ic(df_ens, f"pred_{hn}", lab_std, d_map, s_map, hi) for hi, hn in enumerate(("1d", "5d", "10d", "20d"))}
    summary = {
        "arm": arm,
        "universe_matrix": base_meta.get("universe_matrix"),
        "universe_rules": base_meta.get("universe_rules"),
        "seeds": seeds,
        "n_rows": int(len(df_ens)),
        "date_range": [str(df_ens["date"].min()), str(df_ens["date"].max())],
        "metrics": metrics,
        "out_ensemble_sha256": _sha256_file(out_ens),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    atomic_json(summary, round_dir / "metrics" / "ic_summary.json")
    m20 = metrics["20d"]
    log(f"[{arm}] 5 种子集成完成 ({len(df_ens)} 行) | 20d IC={m20['pearson_ic']:.4f} rIC={m20['rank_ic']:.4f} (rICIR={m20['rank_icir']:.3f})")
    return out_ens


def run_real_smoke(base_pack: Path, arms: list[str], w5_pack: Path | None, device_str: str = "cuda:0") -> None:
    device = torch.device(device_str if torch.cuda.is_available() else "cpu")
    run_selftest(str(device))
    base_meta = json.loads((base_pack / "meta.json").read_text(encoding="utf-8"))
    sp = TMF._compute_r2_splits(base_meta["dates"], HP_ORIG["purge_gap_idx"])["y2026"]

    for arm in arms:
        t0 = time.time()
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(device)
        acfg = ARM_CFG[arm]
        gp = _GpuPackOrig(arm=arm, base_pack=base_pack, device=device, w5_pack=w5_pack if acfg["kind"] == "w5_6ch" else None)
        model = FactorGCL(FactorGCLConfig()).to(device)
        opt = torch.optim.Adam(model.parameters(), lr=HP_ORIG["lr"])
        d0 = max(int(sp["train_end_idx"]) - 15, 0)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        ts = time.time()
        last_loss = None
        for k in range(10):
            xh, bp, xf, fo, ys, ym = _batch_gpu(gp, d0 + k, need_fut=True)
            assert xf is not None and fo is not None
            opt.zero_grad(set_to_none=True)
            pred, zh, zf = model.forward_train(xh, bp, xf)
            loss, l_mse, l_cl = compute_factorgcl_loss(pred, ys, ym, zh, zf, fo)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP_ORIG["grad_clip_norm"])
            opt.step()
            last_loss = (loss, l_mse, l_cl)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        ms = (time.time() - ts) * 100.0
        assert last_loss is not None and all(torch.isfinite(x) for x in last_loss)
        vm = _eval_val_mse(model, gp, [int(sp["val_start_idx"]) + k for k in range(5)])
        assert math.isfinite(vm)
        peak = torch.cuda.max_memory_allocated(device) / (1024**2) if device.type == "cuda" else 0.0
        log(f"[REAL-SMOKE PASS] {arm} (y2026): x_hist={tuple(xh.shape)} loss={float(last_loss[0].item()):.4f} peak={peak:.0f} MiB step={ms:.1f} ms/day ({time.time()-t0:.1f}s)")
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
    xh = torch.randn((n, 60, 6), device=device)
    xf = torch.randn((n, 20, 6), device=device)
    with tempfile.TemporaryDirectory() as td:
        seed_all(7)
        m1 = FactorGCL(FactorGCLConfig()).to(device)
        o1 = torch.optim.Adam(m1.parameters(), lr=1e-3)
        for si in range(2):
            o1.zero_grad(set_to_none=True)
            p, zh, zf = m1.forward_train(xh, bp, xf)
            loss, *_ = compute_factorgcl_loss(p, yt, ym, zh, zf, fo)
            loss.backward()
            o1.step()
            if si == 0:
                _atomic_torch_save({"m": m1.state_dict(), "o": o1.state_dict(), "rng": _rng_state_snapshot()}, Path(td) / "r.pt")
        m2 = FactorGCL(FactorGCLConfig()).to(device)
        o2 = torch.optim.Adam(m2.parameters(), lr=1e-3)
        sv = torch.load(Path(td) / "r.pt", map_location=device, weights_only=False)
        m2.load_state_dict(sv["m"])
        o2.load_state_dict(sv["o"])
        _restore_rng_state(sv["rng"])
        o2.zero_grad(set_to_none=True)
        p, zh, zf = m2.forward_train(xh, bp, xf)
        loss, *_ = compute_factorgcl_loss(p, yt, ym, zh, zf, fo)
        loss.backward()
        o2.step()
        diff = max(float((a - b).abs().max().item()) for a, b in zip(m1.parameters(), m2.parameters()))
        assert diff < 1e-6, f"resume_diff={diff}"
    log(f"selftest PASS (device={device}, orig FactorGCL 60bar finite, resume_diff={diff:.2e})")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r6 原版日/周线 (20/60) + IPO365 标准池训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-split")
    p_tr.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_tr.add_argument("--split", required=True)
    p_tr.add_argument("--seeds", default="0,1,2,3,4")
    p_tr.add_argument("--base-pack", type=Path, required=True)
    p_tr.add_argument("--w5-pack", type=Path, default=None)
    p_tr.add_argument("--round-dir", type=Path, required=True)
    p_tr.add_argument("--device", default="cuda:0")

    p_ens = sub.add_parser("ensemble")
    p_ens.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_ens.add_argument("--seeds", default="0,1,2,3,4")
    p_ens.add_argument("--base-pack", type=Path, required=True)
    p_ens.add_argument("--round-dir", type=Path, required=True)

    p_sm = sub.add_parser("real-smoke")
    p_sm.add_argument("--arms", default="orig_d1_l20,orig_d1_l60,orig_w5_l20,orig_w5_l60")
    p_sm.add_argument("--base-pack", type=Path, required=True)
    p_sm.add_argument("--w5-pack", type=Path, default=None)
    p_sm.add_argument("--device", default="cuda:0")

    p_st = sub.add_parser("selftest")
    p_st.add_argument("--device", default="cpu")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest(args.device)
    elif args.cmd == "real-smoke":
        run_real_smoke(args.base_pack, [a.strip() for a in args.arms.split(",") if a.strip()], args.w5_pack, args.device)
    elif args.cmd == "train-split":
        train_split_seeds(args.arm, args.split, [int(s) for s in args.seeds.split(",") if s.strip()],
                          args.base_pack, args.round_dir, args.device, args.w5_pack)
    elif args.cmd == "ensemble":
        ensemble_arm(args.arm, [int(s) for s in args.seeds.split(",") if s.strip()], args.base_pack, args.round_dir)


if __name__ == "__main__":
    main()
