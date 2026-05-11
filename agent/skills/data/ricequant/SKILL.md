---
name: ricequant
description: 米筐 RQData 数据运维工具。通过 rqdatac Python API 获取 A股/期货/期权/基金/指数/可转债/宏观等全品类金融数据。支持动态 API 探索、分批取数即落盘、每日 1GB 配额管控。触发词：/data ricequant、米筐数据、rqdata、rqdatac。插件：auto-data。未来将替代 gild 成为核心数据源。
argument-hint: [用户意图描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, WebFetch, WebSearch, AskUserQuestion]
depends-on: []
produces: [".data/raw/ricequant/"]
---

# /auto-data:ricequant — 米筐 RQData 数据运维

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/ricequant/FIELD_INDEX.md` 或等价 API 索引, 不允许只读单表 README 外推. ricequant 特例: 全品类 API (股票/期货/期权/基金/指数/可转债/宏观), 不同品类的字段命名空间分离, 跨品类不可类比.

## 用途

AI 辅助的米筐 RQData 全品类数据运维工具。覆盖场景：

1. **数据探索** — 用户描述数据需求 → 在 API 目录中定位 → 确认字段和结构 → 执行取数
2. **批量取数** — 分批拉取历史数据，每批即刻落盘 parquet，防止配额超限丢失
3. **增量更新** — 在已有数据基础上仅拉取缺失日期的增量数据
4. **配额管控** — 追踪每日 1GB 流量限额，预估、预警、自动暂停
5. **状态检查** — 检查已缓存数据的完整性和覆盖范围

> API 完整目录见 [references/api_catalog.md](references/api_catalog.md)
> 命名约定见 [references/naming_conventions.md](references/naming_conventions.md)

---

## 试用账号约束（当前阶段）

| 约束项 | 说明 |
|--------|------|
| 每日流量 | **1GB/天**（约 4000 只股票一个季度分钟线） |
| 港股 | **不可用** |
| A股/期货/期权 | 无时间区间限制，历史数据可按需抽样 |
| 核心原则 | **一取一落**：每批数据取到即写盘，绝不在内存中累积大量数据 |

---

## 编码体系

米筐使用 `order_book_id` 作为统一合约标识：

| 资产 | 格式 | 示例 |
|------|------|------|
| A股 | `{代码}.XSHE` / `{代码}.XSHG` | `000001.XSHE`（平安银行）、`600000.XSHG`（浦发银行）|
| 指数 | `{代码}.XSHG` / `{代码}.XSHE` | `000300.XSHG`（沪深300）、`000905.XSHG`（中证500）|
| ETF | `{代码}.XSHE` / `{代码}.XSHG` | `510300.XSHG`（沪深300ETF）|
| 期货 | `{品种}{合约月}` | `IF2401`（沪深300股指期货）|
| 期权 | `{代码}.XSHG` 等 | `10005765.XSHG` |
| 可转债 | `{代码}.XSHE` / `{代码}.XSHG` | `113009.XSHG` |
| 基金(场外) | `{代码}.OF` | `000001.OF` |

**认证方式**：通过 `config/settings.yaml` 的 `ricequant.license_key` 配置。脚本调用 `rqdatac.init("license", key)` 初始化。

**与项目标准编码的转换**：
- 米筐 `000001.XSHE` → 项目 `000001.SZ`
- 米筐 `600000.XSHG` → 项目 `600000.SH`
- 转换由 `scripts/rq_fetcher.py` 的 `normalize_code()` 自动处理

---

## 数据结构类型

沿用项目通用分类：

| 类型 | 说明 | 典型 API |
|------|------|----------|
| **OV** | Object-Value，快照型 | `all_instruments()` |
| **OTV** | Object-Time-Value，时序型 | `get_price()`, `get_factor()` |
| **OOTV** | Object-Object-Time-Value，关系时序型 | `fund.get_holdings()`, `index_weights()` |

---

## 工作流程

### Phase 1: 理解用户意图

解析用户的自然语言描述，提取以下维度：

| 维度 | 示例 |
|------|------|
| 资产类别 | 股票、指数、基金、期货、期权、可转债、宏观 |
| 数据类型 | 行情、财务、因子、成分、持仓、估值、风险因子、一致预期 |
| 频率 | tick、1min、5min、15min、30min、60min、1d、1w |
| 时间范围 | 起止日期 |
| 标的范围 | 全市场 / 指定股票池 / 指数成分 |

**意图不明确时** → AskUserQuestion：
- "你需要哪类资产的数据？"
- "数据频率是什么？日线还是分钟线？"
- "需要覆盖的时间范围？"
- "全市场还是特定标的？"

### Phase 2: API 定位与确认

1. Read `skills/ricequant/references/api_catalog.md` 定位候选 API
2. 如需更多字段详情 → 运行 `browse_rqdata.py` 探索
3. 如 API 目录中未覆盖 → WebFetch 米筐在线文档补充

**确认流程** → AskUserQuestion 向用户展示：
- 选中的 API 函数及关键参数
- 预估数据量和配额消耗
- 建议的本地存储结构

### Phase 3: 检查本地已有数据

```bash
# 查看已有米筐数据
ls .data/raw/ricequant/

