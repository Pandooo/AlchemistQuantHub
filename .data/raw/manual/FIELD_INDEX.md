# manual 数据源字段索引

> 导航: [[raw/manual/README|← 手动数据]]

> 由 agent 在 manual 数据集落入或 schema 变更后维护。
> manual 为三方手动下载 (无源) 数据，无 fetcher，无可重复执行管线。

## [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]— A 股 1 分钟行情

缓存: `.data/raw/manual/cn_eq_stock_mktinfo_1min/{year}/{date}.parquet`
来源: 三方手动下载 (无源 / 冻结快照)
主键: `(ts_code, trade_time)`
状态: 已到位 (2010-01-04 ~ 2026 年初, 3930 文件, ~38 GB, 5048 个 ts_code 截面/2024 抽样)
分区: 按年目录 + 每交易日一个 parquet (全市场截面)

关键列: ts_code, trade_time, open, close, high, low, vol, amount

说明:
- `ts_code`: 证券代码 (XXXXXX.SH/SZ/BJ)
- `trade_time`: 交易时间字符串 `YYYY-MM-DD HH:MM:SS` (含 09:30 ~ 11:30 + 13:00 ~ 15:00 分钟时点；策略侧使用前应做时区/集合竞价校验)
- `open / close / high / low`: 单分钟 OHLC，单位元，float32
- `vol`: 单分钟成交量，单位**手**，float32
- `amount`: 单分钟成交额，单位**千元**，float32 (注意单位换算，不是元)
- 不含成交笔数 (来源数据未提供)
- 复权: 不复权，需联用 `gild/cn_eq_stock_adj_factor` 或等价 adj_factor 还原
