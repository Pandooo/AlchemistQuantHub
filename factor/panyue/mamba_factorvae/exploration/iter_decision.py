"""
迭代决策助手 (用户 2026-06-21 点4-5 框架): 用样本内随机5seed均值快速判断 continue/stop。

点5 — 可复现15计划 + 随机5评价:
  基础计划 = 3数据集(daily/weekly/intraday) × 5固定seed = 15个可复现训练计划。
  每次试验按 experiment-id 可复现地随机抽5个计算 mean(val_ic), 随机项避免参数过拟合到特定seed。

点4 — IS→OOS 阈值模型 (可经验校准):
  样本外OOS ≈ 样本内IS × ratio (经验0.5~0.66); 合成比单seed高 synth_boost (经验0.15~0.20)。
  反推: 目标OOS=16% → 单模型样本内需 ~20-25%。
  ★ 本模型实测 val_ic 是验证年(pseudo-OOS)口径, 与"训练集IS"不同, 故支持用观测 (val_ic, deploy) 对
  线性校准真实倍率 (用户许可"结合经验修改公式参数"), 默认回退到经验区间。

用法:
  # 从 calib JSON (eval脚本落盘的真实 (val_ic, deploy) 对) 校准并决策
  python iter_decision.py --calib /tmp/calib_pairs.json --target-oos 0.1619 \
      --val-ics daily:0.032,0.018,0.032,0.034,0.030
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import numpy as np

DATASETS = ("daily", "weekly", "intraday")
SEEDS = (0, 1, 2, 3, 4)


def build_15_plans():
    """可复现的 3×5=15 训练计划 (dataset, seed)."""
    return [(d, s) for d in DATASETS for s in SEEDS]


def random_5_of_15(experiment_id: str):
    """按 experiment-id 可复现地从15计划随机抽5 (基础计划固定, 仅评价加随机项)."""
    plans = build_15_plans()
    h = int(hashlib.sha256(experiment_id.encode()).hexdigest(), 16)
    rng = np.random.default_rng(h % (2**32))
    idx = rng.choice(len(plans), size=5, replace=False)
    return [plans[i] for i in sorted(idx)]


def calibrate_ratio(pairs):
    """从观测 (is_ic, oos_ic) 对线性拟合 oos = k·is (过原点最小二乘), 返回 k 或 None."""
    xs, ys = [], []
    for p in pairs:
        is_ic = p.get("seed_mean_val_ic")
        oos = p.get("our_annual_ic", p.get("combined_ic"))
        role = p.get("role", "")
        if role == "deploy_OOS" and is_ic is not None and oos is not None \
                and np.isfinite(is_ic) and np.isfinite(oos) and is_ic > 1e-6:
            xs.append(is_ic)
            ys.append(oos)
    if len(xs) < 1:
        return None, 0
    xs, ys = np.asarray(xs), np.asarray(ys)
    k = float((xs @ ys) / (xs @ xs))  # 过原点最小二乘
    return k, len(xs)


def project_oos(is_mean, *, ratio_lo=0.5, ratio_hi=0.66, synth_lo=0.15, synth_hi=0.20, k=None):
    """投射 OOS 合成IC. 若有校准 k 则用 k·is; 否则用经验区间 (单seed→合成的两阈值)."""
    if k is not None:
        synth_boost = 0.5 * (synth_lo + synth_hi)
        return {"mode": "calibrated", "oos_point": is_mean * k,
                "oos_combined": is_mean * k * (1 + synth_boost)}
    # 经验区间: 单seed样本内 → 合成样本外 的两个计算阈值
    lo = is_mean * ratio_lo * (1 + synth_lo)
    hi = is_mean * ratio_hi * (1 + synth_hi)
    return {"mode": "empirical_range", "oos_lo": lo, "oos_hi": hi}


def decide(is_mean, target_oos, proj):
    """continue(投射达标) / stop+iterate(不达标)."""
    if proj["mode"] == "calibrated":
        est = proj["oos_combined"]
        ok = est >= target_oos
        return ("CONTINUE" if ok else "STOP+ITERATE"), est, est
    lo, hi = proj["oos_lo"], proj["oos_hi"]
    ok = hi >= target_oos
    margin = "达标" if lo >= target_oos else ("可能达标" if hi >= target_oos else "不达标")
    return ("CONTINUE" if ok else "STOP+ITERATE"), (lo, hi), margin


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib", default=None, help="eval脚本落盘的 calib JSON (含真实 (val_ic, deploy) 对)")
    ap.add_argument("--target-oos", type=float, default=0.1619, help="OOS目标 (默认2018门槛16.19%)")
    ap.add_argument("--val-ics", default=None,
                    help="手动给样本内val_ic, 格式 daily:0.03,0.02,... (逗号分隔seed值)")
    ap.add_argument("--experiment-id", default="exp1", help="随机5抽样的可复现种子")
    args = ap.parse_args()

    print("=== 15计划 (3数据集×5seed, 可复现) ===")
    print(f"  {build_15_plans()}")
    sel = random_5_of_15(args.experiment_id)
    print(f"=== experiment-id='{args.experiment_id}' 随机抽5 (可复现) ===\n  {sel}")

    k, n_cal = (None, 0)
    if args.calib and os.path.exists(args.calib):
        with open(args.calib) as f:
            pairs = json.load(f)
        k, n_cal = calibrate_ratio(pairs)
        if k is not None:
            print(f"=== 校准: 从 {n_cal} 个观测deploy对拟合 oos = {k:.3f}·is (过原点LSQ) ===")
            print(f"  (经验先验 ratio 0.5~0.66; 实测倍率={k:.3f}{' 偏离经验,以实测为准' if k<0.5 or k>0.66 else ''})")

    if args.val_ics:
        for spec in args.val_ics.split(";"):
            name, vals = spec.split(":")
            arr = np.array([float(x) for x in vals.split(",")])
            is_mean = float(np.nanmean(arr))
            proj = project_oos(is_mean, k=k)
            verdict, est, info = decide(is_mean, args.target_oos, proj)
            print(f"\n[{name}] 样本内mean(val_ic)={is_mean:.4f} (n={len(arr)})")
            print(f"  投射OOS: {proj}")
            print(f"  目标={args.target_oos:.4f} → 判定: {verdict} ({info})")
    else:
        print("\n(未给 --val-ics; 仅展示15计划+随机5抽样+校准。训练出val_ic后传入决策)")


if __name__ == "__main__":
    main()
