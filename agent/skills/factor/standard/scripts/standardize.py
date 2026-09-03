#!/usr/bin/env python3
"""因子标准化主入口 (SKILL §7).

强约束铁律: 标准化作业不允许 agent 手工 cp/mv/Edit. 必须走本脚本.

用法:
  research_replication 路径:
    .venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} \\
        --origin research_replication --user $(git config user.name)
  self_built 路径同 research_replication, 但 factor.py origin = self_built.

  matrix_derived 路径:
    .venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} \\
        --origin matrix_derived --user $(git config user.name) \\
        --formula "BP_MRQ = bp_mrq" --matrix-fields "bp_mrq" --category value

  third_party_score 路径:
    .venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py abcm_v3_long \\
        --origin third_party_score --user $(git config user.name) --category other \\
        --factor-code ABCM_V3_LONG --score-csv-dir /path/to/ABCM_LONG

  --dry-run: 只校验, 不写
  --bump major|minor|patch: 版本号语义 (默认 minor)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[5]
SCRIPTS_DIR = Path(__file__).parent

import sys as _sys  # noqa: E402
if str(ROOT) not in _sys.path:
    _sys.path.insert(0, str(ROOT))
from quant_core.runtime.paths import factor_code_root, factor_result_root  # noqa: E402

STANDARD_ROOT = factor_code_root()  # settings paths.factor.code 派生 (.data/factor/code)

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

CATEGORY_ALIASES = {
    "quality": "profit",
    "event": "sentiment",
}

DUAL_BACKTEST_BRANCHES = ("raw", "neutralized_industry_size")


def normalize_category(category: str | None) -> str:
    value = str(category or "other").lower()
    return CATEGORY_ALIASES.get(value, value)


def alloc_version(category: str, name: str) -> int:
    cat_dir = STANDARD_ROOT / category / name
    if not cat_dir.exists():
        return 1
    versions = [int(p.name[1:]) for p in cat_dir.iterdir() if p.is_dir() and p.name.startswith("v") and p.name[1:].isdigit()]
    return (max(versions) + 1) if versions else 1


def find_research_factor(factor_name: str) -> Path:
    """通过 FactorClassRegistry 动态发现 factor research 路径 (_path_index.yaml 范式已废弃)."""
    # 优先走 FactorClassRegistry 动态扫盘 (CLAUDE.md 强约束: research 因子不再维护 _path_index.yaml)
    try:
        from quant_core.factor import FactorClassRegistry
        reg = FactorClassRegistry()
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
    # 回退: 直接按 factor/*/factor_name 扫
    candidates = list(ROOT.glob(f"factor/*/{factor_name}"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(
        f"FactorClassRegistry + 路径扫盘均未找到 factor_name={factor_name!r}; "
        f"确认 factor/<user>/{factor_name}/exploration/factor.py 含 Factor 类"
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
    def round_sort_key(path: Path) -> tuple[int, str]:
        m = re.match(r"^r(\d+)$", path.name)
        return (int(m.group(1)) if m else -1, path.name)

    for r in sorted(rounds.iterdir(), key=round_sort_key):
        if (r / "BACKTEST_REPORT.md").exists():
            main = r
    if main is None:
        raise FileNotFoundError("无含 BACKTEST_REPORT.md 的轮次")
    return main


def find_round(research_dir: Path, round_name: str | None) -> Path:
    if not round_name:
        return find_main_round(research_dir)
    name = str(round_name).strip()
    if not name:
        return find_main_round(research_dir)
    if name.startswith("rounds/"):
        name = Path(name).name
    path = research_dir / "rounds" / name
    if not path.exists():
        raise FileNotFoundError(f"指定 round 不存在: {path}")
    return path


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
            "StateIndex 会保留残差说明, 不标记为 passed."
        )

    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        raise RuntimeError(f"缺 factors/ 目录: {factors_dir}")
    factor_dirs = sorted([p for p in factors_dir.iterdir() if p.is_dir()])
    if not factor_dirs:
        raise RuntimeError(f"factors/ 下无单因子产物: {factors_dir}")
    def output_dirs_for(factor_dir: Path) -> list[Path]:
        if (factor_dir / "factor_quick_check.json").exists() or (factor_dir / "leakage_audit.json").exists():
            return [factor_dir]
        branch_dirs = [factor_dir / branch for branch in DUAL_BACKTEST_BRANCHES]
        if all(path.exists() for path in branch_dirs):
            return branch_dirs
        return [factor_dir]

    def validate_output_dir(output_dir: Path, label: str) -> None:
        if (output_dir / "backtest_skipped.json").exists():
            raise RuntimeError(f"{label}: backtest 被标记为 skipped, 禁止入库")
        qc_path = output_dir / "factor_quick_check.json"
        leakage_path = output_dir / "leakage_audit.json"
        if not qc_path.exists():
            raise RuntimeError(f"{label}: 缺 factor_quick_check.json")
        if not leakage_path.exists():
            raise RuntimeError(f"{label}: 缺 leakage_audit.json, 请先重跑/补跑 auto-factor-replicate:backtest")
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
        checks = qc.get("checks") or {}
        if checks.get("leakage_audit_status") == "FAIL":
            raise RuntimeError(f"{label}: leakage_audit FAIL, 禁止入库")
        if not checks.get("leakage_audit_status"):
            raise RuntimeError(f"{label}: factor_quick_check 缺 leakage_audit_status")
        low_freq = qc.get("standard_low_frequency") or {}
        entry_lag = (qc.get("params") or {}).get("entry_lag")
        if not low_freq and (entry_lag is None or int(entry_lag) < 1):
            raise RuntimeError(f"{label}: 缺 standard_low_frequency 且 entry_lag<1, 请先补低频 T+1 标准回测产物")

    for factor_dir in factor_dirs:
        for output_dir in output_dirs_for(factor_dir):
            label = factor_dir.name if output_dir == factor_dir else f"{factor_dir.name}/{output_dir.name}"
            validate_output_dir(output_dir, label)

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
            "validation_scope": "r1 score/backtest leakage PASS + align_full done; backtest_suspect retained",
            "residual_explanation": (
                "score/backtest 结果强度超过 sanity 阈值; 已完成前视/乱序/行业 PIT/adj_factor/vwap 审计, "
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


def score_only_provisional_attrs(round_dir: Path) -> dict[str, Any]:
    return {
        "audit_status": "score_only_provisional",
        "validation_status": "pending",
        "validation_scope": (
            f"{round_dir.name} score-only seed; standard backtest/analysis intentionally skipped; "
            "requires later backtest + align gate before production maintenance"
        ),
        "residual_explanation": "score cache seeded for multi-scope preservation before standard backtest validation",
        "score_only_provisional": True,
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
            details.append(f"research 私有 matrix 脚本: {private_builders}")
        if not pipeline_paths:
            details.append("SPEC.md 未记录 data/pipeline/sources/.../*.py 上游 matrix 构建入口")
        if missing_pipeline_paths:
            details.append(f"SPEC.md 记录的 pipeline 文件不存在: {missing_pipeline_paths}")
        raise RuntimeError(
            "上游 matrix 构建链路未接入 data pipeline, 禁止标准化。"
            "标准包只保留 factor.py, exploration helper 不会入库; "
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
    """从 StateIndex 获取已注册的标准因子代码."""
    try:
        from quant_core.state_index import query
        entities = query.list_entities("factor_standard", active_only=True)
        return {e["entity_code"].upper() for e in entities}
    except Exception:
        return set()


def standard_attrs(category: str, origin: str, style: str | None = None) -> dict:
    return {
        "origin": origin,
        "category": category,
        "style": style or category,
        "lifecycle_state": "registered",
    }


def _class_factor_code(class_node) -> str | None:
    import ast

    for stmt in class_node.body:
        if not isinstance(stmt, ast.Assign):
            continue
        for target in stmt.targets:
            if isinstance(target, ast.Name) and target.id == "factor_code":
                try:
                    value = ast.literal_eval(stmt.value)
                except (ValueError, TypeError):
                    value = None
                return str(value) if value else None
    return None


STATE_INDEX_ONLY_ATTRS = {
    "style",
    "source_path",
    "audit_status",
    "validation_status",
    "validation_scope",
    "residual_explanation",
    "matrix_inputs",
    "upstream_factor_codes",
    "standardized_by",
}


def _literal_source(value: Any) -> str:
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return repr(value)
    if isinstance(value, (list, tuple, dict)):
        return repr(value)
    return repr(str(value))


def _assign_target_name(stmt) -> str | None:
    import ast

    if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
        return None
    target = stmt.targets[0]
    if isinstance(target, ast.Name):
        return target.id
    return None


def _normalize_factor_class_attrs(
    factor_py: Path,
    *,
    factor_code: str,
    payload: dict[str, Any],
) -> None:
    """Normalize class attrs without reformatting formula code.

    `factor.py` should contain the calculation contract. Run/review state lives
    in StateIndex, so state-only attrs are removed from the source file.
    """
    import ast

    src = factor_py.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src)

    target = None
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if node.name == "Factor" or _class_factor_code(node) == factor_code:
            target = node
            break
    if target is None:
        # function 形态 (@factor_def): 归一化走装饰器 keyword 重写;
        # STATE_INDEX_ONLY_ATTRS 不是 factor_def 参数, 天然不存在, 无需删除
        from quant_core.factor.ast_decorator import iter_factor_def_functions
        from quant_core.factor.meta_sync import rewrite_factor_def_kwargs

        if any(True for _ in iter_factor_def_functions(tree)):
            attrs = {k: str(v) for k, v in payload.items() if v is not None}
            new_src, _missing = rewrite_factor_def_kwargs(src, attrs)
            if new_src != src:
                factor_py.write_text(new_src, encoding="utf-8")
            return
        raise RuntimeError(f"未找到可规范元信息的 Factor 类: {factor_code}")

    replacements: dict[int, str] = {}
    remove_ranges: list[tuple[int, int]] = []
    seen_payload: set[str] = set()
    attr_lines: dict[str, int] = {}
    indent = "    "

    for stmt in target.body:
        name = _assign_target_name(stmt)
        if name is None:
            continue
        attr_lines.setdefault(name, stmt.lineno)
        line_start = stmt.lineno - 1
        line_end = (getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno) - 1
        segment = lines[line_start]
        current_indent = segment[:len(segment) - len(segment.lstrip())]
        if name in payload:
            if name in seen_payload:
                remove_ranges.append((line_start, line_end))
            else:
                replacements[line_start] = f"{current_indent}{name} = {_literal_source(payload[name])}"
                seen_payload.add(name)
                indent = current_indent
        elif name in STATE_INDEX_ONLY_ATTRS:
            remove_ranges.append((line_start, line_end))

    def insert_after(candidates: tuple[str, ...]) -> int:
        for key in candidates:
            if key in attr_lines:
                return attr_lines[key]
        return target.lineno

    insertions: list[tuple[int, str]] = []
    if "category" in payload and "category" not in seen_payload:
        insertions.append((insert_after(("version", "factor_name", "factor_code")), f"{indent}category = {_literal_source(payload['category'])}"))
    if "origin" in payload and "origin" not in seen_payload:
        insertions.append((insert_after(("description", "category", "version")), f"{indent}origin = {_literal_source(payload['origin'])}"))

    for idx, text in replacements.items():
        lines[idx] = text
    for start, end in sorted(remove_ranges, reverse=True):
        del lines[start:end + 1]
    for line_no, text in sorted(insertions, reverse=True):
        lines.insert(line_no, text)

    factor_py.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def inject_standard_attrs(
    factor_py: Path,
    *,
    factor_code: str,
    attrs: dict[str, Any],
    source_path: str,
    user: str,
    matrix_inputs: list[str],
    upstream_factor_codes: list[str],
) -> None:
    """Normalize source-level metadata and keep state in StateIndex."""
    payload = {
        "origin": attrs.get("origin"),
        "category": attrs.get("category"),
    }
    _normalize_factor_class_attrs(factor_py, factor_code=factor_code, payload=payload)


def _generate_dynamic_standalone(source_code: str, factor_code: str,
                                  cls: type) -> str:
    """Generate standalone factor.py for a dynamically created (type()) class.

    Strips the final type()-creation loop and appends a static class definition
    so that AST-based tools (normalization, StateIndex scanner) work correctly.
    """
    import re as _re

    lines = source_code.splitlines()
    cut_line = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if (stripped.startswith("for _spec in _build_specs()")
                or (stripped.startswith("for ") and "globals()[" in source_code[
                    sum(len(l) + 1 for l in lines[:i]):
                    sum(len(l) + 1 for l in lines[:min(i + 15, len(lines))])])):
            cut_line = i
            break

    if cut_line is None:
        for i, line in enumerate(lines):
            if "globals()[" in line and "= type(" in line:
                for j in range(i, max(i - 20, -1), -1):
                    if lines[j].strip().startswith("for "):
                        cut_line = j
                        break
                break

    infrastructure = "\n".join(lines[:cut_line]) if cut_line is not None else source_code

    spec_repr = "None"
    if hasattr(cls.calc, "__closure__") and cls.calc.__closure__:
        for cell in cls.calc.__closure__:
            try:
                val = cell.cell_contents
                if isinstance(val, dict) and "formula" in val:
                    spec_repr = repr(val)
                    break
            except ValueError:
                pass

    deps_repr = repr(cls.dependencies)
    pp_repr = repr(getattr(cls, "post_processing", ()))

    static_class = (
        "\n\n# --- Standard factor entry point (generated from dynamic type() class) ---\n"
        f"_FACTOR_SPEC = {spec_repr}\n\n\n"
        "class Factor(BaseFactor):\n"
        f"    factor_code = {repr(cls.factor_code)}\n"
        f"    factor_name = {repr(getattr(cls, 'factor_name', cls.factor_code.lower()))}\n"
        f"    category = {repr(cls.category)}\n"
        f"    origin = {repr(getattr(cls, 'origin', 'matrix_derived'))}\n"
        f"    version = {repr(getattr(cls, 'version', '0.1.0'))}\n"
        f"    frequency = {repr(getattr(cls, 'frequency', 'D'))}\n"
        f"    market = {repr(getattr(cls, 'market', 'CN_STOCK'))}\n"
        f"    description = {repr(getattr(cls, 'description', ''))}\n"
        f"    dependencies = {deps_repr}\n"
        f"    post_processing = {pp_repr}\n\n"
        "    def calc(self, data, *, data_meta=None):\n"
        "        base = _calc_base(_FACTOR_SPEC, data)\n"
        "        out = _apply_derivative(base, _FACTOR_SPEC, data)\n"
        "        out.name = self.factor_code\n"
        "        return out.replace([np.inf, -np.inf], np.nan)\n"
    )

    return infrastructure.rstrip() + static_class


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
            target_cls = next((c for c in classes if c.factor_code == factor_code), None)
            if target_cls is not None:
                source_code = factor_py_src.read_text(encoding="utf-8")
                standalone = _generate_dynamic_standalone(source_code, factor_code, target_cls)
                (target / "factor.py").write_text(standalone, encoding="utf-8")
            else:
                import warnings
                warnings.warn(f"AST 拆散失败 ({exc}), 回退为整体复制 factor.py", stacklevel=2)
                shutil.copy2(factor_py_src, target / "factor.py")
    else:
        shutil.copy2(factor_py_src, target / "factor.py")

    written = (target / "factor.py").read_text(encoding="utf-8")

    # ops/<user> 个人算子内联 (P5 standalone) — 复杂形态 OpsInlineError 直接失败,
    # 宁拒绝不错内联 (见 quant_core/factor/ops_inline.py 与 ops/README.md)
    from quant_core.factor.ops_inline import inline_ops_imports

    inlined_src, inlined_symbols = inline_ops_imports(written)
    if inlined_symbols:
        (target / "factor.py").write_text(inlined_src, encoding="utf-8")
        written = inlined_src

    if "from factor.research" in written or "import factor.research" in written:
        raise RuntimeError(
            f"★ P0 违规: 生成的 standard factor.py 引用了 research 代码. "
            f"standard 必须 standalone. 请确保 ast_extractor 正确拆散, "
            f"或手工将 research 代码完整复制到 standard factor.py 中"
        )
    if re.search(r"^\s*(from ops[.\s]|import ops\b)", written, re.MULTILINE):
        raise RuntimeError(
            "★ P0 违规: 生成的 standard factor.py 残留 ops/<user> 引用. "
            "standard 必须 standalone — 个人算子应已由 ops_inline 内联; "
            "请检查 OpsInlineError 提示或手工内联后重跑"
        )

    from quant_core.factor.standard_register import normalize_standard_dependency_spec

    dependency_spec = normalize_standard_dependency_spec(
        target / "factor.py",
        factor_code=factor_code,
        known_factor_codes=_known_standard_factor_codes() | {factor_code.upper()},
    )
    inject_standard_attrs(
        target / "factor.py",
        factor_code=factor_code,
        attrs=attrs,
        source_path=source_path,
        user=user,
        matrix_inputs=[item["field"] for item in dependency_spec["matrix_inputs"]],
        upstream_factor_codes=dependency_spec["upstream_factor_codes"],
    )
    # Version upgrades must make the target active before scanning; otherwise
    # StateIndex keeps reading the old latest symlink and the pipeline seeds vN-1.
    update_latest_symlink(target)
    # 注册到 StateIndex (scan factor.py → SQLite)
    try:
        from quant_core.state_index.scanner import scan_factor_standard
        from quant_core.state_index import actions
        scan_factor_standard()
        actions.set_lifecycle("factor_standard", factor_code, "registered")
        actions.set_audit_status(
            "factor_standard",
            factor_code,
            attrs.get("audit_status", "passed"),
            attrs.get("validation_status", "accepted_with_residual"),
        )
    except Exception:
        pass

    return {
        "factor_code": factor_code,
        "factor_name": factor_name,
        "category": attrs.get("category") or target.parent.parent.name,
        "origin": origin,
        "matrix_inputs": dependency_spec["matrix_inputs"],
        "upstream_factor_codes": dependency_spec["upstream_factor_codes"],
    }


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
    record_metadata = [
        r.get("metadata") for r in selected_records
        if isinstance(r.get("metadata"), dict)
    ]
    checkpoint_versions = sorted({
        int(m["checkpoint_version"])
        for m in record_metadata
        if m.get("checkpoint_version") not in (None, "")
    })
    required_metadata_keys = [
        key for key in ("symbol_universe_asof", "eligibility_policy", "universe_policy")
        if record_metadata and all(m.get(key) not in (None, "") for m in record_metadata)
    ]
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
    if len(checkpoint_versions) == 1:
        manifest_payload["required_checkpoint_version"] = checkpoint_versions[0]
    if required_metadata_keys:
        manifest_payload["required_metadata_keys"] = required_metadata_keys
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
    # 沿目录树向上找项目根 marker, 不依赖固定层级 (standalone: 包可位于任意数据池镜像)
    p = Path(__file__).resolve()
    for parent in p.parents:
        if (parent / "quant_core").is_dir() and (parent / "config" / "settings.example.yaml").exists():
            return parent
    raise RuntimeError(f"project root not found from {p}")


def _artifact_root() -> Path:
    # checkpoint 随 standard code 包: v{N}/artifacts/
    return Path(__file__).resolve().parent / "artifacts"


def _load_plan(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Train RNN checkpoints for a standard factor.")
    parser.add_argument("--plan", required=True, help="model_update_plan_*.json generated by factor_standard plan-model/update.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = _project_root()
    sys.path.insert(0, str(root))
    artifact_root = _artifact_root()
    checkpoint_dir = artifact_root / "checkpoints"
    runtime_dir = artifact_root / "logs"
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
    status_path = artifact_root / "model_training_status.json"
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


def update_state_metadata(target: Path, updates: dict[str, Any]) -> dict[str, Any]:
    """更新 StateIndex 中的实体元数据."""
    import ast
    factor_code = ""
    factor_py = target / "factor.py"
    if factor_py.exists():
        try:
            tree = ast.parse(factor_py.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    for stmt in node.body:
                        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                            t = stmt.targets[0]
                            if isinstance(t, ast.Name) and t.id == "factor_code":
                                factor_code = ast.literal_eval(stmt.value)
        except Exception:
            pass
    if factor_code:
        try:
            from quant_core.state_index.actions import register_entity, set_lifecycle, set_model_policy
            passthrough = {
                key: val for key, val in updates.items()
                if key not in {"model_artifacts", "model_update_policy"}
            }
            if passthrough:
                register_entity("factor_standard", factor_code, **passthrough)
                set_lifecycle("factor_standard", factor_code, "registered")
            if "model_artifacts" in updates or "model_update_policy" in updates:
                set_model_policy(
                    "factor_standard",
                    factor_code,
                    model_artifacts=updates.get("model_artifacts"),
                    model_update_policy=updates.get("model_update_policy"),
                )
        except Exception:
            pass
    return updates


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


def call_state_index_scan() -> bool:
    """触发 StateIndex 全量扫描."""
    print("\n=== 触发 StateIndex scan_factor_standard ===")
    try:
        from quant_core.state_index.scanner import scan_factor_standard
        count = scan_factor_standard()
        print(f"StateIndex: {count} factor_standard 实体已更新")
        return True
    except Exception as exc:
        print(f"StateIndex scan 失败: {exc}", file=sys.stderr)
        return False


def call_pipeline_init(
    factor_code: str,
    eval_start: str | None = None,
    eval_end: str | None = None,
    *,
    run_backtest: bool = True,
) -> dict:
    """调 factor_standard pipeline init_factor — 落 cache 第三层.

    与 standard skill 责任分离: skill 注册 StateIndex, pipeline 跑 FactorRunner 落 cache.
    """
    print(f"\n=== 调 factor_standard pipeline init_factor({factor_code}) ===")
    cmd = [sys.executable, "-m", "data.pipeline.sources.factor_standard.cli",
           "init", factor_code, "--force"]
    if eval_start:
        cmd += ["--start", eval_start]
    if eval_end:
        cmd += ["--end", eval_end]
    if not run_backtest:
        cmd += ["--skip-backtest"]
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


def call_pipeline_seed_from_score(
    factor_code: str,
    *,
    source_score: Path,
    source_score_scopes: dict[str, Path] | None = None,
    source_label: str,
    source_round: str,
    update_after: bool = True,
    run_backtest: bool = True,
) -> dict:
    """调 factor_standard pipeline 用 research score 初始化 cache 后增量追平."""
    print(f"\n=== 调 factor_standard pipeline seed_factor_from_score({factor_code}) ===")
    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline

        pipeline = FactorStandardPipeline()
        result = pipeline.seed_factor_from_score(
            factor_code,
            source_score=source_score,
            source_score_scopes=source_score_scopes,
            source_label=source_label,
            source_round=source_round,
            force=True,
            update_after=update_after,
            run_backtest=run_backtest,
        )
    except Exception as exc:  # noqa: BLE001
        result = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return result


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


def _factor_cache_root() -> Path:
    """standard 因子结果根 (settings paths.factor.result 派生)."""
    return factor_result_root()


def _resolve_input_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else ROOT / path


def build_third_party_score_from_csv_dir(
    csv_dir: Path,
    *,
    symbol_col: str = "stock",
    value_col: str = "factor_value",
    symbol_style: str = "ricequant",
) -> tuple["pd.DataFrame", dict[str, Any]]:
    """Convert daily vendor CSV files into the standard date x symbol score frame."""
    import pandas as pd

    files = sorted(
        p for p in csv_dir.glob("*.csv")
        if p.is_file() and not p.name.startswith(".")
    )
    if not files:
        raise FileNotFoundError(f"score CSV 目录为空: {csv_dir}")

    rows = []
    row_counts: list[int] = []
    seen_dates: set[pd.Timestamp] = set()
    for path in files:
        try:
            dt = pd.to_datetime(path.stem, format="%Y%m%d")
        except ValueError as exc:
            raise ValueError(f"CSV 文件名必须是 YYYYMMDD.csv: {path.name}") from exc
        if dt in seen_dates:
            raise ValueError(f"重复日期 CSV: {path.name}")
        seen_dates.add(dt)

        df = pd.read_csv(path)
        missing_cols = [c for c in (symbol_col, value_col) if c not in df.columns]
        if missing_cols:
            raise ValueError(f"{path.name} 缺列 {missing_cols}; 实际列={list(df.columns)}")
        symbols = normalize_third_party_symbols(df[symbol_col].astype(str), symbol_style=symbol_style)
        if symbols.duplicated().any():
            examples = symbols[symbols.duplicated()].head(5).tolist()
            raise ValueError(f"{path.name} 存在重复 symbol: {examples}")
        values = pd.to_numeric(df[value_col], errors="coerce")
        if values.notna().sum() == 0:
            raise ValueError(f"{path.name} 的 {value_col} 全为空或不可转数值")
        series = pd.Series(values.to_numpy(dtype="float64"), index=symbols.to_numpy(), name=dt)
        rows.append(series)
        row_counts.append(int(len(series)))

    score = pd.DataFrame(rows).sort_index()
    score.index = pd.DatetimeIndex(score.index, name="date")
    score.columns.name = "symbol"
    score = score.reindex(columns=sorted(score.columns))
    non_null_count = int(score.notna().sum().sum())
    if non_null_count <= 0:
        raise ValueError(f"score 全为空: {csv_dir}")
    summary = {
        "csv_count": len(files),
        "first_file": files[0].name,
        "last_file": files[-1].name,
        "first_date": score.index[0].strftime("%Y-%m-%d"),
        "last_date": score.index[-1].strftime("%Y-%m-%d"),
        "shape": list(score.shape),
        "min_assets_per_day": min(row_counts),
        "max_assets_per_day": max(row_counts),
        "non_null_count": non_null_count,
        "symbol_style": symbol_style,
    }
    return score, summary


def normalize_third_party_symbols(symbols, *, symbol_style: str):
    if symbol_style == "keep":
        return symbols
    if symbol_style != "ricequant":
        raise ValueError(f"unsupported symbol_style={symbol_style!r}")
    return (
        symbols
        .str.strip()
        .str.upper()
        .str.replace(r"\.SZ$", ".XSHE", regex=True)
        .str.replace(r"\.SH$", ".XSHG", regex=True)
        .str.replace(r"\.BJ$", ".BJSE", regex=True)
    )


def normalize_third_party_score_columns(score, *, symbol_style: str):
    if symbol_style == "keep":
        return score
    import pandas as pd

    normalized = normalize_third_party_symbols(pd.Series(score.columns, dtype="string"), symbol_style=symbol_style)
    out = score.copy()
    out.columns = normalized.tolist()
    if out.columns.duplicated().any():
        examples = list(out.columns[out.columns.duplicated()][:5])
        raise ValueError(f"score parquet 转换后存在重复 symbol: {examples}")
    return out


def write_third_party_factor_source(
    path: Path,
    *,
    factor_code: str,
    factor_name: str,
    category: str,
    user: str,
    source_description: str,
    training_universe: str,
    source_summary: dict[str, Any],
) -> None:
    """Write a temporary BaseFactor-compatible score-only source package."""
    external_policy = {
        "kind": "score_only",
        "score_cache": f".data/factor/result/{category}/{factor_code.lower()}/score.parquet",
        "recompute": "disabled",
        "refresh": "replace score seed from licensed third-party delivery",
        "source_summary": source_summary,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'''"""
