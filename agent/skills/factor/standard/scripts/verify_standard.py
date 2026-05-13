#!/usr/bin/env python3
"""factor/standard/<cat>/<name>/v{N}/ 7 项契约校验 (SKILL §8).

入口: 独立调用 (audit) 或 standardize.py 内部 Step 11.

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py \\
        factor/standard/value/bp_mrq/v1/

退出码: 0 = 7/7 PASS; 1 = 任一 FAIL (报告写到 stderr).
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

REQUIRED_FILES = ("factor.py", "SPEC.md", "tags.yaml", "metrics.json", "MANIFEST.json")
REQUIRED_TAG_KEYS = ("category", "style", "horizon", "capacity", "freshness", "origin")
VALID_ORIGINS = ("research_replication", "matrix_derived")
P11_BAN = ("AlchemistAutoQuant", "cyberquant", "from cyberquant", "from alchemist")


def check_required_files(std_dir: Path) -> tuple[bool, str]:
    missing = [f for f in REQUIRED_FILES if not (std_dir / f).exists()]
    if missing:
        return False, f"必需文件缺失: {missing}"
    return True, "5 文件齐"


def check_p11(std_dir: Path) -> tuple[bool, str]:
    factor_py = (std_dir / "factor.py").read_text(encoding="utf-8")
    hits = [s for s in P11_BAN if s.lower() in factor_py.lower()]
    if hits:
        return False, f"P11 违规: {hits}"
    allowed_imports = (
        "from quant_core.factor import",
        "from quant_core.factor.legacy import",
    )
    if not any(s in factor_py for s in allowed_imports):
        return False, "factor.py 未通过 quant_core.factor 导入 BaseFactor/Dependency"
    return True, "P11 合规 (BaseFactor import)"


def check_tags_schema(std_dir: Path) -> tuple[bool, str]:
    tags = yaml.safe_load((std_dir / "tags.yaml").read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_TAG_KEYS if k not in tags]
    if missing:
        return False, f"tags.yaml 缺字段: {missing}"
    if tags["origin"] not in VALID_ORIGINS:
        return False, f"origin 非法: {tags['origin']!r} (允许 {VALID_ORIGINS})"
    return True, f"tags schema OK (origin={tags['origin']})"


def check_manifest_sha256(std_dir: Path) -> tuple[bool, str]:
    manifest = json.loads((std_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    files_dict = manifest.get("files", {})
    if not files_dict:
        return False, "MANIFEST.json 缺 files 段"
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


def check_metrics(std_dir: Path) -> tuple[bool, str]:
    metrics = json.loads((std_dir / "metrics.json").read_text(encoding="utf-8"))
    tags = yaml.safe_load((std_dir / "tags.yaml").read_text(encoding="utf-8"))
    origin = tags["origin"]
    full_keys = ("metadata", "params", "summary", "statistics", "ic", "returns", "performance", "checks")
    derived_keys = ("metadata", "params", "summary", "statistics", "ic", "checks")
    expected = full_keys if origin == "research_replication" else derived_keys
    missing = [k for k in expected if k not in metrics]
    if missing:
        return False, f"metrics.json 缺字段 ({origin}): {missing}"
    return True, f"metrics 字段完整 ({len(expected)} / {origin})"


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
    """★ 第 8 项: 检查 cache 第三层是否含 5 个必备产物 (由 factor_standard pipeline 落).

    ★ 2026-05-12 修订: 从 registry.yaml 找 cache_dir (支持新风格分层 .data/cache/{style}/{name}/),
    替代老的 {user}_factor_{name} 命名推断.
    """
    manifest_path = std_dir / "MANIFEST.json"
    if not manifest_path.exists():
        return False, "MANIFEST.json 不存在"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    factor_code = manifest.get("factor_code", "")
    if not factor_code:
        return False, "MANIFEST.json 缺 factor_code 字段"

    # 从 registry.yaml 查 cache_dir
    registry_path = ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"
    if not registry_path.exists():
        return False, "registry.yaml 不存在 (register_pipeline 未跑)"
    import yaml as _yaml
    reg = _yaml.safe_load(registry_path.read_text(encoding="utf-8")) or {}
    matched = [e for e in reg.get("factors", []) if e.get("factor_code") == factor_code]
    if not matched:
        return False, f"registry.yaml 中无 factor_code={factor_code!r}"
    entry = matched[0]
    cache_rel = entry.get("cache_dir", "").rstrip("/")
    if not cache_rel:
        return False, "registry entry 缺 cache_dir 字段"
    cache_dir = ROOT / cache_rel
    if not cache_dir.exists():
        return False, f"cache 第三层目录不存在: {cache_rel} (factor_standard pipeline init 未跑)"

    # 必备 5 文件 (单 Factor 类直接落, 多 Factor 类分子目录但 _registry.json 在顶层)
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


def check_catalog_entry(std_dir: Path) -> tuple[bool, str]:
    """★ 第 9 项: 检查 factor/standard/catalog.yaml 含本因子 entry (SKILL §8.2 编目)."""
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


CHECKS = [
    ("1. 5 必需文件齐", check_required_files),
    ("2. factor.py P11 合规", check_p11),
    ("3. tags.yaml schema", check_tags_schema),
    ("4. MANIFEST sha256", check_manifest_sha256),
    ("5. metrics 8 字段完整度", check_metrics),
    ("6. incremental_ready", check_incremental_ready),
    ("7. FactorDependencyGraph", check_dep_graph),
    ("8. cache 第三层 (factor_standard pipeline)", check_cache_third_layer),
    ("9. catalog.yaml 编目 (派生索引)", check_catalog_entry),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="标准包 7 项契约校验")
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
