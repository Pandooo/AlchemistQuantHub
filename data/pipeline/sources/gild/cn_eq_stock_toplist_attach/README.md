# cn_eq_stock_toplist_attach — 境内股票交易公开营业部信息 (从表)

## 状态: 🔒 BLOCKED — 等待数据商采购 (2026-04-23 更新)

**定位结论**: 2026-04-23 经用户确认, `CS_StockFluctuAttach` 是**聚源未采购的授权表**, gild 账户无访问权限, 数据字典 API 因权限过滤而不暴露 (不是命名错误或字典缺失)。

**当前阻塞**: 用户正联系数据商申请采购。

**阻塞影响**: 挂钩策略 `research/timing/multidim_timing` — SPEC v2.0.2 §0 明确标注**归档阻塞**。数据到位前 construct/debug/backtest 正常推进, archive 被阻塞。

**解除条件**: 数据商采购到位 → gild 字典可见 → 执行下方 SQL 定位 tid 与字段 → 补全 recognizer/structurer/gild_export.py → 入库 → ALIGN_REPORT 补 5 vs 5b 夹逼校验 → 解除归档阻塞。

## 背景

## 背景

- `LC_7PercentChange` (tid=337) 字典备注明确指出: "获取完整异动类型需关联从表使用，以从表异动类型 (TypeCode) 为准"
- 主表 `AbnormalType` 字段仅含其中一种异动类型，从表记录同一股票同一天触发的全部异动类型
- 科创板对应从表: `LC_STIBOpTradInfoAtta` (tid=2469)，结构类似
- 主板从表按命名惯例推断: `CS_StockFluctuAttach`

## 定位步骤

在聚源 Oracle 授权环境执行:

```sql
-- 方案A: 按表名模糊搜索
SELECT table_name, comments
FROM all_tab_comments
WHERE table_name LIKE 'CS_STOCK%FLUCT%'
   OR table_name LIKE 'CS_%FLUCTU%ATTACH%'
   OR comments LIKE '%境内股票交易公开营业部%'
ORDER BY table_name;

-- 方案B: 扩展搜索 (如A无结果)
SELECT table_name, comments
FROM all_tab_comments
WHERE table_name LIKE 'LC_7PERCENT%'
  AND table_name != 'LC_7PercentChange'
ORDER BY table_name;

-- 找到表名后，查询字段
SELECT column_name, data_type, nullable, comments
FROM all_col_comments
WHERE table_name = '{实际表名}'
ORDER BY column_id;
```

## 找到后的操作

1. 更新 `recognizer.py`: 填入 `ACTUAL_TABLE_NAME` 和完整 `SQL_TOPLIST_ATTACH`
2. 更新 `structurer.py`: 补全 `PRIMARY_KEYS`、`DATE_COLS`、`FLOAT_COLS` 和 `clean_df`
3. 在 `scripts/gild_export.py` DATASETS 中注册 `toplist_attach`
4. 将 tid 沉淀到 `skills/gild/references/tables_stock.md`

## 替代方案

如果 CS_StockFluctuAttach 最终无法定位，可以直接使用 `cn_eq_stock_toplist_1d` (v2.3 合并数据集) 中 board='main' 行的 `type_code` 字段。
虽然 AbnormalType 只含一种类型，但 `type_code` 字段已是从表的 TypeCode 值，策略层面可能已足够。
