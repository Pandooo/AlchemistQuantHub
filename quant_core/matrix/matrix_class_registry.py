"""MatrixClassRegistry — matrix 类发现与加载索引 (对齐 factor_class_registry)。

扫描 ``data/matrix/<source>/**/*.py`` 加载所有 ``BaseMatrix`` 子类。git 层 ``data/matrix/`` 是
class-base 事实源 (与 ``factor/`` 平级, 但按数据源组织, 不区分用户)。

接口:
- ``load_matrix_classes(path)``: 单文件多类加载 (跳过 ``_`` 开头基类, 查文件内 matrix_name 唯一)
- ``MatrixClassRegistry.discover()``: 扫盘建索引 + 全局 matrix_name 唯一 (git 去重硬门)
- ``get(matrix_name)``: 取 BaseMatrix 子类

P2: matrix.py 代码 = 事实源; StateIndex / .data/matrix .md 派生。
"""

from __future__ import annotations

import importlib.util
import sys
import types
import warnings
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from quant_core.matrix.base import BaseMatrix
from quant_core.matrix.paths import REPO_ROOT

DEFAULT_MATRIX_ROOT = REPO_ROOT / "data" / "matrix"  # git 子项目, 按数据源组织

# 扫描时跳过的非 matrix 脚本名与引擎目录 (辅助/包初始化/引擎本身)
_SKIP_STEMS = {"__init__", "conftest"}
_SKIP_DIRS = {"script", "scripts", "__pycache__"}


def _should_skip_matrix_file(py: Path, root_path: Path) -> bool:
    if py.stem in _SKIP_STEMS:
        return True
    try:
        rel_parts = py.resolve().relative_to(root_path.resolve()).parts[:-1]
    except ValueError:
        rel_parts = py.parts[:-1]
    return any(part in _SKIP_DIRS for part in rel_parts)


@dataclass(frozen=True)
class MatrixEntry:
    """单个 matrix 类的索引条目。"""

    matrix_name: str
    source: str
    author: str
    version: str
    path: str  # matrix.py 绝对路径
    matrix_cls: type[BaseMatrix] = field(repr=False, default=None)  # type: ignore[assignment]

    def to_catalog_dict(self) -> dict:
        return {
            "matrix_name": self.matrix_name,
            "source": self.source,
            "author": self.author,
            "version": self.version,
            "path": self.path,
        }


def load_matrix_module(file_path: str | Path) -> types.ModuleType:
    """按文件路径动态 import matrix 模块 (不污染 sys.modules 全局命名)。"""
    path = Path(file_path).resolve()
    module_name = f"_matrix_module_{path.stem}_{abs(hash(path))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load matrix file: {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def load_matrix_classes(file_path: str | Path) -> list[type[BaseMatrix]]:
    """从 matrix.py 加载所有 BaseMatrix 子类 (单文件多类)。

    Raises:
        ImportError: 模块未定义任何 BaseMatrix 子类
        ValueError: 同文件内 matrix_name 重复 / 缺 matrix_name
    """
    module = load_matrix_module(file_path)
    classes: list[type[BaseMatrix]] = []
    for name, obj in vars(module).items():
        if not isinstance(obj, type):
            continue
        if obj is BaseMatrix or not issubclass(obj, BaseMatrix):
            continue
        # 只取本模块定义的, 排除 import 进来的子类
        if obj.__module__ != module.__name__:
            continue
        # 跳过下划线开头的内部基类/mixin (不含 matrix_name)
        if name.startswith("_"):
            continue
        classes.append(obj)

    if not classes:
        raise ImportError(f"{file_path} 没有定义任何 BaseMatrix 子类")

    classes.sort(key=lambda c: c.__name__)

    seen: dict[str, str] = {}
    for cls in classes:
        matrix_name = cls.matrix_name
        if not matrix_name:
            raise ValueError(f"{file_path}:{cls.__name__} 缺 matrix_name")
        if matrix_name in seen:
            raise ValueError(
                f"{file_path} 内 matrix_name 重复: {matrix_name} ({seen[matrix_name]} vs {cls.__name__})"
            )
        seen[matrix_name] = cls.__name__
    return classes


def find_matrix_file(matrix_name: str, root: str | Path | None = None) -> Path | None:
    """AST 扫描 matrix/ 定位声明 matrix_name 的文件 (不 import, 不执行任何模块代码)。

    要求 matrix_name 为类体内字符串字面量 (P2 事实源纪律; extract_matrix_meta 同约束)。
    多产出类的非主名 (``outputs`` 内 MatrixOutput 字面量) 同样可定位。
    """
    root_path = Path(root) if root else DEFAULT_MATRIX_ROOT
    if not root_path.exists():
        return None
    from quant_core.matrix.meta_sync import extract_matrix_meta

    for py in sorted(root_path.rglob("*.py")):
        if _should_skip_matrix_file(py, root_path):
            continue
        try:
            metas = extract_matrix_meta(py)
        except Exception:  # noqa: BLE001 — 单文件读取/解析失败不阻塞定位
            continue
        for meta in metas:
            if meta.get("matrix_name") == matrix_name or matrix_name in (meta.get("output_names") or []):
                return py
    return None


