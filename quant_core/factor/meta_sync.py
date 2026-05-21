"""Factor 元数据同步工具 — 1 主动 + 4 被动 五处注册的统一闭环.

五处注册 (factor_code/factor_name/category/origin/author/description):
  1. factor.py 中 ``class Factor(BaseFactor)`` 的类属性 (主动注册, 事实源)
  2. factor/standard/<cat>/<name>/v{N}/MANIFEST.json
  3. factor/standard/catalog.yaml
  4. data/pipeline/sources/factor_standard/registry.yaml
  5. .data/cache/factor/<cat>/<name>/_registry.json

支持场景:
  - 仅修改 description/author/origin/factor_name → 不动目录, 同步 5 处文本
  - factor_code 变化 → 跨 source 唯一性校验, leaf 目录 rename, cache 目录 rename
  - category 变化 → 因子目录整体搬到新 category 下, cache 目录同步搬迁

入口:
  - extract_meta(factor_py)
  - rewrite_class_attrs(src, attrs)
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

import yaml

from quant_core.factor.registry import (
    DEFAULT_STANDARD_ROOT,
    FactorRegistry,
    REPO_ROOT,
    _factor_cache_root,
)

META_KEYS: tuple[str, ...] = (
    "factor_code", "factor_name", "category", "origin", "author", "description",
)

CATALOG_PATH = REPO_ROOT / "factor" / "standard" / "catalog.yaml"
REGISTRY_PATH = (
    REPO_ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"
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
    reg = FactorRegistry().discover(strict=False)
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
    old_standard_dir: Path        # factor/standard/<old_cat>/<old_name>/
    new_standard_dir: Path        # factor/standard/<new_cat>/<new_name>/
    old_cache_dir: Path           # .data/cache/factor/<old_cat>/<old_name>/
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
    parts = cur.relative_to(REPO_ROOT).parts
    if len(parts) < 5 or parts[:2] != ("factor", "standard"):
        raise ValueError(
            f"路径不符合 factor/standard/<cat>/<name>/v{{N}} 结构: {current_standard_path}"
        )
    old_cat = parts[-3]
    old_name = parts[-2]
    vdir = parts[-1]

    new_cat_lc = new_category.strip().lower()
    new_name = _slug_from_code(new_factor_code)

    rename_dir = new_name != old_name
    move_category = new_cat_lc != old_cat.lower()

    cache_root = _factor_cache_root()
    return RelocationPlan(
        rename_dir=rename_dir,
        move_category=move_category,
        old_standard_dir=REPO_ROOT / "factor" / "standard" / old_cat / old_name,
        new_standard_dir=REPO_ROOT / "factor" / "standard" / new_cat_lc / new_name,
        old_cache_dir=cache_root / old_cat / old_name,
        new_cache_dir=cache_root / new_cat_lc / new_name,
        old_standard_path=cur,
        new_standard_path=REPO_ROOT / "factor" / "standard" / new_cat_lc / new_name / vdir,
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
# 五处更新底层
# ─────────────────────────────────────────────────────────────────────────


def _yaml_load(path: Path) -> Any:
    if not path.exists():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _yaml_dump(path: Path, data: Any) -> None:
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )


def _update_manifest(manifest_path: Path, meta: dict[str, str]) -> bool:
    if not manifest_path.exists():
        return False
    try:
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    m["factor_code"] = meta["factor_code"]
    m["factor_name"] = meta["factor_name"]
    m["category"] = meta["category"].lower()
    m["origin"] = meta["origin"]
    m["updated_at"] = datetime.now().isoformat(timespec="seconds")
    manifest_path.write_text(
        json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return True


def _update_yaml_entry(
    path: Path,
    locator_factor_code: str,
    meta: dict[str, str],
    new_standard_path: str | None,
) -> bool:
    """更新 catalog.yaml / registry.yaml 中匹配 locator_factor_code 的 entry."""
    data = _yaml_load(path)
    if not data or "factors" not in data:
        return False
    target = locator_factor_code.upper()
    hit = False
    for f in data["factors"]:
        if f.get("factor_code", "").upper() == target:
            f["factor_code"] = meta["factor_code"]
            f["category"] = meta["category"].lower()
            if "style" in f and f.get("style") == f.get("category", "").lower():
                # 旧约定 style ≈ category; 同步
                f["style"] = meta["category"].lower()
            f["origin"] = meta["origin"]
            if meta["author"]:
                f["user"] = meta["author"]
            if new_standard_path is not None:
                f["standard_path"] = new_standard_path
                # name (slug) 跟随 factor_code 改
                f["name"] = _slug_from_code(meta["factor_code"])
            hit = True
            break
    if hit:
        _yaml_dump(path, data)
    return hit


def _update_cache_registry(
    cache_dir: Path,
    meta: dict[str, str],
    new_standard_path: str | None,
) -> str | None:
    reg_path = cache_dir / "_registry.json"
    if not reg_path.exists():
        return None
    try:
        r = json.loads(reg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    r["factor_code"] = meta["factor_code"]
    r["category"] = meta["category"].lower()
    r["origin"] = meta["origin"]
    if meta["author"]:
        r["user"] = meta["author"]
    if new_standard_path is not None:
        r["standard_path"] = new_standard_path
        r["name"] = _slug_from_code(meta["factor_code"])
    r["updated_at"] = datetime.now().isoformat(timespec="seconds")
    reg_path.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(reg_path.relative_to(REPO_ROOT))


# ─────────────────────────────────────────────────────────────────────────
# 高层入口
# ─────────────────────────────────────────────────────────────────────────


def _resolve_standard_factor(current_factor_code: str) -> tuple[Path, str, str]:
    """通过 FactorRegistry 定位 standard factor → (factor_py, standard_path_rel, category)."""
    reg = FactorRegistry().discover(strict=False)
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
    """高层入口 — 元字段同步到 5 处, 必要时执行目录搬迁.

    1. 定位 standard factor
    2. 探测是否需 relocate (factor_code 改名 / category 变更)
    3. 若需 relocate 但 allow_relocate=False → 返回 {ok:False, needs_confirmation:True, plan}
    4. 改名 → factor_code 唯一性校验 (排除自身)
    5. 重写 factor.py (rewrite_factor_py=True)
    6. 更新 MANIFEST (原路径下)
    7. 执行 relocation
    8. 更新 catalog / registry / cache _registry (含 new standard_path)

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

    # 1. factor.py
    if rewrite_factor_py:
        src = factor_py.read_text(encoding="utf-8")
        py_attrs = dict(new_meta)
        py_attrs["category"] = new_meta["category"].upper()  # class 沿用大写
        new_src, missing = rewrite_class_attrs(src, py_attrs)
        if new_src != src:
            factor_py.write_text(new_src, encoding="utf-8")
        report["factor_py"] = {
            "path": str(factor_py.relative_to(REPO_ROOT)),
            "changed": new_src != src,
            "missing_attrs": missing,
        }

    # 2. MANIFEST (原位置 — 搬迁后路径变, 但内容已写)
    manifest_old = factor_py.parent / "MANIFEST.json"
    report["manifest"] = {
        "path": str(manifest_old.relative_to(REPO_ROOT)),
        "updated": _update_manifest(manifest_old, new_meta),
    }

    # 3. 执行 relocation
    new_standard_path_rel: str | None = None
    if needs_relocate:
        relo_report = execute_relocation(plan)
        report["relocation"] = relo_report
        report["moved"] = True
        new_standard_path_rel = str(plan.new_standard_path.relative_to(REPO_ROOT))

    locator = current_factor_code

    # 4. catalog
    report["catalog"] = {
        "path": str(CATALOG_PATH.relative_to(REPO_ROOT)),
        "updated": _update_yaml_entry(CATALOG_PATH, locator, new_meta, new_standard_path_rel),
    }

    # 5. registry
    report["registry"] = {
        "path": str(REGISTRY_PATH.relative_to(REPO_ROOT)) if REGISTRY_PATH.exists() else None,
        "updated": (
            _update_yaml_entry(REGISTRY_PATH, locator, new_meta, new_standard_path_rel)
            if REGISTRY_PATH.exists()
            else False
        ),
    }

    # 6. cache _registry
    new_cache_dir = (
        plan.new_cache_dir
        if needs_relocate
        else plan.old_cache_dir  # plan.old_* 在 noop 场景也填充正确
    )
    cache_reg_relpath = _update_cache_registry(new_cache_dir, new_meta, new_standard_path_rel)
    report["cache_registry"] = {
        "path": cache_reg_relpath,
        "updated": cache_reg_relpath is not None,
    }

    return report
