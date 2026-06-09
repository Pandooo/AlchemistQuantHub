# ricequant_cn_eq_stock_profit_1d_roe_ttm

> 上游: [[ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl|扣非归母净利润]] · [[ricequant_cn_eq_stock_fin_bs_all_equity_parent_company|归母股东权益]]

## 1. 来源信息
- matrix 来源: ricequant IS (net_profit_deduct) + BS (equity_parent)
- source_type: **factor** (因子衍生 matrix，由 factor owner 维护，非 raw 直转)
- owner_code: legacy_single_factors_daily
- 数据变形描述: ROE_TTM = TTM扣非归母净利润 / 最近四季滚动均值股东权益。numerator: _ttm_from_ytd(net_profit_deduct_non_recurring_pnl); denominator: rolling_4q_mean(equity_parent_company); denominator_positive filter applied
- rebuild_hint: `.venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py --factors ROE_TTM`
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 上游 matrix: ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl, ricequant_cn_eq_stock_fin_bs_all_equity_parent_company
- 提取片段: build_temp_matrices.py::build_roe_ttm
- PIT 解析: 按 biz_date 取 last revision，ann_date 取分子/分母源矩阵中同 (biz_date, stock) 的 max ann_date

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2005-12-31 ~ 2026-03-31
- 频率: PIT 事件频率，MultiIndex(ann_date, biz_date)
- 消费方式: 消费端必须走 `preserve_pit_history=True` Dependency，通过 `load_frame()` 保留 MultiIndex
- 已知局限:
  - 全局 last-revision 口径（与 factor.py `_pit_by_biz_frame report_version=last` 一致）
  - 分母为负的报告期被过滤（denominator_positive）
  - float32 上游源数据在 TTM/均值计算中会引入 ~1e-5 精度差

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- Wind `cn_eq_stock_fininfo` 可构建等价 ROE_TTM，但 Wind 财务值 raw 为追溯修正快照，PIT 可见性不严格

### 4.2 同源其他可替代
- 可扩展模式: 其他财务比率（ROA_TTM、ROIC_TTM 等）均可按同模式预计算为 source_type:factor matrix
