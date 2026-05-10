"""rebuild_index — 重建派生索引 (P2: 索引是派生, 出错重建).

幂等. 写入采用临时文件 + 原子 rename. 不破坏事实源.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None  # type: ignore


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _atomic_write_yaml(path: Path, data: dict) -> None:
    if yaml is None:
        raise RuntimeError("yaml 未安装")
    _atomic_write_text(path, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))


def rebuild_factor_index(repo_root: Path) -> int:
    root = repo_root / "factor" / "research"
    if not root.exists():
        return 0
    factors = []
    for user_dir in sorted(root.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        for f_dir in sorted(user_dir.iterdir()):
            if f_dir.is_dir() and (f_dir / "SPEC.md").exists():
                factors.append(
                    {
                        "name": f_dir.name,
                        "user": user_dir.name,
                        "path": f"factor/research/{user_dir.name}/{f_dir.name}",
                    }
                )
    _atomic_write_yaml(
        root / "_path_index.yaml",
        {"factors": factors, "rebuilt_at": date.today().isoformat()},
    )
    print(f"[OK] factor 池索引重建: {len(factors)} 条")
    return len(factors)


def rebuild_strategy_index(repo_root: Path) -> int:
    root = repo_root / "strategy" / "research"
    if not root.exists():
        return 0
    strategies = []
    for user_dir in sorted(root.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        for cat_dir in sorted(user_dir.iterdir()):
            if not cat_dir.is_dir():
                continue
            for s_dir in sorted(cat_dir.iterdir()):
                if s_dir.is_dir() and (s_dir / "SPEC.md").exists():
                    strategies.append(
                        {
                            "name": s_dir.name,
                            "user": user_dir.name,
                            "category": cat_dir.name,
                            "path": f"strategy/research/{user_dir.name}/{cat_dir.name}/{s_dir.name}",
                        }
                    )
    _atomic_write_yaml(
        root / "_path_index.yaml",
        {"strategies": strategies, "rebuilt_at": date.today().isoformat()},
    )
    print(f"[OK] strategy 池索引重建: {len(strategies)} 条")
    return len(strategies)


def _rebuild_standard_catalog(repo_root: Path, kind: str) -> int:
    std_root = repo_root / kind / "standard"
    if not std_root.exists():
        return 0
    items = []
    for cat_dir in sorted(std_root.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith(("_", ".")):
            continue
        for name_dir in sorted(cat_dir.iterdir()):
            if not name_dir.is_dir():
                continue
            for v_dir in sorted(name_dir.iterdir()):
                if not v_dir.is_dir() or not v_dir.name.startswith("v") or v_dir.is_symlink():
                    continue
                manifest = v_dir / "MANIFEST.json"
                meta = {}
                if manifest.exists():
                    try:
                        meta = json.loads(manifest.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                items.append(
                    {
                        "name": name_dir.name,
                        "category": cat_dir.name,
                        "version": v_dir.name,
                        "path": f"{kind}/standard/{cat_dir.name}/{name_dir.name}/{v_dir.name}",
                        "factor_code": meta.get("factor_code") or meta.get("strategy_code"),
                    }
                )
    _atomic_write_yaml(
        std_root / "catalog.yaml",
        {f"{kind}s": items, "rebuilt_at": date.today().isoformat()},
    )
    print(f"[OK] {kind}/standard catalog 重建: {len(items)} 条")
    return len(items)


def rebuild_matrix_catalog(repo_root: Path) -> int:
    matrix_root = repo_root / ".data" / "matrix"
    if not matrix_root.exists():
        return 0
    # 优先 quant_core.data.adapter.MatrixCatalog
    try:
        import sys

        sys.path.insert(0, str(repo_root))
        from quant_core.data.adapter import MatrixCatalog  # type: ignore

        MatrixCatalog(matrix_root).rebuild()
        print(f"[OK] matrix CATALOG 重建 (走 quant_core.data.adapter.MatrixCatalog)")
        return -1  # quant_core 内部计数
    except Exception:
        pass
    finally:
        try:
            sys.path.remove(str(repo_root))
        except ValueError:
            pass

    # 降级: 简单 walk 写 CATALOG.md
    items = []
    for pq in sorted(matrix_root.glob("*.parquet")):
        items.append(pq.stem)
    catalog = matrix_root / "CATALOG.md"
    lines = ["# matrix CATALOG", "", f"**重建于**: {date.today().isoformat()}", "", "| name |", "|------|"]
    for n in items:
        lines.append(f"| {n} |")
    _atomic_write_text(catalog, "\n".join(lines) + "\n")
    print(f"[OK] matrix CATALOG 重建 (降级模式): {len(items)} 条")
    return len(items)


def run(repo_root: Path, target: str = "all") -> int:
    if target in ("all", "factor"):
        rebuild_factor_index(repo_root)
    if target in ("all", "strategy"):
        rebuild_strategy_index(repo_root)
    if target in ("all", "factor-standard"):
        _rebuild_standard_catalog(repo_root, "factor")
    if target in ("all", "strategy-standard"):
        _rebuild_standard_catalog(repo_root, "strategy")
    if target in ("all", "matrix"):
        rebuild_matrix_catalog(repo_root)
    return 0