# 查看特定数据集 README
cat .data/raw/ricequant/{dataset}/README.md
```

对照 `data/pipeline/CATALOG.md` 和 `.data/raw/ricequant/FIELD_INDEX.md`：

| 场景 | 决策 |
|------|------|
| 数据已存在且完整 | 告知用户，建议增量更新 |
| 数据存在但缺失日期 | 仅拉取缺失部分 |
| 数据不存在 | 新建数据集 |

### Phase 4: 协商本地数据结构（强制 ASK）

**禁止**: 未经用户确认直接创建数据集目录。

使用 AskUserQuestion 向用户展示：
1. 建议的数据集命名（遵循 [命名约定](references/naming_conventions.md)）
2. 建议的分区方式（按年 / 按代码 / 快照）
3. 字段列表和类型
4. 预估存储空间
5. 与已有数据的关系（如与 gild 同类数据的对比）

### Phase 5: 配额预估与确认（强制 ASK）

运行配额预估：

```bash
.venv/bin/python3 skills/ricequant/scripts/rq_quota.py estimate \
  --api get_price \
  --symbols 4000 \
  --days 250 \
  --frequency 1d
```

展示给用户：
- 预估数据量（MB）
- 占每日配额百分比
- 建议分多少天完成
- 如超限 → 建议分批策略

**配额超过当日 90%** → 必须 AskUserQuestion 确认后才能执行。

### Phase 6: 执行取数

使用 `rq_fetcher.py` 执行：

```bash
.venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py fetch \
  --api get_price \
  --dataset cn_eq_stock_quote_1d \
  --start-date 2010-01-01 \
  --end-date 2024-12-31 \
  --batch-size 100 \
  --frequency 1d
```

核心原则：
- **一取一落** — 每个 batch 取到后立即写入 parquet，不在内存中积累
- **配额实时追踪** — 每批写入后更新 `.data/raw/ricequant/.quota/` 日志
- **断点续传** — 下次运行自动检测已有数据，跳过已取批次
- **超限自动暂停** — 接近配额上限时自动停止，下次继续

### Phase 7: 验证与收尾

1. 验证数据完整性：
```bash
.venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py validate \
  --dataset cn_eq_stock_quote_1d
