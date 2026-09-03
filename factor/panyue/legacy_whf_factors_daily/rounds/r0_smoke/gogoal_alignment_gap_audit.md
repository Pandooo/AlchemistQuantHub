# GoGoal 相关未迁移因子对齐缺口审计

生成日期: 2026-06-07

范围: 仅审计 F2 `needs_migration` 中依赖 GoGoal 的因子。依赖其他源的因子本批待定；Wind 批次只列候选，不展开。

## 1. 结论

GoGoal 相关未迁移因子不是缺少本地 raw 表，而是旧 WHF 预处理依赖了当前 AQH raw 未保留的可见性字段和混合预处理链。

| 因子 | 旧源表/文件 | 当前主要缺口 | 本批判断 |
|---|---|---|---|
| `PEPS_ADJUST_RETURN_3M_SLHTZB` | GoGoal `rpt_earnings_adjust` + Wind `AShareIncome` | GoGoal raw `earnings_adjust` 缺旧 SQL 的 `ENTRYTIME`；当前可重建公式、窗口、年度、去重、聚合后仍卡在少数截面 | 优先补 `entrytime` 重拉；未补前不应继续靠候选筛选拟合 |
| `UEPERC` | `/data1/zipline_root/Data/CustomData/UEPERC.pickle` | 旧 pickle 由 Wind 正式财报/快报/预告实际净利 + GoGoal `rpt_forecast_stk` 预测明细生成；GoGoal 侧也缺 `ENTRYTIME` | GoGoal 侧需补 `report.entrytime`；Wind 侧进入下一批 |
| `UEPERC_SLHTZB` | 同 `UEPERC` | 与无后缀 `UEPERC` smoke 原值并非别名；当前 temp surprise 对该项几乎不相关 | 需单独查旧输出/旧 pickle 截面，不可复用无后缀实现 |

## 2. 本地 GoGoal raw 实际状态

已确认本地 raw 存在:

- `.data/raw/gogoal/earnings_adjust/{year}.parquet`，源表 `rpt_earnings_adjust`
- `.data/raw/gogoal/report/{year}.parquet`，源表 `rpt_forecast_stk`

但当前 raw schema 不含旧 WHF 依赖的系统字段:

| raw | 样例年份 | 当前列数 | 缺失字段 |
|---|---:|---:|---|
| `earnings_adjust` | 2018 / 2020 | 20 | `entrytime`, `updatetime`, `tmstamp`, `id` |
| `report` | 2018 / 2020 | 36 | `entrytime`, `updatetime`, `tmstamp`, `id` |

直接原因在 `agent/skills/data/gogoal/scripts/gogoal_export.py`:

```python
DROP_COLS = {"id", "entrytime", "updatetime", "tmstamp"}
```

这个通用导出规则对普通研究可接受，但对 WHF 旧因子不适用，因为旧代码显式用 `ENTRYTIME` 做 PIT 可见性过滤。

另一个治理风险: GoGoal 导出配置里 `report` / `earnings_adjust` 的 `dedup_keys` 是 `["report_id"]`，而旧逻辑需要保留 `report_id + report_year/report_quarter` 或 `report_id + report_year + previous_create_date` 维度。当前本地 raw 实际仍保留了这些重复行，因此它不是当前 PEPS 失败的主因；但后续重拉/合并时应修正，避免把多预测年度记录误删。

## 3. `PEPS_ADJUST_RETURN_3M_SLHTZB`

旧代码入口: `tmp/to_whf/WorkSpace/BKT/BKT/pipeline/factors/consensus_forecast.py`

### 3.1 旧预处理链路

旧 `get_adjust_data(dt)`:

1. `dt_pre = shsz.sessions_window(dt, -62)[0]`，即含 T 的 63 个交易日窗口。
2. `dt_next = shsz.next_session_label(dt) + 09:00`。
3. SQL 读取 `rpt_earnings_adjust`:
   - `CURRENT_FORECAST_EPS is not null`
   - `PREVIOUS_FORECAST_EPS is not null`
   - `CURRENT_CREATE_DATE >= dt_pre`
   - `CURRENT_CREATE_DATE <= dt`
   - order by `STOCK_CODE, ORGAN_ID, CURRENT_CREATE_DATE, REPORT_ID, REPORT_YEAR desc, PREVIOUS_CREATE_DATE`
4. SQL 后过滤:
   - `ENTRYTIME <= dt_next`
   - `STOCK_CODE` 转 Wind 代码并过旧 `stock_change`
   - `REPORT_YEAR` 转成 `YYYY1231`

旧 `get_peps_adjust_return_3m(dt)`:

