# 行业指标 API（Open API · EDB）

## 简介

通过 Gangtise Open API 检索数据浏览器平台的**行业/产业指标**（如产量、销量、价格、景气度等），并拉取标准化时序数据。脚本 **`scripts/industry_indicator.py`**。

底层接口：

- **指标检索** `EDB/search`：按关键词模糊匹配，返回指标 ID 及名称、来源、频率、单位等元信息（**不消耗积分**）。
- **时序取数** `EDB/getData`：按指标 ID 批量获取时间序列（单次请求最多 **10** 个 ID；脚本在 `get` / `combine` 模式下会**自动分批**合并；成功返回后按 **3 积分/指标** 计费）。

## 参数

| 参数 | 必填 | 说明 |
|------|------|------|
| `-m` / `--mode` | 否 | `search`：仅检索元信息；`get`：按 ID 取时序；`combine`：检索后取数（**默认**）。 |
| `-k` / `--keyword` | 视模式 | 检索关键词（如「空调」「新能源汽车销量」）。`search` / `combine` **必填**。 |
| `-sd` / `--start-date` | 否 | 时序开始日期 `yyyy-MM-dd`。`get` / `combine` 使用；未指定时默认约为**结束日往前一年**。 |
| `-ed` / `--end-date` | 否 | 时序结束日期 `yyyy-MM-dd`。`get` / `combine` 使用；未指定时默认**今天**。 |
| `-l` / `--limit` | 否 | `search`：检索条数上限，默认 **100**，最大 **200**。`get` / `combine`：参与取数的指标数量上限（可大于 10，脚本自动分批）。 |
| `--indicator-ids` | 视模式 | 逗号分隔的指标 ID 列表。`mode=get` 时与 `--indicator-ids-file` 二选一。 |
| `--indicator-ids-file` | 视模式 | CSV 须含列 **`indicator_id`** 或 **`indicatorId`**。`mode=get` 时使用。 |

\* `mode=get` 时须至少提供 `--indicator-ids` 或 `--indicator-ids-file` 之一。

## 约束与说明

- `search` 模式不使用 `-sd` / `-ed`（仅检索元信息，不拉时序）。
- `combine` 会先用 `-l` 检索（接口侧上限 200 条），再对前 `-l` 条命中结果取时序；列名优先使用**指标名称**。
- `get` 模式无检索元信息时，CSV 列名多为**指标 ID**；可按 `search` 结果中的 ID 再调用 `get`。
- 时序结果按**频率**拆分为多个 CSV（如 `industry_indicator_weekly_*.csv`、`industry_indicator_monthly_*.csv`）；频率为中文时映射为 `daily` / `weekly` / `monthly` / `quarterly` / `halfyearly` / `yearly` 等模块名。
- 与 skills-backend / data-client 版行业指标接口不同，本脚本直接对接 **Open API EDB**，列名与落盘规则以本脚本为准。

## 调用示例

```bash
# 仅检索指标元信息
python3 scripts/industry_indicator.py -m search -k 空调 -l 50
```

```bash
# 检索并拉取时序
python3 scripts/industry_indicator.py -k 新能源汽车销量 -sd 2025-01-01 -ed 2026-05-18 -l 20
```

```bash
# 按已知指标 ID 取数
python3 scripts/industry_indicator.py -m get \
  --indicator-ids S14001618,S14001620 \
  -sd 2010-01-01 -ed 2015-01-01
```

```bash
python3 scripts/industry_indicator.py -m get --indicator-ids-file ./indicator_ids.csv -l 30
```

## 返回说明

- **成功（search）**：在 `workspace/gangtise/industry_indicator/` 下生成 **`industry_indicator_search_*.csv`**，含指标元信息列表。
- **成功（get / combine）**：同目录下按频率生成 **`industry_indicator_{frequency}_*.csv`**，首列为 `date`，其余列为各指标名称（或 ID）。
- **失败**：如未配置授权、关键词无命中、指标 ID 无效、时序无数据、部分批次请求失败等；文案中会说明原因，部分成功时可能附带批次警告。

## 返回数据示例（CSV 列）

**检索结果（search）**

| indicator_id | indicator_name | data_source | frequency | unit |
|--------------|----------------|-------------|-----------|------|
| S14001618 | 销量:空调:海尔:线上:当周值:产业在线 | 产业在线 | 周 | 台 |

**时序数据（get / combine）**

| date | 销量:空调:海尔:线上:当周值:产业在线 | 销量:空调:奥克斯:线上:当周值:产业在线 | … |
|------|--------------------------------------|----------------------------------------|---|
| 2015-01-31 | 447184.41 | 576413.11 | … |
| 2015-02-28 | 454439.68 | 461299.93 | … |

（不同频率分别落盘；具体列名以检索命中或传入的指标 ID 为准。）
