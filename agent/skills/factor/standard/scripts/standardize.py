#!/usr/bin/env python3
"""因子标准化主入口 (SKILL §7).

强约束铁律: 标准化作业不允许 agent 手工 cp/mv/Edit. 必须走本脚本.

用法:
  research_replication 路径:
    .venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} \\
        --origin research_replication --user $(git config user.name)
  self_built 路径同 research_replication, 但 MANIFEST.origin = self_built.

  matrix_derived 路径:
    .venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} \\
        --origin matrix_derived --user $(git config user.name) \\
        --formula "BP_MRQ = bp_mrq" --matrix-fields "bp_mrq" --category value

  --dry-run: 只校验, 不写
  --bump major|minor|patch: 版本号语义 (默认 minor)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[5]
SCRIPTS_DIR = Path(__file__).parent
STANDARD_ROOT = ROOT / "factor" / "standard"

VALID_CATEGORIES = (
    "size",
    "beta",
    "momentum",
    "reversal",
    "volatility",
    "value",
    "liquidity",
    "growth",
    "profit",
    "sentiment",
    "other",
)


def alloc_version(category: str, name: str) -> int:
    cat_dir = STANDARD_ROOT / category / name
    if not cat_dir.exists():
        return 1
    versions = [int(p.name[1:]) for p in cat_dir.iterdir() if p.is_dir() and p.name.startswith("v") and p.name[1:].isdigit()]
    return (max(versions) + 1) if versions else 1


def find_research_factor(factor_name: str) -> Path:
    """通过 FactorRegistry 动态发现 factor/research 路径 (_path_index.yaml 范式已废弃)."""
    # 优先走 FactorRegistry 动态扫盘 (CLAUDE.md 强约束: research 因子不再维护 _path_index.yaml)
    try:
        from quant_core.factor import FactorRegistry
        reg = FactorRegistry()
        reg.discover(refresh=True)
        for entry in reg.list_factors():
            if entry.source != "research":
                continue
            # 用 factor_code (UPPER_SNAKE) 或 name (snake_case 目录名) 匹配
            entry_name = Path(entry.path).parent.parent.name  # exploration/factor.py → exploration → name
            if entry_name == factor_name or entry.factor_code == factor_name.upper():
                return Path(entry.path).parent.parent  # exploration/ → factor 根目录
    except Exception:
        pass
    # 回退: 直接按 factor/research/*/factor_name 扫
    candidates = list(ROOT.glob(f"factor/research/*/{factor_name}"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(
        f"FactorRegistry + 路径扫盘均未找到 factor_name={factor_name!r}; "
        f"确认 factor/research/<user>/{factor_name}/exploration/factor.py 含 Factor 类"
    )


def collect_sub_factors(research_dir: Path) -> list[Path]:
    sub_dir = research_dir / "exploration" / "sub_factors"
    if not sub_dir.exists():
        return []
    return [p for p in sub_dir.iterdir() if p.is_dir() and (p / "factor.py").exists()]


def check_sub_factor_consistency(factor_py: Path, sub_factor_dirs: list[Path]) -> tuple[bool, str]:
    """SKILL §5.1: factor.py cache_inputs 必须与 sub_factors/ 目录一致."""
    import re
    text = factor_py.read_text(encoding="utf-8")
    cache_input_names = set(re.findall(
        r"CacheRef\(\s*user=[\"'][^\"']+[\"']\s*,\s*factor_name=[\"']([^\"']+)[\"']", text,
    ))
    sub_factor_names = {p.name for p in sub_factor_dirs}
    # 主因子 factor_code 提取
    code_match = re.search(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text)
    main_code = code_match.group(1) if code_match else "MAIN"
    # 子因子的 factor_code 形如 MAIN__sub_name, 提取 sub_name 部分
    declared_subs = {n.split("__", 1)[1] for n in cache_input_names if "__" in n and n.startswith(f"{main_code}__")}
    if declared_subs != sub_factor_names:
        diff = declared_subs ^ sub_factor_names
        return False, (f"factor.py cache_inputs 与 sub_factors/ 不一致: "
                       f"差集={diff}, declared={declared_subs}, dirs={sub_factor_names}")
    return True, f"{len(sub_factor_names)} 个子因子一致"


def find_main_round(research_dir: Path) -> Path:
    """找含 BACKTEST_REPORT.md 的最新轮次."""
    rounds = research_dir / "rounds"
    if not rounds.exists():
        raise FileNotFoundError(f"无 rounds 目录: {rounds}")
    main = None
    for r in sorted(rounds.iterdir()):
        if (r / "BACKTEST_REPORT.md").exists():
            main = r
    if main is None:
        raise FileNotFoundError("无含 BACKTEST_REPORT.md 的轮次")
    return main


def validate_round_gate(round_dir: Path, *, origin: str, allow_suspect: bool = False) -> None:
    """入库前校验 backtest/align gate, 防止绕过三步飞轮."""
    meta_path = round_dir / "_metadata.json"
    if not meta_path.exists():
        raise RuntimeError(f"缺 _metadata.json: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    phases = meta.get("phases") or {}

    backtest_ok = (
        phases.get("backtest_factors") == "done"
        or phases.get("backtest") in {"done", "passed"}
    )
    if not backtest_ok:
        raise RuntimeError(
            "backtest gate 未通过: 需要 phases.backtest_factors='done' "
            "(legacy 可为 phases.backtest='passed')"
        )
    if meta.get("backtest_suspect"):
        if not allow_suspect:
            raise RuntimeError("backtest_suspect=True, 需先修复或走用户授权覆盖流程")
        print(
            "⚠️  backtest_suspect=True: 用户已授权按 accepted_with_residual 入库, "
            "MANIFEST 会保留残差说明, 不标记为 passed."
        )

    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        raise RuntimeError(f"缺 factors/ 目录: {factors_dir}")
    factor_dirs = sorted([p for p in factors_dir.iterdir() if p.is_dir()])
    if not factor_dirs:
        raise RuntimeError(f"factors/ 下无单因子产物: {factors_dir}")
    for factor_dir in factor_dirs:
        qc_path = factor_dir / "factor_quick_check.json"
        leakage_path = factor_dir / "leakage_audit.json"
        if not qc_path.exists():
            raise RuntimeError(f"{factor_dir.name}: 缺 factor_quick_check.json")
        if not leakage_path.exists():
            raise RuntimeError(f"{factor_dir.name}: 缺 leakage_audit.json, 请先重跑/补跑 auto-factor-replicate:backtest")
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
        checks = qc.get("checks") or {}
        if checks.get("leakage_audit_status") == "FAIL":
            raise RuntimeError(f"{factor_dir.name}: leakage_audit FAIL, 禁止入库")
        if not checks.get("leakage_audit_status"):
            raise RuntimeError(f"{factor_dir.name}: factor_quick_check 缺 leakage_audit_status")
        if not qc.get("standard_low_frequency"):
            raise RuntimeError(f"{factor_dir.name}: 缺 standard_low_frequency, 请先补低频 T+1 标准回测产物")

    checkpoints_dir = round_dir / "checkpoints"
    if checkpoints_dir.exists():
        registry_path = checkpoints_dir / "checkpoint_registry.json"
        if not registry_path.exists():
            raise RuntimeError("模型类因子存在 checkpoints/ 但缺 checkpoint_registry.json")
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        if registry.get("status") == "FAIL":
            raise RuntimeError("checkpoint_registry status=FAIL, 禁止入库")
        if registry.get("missing"):
            raise RuntimeError(f"checkpoint_registry 存在缺失 seed/year: {registry.get('missing')}")

    if origin == "research_replication":
        align_ok = (
            phases.get("align_full") in {"done", "passed"}
            or phases.get("align") in {"done", "passed"}
        )
        align_report_exists = (
            (round_dir / "ALIGN_REPORT.md").exists()
            or (round_dir.parent.parent / "ALIGN_REPORT.md").exists()
        )
        if not align_ok or not align_report_exists:
            raise RuntimeError(
                "align gate 未通过: research_replication 需要 align_full done/passed "
                "且存在 ALIGN_REPORT.md"
            )


def validation_attrs_from_round(round_dir: Path, *, allow_suspect: bool) -> dict[str, Any]:
    meta_path = round_dir / "_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    if meta.get("backtest_suspect"):
        breaches = meta.get("suspect_breaches") or []
        return {
            "audit_status": "below_anchor_overridden",
            "validation_status": "accepted_with_residual",
            "validation_scope": "r1 Phase A leakage PASS + align_full done; backtest_suspect retained",
            "residual_explanation": (
                "Phase A 结果强度超过 sanity 阈值; 已完成前视/乱序/行业 PIT/adj_factor/vwap 审计, "
                "但 ALIGN_REPORT 仍要求未来用修复后的数据环境重新训练确认。"
            ),
            "suspect_accepted": bool(allow_suspect),
            "suspect_breaches": breaches,
        }
    return {
        "audit_status": "passed",
        "validation_status": "accepted_with_residual",
        "validation_scope": "backtest_factors done + leakage audit PASS + align_full done",
        "residual_explanation": None,
    }


def validate_upstream_matrix_pipeline(research_dir: Path) -> None:
    """防止 research 私有 raw→matrix 脚本在标准化时被静默丢弃."""
    exploration = research_dir / "exploration"
    if not exploration.exists():
        return

    candidates = sorted(
        {
            *exploration.glob("build*matrix*.py"),
            *exploration.glob("build*matrices*.py"),
            *exploration.glob("build_*matrix*.py"),
            *exploration.glob("build_*matrices*.py"),
        }
    )
    if not candidates:
        return

    spec_path = research_dir / "SPEC.md"
    spec_text = spec_path.read_text(encoding="utf-8") if spec_path.exists() else ""
    import re
    pipeline_paths = sorted(set(re.findall(r"data/pipeline/sources/[A-Za-z0-9_./-]+\.py", spec_text)))
    missing_pipeline_paths = [p for p in pipeline_paths if not (ROOT / p).exists()]

    private_builders: list[str] = []
    for path in candidates:
        text = path.read_text(encoding="utf-8")
        delegates_to_pipeline = "data.pipeline.sources." in text or "data/pipeline/sources/" in text
        does_matrix_work = (
            "raw_to_matrix" in text
            or ".data/raw" in text
            or "MatrixAdapter" in text
            or ".data/matrix" in text
        )
        if does_matrix_work and not delegates_to_pipeline:
            private_builders.append(str(path.relative_to(ROOT)))

    if private_builders or not pipeline_paths or missing_pipeline_paths:
        details = []
        if private_builders:
            details.append(f"research 私有 matrix-build 脚本: {private_builders}")
        if not pipeline_paths:
            details.append("SPEC.md 未记录 data/pipeline/sources/.../*.py 上游 matrix 构建入口")
        if missing_pipeline_paths:
            details.append(f"SPEC.md 记录的 pipeline 文件不存在: {missing_pipeline_paths}")
        raise RuntimeError(
            "上游 matrix 构建链路未接入 data pipeline, 禁止标准化。"
            "标准包只保留 factor.py + MANIFEST.json, exploration helper 不会入库; "
            "请先把 raw→matrix 逻辑迁移到 data/pipeline/sources/<group>/<dataset>/, "
            "并将 exploration 旧脚本改为 wrapper。"
            f" 详情: {'; '.join(details)}"
        )


def matrix_inputs_from_factor(factor_py: Path) -> list[str]:
    """从 factor.py 的 BaseFactor dependencies 读取 matrix/factor 输入字段."""
    try:
        from quant_core.factor import load_factor_classes
        fields: list[str] = []
        for cls in load_factor_classes(factor_py):
            for dep in cls.definition().dependencies:
                if dep.field not in fields:
                    fields.append(dep.field)
        return fields
    except Exception:
        return []


def _known_standard_factor_codes() -> set[str]:
    catalog_path = STANDARD_ROOT / "catalog.yaml"
    if not catalog_path.exists():
        return set()
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    return {
        str(item.get("factor_code")).upper()
        for item in catalog.get("factors", [])
        if item.get("factor_code")
    }


def manifest_attrs(category: str, origin: str, style: str | None = None) -> dict:
    return {
        "origin": origin,
        "category": category,
        "style": style or category,
    }


def write_files(target: Path, *, factor_py_src: Path, attrs: dict,
                factor_code: str, factor_name: str,
                origin: str, source_path: str,
                user: str = "agent",
                core_version: str = "1.0.0a6") -> dict:
    target.mkdir(parents=True, exist_ok=True)
    from quant_core.factor import load_factor_classes
    classes = load_factor_classes(factor_py_src)
    if len(classes) > 1:
        try:
            from quant_core.factor.ast_extractor import extract_single_factor_class
            source_code = factor_py_src.read_text(encoding="utf-8")
            extracted = extract_single_factor_class(source_code, factor_code, rename_to="Factor")
            (target / "factor.py").write_text(extracted, encoding="utf-8")
        except Exception as exc:
            import warnings
            warnings.warn(f"AST 拆散失败 ({exc}), 回退为整体复制 factor.py", stacklevel=2)
            shutil.copy2(factor_py_src, target / "factor.py")
    else:
        shutil.copy2(factor_py_src, target / "factor.py")

    written = (target / "factor.py").read_text(encoding="utf-8")
    if "from factor.research" in written or "import factor.research" in written:
        raise RuntimeError(
            f"★ P0 违规: 生成的 standard factor.py 引用了 research 代码. "
            f"standard 必须 standalone. 请确保 ast_extractor 正确拆散, "
            f"或手工将 research 代码完整复制到 standard factor.py 中"
        )

    from quant_core.factor.standard_register import normalize_standard_dependency_spec

    dependency_spec = normalize_standard_dependency_spec(
        target / "factor.py",
        manifest={},
        factor_code=factor_code,
        known_factor_codes=_known_standard_factor_codes() | {factor_code.upper()},
    )
    manifest = {
        "factor_code": factor_code,
        "factor_name": factor_name,
        "category": attrs.get("category") or target.parent.parent.name,
        "style": attrs.get("style") or target.parent.parent.name,
        "version": target.name,
        "core_version": core_version,
        "origin": origin,
        "source_path": source_path,
        "user": user,
        "audit_status": attrs.get("audit_status", "pending"),
        "validation_status": attrs.get("validation_status", "pending"),
        "validation_scope": attrs.get("validation_scope"),
        "residual_explanation": attrs.get("residual_explanation"),
        "suspect_accepted": attrs.get("suspect_accepted", False),
        "suspect_breaches": attrs.get("suspect_breaches", []),
        "migrated_at": datetime.now(timezone.utc).isoformat(),
        "matrix_inputs": dependency_spec["matrix_inputs"],
        "upstream_factor_codes": dependency_spec["upstream_factor_codes"],
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (target / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def _json_load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _json_safe(value):
    try:
        import numpy as np
        import pandas as pd
    except Exception:  # pragma: no cover - optional import for scalar cleanup only
        np = None
        pd = None
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else None
    if np is not None and isinstance(value, (np.integer,)):
        return int(value)
    if np is not None and isinstance(value, (np.floating,)):
        f = float(value)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    if pd is not None and isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return str(value)


def _json_dump(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(_json_safe(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _sha256(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _checkpoint_pairs_for_factor(factor_code: str, checkpoint_root: Path) -> list[tuple[str, str]]:
    code = factor_code.upper()
    explicit = {
        "RNN_DAY_UNI": [("day", "uni")],
        "RNN_DAY_MULTI": [("day", "multi")],
        "RNN_MS_UNI": [("ms", "uni")],
        "RNN_MS_MULTI": [("ms", "multi")],
    }
    if code in explicit:
        return explicit[code]
    if code == "RNN_MULTIFREQ_AVG":
        return []
    pairs: list[tuple[str, str]] = []
    for dataset_dir in sorted(p for p in checkpoint_root.iterdir() if p.is_dir()):
        for mode_dir in sorted(p for p in dataset_dir.iterdir() if p.is_dir()):
            pairs.append((dataset_dir.name, mode_dir.name))
    return pairs


def _rewrite_checkpoint_manifest(src: Path, dst: Path, *, dataset: str, mode: str) -> None:
    payload = _json_load(src)
    payload["files"] = [
        str(Path("artifacts") / "checkpoints" / dataset / mode / Path(item).name)
        for item in payload.get("files", [])
    ]
    payload["artifact_root"] = "artifacts/checkpoints"
    dst.parent.mkdir(parents=True, exist_ok=True)
    _json_dump(dst, payload)


def copy_model_artifacts(cache_dir: Path, *, factor_code: str, round_dir: Path | None) -> dict[str, Any] | None:
    if round_dir is None:
        return None
    checkpoint_root = round_dir / "checkpoints"
    if not checkpoint_root.exists():
        return None

    pairs = _checkpoint_pairs_for_factor(factor_code, checkpoint_root)
    if not pairs:
        return {
            "type": "composite_factor",
            "storage": "cache",
            "cache_relative_path": None,
            "requires_upstream_model_artifacts": True,
            "upstream_factor_codes": ["RNN_DAY_UNI", "RNN_DAY_MULTI", "RNN_MS_UNI", "RNN_MS_MULTI"],
            "source_round": str(round_dir.relative_to(ROOT)),
        }

    registry_path = checkpoint_root / "checkpoint_registry.json"
    if not registry_path.exists():
        raise RuntimeError(f"模型权重存在但缺 checkpoint_registry.json: {registry_path}")
    registry = _json_load(registry_path)
    if registry.get("status") == "FAIL" or registry.get("missing"):
        raise RuntimeError(f"checkpoint registry 非完整状态: status={registry.get('status')} missing={registry.get('missing')}")

    artifact_root = cache_dir / "artifacts" / "checkpoints"
    selected_records: list[dict[str, Any]] = []
    copied_files: list[dict[str, Any]] = []
    pair_set = set(pairs)
    for dataset, mode in pairs:
        src_dir = checkpoint_root / dataset / mode
        if not src_dir.exists():
            raise RuntimeError(f"缺 checkpoint 子目录: {src_dir}")
        dst_dir = artifact_root / dataset / mode
        dst_dir.mkdir(parents=True, exist_ok=True)
        for src_pt in sorted(src_dir.glob("year_*_seed_*.pt")):
            dst_pt = dst_dir / src_pt.name
            shutil.copy2(src_pt, dst_pt)
            copied_files.append({
                "path": str(dst_pt.relative_to(cache_dir)),
                "size_bytes": dst_pt.stat().st_size,
                "sha256": _sha256(dst_pt),
            })
        for src_manifest in sorted(src_dir.glob("year_*_manifest.json")):
            dst_manifest = dst_dir / src_manifest.name
            _rewrite_checkpoint_manifest(src_manifest, dst_manifest, dataset=dataset, mode=mode)
            copied_files.append({
                "path": str(dst_manifest.relative_to(cache_dir)),
                "size_bytes": dst_manifest.stat().st_size,
                "sha256": _sha256(dst_manifest),
            })

    for record in registry.get("records", []):
        dataset = str(record.get("dataset"))
        mode = str(record.get("mode"))
        if (dataset, mode) not in pair_set:
            continue
        rec = dict(record)
        rec["factor_code"] = factor_code
        rec["path"] = str(Path("artifacts") / "checkpoints" / dataset / mode / Path(record["path"]).name)
        rec["manifest_path"] = str(Path("artifacts") / "checkpoints" / dataset / mode / Path(record["manifest_path"]).name)
        selected_records.append(rec)

    expected_seed_count = int(registry.get("expected_seed_count") or 0)
    years = sorted({int(r["year"]) for r in selected_records})
    seeds = sorted({int(r["seed"]) for r in selected_records})
    copied_registry = {
        "status": "PASS",
        "root": "artifacts/checkpoints",
        "source_round": str(round_dir.relative_to(ROOT)),
        "factor_code": factor_code,
        "expected_seed_count": expected_seed_count,
        "datasets": sorted({p[0] for p in pairs}),
        "modes": sorted({p[1] for p in pairs}),
        "years": years,
        "seeds": seeds,
        "missing": [],
        "records": selected_records,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _json_dump(artifact_root / "checkpoint_registry.json", copied_registry)
    copied_files.append({
        "path": "artifacts/checkpoints/checkpoint_registry.json",
        "size_bytes": (artifact_root / "checkpoint_registry.json").stat().st_size,
        "sha256": _sha256(artifact_root / "checkpoint_registry.json"),
    })
    total_bytes = sum(item["size_bytes"] for item in copied_files)
    manifest_payload = {
        "type": "torch_checkpoints",
        "storage": "cache",
        "cache_relative_path": "artifacts/checkpoints",
        "registry": "artifacts/checkpoints/checkpoint_registry.json",
        "status": "PASS",
        "datasets": sorted({p[0] for p in pairs}),
        "modes": sorted({p[1] for p in pairs}),
        "years": years,
        "seeds": seeds,
        "expected_seed_count": expected_seed_count,
        "record_count": len(selected_records),
        "file_count": len(copied_files),
        "total_bytes": total_bytes,
        "source_round": str(round_dir.relative_to(ROOT)),
        "cache_dir": str(cache_dir.relative_to(ROOT)),
    }
    cache_payload = dict(manifest_payload)
    cache_payload["files"] = copied_files
    _json_dump(cache_dir / "artifacts" / "MODEL_ARTIFACTS.json", cache_payload)
    return manifest_payload


STANDARD_MODEL_TRAIN_ENTRYPOINT = '''#!/usr/bin/env python3
"""Train missing checkpoints for this standard RNN factor from a model plan."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path


