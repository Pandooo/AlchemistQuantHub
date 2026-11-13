# 米筐 RQData 常见陷阱清单

> 合并: 米筐官方 pitfall (rqdata-python skill) + AQH 历史教训

## 1. 资产代码格式错误

❌ 错误 — 用裸数字或交易所标准后缀:
```python
rqdatac.get_price('600000', start_date='20230101', end_date='20230110')
rqdatac.get_price('600000.SH', ...)
```

✅ 正确 — 必须用米筐 `order_book_id` 格式 (`.XSHE` / `.XSHG`):
```python
rqdatac.get_price('600000.XSHG', start_date='20230101', end_date='20230110')
```

**判定规则**:
- 上交所 → `.XSHG`
- 深交所 → `.XSHE`
- 场外基金 → `.OF`
- 期货合约 → 不带后缀, 如 `IF2401`
- 项目标准 (`.SH` / `.SZ`) 与米筐互转由 `scripts/rq_fetcher.py` 内的 `normalize_code` / `to_rq_code` 完成

无法确认代码 → 先用 `scripts/browse_rqdata.py instruments` 或 `sample` 验证, 见 [asset_code_query.md](asset_code_query.md)。

---

## 2. 交易日历用错 API

❌ 错误 — 米筐**没有** `get_trading_calendar`:
```python
rqdatac.get_trading_calendar('SSE', start_date='2025-12-01', end_date='2025-12-31')
```

✅ 正确:
```python
rqdatac.get_trading_dates(start_date='2025-12-01', end_date='2025-12-31', market='cn')
rqdatac.get_trading_dates(start_date='2025-12-01', end_date='2025-12-31', market='hk')
```

AQH 落地数据集为 `trading_calendar`, 字段为 `market + trading_date`; 旧 `cn_trading_calendar` 仅保留为 legacy。

近邻日期辅助函数:
- `get_previous_trading_date(date, n=1, market='cn')`
- `get_next_trading_date(date, n=1, market='cn')`
- `get_latest_trading_date(market='cn')`

---

## 3. ★ 字段判断只看单表 README (P3 通用规则)

❌ 反模式 — 仅 `ls .data/raw/ricequant/ | head` 或只读单表 README 就下结论 "没有 X 字段":
```bash
ls .data/raw/ricequant/ | head
# → 没看到目标字段, 错判 "ricequant 没有该字段"
```

✅ 正确动作 — 先扫顶层全字段索引:
```bash
grep -n -i -E "<关键词>|<中文同义词>" .data/raw/ricequant/FIELD_INDEX.md
# 命中后回该表 README 看语义/枚举值
```

注意: 判断某数据源"有没有 X 字段"时, 必须扫全字段索引 (FIELD_INDEX.md), 不能只看单表 README 就下结论 (单表无 ≠ 全库无). 米筐存在 "主表 + 衍生统计表" 分立设计 (如 `get_pit_financials_ex` 主表 vs `consensus.get_comp_indicators` 衍生预期).

---

## 4. 财务字段后缀语义混淆

`get_pit_financials_ex` 返回字段含特殊后缀，**含义截然不同**:

| 后缀 | 含义 |
|------|------|
| `_mrq` | 单季 (Most Recent Quarter) |
| `_ttm` | 滚动 12 月 (Trailing Twelve Months) |
| `_lyr` | 上年年报 (Last Year Report) |
| `_lf` | 最新一期 (Latest Financial) |
| `_0` / `_1` / `_2` | 回溯期数 (当期/上期/上上期) |

❌ 拉 `revenue_mrq_0` 当做年度营收用 → 数据失真。

✅ 必须按 SPEC 要求选择正确后缀，混用前用 `browse_rqdata.py sample --api get_pit_financials_ex` 看实际值。

---

## 5. 频率参数大小写

❌ `frequency='1D'` / `frequency='1Min'` — 米筐不接受大写或冗余形式。

✅ 标准形式 (全小写):
- `tick`
- `1m` / `5m` / `15m` / `30m` / `60m`
- `1d` / `1w`

---

## 6. 复权类型与历史回测

`get_price(adjust_type=...)`:

