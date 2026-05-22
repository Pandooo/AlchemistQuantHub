#!/usr/bin/env python3
"""scaffold.py — 从 SPEC.md 渲染 strategy.py 骨架.

输入: strategy/research/{user}/{category}/{name}/SPEC.md
输出: strategy/research/{user}/{category}/{name}/exploration/strategy.py

产出 strategy.py .
SPEC 参数提取 + RQAlphaPlusRunner 调用已提级到quant_core.strategy.StrategyRunner, 由 backtest skill 的 run_backtest.py 调用.

模板来自 quant_core.strategy.templates, 与 factor/templates.py 对齐.

用法:
    .venv/bin/python3 agent/skills/strategy/construct/scripts/scaffold.py \\
        strategy/research/{user}/{category}/{name}/SPEC.md \\
        [--force]

退出码: 0=成功 / 1=路径错 / 2=SPEC 解析失败 / 3=输出已存在 (用 --force 覆盖)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]


HEADER_FIELDS = [
    "strategy_code", "strategy_name", "author", "version",
    "category", "horizon", "asset", "turnover", "description",
    "market", "frequency",
]


def extract_header(spec_md: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in HEADER_FIELDS + ["来源类型", "来源报告", "文献ID", "策略族"]:
        m = re.search(rf"\*\*{re.escape(f)}\*\*\s*[:：]\s*`?([^`\n]+?)`?(?:\s|$)", spec_md)
        if not m:
            continue
        v = m.group(1).strip().rstrip("。.,，").strip()
        for sep in ["←", "  #", "(", "（"]:
            if sep in v:
                v = v.split(sep)[0].strip()
        out[f] = v
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="从 SPEC.md 渲染 strategy.py")
    parser.add_argument("spec", help="SPEC.md 路径")
    parser.add_argument("--force", action="store_true", help="已存在文件覆盖")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = ROOT / spec_path
    if not spec_path.exists():
        print(f"SPEC 不存在: {spec_path}", file=sys.stderr)
        return 1

    spec_md = spec_path.read_text(encoding="utf-8")
    header = extract_header(spec_md)
    if "strategy_code" not in header:
        print("SPEC header 缺 strategy_code, 无法 scaffold", file=sys.stderr)
        return 2

    exploration = spec_path.parent / "exploration"
    exploration.mkdir(parents=True, exist_ok=True)
    strategy_py = exploration / "strategy.py"

    if not args.force and strategy_py.exists():
        print(f"已存在 (用 --force 覆盖): {strategy_py}", file=sys.stderr)
        return 3

    # 来源类型 → origin
    origin_map = {"研报复现": "research_replication", "自建": "self_built"}
    raw_origin = header.get("来源类型", "research_replication")
    origin = origin_map.get(raw_origin, raw_origin)

    from quant_core.strategy.templates import render_default_template

    code = render_default_template(
        strategy_code=header.get("strategy_code", "STRATEGY_V1"),
        strategy_name=header.get("strategy_name", header.get("strategy_code", "")),
        author=header.get("author", ""),
        version=header.get("version", "0.1.0"),
        category=header.get("category", "active"),
        market=header.get("market", "CN_STOCK"),
        frequency=header.get("frequency", "D"),
        description=header.get("description", ""),
        origin=origin,
        horizon=header.get("horizon", "M"),
        asset=header.get("asset", "stock"),
        turnover=header.get("turnover", "mid"),
    )

    strategy_py.write_text(code, encoding="utf-8")

    def _rel(p: Path) -> str:
        try:
            return str(p.relative_to(ROOT))
        except ValueError:
            return str(p)

    print(f"✓ {_rel(strategy_py)}")
    print(f"strategy_code  : {header.get('strategy_code')}")
    print(f"origin         : {origin}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
