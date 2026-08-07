#!/usr/bin/env python3
"""按 index.jsonl 逐篇抓取 ttarticle 正文 → articles/*.md (文字 + 图片 URL 外链)

用法:
  WEIBO_COOKIE='SUB=...; ...' python3 fetch_articles.py [options]
    --out-dir <path>     默认 .data/literature/docs/weibo/Degg_GlobalMacroFin
    --limit N            本轮最多抓 N 篇 (默认全部 pending)
    --only-failed        只重试 status=failed 的条目
    --delay LO HI        每篇间隔秒数 (默认 2 5)

行为:
- 正文 HTML 解析 (bs4), 图片转 ![](https url), 不下载二进制
- 每篇写完即原子回写 index.jsonl (tmp + os.replace), 中断可续
- 429/432/403 退避重试 ≤3 次, 仍失败记 status=failed 继续下一篇
- 命中登录墙/验证页记 failed(login_required)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from weibo_common import (
    build_session,
    get_cookie,
    get_with_retry,
    parse_publish_time,
    sleep_jitter,
    slugify,
)

CONTENT_SELECTORS = (
    'div[node-type="contentBody"]',
    "div.WB_editor_iframe_new",
    "#artibody",
    "div.article-content",
    "div.articalContent",
    "div.article",
)

LOGIN_GATE_RE = re.compile(r"登录后查看|passport\.weibo|visitor")


def _author_ok(page_html: str, uid: str) -> bool:
    """作者校验: 页面作者 JSON 的 uid 字段精确匹配 (兼容 "uid":123 / 空格 / \\u 转义变体),
    fallback 作者主页链接 /u/<uid>。注意 $CONFIG['uid'] 是访问者本人 uid, 不参与匹配。"""
    if re.search(r"uid[\"'=:\s\\]+\"?" + re.escape(uid) + r"\b", page_html):
        return True
    return f"/u/{uid}" in page_html


def _img_url(el: Tag) -> str:
    src = el.get("data-src") or el.get("src") or ""
    src = str(src).strip()
    if src.startswith("//"):
        src = "https:" + src
    return src


def _md(node, list_depth: int = 0) -> str:
    """最小 HTML→Markdown 转换, 优先保证文字与图片 URL 完整."""
    if isinstance(node, str):
        return node
    if not isinstance(node, Tag):
        return ""
    name = (node.name or "").lower()
    inner = "".join(_md(c, list_depth) for c in node.children)

    if name in ("script", "style"):
        return ""
    if name == "br":
        return "\n"
    if name == "img":
        src = _img_url(node)
        alt = str(node.get("alt") or "").strip()
        return f"\n\n![{alt}]({src})\n\n" if src else ""
    if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(name[1])
        text = inner.strip()
        return f"\n\n{'#' * level} {text}\n\n" if text else ""
    if name in ("p", "section", "div", "article", "header", "footer", "figure"):
        text = inner.strip()
        return f"\n\n{text}\n\n" if text else ""
    if name == "blockquote":
        text = inner.strip()
        if not text:
            return ""
        quoted = "\n".join("> " + ln for ln in text.splitlines())
        return f"\n\n{quoted}\n\n"
    if name in ("ul", "ol"):
        items = []
        ordered = name == "ol"
        for i, li in enumerate(node.find_all("li", recursive=False), 1):
            text = _md(li, list_depth + 1).strip().replace("\n", " ")
            if text:
                bullet = f"{i}." if ordered else "-"
                items.append("  " * list_depth + f"{bullet} {text}")
        return "\n\n" + "\n".join(items) + "\n\n" if items else ""
    if name == "li":
        return inner
    if name == "a":
        href = str(node.get("href") or "").strip()
        text = inner.strip() or href
        if href.startswith("//"):
            href = "https:" + href
        return f"[{text}]({href})" if href else text
    if name in ("strong", "b"):
        return f"**{inner.strip()}**" if inner.strip() else ""
    if name in ("em", "i"):
        return f"*{inner.strip()}*" if inner.strip() else ""
    if name == "figcaption":
        text = inner.strip()
        return f"\n\n*{text}*\n\n" if text else ""
    return inner


def _normalize(text: str) -> str:
    text = text.replace("​", "").replace("﻿", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def pick_content(soup: BeautifulSoup, page_html: str) -> Tag | None:
    # 实测 (2026-08): 正文不在 DOM, 而在 <script> 的 filterXSS("...") JS 字符串参数中
    frag = extract_content_fragment(page_html)
    if frag:
        el = BeautifulSoup(frag, "lxml").body
        if el and len(el.get_text(strip=True)) > 50:
            return el
    for sel in CONTENT_SELECTORS:
        el = soup.select_one(sel)
        if el and len(el.get_text(strip=True)) > 50:
            return el
    return None


_FILTERXSS_RE = re.compile(r'filterXSS\("((?:[^"\\]|\\.)*)"\s*[,)]')


def extract_content_fragment(page_html: str) -> str:
    """从页面 <script> 的 filterXSS("...") 调用中解码正文 HTML 片段."""
    best = ""
    for m in _FILTERXSS_RE.finditer(page_html):
        try:
            frag = json.loads('"' + m.group(1) + '"')
        except ValueError:
            continue
        if len(frag) > len(best):
            best = frag
    return best


def extract_meta(soup: BeautifulSoup, rec: dict) -> tuple[str, str]:
    # 标题以 <title> 为准 (列表页 page_title 是 "@ 作者" 占位)
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    title = re.sub(r"[_-]?(微博|weibo).*$", "", title).strip() or (rec.get("title") or "").strip()
    publish_time = (rec.get("publish_time") or "").strip()
    if not publish_time:
        for sel in (".time", ".article-info .time", 'span[node-type="publish_time"]'):
            el = soup.select_one(sel)
            if el and el.get_text(strip=True):
                publish_time = el.get_text(strip=True)
                break
    return title, publish_time


def render_markdown(rec: dict, title: str, publish_time: str, body_md: str) -> str:
    iso, _ = parse_publish_time(publish_time)
    capture_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fm = {
        "article_id": rec["article_id"],
        "title": title,
        "author": "Degg_GlobalMacroFin",
        "uid": "2453509265",
        "publish_time": iso,
        "source_url": rec["source_url"],
        "capture_ts": capture_ts,
    }
    lines = ["---"]
    for k, v in fm.items():
        lines.append(f'{k}: "{str(v).replace(chr(34), chr(39))}"')
    lines.append("---")
    lines.append("")
    if title:
        lines.append(f"# {title}")
        lines.append("")
    lines.append(body_md)
    return "\n".join(lines) + "\n"


def load_index(index_path: Path) -> dict[str, dict]:
    out = {}
    for line in index_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            out[rec["article_id"]] = rec
    return out


def save_index(index_path: Path, records: dict[str, dict]) -> None:
    tmp = index_path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for rec in records.values():
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp, index_path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=".data/literature/docs/weibo/Degg_GlobalMacroFin")
    ap.add_argument("--uid", default="2453509265")
    ap.add_argument("--cookie", default=None)
    ap.add_argument("--limit", type=int, default=0, help="0=全部 pending")
    ap.add_argument("--only-failed", action="store_true")
    ap.add_argument("--delay", nargs=2, type=float, default=(2.0, 5.0))
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    index_path = out_dir / "index.jsonl"
    if not index_path.exists():
        sys.exit(f"缺少 {index_path}, 先跑 list_articles.py")
    articles_dir = out_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)

    records = load_index(index_path)

    if args.only_failed:
        todo = [r for r in records.values() if r["status"] == "failed"]
    else:
        todo = [r for r in records.values() if r["status"] not in ("done", "skipped_other_author")]
    if args.limit:
        todo = todo[: args.limit]
    print(f"待抓 {len(todo)} 篇 (总数 {len(records)})")

    cookie = get_cookie(args.cookie)
    session = build_session(cookie)
    uid = args.uid.strip()

    done = fail = skip = 0
    for i, rec in enumerate(todo, 1):
        aid = rec["article_id"]
        try:
            r = get_with_retry(session, rec["source_url"])
        except Exception as e:  # noqa: BLE001 — 单篇失败不中断全局
            rec.update(status="failed", error=f"request: {e}")
            fail += 1
            save_index(index_path, records)
            continue
        if r.status_code != 200 or LOGIN_GATE_RE.search(r.url) or "登录后查看全部内容" in r.text[:200000]:
            rec.update(status="failed", error=f"http {r.status_code} / login gate")
            fail += 1
            save_index(index_path, records)
            continue

        soup = BeautifulSoup(r.text, "lxml")
        if uid and not _author_ok(r.text, uid):
            rec.update(status="skipped_other_author", error="author uid mismatch")
            skip += 1
            save_index(index_path, records)
            continue
        title, publish_time = extract_meta(soup, rec)
        content = pick_content(soup, r.text)
        body_md = _normalize(_md(content)) if content else ""
        if not body_md:
            rec.update(status="failed", error="empty content")
            fail += 1
            save_index(index_path, records)
            continue

        _, day = parse_publish_time(publish_time)
        fname = f"{day}_{aid}_{slugify(title)}.md"
        (articles_dir / fname).write_text(
            render_markdown(rec, title, publish_time, body_md), encoding="utf-8"
        )
        rec.update(
            status="done",
            title=title,
            publish_time=parse_publish_time(publish_time)[0],
            file=f"articles/{fname}",
            error="",
            capture_ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        done += 1
        save_index(index_path, records)
        print(f"[{i}/{len(todo)}] done {aid} {title[:30]}")
        if i < len(todo):
            sleep_jitter(*args.delay)

    save_index(index_path, records)
    print(f"完成: 成功 {done}, 失败 {fail}, 跳过(他人文章) {skip}, index → {index_path}")


if __name__ == "__main__":
    main()
