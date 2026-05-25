#!/usr/bin/env python3
"""audit_model_catalog.py — model 库治理盘点 (auto-model-ops subagent 调用).

read-only. 输出结构化 inventory_summary + standard_health + lineage_trace +
theme_distribution + routing_advice.

用法:
    .venv/bin/python3 agent/plugins/private/auto-model/scripts/audit_model_catalog.py \\
        [--format yaml|json]      # 默认 yaml (subagent 输出友好)

退出码: 0 全 HIT / 1 ≥1 standard MISS / 2 catalog 与事实源不一致 (需 rebuild)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--format", choices=("yaml", "json"), default="yaml")
    args = p.parse_args()

    summary = _inventory_summary()
    standard_health = _standard_health()
    lineage = _lineage_trace()
    theme_dist = _theme_distribution()
    routing = _routing_advice(standard_health)
    catalog_consistency = _catalog_consistency()

    payload = {
        "inventory_summary": summary,
        "standard_health": standard_health,
        "lineage_trace": lineage,
        "theme_distribution": theme_dist,
        "catalog_consistency": catalog_consistency,
        "routing_advice": routing,
    }

    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        try:
            import yaml
            print(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, default_flow_style=False))
        except ImportError:
            print(json.dumps(payload, ensure_ascii=False, indent=2))

    has_miss = any(h.get("status") == "MISS" for h in standard_health)
    if not catalog_consistency.get("consistent", True):
        return 2
    return 1 if has_miss else 0


def _inventory_summary() -> dict:
    research = ROOT / "model" / "research"
    standard = ROOT / "model" / "standard"
    research_models = []
    if research.exists():
        for user_dir in research.iterdir():
            if not user_dir.is_dir():
                continue
            for model_dir in user_dir.iterdir():
                if model_dir.is_dir() and (model_dir / "SPEC.md").exists():
                    research_models.append(model_dir.name)
    standard_models = []
    if standard.exists():
        standard_models = [
            mf.parent.name + "/" + mf.parent.parent.name
            for mf in standard.glob("*/*/v*/MANIFEST.json")
        ]
    # 跑 orchestrator 获取 phase 分布
    phase_dist: dict[str, int] = {}
    try:
        import subprocess
        r = subprocess.run(
            [sys.executable, str(ROOT / "agent/plugins/private/auto-model/scripts/orchestrate.py"),
             "--format", "json"],
            capture_output=True, text=True, env={"PYTHONPATH": str(ROOT)},
        )
        if r.returncode == 0:
            rows = json.loads(r.stdout)
            for row in rows:
                phase_dist[row["phase"]] = phase_dist.get(row["phase"], 0) + 1
    except Exception:  # noqa: BLE001
        pass

    return {
        "total_research_models": len(research_models),
        "total_standard_models": len(standard_models),
        "phase_distribution": phase_dist,
    }


def _standard_health() -> list[dict]:
    out: list[dict] = []
    standard = ROOT / "model" / "standard"
    if not standard.exists():
        return out
    for manifest in sorted(standard.glob("*/*/v*/MANIFEST.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        peer = data.get("metrics", {}).get("peer_delta_ic_top3", {}) or {}
        peer_vals = [float(v) for v in peer.values()
                     if v is not None and (isinstance(v, (int, float)) and v == v)]
        peer_min = min(peer_vals) if peer_vals else None
        lineage = data.get("source_factor_versions", []) or []
        resolved = sum(1 for r in lineage if r.get("source") == "standard")
        issues: list[str] = []
        if not data.get("align_pass"):
            issues.append("align_pass=False (model 入库 hard gate 漏)")
        if peer_min is not None and peer_min <= 0:
            issues.append(f"peer_delta_min={peer_min:.6f} ≤ 0 (model 不如 factor baseline)")
        if lineage and resolved < len(lineage):
            issues.append(f"lineage_resolved={resolved}/{len(lineage)} (非全 standard source)")
        status = "MISS" if any("≤ 0" in s for s in issues) else ("PARTIAL" if issues else "HIT")
        out.append({
            "model_code": data.get("model_code"),
            "version": data.get("version"),
            "status": status,
            "align_pass": bool(data.get("align_pass")),
            "peer_delta_min": peer_min,
            "lineage_resolved": f"{resolved}/{len(lineage)}",
            "issues": issues,
        })
    return out


def _lineage_trace() -> list[dict]:
    """每个 standard model 的 source factors lineage."""
    out: list[dict] = []
    standard = ROOT / "model" / "standard"
    if not standard.exists():
        return out
    for manifest in sorted(standard.glob("*/*/v*/MANIFEST.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        sources = []
        for r in data.get("source_factor_versions", []):
            sources.append({
                "factor_code": r.get("factor_code"),
                "spec_version": r.get("spec_version"),
                "resolved_version": r.get("resolved_version"),
                "source": r.get("source"),
                "drift": (r.get("spec_version") or "") != (r.get("resolved_version") or ""),
            })
        out.append({"model": data.get("model_code"), "sources": sources})
    return out


def _theme_distribution() -> dict[str, int]:
    dist: dict[str, int] = {}
    standard = ROOT / "model" / "standard"
    if not standard.exists():
        return dist
    for manifest in sorted(standard.glob("*/*/v*/MANIFEST.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        t = data.get("theme") or "_unknown"
        dist[t] = dist.get(t, 0) + 1
    return dist


def _catalog_consistency() -> dict:
    """对比 model/catalog.yaml.models keys vs model/standard/ MANIFEST 集合."""
    cat_path = ROOT / "model" / "catalog.yaml"
    if not cat_path.exists():
        return {"consistent": True, "catalog_models": [], "manifest_models": [], "missing_in_catalog": [], "extra_in_catalog": []}
    try:
        import yaml
        cat_models = set((yaml.safe_load(cat_path.read_text(encoding="utf-8")) or {}).get("models", {}).keys())
    except Exception:  # noqa: BLE001
        cat_models = set()
    manifest_models: set[str] = set()
    standard = ROOT / "model" / "standard"
    if standard.exists():
        for manifest in standard.glob("*/*/v*/MANIFEST.json"):
            try:
                code = json.loads(manifest.read_text(encoding="utf-8")).get("model_code")
                if code:
                    manifest_models.add(code)
            except Exception:  # noqa: BLE001
                continue
    missing = sorted(manifest_models - cat_models)
    extra = sorted(cat_models - manifest_models)
    return {
        "consistent": not (missing or extra),
        "catalog_models": sorted(cat_models),
        "manifest_models": sorted(manifest_models),
        "missing_in_catalog": missing,
        "extra_in_catalog": extra,
        "recommend": ("ModelRegistry().rebuild_catalog()" if (missing or extra) else ""),
    }


def _routing_advice(standard_health: list[dict]) -> list[dict]:
    out: list[dict] = []
    for h in standard_health:
        if h["status"] == "MISS":
            issue_main = next((i for i in h["issues"] if "≤ 0" in i), h["issues"][0] if h["issues"] else "")
            out.append({
                "model_code": h["model_code"],
                "issue": issue_main,
                "recommend": "回 train 调超参 / 加 source factor / 或弃模 (peer_delta_ic_top3 ≤ 0 不可入 standard)",
            })
        elif h["status"] == "PARTIAL":
            out.append({
                "model_code": h["model_code"],
                "issue": "; ".join(h["issues"]),
                "recommend": "review issues, 修后重 align + standard",
            })
    return out


if __name__ == "__main__":
    sys.exit(main())
