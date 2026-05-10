#!/usr/bin/env python3
"""iFinD 指标树探索工具 — 通过 Chrome CDP 调用 BFF API 递归获取指标树。

需要 Chrome 已通过 browse_ifind.py 启动并登录。

用法:
    # 查看某资产类型的一级分类
    .venv/bin/python3 skills/ifind/scripts/explore_indicators.py --type stk

    # 递归展开某个分类到指定深度
    .venv/bin/python3 skills/ifind/scripts/explore_indicators.py --type stk --seq 1418 --depth 3

    # 导出指标列表到 JSON
    .venv/bin/python3 skills/ifind/scripts/explore_indicators.py --type index --seq 660325 --depth 5 --output index_tree.json

资产类型根节点 seq:
    stk=599  fund=627107  index=660325  bond=646491
    future=657455  option=661628  fxrate=691326  hk=655302  global=691160
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import requests
import websockets

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

BFF_BASE = "https://quantapi.10jqka.com.cn/quantapigw/data_browser_web"
CDP_URL = "http://localhost:9222"

# 各资产类型的根节点 seq
ROOT_SEQS = {
    "stk": 599,
    "fund": 627107,
    "index": 660325,
    "bond": 646491,
    "future": 657455,
    "option": 661628,
    "fxrate": 691326,
    "spot": 680802,
    "hk": 655302,
    "global": 691160,
}


async def fetch_via_cdp(ws_url: str, api_url: str) -> dict | list:
    """通过 CDP 在浏览器中执行 fetch 请求（自带 cookies）。"""
    async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
        js = f"""
        (async () => {{
            const resp = await fetch("{api_url}", {{credentials: 'include'}});
            return await resp.text();
        }})()
        """
        await ws.send(json.dumps({
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {"expression": js, "awaitPromise": True},
        }))
        resp = json.loads(await ws.recv())
        text = resp.get("result", {}).get("result", {}).get("value", "")
        return json.loads(text) if text else {}


def get_ws_url() -> str:
    """获取第一个 CDP page 的 WebSocket URL。"""
    try:
        pages = requests.get(f"{CDP_URL}/json", timeout=5).json()
    except Exception:
        raise RuntimeError(
            "无法连接到 Chrome CDP。请先运行:\n"
            "  .venv/bin/python3 skills/ifind/scripts/browse_ifind.py launch-chrome"
        )
    if pages:
        return pages[0]["webSocketDebuggerUrl"]
    raise RuntimeError("No CDP pages found")


async def explore_tree(
    ws_url: str, seq: int, type_: str, depth: int = 0, max_depth: int = 8
) -> list[dict]:
    """递归探索指标树，返回叶子节点。"""
    if depth > max_depth:
        return []

    url = f"{BFF_BASE}/index_tree/list_by_seq?seq={seq}&type={type_}"
    try:
        data = await fetch_via_cdp(ws_url, url)
    except Exception as e:
        print(f"{'  ' * depth}❌ seq={seq} 请求失败: {e}", file=sys.stderr)
        return []

    children = data.get("data", data) if isinstance(data, dict) else data
    if not isinstance(children, list):
        return []

    leaves = []
    for child in children:
        name = child.get("idxName", "")
        en_name = child.get("idxEnName", "")
        child_seq = child.get("seq", 0)
        has_children = child.get("children", 0)

        if en_name:  # 叶子节点
            param_list = child.get("paramList", [])
            data_type = child.get("dataType", "")
            params_summary = [
                {"pId": p.get("pId", ""), "pName": p.get("pName", ""), "pDefault": p.get("pDefault", "")}
                for p in param_list
            ]
            print(f"{'  ' * depth}📊 {name} → {en_name} [{data_type}] params={json.dumps(params_summary, ensure_ascii=False)}")
            leaves.append({
                "idxName": name,
                "idxEnName": en_name,
                "dataType": data_type,
                "idxUnit": child.get("idxUnit", ""),
                "paramList": param_list,
                "idxPath": child.get("idxPath", ""),
            })
        elif has_children:  # 非叶子，递归
            print(f"{'  ' * depth}📁 {name} (seq={child_seq})")
            sub_leaves = await explore_tree(ws_url, child_seq, type_, depth + 1, max_depth)
            leaves.extend(sub_leaves)
            await asyncio.sleep(0.05)

    return leaves


async def run(args: argparse.Namespace) -> None:
    ws_url = get_ws_url()
    print(f"CDP WebSocket: {ws_url}", file=sys.stderr)

    seq = args.seq or ROOT_SEQS.get(args.type)
    if seq is None:
        print(f"未知资产类型: {args.type}。可选: {', '.join(ROOT_SEQS.keys())}", file=sys.stderr)
        sys.exit(1)

    print(f"\n探索: type={args.type} seq={seq} max_depth={args.depth}")
    print("=" * 70)

    leaves = await explore_tree(ws_url, seq, args.type, max_depth=args.depth)

    print(f"\n→ 共 {len(leaves)} 个叶子指标")

    if args.output:
        output_path = Path(args.output)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(leaves, f, ensure_ascii=False, indent=2)
        print(f"已保存到: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="iFinD 指标树探索工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="资产类型根节点: " + ", ".join(f"{k}={v}" for k, v in ROOT_SEQS.items()),
    )
    parser.add_argument("--type", "-t", default="stk", help="资产类型 (stk/fund/index/bond/...)")
    parser.add_argument("--seq", "-s", type=int, help="起始 seq (不指定则使用根节点)")
    parser.add_argument("--depth", "-d", type=int, default=3, help="最大递归深度 (默认 3)")
    parser.add_argument("--output", "-o", help="输出 JSON 文件路径")

    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
