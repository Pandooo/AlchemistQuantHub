"""ops/<user> 个人算子内联器 — standard 入库 P5 standalone 的确定性工具.

★ 背景: 研究员在 `ops/<user>/` 维护个人算子 (纯函数库), research 期 factor.py 用
``from ops.<user> import fn`` 引用。standard 包必须 standalone (P5 铁律 — 单文件
spec_from_file_location 加载, 不允许依赖 workspace 局部代码), 因此 standardize
入库时把被引函数/常量的源码内联为 factor.py 的同文件 module-level helper。

★ 策略: 宁拒绝不错内联 — 任何超出可内联子集的形态 (类 / 被装饰函数 / re-export /
as 重命名 / 通配 import / 属性链式 import / 引用 quant_core·research / 名字冲突 /
递归超深) 一律 raise OpsInlineError 要求手工处理, 绝不产出语义可疑的内联结果。

可内联子集:
- ``from ops.<user>[.mod] import a, b``  (显式名, 无 as, 无 *)
- 目标符号 = ops 模块内 module-level 的裸 FunctionDef 或字面量常量 Assign
- 闭包递归: 同文件 helper/常量 / 跨 ops 文件 ``from ops.x import y`` / 三方库 import
  (numpy/pandas/scipy 等, 语句合并去重)
"""

from __future__ import annotations

import ast
import builtins
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# ops 模块内不允许被内联闭包引用的顶层包 (standard standalone 边界)
_FORBIDDEN_ROOTS = {"quant_core", "factor", "strategy", "web", "agent", "common", "data"}

__all__ = ["OpsInlineError", "inline_ops_imports", "collect_ops_module_files"]


class OpsInlineError(RuntimeError):
    """ops 内联失败 — 形态超出可内联子集, 需要手工处理。"""


