# strategy SPEC 引用 model 作为 signal 模板

> **使用**: strategy 不再限制 signal 来自单个 factor — 可以引用 model.score (model 是
> 因子组合层的输出). 在 strategy SPEC.md §3 (signal 章节) 用本块.

```markdown
## §3 信号来源

- **signal_type**: `model_score`      ← 与 single_factor / multi_factor / raw_signal 并列
- **model_code**: `EXAMPLE_LINEAR_COMBO`    ← model 唯一标识 (与 model/standard/ 或 research/ 一致)
- **model_version**: `v1`              ← standard 库版本; research 阶段可填空字符串
- **layer**: `standard` / `research`   ← 默认 standard (入库 strategy 必须 standard)
- **score 解释**: ↑高分 = 看多 / ↓低分 = 看空
- **rebalance freq**: D / W / M        ← 调仓频率 (与 BaseModel.frequency 不必一致, 例如 daily model 周频用)
- **top_k**: 50                        ← 选股数 (top_k 等权 / 或自定义 portfolio_optimize)

### §3.1 signal 加载示例 (strategy.py 内)

\`\`\`python
from quant_core.strategy.model_signal_loader import load_model_score

class MyModelTopKStrategy(StrategyBase):
    strategy_code = "MY_MODEL_TOPK_V1"
    tags = {"category": "model_score_topk", "horizon": "month", "top_k": 50}

    def init(self, context):
        # 一次性加载整个 score panel (cache 命中时秒级)
        context.score = load_model_score(
            "EXAMPLE_LINEAR_COMBO",
            layer="standard",
            start="2023-01-01", end="2024-12-31",
        )
        context.top_k = 50

    def handle_bar(self, context, bar_dict):
        from rqalpha.apis import order_target_percent
        try:
            row = context.score.loc[str(context.now.date())]
        except KeyError:
            return
        top = row.dropna().nlargest(context.top_k).index
        w = 1.0 / len(top) if len(top) > 0 else 0.0
        for sid in top:
            order_target_percent(sid, w)
\`\`\`
```

## strategy ↔ model 边界 (审计须知)

- strategy 只**消费** model.score, 不应在 strategy.py 内做 model 训练 / 评估
- strategy.SPEC 必须显式声明 model_code + model_version 锁定 (P5 + 入 standard 前 align hard gate)
- strategy 与 model 解耦: model 升 v2 不会破坏 strategy v1 (strategy 锁定 v1 版本)
- 反模式 ❌: strategy.py 内 import LinearScorer 自己 fit + 加权 — 走 model 域而不是 strategy 域

## strategy SPEC scaffolding 时建议

写 strategy SPEC 时, 用 `list_available_models()` 枚举可选 model_code:

\`\`\`python
from quant_core.strategy.model_signal_loader import list_available_models
print(list_available_models(layer="standard"))   # 入库 strategy 应只从 standard 选
\`\`\`
