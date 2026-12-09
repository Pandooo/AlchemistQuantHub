#!/usr/bin/env python3
"""论文 Section 4.5 / Appendix B 合成单因子面板定量验证 (本地锚点 A1 / A2 / A3)。

严格对齐原文设定 (arXiv:2611.13572 p9, p14 Appendix B, p18 Appendix E):
  - 数据生成: a_i ~ N(0, 0.5^2), B_i ~ N(1, 0.5^2), e_{i,t} ~ N(0, 1)
    s_t ~ N(0, 1), f_{t+1} = rho * s_t + sqrt(1 - rho^2) * eta_{t+1}, R^2 = rho^2
    r_{i,t} = a_i + B_i * f_t + e_{i,t}
  - 输入: 每只资产过去 W=32 步的 [r_{i,t-31:t}, f_{t-31:t}, s_{t-31:t}] (共 96 维)
  - 模型: 2 层 MLP 编码器, 训练 4,000 步 (32 日 × 64 资产/步), 训练集 1,024 资产 × 4,000 步
  - 评估: 1,024 只全新未见资产 + 新因子路径, 每股抽取 16 个窗口冻结表征,
    一半资产拟合线性探针、另一半资产评估 B_i 与 a_i 恢复 R^2 (5 种子 0..4 均值 ± 标准差)
  - 额外加入错位日期安慰剂对照 (Placebo), 确认增益来自对齐的真实市场因子而非正则效应

用法:
  .venv/bin/python3 factor/panyue/mc_jepa_research/exploration/verify_synthetic.py
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch

from mc_jepa_model import SyntheticMCJepaModel


def pick_device(requested: str = "auto") -> torch.device:
    if requested != "auto":
        return torch.device(requested)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def generate_panel(
    n_assets: int,
    n_steps: int,
    r2_factor: float,
    rng: np.random.Generator,
) -> dict[str, np.ndarray]:
    """按 Appendix B 生成单因子面板: 返回 r [T, N], f [T], s [T], a [N], B [N]。"""
    rho = math.sqrt(r2_factor)
    a = rng.normal(0.0, 0.5, size=n_assets).astype(np.float32)
    b = rng.normal(1.0, 0.5, size=n_assets).astype(np.float32)
    s = rng.normal(0.0, 1.0, size=n_steps + 1).astype(np.float32)
    eta = rng.normal(0.0, 1.0, size=n_steps + 1).astype(np.float32)
    f = np.empty(n_steps + 1, dtype=np.float32)
    f[0] = rng.normal(0.0, 1.0)
    # f_{t+1} = rho * s_t + sqrt(1 - rho^2) * eta_{t+1}
    f[1:] = rho * s[:-1] + math.sqrt(max(1.0 - r2_factor, 0.0)) * eta[1:]
    e = rng.normal(0.0, 1.0, size=(n_steps + 1, n_assets)).astype(np.float32)
    r = a[None, :] + f[:, None] * b[None, :] + e
    return {"r": r, "f": f, "s": s, "a": a, "b": b}


def sample_windows(
    r: torch.Tensor,
    f: torch.Tensor,
    s: torch.Tensor,
    t_idx: torch.Tensor,
    asset_idx: torch.Tensor,
    win: int = 32,
) -> tuple[torch.Tensor, torch.Tensor]:
    """按 [B] 个时间点和 [B, M] 个资产抽取窗口特征 [B, M, 3*win] 及目标 y=r_{i,t+1} [B, M]。"""
    B, M = asset_idx.shape
    offsets = torch.arange(-win + 1, 1, device=r.device)  # [W], 含 t
    t_grid = t_idx[:, None] + offsets[None, :]  # [B, W]
    # r_win: [B, W, M] -> [B, M, W]
    r_win = r[t_grid[:, :, None], asset_idx[:, None, :]].permute(0, 2, 1)
    f_win = f[t_grid][:, None, :].expand(B, M, win)
    s_win = s[t_grid][:, None, :].expand(B, M, win)
    x = torch.cat([r_win, f_win, s_win], dim=-1)
    y = r[t_idx[:, None] + 1, asset_idx]
    return x, y


def linear_probe_r2(z_train: np.ndarray, y_train: np.ndarray, z_test: np.ndarray, y_test: np.ndarray) -> float:
    """带截距的轻度正则最小二乘探针在未见资产上的 R^2。"""
    X_tr = np.hstack([z_train.astype(np.float64), np.ones((len(z_train), 1))])
    X_te = np.hstack([z_test.astype(np.float64), np.ones((len(z_test), 1))])
    d = X_tr.shape[1]
    reg = np.eye(d) * 1e-4
    reg[-1, -1] = 0.0
    w = np.linalg.solve(X_tr.T @ X_tr + reg, X_tr.T @ y_train.astype(np.float64))
    pred = X_te @ w
    ss_res = np.sum((y_test.astype(np.float64) - pred) ** 2)
    ss_tot = np.sum((y_test.astype(np.float64) - np.mean(y_test)) ** 2)
    return float(1.0 - ss_res / max(ss_tot, 1e-12))


def run_single(
    r2_factor: float,
    seed: int,
    variant: str,
    device: torch.device,
    n_assets: int = 1024,
    n_steps: int = 4000,
    train_steps: int = 4000,
    win: int = 32,
    batch_dates: int = 32,
    batch_assets: int = 64,
    eval_windows_per_asset: int = 16,
) -> dict[str, float]:
    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed * 1000 + int(round(r2_factor * 100)))

    train_panel = generate_panel(n_assets, n_steps, r2_factor, rng)
    eval_panel = generate_panel(n_assets, max(win + eval_windows_per_asset * 4 + 20, 400), r2_factor, rng)

    r_tr = torch.from_numpy(train_panel["r"]).to(device)
    f_tr = torch.from_numpy(train_panel["f"]).to(device)
    s_tr = torch.from_numpy(train_panel["s"]).to(device)

    cond_w = 0.0 if variant == "per_asset" else 0.75
    placebo = variant == "placebo"
    model = SyntheticMCJepaModel(in_dim=3 * win, hidden_dim=64, cond_weight=cond_w, placebo=placebo).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)

    t_low, t_high = win - 1, n_steps - 1
    tail_explained = []
    model.train()
    for step in range(1, train_steps + 1):
        t_idx = torch.randint(t_low, t_high, (batch_dates,), device=device)
        # 每日随机抽 64 只资产 (无放回近似用 randperm 切片)
        asset_idx = torch.randint(0, n_assets, (batch_dates, batch_assets), device=device)
        x, y = sample_windows(r_tr, f_tr, s_tr, t_idx, asset_idx, win=win)
        out = model(x, y)
        opt.zero_grad(set_to_none=True)
        out["loss"].backward()
        opt.step()
        if step > train_steps - 200:
            tail_explained.append(float(out["explained"]))

    # 评估: 1,024 只全新资产, 每只抽 16 个窗口并沿窗口平均表征 (也与逐窗口对齐一致)
    model.eval()
    r_ev = torch.from_numpy(eval_panel["r"]).to(device)
    f_ev = torch.from_numpy(eval_panel["f"]).to(device)
    s_ev = torch.from_numpy(eval_panel["s"]).to(device)

    eval_t = torch.linspace(win, eval_panel["r"].shape[0] - 2, eval_windows_per_asset, device=device).long()
    all_assets = torch.arange(n_assets, device=device)[None, :].expand(eval_windows_per_asset, n_assets)
    with torch.no_grad():
        x_ev, y_ev = sample_windows(r_ev, f_ev, s_ev, eval_t, all_assets, win=win)
        z_ev = model.encode(x_ev)  # [W_ev, N, D]
        eval_out = model(x_ev, y_ev)

    # 论文 Appendix B: 1,024 只资产, 一半 fitted probe (每只 16 窗口), 一半评估 R^2
    half = n_assets // 2
    z_np = z_ev.cpu().numpy()  # [W_ev, N, D]
    z_tr_probe = z_np[:, :half, :].reshape(-1, z_np.shape[-1])
    z_te_probe = z_np[:, half:, :].reshape(-1, z_np.shape[-1])

    b_tr = np.repeat(eval_panel["b"][:half][None, :], eval_windows_per_asset, axis=0).reshape(-1)
    b_te = np.repeat(eval_panel["b"][half:][None, :], eval_windows_per_asset, axis=0).reshape(-1)
    a_tr = np.repeat(eval_panel["a"][:half][None, :], eval_windows_per_asset, axis=0).reshape(-1)
    a_te = np.repeat(eval_panel["a"][half:][None, :], eval_windows_per_asset, axis=0).reshape(-1)

    return {
        "r2_B": linear_probe_r2(z_tr_probe, b_tr, z_te_probe, b_te),
        "r2_a": linear_probe_r2(z_tr_probe, a_tr, z_te_probe, a_te),
        "explained_eval": float(eval_out["explained"]),
        "explained_train_tail": float(np.mean(tail_explained)) if tail_explained else 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description="MC-JEPA 论文 Section 4.5 / Appendix B 合成面板验证")
    parser.add_argument("--r2-grid", type=float, nargs="+", default=[0.0, 0.25, 0.50, 0.90])
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    parser.add_argument("--train-steps", type=int, default=4000)
    parser.add_argument("--device", type=str, default="auto")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("factor/panyue/mc_jepa_research/rounds/r0_local_verify"),
    )
    args = parser.parse_args()

    device = pick_device(args.device)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"[verify_synthetic] device={device}, r2_grid={args.r2_grid}, seeds={args.seeds}, steps={args.train_steps}")

    variants = ("per_asset", "placebo", "mc_jepa")
    raw_results = []
    summary = []

    for r2_f in args.r2_grid:
        row = {"r2_factor": r2_f}
        for var in variants:
            runs = [
                run_single(r2_f, s, var, device=device, train_steps=args.train_steps)
                for s in args.seeds
            ]
            for s, res in zip(args.seeds, runs):
                raw_results.append({"r2_factor": r2_f, "variant": var, "seed": s, **res})
            row[f"{var}_B_mean"] = float(np.mean([r["r2_B"] for r in runs]))
            row[f"{var}_B_std"] = float(np.std([r["r2_B"] for r in runs]))
            row[f"{var}_a_mean"] = float(np.mean([r["r2_a"] for r in runs]))
            row[f"{var}_a_std"] = float(np.std([r["r2_a"] for r in runs]))
            row[f"{var}_exp_mean"] = float(np.mean([r["explained_eval"] for r in runs]))
            row[f"{var}_exp_std"] = float(np.std([r["explained_eval"] for r in runs]))
        summary.append(row)
        print(
            f"  R2(f)={r2_f:.2f} | "
            f"B_i: PerAsset={row['per_asset_B_mean']:.3f} Placebo={row['placebo_B_mean']:.3f} MC-JEPA={row['mc_jepa_B_mean']:.3f} | "
            f"a_i: PerAsset={row['per_asset_a_mean']:.3f} Placebo={row['placebo_a_mean']:.3f} MC-JEPA={row['mc_jepa_a_mean']:.3f} | "
            f"Explained={row['mc_jepa_exp_mean']*100:.1f}%"
        )

    elapsed = time.time() - t0
    report = {
        "device": str(device),
        "train_steps": args.train_steps,
        "seeds": args.seeds,
        "elapsed_sec": round(elapsed, 2),
        "anchors": {
            "A1_B_per_asset": "0.51-0.68",
            "A1_B_mc_jepa": "0.69-0.80",
            "A2_a_per_asset": "0.62-0.78",
            "A2_a_mc_jepa": "0.79-0.85",
            "A3_explained_r2_0_to_0.9": "30+-4% -> 5+-4%",
        },
        "summary": summary,
        "raw": raw_results,
    }
    json_path = args.out_dir / "synthetic_report.json"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# MC-JEPA 合成单因子面板验证报告 (Section 4.5 / Appendix B)",
        "",
        f"- 运行环境: `{device}` · 种子: `{args.seeds}` · 步数: `{args.train_steps}` · 耗时: `{elapsed:.1f}s`",
        "- 论文锚点: A1 暴露 $B_i$ 恢复 $R^2$ (`0.51–0.68 → 0.69–0.80`)；A2 特质项 $a_i$ 恢复 $R^2$ (`0.62–0.78 → 0.79–0.85`)；A3 去噪比例 (`30±4% → 5±4%`)",
        "",
        "| 因子可预测度 $R^2(f_{t+1})$ | 暴露 $B_i$ (单股) | 暴露 $B_i$ (错位安慰剂) | 暴露 $B_i$ (MC-JEPA) | 特质 $a_i$ (单股) | 特质 $a_i$ (错位安慰剂) | 特质 $a_i$ (MC-JEPA) | 市场条件误差消除 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary:
        lines.append(
            f"| {r['r2_factor']:.2f} "
            f"| {r['per_asset_B_mean']:.3f}±{r['per_asset_B_std']:.3f} "
            f"| {r['placebo_B_mean']:.3f}±{r['placebo_B_std']:.3f} "
            f"| **{r['mc_jepa_B_mean']:.3f}±{r['mc_jepa_B_std']:.3f}** "
            f"| {r['per_asset_a_mean']:.3f}±{r['per_asset_a_std']:.3f} "
            f"| {r['placebo_a_mean']:.3f}±{r['placebo_a_std']:.3f} "
            f"| **{r['mc_jepa_a_mean']:.3f}±{r['mc_jepa_a_std']:.3f}** "
            f"| {r['mc_jepa_exp_mean']*100:.1f}±{r['mc_jepa_exp_std']*100:.1f}% |"
        )
    md_path = args.out_dir / "synthetic_report.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[verify_synthetic] 完成! 报告落盘 -> {md_path} ({elapsed:.1f}s)")


if __name__ == "__main__":
    main()
