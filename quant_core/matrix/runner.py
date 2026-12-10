"""MatrixRunner — 独立自包含的 class-base matrix 构建执行器（零依赖 quant_core）。

实例化 BaseMatrix 子类 → execute_matrix → 复用 MatrixBuilder 落库。
``run_many`` 按 matrix→matrix 依赖拓扑排序 (同层可并行)。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix.base import BaseMatrix
from quant_core.matrix.execute import MatrixBuildContext, execute_matrix
from quant_core.matrix.executor import MatrixBuildError, MatrixBuildResult
from quant_core.matrix.sync import infer_project_root


class _MatrixRunnerBase(ABC):
    """独立 Runner 协议基类，解除对 quant_core.runtime.runner_base 的强耦合。"""

    runner_name: str = "matrix_runner"

    @abstractmethod
    def run(self, *args: Any, **kwargs: Any) -> Any:
        ...


class MatrixRunner(_MatrixRunnerBase):
    runner_name = "matrix_runner"

    def __init__(
        self,
        *,
        matrix_root: str | Path = ".data/matrix",
        project_root: str | Path | None = None,
    ) -> None:
        self.matrix_root = Path(matrix_root)
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else infer_project_root(self.matrix_root)
        )

    def _context(self) -> MatrixBuildContext:
        return MatrixBuildContext(
            matrix_root=self.matrix_root,
            project_root=self.project_root,
        )

    def run(
        self,
        matrix_cls: type[BaseMatrix],
        *,
        force: bool = False,
        since: pd.Timestamp | None = None,
    ) -> MatrixBuildResult:
        """构建单个 BaseMatrix 子类。``since`` 非 None = 增量 (只写 >= since 的日文件)。"""
        ctx = self._context()
        if since is not None:
            ctx.since = pd.Timestamp(since)
        paths = execute_matrix(matrix_cls, ctx=ctx)
        return MatrixBuildResult(
            name=matrix_cls.matrix_name,
            status="updated" if since is not None else "built",
            paths=tuple(paths),
            detail={
                "class": matrix_cls.__name__,
                **({"since": str(pd.Timestamp(since).date())} if since is not None else {}),
            },
        )

    def run_many(
        self,
        matrix_classes: list[type[BaseMatrix]],
        *,
        force: bool = False,
    ) -> list[MatrixBuildResult]:
        """按 matrix→matrix 依赖拓扑排序批量构建 (上游先建)。"""
        results: list[MatrixBuildResult] = []
        for layer in matrix_topological_layers(matrix_classes):
            for cls in layer:
                results.append(self.run(cls, force=force))
        return results


def matrix_topological_layers(
    matrix_classes: list[type[BaseMatrix]],
) -> list[list[type[BaseMatrix]]]:
    """按 MatrixDependency(ref_type='matrix') 边分层 (同层无依赖, 批外 matrix 视为已就绪)。

    Raises:
        MatrixBuildError: matrix_name 重复 / 自依赖 / 存在环。
    """
    if not matrix_classes:
        return []
    name_to_cls = {cls.matrix_name: cls for cls in matrix_classes}
    if len(name_to_cls) != len(matrix_classes):
        from collections import Counter

        dups = [name for name, count in Counter(c.matrix_name for c in matrix_classes).items() if count > 1]
        raise MatrixBuildError(f"matrix 列表 matrix_name 重复: {dups}")

    edges: dict[str, set[str]] = {name: set() for name in name_to_cls}
    for cls in matrix_classes:
        for dep in cls.definition().dependencies:
            if dep.ref_type != "matrix":
                continue
            if dep.ref == cls.matrix_name:
                raise MatrixBuildError(f"{cls.matrix_name} 自依赖")
            if dep.ref in name_to_cls:  # 批外 matrix 视为已就绪, 不加边
                edges[cls.matrix_name].add(dep.ref)

    in_degree = {name: len(ups) for name, ups in edges.items()}
    reverse: dict[str, set[str]] = {name: set() for name in name_to_cls}
    for name, ups in edges.items():
        for up in ups:
            reverse[up].add(name)

    layers: list[list[type[BaseMatrix]]] = []
    remaining = dict(in_degree)
    while remaining:
        current = [name for name, deg in remaining.items() if deg == 0]
        if not current:
            raise MatrixBuildError(f"matrix 依赖图存在环: {list(remaining)}")
        layers.append([name_to_cls[name] for name in sorted(current)])
        for name in current:
            del remaining[name]
            for down in reverse[name]:
                if down in remaining:
                    remaining[down] -= 1
    return layers