1. 从 Wind `AShareIncome` 取每只股票 `ACTUAL_ANN_DT <= dt` 的最新 `REPORT_PERIOD`。
2. 合并 GoGoal 调整明细，保留 `REPORT_YEAR > REPORT_PERIOD`。
3. `sort_values(['REPORT_ID', 'REPORT_YEAR']).drop_duplicates('REPORT_ID')`。
4. 每只股票选择报告数最多的预测年度。
5. 每只股票/机构保留最新调整记录。
6. `PCT_CHANGE = (CURRENT_FORECAST_EPS - PREVIOUS_FORECAST_EPS) / abs(PREVIOUS_FORECAST_EPS)`。
7. 去掉 `PCT_CHANGE == 0`。
8. 每只股票取中位数。

### 3.2 当前已复刻但仍未过线的证据

已枚举过窗口、是否含 T、预测年度、`eps_adjust_rate` 字段替代、`report_type` / `is_capital_different` / `eps_adjust_mark` 筛选、均值/中位数、旧 `stock_change` 等候选。

关键结果:

- 基准最优候选: 20 日 `n_raw` 17/20 通过，最低/中位相关性 `0.887426 / 0.999092`。
- 失败日集中在 `20200624`, `20200629`, `20200630`；residual 剔除 top1 后均超过 0.90。
- `eps_adjust_mark in {2,3}` 且先剔除 0 调整再取机构最新: 19/20 通过，最低/中位 `0.888965 / 0.923741`，唯一失败日 `20180626`。
- `20180626` top residual 20 只股票中，13 只 legacy 值能在当前 GoGoal raw 中找到精确同值记录，且未被同机构更晚记录覆盖。

这说明公式主体不是主要问题。更像是旧 SQL 的 `ENTRYTIME <= next_session(T) + 09:00` 改变了当天可见机构集合；当前 raw 没有 `ENTRYTIME`，只能按 `current_create_date <= T` 近似，无法复原旧可见集合。

### 3.3 缺失处理细节

必须补回:

1. `rpt_earnings_adjust.ENTRYTIME`
2. 最好同时保留 `ID/TMSTAMP/UPDATETIME`，用于重复记录审计和增量重放
3. 导出/导入去重键改为至少 `report_id, report_year, previous_create_date`，不要只用 `report_id`
4. matrix/temp 构建中显式实现 `ENTRYTIME <= next_session(T) 09:00`

不建议继续做的方向:

- 用 `np_adjust_rate` 成品字段替代 EPS 调整收益率
- 继续调 `report_type` / `eps_adjust_mark` 过滤来拟合全局相关性
- 用全截面后处理或日期偏移掩盖可见机构集合差异

## 4. `UEPERC` / `UEPERC_SLHTZB`

旧因子本身只读:

```python
/data1/zipline_root/Data/CustomData/UEPERC.pickle
```

旧 pickle 生成脚本:

```text
tmp/to_whf/WorkSpace/Dataman/Dataman/dumper/custom_dumpers/dumpers_ueperc.py
```

### 4.1 旧预处理链路

GoGoal 预测端:

1. 读取 `rpt_forecast_stk`
2. 字段: `REPORT_ID, STOCK_CODE, ORGAN_ID, REPORT_YEAR, FORECAST_NP * 10000 as NP_F, CREATE_DATE, ENTRYTIME`
3. `STOCK_CODE` 转 Wind 代码并过旧 `stock_change`
4. 后续与实际财报事件合并后过滤:
   - `CREATE_DATE >= ANALYST_START_DT`
   - `CREATE_DATE < ANN_DT`
   - `ENTRYTIME >= ANALYST_START_DT`
   - `ENTRYTIME < ANN_DT`
5. 每个实际财报事件/机构保留最新预测:
   - sort by `ID, ORGAN_ID, CREATE_DATE, ENTRYTIME, REPORT_ID`
   - drop_duplicates `['ID', 'ORGAN_ID']`, keep last
6. 每个实际财报事件对机构预测均值，得到 `NP_F_Q`

实际净利端是 Wind 混合链:

1. 正式财报 `AShareIncome`
   - `NET_PROFIT_EXCL_MIN_INT_INC`
   - `STATEMENT_TYPE in (408001000, 408005000, 408002000)`
   - `ANN_DT = nvl(ACTUAL_ANN_DT, ANN_DT)`
2. 业绩快报 `AShareProfitExpress`
   - `NET_PROFIT_EXCL_MIN_INT_INC`
   - `ACTUAL_ANN_DT` 为空时用 `ANN_DT`
3. 业绩预告 `AShareProfitNotice`
   - 优先 `S_PROFITNOTICE_NETPROFITMIN * 10000`
   - 若缺净利下限，则用 `S_PROFITNOTICE_CHANGEMIN / 100` 和去年同期正式财报推算
