"""FMP 证券检索 — 按名称/代码/ISIN/CUSIP/CIK 查找标的, 确认精确 symbol 后再取数.

用法:
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py "apple"
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py 600519 --mode symbol
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py US0378331005 --mode isin
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py "贵州茅台" --exchange SHH
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from data.pipeline.clients.fmp_client import request  # noqa: E402

MODE_ENDPOINT = {
    "name": "search-name",
    "symbol": "search-symbol",
    "isin": "search-isin",
    "cusip": "search-cusip",
    "cik": "search-cik",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="FMP 证券检索")
    parser.add_argument("query", help="检索词 (公司名 / 代码片段 / ISIN / CUSIP / CIK)")
    parser.add_argument("--mode", choices=sorted(MODE_ENDPOINT), default=None,
                        help="检索方式 (默认: name+symbol 双路合并)")
    parser.add_argument("--exchange", default=None, help="交易所过滤 (如 NASDAQ / NYSE / SHH / SHZ / HKSE)")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    modes = [args.mode] if args.mode else ["symbol", "name"]
    seen: set[str] = set()
    rows: list[dict] = []
    for mode in modes:
        params = {"query": args.query, "limit": args.limit}
        if args.exchange:
            params["exchange"] = args.exchange
        data = request(MODE_ENDPOINT[mode], params)
        for item in data if isinstance(data, list) else []:
            sym = item.get("symbol", "")
            if sym and sym not in seen:
                seen.add(sym)
                rows.append(item)

    if not rows:
        print("无匹配结果。建议: 换关键词 / 去掉 --exchange / 换 --mode")
        return 1

    print(f"{'symbol':<14} {'name':<44} {'exchange':<10} {'currency':<8}")
    print("-" * 80)
    for item in rows[: args.limit]:
        print(f"{item.get('symbol', ''):<14} {str(item.get('name', ''))[:42]:<44} "
              f"{str(item.get('exchangeShortName') or item.get('exchange', '')):<10} "
              f"{str(item.get('currency', '')):<8}")
    print(f"\n共 {len(rows)} 条 (显示前 {min(len(rows), args.limit)} 条)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
