# 股票历史行情指标映射 (THS_HQ)

> 来源: 超级命令终端 → 数据函数 → 历史行情
> 发现日期: 2026-03-31

## API 端点

- POST `/cmd_history_quotation`
- 请求格式: `{"codes": "...", "indicators": "open,high,...", "startdate": "...", "enddate": "...", "functionpara": {...}}`
- **注意**: 使用 `indicators` 字符串格式（非 `indipara` 数组）

## 通用指标

| 终端中文名 | API 代码 | 说明 |
|-----------|---------|------|
| 前收盘价 | `preClose` | |
| 开盘价 | `open` | |
| 最高价 | `high` | |
| 最低价 | `low` | |
| 收盘价 | `close` | |
| 均价 | `avgPrice` | |
| 涨跌 | `change` | |
| 涨跌幅 | `changeRatio` | % |
| 成交量 | `volume` | |
| 成交额 | `amount` | |
| 换手率 | `turnoverRatio` | % |

## functionpara 参数

| 参数 | 可选值 | 默认 | 说明 |
|------|--------|------|------|
| Interval | D / W / M / Y | D | 日/周/月/年 |
| CPS | 1 / 2 / 3 | 1 | 不复权/前复权/后复权 |
| Fill | Blank / Previous | Blank | 缺失值填充 |

## 额度

单次 50,000 行。全部A股(~5500) × 1年(~244天) × 10指标 ≈ 1340万行，需按标的或时间分批。
