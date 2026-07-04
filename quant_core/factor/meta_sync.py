"""Factor 元数据同步工具 — factor.py 类属性重写 + StateIndex 刷新.

事实源:
  - factor.py 中 ``class Factor(BaseFactor)`` 的类属性 (代码事实源)
  - StateIndex SQLite (状态事实源, 由 scanner 从 factor.py 扫入)

支持场景:
  - 仅修改 description/author/origin/factor_name → 不动目录, 改 factor.py + scan
  - factor_code 变化 → 跨 source 唯一性校验, leaf 目录 rename, cache 目录 rename
  - category 变化 → 因子目录整体搬到新 category 下, cache 目录同步搬迁

入口:
  - extract_meta(factor_py) — 双形态 (class Factor 类体 / @factor_def keyword)
  - rewrite_meta_attrs(src, attrs) — 双形态统一重写 (自动分发)
  - rewrite_class_attrs(src, attrs) / rewrite_factor_def_kwargs(src, attrs)
  - check_factor_code_available(new_code, exclude_path=None)
  - plan_relocation(...)
  - execute_relocation(plan)
  - sync_meta(current_factor_code, new_meta, *, allow_relocate=False, ...) — 高层入口

P1: deterministic 计算; web/skill 只负责发起意图, 物理改动收归这里.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from quant_core.factor.ast_decorator import (
    factor_def_keywords,
    iter_factor_def_functions,
    str_keyword,
)
from quant_core.factor.factor_class_registry import (
    DEFAULT_STANDARD_ROOT,
    FactorClassRegistry,
    REPO_ROOT,
    _factor_cache_root,
)
from quant_core.runtime.paths import factor_code_root

META_KEYS: tuple[str, ...] = (
    "factor_code", "factor_name", "category", "origin", "author", "description",
)

# ─────────────────────────────────────────────────────────────────────────
# 抽取 + 重写 factor.py
# ─────────────────────────────────────────────────────────────────────────


def extract_meta(factor_py: Path | str) -> dict[str, str]:
    """从 factor.py 抽 ``class Factor`` 的 6 字段; 缺失字段填空串."""
    src = Path(factor_py).read_text(encoding="utf-8")
    return _extract_from_source(src)


def _extract_from_source(src: str) -> dict[str, str]:
    out = {k: "" for k in META_KEYS}
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return out
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Factor":
            for stmt in node.body:
                if not (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                ):
                    continue
                tgt = stmt.targets[0].id
                if (
                    tgt in META_KEYS
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                ):
                    out[tgt] = stmt.value.value
            return out
    # function 形态回退: 首个 @factor_def(...) 装饰函数的 keyword 字面量
    for _fn, call in iter_factor_def_functions(tree):
        for tgt in META_KEYS:
            val = str_keyword(call, tgt)
            if val is not None:
                out[tgt] = val
        break
    return out


def rewrite_class_attrs(
    src: str, attrs: dict[str, str], *, class_name: str = "Factor"
) -> tuple[str, list[str]]:
    """按字段重写 ``class <class_name>`` 中已有的简单 ``key = "value"`` 赋值.

    保留缩进 / 注释 / 其它成员 / 多行字符串 (跳过, 由 caller 处理).
    返回 ``(new_src, missing)``; missing = AST 找不到该 key 或该 key 是复杂赋值.
    写入前会用 ast.parse 校验新源码, 失败抛 ValueError.
    """
    tree = ast.parse(src)
    present: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and stmt.targets[0].id in attrs
                ):
                    present.add(stmt.targets[0].id)
            break

    out = src
    skipped: set[str] = set()
    for k in list(present):
        v = attrs[k]
        quoted = json.dumps(v, ensure_ascii=False)
        pat = re.compile(
            rf'(?m)^(?P<i>[ \t]+){re.escape(k)}\s*=\s*(?:"[^"\n]*"|\'[^\'\n]*\')\s*$'
        )
        if pat.search(out) is None:
            skipped.add(k)
            continue
        out = pat.sub(
            lambda m, q=quoted, kk=k: f'{m.group("i")}{kk} = {q}', out, count=1
        )

    try:
        ast.parse(out)
    except SyntaxError as e:
        raise ValueError(f"重写后 factor.py 语法错误: {e}") from e

    missing = [k for k in attrs if (k not in present) or (k in skipped)]
    return out, missing


def rewrite_factor_def_kwargs(src: str, attrs: dict[str, str]) -> tuple[str, list[str]]:
    """function 形态重写 — 首个 @factor_def(...) 调用中已有的 str 字面量 keyword.

    基于 AST 节点位置做源码切片替换 (从后往前, 避免 offset 漂移); 保留缩进 /
    注释 / 装饰器其余参数。★ ast 的 col_offset 是 UTF-8 字节偏移, 中文字符串
    (description 等) 必须在 bytes 层替换, 最后统一 decode。
    返回 ``(new_src, missing)``; missing = keyword 缺失或值非 str 字面量。
    写入前会用 ast.parse 校验新源码, 失败抛 ValueError (同 rewrite_class_attrs 防御)。
    """
    tree = ast.parse(src)
    call: ast.Call | None = None
    for _fn, c in iter_factor_def_functions(tree):
        call = c  # standard 包单因子单文件 — 取首个 (与 class 形态取 Factor 类同语义)
        break
    if call is None:
        return src, list(attrs)

    kws = factor_def_keywords(call)
    data = src.encode("utf-8")
    line_starts = [0]
    for line in data.splitlines(keepends=True):
        line_starts.append(line_starts[-1] + len(line))

    def _offset(lineno: int, col: int) -> int:
        return line_starts[lineno - 1] + col

    replacements: list[tuple[int, int, bytes]] = []
    missing: list[str] = []
    for k, v in attrs.items():
        node = kws.get(k)
        if (
            node is None
            or not isinstance(node, ast.Constant)
            or not isinstance(node.value, str)
            or node.end_lineno is None
            or node.end_col_offset is None
        ):
            missing.append(k)
            continue
        start = _offset(node.lineno, node.col_offset)
        end = _offset(node.end_lineno, node.end_col_offset)
        replacements.append((start, end, json.dumps(v, ensure_ascii=False).encode("utf-8")))

    for start, end, new in sorted(replacements, reverse=True):
        data = data[:start] + new + data[end:]
    out = data.decode("utf-8")

    try:
        ast.parse(out)
    except SyntaxError as e:
        raise ValueError(f"重写后 factor.py 语法错误: {e}") from e
    return out, missing


def rewrite_meta_attrs(
    src: str, attrs: dict[str, str], *, class_name: str = "Factor"
) -> tuple[str, list[str]]:
    """双形态统一重写入口 — 自动探测形态分发.

    优先 class 形态 (存在 ``class <class_name>``); 否则若存在 @factor_def 装饰
    函数走 keyword 重写; 都没有则退回 class 路径 (missing 全量返回, 保持旧行为)。
    """
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return rewrite_class_attrs(src, attrs, class_name=class_name)
    has_class = any(
        isinstance(node, ast.ClassDef) and node.name == class_name for node in tree.body
    )
    if not has_class and any(True for _ in iter_factor_def_functions(tree)):
        return rewrite_factor_def_kwargs(src, attrs)
    return rewrite_class_attrs(src, attrs, class_name=class_name)


# ─────────────────────────────────────────────────────────────────────────
# 唯一性校验
# ─────────────────────────────────────────────────────────────────────────


def check_factor_code_available(
    new_code: str,
    *,
    exclude_path: Path | str | None = None,
) -> dict:
    """跨 standard + research 校验 factor_code 是否被占用.

    Args:
      new_code: 候选 factor_code (大小写不敏感).
      exclude_path: 排除的 factor.py 路径 (改名场景: 自身不算冲突).

    Returns:
      {"available": bool, "conflicts": [{factor_code, source, category, version, path}, ...]}
    """
    excl = Path(exclude_path).resolve() if exclude_path else None
    reg = FactorClassRegistry().discover(strict=False)
    conflicts: list[dict] = []
    target = new_code.strip().upper()
    if not target:
        return {"available": False, "conflicts": [], "error": "new_code 为空"}
    for e in reg:
        if e.factor_code.upper() != target:
            continue
        if excl is not None and Path(e.path).resolve() == excl:
            continue
        conflicts.append(
            {
                "factor_code": e.factor_code,
                "source": e.source,
                "category": e.category,
                "version": e.version,
                "path": e.path,
            }
        )
    return {"available": not conflicts, "conflicts": conflicts}


# ─────────────────────────────────────────────────────────────────────────
# 目录搬迁
# ─────────────────────────────────────────────────────────────────────────


def _slug_from_code(factor_code: str) -> str:
    """factor_code → 目录名 slug (小写; 仅大小写转换, 不改字符集)."""
    return factor_code.strip().lower()


@dataclass
class RelocationPlan:
    rename_dir: bool
    move_category: bool
    old_standard_dir: Path        # {paths.factor.code}/<old_cat>/<old_name>/
    new_standard_dir: Path        # {paths.factor.code}/<new_cat>/<new_name>/
    old_cache_dir: Path           # {paths.factor.result}/<old_cat>/<old_name>/
    new_cache_dir: Path
    old_standard_path: Path       # .../v{N}
    new_standard_path: Path

    def is_noop(self) -> bool:
        return not (self.rename_dir or self.move_category)

    def to_dict(self) -> dict:
        d = asdict(self)
        for k, v in list(d.items()):
            if isinstance(v, Path):
                try:
                    d[k] = str(v.relative_to(REPO_ROOT))
                except ValueError:
                    d[k] = str(v)
        return d


def plan_relocation(
    *,
    current_standard_path: Path | str,
    current_factor_code: str,
    current_category: str,
    new_factor_code: str,
    new_category: str,
) -> RelocationPlan:
    """根据当前/目标元字段计算搬迁计划. caller 自行判断 is_noop."""
    cur = Path(current_standard_path)
    if not cur.is_absolute():
        cur = REPO_ROOT / cur
    code_root = factor_code_root()
    try:
        rel_parts = cur.resolve().relative_to(code_root.resolve()).parts
    except ValueError:
        rel_parts = ()
    if len(rel_parts) < 3:
        raise ValueError(
            f"路径不符合 {{paths.factor.code}}/<cat>/<name>/v{{N}} 结构: {current_standard_path}"
        )
    old_cat = rel_parts[-3]
    old_name = rel_parts[-2]
    vdir = rel_parts[-1]

    new_cat_lc = new_category.strip().lower()
    new_name = _slug_from_code(new_factor_code)

    rename_dir = new_name != old_name
    move_category = new_cat_lc != old_cat.lower()

    cache_root = _factor_cache_root()
    return RelocationPlan(
        rename_dir=rename_dir,
        move_category=move_category,
        old_standard_dir=code_root / old_cat / old_name,
        new_standard_dir=code_root / new_cat_lc / new_name,
        old_cache_dir=cache_root / old_cat / old_name,
        new_cache_dir=cache_root / new_cat_lc / new_name,
        old_standard_path=cur,
        new_standard_path=code_root / new_cat_lc / new_name / vdir,
    )


def _git_mv_or_shutil(src: Path, dst: Path) -> str:
    """优先 git mv, 失败 fallback shutil.move. 返回执行方式."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            ["git", "-C", str(REPO_ROOT), "mv", str(src), str(dst)],
            check=True,
            capture_output=True,
            text=True,
        )
        return "git"
    except (subprocess.CalledProcessError, FileNotFoundError):
        shutil.move(str(src), str(dst))
        return "shutil"