def inline_ops_imports(
    source_code: str,
    *,
    repo_root: Path | None = None,
    max_depth: int = 5,
) -> tuple[str, list[str]]:
    """把 factor.py 中 ``from ops.* import ...`` 的被引符号内联为同文件 helper.

    Returns
    -------
    (new_source, inlined_symbols)
        无 ops import 时原样返回 ``(source_code, [])``。

    Raises
    ------
    OpsInlineError
        形态超出可内联子集 (见模块 docstring)。
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    tree = ast.parse(source_code)

    ops_imports: list[tuple[ast.ImportFrom, str, list[str]]] = []
    factor_top_names: set[str] = set()
    last_import_end = 0

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            last_import_end = max(last_import_end, node.end_lineno or node.lineno)
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "ops" or alias.name.startswith("ops."):
                    raise OpsInlineError(
                        f"`import {alias.name}` 属性链式引用不支持 — "
                        "请改为 `from ops.<user> import <fn>` 显式名引用"
                    )
                factor_top_names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level == 0 and (mod == "ops" or mod.startswith("ops.")):
                if mod == "ops":
                    raise OpsInlineError(
                        "`from ops import ...` 缺 <user> 命名空间 — "
                        "请用 `from ops.<user> import <fn>`"
                    )
                names: list[str] = []
                for alias in node.names:
                    if alias.name == "*":
                        raise OpsInlineError(f"`from {mod} import *` 通配引用不支持")
                    if alias.asname and alias.asname != alias.name:
                        raise OpsInlineError(
                            f"`from {mod} import {alias.name} as {alias.asname}` — "
                            "as 重命名不支持 (内联保持原名, 请去掉 as)"
                        )
                    names.append(alias.name)
                ops_imports.append((node, mod, names))
            else:
                for alias in node.names:
                    factor_top_names.add(alias.asname or alias.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            factor_top_names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    factor_top_names.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            factor_top_names.add(node.target.id)

    if not ops_imports:
        return source_code, []

    inliner = _Inliner(root, max_depth=max_depth)
    for _node, mod, names in ops_imports:
        for name in names:
            inliner.require(mod, name)

    # 名字冲突: 内联符号与 factor.py 既有 top-level 名冲突 → 报错要求改名
    requested = {n for _, _, names in ops_imports for n in names}
    conflicts = sorted(inliner.symbol_names() & (factor_top_names - requested))
    if conflicts:
        raise OpsInlineError(
            f"内联符号与 factor.py 既有 top-level 名冲突: {conflicts} — "
            "请重命名 ops 函数或 factor.py 内的同名对象 (不做自动重命名, 保可读性)"
        )

    # 组装: 删 ops import 行, 在最后一个 import 之后插入 (三方 import 合并 + 内联块)
    existing_import_texts = {
        ast.unparse(n) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
    }
    merged_imports = [
        text for text in inliner.needed_import_texts() if text not in existing_import_texts
    ]

    lines = source_code.splitlines(keepends=True)
    remove: set[int] = set()
    for node, _mod, _names in ops_imports:
        for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
            remove.add(ln)

    out_lines: list[str] = []
    for i, line in enumerate(lines, start=1):
        out_lines.append("" if i in remove else line)
        if i == last_import_end:
            block_parts: list[str] = []
            if merged_imports:
                block_parts.append("\n".join(merged_imports))
            block_parts.append(inliner.render_blocks())
            out_lines.append("\n" + "\n\n".join(block_parts) + "\n")

    new_source = "".join(out_lines)
    try:
        ast.parse(new_source)
    except SyntaxError as e:  # pragma: no cover — 防御性校验
        raise OpsInlineError(f"内联产物语法错误 (内联器 bug, 请手工处理): {e}") from e
    return new_source, sorted(requested)


def collect_ops_module_files(
    research_dir: Path,
    *,
    repo_root: Path | None = None,
    max_depth: int = 5,
) -> tuple[list[Path], list[str]]:
    """扫描 research 目录全部 .py 的 ``from ops.* import ...``, 解析被引 ops 模块文件.

    供 handoff-pack 打包携带: 返回 (repo 相对路径列表 排序去重, warnings)。
    含 ops 内部跨文件 import 的递归闭包 + 被引命名空间的 ``__init__.py``。
    缺失模块 / 语法错误记 warning 不中断 (rounds 历史脚本可能有死引用);
    严格校验在 standard 入库的 inline_ops_imports 一侧。
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    warnings: list[str] = []
    files: set[Path] = set()
    pending: list[tuple[str, int]] = []  # (dotted module, depth)
    seen_modules: set[str] = set()

    for py in sorted(research_dir.rglob("*.py")):
        if "__pycache__" in py.parts:
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            warnings.append(f"{py} 解析失败, 跳过 ops 扫描")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                mod = node.module or ""
                if mod.startswith("ops."):
                    pending.append((mod, 0))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "ops" or alias.name.startswith("ops."):
                        warnings.append(
                            f"{py}: `import {alias.name}` 属性链式引用 — handoff 只携带 "
                            "from-import 形态, 请改写 (standard 入库也会被拒)"
                        )

    while pending:
        dotted, depth = pending.pop()
        if dotted in seen_modules:
            continue
        seen_modules.add(dotted)
        if depth > max_depth:
            warnings.append(f"ops 依赖链超 {max_depth} 层: {dotted}, 已截断")
            continue
        parts = dotted.split(".")
        base = root.joinpath(*parts)
        resolved: Path | None = None
        for candidate in (base.with_suffix(".py"), base / "__init__.py"):
            if candidate.exists():
                resolved = candidate
                break
        if resolved is None:
            warnings.append(f"找不到 ops 模块 {dotted} (期望 {base}.py 或 {base}/__init__.py)")
            continue
        files.add(resolved.relative_to(root))
        # 命名空间 __init__.py 一并携带 (接收方 import ops.<user> 需要)
        for i in range(2, len(parts) + 1):
            ns_init = root.joinpath(*parts[:i]) / "__init__.py"
            if ns_init.exists():
                files.add(ns_init.relative_to(root))
        try:
            tree = ast.parse(resolved.read_text(encoding="utf-8"))
        except SyntaxError:
            warnings.append(f"{resolved} 语法错误, 未递归其内部 ops import")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                mod = node.module or ""
                if mod.startswith("ops."):
                    pending.append((mod, depth + 1))

    return sorted(files), warnings


