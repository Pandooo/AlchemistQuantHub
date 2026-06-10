"""
AutoDL 云GPU部署打包工具 — 分析因子/策略依赖并创建部署包。

支持 factor/ 和 strategy/ 两种研究目录结构。
自动检测目标类型、扫描 matrix 数据依赖、生成远端执行脚本。

用法:
    # 分析依赖
    .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py analyze abcm_alpha_beta_comining

    # 打包
    .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack abcm_alpha_beta_comining

    # 含预计算缓存
    .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack abcm_alpha_beta_comining --include-cache
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import sys
import tarfile
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
MATRIX_DIR = ROOT / ".data" / "matrix"
TEMP_MATRIX_DIR = ROOT / ".data" / "temp_matrix"
RAW_DIR = ROOT / ".data" / "raw"
DATA_LAYER_DIRS = {
    "matrix": MATRIX_DIR,
    "temp_matrix": TEMP_MATRIX_DIR,
}
RAW_DATA_LAYER = "raw"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ── 目标发现 ──────────────────────────────────────────────────────────


@dataclass
class TargetInfo:
    name: str
    target_type: str  # "factor" | "strategy"
    target_dir: Path
    user: str


def find_target_dir(name: str) -> TargetInfo | None:
    """在 factor/ 和 strategy/ 下搜索目标目录。"""
    for prefix in ("factor", "strategy"):
        # {prefix}/research/{user}/{name}
        for p in (ROOT / prefix / "research").glob(f"*/{name}"):
            if p.is_dir():
                return TargetInfo(name=name, target_type=prefix,
                                 target_dir=p, user=p.parent.name)
        # {prefix}/research/{user}/{style}/{name}
        for p in (ROOT / prefix / "research").glob(f"*/*/{name}"):
            if p.is_dir():
                return TargetInfo(name=name, target_type=prefix,
                                 target_dir=p, user=p.parent.parent.name)
    return None


# ── 依赖分析 ──────────────────────────────────────────────────────────


@dataclass
class TargetDeps:
    """因子/策略依赖分析结果。"""
    name: str
    target_type: str  # "factor" | "strategy"
    target_dir: str  # relative to ROOT
    user: str
    entry_cmd: str | None = None
    runner_script: str | None = None
    run_overrides: dict = field(default_factory=dict)
    data_warnings: list[str] = field(default_factory=list)
    matrix_deps: list[dict] = field(default_factory=list)
    gpu_packages: list[str] = field(default_factory=list)
    total_data_mb: float = 0
    cache_dir: str | None = None
    cache_size_mb: float = 0
    round_dir: str | None = None
    spec_path: str | None = None


def _dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
    return total / (1024 * 1024)


def _file_size_mb(path: Path) -> float:
    if not path.exists():
        return 0
    if path.is_dir():
        return _dir_size_mb(path)
    return path.stat().st_size / (1024 * 1024)


def _scan_imports(py_file: Path) -> set[str]:
    """扫描 Python 文件的 import，返回顶级模块名集合。"""
    try:
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
    except Exception:
        return set()
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.add(node.module.split(".")[0])
    return modules


def _add_dep_candidate(
    candidates: dict[str, dict],
    name: str,
    *,
    window: int = 1,
    source: str,
):
    if not name:
        return
    item = candidates.setdefault(
        name,
        {"name": name, "window": 0, "sources": set()},
    )
    item["window"] = max(int(item.get("window") or 0), int(window or 1))
    item["sources"].add(source)


def _scan_ast_matrix_dep_candidates(target_dir: Path) -> dict[str, dict]:
    """扫描目标 .py 文件中的数据依赖候选。

    从以下模式提取 matrix 名:
    - Dependency("matrix_name", ...) — BaseFactor 声明
    - get_matrix("matrix_name") — MatrixAdapter 调用
    """
    candidates: dict[str, dict] = {}
    for py_file in target_dir.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        try:
            text = py_file.read_text(encoding="utf-8")
            tree = ast.parse(text)
        except Exception:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = node.value
                if (
                    8 <= len(value) <= 180
                    and re.fullmatch(r"[a-z][a-z0-9_]*", value)
                    and any(value.startswith(prefix) for prefix in ("ricequant_", "wind_", "gild_", "gogoal_", "temp_"))
                    and any((layer_dir / f"{value}.parquet").exists() for layer_dir in DATA_LAYER_DIRS.values())
                ):
                    _add_dep_candidate(candidates, value, source="ast.string_constant")
                continue
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_dep = (isinstance(func, ast.Name) and func.id == "Dependency") or \
                     (isinstance(func, ast.Attribute) and func.attr == "Dependency")
            is_get = isinstance(func, ast.Attribute) and func.attr == "get_matrix"
            if (is_dep or is_get) and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    _add_dep_candidate(candidates, arg.value, source="ast")

        for m in re.finditer(r'get_matrix\s*\(\s*["\']([^"\']+)["\']', text):
            _add_dep_candidate(candidates, m.group(1), source="regex")

    return candidates


def _target_factor_py(info: TargetInfo) -> Path | None:
    if info.target_type != "factor":
        return None
    for candidate in (
        info.target_dir / "exploration" / "factor.py",
        info.target_dir / "factor.py",
    ):
        if candidate.exists():
            return candidate
    return None


def _scan_factor_class_dep_candidates(info: TargetInfo) -> tuple[dict[str, dict], list[str]]:
    """通过 BaseFactor 加载入口抽取运行时动态 dependencies/masks/post_processing。

    legacy_single_factors_daily 等项目会用 type(...) 动态注册大量因子类，AST 扫描看不到
    _dependencies_for() 的结果。这里复用 quant_core 的标准加载入口，保证 pack 与 runner
    看到的是同一批类声明。
    """
    candidates: dict[str, dict] = {}
    warnings: list[str] = []
    factor_py = _target_factor_py(info)
    if not factor_py:
        return candidates, warnings

    try:
        from quant_core.factor.factor_class_registry import load_factor_classes
    except Exception as exc:
        warnings.append(f"无法导入 load_factor_classes: {type(exc).__name__}: {exc}")
        return candidates, warnings

    try:
        classes = load_factor_classes(factor_py)
    except Exception as exc:
        warnings.append(
            f"load_factor_classes 失败: {factor_py.relative_to(ROOT)}: {type(exc).__name__}: {exc}"
        )
        return candidates, warnings

    for cls in classes:
        for dep in getattr(cls, "dependencies", ()) or ():
            field = getattr(dep, "field", None)
            if field is None:
                field = str(dep)
            _add_dep_candidate(
                candidates,
                str(field),
                window=int(getattr(dep, "window", 1) or 1),
                source="factor_class.dependencies",
            )
        for mask in getattr(cls, "masks", ()) or ():
            field = getattr(mask, "field", None)
            if field:
                _add_dep_candidate(
                    candidates,
                    str(field),
                    window=1,
                    source="factor_class.masks",
                )
        for step in getattr(cls, "post_processing", ()) or ():
            params = getattr(step, "params", None) or {}
            if isinstance(params, dict):
                field = params.get("field")
                if field:
                    _add_dep_candidate(
                        candidates,
                        str(field),
                        window=1,
                        source="factor_class.post_processing",
                    )

    return candidates, warnings


def _detect_post_step_names(info: TargetInfo) -> list[str]:
    factor_py = _target_factor_py(info)
    if not factor_py:
        return []
    try:
        from quant_core.factor.factor_class_registry import load_factor_classes
        classes = load_factor_classes(factor_py)
    except Exception:
        return []
    names: set[str] = set()
    for cls in classes:
        for step in getattr(cls, "post_processing", ()) or ():
            name = getattr(step, "name", "")
            if name:
                names.add(str(name))
    return sorted(names)


def _scan_spec_dep_candidates(spec_path: Path) -> dict[str, dict]:
    candidates: dict[str, dict] = {}
    if not spec_path.exists():
        return candidates
    text = spec_path.read_text(encoding="utf-8")
    for m in re.finditer(r'`([a-z][a-z0-9_]+_[a-z0-9_]+)`', text):
        name = m.group(1)
        if name.startswith("manual_accept_"):
            continue
        _add_dep_candidate(candidates, name, source="spec")
    return candidates


def _merge_dep_candidates(*items: dict[str, dict]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for candidates in items:
        for name, item in candidates.items():
            for source in item.get("sources", set()) or {"unknown"}:
                _add_dep_candidate(
                    merged,
                    name,
                    window=int(item.get("window", 1) or 1),
                    source=str(source),
                )
    return merged


def _resolve_data_deps(candidates: dict[str, dict]) -> tuple[list[dict], list[str]]:
    resolved: dict[tuple[str, str], dict] = {}
    warnings: list[str] = []
    for name, item in sorted(candidates.items()):
        matched = False
        has_glob = any(ch in name for ch in "*?[")
        for layer, layer_dir in DATA_LAYER_DIRS.items():
            if has_glob:
                paths = sorted(layer_dir.glob(f"{name}.parquet"))
            else:
                paths = [layer_dir / f"{name}.parquet"]
            for parquet in paths:
                if not parquet.exists():
                    continue
                matched = True
                actual_name = parquet.stem
                key = (layer, actual_name)
                dep = resolved.setdefault(
                    key,
                    {
                        "name": actual_name,
                        "layer": layer,
                        "path": str(parquet.relative_to(ROOT)),
                        "metadata_path": str(parquet.with_suffix(".md").relative_to(ROOT)),
                        "size_mb": 0.0,
                        "exists": True,
                        "metadata_exists": parquet.with_suffix(".md").exists(),
                        "window": 0,
                        "sources": set(),
                        "patterns": set(),
                    },
                )
                dep["size_mb"] = round(_file_size_mb(parquet), 1)
                dep["metadata_exists"] = parquet.with_suffix(".md").exists()
                dep["window"] = max(int(dep.get("window") or 0), int(item.get("window", 1) or 1))
                dep["sources"].update(item.get("sources", set()) or {"unknown"})
                if has_glob:
                    dep["patterns"].add(name)
        if not matched and any(name.startswith(prefix) for prefix in ("ricequant_", "wind_", "gild_", "gogoal_", "temp_", "manual_")):
            sources = ",".join(sorted(item.get("sources", set()) or {"unknown"}))
            warnings.append(f"未找到数据依赖文件: {name} (sources={sources})")

    output: list[dict] = []
    for dep in resolved.values():
        dep["sources"] = sorted(dep["sources"])
        dep["patterns"] = sorted(dep["patterns"])
        output.append(dep)
    return sorted(output, key=lambda d: (-d["size_mb"], d["layer"], d["name"])), warnings


def _raw_dep_name(path: Path) -> str:
    try:
        return str(path.relative_to(RAW_DIR))
    except ValueError:
        return str(path.relative_to(ROOT))


def _resolve_extra_data_paths(paths: list[str] | None) -> tuple[list[dict], list[str]]:
    deps: list[dict] = []
    warnings: list[str] = []
    seen: set[tuple[str, str]] = set()
    for raw_value in paths or []:
        value = raw_value.strip()
        if not value:
            continue
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = ROOT / path
        path = path.resolve()
        if not path.exists():
            warnings.append(f"额外数据路径不存在: {value}")
            continue

        layer: str | None = None
        relative_path = ""
        metadata_path: str | None = None
        metadata_exists = True
        name = path.name
        if path.is_relative_to(MATRIX_DIR):
            layer = "matrix"
            name = path.stem
            relative_path = str(path.relative_to(ROOT))
            metadata = path.with_suffix(".md")
            metadata_path = str(metadata.relative_to(ROOT))
            metadata_exists = metadata.exists()
        elif path.is_relative_to(TEMP_MATRIX_DIR):
            layer = "temp_matrix"
            name = path.stem
            relative_path = str(path.relative_to(ROOT))
            metadata = path.with_suffix(".md")
            metadata_path = str(metadata.relative_to(ROOT))
            metadata_exists = metadata.exists()
        elif path.is_relative_to(RAW_DIR):
            layer = RAW_DATA_LAYER
            name = _raw_dep_name(path)
            relative_path = str(path.relative_to(RAW_DIR))
        else:
            warnings.append(f"额外数据路径不在 .data/matrix、.data/temp_matrix 或 .data/raw 下: {value}")
            continue

        key = (layer, relative_path or name)
        if key in seen:
            continue
        seen.add(key)
        deps.append({
            "name": name,
            "layer": layer,
            "path": str(path.relative_to(ROOT)),
            "relative_path": relative_path,
            "metadata_path": metadata_path,
            "size_mb": round(_file_size_mb(path), 1),
            "exists": True,
            "metadata_exists": metadata_exists,
            "window": 1,
            "sources": ["extra_data_path"],
            "patterns": [],
        })
    return deps, warnings


def _dedupe_data_deps(deps: list[dict]) -> list[dict]:
    merged: dict[tuple[str, str], dict] = {}
    for dep in deps:
        layer = dep.get("layer", "matrix")
        identity = dep.get("relative_path") or dep.get("name")
        key = (layer, identity)
        existing = merged.get(key)
        if existing is None:
            copied = dict(dep)
            copied["sources"] = sorted(set(copied.get("sources", [])))
            copied["patterns"] = sorted(set(copied.get("patterns", [])))
            merged[key] = copied
            continue
        existing["size_mb"] = max(float(existing.get("size_mb", 0)), float(dep.get("size_mb", 0)))
        existing["window"] = max(int(existing.get("window", 1) or 1), int(dep.get("window", 1) or 1))
        existing["metadata_exists"] = bool(existing.get("metadata_exists", True)) and bool(dep.get("metadata_exists", True))
        existing["sources"] = sorted(set(existing.get("sources", [])) | set(dep.get("sources", [])))
        existing["patterns"] = sorted(set(existing.get("patterns", [])) | set(dep.get("patterns", [])))
    return sorted(merged.values(), key=lambda d: (-float(d.get("size_mb", 0)), d.get("layer", ""), d.get("name", "")))


def _detect_gpu_packages(target_dir: Path) -> list[str]:
    """检测目标使用的 GPU 相关包。"""
    GPU_PKG_MAP = {
        "torch": "torch>=2.6",
        "lightgbm": "lightgbm>=4.6.0",
        "optuna": "optuna>=4.8.0",
        "sklearn": "scikit-learn>=1.5",
        "scikit_learn": "scikit-learn>=1.5",
        "scipy": "scipy>=1.14",
        "deap": "deap>=1.4",
        "torchdiffeq": "torchdiffeq",
        "torchsde": "torchsde",
        "transformers": "transformers>=4.40",
        "xgboost": "xgboost>=2.0",
    }
    pkgs = set()
    for py_file in target_dir.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        imports = _scan_imports(py_file)
        for imp_name, pkg_spec in GPU_PKG_MAP.items():
            if imp_name in imports:
                pkgs.add(pkg_spec)
    return sorted(pkgs)


def _detect_next_round(target_dir: Path, target_type: str) -> str:
    """检测应使用的 round 目录。

    如果最新 round 已有 construct done 但没有 backtest 产物 (factors/strategies/),
    则复用该 round; 否则创建新 round。
    """
    rounds_dir = target_dir / "rounds"
    if not rounds_dir.exists():
        return str((rounds_dir / "r1").relative_to(ROOT))
    existing = [d.name for d in rounds_dir.iterdir()
                if d.is_dir() and d.name.startswith("r") and not d.is_symlink()]
    nums = [int(r[1:]) for r in existing if r[1:].isdigit()]
    if not nums:
        return str((rounds_dir / "r1").relative_to(ROOT))
    latest_n = max(nums)
    latest_dir = rounds_dir / f"r{latest_n}"
    has_products = (latest_dir / "factors").exists() or (latest_dir / "strategies").exists()
    if has_products:
        next_n = latest_n + 1
        return str((rounds_dir / f"r{next_n}").relative_to(ROOT))
    return str(latest_dir.relative_to(ROOT))


def _detect_entry(
    info: TargetInfo,
    *,
    score_skip_post: list[str] | None = None,
    backtest_universe: str | None = None,
    skip_temp_matrix_preflight: bool = False,
    skip_existing_scores: bool = False,
    factor_filter_codes: list[str] | None = None,
) -> tuple[str | None, str | None]:
    """检测入口命令和 runner 脚本路径。

    Returns:
        (entry_cmd, runner_script_relpath)
    """
    exploration = info.target_dir / "exploration"
    target_rel = info.target_dir.relative_to(ROOT)

    if info.target_type == "factor":
        # 优先: 自定义入口 (train.py / run_full.py)
        for custom in ("train.py", "run_full.py", "main.py"):
            custom_path = exploration / custom
            if custom_path.exists():
                module_path = str(custom_path.relative_to(ROOT)).replace("/", ".").removesuffix(".py")
                return f"-m {module_path}", None

        # 默认: 先用 run_factor.py 计算 score, 再用 run_backtest.py 生成标准回测产物.
        factor_py = exploration / "factor.py"
        if not factor_py.exists():
            factor_py = info.target_dir / "factor.py"
        if factor_py.exists():
            runner = "agent/skills/factor/backtest/scripts/run_factor.py"
            backtest_runner = "agent/skills/factor/backtest/scripts/run_backtest.py"
            spec_md = info.target_dir / "SPEC.md"
            cmd_parts = [
                runner,
                f"--factor-py {factor_py.relative_to(ROOT)}",
                f"--round-dir {{ROUND_DIR}}",
                "--workers ${AQH_MAX_PARALLEL:-1}",
            ]
            if spec_md.exists():
                cmd_parts.append(f"--spec-md {spec_md.relative_to(ROOT)}")
            if factor_filter_codes:
                cmd_parts.append(f"--filter-list {','.join(factor_filter_codes)}")
            if score_skip_post:
                cmd_parts.append(f"--skip-post {','.join(score_skip_post)}")
            if skip_temp_matrix_preflight:
                cmd_parts.append("--skip-temp-matrix-preflight")
            if skip_existing_scores:
                cmd_parts.append("--skip-existing")
            backtest_parts = [
                "&&",
                "run_python",
                backtest_runner,
                f"--round-dir {{ROUND_DIR}}",
                f"--factor-py {factor_py.relative_to(ROOT)}",
            ]
            if spec_md.exists():
                backtest_parts.append(f"--spec-md {spec_md.relative_to(ROOT)}")
            if backtest_universe:
                backtest_parts.append(f"--backtest-universe {backtest_universe}")
            return " ".join(cmd_parts + backtest_parts), runner

    elif info.target_type == "strategy":
        runner = "agent/skills/strategy/backtest/scripts/run_backtest.py"
        cmd = f"{runner} {target_rel}"
        return cmd, runner

    return None, None


def _resolve_factor_filter_codes(
    factor_list: str | None = None,
    factor_list_file: str | None = None,
) -> list[str]:
    codes: list[str] = []
    for raw in (factor_list or "").split(","):
        item = raw.strip()
        if item:
            codes.append(item)
    if factor_list_file:
        path = Path(factor_list_file)
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            raise FileNotFoundError(f"factor list file 不存在: {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            item = line.strip()
            if item and not item.startswith("#"):
                codes.append(item)
    seen: set[str] = set()
    deduped: list[str] = []
    for code in codes:
        key = code.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(code)
    return deduped


def analyze(
    name: str,
    *,
    score_raw_only: bool = False,
    backtest_universe: str | None = None,
    extra_data_paths: list[str] | None = None,
    skip_temp_matrix_preflight: bool = False,
    skip_existing_scores: bool = False,
    factor_list: str | None = None,
    factor_list_file: str | None = None,
) -> TargetDeps:
    """分析因子/策略的代码和数据依赖。"""
    info = find_target_dir(name)
    if not info:
        print(f"[ERROR] 找不到目标: {name}")
        print(f"  搜索路径: factor/*/{{name}}, strategy/*/{{name}}")
        sys.exit(1)

    score_skip_post = _detect_post_step_names(info) if score_raw_only else []
    factor_filter_codes = _resolve_factor_filter_codes(factor_list, factor_list_file)
    entry_cmd, runner_script = _detect_entry(
        info,
        score_skip_post=score_skip_post,
        backtest_universe=backtest_universe,
        skip_temp_matrix_preflight=skip_temp_matrix_preflight,
        skip_existing_scores=skip_existing_scores,
        factor_filter_codes=factor_filter_codes,
    )
    ast_candidates = _scan_ast_matrix_dep_candidates(info.target_dir)
    class_candidates, class_warnings = _scan_factor_class_dep_candidates(info)

    # SPEC.md 中声明但代码未直接引用的数据依赖 (从 §5 表格提取)
    spec_path = info.target_dir / "SPEC.md"
    spec_rel = None
    spec_candidates: dict[str, dict] = {}
    if spec_path.exists():
        spec_rel = str(spec_path.relative_to(ROOT))
        spec_candidates = _scan_spec_dep_candidates(spec_path)

    merged_candidates = _merge_dep_candidates(
        ast_candidates,
        class_candidates,
        spec_candidates,
    )
    matrix_deps, missing_warnings = _resolve_data_deps(merged_candidates)
    extra_deps, extra_warnings = _resolve_extra_data_paths(extra_data_paths)
    matrix_deps = _dedupe_data_deps(matrix_deps + extra_deps)
    total_mb = sum(float(d.get("size_mb", 0)) for d in matrix_deps)

    # 预计算缓存
    cache_dir = None
    cache_size = 0.0
    for candidate in [info.target_dir / "exploration" / "_cache", info.target_dir / "_cache"]:
        if candidate.exists():
            cache_dir = str(candidate.relative_to(ROOT))
            cache_size = _dir_size_mb(candidate)
            break

    round_dir = _detect_next_round(info.target_dir, info.target_type)

    return TargetDeps(
        name=name,
        target_type=info.target_type,
        target_dir=str(info.target_dir.relative_to(ROOT)),
        user=info.user,
        entry_cmd=entry_cmd,
        runner_script=runner_script,
        run_overrides={
            "score_raw_only": bool(score_raw_only),
            "score_skip_post": score_skip_post,
            "backtest_universe": backtest_universe,
            "skip_temp_matrix_preflight": bool(skip_temp_matrix_preflight),
            "skip_existing_scores": bool(skip_existing_scores),
            "factor_filter_count": len(factor_filter_codes),
            "factor_filter_codes": factor_filter_codes,
        },
        data_warnings=class_warnings + missing_warnings + extra_warnings,
        matrix_deps=sorted(matrix_deps, key=lambda d: -d["size_mb"]),
        gpu_packages=_detect_gpu_packages(info.target_dir),
        total_data_mb=round(total_mb, 1),
        cache_dir=cache_dir,
        cache_size_mb=round(cache_size, 1),
        round_dir=round_dir,
        spec_path=spec_rel,
    )


# ── 打包 ──────────────────────────────────────────────────────────────


def _collect_code_files(deps: TargetDeps) -> list[Path]:
    """收集需要打包的代码文件。"""
    files = []
    target_dir = ROOT / deps.target_dir
    EXCLUDE_DIRS = {"_cache", "__pycache__", "output", "checkpoints",
                    "cloud_deploy", ".ipynb_checkpoints", "rounds"}
    EXCLUDE_SUFFIXES = {".parquet", ".pkl", ".pt", ".pth"}
    CODE_SUFFIXES = (".py", ".md", ".yaml", ".yml", ".json", ".toml")

    # 1. 目标目录 (排除产出物和大文件)
    for f in target_dir.rglob("*"):
        if f.is_file() and not (set(f.parts) & EXCLUDE_DIRS):
            if f.suffix not in EXCLUDE_SUFFIXES:
                files.append(f)

    # 2. quant_core (核心库)
    qc_dir = ROOT / "quant_core"
    if qc_dir.is_dir():
        for f in qc_dir.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                if f.suffix in CODE_SUFFIXES:
                    files.append(f)

    # 3. data pipeline 源码
    #
    # run_factor.py 会在加载依赖前执行 research-owned build_temp_matrices.py。
    # 这类 preflight 只维护 temp_matrix，但可能导入 data.pipeline 下的 builder。
    # 云端代码包需要携带这些源码；实际数据仍然只通过 matrix_deps 同步 .data/*。
    data_dir = ROOT / "data"
    if data_dir.is_dir():
        for f in data_dir.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                if f.suffix in CODE_SUFFIXES:
                    files.append(f)

    # 4. runner 脚本
    if deps.runner_script:
        runner = ROOT / deps.runner_script
        if runner.exists():
            files.append(runner)
            # 包含同目录下的其他脚本和 __init__.py 链
            for f in runner.parent.rglob("*.py"):
                if "__pycache__" not in f.parts:
                    files.append(f)
            # 确保 agent/skills/.../scripts 的 __init__.py 链存在
            for parent in runner.relative_to(ROOT).parents:
                init = ROOT / parent / "__init__.py"
                if init.exists():
                    files.append(init)

    # 5. 配置文件
    for cfg in [
        ROOT / "config" / "settings.example.yaml",
        ROOT / "pyproject.toml",
    ]:
        if cfg.exists():
            files.append(cfg)

    return sorted(set(files))


def _create_remote_settings(deploy_dir: Path):
    """创建远端用的 settings.yaml (路径适配 AutoDL 环境)。"""
    content = """\
