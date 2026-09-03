#!/usr/bin/env python3
"""从分片账户目录单写重建全量 round 汇总与研究产物。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from agent.skills.strategy.backtest.scripts.run_backtest import (
    update_round_metadata,
    write_round_report,
    write_summary_csv,
)
from quant_core.strategy.registry import load_strategy_classes


PROJECT_DIR = Path(__file__).resolve().parents[1]
STRATEGY_PY = PROJECT_DIR / "exploration" / "strategy.py"
SPEC_PATH = PROJECT_DIR / "SPEC.md"
REQUIRED_ACCOUNT_FILES = (
    "summary.json",
    "statistic_all.csv",
    "BACKTEST_REPORT.md",
    "nav.csv",
    "benchmark_nav.csv",
    "eligibility.parquet",
    "sleeve_holdings.parquet",
    "period_ic.parquet",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_completed_result(strategy_class: type, account_dir: Path) -> dict[str, Any]:
    missing = [name for name in REQUIRED_ACCOUNT_FILES if not (account_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(f"{strategy_class.strategy_code} 缺少账户产物: {missing}")

    summary = json.loads((account_dir / "summary.json").read_text(encoding="utf-8"))
    stats_frame = pd.read_csv(account_dir / "statistic_all.csv")
    if len(stats_frame) != 1:
        raise ValueError(f"{strategy_class.strategy_code} statistic_all.csv 必须恰好一行")
    stat_all = {
        str(key): (None if pd.isna(value) else value)
        for key, value in stats_frame.iloc[0].to_dict().items()
    }
    report_text = (account_dir / "BACKTEST_REPORT.md").read_text(encoding="utf-8")
    has_suspect = "⚠️ SUSPECT" in report_text
    resolved = dict(getattr(strategy_class, "_resolved_backtest_window", {}) or {})
    return {
        "strategy_code": str(strategy_class.strategy_code),
        "status": "PASS",
        "elapsed": 0.0,
        "start_date": resolved.get("start_date") or summary.get("start_date"),
        "end_date": resolved.get("end_date") or summary.get("end_date"),
        "benchmark": {
            "benchmark_code": getattr(strategy_class, "benchmark_code", None),
            "benchmark_field": getattr(strategy_class, "benchmark_field", None),
        },
        "stat_all": stat_all,
        "has_suspect": has_suspect,
        "has_warn": False,
        "suspect_breaches": [],
        "warn_breaches": [],
        "error": None,
    }


def _load_candidates_and_windows() -> tuple[list[type], Any]:
    classes = [
        item
        for item in load_strategy_classes(STRATEGY_PY)
        if str(item.strategy_code).startswith("FDM_")
    ]
    if not classes:
        raise RuntimeError("未发现 FDM 候选策略类")
    module = sys.modules.get(classes[0].__module__)
    if module is None:
        raise RuntimeError("无法取得策略模块")
    resolver = getattr(module, "resolve_strategy_backtest_windows", None)
    if not callable(resolver):
        raise RuntimeError("策略模块未注册动态回测窗口解析器")
    windows = resolver(strategy_classes=classes, spec_path=SPEC_PATH)
    for strategy_class in classes:
        window = windows.get(strategy_class.strategy_code)
        if not isinstance(window, dict):
            raise ValueError(f"动态窗口缺少账户: {strategy_class.strategy_code}")
        strategy_class._resolved_backtest_window = dict(window)
    return classes, module


def finalize_round(round_dir: Path) -> dict[str, Any]:
    round_dir = round_dir.resolve()
    if not round_dir.is_dir():
        raise FileNotFoundError(f"round 目录不存在: {round_dir}")
    classes, module = _load_candidates_and_windows()
    expected_candidates = int(getattr(module, "EXPECTED_CANDIDATE_ACCOUNTS"))
    expected_cells = int(getattr(module, "EXPECTED_SELECTED_CELLS"))
    if len(classes) != expected_candidates:
        raise RuntimeError(f"候选类数量错误: {len(classes)} != {expected_candidates}")

    results = [
        _read_completed_result(strategy_class, round_dir / "strategies" / strategy_class.strategy_code)
        for strategy_class in classes
    ]
    write_summary_csv(results, round_dir)
    write_round_report(results, round_dir, SPEC_PATH)
    update_round_metadata(round_dir, results)

    hook = getattr(module, "build_round_artifacts", None)
    if not callable(hook):
        raise RuntimeError("策略模块未注册 build_round_artifacts")
    artifact_result = hook(
        round_dir=round_dir,
        strategy_classes=classes,
        results=results,
    )
    if int(artifact_result.get("completed_candidates", -1)) != expected_candidates:
        raise RuntimeError(f"聚合候选账户数错误: {artifact_result}")
    if int(artifact_result.get("completed_cells", -1)) != expected_cells:
        raise RuntimeError(f"聚合多头 cell 数错误: {artifact_result}")

    result_dir = round_dir / "results"
    artifact_files = sorted(path for path in result_dir.iterdir() if path.is_file())
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "round": round_dir.name,
        "candidate_count": len(results),
        "selected_cell_count": expected_cells,
        "suspect_count": sum(bool(item["has_suspect"]) for item in results),
        "artifact_result": artifact_result,
        "artifacts": {
            path.name: {
                "size": path.stat().st_size,
                "sha256": _sha256(path),
            }
            for path in artifact_files
        },
    }
    (round_dir / "FINALIZE_REPORT.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    metadata_path = round_dir / "_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata.setdefault("phases", {})["research_artifacts"] = "done"
    metadata["candidate_count"] = len(results)
    metadata["selected_cell_count"] = expected_cells
    metadata["finalize_report"] = "FINALIZE_REPORT.json"
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return payload


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--round-dir",
        type=Path,
        default=PROJECT_DIR / "rounds" / "r1",
        help="待重建的 round 目录",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = finalize_round(args.round_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
