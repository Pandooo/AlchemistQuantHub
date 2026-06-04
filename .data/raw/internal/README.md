---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: 数据源目录索引, 不代表单个 raw dataset。
---
# internal — 内部计算产出

> 导航: [[MOC|← 数据总览]]

内部计算产出数据，来源于已归档策略的计算结果。与外部数据源 (tushare/ifind/gild) 不同，internal 数据由平台自身生成。

## Matrix 转换状态

- raw 结构标签: `source_index`
- 转换状态: `not_direct_dataset`
- 说明: 数据源目录索引, 不代表单个 raw dataset。

## ⚠️ Barra 风险模型选型（重要）

本目录下两个 `cn_eq_barra_cne6*` 均为**内部复现的 CNE6 风险模型**（非 Barra 官方产品）。与官方 Barra CNE5 存在方法论差异与特质风险量纲偏差。

**其他 agent 使用 Barra 因子的优先级**:

| 优先级 | 路径 | 场景 |
|---|---|---|
| 🥇 **首选** | `.cache/mkt/cn_eq_barra_cne5/rsk/` | 标准 Barra 风险调整 / 中性化 / 组合风险 / srisk 绝对量级 |
| 🥈 次选 | `.cache/internal/cn_eq_barra_cne6/`（国君版）| 2019 新中信 33 行业 factor_returns / 单截面 Spearman 高对齐（Size 0.999 等）|
| 🥈 次选 | `.cache/internal/cn_eq_barra_cne6_jianghai/`（江海版）| R²_UC 解释度更高 / IPO 新股 Day-0 覆盖 / 19 二级 + 8 一级清晰分层 |

**局限提示**（CNE6 复现版共有）:
- 特质风险绝对量级偏大（2024 max ~250% vs CNE5 官方 72.7%），winsorize + VRA 未完全对齐
- 仅适用于"排序 / 中性化"，不建议用于"绝对风险预算 / VaR"
- Growth 前期相关性低（2015/2020 一致预期数据覆盖不足）

历史三方对比报告: scripts/CNE5_GJ_JH_THREE_WAY.md (已归档, 待重建)

后续研究方向: 特质风险差异大概率源于**券商 CNE6 因子体系解释度不足**（相对 CNE5 的 10 因子，新增的 Sentiment / 细分 Quality 因子未能充分吸收特质部分）。待后续研究具体因子增强。

---

## 数据集

| 数据集 | 复现来源 | 频率 | 覆盖 | 详细 README |
|--------|---------|------|------|-----------|
| [[raw/internal/cn_eq_barra_cne6/README|cn_eq_barra_cne6]] | 国君《Barra 模型实操手册》v1.7 | 日 | 2005~ | [[raw/internal/cn_eq_barra_cne6/README|README]] |
| [[raw/internal/cn_eq_barra_cne6_jianghai/README|cn_eq_barra_cne6_jianghai]] | 江海《多因子系列之二·CNE6 构建》v3 | 日 | 2005~ | [[raw/internal/cn_eq_barra_cne6_jianghai/README|README]] |

两者共通产出: 20 (国君) / 19 (江海) 风格因子暴露 + 因子收益 + 残差 + 协方差 + 特质风险 + R²_UC.

## 管线

```bash
# 国君版
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6.cli run
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6.cli status

# 江海版（支持 -f FACTOR 单因子粒度重算）
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run -f Growth --force
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli status
```
