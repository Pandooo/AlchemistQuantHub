#!/usr/bin/env python3
"""iFinD EDB (经济数据库) 指标树探索工具。

通过 BFF API (get_zb_node) 递归浏览 EDB 指标分类树，获取指标代码和元数据。
需要 Chrome 已通过 browse_ifind.py 启动并登录。

用法:
    # 查看根节点 (一级分类)
    .venv/bin/python3 scripts/explore_edb.py tree

    # 递归展开指定节点
    .venv/bin/python3 scripts/explore_edb.py tree --pid 2136504 --depth 3

    # 导出指标树到 JSON
    .venv/bin/python3 scripts/explore_edb.py tree --pid 2136504 --depth 5 --output edb_china_macro.json

    # THS_EDB 数据拉取测试
    .venv/bin/python3 scripts/explore_edb.py fetch --codes "M002826730,M002826732" --start 2024-01-01 --end 2024-12-31

根节点 (p_id=1):
    2136504=中国宏观数据  2078812=行业经济数据  2560088=全球宏观数据
    2134031=利率走势分析  3994481=世界经济数据  3573325=区域宏观数据  4=公司数据
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import requests
import websockets

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

BFF_URL = "https://quantapi.10jqka.com.cn/quantapigw/macro_service/edb_web/get_zb_node"
CDP_URL = "http://localhost:9222"

# 根节点下的一级分类
ROOT_CATEGORIES = {
    "2136504": "中国宏观数据",
    "2078812": "行业经济数据",
    "2560088": "全球宏观数据",
    "2134031": "利率走势分析",
    "3994481": "世界经济数据",
    "3573325": "区域宏观数据",
    "4": "公司数据",
}


def get_ws_url() -> str:
    """获取 CDP WebSocket URL，绕过代理。"""
    saved = os.environ.pop("http_proxy", None)
    saved2 = os.environ.pop("https_proxy", None)
    os.environ["NO_PROXY"] = "localhost,127.0.0.1"
    try:
        pages = requests.get(f"{CDP_URL}/json", timeout=5).json()
        if pages:
            return pages[0]["webSocketDebuggerUrl"]
        raise RuntimeError("No CDP pages found")
    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            "无法连接到 Chrome CDP。请先运行:\n"
            "  .venv/bin/python3 skills/ifind/scripts/browse_ifind.py launch-chrome"
        )
    finally:
        if saved:
            os.environ["http_proxy"] = saved
        if saved2:
            os.environ["https_proxy"] = saved2


async def fetch_zb_node(ws, p_id: str) -> list[dict]:
    """调用 get_zb_node BFF API 获取子节点列表。"""
    body_json = json.dumps({"p_id": p_id})
    js = f"""
    (async () => {{
        const resp = await fetch('{BFF_URL}', {{
            method: 'POST',
            credentials: 'include',
            headers: {{'Content-Type': 'application/json'}},
            body: '{body_json}'
        }});
        return await resp.text();
    }})()
    """
    msg_id = int(time.time() * 1000) % 100000
    await ws.send(json.dumps({
        "id": msg_id,
        "method": "Runtime.evaluate",
        "params": {"expression": js, "awaitPromise": True},
    }))
    while True:
        resp = json.loads(await ws.recv())
        if resp.get("id") == msg_id:
            text = resp.get("result", {}).get("result", {}).get("value", "")
            if not text:
                return []
            outer = json.loads(text)
            data_str = outer.get("data", "")
            if isinstance(data_str, str) and data_str:
                inner = json.loads(data_str)
                data = inner.get("data", [])
                if data and isinstance(data, list) and data[0].get("nodes"):
                    return data[0]["nodes"]
            return []


async def explore_tree(
    ws, p_id: str, depth: int = 0, max_depth: int = 3
) -> list[dict]:
    """递归探索 EDB 指标树。"""
    if depth > max_depth:
        return []

    nodes = await fetch_zb_node(ws, p_id)
    if not nodes:
        return []

    leaves = []
    for node in nodes:
        name = node.get("name", "")
        node_id = node.get("id", "")
        node_type = node.get("type", 0)
        indent = "  " * depth

        if node_type == 2:
            # 叶子指标
            code = node.get("displayid", "")
            freq = node.get("frequency", "")
            unit = node.get("unit", "")
            source = node.get("datasource", "")
            begin = node.get("datebegin", "")
            end = node.get("dateend", "")
            print(f"{indent}📊 {name} → {code} [{freq}] {unit} ({source}) {begin}~{end}")
            leaves.append({
                "name": name,
                "code": code,
                "id": node_id,
                "frequency": freq,
                "unit": unit,
                "datasource": source,
                "country": node.get("country", ""),
                "datebegin": begin,
                "dateend": end,
                "rtime": node.get("rtime", ""),
                "pathName": node.get("pathName", ""),
            })
        elif node_type == 1:
            # 文件夹
            print(f"{indent}📁 {name} (id={node_id})")
            sub_leaves = await explore_tree(ws, str(node_id), depth + 1, max_depth)
            leaves.extend(sub_leaves)
            await asyncio.sleep(0.05)

    return leaves


async def cmd_tree(args):
    """探索 EDB 指标树。"""
    ws_url = get_ws_url()
    print(f"CDP: {ws_url}", file=sys.stderr)

    p_id = args.pid or "1"

    if p_id == "1":
        print("EDB 根节点一级分类:")
        for cat_id, cat_name in ROOT_CATEGORIES.items():
            print(f"  {cat_id} = {cat_name}")
        print()

    async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
        print(f"探索: p_id={p_id} max_depth={args.depth}")
        print("=" * 70)

        leaves = await explore_tree(ws, p_id, max_depth=args.depth)

        print(f"\n→ 共 {len(leaves)} 个叶子指标")

        if args.output:
            output_path = Path(args.output)
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(leaves, f, ensure_ascii=False, indent=2)
            print(f"已保存到: {output_path}")


def cmd_fetch(args):
    """用 THS_EDB 接口拉取指定指标数据。"""
    from data.pipeline.clients.ths_client import create_ths_client

    client = create_ths_client()
    codes = args.codes
    startdate = args.start
    enddate = args.end

    print(f"THS_EDB 数据拉取:")
    print(f"  indicators: {codes}")
    print(f"  dates: {startdate} ~ {enddate}")
    print("=" * 70)

    result = client._post("/edb_service", {
        "indicators": codes,
        "startdate": startdate,
        "enddate": enddate,
    })

    errorcode = result.get("errorcode", -1)
    if errorcode != 0:
        print(f"❌ errorcode={errorcode} errmsg={result.get('errmsg', '')}")
        return

    print(f"dataVol: {result.get('dataVol', '?')}")
    tables = result.get("tables", [])
    print(f"tables: {len(tables)}")

    # EDB 响应的 id 列只有1个元素，不能用标准 tables_to_dataframe
    import pandas as pd
    all_dfs = []
    for t in tables:
        code = t.get("id", ["?"])[0]
        name = t.get("index_name", ["?"])[0] if t.get("index_name") else "?"
        times = t.get("time", [])
        values = t.get("value", [])
        rtimes = t.get("rtime", [])
        n = len(times)
        df = pd.DataFrame({
            "code": [code] * n,
            "name": [name] * n,
            "time": times,
            "value": values,
            "rtime": rtimes[:n] if rtimes else [""] * n,
        })
        all_dfs.append(df)

    if all_dfs:
        df = pd.concat(all_dfs, ignore_index=True)
        print(f"\nDataFrame: {df.shape}")
        print(df.head(20).to_string(index=False))


def main():
    parser = argparse.ArgumentParser(
        description="iFinD EDB 指标树探索工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="一级分类: " + ", ".join(f"{k}={v}" for k, v in ROOT_CATEGORIES.items()),
    )
    subparsers = parser.add_subparsers(dest="command")

    # tree
    p_tree = subparsers.add_parser("tree", help="递归探索 EDB 指标树")
    p_tree.add_argument("--pid", "-p", default="1", help="起始节点 ID (默认 1=根)")
    p_tree.add_argument("--depth", "-d", type=int, default=2, help="最大递归深度 (默认 2)")
    p_tree.add_argument("--output", "-o", help="输出 JSON 文件路径")

    # fetch
    p_fetch = subparsers.add_parser("fetch", help="THS_EDB 数据拉取测试")
    p_fetch.add_argument("--codes", "-c", required=True, help="EDB 指标代码，逗号分隔")
    p_fetch.add_argument("--start", "-s", default="2024-01-01", help="起始日期")
    p_fetch.add_argument("--end", "-e", default="2024-12-31", help="结束日期")

    args = parser.parse_args()

    if args.command == "tree":
        asyncio.run(cmd_tree(args))
    elif args.command == "fetch":
        cmd_fetch(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
