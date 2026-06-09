---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: MKT 数据源目录索引, 不代表单个 raw dataset。
---
# 内部自建数据库 (MKT)

> 导航: [[MOC|← 数据总览]] · [[raw/mkt/FIELD_INDEX|字段索引]]

MKT 为内部自建 Oracle 落地库，汇集多源数据。当前保留 Barra CNE5 官方因子数据与朝阳永续 TTM 滚动一致预期子集。

## Matrix 转换状态

- raw 结构标签: `source_index`
- 转换状态: `not_direct_dataset`
- 说明: MKT 数据源目录索引, 不代表单个 raw dataset。

## 接入方式

- **类型**: Oracle 落地库，人工搬运模式
- **流程**: 专用导出脚本 → 邮件传输 (≤48MB 分片) → 本地导入
- **连接**: `oracle+oracledb://mkt:***@10.70.13.71:1521/rsdb`

## 数据集清单

| 数据集 | 说明 | 原始数据源 | 分区 | 状态 |
|--------|------|-----------|------|------|
| [[raw/mkt/cn_eq_barra_cne5/README|cn_eq_barra_cne5]] | A股 Barra CNE5 官方因子 (**仅 rsk** 暴露+风险项, 2000~2027) | Barra 官方 CNE5 | 年度 | 按需搬运 (⚠️ dret 源端仅 2000~2001 已弃用) |
| [[raw/mkt/cn_eq_stock_forecast/README|cn_eq_stock_forecast]] | A股 TTM 滚动一致预期 (营业收入/净利润/EPS/估值/成长等 12 个滚动指标) | 朝阳永续落地表 `MKT.CN_EQ_STOCK_FORECAST` | 年度 | 已搬运 2026 增量 |

## 字段索引

详见 [[raw/mkt/FIELD_INDEX|FIELD_INDEX]]

## 约定

- **编码**: 各表自有编码 (如 `trade_code` = `000001.SZ`)
- **日期**: 原始为 VARCHAR(8) YYYYMMDD 或 VARCHAR(10) YYYY-MM-DD，导出时统一转为 datetime
- **字段名**: 全小写 (原始 UPPER_SNAKE_CASE 直接 `.lower()`)
- **关键字规避**: Oracle 保留字后缀 `SIZE_` 导出后重命名为 `size`

## 搬运流程 (barra_cne5 示例)

> 完整流程见 [[../../agent/skills/data/mkt/SKILL|/auto-data:mkt SKILL.md]]

```bash
# 远端 (MKT Oracle 可达环境, 自带 mkt_export.py)
python3 mkt_export.py --list
python3 mkt_export.py --only rsk --year-start 2010              # dret 源端仅 2000~2001 已弃用
python3 mkt_export.py -i 30 --only rsk                           # 增量 30 天

# 本地 (收到邮件附件后)
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/
# 或仅校验: .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --verify-only

# 增量包合并 (按年合并 + 主键去重):
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_merge_incr.py /path/to/received/
```
