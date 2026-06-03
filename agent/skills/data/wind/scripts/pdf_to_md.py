"""将 wind 数据字典 PDF 批量转换为 Markdown。

用法：
    python .codex/skills/wind/scripts/pdf_to_md.py
    python .codex/skills/wind/scripts/pdf_to_md.py --src <src_dir> --out <out_dir>
    python .codex/skills/wind/scripts/pdf_to_md.py --file xxx.pdf

依赖：pdfplumber（已随项目安装）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pdfplumber

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_SRC = PROJECT_ROOT / ".platform" / "Wind数据字典"
DEFAULT_OUT = PROJECT_ROOT / ".platform" / "Wind数据字典md-csv"


def _format_table(table: list[list[str | None]]) -> str:
    rows = [[(c or "").strip().replace("\n", " ").replace("|", "\\|") for c in row] for row in table if row]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    header, body = rows[0], rows[1:]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * width) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(lines)


WATERMARK_MAX_SIZE = 11.0


def _strip_watermark(page):
    """过滤掉水印字符（字号 > WATERMARK_MAX_SIZE 的字符为水印）。"""
    return page.filter(lambda obj: obj.get("object_type") != "char" or obj.get("size", 0) <= WATERMARK_MAX_SIZE)


def convert_pdf(pdf_path: Path, out_path: Path) -> None:
    parts: list[str] = [f"# {pdf_path.stem}", ""]
    with pdfplumber.open(pdf_path) as pdf:
        for i, raw_page in enumerate(pdf.pages, 1):
            page = _strip_watermark(raw_page)
            parts.append(f"## Page {i}")
            parts.append("")
            tables = page.extract_tables() or []
            if tables:
                for t in tables:
                    md = _format_table(t)
                    if md:
                        parts.append(md)
                        parts.append("")
            else:
                text = page.extract_text() or ""
                if text.strip():
                    parts.append(text.strip())
                    parts.append("")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert Wind data dictionary PDFs to Markdown.")
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC, help="PDF 源目录")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Markdown 输出目录")
    parser.add_argument("--file", type=Path, default=None, help="仅转换单个 PDF 文件")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在的 md 文件")
    args = parser.parse_args()

    if args.file:
        pdfs = [args.file]
        src_root = args.file.parent
    else:
        if not args.src.is_dir():
            print(f"[ERR] 源目录不存在: {args.src}", file=sys.stderr)
            return 2
        pdfs = sorted(args.src.rglob("*.pdf"))
        src_root = args.src

    if not pdfs:
        print("[WARN] 未找到任何 PDF。")
        return 0

    ok, skipped, failed = 0, 0, 0
    for pdf in pdfs:
        rel = pdf.relative_to(src_root) if pdf.is_relative_to(src_root) else Path(pdf.name)
        out_path = args.out / rel.with_suffix(".md")
        if out_path.exists() and not args.overwrite:
            print(f"[SKIP] {rel} -> 已存在")
            skipped += 1
            continue
        try:
            convert_pdf(pdf, out_path)
            print(f"[OK]   {rel} -> {out_path}")
            ok += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] {rel}: {exc}", file=sys.stderr)
            failed += 1

    print(f"\n完成：成功 {ok}，跳过 {skipped}，失败 {failed}，总计 {len(pdfs)}。")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
