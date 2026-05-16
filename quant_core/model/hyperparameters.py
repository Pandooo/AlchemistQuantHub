"""quant_core.model.hyperparameters — 安全改写 model.py 内 hyperparameters 类属性.

用 AST 解析 + 重渲染替换, 比正则更稳健 (容忍嵌套字典 / 多行 / 字符串中含 "weights" 等
干扰). 替换 BaseModel 子类的 hyperparameters 类属性中指定 key 的值; 其他 key 不动.

典型场景: model-train skill 训练完毕, 把 best_weights 回写到 model.py 类属性, 后续
predict() 复算时拿得到.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any


def write_hyperparameters(
    model_path: Path | str,
    updates: dict[str, Any],
    *,
    class_name: str | None = None,
) -> None:
    """改写 model.py 内 BaseModel 子类的 hyperparameters 字典.

    Args:
        model_path: model.py 路径
        updates: 要写入的 key→value 映射 (e.g. {"weights": {"MOM_20": 0.6, "VOL_60": -0.4}})
                 会与原 hyperparameters dict merge (相同 key 覆盖, 其他 key 保留).
        class_name: 指定要改的类名; None 时自动选第一个 BaseModel 子类.

    Raises:
        ValueError: 找不到目标类 / 找不到 hyperparameters 字段
    """
    path = Path(model_path)
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)

    target = _find_target_class(tree, class_name)
    if target is None:
        raise ValueError(
            f"write_hyperparameters: 在 {path} 未找到 BaseModel 子类"
            + (f" {class_name!r}" if class_name else "")
        )

    hp_assign = _find_hyperparameters_assign(target)
    if hp_assign is None:
        raise ValueError(
            f"write_hyperparameters: 类 {target.name} 缺 hyperparameters = {{...}} 类属性"
        )

    old_dict = _literal_eval_dict(hp_assign.value)
    merged = {**old_dict, **updates}

    new_node = ast.parse(f"hyperparameters = {merged!r}").body[0]
    # 保持原行号便于 diff 可读
    new_node.value.lineno = hp_assign.value.lineno
    new_node.value.col_offset = hp_assign.value.col_offset

    # 用 ast.unparse 重渲染整个模块 (保留逻辑结构, 格式化由 ast 决定)
    # 替换 target class 内的 hp_assign 节点
    for i, stmt in enumerate(target.body):
        if stmt is hp_assign:
            target.body[i] = new_node
            break

    ast.fix_missing_locations(tree)
    new_text = ast.unparse(tree)
    path.write_text(new_text + ("\n" if not new_text.endswith("\n") else ""), encoding="utf-8")


def read_hyperparameters(
    model_path: Path | str,
    *,
    class_name: str | None = None,
) -> dict[str, Any]:
    """读取 model.py 内 BaseModel 子类的 hyperparameters 字典 (静态解析, 不 import).

    供 align skill / experience 检索 用.
    """
    path = Path(model_path)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    target = _find_target_class(tree, class_name)
    if target is None:
        raise ValueError(f"read_hyperparameters: 在 {path} 未找到 BaseModel 子类")
    hp_assign = _find_hyperparameters_assign(target)
    if hp_assign is None:
        return {}
    return _literal_eval_dict(hp_assign.value)


# ── internal ────────────────────────────────────────────────────────────────


def _find_target_class(tree: ast.Module, class_name: str | None) -> ast.ClassDef | None:
    candidates: list[ast.ClassDef] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        # 启发式: bases 含 "BaseModel" 或 "Base" 后缀
        base_names = [_base_name(b) for b in node.bases]
        if any(b == "BaseModel" or (b and b.endswith("BaseModel")) for b in base_names):
            candidates.append(node)
    if class_name:
        for c in candidates:
            if c.name == class_name:
                return c
        return None
    return candidates[0] if candidates else None


def _base_name(b: ast.expr) -> str | None:
    if isinstance(b, ast.Name):
        return b.id
    if isinstance(b, ast.Attribute):
        return b.attr
    return None


def _find_hyperparameters_assign(cls: ast.ClassDef) -> ast.Assign | None:
    for stmt in cls.body:
        if isinstance(stmt, ast.Assign):
            for tgt in stmt.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "hyperparameters":
                    return stmt
        # 也容忍 AnnAssign (hyperparameters: dict = {...})
        if isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == "hyperparameters":
                if stmt.value is not None:
                    fake_assign = ast.Assign(
                        targets=[stmt.target], value=stmt.value,
                        lineno=stmt.lineno, col_offset=stmt.col_offset,
                    )
                    return fake_assign
    return None


def _literal_eval_dict(node: ast.expr) -> dict[str, Any]:
    if not isinstance(node, (ast.Dict, ast.Call)):
        # 容忍非字典 (返回空), 用户自行决定如何处理
        return {}
    try:
        val = ast.literal_eval(node)
    except Exception:  # noqa: BLE001
        return {}
    return val if isinstance(val, dict) else {}
