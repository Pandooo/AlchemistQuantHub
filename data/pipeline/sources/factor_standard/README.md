# factor_standard 运维管线

> **定位**: 标准因子的运维入口. 与 `ricequant/` / `gild/` 等数据源 pipeline **责任相似但内容不同** — 数据源 pipeline 接入外部 raw, 本 pipeline 跑 quant_core.factor.FactorRunner 落 cache 第三层.

## 责任划分

| 模块 | 职责 | 何时调用 |
|---|---|---|
| `agent/skills/factor/standard/` (skill) | 写入当前标准包结构 `factor.py + MANIFEST.json`, 重建 catalog 并派生 registry | 用户跑 `/auto-factor-replicate:standard` |
| **`data/pipeline/sources/factor_standard/`** (本模块) | 读 registry → 跑 FactorRunner → 落 cache 第三层 (`{paths.cache.factor}/{style}/{factor_name}/`) | standardize.py 自动调; 后续 cli 手动 / gateway cron 触发 |

## 触发链 (M2 当前态)

```
用户跑 /auto-factor-replicate:standard
  ↓
standardize.py
  ↓ Step N: build_catalog.py
        ↓ 扫 MANIFEST + factor.py → 重建 factor/standard/catalog.yaml
  ↓ Step N+1: rebuild_pipeline_registry.py
        ↓ 从 catalog 派生 registry.yaml
  ↓ Step N+2: FactorStandardPipeline.init_factor(factor_code)
        ↓ 读 registry.yaml + standard_path/factor.py
        ↓ FactorRunner.run(start, end) — 跑因子值
        ↓ 落 .data/cache/factor/{style}/{factor_name}/{score,ic,groups}.parquet + meta.md + _registry.json
  ↓ Step N+3: verify_standard.py 契约校验 (含 cache + catalog 检查)
```

## 触发链 (M3+ 目标态, gateway 接入后)

```
gateway hook on registry.yaml 变化
  ↓ → FactorStandardPipeline.init_factor (自动初始化)

gateway cron 每日 matrix 更新后 (e.g. 21:00)
  ↓ → FactorStandardPipeline.update_all (增量更新所有 incremental_ready=true)
  ↓ → /auto-data:align 补齐数据上下游文档
```

## CLI 用法

```bash
# 列出 registry 全部因子
python -m data.pipeline.sources.factor_standard.cli list

# 初始化单因子 cache (完整区间, 跑 FactorRunner)
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS --start 2011-12-01 --end 2018-09-30
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS --force  # cache 已存在时覆盖

# 增量更新单因子 (cache 最新日期 → matrix 最新 enddate)
python -m data.pipeline.sources.factor_standard.cli update ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli repair-registry ANALYST_FORECAST_BIAS_TS

# 批量增量更新全部
python -m data.pipeline.sources.factor_standard.cli update-all
python -m data.pipeline.sources.factor_standard.cli update-all -j 4  # 拓扑分层, 同层并行

# 查看调度计划 / 标准化状态投影
python -m data.pipeline.sources.factor_standard.cli plan ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli plan-model RNN_DAY_UNI --write
python -m data.pipeline.sources.factor_standard.cli plan-all
python -m data.pipeline.sources.factor_standard.cli state ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli state-summary

# 反查 matrix 更新影响哪些因子 (含下游 factor 传递)
python -m data.pipeline.sources.factor_standard.cli affected-by-matrix gild_cn_eq_stock_quote_1d_close_price

# 看 cache 状态 (行数 / 日期 / 大小)
python -m data.pipeline.sources.factor_standard.cli status
python -m data.pipeline.sources.factor_standard.cli status ANALYST_FORECAST_BIAS
```

## 产物清单 (cache 第三层结构)

每个标准因子在 `{paths.cache.factor}/{style}/{factor_name}/` 下产生; `paths.cache.factor` 由 `config/settings.yaml` 提供, registry 不保存 cache_dir:

| 文件 | 内容 | 写入方 |
|---|---|---|
| `score.parquet` | factor_values (date × symbol) | pipeline.init_factor() |
| `ic.parquet` | IC 时序 (默认 h=21d) | 同上 |
| `groups.parquet` | 分组净值 (默认 h=21d, n_groups=10) | 同上 |
| `meta.md` | lineage (factor_code / standard_path / dependencies / shape / coverage / 增量边界说明) | 同上 |
| `_registry.json` | cache 边界 (init_start/init_end/last_date/factors_results/updated_at) | 同上 |

**多 Factor 类模式** (一 factor.py 含多个 Factor 类): 派生 cache 目录下分子目录 (一类一目录), 每子目录含上述文件; cache 顶层只放 `_registry.json` 汇总。

## 与 standard skill 的接口

standardize.py Step 流程中调用本 pipeline:

```python
# standardize.py 内
from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline

pipeline = FactorStandardPipeline()
# Step N: 重建 catalog
# Step N+1: 从 catalog 派生 registry
# Step N+2: 落 cache 第三层
init_result = pipeline.init_factor(factor_code, force=True)
```

verify_standard.py 校验中:
- 检查 `{paths.cache.factor}/{style}/{factor_name}/` 存在 + 含必备 cache 产物
- 检查 `factor/standard/catalog.yaml` 含本因子 entry

## M2 限制 (待 M3+ gateway 完成)

- ✅ M2 已实现: init_factor / update_factor / update_all / status / state / state-summary / plan / plan-all / affected-by-matrix (手动 CLI / standardize.py 自动调)
- ✅ 模型类因子已实现: model_update_policy → ModelUpdatePlanner → requires_training/blocked/ready_to_infer 状态投影; 缺年度 checkpoint 时只写训练计划, 不静默训练
- ❌ M3+ 待补:
  - gateway hook (registry.yaml 变化 → 自动 init)
  - gateway cron (每日 matrix 更新后 → 自动 update_all)
  - /auto-data:align 补齐文档钩子

注意: 当前 update_factor 已按依赖覆盖水位 (matrix 字段 + 上游 factor cache) 规划 end date, 并将新区间结果 merge 回旧 cache; update-all 按 upstream_factor_codes 拓扑分层执行, `-j` 只在同一拓扑层内并行。交易日历精确增量窗口仍留给 M3+ gateway / calendar planner 细化。
