"""run_train.py — model 训练: SearchRunner 枚举 scorer 超参 + LinearScorer.fit → 回写 hyperparameters.

Usage:
    .venv/bin/python3 agent/skills/model/train/scripts/run_train.py \\
        model/research/<user>/<name>/exploration/model.py \\
        --train-start 2018-01-01 --train-end 2022-12-31 \\
        --universe UNIV.A_ALL \\
        --search-space agent/skills/model/train/scripts/example_space.yaml \\
        --output-dir model/research/<user>/<name>/rounds/r1/ \\
        --scorer linear --horizon 1

行为 (按 scorer_hint 路由):
1. 加载 model + 校验
2. 加载 search space (yaml axes: operator=scorer类名, param=超参名, e.g. LinearScorer/ridge_alpha)
3. 加载训练窗 source factors (ModelRunner._materialize_factors → FactorRegistry + FactorRunner)
4. _normalize (quant_core.scorer.transform)
5. 加载 training returns (quant_core.factor.forward_returns.compute_forward_returns)
6. SearchRunner 枚举每个 SearchPoint:
   - 实例化对应 scorer (linear → LinearScorer, tree → TreeScorer, nn → NNScorer)
   - scorer.fit(factors_train, returns_h1)
   - scorer.score_panel → 训练窗 IC mean = evaluator value
7. 选 best (max ic_train), 取 best.coef → 回写 hyperparameters['weights']
   (走 quant_core.model.write_hyperparameters AST 改写)
8. 落 TRAIN_REPORT.md + hyperparameters.json + search_log.json

退出码:
    0 — 成功 (hyperparameters 回写)
    1 — 加载 / 校验 / 写回失败
    2 — 依赖缺失 (pandas/scorer 不可用) 或训练窗 source factors 空
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_path", help="model.py 路径")
    p.add_argument("--train-start", required=True)
    p.add_argument("--train-end", required=True)
    p.add_argument("--universe", default="UNIV.A_ALL")
    p.add_argument("--search-space", default=None,
                   help="YAML axes: operator=scorer类名, param=超参名. 无 → 单点 LinearScorer 默认超参")
    p.add_argument("--output-dir", required=True)
    p.add_argument("--user", default="default")
    p.add_argument("--horizon", type=int, default=1, help="evaluator IC horizon")
    p.add_argument("--scorer", default=None,
                   help="覆盖 SPEC scorer_hint (linear/tree/nn/combine). 默认从 model.scorer_hint 取")
    args = p.parse_args()

    from quant_core.model import load_model_class, validate_model, ModelRunner, write_hyperparameters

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

    scorer_kind = (args.scorer or cls.scorer_hint or "linear").lower()
    if scorer_kind not in ("linear", "tree", "nn", "combine", "manual"):
        print(f"[FAIL] 未知 scorer_kind={scorer_kind!r}", file=sys.stderr)
        return 1

    space = _load_search_space(args.search_space, scorer_kind)
    try:
        from quant_core.search.runner import SearchRunner
    except ImportError as e:
        print(f"[FAIL] quant_core.search 不可用: {e}", file=sys.stderr)
        return 2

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

    # 加载训练 returns
    try:
        from quant_core.data.adapter import MatrixAdapter
        from quant_core.factor.forward_returns import compute_single_period_return
        from quant_core.scorer.ic_scorer import ic_score
        close = MatrixAdapter().get_matrix(
            "gild_cn_eq_stock_quote_1d_close_price",
            start=args.train_start, end=args.train_end,
        )
        train_returns = compute_single_period_return(close)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] 加载 training returns: {type(e).__name__}: {e}", file=sys.stderr)
        return 2

    # SearchRunner + evaluator
    def evaluator(point: Any) -> dict[str, Any]:
        scorer = _build_scorer(scorer_kind, point)
        try:
            scorer.fit(normalized, train_returns)
            score_panel = scorer.score_panel(normalized, coef_mode="walk_forward")
            ic_payload = ic_score(score_panel, train_returns, periods=(args.horizon,))
            return {
                "ic_train": float(ic_payload[args.horizon]["ic_mean"]),
                "coef_last": (scorer._last_coef.to_dict() if hasattr(scorer, "_last_coef")
                              and scorer._last_coef is not None else {}),
            }
        except Exception as e:  # noqa: BLE001
            return {"ic_train": float("nan"), "error": str(e), "coef_last": {}}

    sr = SearchRunner(space=space, evaluator=evaluator)
    results = sr.run()

    search_log: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    for i, r in enumerate(results):
        val = r.value if isinstance(r.value, dict) else {"ic_train": float("nan"), "coef_last": {}}
        row = {
            "point_id": f"p{i:04d}",
            "signature": r.point.to_signature(),
            "params": r.point.params,
            "ic_train": _f(val.get("ic_train")),
            "coef_last": val.get("coef_last", {}),
            "error": r.error or val.get("error"),
        }
        search_log.append(row)
        ic_t = row["ic_train"]
        if ic_t is not None and (best is None or (best.get("ic_train") or -1e9) < ic_t):
            best = row

    if best is None or not best.get("coef_last"):
        print(f"[FAIL] 所有超参点 IC 均 NaN / coef 空, 无法回写 weights", file=sys.stderr)
        return 1

    # 回写 hyperparameters (走 quant_core AST 工具)
    new_weights = {k: float(v) for k, v in best["coef_last"].items()}
    try:
        write_hyperparameters(model_path, {"weights": new_weights})
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] write_hyperparameters: {e}", file=sys.stderr)
        return 1

    output_dir = Path(args.output_dir)
    results_dir = output_dir / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    (results_dir / "hyperparameters.json").write_text(
        json.dumps({"weights": new_weights, "best_point": best}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (results_dir / "search_log.json").write_text(
        json.dumps(search_log, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    (output_dir / "TRAIN_REPORT.md").write_text(
        _render_report(cls, args, scorer_kind, results, best, search_log), encoding="utf-8",
    )

    print(f"[OK] hyperparameters 回写 → {model_path}")
    print(f"[OK] TRAIN_REPORT → {output_dir / 'TRAIN_REPORT.md'}")
    print(f"     best ic_train={_fmt(best['ic_train'])} weights={new_weights}")
    return 0


def _load_search_space(space_path: str | None, scorer_kind: str) -> Any:
    """加载 search space yaml.

    yaml axes 格式 (与 quant_core.search.ParameterAxis 对齐):
        axes:
          - operator: LinearScorer      ← scorer 类名
            param: ridge_alpha           ← 超参名
            values: [1e-6, 1e-4, 1e-2]
            default: 1e-6
            type_hint: float

    无 yaml 时返单点 (scorer 默认超参).
    """
    from quant_core.search.space import SearchSpace, ParameterAxis
    if space_path is None:
        if scorer_kind == "linear":
            axes = (ParameterAxis(
                operator="LinearScorer", param="ridge_alpha",
                values=(1e-6,), default=1e-6, type_hint="float",
            ),)
        else:
            axes = ()  # 空 axes → SearchRunner 跑单点 (默认超参)
        return SearchSpace(axes=axes)
    import yaml
    with Path(space_path).open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    axes = tuple(
        ParameterAxis(
            operator=a["operator"],
            param=a.get("param", "value"),
            values=tuple(a["values"]),
            default=a.get("default", a["values"][0]),
            type_hint=a.get("type_hint", "float"),
            rationale=a.get("rationale", ""),
        )
        for a in cfg.get("axes", [])
    )
    return SearchSpace(axes=axes)


def _build_scorer(scorer_kind: str, point: Any) -> Any:
    """根据 SearchPoint.params 实例化 scorer."""
    from quant_core.scorer import LinearScorer, TreeScorer, NNScorer, CombineScorer
    if scorer_kind == "linear":
        params = point.params.get("LinearScorer", {})
        return LinearScorer(
            ridge_alpha=float(params.get("ridge_alpha", 1e-6)),
            use_ridge_on_collinear=bool(params.get("use_ridge_on_collinear", True)),
        )
    if scorer_kind == "tree":
        return TreeScorer(**point.params.get("TreeScorer", {}))
    if scorer_kind == "nn":
        return NNScorer(**point.params.get("NNScorer", {}))
    if scorer_kind == "combine":
        return CombineScorer(**point.params.get("CombineScorer", {}))
    raise ValueError(f"scorer_kind={scorer_kind!r} 不支持")


def _f(v: Any) -> float | None:
    try:
        x = float(v)
        if x != x:
            return None
        return x
    except (TypeError, ValueError):
        return None


def _fmt(v: Any) -> str:
    x = _f(v)
    return "—" if x is None else f"{x:.6f}"


def _render_report(cls, args, scorer_kind, results, best, search_log) -> str:
    lines: list[str] = []
    lines.append(f"# TRAIN_REPORT — {cls.model_code} v{cls.version}")
    lines.append("")
    lines.append(f"- **model_name**: {cls.model_name}")
    lines.append(f"- **scorer**: {scorer_kind} ({cls.scorer_hint})")
    lines.append(f"- **训练窗**: {args.train_start} ~ {args.train_end}")
    lines.append(f"- **universe**: {args.universe}")
    lines.append(f"- **evaluator horizon**: {args.horizon}")
    lines.append(f"- **search points**: {len(results)}")
    lines.append("")
    lines.append("## Best 超参点")
    lines.append("")
    lines.append(f"- params: `{best['params']}`")
    lines.append(f"- coef_last (回写到 hyperparameters['weights']): `{best['coef_last']}`")
    lines.append(f"- train IC (h={args.horizon}): **{_fmt(best['ic_train'])}**")
    lines.append("")
    lines.append("## 搜索日志 (前 20 点)")
    lines.append("")
    lines.append("| point_id | params | ic_train | coef_last |")
    lines.append("|---|---|---|---|")
    for row in search_log[:20]:
        lines.append(
            f"| {row['point_id']} | {row['params']} | {_fmt(row['ic_train'])} | {row['coef_last']} |"
        )
    if len(search_log) > 20:
        lines.append(f"| ... | ... | ... | (剩余 {len(search_log) - 20} 点见 search_log.json) |")
    lines.append("")
    lines.append("## 回写")
    lines.append("")
    lines.append(f"- 把 best.coef_last 经 `quant_core.model.write_hyperparameters` (AST 改写) 写入 `{Path(args.model_path).name}.hyperparameters['weights']`")
    lines.append(f"- 后续 model-evaluate 用 walk-forward 系数算 IC + peer_delta_ic_top3")
    lines.append("")
    lines.append("## 下一步")
    lines.append("")
    lines.append("- `/auto-model:evaluate` 跑评估窗")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
