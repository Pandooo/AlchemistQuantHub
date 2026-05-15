#!/usr/bin/env python3
"""run_phase_b.py — model evaluate Phase B: model.score → 策略复现 → nav/sharpe.

两种 mode:

simple (默认, 离线快速验证):
    score → 每个调仓日取 top_k → 等权 → 与 next-period returns 点乘 → cumulative nav
    无 RQAlphaPlus / rqalpha 依赖, 适合 sandbox + 快速 sanity.

rqalpha (真实回测):
    构造 StrategyBase 子类持有 score panel + 调 RQAlphaPlusRunner.run
    走米筐引擎, 含真实撮合 / 滑点 / 佣金 / T+1. sandbox 不可用 (需 venv + uv add rqalpha).

输出:
    rounds/r{N}/BACKTEST_REPORT.md + results/phase_b_nav.json + (rqalpha 模式) trades.csv

用法:
    .venv/bin/python3 agent/skills/model/evaluate/scripts/run_phase_b.py \\
        model/research/<user>/<name>/exploration/model.py \\
        --start 2023-01-01 --end 2024-12-31 \\
        --top-k 50 --rebalance-freq M \\
        [--mode simple|rqalpha] \\
        --output-dir model/research/<user>/<name>/rounds/r{N}/

退出码: 0 PASS / 1 加载失败 / 2 依赖缺失 / 3 score 加载失败
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_path")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--top-k", type=int, default=50)
    p.add_argument("--rebalance-freq", choices=("D", "W", "M"), default="M")
    p.add_argument("--mode", choices=("simple", "rqalpha"), default="simple")
    p.add_argument("--universe", default="UNIV.A_ALL")
    p.add_argument("--output-dir", required=True)
    p.add_argument("--score-parquet", default=None,
                   help="可选: 直接从 .data/cache/model/.../score.parquet 加载, 跳过 ModelRunner")
    args = p.parse_args()

    from quant_core.model import load_model_class, validate_model

    model_path = Path(args.model_path)
    if not model_path.exists():
        print(f"[FAIL] model.py 不存在: {model_path}", file=sys.stderr)
        return 1
    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] load_model_class: {e}", file=sys.stderr)
        return 1
    ok, errs = validate_model(cls)
    if not ok:
        print(f"[FAIL] validate_model: {errs}", file=sys.stderr)
        return 1

    output_dir = Path(args.output_dir)
    results_dir = output_dir / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    # 加载 score
    try:
        score = _load_score(cls, args)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] _load_score: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    if score is None:
        print(f"[FAIL] score 加载失败 (无 cache / ModelRunner 不可用)", file=sys.stderr)
        return 3

    print(f"[OK] score loaded: shape={score.shape if hasattr(score, 'shape') else '?'}")

    if args.mode == "simple":
        return _run_simple(cls, args, score, output_dir, results_dir)
    return _run_rqalpha(cls, args, score, output_dir, results_dir)


def _load_score(cls, args):
    """优先级: --score-parquet → .data/cache/model/{theme}/{name}/score.parquet → ModelRunner.run."""
    try:
        import pandas as pd
    except ImportError as e:
        raise RuntimeError(f"pandas 缺失: {e}") from e

    if args.score_parquet:
        return pd.read_parquet(args.score_parquet)

    cache_path = ROOT / ".data" / "cache" / "model" / (cls.theme or "uncategorized") / cls.model_code.lower() / "score.parquet"
    if cache_path.exists():
        print(f"[INFO] 从 cache 加载: {cache_path}")
        return pd.read_parquet(cache_path)

    # fallback: 现跑 ModelRunner
    print(f"[INFO] cache 不存在, 现跑 ModelRunner.run({args.start}, {args.end})")
    from quant_core.model import ModelRunner
    result = ModelRunner(model_class=cls).run(
        start=args.start, end=args.end, universe=args.universe,
    )
    if result.metrics.get("evaluator") != "ic_score":
        return None
    return result.scores


def _run_simple(cls, args, score, output_dir: Path, results_dir: Path) -> int:
    """离线 top_k 等权 PnL 计算 — 不依赖 rqalpha, 快速验证."""
    try:
        import pandas as pd
        from quant_core.data.adapter import MatrixAdapter
        from quant_core.factor.forward_returns import compute_single_period_return
    except ImportError as e:
        print(f"[FAIL] simple 模式依赖缺失: {e}", file=sys.stderr)
        return 2

    try:
        close = MatrixAdapter().get_matrix(
            "gild_cn_eq_stock_quote_1d_close_price",
            start=args.start, end=args.end,
        )
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] close 加载: {e}", file=sys.stderr)
        return 2

    single_ret = compute_single_period_return(close)

    # rebalance 日 — 简化用 score.index 的 M 频末 / W 频末 / 全部
    rebal_dates = _resample_dates(score.index, args.rebalance_freq)

    # 构 weight panel
    weight = pd.DataFrame(0.0, index=score.index, columns=score.columns)
    last_w = None
    for t in score.index:
        if t in rebal_dates:
            row = score.loc[t].dropna()
            top = row.nlargest(args.top_k).index
            new_w = pd.Series(0.0, index=score.columns)
            if len(top) > 0:
                new_w.loc[top] = 1.0 / len(top)
            last_w = new_w
        if last_w is not None:
            weight.loc[t] = last_w

    # daily portfolio return = sum(w_t * ret_{t+1})
    aligned_ret = single_ret.reindex(index=weight.index, columns=weight.columns).shift(-1)
    port_ret = (weight * aligned_ret).sum(axis=1)
    nav = (1.0 + port_ret.fillna(0)).cumprod()

    # 简单 metrics
    annualizer = 252
    mean_ret = port_ret.mean() * annualizer
    std_ret = port_ret.std() * (annualizer ** 0.5)
    sharpe = mean_ret / std_ret if std_ret > 0 else float("nan")
    max_dd = float((nav / nav.cummax() - 1).min())
    total_ret = float(nav.iloc[-1] - 1) if len(nav) else 0.0

    summary = {
        "mode": "simple",
        "model_code": cls.model_code,
        "start": args.start, "end": args.end,
        "top_k": args.top_k, "rebalance_freq": args.rebalance_freq,
        "n_rebal_dates": int(len(rebal_dates)),
        "total_return": total_ret,
        "annualized_return": float(mean_ret),
        "annualized_vol": float(std_ret),
        "sharpe": float(sharpe) if sharpe == sharpe else None,
        "max_drawdown": max_dd,
    }

    (results_dir / "phase_b_nav.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # nav series 落 csv
    nav.to_csv(results_dir / "phase_b_nav.csv", header=["nav"])
    weight.to_parquet(results_dir / "phase_b_weight.parquet")

    (output_dir / "BACKTEST_REPORT.md").write_text(
        _render_simple_report(cls, args, summary), encoding="utf-8"
    )

    print(f"[OK] BACKTEST_REPORT → {output_dir / 'BACKTEST_REPORT.md'}")
    print(f"     total_ret={total_ret:.2%}, sharpe={sharpe:.3f}, max_dd={max_dd:.2%}")
    return 0


def _run_rqalpha(cls, args, score, output_dir: Path, results_dir: Path) -> int:
    """RQAlphaPlus 真实回测 — 构造 ModelScoreStrategy 子类持有 score panel."""
    try:
        from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner
        from quant_core.strategy.strategy_base import StrategyBase
    except ImportError as e:
        print(f"[FAIL] rqalpha 模式依赖缺失 (sandbox? `uv add rqalpha`): {e}", file=sys.stderr)
        return 2

    # 动态构造 strategy 类 — 持有 score panel + top_k
    score_panel = score
    top_k = args.top_k
    rebal_freq = args.rebalance_freq

    class ModelScoreStrategy(StrategyBase):  # noqa: D401
        strategy_code = f"{cls.model_code}_PHASE_B"
        tags = {"category": "model_score_topk", "horizon": rebal_freq, "top_k": top_k}

        def init(self, context):  # noqa: D401
            from rqalpha.apis import scheduler  # noqa: F401
            context.score_panel = score_panel
            context.top_k = top_k
            context.last_holdings: set = set()

        def handle_bar(self, context, bar_dict):
            from rqalpha.apis import order_target_percent, get_position
            now = context.now.date() if hasattr(context.now, "date") else context.now
            # 取当日 score (容忍非交易日缺失)
            try:
                row = context.score_panel.loc[str(now)]
            except KeyError:
                return
            row = row.dropna()
            top = row.nlargest(context.top_k).index.tolist()
            target = set(top)
            # 平掉退出 top 的
            for sid in (context.last_holdings - target):
                order_target_percent(sid, 0.0)
            # 等权下单 top
            if top:
                w = 1.0 / len(top)
                for sid in top:
                    order_target_percent(sid, w)
            context.last_holdings = target

    try:
        runner = RQAlphaPlusRunner()
    except RuntimeError as e:
        print(f"[FAIL] {e}", file=sys.stderr)
        return 2

    result = runner.run(
        ModelScoreStrategy(),
        start_date=args.start, end_date=args.end,
        initial_cash=1_000_000, benchmark="000300.XSHG",
        universe=None,
        strategy_name=f"{cls.model_code}_PHASE_B",
        output_file=str(results_dir / "phase_b_rqalpha_result.pkl"),
    )

    summary = {
        "mode": "rqalpha",
        "model_code": cls.model_code,
        "start": args.start, "end": args.end,
        "top_k": top_k, "rebalance_freq": rebal_freq,
        "summary": dict(result.summary) if hasattr(result, "summary") else {},
    }
    (results_dir / "phase_b_nav.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    (output_dir / "BACKTEST_REPORT.md").write_text(
        _render_rqalpha_report(cls, args, summary), encoding="utf-8"
    )
    print(f"[OK] BACKTEST_REPORT → {output_dir / 'BACKTEST_REPORT.md'}")
    return 0


def _resample_dates(idx, freq: str):
    import pandas as pd
    if freq == "D":
        return set(idx)
    if freq == "W":
        return set(pd.Series(idx).groupby(pd.Grouper(freq="W")).last().dropna())
    if freq == "M":
        return set(pd.Series(idx).groupby(pd.Grouper(freq="M")).last().dropna())
    return set(idx)


def _render_simple_report(cls, args, s) -> str:
    sharpe = s["sharpe"] if s["sharpe"] is not None else float("nan")
    return f"""# BACKTEST_REPORT (Phase B simple) — {cls.model_code}

