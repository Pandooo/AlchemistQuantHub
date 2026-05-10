# 定期公告历史序列数据获取方法论

> 适用场景: 基金重仓、基金财务、股票财务等定期公告历史序列数据
> 验证日期: 2026-04-01
> 核心洞察: 这类数据是 OOTV 结构，需要多步配合获取

## 金融数据的三种结构类型

| 类型 | 主键结构 | 典型场景 | iFinD 获取方式 |
|------|---------|---------|---------------|
| **OV** | 代码 → 值 | 基本信息表 | THS_BD，codes + indipara |
| **OTV** | 代码 + 日期 → 值 | 收盘价、一般财务数据 | THS_DS / THS_HQ，简单时序 |
| **OOTV** | 父代码 + 子代码 + 日期 → 值 | **基金持仓**等 | THS_DS，**子代码抽象为 indiparams 参数** |

OOTV 是最复杂的类型：iFinD 将子代码维度（如第几名重仓）编码为指标参数，需要对不同参数值多次调用。

> **注意**: 本方法论中的 OOTV 路径仅适用于**基金重仓**等通过日期序列获取的数据。
> **指数权重/板块成份**虽然也是 OOTV 结构，但获取方式完全不同——通过专题报表 `data_pool` 的板块进出记录/指数进出记录获取，详见 [indicators_topic_report.md](indicators_topic_report.md)。

## 获取流程（5 步）

### Step 0: 选择样例标的

使用熟悉的标的作为探索参考，便于验证数据正确性：

| 资产类型 | 推荐样例 | 代码 |
|---------|---------|------|
| 股票型基金 | 南方君信 | 005741.OF |
| A股股票 | 贵州茅台 | 600519.SH |
| 其他类型 | AskUserQuestion 询问用户偏好 | - |

### Step 1: 获取公告日期序列

**判断数据是否来自财报**: 基金重仓、基金财务、股票财务等 → 是

**导航**: 日期序列 `#/DateSeries` → 选择资产类型（基金理财/股票）

**关键操作**:
1. 选择标的（如 005741.OF）
2. 指标选择 → **财务报表** → 获取:
   - `ths_middle_annual_report_dd_fund` — 中、年报披露日期
   - `ths_quarterly_report_dd_fund` — 季度报告披露日期
3. **参数设置** → 非交易间隔处理 → 选择 **[空值]**（`Fill: Blank`）

> **为什么选空值**: 非交易日和非报告日填 null，方便后续过滤，只保留有数据的行。

### Step 2: 选择目标数据指标

在同一个日期序列查询中，添加业务指标。

**基金重仓示例**:
- 指标选择 → 投资组合 → 持股明细 → 选择重仓股相关指标
- 每个指标自带排名参数（`indiparams` 第 2 个元素 = 排名）

### Step 3: 清洗时间序列

API 返回的时间序列覆盖全部交易日（如 243 天），但绝大部分为 null。

**清洗规则**:
1. **去空值**: 过滤掉所有业务指标全为 null 的行
2. **保留财报截止日**: 仅保留 time 为财报截止日期的数据

**重要**: 同一个截止日（如 12-31）可能对应两个报告:
- 年报/中报 → `ths_middle_annual_report_dd_fund` 有值（实际公告日更晚，如 03-31）
- 四季报 → `ths_quarterly_report_dd_fund` 有值（实际公告日更早，如 01-22）
- 但两者在时间序列中的 time 列都是 **12-31**

### Step 4: 调整参数获取多排名（OOTV 核心）

**问题**: `indiparams: ["", "1"]` 只获取第 1 名重仓，要获取 Top-10 需要分别请求 rank=1..10。

**参数格式**: `{"indicator": "ths_top_held_stock_code_fund", "indiparams": ["", "{rank}"]}`

**浏览器操作**: 鼠标移到"已选"面板的"参数"列 → 显示齿轮按钮 → 点击调整排名值

**API 批量策略**:
```python
# 方案 A: 每个 rank 一次调用（简单但调用次数多）
for rank in range(1, 11):
    payload['indipara'] = [
        {'indicator': 'ths_top_held_stock_code_fund', 'indiparams': ['', str(rank)]},
        {'indicator': 'ths_top_held_stock_name_fund', 'indiparams': ['', str(rank)]},
        ...
    ]

# 方案 B: 一次调用包含所有 rank（指标数 × rank数 可能超限）
# 需注意 THS_DS 的行数限制
```

