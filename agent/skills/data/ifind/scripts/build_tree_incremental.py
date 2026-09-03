#!/usr/bin/env python3
"""增量构建 EDB 指标树 — 通过 search API parent_id + get_zb_node 补全空树。

绕过全量树遍历的 429 限流，仅为 config.yaml 中已有的指标补全树上下文。

原理:
  1. 读取 config.yaml 中所有指标
  2. 对每个指标调 search API → 获取 parent_id, module, metadata
  3. 按 parent_id 去重 → 批量调 get_zb_node(parent_id) → 获取兄弟节点 (含 pathName)
  4. 从 pathName 解析树路径 → 构建嵌套树结构 → merge 到对应 category JSON

用法:
    .venv/bin/python3 skills/ifind/scripts/build_tree_incremental.py
    .venv/bin/python3 skills/ifind/scripts/build_tree_incremental.py --category global_macro
    .venv/bin/python3 skills/ifind/scripts/build_tree_incremental.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

import yaml

from data.pipeline.base.cache_path import IFIND_CACHE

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

CATEGORY_TO_ID = {
    "china_macro": "2136504",
    "industry_economy": "2078812",
    "global_macro": "2560088",
    "interest_rate": "2134031",
    "world_economy": "3994481",
    "regional_macro": "3573325",
    "company": "4",
}

CATEGORY_TO_NAME = {
    "china_macro": "中国宏观数据",
    "global_macro": "全球宏观数据",
    "industry_economy": "行业经济数据",
    "interest_rate": "利率走势分析",
    "world_economy": "世界经济数据",
    "regional_macro": "区域宏观数据",
    "company": "公司数据",
}


def _get_cdp_ws():
    import urllib.request
    resp = urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=3)
    return json.loads(resp.read())["webSocketDebuggerUrl"]


def _search_code(page, code: str) -> dict | None:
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
    return result["data"][0] if result.get("data") else None


def _get_zb_node(page, parent_id: str) -> list[dict]:
    body = json.dumps({"p_id": parent_id})
    result = page.evaluate(f"""async () => {{
        const resp = await fetch({json.dumps(ZB_NODE_API)}, {{
            method: 'POST',
            credentials: 'include',
            headers: {{'Content-Type': 'application/json'}},
            body: {json.dumps(body)}
        }});
        const text = await resp.text();
        return JSON.stringify({{status: resp.status, body: text}});
    }}""")
    envelope = json.loads(result)
    if envelope.get("status") == 429:
        print(f"  ⚠️ 429 限流 at parent_id={parent_id}")
        return []
    text = envelope.get("body", "")
    if not text:
        return []
    try:
        outer = json.loads(text)
        data_str = outer.get("data", "")
        if isinstance(data_str, str) and data_str:
            inner = json.loads(data_str)
            data = inner.get("data", [])
            if data and isinstance(data, list) and data[0].get("nodes"):
                return data[0]["nodes"]
    except json.JSONDecodeError:
        pass
    return []


def _load_config_codes() -> dict[str, list[dict]]:
    """从 config.yaml 加载指标，按 category 分组。"""
    config_path = PROJECT_ROOT / "data" / "pipeline" / "sources" / "ifind" / "edb" / "config.yaml"
    with open(config_path) as f:
        cfg = yaml.safe_load(f)

    result = defaultdict(list)
    for gname, gcfg in cfg.get("indicator_groups", {}).items():
        for ind in gcfg.get("indicators", []):
            result[gname].append(ind)
    return dict(result)


def _build_tree_from_nodes(
    nodes_by_parent: dict[str, list[dict]],
    target_codes: set[str],
) -> list[dict]:
    """从 get_zb_node 返回的扁平节点构建嵌套树。

    按 pathName 分组构建层级结构。
    """
    all_leaves = []
    for parent_id, nodes in nodes_by_parent.items():
        for node in nodes:
            if node.get("type") == 2:
                all_leaves.append({
                    "id": node.get("id", ""),
                    "name": node.get("name", ""),
                    "type": 2,
                    "code": node.get("displayid", ""),
                    "frequency": node.get("frequency", ""),
                    "unit": node.get("unit", ""),
                    "datasource": node.get("datasource", ""),
                    "country": node.get("country", ""),
                    "datebegin": node.get("datebegin", ""),
                    "dateend": node.get("dateend", ""),
                    "rtime": node.get("rtime", ""),
                    "pathName": node.get("pathName", ""),
                    "_parent_id": parent_id,
                })

    if not all_leaves:
        return []

    root: dict = {}
    for leaf in all_leaves:
        path = leaf.get("pathName", "")
        if not path:
            path = leaf.get("name", "unknown")

        parts = [p for p in path.split("/") if p]
        current = root
        for part in parts[:-1]:
            if part not in current:
                current[part] = {}
            current = current[part]
        leaf_clean = {k: v for k, v in leaf.items() if not k.startswith("_")}
        current[parts[-1] if parts else leaf["name"]] = leaf_clean

    def _dict_to_tree(d: dict, depth: int = 0) -> list[dict]:
        result = []
        for name, value in sorted(d.items()):
            if isinstance(value, dict) and "type" in value:
                result.append(value)
            elif isinstance(value, dict):
                children = _dict_to_tree(value, depth + 1)
                result.append({
                    "id": "",
                    "name": name,
                    "type": 1,
                    "children": children,
                })
        return result

    return _dict_to_tree(root)


def run(categories: list[str] | None = None, dry_run: bool = False):
    from playwright.sync_api import sync_playwright

    config_codes = _load_config_codes()
    target_cats = categories or list(config_codes.keys())

    tree_dir = IFIND_CACHE / "edb_tree"

    print("=" * 60)
    print("增量构建 EDB 指标树 (search → parent_id → get_zb_node)")
    print("=" * 60)

    ws = _get_cdp_ws()
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(ws)
        ctx = browser.contexts[0]
        page = ctx.pages[0]

        for cat in target_cats:
            codes = config_codes.get(cat, [])
            if not codes:
                continue

            print(f"\n--- {cat} ({len(codes)} 指标) ---")

            search_results = []
            for i, ind in enumerate(codes):
                code = ind["code"]
                result = _search_code(page, code)
                if result:
                    search_results.append({
                        "code": code,
                        "name": ind["name"],
                        "parent_id": result.get("parent_id", ""),
                        "module": result.get("module", ""),
                    })
                    print(f"  [{i+1}/{len(codes)}] {code} → parent={result.get('parent_id','')} module={result.get('module','')}")
                else:
                    print(f"  [{i+1}/{len(codes)}] {code} → NOT FOUND")
                time.sleep(0.3)

            unique_parents = {}
            for sr in search_results:
                pid = sr["parent_id"]
                if pid and pid not in unique_parents:
                    unique_parents[pid] = []
                if pid:
                    unique_parents[pid].append(sr["code"])

            print(f"\n  {len(unique_parents)} unique parent_ids → 调 get_zb_node...")

            if dry_run:
                print("  [DRY-RUN] 跳过 get_zb_node 调用")
                continue

            nodes_by_parent = {}
            rate_limited = False
            for i, (pid, pcodes) in enumerate(unique_parents.items()):
                if rate_limited:
                    break
                nodes = _get_zb_node(page, pid)
                if not nodes:
                    if not rate_limited:
                        print(f"  [{i+1}/{len(unique_parents)}] parent={pid} → 0 nodes (可能限流)")
                    rate_limited = True
                    continue
                nodes_by_parent[pid] = nodes
                leaf_count = sum(1 for n in nodes if n.get("type") == 2)
                print(f"  [{i+1}/{len(unique_parents)}] parent={pid} → {leaf_count} 叶子 / {len(nodes)} 节点")
                time.sleep(2.0)

            if not nodes_by_parent:
                print("  ⚠️ 无法获取节点数据 (限流?)")
                continue

            target_codes = {ind["code"] for ind in codes}
            tree = _build_tree_from_nodes(nodes_by_parent, target_codes)

            total_leaves = sum(
                1 for pid_nodes in nodes_by_parent.values()
                for n in pid_nodes if n.get("type") == 2
            )

            cat_id = CATEGORY_TO_ID.get(cat, "")
            cat_name = CATEGORY_TO_NAME.get(cat, cat)
            data = {
                "category_id": cat_id,
                "category_name": cat_name,
                "dir_name": cat,
                "fetch_time": datetime.now().isoformat(),
                "fetch_method": "incremental_search",
                "total_folders": sum(1 for n in tree if n.get("type") == 1),
                "total_indicators": total_leaves,
                "tree": tree,
            }

            json_path = tree_dir / f"{cat}.json"
            if json_path.exists():
                with open(json_path, encoding="utf-8") as f:
                    existing = json.load(f)
                if existing.get("total_indicators", 0) > total_leaves:
                    print(f"  现有树更大 ({existing['total_indicators']} > {total_leaves})，保留现有")
                    continue

            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"  ✅ 写入 {cat}.json: {total_leaves} 叶子指标")

        try:
            browser.close()
        except Exception:
            pass

    print("\n✅ 增量构建完成")


def main():
    parser = argparse.ArgumentParser(description="增量构建 EDB 指标树")
    parser.add_argument("--category", help="只处理指定分类 (如 global_macro)")
    parser.add_argument("--dry-run", action="store_true", help="仅搜索不调 get_zb_node")
    args = parser.parse_args()
    cats = [args.category] if args.category else None
    run(categories=cats, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
