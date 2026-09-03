#!/usr/bin/env python3
"""weibo 抓取共享: cookie 会话构建 + 限速重试 + 时间/文件名工具.

cookie 仅经 WEIBO_COOKIE 环境变量或 --cookie 参数传入, 不落盘/不写日志.
"""

from __future__ import annotations

import os
import random
import re
import sys
import time

import requests

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ARTICLE_ID_RE = re.compile(r"^230940\d{8,}$")


def get_cookie(cli_cookie: str | None = None) -> str:
    cookie = cli_cookie or os.environ.get("WEIBO_COOKIE", "").strip()
    if not cookie:
        sys.exit("缺少 cookie: 请经 WEIBO_COOKIE 环境变量或 --cookie 传入 (不落盘)")
    if "SUB=" not in cookie:
        print("警告: cookie 中未见 SUB 字段, 可能不是有效登录态", file=sys.stderr)
    return cookie


def build_session(cookie: str, referer: str = "https://weibo.com/") -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": UA,
            "Accept": "text/html,application/json,*/*",
            "Referer": referer,
            "X-Requested-With": "XMLHttpRequest",
            "Cookie": cookie,
        }
    )
    m = re.search(r"(?:^|;\s*)XSRF-TOKEN=([^;]+)", cookie)
    if m:
        s.headers["X-XSRF-TOKEN"] = m.group(1)
    return s


def sleep_jitter(lo: float = 2.0, hi: float = 5.0) -> None:
    time.sleep(random.uniform(lo, hi))


def get_with_retry(session: requests.Session, url: str, timeout: int = 20) -> requests.Response:
    """429/432/403 退避重试 ≤3 次; 其余非 200 直接返回由调用方判定."""
    last = None
    for attempt in range(3):
        try:
            r = session.get(url, timeout=timeout, allow_redirects=True)
        except requests.RequestException:
            time.sleep(10 * (attempt + 1))
            continue
        last = r
        if r.status_code == 200:
            return r
        if r.status_code in (403, 429, 432):
            time.sleep(30 * (attempt + 1))
            continue
        return r
    if last is not None:
        return last
    raise requests.RequestException(f"请求失败: {url}")


_TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y.%m.%d %H:%M",
    "%Y.%m.%d",
    "%Y年%m月%d日 %H:%M",
    "%Y年%m月%d日",
    "%a %b %d %H:%M:%S %z %Y",  # mblog created_at
)


def parse_publish_time(raw: str) -> tuple[str, str]:
    """返回 (ISO 字符串, YYYY-MM-DD); 解析失败返回原串与 'undated'."""
    from datetime import datetime

    raw = (raw or "").strip()
    for fmt in _TIME_FORMATS:
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S"), dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    m = re.search(r"(\d{4})\D?(\d{1,2})\D?(\d{1,2})", raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d} 00:00:00", f"{y:04d}-{mo:02d}-{d:02d}"
    return raw or "", "undated"


def slugify(title: str, maxlen: int = 40) -> str:
    s = re.sub(r"[^\w一-鿿-]+", "_", (title or "").strip()).strip("_")
    return (s[:maxlen] or "untitled")
