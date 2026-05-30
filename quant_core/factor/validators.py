"""factor validators — 因子代码合规校验

任何外部 factor 源码 (research / standard 入库) 进入 quant_core 前必经一关:
- AST 扫描禁用 import (subprocess / socket / requests / db_connection*)
- 禁用系统调用 (system / popen)
- ★ AST 扫描禁止前视调用 (.shift(<负数>) — calc 内偷窥未来)
- 元信息完整性 (factor_code / name / author / version / category / market / frequency / description)
- calc 签名: calc(self, data) 或 calc(self, data, *, data_meta=None); 返回值必须是 pd.Series (运行期由 execute_factor 强制, 这里静态扫常见违规)

接入 factor-construct / factor-standard skill 的 AST 静态合规检查.

★ 安全模型补充 (1.0.0a10):
- BaseFactor.calc(data, *, data_meta=None) 必返 pd.Series. 返 DataFrame / 其他类型在 execute_factor 阶段抛 TypeError.
- calc(data) 拿到的 data[field] 是已切片到 [T-window+1, T] 的 DataFrame, 物理上不含未来数据.
- data_meta (可选) 由 execute_factor 自动收集, 含各字段 resample 前的原始频率/index (FieldMeta).
- 但若 calc 内部仍调 `.shift(-N)`, 在 window 长度 > N 时会把 window 内的"近端"值挪到"远端" — 这是误用而非前视, 但容易导致行为异常, 这里静态告警.
"""

from __future__ import annotations

import ast
import inspect

from quant_core.factor.base import BaseFactor


REQUIRED_FIELDS = (
    "factor_code",
    "factor_name",
    "author",
    "version",
    "category",
    "market",
    "frequency",
    "description",
)

DISALLOWED_IMPORTS = {
    "db_connection",
    "db_connection_dev",
    "db_connection_pro",
    "subprocess",
    "socket",
    "requests",
}

DISALLOWED_CALLS = {"system", "popen"}

# origin 合法取值 (与 StateIndex 同步).
# matrix_derived: matrix 字段直接公式衍生 (默认)
# research_replication: 研报/论文复现
# self_built: 自研因子 (有明确创新点, 不来自他人研究)
# third_party_score: 外部第三方仅交付 score.parquet, 无可复算 calc 逻辑.
ALLOWED_ORIGINS = {"matrix_derived", "research_replication", "self_built", "third_party_score"}


def validate_factor(source_code: str, factor_cls: type[BaseFactor]) -> list[str]:
    """合规检查; 返回错误列表 (空 list = 通过)。"""
    errors = _validate_source(source_code)
    errors.extend(_validate_class(factor_cls))
    errors.extend(_validate_origin_explicit(source_code, factor_cls))
    return errors