- mode: simple (离线 top_k 等权 PnL)
- model_code: {cls.model_code} v{cls.version}
- 回测窗: {args.start} ~ {args.end}
- top_k: {args.top_k} | rebalance_freq: {args.rebalance_freq}
- 调仓日数: {s['n_rebal_dates']}

## 关键指标

| 指标 | 值 |
|---|---|
| total_return | {s['total_return']:.2%} |
| annualized_return | {s['annualized_return']:.2%} |
| annualized_vol | {s['annualized_vol']:.2%} |
| sharpe | {sharpe:.3f} |
| max_drawdown | {s['max_drawdown']:.2%} |

## 注意

simple 模式不含交易成本 / 滑点 / T+1 / 涨跌停过滤. 仅快速 sanity. 真实回测请走 `--mode rqalpha`.

## 产物
- `results/phase_b_nav.json` 关键指标
- `results/phase_b_nav.csv` nav 序列
- `results/phase_b_weight.parquet` 调仓权重 panel
"""


def _render_rqalpha_report(cls, args, s) -> str:
    return f"""# BACKTEST_REPORT (Phase B rqalpha) — {cls.model_code}

- mode: rqalpha (米筐真实回测)
- model_code: {cls.model_code} v{cls.version}
- 回测窗: {args.start} ~ {args.end}
- top_k: {args.top_k} | rebalance_freq: {args.rebalance_freq}

## RQAlphaPlus summary

```json
{json.dumps(s.get('summary', {}), ensure_ascii=False, indent=2, default=str)}
```

## 产物
- `results/phase_b_rqalpha_result.pkl` 完整 BacktestResult (含 nav/positions/trades)
- `results/phase_b_nav.json` 关键指标摘要
"""


if __name__ == "__main__":
    sys.exit(main())
