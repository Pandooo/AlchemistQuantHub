# RESTART REPORT — fundamental_factor_recon r3

> created_at: 2026-06-01T14:47:21+08:00
> updated_at: 2026-06-01T15:27:26+08:00
> trigger: 用户确认当前复现/standard 结果与研报原文差距巨大
> action: 撤回 13 个 `RECON_*` standard v1 活跃入口, 重新开始 source-first 对齐、研究和复现
> r3_scope: 13 个单因子 only, 不做 strategy
> superseded_by: rounds/r4 (construct/backtest 施工轮次)

## §1 撤回范围

| factor_code | standard_path | preserved_cache |
|---|---|---|
| RECON_BP | factor/standard/value/recon_bp/v1 | .data/cache/factor/value/recon_bp/ |
| RECON_CASH_VAL | factor/standard/value/recon_cash_val/v1 | .data/cache/factor/value/recon_cash_val/ |
| RECON_CON_EP | factor/standard/value/recon_con_ep/v1 | .data/cache/factor/value/recon_con_ep/ |
| RECON_DELTA_ROE | factor/standard/growth/recon_delta_roe/v1 | .data/cache/factor/growth/recon_delta_roe/ |
| RECON_DIV_YIELD_TTM | factor/standard/value/recon_div_yield_ttm/v1 | .data/cache/factor/value/recon_div_yield_ttm/ |
| RECON_EPTTM | factor/standard/value/recon_epttm/v1 | .data/cache/factor/value/recon_epttm/ |
| RECON_EPTTM_ZSCORE | factor/standard/value/recon_epttm_zscore/v1 | .data/cache/factor/value/recon_epttm_zscore/ |
| RECON_PB_ROE | factor/standard/value/recon_pb_roe/v1 | .data/cache/factor/value/recon_pb_roe/ |
| RECON_QUART_CFP | factor/standard/value/recon_quart_cfp/v1 | .data/cache/factor/value/recon_quart_cfp/ |
| RECON_QUART_EP | factor/standard/value/recon_quart_ep/v1 | .data/cache/factor/value/recon_quart_ep/ |
| RECON_QUART_NP_YOY | factor/standard/growth/recon_quart_np_yoy/v1 | .data/cache/factor/growth/recon_quart_np_yoy/ |
| RECON_QUART_ROE | factor/standard/profit/recon_quart_roe/v1 | .data/cache/factor/profit/recon_quart_roe/ |
| RECON_QUART_SP | factor/standard/value/recon_quart_sp/v1 | .data/cache/factor/value/recon_quart_sp/ |

`latest` now points to each factor's `withdrawn/` marker directory. The old v1 packages and cache are intentionally preserved for audit and comparison only.

## §2 为什么 r1/r2 不能继续作为入库证据

- r1 full align 曾在严格锚点口径下只有 IC 6/13 within、ICIR 2/13 within, 但仍给出 standard 推荐; 这次用户已明确撤回该判断。
- r2 只有 backtest 汇总, 没有 full align 报告, 不能作为 standard gate。
- 原文包含 MFE 组合约束、复合因子指标和执行口径; 旧研究主要停留在 13 个单因子 IC/ICIR, r3 必须重新确认复现目标边界。

## §3 r3 第一轮对齐问题清单

| 优先级 | 问题 | 当前处理 |
|---|---|---|
| P0 | 复现目标边界: 单因子 IC 复现, 还是原文 MFE/复合因子策略也必须复现 | 已裁决: 只复现 13 个单因子, 不做 strategy |
| P0 | 原文 p10 图10 的中性化、填缺、去极值和标准化细节是否被过度假设 | 重读原文并标注所有未支撑参数 |
| P0 | 旧 r1/r2 将数据源差异作为可接受归因是否充分 | 重新做 data contract audit, 不默认接受 |
| P1 | ConEP 滚动一致预期净利润公式是否有原文或依赖资料支撑 | 若无支撑, 标为待用户决策而不是直接入库 |
| P1 | DivYieldTTM 的 Wind 原生口径与当前 GILD rolling 12M 是否可比 | 重新验证字段语义与频率 |
| P1 | PB-ROE、EPTTM_ZScore 等衍生因子的中间输入应该使用 Step 4 残差还是完整后处理值 | 作为显式消融项 |

## §4 下一步

1. 更新 SPEC 与 r4 metadata, 固化“13 单因子 only”的本轮范围。
2. 进入 construct CP0-2。
3. 进入 r4 factor score 与 backtest。
4. 用 r4 产物重跑 13 单因子 full align。
5. r4 单因子 full align 通过前, `standard` 阶段保持 blocked。

## §5 源 PDF 快速确认

本轮已用 `pdftotext` 抽查原始 PDF:

- PDF 共 51 页, 可直接抽取文本。
- p10-p11 明确写入单因子 MFE 组合构建: 行业 0 暴露、市值风格 ±0.3、成分股内权重占比不低于 80%、个股偏离 0.2%、第二天 VWAP、双边 0.3% 费用。
- p45-p47 明确写入复合因子链路: 13 个回归版因子相关系数、对称正交剔除共线性后等权复合、复合因子 IC/ICIR/月均多头超额、中证 500 指数增强组合年度表现。
- 旧 r1 报告中 `Phase B: skipped (无 strategy.py)`, 因此旧流程没有覆盖原文策略/组合层锚点。

**r3 P0 裁决**: 2026-06-01 用户确认“下一步，复现 13 个单因子，不做 strategy”。因此 MFE、复合因子、中证 500 指数增强保留为研报背景或后续子项目, 不阻塞 r3 单因子复现; r3 不得被表述为完整研报复现。

construct skill 随后按 `quant_core.utils.round_manager` 的“每次 construct 新建下一轮”约定创建 `rounds/r4`, 因此 r3 保留为 source-first 重启与范围裁决记录, r4 承接实际 construct/backtest/full align。

## §6 范围裁决记录

| 项 | 本轮口径 |
|---|---|
| 纳入 | 13 个 `RECON_*` 单因子 score/backtest/full align |
| 不纳入 | 单因子 MFE 组合、对称正交等权复合因子、中证 500 指数增强 strategy |
| standard 前置 | 仅允许在 r4 单因子 full align 通过后讨论 13 单因子的 standard |
| 后续扩展 | 若要复现 strategy 或复合因子, 另开 strategy/factor 子项目并重走 SPEC |
