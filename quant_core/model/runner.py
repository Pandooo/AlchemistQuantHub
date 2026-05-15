"""ModelRunner — model 标准计算器 (M2 D5 起步切片, beta).

P1: deterministic 计算落点; LLM 不直接做 model 训练 / 评估, 必走此 runner.

流程 (4 stage):
1. _materialize_factors — 加载 source factors (调 FactorRegistry + FactorRunner)
2. _normalize          — 按 ModelFactorDep.normalize 归一化 (zscore / rank / raw)
3. predict             — 调用 model.predict(factors) → score df
4. _evaluate           — 计算 IC + 相对 source factors 的 peer 增量 IC (D6 消费)

D5 起步切片实现状态:
- predict() stage 完整 (走 model.predict)
- _materialize_factors / _normalize / _evaluate 当前 placeholder, 待 D6 接入真实
  FactorRunner / scorer.transform / scorer.ic_score (沙箱缺 pandas, 完整运行验证留到本地)

任何 placeholder stage 在被调用时返回空字典 + ModelResult.metrics 标 d5_skeleton=True,
不抛异常, 保证骨架可冒烟.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quant_core.model.legacy import BaseModel
from quant_core.model.result import ModelResult


@dataclass
class ModelRunner:
    model_class: type[BaseModel]
    cache_dir: Path = Path(".data/cache")
    save_cache: bool = False

    def run(
        self,
        start: str,
        end: str,
        horizons: tuple[int, ...] = (1, 5, 21),
    ) -> ModelResult:
        model = self.model_class()
        factor_values = self._materialize_factors(start, end)
        normalized = self._normalize(factor_values, model)
        scores = model.predict(normalized) if normalized else None
        return self._evaluate(scores, normalized, horizons, start, end)

    # ── stage 1: 加载 source factors ────────────────────────────────────────
    def _materialize_factors(self, start: str, end: str) -> dict[str, Any]:
        """D5 占位 — D6 接入:
            for dep in self.model_class.factor_dependencies:
                fc = FactorRegistry().load(dep.factor_code, dep.factor_version or "latest")
                result = FactorRunner(fc).run(start, end)
                out[dep.factor_code] = result.factor_values
        """
        return {}

    # ── stage 2: 归一化 ────────────────────────────────────────────────────
    def _normalize(
        self, factor_values: dict[str, Any], model: BaseModel
    ) -> dict[str, Any]:
        """D5 占位 — D6 接 quant_core.scorer.transform.

        规则 (D6 实现):
        - zscore: (x - x.mean(axis=1)) / x.std(axis=1)
        - rank:   x.rank(axis=1, pct=True)
        - raw:    不变
        """
        return factor_values

    # ── stage 4: 评估 ──────────────────────────────────────────────────────
    def _evaluate(
        self,
        scores: Any,
        source_factors: dict[str, Any],
        horizons: tuple[int, ...],
        start: str,
        end: str,
    ) -> ModelResult:
        """D5 占位 — D6 接 quant_core.scorer.ic_score + peer 增量计算.

        peer_delta_ic_top3 算法 (D6 实现):
        1. 对每个 source factor 跑 ic_score → ic_source[h]
        2. 取 ic_source[h] top-3 的均值 = baseline_ic[h]
        3. peer_delta_ic_top3[h] = ic_model[h] - baseline_ic[h]
        """
        return ModelResult(
            scores=scores,
            source_factor_values=source_factors,
            forward_returns={h: None for h in horizons},
            ic={h: {"ic_mean": float("nan"), "ic_std": float("nan")} for h in horizons},
            ir={h: float("nan") for h in horizons},
            annualized_icir={h: float("nan") for h in horizons},
            peer_delta_ic_top3={h: float("nan") for h in horizons},
            metrics={
                "d5_skeleton": True,
                "evaluator": "placeholder",
                "start": start,
                "end": end,
            },
        )
