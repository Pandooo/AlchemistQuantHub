# cn_eq_stock_blocktrade_1d — 大宗交易成交明细

## 概述

从聚源 `LC_BlockTrading` (table_id=3655) 搬运 A 股大宗交易逐笔成交明细。

- **数据范围**: 2002-03-19 至今，日更新
- **覆盖范围**: A股全市场 (沪深京)
- **缓存路径**: `.cache/gild/cn_eq_stock_blocktrade_1d/{year}.parquet`
- **主键**: (secu_code, trading_day, serial_number)

## 搬运流程

```bash
# 远程 (聚源环境)
python3 gild_export.py --only blocktrade_1d --year-start 2002

# 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 验证
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_blocktrade_1d.cli validate
```

## 用途

- multidim_timing 策略 SPEC §2.3.2.4 大宗交易信号 (dim2 资金流) — `jg_dzjy_trade_ratio` 机构席位折价率分布、买卖方营业部识别
- 机构行为分析: 大宗减持规模、折价幅度趋势

## 字段详情

见 `FIELD_INDEX.md`

## 已知限制

见 `known_limits.md`
