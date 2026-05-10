"""FactorDependencyGraph — 因子依赖 DAG (★ M2 F5)

支持 cache → 因子 → cache 多层依赖, 但禁止循环 (自己输入依赖自己输出)。

合约: 任何 factor skill 在 SKILL.md frontmatter 声明 data_env (含 matrix_inputs / cache_inputs / cache_outputs);
auto_factor plugin 在 forward 前用本模块构图 + DFS cycle 检测 + 拓扑排序。

接口:
    g = FactorDependencyGraph()
    g.add_factor("BP_MRQ", cache_inputs=[], cache_outputs=[("lty", "bp_mrq", "score")])
    g.add_factor("VALUE_BLEND", cache_inputs=[("lty", "bp_mrq", "score")], cache_outputs=[("lty", "value_blend", "score")])
    g.assert_no_cycle()
    order = g.topological_order()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable


class FactorDAGError(RuntimeError):
    """因子依赖图错误 (循环 / 自环 / 输出冲突)。"""


@dataclass(frozen=True)
class CacheRef:
    """cache 引用三元组 (user, factor_name, indicator)。

    indicator: 'score' / 'ic' / 'groups' / 'metrics' / ...
    对应 cache_dir/<user>_factor_<factor_name>/<indicator>.parquet
    """

    user: str
    factor_name: str
    indicator: str

    def to_path(self) -> str:
        return f"{self.user}_factor_{self.factor_name}/{self.indicator}"

    @classmethod
    def from_tuple(cls, t: tuple | "CacheRef") -> "CacheRef":
        if isinstance(t, CacheRef):
            return t
        return cls(*t)


@dataclass
class FactorNode:
    factor_code: str
    cache_inputs: list[CacheRef] = field(default_factory=list)
    cache_outputs: list[CacheRef] = field(default_factory=list)
    matrix_inputs: list[str] = field(default_factory=list)  # field_code list
    origin: str = "matrix_derived"  # research_replication / matrix_derived

    def all_input_paths(self) -> list[str]:
        return [c.to_path() for c in self.cache_inputs]

    def all_output_paths(self) -> list[str]:
        return [c.to_path() for c in self.cache_outputs]


class FactorDependencyGraph:
    """有向图: factor_code → 它依赖的其他 factor_code (基于 cache 引用解析)。"""

    def __init__(self) -> None:
        self.nodes: dict[str, FactorNode] = {}
        # path → factor_code (谁产出此 path)
        self._path_owner: dict[str, str] = {}

    def add_factor(
        self,
        factor_code: str,
        *,
        cache_inputs: Iterable[tuple | CacheRef] | None = None,
        cache_outputs: Iterable[tuple | CacheRef] | None = None,
        matrix_inputs: Iterable[str] | None = None,
        origin: str = "matrix_derived",
    ) -> FactorNode:
        if factor_code in self.nodes:
            raise FactorDAGError(f"factor {factor_code} 已注册")
        node = FactorNode(
            factor_code=factor_code,
            cache_inputs=[CacheRef.from_tuple(t) for t in (cache_inputs or [])],
            cache_outputs=[CacheRef.from_tuple(t) for t in (cache_outputs or [])],
            matrix_inputs=list(matrix_inputs or []),
            origin=origin,
        )
        # 检测输出冲突 (两个 factor 不能产出同 path)
        for out in node.cache_outputs:
            path = out.to_path()
            if path in self._path_owner:
                raise FactorDAGError(
                    f"输出冲突: {factor_code} 和 {self._path_owner[path]} 都产出 {path}"
                )
            self._path_owner[path] = factor_code
        # 检测自环 (输出在输入里)
        in_paths = set(node.all_input_paths())
        out_paths = set(node.all_output_paths())
        if in_paths & out_paths:
            raise FactorDAGError(
                f"factor {factor_code} 自环: 输入与输出重叠 {in_paths & out_paths}"
            )
        self.nodes[factor_code] = node
        return node

    def _input_factors_of(self, factor_code: str) -> list[str]:
        """解析: factor_code 依赖哪些其他 factor_code (通过 cache_inputs 反查 path_owner)。"""
        if factor_code not in self.nodes:
            return []
        node = self.nodes[factor_code]
        deps: list[str] = []
        for in_path in node.all_input_paths():
            owner = self._path_owner.get(in_path)
            if owner and owner != factor_code:
                deps.append(owner)
        return list(dict.fromkeys(deps))  # 去重保序

    def assert_no_cycle(self) -> None:
        """DFS 检测循环依赖。"""
        WHITE, GRAY, BLACK = 0, 1, 2
        color: dict[str, int] = {f: WHITE for f in self.nodes}

        def visit(f: str, path: list[str]) -> None:
            if color[f] == GRAY:
                cycle = path[path.index(f):] + [f]
                raise FactorDAGError(f"循环依赖: {' → '.join(cycle)}")
            if color[f] == BLACK:
                return
            color[f] = GRAY
            for dep in self._input_factors_of(f):
                if dep in color:
                    visit(dep, path + [f])
            color[f] = BLACK

        for f in self.nodes:
            if color[f] == WHITE:
                visit(f, [])

    def topological_order(self) -> list[str]:
        """拓扑排序 — 上游因子在前。"""
        self.assert_no_cycle()
        in_degree: dict[str, int] = {f: 0 for f in self.nodes}
        children: dict[str, list[str]] = {f: [] for f in self.nodes}
        for factor in self.nodes:
            for parent in self._input_factors_of(factor):
                if parent in in_degree:
                    in_degree[factor] += 1
                    children[parent].append(factor)
        # 标准 Kahn 算法
        queue = [f for f, d in in_degree.items() if d == 0]
        order: list[str] = []
        while queue:
            f = queue.pop(0)
            order.append(f)
            for child in children[f]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)
        if len(order) != len(self.nodes):
            raise FactorDAGError(f"拓扑序失败 — 仍有未访问节点 (循环未捕获?)")
        return order

    def upstream_chain(self, factor_code: str) -> list[str]:
        """返回 factor_code 的所有上游 (拓扑序, 不含自己)。"""
        if factor_code not in self.nodes:
            raise KeyError(factor_code)
        visited: set[str] = set()
        order: list[str] = []

        def visit(f: str) -> None:
            if f in visited:
                return
            visited.add(f)
            for dep in self._input_factors_of(f):
                visit(dep)
            order.append(f)

        for dep in self._input_factors_of(factor_code):
            visit(dep)
        return order

    def downstream_consumers(self, factor_code: str) -> list[str]:
        """返回依赖 factor_code 输出的所有下游 factor_code。"""
        result: list[str] = []
        for f, node in self.nodes.items():
            if f == factor_code:
                continue
            for dep in self._input_factors_of(f):
                if dep == factor_code:
                    result.append(f)
                    break
        return result


def parse_skill_data_env(skill_md_path: str) -> dict:
    """从 SKILL.md frontmatter 解析 data_env 字段。"""
    from pathlib import Path

    import yaml

    text = Path(skill_md_path).read_text(encoding="utf-8")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"{skill_md_path} 缺 frontmatter")
    fm = yaml.safe_load(parts[1]) or {}
    return fm.get("data_env", {})
