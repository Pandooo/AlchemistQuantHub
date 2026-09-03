"""dep_scan — research 目录数据依赖发现 (matrix / raw)

三层递进扫描 + 解析, pack 与 runner 看到同一批依赖声明:

1. AST 扫描        — ``Dependency("name", ...)`` / ``get_matrix("name")`` 调用、
                     已知源前缀字符串常量启发、regex 兜底
2. 因子类动态加载   — ``load_factor_classes`` 读 dependencies/masks/post_processing
                     (覆盖 ``type()`` 动态注册的因子类, AST 看不到)
3. SPEC.md 兜底    — 反引号包裹的 matrix 名提取 (声明了但代码未直接引用)

DepCandidate (dict) 字段:
    name / layer ("matrix"|"raw") / path / metadata_path /
    size_mb / exists / metadata_exists / window / sources (溯源) / patterns

下沉自 agent/skills/compute/{autodl,featurize}/scripts/pack.py (handoff 设计
agent/skills/handoff/DESIGN.md §7), 三处共用: featurize / autodl 云打包 +
handoff 研究交付。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from quant_core.runtime.paths import REPO_ROOT

# 字符串常量启发式识别的已知数据源前缀
# 与 .data/matrix 实际存在的源前缀对齐 (2026-09-03 实测 741 个 matrix 的分布:
# remote 264 / ricequant 142 / gild 68 / fmp 61 / temp 50 / wind 44 / gogoal 29 /
# whf 28 / manual 22 / mamba 22 / mac 9 / mkt 2)。**缺前缀的后果是静默丢依赖** ——
# `fmp_` 此前不在表内, 导致美股 research 的 matrix 既不被 AST 字面量识别, 解析失败时
# 也不告警, data-align 同步空而无任何提示。
KNOWN_SOURCE_PREFIXES = (
    "ricequant_", "wind_", "gild_", "gogoal_", "temp_",
    "fmp_", "remote_", "whf_", "mamba_", "mac_", "mkt_",
)
# 未解析到文件时值得警告的前缀 (其余多为 SPEC 兜底扫出的伪候选, 静默跳过)
MISSING_WARN_PREFIXES = KNOWN_SOURCE_PREFIXES + ("manual_",)


def data_layer_dirs(root: Path | None = None) -> dict[str, Path]:
    root = root or REPO_ROOT
    return {
        "matrix": root / ".data" / "matrix",
    }


def _file_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / (1024 * 1024)
    return path.stat().st_size / (1024 * 1024)


def add_dep_candidate(
    candidates: dict[str, dict],
    name: str,
    *,
    window: int = 1,
    source: str,
) -> None:
    if not name:
        return
    item = candidates.setdefault(
        name,
        {"name": name, "window": 0, "sources": set()},
    )
    item["window"] = max(int(item.get("window") or 0), int(window or 1))
    item["sources"].add(source)


def scan_ast_matrix_dep_candidates(
    target_dir: Path, *, root: Path | None = None
) -> dict[str, dict]:
    """扫描目标 .py 文件中的数据依赖候选。

    从以下模式提取 matrix 名:
    - Dependency("matrix_name", ...) — BaseFactor 声明
    - get_matrix("matrix_name") — MatrixAdapter 调用
    - 已知源前缀字符串常量 (须在 matrix 层物理存在)
    """
    layer_dirs = data_layer_dirs(root)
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
                    and any(value.startswith(prefix) for prefix in KNOWN_SOURCE_PREFIXES)
                    # matrix 自 2026-07-07 改为目录式单日存储; 只查扁平 <name>.parquet
                    # 会让本分支对全部 matrix 判 False (整条 string_constant 路径变死代码)。
                    and any(
                        (layer_dir / f"{value}.parquet").exists()
                        or (layer_dir / value).is_dir()
                        for layer_dir in layer_dirs.values()
                    )
                ):
                    add_dep_candidate(candidates, value, source="ast.string_constant")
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
                    add_dep_candidate(candidates, arg.value, source="ast")

        for m in re.finditer(r'get_matrix\s*\(\s*["\']([^"\']+)["\']', text):
            add_dep_candidate(candidates, m.group(1), source="regex")

    return candidates


def find_research_factor_py(target_dir: Path) -> Path | None:
    """research 目录内 factor.py 的标准定位 (exploration/ 优先)。"""
    for candidate in (
        target_dir / "exploration" / "factor.py",
        target_dir / "factor.py",
    ):
        if candidate.exists():
            return candidate
    return None


def scan_factor_class_dep_candidates(
    factor_py: Path, *, root: Path | None = None
) -> tuple[dict[str, dict], list[str]]:
    """通过 BaseFactor 加载入口抽取运行时动态 dependencies/masks/post_processing。

    legacy_single_factors_daily 等项目会用 type(...) 动态注册大量因子类, AST 扫描看不到
    _dependencies_for() 的结果。这里复用 quant_core 的标准加载入口, 保证 pack 与 runner
    看到的是同一批类声明。
    """
    root = root or REPO_ROOT
    candidates: dict[str, dict] = {}
    warnings: list[str] = []
    if not factor_py or not factor_py.exists():
        return candidates, warnings

    try:
        from quant_core.factor.factor_class_registry import load_factor_classes
    except Exception as exc:
        warnings.append(f"无法导入 load_factor_classes: {type(exc).__name__}: {exc}")
        return candidates, warnings

    try:
        classes = load_factor_classes(factor_py)
    except Exception as exc:
        try:
            rel = factor_py.relative_to(root)
        except ValueError:
            rel = factor_py
        warnings.append(
            f"load_factor_classes 失败: {rel}: {type(exc).__name__}: {exc}"
        )
        return candidates, warnings

    for cls in classes:
        for dep in getattr(cls, "dependencies", ()) or ():
            field = getattr(dep, "field", None)
            if field is None:
                field = str(dep)
            add_dep_candidate(
                candidates,
                str(field),
                window=int(getattr(dep, "window", 1) or 1),
                source="factor_class.dependencies",
            )
        for mask in getattr(cls, "masks", ()) or ():
            field = getattr(mask, "field", None)
            if field:
                add_dep_candidate(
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
                    add_dep_candidate(
                        candidates,
                        str(field),
                        window=1,
                        source="factor_class.post_processing",
                    )

    return candidates, warnings


def scan_spec_dep_candidates(spec_path: Path) -> dict[str, dict]:
    candidates: dict[str, dict] = {}
    if not spec_path or not spec_path.exists():
        return candidates
    text = spec_path.read_text(encoding="utf-8")
    for m in re.finditer(r'`([a-z][a-z0-9_]+_[a-z0-9_]+)`', text):
        name = m.group(1)
        if name.startswith("manual_accept_"):
            continue
        add_dep_candidate(candidates, name, source="spec")
    return candidates


def merge_dep_candidates(*items: dict[str, dict]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for candidates in items:
        for name, item in candidates.items():
            for source in item.get("sources", set()) or {"unknown"}:
                add_dep_candidate(
                    merged,
                    name,
                    window=int(item.get("window", 1) or 1),
                    source=str(source),
                )
    return merged


def resolve_data_deps(
    candidates: dict[str, dict], *, root: Path | None = None
) -> tuple[list[dict], list[str]]:
    """候选名 → 物理文件解析 (含 glob pattern), 返回 (deps, warnings)。"""
    root = root or REPO_ROOT
    layer_dirs = data_layer_dirs(root)
    resolved: dict[tuple[str, str], dict] = {}
    warnings: list[str] = []
    for name, item in sorted(candidates.items()):
        matched = False
        has_glob = any(ch in name for ch in "*?[")
        for layer, layer_dir in layer_dirs.items():
            # ★ matrix 自 2026-07-07 改为**目录式单日存储** (`<name>/` 内含年块与热年
            #   日文件), 单文件 `<name>.parquet` 已不再产生 —— 2026-09-03 实测 741 个
            #   matrix 全是目录式、单文件式 0 个。只找 `<name>.parquet` 会导致
            #   resolve_data_deps 恒返回空, 任何 research 的 data-align 都同步不到数据。
            #   两种形态都要认: 目录优先 (现行), 单文件保留 (历史产物兼容)。
            if has_glob:
                paths = sorted(layer_dir.glob(f"{name}.parquet"))
                paths += [p for p in sorted(layer_dir.glob(name)) if p.is_dir()]
            else:
                paths = [layer_dir / name, layer_dir / f"{name}.parquet"]
            seen_targets: set[Path] = set()
            for parquet in paths:
                if not parquet.exists() or parquet in seen_targets:
                    continue
                seen_targets.add(parquet)
                matched = True
                # 目录式: `foo` → stem `foo`, 元数据 `foo.md`; 单文件式: `foo.parquet`
                # → stem `foo`, 元数据同为 `foo.md`。matrix 名不含点, 两者一致。
                actual_name = parquet.stem
                key = (layer, actual_name)
                dep = resolved.setdefault(
                    key,
                    {
                        "name": actual_name,
                        "layer": layer,
                        "path": str(parquet.relative_to(root)),
                        "metadata_path": str(parquet.with_suffix(".md").relative_to(root)),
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
        if not matched:
            sources = item.get("sources", set()) or {"unknown"}
            if (
                any(name.startswith(prefix) for prefix in MISSING_WARN_PREFIXES)
                or "manual" in sources
            ):
                warnings.append(
                    f"未找到数据依赖文件: {name} (sources={','.join(sorted(sources))})"
                )

    output: list[dict] = []
    for dep in resolved.values():
        dep["sources"] = sorted(dep["sources"])
        dep["patterns"] = sorted(dep["patterns"])
        output.append(dep)
    return sorted(output, key=lambda d: (-d["size_mb"], d["layer"], d["name"])), warnings


def resolve_extra_data_paths(
    paths: list[str] | None, *, root: Path | None = None
) -> tuple[list[dict], list[str]]:
    """手工声明的额外数据路径 (matrix / raw) → DepCandidate。"""
    root = root or REPO_ROOT
    layer_dirs = data_layer_dirs(root)
    raw_dir = root / ".data" / "raw"
    deps: list[dict] = []
    warnings: list[str] = []
    seen: set[tuple[str, str]] = set()
    for raw_value in paths or []:
        value = raw_value.strip()
        if not value:
            continue
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = root / path
        path = path.resolve()
        if not path.exists():
            warnings.append(f"额外数据路径不存在: {value}")
            continue

        layer: str | None = None
        relative_path = ""
        metadata_path: str | None = None
        metadata_exists = True
        name = path.name
        if path.is_relative_to(layer_dirs["matrix"]):
            layer = "matrix"
            name = path.stem
            relative_path = str(path.relative_to(root))
            metadata = path.with_suffix(".md")
            metadata_path = str(metadata.relative_to(root))
            metadata_exists = metadata.exists()
        elif path.is_relative_to(raw_dir):
            layer = "raw"
            name = str(path.relative_to(raw_dir))
            relative_path = str(path.relative_to(raw_dir))
        else:
            warnings.append(f"额外数据路径不在 .data/matrix 或 .data/raw 下: {value}")
            continue

        key = (layer, relative_path or name)
        if key in seen:
            continue
        seen.add(key)
        deps.append({
            "name": name,
            "layer": layer,
            "path": str(path.relative_to(root)),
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


def dedupe_data_deps(deps: list[dict]) -> list[dict]:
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


def scan_research_deps(
    target_dir: Path,
    *,
    spec_path: Path | None = None,
    extra_names: tuple[str, ...] | list[str] = (),
    extra_paths: tuple[str, ...] | list[str] = (),
    root: Path | None = None,
) -> tuple[list[dict], list[str]]:
    """一站式入口: 三层扫描 → 合并 → 解析 → 去重。

    Args:
        target_dir: research 目录 (factor/<author>/<name> 或 strategy/<author>/<cat>/<name>)
        spec_path: SPEC.md 路径, 默认 target_dir/SPEC.md
        extra_names: 手工补充的 matrix 名 (未解析到文件时必警告)
        extra_paths: 手工补充的数据路径 (matrix/raw)
        root: 项目根, 默认 REPO_ROOT

    Returns:
        (deps, warnings) — deps 为 DepCandidate dict 列表, 按 size_mb 降序
    """
    root = root or REPO_ROOT
    ast_candidates = scan_ast_matrix_dep_candidates(target_dir, root=root)
    factor_py = find_research_factor_py(target_dir)
    class_candidates: dict[str, dict] = {}
    class_warnings: list[str] = []
    if factor_py:
        class_candidates, class_warnings = scan_factor_class_dep_candidates(factor_py, root=root)
    spec_candidates = scan_spec_dep_candidates(spec_path or target_dir / "SPEC.md")
    manual_candidates: dict[str, dict] = {}
    for name in extra_names:
        add_dep_candidate(manual_candidates, str(name).strip(), source="manual")

    merged = merge_dep_candidates(
        ast_candidates, class_candidates, spec_candidates, manual_candidates
    )
    deps, missing_warnings = resolve_data_deps(merged, root=root)
    extra_deps, extra_warnings = resolve_extra_data_paths(list(extra_paths), root=root)
    deps = dedupe_data_deps(deps + extra_deps)
    return deps, class_warnings + missing_warnings + extra_warnings
