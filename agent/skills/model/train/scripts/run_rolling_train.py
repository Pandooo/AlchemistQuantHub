#!/usr/bin/env python3
"""run_rolling_train.py — 滚动训练 (window_months 滑动 + 每窗一次 SearchRunner + LinearScorer.fit).

用法:
    .venv/bin/python3 agent/skills/model/train/scripts/run_rolling_train.py \\
        model/research/<user>/<name>/exploration/model.py \\
        --train-start 2018-01-01 --train-end 2024-12-31 \\
        --window-months 36 --step-months 3 \\
        --universe UNIV.A_ALL \\
        --search-space agent/skills/model/train/scripts/example_space.yaml \\
        --output-dir model/research/<user>/<name>/rounds/r{N}/ \\
        --horizon 1

行为:
1. 切训练窗 [start, end] 为 N 个滑动子窗 (window_months 宽, step_months 步长)
2. 每个子窗调内部 _train_one_window → SearchRunner + LinearScorer.fit → best.coef
3. 汇总每窗 best.coef → rolling_weights dict (key=window_end_date, value=weights)
4. 把 rolling_weights 走 quant_core.model.write_hyperparameters 写到 model.py
5. 落 ROLLING_TRAIN_REPORT.md + results/rolling_search_log.json (每窗一行)

退出码: 0 PASS / 1 加载/校验失败 / 2 依赖缺失 / 3 任一窗失败
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_path")
    p.add_argument("--train-start", required=True)
    p.add_argument("--train-end", required=True)
    p.add_argument("--window-months", type=int, default=36)
    p.add_argument("--step-months", type=int, default=3)
    p.add_argument("--universe", default="UNIV.A_ALL")
    p.add_argument("--search-space", default=None)
    p.add_argument("--output-dir", required=True)
    p.add_argument("--user", default="default")
    p.add_argument("--horizon", type=int, default=1)
    args = p.parse_args()

    from quant_core.model import load_model_class, validate_model, write_hyperparameters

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

    windows = _build_windows(args.train_start, args.train_end, args.window_months, args.step_months)
    if not windows:
        print(f"[FAIL] 训练窗 [{args.train_start}, {args.train_end}] 切不出 ≥1 个 {args.window_months}-月子窗", file=sys.stderr)
        return 1
    print(f"[INFO] 切出 {len(windows)} 个滑动子窗 (window={args.window_months}M, step={args.step_months}M)")

    rolling_log: list[dict] = []
    for i, (w_start, w_end) in enumerate(windows):
        print(f"\n=== Window {i+1}/{len(windows)}: {w_start} ~ {w_end} ===")
        try:
            row = _train_one_window(cls, args, w_start, w_end)
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] window {w_end}: {type(e).__name__}: {e}", file=sys.stderr)
            return 3
        row["window_id"] = f"w{i:03d}"
        row["window_start"] = w_start
        row["window_end"] = w_end
        rolling_log.append(row)
        if row.get("best_coef"):
            print(f"  best ic_train={row.get('ic_train')!s:>10}, weights={row['best_coef']}")

    # 汇总 rolling_weights: 用 window_end_date 作 key
    rolling_weights = {
        row["window_end"]: row["best_coef"]
        for row in rolling_log
        if row.get("best_coef")
    }
    if not rolling_weights:
        print(f"[FAIL] 所有窗 IC 均 NaN / 全失败, 无可写 rolling_weights", file=sys.stderr)
        return 3

    # 回写 model.py: hyperparameters['rolling_weights'] = {...} +
    #                hyperparameters['weights'] = 最后一窗的 coef (向后兼容 predict)
    last_coef = rolling_log[-1].get("best_coef") or {}
    try:
        write_hyperparameters(model_path, {
            "rolling_weights": rolling_weights,
            "weights": last_coef,
        })
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] write_hyperparameters: {e}", file=sys.stderr)
        return 1

    output_dir = Path(args.output_dir)
    results_dir = output_dir / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "rolling_search_log.json").write_text(
        json.dumps(rolling_log, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (results_dir / "rolling_weights.json").write_text(
        json.dumps(rolling_weights, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "ROLLING_TRAIN_REPORT.md").write_text(
        _render_report(cls, args, windows, rolling_log, rolling_weights), encoding="utf-8"
    )
    print(f"\n[OK] rolling 训练完毕")
    print(f"     windows={len(windows)}, valid_windows={len(rolling_weights)}")
    print(f"     ROLLING_TRAIN_REPORT → {output_dir / 'ROLLING_TRAIN_REPORT.md'}")
    print(f"     rolling_weights → {results_dir / 'rolling_weights.json'}")
    return 0


def _build_windows(start: str, end: str, window_months: int, step_months: int) -> list[tuple[str, str]]:
    """切出 [(w_start, w_end), ...] 滑动子窗, 全部 ≤ end."""
    s = datetime.strptime(start, "%Y-%m-%d").date()
    e = datetime.strptime(end, "%Y-%m-%d").date()
    windows: list[tuple[str, str]] = []
    cursor = s
    while True:
        w_end = _add_months(cursor, window_months) - _one_day()
        if w_end > e:
            break
        windows.append((cursor.isoformat(), w_end.isoformat()))
        cursor = _add_months(cursor, step_months)
    return windows


def _add_months(d: date, months: int) -> date:
    """简单的月增加 (不依赖 dateutil)."""
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    try:
        return date(y, m, d.day)
    except ValueError:
        # 跨月日期 fallback (e.g. 1-31 → 2-31 不存在 → 2-28/29)
        from calendar import monthrange
        last = monthrange(y, m)[1]
        return date(y, m, last)


def _one_day():
    from datetime import timedelta
    return timedelta(days=1)


def _train_one_window(cls, args, w_start: str, w_end: str) -> dict:
    """跑一窗 train: 复用 run_train.py 内部 _build_scorer + SearchRunner + LinearScorer.fit.

    sandbox 缺 pandas 时直接返 ic_train=NaN + best_coef={}, 不抛错 (整个 rolling 继续).
    """
    from quant_core.model import ModelRunner
    from quant_core.search.space import SearchSpace, ParameterAxis
    from quant_core.search.runner import SearchRunner

    # 复用 run_train 的 search space loader
    sys.path.insert(0, str(ROOT / "agent/skills/model/train/scripts"))
    from run_train import _load_search_space, _build_scorer, _f  # noqa: E402

    space = _load_search_space(args.search_space, cls.scorer_hint or "linear")
    runner = ModelRunner(model_class=cls, user=args.user)

    try:
        factor_values = runner._materialize_factors(
            cls(), w_start, w_end, (args.horizon,), args.universe
        )
        if not factor_values:
            return {"ic_train": None, "best_coef": {}, "reason": "factor_values empty"}
        normalized = runner._normalize(factor_values, cls())
        from quant_core.data.adapter import MatrixAdapter
        from quant_core.factor.forward_returns import compute_single_period_return
        from quant_core.scorer.ic_scorer import ic_score
        close = MatrixAdapter().get_matrix(
            "gild_cn_eq_stock_quote_1d_close_price", start=w_start, end=w_end,
        )
        train_returns = compute_single_period_return(close)
    except Exception as e:  # noqa: BLE001
        return {"ic_train": None, "best_coef": {}, "reason": str(e)[:100]}

    def evaluator(point: Any) -> dict:
        try:
            scorer = _build_scorer(cls.scorer_hint or "linear", point)
            scorer.fit(normalized, train_returns)
            score_panel = scorer.score_panel(normalized, coef_mode="walk_forward")
            ic_payload = ic_score(score_panel, train_returns, periods=(args.horizon,))
            return {
                "ic_train": float(ic_payload[args.horizon]["ic_mean"]),
                "coef_last": (scorer._last_coef.to_dict() if hasattr(scorer, "_last_coef")
                              and scorer._last_coef is not None else {}),
            }
        except Exception as e:  # noqa: BLE001
            return {"ic_train": float("nan"), "coef_last": {}, "error": str(e)}

    sr = SearchRunner(space=space, evaluator=evaluator)
    results = sr.run()
    best: dict | None = None
    for r in results:
        if isinstance(r.value, dict):
            ic_t = _f(r.value.get("ic_train"))
            if ic_t is not None and (best is None or (best.get("ic_train") or -1e9) < ic_t):
                best = {"ic_train": ic_t, "best_coef": r.value.get("coef_last", {})}
    if best is None:
        return {"ic_train": None, "best_coef": {}, "reason": "all IC NaN"}
    return best


def _render_report(cls, args, windows, log, rolling_weights) -> str:
    lines = [
        f"# ROLLING_TRAIN_REPORT — {cls.model_code} v{cls.version}", "",
        f"- model_name: {cls.model_name}",
        f"- 训练窗总区间: {args.train_start} ~ {args.train_end}",
        f"- window: {args.window_months}M | step: {args.step_months}M",
        f"- 子窗数: {len(windows)} | 有效 (ic_train 非 NaN): {len(rolling_weights)}",
        f"- universe: {args.universe} | evaluator horizon: {args.horizon}",
        f"- scorer: {cls.scorer_hint}", "",
        "## 每窗 best 摘要", "",
        "| window_id | start | end | ic_train | weights |",
        "|---|---|---|---|---|",
    ]
    for row in log:
        ic_t = row.get("ic_train")
        ic_str = f"{ic_t:.6f}" if isinstance(ic_t, (int, float)) and ic_t == ic_t else "—"
        coef = row.get("best_coef") or {}
        coef_str = ", ".join(f"{k}={v:+.4f}" for k, v in coef.items()) if coef else "—"
        lines.append(f"| {row['window_id']} | {row['window_start']} | {row['window_end']} | {ic_str} | {coef_str} |")
    lines += [
        "", "## 回写",
        "",
        f"- `hyperparameters['rolling_weights']` = {{window_end_date: weights}} dict ({len(rolling_weights)} 条)",
        f"- `hyperparameters['weights']` = 最后一窗 coef (向后兼容 predict, 默认仍用最新系数)",
        "",
        "## 下一步",
        "",
        "- predict 时可改 `model.predict` 内 weights 来源为 `self.hyperparameters.get('rolling_weights')` 按日期查找 (滚动应用)",
        "- 或继续用 `weights` 走最新系数 (无 rolling 行为)",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
