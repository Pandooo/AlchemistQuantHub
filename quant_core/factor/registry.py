"""FactorRegistry — 因子注册器 + catalog 索引

扫描两条路径加载 Factor 类:
- standard: factor/standard/<category>/<name>/latest/factor.py (默认只取活跃版本)
- research: factor/research/<user>/<name>/exploration/factor.py
            或 factor/research/<user>/<name>/factor.py

接口:
- discover(): 扫盘建索引
- list_factors(): 返回 FactorEntry 列表
- get(factor_code, version=None, source=None): 取出 BaseFactor 子类
- load_from_path(path): 单文件动态加载
- rebuild_catalog(): 把 standard 索引刷到 factor/standard/catalog.yaml

P2: 文件 = 事实源, catalog.yaml = 派生 (扫描重建)。
P4: 跨模块只通过 standard 包 + matrix 引用, 不串内部。

核心能力: 动态 import factor.py + 按目录扫盘 + 双源 (research + standard) + catalog 重建。
默认语义: standard 活跃版本优先; 已入库的同名 research 因子被 standard 覆盖, 不进入默认注册表。
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import yaml

from quant_core.factor.base import BaseFactor


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STANDARD_ROOT = REPO_ROOT / "factor" / "standard"
DEFAULT_RESEARCH_ROOT = REPO_ROOT / "factor" / "research"


def _factor_cache_root() -> Path:
    """从 config/settings.yaml 读取 factor cache 根路径, 默认 .data/cache/factor."""
    settings_path = REPO_ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        factor_cache = cfg.get("paths", {}).get("cache", {}).get("factor")
        if factor_cache:
            return REPO_ROOT / factor_cache
    return REPO_ROOT / ".data" / "cache" / "factor"


def _infer_user_from_manifest(manifest: dict) -> str:
    source_path = manifest.get("source_path") or manifest.get("source_research_path") or ""
    parts = str(source_path).split("/")
    if "research" in parts:
        idx = parts.index("research")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return "system"


@dataclass(frozen=True)
class FactorEntry:
    """单个因子的索引条目。"""

    factor_code: str
    factor_name: str
    category: str
    version: str
    source: str  # "standard" / "research"
    user: str  # research 的 <user>; standard 用 author
    path: str  # factor.py 绝对路径
    origin: str = "matrix_derived"  # v2: research_replication / matrix_derived / self_built
    factor_cls: type[BaseFactor] = field(repr=False, default=None)  # type: ignore[assignment]

    def to_catalog_dict(self) -> dict:
        return {
            "factor_code": self.factor_code,
            "factor_name": self.factor_name,
            "category": self.category,
            "version": self.version,
            "source": self.source,
            "user": self.user,
            "path": self.path,
            "origin": self.origin,
        }

    @property
    def cache_dir(self) -> Path:
        """标准化后的 cache 路径 (.data/cache/factor/<category>/<factor_code_lower>/).

        ★ 由 FactorRunner data_loader 用于解析 Dependency("<factor_code>") 的存储位置.
        路径由 config/settings.yaml paths.cache.factor 配置, 默认 .data/cache/factor.

        路径计算策略:
        - category: standard entries 优先用 standard 目录的 cat (从 path 推断); research entries 用 cls.category
        - factor_code: lowercase 避免 macOS APFS case 冲突
        """
        path_parts = Path(self.path).parts
        cat = self.category  # fallback
        try:
            std_idx = path_parts.index("standard")
            if std_idx + 1 < len(path_parts):
                cat = path_parts[std_idx + 1]
        except ValueError:
            pass
        return _factor_cache_root() / cat / self.factor_code.lower()


def load_factor_module(file_path: str | Path) -> types.ModuleType:
    """按文件路径动态 import 因子模块 (不污染 sys.modules 全局命名)。"""
    path = Path(file_path).resolve()
    module_name = f"_factor_module_{path.stem}_{abs(hash(path))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load factor file: {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def load_factor_class(file_path: str | Path, *, class_name: str = "Factor") -> type[BaseFactor]:
    """从 factor.py 加载 Factor 子类 (默认 class 名 Factor)。"""
    module = load_factor_module(file_path)
    cls = getattr(module, class_name, None)
    if cls is None:
        raise ImportError(f"{file_path} 没有定义 {class_name} 类")
    if not isinstance(cls, type) or not issubclass(cls, BaseFactor):
        raise TypeError(f"{file_path}:{class_name} 必须是 BaseFactor 子类")
    return cls


def load_factor_classes(file_path: str | Path) -> list[type[BaseFactor]]:
    """★ 多因子模式入口: 从 factor.py 加载所有 BaseFactor 子类 (主类 Factor + 其他).

    Returns:
        list[type[BaseFactor]] 按 module 定义顺序; 主类 Factor 通常排首位.
        空列表 raise ImportError.

    Raises:
        ImportError: 模块未定义任何 BaseFactor 子类
        ValueError: 多个类的 factor_code 重复
    """
    module = load_factor_module(file_path)
    classes: list[type[BaseFactor]] = []
    for name, obj in vars(module).items():
        if not isinstance(obj, type):
            continue
        if obj is BaseFactor:
            continue
        if not issubclass(obj, BaseFactor):
            continue
        # 只取本模块定义的, 排除 import 进来的 BaseFactor 子类 (e.g. 从 quant_core 复用)
        if obj.__module__ != module.__name__:
            continue
        classes.append(obj)

    if not classes:
        raise ImportError(f"{file_path} 没有定义任何 BaseFactor 子类")

    # 主类 Factor 优先 (与单因子模式兼容)
    classes.sort(key=lambda c: (c.__name__ != "Factor", c.__name__))

    # 检 factor_code 全局唯一
    seen: dict[str, str] = {}
    for c in classes:
        code = c.factor_code
        if not code:
            raise ValueError(f"{file_path}:{c.__name__} 缺 factor_code")
        if code in seen:
            raise ValueError(
                f"{file_path} 内 factor_code 重复: {code} ({seen[code]} vs {c.__name__})"
            )
        seen[code] = c.__name__

    return classes


class FactorRegistry:
    """因子注册表 — 扫盘建索引, 按 code 取出 Factor 类。"""

    def __init__(
        self,
        standard_root: str | Path | None = None,
        research_root: str | Path | None = None,
        *,
        include_inactive_standard_versions: bool = False,
        include_shadowed_research: bool = False,
    ) -> None:
        self.standard_root = Path(standard_root) if standard_root else DEFAULT_STANDARD_ROOT
        self.research_root = Path(research_root) if research_root else DEFAULT_RESEARCH_ROOT
        self.include_inactive_standard_versions = include_inactive_standard_versions
        self.include_shadowed_research = include_shadowed_research
        self._entries: list[FactorEntry] = []
        self._discovered = False

    def discover(
        self,
        *,
        refresh: bool = False,
        strict: bool = False,
        include_inactive_standard_versions: bool | None = None,
        include_shadowed_research: bool | None = None,
    ) -> "FactorRegistry":
        """扫盘建索引; refresh=True 强重扫.

        ★ v2 全局命名校验: factor_code 跨 source 必须唯一. strict=True 时重复直接 raise,
        否则 warning (允许 research → standard 升级时短暂同名).
        """
        include_inactive = (
            self.include_inactive_standard_versions
            if include_inactive_standard_versions is None
            else include_inactive_standard_versions
        )
        include_shadowed = (
            self.include_shadowed_research
            if include_shadowed_research is None
            else include_shadowed_research
        )
        if self._discovered and not refresh:
            return self
        standard_entries: list[FactorEntry] = []
        research_entries: list[FactorEntry] = []
        if self.standard_root.exists():
            standard_entries = self._scan_standard(
                self.standard_root,
                include_inactive_versions=include_inactive,
            )
        if self.research_root.exists():
            research_entries = self._scan_research(self.research_root)
        if not include_shadowed:
            standard_codes = {entry.factor_code for entry in standard_entries}
            research_entries = [
                entry for entry in research_entries
                if entry.factor_code not in standard_codes
            ]
        self._entries = [*standard_entries, *research_entries]
        # 全局唯一性校验
        self._check_uniqueness(strict=strict)
        self._discovered = True
        return self

    def _check_uniqueness(self, *, strict: bool = False) -> None:
        """factor_code 跨 source/category 全局唯一性校验.

        允许跨 source (research vs standard) 同名 — 研究→入库升级期短暂共存.
        但禁止同 source 内重复 (异常)、且警告跨 source 同名.
        """
        from collections import defaultdict
        by_code: dict[str, list[FactorEntry]] = defaultdict(list)
        for e in self._entries:
            by_code[e.factor_code].append(e)
        duplicates = {k: v for k, v in by_code.items() if len(v) > 1}
        if not duplicates:
            return
        # 区分: 同 source 内重复 (异常) vs 跨 source 重复 (升级期, 仅警告)
        hard_errors: list[str] = []
        soft_warnings: list[str] = []
        for code, items in duplicates.items():
            by_source: dict[str, list[FactorEntry]] = defaultdict(list)
            for it in items:
                by_source[it.source].append(it)
            same_source_dup = {s: v for s, v in by_source.items() if len(v) > 1}
            if same_source_dup:
                for src, v in same_source_dup.items():
                    paths = ", ".join(str(e.path) for e in v)
                    hard_errors.append(
                        f"factor_code={code!r} 在同 source={src!r} 内 {len(v)} 处重复: {paths}"
                    )
            elif len(by_source) > 1:
                soft_warnings.append(
                    f"factor_code={code!r} 跨 source 同名 ({list(by_source)}); 升级期允许, 入库前需消解"
                )
        if hard_errors:
            msg = "FactorRegistry 全局命名冲突:\n  " + "\n  ".join(hard_errors)
            if strict:
                raise ValueError(msg)
            warnings.warn(msg, stacklevel=3)
        for w in soft_warnings:
            warnings.warn(f"[FactorRegistry] {w}", stacklevel=3)

    def assert_no_matrix_collision(self) -> None:
        """★ v2 Q6: 校验 factor_code 与已有 matrix 名不冲突 (loader 内 FactorRegistry > MatrixCatalog 优先, 但命名冲突会埋雷)."""
        try:
            from quant_core.data.adapter.matrix_catalog import MatrixCatalog
            mat_names = set(MatrixCatalog().list())
        except Exception:  # noqa: BLE001
            return
        self._ensure_discovered()
        collisions = [e.factor_code for e in self._entries if e.factor_code in mat_names]
        if collisions:
            raise ValueError(
                f"factor_code 与 matrix 名冲突 ({len(collisions)} 项): {collisions}; "
                f"必须重命名 factor_code 避免 data_loader 解析歧义"
            )

    def list_factors(self) -> list[FactorEntry]:
        self._ensure_discovered()
        return list(self._entries)

    def __iter__(self) -> Iterator[FactorEntry]:
        return iter(self.list_factors())

    def __len__(self) -> int:
        return len(self.list_factors())

    def get(
        self,
        factor_code: str,
        *,
        version: str | None = None,
        source: str | None = None,
    ) -> FactorEntry:
        """按 factor_code 取条目 (可附加 version / source 过滤)。"""
        self._ensure_discovered()
        candidates = [
            e for e in self._entries
            if e.factor_code == factor_code
            and (version is None or e.version == version)
            and (source is None or e.source == source)
        ]
        if not candidates:
            raise KeyError(
                f"factor_code={factor_code!r} (version={version!r}, source={source!r}) 未找到"
            )
        if len(candidates) > 1:
            # 多个版本时优先 standard + 最大 version
            candidates.sort(
                key=lambda e: (
                    e.source != "standard",
                    _version_sort_key(e.version),
                ),
                reverse=False,
            )
        return candidates[0]

    def get_class(
        self,
        factor_code: str,
        *,
        version: str | None = None,
        source: str | None = None,
    ) -> type[BaseFactor]:
        return self.get(factor_code, version=version, source=source).factor_cls

    def load_from_path(self, path: str | Path) -> FactorEntry:
        """临时加载一个 factor.py (不进 _entries 索引)。"""
        absolute = Path(path).resolve()
        cls = load_factor_class(absolute)
        return _entry_from_class(cls, path=absolute, source="adhoc", user=str(cls.author or "unknown"))

    def rebuild_catalog(self, *, catalog_path: str | Path | None = None) -> Path:
        """把 standard 索引写回 factor/standard/catalog.yaml (从 MANIFEST 派生, 不手改原则)。"""
        self._ensure_discovered()
        target = Path(catalog_path) if catalog_path else (self.standard_root / "catalog.yaml")
        standard_entries = [e for e in self._entries if e.source == "standard"]
        factors: list[dict] = []
        for entry in standard_entries:
            factor_py = Path(entry.path)
            package_dir = factor_py.parent
            manifest_path = package_dir / "MANIFEST.json"
            manifest: dict = {}
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            rel_parts = package_dir.relative_to(self.standard_root).parts
            if len(rel_parts) >= 2:
                style = rel_parts[0]
                package_version = rel_parts[2] if len(rel_parts) >= 3 else "v1"
            else:
                style = entry.category
                package_version = entry.version
            factors.append({
                "factor_code": manifest.get("factor_code", entry.factor_code),
                "name": str(manifest.get("factor_code", entry.factor_code)).lower(),
                "category": manifest.get("category", entry.category),
                "style": manifest.get("style", style),
                "version": manifest.get("version", entry.version),
                "package_version": package_version,
                "standard_path": str(package_dir.relative_to(REPO_ROOT)),
                "origin": manifest.get("origin", entry.origin),
                "user": manifest.get("user") or _infer_user_from_manifest(manifest),
                "audit_status": manifest.get("audit_status", "pending"),
                "audited_at": (
                    manifest.get("migrated_at", "").split("T")[0]
                    if "T" in manifest.get("migrated_at", "")
                    else None
                ),
            })
        payload = {
            "schema_version": "1.0.0",
            "factors": sorted(factors, key=lambda x: (x["category"], x["name"], x["version"])),
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return target

    # ----- 内部 -----

    def _ensure_discovered(self) -> None:
        if not self._discovered:
            self.discover()

    def _scan_standard(
        self,
        root: Path,
        *,
        include_inactive_versions: bool = False,
    ) -> list[FactorEntry]:
        """扫描当前 standard 结构: factor/standard/<category>/<name>/v{N}/factor.py.

        默认只扫描每个包的 latest 活跃版本; 历史 v{N} 目录保留在文件系统中,
        但不进入默认注册表, 避免同一 factor_code 在 standard source 内重复。
        需要审计历史版本时可显式 include_inactive_versions=True。
        兼容旧扁平结构 <category>/<name>/factor.py, 但不提示迁移。
        """
        entries: list[FactorEntry] = []
        factor_paths = (
            sorted(root.rglob("factor.py"))
            if include_inactive_versions
            else _active_standard_factor_paths(root)
        )
        for factor_py in factor_paths:
            try:
                rel = factor_py.relative_to(root)
                parts = rel.parts
                if len(parts) == 4:
                    category, name_or_code, version, _ = parts
                    is_flat_legacy = False
                elif len(parts) == 3:
                    category, name_or_code, _ = parts
                    version = "v1"  # v2 路径无 version 子目录
                    is_flat_legacy = True
                else:
                    continue
                # 多因子加载 (v2 支持单 factor.py 多 class, 但 standard 入库应拆散)
                try:
                    classes = load_factor_classes(factor_py)
                except Exception:
                    classes = [load_factor_class(factor_py)]
                if is_flat_legacy and len(classes) > 1:
                    warnings.warn(
                        f"[FactorRegistry] standard 扁平路径 {factor_py} 含 {len(classes)} 个 Factor 类; "
                        f"新增标准包应使用 <cat>/<factor_code>/v{{N}}/ 独立目录",
                        stacklevel=2,
                    )
                for cls in classes:
                    md = cls.metadata()
                    entries.append(
                        FactorEntry(
                            factor_code=cls.factor_code or name_or_code.upper(),
                            factor_name=cls.factor_name or name_or_code,
                            category=cls.category or category,
                            version=version,
                            source="standard",
                            user=cls.author or "unknown",
                            path=str(factor_py),
                            origin=md.origin,
                            factor_cls=cls,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.warn(
                    f"[FactorRegistry] 跳过 standard {factor_py}: {type(exc).__name__}: {exc}",
                    stacklevel=2,
                )
        return entries

    def _scan_research(self, root: Path) -> list[FactorEntry]:
        """factor/research/<user>/<name>/{exploration/,}factor.py — v2 多类拆散.

        v2: 用 load_factor_classes 加载所有 BaseFactor 子类, 每个返回一个 FactorEntry.
        """
        entries: list[FactorEntry] = []
        seen: set[Path] = set()
        for factor_py in sorted(root.rglob("factor.py")):
            if factor_py in seen:
                continue
            seen.add(factor_py)
            try:
                rel = factor_py.relative_to(root)
                parts = rel.parts  # 至少 (<user>, <name>, ...)
                if len(parts) < 3:
                    continue
                user = parts[0]
                name = parts[1]
                # v2: 多类拆散 — 每个 Factor 类一个 FactorEntry
                classes = load_factor_classes(factor_py)
                for cls in classes:
                    md = cls.metadata()
                    entries.append(
                        FactorEntry(
                            factor_code=cls.factor_code or cls.__name__.upper(),
                            factor_name=cls.factor_name or cls.__name__,
                            category=cls.category or "research",
                            version=cls.version or "0.1.0",
                            source="research",
                            user=user,
                            path=str(factor_py),
                            origin=md.origin,
                            factor_cls=cls,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.warn(
                    f"[FactorRegistry] 跳过 research {factor_py}: {type(exc).__name__}: {exc}",
                    stacklevel=2,
                )
        return entries


def _entry_from_class(
    cls: type[BaseFactor], *, path: Path, source: str, user: str
) -> FactorEntry:
    return FactorEntry(
        factor_code=cls.factor_code or cls.__name__,
        factor_name=cls.factor_name or cls.__name__,
        category=cls.category or "unknown",
        version=cls.version or "0.0.0",
        source=source,
        user=user,
        path=str(path),
        factor_cls=cls,
    )


def _active_standard_factor_paths(root: Path) -> list[Path]:
    """返回每个 standard 包的活跃 factor.py。

    standard 包以 ``<style>/<factor_name>/latest`` 作为活跃版本指针; 若旧包
    没有 latest, 则保守选择最大 ``v{N}``。历史版本目录仍保留, 但不参与默认
    注册, 否则同一 factor_code 的多个版本会被误判为同 source 重复。
    """
    paths: list[Path] = []
    seen: set[Path] = set()
    for style_dir in sorted(root.iterdir()):
        if not style_dir.is_dir() or style_dir.name.startswith("_"):
            continue
        for package_dir in sorted(style_dir.iterdir()):
            if not package_dir.is_dir() or package_dir.name.startswith("_"):
                continue

            legacy_factor = package_dir / "factor.py"
            if legacy_factor.exists():
                resolved = legacy_factor.resolve()
                if resolved not in seen:
                    paths.append(legacy_factor)
                    seen.add(resolved)
                continue

            latest = package_dir / "latest"
            active_dir: Path | None = None
            if latest.is_symlink() or latest.exists():
                active_dir = latest.resolve()
            else:
                versions = [
                    p for p in package_dir.iterdir()
                    if p.is_dir() and p.name.startswith("v")
                ]
                if versions:
                    active_dir = min(versions, key=lambda p: _version_sort_key(p.name))
            if active_dir is None:
                continue
            factor_py = active_dir / "factor.py"
            if not factor_py.exists():
                continue
            resolved = factor_py.resolve()
            if resolved in seen:
                continue
            paths.append(factor_py)
            seen.add(resolved)
    return paths


def _version_sort_key(version: str) -> tuple[int, int, int, str]:
    """把 vN / semver-ish version 转成可排序 key; 数字越大越新."""
    import re
    nums = [int(n) for n in re.findall(r"\d+", str(version))]
    nums = (nums + [0, 0, 0])[:3]
    return (-nums[0], -nums[1], -nums[2], str(version))
