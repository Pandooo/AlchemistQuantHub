#!/usr/bin/env python3
"""arXiv 检索 / 查看 / 下载客户端 (literature-arxiv skill 专用)。

为什么是一个 deterministic 脚本而不是让 LLM 手解析:
arXiv 返回 Atom XML, 字段嵌套且带命名空间, 逐行肉眼解析既慢又易错。
按 P1 (LLM 不直接做计算), 把"抓取 + 解析 + 落 catalog + 下载正文"全部
收敛到这里, skill 只负责判断 (查什么 / 留哪些 / 入不入池)。

网络层与解析层刻意拆开:
- `fetch_feed()` / `fetch_pdf()` 负责 HTTP (依赖外网, 跑在研究员本机)
- `parse_feed()` 是纯函数 (吃 XML 字符串吐 dict 列表), 可离线用 fixture 测

arXiv API 约定 (务必遵守, 否则会被封):
- 必须带描述性 User-Agent, 默认 python-urllib UA 会被 403
- 礼貌限速: 连续请求间隔 >= 3 秒 (本脚本 search 单次单请求, download 自带 sleep)
- 端点 http://export.arxiv.org/api/query, 返回 Atom 1.0 feed

CLI:
    python arxiv_client.py search --query "momentum" --category q-fin --max-results 20 [--no-triage] [--json]
    python arxiv_client.py view   --id 2401.12345 [--json]
    python arxiv_client.py download --id 2401.12345 [--json]

离线测试:
    python arxiv_client.py search --query x --fixture sample_feed.xml --no-triage --json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# AQH 项目根: agent/skills/literature/literature-arxiv/scripts/arxiv_client.py -> parents[5]
_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_LIT_ROOT = _PROJECT_ROOT / ".data" / "literature"
_CATALOG_DIR = _LIT_ROOT / "catalog" / "arxiv"
_DOCS_DIR = _LIT_ROOT / "docs" / "arxiv"

_API = "http://export.arxiv.org/api/query"
_USER_AGENT = "AlchemistQuantHub-literature/1.0 (https://github.com/; mailto:panyue005@gmail.com)"
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

# q-fin 全部子分类 (用户给 --category q-fin 时展开为 OR)
_QFIN_CATS = [
    "q-fin.CP", "q-fin.EC", "q-fin.GN", "q-fin.MF",
    "q-fin.PM", "q-fin.PR", "q-fin.RM", "q-fin.ST", "q-fin.TR",
]


# ---------------------------------------------------------------- 解析层 (纯函数)

def _strip_version(arxiv_id: str) -> str:
    """2401.12345v2 -> 2401.12345 (作为稳定 doc_id)。"""
    return re.sub(r"v\d+$", "", arxiv_id)


def _text(el: ET.Element | None) -> str:
    return re.sub(r"\s+", " ", el.text).strip() if el is not None and el.text else ""


def parse_feed(xml_str: str) -> list[dict[str, Any]]:
    """Atom feed 字符串 -> 论文 dict 列表 (纯函数, 可离线测)。"""
    root = ET.fromstring(xml_str)
    papers: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", _NS):
        raw_id = _text(entry.find("a:id", _NS))  # http://arxiv.org/abs/2401.12345v2
        short = raw_id.rsplit("/abs/", 1)[-1] if "/abs/" in raw_id else raw_id
        doc_id = _strip_version(short)

        published = _text(entry.find("a:published", _NS))  # 2024-01-22T18:00:00Z
        updated = _text(entry.find("a:updated", _NS))
        pub_ymd = published[:10].replace("-", "") if published else ""

        authors = [_text(a.find("a:name", _NS)) for a in entry.findall("a:author", _NS)]
        authors = [x for x in authors if x]

        prim = entry.find("arxiv:primary_category", _NS)
        primary_category = prim.get("term") if prim is not None else ""
        categories = [c.get("term") for c in entry.findall("a:category", _NS) if c.get("term")]

        pdf_url = ""
        for link in entry.findall("a:link", _NS):
            if link.get("title") == "pdf":
                pdf_url = link.get("href", "")
                break
        if not pdf_url and short:
            pdf_url = f"http://arxiv.org/pdf/{short}"

        doi_el = entry.find("arxiv:doi", _NS)
        comment_el = entry.find("arxiv:comment", _NS)

        papers.append({
            "arxiv_id": doc_id,
            "version_id": short,
            "title": _text(entry.find("a:title", _NS)),
            "authors": ", ".join(authors),
            "abstract": _text(entry.find("a:summary", _NS)),
            "primary_category": primary_category,
            "categories": ", ".join(categories),
            "published": pub_ymd,
            "updated": updated[:10].replace("-", "") if updated else "",
            "pdf_url": pdf_url,
            "doi": _text(doi_el),
            "comment": _text(comment_el),
        })
    return papers


# ---------------------------------------------------------------- 网络层

def _build_search_query(query: str | None, category: str | None) -> str:
    """拼 arXiv search_query 语法 (all:<kw> AND (cat:.. OR cat:..))。"""
    parts: list[str] = []
    if query:
        # 多词作为短语 (all 字段), 含空格用引号
        q = query.strip()
        parts.append(f'all:"{q}"' if " " in q else f"all:{q}")
    if category:
        cat = category.strip()
        if cat.lower() in ("q-fin", "qfin"):
            cats = _QFIN_CATS
        else:
            cats = [c.strip() for c in cat.split(",") if c.strip()]
        cat_clause = " OR ".join(f"cat:{c}" for c in cats)
        parts.append(f"({cat_clause})" if len(cats) > 1 else cat_clause)
    return " AND ".join(parts) if parts else "all:*"


def fetch_feed(query: str | None, category: str | None, max_results: int,
               date_start: str | None = None) -> str:
    """请求 arXiv API, 返回原始 Atom XML 字符串。"""
    search_query = _build_search_query(query, category)
    params = {
        "search_query": search_query,
        "start": "0",
        "max_results": str(max_results),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = f"{_API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def fetch_by_ids(ids: list[str]) -> str:
    """按 id_list 精确取若干篇 (view 用)。"""
    params = {"id_list": ",".join(ids), "max_results": str(len(ids))}
    url = f"{_API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def fetch_pdf(version_id: str, dest: Path) -> None:
    """下载 PDF 到 dest。"""
    url = f"http://arxiv.org/pdf/{version_id}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as fh:
        fh.write(resp.read())


# ---------------------------------------------------------------- catalog 落地

def _post_filter_date(papers: list[dict], date_start: str | None) -> list[dict]:
    if not date_start:
        return papers
    ds = date_start.replace("-", "")
    return [p for p in papers if p.get("published", "") >= ds]


def write_catalog(papers: list[dict], query_label: str) -> int:
    """合并写入 .data/literature/catalog/arxiv/<year>.parquet, 按 arxiv_id 去重。

    返回本次新增条数。无 pandas 时抛错 (生产环境 .venv 必有 pandas)。
    """
    import pandas as pd

    _CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for p in papers:
        r = dict(p)
        r["fetched_at"] = fetched_at
        r["query"] = query_label
        rows.append(r)
    new_df = pd.DataFrame(rows)
    if new_df.empty:
        return 0

    # 按 published 年份分文件 (对齐 gangtise <year>.parquet 布局)
    added = 0
    for year, grp in new_df.groupby(new_df["published"].str.slice(0, 4)):
        year = year or "unknown"
        path = _CATALOG_DIR / f"{year}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            before = set(old["arxiv_id"]) if "arxiv_id" in old else set()
            merged = pd.concat([old, grp], ignore_index=True)
            merged = merged.drop_duplicates(subset=["arxiv_id"], keep="first")
            added += len(set(merged["arxiv_id"]) - before)
        else:
            merged = grp.drop_duplicates(subset=["arxiv_id"], keep="first")
            added += len(merged)
        merged.to_parquet(path, index=False)
    return added


def add_papers_to_triage(papers: list[dict], query_label: str) -> int:
    """把论文写进 triage 池 (复用 domain PoolManager)。返回新增条数。"""
    sys.path.insert(0, str(_PROJECT_ROOT))
    from agent.skills.literature.literature import PoolManager  # noqa: E402

    pm = PoolManager()
    existing = {pm.find_doc_pool(p["arxiv_id"]) for p in papers}
    before = pm.get_stats()["triage_count"]
    for p in papers:
        if pm.find_doc_pool(p["arxiv_id"]) is not None:
            continue  # 任意池已有 -> 跳过
        pm.add_to_triage(
            doc_id=p["arxiv_id"], source="arxiv", title=p["title"],
            screened_by="agent", screen_reason=f"arxiv search: {query_label}",
            priority="normal",
        )
    return pm.get_stats()["triage_count"] - before


def extract_pdf_text(pdf_path: Path, md_path: Path, meta: dict) -> None:
    """pdftotext 抽正文 + frontmatter 写 .md (对齐 docs/<source>/ 布局)。"""
    md_path.parent.mkdir(parents=True, exist_ok=True)
    body = ""
    try:
        out = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            capture_output=True, timeout=120,
        )
        body = out.stdout.decode("utf-8", "ignore")
    except Exception as e:  # noqa: BLE001
        body = f"[pdftotext 失败: {e}]"
    fm = [
        "---",
        f"arxiv_id: {meta.get('arxiv_id', '')}",
        f"title: {meta.get('title', '')}",
        f"authors: {meta.get('authors', '')}",
        f"primary_category: {meta.get('primary_category', '')}",
        f"published: {meta.get('published', '')}",
        f"pdf_url: {meta.get('pdf_url', '')}",
        "---",
        "",
    ]
    md_path.write_text("\n".join(fm) + body, encoding="utf-8")


# ---------------------------------------------------------------- CLI 动作

def cmd_search(args) -> dict:
    if args.fixture:
        xml = Path(args.fixture).read_text(encoding="utf-8")
    else:
        xml = fetch_feed(args.query, args.category, args.max_results, args.date_start)
    papers = parse_feed(xml)
    papers = _post_filter_date(papers, args.date_start)
    query_label = (args.query or "") + (f" [{args.category}]" if args.category else "")
    catalog_added = write_catalog(papers, query_label.strip())
    triage_added = 0
    if not args.no_triage:
        triage_added = add_papers_to_triage(papers, query_label.strip())
    return {
        "action": "search", "query": query_label.strip(),
        "found": len(papers), "catalog_added": catalog_added,
        "triage_added": triage_added,
        "papers": papers,
    }


def cmd_view(args) -> dict:
    if args.fixture:
        xml = Path(args.fixture).read_text(encoding="utf-8")
    else:
        xml = fetch_by_ids([args.id])
    papers = parse_feed(xml)
    return {"action": "view", "id": args.id, "papers": papers}


def cmd_download(args) -> dict:
    xml = fetch_by_ids([args.id])
    papers = parse_feed(xml)
    if not papers:
        return {"action": "download", "id": args.id, "error": "未找到该 arxiv id"}
    p = papers[0]
    pdf_path = _DOCS_DIR / f"{p['arxiv_id']}.pdf"
    md_path = _DOCS_DIR / f"{p['arxiv_id']}.md"
    fetch_pdf(p["version_id"], pdf_path)
    time.sleep(3)  # arXiv 礼貌限速
    extract_pdf_text(pdf_path, md_path, p)
    return {
        "action": "download", "id": p["arxiv_id"],
        "pdf_path": str(pdf_path.relative_to(_PROJECT_ROOT)),
        "md_path": str(md_path.relative_to(_PROJECT_ROOT)),
        "title": p["title"],
    }


def _print(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    act = result.get("action")
    if act == "search":
        print(f"arXiv 检索: {result['query']}")
        print(f"命中 {result['found']} 篇 | catalog 新增 {result['catalog_added']} | triage 新增 {result['triage_added']}")
        for i, p in enumerate(result["papers"][:10], 1):
            print(f"\n[{i}] {p['arxiv_id']} ({p['primary_category']}, {p['published']})")
            print(f"    {p['title']}")
            print(f"    {p['authors'][:80]}")
    elif act == "view":
        for p in result["papers"]:
            print(f"{p['arxiv_id']} ({p['primary_category']}, {p['published']})")
            print(f"标题: {p['title']}")
            print(f"作者: {p['authors']}")
            print(f"分类: {p['categories']}")
            print(f"摘要: {p['abstract']}")
            print(f"PDF : {p['pdf_url']}")
    elif act == "download":
        if result.get("error"):
            print("下载失败:", result["error"])
        else:
            print(f"已下载 {result['id']}: {result['title']}")
            print(f"  PDF: {result['pdf_path']}")
            print(f"  正文: {result['md_path']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="arXiv 检索/查看/下载")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="检索并落 catalog + 入 triage")
    s.add_argument("--query", help="关键词 (all 字段)")
    s.add_argument("--category", default="q-fin", help="分类, 默认 q-fin (全子类); 可逗号多值如 cs.LG,stat.ML")
    s.add_argument("--date-start", help="起始日期 YYYY-MM-DD, 客户端后过滤")
    s.add_argument("--max-results", type=int, default=20)
    s.add_argument("--no-triage", action="store_true", help="只落 catalog, 不入 triage")
    s.add_argument("--fixture", help="离线测试: 读本地 XML 代替网络")
    s.add_argument("--json", action="store_true")

    v = sub.add_parser("view", help="按 id 查看元数据 + 摘要")
    v.add_argument("--id", required=True)
    v.add_argument("--fixture", help="离线测试: 读本地 XML")
    v.add_argument("--json", action="store_true")

    d = sub.add_parser("download", help="按 id 下载 PDF + 抽正文")
    d.add_argument("--id", required=True)
    d.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "search":
        result = cmd_search(args)
    elif args.cmd == "view":
        result = cmd_view(args)
    else:
        result = cmd_download(args)
    _print(result, getattr(args, "json", False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
