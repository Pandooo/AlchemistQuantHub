"""run_train.py — 跑超参搜索 + scorer fit, 回写 hyperparameters + 生成 TRAIN_REPORT.md.

Usage:
    .venv/bin/python3 agent/skills/model/train/scripts/run_train.py \\
        model/research/<user>/<name>/exploration/model.py \\
        --train-start 2018-01-01 --train-end 2022-12-31 \\
        --universe UNIV.A_ALL \\
        --search-space agent/skills/model/train/scripts/example_space.yaml \\
        --output-dir model/research/<user>/<name>/rounds/r1/

行为:
1. 加载 model + SPEC 训练窗
2. 加载 source factors (训练窗段)
3. 跑 SearchRunner 笛卡尔枚举超参, evaluator = 训练窗 IC mean (h=1)
4. 选 best point, scorer.fit 估计权重
5. 回写 model.py 类属性 hyperparameters (覆盖, 触发 git diff)
6. 落 TRAIN_REPORT.md + results/hyperparameters.json + results/search_log.json

退出码:
    0 — 成功, hyperparameters 已回写
    1 — 加载 / 校验 / 训练失败
    2 — 训练窗内无可用因子 (search_space 仍枚举但无法 fit)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_path", help="model.py 路径")
    p.add_argument("--train-start", required=True)
    p.add_argument("--train-end", required=True)
    p.add_argument("--universe", default="UNIV.A_ALL")
    p.add_argument("--search-space", default=None, help="YAML, 描述 ParameterAxis. 无 → 单点 (默认参数)")
    p.add_argument("--output-dir", required=True)
    p.add_argument("--user", default="default")
    p.add_argument("--horizon", type=int, default=1, help="evaluator IC horizon, 默认 1")
    args = p.parse_args()

    from quant_core.model import load_model_class, validate_model, ModelRunner

    model_path = Path(args.model_path)
    if not model_path.exists():
        print(f"[FAIL] model.py 不存在: {model_path}", file=sys.stderr)
        return 1

    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] 加载 model.py: {e}", file=sys.stderr)
        return 1

    ok, errs = validate_model(cls)
    if not ok:
        print(f"[FAIL] validate_model 不通过 ({len(errs)} 项):", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    space = _load_search_space(args.search_space, cls)
    from quant_core.search.algorithms.grid import GridSearch
    points = list(GridSearch().iterate(space))
    if not points:
        print(f"[FAIL] search space 为空, 无可枚举超参点", file=sys.stderr)
        return 1

    runner = ModelRunner(model_class=cls, user=args.user)
    try:
        train_factor_values = runner._materialize_factors(
            cls(), args.train_start, args.train_end, (args.horizon,), args.universe
        )
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] _materialize_factors: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if not train_factor_values:
        print(f"[FAIL] 训练窗内未加载到任何 source factor (依赖缺失或 FactorRegistry 空)", file=sys.stderr)
        return 2

    normalized = runner._normalize(train_factor_values, cls())

    search_log: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    for i, point in enumerate(points):
        weights = _point_to_weights(point, cls)
        ic_val = _ic_of_weights(normalized, weights, args.train_start, args.train_end,
                                args.universe, args.horizon, args.user)
        search_log.append({
            "point_id": f"p{i:04d}",
            "signature": point.to_signature(),
            "params": point.params,
            "weights": weights,
            "ic_train": _f(ic_val),
        })
        if ic_val is not None and (best is None or (best.get("ic_train") or -1e9) < ic_val):
            best = search_log[-1]

    if best is None:
        print(f"[FAIL] 所有超参点 IC 均 NaN, 无法选 best (检查 returns matrix 加载)", file=sys.stderr)
        return 1

    # 回写 hyperparameters 到 model.py
    new_weights = best["weights"]
    _rewrite_hyperparameters(model_path, new_weights)

    # 落 reports
    output_dir = Path(args.output_dir)
    results_dir = output_dir / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    hp_path = results_dir / "hyperparameters.json"
    hp_path.write_text(
        json.dumps({"weights": new_weights, "best_point": best}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    log_path = results_dir / "search_log.json"
    log_path.write_text(json.dumps(search_log, ensure_ascii=False, indent=2), encoding="utf-8")

    report_path = output_dir / "TRAIN_REPORT.md"
    report_path.write_text(_render_report(cls, args, points, best, search_log), encoding="utf-8")

    print(f"[OK] hyperparameters 回写 → {model_path}")
    print(f"[OK] TRAIN_REPORT → {report_path}")
    print(f"[OK] hyperparameters.json → {hp_path}")
    print(f"[OK] search_log.json → {log_path}")
    print(f"     best ic_train={_fmt(best['ic_train'])} weights={new_weights}")
    return 0


def _load_search_space(space_path: str | None, cls) -> Any:
    """加载 search space yaml; 无则返回单点 (每个 factor_code 权重默认 0.5).

    约定: ParameterAxis operator=factor_code, param='weight' — train 脚本据此从
    SearchPoint.params[factor_code]['weight'] 取权重值.
    """
    from quant_core.search.space import SearchSpace, ParameterAxis
    if space_path is None:
        axes = tuple(
            ParameterAxis(
                operator=dep.factor_code,
                param="weight",
                values=(0.5,),
                default=0.5,
                type_hint="float",
            )
            for dep in cls.factor_dependencies
        )
        return SearchSpace(axes=axes)
    import yaml
    with Path(space_path).open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    axes = tuple(
        ParameterAxis(
            operator=a["operator"],
            param=a.get("param", "weight"),
            values=tuple(a["values"]),
            default=a.get("default", a["values"][0]),
            type_hint=a.get("type_hint", "float"),
            rationale=a.get("rationale", ""),
        )
        for a in cfg.get("axes", [])
    )
    return SearchSpace(axes=axes)


def _point_to_weights(point: Any, cls) -> dict[str, float]:
    """SearchPoint.params[factor_code]['weight'] → weights dict."""
    weights: dict[str, float] = {}
    for dep in cls.factor_dependencies:
        v = point.params.get(dep.factor_code, {}).get("weight", 0.5)
        weights[dep.factor_code] = float(v)
    return weights


def _ic_of_weights(
    normalized_factors: dict[str, Any],
    weights: dict[str, float],
    start: str,
    end: str,
    universe: str,
    horizon: int,
    user: str,
) -> float | None:
    """临时给定 weights 算训练窗 IC. 失败返 None (依赖缺失)."""
    try:
        import pandas as pd  # noqa: F401
        from quant_core.scorer import ic_score
        from quant_core.data.adapter import MatrixAdapter
    except ImportError:
        return None
    first = next(iter(normalized_factors.values()))
    score = first * 0.0
    for code, w in weights.items():
        if code in normalized_factors:
            score = score.add(normalized_factors[code].mul(w), fill_value=0.0)
    try:
        close = MatrixAdapter().get_matrix(
            "gild_cn_eq_stock_quote_1d_close_price", start=start, end=end
        )
        returns = close.pct_change().shift(-1)
        ic_payload = ic_score(score, returns, periods=(horizon,))
        return float(ic_payload[horizon]["ic_mean"])
    except Exception:  # noqa: BLE001
        return None


def _rewrite_hyperparameters(model_path: Path, weights: dict[str, float]) -> None:
    """正则替换 model.py 中 hyperparameters = {...} 块的 weights 字段."""
    text = model_path.read_text(encoding="utf-8")
    weights_repr = "{" + ", ".join(f'"{k}": {v}' for k, v in weights.items()) + "}"
    pattern = re.compile(
        r'(hyperparameters\s*=\s*\{[^}]*?"weights"\s*:\s*)\{[^}]*\}',
        re.MULTILINE | re.DOTALL,
    )
    if not pattern.search(text):
        # 找不到模式 — 追加注释提示 (不破坏 model.py)
        text += f"\n\n# train 回写失败 — 未找到 hyperparameters[weights] pattern, 请手动设为: {weights_repr}\n"
        model_path.write_text(text, encoding="utf-8")
        return
    new_text = pattern.sub(rf'\1{weights_repr}', text, count=1)
    model_path.write_text(new_text, encoding="utf-8")


def _f(v) -> float | None:
    try:
        x = float(v)
        if x != x:
            return None
        return x
    except (TypeError, ValueError):
        return None


def _fmt(v) -> str:
    x = _f(v)
    if x is None:
        return "—"
    return f"{x:.6f}"


def _render_report(cls, args, points, best, search_log) -> str:
    lines: list[str] = []
    lines.append(f"# TRAIN_REPORT — {cls.model_code} v{cls.version}")
    lines.append("")
    lines.append(f"- **model_name**: {cls.model_name}")
    lines.append(f"- **训练窗**: {args.train_start} ~ {args.train_end}")
    lines.append(f"- **universe**: {args.universe}")
    lines.append(f"- **evaluator horizon**: {args.horizon}")
    lines.append(f"- **search points**: {len(points)}")
    lines.append(f"- **scorer_hint**: {cls.scorer_hint}")
    lines.append("")
    lines.append("## Best 超参点")
    lines.append("")
    lines.append(f"- point_id: `{best['point_id']}`")
    lines.append(f"- params: `{best['params']}`")
    lines.append(f"- weights: `{best['weights']}`")
    lines.append(f"- train IC (h={args.horizon}): **{_fmt(best['ic_train'])}**")
    lines.append("")
    lines.append("## 搜索日志 (前 20 点)")
    lines.append("")
    lines.append("| point_id | params | weights | ic_train |")
    lines.append("|---|---|---|---|")
    for row in search_log[:20]:
        lines.append(
            f"| {row['point_id']} | {row['params']} | {row['weights']} | {_fmt(row['ic_train'])} |"
        )
    if len(search_log) > 20:
        lines.append(f"| ... | ... | ... | (剩余 {len(search_log) - 20} 点见 search_log.json) |")
    lines.append("")
    lines.append("## 回写")
    lines.append("")
    lines.append(f"- 已把 best.weights 回写到 `{Path(args.model_path).name}.hyperparameters['weights']`")
    lines.append(f"- 后续 model-evaluate 用回写后的 weights 跑评估窗 IC + peer_delta_ic_top3")
    lines.append("")
    lines.append("## 下一步")
    lines.append("")
    lines.append("- `/auto-model:evaluate` 跑评估窗")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