# 云端 settings.yaml — 自动生成
paths:
  data_root: "/root/autodl-tmp/aqh/.data"
  platform_root: "/root/autodl-tmp/aqh/.platform"
  factor:
    code: "/root/autodl-tmp/aqh/.data/factor/code"
    result: "/root/autodl-tmp/aqh/.data/factor/result"
  strategy:
    code: "/root/autodl-tmp/aqh/.data/strategy/code"
    result: "/root/autodl-tmp/aqh/.data/strategy/result"
  cache: "/root/autodl-tmp/aqh/.data/cache"
"""
    (deploy_dir / "code" / "config").mkdir(parents=True, exist_ok=True)
    (deploy_dir / "code" / "config" / "settings.yaml").write_text(content)


def _create_setup_script(deps: TargetDeps, deploy_dir: Path):
    """生成远端环境初始化脚本。"""
    torch_pkg = ""
    other_gpu_pkgs = []
    for p in deps.gpu_packages:
        if p.startswith("torch"):
            torch_pkg = p
        else:
            other_gpu_pkgs.append(f'"{p}"')
    extra_gpu_pkgs = " ".join(other_gpu_pkgs) if other_gpu_pkgs else ""
    base_pkgs = '"pandas>=2.2" "numpy>=2.0" "pyarrow>=17.0" "scipy>=1.14" "pyyaml>=6.0" "loguru>=0.7" "matplotlib>=3.9"'

    gpu_import_checks = []
    for p in deps.gpu_packages:
        import_name = p.split(">=")[0].split("==")[0].replace("-", "_")
        if import_name == "scikit_learn":
            import_name = "sklearn"
        gpu_import_checks.append(import_name)
    import_checks = ["pandas", "numpy", "pyarrow", "scipy", "yaml", "loguru", "matplotlib"]
    for import_name in gpu_import_checks:
        if import_name not in import_checks:
            import_checks.append(import_name)
    dep_check_code = "; ".join(f"import {m}" for m in import_checks)

    script = f"""\
