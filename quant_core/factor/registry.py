"""FactorRegistry — 因子注册器 + catalog 索引

扫描两条路径加载 Factor 类:
- standard: factor/standard/<category>/<name>/v{N}/factor.py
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

迁自 CQ.src.factor_runtime.loader (动态 import 那一段), 扩展为按目录扫盘 + 双源 + catalog 重建。
"""

from __future__ import annotations

import importlib.util
import sys
import types
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator

import yaml

from quant_core.factor.legacy import BaseFactor


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STANDARD_ROOT = REPO_ROOT / "factor" / "standard"
DEFAULT_RESEARCH_ROOT = REPO_ROOT / "factor" / "research"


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
    factor_cls: type[BaseFactor] = field(repr=False)

    def to_catalog_dict(self) -> dict:
        return {
            "factor_code": self.factor_code,
            "factor_name": self.factor_name,
            "category": self.category,
            "version": self.version,
            "source": self.source,
            "user": self.user,
            "path": self.path,
        }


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
    ) -> None:
        self.standard_root = Path(standard_root) if standard_root else DEFAULT_STANDARD_ROOT
        self.research_root = Path(research_root) if research_root else DEFAULT_RESEARCH_ROOT
        self._entries: list[FactorEntry] = []
        self._discovered = False

    def discover(self, *, refresh: bool = False) -> "FactorRegistry":
        """扫盘建索引; refresh=True 强重扫。"""
        if self._discovered and not refresh:
            return self
        self._entries = []
        if self.standard_root.exists():
            self._entries.extend(self._scan_standard(self.standard_root))
        if self.research_root.exists():
            self._entries.extend(self._scan_research(self.research_root))
        self._discovered = True
        return self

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
            candidates.sort(key=lambda e: (e.source != "standard", e.version), reverse=False)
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
        """把 standard 索引写回 factor/standard/catalog.yaml (派生索引, 不手改原则)。"""
        self._ensure_discovered()
        target = Path(catalog_path) if catalog_path else (self.standard_root / "catalog.yaml")
        standard_entries = [e for e in self._entries if e.source == "standard"]
        payload = {
            "factors": [e.to_catalog_dict() for e in sorted(
                standard_entries, key=lambda x: (x.category, x.factor_code, x.version)
            )],
            "last_update": datetime.now().isoformat(timespec="seconds"),
            "schema_version": "1.0",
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

    def _scan_standard(self, root: Path) -> list[FactorEntry]:
        """factor/standard/<category>/<name>/v{N}/factor.py"""
        entries: list[FactorEntry] = []
        for factor_py in sorted(root.rglob("factor.py")):
            try:
                rel = factor_py.relative_to(root)
                parts = rel.parts  # (<category>, <name>, v{N}, factor.py)
                if len(parts) < 4:
                    continue
                category = parts[0]
                name = parts[1]
                version = parts[2]
                cls = load_factor_class(factor_py)
                entries.append(
                    FactorEntry(
                        factor_code=cls.factor_code or name.upper(),
                        factor_name=cls.factor_name or name,
                        category=cls.category or category,
                        version=version,
                        source="standard",
                        user=cls.author or "unknown",
                        path=str(factor_py),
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
        """factor/research/<user>/<name>/{exploration/,}factor.py"""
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
                cls = load_factor_class(factor_py)
                entries.append(
                    FactorEntry(
                        factor_code=cls.factor_code or name.upper(),
                        factor_name=cls.factor_name or name,
                        category=cls.category or "research",
                        version=cls.version or "0.1.0",
                        source="research",
                        user=user,
                        path=str(factor_py),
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
