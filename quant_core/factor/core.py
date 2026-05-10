"""Factor — DAG 风格因子基类 (借鉴 RQFactor 接口语义, 自实现)

用法:
    close = register_input("close")
    momentum = (close / REF(close, 20)) - 1
    df = execute_factor(momentum, ids, "20180101", "20180601")

DAG = Node 拓扑图, evaluate 时拓扑遍历 + memo 表去重相同子表达式; cycle 检测在 key() 计算阶段。
serialize → JSON dict (op_name + 参数树), deserialize 反向构建 (调用方需提供算子注册表)。
"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from typing import Any, Callable, Iterable

import pandas as pd


class FactorDAGCycleError(RuntimeError):
    pass


class Node(ABC):
    """DAG 节点 ABC。"""

    @abstractmethod
    def evaluate(self, context: "EvalContext") -> pd.DataFrame:
        """在 context 上求值, 返回 date × symbol DataFrame。"""

    @abstractmethod
    def dependencies(self) -> list["Node"]:
        """直接依赖节点 (拓扑排序用)。"""

    @abstractmethod
    def key(self) -> str:
        """节点稳定哈希 (cache + memo 用)。"""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """序列化为 JSON dict。"""

    # 算子重载: 让 Factor 表达式可以用 Python 运算符直接拼接
    def __add__(self, other: Any) -> "OpNode":
        return OpNode("ADD", [self, _wrap(other)])

    def __radd__(self, other: Any) -> "OpNode":
        return OpNode("ADD", [_wrap(other), self])

    def __sub__(self, other: Any) -> "OpNode":
        return OpNode("SUB", [self, _wrap(other)])

    def __rsub__(self, other: Any) -> "OpNode":
        return OpNode("SUB", [_wrap(other), self])

    def __mul__(self, other: Any) -> "OpNode":
        return OpNode("MUL", [self, _wrap(other)])

    def __rmul__(self, other: Any) -> "OpNode":
        return OpNode("MUL", [_wrap(other), self])

    def __truediv__(self, other: Any) -> "OpNode":
        return OpNode("DIV", [self, _wrap(other)])

    def __rtruediv__(self, other: Any) -> "OpNode":
        return OpNode("DIV", [_wrap(other), self])

    def __neg__(self) -> "OpNode":
        return OpNode("NEG", [self])

    def __abs__(self) -> "OpNode":
        return OpNode("ABS", [self])

    def __pow__(self, other: Any) -> "OpNode":
        return OpNode("POW", [self, _wrap(other)])


class EvalContext:
    """evaluate 时的环境: 数据访问 + memo 表 + 期间。"""

    def __init__(
        self,
        *,
        data_loader: Callable[[str], pd.DataFrame],
        ids: Iterable[str] | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> None:
        self.data_loader = data_loader
        self.ids = tuple(ids) if ids is not None else None
        self.start = start
        self.end = end
        self._memo: dict[str, pd.DataFrame] = {}

    def get_field(self, name: str) -> pd.DataFrame:
        """从外部数据源加载字段 (例: close), 返回 date × symbol DataFrame。"""
        df = self.data_loader(name)
        if self.ids is not None:
            df = df.reindex(columns=list(self.ids))
        if self.start is not None:
            df = df.loc[df.index >= self.start]
        if self.end is not None:
            df = df.loc[df.index <= self.end]
        return df

    def memo_get(self, key: str) -> pd.DataFrame | None:
        return self._memo.get(key)

    def memo_set(self, key: str, value: pd.DataFrame) -> None:
        self._memo[key] = value


def _wrap(value: Any) -> Node:
    """常量自动包装为 ScalarNode, 已是 Node 则直接返回。"""
    if isinstance(value, Node):
        return value
    return ScalarNode(value)


class ScalarNode(Node):
    """常量节点 (整数/浮点)。"""

    def __init__(self, value: float) -> None:
        self.value = float(value)

    def evaluate(self, context: EvalContext) -> pd.DataFrame:
        # 常量在 OpNode.evaluate 内会自动广播; 这里返回 1×1 DataFrame
        return pd.DataFrame([[self.value]])

    def dependencies(self) -> list[Node]:
        return []

    def key(self) -> str:
        return f"scalar:{self.value!r}"

    def to_dict(self) -> dict[str, Any]:
        return {"type": "scalar", "value": self.value}


class Factor(Node):
    """字段引用节点 (DAG 叶子)。

    用法:
        close = register_input("close")
        # 或
        close = Factor("close")
    """

    def __init__(self, field_name: str) -> None:
        if not field_name:
            raise ValueError("Factor field_name 不能为空")
        self.field_name = str(field_name)

    def evaluate(self, context: EvalContext) -> pd.DataFrame:
        cached = context.memo_get(self.key())
        if cached is not None:
            return cached
        df = context.get_field(self.field_name)
        context.memo_set(self.key(), df)
        return df

    def dependencies(self) -> list[Node]:
        return []

    def key(self) -> str:
        return f"field:{self.field_name}"

    def to_dict(self) -> dict[str, Any]:
        return {"type": "field", "name": self.field_name}

    def __repr__(self) -> str:
        return f"Factor({self.field_name!r})"


# 算子求值表 — 每个算子接收 [DataFrame|float, ...] 返回 DataFrame
# 仅内置基础算术算子 + REF/MA/CSRANK/CSZSCORE; 其余 30 个 ops markdown 让 agent 看公式生成
def _to_value(item: pd.DataFrame | float) -> pd.DataFrame | float:
    if isinstance(item, pd.DataFrame) and item.shape == (1, 1):
        return float(item.iloc[0, 0])
    return item


def _add(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    a, b = _to_value(args[0]), _to_value(args[1])
    return a + b  # type: ignore[operator,return-value]


def _sub(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    a, b = _to_value(args[0]), _to_value(args[1])
    return a - b  # type: ignore[operator,return-value]


def _mul(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    a, b = _to_value(args[0]), _to_value(args[1])
    return a * b  # type: ignore[operator,return-value]


def _div(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    a, b = _to_value(args[0]), _to_value(args[1])
    return a / b  # type: ignore[operator,return-value]


def _neg(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    return -_to_value(args[0])  # type: ignore[operator,return-value]


def _abs(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    return abs(_to_value(args[0]))  # type: ignore[arg-type,return-value]


def _pow(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    a, b = _to_value(args[0]), _to_value(args[1])
    return a**b  # type: ignore[operator,return-value]


def _ref(args: list[pd.DataFrame | float], n: int) -> pd.DataFrame:
    df = args[0]
    if not isinstance(df, pd.DataFrame):
        raise TypeError("REF 第一参数必须是 Factor / OpNode (DataFrame)")
    if n < 0:
        raise ValueError("REF 偏移量 n 不能为负")
    return df.shift(n)


def _ma(args: list[pd.DataFrame | float], n: int) -> pd.DataFrame:
    df = args[0]
    if not isinstance(df, pd.DataFrame):
        raise TypeError("MA 第一参数必须是 Factor / OpNode (DataFrame)")
    if n <= 0:
        raise ValueError("MA 窗口 n 必须 > 0")
    return df.rolling(window=n, min_periods=n).mean()


def _csrank(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    df = args[0]
    if not isinstance(df, pd.DataFrame):
        raise TypeError("CSRANK 第一参数必须是 Factor / OpNode (DataFrame)")
    return df.rank(axis=1, pct=True)


def _cszscore(args: list[pd.DataFrame | float]) -> pd.DataFrame:
    df = args[0]
    if not isinstance(df, pd.DataFrame):
        raise TypeError("CSZSCORE 第一参数必须是 Factor / OpNode (DataFrame)")
    mean = df.mean(axis=1)
    std = df.std(axis=1).replace(0, pd.NA)
    return df.sub(mean, axis=0).div(std, axis=0)


_BUILTIN_OPS: dict[str, Callable[..., pd.DataFrame]] = {
    "ADD": _add,
    "SUB": _sub,
    "MUL": _mul,
    "DIV": _div,
    "NEG": _neg,
    "ABS": _abs,
    "POW": _pow,
    "REF": _ref,
    "MA": _ma,
    "CSRANK": _csrank,
    "CSZSCORE": _cszscore,
}


class OpNode(Node):
    """算子节点 (DAG 内部节点)。"""

    def __init__(
        self,
        op_name: str,
        children: list[Node],
        params: dict[str, Any] | None = None,
    ) -> None:
        self.op_name = str(op_name).upper()
        self.children = list(children)
        self.params = dict(params or {})

    def evaluate(self, context: EvalContext) -> pd.DataFrame:
        cache_key = self.key()
        cached = context.memo_get(cache_key)
        if cached is not None:
            return cached
        op = _BUILTIN_OPS.get(self.op_name)
        if op is None:
            raise NotImplementedError(
                f"算子 {self.op_name} 未在 quant_core.factor.core 内置算子表中。"
                f" 请到 quant_core/factor/ops/operators/{self.op_name}.md 查公式,"
                f" 由 agent / 调用方在自定义 OpNode 子类中实现 evaluate。"
            )
        children_values = [child.evaluate(context) for child in self.children]
        result = op(children_values, **self.params) if self.params else op(children_values)
        context.memo_set(cache_key, result)
        return result

    def dependencies(self) -> list[Node]:
        return list(self.children)

    def key(self) -> str:
        children_keys = [child.key() for child in self.children]
        params_repr = json.dumps(self.params, ensure_ascii=False, sort_keys=True) if self.params else ""
        raw = f"{self.op_name}|{','.join(children_keys)}|{params_repr}"
        return f"op:{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "op",
            "op_name": self.op_name,
            "params": self.params,
            "children": [child.to_dict() for child in self.children],
        }


def register_input(field_name: str) -> Factor:
    """声明数据字段入口 (DAG 叶子节点)。"""
    return Factor(field_name)


def REF(node: Node, n: int) -> OpNode:
    return OpNode("REF", [node], {"n": int(n)})


def MA(node: Node, n: int) -> OpNode:
    return OpNode("MA", [node], {"n": int(n)})


def CSRANK(node: Node) -> OpNode:
    return OpNode("CSRANK", [node])


def CSZSCORE(node: Node) -> OpNode:
    return OpNode("CSZSCORE", [node])


def serialize(node: Node) -> str:
    """DAG → JSON 字符串。"""
    return json.dumps(node.to_dict(), ensure_ascii=False, sort_keys=True)


def deserialize(payload: str | dict[str, Any]) -> Node:
    """JSON → DAG (内置算子表; 其他 op 反序列化后保持 OpNode, evaluate 时报缺失)。"""
    data = payload if isinstance(payload, dict) else json.loads(payload)
    node_type = data.get("type")
    if node_type == "scalar":
        return ScalarNode(float(data["value"]))
    if node_type == "field":
        return Factor(str(data["name"]))
    if node_type == "op":
        children = [deserialize(child) for child in data.get("children", [])]
        return OpNode(str(data["op_name"]), children, data.get("params") or {})
    raise ValueError(f"未知 DAG 节点类型: {node_type!r}")


def topological_order(root: Node) -> list[Node]:
    """拓扑排序; 同时检测环。"""
    order: list[Node] = []
    visited: set[str] = set()
    in_progress: set[str] = set()

    def visit(node: Node) -> None:
        node_key = node.key()
        if node_key in visited:
            return
        if node_key in in_progress:
            raise FactorDAGCycleError(f"DAG 含环, 节点 key={node_key}")
        in_progress.add(node_key)
        for dep in node.dependencies():
            visit(dep)
        in_progress.discard(node_key)
        visited.add(node_key)
        order.append(node)

    visit(root)
    return order