#!/bin/bash
# 远端环境初始化脚本 — 自动生成
# 目标: {deps.name} ({deps.target_type})
set -e

WORK_DIR="/root/autodl-tmp/aqh"
CODE_DIR="$WORK_DIR/code"
DATA_DIR="$WORK_DIR/.data"
RESULTS_DIR="$WORK_DIR/results"
ENV_DIR="$WORK_DIR/envs"
PERSISTENT_ENV="$ENV_DIR/aqh-system-site"
PERSISTENT_PY="$PERSISTENT_ENV/bin/python"
SYSTEM_PY=""
FS_BACKUP="/root/autodl-fs/aqh"
NAS_DIR="/root/autodl-nas"

echo "=== [1/6] 创建目录结构 ==="
mkdir -p "$CODE_DIR" "$RESULTS_DIR" "$DATA_DIR/matrix" "$DATA_DIR/temp_matrix" "$ENV_DIR" "$WORK_DIR/archive" "$WORK_DIR/run_state"

echo "=== [2/6] 检查 AutoDL 存储目录 ==="
echo "  工作目录: $WORK_DIR"
df -h /root/autodl-tmp 2>/dev/null || df -h /
if [ -d "/root/autodl-fs" ]; then
    mkdir -p "$FS_BACKUP/results" "$FS_BACKUP/archive"
    echo "  文件存储已挂载: /root/autodl-fs (重要结果会备份到 $FS_BACKUP)"
