"""catalog_builder — 扫描 .data/matrix/*.parquet + *.md → 派生 CATALOG.md (按 source 分组)。"""

from __future__ import annotations

from pathlib import Path

from quant_core.matrix import store

AUTO_HEADER = (
    "<!-- AUTO-GENERATED — 由 quant_core.matrix.catalog_builder.rebuild() 派生, 勿手改 -->\n\n"
)


def rebuild(matrix_root: str | Path = ".data/matrix") -> Path:
    """扫描 matrix_root 下所有 matrix (目录式 + 迁移窗口旧单文件) 派生 CATALOG.md, 返回路径。"""
    root = Path(matrix_root)
    root.mkdir(parents=True, exist_ok=True)
    names = set(store.list_matrices(root))
    names.update(p.stem for p in root.glob("*.parquet"))  # 迁移窗口 legacy
    by_source: dict[str, list[str]] = {}
    for stem in sorted(names):
        parts = stem.split("_")
        source = parts[0] if parts else "unknown"
        by_source.setdefault(source, []).append(stem)

    body = AUTO_HEADER
    body += "# Matrix CATALOG (派生, 勿手改)\n\n"
    body += f"共 {len(names)} 个 matrix 文件; 按数据源分组:\n\n"
    for source in sorted(by_source):
        body += f"## {source}\n\n"
        body += "| matrix 名 | .md 链接 |\n|---|---|\n"
        for stem in sorted(by_source[source]):
            md_link = f"[{stem}.md](./{stem}.md)" if (root / f"{stem}.md").exists() else "(无 .md)"
            body += f"| `{stem}` | {md_link} |\n"
        body += "\n"
    out = root / "CATALOG.md"
    out.write_text(body, encoding="utf-8")
    return out


def rebuild_temp(matrix_root: str | Path = ".data/temp_matrix") -> Path:
    """Rebuild temp matrix catalog separately from base matrix catalog."""
    return rebuild(matrix_root)
