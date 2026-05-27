"""rebuild_index — 重建派生索引 (P2: 索引是派生, 出错重建).

幂等. 写入采用临时文件 + 原子 rename. 不破坏事实源.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def rebuild_factor_index(repo_root: Path) -> int:
    """重建 factor research 索引 — 走 StateIndex scanner."""
    try:
        sys.path.insert(0, str(repo_root))
        from quant_core.state_index.scanner import scan_factor_research
        count = scan_factor_research()
        print(f"[OK] factor research StateIndex 重建: {count} 条")
        return count
    except Exception as exc:
        print(f"[WARN] factor research StateIndex 扫描失败: {exc}")
        return 0
    finally:
        try:
            sys.path.remove(str(repo_root))
        except ValueError:
            pass


def rebuild_strategy_index(repo_root: Path) -> int:
    """重建 strategy research 索引 — 走 StateIndex scanner."""
    try:
        sys.path.insert(0, str(repo_root))
        from quant_core.state_index.scanner import scan_strategy_research
        count = scan_strategy_research()
        print(f"[OK] strategy research StateIndex 重建: {count} 条")
        return count
    except Exception as exc:
        print(f"[WARN] strategy research StateIndex 扫描失败: {exc}")
        return 0
    finally:
        try:
            sys.path.remove(str(repo_root))
        except ValueError:
            pass


def _rebuild_standard_index(repo_root: Path, kind: str) -> int:
    """重建 standard 索引 — 走 StateIndex scanner."""
    try:
        sys.path.insert(0, str(repo_root))
        if kind == "factor":
            from quant_core.state_index.scanner import scan_factor_standard
            count = scan_factor_standard()
        else:
            from quant_core.state_index.scanner import scan_strategy_standard
            count = scan_strategy_standard()
        print(f"[OK] {kind}/standard StateIndex 重建: {count} 条")
        return count
    except Exception as exc:
        print(f"[WARN] {kind}/standard StateIndex 扫描失败: {exc}")
        return 0
    finally:
        try:
            sys.path.remove(str(repo_root))
        except ValueError:
            pass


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
        _rebuild_standard_index(repo_root, "factor")
    if target in ("all", "strategy-standard"):
        _rebuild_standard_index(repo_root, "strategy")
    if target in ("all", "matrix"):
        rebuild_matrix_catalog(repo_root)
    return 0
