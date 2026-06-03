"""一键将 Wind数据字典 目录下的所有 PDF 和 XLSX 转换到 Wind数据字典md-csv 目录。

PDF  → Markdown (.md)
XLSX → CSV (.csv)

用法：
    python .codex/skills/wind/scripts/convert_all.py
    python .codex/skills/wind/scripts/convert_all.py --overwrite   # 覆盖已存在文件
    python .codex/skills/wind/scripts/convert_all.py --src <dir> --out <dir>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_SRC = PROJECT_ROOT / ".platform" / "Wind数据字典"
DEFAULT_OUT = PROJECT_ROOT / ".platform" / "Wind数据字典md-csv"


def _convert_pdfs(src: Path, out: Path, overwrite: bool) -> tuple[int, int, int]:
    import pdfplumber
    from pdf_to_md import convert_pdf  # 同目录

    pdfs = sorted(src.rglob("*.pdf"))
    ok = skipped = failed = 0
    for pdf in pdfs:
        rel = pdf.relative_to(src)
        out_path = out / rel.with_suffix(".md")
        if out_path.exists() and not overwrite:
            print(f"[SKIP] {rel}")
            skipped += 1
            continue
        try:
            convert_pdf(pdf, out_path)
            print(f"[PDF→MD]  {rel}")
            ok += 1
        except Exception as exc:
            print(f"[FAIL] {rel}: {exc}", file=sys.stderr)
            failed += 1
    return ok, skipped, failed


def _convert_xlsxs(src: Path, out: Path, overwrite: bool) -> tuple[int, int, int]:
    import pandas as pd

    xlsxs = sorted(src.glob("*_样品列表.xlsx"))
    ok = skipped = failed = 0
    for xlsx in xlsxs:
        rel = xlsx.relative_to(src)
        sheets = pd.read_excel(xlsx, sheet_name=None)
        for sheet_name, df in sheets.items():
            stem = xlsx.stem
            out_name = f"{stem}.csv" if len(sheets) == 1 else f"{stem}__{sheet_name}.csv"
            out_path = out / out_name
            if out_path.exists() and not overwrite:
                print(f"[SKIP] {rel} [{sheet_name}]")
                skipped += 1
                continue
            try:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                df.to_csv(out_path, index=False, encoding="utf-8")
                print(f"[XLSX→CSV] {rel} [{sheet_name}]")
                ok += 1
            except Exception as exc:
                print(f"[FAIL] {rel}: {exc}", file=sys.stderr)
                failed += 1
    return ok, skipped, failed


def main() -> int:
    parser = argparse.ArgumentParser(description="Wind数据字典 PDF+XLSX 一键转换")
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC, help=f"源目录，默认: {DEFAULT_SRC}")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"输出目录，默认: {DEFAULT_OUT}")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在文件")
    args = parser.parse_args()

    src = args.src.resolve()
    out = args.out.resolve()

    if not src.is_dir():
        print(f"[ERR] 源目录不存在: {src}", file=sys.stderr)
        return 2

    out.mkdir(parents=True, exist_ok=True)
    print(f"源目录: {src}")
    print(f"输出目录: {out}\n")

    # 将本脚本目录加入 sys.path 以便 import pdf_to_md
    sys.path.insert(0, str(Path(__file__).parent))

    print("=== PDF → Markdown ===")
    pdf_ok, pdf_skip, pdf_fail = _convert_pdfs(src, out, args.overwrite)

    print("\n=== XLSX → CSV ===")
    csv_ok, csv_skip, csv_fail = _convert_xlsxs(src, out, args.overwrite)

    total_ok = pdf_ok + csv_ok
    total_skip = pdf_skip + csv_skip
    total_fail = pdf_fail + csv_fail
    print(f"\n完成：成功 {total_ok}（MD:{pdf_ok} CSV:{csv_ok}），跳过 {total_skip}，失败 {total_fail}")
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
