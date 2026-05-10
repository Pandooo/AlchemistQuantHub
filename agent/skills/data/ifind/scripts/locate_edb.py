#!/usr/bin/env python3
"""EDB 指标定位工具 — 通过 search API 确认指标所属根分类。

核心原理:
    search/associate API 返回的 `module` 字段直接映射到 EDB 树根分类。
    可选: 用 `parent_id` 调 get_zb_node 获取完整树路径 (pathName)。

用法:
    # 定位单个指标 (仅确认根分类)
    .venv/bin/python3 skills/ifind/scripts/locate_edb.py M002826730

    # 定位多个指标
    .venv/bin/python3 skills/ifind/scripts/locate_edb.py M002826730 G002600885

    # 验证 config.yaml 中所有指标的分类
    .venv/bin/python3 skills/ifind/scripts/locate_edb.py --from-config

    # 含完整树路径 (额外调 get_zb_node, 需注意限流)
    .venv/bin/python3 skills/ifind/scripts/locate_edb.py --with-path M002826730

    # JSON 输出
    .venv/bin/python3 skills/ifind/scripts/locate_edb.py --json M002826730

前提: Chrome 已登录 iFinD (BFF API 需要 session cookie)。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

CDP_URL = "http://localhost:9222"
SEARCH_API = "https://quantapi.10jqka.com.cn/quantapigw/macro_service/search/associate"
ZB_NODE_API = "https://quantapi.10jqka.com.cn/quantapigw/macro_service/edb_web/get_zb_node"

MODULE_TO_CATEGORY = {
    "中国宏观": "china_macro",
    "全球宏观": "global_macro",
    "行业经济": "industry_economy",
    "利率走势": "interest_rate",
    "世界经济": "world_economy",
    "区域宏观": "regional_macro",
}

PREFIX_TO_CATEGORY = {
    "M": "china_macro",
    "L": "interest_rate",
    "G": "global_macro",
    "S": "industry_economy",
    "W": "world_economy",
    "Q": "regional_macro",
}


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


def _search_by_code(page, code: str) -> dict | None:
    """用 search API 搜索单个指标代码，返回匹配结果。"""
    js_body = json.dumps(f"keyword={code}")
    result = page.evaluate(f"""async () => {{
        const resp = await fetch({json.dumps(SEARCH_API)}, {{
            method: 'POST',
            headers: {{'Content-Type': 'application/x-www-form-urlencoded'}},
            body: {js_body}
        }});
        return await resp.json();
    }}""")

    if result.get("code") != 1:
        return None

    for item in result.get("data", []):
        if item.get("displayid") == code:
            return item

    if result.get("data"):
        return result["data"][0]

    return None


def _get_zb_node(page, parent_id: str) -> list[dict]:
    """调 get_zb_node 获取子节点（含 pathName）。"""
    body = json.dumps({"p_id": parent_id})
    result = page.evaluate(f"""async () => {{
        const resp = await fetch({json.dumps(ZB_NODE_API)}, {{
            method: 'POST',
            credentials: 'include',
            headers: {{'Content-Type': 'application/json'}},
            body: {json.dumps(body)}
        }});
        return await resp.json();
    }}""")

    data_str = result.get("data", "")
    if isinstance(data_str, str) and data_str:
        try:
            inner = json.loads(data_str)
            data = inner.get("data", [])
            if data and isinstance(data, list) and data[0].get("nodes"):
                return data[0]["nodes"]
        except json.JSONDecodeError:
            pass
    return []


def locate_indicators(
    codes: list[str],
    with_path: bool = False,
    delay: float = 1.0,
) -> list[dict]:
    """定位指标的根分类和树路径。"""
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        ws = _get_cdp_ws()
        browser = p.chromium.connect_over_cdp(ws)
        ctx = browser.contexts[0]
        page = ctx.pages[0]

        for i, code in enumerate(codes):
            info = {"code": code, "category": None, "module": None, "path": None}

            search_result = _search_by_code(page, code)
            if search_result:
                module = search_result.get("module", "")
                info["module"] = module
                info["category"] = MODULE_TO_CATEGORY.get(module)
                info["name"] = search_result.get("name", "")
                info["parent_id"] = search_result.get("parent_id", "")
                info["frequency"] = search_result.get("frequencyEn", "")

                if with_path and info["parent_id"]:
                    time.sleep(delay)
                    siblings = _get_zb_node(page, info["parent_id"])
                    for node in siblings:
                        if node.get("displayid") == code:
                            info["path"] = node.get("pathName", "")
                            break
            else:
                info["category"] = PREFIX_TO_CATEGORY.get(code[0] if code else "")
                info["_fallback"] = "prefix"

            results.append(info)

            if i < len(codes) - 1:
                time.sleep(0.5)

        try:
            browser.close()
        except Exception:
            pass

    return results


def locate_from_config() -> list[dict]:
    """从 config.yaml 加载所有指标并用前缀映射验证。"""
    import yaml

    config_path = PROJECT_ROOT / "data" / "pipeline" / "sources" / "ifind" / "edb" / "config.yaml"
    with open(config_path) as f:
        cfg = yaml.safe_load(f)

    results = []
    for gname, gcfg in cfg.get("indicator_groups", {}).items():
        expected_prefix = gcfg.get("prefix")
        for ind in gcfg.get("indicators", []):
            code = ind.get("code", "")
            actual_prefix = code[0] if code else ""
            expected_cat = PREFIX_TO_CATEGORY.get(expected_prefix or "", "")
            actual_cat = PREFIX_TO_CATEGORY.get(actual_prefix, "")
            ok = (gname == actual_cat)
            results.append({
                "code": code,
                "name": ind.get("name", ""),
                "config_group": gname,
                "expected_category": actual_cat,
                "ok": ok,
            })

    return results


def print_results(results: list[dict], output_json: bool = False) -> None:
    if output_json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return

    if not results:
        print("无结果")
        return

    if "config_group" in results[0]:
        ok_count = sum(1 for r in results if r["ok"])
        fail_count = len(results) - ok_count
        print(f"\nConfig 校验: {ok_count} 通过, {fail_count} 不匹配\n")
        if fail_count > 0:
            print(f"{'code':<16} {'name':<40} {'config_group':<20} {'expected'}")
            print("-" * 100)
            for r in results:
                if not r["ok"]:
                    print(f"{r['code']:<16} {r['name']:<40} {r['config_group']:<20} {r['expected_category']}")
        return

    print(f"\n{'code':<16} {'category':<20} {'module':<10} {'name':<40} {'path'}")
    print("-" * 120)
    for r in results:
        code = r.get("code", "")
        cat = r.get("category", "?") or "?"
        module = r.get("module", "") or ""
        name = r.get("name", "")[:38]
        path = r.get("path", "") or ""
        fallback = " (prefix)" if r.get("_fallback") else ""
        print(f"{code:<16} {cat:<20} {module:<10} {name:<40} {path}{fallback}")


def main():
    parser = argparse.ArgumentParser(
        description="EDB 指标定位 — 确认根分类 + 树路径",
    )
    parser.add_argument("codes", nargs="*", help="指标代码 (如 M002826730)")
    parser.add_argument("--from-config", action="store_true", help="验证 config.yaml 中所有指标")
    parser.add_argument("--with-path", action="store_true", help="获取完整树路径 (额外 API 调用)")
    parser.add_argument("--json", action="store_true", dest="output_json", help="JSON 输出")
    parser.add_argument("--delay", type=float, default=1.0, help="get_zb_node 请求间隔(秒)")
    args = parser.parse_args()

    if args.from_config:
        results = locate_from_config()
        print_results(results, output_json=args.output_json)
        return

    if not args.codes:
        parser.print_help()
        sys.exit(1)

    try:
        results = locate_indicators(
            args.codes,
            with_path=args.with_path,
            delay=args.delay,
        )
        print_results(results, output_json=args.output_json)
    except RuntimeError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