def execute_relocation(plan: RelocationPlan) -> dict:
    """物理执行搬迁: standard 目录 → cache 目录; latest symlink 在原 dir 内随之移动."""
    if plan.is_noop():
        return {"moved": False}

    if not plan.old_standard_dir.exists():
        raise FileNotFoundError(f"源目录不存在: {plan.old_standard_dir}")
    if plan.new_standard_dir.exists():
        raise FileExistsError(f"目标已存在 (拒绝覆盖): {plan.new_standard_dir}")

    report: dict[str, Any] = {"moved": True}
    report["standard_via"] = _git_mv_or_shutil(plan.old_standard_dir, plan.new_standard_dir)
    report["from"] = str(plan.old_standard_dir.relative_to(REPO_ROOT))
    report["to"] = str(plan.new_standard_dir.relative_to(REPO_ROOT))

    # cache 目录不跟 git; 用 shutil 直接搬
    cache_moved = False
    if plan.old_cache_dir.exists():
        if plan.new_cache_dir.exists():
            raise FileExistsError(f"目标 cache 目录已存在: {plan.new_cache_dir}")
        plan.new_cache_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(plan.old_cache_dir), str(plan.new_cache_dir))
        cache_moved = True
    report["cache_moved"] = cache_moved

    return report


# ─────────────────────────────────────────────────────────────────────────
# StateIndex 更新
# ─────────────────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────────────────
# 高层入口
# ─────────────────────────────────────────────────────────────────────────


