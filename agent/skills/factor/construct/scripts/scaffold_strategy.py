#!/usr/bin/env python3
# TODO(auto-strategy-replicate): 待 auto-strategy-replicate 从 beta 毕业后迁移至 auto-strategy-replicate 插件
"""scaffold_strategy.py — 从 SPEC 配套策略声明渲染 rounds/r{N}/strategy.py 骨架

★ 触发条件 (construct §4.3): SPEC §0 来源章节 / §3 信号定义中明确描述了"基于因子的交易策略"
  (e.g. 多空组合 / Top-K 等权 / 行业内对冲 / 月末调仓规则). 单纯因子值评估**不**调用本脚本.

骨架走 quant_core.strategy.StrategyBase, 实现可运行的 init + handle_bar. 多策略 → 单文件多 class.
tags 必须含 is_temporary: True (本文件仅本轮 backtest Phase B 使用, 不入 strategy/standard/).

用法:
    # 单策略
    .venv/bin/python3 agent/skills/factor/construct/scripts/scaffold_strategy.py \\
        factor/research/{user}/{name} --round r1 \\
        --strategies "TopK_Equal:30:M:top"
    # ↑ 格式: <ClassNameSuffix>:<top_k>:<rebalance>:<side>
    #    side 支持 top/bottom; long-short/spread 类策略需要 agent 按 SPEC 手写.

    # 多策略 (逗号分隔)
    ... --strategies "TopK_Equal:30:M:top,BottomK_Equal:30:M:bottom"

退出码: 0=PASS / 1=因子目录不存在 / 2=参数非法 / 3=strategy.py 已存在 (拒绝覆盖)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.utils.round_manager import (  # noqa: E402
    get_current_round_dir,
    next_round_dir,
    save_round_metadata,
)


HEADER = '''"""
Strategy: 因子 {factor_name} 的配套策略复现 (源自 SPEC §0 原报告)
仅本轮回测使用, 不入 strategy/standard/.