Third-party score-only standard factor: {factor_code}.

This package intentionally has no calculation formula. The score cache is the
licensed vendor delivery and is maintained by the third_party_score standard
branch.
"""

import pandas as pd
from quant_core.factor import BaseFactor


class Factor(BaseFactor):
    factor_code = {factor_code!r}
    factor_name = {factor_name!r}
    author = {user!r}
    version = "1.0.0"
    category = {category!r}
    market = "CN_STOCK"
    frequency = "D"
    description = {source_description!r}
    origin = "third_party_score"
    style = {category!r}
    dependencies = ()
    masks = ()
    post_processing = ()
    matrix_inputs = []
    upstream_factor_codes = []
    audit_status = "vendor_score_ingested"
    validation_status = "accepted_with_residual"
    validation_scope = "third-party original score ingested; no reproducible calc code available"
    residual_explanation = "ABCM research replication differs from the purchased Huayuan original score; preserve as score-only standard asset."
    incremental_ready = False
    score_only = True
    training_universe = {training_universe!r}
    external_score_policy = {external_policy!r}

    def calc(self, data, *, data_meta=None) -> pd.Series:
        raise RuntimeError(
            f"{{self.factor_code}} is a third_party_score factor. "
            "Use .data/factor/result/{category}/{factor_code.lower()}/score.parquet; "
            "there is no reproducible calc path."
        )
''',
        encoding="utf-8",
    )


class StandardizeTransaction:
    """标准包 + 派生索引 + cache 第三层的轻量可恢复事务."""

    def __init__(self, *, target: Path, factor_code: str) -> None:
        self.target = target
        self.factor_code = factor_code
        self.cache_dir = _factor_cache_root() / target.parent.parent.name / factor_code.lower()
        self.cache_backup: Path | None = None
        self.latest = target.parent / "latest"
        self.latest_snapshot: tuple[bool, bool, str | None] = (False, False, None)

    def begin(self) -> None:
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
    seed_score_path: Path | None = None,
    seed_score_scopes: dict[str, Path] | None = None,
    seed_update_after: bool = True,
    pipeline_source_label: str | None = None,
    run_standard_backtest: bool = True,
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
            state_updates: dict[str, Any] = {"model_artifacts": model_artifacts}
            model_policy = model_update_policy_from_artifacts(model_artifacts)
            if model_policy is not None:
                state_updates["model_update_policy"] = model_policy
                write_model_train_entrypoint(target, model_artifacts)
            update_state_metadata(target, state_updates)
        state_ok = call_state_index_scan()
        if not state_ok:
            raise RuntimeError("StateIndex 扫描失败")

        if seed_score_path is not None:
            pipeline_result = call_pipeline_seed_from_score(
                factor_code,
                source_score=seed_score_path,
                source_score_scopes=seed_score_scopes,
                source_label=pipeline_source_label or source_path,
                source_round=str(round_dir.relative_to(ROOT)) if round_dir else "",
                update_after=seed_update_after,
                run_backtest=run_standard_backtest,
            )
        else:
            pipeline_result = call_pipeline_init(
                factor_code,
                eval_start=eval_start,
                eval_end=eval_end,
                run_backtest=run_standard_backtest,
            )
        if pipeline_result.get("status") == "failed":
            raise RuntimeError(f"pipeline cache 初始化失败: {pipeline_result.get('error') or pipeline_result.get('stderr')}")

        if not call_verify(target):
            raise RuntimeError("标准包契约校验失败")

        update_latest_symlink(target)
        tx.commit()
        return 0, pipeline_result, state_ok
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 标准化事务失败, 回滚标准包 + cache: {exc}", file=sys.stderr)
        tx.rollback()
        return 1, {"status": "failed", "error": str(exc)}, False


def research_seed_score_path(round_dir: Path, factor_code: str) -> Path:
    """返回本轮已验收的原始 score.parquet, 用于标准 cache seed."""
    path = round_dir / "factors" / factor_code / "score.parquet"
    if not path.exists():
        raise RuntimeError(
            f"缺 research score seed: {path}. "
            "research/self_built 标准化必须先有同一 factor_code 的 rounds/rN/factors/<CODE>/score.parquet"
        )
    return path


def research_score_scope_paths(round_dir: Path, factor_code: str) -> dict[str, Path]:
    factor_dir = round_dir / "factors" / factor_code
    names = {
        "original": "score_original.parquet",
        "market_neutralized": "score_market_neutralized.parquet",
        "industry_neutralized": "score_industry_neutralized.parquet",
        "market_industry_neutralized": "score_market_industry_neutralized.parquet",
    }
    out: dict[str, Path] = {}
    missing = []
    for scope, filename in names.items():
        path = factor_dir / filename
        if path.exists():
            out[scope] = path
        else:
            missing.append(filename)
    if missing:
        raise RuntimeError(
            f"{factor_code}: 缺少标准化所需四口径 score 文件: {missing}; "
            f"请先完成 {round_dir.name} 因子值计算"
        )
    return out


def standardize_research(args: argparse.Namespace) -> int:
    origin = args.origin
    research_dir = find_research_factor(args.factor_name)
    round_dir = find_round(research_dir, getattr(args, "round", None))
    if args.score_only_provisional:
        if getattr(args, "run_standard_backtest", False):
            raise RuntimeError(
                "--score-only-provisional 不可与 --run-standard-backtest 同时使用"
            )
        print("⚠️  score-only provisional: 跳过 backtest/align gate, 仅沉淀 score cache; StateIndex 标 pending")
    else:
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
        print("    → 当前 standard 包仅保留 factor.py; 子因子关系写入 factor.py/cache 依赖链.")

    # factor_code / category 从 factor.py 解析
    # ★ multi-factor 支持: --factor-code 显式指定 (优先) / 默认取第一个
    text = factor_py_src.read_text(encoding="utf-8")
    import re
    from quant_core.factor import load_factor_classes
    requested_code = getattr(args, "factor_code", None)
    if requested_code:
        all_codes = re.findall(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text)
        if requested_code not in all_codes:
            classes = load_factor_classes(factor_py_src)
            all_codes = [c.factor_code for c in classes]
            if requested_code not in all_codes:
                raise ValueError(f"--factor-code {requested_code!r} 不在 factor.py 中 (含: {all_codes})")
        code = requested_code
        classes = load_factor_classes(factor_py_src)
        target_cls = next((c for c in classes if c.factor_code == code), None)
        if target_cls is None:
            raise ValueError(f"load_factor_classes 未找到 factor_code={code}")
        category = normalize_category(target_cls.category or "other")
    else:
        m = re.search(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text)
        if m:
            code = m.group(1)
            cat_m = re.search(r"category\s*=\s*[\"']([^\"']+)[\"']", text)
            category = normalize_category(cat_m.group(1) if cat_m else "other")
        else:
            classes = load_factor_classes(factor_py_src)
            if not classes:
                raise ValueError("factor.py 中未发现 BaseFactor 子类")
            code = classes[0].factor_code
            category = normalize_category(classes[0].category or "other")
    if category not in VALID_CATEGORIES:
        raise ValueError(f"category {category!r} 非法 (允许 {VALID_CATEGORIES})")

    # ★ target 目录用 factor_code_lower (避免多因子 dir 冲突), 不再用 research_dir.name
    factor_name = code.lower()
    v_n = alloc_version(category, factor_name)
    target = STANDARD_ROOT / category / factor_name / f"v{v_n}"

    attrs = standard_attrs(category=category, origin=origin)
    if args.score_only_provisional:
        attrs.update(score_only_provisional_attrs(round_dir))
    else:
        attrs.update(validation_attrs_from_round(round_dir, allow_suspect=args.allow_suspect))

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        return 0

    seed_score_path = None
    seed_score_scopes = None
    if not args.no_seed_cache and not (args.eval_start or args.eval_end):
        seed_score_path = research_seed_score_path(round_dir, code)
        if args.seed_all_score_scopes:
            seed_score_scopes = research_score_scope_paths(round_dir, code)
    elif args.no_seed_cache:
        print("⚠️  已禁用 research score seed, 将走 pipeline init 全量重算")
    else:
        print("⚠️  显式 eval_start/eval_end 场景不使用 research score seed, 将走 pipeline init 重算指定区间")

    print(f"📁 标准包目标: {target}")
    status_code, pipeline_result, state_ok = _run_standardize_transaction(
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
        seed_score_path=seed_score_path,
        seed_score_scopes=seed_score_scopes,
        seed_update_after=not args.score_only_provisional,
        run_standard_backtest=bool(getattr(args, 'run_standard_backtest', False)),
    )
    if status_code != 0:
        return status_code
    _emit_standardize_report(code, v_n, target, pipeline_result, state_ok, args.user)
    return 0


def _emit_standardize_report(factor_code: str, v_n: int, target: Path,
                             pipeline_result: dict, state_ok: bool, user: str) -> None:
    """输出标准化报告 — 产物清单表 (替代旧 1 行报告)."""
    pipeline_status = pipeline_result.get("status", "unknown")
    pipeline_emoji = {"done": "✅", "skipped": "⏭", "failed": "❌"}.get(pipeline_status, "⚠️")
    state_emoji = "✅" if state_ok else "❌"
    seed_payload = pipeline_result.get("seed") or {}
    cache_line = "raw score (score.parquet + meta.md, 锚定 code 版本); analysis/backtest 派生按需重算, 不入池"
    if seed_payload:
        scope_names = sorted((seed_payload.get("score_scopes") or {}).keys())
        scope_suffix = f"; scopes={scope_names}" if scope_names else ""
        if pipeline_result.get("seed_policy") == "external_score_seed_only":
            cache_line = (
                "external score seed only; "
                f"seed 覆盖 {seed_payload.get('first_date')}~{seed_payload.get('last_date')}{scope_suffix}"
            )
        elif pipeline_result.get("seed_policy") == "research_score_seed_only":
            cache_line = (
                "research score seed only; "
                f"seed 覆盖 {seed_payload.get('first_date')}~{seed_payload.get('last_date')}{scope_suffix}"
            )
        else:
            cache_line = (
                "research score seed + 增量追平; "
                f"seed 覆盖 {seed_payload.get('first_date')}~{seed_payload.get('last_date')}{scope_suffix}"
            )

    cache_root = factor_result_root()
    cache_dir = cache_root / target.parent.parent.name / factor_code.lower()
    model_artifacts = {}
    try:
        from quant_core.state_index import query
        entity = query.get_entity("factor_standard", factor_code, active_only=True)
        if entity and entity.get("model_artifacts"):
            raw = entity["model_artifacts"]
            model_artifacts = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        pass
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
║   ✅ .data/factor/code/{target.parent.parent.name}/{target.parent.name}/v{v_n}/
║       (factor.py + model_artifacts: {artifact_line})
║   {pipeline_emoji} {cache_dir.relative_to(ROOT)}
║       ({cache_line})
║   {state_emoji} StateIndex (factor_standard 实体已注册)
╠══════════════════════════════════════════════════════════════════════╣
║ 当前 M2 限制 (待 M3+ gateway 落地):
║   ⚠️  gateway hook 未接入 — StateIndex 变化不自动 init
║   ⚠️  gateway cron 未接入 — 每日增量需手动 cli 跑 update-all
║   - 手动增量: python -m data.pipeline.sources.factor_standard.cli update {factor_code}
║   - 手动状态: python -m data.pipeline.sources.factor_standard.cli status {factor_code}
╠══════════════════════════════════════════════════════════════════════╣
║ 下一步路由 (旁路由, AskUser 引导):
║   1. /auto-factor-replicate:experience — 沉淀本次研究经验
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
    factor_py_src = ROOT / "factor" / args.user / factor_name / "exploration" / "factor.py"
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

    attrs = standard_attrs(category=args.category, origin="matrix_derived")

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        return 0

    print(f"📁 标准包目标: {target}")
    status_code, pipeline_result, state_ok = _run_standardize_transaction(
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
        run_standard_backtest=bool(getattr(args, 'run_standard_backtest', False)),
    )
    if status_code != 0:
        return status_code
    _emit_standardize_report(factor_code, v_n, target, pipeline_result, state_ok, args.user)
    return 0


def standardize_third_party_score(args: argparse.Namespace) -> int:
    if not args.category:
        raise ValueError("third_party_score 路径必须传 --category")
    category = normalize_category(args.category)
    if category not in VALID_CATEGORIES:
        raise ValueError(f"category {category!r} 非法 (允许 {VALID_CATEGORIES})")
    if bool(args.score_path) == bool(args.score_csv_dir):
        raise ValueError("third_party_score 必须且只能传 --score-path 或 --score-csv-dir 其中一个")

    factor_code = (args.factor_code or args.factor_name.upper()).upper()
    factor_name = factor_code.lower()
    v_n = alloc_version(category, factor_name)
    target = STANDARD_ROOT / category / factor_name / f"v{v_n}"

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    work_dir = ROOT / "logs" / "runs" / f"third_party_score_{factor_name}_{stamp}"
    work_dir.mkdir(parents=True, exist_ok=True)

    source_summary: dict[str, Any] = {}
    if args.score_csv_dir:
        csv_dir = _resolve_input_path(args.score_csv_dir)
        score, source_summary = build_third_party_score_from_csv_dir(
            csv_dir,
            symbol_col=args.symbol_col,
            value_col=args.value_col,
            symbol_style=args.symbol_style,
        )
        source_score = work_dir / "source_score.parquet"
        score.to_parquet(source_score)
        source_label = f"third_party_csv_dir:{csv_dir}"
        print(
            "📦 third_party_score CSV 已转换: "
            f"{source_summary['shape']} {source_summary['first_date']}~{source_summary['last_date']}"
        )
    else:
        source_score = _resolve_input_path(args.score_path)
        if not source_score.exists():
            raise FileNotFoundError(f"score parquet 不存在: {source_score}")
        source_label = f"third_party_score_path:{source_score}"
        try:
            import pandas as pd

            score = pd.read_parquet(source_score)
            if score.empty:
                raise ValueError(f"score parquet 为空: {source_score}")
            score = normalize_third_party_score_columns(score, symbol_style=args.symbol_style)
            if args.symbol_style != "keep":
                normalized_score = work_dir / "source_score.parquet"
                score.to_parquet(normalized_score)
                source_score = normalized_score
            idx = pd.to_datetime(score.index, errors="coerce")
            valid_idx = idx[~idx.isna()]
            source_summary = {
                "shape": list(score.shape),
                "first_date": str(valid_idx.min().date()) if len(valid_idx) else "",
                "last_date": str(valid_idx.max().date()) if len(valid_idx) else "",
                "non_null_count": int(score.notna().sum().sum()),
                "symbol_style": args.symbol_style,
            }
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"score parquet 读取失败: {type(exc).__name__}: {exc}") from exc

    factor_py_src = work_dir / "factor.py"
    write_third_party_factor_source(
        factor_py_src,
        factor_code=factor_code,
        factor_name=args.factor_name_cn or factor_code,
        category=category,
        user=args.user,
        source_description=args.source_description or "第三方原版 score-only 因子",
        training_universe=args.training_universe or "CN all A",
        source_summary=source_summary,
    )

    attrs = standard_attrs(category=category, origin="third_party_score")
    attrs.update({
        "audit_status": "vendor_score_ingested",
        "validation_status": "accepted_with_residual",
        "validation_scope": "third-party original score ingested; no reproducible calc code available",
        "residual_explanation": (
            "External original score has no reproducible local calculation path; "
            "preserve the validated delivery as a score-only standard asset."
        ),
    })

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        print(json.dumps({"factor_code": factor_code, "source_summary": source_summary}, ensure_ascii=False, indent=2))
        return 0

    print(f"📁 标准包目标: {target}")
    status_code, pipeline_result, state_ok = _run_standardize_transaction(
        target=target,
        factor_py_src=factor_py_src,
        attrs=attrs,
        factor_code=factor_code,
        factor_name=factor_name,
        origin="third_party_score",
        source_path=f"third_party_score:{factor_code.lower()}",
        user=args.user,
        eval_start=None,
        eval_end=None,
        round_dir=None,
        seed_score_path=source_score,
        seed_update_after=False,
        pipeline_source_label=source_label,
        run_standard_backtest=bool(getattr(args, 'run_standard_backtest', False)),
    )
    if status_code != 0:
        return status_code
    _emit_standardize_report(factor_code, v_n, target, pipeline_result, state_ok, args.user)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="因子标准化主入口")
    parser.add_argument("factor_name")
    parser.add_argument(
        "--origin",
        choices=("research_replication", "matrix_derived", "self_built", "third_party_score"),
        required=True,
    )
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
    parser.add_argument("--round", help="research rounds/rN 名称; 默认仍取最新 gate round")
    parser.add_argument("--allow-suspect", action="store_true", help="用户已确认接受 backtest_suspect 残差时使用; StateIndex 标 accepted_with_residual")
    parser.add_argument("--no-seed-cache", action="store_true", help="research/self_built 入库时禁用 rounds score seed, 改走 pipeline init 全量重算")
    parser.add_argument("--seed-all-score-scopes", action="store_true", help="同时沉淀 round 内四口径 score_*.parquet 到标准 cache")
    parser.add_argument("--score-only-provisional", action="store_true", help="临时只沉淀 score cache: 跳过 backtest/align gate, StateIndex 标 pending")
    parser.add_argument("--skip-standard-backtest", action="store_true", help="[默认行为, 保留兼容] 只初始化标准 score; analysis_* 派生默认不生成 (§0.5 简化原则)")
    parser.add_argument("--run-standard-backtest", action="store_true", help="opt-in: 入库后立即刷新 analysis_* 标准分析 (默认关闭, 派生物可由 pipeline 按需重算)")
    parser.add_argument("--submit", action="store_true", help="[预留] 团队投稿模式: 打包 + 投递 inbox, 由治理方案 P2 接管 (当前未实现)")
    # third_party_score 专属
    parser.add_argument("--score-path", help="第三方已整理好的 date x symbol score.parquet")
    parser.add_argument("--score-csv-dir", help="第三方按 YYYYMMDD.csv 拆分的 score CSV 目录")
    parser.add_argument("--symbol-col", default="stock", help="third_party_score CSV 股票代码列名")
    parser.add_argument("--value-col", default="factor_value", help="third_party_score CSV 因子值列名")
    parser.add_argument("--symbol-style", choices=("ricequant", "keep"), default="ricequant", help="third_party_score symbol 标准化; 默认 Wind 后缀转 RiceQuant 后缀")
    parser.add_argument("--factor-name-cn", help="third_party_score 因子中文名")
    parser.add_argument("--source-description", help="third_party_score 来源描述")
    parser.add_argument("--training-universe", help="third_party_score 训练股票池描述")
    args = parser.parse_args()

    if getattr(args, "submit", False):
        print("❌ --submit 团队投稿模式尚未实现 (预留给团队化治理方案 P2: aqh submit → inbox → ingest)", file=sys.stderr)
        return 2

    try:
        if args.origin in {"research_replication", "self_built"}:
            return standardize_research(args)
        if args.origin == "third_party_score":
            return standardize_third_party_score(args)
        return standardize_derived(args)
    except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
        print(f"❌ 标准化失败: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