def _resolve_standard_factor(current_factor_code: str) -> tuple[Path, str, str]:
    """通过 FactorClassRegistry 定位 standard factor → (factor_py, standard_path_rel, category)."""
    reg = FactorClassRegistry().discover(strict=False)
    target = current_factor_code.strip().upper()
    for e in reg:
        if e.factor_code.upper() == target and e.source == "standard":
            factor_py = Path(e.path)
            standard_path_rel = str(factor_py.parent.relative_to(REPO_ROOT))
            return factor_py, standard_path_rel, (e.category or "").lower()
    raise KeyError(f"standard factor 未找到: {current_factor_code}")


def detect_relocation(
    current_factor_code: str, new_meta: dict[str, str]
) -> RelocationPlan | None:
    """仅探测 — 返回 plan (含 is_noop 判断), 不写盘.

    可在前端 "保存预览" 阶段调用以决定是否需要二次确认.
    """
    factor_py, standard_path_rel, current_category = _resolve_standard_factor(
        current_factor_code
    )
    plan = plan_relocation(
        current_standard_path=standard_path_rel,
        current_factor_code=current_factor_code,
        current_category=current_category,
        new_factor_code=new_meta["factor_code"],
        new_category=new_meta["category"],
    )
    return None if plan.is_noop() else plan


