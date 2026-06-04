# gild_cn_eq_stock_universe_1d_csi_all_member

> 上游: [[raw/gild/cn_eq_index_members/README|cn_eq_index_members]] · 下游: [[matrix/catalog|Matrix catalog]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_index_members — csi_all 000985.XSHG
- 数据变形描述: per-index OTV membership: interval rows (indate=1, outdate=0) → trading-calendar as-of → date × symbol 0/1
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: codex
- 当前版本: v3 (更新原因: 指数池成分事实源回切到 GILD cn_eq_index_members)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_index_members/README|cn_eq_index_members]]
- raw 字段: indexcode, stockcode, indate, outdate, flag
- 提取片段: quant_core/data/universe_membership.py

## 3. 使用限制 + 数据局限
- 适用范围: A股指数 csi_all (000985.XSHG) 历史成分
- 时间范围: 2000-01-04 - 2026-06-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: GILD cn_eq_index_members 按 indate <= T < outdate 解释成分区间; 日历锚使用 ricequant_cn_eq_stock_quote_1d_close; matrix 物理列为 Wind 格式, MatrixAdapter 出口按 code_style 自动翻译

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_universe_1d_csi1000_member|gild_cn_eq_stock_universe_1d_csi1000_member]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_universe_1d_csi1000_member
- [[matrix/gild_cn_eq_stock_universe_1d_csi500_member|gild_cn_eq_stock_universe_1d_csi500_member]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_universe_1d_csi500_member
- [[matrix/gild_cn_eq_stock_universe_1d_hs300_member|gild_cn_eq_stock_universe_1d_hs300_member]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_universe_1d_hs300_member
