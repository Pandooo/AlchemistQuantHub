#!/usr/bin/env python3
"""iFinD 数据浏览器 — 使用真实 Chrome 浏览器。

核心设计: 连接用户的真实 Chrome（非 Chromium for Testing），保留登录态。
两种模式:
  1. connect: 连接已运行的 Chrome (需先启动带 --remote-debugging-port 的 Chrome)
  2. persistent: 用真实 Chrome 启动独立 profile (session 跨运行保留)

用法:
    # 方式 1: 启动带调试端口的 Chrome（首次使用，之后 Chrome 保持运行即可）
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py launch-chrome

    # 方式 2: 连接已运行的 Chrome，截图分析
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py snapshot [--name NAME]

    # 方式 3: 用真实 Chrome 独立 profile 打开（备选，session 持久化）
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py snapshot --persistent [--login-wait 120]

    # 在已连接的 Chrome 中执行操作
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action click <selector>
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action type <selector> <text>
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action screenshot
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action scroll [--direction down|up]
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action hover <selector>
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action texts
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action dom
    .venv/bin/python3 skills/ifind/scripts/browse_ifind.py action goto <url>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# parents[1] = skill 根 (agent/skills/data/ifind); 不从 parents[3] 重拼
# "skills/ifind/..." —— 那是 data/ 域层插入前的旧布局, 会写到
# agent/skills/skills/ifind/ 这个游离目录去。
SKILL_ROOT = Path(__file__).resolve().parents[1]
SCREENSHOTS_DIR = SKILL_ROOT / "screenshots"
CHROME_PROFILE_DIR = SKILL_ROOT / ".chrome_profile"

IFIND_URL = "https://quantapi.10jqka.com.cn/gwstatic/static/ds_web/super-command-web/index.html#/TopicReport/Component"
CDP_PORT = 9222
CDP_URL = f"http://localhost:{CDP_PORT}"


# ─── 工具函数 ─────────────────────────────────────────────

def _ensure_dirs():
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)


def _screenshot(page, name="screenshot", wait=1):
    """等待渲染后截图。"""
    _ensure_dirs()
    time.sleep(wait)
    path = SCREENSHOTS_DIR / f"{name}.png"
    page.screenshot(path=str(path), full_page=False)
    print(f"[截图] {path}")
    return path


def _get_visible_texts(page, max_len=80):
    """提取页面上所有可见文本块。"""
    elements = page.query_selector_all(
        "span, a, div, li, td, th, label, h1, h2, h3, h4, p, button"
    )
    texts = set()
    for el in elements:
        try:
            if el.is_visible():
                t = el.inner_text().strip()
                if t and 1 < len(t) < max_len and "\n" not in t:
                    texts.add(t)
        except Exception:
            continue
    return sorted(texts)


def _analyze_dom(page):
    """分析 DOM 结构。"""
    info = {
        "title": page.title(),
        "url": page.url,
    }

    # 顶层容器
    top_divs = page.query_selector_all("body > div > div, #app > div")
    containers = []
    for i, div in enumerate(top_divs[:8]):
        cls = div.get_attribute("class") or ""
        box = div.bounding_box()
        if box:
            containers.append({
                "index": i, "class": cls[:80],
                "w": round(box["width"]), "h": round(box["height"])
            })
    info["containers"] = containers

    # 关键 CSS 类
    html = page.content()
    classes = set(re.findall(r'class="([^"]+)"', html))
    kw = ['tree', 'menu', 'nav', 'side', 'tab', 'panel', 'header',
          'command', 'result', 'btn', 'button', 'input', 'search',
          'table', 'list', 'modal', 'dialog', 'select', 'dropdown']
    relevant = [c for c in classes if any(k in c.lower() for k in kw)]
    info["css_classes"] = sorted(relevant)[:40]

    # 可交互元素
    clickables = page.query_selector_all(
        "button, a[href], [role='button'], [role='tab'], "
        "[class*='btn'], [class*='click'], input, select, textarea"
    )
    interactive = []
    for el in clickables[:30]:
        try:
            if el.is_visible():
                tag = el.evaluate("el => el.tagName")
                text = (el.inner_text() or "").strip()[:40]
                cls = (el.get_attribute("class") or "")[:60]
                ph = el.get_attribute("placeholder") or ""
                interactive.append({"tag": tag, "text": text, "class": cls, "placeholder": ph})
        except Exception:
            continue
    info["interactive"] = interactive
    return info


def _print_analysis(dom, texts=None):
    """打印页面分析结果。"""
    print(f"\n[页面] title={dom['title']}")
    print(f"[页面] url={dom['url']}")

    if dom.get("interactive"):
        print(f"\n[可交互] {len(dom['interactive'])} 个:")
        for el in dom["interactive"][:20]:
            desc = el["text"] or el["placeholder"] or el["class"][:30]
            if desc:
                print(f"  {el['tag']:10} {desc}")

    if texts:
        print(f"\n[可见文本] {len(texts)} 个 (前30):")
        for t in texts[:30]:
            print(f"  {t}")


# ─── Chrome 连接 ──────────────────────────────────────────

def _find_chrome_path():
    """找到系统 Chrome 路径。"""
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def _is_cdp_available():
    """检查 CDP 端口是否可用。"""
    import urllib.request
    try:
        urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=2)
        return True
    except Exception:
        return False


def _get_cdp_ws_url():
    """获取 Chrome CDP 的 WebSocket URL。"""
    import urllib.request
    try:
        resp = urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=2)
        data = json.loads(resp.read())
        return data.get("webSocketDebuggerUrl", "")
    except Exception:
        return ""


def _connect_cdp(playwright):
    """通过 CDP 连接到已运行的 Chrome。"""
    ws_url = _get_cdp_ws_url()
    if not ws_url:
        raise RuntimeError(f"无法获取 CDP WebSocket URL (port {CDP_PORT})")
    browser = playwright.chromium.connect_over_cdp(ws_url)
    # 获取已有的 context 和 page
    contexts = browser.contexts
    if contexts:
        context = contexts[0]
        pages = context.pages
        if pages:
            return browser, context, pages[0]
        else:
            page = context.new_page()
            return browser, context, page
    else:
        context = browser.new_context()
        page = context.new_page()
        return browser, context, page


def _launch_persistent(playwright):
    """用系统 Chrome 启动持久化 profile。"""
    CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    context = playwright.chromium.launch_persistent_context(
        user_data_dir=str(CHROME_PROFILE_DIR),
        channel="chrome",
        headless=False,
        viewport={"width": 1920, "height": 1080},
    )
    page = context.pages[0] if context.pages else context.new_page()
    return None, context, page  # no separate browser handle


def _get_page(playwright, prefer_cdp=True):
    """获取页面: 优先 CDP 连接，否则 persistent context。"""
    if prefer_cdp and _is_cdp_available():
        print("[连接] CDP 模式 — 连接已运行的 Chrome")
        return _connect_cdp(playwright)
    else:
        print("[启动] Persistent 模式 — 使用系统 Chrome 独立 profile")
        return _launch_persistent(playwright)


# ─── 命令 ─────────────────────────────────────────────────

def cmd_launch_chrome(args):
    """启动带调试端口的 Chrome。"""
    chrome = _find_chrome_path()
    if not chrome:
        print("❌ 未找到系统 Chrome。请安装 Google Chrome。")
        sys.exit(1)

    if _is_cdp_available():
        print(f"✅ Chrome 已在运行 (CDP port {CDP_PORT})")
        return

    url = args.url or IFIND_URL
    # 使用独立的 user-data-dir，避免与已运行 Chrome 冲突
    CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        chrome,
        f"--remote-debugging-port={CDP_PORT}",
        f"--user-data-dir={CHROME_PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        url,
    ]
    print(f"[启动] {chrome}")
    print(f"[CDP] port={CDP_PORT}")
    print(f"[URL] {url}")
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # 等待 Chrome 启动
    for i in range(10):
        time.sleep(1)
        if _is_cdp_available():
            print(f"✅ Chrome 已启动，CDP 端口 {CDP_PORT} 就绪")
            return
    print("⚠️  Chrome 启动中，CDP 端口尚未就绪，请稍等...")


def cmd_snapshot(args):
    """截图 + 分析当前页面。"""
    from playwright.sync_api import sync_playwright

    _ensure_dirs()
    name = args.name or "snapshot"
    use_persistent = args.persistent
    login_wait = args.login_wait or 0

    with sync_playwright() as p:
        if use_persistent:
            browser, context, page = _launch_persistent(p)
        else:
            if not _is_cdp_available():
                print(f"❌ Chrome 未运行或 CDP 端口 {CDP_PORT} 不可用。")
                print(f"   请先运行: .venv/bin/python3 skills/ifind/scripts/browse_ifind.py launch-chrome")
                sys.exit(1)
            browser, context, page = _connect_cdp(p)

        # 如果当前页不是 iFinD，导航过去
        if args.url:
            page.goto(args.url, wait_until="networkidle", timeout=30000)
        elif "quantapi" not in page.url and "10jqka" not in page.url:
            page.goto(IFIND_URL, wait_until="networkidle", timeout=30000)

        time.sleep(2)
        _screenshot(page, f"{name}", wait=2)

        # 检测登录状态
        page_text = page.inner_text("body")
        need_login = ("登录" in page_text and "申请试用" in page_text)

        if need_login and login_wait > 0:
            print(f"\n⚠️  需要登录。浏览器将保持 {login_wait} 秒，请手动登录。")
            time.sleep(login_wait)
            _screenshot(page, f"{name}_after_login", wait=2)
            print(f"[页面] 登录后 url={page.url}")
        elif need_login:
            print("\n⚠️  需要登录。请在 Chrome 中手动登录，然后重新运行 snapshot。")

        # 分析
        dom = _analyze_dom(page)
        texts = _get_visible_texts(page)
        _print_analysis(dom, texts)

        # persistent 模式需要关闭
        if use_persistent:
            context.close()
        # CDP 模式: 不关闭 Chrome，保持运行
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        print("\n完成。")


def cmd_action(args):
    """在已连接的 Chrome 中执行操作。"""
    from playwright.sync_api import sync_playwright

    _ensure_dirs()

    with sync_playwright() as p:
        if not _is_cdp_available():
            print(f"❌ Chrome 未运行。请先: browse_ifind.py launch-chrome")
            sys.exit(1)

        browser, context, page = _connect_cdp(p)

        # 如果指定了 URL，先导航
        if args.url:
            page.goto(args.url, wait_until="networkidle", timeout=30000)
            time.sleep(2)

        action = args.action_type
        name = args.name or f"{action}_{int(time.time())}"

        if action == "screenshot":
            _screenshot(page, name, wait=1)

        elif action == "click" and args.target:
            try:
                page.click(args.target, timeout=5000)
                print(f"✓ 点击 '{args.target}'")
                _screenshot(page, name, wait=2)
            except Exception as e:
                print(f"✗ 点击失败: {e}")
                _screenshot(page, f"{name}_fail", wait=1)

        elif action == "type" and args.target:
            text = args.text or ""
            try:
                page.fill(args.target, text, timeout=5000)
                print(f"✓ 输入 '{text}' → '{args.target}'")
                _screenshot(page, name, wait=1)
            except Exception as e:
                print(f"✗ 输入失败: {e}")

        elif action == "hover" and args.target:
            try:
                page.hover(args.target, timeout=5000)
                print(f"✓ hover '{args.target}'")
                _screenshot(page, name, wait=1)
            except Exception as e:
                print(f"✗ hover 失败: {e}")

        elif action == "scroll":
            direction = args.direction or "down"
            delta = 500 if direction == "down" else -500
            page.mouse.wheel(0, delta)
            print(f"✓ scroll {direction}")
            _screenshot(page, name, wait=1)

        elif action == "texts":
            for t in _get_visible_texts(page)[:80]:
                print(t)

        elif action == "dom":
            dom = _analyze_dom(page)
            print(json.dumps(dom, ensure_ascii=False, indent=2))

        elif action == "goto" and args.target:
            page.goto(args.target, wait_until="networkidle", timeout=30000)
            print(f"✓ 导航到 {page.url}")
            _screenshot(page, name, wait=3)

        else:
            print(f"未知操作或缺少参数: {action}")

        # CDP 模式不关闭 Chrome
        try:
            browser.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description="iFinD 数据浏览器 — 真实 Chrome")
    subparsers = parser.add_subparsers(dest="command")

    # launch-chrome
    p_launch = subparsers.add_parser("launch-chrome", help="启动带 CDP 调试端口的 Chrome")
    p_launch.add_argument("--url", help="起始 URL", default=IFIND_URL)

    # snapshot
    p_snap = subparsers.add_parser("snapshot", help="截图 + 页面分析")
    p_snap.add_argument("--url", help="导航到指定 URL")
    p_snap.add_argument("--name", default="snapshot", help="截图文件名")
    p_snap.add_argument("--persistent", action="store_true",
                        help="使用 persistent context 模式 (独立 Chrome profile)")
    p_snap.add_argument("--login-wait", type=int, default=0, dest="login_wait",
                        help="等待用户登录的秒数")

    # action
    p_action = subparsers.add_parser("action", help="执行页面操作")
    p_action.add_argument("action_type",
                          choices=["click", "type", "hover", "scroll", "screenshot", "texts", "dom", "goto"])
    p_action.add_argument("target", nargs="?", help="CSS 选择器或 URL (goto)")
    p_action.add_argument("text", nargs="?", help="输入文本 (type 操作)")
    p_action.add_argument("--name", help="截图文件名")
    p_action.add_argument("--url", help="先导航到此 URL 再执行操作")
    p_action.add_argument("--direction", choices=["up", "down"], default="down")

    args = parser.parse_args()

    if args.command == "launch-chrome":
        cmd_launch_chrome(args)
    elif args.command == "snapshot":
        cmd_snapshot(args)
    elif args.command == "action":
        cmd_action(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
