# Wind cn_eq_strange_trade_1d — A股异动股票上榜

## 数据定位

**来源**: Wind ASHARESTRANGETRADE (A股异动股票上榜)
**定位**: gild `cn_eq_lc_7percentchange` 数据集的独立交叉校验源
**SPEC 引用**: multidim_timing v2.0.3 §5.1 第 5b 行

## 缓存路径

```
.cache/wind/cn_eq_strange_trade_1d/{year}.parquet
```

按 `s_strange_enddate` 年度分区。数据实际起始年份须搬运后观察 `min(s_strange_enddate)`，预计 2003 年前后。

## 字段对齐说明

### Wind ASHARESTRANGETRADE vs gild LC_7PercentChange

| 维度 | Wind (本表) | gild LC_7PercentChange |
|------|-------------|----------------------|
| 主体 | 营业部级别 (每家营业部一行) | 股票日级别 |
| 时间粒度 | BGDATE~ENDDATE 区间 (多日) | 单日 |
| 涨跌幅口径 | S_STRANGE_RANGE (区间累计) | 单日涨幅 ≥ 7% |
| 覆盖范围 | 沪深北三所 (.SH/.SZ/.BJ) | 聚源全市场 |
| 异动类型 | S_VARIANT_TYPE 枚举 | 无分类 |
| 成交量单位 | 万股 | 手 |
| InvestorType | 无 | 有 (机构/营业部/两融) |

**关键差异**: Wind 记录的是多日区间事件 + 营业部维度，gild 是单日触发信号。交叉校验时需将 Wind 区间展开到 BGDATE~ENDDATE 每一个交易日后，再与 gild 日期对齐。

## 字段字典

| 列名 (parquet) | Wind 原始字段 | 类型 | 说明 |
|---------------|--------------|------|------|
| wind_code | S_INFO_WINDCODE | string | Wind 代码 (600519.SH) |
| s_strange_bgdate | S_STRANGE_BGDATE | date | 异动起始日 (YYYYMMDD → date) |
| s_strange_enddate | S_STRANGE_ENDDATE | date | 异动截止日 (分区键) |
| s_strange_range | S_STRANGE_RANGE | float64 | 区间涨跌幅 (%) |
| s_strange_volume | S_STRANGE_VOLUME | float64 | 区间总成交量 **(万股)** |
| s_strange_amount | S_STRANGE_AMOUNT | float64 | 区间总成交金额 |
| s_strange_tradername | S_STRANGE_TRADERNAME | string | 营业部名称 |
| s_strange_traderamount | S_STRANGE_TRADERAMOUNT | float64 | 营业部买卖净额 |
| s_strange_buyamount | S_STRANGE_BUYAMOUNT | float64 | 营业部买入金额 (元) |
| s_strange_sellamount | S_STRANGE_SELLAMOUNT | float64 | 营业部卖出金额 (元) |
| s_variant_type | S_VARIANT_TYPE | string | 异动类型码 (枚举见 known_limits.md) |

**已剔除字段** (wind_export.py 的 WIND_DROP_COLS):
- `OBJECT_ID` — Wind 内部物理主键，导出时剔除
- `OPDATE` — 写入时间戳
- `OPMODE` — 操作模式标志

## 主键选择

**采用语义主键** `(wind_code, s_strange_enddate, s_strange_tradername, s_variant_type)`

**理由**:
1. 语义稳定: 四元组在业务上唯一标识一条龙虎榜记录，比 Wind 内部 OBJECT_ID 可读可查
2. OBJECT_ID 格式 (VARCHAR2 GUID) 跨环境不稳定，搬运后无法作为外键
3. 若发现同语义主键有多行 (Wind 修订数据), structurer 会告警并保留全部行，下游按 BGDATE 倒序取最新版本

## SQL (wind_export.py 中的 _sql_strange_trade)

```sql
SELECT
    S_INFO_WINDCODE,
    S_STRANGE_BGDATE,
    S_STRANGE_ENDDATE,
    S_STRANGE_RANGE,
    S_STRANGE_VOLUME,
    S_STRANGE_AMOUNT,
    S_STRANGE_TRADERNAME,
    S_STRANGE_TRADERAMOUNT,
    S_STRANGE_BUYAMOUNT,
    S_STRANGE_SELLAMOUNT,
    S_VARIANT_TYPE
FROM WIND.ASHARESTRANGETRADE
WHERE S_INFO_WINDCODE LIKE '%.SH'
   OR S_INFO_WINDCODE LIKE '%.SZ'
   OR S_INFO_WINDCODE LIKE '%.BJ'
ORDER BY S_STRANGE_ENDDATE, S_INFO_WINDCODE
```

## 搬运命令

```bash
# 远端 (Wind Oracle 环境): 执行导出
python3 wind_export.py --only strange_trade

# 本地: 导入
.venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/

# 本地: structurer 后处理 (分区归档)
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_strange_trade_1d.cli run \
    --src .cache/wind/cn_eq_strange_trade_1d_raw/all.parquet

# 本地: 查看分区状态
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_strange_trade_1d.cli status

# 本地: recognizer 诊断 (搬运后先运行)
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_strange_trade_1d.cli recognize \
    .cache/wind/cn_eq_strange_trade_1d_raw/all.parquet
```

## 已知限制

见 `known_limits.md`。