4. 合并正式/快报/预告后，按 `STOCK_CODE, RPT, ANN_DT, TYPE, STYPE` 排序
5. 重建:
   - 当季净利 `NP_Q`
   - 去年同期单季净利
   - 上季度公告日
   - 去年年报净利
   - `ANALYST_START_DT = max(上季度公告日, ANN_DT 前 61 个交易日)`，若当前公告日等于上季度公告日则用前 61 个交易日
6. 计算:
   - `G_F = ((NP_F - NP_Q1) - (NP_LFY - NP_Q5)) / abs(NP_LFY - NP_Q5)`
   - `NP_F_Q = G_F * abs(NP_Q_Q4) + NP_Q_Q4`
   - `UEPERC = (NP_Q - NP_F_Q) / abs(NP_F_Q)`

### 4.2 当前 AQH 候选差异

现有 `temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise` 是 GoGoal 明细 + RQ PIT 归母净利重构的 surprise temp matrix。用它直接对 smoke `n_raw` 复核:

| 因子 | 20 日最低相关性 | 中位相关性 | 低点 |
|---|---:|---:|---|
| `UEPERC` | `0.568491` | `0.999242` | `20180626` - `20180702` |
| `UEPERC_SLHTZB` | `0.001908` | `0.013462` | 多数日期近似不相关 |

这说明:

1. 无后缀 `UEPERC` 与 `_SLHTZB` 不是同一输出口径，不能互作别名。
2. RQ PIT 净利直接替换旧 Wind 混合实际值会在特定披露段出现明显偏差。
3. GoGoal 侧同样缺 `ENTRYTIME`，无法复原旧预测记录集合。

### 4.3 缺失处理细节

GoGoal 侧必须补回:

1. `rpt_forecast_stk.ENTRYTIME`
2. 保留同一 `report_id` 的多 `report_year/report_quarter` 记录
3. 构建时同时用 `CREATE_DATE` 和 `ENTRYTIME` 过滤，而不是只用 `create_date`
4. 机构维度最新预测必须按 `CREATE_DATE, ENTRYTIME, REPORT_ID` 排序

Wind 侧留到下一批展开:

- `AShareIncome` 正式财报版本与 `STATEMENT_TYPE` 选择
- `AShareProfitExpress` 快报实际公告日
- `AShareProfitNotice` 净利下限/增长率推算
- 单季净利、去年同期单季净利和 `ANALYST_START_DT` 重建

## 5. 本批可执行补数建议

优先重拉两个 GoGoal 明细 raw，保留系统字段:

| raw dataset | 源表 | 必保字段 |
|---|---|---|
| `earnings_adjust` | `rpt_earnings_adjust` | 现有 20 列 + `entrytime`, `id`, `updatetime`, `tmstamp` |
| `report` | `rpt_forecast_stk` | 现有 36 列 + `entrytime`, `id`, `updatetime`, `tmstamp` |

重拉后建议先只做两个验证，不急着改因子:

1. 对 `PEPS_ADJUST_RETURN_3M_SLHTZB` 重建 20 个 smoke 日期，严格加 `ENTRYTIME <= next_session(T) 09:00`，看失败日是否越过 0.90。
2. 对 `UEPERC` 先只验证 GoGoal 预测集合: 同一 `stock/report_period/organ` 的候选记录是否与旧 `dumpers_ueperc.py` 排序结果一致；Wind 混合实际值留下一批。

## 6. Wind 批次候选清单

下一批优先处理这些仍未迁移且主要依赖 Wind 旧财务/行情预处理的因子:

- FAST / Notice / Express: `EP_Q_FAST_SLHTZB`, `NP_Q_G_YOY_FAST_SLHTZB`, `NP_TTM_G_ZSCORE_FAST_SLHTZB`, `ROA_Q_DELTA_FAST_SLHTZB`, `ROA_Q_FAST_SLHTZB`, `ROA_Q_G_YOY_FAST_SLHTZB`, `SALE_G_YOY_FAST_SLHTZB`, `SALE_Q_G_YOY_FAST_SLHTZB`, `SUE0_NP_MIN_SLHTZB`
- 正式财报增长/质量: `EBEV_SLHTZB`, `EBITEV_SLHTZB`, `NP_EX_TTM_ACCL_SLHTZB`, `REC_TO_PAY_SLHTZB`, `ROA_Q_DELTA`, `ROA_Q_DELTA_SLHTZB`, `ROE_Q_DELTA`, `SALE_G_YOY_SLHTZB`, `SALE_Q_G_YOY_SLHTZB`
- 特殊 Wind 专表/行情: `RDExpenseDividedByGrossRevenue_SLHTZB`, `VOLUME_MOMENTUM_SLHTZB`
- `UEPERC` / `UEPERC_SLHTZB` 的 Wind 实际净利混合链也归入下一批。
