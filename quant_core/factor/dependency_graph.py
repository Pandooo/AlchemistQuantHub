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


def parse_factor_spec_data_env(spec_md_path: str) -> dict:
    """从 factor 的 SPEC.md 第 4 节 (yaml 代码块) 解析 data_env。

    SPEC.md 第 4 节示例:
        ## 4. 数据环境 (★ M2 F3)

        ```yaml
        matrix_inputs:
          - roe_ttm
        cache_inputs: []
        cache_outputs:
          - "lty_factor_xxx/score.parquet"
        prevent_self_loop: true
        ```

    返回 dict (matrix_inputs / cache_inputs / cache_outputs / prevent_self_loop / origin)。
    缺失或无法解析时返回空 dict。
    """
    from pathlib import Path

    import yaml

    text = Path(spec_md_path).read_text(encoding="utf-8")
    in_yaml = False
    buf: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not in_yaml:
            if stripped.startswith("```yaml"):
                in_yaml = True
            continue
        if stripped.startswith("```"):
            break
        buf.append(line)
    if not buf:
        return {}
    try:
        return yaml.safe_load("\n".join(buf)) or {}
    except yaml.YAMLError:
        return {}


def _cache_paths_to_refs(paths: list, default_user: str = "lty") -> list[CacheRef]:
    """把 SPEC.md 里的字符串路径 'user_factor_name/indicator.parquet' 转 CacheRef。

    格式约束: '<user>_factor_<name>/<indicator>[.parquet]'
    解析失败的条目跳过。
    """
    refs: list[CacheRef] = []
    for raw in paths or []:
        if isinstance(raw, dict):
            continue
        path = str(raw).strip().removesuffix(".parquet")
        if "/" not in path:
            continue
        head, indicator = path.rsplit("/", 1)
        # head = '<user>_factor_<name>'
        marker = "_factor_"
        if marker not in head:
            continue
        user_part, name_part = head.split(marker, 1)
        refs.append(CacheRef(user=user_part or default_user, factor_name=name_part, indicator=indicator))
    return refs


def build_graph_from_registry(registry) -> FactorDependencyGraph:
    """扫 FactorRegistry 里所有 standard 因子的 SPEC.md, 构建完整依赖图。

    align skill 用本函数; 跑前 assert_no_cycle() + topological_order() 决定计算顺序。
    """
    from pathlib import Path

    graph = FactorDependencyGraph()
    for entry in registry:
        if entry.source != "standard":
            continue
        spec_path = Path(entry.path).parent / "SPEC.md"
        data_env: dict = {}
        if spec_path.exists():
            data_env = parse_factor_spec_data_env(str(spec_path))
        matrix_inputs = list(data_env.get("matrix_inputs") or [])
        # 兼容 '- field_code:' 这种嵌套 dict 模板
        matrix_inputs = [
            (item if isinstance(item, str) else (next(iter(item.keys())) if isinstance(item, dict) and item else None))
            for item in matrix_inputs
        ]
        matrix_inputs = [m for m in matrix_inputs if m]
        cache_inputs = _cache_paths_to_refs(data_env.get("cache_inputs") or [])
        cache_outputs = _cache_paths_to_refs(data_env.get("cache_outputs") or [])
        try:
            graph.add_factor(
                entry.factor_code,
                cache_inputs=cache_inputs,
                cache_outputs=cache_outputs,
                matrix_inputs=matrix_inputs,
                origin=data_env.get("origin", "matrix_derived"),
            )
        except FactorDAGError:
            # 重复注册: 跳过 (registry 已去重, 这里防御)
            continue
    return graph


def assert_factor_no_self_loop(
    *,
    user: str,
    factor_name: str,
    cache_inputs: Iterable[tuple | CacheRef] | None = None,
    cache_outputs: Iterable[tuple | CacheRef] | None = None,
) -> None:
    """轻量自环检测: 单因子的 cache_outputs ∩ cache_inputs == ∅。

    FactorRunner 默认调用本函数, 不需要 build 整个 registry graph (性能考虑)。
    完整循环检测留给 align skill 用 build_graph_from_registry。
    """
    in_refs = {CacheRef.from_tuple(t).to_path() for t in (cache_inputs or [])}
    out_refs = {CacheRef.from_tuple(t).to_path() for t in (cache_outputs or [])}
    overlap = in_refs & out_refs
    if overlap:
        raise FactorDAGError(
            f"factor {user}/{factor_name} 自环: cache_inputs ∩ cache_outputs = {overlap}"
        )