else
    echo "  [WARN] 未检测到 /root/autodl-fs; 结果只在本地数据盘和本地 collect 中保留"
fi
if [ -d "$NAS_DIR" ]; then
    echo "  网盘目录可见: $NAS_DIR"
else
    echo "  [INFO] 未检测到 /root/autodl-nas; 如需公网网盘，请先在控制台初始化/挂载"
fi

# code/.data -> .data (代码用相对路径定位数据)
ln -sfn "$DATA_DIR" "$CODE_DIR/.data"

echo "=== [3/6] 解压代码包 ==="
if [ -f "$WORK_DIR/code.tar.gz" ]; then
    tar xzf "$WORK_DIR/code.tar.gz" -C "$CODE_DIR"
    echo "代码解压完成"
else
    echo "[WARN] code.tar.gz 不存在，跳过解压"
fi

echo "=== [4/6] 复核系统 Python/PyTorch ==="
MIRROR="--index-url https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"
RUN_PY=""

for candidate in /root/miniconda3/bin/python /root/miniconda3/envs/*/bin/python /usr/bin/python3 /usr/local/bin/python3; do
    if [ -x "$candidate" ]; then
        SYSTEM_PY="$candidate"
        break
    fi
done

if [ -x "$SYSTEM_PY" ] && "$SYSTEM_PY" -c "{dep_check_code}" 2>/dev/null; then
    RUN_PY="$SYSTEM_PY"
    echo "  系统 Python 依赖已就绪: $RUN_PY"
else
    echo "  系统 Python 缺少部分依赖，使用持久 venv: $PERSISTENT_ENV"
fi

echo "=== [5/6] 准备持久 Python 环境 ==="
if ! command -v tmux >/dev/null 2>&1 && ! command -v screen >/dev/null 2>&1; then
    echo "  安装 tmux/screen (用于守护进程)..."
    apt-get update && apt-get install -y tmux screen || echo "  [WARN] tmux/screen 安装失败，将退化为 nohup"
fi

if [ -z "$RUN_PY" ]; then
    if [ ! -x "$PERSISTENT_PY" ]; then
        if [ -x "$SYSTEM_PY" ]; then
            "$SYSTEM_PY" -m venv --system-site-packages "$PERSISTENT_ENV"
        else
            python3 -m venv "$PERSISTENT_ENV"
        fi
    else
        echo "  持久 venv 已存在，复用"
    fi

    "$PERSISTENT_PY" -m pip install $MIRROR {base_pkgs}
"""
    if torch_pkg:
        script += """\

    if ! "$PERSISTENT_PY" -c "import torch; raise SystemExit(0 if torch.cuda.is_available() else 1)" 2>/dev/null; then
        echo "  [WARN] 系统 PyTorch/CUDA 不可用，才安装 PyTorch CUDA 版..."
        "$PERSISTENT_PY" -m pip install torch --index-url https://download.pytorch.org/whl/cu124
    fi
"""
    if extra_gpu_pkgs:
        script += f"""\

    "$PERSISTENT_PY" -m pip install $MIRROR {extra_gpu_pkgs}
"""
    script += f"""\
    RUN_PY="$PERSISTENT_PY"
fi

echo "=== [6/6] 校验运行环境 ==="
if ! "$RUN_PY" -c "{dep_check_code}" 2>/dev/null; then
    echo "[ERROR] Python 环境依赖校验失败: $RUN_PY"
    "$RUN_PY" -c "{dep_check_code}"
    exit 1
fi

echo "$RUN_PY" > "$WORK_DIR/PY_BIN"
echo ""
echo "=== 环境初始化完成 ==="
echo "Python: $RUN_PY ($("$RUN_PY" --version))"
"$RUN_PY" -c "
try:
    import torch
    print('PyTorch', torch.__version__, 'CUDA:', torch.cuda.is_available())
    if torch.cuda.is_available():
        print('GPU:', torch.cuda.get_device_name(0))
except Exception as exc:
    print('PyTorch: 未安装或不可用', exc)
" 2>/dev/null || echo "PyTorch: 未安装"
echo ""
echo "执行: cd $WORK_DIR && PY_BIN=$RUN_PY bash run.sh"
"""
    (deploy_dir / "setup.sh").write_text(script)
    os.chmod(deploy_dir / "setup.sh", 0o755)


def _create_run_script(deps: TargetDeps, deploy_dir: Path):
    """生成远端执行脚本。"""
    # 替换 round_dir 占位符
    entry_cmd = deps.entry_cmd or "-c \"raise SystemExit('ERROR: no entry command')\""
    if "{ROUND_DIR}" in entry_cmd:
        entry_cmd = entry_cmd.replace("{ROUND_DIR}", deps.round_dir or "rounds/r1")

    result_dirs = []
    if deps.target_type == "factor" and deps.round_dir:
        result_dirs.append(deps.round_dir)
    elif deps.target_type == "strategy" and deps.round_dir:
        result_dirs.append(f"{deps.round_dir}/strategies")
    if deps.cache_dir:
        result_dirs.append(deps.cache_dir)

    script = f"""\
#!/bin/bash
# 远端执行脚本 — 自动生成
# 目标: {deps.name} ({deps.target_type})
set -e
set -o pipefail

WORK_DIR="/root/autodl-tmp/aqh"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/{deps.name}"
FS_BACKUP="/root/autodl-fs/aqh/results/{deps.name}"
RUN_STATE="$WORK_DIR/run_state/{deps.name}"
LOG_FILE="$RESULTS_DIR/run_$(date +%Y%m%d_%H%M%S).log"

mkdir -p "$RESULTS_DIR" "$RUN_STATE"
echo "$(date -Is)" > "$RUN_STATE/started_at"
echo "$LOG_FILE" > "$RUN_STATE/latest_log"
rm -f "$RUN_STATE/done" "$RUN_STATE/exit_code" "$RUN_STATE/finished_at"

finish() {{
    rc=$?
    echo "$rc" > "$RUN_STATE/exit_code"
    echo "$(date -Is)" > "$RUN_STATE/finished_at"
    touch "$RUN_STATE/done"
    if [ -d "/root/autodl-fs" ]; then
        mkdir -p "$FS_BACKUP"
        cp -a "$RESULTS_DIR/." "$FS_BACKUP/" 2>/dev/null || true
    fi
    exit "$rc"
}}
trap finish EXIT

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1
export AQH_REMOTE_PLATFORM="autodl"
export AQH_REMOTE_WORK_DIR="$WORK_DIR"
export OMP_NUM_THREADS="${{OMP_NUM_THREADS:-1}}"
export MKL_NUM_THREADS="${{MKL_NUM_THREADS:-1}}"

if [ -z "${{PY_BIN:-}}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then
    PY_BIN="$(cat "$WORK_DIR/PY_BIN")"
fi
if [ -z "${{PY_BIN:-}}" ]; then
    if [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then
        PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "$CODE_DIR/.venv/bin/python3" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python3"
    elif [ -x "$CODE_DIR/.venv/bin/python" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python"
    else
        for candidate in /root/miniconda3/bin/python /root/miniconda3/envs/*/bin/python /usr/bin/python3 /usr/local/bin/python3; do
            if [ -x "$candidate" ]; then
                PY_BIN="$candidate"
                break
            fi
        done
        if [ -z "${{PY_BIN:-}}" ]; then
            PY_BIN="python3"
        fi
    fi
