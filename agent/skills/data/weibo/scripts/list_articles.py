#!/usr/bin/env python3
"""抓取微博账号 article tab (头条文章) 全量列表 → index.jsonl

用法:
  WEIBO_COOKIE='SUB=...; ...' python3 list_articles.py [options]
    --uid 2453509265        目标账号 uid
    --out-dir <path>        默认 .data/literature/docs/weibo/Degg_GlobalMacroFin
    --probe                 只探测各候选列表 endpoint 的第 1 页原始返回 (截断打印), 不写文件
    --max-pages N           分页上限保护 (默认 200)
    --delay LO HI           每页间隔秒数 (默认 2 5)

行为:
- 候选 endpoint 按序探测, 第一个返回可用 JSON 且含文章条目的作为本轮列表源
- 通用 JSON 遍历提取 ttarticle 文章条目 (article_id/title/publish_time)
- index.jsonl 中已有 article_id 跳过 (增量); 某页无新条目即翻页结束
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from weibo_common import (
    ARTICLE_ID_RE,
    build_session,
    get_cookie,
    get_with_retry,
    parse_publish_time,
    sleep_jitter,
)

TTARTICLE_URL = "https://weibo.com/ttarticle/p/show?id={article_id}"

# 2026-08 实测: weibo.com 仅 mymblog (feature=0) 可用, feature=article 不过滤;
# 文章以 page_info.type=24 卡片稀疏内嵌在 mblog 流中, object_id 形如 "1022:230940..."
LIST_ENDPOINTS = (
    (
        "ajax_mymblog",
        "https://weibo.com/ajax/statuses/mymblog?uid={uid}&page={page}&feature=0",
    ),
)

_TITLE_KEYS = ("title", "page_title", "description", "text")
_ID_RE = re.compile(r"230940\d{8,}")


def _extract_articles(node, out: dict, ctx_time: str = "") -> None:
    """递归遍历 JSON, 收集 ttarticle 条目; mblog 层 created_at 作为发布时间上下文下传."""
    if isinstance(node, dict):
        if node.get("created_at"):
            ctx_time = str(node["created_at"])
        aid = None
        for key in ("article_id", "object_id", "page_url", "url", "scheme"):
            v = str(node.get(key) or "")
            if not v:
                continue
            m = _ID_RE.search(v)
            if m and (key in ("article_id", "object_id") or "ttarticle" in v or "id%3D" in v):
                aid = m.group(0)
                break
        if aid:
            rec = out.setdefault(aid, {"article_id": aid, "title": "", "publish_time": ""})
            for key in _TITLE_KEYS:
                t = str(node.get(key) or "").strip()
                if not rec["title"] and t and not t.startswith("@"):
                    rec["title"] = t
            if not rec["publish_time"] and ctx_time:
                rec["publish_time"] = ctx_time
        for v in node.values():
            _extract_articles(v, out, ctx_time)
    elif isinstance(node, list):
        for v in node:
            _extract_articles(v, out, ctx_time)


def fetch_list_page(session, endpoint: str, uid: str, page: int) -> tuple[list[dict], int] | None:
    """返回 (本页文章条目, 本页原始 mblog 数); endpoint 不可用返回 None."""
    url = endpoint.format(uid=uid, page=page)
    r = get_with_retry(session, url)
    if r.status_code != 200:
        return None
    text = r.text.strip()
    if not text.startswith(("{", "[")):
        return None
    try:
        data = r.json()
    except ValueError:
        return None
    raw_count = 0
    if isinstance(data, dict):
        lst = data.get("data", {}).get("list")
        if isinstance(lst, list):
            raw_count = len(lst)
        elif data.get("ok") == 0:
            return None
    out: dict = {}
    _extract_articles(data, out)
    return list(out.values()), raw_count


def probe(session, uid: str) -> None:
    for name, endpoint in LIST_ENDPOINTS:
        url = endpoint.format(uid=uid, page=1)
        r = get_with_retry(session, url)
        body = r.text[:600].replace("\n", " ")
        print(f"=== {name} [{r.status_code}] {url}\n{body}\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uid", default="2453509265")
    ap.add_argument("--out-dir", default=".data/literature/docs/weibo/Degg_GlobalMacroFin")
    ap.add_argument("--cookie", default=None)
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--start-page", type=int, default=1, help="从第 N 页开始 (断点续扫)")
    ap.add_argument("--max-pages", type=int, default=200)
    ap.add_argument("--delay", nargs=2, type=float, default=(2.0, 5.0))
    args = ap.parse_args()

    cookie = get_cookie(args.cookie)
    session = build_session(cookie, referer=f"https://weibo.com/u/{args.uid}")

    if args.probe:
        probe(session, args.uid)
        return

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.jsonl"

    known: dict[str, dict] = {}
    if index_path.exists():
        for line in index_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                known[rec["article_id"]] = rec
    print(f"index.jsonl 已有 {len(known)} 条")

    # 探测可用 endpoint
    active = None
    for name, endpoint in LIST_ENDPOINTS:
        res = fetch_list_page(session, endpoint, args.uid, 1)
        if res and res[1] > 0:
            active = (name, endpoint)
            print(f"列表 endpoint: {name} (第 1 页 {res[1]} 条微博, {len(res[0])} 篇文章)")
            break
        print(f"endpoint 不可用或为空: {name}")
    if active is None:
        sys.exit("所有候选列表 endpoint 均不可用 — 检查 cookie 是否有效, 或先跑 --probe 人工确认")

    name, endpoint = active
    new_count = 0
    with index_path.open("a", encoding="utf-8") as fh:
        for page in range(args.start_page, args.max_pages + 1):
            res = None
            for attempt in range(2):
                try:
                    res = fetch_list_page(session, endpoint, args.uid, page)
                    break
                except Exception as e:  # noqa: BLE001 — 网络抖动/限流, 退避后重试一次
                    print(f"第 {page} 页请求异常 ({e}), {60 * (attempt + 1)}s 后重试" if attempt == 0 else f"第 {page} 页重试仍失败 ({e})")
                    import time as _time

                    _time.sleep(60 * (attempt + 1))
            if res is None:
                print(f"第 {page} 页不可得, 停止 (进度已存, 重跑可续)")
                break
            items, raw_count = res
            if raw_count == 0:
                print(f"第 {page} 页微博流为空, 列表穷尽")
                break
            page_new = [it for it in items if it["article_id"] not in known]
            for it in page_new:
                iso, _ = parse_publish_time(it["publish_time"])
                rec = {
                    "article_id": it["article_id"],
                    "title": it["title"],
                    "publish_time": iso,
                    "source_url": TTARTICLE_URL.format(article_id=it["article_id"]),
                    "status": "pending",
                    "file": "",
                    "error": "",
                    "list_endpoint": name,
                    "list_page": page,
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                known[it["article_id"]] = rec
                new_count += 1
            print(f"第 {page} 页: {raw_count} 条微博, 文章 {len(items)} 篇, 新增 {len(page_new)} 篇 (累计 {len(known)})")
            sleep_jitter(*args.delay)

    print(f"完成: 列表共 {len(known)} 条, 本轮新增 {new_count} 条 → {index_path}")


if __name__ == "__main__":
    main()
