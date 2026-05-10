#!/usr/bin/env python3
"""EDB 指标关键词搜索工具。

当 EDB 树 API (get_zb_node) 被限速时，使用此脚本通过关键词搜索找到所需指标。

用法:
    # 搜索 CPI 相关指标
    .venv/bin/python3 skills/ifind/scripts/search_edb.py CPI

    # 搜索社会融资规模
    .venv/bin/python3 skills/ifind/scripts/search_edb.py 社会融资

    # 过滤只看中国宏观模块
    .venv/bin/python3 skills/ifind/scripts/search_edb.py GDP --module 中国宏观

    # 过滤看行业经济
    .venv/bin/python3 skills/ifind/scripts/search_edb.py 产量 --module 行业经济

    # 输出 JSON 格式（供程序解析）
    .venv/bin/python3 skills/ifind/scripts/search_edb.py PMI --json

API 说明:
    POST https://quantapi.10jqka.com.cn/quantapigw/macro_service/search/associate
    Content-Type: application/x-www-form-urlencoded
    Body: keyword=<关键词>

    认证方式: Session cookie（需要 Chrome 已登录 iFinD）
    返回条数: 每次最多 10 条
    不支持分页（固定返回 top-10 相关度排序结果）

displayid 前缀与模块对应:
    M = 中国宏观
    G = 全球宏观
    W = 世界经济
    L = 利率走势
    Q = 区域宏观
    S = 行业经济
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

CDP_URL = "http://localhost:9222"
SEARCH_API = "https://quantapi.10jqka.com.cn/quantapigw/macro_service/search/associate"


def _get_cdp_ws():
    import urllib.request
    try:
        resp = urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=3)
        return json.loads(resp.read())["webSocketDebuggerUrl"]
    except Exception as e:
        raise RuntimeError(
            f"无法连接 Chrome CDP (port 9222): {e}\n"
            "请先运行: .venv/bin/python3 skills/ifind/scripts/browse_ifind.py launch-chrome"
        )


def search_edb(keyword: str, module_filter: str | None = None) -> list[dict]:
    """通过关键词搜索 EDB 指标。

    Args:
        keyword: 搜索关键词（中文/英文/混合）
        module_filter: 可选，过滤指定模块（中国宏观/全球宏观/行业经济/利率走势/区域宏观/世界经济）

    Returns:
        指标列表，每项包含 displayid/name/frequency/unit/country/module/datasource/sdate/edate
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ws = _get_cdp_ws()
        browser = p.chromium.connect_over_cdp(ws)
        ctx = browser.contexts[0]
        page = ctx.pages[0]

        js_body = json.dumps(f"keyword={keyword}")
        result = page.evaluate(f"""async () => {{
            const resp = await fetch({json.dumps(SEARCH_API)}, {{
                method: 'POST',
                headers: {{'Content-Type': 'application/x-www-form-urlencoded'}},
                body: {js_body}
            }});
            return await resp.json();
        }}""")

        try:
            browser.close()
        except Exception:
            pass

    if result.get("code") != 1:
        raise RuntimeError(f"搜索失败: code={result.get('code')}, msg={result.get('msg')}")

    data = result.get("data", [])

    if module_filter:
        data = [item for item in data if item.get("module") == module_filter]

    return data


def _freq_label(freq_en: str) -> str:
    mapping = {"D": "日", "W": "周", "M": "月", "Q": "季", "SA": "半年", "Y": "年"}
    return mapping.get(freq_en, freq_en)


def _fmt_date(d: str) -> str:
    """YYYYMMDD → YYYY-MM"""
    if len(d) == 8:
        return f"{d[:4]}-{d[4:6]}"
    return d


def print_results(items: list[dict], output_json: bool = False) -> None:
    if output_json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    if not items:
        print("未找到匹配指标")
        return

    print(f"\n找到 {len(items)} 条指标:\n")
    print(f"{'displayid':<16} {'指标名称':<42} {'频率':<4} {'单位':<12} {'数据范围':<16} {'模块':<8} {'数据来源'}")
    print("-" * 130)
    for item in items:
        displayid = item.get("displayid", "")
        name = item.get("name", "")[:40]
        freq = _freq_label(item.get("frequencyEn", ""))
        unit = item.get("unit", "")[:10]
        sdate = _fmt_date(item.get("sdate", ""))
        edate = _fmt_date(item.get("edate", ""))
        date_range = f"{sdate}~{edate}"
        module = item.get("module", "")[:8]
        datasource = item.get("datasource", "")[:16]
        print(f"{displayid:<16} {name:<42} {freq:<4} {unit:<12} {date_range:<16} {module:<8} {datasource}")


def main():
    parser = argparse.ArgumentParser(
        description="EDB 指标关键词搜索 (需要 Chrome 已登录 iFinD)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("keyword", help="搜索关键词")
    parser.add_argument(
        "--module",
        help="过滤模块: 中国宏观/全球宏观/行业经济/利率走势/区域宏观/世界经济",
        default=None,
    )
    parser.add_argument("--json", action="store_true", dest="output_json", help="输出 JSON 格式")
    args = parser.parse_args()

    try:
        items = search_edb(args.keyword, module_filter=args.module)
        print_results(items, output_json=args.output_json)
    except RuntimeError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