| 取值 | 适用场景 |
|------|----------|
| `none` | 原始价 (含分红除权跳变, 用于报表) |
| `pre` | 前复权 (默认, 当前价不变, 历史价缩放, 用于看图/策略) |
| `post` | 后复权 (历史价不变, 当前价放大, 用于长周期收益对齐) |
| `pre_volume` | 前复权 + 成交量同步缩放 |
| `post_volume` | 后复权 + 成交量同步缩放 |

❌ 长周期因子用 `none` → 分红除权日跳变污染因子。

✅ 因子计算/回测默认 `post_volume`; 当日盘中报表用 `pre`。

---

## 7. `expect_df` 参数遗漏

部分 API (`get_factor`, `get_turnover_rate`, `get_securities_margin`, `consensus.*`, 等) 默认返回 `Series` (panel)，agent 期望 `DataFrame` 时:

✅ 显式传 `expect_df=True`:
```python
rqdatac.get_factor(ids, ['pe_ratio_ttm'], start, end, expect_df=True)
```

---

## 8. 试用账号的隐性限制

部分 API 在试用账号下会**返回空结果** (不报错):

| API | 试用行为 |
|-----|---------|
| `options.get_greeks` / `options.get_indicators` | 0 行 |
| `get_factor_exposure` / `get_factor_return` / `get_specific_*` (BARRA 系列) | 0 行 |
| `consensus.get_industry_rating` / `consensus.get_analyst_momentum` | 0 行 |
| 港股 `market='hk'` | 0 行 |
| `econ.get_factors` 部分指标 | 0 行 |

✅ 拉到空数据先怀疑权限，不要怀疑参数。已知试用受限的覆盖位置详见 `references/api_catalog.md` 中的 `(试用0行)` 标注。

---

## 9. 配额耗尽未启用账号接力

❌ 单账号每日 1GB 限额, 跑长批数据时不主动切账号 → 中途 STOP。

✅ 必须用 `rq_quota.py` + `rq_fetcher.py`:
- 多账号在 `config/settings.yaml` 的 `ricequant.license_keys` 列表中
- 当前账号达 90% (`STOP_THRESHOLD`) 自动切下一个
- 配额日志位于 `logs/ricequant/.quota/`

---

## 10. 一定要先 `rqdatac.init()`

任何调用 RQData API 前必须初始化。本地脚本 (`browse_rqdata.py` / `rq_fetcher.py`) 已内置 `_init_rq()`，但**直接在 notebook / REPL 调用 rqdatac 必须先**:

```python
import rqdatac
rqdatac.init()           # 默认从环境/配置读 license
# 或
rqdatac.init('license', '<your_key>')
```

未初始化 → `RQDataError: not init` 或 silently 返回空。

---

## 11. ★ performance_forecast / current_performance 是 PIT 快照 API，不是历史全量 API

❌ 错误理解 — 以为不带 `info_date` 调用就能拿到**所有历史**预告/快报:
```python
rqdatac.performance_forecast('000693.XSHE')
# → 只返回 2 行 (当前最新预告), 而非全部历史预告
```

✅ 正确理解 — 这两个 API 是 **PIT (Point-in-Time) 快照查询**:
- 不带 `info_date`: 返回每只股票**截至今天**的最新预告/快报 (仅最后一条)
- 带 `info_date=X`: 返回每只股票**截至 X 日**的最新预告/快报

**获取完整历史数据**需要 **rolling-date 策略**: 按月 (或更密) 设置查询日期网格, 逐月查询所有股票, 然后按 `(secu_code, info_date, end_date)` 去重:

```python
# 正确拉取完整历史
date_grid = [f'{y}-{m:02d}-15' for y in range(2005, 2027) for m in range(1, 13)]
for qdate in date_grid:
    for batch in chunk_list(all_codes, 500):
        df = rqdatac.performance_forecast(batch, info_date=qdate)
        # ... 去重后落盘
```

**关键参数**:
- `performance_forecast(order_book_ids, info_date=X)` — 支持批量股票列表 (500+/次), 0.2-4s/批
- `current_performance(order_book_ids, info_date=X)` — 同上
- 去重键: `(secu_code, info_date, end_date)` — info_date 是公告日, end_date 是报告期

