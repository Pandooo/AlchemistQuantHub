"""catalog_builder — 扫描 .data/matrix/*.parquet + *.md → 派生 CATALOG.md (按 source 分组)。"""

from __future__ import annotations

from pathlib import Path

AUTO_HEADER = (
    "<!-- AUTO-GENERATED — 由 quant_core.data.adapter.catalog_builder.rebuild() 派生, 勿手改 -->\n\n"
)


def rebuild(matrix_root: str | Path = ".data/matrix") -> Path:
    """扫描 matrix_root 下所有 .parquet 派生 CATALOG.md, 返回路径。"""
    root = Path(matrix_root)
    root.mkdir(parents=True, exist_ok=True)
    parquets = sorted(root.glob("*.parquet"))
    by_source: dict[str, list[str]] = {}
    for p in parquets:
        parts = p.stem.split("_")
        source = parts[0] if parts else "unknown"
        by_source.setdefault(source, []).append(p.stem)

    body = AUTO_HEADER
    body += "# Matrix CATALOG (派生, 勿手改)\n\n"
    body += f"共 {len(parquets)} 个 matrix 文件; 按数据源分组:\n\n"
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
