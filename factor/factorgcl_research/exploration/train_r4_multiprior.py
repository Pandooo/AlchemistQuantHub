#!/usr/bin/env python3
"""FactorGCL r4 双先验软级联超图 (Barra-APT Multi-Prior) GPU 训练/推理/集成/自测脚本 (P14 完备)。

支持两个受控研究臂 (全部严格 2016–2026 每年冷启动 × 0–4 五种子):
  - mp_w5_6ch  : 6 维原始量价滑动周线 (feat_drop=0.0, wd=0.0) + 行业+六风格双先验软超图 + L_orth=0.05 + [5,10,20]
  - mp_w5_a158 : 158 维周线 Alpha158 IPCA 特征 (feat_drop=0.20, wd=1e-4) + 行业+六风格双先验软超图 + L_orth=0.05 + [5,10,20]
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
import factor_r4_multiprior as FMP  # noqa: E402
import train_r3_apt as T3  # noqa: E402
from factor_r4_multiprior import (  # noqa: E402
    FactorGCLMPConfig,
    FactorGCLMultiPrior,
    compute_mp_loss,
)

ARM_CFG: dict[str, dict[str, Any]] = {
    "mp_w5_6ch": {
        "kind": "w5_6ch",
        "in_dim": 6,
        "hidden_dim": 32,
        "seq_len_bars": 20,
        "fut_len_bars": 4,
        "step_days": 5,
        "feat_drop": 0.0,
        "use_input_bn": True,
        "lr": 1e-3,
        "weight_decay": 0.0,
        "max_epochs": 100,
        "patience": 20,
    },
    "mp_w5_a158": {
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

HP_MP: dict[str, Any] = {
    "rnn_layers": 2,
    "num_hidden_factors": 32,
    "horizons": (5, 10, 20),
    "horizon_cols": (1, 2, 3),
    "leaky_relu_slope": 0.01,
    "rnn_dropout": 0.0,
    "contrastive_tau": 0.1,
    "contrastive_gamma": 0.1,
    "orth_lambda": 0.05,
    "adam_betas": (0.9, 0.999),
    "min_delta": 0.0,
    "grad_clip_norm": 1.0,
    "price_clip_hi": 10.0,
    "volume_clip_hi": 20.0,
    "purge_gap_idx": 22,
}


def log(msg: str) -> None:
    print(f"[factorgcl-r4 {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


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


class _GpuPackMP:
    """将特征面板、3 周期标签、SW2 行业 + 六维风格三分位超图全部常驻 GPU。"""

    def __init__(
        self,
        arm: str,
        base_pack: Path,
        style_npy: Path,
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

        lab_full = np.ascontiguousarray(np.load(base_pack / "labels_std.npy"), dtype=np.float32)
        member_np = np.ascontiguousarray(np.load(base_pack / "member.npy"), dtype=bool)
        sw2_np = np.ascontiguousarray(np.load(base_pack / "sw2_code.npy"), dtype=np.int64)
        style_np = np.ascontiguousarray(np.load(style_npy), dtype=np.int8)  # [D, S, 6]
        assert style_np.shape[:2] == (self.n_days, self.n_symbols), f"style6 形状不匹配: {style_np.shape}"

        lab_3h = np.ascontiguousarray(lab_full[:, :, HP_MP["horizon_cols"]], dtype=np.float32)
        self.member_np = member_np
        self.labels_raw = torch.from_numpy(lab_3h).to(device)
        self.labels_mask = torch.isfinite(self.labels_raw)
        self.labels_raw_safe = torch.where(self.labels_mask, self.labels_raw, torch.zeros_like(self.labels_raw))
        self.sw2_code = torch.from_numpy(sw2_np).to(device)
        self.style_terc = torch.from_numpy(style_np).to(device)  # int8 [D, S, 6]
        self.n_styles = int(style_np.shape[2])
        self.day_nodes: list[torch.Tensor] = [
            torch.from_numpy(np.flatnonzero(member_np[d]).astype(np.int64)).to(device)
            for d in range(self.n_days)
        ]

        step = int(self.acfg["step_days"])
        seq_l = int(self.acfg["seq_len_bars"])
        fut_l = int(self.acfg["fut_len_bars"])
        self.hist_offsets = torch.arange(-(seq_l - 1) * step, 1, step, device=device, dtype=torch.long)
        self.fut_offsets = torch.arange(step, fut_l * step + 1, step, device=device, dtype=torch.long)

        self.norm: dict[str, Any] = {}
        self.style_sha256 = _sha256_file(style_npy)
        self.base_pack_sha256 = _sha256_file(base_pack / "meta.json")

        if self.kind == "w5_6ch":
            assert mf_pack is not None
            mf_meta = json.loads((mf_pack / "meta.json").read_text(encoding="utf-8"))
            assert mf_meta["dates"] == self.dates and mf_meta["symbols"] == self.symbols
            self.base_offset = int(mf_meta.get("base_offset", 0))
            feat_np = np.ascontiguousarray(np.load(mf_pack / "feat_w5_raw.npy"), dtype=np.float32)
            self.feat_raw = torch.from_numpy(feat_np).to(device)
            self.feat_is_prenorm = False
            self.norm = {"type": "w5_6ch_window_relative"}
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
        pre_days = min(first_base_idx_in_a, 105)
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


def _batch_gpu_mp(
    gp: _GpuPackMP,
    day_idx: int,
    need_fut: bool = True,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, torch.Tensor | None, torch.Tensor, torch.Tensor]:
    """全 GPU 实时切片: 拼装 [SW2 行业超边 | 六风格三分位超边 (18列)] 双先验矩阵。"""
    nodes = gp.day_nodes[day_idx]
    n_nodes = nodes.shape[0]
    anchor_bar = day_idx + gp.base_offset
    h_idx = anchor_bar + gp.hist_offsets
    win_h = gp.feat_raw[h_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_hist = win_h.float()
    else:
        x_hist, _ = T3._normalize_6ch_gpu(win_h, HP_MP["price_clip_hi"], HP_MP["volume_clip_hi"])

    # 1) SW2 行业超边 [N, K_sw2]
    codes = gp.sw2_code[day_idx, nodes]
    valid_c = codes >= 0
    if valid_c.any():
        uniq_c, inv = torch.unique(codes[valid_c], sorted=True, return_inverse=True)
        h_sw2 = torch.zeros((n_nodes, uniq_c.shape[0]), device=gp.device, dtype=x_hist.dtype)
        row_ids = torch.nonzero(valid_c, as_tuple=False).squeeze(-1)
        h_sw2[row_ids, inv] = 1.0
    else:
        h_sw2 = torch.zeros((n_nodes, 0), device=gp.device, dtype=x_hist.dtype)

    # 2) 六维风格三分位超边 [N, 18] (完全在 GPU 上矢量化构造, 零主机同步)
    st = gp.style_terc[day_idx, nodes].long()  # [N, 6] in {-1, 0, 1, 2}
    h_style = torch.zeros((n_nodes, gp.n_styles * 3), device=gp.device, dtype=x_hist.dtype)
    for fi in range(gp.n_styles):
        col = st[:, fi]
        ok_f = col >= 0
        if ok_f.any():
            r_idx = torch.nonzero(ok_f, as_tuple=False).squeeze(-1)
            c_idx = fi * 3 + col[ok_f]
            h_style[r_idx, c_idx] = 1.0

    beta_prior = torch.cat([h_sw2, h_style], dim=1)  # [N, K_sw2 + 18]
    y_raw = gp.labels_raw_safe[day_idx, nodes]
    y_mask = gp.labels_mask[day_idx, nodes]

    if not need_fut:
        return x_hist, beta_prior, None, None, y_raw, y_mask

    f_idx = anchor_bar + gp.fut_offsets
    win_f = gp.feat_raw[f_idx.unsqueeze(0), nodes.unsqueeze(1)]
    if gp.feat_is_prenorm:
        x_fut = win_f.float()
        fut_valid = (x_fut.abs().sum(dim=(1, 2)) > 0)
    else:
        x_fut, fut_valid = T3._normalize_6ch_gpu(win_f, HP_MP["price_clip_hi"], HP_MP["volume_clip_hi"])
    return x_hist, beta_prior, x_fut, fut_valid, y_raw, y_mask


def _evaluate_val(model: FactorGCLMultiPrior, gp: _GpuPackMP, val_days: list[int]) -> tuple[float, float]:
    model.eval()
    tot_loss = 0.0
    n_ok = 0
    ic_list: list[float] = []
    with torch.no_grad():
        for d in val_days:
            if gp.day_nodes[d].shape[0] < 10:
                continue
            x_h, bp, _, _, y_raw, y_m = _batch_gpu_mp(gp, d, need_fut=False)
            y_tot, _, _ = model.forward_infer_decomp(x_h, bp)
            l_mse = FM1.masked_mse_loss(y_tot, y_raw, y_m)
            if torch.isfinite(l_mse):
                tot_loss += float(l_mse.item())
                n_ok += 1
            m20 = y_m[:, 2]
            if int(m20.sum()) >= 30:
                p, t = y_tot[m20, 2], y_raw[m20, 2]
                pc, tc = p - p.mean(), t - t.mean()
                ic_list.append(float((pc * tc).sum().item() / (pc.pow(2).sum().sqrt() * tc.pow(2).sum().sqrt()).clamp_min(1e-12).item()))
    return tot_loss / max(n_ok, 1), (float(np.mean(ic_list)) if ic_list else 0.0)


def train_one(gp: _GpuPackMP, split: dict[str, Any], seed: int, ckpt_path: Path) -> Path:
    seed_all(seed)
    acfg = gp.acfg
    cfg = FactorGCLMPConfig(
        in_dim=acfg["in_dim"],
        hidden_dim=acfg["hidden_dim"],
        rnn_layers=HP_MP["rnn_layers"],
        num_hidden_factors=HP_MP["num_hidden_factors"],
        num_horizons=len(HP_MP["horizons"]),
        leaky_relu_slope=HP_MP["leaky_relu_slope"],
        rnn_dropout=HP_MP["rnn_dropout"],
        feat_drop=acfg["feat_drop"],
        contrastive_tau=HP_MP["contrastive_tau"],
        contrastive_gamma=HP_MP["contrastive_gamma"],
        orth_lambda=HP_MP["orth_lambda"],
        use_input_bn=acfg["use_input_bn"],
    )
    model = FactorGCLMultiPrior(cfg).to(gp.device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=acfg["lr"], betas=HP_MP["adam_betas"], weight_decay=acfg["weight_decay"]
    )

    tr_si, tr_ei = split["train_start_idx"], split["train_end_idx"]
    va_si, va_ei = split["val_start_idx"], split["val_end_idx"]
    min_anchor = (acfg["seq_len_bars"] - 1) * acfg["step_days"] - gp.base_offset
    train_days = [d for d in range(max(tr_si, min_anchor), tr_ei + 1) if gp.day_nodes[d].shape[0] >= 10]
    val_days = [d for d in range(max(va_si, min_anchor), va_ei + 1) if gp.day_nodes[d].shape[0] >= 10]
    assert max(train_days) + 21 < min(val_days)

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
        log(f"[{gp.arm} {split['name']} s{seed}] 恢复断点 ep={start_epoch} best={best_val:.6f}@{best_epoch}")

    max_ep, patience = int(acfg["max_epochs"]), int(acfg["patience"])
    for epoch in range(start_epoch, max_ep):
        t_ep = time.time()
        model.train()
        order = list(train_days)
        random.shuffle(order)

        s_tot = torch.zeros((), device=gp.device)
        s_mse = torch.zeros((), device=gp.device)
        s_cl = torch.zeros((), device=gp.device)
        s_orth = torch.zeros((), device=gp.device)
        n_steps = 0
        for d in order:
            x_h, bp, x_f, f_ok, y_raw, y_m = _batch_gpu_mp(gp, d, need_fut=True)
            if not y_m.any():
                continue
            optimizer.zero_grad(set_to_none=True)
            y_tot, z_h, z_f, beta_h = model.forward_train(x_h, bp, x_f)
            loss, l_mse, l_cl, l_orth = compute_mp_loss(
                y_tot, y_raw, y_m, z_h, z_f, f_ok, beta_h,
                tau=cfg.contrastive_tau, gamma=cfg.contrastive_gamma, orth_lambda=cfg.orth_lambda,
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), HP_MP["grad_clip_norm"])
            optimizer.step()
            s_tot = s_tot + loss.detach()
            s_mse = s_mse + l_mse.detach()
            s_cl = s_cl + l_cl.detach()
            s_orth = s_orth + l_orth.detach()
            n_steps += 1

        v_tot, v_mse, v_cl, v_orth = torch.stack([s_tot, s_mse, s_cl, s_orth]).div(float(max(n_steps, 1))).cpu().tolist()
        if not math.isfinite(v_tot):
            raise RuntimeError(f"[{gp.arm} {split['name']} s{seed}] ep={epoch} loss 非有限!")

        ep_val, ep_ic = _evaluate_val(model, gp, val_days)
        improved = ep_val < (best_val - HP_MP["min_delta"])
        if improved:
            best_val, best_epoch, bad_epochs = ep_val, epoch, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad_epochs += 1

        history.append({
            "epoch": epoch, "tr_loss": round(v_tot, 6), "tr_mse": round(v_mse, 6),
            "tr_cl": round(v_cl, 6), "tr_orth": round(v_orth, 6),
            "val_mse": round(ep_val, 6), "val_ic20": round(ep_ic, 5), "sec": round(time.time() - t_ep, 2),
        })
        if epoch == 0 or (epoch + 1) % 5 == 0 or improved or bad_epochs >= patience:
            log(f"[{gp.arm} {split['name']} s{seed}] ep={epoch:03d} tr={v_tot:.4f}(mse={v_mse:.4f} cl={v_cl:.3f} orth={v_orth:.4f}) val={ep_val:.5f} ic20={ep_ic:.4f} best={best_val:.5f}@{best_epoch} bad={bad_epochs}/{patience}")

        _atomic_torch_save({
            "epoch": epoch, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
            "best_val": best_val, "best_epoch": best_epoch, "bad_epochs": bad_epochs,
            "best_state": best_state, "history": history, "rng": _rng_state_snapshot(),
        }, resume)
        if bad_epochs >= patience:
            log(f"[{gp.arm} {split['name']} s{seed}] 早停 ep={epoch} (best={best_val:.6f}@{best_epoch})")
            break

    if best_state is None:
        best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
    _atomic_torch_save({
        "model": {k: v.cpu() for k, v in best_state.items()},
        "cfg": cfg.__dict__, "arm": gp.arm, "split": split, "seed": seed,
        "best_epoch": best_epoch, "best_val_mse": best_val, "history": history,
        "norm": gp.norm, "style_sha256": gp.style_sha256, "base_pack_sha256": gp.base_pack_sha256,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ckpt_path)
    resume.unlink(missing_ok=True)
    return ckpt_path


def predict_one(gp: _GpuPackMP, split: dict[str, Any], seed: int, ckpt_path: Path, pred_path: Path) -> Path:
    assert split["val_end_idx"] + 21 < split["test_start_idx"]
    ckpt = torch.load(ckpt_path, map_location=gp.device, weights_only=False)
    model = FactorGCLMultiPrior(FactorGCLMPConfig(**ckpt["cfg"])).to(gp.device)
    model.load_state_dict(ckpt["model"])
    model.eval()

    rows: list[pd.DataFrame] = []
    with torch.no_grad():
        for d in range(split["test_start_idx"], split["test_end_idx"] + 1):
            nodes_t = gp.day_nodes[d]
            if nodes_t.shape[0] == 0:
                continue
            x_h, bp, _, _, _, _ = _batch_gpu_mp(gp, d, need_fut=False)
            yt, ye, ya = model.forward_infer_decomp(x_h, bp)
            yt_n, ye_n, ya_n = yt.cpu().numpy(), ye.cpu().numpy(), ya.cpu().numpy()
            node_ids = nodes_t.cpu().numpy()
            rows.append(pd.DataFrame({
                "date": gp.dates[d],
                "symbol": [gp.symbols[i] for i in node_ids],
                "pred_5d": yt_n[:, 0].astype(np.float32), "pred_10d": yt_n[:, 1].astype(np.float32), "pred_20d": yt_n[:, 2].astype(np.float32),
                "ex_prior_5d": ye_n[:, 0].astype(np.float32), "ex_prior_10d": ye_n[:, 1].astype(np.float32), "ex_prior_20d": ye_n[:, 2].astype(np.float32),
                "alpha_5d": ya_n[:, 0].astype(np.float32), "alpha_10d": ya_n[:, 1].astype(np.float32), "alpha_20d": ya_n[:, 2].astype(np.float32),
            }))
    df = pd.concat(rows, ignore_index=True)
    for c in ("pred_20d", "ex_prior_20d", "alpha_20d"):
        assert np.isfinite(df[c].to_numpy()).all()
    _atomic_parquet(df, pred_path)
    atomic_json({
        "arm": gp.arm, "split": split["name"], "seed": seed, "n_rows": int(len(df)),
        "pred_sha256": _sha256_file(pred_path), "ckpt_sha256": _sha256_file(ckpt_path),
    }, pred_path.with_suffix(".done.json"))
    log(f"[{gp.arm} {split['name']} s{seed}] 推理完成 ({len(df)} 行)")
    return pred_path


def run_selftest(device_str: str = "auto") -> None:
    device = torch.device("cuda:0" if (device_str == "auto" and torch.cuda.is_available()) else ("cpu" if device_str == "auto" else device_str))
    seed_all(42)
    n, t_h, t_f = 64, 20, 4
    bp = torch.zeros((n, 8 + 18), device=device)
    bp[torch.arange(n, device=device), torch.randint(0, 8, (n,), device=device)] = 1.0
    for fi in range(6):
        bp[torch.arange(n, device=device), 8 + fi * 3 + torch.randint(0, 3, (n,), device=device)] = 1.0
    bp[0, :] = 0.0

    for in_d, use_bn in ((6, True), (158, False)):
        m = FactorGCLMultiPrior(FactorGCLMPConfig(in_dim=in_d, hidden_dim=32, use_input_bn=use_bn)).to(device)
        xh = torch.randn(n, t_h, in_d, device=device)
        xf = torch.randn(n, t_f, in_d, device=device)
        yr = torch.randn(n, 3, device=device)
        ym = torch.ones((n, 3), dtype=torch.bool, device=device)
        fo = torch.ones((n,), dtype=torch.bool, device=device)
        m.train()
        yt, zh, zf, bh = m.forward_train(xh, bp, xf)
        loss, *_ = compute_mp_loss(yt, yr, ym, zh, zf, fo, bh)
        assert torch.isfinite(loss)
        loss.backward()
        for p in m.parameters():
            if p.grad is not None:
                assert torch.isfinite(p.grad).all()
        m.eval()
        with torch.no_grad():
            yt_i, ye_i, ya_i = m.forward_infer_decomp(xh, bp)
            assert torch.isfinite(yt_i).all() and torch.isfinite(ye_i).all() and torch.isfinite(ya_i).all()

    with tempfile.TemporaryDirectory() as td:
        seed_all(7)
        cfg = FactorGCLMPConfig(in_dim=6, hidden_dim=16)
        m1 = FactorGCLMultiPrior(cfg).to(device)
        opt1 = torch.optim.AdamW(m1.parameters(), lr=1e-3)
        xh, xf, yr = torch.randn(n, t_h, 6, device=device), torch.randn(n, t_f, 6, device=device), torch.randn(n, 3, device=device)
        ym, fo = torch.ones((n, 3), dtype=torch.bool, device=device), torch.ones((n,), dtype=torch.bool, device=device)
        for st_i in range(2):
            opt1.zero_grad(set_to_none=True)
            yt, zh, zf, bh = m1.forward_train(xh, bp, xf)
            l, *_ = compute_mp_loss(yt, yr, ym, zh, zf, fo, bh)
            l.backward()
            opt1.step()
            if st_i == 0:
                _atomic_torch_save({"m": m1.state_dict(), "o": opt1.state_dict(), "rng": _rng_state_snapshot()}, Path(td) / "r.pt")
        m2 = FactorGCLMultiPrior(cfg).to(device)
        opt2 = torch.optim.AdamW(m2.parameters(), lr=1e-3)
        sv = torch.load(Path(td) / "r.pt", map_location=device, weights_only=False)
        m2.load_state_dict(sv["m"]); opt2.load_state_dict(sv["o"]); _restore_rng_state(sv["rng"])
        opt2.zero_grad(set_to_none=True)
        yt, zh, zf, bh = m2.forward_train(xh, bp, xf)
        l, *_ = compute_mp_loss(yt, yr, ym, zh, zf, fo, bh)
        l.backward()
        opt2.step()
        diff = max(float((p1 - p2).abs().max().item()) for p1, p2 in zip(m1.parameters(), m2.parameters()))
        assert diff == 0.0, f"resume_diff={diff}"
    log(f"selftest PASS (device={device}, 6ch+158ch dual-prior finite, resume_diff=0.00e+00)")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r4 双先验软级联超图训练器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train-pred")
    p_tr.add_argument("--arm", required=True, choices=tuple(ARM_CFG.keys()))
    p_tr.add_argument("--split", required=True)
    p_tr.add_argument("--seed", type=int, required=True)
    p_tr.add_argument("--base-pack", type=Path, required=True)
    p_tr.add_argument("--style-npy", type=Path, required=True)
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
    p_st.add_argument("--device", default="auto")

    args = ap.parse_args()
    if args.cmd == "selftest":
        run_selftest(args.device)
        return
    if args.cmd == "ensemble":
        seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
        T3.ensemble_arm(args.arm, seeds, args.base_pack, args.round_dir)
        return

    base_meta = json.loads((args.base_pack / "meta.json").read_text(encoding="utf-8"))
    splits = T3._compute_r2_splits(base_meta["dates"])
    sp = splits[args.split]
    ckpt_path = args.round_dir / "checkpoints" / f"{sp['name']}_s{args.seed}.pt"
    pred_path = args.round_dir / "preds" / f"oos_{sp['name']}_s{args.seed}.parquet"
    done_path = pred_path.with_suffix(".done.json")
    if done_path.exists() and pred_path.exists() and ckpt_path.exists():
        log(f"[{args.arm} {sp['name']} s{args.seed}] 已完成, 跳过")
        return

    gp = _GpuPackMP(
        arm=args.arm, base_pack=args.base_pack, style_npy=args.style_npy,
        device=torch.device(args.device), mf_pack=args.mf_pack, a158_dir=args.a158_dir, split_for_norm=sp,
    )
    if not ckpt_path.exists():
        train_one(gp, sp, args.seed, ckpt_path)
    predict_one(gp, sp, args.seed, ckpt_path, pred_path)


if __name__ == "__main__":
    main()