```

2. 更新文档：
   - 创建/更新 `.data/raw/ricequant/{dataset}/README.md`
   - 更新 `.data/raw/ricequant/FIELD_INDEX.md`
   - 更新 `data/pipeline/CATALOG.md`

---

## 关键 API 分类速查

| 分类 | 核心函数 | 说明 | 对应 gild 数据 |
|------|----------|------|----------------|
| **合约信息** | `all_instruments()`, `instruments()` | 全市场合约列表 | SecuMain |
| **行情数据** | `get_price()` | OHLCV + 复权 | QT_DailyQuote |
| **财务数据** | `get_pit_financials_ex()` | PIT 三表 | LC_BalanceSheet 等 |
| **因子数据** | `get_factor()` | 技术+基本面因子 | — |
| **指数成分** | `index_weights()` | 指数成分权重 | LC_IndexComponentsWeight |
| **指数行情** | `get_price()` (INDX) | 指数 OHLCV | QT_IndexQuote |
| **基金净值** | `fund.get_nav()` | 单位/累计/调整净值 | MF_NetValue |
| **基金持仓** | `fund.get_holdings()` | 重仓持仓 | MF_StockPortfolioDetail |
| **期货行情** | `get_price()` / `get_dominant_price()` | 主力连续 | — |
| **期权Greeks** | `options.get_greeks()` | IV/Delta/Gamma等 | — |
| **可转债** | `convertible.get_indicators()` | 转股溢价率等 | Bond_ConBDStockChange |
| **风险因子** | `get_factor_exposure()` | BARRA 因子暴露 | — |
| **一致预期** | `consensus.get_comp_indicators()` | 盈利预测 | — |
| **宏观数据** | `econ.get_factors()` | 宏观指标 | — |
| **行业分类** | `shenwan_instrument_industry()` | 申万行业 | LC_ExgIndustry |
| **交易日历** | `get_trading_dates()` | 交易日列表 | QT_TradingDayNew |

> 完整列表见 [references/api_catalog.md](references/api_catalog.md)

---

## 工具脚本

### browse_rqdata.py — 数据字典探索

```bash
# 列出所有资产类别
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py categories

# 列出某类资产的可用 API
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py apis --category stock

# 查看 API 的可用字段
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py fields --api get_price --symbol 000001.XSHE

# 查看合约信息
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py instruments --type CS --date 2024-01-02

# 搜索因子
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py factors --keyword "pe"

# 查看行业分类
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py industry --source sws --level 1

# 查看交易日历
.venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py calendar --start 2024-01-01 --end 2024-12-31
```

### rq_fetcher.py — 取数引擎

```bash
# 取数（自动分批、即落盘、配额追踪）
.venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py fetch \
  --api get_price \
  --dataset cn_eq_stock_quote_1d \
  --start-date 2010-01-01 \
  --end-date 2024-12-31 \
  --batch-size 100

# 增量更新（自动检测缺失日期）
.venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py update \
  --dataset cn_eq_stock_quote_1d

# 验证数据完整性
.venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py validate \
  --dataset cn_eq_stock_quote_1d

# 查看取数进度
.venv/bin/python3 skills/ricequant/scripts/rq_fetcher.py status \
  --dataset cn_eq_stock_quote_1d
```

### rq_quota.py — 配额管理

```bash
# 查看今日配额使用情况
.venv/bin/python3 skills/ricequant/scripts/rq_quota.py status

# 预估取数消耗
.venv/bin/python3 skills/ricequant/scripts/rq_quota.py estimate \
  --api get_price --symbols 5000 --days 250 --frequency 1d

