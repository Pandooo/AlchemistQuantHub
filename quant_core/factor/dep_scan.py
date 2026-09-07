"""dep_scan — research 目录数据依赖发现 (matrix / raw)

三层递进扫描, 但**两种归属**: 前两层进部署载荷, 第三层只作咨询。

| # | 层 | 来源 | 归属 |
|---|----|------|------|
| 1 | AST 扫描 | ``Dependency("name", ...)`` / ``get_matrix("name")`` 调用、已知源前缀字符串常量启发、regex 兜底 | **载荷** |
| 2 | 因子类动态加载 | ``load_factor_classes`` 读 dependencies/masks/post_processing (覆盖 ``type()`` 动态注册的因子类, AST 看不到) | **载荷** |
| 3 | SPEC.md | 反引号包裹的 matrix 名提取 (含 ``a_{x,y}`` 花括号集合展开) | **咨询** |

★ **SPEC 源为什么只作咨询** (2026-09-04): SPEC §5 数据合约表是**跨历史文档** ——
既含已退役 matrix, 也含明确标注"中间层, 不直接消费"的溯源层。把它当部署清单会让
每次上传翻倍: us_abcm_research 实测载荷 **24 个 / 9.66 GB**, 并入 SPEC 后
**67 个 / 30.44 GB**; 而 featurize 单流实测 4.9 MB/s —— 多传的 20.8 GB 约合
**72 分钟**纯上传。因此 SPEC 候选**不进载荷**, 只产出两个方向的告警:

- ``spec_only`` — SPEC 声明但代码未读取 (咨询性, 多为退役/溯源层)
- ``code_only`` — 代码读取但 SPEC 未声明 (**真正该拦的合约漂移**)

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
from dataclasses import dataclass, field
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

# ── 依赖来源分类 (载荷 payload / 咨询 advisory) ────────────────────────────
# 部署载荷只认两类来源: 代码真的会读 (CODE_SOURCES) + 运维手工补充
# ("manual" / "extra_data_path")。SPEC 是跨历史文档, 单独归入咨询集, 见模块 docstring。
# CODE_SOURCES 另用于 code_only 漂移判定 —— 手工补充不是"代码读取", 不算漂移。
SPEC_SOURCE = "spec"
CODE_SOURCES = frozenset({
    "ast",
    "regex",
    "ast.string_constant",
    "factor_class.dependencies",
    "factor_class.masks",
    "factor_class.post_processing",
})
# 单个花括号 token 的展开上限 (防病态写法把候选集炸开)
MAX_BRACE_EXPANSION = 64

# SPEC §5 数据合约表用 `a_b_{x,y,z}` 表示一组同轴 matrix, 例如
# `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}`。旧正则的字符类不含
# `{ , }`, 命中不了整行 —— **不是漏一个候选, 是该行一个都提不出来**。
# 2026-09-03 实测: us_abcm_research 真实被消费的
# `fmp_us_security_static_{listed_date,delisted_date}` 因此不在依赖集里。
# 组内允许空白: SPEC 里有跨行写法 (`gild_us_eq_stock_{a, b,\n  c}`)。
#
# ★ 提取放宽 + 展开收紧, 而不是把语法全塞进正则: 组内写成 `[^{}`]*` 让每个量词的
#   下一个字符都是互斥的字面量, 匹配失败时**线性**回溯。曾用
#   `` `([a-z](?:[a-z0-9_]+|<group>)*)` `` 表达同一语法, 但 `(?:[a-z0-9_]+)*` 是
#   嵌套量词 —— 在 219 KB 的 SPEC.md 上灾难性回溯, 单次 finditer 跑 5 分钟不返回。
#   组内容的合法性交给 expand_brace_names 的 _MATRIX_NAME_RE 形状过滤。
_SPEC_NAME_RE = re.compile(r"`([a-z][a-z0-9_]*(?:\{[^{}`]*\}[a-z0-9_]*)*)`")
_BRACE_GROUP_RE = re.compile(r"\{([^{}]*)\}")
# 展开后每个名字仍须长得像 matrix 名 (至少两段, 全小写)
_MATRIX_NAME_RE = re.compile(r"[a-z][a-z0-9_]+_[a-z0-9_]+")


def expand_brace_names(token: str, *, limit: int = MAX_BRACE_EXPANSION) -> list[str]:
    """展开 ``a_{x,y}_b`` 花括号集合写法为具体 matrix 名。

    - 多个花括号组取笛卡尔积: ``a_{x,y}_{1,2}`` → 4 个名字
    - 组内空白 (含换行) 自动 strip
    - 无花括号时原样返回单元素列表
    - 展开数超过 ``limit`` 或含空 alternative 时返回 ``[]`` (病态写法, 不猜)
    - 展开结果按 matrix 名形状过滤 (``[a-z][a-z0-9_]+_[a-z0-9_]+``)
    """
    results = [token]
    while _BRACE_GROUP_RE.search(results[0]):
        expanded: list[str] = []
        for item in results:
            hit = _BRACE_GROUP_RE.search(item)
            if not hit:
                expanded.append(item)
                continue
            for alt in (a.strip() for a in hit.group(1).split(",")):
                if not alt:
                    return []
                expanded.append(item[: hit.start()] + alt + item[hit.end():])
        if not expanded or len(expanded) > limit:
            return []
        results = expanded
    return [r for r in results if _MATRIX_NAME_RE.fullmatch(r)]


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
    """SPEC.md 反引号 matrix 名提取 (含 ``a_{x,y}`` 花括号集合展开)。

    ★ **咨询性来源**: 结果不进部署载荷 (见模块 docstring), 只供
    ``scan_research_deps_detailed`` 做两个方向的合约漂移比对。因此这里**宁多勿少**
    —— 已退役 / 中间层 matrix 也照收, 由归属层负责不让它们进载荷。
    """
    candidates: dict[str, dict] = {}
    if not spec_path or not spec_path.exists():
        return candidates
    text = spec_path.read_text(encoding="utf-8")
    for m in _SPEC_NAME_RE.finditer(text):
        for name in expand_brace_names(m.group(1)):
            if name.startswith("manual_accept_"):
                continue
            add_dep_candidate(candidates, name, source=SPEC_SOURCE)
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
    candidates: dict[str, dict], *, root: Path | None = None, warn_missing: bool = True
) -> tuple[list[dict], list[str]]:
    """候选名 → 物理文件解析 (含 glob pattern), 返回 (deps, warnings)。

    ``warn_missing=False`` 时不产生 "未找到数据依赖文件" 警告 —— 用于 SPEC 咨询集
    (跨历史文档必然含已退役 matrix, 报缺失是噪音, 计数由调用方单独持有)。
    """
    deps, warnings, _ = _resolve_candidates(candidates, root=root, warn_missing=warn_missing)
    return deps, warnings


def _resolve_candidates(
    candidates: dict[str, dict], *, root: Path | None = None, warn_missing: bool = True
) -> tuple[list[dict], list[str], list[str]]:
    """resolve_data_deps 的实现体, 额外返回未解析到文件的候选名。"""
    root = root or REPO_ROOT
    layer_dirs = data_layer_dirs(root)
    resolved: dict[tuple[str, str], dict] = {}
    warnings: list[str] = []
    unresolved: list[str] = []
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
            unresolved.append(name)
            sources = item.get("sources", set()) or {"unknown"}
            if warn_missing and (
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
    ordered = sorted(output, key=lambda d: (-d["size_mb"], d["layer"], d["name"]))
    return ordered, warnings, unresolved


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


@dataclass
class ResearchDepScan:
    """一次 research 依赖扫描的完整结果 — 载荷集与 SPEC 咨询集分离。

    Attributes:
        payload: **部署载荷** — factor_class.dependencies + AST 实际读取 +
            手工补充 (extra_names / extra_paths)。云打包 / handoff 只传这一集。
        advisory: **SPEC 咨询集** — SPEC 声明且物理存在的 matrix, 供人审, 不打包。
        spec_only: SPEC 声明且文件存在、但代码未读取 (多为退役 / 溯源中间层)。
        code_only: 代码读取但 SPEC 未声明 —— **真正该拦的合约漂移**。
        spec_unresolved: SPEC 声明但物理不存在 (跨历史文档的正常残留, 只计数)。
        warnings: 汇总告警 (因子类加载失败 / 载荷缺文件 / 两向漂移)。
    """

    payload: list[dict] = field(default_factory=list)
    advisory: list[dict] = field(default_factory=list)
    spec_only: list[str] = field(default_factory=list)
    code_only: list[str] = field(default_factory=list)
    spec_unresolved: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def payload_mb(self) -> float:
        return round(sum(float(d.get("size_mb", 0) or 0) for d in self.payload), 1)

    @property
    def advisory_mb(self) -> float:
        return round(sum(float(d.get("size_mb", 0) or 0) for d in self.advisory), 1)


def scan_research_deps_detailed(
    target_dir: Path,
    *,
    spec_path: Path | None = None,
    extra_names: tuple[str, ...] | list[str] = (),
    extra_paths: tuple[str, ...] | list[str] = (),
    root: Path | None = None,
) -> ResearchDepScan:
    """一站式入口 (完整结果): 三层扫描 → 按归属分流 → 解析 → 去重 → 漂移比对。

    载荷由 ``factor_class.dependencies`` + AST 实际读取驱动; SPEC 只作咨询,
    产出 ``spec_only`` / ``code_only`` 两个方向的告警。理由见模块 docstring。

    Args:
        target_dir: research 目录 (factor/<author>/<name> 或 strategy/<author>/<cat>/<name>)
        spec_path: SPEC.md 路径, 默认 target_dir/SPEC.md
        extra_names: 手工补充的 matrix 名 (进载荷; 未解析到文件时必警告)
        extra_paths: 手工补充的数据路径 (进载荷; matrix/raw)
        root: 项目根, 默认 REPO_ROOT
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

    # ── 载荷集: 代码真的会读 + 运维手工补充 (SPEC 不参与) ──
    payload_candidates = merge_dep_candidates(
        ast_candidates, class_candidates, manual_candidates
    )
    payload, missing_warnings, _ = _resolve_candidates(payload_candidates, root=root)
    extra_deps, extra_warnings = resolve_extra_data_paths(list(extra_paths), root=root)
    payload = dedupe_data_deps(payload + extra_deps)

    # ── 咨询集: SPEC 声明 (缺文件不告警, 单独计数) ──
    advisory, _, spec_raw_unresolved = _resolve_candidates(
        spec_candidates, root=root, warn_missing=False
    )
    advisory = dedupe_data_deps(advisory)
    # SPEC 正文里的反引号大量包着散字段名 / 超参 / 术语 (ann_date、alpha_pred、
    # batch_size_dates…)。这些从来不是 matrix, 计进"已退役"会把数字撑成噪音
    # (us_abcm 实测 305 个未解析里 259 个是这种)。按已知数据源前缀收窄到 46 个
    # 真·退役 matrix —— 与 resolve_data_deps 判"缺失值不值得警告"同一套谓词。
    spec_unresolved = [
        name for name in spec_raw_unresolved
        if name.startswith(MISSING_WARN_PREFIXES)
    ]

    # ── 两向漂移比对 (只在 matrix 层做; raw 额外路径无 SPEC 对应物) ──
    payload_names = {d["name"] for d in payload if d.get("layer", "matrix") == "matrix"}
    code_names = {
        d["name"]
        for d in payload
        if d.get("layer", "matrix") == "matrix"
        and CODE_SOURCES.intersection(d.get("sources") or ())
    }
    spec_names = set(spec_candidates)
    spec_only = sorted({d["name"] for d in advisory} - payload_names)
    code_only = sorted(code_names - spec_names)

    warnings = list(class_warnings) + list(missing_warnings) + list(extra_warnings)
    if spec_only:
        preview = ", ".join(spec_only[:8]) + (" …" if len(spec_only) > 8 else "")
        warnings.append(
            f"SPEC 声明但代码未读取 (咨询, 不进载荷): {len(spec_only)} 个 — {preview}"
        )
    for name in code_only:
        warnings.append(f"合约漂移: 代码读取但 SPEC 未声明: {name}")

    return ResearchDepScan(
        payload=payload,
        advisory=advisory,
        spec_only=spec_only,
        code_only=code_only,
        spec_unresolved=sorted(spec_unresolved),
        warnings=warnings,
    )


def scan_research_deps(
    target_dir: Path,
    *,
    spec_path: Path | None = None,
    extra_names: tuple[str, ...] | list[str] = (),
    extra_paths: tuple[str, ...] | list[str] = (),
    root: Path | None = None,
) -> tuple[list[dict], list[str]]:
    """一站式入口 (兼容签名): 返回 ``(部署载荷, warnings)``。

    ★ 2026-09-04 起返回的 deps **只含载荷集** —— SPEC-only 候选不再混进来
    (理由见模块 docstring)。需要 SPEC 咨询集与两向漂移清单时改调
    ``scan_research_deps_detailed()``。
    """
    scan = scan_research_deps_detailed(
        target_dir,
        spec_path=spec_path,
        extra_names=extra_names,
        extra_paths=extra_paths,
        root=root,
    )
    return scan.payload, scan.warnings