def _validate_origin_explicit(source_code: str, factor_cls: type[BaseFactor]) -> list[str]:
    """强制每个 Factor 子类显式声明 origin (不允许走基类默认 'matrix_derived').

    ★ 2026-05-12 v2 架构升级: origin 是 standard 入库 / 拆散 / 命名注册 / FactorRunner 拓扑
    排序的核心元信息, 不能用基类默认值含混混过. AST 扫描每个 BaseFactor 子类 body, 必须含
    `origin = "research_replication" | "matrix_derived" | "self_built" | "third_party_score"` 字面量赋值.
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return []  # 源码已 syntax error, 不在此处报
    errors: list[str] = []
    seen_origin_classes: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for stmt in node.body:
                if (isinstance(stmt, ast.Assign)
                        and len(stmt.targets) == 1
                        and isinstance(stmt.targets[0], ast.Name)
                        and stmt.targets[0].id == "origin"):
                    if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                        seen_origin_classes.add(node.name)
                    break
                if (isinstance(stmt, ast.AnnAssign)
                        and isinstance(stmt.target, ast.Name)
                        and stmt.target.id == "origin"
                        and stmt.value is not None
                        and isinstance(stmt.value, ast.Constant)):
                    seen_origin_classes.add(node.name)
                    break
    if factor_cls.__name__ not in seen_origin_classes:
        errors.append(
            f"{factor_cls.__name__} 必须在类体内显式声明 origin "
            f"(取值 {sorted(ALLOWED_ORIGINS)}); 不允许走基类默认值"
        )
    return errors


def _validate_source(source_code: str) -> list[str]:
    tree = ast.parse(source_code)
    errors: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in DISALLOWED_IMPORTS:
                    errors.append(f"禁止导入模块: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]
            if module in DISALLOWED_IMPORTS:
                errors.append(f"禁止导入模块: {node.module}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if attr in DISALLOWED_CALLS:
                errors.append(f"禁止调用系统接口: {attr}()")
            # ★ 前视语义检测: .shift(<负数常量>) / .shift(periods=<负数常量>)
            if attr == "shift":
                shift_arg = _extract_shift_arg(node)
                if shift_arg is not None and shift_arg < 0:
                    errors.append(
                        f".shift({shift_arg}) 在 calc 内属于前视语义 (把未来值挪到当前行); "
                        "若需未来收益评估, 由 FactorRunner 在 IC 计算阶段处理, 不应进 calc"
                    )
            # ★ 反向填充 (bfill / backfill / fillna(method='bfill')) — 用未来值填过去, 前视
            if attr in {"bfill", "backfill"}:
                errors.append(
                    f".{attr}() 用未来值填过去 NaN, 属于前视语义; 如需补缺请用 ffill / 业务指定值"
                )
            if attr == "fillna":
                method_val = _extract_kwarg_const(node, "method")
                if isinstance(method_val, str) and method_val.lower() in {"bfill", "backfill"}:
                    errors.append(
                        f".fillna(method={method_val!r}) 等价 bfill, 用未来值填过去, 属于前视"
                    )
            # ★ merge 调用 — calc 内不应自做 merge (推荐用 data[field] 索引), 强制显式 on/left_index
            if attr == "merge":
                has_left_index = _extract_kwarg_const(node, "left_index") is True
                has_on = (
                    _extract_kwarg_const(node, "on") is not None
                    or _extract_kwarg_const(node, "left_on") is not None
                )
                if not has_left_index and not has_on:
                    errors.append(
                        ".merge(...) 缺 on / left_on / left_index 显式声明, 易引入未对齐时间戳; "
                        "calc 内推荐用 data[field] 索引获取已切片矩阵, 不应自做 merge"
                    )
    return errors


def _extract_kwarg_const(call_node: ast.Call, key: str):
    """从调用的 keyword 参数中提取常量值 (str/int/bool/None)。"""
    for kw in call_node.keywords:
        if kw.arg == key and isinstance(kw.value, ast.Constant):
            return kw.value.value
    return None


def _extract_shift_arg(call_node: ast.Call) -> int | None:
    """从 .shift(...) 调用中提取常量 periods 参数. 提取不到返回 None (变量参数等)。"""
    # 位置参数
    if call_node.args:
        first = call_node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, int):
            return first.value
        if isinstance(first, ast.UnaryOp) and isinstance(first.op, ast.USub) and isinstance(first.operand, ast.Constant) and isinstance(first.operand.value, int):
            return -first.operand.value
    # 关键字参数 periods=
    for kw in call_node.keywords:
        if kw.arg == "periods":
            if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, int):
                return kw.value.value
            if isinstance(kw.value, ast.UnaryOp) and isinstance(kw.value.op, ast.USub) and isinstance(kw.value.operand, ast.Constant) and isinstance(kw.value.operand.value, int):
                return -kw.value.operand.value
    return None


def _validate_class(factor_cls: type[BaseFactor]) -> list[str]:
    errors: list[str] = []
    if not issubclass(factor_cls, BaseFactor):
        return ["Factor 类必须继承 BaseFactor"]

    metadata = factor_cls.metadata()
    for name in REQUIRED_FIELDS:
        if not getattr(metadata, name):
            errors.append(f"缺少元信息字段: {name}")

    if metadata.origin not in ALLOWED_ORIGINS:
        errors.append(
            f"origin={metadata.origin!r} 不在合法取值 {sorted(ALLOWED_ORIGINS)} 内"
        )

    calc = getattr(factor_cls, "calc", None)
    if calc is None or calc is BaseFactor.calc:
        errors.append("缺少 calc() 方法")
    else:
        parameters = list(inspect.signature(calc).parameters)
        if parameters not in (["self", "data"], ["self", "data", "data_meta"]):
            errors.append("calc() 必须定义为 calc(self, data) 或 calc(self, data, *, data_meta=None)")
    return errors