fi

echo "=== 开始执行: {deps.name} ({deps.target_type}) ===" | tee "$LOG_FILE"
echo "时间: $(date)" | tee -a "$LOG_FILE"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')" | tee -a "$LOG_FILE"
echo "Python: $PY_BIN" | tee -a "$LOG_FILE"
echo "AQH_MAX_PARALLEL: ${{AQH_MAX_PARALLEL:-auto}}" | tee -a "$LOG_FILE"
echo "AQH_DYNAMIC_WORKERS: ${{AQH_DYNAMIC_WORKERS:-0}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_TOTAL_GB: ${{AQH_MEMORY_TOTAL_GB:-auto}}" | tee -a "$LOG_FILE"
echo "AQH_FACTOR_MEMORY_GB: ${{AQH_FACTOR_MEMORY_GB:-5}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_RESERVE_GB: ${{AQH_MEMORY_RESERVE_GB:-2}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_SAFETY: ${{AQH_MEMORY_SAFETY:-1}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_RESERVE_STEP_GB: ${{AQH_MEMORY_RESERVE_STEP_GB:-1}}" | tee -a "$LOG_FILE"
echo "" | tee -a "$LOG_FILE"

run_python() {{
    "$PY_BIN" "$@"
}}

{{ run_python {entry_cmd}; }} 2>&1 | tee -a "$LOG_FILE"