def _project_root() -> Path:
    return Path(__file__).resolve().parents[5]


def _cache_dir() -> Path:
    version_dir = Path(__file__).resolve().parent
    factor_dir = version_dir.parent
    style_dir = factor_dir.parent
    return _project_root() / ".data" / "cache" / "factor" / style_dir.name / factor_dir.name


def _load_plan(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Train RNN checkpoints for a standard factor.")
    parser.add_argument("--plan", required=True, help="model_update_plan_*.json generated by factor_standard plan-model/update.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = _project_root()
    sys.path.insert(0, str(root))
    cache_dir = _cache_dir()
    checkpoint_dir = cache_dir / "artifacts" / "checkpoints"
    runtime_dir = cache_dir / "artifacts" / "logs"
    plan = _load_plan(Path(args.plan))
    factor_code = str(plan.get("factor_code") or "")
    tasks = [task for task in (plan.get("training_tasks") or []) if task.get("factor_code") == factor_code]
    payload = {
        "factor_code": factor_code,
        "task_count": len(tasks),
        "tasks": tasks,
        "checkpoint_dir": str(checkpoint_dir),
    }
    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if not tasks:
        print(json.dumps({**payload, "status": "skipped", "reason": "no matching tasks"}, ensure_ascii=False, indent=2))
        return 0

    os.environ["AQH_RNN_ALLOW_TRAINING"] = "1"
    os.environ.pop("AQH_RNN_REQUIRE_CHECKPOINTS", None)
    os.environ["AQH_RNN_CHECKPOINT_DIR"] = str(checkpoint_dir)
    os.environ["AQH_RNN_RUNTIME_DIR"] = str(runtime_dir)

    from quant_core.factor import FactorRunner, load_factor_classes
    from quant_core.factor.runner import make_loader
    from quant_core.runtime import write_checkpoint_registry

    classes = load_factor_classes(Path(__file__).with_name("factor.py"))
    if not classes:
        raise RuntimeError("No Factor class found in factor.py")
    cls = classes[0]
    runner = FactorRunner(
        close_field="ricequant_cn_eq_stock_quote_1d_close",
        adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor",
    )
    loader = make_loader(stage="standard")
    results = []
    for task in tasks:
        start = str(task.get("trigger_start") or f"{int(task['year'])}-01-01")
        end = str(task.get("trigger_end") or f"{int(task['year'])}-12-31")
        result = runner.run(
            factor=cls,
            start=start,
            end=end,
            horizons=(21,),
            n_groups=10,
            save_cache=False,
            data_loader=loader,
        )
        results.append({
            "dataset": task.get("dataset"),
            "mode": task.get("mode"),
            "year": task.get("year"),
            "shape": list(result.factor_values.shape),
        })

    expected = int(len(tasks[0].get("seeds") or []) or 3)
    registry = write_checkpoint_registry(checkpoint_dir, expected_seed_count=expected, factor_code=factor_code)
    status_path = cache_dir / "artifacts" / "model_training_status.json"
    status_path.write_text(
        json.dumps({
            "status": registry.status,
            "factor_code": factor_code,
            "results": results,
            "checkpoint_registry": str(checkpoint_dir / "checkpoint_registry.json"),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"status": registry.status, "results": results, "status_path": str(status_path)}, ensure_ascii=False, indent=2))
    return 0 if registry.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''


def model_update_policy_from_artifacts(model_artifacts: dict[str, Any]) -> dict[str, Any] | None:
    if model_artifacts.get("type") != "torch_checkpoints":
        return None
    return {
        "kind": "annual_checkpoint",
        "model_key": ["dataset", "mode", "year", "seed"],
        "inference_policy": "exact_year",
        "retrain_start_year": None,
        "allow_year_alias": False,
        "train_entrypoint": "train.py",
        "execution": {
            "gpu_required": True,
            "preferred_backend": "featurize",
            "local_allowed": False,
        },
        "resource_profile": {
            "parallel_axes": ["dataset", "mode", "seed"],
            "expected_seed_count": int(model_artifacts.get("expected_seed_count") or 1),
        },
    }


def write_model_train_entrypoint(target: Path, model_artifacts: dict[str, Any]) -> None:
    if model_artifacts.get("type") != "torch_checkpoints":
        return
    train_path = target / "train.py"
    train_path.write_text(STANDARD_MODEL_TRAIN_ENTRYPOINT, encoding="utf-8")
    train_path.chmod(0o755)


def update_manifest(target: Path, updates: dict[str, Any]) -> dict[str, Any]:
    manifest_path = target / "MANIFEST.json"
    manifest = _json_load(manifest_path)
    manifest.update(updates)
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _json_dump(manifest_path, manifest)
    return manifest


def update_latest_symlink(target: Path) -> None:
    parent = target.parent  # <name>/
    latest = parent / "latest"
    if latest.is_symlink() or latest.exists():
        latest.unlink()
    latest.symlink_to(target.name)


def call_verify(target: Path) -> bool:
    """调 verify_standard.py 跑标准包契约校验."""
    cmd = [sys.executable, str(SCRIPTS_DIR / "verify_standard.py"), str(target)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return False
    return True


def call_rebuild_pipeline_registry() -> bool:
    """从 factor/standard/catalog.yaml 派生 registry.yaml."""
    print("\n=== 调 rebuild_pipeline_registry.py 派生 factor_standard registry.yaml ===")
    cmd = [sys.executable, str(SCRIPTS_DIR / "rebuild_pipeline_registry.py")]
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return False
    return True


def call_pipeline_init(factor_code: str, eval_start: str | None = None, eval_end: str | None = None) -> dict:
    """调 factor_standard pipeline init_factor — 落 cache 第三层.

    与 standard skill 责任分离: skill 注册 registry, pipeline 跑 FactorRunner 落 cache.
    """
    print(f"\n=== 调 factor_standard pipeline init_factor({factor_code}) ===")
    cmd = [sys.executable, "-m", "data.pipeline.sources.factor_standard.cli",
           "init", factor_code, "--force"]
    if eval_start:
        cmd += ["--start", eval_start]
    if eval_end:
        cmd += ["--end", eval_end]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + ":" + env.get("PYTHONPATH", "")
    result = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ROOT))
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return {"status": "failed", "stderr": result.stderr[-500:]}
    try:
        return _extract_last_json_object(result.stdout) or {"status": "done"}
    except Exception:
        return {"status": "done"}


def _extract_last_json_object(text: str) -> dict | None:
    decoder = json.JSONDecoder()
    for idx in range(len(text) - 1, -1, -1):
        if text[idx] != "{":
            continue
        try:
            obj, end = decoder.raw_decode(text[idx:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and text[idx + end:].strip() == "":
            return obj
    return None


def call_build_catalog() -> bool:
    """调 build_catalog.py 重建 factor/standard/catalog.yaml — SKILL §8.2."""
    print("\n=== 调 build_catalog.py 重建 factor/standard/catalog.yaml ===")
    cmd = [sys.executable, str(SCRIPTS_DIR / "build_catalog.py")]
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return False
    return True


def _factor_cache_root() -> Path:
    settings_path = ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        configured = cfg.get("paths", {}).get("cache", {}).get("factor")
        if configured:
            return ROOT / configured
    return ROOT / ".data" / "cache" / "factor"


class StandardizeTransaction:
    """标准包 + 派生索引 + cache 第三层的轻量可恢复事务."""

    def __init__(self, *, target: Path, factor_code: str) -> None:
        self.target = target
        self.factor_code = factor_code
        self.catalog_path = STANDARD_ROOT / "catalog.yaml"
        self.registry_path = ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"
        self.cache_dir = _factor_cache_root() / target.parent.parent.name / factor_code.lower()
        self.cache_backup: Path | None = None
        self.index_snapshots: dict[Path, str | None] = {}
        self.latest = target.parent / "latest"
        self.latest_snapshot: tuple[bool, bool, str | None] = (False, False, None)

    def begin(self) -> None:
        for path in (self.catalog_path, self.registry_path):
            self.index_snapshots[path] = path.read_text(encoding="utf-8") if path.exists() else None
        if self.latest.exists() or self.latest.is_symlink():
            self.latest_snapshot = (
                True,
                self.latest.is_symlink(),
                os.readlink(self.latest) if self.latest.is_symlink() else self.latest.read_text(encoding="utf-8"),
            )
        if self.cache_dir.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
            self.cache_backup = self.cache_dir.with_name(f".{self.cache_dir.name}.rollback.{stamp}")
            if self.cache_backup.exists():
                shutil.rmtree(self.cache_backup)
            shutil.move(str(self.cache_dir), str(self.cache_backup))

    def rollback(self) -> None:
        if self.target.exists():
            shutil.rmtree(self.target)
        for path, content in self.index_snapshots.items():
            if content is None:
                if path.exists():
                    path.unlink()
            else:
                path.write_text(content, encoding="utf-8")
        if self.cache_dir.exists():
            shutil.rmtree(self.cache_dir)
        if self.cache_backup and self.cache_backup.exists():
            shutil.move(str(self.cache_backup), str(self.cache_dir))
        existed, was_symlink, payload = self.latest_snapshot
        if self.latest.exists() or self.latest.is_symlink():
            self.latest.unlink()
        if existed and payload is not None:
            if was_symlink:
                self.latest.symlink_to(payload)
            else:
                self.latest.write_text(payload, encoding="utf-8")

    def commit(self) -> None:
        if self.cache_backup and self.cache_backup.exists():
            shutil.rmtree(self.cache_backup)


def _run_standardize_transaction(
    *,
    target: Path,
    factor_py_src: Path,
    attrs: dict,
    factor_code: str,
    factor_name: str,
    origin: str,
    source_path: str,
    user: str,
    eval_start: str | None,
    eval_end: str | None,
    round_dir: Path | None = None,
) -> tuple[int, dict, bool]:
    tx = StandardizeTransaction(target=target, factor_code=factor_code)
    try:
        tx.begin()
        write_files(
            target=target,
            factor_py_src=factor_py_src,
            attrs=attrs,
            factor_code=factor_code,
            factor_name=factor_name,
            origin=origin,
            source_path=source_path,
            user=user,
        )
        model_artifacts = copy_model_artifacts(tx.cache_dir, factor_code=factor_code, round_dir=round_dir)
        if model_artifacts is not None:
            manifest_updates: dict[str, Any] = {"model_artifacts": model_artifacts}
            model_policy = model_update_policy_from_artifacts(model_artifacts)
            if model_policy is not None:
                manifest_updates["model_update_policy"] = model_policy
                write_model_train_entrypoint(target, model_artifacts)
            update_manifest(target, manifest_updates)
        catalog_ok = call_build_catalog()
        registry_ok = call_rebuild_pipeline_registry()
        if not catalog_ok or not registry_ok:
            raise RuntimeError("catalog/registry 派生失败")

        pipeline_result = call_pipeline_init(
            factor_code,
            eval_start=eval_start,
            eval_end=eval_end,
        )
        if pipeline_result.get("status") == "failed":
            raise RuntimeError(f"pipeline init 失败: {pipeline_result.get('error') or pipeline_result.get('stderr')}")

        if not call_verify(target):
            raise RuntimeError("标准包契约校验失败")

        update_latest_symlink(target)
        tx.commit()
        return 0, pipeline_result, catalog_ok
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 标准化事务失败, 回滚标准包 + cache + registry: {exc}", file=sys.stderr)
        tx.rollback()
        return 1, {"status": "failed", "error": str(exc)}, False


def standardize_research(args: argparse.Namespace) -> int:
    origin = args.origin
    research_dir = find_research_factor(args.factor_name)
    round_dir = find_main_round(research_dir)
    validate_round_gate(round_dir, origin=origin, allow_suspect=args.allow_suspect)
    validate_upstream_matrix_pipeline(research_dir)
    factor_py_src = research_dir / "exploration" / "factor.py"
    if not factor_py_src.exists():
        raise FileNotFoundError(f"factor.py 不存在: {factor_py_src}")

    sub_factor_srcs = collect_sub_factors(research_dir)
    if sub_factor_srcs:
        ok, msg = check_sub_factor_consistency(factor_py_src, sub_factor_srcs)
        if not ok:
            raise RuntimeError(f"子因子一致性校验失败: {msg}")
        print(f"📦 检测到 {len(sub_factor_srcs)} 个子因子: {[p.name for p in sub_factor_srcs]}")
        print("    → 当前 standard 包仅保留 factor.py + MANIFEST.json; 子因子关系写入 factor.py/cache 依赖链.")

    # factor_code / category 从 factor.py 解析
    # ★ multi-factor 支持: --factor-code 显式指定 (优先) / 默认取第一个
    text = factor_py_src.read_text(encoding="utf-8")
    import re
    requested_code = getattr(args, "factor_code", None)
    if requested_code:
        # 验证 factor.py 含该 factor_code
        all_codes = re.findall(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text)
        if requested_code not in all_codes:
            raise ValueError(f"--factor-code {requested_code!r} 不在 factor.py 中 (含: {all_codes})")
        code = requested_code
        # 从 factor.py AST 找该 factor_code 所在类的 category
        from quant_core.factor import load_factor_classes
        classes = load_factor_classes(factor_py_src)
        target_cls = next((c for c in classes if c.factor_code == code), None)
        if target_cls is None:
            raise ValueError(f"load_factor_classes 未找到 factor_code={code}")
        category = (target_cls.category or "other").lower()
    else:
        code = re.search(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text).group(1)
        cat_m = re.search(r"category\s*=\s*[\"']([^\"']+)[\"']", text)
        category = (cat_m.group(1) if cat_m else "other").lower()
    if category not in VALID_CATEGORIES:
        raise ValueError(f"category {category!r} 非法 (允许 {VALID_CATEGORIES})")

    # ★ target 目录用 factor_code_lower (避免多因子 dir 冲突), 不再用 research_dir.name
    factor_name = code.lower()
    v_n = alloc_version(category, factor_name)
    target = STANDARD_ROOT / category / factor_name / f"v{v_n}"

    attrs = manifest_attrs(category=category, origin=origin)
    attrs.update(validation_attrs_from_round(round_dir, allow_suspect=args.allow_suspect))

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        return 0

    print(f"📁 标准包目标: {target}")
    status_code, pipeline_result, catalog_ok = _run_standardize_transaction(
        target=target,
        factor_py_src=factor_py_src,
        attrs=attrs,
        factor_code=code,
        factor_name=factor_name,
        origin=origin,
        source_path=str(research_dir.relative_to(ROOT)),
        user=args.user,
        eval_start=getattr(args, "eval_start", None),
        eval_end=getattr(args, "eval_end", None),
        round_dir=round_dir,
    )
    if status_code != 0:
        return status_code
    _emit_standardize_report(code, v_n, target, pipeline_result, catalog_ok, args.user)
    return 0


def _emit_standardize_report(factor_code: str, v_n: int, target: Path,
                             pipeline_result: dict, catalog_ok: bool, user: str) -> None:
    """输出标准化报告 — 产物清单表 (替代旧 1 行报告)."""
    pipeline_status = pipeline_result.get("status", "unknown")
    pipeline_emoji = {"done": "✅", "skipped": "⏭", "failed": "❌"}.get(pipeline_status, "⚠️")
    catalog_emoji = "✅" if catalog_ok else "❌"

    settings_path = ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        cache_root = ROOT / (cfg.get("paths", {}).get("cache", {}).get("factor") or ".data/cache/factor")
    else:
        cache_root = ROOT / ".data" / "cache" / "factor"
    cache_dir = cache_root / target.parent.parent.name / factor_code.lower()
    manifest_path = target / "MANIFEST.json"
    model_artifacts = {}
    if manifest_path.exists():
        try:
            model_artifacts = json.loads(manifest_path.read_text(encoding="utf-8")).get("model_artifacts") or {}
        except Exception:
            model_artifacts = {}
    artifact_line = "无"
    if model_artifacts.get("type") == "torch_checkpoints":
        artifact_line = (
            f"{model_artifacts.get('cache_dir')}/{model_artifacts.get('cache_relative_path')} "
            f"({model_artifacts.get('record_count')} records / {model_artifacts.get('file_count')} files)"
        )
    elif model_artifacts.get("type") == "composite_factor":
        artifact_line = "composite_factor (依赖上游标准因子权重)"
    print(f"""
╔══════════════════════════════════════════════════════════════════════╗
║ ✅ {factor_code} 标准化完成 v{v_n}
╠══════════════════════════════════════════════════════════════════════╣
║ 产物清单:
║   ✅ factor/standard/{target.parent.parent.name}/{target.parent.name}/v{v_n}/
║       (factor.py + MANIFEST.json + model_artifacts: {artifact_line})
║   {pipeline_emoji} {cache_dir.relative_to(ROOT)}
║       (score.parquet + ic.parquet + groups.parquet + meta.md + _registry.json)
║   ✅ data/pipeline/sources/factor_standard/registry.yaml  (管线投影)
║   {catalog_emoji} factor/standard/catalog.yaml  (派生索引追加)
╠══════════════════════════════════════════════════════════════════════╣
║ 当前 M2 限制 (待 M3+ gateway 落地):
║   ⚠️  gateway hook 未接入 — registry.yaml 变化不自动 init
║   ⚠️  gateway cron 未接入 — 每日增量需手动 cli 跑 update-all
║   - 手动增量: python -m data.pipeline.sources.factor_standard.cli update {factor_code}
║   - 手动状态: python -m data.pipeline.sources.factor_standard.cli status {factor_code}
╠══════════════════════════════════════════════════════════════════════╣
║ 下一步路由 (旁路由, AskUser 引导):
║   1. /auto-factor-replicate:experience — 沉淀本次研究经验
║   2. /auto-factor-replicate:ops — 扫描可提取算子 (可选)
╚══════════════════════════════════════════════════════════════════════╝
""")


def standardize_derived(args: argparse.Namespace) -> int:
    if not args.formula:
        raise ValueError("matrix_derived 路径必须传 --formula")
    if not args.matrix_fields:
        raise ValueError("matrix_derived 路径必须传 --matrix-fields")
    if not args.category:
        raise ValueError("matrix_derived 路径必须传 --category")
    if args.category not in VALID_CATEGORIES:
        raise ValueError(f"category {args.category!r} 非法 (允许 {VALID_CATEGORIES})")

    factor_name = args.factor_name
    print(f"⚠️ matrix_derived 路径需要 factor.py 已存在 (建议 agent 在调本脚本前先生成).")
    factor_py_src = ROOT / "factor" / "research" / args.user / factor_name / "exploration" / "factor.py"
    if not factor_py_src.exists():
        raise FileNotFoundError(
            f"factor.py 不存在: {factor_py_src} — 请先调 agent 生成 (按 SKILL §4.2 Step 3)"
        )
    from quant_core.factor import load_factor_classes
    classes = load_factor_classes(factor_py_src)
    if len(classes) != 1:
        raise ValueError(
            f"matrix_derived 简化分支要求单 Factor 类, 实际 {len(classes)} 个; "
            "多因子请走 research_replication/完整标准化拆散流程"
        )
    factor_code = classes[0].factor_code
    expected_name = factor_code.lower()
    if factor_name != expected_name:
        raise ValueError(
            f"matrix_derived factor_name={factor_name!r} 与 Factor.factor_code={factor_code!r} 不一致; "
            f"请把 research 目录/命令名改为 {expected_name!r}, 或先修 factor.py.factor_code"
        )

    v_n = alloc_version(args.category, factor_name)
    target = STANDARD_ROOT / args.category / factor_name / f"v{v_n}"

    attrs = manifest_attrs(category=args.category, origin="matrix_derived")

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        return 0

    print(f"📁 标准包目标: {target}")
    status_code, pipeline_result, catalog_ok = _run_standardize_transaction(
        target=target,
        factor_py_src=factor_py_src,
        attrs=attrs,
        factor_code=factor_code,
        factor_name=factor_name,
        origin="matrix_derived",
        source_path=str(factor_py_src.parent.parent.relative_to(ROOT)),
        user=args.user,
        eval_start=args.eval_start,
        eval_end=args.eval_end,
        round_dir=None,
    )
    if status_code != 0:
        return status_code
    _emit_standardize_report(factor_code, v_n, target, pipeline_result, catalog_ok, args.user)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="因子标准化主入口")
    parser.add_argument("factor_name")
    parser.add_argument("--origin", choices=("research_replication", "matrix_derived", "self_built"), required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--bump", choices=("major", "minor", "patch"), default="minor")
    parser.add_argument("--dry-run", action="store_true")
    # matrix_derived 专属
    parser.add_argument("--formula", help="公式描述 (matrix_derived 必需)")
    parser.add_argument("--matrix-fields", help="逗号分隔字段名 (matrix_derived 必需)")
    parser.add_argument("--category", help=f"Barra 风格目录名, 允许 {','.join(VALID_CATEGORIES)} (matrix_derived 必需)")
    parser.add_argument("--eval-start")
    parser.add_argument("--eval-end")
    parser.add_argument("--factor-code", help="multi-factor 模式: 显式指定要入库的 factor_code (默认取 factor.py 第一个)")
    parser.add_argument("--allow-suspect", action="store_true", help="用户已确认接受 backtest_suspect 残差时使用; MANIFEST 标 accepted_with_residual")
    args = parser.parse_args()

    try:
        if args.origin in {"research_replication", "self_built"}:
            return standardize_research(args)
        return standardize_derived(args)
    except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
        print(f"❌ 标准化失败: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
