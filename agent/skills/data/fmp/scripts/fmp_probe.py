"""FMP 健康检查 — 验证 api key 有效性与各类别 endpoint 的套餐权限.

用法:
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_probe.py           # 核心 8 项
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_probe.py --full    # 全类别 16 项
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from data.pipeline.clients.fmp_client import request  # noqa: E402

CORE_PROBES = [
    ("行情 quote", "quote", {"symbol": "AAPL"}),
    ("日线 EOD", "historical-price-eod/light", {"symbol": "AAPL", "from": "2026-06-01", "to": "2026-06-10"}),
    ("利润表", "income-statement", {"symbol": "AAPL", "limit": 1}),
    ("关键指标", "key-metrics", {"symbol": "AAPL", "limit": 1}),
    ("符号检索", "search-symbol", {"query": "AAPL"}),
    ("指数行情", "quote-short", {"symbol": "^GSPC"}),
    ("A股行情", "quote-short", {"symbol": "600519.SS"}),
    ("国债利率", "treasury-rates", {"from": "2026-06-01", "to": "2026-06-10"}),
]

FULL_PROBES = CORE_PROBES + [
    ("分钟线", "historical-chart/5min", {"symbol": "AAPL", "from": "2026-07-06", "to": "2026-07-07"}),
    ("分析师预测", "analyst-estimates", {"symbol": "AAPL", "period": "annual", "limit": 1}),
    ("个股新闻", "news/stock", {"symbols": "AAPL", "limit": 2}),
    ("宏观指标", "economic-indicators", {"name": "GDP"}),
    ("ETF持仓", "etf/holdings", {"symbol": "SPY", "limit": 3}),
    ("内部人交易", "insider-trading/search", {"symbol": "AAPL", "limit": 2}),
    ("外汇行情", "quote-short", {"symbol": "EURUSD"}),
    ("SP500成分", "sp500-constituent", {}),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="FMP api key / endpoint 权限健康检查")
    parser.add_argument("--full", action="store_true", help="探测全部类别 (默认只探核心 8 项)")
    args = parser.parse_args()

    probes = FULL_PROBES if args.full else CORE_PROBES
    print(f"{'检查项':<12} {'endpoint':<36} {'状态':<6} {'行数':>6} {'耗时':>8}")
    print("-" * 76)
    failed = 0
    for name, endpoint, params in probes:
        t0 = time.monotonic()
        try:
            data = request(endpoint, params, max_retries=1)
            n = len(data) if isinstance(data, list) else 1
            status, rows = "OK", str(n)
            if isinstance(data, list) and n == 0:
                status = "EMPTY"
        except Exception as e:
            status, rows = "FAIL", "-"
            failed += 1
            print(f"{name:<12} {endpoint:<36} {status:<6} {rows:>6} {'':>8}  {e}")
            continue
        finally:
            dt = time.monotonic() - t0
        print(f"{name:<12} {endpoint:<36} {status:<6} {rows:>6} {dt:>7.1f}s")

    print("-" * 76)
    print(f"结果: {len(probes) - failed}/{len(probes)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
