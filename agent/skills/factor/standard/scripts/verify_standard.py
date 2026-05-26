#!/usr/bin/env python3
"""factor/standard/<cat>/<name>/v{N}/ 契约校验 (SKILL §8).

入口: 独立调用 (audit) 或 standardize.py 内部 Step 11.

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py \\
        factor/standard/value/bp_mrq/v1/

退出码: 0 = PASS; 1 = 任一 FAIL (报告写到 stderr).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]

REQUIRED_FILES = ("factor.py", "MANIFEST.json")
REQUIRED_MANIFEST_KEYS = ("factor_code", "origin", "category", "matrix_inputs", "audit_status")
VALID_ORIGINS = ("research_replication", "matrix_derived", "self_built")
VALID_VALIDATION_STATUSES = ("pending", "provisional_pass", "strategy_validated", "accepted_with_residual")
P11_BAN = ("AlchemistAutoQuant", "cyberquant", "from cyberquant", "from alchemist")
RESEARCH_IMPORT_BAN = (
    "from factor.research",
    "import factor.research",
    "from factor.research.",
)


def factor_cache_root() -> Path:
    """读取标准因子 cache 根路径; 根路径事实源在 config/settings.yaml."""
    settings_path = ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        configured = cfg.get("paths", {}).get("cache", {}).get("factor")
        if configured:
            return ROOT / configured
    return ROOT / ".data" / "cache" / "factor"


def cache_dir_for_registry_entry(entry: dict) -> Path:
    category = entry.get("style") or entry.get("category") or "other"
    name = str(entry.get("factor_code") or entry.get("name") or "").lower()
    return factor_cache_root() / category / name


def check_required_files(std_dir: Path) -> tuple[bool, str]:
    missing = [f for f in REQUIRED_FILES if not (std_dir / f).exists()]
    if missing:
        return False, f"必需文件缺失: {missing}"
    return True, "factor.py + MANIFEST.json 齐"


def check_p11(std_dir: Path) -> tuple[bool, str]:
    factor_py = (std_dir / "factor.py").read_text(encoding="utf-8")
    # ★ P0 铁律: standard 禁止引用 research (standalone 隔离)
    research_hits = [s for s in RESEARCH_IMPORT_BAN if s in factor_py]
    if research_hits:
        return False, (
            f"★ P0 违规: standard factor.py 引用了 research 代码 ({research_hits}). "
            f"standard 必须 standalone, 禁止对 factor/research/ 有运行时依赖. "
            f"请用 ast_extractor 重新拆散为完整独立代码"
        )
    hits = [s for s in P11_BAN if s.lower() in factor_py.lower()]
    if hits:
        return False, f"P11 违规: {hits}"
    allowed_imports = (
        "from quant_core.factor import",
        "from quant_core.factor.base import",
    )
    if not any(s in factor_py for s in allowed_imports):
        return False, "factor.py 未通过 quant_core.factor 导入 BaseFactor/Dependency"
    return True, "P11 合规 (standalone + BaseFactor import)"


def check_manifest_schema(std_dir: Path) -> tuple[bool, str]:
    manifest = json.loads((std_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_MANIFEST_KEYS if k not in manifest]
    if missing:
        return False, f"MANIFEST.json 缺字段: {missing}"
    if manifest["origin"] not in VALID_ORIGINS:
        return False, f"origin 非法: {manifest['origin']!r} (允许 {VALID_ORIGINS})"
    validation_status = manifest.get("validation_status")
    if validation_status and validation_status not in VALID_VALIDATION_STATUSES:
        return False, f"validation_status 非法: {validation_status!r}"
    if manifest.get("audit_status") == "below_anchor_overridden" and not manifest.get("residual_explanation"):
        return False, "audit_status=below_anchor_overridden 时必须写 residual_explanation"
    return True, f"MANIFEST schema OK (origin={manifest['origin']})"


def check_manifest_sha256(std_dir: Path) -> tuple[bool, str]:
    manifest = json.loads((std_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    files_payload = manifest.get("files")
    if not files_payload:
        return True, "MANIFEST 保留当前结构: 未声明 files, 跳过 sha256"
    if isinstance(files_payload, list):
        files_dict = {
            str(item.get("path")): item.get("sha256")
            for item in files_payload
            if isinstance(item, dict) and item.get("path") and item.get("sha256")
        }
    elif isinstance(files_payload, dict):
        files_dict = files_payload
    else:
        return False, "MANIFEST.json files 段类型非法"
    bad = []
    for rel, expected_sha in files_dict.items():
        path = std_dir / rel
        if not path.exists():
            bad.append(f"{rel}: 文件不存在")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected_sha:
            bad.append(f"{rel}: sha256 不一致")
    if bad:
        return False, f"MANIFEST sha256 校验失败: {bad}"
    return True, f"{len(files_dict)} 文件 sha256 OK"


def check_model_artifacts(std_dir: Path) -> tuple[bool, str]:
    manifest = json.loads((std_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    payload = manifest.get("model_artifacts")
    if not payload:
        return True, "无 model_artifacts, 跳过"
    if not isinstance(payload, dict):
        return False, "model_artifacts 必须是 object"
    kind = payload.get("type")
    if kind == "composite_factor":
        upstream = payload.get("upstream_factor_codes") or []
        if not upstream:
            return False, "composite_factor model_artifacts 缺 upstream_factor_codes"
        return True, f"composite_factor 依赖上游权重 ({len(upstream)} upstream)"
    if kind != "torch_checkpoints":
        return False, f"未知 model_artifacts.type={kind!r}"

    storage = payload.get("storage") or "package"
    if storage not in {"cache", "package"}:
        return False, f"model_artifacts.storage 非法: {storage!r}"
    rel_root = payload.get("cache_relative_path") if storage == "cache" else payload.get("relative_path")
    registry_rel = payload.get("registry")
    if not rel_root or not registry_rel:
        return False, "torch_checkpoints 缺 cache_relative_path/relative_path 或 registry"
    rel_root_path = Path(str(rel_root))
    registry_path = Path(str(registry_rel))
    if rel_root_path.is_absolute() or registry_path.is_absolute():
        return False, "model_artifacts 路径必须为 package/cache 内相对路径, 禁止绝对路径"
    if storage == "cache":
        style = std_dir.parent.parent.name
        name = std_dir.parent.name
        artifact_base = factor_cache_root() / style / name
    else:
        artifact_base = std_dir
    root = artifact_base / rel_root_path
    registry = artifact_base / registry_path
    if not root.exists():
        return False, f"checkpoint 目录不存在: {rel_root}"
    if not registry.exists():
        return False, f"checkpoint registry 不存在: {registry_rel}"
    reg = json.loads(registry.read_text(encoding="utf-8"))
    if reg.get("status") != "PASS":
        return False, f"checkpoint registry status != PASS: {reg.get('status')}"
    if reg.get("missing"):
        return False, f"checkpoint registry 存在 missing: {reg.get('missing')}"
    records = reg.get("records") or []
    if not records:
        return False, "checkpoint registry records 为空"
    missing_files = []
    absolute_refs = []
    for rec in records:
        for key in ("path", "manifest_path"):
            rel = Path(str(rec.get(key) or ""))
            if rel.is_absolute():
                absolute_refs.append(str(rel))
                continue
            if not (artifact_base / rel).exists():
                missing_files.append(str(rel))
    if absolute_refs:
        return False, f"checkpoint registry 含绝对路径: {absolute_refs[:3]}"
    if missing_files:
        return False, f"checkpoint registry 引用文件缺失: {missing_files[:5]}"
    expected = int(reg.get("expected_seed_count") or payload.get("expected_seed_count") or 0)
    if expected:
        from collections import Counter
        counts = Counter((r.get("dataset"), r.get("mode"), r.get("year")) for r in records)
        bad = [k for k, v in counts.items() if v != expected]
        if bad:
            return False, f"checkpoint seed 数不完整: {bad[:5]} expected={expected}"
    return True, (
        f"model_artifacts OK ({len(records)} records, "
        f"{payload.get('file_count', '?')} files, {payload.get('total_bytes', '?')} bytes)"
    )


def check_model_update_policy(std_dir: Path) -> tuple[bool, str]:
    manifest = json.loads((std_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    policy = manifest.get("model_update_policy")
    if not policy:
        return True, "无 model_update_policy, 跳过"
    if not isinstance(policy, dict):
        return False, "model_update_policy 必须是 object"
    if policy.get("kind") not in {"annual_checkpoint"}:
        return False, f"model_update_policy.kind 非法: {policy.get('kind')!r}"
    if policy.get("inference_policy") not in {"exact_year", "latest_available_until_retrain_start"}:
        return False, f"model_update_policy.inference_policy 非法: {policy.get('inference_policy')!r}"
    entrypoint = policy.get("train_entrypoint")
    if entrypoint:
        rel = Path(str(entrypoint))
        if rel.is_absolute() or ".." in rel.parts:
            return False, "model_update_policy.train_entrypoint 必须是 standard 包内相对脚本"
        if not (std_dir / rel).exists():
            return False, f"model_update_policy.train_entrypoint 不存在: {entrypoint}"
    return True, f"model_update_policy OK ({policy.get('inference_policy')})"


def check_incremental_ready(std_dir: Path) -> tuple[bool, str]:
    """★ 2026-05-12 修订: BaseFactor 范式天生参数化时间 (FactorRunner.run(start, end) 接管), 跳过环境变量检查.

    旧约定: factor.py 含 AQH_FACTOR_START_YEAR/END_YEAR/EVAL_START/EVAL_END 4 个环境变量, 走 main() 自跑.
    新约定 (CLAUDE.md P1 + construct §4.1): factor.py 只定义 Factor(BaseFactor) 子类, 不写 main(),
        时间由 FactorRunner.run / gateway cron 调用方传入, 因子天生 incremental_ready.
    """
    factor_py = (std_dir / "factor.py").read_text(encoding="utf-8")
    if "BaseFactor" in factor_py and "(BaseFactor)" in factor_py:
        return True, "incremental_ready=true (BaseFactor 范式天生参数化时间, FactorRunner.run(start,end) 接管)"
    env_vars = ("AQH_FACTOR_START_YEAR", "AQH_FACTOR_END_YEAR", "AQH_FACTOR_EVAL_START", "AQH_FACTOR_EVAL_END")
    found = [v for v in env_vars if v in factor_py]
    if len(found) < 4:
        return False, f"factor.py 既非 BaseFactor 子类, 也未参数化时间范围 (含 {len(found)} / 4 环境变量)"
    return True, "incremental_ready=true (4 环境变量齐, 老 main() 范式)"


def check_dep_graph(std_dir: Path) -> tuple[bool, str]:
    """通过 import factor.py 跑 FactorDependencyGraph 校验 (cache_outputs 不冲突 / 不自环)."""
    try:
        import importlib.util
        from quant_core.factor.dependency_graph import (
            FactorDependencyGraph,
        )
    except ImportError as e:
        return False, f"无法导入 dependency_graph: {e}"
    factor_py = std_dir / "factor.py"
    spec = importlib.util.spec_from_file_location("std_factor", factor_py)
    if spec is None or spec.loader is None:
        return False, "无法加载 factor.py"
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        return False, f"factor.py exec 失败: {e}"
    if not hasattr(mod, "Factor"):
        return False, "factor.py 缺 Factor 类"
    cls = mod.Factor
    factor_code = getattr(cls, "factor_code", "")
    if not factor_code:
        return False, "Factor.factor_code 为空"
    matrix_inputs = []
    for d in getattr(cls, "dependencies", ()):
        field = getattr(d, "field", None) or (d if isinstance(d, str) else None)
        if field:
            matrix_inputs.append(field)
    cache_inputs = list(getattr(cls, "cache_inputs", ()))
    # 标准包 cache_outputs: <user>_factor_<name>/score 等. 这里跳过精确 user (调用方传).
    cache_outputs = [(("system", factor_code.lower(), "score"))]
    g = FactorDependencyGraph()
    try:
        g.add_factor(
            factor_code,
            matrix_inputs=matrix_inputs,
            cache_inputs=cache_inputs,
            cache_outputs=cache_outputs,
        )
        g.assert_no_cycle()
    except Exception as e:
        return False, f"FactorDependencyGraph 校验失败: {e}"
    return True, "FactorDependencyGraph 校验 OK (无自环 / 无循环 / 无输出冲突)"


def check_cache_third_layer(std_dir: Path) -> tuple[bool, str]:
    """★ 第 8 项: 检查 cache 第三层是否含必备产物 (由 factor_standard pipeline 落).

    cache 根路径从 config/settings.yaml 读取; registry 只提供 factor/style/name 投影信息.
    """
    manifest_path = std_dir / "MANIFEST.json"
    if not manifest_path.exists():
        return False, "MANIFEST.json 不存在"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    factor_code = manifest.get("factor_code", "")
    if not factor_code:
        return False, "MANIFEST.json 缺 factor_code 字段"

    # 从 registry.yaml 查 entry, cache_dir 由 settings.yaml 派生.
    registry_path = ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"
    if not registry_path.exists():
        return False, "registry.yaml 不存在 (register_pipeline 未跑)"
    import yaml as _yaml
    reg = _yaml.safe_load(registry_path.read_text(encoding="utf-8")) or {}
    matched = [e for e in reg.get("factors", []) if e.get("factor_code") == factor_code]
    if not matched:
        return False, f"registry.yaml 中无 factor_code={factor_code!r}"
    entry = matched[0]
    cache_dir = cache_dir_for_registry_entry(entry)
    if not cache_dir.exists():
        return False, f"cache 第三层目录不存在: {cache_dir.relative_to(ROOT)} (factor_standard pipeline init 未跑)"

    # 必备 cache 产物 (单 Factor 类直接落, 多 Factor 类分子目录但 _registry.json 在顶层)
    required = ["_registry.json"]
    # 单 Factor: score/ic/groups/meta.md 在顶层; 多 Factor: 在子目录
    score_top = cache_dir / "score.parquet"
    if score_top.exists():
        required += ["score.parquet", "meta.md"]
    else:
        # 多 Factor 模式 — 至少 1 个子目录含 score
        subs = [p for p in cache_dir.iterdir() if p.is_dir() and (p / "score.parquet").exists()]
        if not subs:
            return False, f"cache 既无顶层 score.parquet 也无子目录 score (factor_standard init 未完成)"

    missing = [f for f in required if not (cache_dir / f).exists()]
    if missing:
        return False, f"cache 缺 {missing}"
    return True, f"cache 第三层 OK ({cache_dir.relative_to(ROOT)})"


def check_dependency_projection(std_dir: Path) -> tuple[bool, str]:
    """检查 registry 里的依赖投影与 factor.py 标准化解析结果一致."""
    manifest_path = std_dir / "MANIFEST.json"
    if not manifest_path.exists():
        return False, "MANIFEST.json 不存在"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    factor_code = manifest.get("factor_code", "")
    if not factor_code:
        return False, "MANIFEST.json 缺 factor_code 字段"

    registry_path = ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"
    if not registry_path.exists():
        return False, "registry.yaml 不存在"
    reg = yaml.safe_load(registry_path.read_text(encoding="utf-8")) or {}
    factors = reg.get("factors", [])
    matched = [e for e in factors if e.get("factor_code") == factor_code]
    if not matched:
        return False, f"registry.yaml 中无 factor_code={factor_code!r}"

    try:
        from quant_core.factor.standard_register import normalize_standard_dependency_spec
        known_codes = {
            str(e.get("factor_code")).upper()
            for e in factors
            if e.get("factor_code")
        }
        expected = normalize_standard_dependency_spec(
            std_dir / "factor.py",
            manifest=manifest,
            factor_code=factor_code,
            known_factor_codes=known_codes,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"依赖标准化失败: {type(exc).__name__}: {exc}"

    entry = matched[0]
    actual_matrix = [
        str(item.get("field"))
        for item in (entry.get("matrix_inputs") or [])
        if isinstance(item, dict) and item.get("field")
    ]
    expected_matrix = [str(item.get("field")) for item in expected["matrix_inputs"] if item.get("field")]
    actual_upstream = [str(c).upper() for c in (entry.get("upstream_factor_codes") or [])]
    expected_upstream = [str(c).upper() for c in (expected["upstream_factor_codes"] or [])]

    if actual_matrix != expected_matrix or actual_upstream != expected_upstream:
        return False, (
            "registry 依赖投影与 factor.py 不一致: "
            f"matrix {actual_matrix} != {expected_matrix}; "
            f"upstream {actual_upstream} != {expected_upstream}"
        )
    return True, (
        f"依赖投影 OK (matrix={len(actual_matrix)}, upstream_factor={len(actual_upstream)})"
    )


def check_catalog_entry(std_dir: Path) -> tuple[bool, str]:
    """检查 factor/standard/catalog.yaml 含本因子 entry (SKILL §8.2 编目)."""
    catalog_path = ROOT / "factor" / "standard" / "catalog.yaml"
    if not catalog_path.exists():
        return False, "factor/standard/catalog.yaml 不存在 (build_catalog.py 未跑)"
    manifest = json.loads((std_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    factor_code = manifest.get("factor_code", "")
    if not factor_code:
        return False, "MANIFEST.json 缺 factor_code"

    import yaml as _yaml
    catalog = _yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    factors = catalog.get("factors", [])
    matched = [f for f in factors if f.get("factor_code") == factor_code]
    if not matched:
        return False, f"catalog.yaml 中未找到 factor_code={factor_code!r} (build_catalog.py 未刷新)"
    return True, f"catalog.yaml 含 {factor_code} entry ({len(factors)} 个标准因子总数)"


def check_cache_path_consistency(std_dir: Path) -> tuple[bool, str]:
    """检查 cache 路径与 settings.yaml 配置的根路径一致。"""
    manifest_path = std_dir / "MANIFEST.json"
    if not manifest_path.exists():
        return True, "跳过 (无 MANIFEST)"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fc = manifest.get("factor_code", "")
    style = std_dir.parent.parent.name
    expected_cache = factor_cache_root() / style / fc.lower()
    if expected_cache.exists():
        if not str(expected_cache).startswith(str(factor_cache_root())):
            return False, (
                f"cache 路径 {expected_cache} 不在 settings.yaml 配置的根路径 "
                f"{factor_cache_root()} 下 (可能是 settings 修改后未迁移)"
            )
        return True, f"cache 路径一致: {expected_cache.relative_to(ROOT)}"
    return True, f"cache 目录尚未初始化 ({expected_cache.relative_to(ROOT)}), init_factor 后生成"


CHECKS = [
    ("1. 必需文件齐", check_required_files),
    ("2. factor.py P11 合规", check_p11),
    ("3. MANIFEST schema", check_manifest_schema),
    ("4. MANIFEST sha256 (可选)", check_manifest_sha256),
    ("5. model_artifacts (可选)", check_model_artifacts),
    ("6. model_update_policy (可选)", check_model_update_policy),
    ("7. incremental_ready", check_incremental_ready),
    ("8. FactorDependencyGraph", check_dep_graph),
    ("9. registry 依赖投影", check_dependency_projection),
    ("10. cache 第三层 (factor_standard pipeline)", check_cache_third_layer),
    ("11. catalog.yaml 编目 (派生索引)", check_catalog_entry),
    ("12. cache 路径一致性 (settings.yaml 同步)", check_cache_path_consistency),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="标准包契约校验")
    parser.add_argument("standard_path", type=Path, help="factor/standard/<cat>/<name>/v{N}/ 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args()
    std_dir = args.standard_path
    if not std_dir.is_dir():
        print(f"❌ 路径不存在或不是目录: {std_dir}", file=sys.stderr)
        return 1

    results = []
    all_pass = True
    for label, fn in CHECKS:
        try:
            ok, msg = fn(std_dir)
        except Exception as e:
            ok, msg = False, f"异常: {e}"
        results.append((label, ok, msg))
        if not ok:
            all_pass = False

    if args.json:
        print(json.dumps(
            {"standard_path": str(std_dir), "all_pass": all_pass,
             "checks": [{"label": l, "ok": o, "msg": m} for l, o, m in results]},
            ensure_ascii=False, indent=2,
        ))
    else:
        print(f"\n=== 标准包校验: {std_dir} ===")
        for label, ok, msg in results:
            mark = "✅" if ok else "❌"
            print(f"  {mark} {label}: {msg}")
        passed = sum(1 for _, o, _ in results if o)
        print(f"\n  汇总: {passed} / {len(results)} {'PASS' if all_pass else 'FAIL'}")

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