# 查看历史配额日志
.venv/bin/python3 skills/ricequant/scripts/rq_quota.py history --days 7
```

---

## 配额安全机制

### 三级保护

| 级别 | 触发条件 | 行为 |
|------|----------|------|
| **INFO** | 已用 < 70% | 正常取数，每批记录 |
| **WARN** | 已用 70%-90% | 黄色警告，继续执行 |
| **STOP** | 已用 ≥ 90% | 自动暂停，需 AskUserQuestion 确认后用 `--force` 继续 |

### 配额日志

```
.data/raw/ricequant/.quota/
├── 2024-01-15.json    # 每日配额使用记录
├── 2024-01-16.json
└── summary.json       # 汇总统计
```

每条日志记录：
```json
{
  "date": "2024-01-15",
  "batches": [
    {
      "timestamp": "2024-01-15T10:30:00",
      "api": "get_price",
      "dataset": "cn_eq_stock_quote_1d",
      "symbols_count": 100,
      "rows_fetched": 25000,
      "bytes_estimated": 2048000,
      "cumulative_bytes": 2048000
    }
  ],
  "total_bytes": 2048000,
  "quota_limit": 1073741824,
  "usage_pct": 0.19
}
```

---

## ASK 触发点

以下场景必须使用 AskUserQuestion，禁止自行决定：

| 场景 | 原因 |
|------|------|
| 确定数据集命名和目录结构 | 命名影响全局一致性 |
| 确认 API 选择和字段列表 | 避免取到不需要的数据浪费配额 |
| 配额消耗超过 90% | 试用账号资源有限 |
| 数据与 gild 已有数据重叠 | 用户需决定是否替换 |
| 遇到 API 返回异常 | 可能是权限不足或参数错误 |
| 首次执行大批量取数 | 确认分批策略和时间安排 |

---

## 与 gild 的对比和迁移路径

米筐作为 gild 的替代数据源，优势在于：
- **API 直连** — 无需手动导出+邮件传输
- **实时性** — 可获取盘中实时数据
- **增量简单** — 自动检测缺失日期
- **品类更全** — 覆盖期货、期权、可转债等 gild 未覆盖品类

迁移策略：
1. 先在 `.data/raw/ricequant/` 建立平行数据集
2. 通过 `/auto-data:align` 做数据对比验证
3. 验证通过后逐步切换引用源
4. gild 数据保留作为备份和交叉验证

---

## 存储约定

### 目录结构

```
.data/raw/ricequant/
├── README.md                     # 数据源总览
├── FIELD_INDEX.md                # 全量字段索引
├── FETCH_PLAN.md                 # 数据拉取计划 (拉取顺序/命名/策略)
├── .quota/                       # 配额日志 + 进度追踪（不同步 OSS）
│   ├── 2026-04-30.json           # 每日配额使用记录
│   └── fetch_progress.json       # 拉取进度 (断点续传)
│
│── Instrument 基础信息 (按米筐 type 分类) ──────────
├── cn_cs_instrument/             # A股合约 (5546)
├── cn_etf_instrument/            # ETF (1682)
├── cn_indx_instrument/           # 指数 (7835)
├── cn_future_instrument/         # 期货 (10963)
├── cn_option_instrument/         # 期权 (208366)
├── cn_convertible_instrument/    # 可转债 (1139)
├── cn_lof_instrument/            # LOF (533)
├── cn_spot_instrument/           # 现货 (19)
├── cn_repo_instrument/           # 回购 (20)
├── cn_reits_instrument/          # REITs (82)
├── cn_fund_instrument/           # 场内基金汇总 (2744)
│
│── A股时序数据 ─────────────────────────────────
├── cn_cs_quote_1d/               # A股日线行情
│   ├── README.md
│   └── {year}.parquet            # 2005~2026
├── cn_cs_adj_factor/             # A股复权因子
├── cn_cs_factor_valuation_1d/    # 估值因子 (PE/PB/PS/市值/股息率)
├── cn_cs_industry/               # 行业分类 (申万+中信)
│
│── 指数/宏观 ───────────────────────────────────
├── cn_indx_weight/               # 指数成分权重
├── cn_macro_yield_curve/         # 国债收益率曲线
├── cn_macro_shibor/              # Shibor 利率
└── cn_trading_calendar/          # 交易日历
```

> 完整拉取计划和命名规范见 `FETCH_PLAN.md`

### parquet 写入规范
- 压缩: snappy
- 分区: 按年（默认）
- 去重: 每次写入前按主键去重
- 编码: 字符串列 utf-8
- 合约代码: 统一转为项目标准格式（SH/SZ 后缀）