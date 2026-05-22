"""StrategyRegistry — 策略注册器 + catalog 索引

扫描两条路径加载 Strategy 类:
- standard: strategy/standard/<category>/<name>/v{N}/strategy.py
- research: strategy/research/<user>/<category>/<name>/exploration/strategy.py

接口:
- discover(): 扫盘建索引
- list_strategies(): 返回 StrategyEntry 列表
- get(strategy_code, version=None, source=None): 取出 StrategyBase 子类
- load_from_path(path): 单文件动态加载
- rebuild_catalog(): 把 standard 索引刷到 strategy/standard/catalog.yaml

P2: 文件 = 事实源, catalog.yaml = 派生 (扫描重建)。
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import types
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from quant_core.strategy.strategy_base import StrategyBase


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STANDARD_ROOT = REPO_ROOT / "strategy" / "standard"
DEFAULT_RESEARCH_ROOT = REPO_ROOT / "strategy" / "research"


@dataclass(frozen=True)
class StrategyEntry:
    """单个策略的索引条目。"""

    strategy_code: str
    strategy_name: str
    category: str
    version: str
    source: str  # "standard" / "research"
    user: str
    path: str  # strategy.py 绝对路径
    origin: str = "research_replication"
    strategy_cls: type[StrategyBase] = field(repr=False, default=None)  # type: ignore[assignment]

    def to_catalog_dict(self) -> dict:
        return {
            "strategy_code": self.strategy_code,
            "strategy_name": self.strategy_name,
            "category": self.category,
            "version": self.version,
            "source": self.source,
            "user": self.user,
            "path": self.path,
            "origin": self.origin,
        }


def load_strategy_module(file_path: str | Path) -> types.ModuleType:
    """按文件路径动态 import 策略模块 (不污染 sys.modules 全局命名)。"""
    path = Path(file_path).resolve()
    module_name = f"_strategy_module_{path.stem}_{abs(hash(path))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load strategy file: {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def load_strategy_class(
    file_path: str | Path, *, class_name: str = "Strategy"
) -> type[StrategyBase]:
    """从 strategy.py 加载 Strategy 子类 (默认 class 名 Strategy)。"""
    module = load_strategy_module(file_path)
    cls = getattr(module, class_name, None)
    if cls is None:
        raise ImportError(f"{file_path} 没有定义 {class_name} 类")
    if not isinstance(cls, type) or not issubclass(cls, StrategyBase):
        raise TypeError(f"{file_path}:{class_name} 必须是 StrategyBase 子类")
    return cls


def load_strategy_classes(file_path: str | Path) -> list[type[StrategyBase]]:
    """从 strategy.py 加载所有 StrategyBase 子类.

    Returns:
        list[type[StrategyBase]] 按 module 定义顺序; 主类 Strategy 排首位.

    Raises:
        ImportError: 模块未定义任何 StrategyBase 子类
        ValueError: 多个类的 strategy_code 重复
    """
    module = load_strategy_module(file_path)
    classes: list[type[StrategyBase]] = []
    for name, obj in vars(module).items():
        if not isinstance(obj, type):
            continue
        if obj is StrategyBase:
            continue
        if not issubclass(obj, StrategyBase):
            continue
        if obj.__module__ != module.__name__:
            continue
        classes.append(obj)

    if not classes:
        raise ImportError(f"{file_path} 没有定义任何 StrategyBase 子类")

    classes.sort(key=lambda c: (c.__name__ != "Strategy", c.__name__))

    seen: dict[str, str] = {}
    for c in classes:
        code = c.strategy_code
        if not code:
            raise ValueError(f"{file_path}:{c.__name__} 缺 strategy_code")
        if code in seen:
            raise ValueError(
                f"{file_path} 内 strategy_code 重复: {code} ({seen[code]} vs {c.__name__})"
            )
        seen[code] = c.__name__

    return classes


class StrategyRegistry:
    """策略注册表 — 扫盘建索引, 按 code 取出 Strategy 类。"""

    def __init__(
        self,
        standard_root: str | Path | None = None,
        research_root: str | Path | None = None,
    ) -> None:
        self.standard_root = Path(standard_root) if standard_root else DEFAULT_STANDARD_ROOT
        self.research_root = Path(research_root) if research_root else DEFAULT_RESEARCH_ROOT
        self._entries: list[StrategyEntry] = []
        self._discovered = False

    def discover(self, *, refresh: bool = False, strict: bool = False) -> "StrategyRegistry":
        """扫盘建索引; refresh=True 强重扫."""
        if self._discovered and not refresh:
            return self
        self._entries = []
        if self.standard_root.exists():
            self._entries.extend(self._scan_standard(self.standard_root))
        if self.research_root.exists():
            self._entries.extend(self._scan_research(self.research_root))
        self._check_uniqueness(strict=strict)
        self._discovered = True
        return self

    def _check_uniqueness(self, *, strict: bool = False) -> None:
        from collections import defaultdict

        by_code: dict[str, list[StrategyEntry]] = defaultdict(list)
        for e in self._entries:
            by_code[e.strategy_code].append(e)
        duplicates = {k: v for k, v in by_code.items() if len(v) > 1}
        if not duplicates:
            return
        hard_errors: list[str] = []
        soft_warnings: list[str] = []
        for code, items in duplicates.items():
            by_source: dict[str, list[StrategyEntry]] = defaultdict(list)
            for it in items:
                by_source[it.source].append(it)
            same_source_dup = {s: v for s, v in by_source.items() if len(v) > 1}
            if same_source_dup:
                for src, v in same_source_dup.items():
                    paths = ", ".join(str(e.path) for e in v)
                    hard_errors.append(
                        f"strategy_code={code!r} 在同 source={src!r} 内 {len(v)} 处重复: {paths}"
                    )
            elif len(by_source) > 1:
                soft_warnings.append(
                    f"strategy_code={code!r} 跨 source 同名 ({list(by_source)}); 升级期允许"
                )
        if hard_errors:
            msg = "StrategyRegistry 全局命名冲突:\n  " + "\n  ".join(hard_errors)
            if strict:
                raise ValueError(msg)
            warnings.warn(msg, stacklevel=3)
        for w in soft_warnings:
            warnings.warn(f"[StrategyRegistry] {w}", stacklevel=3)

    def list_strategies(self) -> list[StrategyEntry]:
        self._ensure_discovered()
        return list(self._entries)

    def __iter__(self) -> Iterator[StrategyEntry]:
        return iter(self.list_strategies())

    def __len__(self) -> int:
        return len(self.list_strategies())

    def get(
        self,
        strategy_code: str,
        *,
        version: str | None = None,
        source: str | None = None,
    ) -> StrategyEntry:
        """按 strategy_code 取条目。"""
        self._ensure_discovered()
        candidates = [
            e
            for e in self._entries
            if e.strategy_code == strategy_code
            and (version is None or e.version == version)
            and (source is None or e.source == source)
        ]
        if not candidates:
            raise KeyError(
                f"strategy_code={strategy_code!r} (version={version!r}, source={source!r}) 未找到"
            )
        if len(candidates) > 1:
            candidates.sort(
                key=lambda e: (
                    e.source != "standard",
                    _version_sort_key(e.version),
                ),
            )
        return candidates[0]

    def get_class(
        self,
        strategy_code: str,
        *,
        version: str | None = None,
        source: str | None = None,
    ) -> type[StrategyBase]:
        return self.get(strategy_code, version=version, source=source).strategy_cls

    def load_from_path(self, path: str | Path) -> StrategyEntry:
        """临时加载一个 strategy.py (不进 _entries 索引)。"""
        absolute = Path(path).resolve()
        cls = load_strategy_class(absolute)
        return _entry_from_class(
            cls, path=absolute, source="adhoc", user=str(cls.author or "unknown")
        )

    def rebuild_catalog(self, *, catalog_path: str | Path | None = None) -> Path:
        """把 standard 索引写回 strategy/standard/catalog.yaml."""
        import yaml

        self._ensure_discovered()
        target = Path(catalog_path) if catalog_path else (self.standard_root / "catalog.yaml")
        standard_entries = [e for e in self._entries if e.source == "standard"]
        strategies: list[dict] = []
        for entry in standard_entries:
            strategy_py = Path(entry.path)
            package_dir = strategy_py.parent
            manifest_path = package_dir / "MANIFEST.json"
            manifest: dict = {}
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            rel_parts = package_dir.relative_to(self.standard_root).parts
            package_version = rel_parts[2] if len(rel_parts) >= 3 else "v1"
            strategies.append(
                {
                    "strategy_code": manifest.get("strategy_code", entry.strategy_code),
                    "name": str(
                        manifest.get("strategy_code", entry.strategy_code)
                    ).lower(),
                    "category": manifest.get("category", entry.category),
                    "version": manifest.get("version", entry.version),
                    "package_version": package_version,
                    "standard_path": str(package_dir.relative_to(REPO_ROOT)),
                    "origin": manifest.get("origin", entry.origin),
                    "user": manifest.get("user", entry.user),
                }
            )
        payload = {
            "schema_version": "1.0.0",
            "strategies": sorted(
                strategies, key=lambda x: (x["category"], x["name"], x["version"])
            ),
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

    def _scan_standard(self, root: Path) -> list[StrategyEntry]:
        """strategy/standard/<category>/<name>/v{N}/strategy.py."""
        entries: list[StrategyEntry] = []
        for strategy_py in sorted(root.rglob("strategy.py")):
            try:
                rel = strategy_py.relative_to(root)
                parts = rel.parts
                if len(parts) == 4:
                    category, _name, version, _ = parts
                elif len(parts) == 3:
                    category, _name, _ = parts
                    version = "v1"
                else:
                    continue
                try:
                    classes = load_strategy_classes(strategy_py)
                except Exception:
                    classes = [load_strategy_class(strategy_py)]
                for cls in classes:
                    md = cls.metadata()
                    entries.append(
                        StrategyEntry(
                            strategy_code=cls.strategy_code or _name.upper(),
                            strategy_name=cls.strategy_name or _name,
                            category=cls.category or category,
                            version=version,
                            source="standard",
                            user=cls.author or "unknown",
                            path=str(strategy_py),
                            origin=md.origin,
                            strategy_cls=cls,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.warn(
                    f"[StrategyRegistry] 跳过 standard {strategy_py}: {type(exc).__name__}: {exc}",
                    stacklevel=2,
                )
        return entries

    def _scan_research(self, root: Path) -> list[StrategyEntry]:
        """strategy/research/<user>/<category>/<name>/exploration/strategy.py."""
        entries: list[StrategyEntry] = []
        seen: set[Path] = set()
        for strategy_py in sorted(root.rglob("strategy.py")):
            if strategy_py in seen:
                continue
            seen.add(strategy_py)
            try:
                rel = strategy_py.relative_to(root)
                parts = rel.parts
                # <user>/<category>/<name>/exploration/strategy.py → 5 parts
                # <user>/<category>/<name>/strategy.py → 4 parts
                if len(parts) < 4:
                    continue
                user = parts[0]
                category = parts[1]
                classes = load_strategy_classes(strategy_py)
                for cls in classes:
                    md = cls.metadata()
                    entries.append(
                        StrategyEntry(
                            strategy_code=cls.strategy_code or cls.__name__.upper(),
                            strategy_name=cls.strategy_name or cls.__name__,
                            category=cls.category or category,
                            version=cls.version or "0.1.0",
                            source="research",
                            user=user,
                            path=str(strategy_py),
                            origin=md.origin,
                            strategy_cls=cls,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.warn(
                    f"[StrategyRegistry] 跳过 research {strategy_py}: {type(exc).__name__}: {exc}",
                    stacklevel=2,
                )
        return entries


def _entry_from_class(
    cls: type[StrategyBase], *, path: Path, source: str, user: str
) -> StrategyEntry:
    return StrategyEntry(
        strategy_code=cls.strategy_code or cls.__name__,
        strategy_name=cls.strategy_name or cls.__name__,
        category=cls.category or "unknown",
        version=cls.version or "0.0.0",
        source=source,
        user=user,
        path=str(path),
        strategy_cls=cls,
    )


def _version_sort_key(version: str) -> tuple[int, int, int, str]:
    nums = [int(n) for n in re.findall(r"\d+", str(version))]
    nums = (nums + [0, 0, 0])[:3]
    return (-nums[0], -nums[1], -nums[2], str(version))
