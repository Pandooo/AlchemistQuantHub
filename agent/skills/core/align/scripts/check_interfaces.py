"""check_interfaces — Public Interfaces 不变性 (复用 improve/check_contract.py).

简化策略 (M2): 只跑契约扫描, 与上次 align 报告对比 added/removed 集合.
M2.5+ 改为 git HEAD~1 真实 diff.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _import_check_contract(repo_root: Path):
    import importlib.util

    path = repo_root / "agent" / "skills" / "core" / "improve" / "scripts" / "check_contract.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("check_contract", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _last_align_report(repo_root: Path) -> dict | None:
    reports = sorted(
        (repo_root / ".platform" / "scaffold_reports").glob("core_align__*.json")
    )
    if len(reports) < 2:
        return None  # 第一次跑, 无历史对比
    # 取倒数第二份 (最新一份是当前正在写入)
    prev = reports[-2]
    try:
        return json.loads(prev.read_text(encoding="utf-8"))
    except Exception:
        return None


def run(repo_root: Path) -> dict:
    cc = _import_check_contract(repo_root)
    if cc is None:
        return {"status": "SKIP", "reason": "check_contract.py 未找到"}
    try:
        contract = cc.run(repo_root)
    except Exception as exc:  # noqa: BLE001
        return {"status": "ERROR", "error": repr(exc)}

    current_syms: set[str] = set(contract.get("usage", {}).keys())

    prev = _last_align_report(repo_root)
    if not prev:
        return {
            "status": "PASS",
            "summary": f"基线快照建立 ({len(current_syms)} 符号), 无历史可比",
            "added": [],
            "removed": [],
            "high_impact": contract.get("high_impact", {}),
        }

    prev_syms = set(prev.get("checks", {}).get("interfaces", {}).get("symbols", []))
    added = sorted(current_syms - prev_syms)
    removed = sorted(prev_syms - current_syms)

    status = "PASS" if not removed else "FAIL"
    return {
        "status": status,
        "summary": f"+{len(added)} / -{len(removed)} (vs 上次 align)",
        "added": added,
        "removed": removed,
        "violations": [f"删除符号 (须 major bump): {s}" for s in removed],
        "symbols": sorted(current_syms),
    }
