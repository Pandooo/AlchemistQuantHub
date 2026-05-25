"""多因子 AST 拆散工具。

从含多个 Factor 类的 factor.py 中提取单个 factor_code 对应的类,
保留共享 imports 和被目标类引用的 module-level helpers。
"""

from __future__ import annotations

import ast
import textwrap
from typing import Set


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


def extract_single_factor_class(
    source_code: str,
    target_factor_code: str,
    *,
    rename_to: str = "Factor",
) -> str:
    """从多 Factor 类的 source_code 中提取单个 factor_code 对应的类。

    Parameters
    ----------
    source_code : str
        完整的 factor.py 源码
    target_factor_code : str
        目标 factor_code (大写, 如 "HF_TECH_MONEY_FLOW_HF_DECAY")
    rename_to : str
        输出类名 (默认 "Factor")

    Returns
    -------
    str
        完整可执行的单类 factor.py 源码

    Raises
    ------
    ValueError
        目标 factor_code 未在源码中找到
    """
    tree = ast.parse(source_code)

    imports: list[ast.stmt] = []
    class_defs: list[ast.ClassDef] = []
    top_level_defs: list[ast.stmt] = []
    top_level_names: dict[str, ast.stmt] = {}

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(node)
        elif isinstance(node, ast.ClassDef):
            if _find_factor_code(node):
                class_defs.append(node)
            else:
                top_level_defs.append(node)
                top_level_names[node.name] = node
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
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

    target_class: ast.ClassDef | None = None
    for cls in class_defs:
        fc = _find_factor_code(cls)
        if fc == target_factor_code:
            target_class = cls
            break

    if target_class is None:
        available = [_find_factor_code(c) for c in class_defs]
        raise ValueError(
            f"factor_code '{target_factor_code}' 未在源码中找到。"
            f"可用: {[a for a in available if a]}"
        )

    names_used = _collect_names_used(target_class)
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

    if rename_to and target_class.name != rename_to:
        target_class = _rename_class(target_class, rename_to)

    output_nodes = imports + ordered_helpers + [target_class]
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
        f'Extracted from multi-factor source by ast_extractor.\n"""\n'
    )
    return header + "\n\n".join(lines) + "\n"


def _rename_class(cls: ast.ClassDef, new_name: str) -> ast.ClassDef:
    """返回类名已更改的 ClassDef 副本 (浅拷贝)。"""
    import copy
    new_cls = copy.deepcopy(cls)
    new_cls.name = new_name
    return new_cls
