# ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit

> 上游: [[raw/ricequant/cn_cs_fin/README|cn_cs_fin]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_fin/bs/ALL — undistributed_profit (PIT 全版本)
- 数据变形描述: OTV 双 index PIT: ann=info_date, biz=biz_date, value=undistributed_profit
- 初始化时间: 2026-05-22
- 更新时间: 2026-05-22
- 初始化用户: panyue
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_fin/bs/ALL/
- raw 字段: secu_code, info_date, biz_date, undistributed_profit
- 提取片段: OTV pivot with dual index (ann=info_date, biz=biz_date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2005-04-06 - 2026-05-12
- 复权方式: 不复权
- 频率: 1q
- 已知局限: PIT 全版本含修正前数据, 防未来用 MatrixAdapter.get_matrix(T=) 自动 ann<=T 切; consume 端必须用 MatrixAdapter, 禁手写 groupby+resample

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi
- .data/matrix/ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm
- .data/matrix/ricequant_cn_eq_stock_fin_is_q_np_parent.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_q_np_parent
