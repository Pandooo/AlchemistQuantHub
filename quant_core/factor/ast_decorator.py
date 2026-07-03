"""AST 层双形态归一 — factor_def 装饰器因子的静态解析共享 helper (纯 stdlib).

★ 背景: factor.py 有两种等价声明形态 —
  class 形态:   ``class Factor(BaseFactor): factor_code = "..."`` (类体字面量)
  function 形态: ``@factor_def(factor_code="...", ...)`` (装饰器 keyword 字面量)
所有 AST 消费者 (StateIndex scanner / ast_extractor / meta_sync / validators /
skill 脚本 / web router) 对 function 形态的识别统一走本模块, 不各自散写。

★ 纪律: 本模块只依赖标准库 ast — StateIndex scanner 等轻依赖调用方可以
延迟导入本模块而不牵入 pandas 系重依赖 (quant_core.factor.__init__ 很重,
调用方应 ``from quant_core.factor import ast_decorator`` 于函数体内延迟导入)。

可解析子集约束 (与 factor/README.md 双形态约束表同步):
- 元数据 keyword (factor_code/factor_name/author/version/category/market/
  frequency/description/origin) 必须是 str 字面量, 或模块级 str 常量 Name
- dependencies 必须是内联 Tuple/List (元素为 Dependency(...) 调用或 str 字面量),
  或引用模块级 tuple 常量的 Name
- masks/post_processing/inject_universe/universe/arg_mode/class_name 不受限
  (不进 StateIndex 静态视图, runtime 由动态加载覆盖)
"""

from __future__ import annotations

import ast
from typing import Iterator

# 识别的装饰器名 (Name 直呼或 Attribute 尾名, 如 qf.factor_def)
FACTOR_DEF_NAMES: tuple[str, ...] = ("factor_def",)

# 进入 StateIndex / meta 同步的元数据 keyword (与 BaseFactor 类属性同名)
META_KEYWORDS: tuple[str, ...] = (
    "factor_code", "factor_name", "author", "version", "category",
    "market", "frequency", "description", "origin",
)


def find_factor_def_call(node: ast.AST) -> ast.Call | None:
    """若 node 是被 @factor_def(...) 装饰的 (Async)FunctionDef, 返回该装饰器 Call。"""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    for dec in node.decorator_list:
        if not isinstance(dec, ast.Call):
            continue
        func = dec.func
        if isinstance(func, ast.Name) and func.id in FACTOR_DEF_NAMES:
            return dec
        if isinstance(func, ast.Attribute) and func.attr in FACTOR_DEF_NAMES:
            return dec
    return None


def iter_factor_def_functions(
    tree: ast.Module,
) -> Iterator[tuple[ast.FunctionDef | ast.AsyncFunctionDef, ast.Call]]:
    """遍历模块顶层, 产出 (被装饰函数节点, factor_def Call) 对。"""
    for node in tree.body:
        call = find_factor_def_call(node)
        if call is not None:
            yield node, call  # type: ignore[misc]


def factor_def_keywords(call: ast.Call) -> dict[str, ast.expr]:
    """装饰器调用的 keyword 名 → 值表达式 AST (不求值)。"""
    return {kw.arg: kw.value for kw in call.keywords if kw.arg}


def str_keyword(call: ast.Call, name: str) -> str | None:
    """提取 keyword 的 str 字面量值; 非字面量 (Name/表达式) 返回 None。"""
    value = factor_def_keywords(call).get(name)
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    return None


def find_factor_code(call: ast.Call) -> str | None:
    """装饰器调用中的 factor_code str 字面量 (拆包 / 定位场景的锚点)。"""
    return str_keyword(call, "factor_code")


def is_factor_class(node: ast.ClassDef) -> bool:
    """class 形态判据 (与 scanner 现行为一致): 名为 Factor 或 bases 含 BaseFactor。"""
    return node.name == "Factor" or any(
        (isinstance(b, ast.Name) and b.id == "BaseFactor")
        or (isinstance(b, ast.Attribute) and b.attr == "BaseFactor")
        for b in node.bases
    )


def first_docstring_line(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """函数 docstring 首个非空行 (与 functional._first_docstring_line 同语义)。"""
    doc = ast.get_docstring(node) or ""
    for line in doc.splitlines():
        line = line.strip()
        if line:
            return line
    return ""