def sync_meta(
    current_factor_code: str,
    new_meta: dict[str, str],
    *,
    rewrite_factor_py: bool = True,
    allow_relocate: bool = False,
) -> dict:
    """高层入口 — 元字段同步到 factor.py + StateIndex, 必要时执行目录搬迁.

    1. 定位 standard factor
    2. 探测是否需 relocate (factor_code 改名 / category 变更)
    3. 若需 relocate 但 allow_relocate=False → 返回 {ok:False, needs_confirmation:True, plan}
    4. 改名 → factor_code 唯一性校验 (排除自身)
    5. 重写 factor.py (rewrite_factor_py=True)
    7. 执行 relocation
    8. 触发 StateIndex 全量扫描

    Returns:
      详细的 sync 报告.
    """
    factor_py, standard_path_rel, current_category = _resolve_standard_factor(
        current_factor_code
    )

    rename = new_meta["factor_code"].strip().upper() != current_factor_code.upper()
    category_change = new_meta["category"].strip().lower() != current_category
    needs_relocate = rename or category_change

    plan = plan_relocation(
        current_standard_path=standard_path_rel,
        current_factor_code=current_factor_code,
        current_category=current_category,
        new_factor_code=new_meta["factor_code"],
        new_category=new_meta["category"],
    )

    if needs_relocate and not allow_relocate:
        return {
            "ok": False,
            "needs_confirmation": True,
            "rename": rename,
            "category_change": category_change,
            "current_factor_code": current_factor_code,
            "current_category": current_category,
            "new_factor_code": new_meta["factor_code"],
            "new_category": new_meta["category"].lower(),
            "plan": plan.to_dict(),
        }

    # 唯一性校验 (rename 才查)
    if rename:
        check = check_factor_code_available(
            new_meta["factor_code"], exclude_path=factor_py
        )
        if not check["available"]:
            raise ValueError(
                f"factor_code {new_meta['factor_code']!r} 已被占用: {check['conflicts']}"
            )

    report: dict[str, Any] = {"ok": True, "moved": False}
    missing: list[str] = []

    # 1. factor.py (代码事实源) — 双形态统一入口 (class / @factor_def)
    if rewrite_factor_py:
        src = factor_py.read_text(encoding="utf-8")
        py_attrs = dict(new_meta)
        py_attrs["category"] = new_meta["category"].upper()
        new_src, missing = rewrite_meta_attrs(src, py_attrs)
        if new_src != src:
            factor_py.write_text(new_src, encoding="utf-8")
        report["factor_py"] = {
            "path": str(factor_py.relative_to(REPO_ROOT)),
            "changed": new_src != src,
            "missing_attrs": missing,
        }

    # 2. 执行 relocation
    if needs_relocate:
        relo_report = execute_relocation(plan)
        report["relocation"] = relo_report
        report["moved"] = True

    # 3. 触发 StateIndex 刷新
    try:
        from quant_core.state_index.scanner import scan_factor_standard
        scan_factor_standard()
        report["state_index"] = {"scanned": True}
    except Exception as exc:  # noqa: BLE001
        report["state_index"] = {"scanned": False, "error": str(exc)}

    return report
