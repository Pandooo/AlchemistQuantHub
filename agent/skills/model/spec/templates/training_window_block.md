# SPEC §4 训练 / 评估窗模板

> **使用**: SPEC.md §4 章节模板. 训练窗 + 评估窗 + 滚动规则 + horizons.
> **硬约束**: 训练窗结束日 < 评估窗起始日 (不交叉 → 防未来信息).

```markdown
## §4 训练 / 评估窗

- **训练窗**: `2018-01-01` ~ `2022-12-31`     ← model-train 估系数用
- **评估窗**: `2023-01-01` ~ `2024-12-31`     ← model-evaluate IC + peer_delta_ic_top3 用
- **horizons**: `(1, 5, 21)`                ← 评估的未来期 (交易日)
- **滚动训练**: `否`/`是 (rebalance_freq=M)`  ← 是→训练窗按月滚动; 否→训练窗固定

### §4.1 universe + 频率

- **universe**: `UNIV.A_ALL` / `UNIV.HS300` / `UNIV.CSI500` 等
- **rebalance freq**: 日频 (daily) — 与 BaseModel.frequency 一致

### §4.2 cold start / warm-up

- 训练窗内首 60 日: source factor cache 可能空 → model-train 自动 skip 这部分
- 评估窗冷启动: 用训练窗最后一组系数 (LinearScorer._last_coef) walk-forward

### §4.3 锚点期望 (peer_delta_ic_top3 — model 核心评估维度)

| h | peer_delta_ic_top3 期望 | 偏差容忍 | 判定来源 |
|---|---|---|---|
| 1 | ≥ 0.005 | ±50% | 同主题历史 model 经验 (从 .data/experience/model/ 检索) |
| 5 | ≥ 0.008 | ±30% | 同上 |
| 21 | ≥ 0.010 | ±20% | 同上 |

> **强提示** (来自 `references/model_evaluation_protocol.md`):
> - `peer_delta_ic_top3 ≤ 0` → **SUSPECT** (model 不如单因子 baseline, sanity_check 必标记)
> - `0 < peer_delta_ic_top3 < 0.005` → 边缘可接受, 建议加 source factor
> - `peer_delta_ic_top3 ≥ 0.005` → OK
> - `peer_delta_ic_top3 ≥ 0.010` → GOOD

### §4.4 二级指标 (可选)

- 训练窗 IR (mean(ic)/std(ic) * sqrt(252/h)): 期望 ≥ 0.5
- 评估窗 vs 训练窗 IC 衰减: 期望 < 50% degradation (>50% 标 SUSPECT 过拟合)
- coverage_series mean: 期望 ≥ 0.7 (model.score 非 NaN 覆盖率)
```
