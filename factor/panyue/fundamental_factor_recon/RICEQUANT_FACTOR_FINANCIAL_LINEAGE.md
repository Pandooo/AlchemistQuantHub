# RiceQuant cn_cs_factor_financial_1d 替换血缘审计

## 1. 审计目标

针对 `fundamental_factor_recon` 中仍依赖 GILD 且当前 RiceQuant matrix 不完整的字段, 检查米筐 `cn_cs_factor_financial_1d` / `cn_cs_factor` 因子库全集中是否存在可补字段, 并给出可落地的数据血缘。

本报告只做数据血缘审计, 不改变 SPEC / factor.py / raw 配置 / matrix 产物。

## 2. 证据源

| 证据 | 状态 |
|---|---|
| `.data/raw/ricequant/cn_cs_factor/FIELD_INDEX.md` | 2026-06-02 扫描自 `rqdatac.get_all_factor_names()`, live 因子名 13,482 个, 当前 raw 已落地唯一因子 47 个 |
| `.data/raw/ricequant/cn_cs_factor_financial_1d/README.md` | 当前 curated subset 为 19 个日频财务衍生因子 |
| `data/pipeline/sources/ricequant/config.yaml` | `cn_cs_factor_financial_1d` 已注册为 `get_factor`, 但字段列表不含本报告候选缺口字段 |
| `data/pipeline/sources/ricequant/cli.py status cn_cs_factor_financial_1d --schema` | 本地 raw 存在 22 个年度文件, 2005-2026, 15,078,527 行, 每年 21 列 (`secu_code/date + 19 fields`) |
| `.data/matrix/CATALOG.md` + `.data/matrix/*.md` | 当前没有 `cn_cs_factor_financial_1d` 对应 matrix; 也没有下表候选字段 matrix |

`cn_cs_factor/FIELD_INDEX.md` 中 `当前 raw 数据集` 为空表示: 米筐因子库中存在该因子名, 但 AQH 当前 raw curated subset 尚未落地。

## 3. 候选替换字段

| SPEC 变量 | 当前 GILD / RQ 缺口 | 米筐因子库候选 | 当前本地状态 | 建议 matrix 名 | 判断 |
|---|---|---|---|---|---|
| `Quart_E` 单季归母净利润 | 现有 `ricequant_cn_eq_stock_fin_is_q_np_parent` 为累计值, 单季需 calc 内处理 | `net_profit_parent_company_mrq_0` | 因子库有, raw 未落地, matrix 未建 | `ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0` | 可作为更干净的日频预计算替代候选, 需与 GILD 单季值抽样对账 |
| `TTM_E` TTM 归母净利润 | 现有 RQ ALL/TTM matrix 已可用 | `net_profit_parent_company_ttm_0` / `np_parent_company_ownersTTM` | 因子库有, raw 未落地; 但已有 ALL/TTM matrix | `ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0` | 非必要; 若想统一走日频 factor library 可补 |
| `Quart_S` 单季营业收入 | 当前只有 `ricequant_cn_eq_stock_fin_is_ttm_operating_revenue`, 无单季营收 matrix | `operating_revenue_mrq_0` | 因子库有, raw 未落地, matrix 未建 | `ricequant_cn_eq_stock_financial_1d_operating_revenue_mrq_0` | 推荐候选; 比 `operating_revenueTTM` 更贴近单季 |
| `Quart_CFOA` 单季经营现金流净额 | 当前 `ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating` 为 ALL/PIT, 非清晰单季 matrix | `cash_flow_from_operating_activities_mrq_0` | 因子库有, raw 未落地, matrix 未建 | `ricequant_cn_eq_stock_financial_1d_cash_flow_from_operating_activities_mrq_0` | 推荐候选 |
| `Cash_equal` 现金及等价物 | RQ raw `bs/ALL.cash_equivalent` 有, 但 matrix 未建 | `cash_equivalent_mrq_0` | 因子库有, raw 未落地, matrix 未建 | `ricequant_cn_eq_stock_financial_1d_cash_equivalent_mrq_0` | 推荐候选 |
| `TTM_div` TTM 分红总额 | RQ raw `cn_cs_dividend_amount.amount` 有, 但 rolling 12M amount matrix 未建 | `dividend_amount_ttm0` | 因子库有, raw 未落地, matrix 未建 | `ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0` | 推荐候选; 注意区别于已落地 `dividend_yield_ttm` 比率 |

## 4. 不建议作为等价替代的字段

