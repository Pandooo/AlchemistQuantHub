# 业务语义词表 (semantics_vocab) — model 域受控枚举

> 与 `quant_core.model.legacy.BaseModel` 4 字段 (`theme` / `sub_logic` / `variable_classes` /
> `factor_structure`) 强对齐. `validate_model` FAIL 级强制非空; **本词表是 SPEC 引导参考,
> 不是 hard gate** — 词表外的取值会被 `validate_model_spec.py` WARN 但不阻塞.

## §1 theme (主题, 9 个)

| theme | 含义 | 典型 sub_logic |
|---|---|---|
| `momentum` | 动量 — 价格趋势延续 | trend / reversal |
| `momentum_x_volatility` | 动量 × 波动率交叉 | cross_factor_combo |
| `value` | 估值 — 便宜买入 | mean_reversion |
| `quality` | 质量 — 高 ROE / 低杠杆 | factor_persistence |
| `volatility` | 波动率 — 低波 / 高波 | risk_factor / regime_dependent |
| `liquidity` | 流动性 — 换手率 / Amihud | factor_premium |
| `sentiment` | 情绪 — 分析师 / 新闻 / 资金 | event_driven |
| `growth` | 成长 — 营收 / 利润同比 | factor_persistence |
| `risk_factor` | 风险因子 — Barra style 类 | hedge_residual / regime_dependent |

> 词表外允许 — 例如 `microstructure` / `macro` / `composite` 等; 但应在 SPEC §1 经济逻辑
> 明确说明.

## §2 sub_logic (子逻辑, 11 个)

| sub_logic | 含义 |
|---|---|
| `trend` | 趋势延续 (买涨) |
| `reversal` | 反转 (买跌) |
| `mean_reversion` | 均值回归 (估值修正) |
| `cross_factor_combo` | 多因子交叉合成 (本 model 的核心范式) |
| `factor_persistence` | 因子持续性 (基本面慢变量) |
| `event_driven` | 事件驱动 (新闻 / 公告 / 调研) |
| `regime_dependent` | 状态依赖 (牛/熊市切换) |
| `factor_premium` | 风险溢价 |
| `hedge_residual` | 对冲残差 (中性化后纯 alpha) |
| `interaction_effect` | 非线性交互效应 |
| `ensemble_blend` | 集成融合 (多 scorer 加权) |

## §3 variable_classes (变量类别, 9 个)

可多选; 标注 model 消费的原始数据维度.

| variable_classes | 含义 |
|---|---|
| `price` | 量价类 (open / high / low / close / volume / vwap) |
| `volume` | 成交量 / 换手 (与 price 并列, 部分场景拆开标注) |
| `fundamental` | 基本面 (财报 / 估值 / 盈利能力) |
| `analyst` | 分析师 (一致预期 / 评级 / 调研) |
| `news` | 新闻 / 公告 / 文本 |
| `flow` | 资金流向 (北向 / 主力 / 大单) |
| `macro` | 宏观 (利率 / 汇率 / 商品) |
| `derivative` | 衍生品 (期权 IV / 期货基差) |
| `industry` | 行业 / 板块 (一致行动 / 板块轮动) |

## §4 factor_structure (因子结构, 6 个)

| factor_structure | 含义 |
|---|---|
| `linear` | 线性加权 (LinearScorer fit / 等权 / 手工配权) |
| `nonlinear_tree` | 树模型 (XGBoost / LightGBM, TreeScorer) |
| `nonlinear_nn` | 神经网络 (MLP / Transformer, NNScorer) |
| `interaction` | 因子交互项 (a × b / a - b 形态) |
| `ensemble` | 多 scorer 集成 (CombineScorer) |
| `regime_switch` | 状态切换 (隐藏 Markov / 简单分段) |

## §5 苏格拉底引导 (spec skill 用)

写 model SPEC 时, agent 应主动问 (按顺序):

1. **theme**: "这个 model 在哪个主题下? 是单 theme 还是跨 theme (e.g. momentum × volatility)?"
2. **sub_logic**: "这个 model 的逻辑机制是 trend 延续 / reversal 反转 / cross_factor_combo / 其他?"
3. **variable_classes**: "用到哪些原始数据维度? price / fundamental / analyst / ...?"
4. **factor_structure**: "用线性合成 (LinearScorer) / 树 / NN / 交互 / 集成?"

用户回答与词表不符 (但有合理解释) → 接受并记入 SPEC, validate_model_spec WARN 而非 FAIL.
