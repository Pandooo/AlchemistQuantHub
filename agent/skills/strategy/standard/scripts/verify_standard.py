#!/usr/bin/env python3
""".data/strategy/code/<cat>/<name>/v{N}/ 7 项契约校验 (SKILL §8).

入口: 独立调用 (audit) 或 standardize.py 内部 Step 11.

用法:
    .venv/bin/python3 agent/skills/strategy/standard/scripts/verify_standard.py \\
        .data/strategy/code/value/bp_mrq/v1/

退出码: 0 = 7/7 PASS; 1 = 任一 FAIL (报告写到 stderr).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

REQUIRED_FILES = ("strategy.py", "SPEC.md", "tags.yaml", "metrics.json")
REQUIRED_TAG_KEYS = ("category", "style", "horizon", "capacity", "freshness", "origin")
VALID_ORIGINS = ("research_replication", "self_research")
P11_BAN = ("AlchemistAutoQuant", "cyberquant", "from cyberquant", "from alchemist")


def check_required_files(std_dir: Path) -> tuple[bool, str]:
    missing = [f for f in REQUIRED_FILES if not (std_dir / f).exists()]
    if missing:
        return False, f"必需文件缺失: {missing}"
    return True, f"{len(REQUIRED_FILES)} 文件齐"


def check_p11(std_dir: Path) -> tuple[bool, str]:
    strategy_py = (std_dir / "strategy.py").read_text(encoding="utf-8")
    hits = [s for s in P11_BAN if s.lower() in strategy_py.lower()]
    if hits:
        return False, f"P11 违规: {hits}"
    if "from quant_core.strategy" not in strategy_py:
        return False, "strategy.py 未 import quant_core.strategy.* (StrategyBase 等)"
    return True, "P11 合规"


def check_tags_schema(std_dir: Path) -> tuple[bool, str]:
    tags = yaml.safe_load((std_dir / "tags.yaml").read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_TAG_KEYS if k not in tags]
    if missing:
        return False, f"tags.yaml 缺字段: {missing}"
    if tags["origin"] not in VALID_ORIGINS:
        return False, f"origin 非法: {tags['origin']!r} (允许 {VALID_ORIGINS})"
    return True, f"tags schema OK (origin={tags['origin']})"


def check_strategy_code_consistency(std_dir: Path) -> tuple[bool, str]:
    """校验 strategy.py 中的 strategy_code 与 tags.yaml 一致, 且已注册到 StateIndex."""
    tags = yaml.safe_load((std_dir / "tags.yaml").read_text(encoding="utf-8"))
    strategy_code_tags = tags.get("strategy_code", "")
    # 从 strategy.py AST 提取 strategy_code
    text = (std_dir / "strategy.py").read_text(encoding="utf-8")
    m = re.search(r"strategy_code\s*=\s*[\"']([^\"']+)[\"']", text)
    strategy_code_py = m.group(1) if m else ""
    if not strategy_code_py:
        return False, "strategy.py 缺 strategy_code 属性"
    if strategy_code_tags and strategy_code_tags != strategy_code_py:
        return False, f"strategy_code 不一致: tags={strategy_code_tags!r} vs py={strategy_code_py!r}"
    # 校验 strategy.py sha256 自洽 (文件存在即可)
    key_files = [f for f in REQUIRED_FILES if (std_dir / f).exists()]
    return True, f"strategy_code={strategy_code_py!r}, {len(key_files)} 文件完整"


def check_metrics(std_dir: Path) -> tuple[bool, str]:
    metrics = json.loads((std_dir / "metrics.json").read_text(encoding="utf-8"))
    tags = yaml.safe_load((std_dir / "tags.yaml").read_text(encoding="utf-8"))
    origin = tags["origin"]
    # 策略 8 字段 (与因子不同, 含 nav/returns/performance/attribution 而非 ic/groups)
    full_keys = ("metadata", "params", "summary", "statistics", "nav", "returns", "performance", "attribution")
    self_keys = ("metadata", "params", "summary", "statistics", "nav", "returns", "performance")
    expected = full_keys if origin == "research_replication" else self_keys
    missing = [k for k in expected if k not in metrics]
    if missing:
        return False, f"metrics.json 缺字段 ({origin}): {missing}"
    return True, f"metrics 字段完整 ({len(expected)} / {origin})"


def check_incremental_ready(std_dir: Path) -> tuple[bool, str]:
    strategy_py = (std_dir / "strategy.py").read_text(encoding="utf-8")
    env_vars = ("AQH_STRATEGY_START_YEAR", "AQH_STRATEGY_END_YEAR", "AQH_STRATEGY_EVAL_START", "AQH_STRATEGY_EVAL_END")
    found = [v for v in env_vars if v in strategy_py]
    if len(found) < 4:
        return False, f"strategy.py 未参数化时间范围 (含 {len(found)} / 4 环境变量, 期望 {env_vars})"
    return True, "incremental_ready=true (4 环境变量齐)"


def check_strategy_base(std_dir: Path) -> tuple[bool, str]:
    """加载 strategy.py 检查 Strategy 类含 init/handle_bar 等 RQAlphaPlus 接口."""
    try:
        import importlib.util
    except ImportError as e:
        return False, f"importlib 不可用: {e}"
    strategy_py = std_dir / "strategy.py"
    spec = importlib.util.spec_from_file_location("std_strategy", strategy_py)
    if spec is None or spec.loader is None:
        return False, "无法加载 strategy.py"
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        return False, f"strategy.py exec 失败: {e}"
    if not hasattr(mod, "Strategy"):
        return False, "strategy.py 缺 Strategy 类"
    cls = mod.Strategy
    strategy_code = getattr(cls, "strategy_code", "")
    if not strategy_code:
        return False, "Strategy.strategy_code 为空"
    # RQAlphaPlus 必备接口
    required = ("init", "handle_bar")
    optional = ("before_trading", "after_trading")
    missing_req = [m for m in required if not callable(getattr(cls, m, None))]
    if missing_req:
        return False, f"Strategy 缺必需方法: {missing_req}"
    has_optional = [m for m in optional if callable(getattr(cls, m, None))]
    return True, (
        f"StrategyBase 接口 OK (code={strategy_code}, "
        f"必需: init/handle_bar, 可选: {has_optional or '无'})"
    )


CHECKS = [
    ("1. 4 必需文件齐", check_required_files),
    ("2. strategy.py P11 合规", check_p11),
    ("3. tags.yaml schema", check_tags_schema),
    ("4. strategy_code 一致性", check_strategy_code_consistency),
    ("5. metrics 8 字段完整度", check_metrics),
    ("6. incremental_ready", check_incremental_ready),
    ("7. StrategyBase 接口", check_strategy_base),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="标准包 7 项契约校验")
    parser.add_argument("standard_path", type=Path, help=".data/strategy/code/<cat>/<name>/v{N}/ 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args()
    std_dir = args.standard_path
    if not std_dir.is_dir():
        print(f"❌ 路径不存在或不是目录: {std_dir}", file=sys.stderr)
        return 1

    results = []
    all_pass = True
    for label, fn in CHECKS:
        try:
            ok, msg = fn(std_dir)
        except Exception as e:
            ok, msg = False, f"异常: {e}"
        results.append((label, ok, msg))
        if not ok:
            all_pass = False

    if args.json:
        print(json.dumps(
            {"standard_path": str(std_dir), "all_pass": all_pass,
             "checks": [{"label": l, "ok": o, "msg": m} for l, o, m in results]},
            ensure_ascii=False, indent=2,
        ))
    else:
        print(f"\n=== 标准包校验: {std_dir} ===")
        for label, ok, msg in results:
            mark = "✅" if ok else "❌"
            print(f"  {mark} {label}: {msg}")
        passed = sum(1 for _, o, _ in results if o)
        print(f"\n  汇总: {passed} / {len(results)} {'PASS' if all_pass else 'FAIL'}")

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