**历史教训 (2026-06)**:
- 直接 per-symbol 调用 (Mode D) 得到 cn_cs_forecast 仅 5539 行, 实际应为 12.8 万行
- cn_cs_performance 仅 4020 行, 实际应为 2.5 万行
- 数据缺失导致因子 EP_Q_FAST 等 FAST 系列因子在 20 个 smoke 日期中仅 16 个通过

**增量更新 (2026-06-09 修复)**:
- pipeline fetcher Mode D 新增 `_fetch_per_code_pit_rolling`: 当 config 中 `pit_rolling_backfill: true` 时, 增量更新按交易日滚动调用 `api(codes, info_date=date)`, 而非一次性取最新快照
- update_all.py 中 cn_cs_forecast / cn_cs_performance 从 SKIP_PATTERNS 移至 pipeline_pit tier, 委派给 pipeline 增量

---

## 11. 单账号并发连接数上限 — 多进程必须账号绑定 (2026-07-07)

**现象**: `update-all-factors --category-workers 4` 与另一 rq fetch 进程并发时, 服务端大量返回
`error: connection number exceeds` (270+ batch 失败)。rqdatac 官方文档无连接数上限记载。

**根因**: pipeline 侧 `quota.py _init_rq()` 无 account_idx 参数, 所有 worker 进程
`find_available_account()` 确定性返回**首个未耗尽账号 (acct0)** → N 个进程的连接池全部堆在
单账号上, 撞服务端单 license 连接数上限。症结是「多连接堆单账号」, 不是配额 (byte) 超限。

**修复 (2026-07-07 落地)**:
- `rq_parallel.py`: 账号槽位 round-robin + `pool_initializer` + env `AQH__RICEQUANT__PINNED_ACCOUNT` 穿透
- `QuotaManager(account_idx=N)` / `rq_fetcher._init_rq` 均支持绑定; 账号耗尽 `rebind_account` 确定性打散重绑
- settings `data_sources.ricequant.parallel: {workers_per_account: 2, max_workers: 0}` (0=账号数×2)

**规约**:
- 多进程取数**必须**走账号绑定 (update_all.py `--workers N` / pipeline 子任务池), 禁止裸起多进程共抢 acct0
- 每 worker 进程 init 一次整池复用 (`rq_parallel.get_worker_quota()`), 禁止 per-task 重连
- 实测安全值: 每账号 ≤2 并发 worker (5 账号 × 2 = 10 并发全绿)

---

## 12. read-concat-rewrite 非原子写 = 中断即丢数据 (2026-07-07 事故)

**事故**: `cn_cs_quote_1m/2026.parquet` (1.3 亿行) 被 4.8MB 覆盖。链路: kill 正在
`_write_parquet` 重写的进程 → 截断文件 → 续传读 existing 失败被静默当"无旧数据"
→ 从零重建只含新批次。靠 OSS `raw/**` 同步副本 (06-14 快照) 单文件恢复:
`rclone copyto oss:alchemist-quant-hub/data/raw/ricequant/cn_cs_quote_1m/2026.parquet <本地路径>`。

**规约** (已在 rq_fetcher._write_parquet 落地, 其他 read-concat-rewrite 落库路径同样适用):
- 写 parquet 必须 tmp + `os.replace` 原子替换, 任意时刻被 kill 旧文件完好
- existing 读取失败必须显式抛错指引恢复, **绝不静默当作不存在** — 这是丢数据的放大器
- 停止长跑取数进程尽量等 batch 边界; 事后第一件事检查目标 parquet 可读性
- `cn_cs_quote_1m` 不在 update_all.py 覆盖内 (UNSUPPORTED), 尾部水位要单独用
  `rq_fetcher.py fetch --frequency 1m` 补, 补前先 `rm logs/ricequant/.progress/cn_cs_quote_1m.json`

## 13. ★ 事件型数据集按默认去重键落盘 = 每个 (标的, 日期) 只剩 1 行 (2026-11-13 发现)

**现象**: `cn_cs_abnormal_detail` 每个票-日只剩 1 行 (几乎全是卖出榜第 5 名), 约九成席位行丢失;
接口本身返回完整 (每票-日每类型约 10 行)。**不报错、文件可读、票-日数正常**, 只有数每票-日行数才看得出。