★ 触发: rounds/{round}/strategy.py — backtest Phase B 才执行
★ 多策略: 本文件含 {n_strategies} 个 StrategyBase 子类
"""
from __future__ import annotations

import pandas as pd
from pathlib import Path

from quant_core.strategy import StrategyBase

'''


CLASS_TEMPLATE = '''
class {class_name}(StrategyBase):
    """{description}

    来源: SPEC §0 原报告 — 复现口径, 与原文锚点对比.
    """
    strategy_code = "FACTOR_BT_{factor_code_lower}_{suffix_lower}"
    tags = {{
        "category": "factor_replication",
        "based_on_factor": "{factor_code}",
        "is_temporary": True,           # ★ 不入 strategy/standard/
    }}

    def __init__(self{init_params}):
{init_assignments}
        self._factor_cache_dir = None   # 由 backtest Phase B 注入
        self._factor_score_dir = None   # 由 backtest Phase B 注入
        self._scores = pd.DataFrame()
        self._current_targets = set()
        self._last_rebalance_key = None

    def init(self, context):
        self._scores = self._load_factor_scores()
        self._current_targets = set()
        self._last_rebalance_key = None

    def handle_bar(self, context, bar_dict):
        if self._scores.empty:
            return
        key = self._rebalance_key(context)
        if key == self._last_rebalance_key:
            return
        self._last_rebalance_key = key

        now = getattr(context, "now", None)
        if now is None:
            return
        current_date = pd.Timestamp(now).strftime("%Y-%m-%d")
        hist = self._scores.loc[self._scores.index <= current_date]
        if hist.empty:
            return
        row = self._ranked_scores(hist.iloc[-1].dropna())
        targets = self._tradable_top(row, bar_dict)
        if not targets:
            return

        from rqalpha.apis import order_target_percent
        target_set = set(targets)
        for symbol in sorted(self._current_targets - target_set):
            order_target_percent(symbol, 0.0)
        weight = 1.0 / len(targets)
        for symbol in targets:
            order_target_percent(symbol, weight)
        self._current_targets = target_set

    def _load_factor_scores(self) -> pd.DataFrame:
        roots = []
        for attr in ("_factor_score_dir", "_factor_cache_dir"):
            value = getattr(self, attr, None)
            if value:
                roots.append(Path(value))
        for root in roots:
            candidates = [
                root / "{factor_code}" / "score.parquet",
                root / "score.parquet",
            ]
            for path in candidates:
                if path.exists():
                    scores = pd.read_parquet(path).sort_index()
                    scores.index = pd.Index([str(v)[:10] for v in scores.index], name="date")
                    scores.columns = pd.Index([str(v) for v in scores.columns], name="symbol")
                    return scores
        return pd.DataFrame()

    def _rebalance_key(self, context) -> str:
        now = pd.Timestamp(getattr(context, "now", pd.Timestamp.today()))
        freq = str(self.rebalance).upper()
        if freq.startswith("M"):
            return now.strftime("%Y-%m")
        if freq.startswith("W"):
            iso = now.isocalendar()
            return f"{{iso.year}}-W{{iso.week:02d}}"
        if freq.startswith("Q"):
            return f"{{now.year}}-Q{{now.quarter}}"
        if freq.startswith("Y"):
            return now.strftime("%Y")
        return now.strftime("%Y-%m-%d")

    def _ranked_scores(self, row: pd.Series) -> pd.Series:
        return row.sort_values(ascending=self.long_side == "bottom")

    def _tradable_top(self, row: pd.Series, bar_dict) -> list[str]:
        selected = []
        for symbol in row.index:
            symbol = str(symbol)
            try:
                _ = bar_dict[symbol]
            except Exception:
                continue
            selected.append(symbol)
            if len(selected) >= self.top_k:
                break
        return selected
'''


def parse_strategies(spec_str: str) -> list[dict]:
    """解析 --strategies 参数为 list of dict.

    格式: "TopK_Equal:30:M:top,BottomK_Equal:30:M:bottom"
    → [{suffix: "TopK_Equal", param1: "30", param2: "M", side: "top"}, ...]
    """
    out = []
    for raw in spec_str.split(","):
        raw = raw.strip()
        if not raw:
            continue
        parts = raw.split(":")
        suffix = parts[0].strip()
        param1 = parts[1].strip() if len(parts) > 1 else ""
        param2 = parts[2].strip() if len(parts) > 2 else "M"
        side = parts[3].strip().lower() if len(parts) > 3 else _infer_side(suffix)
        if side not in {"top", "bottom"}:
            raise ValueError(
                f"策略 {suffix!r} side={side!r} 不受通用脚手架支持; "
                "construct 只能泛化生成 top/bottom 多头等权策略, long-short/spread/hedge 请按 SPEC 手写 strategy.py"
            )
        out.append({"suffix": suffix, "param1": param1, "param2": param2, "side": side})
    return out


def _infer_side(suffix: str) -> str:
    key = suffix.lower()
    unsupported = ("longshort", "long_short", "spread", "hedge", "short", "q5_q1", "q1_q5")
    if any(token in key for token in unsupported):
        return "unsupported"
    if any(token in key for token in ("bottom", "low", "small", "inverse")):
        return "bottom"
    return "top"


def _strategy_code(factor_code: str, suffix: str) -> str:
    suffix_key = re.sub(r"[^0-9a-zA-Z_]+", "_", suffix).strip("_").lower() or "simple"
    return f"FACTOR_BT_{factor_code.lower()}_{suffix_key}"


def _class_name_from_suffix(suffix: str) -> str:
    clean = re.sub(r"[^0-9A-Za-z_]+", "_", suffix).strip("_") or "Simple"
    parts = [p for p in clean.split("_") if p]
    name = "".join(p[:1].upper() + p[1:] for p in parts) + "Strategy"
    if not re.match(r"^[A-Za-z_]", name):
        name = f"Strategy{name}"
    return name


def render_class(strategy: dict, factor_code: str, round_name: str) -> str:
    """单 class 渲染."""
    suffix = strategy["suffix"]
    p1, p2 = strategy["param1"], strategy["param2"]
    side = strategy["side"]

    # 简单的 param 推断: 数字 → top_k; 字母 → rebalance
    init_params = ""
    init_assigns = []
    top_k = "30"
    rebalance_token = p2.upper() if p2 else "M"
    rebalance = rebalance_token if re.match(r"^[DWMQY]$", rebalance_token) else "M"
    if p1 and p1.isdigit():
        top_k = p1
        init_params += f", top_k: int = {p1}"
        init_assigns.append("        self.top_k = max(int(top_k), 1)")
    else:
        init_assigns.append(f"        self.top_k = {top_k}")
    init_params += f", rebalance: str = '{rebalance}'"
    init_assigns.append("        self.rebalance = str(rebalance)")
    init_assigns.append(f"        self.long_side = {side!r}")

    return CLASS_TEMPLATE.format(
        class_name=_class_name_from_suffix(suffix),
        description=f"策略 {suffix} (top_k={top_k}, rebalance={rebalance}, side={side})",
        factor_code=factor_code,
        factor_code_lower=factor_code.lower(),
        suffix_lower=re.sub(r"[^0-9a-zA-Z_]+", "_", suffix).strip("_").lower() or "simple",
        init_params=init_params,
        init_assignments="\n".join(init_assigns) if init_assigns else "        pass",
        top_k=top_k,
        rebalance=rebalance,
        round=round_name,
    )


def _resolve_round_dir(factor_dir: Path, round_name: str) -> Path:
    if round_name in {"latest", "current"}:
        current = get_current_round_dir(factor_dir)
        if current is not None:
            return current
        return next_round_dir(factor_dir)
    if not re.match(r"^r\d+$", round_name):
        raise ValueError(f"round 必须是 rN/latest/current, 收到 {round_name!r}")
    round_dir = factor_dir / "rounds" / round_name
    round_dir.mkdir(parents=True, exist_ok=True)
    latest = factor_dir / "rounds" / "latest"
    if latest.is_symlink() or latest.exists():
        latest.unlink()
    latest.symlink_to(round_name)
    return round_dir


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def main() -> None:
    parser = argparse.ArgumentParser(description="渲染 rounds/r{N}/strategy.py 骨架")
    parser.add_argument("factor_dir", help="因子目录路径 (含 SPEC.md)")
    parser.add_argument("--round", default="latest", help="轮次名 (e.g. r1/latest; 默认 latest)")
    parser.add_argument(
        "--strategies", required=True,
        help='策略清单, 逗号分隔. 格式 "<Suffix>:<top_k>:<rebalance>:<side>". e.g. "TopK_Equal:30:M:top,BottomK_Equal:30:M:bottom"',
    )
    parser.add_argument("--factor-code", default=None,
                        help="主因子 code (默认从 SPEC §2.1 header 提取)")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的 strategy.py")
    args = parser.parse_args()

    factor_dir = Path(args.factor_dir)
    if not factor_dir.is_absolute():
        factor_dir = ROOT / factor_dir
    if not factor_dir.exists():
        print(f"❌ 因子目录不存在: {factor_dir}", file=sys.stderr)
        sys.exit(1)

    try:
        strategies = parse_strategies(args.strategies)
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        sys.exit(2)
    if not strategies:
        print(f"❌ --strategies 解析为空: {args.strategies}", file=sys.stderr)
        sys.exit(2)

    try:
        round_dir = _resolve_round_dir(factor_dir, args.round)
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        sys.exit(2)

    out_path = round_dir / "strategy.py"
    if out_path.exists() and not args.force:
        print(f"❌ strategy.py 已存在 (用 --force 覆盖): {out_path}", file=sys.stderr)
        sys.exit(3)

    # 提取 factor_code (SPEC §2.1 header)
    factor_code = args.factor_code
    factor_name = factor_dir.name
    if not factor_code:
        spec_path = factor_dir / "SPEC.md"
        if spec_path.exists():
            txt = spec_path.read_text(encoding="utf-8")
            m = re.search(r"factor_code\*\*\s*:\s*`?([A-Z_][A-Z0-9_]+)`?", txt)
            if m:
                factor_code = m.group(1)
                m2 = re.search(r"factor_name\*\*\s*:\s*`?([^`\n]+)`?", txt)
                if m2:
                    factor_name = m2.group(1).strip().strip("`")
    factor_code = factor_code or factor_dir.name.upper()

    body = HEADER.format(
        factor_name=factor_name,
        round=round_dir.name,
        n_strategies=len(strategies),
    )
    for strat in strategies:
        body += render_class(strat, factor_code, round_dir.name)

    try:
        compile(body, str(out_path), "exec")
    except SyntaxError as exc:
        print(f"❌ strategy.py 模板语法错误: {exc}", file=sys.stderr)
        sys.exit(2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(body, encoding="utf-8")
    strategy_codes = [_strategy_code(factor_code, s["suffix"]) for s in strategies]
    meta_path = save_round_metadata(
        round_dir,
        phases={"construct": "done"},
        strategy_codes=strategy_codes,
        has_strategy=True,
    )
    print(f"✅ 已写入 {out_path}")
    print(f"   含 {len(strategies)} 个 StrategyBase 子类: {[s['suffix'] for s in strategies]}")
    print(f"   strategy_codes: {strategy_codes}")
    print(f"   metadata: {_rel(meta_path)}")


if __name__ == "__main__":
    main()
