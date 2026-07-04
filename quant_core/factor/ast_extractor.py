"""多因子 AST 拆散工具。

从含多个因子的 factor.py 中提取单个 factor_code 对应的声明,
保留共享 imports 和被目标声明引用的 module-level helpers。

双形态支持:
- class 形态: ``class Xxx(BaseFactor): factor_code = "..."`` — 提取后可 rename_to
- function 形态: ``@factor_def(factor_code="...", ...)`` 装饰的函数 — 不改名
  (standard 包入口 = 模块级函数名, load_factor_classes 不依赖 "Factor" 名);
  装饰器表达式引用的常量 / helper / import 与 class 形态同机制保留
  (_collect_names_used 用 ast.walk, decorator_list 天然在遍历范围内)。
"""

from __future__ import annotations

import ast
from typing import Set

from quant_core.factor.ast_decorator import find_factor_code, find_factor_def_call


def _collect_names_used(node: ast.AST) -> Set[str]:
    """递归收集 AST 节点中引用的所有 Name 标识符。"""
    names: Set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name):
            names.add(child.value.id)
    return names


def _find_factor_code(class_node: ast.ClassDef) -> str | None:
    """从 ClassDef 的 body 中提取 factor_code 字面量赋值。"""
    for stmt in class_node.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "factor_code":
                    if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                        return stmt.value.value
    return None


def _find_factor_code_any(node: ast.stmt) -> str | None:
    """双形态 factor_code 提取: ClassDef 读类体; 装饰器函数读 keyword 字面量。"""
    if isinstance(node, ast.ClassDef):
        return _find_factor_code(node)
    call = find_factor_def_call(node)
    if call is not None:
        return find_factor_code(call)
    return None


def extract_single_factor_class(
    source_code: str,
    target_factor_code: str,
    *,
    rename_to: str = "Factor",
) -> str:
    """从多因子 source_code 中提取单个 factor_code 对应的声明 (class 或装饰器函数)。

    Parameters
    ----------
    source_code : str
        完整的 factor.py 源码
    target_factor_code : str
        目标 factor_code (大写, 如 "HF_TECH_MONEY_FLOW_HF_DECAY")
    rename_to : str
        输出类名 (默认 "Factor"); 仅对 class 形态生效, 装饰器函数不改名

    Returns
    -------
    str
        完整可执行的单因子 factor.py 源码

    Raises
    ------
    ValueError
        目标 factor_code 未在源码中找到
    """
    tree = ast.parse(source_code)

    imports: list[ast.stmt] = []
    factor_defs: list[ast.stmt] = []  # 因子声明候选 (ClassDef 或 @factor_def 函数)
    top_level_defs: list[ast.stmt] = []
    top_level_names: dict[str, ast.stmt] = {}

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(node)
        elif isinstance(node, ast.ClassDef):
            if _find_factor_code(node):
                factor_defs.append(node)
            else:
                top_level_defs.append(node)
                top_level_names[node.name] = node
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # 装饰器因子归入目标候选, 不当作 helper (否则会被误内联进别的因子)
            if find_factor_def_call(node) is not None:
                factor_defs.append(node)
            else:
                top_level_defs.append(node)
                top_level_names[node.name] = node
        elif isinstance(node, ast.Assign):
            top_level_defs.append(node)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    top_level_names[target.id] = node
        elif isinstance(node, ast.AnnAssign):
            top_level_defs.append(node)
            if isinstance(node.target, ast.Name):
                top_level_names[node.target.id] = node

    target: ast.stmt | None = None
    for candidate in factor_defs:
        if _find_factor_code_any(candidate) == target_factor_code:
            target = candidate
            break

    if target is None:
        available = [_find_factor_code_any(c) for c in factor_defs]
        raise ValueError(
            f"factor_code '{target_factor_code}' 未在源码中找到。"
            f"可用: {[a for a in available if a]}"
        )

    names_used = _collect_names_used(target)
    needed_helpers: list[ast.stmt] = []
    resolved: Set[str] = set()

    def resolve(name: str) -> None:
        if name in resolved or name not in top_level_names:
            return
        resolved.add(name)
        helper = top_level_names[name]
        helper_names = _collect_names_used(helper)
        for dep_name in helper_names:
            resolve(dep_name)
        needed_helpers.append(helper)

    for name in names_used:
        resolve(name)

    ordered_helpers = [h for h in top_level_defs if h in needed_helpers]

    form = "class"
    if isinstance(target, ast.ClassDef):
        if rename_to and target.name != rename_to:
            target = _rename_class(target, rename_to)
    else:
        form = "function"  # 装饰器因子不改名 (入口 = 模块级函数名)

    output_nodes = imports + ordered_helpers + [target]
    lines: list[str] = []
    for node in output_nodes:
        try:
            lines.append(ast.unparse(node))
        except Exception:
            segment = ast.get_source_segment(source_code, node)
            if segment:
                lines.append(segment)
            else:
                lines.append(f"# [AST unparse failed for {type(node).__name__}]")

    header = (
        f'"""\nFactor: {target_factor_code}\n'
        f'Form: {form}\n'
        f'Extracted from multi-factor source by ast_extractor.\n"""\n'
    )
    return header + "\n\n".join(lines) + "\n"


def _rename_class(cls: ast.ClassDef, new_name: str) -> ast.ClassDef:
    """返回类名已更改的 ClassDef 副本 (浅拷贝)。"""
    import copy
    new_cls = copy.deepcopy(cls)
    new_cls.name = new_name
    return new_cls
