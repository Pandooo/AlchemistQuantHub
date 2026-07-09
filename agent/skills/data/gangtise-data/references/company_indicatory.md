# 公司指标调用指导（Open API · EDE）

## 简介

通过 Gangtise Open API 检索与拉取 **A 股公司指标**（EDE）。脚本：`scripts/company_indicator.py`。

- **search**：调用 `EDE/search` 检索指标元信息，**不扣积分**，结果以 **Markdown** 直接返回（不落盘）。
- **get**：按指标与证券拉取数据；日期跨度较长时走 **时序**（`time-series`），否则走 **截面**（`cross-section`）。成功返回后按 **0.05 积分 / 100 单元格**计费（不足 100 单元格按 100 计）。

## 参数

| 参数 | 必填 | 说明 |
|------|------|------|
| `-m` / `--mode` | 否 | `search`（默认）或 `get`；提供 `--indicators` 时**自动为 get**。 |
| `-k` / `--keyword` | search* | 检索关键词（须为具体指标词，如「收盘价」「成交量」）。 |
| `--indicators` | get* | 指标编码或名称关键词，逗号分隔。仅含英文字母与逗号时视为编码；否则先检索，**唯一完全匹配**则自动拉取，否则返回候选 Markdown。 |
| `--indicators-file` | get* | CSV 含 `indicator_code` 列。 |
| `--securities` | get* | 证券逗号分隔：代码或名称（仅 **A 股**）。 |
| `--securities-file` | get* | CSV 含 `security_code` 列。 |
| `-sd` / `--start-date` | 否 | get 模式开始日期 `yyyy-MM-dd`，默认近一年。 |
| `-ed` / `--end-date` | 否 | get 模式结束日期，默认今天。 |
| `-p` / `--params` | 否 | JSON 字典，见下文「参数 `-p`」；请使用指标编码与参数编码（`paramKey`）。 |

\* 各模式须满足对应必填项。

## 参数 `-p`

`-p` 传入 JSON 对象，分两类：

1. **全局参数**（根级键值）：作用于本次请求中**所有适用该参数的指标**。例如行情复权方式 `adjustmentType`、请求级 `scale`、`calendarType` 等。
2. **指标参数**（按指标编码嵌套）：仅作用于指定指标。键为指标编码（如 `qte_close`），值为该指标的参数字典。

**覆盖规则**：若某指标在嵌套中显式指定了与全局同名的参数，以嵌套值为准；其余指标仍使用全局值。

```bash
# 全局：全部指标使用后复权（adjustmentType=3）
-p '{"adjustmentType":"3"}'

# 全局 + 单指标覆盖：qte_close 不复权（1），其余指标仍用后复权（3）
-p '{"adjustmentType":"3","qte_close":{"adjustmentType":"1"}}'
```

**根级请求参数**（写入请求体顶层，非 `indicatorParamList`）：

| 参数 | 说明 | 可选值 |
|------|------|--------|
| `scale` | 量纲 | `0` 个、`3` 千、`4` 万、`6` 百万、`8` 亿、`9` 十亿 |
| `calendarType` | 日期类型（时序） | `ND` 自然日、`TD` 交易日、`WD` 工作日 |

指标专属参数（如 `adjustmentType`、`basePeriod`）请写在根级（全局）或对应指标编码下；具体以 search 结果中该指标的 **请求参数** 表为准。

> 脚本对中文键名/枚举值有容错映射，仅作冗余兜底，**文档与调用均建议使用英文编码**。

## 模式说明

**search**：`-m search` 或 `-k 关键词`（无 `--indicators` 时）。

**get**：`-m get` 或同时提供 `--indicators` 与 `--securities`。

## search 行为

- 固定检索 **最多 5 条**。
- 若存在指标**名称或编码与关键词完全一致**的命中，仅返回这些完全匹配项；否则返回全部 5 条。

## --indicators 智能解析（自动 get）

- 提供 `--indicators` 时无需 `-m get`，自动进入拉取模式。
- 参数内容**仅由英文字母与逗号**（`,`、`，`）组成时，直接作为指标编码使用，如 `qte_close,qte_vol`。
- 否则将各逗号分隔片段视为检索关键词：若某片段检索后**名称或编码完全匹配且唯一**，则解析为对应编码并继续；否则按 search 流程返回该片段的候选结果（Markdown），不拉取数据。

## get 行为

- 仅支持 **A 股**证券。
- 时序长度（日历天数）**大于** `min(指标数, 证券数)` → 使用 **时序接口**：
  - 证券数更多：单指标 × 多证券，按指标分批请求。
  - 否则：多指标 × 单证券，按证券分批请求。
- 否则使用 **截面接口**（`date` 取 `-ed`）。
- 输出 CSV 列：`date`、`security_code`、`security_name`、`indicator_code`、`indicator_name`、`value`。

## 调用示例

**检索指标（Markdown 输出）：**

```bash
python3 scripts/company_indicator.py -m search -k 成交量
```

**按名称拉取（唯一匹配时自动 get，否则返回候选）：**

```bash
python3 scripts/company_indicator.py --indicators 成交量 --securities 600519.SH -sd 2026-05-18 -ed 2026-05-22
```

**多指标 × 单证券时序（全局参数 + 单指标覆盖）：**

```bash
python3 scripts/company_indicator.py --indicators qte_high,qte_close \
  --securities 贵州茅台 \
  -sd 2026-05-18 -ed 2026-05-22 \
  -p '{"adjustmentType":"3","qte_close":{"adjustmentType":"1"}}'
```

**单指标 × 多证券时序：**

```bash
python3 scripts/company_indicator.py --indicators qte_close \
  --securities 贵州茅台,平安银行 \
  -sd 2026-05-18 -ed 2026-05-22
```

**截面（短区间）：**

```bash
python3 scripts/company_indicator.py --indicators qte_close,qte_vol \
  --securities 600519.SH,000001.SZ \
  -sd 2026-05-18 -ed 2026-05-18
```

## 返回说明

- **search**：终端直接输出 Markdown 文案，不写入 `workspace/gangtise/`。
- **get 成功**：`workspace/gangtise/company_indicator/company_indicator_*.csv`。
- **失败**：授权失败、无数据、参数错误、非 A 股全部被跳过等。
