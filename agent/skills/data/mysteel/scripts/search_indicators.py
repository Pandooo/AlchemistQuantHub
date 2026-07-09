#!/usr/bin/env python3
"""Mysteel 三步搜索: 框架搜索 + 树形浏览 + 指标获取。

用法:
  # Step 1: 框架搜索 (中文关键词 → 框架路径)
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --keyword "螺纹钢 上海 现货价"
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --keyword "铁矿石 港口 库存"

  # Step 2: 树形浏览 (展开子节点)
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --tree 286819      # 黑色
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --tree 463243      # 螺纹钢>价格

  # Step 3: 获取指标 (拿到 code + 名称 + 元数据)
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --indicators 463381  # 国际钢价

  # 组合: 搜索 + 自动展开到指标
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --keyword "焦炭 价格" --deep

  # 一级分类树
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --roots

  # 本地 catalog 搜索 (MDS API 拉取后可用)
  .venv/bin/python3 skills/mysteel/scripts/search_indicators.py --local --breed 螺纹钢 --metric 价格
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd

from data.pipeline.base.cache_path import MYSTEEL_CACHE

CATALOG_PARQUET = MYSTEEL_CACHE / "_catalog" / "catalog_full.parquet"

FIELD_MAP = {
    "breed": "BREED_NAME",
    "metric": "METRIC_NAME",
    "city": "CITY_NAME",
    "port": "PORT_NAME",
    "province": "PROVINCE_NAME",
    "company": "CP_NAME",
    "spec": "SC_NAME",
    "material": "MQ_NAME",
    "freq": "FREQUENCY_NAME",
    "db": "DB_NAME",
    "sort": "SORT_NAME",
    "market": "MARKET_NAME",
    "country": "COUNTRY_NAME",
}

DISPLAY_COLS = [
    "INDEX_CODE", "INDEX_NAME", "FREQUENCY_NAME", "BREED_NAME",
    "CITY_NAME", "METRIC_NAME", "STATUS", "BEGIN_DATE", "END_DATE",
]


def get_client():
    from data.pipeline.clients.mysteel_client import create_mysteel_client_api, MysteelTokenError
    try:
        return create_mysteel_client_api()
    except MysteelTokenError:
        print("❌ Mysteel Client API token 未找到。")
        print("   请确保钢联智能版终端LITE App 已登录过 (token 自动从 ~/mySteel/liteshareinfo.json 读取)。")
        print("   也可手动配置: config/settings.yaml → mysteel.client_token")
        sys.exit(1)


# ── Client API: 框架搜索 ──────────────────────────────────────────

def cmd_keyword(args):
    """框架搜索: 中文关键词 → 框架路径列表。"""
    client = get_client()
    results = client.search_frame(args.keyword, size=args.limit)

    if not results:
        print(f"未找到匹配 [{args.keyword}] 的框架。")
        print("建议: 尝试更宽泛的关键词，或用 --roots 浏览一级分类。")
        return

    print(f"\n找到 {len(results)} 个匹配框架:\n")
    for i, r in enumerate(results, 1):
        path = r.get("fullPath", "")
        fids = r.get("frameIds", [])
        leaf = fids[-1] if fids else "?"
        print(f"  {i:>2}. {path}")
        print(f"      叶子 frameId: {leaf}")

    if args.deep:
        tsv = getattr(args, "tsv", False)
        all_rows = []
        if not tsv:
            print("\n--- 自动展开到指标 ---")
        for r in results[:5]:
            fids = r.get("frameIds", [])
            path = r.get("fullPath", "")
            if not fids:
                continue
            leaf = fids[-1]
            indicators = client.get_indicators(leaf)
            if indicators:
                if not tsv:
                    print(f"\n  [{path}] -> {len(indicators)} 个指标:")
                _print_indicators(indicators, indent=4, tsv=False if all_rows else tsv)
                if tsv:
                    all_rows.extend(_extract_indicator_rows(indicators))
            else:
                children = client.get_category_children(leaf)
                for child in children:
                    if child.get("data", {}).get("hasIndex"):
                        child_indicators = client.get_indicators(child["key"])
                        if child_indicators:
                            if not tsv:
                                print(f"\n  [{path}|{child['title']}] -> {len(child_indicators)} 个指标:")
                            _print_indicators(child_indicators, indent=4, tsv=False if all_rows else tsv)
                            if tsv:
                                all_rows.extend(_extract_indicator_rows(child_indicators))
        # TSV 模式下如果有后续批次, 只输出数据行 (header 已在首批输出)
        if tsv and all_rows and len(all_rows) > 0:
            pass  # header + rows 已在 _print_indicators 中输出

    if not getattr(args, "tsv", False):
        print()


# ── Client API: 树形浏览 ──────────────────────────────────────────

def cmd_roots(args):
    """显示一级分类树。"""
    client = get_client()
    roots = client.get_category_tree()
    if not roots:
        print("⚠️ 获取分类树失败。")
        return

    print(f"\n{'='*60}")
    print(f"  钢联数据 一级分类 ({len(roots)} 个)")
    print(f"{'='*60}\n")
    for node in roots:
        title = node.get("title", "")
        key = node.get("key", "")
        print(f"  {title:<12} key={key}")
    print(f"\n用法: --tree <key> 展开子节点\n")


def cmd_tree(args):
    """展开指定节点的子节点。"""
    client = get_client()
    children = client.get_category_children(args.tree)

    if not children:
        print(f"节点 {args.tree} 无子节点 (可能是叶子节点，尝试 --indicators {args.tree})")
        return

    print(f"\n节点 {args.tree} 的子节点 ({len(children)} 个):\n")
    for node in children:
        title = node.get("title", "")
        key = node.get("key", "")
        is_leaf = node.get("isLeaf", False)
        has_index = node.get("data", {}).get("hasIndex", False)
        markers = []
        if has_index:
            markers.append("📊有指标")
        if is_leaf:
            markers.append("🍃叶子")
        marker_str = f" ({', '.join(markers)})" if markers else ""
        print(f"  {title:<30} key={key}{marker_str}")

    print(f"\n用法: --tree <key> 继续展开 | --indicators <key> 获取指标列表\n")


# ── Client API: 指标获取 ──────────────────────────────────────────

def cmd_indicators(args):
    """获取节点下的全部指标。"""
    client = get_client()
    indicators = client.get_indicators(args.indicators)

    if not indicators:
        print(f"节点 {args.indicators} 下无指标。可能原因:")
        print(f"  1. 该节点没有 hasIndex=true")
        print(f"  2. 需要用 --tree {args.indicators} 继续展开")
        return

    if not args.tsv:
        print(f"\n节点 {args.indicators}: {len(indicators)} 个指标\n")
    _print_indicators(indicators, indent=2, search_filter=args.filter_name, tsv=args.tsv)


def _extract_indicator_rows(indicators: list[dict], search_filter: str = "") -> list[dict]:
    """从 API 响应中提取指标行。"""
    rows = []
    for item in indicators:
        idx = item.get("index", {})
        name = idx.get("name", "")
        if search_filter and search_filter.lower() not in name.lower():
            continue
        rows.append({
            "code": idx.get("code", ""),
            "name": name,
            "unit": idx.get("unitNameZh", ""),
            "frequency": idx.get("dataTypeName", ""),
            "beginDate": idx.get("beginDate", ""),
            "lastDate": idx.get("lastDate", ""),
            "dataValue": idx.get("dataValue", ""),
        })
    return rows


def _print_indicators(indicators: list[dict], indent: int = 2,
                       search_filter: str = "", tsv: bool = False):
    """格式化打印指标列表。tsv=True 时输出制表符分隔格式。"""
    rows = _extract_indicator_rows(indicators, search_filter)

    if tsv:
        print("code\tname\tunit\tfrequency\tbeginDate\tlastDate\tdataValue")
        for r in rows:
            print(f"{r['code']}\t{r['name']}\t{r['unit']}\t{r['frequency']}\t{r['beginDate']}\t{r['lastDate']}\t{r['dataValue']}")
        return

    pad = " " * indent
    for r in rows:
        print(f"{pad}{r['code']}  {r['name']}")
        print(f"{pad}  单位: {r['unit']} | 频度: {r['frequency']} | 范围: {r['beginDate']} ~ {r['lastDate']} | 最新值: {r['dataValue']}")

    if search_filter and not rows:
        print(f"{pad}(过滤 [{search_filter}] 无匹配)")
    elif search_filter:
        print(f"{pad}(显示 {len(rows)}/{len(indicators)} 个, 过滤: {search_filter})")


# ── 本地 catalog 搜索 (MDS API) ──────────────────────────────────

def cmd_local(args):
    """本地 catalog parquet 搜索。"""
    if not CATALOG_PARQUET.exists():
        print(f"⚠️ 本地目录不存在: {CATALOG_PARQUET}")
        print("   请先运行: .venv/bin/python3 skills/mysteel/scripts/explore_catalog.py")
        return

    df = pd.read_parquet(CATALOG_PARQUET)
    mask = pd.Series([True] * len(df), index=df.index)

    for param_name, col_name in FIELD_MAP.items():
        value = getattr(args, param_name, None)
        if value and col_name in df.columns:
            mask &= df[col_name].fillna("").str.contains(value, case=False, na=False)

    if args.keyword and "INDEX_NAME" in df.columns:
        for kw in args.keyword.split():
            mask &= df["INDEX_NAME"].fillna("").str.contains(kw, case=False, na=False)

    if not args.include_inactive and "STATUS" in df.columns:
        mask &= df["STATUS"] == 1

    result = df[mask]

    if result.empty:
        print("未找到匹配的指标。")
        return

    total = len(result)
    limit = args.limit
    df_show = result.head(limit)

    if args.json:
        cols = [c for c in DISPLAY_COLS if c in df_show.columns]
        records = df_show[cols].to_dict(orient="records")
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        print(f"\n找到 {total} 个匹配指标" + (f" (显示前 {limit} 个)" if total > limit else "") + ":\n")
        cols = [c for c in DISPLAY_COLS if c in df_show.columns]
        col_widths = {"INDEX_CODE": 16, "INDEX_NAME": 50, "STATUS": 4}
        for _, row in df_show.iterrows():
            line = ""
            for c in cols:
                w = col_widths.get(c, 12)
                val = str(row.get(c, ""))
                if len(val) > w:
                    val = val[:w - 2] + ".."
                line += f"{val:<{w}}  "
            print(f"  {line}")


# ── CLI 入口 ──────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Mysteel 指标搜索")

    # Client API 模式
    parser.add_argument("--keyword", type=str, help="框架搜索 (中文关键词)")
    parser.add_argument("--deep", action="store_true", help="自动展开到指标 (配合 --keyword)")
    parser.add_argument("--roots", action="store_true", help="显示一级分类树")
    parser.add_argument("--tree", type=str, help="展开子节点 (frameId)")
    parser.add_argument("--indicators", type=str, help="获取节点下指标 (frameId)")
    parser.add_argument("--filter-name", type=str, default="", help="按指标名称过滤 (配合 --indicators)")

    # 本地 catalog 模式
    parser.add_argument("--local", action="store_true", help="使用本地 catalog 搜索")
    for param_name in FIELD_MAP:
        parser.add_argument(f"--{param_name}", type=str, help=f"按 {FIELD_MAP[param_name]} 过滤 (本地)")

    # 通用
    parser.add_argument("--tsv", action="store_true", help="TSV 输出 (制表符分隔, 供 Excel 粘贴)")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    parser.add_argument("--include-inactive", action="store_true", help="包含停维指标")
    parser.add_argument("--limit", type=int, default=30, help="最大显示数")

    args = parser.parse_args()

    if args.roots:
        cmd_roots(args)
    elif args.tree:
        cmd_tree(args)
    elif args.indicators:
        cmd_indicators(args)
    elif args.keyword and not args.local:
        cmd_keyword(args)
    elif args.local or any(getattr(args, p, None) for p in FIELD_MAP):
        cmd_local(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
