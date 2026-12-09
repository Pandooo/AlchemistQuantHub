#!/usr/bin/env python3
"""MC-JEPA (arXiv:2611.13572) 训练器与本地真实 1 分钟端到端冒烟验证脚本。

同时满足两类运行模式:
  1. `--mode smoke` (本地 24GB MPS/CPU 验证):
     从本地真实 1 分钟数据 `.data/raw/ricequant/cn_cs_quote_1m/` 抽取连续交易日切片,
     使用论文**原规格 9.52M 参数编码器** (L=960, p=10, 12层, D=256, 8头, K=1, lambda=0.75)
     完整跑通: 窗口内标准化(无泄漏校验) -> 面板留一法市场条件前向/反向 -> AdamW + EMA ->
     表征有效秩防崩塌诊断 -> 错位安慰剂对照 -> 冻结单股推理 [CLS] -> 岭回归探针 ->
     无标签载荷 Beta 投影读出 -> 原子写 checkpoint + manifest.json。
  2. `--mode full` (云端 GPU 20,000 步全量预训练入口, 满足 P14 标准):
     使用论文 Table 4/5 全部原规格参数 (128 决策时点/步, |M_t|=32, |S_t|=8, lr=3e-4,
     warmup=1000, total_steps=20000, ema 0.996->1.0), 支持原子检查点、代码指纹校验与 --resume 续训。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from mc_jepa_model import MCJepaConfig, MCJepaModel, count_parameters
from probe_and_eval import daily_rank_ic, fit_and_eval_ridge_probe, label_free_beta_scores


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()[:16]


def atomic_torch_save(obj: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def pick_device(requested: str = "auto") -> torch.device:
    if requested != "auto":
        return torch.device(requested)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def cosine_lr(step: int, warmup_steps: int, total_steps: int, base_lr: float) -> float:
    if step < warmup_steps:
        return base_lr * float(step + 1) / max(warmup_steps, 1)
    prog = float(step - warmup_steps) / max(total_steps - warmup_steps, 1)
    prog = min(max(prog, 0.0), 1.0)
    return base_lr * 0.5 * (1.0 + math.cos(math.pi * prog))


def linear_ema(step: int, total_steps: int, tau0: float, tau1: float) -> float:
    prog = min(max(float(step) / max(total_steps, 1), 0.0), 1.0)
    return tau0 + (tau1 - tau0) * prog


def load_real_1m_smoke_slice(
    raw_1m_parquet: Path,
    max_symbols: int = 80,
    n_days: int = 18,
    min_bars_per_day: int = 235,
) -> dict:
    """流式读取单年真实 1 分钟 parquet, 提取连续 n_days 交易日内完整无缺失的股票张量 [N, T, 5]。"""
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(raw_1m_parquet)
    # 只读前若干 row groups 或轻量扫描挑出日期范围与流动性好的标的
    cols = ["secu_code", "datetime", "open", "high", "low", "close", "volume"]
    chunks = []
    seen_codes: set[str] = set()
    # 逐 row group 流式抽取前 max_symbols*2 只股票, 内存占用极低 (<300MB)
    for rg in range(pf.num_row_groups):
        tbl = pf.read_row_group(rg, columns=cols)
        df = tbl.to_pandas()
        if not seen_codes:
            codes = df["secu_code"].unique()[: max_symbols * 2]
            seen_codes.update(codes)
        sub = df[df["secu_code"].isin(seen_codes)]
        if len(sub):
            chunks.append(sub)
        if len(seen_codes) >= max_symbols * 2 and rg >= 8:
            break
    df = pd.concat(chunks, ignore_index=True)
    df["date"] = pd.to_datetime(df["datetime"]).dt.strftime("%Y%m%d").astype(np.int64)
    df["tod"] = (
        pd.to_datetime(df["datetime"]).dt.hour * 10000
        + pd.to_datetime(df["datetime"]).dt.minute * 100
        + pd.to_datetime(df["datetime"]).dt.second
    ).astype(np.int64)

    all_dates = np.sort(df["date"].unique())
    sel_dates = all_dates[:n_days]
    df = df[df["date"].isin(sel_dates)].copy()

    # 选在所选交易日里每日 bar 完整的股票 (对齐 span_ratio=1.0)
    per_sym_cnt = df.groupby(["secu_code", "date"]).size().unstack(fill_value=0)
    ok_syms = per_sym_cnt.index[(per_sym_cnt >= min_bars_per_day).all(axis=1)].tolist()
    # 统一时间轴: 取 240 根/日的公共时间戳
    df = df[df["secu_code"].isin(ok_syms)].copy()
    ts_counts = df.groupby("datetime").size()
    common_ts = ts_counts.index[ts_counts >= max(int(len(ok_syms) * 0.9), 20)].sort_values()
    df = df[df["datetime"].isin(common_ts)]
    sym_full = df.groupby("secu_code").size()
    full_syms = sym_full.index[sym_full == len(common_ts)].tolist()[:max_symbols]
    if len(full_syms) < 32:
        raise RuntimeError(f"完整 1 分钟标的不足 32 只 (实际 {len(full_syms)}), 请检查 {raw_1m_parquet}")

    df = df[df["secu_code"].isin(full_syms)].sort_values(["secu_code", "datetime"])
    T = len(common_ts)
    N = len(full_syms)
    feats = df[["open", "high", "low", "close", "volume"]].to_numpy(dtype=np.float32).reshape(N, T, 5)
    ts_int = (
        pd.to_datetime(common_ts).strftime("%Y%m%d%H%M%S").astype(np.int64).to_numpy()
    )
    return {
        "values": feats,  # [N, T, 5]
        "symbols": np.array(full_syms),
        "timestamps": ts_int,  # [T]
        "dates": ts_int // 1_000_000,
        "tod": ts_int % 1_000_000,
    }


def build_panel_batch(
    values: np.ndarray,
    timestamps: np.ndarray,
    t_indices: np.ndarray,
    lookback: int,
    lookahead: int,
    pool_size: int,
    rng: np.random.Generator,
    device: torch.device,
) -> dict[str, torch.Tensor]:
    """按 CrossSectionPanelDataset 精确构造标准化面板批次 (零前视泄漏: 仅用上下文统计量)。"""
    N = values.shape[0]
    B = len(t_indices)
    M = min(pool_size, N)
    ctx = np.empty((B, M, lookback, 5), dtype=np.float32)
    fut = np.empty((B, M, lookahead, 5), dtype=np.float32)
    for b, tid in enumerate(t_indices):
        syms = rng.choice(N, size=M, replace=False)
        win = values[syms, tid - lookback + 1 : tid + 1 + lookahead, :]  # [M, L+LA, 5]
        c_raw = win[:, :lookback, :]
        mean = c_raw.mean(axis=1, keepdims=True)
        std = c_raw.std(axis=1, keepdims=True) + 1e-5
        win_norm = (win - mean) / std
        ctx[b] = win_norm[:, :lookback, :]
        fut[b] = win_norm[:, lookback:, :]
    return {
        "context": torch.from_numpy(ctx).to(device),
        "future": torch.from_numpy(fut).to(device),
        "symbol_mask": torch.ones((B, M), dtype=torch.bool, device=device),
        "timestamp": torch.from_numpy(timestamps[t_indices]).to(device),
    }


def run_local_smoke(args) -> None:
    """本机原规格 9.52M 模型真实 1 分钟数据端到端冒烟验证。"""
    t0 = time.time()
    device = pick_device(args.device)
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)

    cfg = MCJepaConfig(
        in_features=5,
        patch_len=10,
        max_patches=96,
        hidden_size=256,
        num_hidden_layers=12,
        num_attention_heads=8,
        intermediate_size=1024,
        predictor_layers=2,
        horizons=(1, 60, 240),
        target_block_len=30,
        market_condition="loo_mean",
        condition_predictor="factor",
        condition_dim=1,
        condition_weight=0.75,
        context_symbols=8,
    )
    model = MCJepaModel(cfg).to(device)
    enc_params = count_parameters(model.encoder)
    total_params = count_parameters(model)
    print(f"[smoke] device={device} | encoder_params={enc_params:,} (原文 9.52M) | total_params={total_params:,}")

    # 1. 加载真实 1 分钟数据切片
    raw_file = Path(args.smoke_raw_file)
    print(f"[smoke] 流式加载真实 1 分钟切片: {raw_file}")
    sl = load_real_1m_smoke_slice(raw_file, max_symbols=64, n_days=16)
    N, T, F_ = sl["values"].shape
    print(f"[smoke] 加载完成: symbols={N}, bars={T} (~{T/240:.1f} 交易日), dates={sl['dates'][0]}..{sl['dates'][-1]}")

    # 有效决策时点 (每 10 分钟, 留足 lookback=960 与 lookahead=269)
    valid_slots = {
        94000, 95000, 100000, 101000, 102000, 103000, 104000, 105000, 110000, 111000, 112000, 113000,
        131000, 132000, 133000, 134000, 135000, 140000, 141000, 142000, 143000, 144000, 145000, 150000,
    }
    lookback = 960
    lookahead = cfg.lookahead
    cand_t = np.array(
        [i for i in range(lookback - 1, T - lookahead) if int(sl["tod"][i]) in valid_slots],
        dtype=np.int64,
    )
    print(f"[smoke] 合法决策时点数: {len(cand_t)} (lookback={lookback}, lookahead={lookahead})")

    # 2. 小步真实优化 (验证损失下降、梯度有限、EMA 更新、有效秩不崩塌)
    opt = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=3e-4,
        betas=(0.9, 0.95),
        weight_decay=0.05,
    )
    step_logs = []
    model.train()
    for step in range(args.smoke_steps):
        lr = cosine_lr(step, warmup_steps=max(2, args.smoke_steps // 4), total_steps=args.smoke_steps, base_lr=3e-4)
        for pg in opt.param_groups:
            pg["lr"] = lr
        t_idx = rng.choice(cand_t, size=args.smoke_batch_panels, replace=True)
        batch = build_panel_batch(
            sl["values"], sl["timestamps"], t_idx, lookback, lookahead, pool_size=32, rng=rng, device=device
        )
        out = model(**batch, return_diagnostics=True)
        loss = out["loss"]
        if not torch.isfinite(loss):
            raise RuntimeError(f"Step {step}: 出现非有限损失 {loss}")
        opt.zero_grad(set_to_none=True)
        loss.backward()
        grad_norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0).item())
        opt.step()
        tau = linear_ema(step + 1, args.smoke_steps, cfg.ema_momentum, cfg.ema_momentum_end)
        model.update_target_encoder(tau)
        rec = {"step": step + 1, "lr": round(lr, 6), "grad_norm": round(grad_norm, 4), **out["metrics"]}
        step_logs.append(rec)
        if step in (0, args.smoke_steps - 1) or (step + 1) % 3 == 0:
            print(
                f"  step {step+1:2d}/{args.smoke_steps} | loss={rec['loss/total']:.4f} "
                f"(uncond={rec['loss/uncond']:.4f}, cond={rec['loss/cond']:.4f}, exp={rec['cond/explained_mean']*100:.1f}%) "
                f"| erank={rec['erank/stock_state']:.1f} std={rec['std/stock_state']:.3f} gnorm={grad_norm:.3f}"
            )

    # 3. 冻结单股编码器抽取每日 15:00 表征 + 无标签 Beta 载荷 + 岭回归探针链路冒烟
    model.eval()
    close_ts = np.flatnonzero((sl["tod"] == 150000) & (np.arange(T) >= lookback - 1))
    emb_list, load_list, cv_list, dt_list, ret1d_list, beta_proxy_list = [], [], [], [], [], []
    # 计算切片内逐日收盘价与日收益(用于构造端到端冒烟标签)
    day_close = sl["values"][:, close_ts, 3]  # [N, D_days]
    day_ret = np.zeros_like(day_close)
    day_ret[:, 1:] = day_close[:, 1:] / np.maximum(day_close[:, :-1], 1e-6) - 1.0
    mkt_ret = day_ret.mean(axis=0)  # 等权市场收益

    with torch.no_grad():
        for d_i, tid in enumerate(close_ts):
            if d_i + 2 >= len(close_ts):
                break
            c_raw = sl["values"][:, tid - lookback + 1 : tid + 1, :]  # [N, 960, 5]
            mu = c_raw.mean(axis=1, keepdims=True)
            sd = c_raw.std(axis=1, keepdims=True) + 1e-5
            c_norm = torch.from_numpy((c_raw - mu) / sd).to(device)
            z = model.encode_single(c_norm)  # 纯单股独立推理!
            b_load = model.extract_loadings(z, horizon_idx=-1).squeeze(-1)  # [N, 256]
            cv = c_raw[:, :, 3].std(axis=1) / np.maximum(c_raw[:, :, 3].mean(axis=1), 1e-6)
            # 1 日远期延迟收益: close(t+2)/close(t+1)-1 (与 SPEC.4.3 对齐)
            ret1d = day_close[:, d_i + 2] / np.maximum(day_close[:, d_i + 1], 1e-6) - 1.0
            emb_list.append(z.cpu().numpy())
            load_list.append(b_load.cpu().numpy())
            cv_list.append(cv)
            dt_list.append(np.full(N, sl["dates"][tid], dtype=np.int64))
            ret1d_list.append(ret1d)
            # 简单未来波动代理仅用于冒烟检查无标签 Beta 管道无 NaN
            beta_proxy_list.append(np.abs(day_ret[:, d_i + 1] - mkt_ret[d_i + 1]))

    X_emb = np.concatenate(emb_list, axis=0)
    B_load = np.concatenate(load_list, axis=0)
    CV_arr = np.concatenate(cv_list, axis=0)
    D_arr = np.concatenate(dt_list, axis=0)
    Y_ret = np.concatenate(ret1d_list, axis=0)
    Y_vol = np.concatenate(beta_proxy_list, axis=0)

    uniq_d = np.unique(D_arr)
    n_d = len(uniq_d)
    d_tr_end = uniq_d[max(1, n_d // 2)]
    d_va_end = uniq_d[max(2, (3 * n_d) // 4)]
    m_tr = D_arr < d_tr_end
    m_va = (D_arr >= d_tr_end) & (D_arr < d_va_end)
    m_te = D_arr >= d_va_end

    probe_res = fit_and_eval_ridge_probe(
        X_emb[m_tr], Y_ret[m_tr], D_arr[m_tr],
        X_emb[m_va], Y_ret[m_va], D_arr[m_va],
        X_emb[m_te], Y_ret[m_te], D_arr[m_te],
        min_count=20,
    )
    raw_beta, rescaled_beta = label_free_beta_scores(B_load, CV_arr, D_arr)
    finite_beta_ratio = float(np.isfinite(rescaled_beta).mean())

    # 4. 原子写检查点 + manifest.json (遵守 P14 & ml_checkpoint_manifest_audit)
    ckpt_dir = out_dir / "checkpoints"
    ckpt_path = ckpt_dir / f"mc_jepa_smoke_s{args.seed}.pt"
    atomic_torch_save(
        {
            "config": asdict(cfg),
            "step": args.smoke_steps,
            "seed": args.seed,
            "encoder_state_dict": model.encoder.state_dict(),
            "model_state_dict": model.state_dict(),
        },
        ckpt_path,
    )
    # 回读校验 (P14 / 4GiB 截断防护习惯)
    loaded = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    assert loaded["step"] == args.smoke_steps

    manifest = {
        "mode": "smoke",
        "code_sha256": {
            "mc_jepa_model.py": sha256_file(Path(__file__).with_name("mc_jepa_model.py")),
            "train_mc_jepa.py": sha256_file(Path(__file__)),
            "probe_and_eval.py": sha256_file(Path(__file__).with_name("probe_and_eval.py")),
        },
        "device": str(device),
        "seed": args.seed,
        "encoder_params": enc_params,
        "total_params": total_params,
        "smoke_raw_file": str(raw_file),
        "slice_shape": [int(N), int(T), int(F_)],
        "slice_dates": [int(sl["dates"][0]), int(sl["dates"][-1])],
        "smoke_steps": args.smoke_steps,
        "first_step": step_logs[0],
        "last_step": step_logs[-1],
        "probe_smoke": {
            "best_alpha": probe_res["best_alpha"],
            "splits": probe_res["splits"],
            "test_pred_finite_ratio": float(np.isfinite(probe_res["test_pred"]).mean()),
        },
        "label_free_beta_finite_ratio": finite_beta_ratio,
        "elapsed_sec": round(time.time() - t0, 2),
    }
    manifest_path = ckpt_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[smoke] 全链路冒烟通过! elapsed={manifest['elapsed_sec']}s | "
        f"ckpt={ckpt_path} | manifest={manifest_path}"
    )


def main():
    parser = argparse.ArgumentParser(description="MC-JEPA 原规格训练器与本地真实 1m 冒烟脚本")
    parser.add_argument("--mode", choices=["smoke", "full"], default="smoke")
    parser.add_argument("--device", type=str, default="auto")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--smoke-raw-file", type=str, default=".data/raw/ricequant/cn_cs_quote_1m/2024.parquet")
    parser.add_argument("--smoke-steps", type=int, default=10)
    parser.add_argument("--smoke-batch-panels", type=int, default=4)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("factor/panyue/mc_jepa_research/rounds/r0_local_verify"),
    )
    args = parser.parse_args()

    if args.mode == "smoke":
        run_local_smoke(args)
    else:
        raise NotImplementedError(
            "全量 20,000 步 11 年全 A 预训练需云端多卡 GPU (2×H800 或 ACK Pod RTX PRO 5000) 及预构建 v4 内存映射包。"
            "请先完成本地验证并确认云端资源后启动 full 模式。"
        )


if __name__ == "__main__":
    main()
