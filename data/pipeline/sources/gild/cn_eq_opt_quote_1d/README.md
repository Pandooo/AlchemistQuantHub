# cn_eq_opt_quote_1d — ETF/股指期权日行情 (管线)

## 概述

从聚源 `Opt_DailyQuote` (tid=891) JOIN `Opt_OptionContract` (tid=887) 搬运 ETF 期权 + 股指期权的日行情 + 合约生命周期, 将"行情"与"合约静态"宽表化存储 (每日行情右侧带上当时的合约信息, 便于策略直接按 trade_date 切片)。

- **缓存路径**: `.cache/gild/cn_eq_opt_quote_1d/{year}.parquet`
- **主键**: `(contract_code, trade_date)`
- **分区**: 按 trade_date 年度
- **有效起点**: 2015-02-09 (50ETF 期权上市)

## 搬运流程

```bash
# 远程 (聚源授权内网)
python3 gild_export.py --only eq_opt_quote_1d --year-start 2015

# 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 状态 / SQL 查看 / 校验
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_quote_1d.cli status
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_quote_1d.cli sql --year 2024
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_quote_1d.cli validate
```

## 过滤条件 (Oracle 端)

```sql
WHERE c.ULAType IN (2, 4)    -- 2=ETF 期权 / 4=股指期权
  AND c.IfReal = 1            -- 过滤测试合约
```

## 品种覆盖

| ULAType | 分类 | 标的示例 | 上市起点 |
|--------|------|---------|---------|
| 2 | ETF 期权 | 50ETF (510050) / 300ETF (510300 沪 / 159919 深) / 500ETF / 1000ETF / 创业板 ETF | 2015-02-09 (50ETF) 起陆续上市 |
| 4 | 股指期权 | 沪深 300 (IO) / 中证 1000 (MO) | 2019-12-23 (IO) / 2022-07-22 (MO) |

## 衍生字段 (Structurer 层)

- `trading_code`: 合约交易代码 (如 `510050C2412M02800` — 50ETF 2024 年 12 月到期 Call 行权价 2.8)
- 合约静态列 (listing_date / expiration_date / strike_price / contract_type_name 等) 在 structurer 层与行情 JOIN 粘到宽表

## 用途

- 期权波动率曲面研究
- 跨期/跨品种/跨行权价套利
- 尾部对冲组合构建
- 市场偏度/隐含相关系数指标

## 字段详情

见 `.cache/gild/cn_eq_opt_quote_1d/README.md` (数据层字段表)

## 已知限制

- **implied_volatility 为聚源计算口径**: 聚源 BSM 反算假设 (无风险利率与项目 `cn_cm_opt_iv` 自算可能不同). 精细化 Vol 策略推荐用项目自算 IV (`cn_cm_opt_iv/`) 做参照;
- **1997~2014 年占位文件**: 按导出器风格统一建了空文件, 真实期权数据从 2015 起;
- **股指期权上市晚**: 2019+ 数据才有 IO, 2022+ 才有 MO, 早年覆盖仅 ETF 期权;
- **合约信息每日重复**: 节省存储不是目标 — 为让策略可独立按 trade_date 切片, 选择宽表冗余;
- **摘牌合约**: `delist_date IS NOT NULL` 的合约仍在本表中出现 (存续期内的每日行情保留), 不做过滤。
