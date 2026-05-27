#!/usr/bin/env python3
"""quantifiability_screen.py — 论文可量化性初筛

读取 meta.json (摘要 + 分类), 按 4 维评分矩阵给出可量化性判定:
  1. 公式密度: 摘要关键词检测 (equation/formula/model/dynamics 等)
  2. 数据映射: 分类是否属于可映射领域 (q-fin/stat-mech/cond-mat 等)
  3. 时间尺度: 摘要关键词检测 (time series/stochastic/evolution 等)
  4. 计算复杂度: 摘要关键词检测 (analytical/closed-form 正面; simulation/Monte Carlo 负面)

判定: PROCEED / MARGINAL / SKIP

用法:
    .venv/bin/python3 agent/skills/factor/arxiv-fetch/scripts/quantifiability_screen.py \\
        .data/literature/arxiv/2301.12345

退出码: 0=PROCEED / 1=路径错 / 2=MARGINAL / 3=SKIP
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]

# ── 关键词表 ──────────────────────────────────────────────

FORMULA_POSITIVE = [
    "equation", "formula", "model", "dynamics", "stochastic",
    "differential", "PDE", "SDE", "Fokker-Planck", "Langevin",
    "Heston", "Black-Scholes", "volatility", "diffusion",
    "entropy", "fractal", "multifractal", "scaling",
    "correlation", "distribution", "power law",
]

MAPPING_CATEGORIES = {
    "q-fin": 1.0,
    "stat-mech": 0.8,
    "cond-mat": 0.7,
    "math-ph": 0.6,
    "physics.data-an": 0.7,
    "physics.soc-ph": 0.5,
    "nlin": 0.5,
    "cs.CE": 0.6,
    "stat.ML": 0.4,
    "math.PR": 0.5,
}

TIMESCALE_POSITIVE = [
    "time series", "temporal", "evolution", "daily", "monthly",
    "return", "price", "stock", "market", "financial",
    "trading", "portfolio", "asset", "risk",
]

COMPLEXITY_POSITIVE = [
    "analytical", "closed-form", "exact solution", "explicit",
    "recursive", "linear", "efficient", "fast",
]
COMPLEXITY_NEGATIVE = [
    "Monte Carlo", "simulation", "MCMC", "lattice",
    "agent-based", "numerical only", "intractable",
]


def _keyword_score(text: str, keywords: list[str]) -> float:
    """统计关键词命中率 (大小写不敏感)."""
    text_lower = text.lower()
    hits = sum(1 for k in keywords if k.lower() in text_lower)
    return min(hits / max(len(keywords) * 0.15, 1), 1.0)


def screen(meta: dict) -> dict:
    """执行 4 维可量化性评估."""
    summary = meta.get("summary", "")
    title = meta.get("title", "")
    text = f"{title} {summary}"
    categories = meta.get("categories", [])
    primary = meta.get("primary_category", "")

    # D1: 公式密度
    d1 = _keyword_score(text, FORMULA_POSITIVE)

    # D2: 数据映射 (分类匹配)
    d2 = 0.0
    for cat_prefix, score in MAPPING_CATEGORIES.items():
        if any(c.startswith(cat_prefix) for c in categories) or primary.startswith(cat_prefix):
            d2 = max(d2, score)

    # D3: 时间尺度
    d3 = _keyword_score(text, TIMESCALE_POSITIVE)

    # D4: 计算复杂度
    pos = _keyword_score(text, COMPLEXITY_POSITIVE)
    neg = _keyword_score(text, COMPLEXITY_NEGATIVE)
    d4 = max(0.0, min(1.0, 0.5 + pos - neg))

    total = (d1 + d2 + d3 + d4) / 4.0

    if total >= 0.4:
        verdict = "PROCEED"
    elif total >= 0.25:
        verdict = "MARGINAL"
    else:
        verdict = "SKIP"

    return {
        "arxiv_id": meta.get("arxiv_id", ""),
        "dimensions": {
            "formula_density": round(d1, 3),
            "data_mapping": round(d2, 3),
            "time_scale": round(d3, 3),
            "complexity": round(d4, 3),
        },
        "total_score": round(total, 3),
        "verdict": verdict,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="论文可量化性初筛")
    parser.add_argument("paper_dir", type=Path, help="论文目录 (.data/literature/arxiv/{id})")
    args = parser.parse_args()

    paper_dir = (ROOT / args.paper_dir) if not args.paper_dir.is_absolute() else args.paper_dir
    meta_path = paper_dir / "meta.json"

    if not meta_path.exists():
        print(f"❌ meta.json 不存在: {meta_path}", file=sys.stderr)
        return 1

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    result = screen(meta)

    print(f"论文: {meta.get('title', 'N/A')[:80]}")
    print(f"分类: {meta.get('primary_category', 'N/A')}")
    print()

    for dim, score in result["dimensions"].items():
        bar = "█" * int(score * 20) + "░" * (20 - int(score * 20))
        print(f"  {dim:20s} {bar} {score:.3f}")

    print(f"\n  总分: {result['total_score']:.3f}")
    icon = {"PROCEED": "✅", "MARGINAL": "⚠️", "SKIP": "❌"}
    print(f"  判定: {icon.get(result['verdict'], '?')} {result['verdict']}")

    # 保存
    out_path = paper_dir / "quantifiability_screen.json"
    out_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n结果: {out_path.relative_to(ROOT)}")

    code_map = {"PROCEED": 0, "MARGINAL": 2, "SKIP": 3}
    return code_map.get(result["verdict"], 1)


if __name__ == "__main__":
    sys.exit(main())