echo "" | tee -a "$LOG_FILE"
echo "=== 执行完成: $(date) ===" | tee -a "$LOG_FILE"

# 收集结果
"""
    for rd in result_dirs:
        script += f"""\
if [ -d "$CODE_DIR/{rd}" ]; then
    echo "收集: {rd} ..."
    cp -a "$CODE_DIR/{rd}/." "$RESULTS_DIR/"
fi
"""
    script += f"""
echo ""
echo "结果已保存到: $RESULTS_DIR"
if [ -d "/root/autodl-fs" ]; then
    echo "文件存储备份: $FS_BACKUP"
fi
ls -lh "$RESULTS_DIR/"
"""
    (deploy_dir / "run.sh").write_text(script)
    os.chmod(deploy_dir / "run.sh", 0o755)


def pack(
    name: str,
    include_cache: bool = False,
    *,
    score_raw_only: bool = False,
    backtest_universe: str | None = None,
    extra_data_paths: list[str] | None = None,
    skip_temp_matrix_preflight: bool = False,
    skip_existing_scores: bool = False,
    factor_list: str | None = None,
    factor_list_file: str | None = None,
):
    """打包因子/策略代码和数据。"""
    deps = analyze(
        name,
        score_raw_only=score_raw_only,
        backtest_universe=backtest_universe,
        extra_data_paths=extra_data_paths,
        skip_temp_matrix_preflight=skip_temp_matrix_preflight,
        skip_existing_scores=skip_existing_scores,
        factor_list=factor_list,
        factor_list_file=factor_list_file,
    )

    info = find_target_dir(name)
    if info is None:
        raise FileNotFoundError(f"目标目录未找到: {name}")
    deploy_dir = info.target_dir / "cloud_deploy"
    if deploy_dir.exists():
        shutil.rmtree(deploy_dir)
    deploy_dir.mkdir(parents=True)

    print(f"\n=== 打包 {deps.target_type}: {name} ===\n")

    # 1. 打包代码
    print("[1/5] 收集代码文件...")
    code_files = _collect_code_files(deps)
    code_tar = deploy_dir / "code.tar.gz"
    with tarfile.open(code_tar, "w:gz") as tar:
        for f in code_files:
            arcname = str(f.relative_to(ROOT))
            tar.add(str(f), arcname=arcname)
    code_size = code_tar.stat().st_size / (1024 * 1024)
    print(f"  代码包: {code_size:.1f} MB ({len(code_files)} 文件)")

    # 2. 组织数据 (matrix/temp_matrix/raw 文件符号链接)
    print("[2/5] 组织数据目录...")
    data_root = deploy_dir / "data"
    for layer in sorted({dep.get("layer", "matrix") for dep in deps.matrix_deps} | set(DATA_LAYER_DIRS)):
        (data_root / layer).mkdir(parents=True, exist_ok=True)

    linked_data = []
    for dep in deps.matrix_deps:
        if not dep["exists"]:
            print(f"  [WARN] 数据依赖不存在: {dep['name']}")
            continue
        layer = dep.get("layer", "matrix")
        data_dir = data_root / layer
        src = ROOT / dep["path"]
        if layer == RAW_DATA_LAYER:
            dst = data_dir / (dep.get("relative_path") or dep["name"])
        else:
            dst = data_dir / f"{dep['name']}.parquet"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        dst.symlink_to(src)
        linked_data.append(dep)
        # 同时链接 .md 元数据
        md_src = src.with_suffix(".md")
        if md_src.exists():
            md_dst = data_dir / f"{dep['name']}.md"
            if md_dst.exists() or md_dst.is_symlink():
                md_dst.unlink()
            md_dst.symlink_to(md_src)
        print(f"  链接: {layer}/{dep['name']} ({dep['size_mb']:.0f} MB)")

    # 3. 可选: 预计算缓存
    if include_cache and deps.cache_dir:
        print("[2.5/5] 链接预计算缓存...")
        cache_src = ROOT / deps.cache_dir
        cache_dst = deploy_dir / "data" / "target_cache"
        cache_dst.parent.mkdir(parents=True, exist_ok=True)
        if cache_dst.exists() or cache_dst.is_symlink():
            if cache_dst.is_symlink():
                cache_dst.unlink()
            else:
                shutil.rmtree(cache_dst)
        cache_dst.symlink_to(cache_src)
        print(f"  缓存: {deps.cache_dir} ({deps.cache_size_mb:.0f} MB)")

    # 4. 生成远端脚本
    print("[3/5] 生成远端脚本...")
    _create_remote_settings(deploy_dir)
    _create_setup_script(deps, deploy_dir)
    _create_run_script(deps, deploy_dir)

    # 5. 生成清单
    print("[4/5] 生成清单...")
    data_layers: dict[str, int] = {}
    for dep in linked_data:
        layer = dep.get("layer", "matrix")
        data_layers[layer] = data_layers.get(layer, 0) + 1
    manifest = {
        "target": name,
        "target_type": deps.target_type,
        "packed_at": datetime.now().isoformat(),
        "deps": asdict(deps),
        "code_files": len(code_files),
        "code_size_mb": round(code_size, 1),
        "data_linked": [d["path"] for d in linked_data],
        "data_layers": data_layers,
        "include_cache": include_cache,
    }
    (deploy_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False)
    )

    print(f"[5/5] 打包完成!\n")
    print(f"  部署包位置: {deploy_dir.relative_to(ROOT)}")
    print(f"  代码包: code.tar.gz ({code_size:.1f} MB)")
    layer_text = ", ".join(f"{layer}={count}" for layer, count in sorted(data_layers.items())) or "无"
    print(f"  数据依赖: {len(linked_data)} 个 ({layer_text}), 总计 {deps.total_data_mb:.0f} MB")
    if include_cache:
        print(f"  预计算缓存: {deps.cache_size_mb:.0f} MB")
    print(f"\n  下一步: sync.py deploy --target {name}")

    return deploy_dir


# ── 分析报告 ──────────────────────────────────────────────────────────


def print_analysis(deps: TargetDeps):
    """打印分析报告。"""
    print(f"\n{'='*60}")
    print(f"依赖分析: {deps.name} ({deps.target_type})")
    print(f"{'='*60}\n")

    print(f"目标目录: {deps.target_dir}")
    print(f"用户: {deps.user}")
    print(f"入口命令: {deps.entry_cmd or '未检测到'}")
    if deps.runner_script:
        print(f"Runner 脚本: {deps.runner_script}")
    if deps.round_dir:
        print(f"输出轮次: {deps.round_dir}")
    if deps.run_overrides:
        active_overrides = {k: v for k, v in deps.run_overrides.items() if v}
        if active_overrides:
            print(f"运行覆盖: {active_overrides}")

    print(f"\n--- GPU 包 ---")
    if deps.gpu_packages:
        for pkg in deps.gpu_packages:
            print(f"  {pkg}")
    else:
        print("  无 (⚠️ Phase 0 检查: 可能不需要 GPU)")

    print(f"\n--- 数据依赖 ---")
    for dep in deps.matrix_deps:
        marker = "✓" if dep["exists"] else "✗"
        layer = dep.get("layer", "matrix")
        sources = ",".join(dep.get("sources", []))
        meta = "" if dep.get("metadata_exists", False) else " [WARN: 缺 .md]"
        print(f"  {marker} {layer}/{dep['name']} ({dep['size_mb']:.0f} MB, window={dep.get('window', 1)}, {sources}){meta}")
    print(f"  总计: {deps.total_data_mb:.0f} MB")

    if deps.data_warnings:
        print(f"\n--- 数据依赖警告 ---")
        for warning in deps.data_warnings[:80]:
            print(f"  [WARN] {warning}")
        if len(deps.data_warnings) > 80:
            print(f"  ... 还有 {len(deps.data_warnings) - 80} 条")

    if deps.cache_dir:
        print(f"\n--- 预计算缓存 ---")
        print(f"  {deps.cache_dir} ({deps.cache_size_mb:.0f} MB)")

    if deps.spec_path:
        print(f"\n--- SPEC ---")
        print(f"  {deps.spec_path}")

    print()


# ── CLI ───────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="云GPU部署打包工具 (因子/策略通用)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_analyze = sub.add_parser("analyze", help="分析目标依赖")
    p_analyze.add_argument("target", help="因子/策略名称 (目录名)")
    p_analyze.add_argument("--score-raw-only", action="store_true",
                           help="factor score 只保留原始 calc 输出，跳过全部 post_processing")
    p_analyze.add_argument("--backtest-universe",
                           help="临时覆盖 run_backtest.py --backtest-universe")
    p_analyze.add_argument(
        "--extra-data-path",
        action="append",
        default=[],
        help="额外同步的数据文件路径，可指向 .data/raw、.data/matrix 或 .data/temp_matrix 下文件；可重复",
    )
    p_analyze.add_argument(
        "--skip-temp-matrix-preflight",
        action="store_true",
        help="远端 run_factor.py 跳过 build_temp_matrices.py 水位检查和重建，只消费已同步 temp_matrix",
    )
    p_analyze.add_argument(
        "--skip-existing-scores",
        action="store_true",
        help="远端 run_factor.py 跳过已存在 score.parquet 的因子，用于云端中断后续跑",
    )
    p_analyze.add_argument(
        "--factor-list",
        help="逗号分隔的 factor_code 精确名单；仅打包/运行该分组",
    )
    p_analyze.add_argument(
        "--factor-list-file",
        help="factor_code 文本名单文件，每行一个；仅打包/运行该分组",
    )

    p_pack = sub.add_parser("pack", help="打包目标")
    p_pack.add_argument("target", help="因子/策略名称 (目录名)")
    p_pack.add_argument("--include-cache", action="store_true",
                        help="包含预计算缓存")
    p_pack.add_argument("--score-raw-only", action="store_true",
                        help="factor score 只保留原始 calc 输出，跳过全部 post_processing")
    p_pack.add_argument("--backtest-universe",
                        help="临时覆盖 run_backtest.py --backtest-universe")
    p_pack.add_argument(
        "--extra-data-path",
        action="append",
        default=[],
        help="额外同步的数据文件路径，可指向 .data/raw、.data/matrix 或 .data/temp_matrix 下文件；可重复",
    )
    p_pack.add_argument(
        "--skip-temp-matrix-preflight",
        action="store_true",
        help="远端 run_factor.py 跳过 build_temp_matrices.py 水位检查和重建，只消费已同步 temp_matrix",
    )
    p_pack.add_argument(
        "--skip-existing-scores",
        action="store_true",
        help="远端 run_factor.py 跳过已存在 score.parquet 的因子，用于云端中断后续跑",
    )
    p_pack.add_argument(
        "--factor-list",
        help="逗号分隔的 factor_code 精确名单；仅打包/运行该分组",
    )
    p_pack.add_argument(
        "--factor-list-file",
        help="factor_code 文本名单文件，每行一个；仅打包/运行该分组",
    )

    args = parser.parse_args()

    if args.command == "analyze":
        deps = analyze(
            args.target,
            score_raw_only=args.score_raw_only,
            backtest_universe=args.backtest_universe,
            extra_data_paths=args.extra_data_path,
            skip_temp_matrix_preflight=args.skip_temp_matrix_preflight,
            skip_existing_scores=args.skip_existing_scores,
            factor_list=args.factor_list,
            factor_list_file=args.factor_list_file,
        )
        print_analysis(deps)
    elif args.command == "pack":
        pack(
            args.target,
            include_cache=args.include_cache,
            score_raw_only=args.score_raw_only,
            backtest_universe=args.backtest_universe,
            extra_data_paths=args.extra_data_path,
            skip_temp_matrix_preflight=args.skip_temp_matrix_preflight,
            skip_existing_scores=args.skip_existing_scores,
            factor_list=args.factor_list,
            factor_list_file=args.factor_list_file,
        )


if __name__ == "__main__":
    main()