### Step 5: 完成探索，提取指令

确认数据样本正确后，记录完整的 API 请求参数，沉淀到 references。

## 已验证的基金重仓指标

### 公告日期指标（无参数）

| 指标 | 简称 | indiparams |
|------|------|-----------|
| ths_middle_annual_report_dd_fund | 中、年报披露日期 | `["",""]` |
| ths_quarterly_report_dd_fund | 季度报告披露日期 | `["",""]` |

### 重仓股指标（参数=排名）

| 指标 | 简称 | indiparams |
|------|------|-----------|
| ths_top_held_stock_code_fund | 重仓股代码 | `["","{rank}"]` |
| ths_top_held_stock_name_fund | 重仓股名称 | `["","{rank}"]` |
| ths_top_held_num_fund | 持股数量 | `["","{rank}"]` |
| ths_top_stock_mv_ratio_fund | 市值占股票投资比 | `["","{rank}"]` |
| ths_top_stock_mv_to_fnv_fund | 市值占基金净值比 | `["","{rank}"]` |

### 重仓基金指标（参数=排名）

| 指标 | 简称 | indiparams |
|------|------|-----------|
| ths_top_fund_code_fund | 重仓基金代码 | `["","{rank}"]` |
| ths_top_fund_holding_num_fund | 重仓基金持仓数量 | `["","{rank}"]` |
| ths_top_fund_holding_to_fimv_fund | 占基金投资市值比 | `["","{rank}"]` |
| ths_top_fund_holding_to_fanv_fund | 占基金资产净值比 | `["","{rank}"]` |

### 重仓债券指标（参数=排名）

| 指标 | 简称 | indiparams |
|------|------|-----------|
| ths_top_bond_code_fund | 重仓债券代码 | `["","{rank}"]` |
| ths_top_bond_held_num_fund | 重仓债券持仓数量 | `["","{rank}"]` |
| ths_top_bond_mv_to_ftv_fund | 市值占基金总值比 | `["","{rank}"]` |
| ths_top_bond_mv_to_stock_invest_mv_fund | 市值占... | `["","{rank}"]` |

## API 调用示例

```json
{
  "codes": "005741.OF",
  "functionpara": {"Fill": "Blank"},
  "startdate": "2025-04-01",
  "enddate": "2026-04-01",
  "indipara": [
    {"indicator": "ths_middle_annual_report_dd_fund", "indiparams": ["",""]},
    {"indicator": "ths_quarterly_report_dd_fund", "indiparams": ["",""]},
    {"indicator": "ths_top_held_stock_code_fund", "indiparams": ["","1"]},
    {"indicator": "ths_top_held_stock_name_fund", "indiparams": ["","1"]},
    {"indicator": "ths_top_held_num_fund", "indiparams": ["","1"]},
    {"indicator": "ths_top_stock_mv_ratio_fund", "indiparams": ["","1"]},
    {"indicator": "ths_top_stock_mv_to_fnv_fund", "indiparams": ["","1"]}
  ]
}
```

**端点**: POST `/date_sequence`（不是 `/basic_data_service`！）

## 数据样本验证结果

005741.OF（南方君信混合A）2025-04-01 ~ 2026-04-01:
- 243 个交易日中仅 3 行有值
- 2025-06-30: 中报披露20250830, 季报20250721, 重仓#1=工商银行(601398) 599,400股 2.48%
- 2025-09-30: 季报披露20251028, 重仓#1=阿里巴巴-W(09988) 34,400股 1.63%
- 2025-12-31: 年报披露20260331, 四季报20260122, 重仓#1=紫金矿业(02899) 190,000股 1.25%

## Pipeline 构建考量

### 额度消耗估算
- 每只基金 × 每个rank × (年交易日数 ~243) = 额度行数
- Top-10 重仓股: 5个指标 × 10个rank × 243天 = 12,150 行/基金/年
- 加上日期指标: 2 × 243 = 486 行
- **每只基金每年约 12,636 行**
- 股票型+偏股混合型基金约 15,000 只 → **需分批分年执行**

### 数据清洗
- 过滤 null 行后每只基金每年仅 3-4 行有效数据
- 最终 OOTV 展开为: fund_code + end_date + rank → 每只基金每期 10 行