# ---------------------------------------------------------------------------
# 内部
# ---------------------------------------------------------------------------


class _OpsModule:
    """单个 ops 模块的符号表视图 (module-level defs / 常量 / import 映射)。"""

    def __init__(self, dotted: str, path: Path, source: str):
        self.dotted = dotted
        self.path = path
        self.source = source
        self.tree = ast.parse(source)
        self.symbols: dict[str, ast.stmt] = {}
        # name → ("third", import 语句 unparse 文本) | ("ops", 目标模块 dotted)
        self.import_map: dict[str, tuple[str, str]] = {}
        for node in self.tree.body:
            if isinstance(node, ast.FunctionDef):
                self.symbols[node.name] = node
            elif isinstance(node, ast.ClassDef):
                self.symbols[node.name] = node
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        self.symbols[t.id] = node
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                self.symbols[node.target.id] = node
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    bound = alias.asname or alias.name.split(".")[0]
                    root_pkg = alias.name.split(".")[0]
                    if root_pkg == "ops" or root_pkg in _FORBIDDEN_ROOTS:
                        self.import_map[bound] = ("forbidden", alias.name)
                    else:
                        stmt = f"import {alias.name}" + (
                            f" as {alias.asname}" if alias.asname else ""
                        )
                        self.import_map[bound] = ("third", stmt)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                root_pkg = mod.split(".")[0] if mod else ""
                for alias in node.names:
                    bound = alias.asname or alias.name
                    if node.level > 0:
                        self.import_map[bound] = ("forbidden", f"relative:{mod}")
                    elif root_pkg == "ops":
                        if alias.asname and alias.asname != alias.name:
                            self.import_map[bound] = ("forbidden", f"as-rename:{mod}")
                        else:
                            self.import_map[bound] = ("ops", mod)
                    elif root_pkg in _FORBIDDEN_ROOTS:
                        self.import_map[bound] = ("forbidden", mod)
                    else:
                        stmt = f"from {mod} import {alias.name}" + (
                            f" as {alias.asname}" if alias.asname else ""
                        )
                        self.import_map[bound] = ("third", stmt)


