# gild_cn_eq_stock_fininfo_wind — gild 财务数据的 wind schema 视图 (衍生管道)

## 快速使用

```python
import pandas as pd

# 读取 wind schema 下的 BS MRQ
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo_wind/bs/MRQ/2024.parquet')
# 列名已是 wind 风格: tot_assets, tot_liab, monetary_cap 等
# 元数据保留 gild: secucode, enddate, infopubldate, bulletintype, ifmerged

# PIT 过滤: 只取 signal_date 前已发布的最新版本
signal_date = pd.Timestamp('2024-06-30')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 管道运行

```bash
# 全部数据集增量更新
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_fininfo_wind.cli run

# 按报表并行 (推荐)
.venv/bin/python3 -m ...cli run -s bs &   # BS 最快
.venv/bin/python3 -m ...cli run -s is &   # IS 最慢
.venv/bin/python3 -m ...cli run -s cf &

# 指定数据集
.venv/bin/python3 -m ...cli run -d fininfo_wind_is_ttm -y 2024

# 查看缓存状态
.venv/bin/python3 -m ...cli status
```

## 管道拓扑

```
gild MRQ (原始字段)
    └─[RENAME_FROM_GILD_MRQ]─→ wind MRQ (wind 字段 + DERIVED)
                                  ├─[Q_from_MRQ]──→ Q ─[YOY]─→ Q_YOY
                                  ├─[TTM_from_MRQ]→ TTM ─[YOY]─→ TTM_YOY
                                  └─[YOY from MRQ]──────────→ MRQ_YOY