| 字段 | 原因 |
|---|---|
| `dividend_yield_ttm` | 已落地在 `cn_cs_factor_valuation_1d`, 但它是股息率百分比, 不是 TTM 现金分红总额; 与 `slog(TTM_div) ~ slog(MV)` 公式不等价 |
| `operating_revenueTTM` / `operating_revenue_ttm_0` | TTM 营收, 不是单季营收 |
| `cash_equivalent_per_share_*` | 每股现金, 不是现金及等价物总额 |
| `dividend_ttm` | 因子名语义不如 `dividend_amount_ttm0` 明确, 不作为首选 |

## 5. 完整数据血缘方案

### 5.1 Raw 层补齐

在 `data/pipeline/sources/ricequant/config.yaml` 的 `cn_cs_factor_financial_1d.fields` 中追加候选字段:

```yaml
      - net_profit_parent_company_mrq_0
      - net_profit_parent_company_ttm_0
      - operating_revenue_mrq_0
      - cash_flow_from_operating_activities_mrq_0
      - cash_equivalent_mrq_0
      - dividend_amount_ttm0
```

字段补齐后, 通过 canonical RiceQuant pipeline 重新落地该 raw:

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run cn_cs_factor_financial_1d --force --replace
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py status cn_cs_factor_financial_1d --schema
.venv/bin/python3 data/pipeline/sources/ricequant/cli.py verify
```

字段扩展会改变 parquet schema, 因此需要 `--replace` 重建年度分区, 不能只做普通 update。

### 5.2 Raw 文档/索引

raw 落地后需同步更新:

| 文件 | 应记录内容 |
|---|---|
| `.data/raw/ricequant/cn_cs_factor_financial_1d/README.md` | 新增字段定义, 数据概况, 已知限制 |
| `.data/raw/ricequant/FIELD_INDEX.md` | `cn_cs_factor_financial_1d` 小节加入新增字段 |
| `.data/raw/ricequant/cn_cs_factor/FIELD_INDEX.md` | 新增字段的 `当前 raw 数据集` 从空更新为 `cn_cs_factor_financial_1d` |

### 5.3 Matrix 层

raw 已全量落地后, 用 `matrix-build` 从 `cn_cs_factor_financial_1d` 全量 raw 构建 OTV matrix。该 raw 是日频预计算因子, `ann_date == biz_date == date`。

建议 matrix 血缘模板:

| 项 | 内容 |
|---|---|
| matrix_source | `ricequant.cn_cs_factor_financial_1d - <field>` |
| raw_path | `.data/raw/ricequant/cn_cs_factor_financial_1d/` |
| raw_fields | `secu_code, date, <field>` |
| transform_desc | `OTV pivot from cn_cs_factor_financial_1d.<field>, ann=biz=date, columns=secu_code` |
| scope | `A 股全市场` |
| frequency | `1d` |
| known_limitations | `字段由米筐 get_factor 日频预计算, PIT 口径以米筐实现为准; 与 ALL 财务表自建单季/TTM 口径需抽样对账` |

目标 matrix:

```text
ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0
ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0
ricequant_cn_eq_stock_financial_1d_operating_revenue_mrq_0
ricequant_cn_eq_stock_financial_1d_cash_flow_from_operating_activities_mrq_0
ricequant_cn_eq_stock_financial_1d_cash_equivalent_mrq_0
ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0
```

### 5.4 Factor 侧替换验证

在进入正式替换前, 需先做两个校验:

1. **源字段对账**: 抽样比较 GILD 当前 matrix 与 RQ factor-financial matrix 在共同日期/股票上的值分布、单位、缺失率。
2. **因子消融轮**: 开新 round, 只改数据源, 固定公式、后处理和 r13 复权评价域, 比较 IC/ICIR/多头 NAV 与原 GILD 轮。

## 6. 审计结论

米筐 `cn_cs_factor_financial_1d` 确实存在多个与当前缺口直接相关、但尚未落地到本地 raw 的候选字段。最值得补齐的是:

```text
operating_revenue_mrq_0
cash_flow_from_operating_activities_mrq_0
cash_equivalent_mrq_0
dividend_amount_ttm0
```

可选补齐:

```text
net_profit_parent_company_mrq_0
net_profit_parent_company_ttm_0
```

这些字段可形成完整血缘: `rqdatac.get_all_factor_names()` 确认字段 → `config.yaml` 注册 → `cli.py run --force --replace` raw 落地 → raw README/FIELD_INDEX 更新 → `matrix-build` OTV matrix → factor 新 round 消融验证。
