"""quant_core.strategy.model_signal_loader — strategy 直接消费 model.score.

提供给 strategy.py 在 init/handle_bar 内调:
    from quant_core.strategy.model_signal_loader import load_model_score
    score = load_model_score("MY_MODEL_V1")  # T×N DataFrame
    top_k = score.loc[today].nlargest(50).index

数据源优先级:
1. cache: .data/cache/model/{theme}/{name}/score.parquet (model 入 standard 后落)
2. 现跑: ModelRunner.run(start, end) (慢, 仅 research model 用)

类比 factor 域的 FactorRegistry.load + factor.run 接入, 但简化为 1 函数 (model 输出本身是
DataFrame, 不需要走 cache_inputs 重组).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


CACHE_ROOT = Path(".data/cache/model")


def load_model_score(
    model_code: str,
    *,
    layer: str = "standard",
    start: str | None = None,
    end: str | None = None,
    universe: str = "UNIV.A_ALL",
    use_cache: bool = True,
) -> Any:
    """加载 model.score (T×N DataFrame).

    Args:
        model_code: model 标识 (e.g. "EXAMPLE_LINEAR_COMBO")
        layer: "standard" / "research" / "any" — 决定 ModelRegistry 优先级
        start / end: 现跑模式必填 (cache 命中时忽略)
        universe: 现跑模式透传
        use_cache: True (默认) 时优先读 cache; False 强制走 ModelRunner

    Returns:
        pd.DataFrame (T×N) — score panel

    Raises:
        FileNotFoundError: model 未注册 / cache 未生成且 start/end 未提供
        RuntimeError: ModelRunner 失败 (依赖缺失 / FactorRegistry 空 etc.)
    """
    from quant_core.model import ModelRegistry

    registry = ModelRegistry()
    target = model_code.upper()
    entry = None
    for e in registry.discover():
        # 大小写不敏感匹配: ModelRegistry.discover 用目录名 (snake_case), BaseModel.model_code
        # 是 UPPER_SNAKE — 二者派生关系 model_code = dir.upper()
        if e.model_code.upper() != target:
            continue
        if layer == "any" or e.layer == layer:
            entry = e
            break
    if entry is None:
        raise FileNotFoundError(
            f"model_code={model_code!r} (layer={layer!r}) 未在 ModelRegistry 找到"
        )

    # 1. cache 优先
    if use_cache:
        theme = entry.metadata.get("theme") if entry.layer == "standard" else None
        if theme:
            cache_path = CACHE_ROOT / theme / model_code.lower() / "score.parquet"
            if cache_path.exists():
                try:
                    import pandas as pd
                    return pd.read_parquet(cache_path)
                except ImportError as e:
                    raise RuntimeError(f"pandas 缺失, 无法读 cache: {e}") from e

    # 2. fallback: 现跑 ModelRunner
    if not (start and end):
        raise FileNotFoundError(
            f"cache 未命中且未提供 start/end — 无法现跑 ModelRunner"
        )
    from quant_core.model import ModelRunner
    cls = registry.load(model_code, layer=layer)
    result = ModelRunner(model_class=cls).run(
        start=start, end=end, universe=universe,
    )
    if result.metrics.get("evaluator") != "ic_score":
        raise RuntimeError(
            f"ModelRunner.run failed: {result.metrics.get('reason', 'unknown')}"
        )
    return result.scores


def list_available_models(layer: str = "any") -> list[str]:
    """供 strategy SPEC scaffold 时枚举可用 model_code (UPPER_SNAKE)."""
    from quant_core.model import ModelRegistry
    entries = ModelRegistry().discover()
    return sorted({
        e.model_code.upper() for e in entries
        if layer == "any" or e.layer == layer
    })
