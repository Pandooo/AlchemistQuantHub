#!/usr/bin/env python3
"""Mysteel Client API 端点探测工具。

验证 token 有效性和各端点可用性。

用法:
  .venv/bin/python3 skills/mysteel/scripts/probe_client_api.py --all          # 全量探测
  .venv/bin/python3 skills/mysteel/scripts/probe_client_api.py --login        # 验证 token
  .venv/bin/python3 skills/mysteel/scripts/probe_client_api.py --search "螺纹钢"
  .venv/bin/python3 skills/mysteel/scripts/probe_client_api.py --tree 286819
  .venv/bin/python3 skills/mysteel/scripts/probe_client_api.py --indicators 463265
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def probe(name: str, func, *args, **kwargs) -> bool:
    print(f"\n{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}")
    try:
        result = func(*args, **kwargs)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if len(text) > 2000:
            text = text[:2000] + f"\n... (截断, 总 {len(text)} 字符)"
        print(f"✅ 成功:")
        print(text)
        return True
    except Exception as e:
        print(f"❌ 失败: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Mysteel Client API 探测")
    parser.add_argument("--all", action="store_true", help="全量探测")
    parser.add_argument("--login", action="store_true", help="验证 token")
    parser.add_argument("--search", type=str, help="框架搜索")
    parser.add_argument("--tree", type=str, help="展开子节点")
    parser.add_argument("--indicators", type=str, help="获取指标")
    parser.add_argument("--categories", action="store_true", help="分类 ID")
    args = parser.parse_args()

    if not any(vars(args).values()):
        parser.print_help()
        return

    from data.pipeline.clients.mysteel_client import create_mysteel_client_api
    try:
        client = create_mysteel_client_api()
    except Exception as e:
        print(f"❌ 无法创建 Client: {e}")
        return

    results = {}

    if args.login or args.all:
        results["get_user_info"] = probe("用户信息 (token 验证)", client.get_user_info)

    if args.search or args.all:
        kw = args.search or "螺纹钢"
        results["search_frame"] = probe(f"框架搜索: {kw}", client.search_frame, kw, size=5)

    if args.tree or args.all:
        fid = args.tree or "286819"
        results["get_children"] = probe(f"展开子节点: {fid}", client.get_category_children, fid)

    if args.indicators or args.all:
        fid = args.indicators or "463381"
        results["get_indicators"] = probe(f"获取指标: {fid}", client.get_indicators, fid)

    if args.categories or args.all:
        results["get_category_ids"] = probe("分类 ID", client.get_category_ids)

    if args.all:
        results["keepalive"] = probe("保活", client.keepalive)
        results["roots"] = probe("一级分类 (硬编码)", client.get_category_tree)

    print(f"\n{'='*60}")
    print(f"  探测汇总")
    print(f"{'='*60}")
    for name, ok in results.items():
        print(f"  {'✅' if ok else '❌'} {name}")
    print()


if __name__ == "__main__":
    main()
