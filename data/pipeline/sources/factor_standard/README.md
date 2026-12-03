# factor_standard 运维管线

> **定位**: 标准因子的运维入口. 与 `ricequant/` / `gild/` 等数据源 pipeline **责任相似但内容不同** — 数据源 pipeline 接入外部 raw, 本 pipeline 调度 `quant_core.factor` 完成标准因子注册与 score cache 落库；回测与图表是显式派生步骤.

## 责任划分

| 模块 | 职责 | 何时调用 |
|---|---|---|
| `agent/skills/factor/standard/` (skill) | 写入当前标准包结构 `factor.py` / 可选 `train.py`, 通过 StateIndex 维护实体属性与模型策略 | 用户跑 `/auto-factor-replicate:standard` |
| **`data/pipeline/sources/factor_standard/`** (本模块) | `scan_factor_standard()` 落 SQLite → 跑 `FactorRunner` 落 score cache；用户显式要求时才跑 `run_score_backtest()` 落回测 parquet + charts | standardize.py 自动调; 后续 cli 手动 / gateway cron 触发 |
| **`analysis_grid.py`** (本模块) | 参数网格回测跑批: 全部 standard 因子 raw score × canonical 网格 (3 universe × 2 type × 3 forward × 2 groups, 见 `quant_core.factor.analysis_store`) → `{paths.factor.analysis}/<cat>/<name>/<cell>/` 落 group_nav/ic_series/meta; 单 cell 构建核心 (面板加载/回测参数/meta/幂等) 在 `quant_core.factor.analysis_build`, 与 Web backtest-report 按需实时计算共用, 本脚本只做任务列举 + multiprocessing 编排 | `python -m data.pipeline.sources.factor_standard.analysis_grid --start <YYYY-MM-DD>` (Web dashboard 缺口提示同此命令; Web 选中未缓存参数集时按需单 cell 实时补齐) |

## 触发链 (M2 当前态)

```
用户跑 /auto-factor-replicate:standard
  ↓
standardize.py
  ↓ Step N: scan_factor_standard()
        ↓ 扫 factor.py 类属性 → 写入 StateIndex SQLite
  ↓ Step N+1: FactorStandardPipeline 初始化第三层 cache
        ↓ research/self_built: seed_factor_from_score(rounds/rN/.../score.parquet)
        ↓   → 用已验收 research 原始 score 建立 cache 水位
        ↓   → update_factor() 只补 seed end 之后的增量
        ↓ third_party_score: seed_factor_from_score(外部授权 score)
        ↓   → 只建立 score cache; incremental_ready=false, 不触发 FactorRunner 重算
        ↓ matrix_derived / 显式区间 / 禁用 seed: init_factor(factor_code)
        ↓   → FactorRunner.run(start, end) 跑完整区间
        ↓ 落 {paths.factor.result}/{category}/{factor_name}/score.parquet + meta.md
        ↓ [显式回测时] run_score_backtest(score.parquet, analysis_{rebalance_period}d_{n_groups}g/) — 回测与图表
  ↓ Step N+2: verify_standard.py 契约校验 (cache + StateIndex; backtest 产物由本 pipeline 维护)
```

## 触发链 (M3+ 目标态, gateway 接入后)

```
gateway hook on StateIndex entity 变化
  ↓ → FactorStandardPipeline.init_factor (自动初始化)

gateway cron 每日 matrix 更新后 (e.g. 21:00)
  ↓ → FactorStandardPipeline.update_all() (score-only 默认; 只增量更新所有 incremental_ready=true 的 score)
  ↓ → /auto-data:align 补齐数据上下游文档
```

## CLI 用法