def resolve_matrix_class(matrix_name: str, root: str | Path | None = None) -> type[BaseMatrix] | None:
    """class-first 分派快路径: AST 定位 → 只 import 命中的单个文件。

    相比 ``MatrixClassRegistry().discover()`` (import 执行全部 matrix/*.py), 本函数在
    每次 build 分派时只执行目标文件的模块代码 — 更快 (AST parse ≪ import exec) 也更安全
    (构建 A 不触发无关文件 B 的模块级副作用)。未命中返回 None (回退 registry 契约路径)。

    多产出类: 目标名命中 ``outputs`` 内任一产出名时返回该类 (build 一次产出全部)。
    """
    py = find_matrix_file(matrix_name, root)
    if py is None:
        return None
    for cls in load_matrix_classes(py):
        if cls.matrix_name == matrix_name:
            return cls
        if any(out.matrix_name == matrix_name for out in cls.outputs):
            return cls
    return None


class MatrixClassRegistry:
    """matrix 类注册表 — 扫盘建索引, 按 matrix_name 取出 BaseMatrix 子类。"""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root else DEFAULT_MATRIX_ROOT
        self._entries: list[MatrixEntry] = []
        self._discovered = False

    def discover(self, *, refresh: bool = False, strict: bool = True) -> MatrixClassRegistry:
        """扫盘建索引; refresh=True 强重扫。

        全局 matrix_name 唯一性 = git 去重硬门: strict=True (默认) 时重复直接 raise。
        """
        if self._discovered and not refresh:
            return self
        entries: list[MatrixEntry] = []
        if self.root.exists():
            for py in sorted(self.root.rglob("*.py")):
                if _should_skip_matrix_file(py, self.root):
                    continue
                try:
                    classes = load_matrix_classes(py)
                except ImportError:
                    continue  # 无 BaseMatrix 子类 (辅助模块), 静默跳过
                except Exception as exc:  # noqa: BLE001
                    warnings.warn(f"跳过 matrix {py}: {exc}", stacklevel=2)
                    continue
                source = self._infer_source(py)
                for cls in classes:
                    entries.append(
                        MatrixEntry(
                            matrix_name=cls.matrix_name,
                            source=cls.source or source,
                            author=cls.author,
                            version=cls.version,
                            path=str(py),
                            matrix_cls=cls,
                        )
                    )
        self._entries = entries
        self.assert_no_name_collision(strict=strict)
        self._discovered = True
        return self

    def _infer_source(self, py: Path) -> str:
        """matrix/<source>/... → source (第一层目录名)。"""
        try:
            rel = py.resolve().relative_to(self.root.resolve())
        except ValueError:
            return ""
        return rel.parts[0] if len(rel.parts) > 1 else ""

    def assert_no_name_collision(self, *, strict: bool = True) -> None:
        """matrix_name 跨类全局唯一 (git 去重: 禁止两个类定义同名 matrix)。

        多产出类的 ``outputs`` 产出名同样纳入唯一域 (与主名 / 其他类的任何名互斥;
        主名 == 自身某产出名视为同一产出, 不算冲突)。
        """
        by_name: dict[str, list[MatrixEntry]] = defaultdict(list)
        for entry in self._entries:
            names = {entry.matrix_name}
            names.update(out.matrix_name for out in entry.matrix_cls.outputs)
            for name in names:
                by_name[name].append(entry)
        collisions = {name: items for name, items in by_name.items() if len(items) > 1}
        if not collisions:
            return
        detail = "; ".join(
            f"{name}: {[Path(e.path).name + '::' + e.matrix_cls.__name__ for e in items]}"
            for name, items in collisions.items()
        )
        msg = f"matrix_name 跨类重复 (git 去重违规): {detail}"
        if strict:
            raise ValueError(msg)
        warnings.warn(msg, stacklevel=2)

    def check_against_existing(self, matrix_root: str | Path = ".data/matrix") -> dict[str, list[str]]:
        """把发现的 matrix 类与 .data/matrix 既有产物比对 (报告用, 非硬门)。

        Returns:
            {"migrating": [...已存在, 属迁移], "new": [...新增]}
        """
        from quant_core.matrix import store

        root = Path(matrix_root)
        existing: set[str] = set()
        if root.exists():
            existing = set(store.list_matrices(root))
            existing.update(p.stem for p in root.glob("*.parquet"))  # 迁移窗口 legacy
        migrating, new = [], []
        for entry in self._entries:
            (migrating if entry.matrix_name in existing else new).append(entry.matrix_name)
        return {"migrating": sorted(migrating), "new": sorted(new)}

    def list_matrices(self) -> list[MatrixEntry]:
        self.discover()
        return list(self._entries)

    def get(self, matrix_name: str) -> MatrixEntry | None:
        self.discover()
        for entry in self._entries:
            if entry.matrix_name == matrix_name:
                return entry
        return None

    def __iter__(self) -> Iterator[MatrixEntry]:
        self.discover()
        return iter(self._entries)
