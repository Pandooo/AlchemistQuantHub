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
    if getattr(factor_cls, "__factor_def__", False):
        errors.extend(_validate_factor_def_literals(source_code, factor_cls))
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
        # function 形态: origin 在 @factor_def keyword 中显式声明 (装饰期已强制必填,
        # 此处只校验它是 AST 可见的 str 字面量 — 与 class 形态"类体字面量"同级要求)
        if getattr(factor_cls, "__factor_def__", False):
            call = _find_factor_def_call_for(tree, factor_cls)
            if call is not None:
                from quant_core.factor.ast_decorator import str_keyword

                if str_keyword(call, "origin") in ALLOWED_ORIGINS:
                    return errors
            errors.append(
                f"{factor_cls.__name__} (@factor_def) 的 origin 必须是装饰器内的字符串字面量 "
                f"(取值 {sorted(ALLOWED_ORIGINS)}); 不允许变量/表达式"
            )
            return errors
        errors.append(
            f"{factor_cls.__name__} 必须在类体内显式声明 origin "
            f"(取值 {sorted(ALLOWED_ORIGINS)}); 不允许走基类默认值"
        )
    return errors


def _find_factor_def_call_for(tree: ast.Module, factor_cls: type[BaseFactor]) -> ast.Call | None:
    """在模块顶层定位 factor_cls 对应的 @factor_def 调用 (按 factor_code 字面量锚定;
    单装饰器文件退化为唯一候选)。"""
    from quant_core.factor.ast_decorator import find_factor_code, iter_factor_def_functions

    candidates = list(iter_factor_def_functions(tree))
    for _fn, call in candidates:
        if find_factor_code(call) == factor_cls.factor_code:
            return call
    if len(candidates) == 1:
        return candidates[0][1]
    return None


# @factor_def 的「可解析字面量子集」— 这些 keyword 进 StateIndex / meta 同步,
# 必须是 str 字面量或模块级 str 常量 Name; 违反 → construct CP0 / standard 门禁报错
_FACTOR_DEF_LITERAL_KEYS = (
    "factor_code", "factor_name", "author", "version", "category",
    "market", "frequency", "description", "origin",
)


def _validate_factor_def_literals(
    source_code: str, factor_cls: type[BaseFactor]
) -> list[str]:
    """function 形态可解析子集校验 (AST 静态可见性, 防 StateIndex 静默失明).

    - 元数据 keyword: str 字面量 或 模块级 str 常量 Name
    - dependencies: 内联 Tuple/List (元素 Dependency(...)/str 字面量) 或模块级常量 Name;
      并做 AST/runtime 依赖数对拍 (AST 解析出的 dep 数 != 生成类 dependencies 数 → 报错)
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return []
    from quant_core.factor.ast_decorator import factor_def_keywords

    call = _find_factor_def_call_for(tree, factor_cls)
    if call is None:
        return [
            f"{factor_cls.__name__} (@factor_def) 在源码中找不到对应装饰器调用 — "
            "factor_code 必须是装饰器内的字符串字面量"
        ]
    errors: list[str] = []
    module_str_consts: set[str] = set()
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            module_str_consts.add(node.targets[0].id)

    kws = factor_def_keywords(call)
    for key in _FACTOR_DEF_LITERAL_KEYS:
        node = kws.get(key)
        if node is None:
            continue  # 缺省走 runtime 默认 (factor_name/description 等), REQUIRED_FIELDS 另查
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            continue
        if isinstance(node, ast.Name) and node.id in module_str_consts:
            continue
        errors.append(
            f"@factor_def({factor_cls.factor_code}): 参数 {key} 必须是 str 字面量或"
            "模块级 str 常量 (StateIndex AST 扫描不可见的表达式会导致元数据失明)"
        )

    deps_node = kws.get("dependencies")
    if deps_node is not None and not isinstance(deps_node, (ast.Tuple, ast.List, ast.Name)):
        errors.append(
            f"@factor_def({factor_cls.factor_code}): dependencies 必须是内联 Tuple/List "
            "或模块级常量引用 (Name)"
        )
    else:
        # AST/runtime 依赖数对拍 — 复用 StateIndex scanner 的解析器保证同一口径
        from quant_core.state_index.scanner import _extract_factor_meta_from_source

        ast_deps = _extract_factor_meta_from_source(source_code).get("_dependencies", [])
        runtime_deps = factor_cls.definition().dependencies
        if len(ast_deps) != len(runtime_deps):
            errors.append(
                f"@factor_def({factor_cls.factor_code}): AST 解析出 {len(ast_deps)} 个依赖, "
                f"runtime 实际 {len(runtime_deps)} 个 — dependencies 含 AST 不可解析元素 "
                "(仅支持 Dependency(...) 调用 / str 字面量 / 模块级常量)"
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