```bash
# 列出 StateIndex 全部标准因子
python -m data.pipeline.sources.factor_standard.cli list

# 初始化单因子: SQLite 注册 + score cache (数据维护默认不刷新回测)
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS --start 2011-12-01 --end 2018-09-30
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS --force  # cache 已存在时覆盖
python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli init RNN_DAY_UNI --artifact train:2020

# 增量更新单因子 (cache 最新日期 → matrix 最新 enddate), 只刷新 score cache
python -m data.pipeline.sources.factor_standard.cli update ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli update RNN_DAY_UNI --artifact infer:2024
python -m data.pipeline.sources.factor_standard.cli repair-registry ANALYST_FORECAST_BIAS_TS

# 批量增量更新全部
python -m data.pipeline.sources.factor_standard.cli update-all
python -m data.pipeline.sources.factor_standard.cli update-all -j 4  # 拓扑分层, 同层并行
python -m data.pipeline.sources.factor_standard.cli update-all CMC MKT_CAP  # 只更新指定子集

# 查看调度计划 / 标准化状态投影
python -m data.pipeline.sources.factor_standard.cli plan ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli plan-model RNN_DAY_UNI --write
python -m data.pipeline.sources.factor_standard.cli plan-all
python -m data.pipeline.sources.factor_standard.cli state ANALYST_FORECAST_BIAS
python -m data.pipeline.sources.factor_standard.cli state-summary

# 基于已有 score cache 只刷新标准回测与图表 (不重算 score; 需显式触发)
python -m data.pipeline.sources.factor_standard.cli backtest RNN_MULTIFREQ_AVG --backtest-period 10 --backtest-groups 20 --force

# 反查 matrix 更新影响哪些因子 (含下游 factor 传递)
python -m data.pipeline.sources.factor_standard.cli affected-by-matrix ricequant_cn_eq_stock_quote_1d_close

# 看 cache 状态 (行数 / 日期 / 大小)
python -m data.pipeline.sources.factor_standard.cli status
python -m data.pipeline.sources.factor_standard.cli status ANALYST_FORECAST_BIAS
```

## 产物清单 (cache 第三层结构)

每个标准因子在 `{paths.cache.factor}/{style}/{factor_name}/` 下产生; `paths.cache.factor` 由 `config/settings.yaml` 提供, StateIndex 不保存 cache_dir:

| 文件 | 内容 | 写入方 |
|---|---|---|
| `score.parquet` | **raw score** (factor calc 原始输出, date × symbol) | `FactorStandardPipeline.seed_factor_from_score()` / `init_factor()` / `update_factor()` |
| `meta.md` | lineage (factor_code / standard_path / dependencies / shape / coverage / 增量边界说明) | 同上 |

> ★ **score.parquet 只落 raw score** (2026-06-10 入池简化原则): FactorRunner 的
> `factor_values` 是 postprocess final 版本, 但入池统一取
> `post_processing_results["raw"]` (membership 掩码对齐后) — postprocess /
> analysis 均为消费端 deterministic 派生物。混入 postprocess 值会与池侧 seed 的
> raw 历史形成代际断层 (检测手段: 增量边界截面相关 vs 区域内相邻日基线)。

research/self_built 入库时, `standardize.py` 默认不会无脑全量重算 `score.parquet`。
若最新通过 gate 的 round 中存在
`rounds/rN/factors/<FACTOR_CODE>/score.parquet`, pipeline 会把它作为
`research_score_seed_then_incremental_update` 初始化水位, 再调用 `update_factor()`
只补 seed 结束日之后的增量。显式传 `--eval-start/--eval-end` 或
`--no-seed-cache` 时才回到完整 `init_factor()` 路径。

`third_party_score` 也使用 `seed_factor_from_score()`, 但 `update_after=false`。
这类因子的 `factor.py` 只声明标准元信息和 `incremental_ready=false`, 因子值由
外部授权交付的 score seed 负责; `init_factor()` / `update_factor()` 不会尝试用
FactorRunner 重算。

`analysis/` 是由 `quant_core.factor.backtest.run_score_backtest()` 生成的可重复派生目录，结构按
`<pool>/<raw|market_neutralized|industry_neutralized|neutralized>/rebalance_<N>d/` 组织。默认 20 组写入 `analysis/`；
非 20 组默认写入 `analysis_<groups>g/`，避免 5/10/20 组产物互相覆盖:

