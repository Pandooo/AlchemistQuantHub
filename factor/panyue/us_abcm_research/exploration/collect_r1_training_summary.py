#!/usr/bin/env python3
"""汇总 r1 full-chain 训练结果 (5 seed × 2019-2026) 为单个 JSON, 供 HTML 报告渲染。

数据源是 checkpoint 树下每个 (year, seed) 的 `seed_<N>.epoch_metrics.jsonl`
(schema aqh.us_abcm.epoch_metrics.v5), 逐 ep 一行。年份是否完工以正式
`seed_<N>.pt` 是否存在为准 (`.resume.pt` 表示仍在训练中)。

可在远端直接跑 (数据所在处) 或本地回传后跑, 输出结构相同。

用法:
    python collect_r1_training_summary.py \
        --ckpt-root <rounds/r3/checkpoints/stage1> \
        --output summary.json
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path


def _load_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _dig(row: dict, dotted: str, default=None):
    node = row
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def collect_run(metrics_path: Path, done: bool) -> dict:
    rows = _load_jsonl(metrics_path)
    if not rows:
        return {"epochs": 0, "done": done, "empty": True}
    last = rows[-1]
    best_epoch = _dig(last, "early_stop.best_epoch")
    best = next((r for r in rows if r.get("epoch") == best_epoch), last)
    curve = [
        {"ep": r.get("epoch"), "r2": _dig(r, "validation.faithful_r2")}
        for r in rows
    ]
    return {
        "done": done,
        "epochs": int(last.get("epoch") or 0),
        "best_epoch": best_epoch,
        "best_r2": _dig(last, "early_stop.best_faithful_r2"),
        "patience": _dig(last, "early_stop.patience"),
        "patience_limit": _dig(last, "early_stop.patience_limit"),
        # best epoch 上的验证集口径 (报告展示这一组, 与早停选中的模型一致)
        "at_best": {
            "alpha_ic_long": _dig(best, "validation.alpha_ic_long"),
            "alpha_ic_short": _dig(best, "validation.alpha_ic_short"),
            "alpha_rankic_long": _dig(best, "validation.alpha_rankic_long"),
            "alpha_rankic_short": _dig(best, "validation.alpha_rankic_short"),
            "r2_alpha_incr": _dig(best, "validation.r2_alpha_incr"),
            "r2_risk_incr": _dig(best, "validation.r2_risk_incr"),
        },
        "train_days": _dig(last, "train.effective_days"),
        "val_days": _dig(last, "validation.effective_days"),
        "curve": curve,
    }


def collect(ckpt_root: Path) -> dict:
    variants = sorted(p for p in ckpt_root.iterdir() if p.is_dir())
    out: dict = {"schema": "aqh.us_abcm.r1_training_summary.v1", "variants": {}}
    for variant in variants:
        years: dict = {}
        for year_dir in sorted(p for p in variant.iterdir() if p.is_dir()):
            per_seed: dict = {}
            for metrics in sorted(year_dir.glob("seed_*.epoch_metrics.jsonl")):
                seed = metrics.name.split("_")[1].split(".")[0]
                done = (year_dir / f"seed_{seed}.pt").exists()
                per_seed[seed] = collect_run(metrics, done)
            if per_seed:
                years[year_dir.name] = per_seed
        out["variants"][variant.name] = years

    # 跨 seed 聚合 (只统计已完工的年份, 未完工的 best 还会变)
    for variant, years in out["variants"].items():
        agg: dict = {}
        for year, per_seed in years.items():
            vals = [
                r["best_r2"] for r in per_seed.values()
                if r.get("done") and isinstance(r.get("best_r2"), (int, float))
            ]
            eps = [
                r["epochs"] for r in per_seed.values()
                if r.get("done") and isinstance(r.get("epochs"), int)
            ]
            if vals:
                agg[year] = {
                    "n_done": len(vals),
                    "n_total": len(per_seed),
                    "best_r2_mean": statistics.fmean(vals),
                    "best_r2_std": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
                    "best_r2_min": min(vals),
                    "best_r2_max": max(vals),
                    "epochs_mean": statistics.fmean(eps) if eps else None,
                }
        out.setdefault("aggregate", {})[variant] = agg
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ckpt-root", required=True)
    ap.add_argument("--output", default=None)
    ap.add_argument("--no-curve", action="store_true", help="省略逐 ep 曲线, 只出汇总")
    args = ap.parse_args()

    root = Path(args.ckpt_root)
    if not root.exists():
        raise SystemExit(f"ckpt-root 不存在: {root}")
    data = collect(root)

    if args.no_curve:
        for years in data["variants"].values():
            for per_seed in years.values():
                for run in per_seed.values():
                    run.pop("curve", None)

    text = json.dumps(data, ensure_ascii=False, indent=1)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        n_done = sum(
            1
            for years in data["variants"].values()
            for per_seed in years.values()
            for run in per_seed.values()
            if run.get("done")
        )
        n_all = sum(
            1
            for years in data["variants"].values()
            for per_seed in years.values()
            for _ in per_seed.values()
        )
        print(f"写出 {args.output}: 已完工 {n_done} / 在册 {n_all} 个 (year, seed)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