**两处成因** (同一类错误):
1. `config.yaml` 没给该数据集声明 `dedup_keys`, 落到 `defaults.dedup_keys: [secu_code, date]`
2. `update_all._infer_meta` 从 parquet 列名**推断**去重键, 只会得到 `(secu_code[, 日期列])`;
   每日增量 read-concat-dedup-rewrite 会把**整个当年文件**压行 (不只是新增窗口)

**规约**:
- 一个 (标的, 日期) 下有多行的数据集 (龙虎榜 / 大宗交易 / 公告 / 十大股东 / 限售解禁 / 调研 …),
  注册时**必须显式声明 `dedup_keys`**, 并用接口抽样验证该键唯一
- `_infer_meta` 已改为: 注册表显式声明的键比推断的更细时, 以注册表为准
- 验收不能只看行数/票-日数, 要看**每 (标的, 日期) 行数的分布**与上一年文件是否同量级

**同批修复 (2026-11-13 当日完成)**: 同一缺陷还压坏了 NAS 每日增量覆盖到的十个数据集的 2026 年文件, 已全部按注册主键重拉:
公告 16 万→64 万行 / 大宗交易 0.9 万→2.4 万 / 股东户数 3.6 万→5.2 万 / 股权激励 / 投资者调研 1.4 万→27 万 /
十大股东 1.4 万→22 万 / 限售解禁 0.1 万→60 万; 另三个 (`cn_cs_leader_shares` / `cn_cs_split` / `cn_cs_turnover_1d`)
因日期列名 (`change_date` / `ex_dividend_date` / `tradedate`) 不在 `_infer_meta` 的推断候选里, 增量落到了游离的
`data.parquet` 且每标的只剩 1 行, 年文件停更 (日换手率停在 7 月, 63 万→108 万行)。
- `_infer_meta` 已改为: 推断不出日期列时取注册表的 `date_col`
- 游离的 `data.parquet` 会被 `_latest_parquet` 当成"最新文件" (字母序排在年文件之后), 必须移走
- 修复前文件备份: NAS `market/ricequant_legacy/_backup_20261113_dedup_2026/` (本地同名目录存了三个游离文件)
- NAS 上跑管线 cli 须先 `export PYTHONPATH=/volume2/market/aqh_worker`, 否则 `No module named 'data'`

**仍需留意**:
- 股东户数 / 限售解禁 / 拆股 的新 2026 文件比历史年份多一列 `rice_create_tm` (供应商入库时间, int64), 跨年 schema 不完全一致
- 依赖这批 raw 的 matrix (`matrix/ricequant/` 下 event_stream / holder_number / turnover_1d 三个类) 未随之更新
- 注册表里**没有显式声明 `dedup_keys`** 的事件型数据集无法靠"注册键比推断键更细"这条规则发现 (龙虎榜席位明细就是这样漏掉的),
  需逐个用接口抽样确认

**后续又查出两个 (2026-11-13)**:
- `cn_cs_buy_back` (回购): 同样没声明主键, 全历史被按 (股票, 公告日) 压行 (同日「实施中」+「实施完成」、A 股 + B 股只留一条)。
  已登记 8 列主键并全量重拉 (16,183 → 18,009 行, 「实施完成」14,550 → 15,576)。
- `cn_cs_dividend` (分红): **不在每日增量里** (`update_all.SKIP_PATTERNS`, 理由是 quarter 列类型冲突), raw 自 2026-06-04 停更。
  用管线 `run cn_cs_dividend --force` 全历史合并补拉可行 (51,834 → 54,445 行, 类型未漂移, 多一列 `rice_create_tm`),
  同日已接入每日增量: `update_all.PIPELINE_FULL_MERGE_DATASETS` (pipeline 委派档, 每次全历史拉取 + 按注册主键合并写, NAS 实测 125 秒,
  连跑两次 36 个文件逐字节相同)。**不能用增量水位**: 除权日是预告值, 最大值常在今天之后, 从它起步什么都拉不到。
  注意 raw 更新后事件流 matrix 不会自动跟着更新, 需手动 `-m quant_core.matrix build <事件流名> --force`。