```text
analysis/
├── all_market/
│   ├── coverage.parquet                 # pool 级共享，raw/neutralized 不重复
│   ├── raw/
│   │   ├── processed_score.parquet       # mode 级共享
│   │   ├── barra_correlation.parquet     # mode 级共享
│   │   ├── barra_regression.parquet      # mode 级共享
│   │   └── rebalance_10d/
│   ├── market_neutralized/
│   │   └── rebalance_10d/
│   ├── industry_neutralized/
│   │   └── rebalance_10d/
│   └── neutralized/
│       └── rebalance_10d/
└── 000852_xshg/...
```

每个 `rebalance_<N>d/` 目录含:
`summary.parquet` / `summary_by_year.parquet` / `group_nav.parquet` / `long_nav.parquet` /
`long_short_returns.parquet` / `start_offset_long_nav.parquet` / `ic_series.parquet` /
`cumulative_ic.parquet` / `drawdown.parquet` /
`group_summary.parquet` / `long_method_summary.parquet` / `period_labels.parquet` /
`params.json` / `warnings.json` / `summary.json` / `charts/*.png`。

默认扩容网格:
- pool: `all_market / 000985.XSHG / 932000.INDX / 000852.XSHG / 000906.XSHG / 000905.XSHG / 000300.XSHG / 000016.XSHG / 000510.XSHG`
- universe matrix: 调用侧仍使用 RiceQuant 指数代码作为 key，默认解析到 GILD `gild_cn_eq_stock_universe_1d_*_member`
- pool benchmark: `all_market` 默认使用 `wind_cn_eq_index_1d_s_dq_close`，指数池默认使用 `ricequant_cn_eq_index_quote_1d_close` 对应指数列计算相对收益
- 评价口径: `raw / market_neutralized / industry_neutralized / neutralized`；`market_neutralized` 只做 size OLS, `industry_neutralized` 只做行业 `sw`, `neutralized` 做行业 `sw` + size OLS
- 多头定义: `group_top / top50 / top100`
- 调仓频率: `5D / 10D / 20D`，可用 `--backtest-periods` 扩展
- 调仓起点: 默认固定首个可用起点，保证全因子批量治理可复现且成本可控；如需交错起点平均，显式加 `--fuzzy-rebalance-start`
- 每期标签窗口: `1w / 1m / 1q / half_year / 1y / ytd / 3y`
- Barra/CNE5 解释: 默认不读 raw；CNE5 暴露先 matrix 化后用 `--barra-fields` 传入 matrix 名，同时输出截面相关性与多元标准化回归 beta/R2

默认 backtest 参数只作用于评价层，不改变 `score.parquet`：先剔除不可交易 / ST / 停牌 /
上市未满 60 天样本，再做 3σ 去极值和 `rank_pct` 标准化；`raw` 分支不做中性化，
`market_neutralized` 分支只做市值中性化，`industry_neutralized` 分支只做行业 PIT 中性化，
`neutralized` 分支额外做行业 PIT + 市值中性化。`--backtest-outputs` 可控制派生产物集合，
默认 `all`；例如只补风格暴露可传 `--backtest-outputs barra_regression` 或 `style`，不会重算
NAV/IC/图表。需要临时改口径时通过 CLI 参数显式声明:

```bash
python -m data.pipeline.sources.factor_standard.cli backtest MY_FACTOR \
  --backtest-periods 5,10,20 --backtest-groups 20 \
  --pools all_market,000852.XSHG,000300.XSHG \
  --preprocess-modes raw,market_neutralized,industry_neutralized,neutralized \
  --backtest-standardize rank_pct \
  --backtest-winsorize-sigma 3 \
  --industry-scheme sw --size-field ricequant_cn_eq_stock_valuation_1d_a_share_market_val \
  --backtest-outputs all \
  --barra-fields CNE5_BETA_MATRIX,CNE5_SIZE_MATRIX
```

全因子批量刷新使用并行入口；默认会跳过已存在的单元，传 `--force` 会覆盖
本次 `--backtest-outputs` 指定的 `analysis` 回测派生产物，不重算 score:

```bash
python -m data.pipeline.sources.factor_standard.cli backtest-all -j 4 --force --no-png
```

只重算风格暴露示例:

