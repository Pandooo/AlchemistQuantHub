"""check_cache — cache 复算对比.

抽样 N=5 个 cache, 重算因子/策略, 与历史 cache numpy.allclose 对比.

当前 (M2) 实现为骨架: 仅扫描 cache 列表 + 报告 sample size, 不真实重算.
真实重算需调 quant_core.factor.execute_factor + quant_core.scorer, 留待 M2.5+ 接入.
"""
from __future__ import annotations

from pathlib import Path


def run(repo_root: Path, baseline_cache: str | None = None, sample_n: int = 5) -> dict:
    cache_root = repo_root / ".data" / "cache"
    if not cache_root.exists():
        return {"status": "PASS", "summary": "cache/ 不存在 (空环境)", "compared": 0}

    caches = sorted(p for p in cache_root.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))
    if not caches:
        return {"status": "PASS", "summary": "cache 为空", "compared": 0}

    sample = caches[:sample_n]
    return {
        "status": "SKIP",
        "summary": f"cache 复算骨架 ({len(sample)}/{len(caches)} 抽样, 实算待 M2.5+ 接入)",
        "compared": 0,
        "candidates": [str(p.relative_to(repo_root)) for p in sample],
        "note": "调用 quant_core.factor.execute_factor 重算 + numpy.allclose(rtol=1e-6) — 留待 M2.5+ 实现",
    }
