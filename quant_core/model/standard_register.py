"""quant_core.model.standard_register — model 入 standard 时的 cache 第三层落地 + lineage.

类比 quant_core.factor.standard_register. P1 落点 — 不在 skill 内裸调 ModelRunner +
df.to_parquet, 全部通过本模块接口.

公开:
- ModelStandardPipeline: init_model(model_path, version, output_dir) → 跑 ModelRunner +
  落 cache/model/{theme}/{name}/score.parquet + meta.json
- resolve_source_versions(model_class): 扫 FactorRegistry → 把 dep.factor_version 锁定到
  standard 库实际 entry.version (回写到 lineage 信息, manifest 用)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CACHE_ROOT = Path(".data/cache/model")


@dataclass
class ModelStandardPipeline:
    """model 入 standard 后跑一次 ModelRunner.run 全样本, 落 cache 第三层供 strategy 消费.

    cache 路径: .data/cache/model/{theme}/{name}/{indicator}.parquet
      indicator ∈ {score, ic, meta}
    """

    model_class: type
    start: str
    end: str
    horizons: tuple[int, ...] = (1, 5, 21)
    universe: str = "UNIV.A_ALL"
    cache_root: Path = CACHE_ROOT

    def init_model(self) -> dict[str, Any]:
        """跑 ModelRunner → 把 score / IC / metrics dump 到 .data/cache/model/.../.

        sandbox / 无 pandas 场景: 返 status=unavailable 但不抛错, 由 standardize 决策.
        """
        from quant_core.model.runner import ModelRunner

        runner = ModelRunner(model_class=self.model_class)
        result = runner.run(
            start=self.start, end=self.end,
            horizons=self.horizons, universe=self.universe,
        )

        theme = getattr(self.model_class, "theme", "uncategorized") or "uncategorized"
        name = self.model_class.model_code.lower()
        dest = self.cache_root / theme / name
        dest.mkdir(parents=True, exist_ok=True)

        cache_meta: dict[str, Any] = {
            "model_code": self.model_class.model_code,
            "version": self.model_class.version,
            "start": self.start, "end": self.end,
            "horizons": list(self.horizons),
            "universe": self.universe,
            "evaluator": result.metrics.get("evaluator"),
        }

        if result.metrics.get("evaluator") == "ic_score":
            try:
                result.scores.to_parquet(dest / "score.parquet")
                cache_meta["score_shape"] = list(result.scores.shape)
            except Exception as e:  # noqa: BLE001
                cache_meta["score_error"] = str(e)
            # IC dump (横向表)
            try:
                ic_rows = [
                    {"horizon": h, **(result.ic.get(h, {}))}
                    for h in self.horizons
                ]
                (dest / "ic.json").write_text(
                    json.dumps(ic_rows, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8",
                )
            except Exception as e:  # noqa: BLE001
                cache_meta["ic_error"] = str(e)
        else:
            cache_meta["reason"] = result.metrics.get("reason", "evaluator unavailable")

        (dest / "meta.json").write_text(
            json.dumps(cache_meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        cache_meta["cache_dir"] = str(dest)
        return cache_meta


def resolve_source_versions(model_class: type) -> list[dict[str, Any]]:
    """对每个 factor_dependencies 扫 FactorRegistry, 锁定 standard 版本号.

    返回 [{factor_code, spec_version, resolved_version, source}] —
    供 standardize_model._gen_manifest 写入 MANIFEST.source_factor_versions.

    sandbox / 无 FactorRegistry 加载场景: 退化为透传 SPEC 写的 version (可能空).
    """
    out: list[dict[str, Any]] = []
    try:
        from quant_core.factor.registry import FactorRegistry
        reg = FactorRegistry().discover()
    except Exception:  # noqa: BLE001
        for dep in model_class.factor_dependencies:
            out.append({
                "factor_code": dep.factor_code,
                "spec_version": dep.factor_version,
                "resolved_version": dep.factor_version,
                "source": "unknown",
                "registry_available": False,
            })
        return out

    for dep in model_class.factor_dependencies:
        try:
            entry = reg.get(dep.factor_code, version=dep.factor_version or None)
            out.append({
                "factor_code": dep.factor_code,
                "spec_version": dep.factor_version,
                "resolved_version": entry.version,
                "source": entry.source,
                "registry_available": True,
            })
        except KeyError:
            out.append({
                "factor_code": dep.factor_code,
                "spec_version": dep.factor_version,
                "resolved_version": None,
                "source": "NOT_FOUND",
                "registry_available": True,
            })
    return out


def emit_tags_yaml(model_class: type, target_dir: Path) -> Path:
    """生成 tags.yaml — model 自分类 (类比 factor 的 classify_by_barra 结果).

    分类维度: category / theme / sub_logic / factor_structure / scorer_hint / horizon_focus /
              source_count / variable_classes.
    """
    import yaml
    tags = {
        "category": model_class.category,
        "theme": model_class.theme,
        "sub_logic": model_class.sub_logic,
        "factor_structure": model_class.factor_structure,
        "scorer_hint": model_class.scorer_hint,
        "origin": model_class.origin,
        "variable_classes": list(model_class.variable_classes),
        "source_count": len(model_class.factor_dependencies),
        "market": model_class.market,
        "frequency": model_class.frequency,
    }
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / "tags.yaml"
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(tags, f, allow_unicode=True, sort_keys=False)
    return path