```bash
python -m data.pipeline.sources.factor_standard.cli backtest-all -j 4 \
  --backtest-outputs style --barra-fields CNE5_BTOP,CNE5_GROWTH,CNE5_SIZE
```

**多 Factor 类模式** (一 factor.py 含多个 Factor 类): 派生 cache 目录下分子目录 (一类一目录), 每子目录含上述文件。

## 手工 artifact 调度

`init` / `init-all` / `update` / `update-all` 支持重复传入 `--artifact COMMAND:VALUE`。该指令不会被 pipeline 解释, 只通过 `FactorRunner` 传给标准包 `factor.py` 的 `BaseFactor.handle_artifacts(request)`:

- 普通因子无需处理, 默认 no-op。
- 模型类因子可用它执行训练、补权重、只推理部分年份等脚本级任务。
- 若 hook 返回 `skip_score=True`, pipeline 只写 `artifact_result.json` / `meta.md`, 不改写 `score.parquet`, 不刷新 backtest。
- 任何接受 artifact 的标准包必须在 `factor.py` 顶部注释声明 command/value 语义、产物路径和是否跳过 score。

artifact 上下文会包含 `cache_dir`、`artifact_root`、`standard_path`、`factor_py`、`factor_code`、`model_plan` 等字段, 供 factor.py 决定 checkpoint/manifest/log 的落点。

## 与 standard skill 的接口

standardize.py Step 流程中调用本 pipeline:

```python
# standardize.py 内
from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline

pipeline = FactorStandardPipeline()
# Step N: init_factor 内部先 scan_factor_standard() 落 SQLite 基本信息
# Step N+1: 落 score cache 第三层; 标准回测/charts 由显式 backtest 命令维护
init_result = pipeline.init_factor(factor_code, force=True)
```

verify_standard.py 校验中:
- 检查 `{paths.cache.factor}/{style}/{factor_name}/` 存在 + 含必备 cache 产物
- 检查 StateIndex 含本因子 entity

## M2 限制 (待 M3+ gateway 完成)

- ✅ M2 已实现: init_factor / update_factor / update_all / run_factor_backtest / status / state / state-summary / plan / plan-all / affected-by-matrix (手动 CLI / standardize.py 自动调)
- ✅ M2 已收束: 删除独立 `analysis.py`; 所有 CLI 指令均由 `FactorStandardPipeline` 调度, 回测与图表统一走 `quant_core.factor.backtest` / `quant_core.factor.charts`
- ✅ 模型类因子已实现: model_update_policy → ModelUpdatePlanner → requires_training/blocked/ready_to_infer 状态投影; 缺年度 checkpoint 时只写训练计划, 不静默训练；checkpoint manifest 会审计 `train_asof / symbol_universe_asof / label_cutoff / serving_start` 等 PIT 元数据，审计失败的权重会被视为不可用于推理
- ❌ M3+ 待补:
  - gateway hook (StateIndex entity 变化 → 自动 init)
  - gateway cron (每日 matrix 更新后 → 自动 update_all)
  - /auto-data:align 补齐文档钩子

注意: 当前 update_factor 已按依赖覆盖水位 (matrix 字段 + 上游 factor cache) 规划 end date (低频原表直译字段走原表空档核验, 见 `agent/skills/data/factor-standard/SKILL.md`「增量水位语义」), 并将新区间结果 merge 回旧 cache; 数据维护链中的 update/update-all 默认只更新 score 与 meta。若要随 score 更新同步刷新回测, 必须显式传 `--with-backtest`；通常应改走 `backtest/backtest-all`。update-all 按 upstream_factor_codes 拓扑分层执行, `-j` 只在同一拓扑层内并行。交易日历精确增量窗口仍留给 M3+ gateway / calendar planner 细化。

边界说明: 本 pipeline 与 `FactorRunner` 都不读取 `SPEC.md`。需要按 SPEC 研报窗口初始化时, 由 factor backtest/standard skill 先把 SPEC 解析成显式 `start/end` 后再调用 `init_factor`; `time_strategy=spec` 不再在 pipeline 内做隐式解析。
