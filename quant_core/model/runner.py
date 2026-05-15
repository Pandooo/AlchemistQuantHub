"""ModelRunner — model 标准计算器 (beta).

P1: deterministic 计算落点; LLM 不直接做 model 训练 / 评估, 必走此 runner.

流程 (4 stage):
1. _materialize_factors — 加载 source factors (调 FactorRegistry + FactorRunner)
2. _normalize          — 按 ModelFactorDep.normalize 归一化 (zscore / rank / raw)
3. predict             — 调用 model.predict(factors) → score df
4. _evaluate           — IC + 相对 source factors 的 peer 增量 IC

ModelRunner.run() 三个可选参数控制行为:
- universe: 透传 FactorRunner (无 → 默认 'UNIV.A_ALL')
- returns: 显式 returns matrix (T×N). 无 → 自动从 close_field 加载 + pct_change
- factor_loader: 自定义因子加载器, signature (factor_code, factor_version) → pd.DataFrame.
  无 → 默认 FactorRegistry + FactorRunner
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from quant_core.model.legacy import BaseModel
from quant_core.model.result import ModelResult


FactorLoader = Callable[[str, str], Any]  # (factor_code, factor_version) → pd.DataFrame


@dataclass
class ModelRunner:
    model_class: type[BaseModel]
    cache_dir: Path = Path(".data/cache")
    save_cache: bool = False
    user: str = "default"
    close_field: str = "gild_cn_eq_stock_quote_1d_close_price"
    factor_loader: FactorLoader | None = None  # 测试可注入
    factor_runner_kwargs: dict[str, Any] = field(default_factory=dict)

    def run(
        self,
        start: str,
        end: str,
        horizons: tuple[int, ...] = (1, 5, 21),
        *,
        universe: str = "UNIV.A_ALL",
        returns: Any = None,  # pd.DataFrame T×N; None 时自动加载
    ) -> ModelResult:
        model = self.model_class()
        try:
            factor_values = self._materialize_factors(model, start, end, horizons, universe)
        except ImportError as e:
            return _empty_result(None, {}, horizons, start, end,
                                 reason=f"_materialize_factors 依赖缺失: {e}")
        except Exception as e:  # noqa: BLE001 — factor 加载失败优雅退化
            return _empty_result(None, {}, horizons, start, end,
                                 reason=f"_materialize_factors 失败: {type(e).__name__}: {e}")
        normalized = self._normalize(factor_values, model)
        scores = model.predict(normalized) if normalized else None
        return self._evaluate(scores, normalized, horizons, start, end, returns)

    # ── stage 1: 加载 source factors ────────────────────────────────────────
    def _materialize_factors(
        self,
        model: BaseModel,
        start: str,
        end: str,
        horizons: tuple[int, ...],
        universe: str,
    ) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.factor_loader is not None:
            for dep in model.factor_dependencies:
                out[dep.factor_code] = self.factor_loader(
                    dep.factor_code, dep.factor_version
                )
            return out
        # 默认: FactorRegistry + FactorRunner
        from quant_core.factor.registry import FactorRegistry
        from quant_core.factor.runner import FactorRunner

        registry = FactorRegistry().discover()
        for dep in model.factor_dependencies:
            cls = registry.get_class(
                dep.factor_code,
                version=dep.factor_version or None,
            )
            runner = FactorRunner(
                user=self.user,
                factor_name=dep.factor_code,
                close_field=self.close_field,
            )
            result = runner.run(
                factor=cls,
                start=start,
                end=end,
                universe=universe,
                horizons=horizons,
                save_cache=False,
                **self.factor_runner_kwargs,
            )
            out[dep.factor_code] = result.factor_values
        return out

    # ── stage 2: 归一化 ────────────────────────────────────────────────────
    def _normalize(
        self, factor_values: dict[str, Any], model: BaseModel
    ) -> dict[str, Any]:
        if not factor_values:
            return {}
        dep_by_code = {dep.factor_code: dep for dep in model.factor_dependencies}
        out: dict[str, Any] = {}
        for code, df in factor_values.items():
            dep = dep_by_code.get(code)
            if dep is None:
                out[code] = df
                continue
            out[code] = _normalize_df(df, dep.normalize)
        return out

    # ── stage 4: 评估 ──────────────────────────────────────────────────────
    def _evaluate(
        self,
        scores: Any,
        source_factors: dict[str, Any],
        horizons: tuple[int, ...],
        start: str,
        end: str,
        returns: Any,
    ) -> ModelResult:
        if scores is None:
            return _empty_result(scores, source_factors, horizons, start, end,
                                 reason="scores is None (无 source factor)")
        # 需要 pandas + scipy 跑 ic_score; sandbox 缺包时返 empty (metrics 标 reason)
        try:
            import pandas as pd  # noqa: F401
            from quant_core.scorer import ic_score
        except ImportError as e:
            return _empty_result(scores, source_factors, horizons, start, end,
                                 reason=f"scipy/pandas 缺失: {e}")

        if returns is None:
            returns = self._load_returns(start, end, scores)
        if returns is None:
            return _empty_result(scores, source_factors, horizons, start, end,
                                 reason="returns 加载失败")

        ic_model = ic_score(scores, returns, periods=horizons)
        ic_source: dict[str, dict[int, dict[str, Any]]] = {}
        for code, df in source_factors.items():
            try:
                ic_source[code] = ic_score(df, returns, periods=horizons)
            except Exception:  # noqa: BLE001 — 单个因子 IC 失败不影响 model 评估
                ic_source[code] = {}

        ir = {h: float(ic_model[h].get("ic_ir", float("nan"))) for h in horizons}
        annualized_icir = dict(ir)  # ic_score 已年化
        peer_delta_ic_top3 = _compute_peer_delta(ic_model, ic_source, horizons)
        coverage_series = None
        try:
            coverage_series = scores.notna().mean(axis=1)
        except Exception:  # noqa: BLE001
            pass

        return ModelResult(
            scores=scores,
            source_factor_values=source_factors,
            forward_returns={h: None for h in horizons},  # 不在结果中持有 ret 矩阵, 减内存
            ic=ic_model,
            ir=ir,
            annualized_icir=annualized_icir,
            peer_delta_ic_top3=peer_delta_ic_top3,
            coverage_series=coverage_series,
            metrics={
                "evaluator": "ic_score",
                "start": start,
                "end": end,
                "n_source_factors": len(source_factors),
                "n_source_factors_with_ic": sum(1 for v in ic_source.values() if v),
            },
        )

    def _load_returns(self, start: str, end: str, scores: Any) -> Any:
        """从 close_field 自动加载 returns. 失败返 None."""
        try:
            from quant_core.data.adapter import MatrixAdapter
        except ImportError:
            return None
        try:
            close = MatrixAdapter().get_matrix(
                self.close_field, start=start, end=end
            )
            return close.pct_change().shift(-1)  # T+1 单期收益 (对齐 factor_t 后第一日的 ret)
        except Exception:  # noqa: BLE001
            return None


# ── helpers ─────────────────────────────────────────────────────────────────


def _normalize_df(df: Any, mode: str) -> Any:
    """zscore / rank / raw 截面归一化. mode='raw' 透传; 其他依赖 pandas."""
    if mode == "raw":
        return df
    try:
        import pandas as pd  # noqa: F401
    except ImportError:
        return df
    if mode == "rank":
        return df.rank(axis=1, pct=True)
    if mode == "zscore":
        mean = df.mean(axis=1, skipna=True)
        std = df.std(axis=1, ddof=0, skipna=True)
        return df.sub(mean, axis=0).div(std.replace(0, float("nan")), axis=0)
    raise ValueError(f"未知 normalize 模式: {mode!r}")


def _compute_peer_delta(
    ic_model: dict[int, dict[str, Any]],
    ic_source: dict[str, dict[int, dict[str, Any]]],
    horizons: tuple[int, ...],
) -> dict[int, float]:
    """peer_delta_ic_top3[h] = ic_model[h].ic_mean − mean(top3 ic_source[*][h].ic_mean).

    source 不足 3 个时取全部均值; ic_source 全空 → NaN.
    """
    out: dict[int, float] = {}
    for h in horizons:
        model_ic = ic_model.get(h, {}).get("ic_mean")
        if model_ic is None or (isinstance(model_ic, float) and model_ic != model_ic):
            out[h] = float("nan")
            continue
        source_ics: list[float] = []
        for code, payload in ic_source.items():
            v = payload.get(h, {}).get("ic_mean")
            if v is None or (isinstance(v, float) and v != v):
                continue
            source_ics.append(float(v))
        if not source_ics:
            out[h] = float("nan")
            continue
        source_ics.sort(reverse=True)
        top = source_ics[: min(3, len(source_ics))]
        baseline = sum(top) / len(top)
        out[h] = float(model_ic) - baseline
    return out


def _empty_result(
    scores: Any,
    source_factors: dict[str, Any],
    horizons: tuple[int, ...],
    start: str,
    end: str,
    *,
    reason: str,
) -> ModelResult:
    return ModelResult(
        scores=scores,
        source_factor_values=source_factors,
        forward_returns={h: None for h in horizons},
        ic={h: {"ic_mean": float("nan"), "ic_std": float("nan")} for h in horizons},
        ir={h: float("nan") for h in horizons},
        annualized_icir={h: float("nan") for h in horizons},
        peer_delta_ic_top3={h: float("nan") for h in horizons},
        metrics={
            "evaluator": "unavailable",
            "reason": reason,
            "start": start,
            "end": end,
        },
    )
