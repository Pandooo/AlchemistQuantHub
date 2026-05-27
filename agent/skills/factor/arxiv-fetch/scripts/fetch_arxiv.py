#!/usr/bin/env python3
"""fetch_arxiv.py — 从 arXiv 下载论文 PDF + 提取元信息

读取 arXiv ID, 通过 arXiv API 获取元信息 (标题/作者/摘要/分类),
下载 PDF 到 .data/literature/arxiv/{arxiv_id}/.

用法:
    .venv/bin/python3 agent/skills/factor/arxiv-fetch/scripts/fetch_arxiv.py \\
        2301.12345

    .venv/bin/python3 agent/skills/factor/arxiv-fetch/scripts/fetch_arxiv.py \\
        https://arxiv.org/abs/2301.12345

退出码: 0=成功 / 1=ID 解析失败 / 2=API 请求失败 / 3=PDF 下载失败
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[5]

ARXIV_API = "http://export.arxiv.org/api/query"
ARXIV_PDF = "https://arxiv.org/pdf/{arxiv_id}"
LIT_DIR = ROOT / ".data" / "literature" / "arxiv"

ATOM_NS = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"


def parse_arxiv_id(raw: str) -> str | None:
    """从 URL 或纯 ID 中提取 arXiv ID."""
    raw = raw.strip().rstrip("/")
    patterns = [
        r"arxiv\.org/abs/(\d{4}\.\d{4,5}(?:v\d+)?)",
        r"arxiv\.org/pdf/(\d{4}\.\d{4,5}(?:v\d+)?)",
        r"^(\d{4}\.\d{4,5}(?:v\d+)?)$",
    ]
    for pat in patterns:
        m = re.search(pat, raw)
        if m:
            return m.group(1)
    return None


def fetch_metadata(arxiv_id: str) -> dict | None:
    """通过 arXiv Atom API 获取论文元信息."""
    url = f"{ARXIV_API}?id_list={arxiv_id}&max_results=1"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            xml = resp.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"❌ arXiv API 请求失败: {e}", file=sys.stderr)
        return None

    root = ElementTree.fromstring(xml)
    entries = root.findall(f"{ATOM_NS}entry")
    if not entries:
        print("❌ arXiv API 未返回结果", file=sys.stderr)
        return None

    entry = entries[0]

    title_el = entry.find(f"{ATOM_NS}title")
    title = title_el.text.strip().replace("\n", " ") if title_el is not None and title_el.text else ""

    summary_el = entry.find(f"{ATOM_NS}summary")
    summary = summary_el.text.strip() if summary_el is not None and summary_el.text else ""

    authors = []
    for author_el in entry.findall(f"{ATOM_NS}author"):
        name_el = author_el.find(f"{ATOM_NS}name")
        if name_el is not None and name_el.text:
            authors.append(name_el.text.strip())

    categories = []
    for cat_el in entry.findall(f"{ATOM_NS}category"):
        term = cat_el.get("term")
        if term:
            categories.append(term)

    primary_cat_el = entry.find(f"{ARXIV_NS}primary_category")
    primary_category = primary_cat_el.get("term", "") if primary_cat_el is not None else ""

    published_el = entry.find(f"{ATOM_NS}published")
    published = published_el.text.strip() if published_el is not None and published_el.text else ""

    updated_el = entry.find(f"{ATOM_NS}updated")
    updated = updated_el.text.strip() if updated_el is not None and updated_el.text else ""

    return {
        "arxiv_id": arxiv_id,
        "title": title,
        "authors": authors,
        "summary": summary,
        "categories": categories,
        "primary_category": primary_category,
        "published": published,
        "updated": updated,
    }


def download_pdf(arxiv_id: str, out_dir: Path) -> bool:
    """下载 PDF 到指定目录."""
    url = ARXIV_PDF.format(arxiv_id=arxiv_id)
    pdf_path = out_dir / "paper.pdf"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AQH/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"❌ PDF 下载失败: {e}", file=sys.stderr)
        return False

    if len(data) < 1000:
        print(f"❌ PDF 文件过小 ({len(data)} bytes), 可能不是有效 PDF", file=sys.stderr)
        return False

    pdf_path.write_bytes(data)
    print(f"  PDF: {pdf_path.relative_to(ROOT)} ({len(data) / 1024:.0f} KB)")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="arXiv 论文下载 + 元信息提取")
    parser.add_argument("input", help="arXiv ID (如 2301.12345) 或 URL")
    parser.add_argument("--skip-pdf", action="store_true", help="仅获取元信息, 不下载 PDF")
    args = parser.parse_args()

    arxiv_id = parse_arxiv_id(args.input)
    if not arxiv_id:
        print(f"❌ 无法解析 arXiv ID: {args.input}", file=sys.stderr)
        return 1

    arxiv_id_base = arxiv_id.split("v")[0]
    print(f"arXiv ID: {arxiv_id}")

    out_dir = LIT_DIR / arxiv_id_base
    out_dir.mkdir(parents=True, exist_ok=True)

    # 元信息
    print("获取元信息...")
    meta = fetch_metadata(arxiv_id)
    if not meta:
        return 2

    meta_path = out_dir / "meta.json"
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"  标题: {meta['title'][:80]}")
    print(f"  作者: {', '.join(meta['authors'][:5])}")
    print(f"  分类: {meta['primary_category']} ({', '.join(meta['categories'][:5])})")
    print(f"  元信息: {meta_path.relative_to(ROOT)}")

    # PDF
    if not args.skip_pdf:
        print("下载 PDF...")
        time.sleep(1)
        if not download_pdf(arxiv_id, out_dir):
            return 3

    print(f"\n✅ 完成: {out_dir.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
