# gild 重导计划 — 2026-09-04 全表导出改造

> 导航: [[SKILL|← gild skill]] · [[tables_stock|A股表映射]] · [[tables_us_stock|美股表映射]] · [[tables_hk_stock|港股表映射]]

## 背景

`gild_export.py` 长期在**库侧**做业务维度裁剪 (WHERE 过滤市场/类别/地区/时间/口径, INNER JOIN 证券主表),
导致本地缓存**残缺且残缺不可见** —— 缓存只显示"导出了什么", 不显示"被裁掉了什么", 因此
agent 用缓存反推源表覆盖会得出系统性错误结论 (2026-09-04 的美股指数成分误判即由此而来)。

2026-09-04 按 [[SKILL#🚨 P0 — 全表导出铁律|全表导出铁律]] 一次性彻底改造。

## 改造内容

| 项 | 数量 |
|---|---|
| 业务维度裁剪 (市场 / 类别 / 地区 / InnerCode 段) | **81** |
| 范围截断 (时间下界 / 交易所 / 代码前缀) | **7** |
| 口径裁剪 (财报 IfMerged·IfAdjusted / 统计周期 / 合约类型 / 席位排名 / 行业标准 等) | **32** |
| `INNER JOIN` 证券主表 → `LEFT JOIN` | **66** |
| 不完整 `CASE SecuMarket` 映射补全 (补 81=BJ / 89=IB / 18=NQ, ELSE 保留原值) | **35** |
| `ROW_NUMBER` 硬过滤 → 排序优先级 | **4** |
| 补判别列 (`secucategory` / `secumarket` / `ifreal` / `ifadjusted` 等) | **62** |

**结果: 121 个数据集里 99 个的 SQL 发生变化。**

### 保留的条件 (非裁剪, 已逐条确认)

| 条件 | 为什么不是裁剪 |
|---|---|
| `EXTRACT(YEAR FROM x) = :year` | 分片机制 |
| `UpdateTime >= TRUNC(SYSDATE) - N` | 增量水位 |
| `rn = 1` | ROW_NUMBER 去重取代表 (选取偏好已改为 ORDER BY 优先级) |
| `d.IndicatorCode IN (...)` | **数据集定义域** —— `usd_index` 就是美元指数、`macro_key_series` 就是那 5 个指标; 删了它就变成全库宏观表, 属于另一个数据集 (走 mkt skill 的 EDB) |
| `stib.TradingDay = t.TradingDay` 等 | **JOIN ON 条件**, 不是 WHERE |
| `COALESCE(hk.InnerCode, sm.InnerCode) IS NOT NULL` | LEFT JOIN 后的保护, 防两个主表都缺失 |

## 缺失类型分布 (99 个数据集)

| 类型 | 数据集数 | 说明 |
|---|---|---|
| 主表丢行 | 55 | INNER JOIN `SecuMain` / `HK_SecuMain` 静默丢弃主表缺失的 innercode; 港股全域受影响 |
| 整类证券 | 51 | 北交所 / B股 / 优先股 —— **财报三大表全域缺北交所** (`_sm_subquery_a_share` 所致) |
| 整块缺失 | 13 | 整段历史 (港股分红 1996 前 / 港股行业 2016 前) / 基金的境外持仓标的 / 省级宏观 / 广期所 |
| 口径收窄 | 11 | 财报只导合并未调整口径、分析师只导 90 日、期货只导真实合约等 |

## 重导: 一次性全量

现有缓存 21 GB, 受影响部分 17.7 GB。**全表导出后行数会显著上涨** (北交所/B股/省级/境外标的/
多口径财报全部进来), 财报类因 `IfMerged`×`IfAdjusted` 两个维度放开, 最多可达原先 4 倍。
**预留 50 GB 空间。**

```bash
# 远端 (硬盘搬运, 单包 2GB 不再受邮件 48MB 约束)
python3 gild_export.py --max-mb 2000
```

不加 `--only` 即导出全部 121 个数据集。若想跳过已确认无变化的, 可用 `--exclude`。

```bash
# 本地 (硬盘接入后)
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /Volumes/<硬盘>/gild_packages
```

## 注意事项

1. **远端必须先换脚本** —— 否则跑的还是旧裁剪版:
   ```bash
   osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/gild/scripts/gild_export.py")'
   ```
2. **不能用 `-i N` 增量补** —— 增量只补新数据, 补不回历史上被裁掉的部分, 必须全量重导。
3. **导出耗时会明显变长** —— 去掉 WHERE 后库侧扫描量大增, 财报类尤甚。
4. **重导后刷新衍生管道**:
   ```bash
   .venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/cli.py run
   ```
5. **消费端必须跟着改 (最实质的影响)** —— 过去下游可以假定"gild A 股数据 = 沪深主板 + 合并未调整财报",
   重导后数据集里会含北交所 / B股 / 母公司报表 / 调整前报表 / 多统计周期。判别列已全部补进 SELECT
   (`secucategory` / `secumarket` / `ifmerged` / `ifadjusted` / `statisperiod` / `ifreal` 等),
   **消费端必须显式过滤**, 否则研究口径会被动扩大。跑任何回测前先核对 universe 与财报口径。
6. **财报主键已含口径维度** —— `gild_import._detect_pk_cols` 已把 `ifmerged` / `ifadjusted` 纳入
   主键推断, 多口径共存不会被去重误删; 但下游若按 (公司, 报告期) 唯一取数, 需补口径过滤。