class _Inliner:
    def __init__(self, repo_root: Path, *, max_depth: int):
        self.repo_root = repo_root
        self.max_depth = max_depth
        self._modules: dict[str, _OpsModule] = {}
        self._visited: set[tuple[str, str]] = set()
        # 已登记符号: name → (源模块 dotted, 源码文本)
        self._registered: dict[str, tuple[str, str]] = {}
        self._blocks: list[tuple[str, str, str]] = []  # (module dotted, name, 源码)
        self._third_imports: list[str] = []

    # ---- public ----

    def require(self, dotted: str, symbol: str, depth: int = 0) -> None:
        if depth > self.max_depth:
            raise OpsInlineError(
                f"ops 内联递归超过 {self.max_depth} 层 ({dotted}.{symbol}) — "
                "依赖链过深, 请手工整理"
            )
        key = (dotted, symbol)
        if key in self._visited:
            return
        self._visited.add(key)

        mod = self._load(dotted)
        node = mod.symbols.get(symbol)
        if node is None:
            # 符号可能来自该模块的 import (re-export / 跨 ops 文件)
            kind_target = mod.import_map.get(symbol)
            if kind_target is None:
                raise OpsInlineError(
                    f"{dotted} 中找不到 module-level 符号 {symbol!r} — "
                    "仅支持模块顶层的裸函数 / 字面量常量"
                )
            kind, target = kind_target
            if kind == "ops":
                self.require(target, symbol, depth + 1)
                return
            if kind == "third":
                raise OpsInlineError(
                    f"`from {dotted} import {symbol}` 是三方库 re-export — "
                    f"请在 factor.py 直接 `{target}`"
                )
            raise OpsInlineError(
                f"{dotted}.{symbol} 引用了受限模块 ({target}) — "
                f"ops 算子禁止依赖 {sorted(_FORBIDDEN_ROOTS)} / 相对导入"
            )

        if isinstance(node, ast.ClassDef):
            raise OpsInlineError(
                f"{dotted}.{symbol} 是类 — 类不在可内联子集, 请改为纯函数或手工处理"
            )
        if isinstance(node, ast.FunctionDef) and node.decorator_list:
            raise OpsInlineError(
                f"{dotted}.{symbol} 带装饰器 — 被装饰函数不在可内联子集, 请手工处理"
            )
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if value is None or not _is_literal(value):
                raise OpsInlineError(
                    f"{dotted}.{symbol} 不是字面量常量 — 计算型模块级赋值不在可内联子集"
                )

        # 递归解析该符号引用的名字
        for name in sorted(_names_used(node)):
            if name == symbol or name in dir(builtins):
                continue
            if name in mod.symbols:
                self.require(dotted, name, depth + 1)
            elif name in mod.import_map:
                kind, target = mod.import_map[name]
                if kind == "third":
                    if target not in self._third_imports:
                        self._third_imports.append(target)
                elif kind == "ops":
                    self.require(target, name, depth + 1)
                else:
                    raise OpsInlineError(
                        f"{dotted}.{symbol} 引用了受限模块的名字 {name!r} ({target}) — "
                        f"ops 算子禁止依赖 {sorted(_FORBIDDEN_ROOTS)} / 相对导入"
                    )
            # 未解析名字 (全局注入等) 留给产物加载期暴露 — 不在此猜测

        segment = ast.get_source_segment(mod.source, node) or ast.unparse(node)
        prior = self._registered.get(symbol)
        if prior is not None:
            if prior[1] != segment:
                raise OpsInlineError(
                    f"符号名冲突: {symbol!r} 同时来自 {prior[0]} 与 {dotted} 且定义不同 — "
                    "请重命名其一"
                )
            return
        self._registered[symbol] = (dotted, segment)
        self._blocks.append((dotted, symbol, segment))

    def symbol_names(self) -> set[str]:
        return set(self._registered)

    def needed_import_texts(self) -> list[str]:
        return list(self._third_imports)

    def render_blocks(self) -> str:
        parts: list[str] = []
        for dotted, _name, segment in self._blocks:
            rel = dotted.replace(".", "/")
            parts.append(
                f"# --- inlined from {rel}.py (ops 个人算子, P5 standalone) ---\n{segment}"
            )
        return "\n\n\n".join(parts)

    # ---- internal ----

    def _load(self, dotted: str) -> _OpsModule:
        cached = self._modules.get(dotted)
        if cached is not None:
            return cached
        parts = dotted.split(".")
        if parts[0] != "ops" or len(parts) < 2:
            raise OpsInlineError(f"非法 ops 模块引用: {dotted}")
        base = self.repo_root.joinpath(*parts)
        candidates = (base.with_suffix(".py"), base / "__init__.py")
        for path in candidates:
            if path.exists():
                try:
                    source = path.read_text(encoding="utf-8")
                    mod = _OpsModule(dotted, path, source)
                except SyntaxError as e:
                    raise OpsInlineError(f"{dotted} ({path}) 语法错误: {e}") from e
                self._modules[dotted] = mod
                return mod
        raise OpsInlineError(
            f"找不到 ops 模块 {dotted} — 期望 {candidates[0]} 或 {candidates[1]}"
        )


def _names_used(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name):
            names.add(child.value.id)
    return names


def _is_literal(node: ast.expr) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError):
        return False