```

**数据集清单**（14 个）:

| statement | MRQ | Q | TTM | Q_YOY | TTM_YOY | MRQ_YOY |
|-----------|-----|---|-----|-------|---------|---------|
| bs        | ✓   | — | —   | —     | —       | ✓       |
| is        | ✓   | ✓ | ✓   | ✓     | ✓       | ✓       |
| cf        | ✓   | ✓ | ✓   | ✓     | ✓       | ✓       |

## 主键与事件类型

**业务主键**: `(secucode, enddate, infopubldate)` — 完整保留所有财务事件版本

**bulletintype 分布** (2015-2025 BS):
- 20 正式报告: 78.6%
- 10 预报/草案: 19.6%
- 70 修正公告: 1.8%
- 30 比较式财务报表: <0.1%

## 动机



## 动机

业内策略和研报普遍使用 **wind 财务字段**（如 `TOT_OPER_REV`, `NP_PARENT`, `NET_CASH_FLOWS_OPER_ACT`），但 wind 的财务清洗逻辑**过度**——将修正财报直接合入历史版本，丢失 PIT 留痕。

本管道的目标：**用 gild 的完整 PIT 数据（保留 infopubldate 多版本）输出 wind 字段名**，实现：
- 数据源语义：gild 原始（含修正留痕）
- 字段命名：wind schema（策略代码无需改动）

## 映射覆盖度

| 报表 | wind 字段总数 | 直接重命名 | 公式计算 | 待补录 | gild 不提供 | wind 特有 | META |
|------|--------|---------|--------|--------|----------|----------|------|
| BS   | 190    | **141** | 0      | 0      | 12       | 25       | 12   |
| IS   | 112    | **64**  | 3      | 16     | 5        | 13       | 11   |
| CF   | 124    | **88**  | 1      | 0      | 3        | 21       | 11   |

## 对齐验证 (v1.1-verified)

**样本**：全 A 股 **2021-2025 年** 5 年所有报告期 (约 92000 行合并样本)
**主键对齐**：
- gild: `ifmerged=1` + 每 `(secucode, enddate)` 取最新 `infopubldate`
- wind: `statement_type=408001000` (合并本期) + 每 `(wind_code, report_period)` 取最新 `ann_dt`

**容差**: 相对误差 <1% 或 绝对误差 <10 元

**一致率定义**（v1.1 修正，避免数据覆盖度污染）:
```
consistency = n_ok / n_compared
其中 n_compared = 两边同时有值的样本数
```
> v1.0 曾错误地将"一侧有值一侧 NaN"算作不符，导致 FIX_ASSETS 等字段被低估。v1.1 分离"映射正确性"和"覆盖度差异"两个指标。

**结果**:

| 报表 | 合并行数 | 平均一致率 | ≥99% | 95-99% | <95% |
|------|--------|---------|----------|--------|------|
| BS   | 91,817 | **99.93%** | 125      | 3      | **0** |
| IS   | 92,035 | **99.74%** | 55       | 7      | **0** |
| CF   | 91,967 | **99.67%** | 78       | 3      | **1** |

**CF 剩余 1 个 <95% 字段**（非映射错误）：
- `S_DISMANTLE_CAPITAL_ADD_NET (拆出资金净增加额)` → `netlendcapital` : 85.68%  
  映射语义直接对应，但银行业务数据口径在 gild/wind 两源间有差异（wind 可能包含"向其他金融机构拆出"等子项，gild 不含）。

**95-99% 区间字段**（边际，属数据细节差异）：
- 数据覆盖度差异（某些银行/保险特殊字段两源填充口径不同）
- 银行股特殊科目符号差异（如 000001.SZ 信用减值损失）
- 保险公司单家数据异常（如 601319.SH 中国平安某些分保项目符号反）

## 关键映射决策（非平凡）

### 1. gild "其中:xxx" 字段直接映射（HIGH_INCL）
gild 字典里很多字段以 `其中:xxx` 命名（多行业适配），但一般企业（`enterprisetype=99`）实际填充率 99%。 → 直接映射到 wind 总项。例: `其中:应收账款 → ACCT_RCV`。

### 2. wind `XXX_TOT` 是合并合计 vs 单项
wind 同时有 `OTH_RCV (其他应收款)` 和 `OTH_RCV_TOT (其他应收款(合计))`。合并报表场景下 wind 合计值填在 `_TOT` 字段，单项字段为空。分别映射：
- `OTH_RCV_TOT → otherreceivableed` (gild 合计字段)
- `OTH_RCV → otherreceivable` (gild "其中" 单项字段)

### 3. IS 营业总成本新准则口径
wind `TOT_OPER_COST` 是**含减值损失**的营业总成本（新准则）。gild 有三个版本：`totaloperatingcost`(原始) / `totalocinimpairloss`(含减值) / `totalocnoinimpairloss`(不含减值)。wind 用**含减值版** → 映射到 `totalocinimpairloss` (一致率 99.79%)。

### 4. 符号翻转字段
gild `interestincomefin` 存的是"财务费用中利息收入的负贡献"（负值），wind `FIN_EXP_INT_INC` 存正值。→ 归入 DERIVED, formula=`-interestincomefin`。

### 5. 衍生字段（DERIVED）
gild 主表不直接提供，需在管道里计算：
- `EBIT` = 利润总额 + 财务费用
- `EBITDA` = EBIT + 折旧摊销 (需 join CF 表)
- `FREE_CASH_FLOW` = 经营现金流净额 − 购建固定无形资产现金支出
- `FIN_EXP_INT_INC` = −interestincomefin

### 6. 旧准则利润分配项（TODO_EQUITY_CHANGE，16 项）
wind IS 上的 `UNDISTRIBUTED_PROFIT 年初未分配利润` / `WITHDR_LEGALSURPLUS 提取法定盈余公积` 等 16 项是**老准则利润分配表**内容，新准则已迁至权益变动表。gild IS 不提供，需从 `LC_EquityChange` 或类似表补录（下一版管道）。

## 文件

- [`mapping.yaml`](mapping.yaml) — 完整映射配置 (v1.0-verified, 人工校准后冻结)
- [`align_diff.py`](align_diff.py) — 数值级对齐验证脚本 (数据更新/字段变更后重跑)
- `../../../logs/align_reports/` — 详细对齐报告

### 模块代码

| 文件 | 职责 |
|------|------|
| `transformer.py` | 核心管道: gild MRQ → wind 字段 RENAME + DERIVED → Q / TTM / YOY 派生 (替代标准 recognizer/structurer 角色) |
| `storage.py` | 写 `.cache/gild/cn_eq_stock_fininfo_wind/{stmt}/{freq}/{year}.parquet` |
| `gen_field_types.py` | 一次性脚本: 从 `mapping.yaml` + 原 `field_types.yaml` 生成 `wind_field_types.yaml` |
| `cli.py` / `pipeline.py` | 标准入口 ; 本管道为衍生型, 不含 fetcher (上游已落库) |

## 使用约束

- **策略/因子代码**：应调用本管道产出，不直接读 `.cache/wind/cn_eq_stock_fininfo/`（wind 缺 PIT 留痕）
- **银行股**：部分字段（如 `CREDIT_IMPAIRMENT_LOSS`）gild 和 wind 可能符号相反，属数据源差异，使用前确认语义
- **旧准则利润分配项（16 项）**：v1.0 输出 NaN，待 v1.1 补录
