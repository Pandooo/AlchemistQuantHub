# Matrix / Cache Access Audit

> 导航: [[MOC|← 数据总览]] · [[matrix_new/README|Matrix New staging]] · [[matrix_new/CLASSIFICATION|Matrix 分类]] · [[temp_matrix/README|Temp Matrix]]

## 0. 审计结论

本报告是 2026-06-04 的只读审计结果, 未做任何重构和迁移。

当前项目已经有 matrix 读入口 `MatrixAdapter`, 也有 raw-to-matrix 写入口 `raw_to_matrix.convert()` / `MatrixUpdater`, 但还没有统一的 `MatrixBuilder`。本版口径明确: **factor score cache 不纳入 MatrixAdapter / MatrixBuilder 的 matrix 资产面**, 它属于 cache/factor 层, 只在本报告中作为独立 cache 直读直写风险记录。因此真实入口状态是:

- base/temp matrix 查询: 已有 `MatrixAdapter`, 但消费端仍存在少量直接路径读取和大量内部扫描脚本。
- base matrix 构建: 由 `raw_to_matrix.convert()`、form handler、`MatrixUpdater` 分散完成, 还不是一条龙 Builder。
- temp matrix 构建: 治理口径已确定, 但统一构建入口尚未落地。
- factor score cache: 不属于 matrix；写入由 `FactorRunner` / `CacheWriter` 分散完成, 读取在 Web、AI committee、factor pipeline 中大量直读 `score.parquet`, 后续应由 cache/factor 层单独收口。
- Web / strategy runner / AI committee: 均存在绕过 matrix/cache 入口体系的历史直读面, 迁移前必须先收口成 inventory。

扫描范围为项目内可执行 Python 文件, 排除了 `.venv`、`.git`、`.data` 数据文件、日志、node_modules, 并排除了 research rounds / cloud deploy / feature packs / committee reports / decision ledger / snapshots / results 等生成产物目录。窄口径扫描得到 212 个文件、1129 个访问命中。

## 1. 当前进出门

### 1.1 已有合规入口

| 入口 | 当前职责 | 代表文件 | 审计判断 |
|---|---|---|---|
| `MatrixAdapter` | 读取 `.data/matrix`；名称以 `temp_` 开头时路由 `.data/temp_matrix`；提供 PIT 切片和 state 查询 | `quant_core/data/adapter/matrix_query.py` | 应保留并扩展为 matrix/temp_matrix 唯一读入口 |
| `raw_to_matrix.convert()` | raw dataset 到 matrix 的底层转换, 调 form handler 和 md 生成 | `quant_core/data/adapter/raw_to_matrix.py` | 未来应由 `MatrixBuilder` 包装, 不直接暴露给业务脚本 |
| `MatrixUpdater` | 依据 registry 增量/全量更新 matrix | `quant_core/data/adapter/matrix_updater.py` | 未来应成为 `MatrixBuilder.update_base_matrix()` 的内部实现 |
| `CacheWriter` | 写 factor cache 单指标 parquet | `quant_core/data/adapter/cache_writer.py` | 属于 cache/factor 层, 不进入 MatrixBuilder |
| `MatrixDataSource` | RQAlpha 数据源适配, 通过 MatrixAdapter 取行情 | `quant_core/data/rqalpha_bridge/data_source.py` | 合规消费者样板 |

### 1.2 当前缺口

| 缺口 | 影响 |
|---|---|
| 没有统一 `MatrixBuilder` | matrix 写入、命名、metadata、catalog、registry、staging 路由仍分散在 raw_to_matrix、Updater、source script 中 |
| cache/factor 层缺少统一 score 读取入口 | Web、AI committee、factor pipeline 只能手动拼 `.data/cache/factor/**/score.parquet`, 但该问题不由 MatrixAdapter 解决 |
| 写入守卫只覆盖部分 matrix 路径 | `.data/temp_matrix` 还没有完整写入守卫；factor score cache 需要另走 cache/factor 守卫 |
| 读守卫未覆盖 temp/cache | 直读 temp_matrix 应提示走 MatrixAdapter；直读 factor score 应提示走 cache/factor 入口 |
| catalog / DQ / StateIndex 是扫描型工具 | 它们合理地需要底层文件访问, 但必须被列为基础设施例外, 避免被误改 |

## 2. 待迁移面

### P0. Factor score cache 直读直写

这是最大 cache 迁移面。factor score cache 当前不是 matrix, 也不进入 MatrixAdapter / MatrixBuilder。它仍需治理, 但目标是 cache/factor 层的 score cache reader / writer, 而不是 matrix 资产路由。

| 文件 | 直读/直写形态 | 目标入口 |
|---|---|---|
| `quant_core/factor/runner.py` | 直接写 `fc_dir / "score.parquet"`；回测/图表/诊断路径直接读 score parquet | `FactorRunner` / `CacheWriter` 内部统一写入, 外部读走 cache/factor score reader |
| `data/pipeline/sources/factor_standard/pipeline.py` | standard factor cache 维护管线直接读写 score/cache artifacts | pipeline 只调用 cache/factor 资产服务, 不拼物理路径 |
| `quant_core/factor/charts.py` | 直接 `pd.read_parquet(path)` 读取 score / processed_score | 使用 cache/factor score reader |
| `quant_core/factor/leakage_audit.py` | 直接读取 `score.parquet` 做泄漏审计 | 使用 cache/factor score reader |
| `quant_core/factor/backtest.py` | 直接读写 backtest/analysis parquet | score 输入走 cache/factor score reader；回测输出保留为 runner artifact |
| `agent/skills/factor/standard/scripts/classify_by_barra.py` | 直接读取 factor score | 使用 cache/factor score reader |

迁移原因: 这部分是 Web、AI committee、standard factor update 的共同依赖。它不阻塞 MatrixAdapter 只覆盖 matrix/temp_matrix 的设计, 但会阻塞下游 dependency 和 cache 血缘治理。

### P0. Web backend 直读 parquet

Web 是隐藏入口最容易扩散的位置。当前 Web backend 同时承担数据预览、factor 详情、strategy 详情和 sandbox 读取, 多处直接 `pd.read_parquet`。

| 文件 | 访问形态 | 目标入口 |
|---|---|---|
| `web/backend/executor/sandbox.py` | sandbox 根据相对路径直接读 parquet；包含 factor score / analysis artifact | matrix 走 MatrixAdapter；factor score 走 cache/factor reader；sandbox 禁止任意路径读公共数据资产 |
| `web/backend/routers/factor.py` | 直接读取 factor score、analysis artifacts | factor score 走 cache/factor reader；analysis artifact 走 runner artifact reader |
| `web/backend/routers/strategy.py` | 直接读取 strategy parquet 和 matrix metadata 文件 | strategy artifact reader + Matrix catalog facade |
| `web/backend/routers/data.py` | 数据预览和列信息直接读 raw/cache/matrix parquet | matrix 预览走 MatrixAdapter/catalog；cache 预览走 cache/factor reader 或 artifact reader；raw 预览保留为治理工具权限, 不开放为消费路径 |

迁移原因: Web 一旦继续允许路径级读 parquet, matrix 入口和 cache 入口都会被实际绕过。两者应分别治理, 不把 factor score 挂到 MatrixAdapter 下。

### P0. AI committee 与 strategy feature pack 直读 factor score

AI committee 特征包和组合构建器已经部分使用 `MatrixAdapter` 读取 matrix, 但 factor score cache 仍大量直读。

| 文件 | 访问形态 | 目标入口 |
|---|---|---|
| `agent/skills/strategy/ai-committee-feature-pack/scripts/_feature_pack_impl.py` | 直接读 factor score parquet 与 IC parquet | cache/factor score reader；IC 属于 factor analysis artifact reader |
| `agent/skills/strategy/ai-committee-decision-ledger/scripts/_feature_pack_builder.py` | 与 feature pack 实现重复, 直接读 score/cache | 与上同 |
| `agent/skills/strategy/ai-committee-committee-run/scripts/_portfolio_builder.py` | 部分使用 MatrixAdapter, 但组合输入仍可直读 parquet | matrix 输入走 MatrixAdapter；score 输入走 cache/factor reader |
| `agent/skills/strategy/ai-committee-decision-ledger/scripts/_portfolio_builder.py` | 同上 | 同上 |
| `agent/skills/strategy/ai-committee-committee-run/scripts/build_post_selection_diagnostics.py` | 直接读 factor score | cache/factor score reader |
| `agent/skills/strategy/ai-committee-decision-ledger/scripts/build_monthly_replay_round.py` | CLI 参数显式接收 `FACTOR_CODE=score.parquet` | CLI 改为接收 factor cache key 或 standard factor id |

迁移原因: AI committee 是下游消费的典型链路, 如果继续传 `score.parquet` 路径, dependency 无法被 StateIndex 稳定识别为 cache/factor 依赖。

### P0. Data pipeline matrix builder 分散入口

source pipeline 中有一批脚本直接调用 `raw_to_matrix` 或自己完成 matrix 写入。它们不是普通消费者, 但未来应全部降级为 `MatrixBuilder` 调用方。

| 文件组 | 当前形态 | 目标入口 |
|---|---|---|
| `data/pipeline/sources/gild/**/build_*matrix*.py` | source-local matrix builder 脚本 | `MatrixBuilder.build_base_matrix()` 或 `MatrixBuilder.build_temp_matrix()` |
| `data/pipeline/sources/gogoal/**/build_*matrix*.py` | GoGoal matrix builder | 同上 |
| `data/pipeline/sources/internal/**/build_*matrix*.py` | manual / internal matrix builder, 含 P0 temp 候选 | 同上, 且研究特征迁 temp |
| `data/pipeline/sources/ricequant/**/build_*matrix*.py` | RiceQuant matrix builder | 同上 |
| `data/pipeline/sources/wind/**/build_*matrix*.py` | Wind matrix builder | 同上 |
| `agent/skills/data/data-pipeline-update/scripts/run_matrix_updates.py` | 直接组合 raw_to_matrix 和 MatrixUpdater | 只调用 MatrixBuilder CLI |

迁移原因: 当前更新管线可以跑, 但构建职责分散。正式 staging 前应让所有 source builder 只表达契约和参数, 不直接决定落点、命名、metadata、catalog。

## 3. 基础设施例外

以下直读直写不应按业务绕过处理, 但要在守卫和审计规则中列为基础设施白名单。

| 文件 | 用途 | 处理方式 |
|---|---|---|
| `quant_core/data/adapter/form_handlers/*.py` | raw_to_matrix 的底层 pivot writer | 未来由 MatrixBuilder 间接调用, 不暴露给业务层 |
| `quant_core/data/adapter/raw_to_matrix.py` | matrix 构建底层实现 | 保留为 Builder 内核 |
| `quant_core/data/adapter/matrix_updater.py` | 增量更新底层实现 | 保留为 Builder 内核 |
| `quant_core/data/adapter/matrix_catalog.py` | catalog / metadata 扫描 | 白名单, 但对外提供 catalog API |
| `quant_core/data/dq/checker.py` | DQ 读取 matrix 做质检 | 白名单 |
| `quant_core/data/adapter/time_consistency.py` | raw/matrix 时间一致性审计 | 白名单 |
| `quant_core/data/align/auditor.py` | 数据管线对齐审计 | 白名单 |
| `quant_core/state_index/scanner.py` | 扫描 matrix/cache/factor 状态 | 白名单 |
| `agent/skills/data/data-pipeline-update/scripts/lineage_scan.py` | lineage / stale scan | 白名单 |

## 4. 非迁移目标

以下命中不进入本轮 MatrixAdapter/MatrixBuilder 迁移面。

| 类型 | 原因 |
|---|---|
| `data/pipeline/sources/**` 读写 raw parquet | raw pipeline 的职责就是落 raw, 不是 matrix/cache 消费绕过 |
| research rounds / feature packs / decision ledger / committee reports / results | 生成产物目录, 不作为公共数据资产入口治理对象 |
| `tests/**` | 单测可以验证底层路径, 但新增测试应覆盖统一入口 |
| Web literature pool parquet | 文献池不是 matrix/cache 公共数据资产 |
| strategy/factor 回测结果 parquet | 是 runner artifact, 不等同于 matrix；但 Web 读取时应走 artifact reader 而不是任意路径 |

## 5. 守卫与文档缺口

| 位置 | 当前问题 | 后续动作 |
|---|---|---|
| `agent/gateway/cc_hooks/on_parquet_read_guard.py` | 主要覆盖 raw/matrix, 未完整覆盖 temp_matrix；factor score cache 也缺独立提示 | matrix/temp_matrix 归 MatrixAdapter 提示；factor score 归 cache/factor 提示 |
| `agent/gateway/cc_hooks/on_write.py` | 主要覆盖 `.data/matrix` | 扩展 temp_matrix 写入提示；factor score cache 由 cache/factor 守卫处理 |
| `AGENTS.md` / `data/README.md` / `quant_core/README.md` | 仍描述 MatrixAdapter/raw_to_matrix/CacheWriter 分散入口 | MatrixBuilder 设计落地后统一更新 matrix 口径；cache/factor 入口另行更新 |
| `auto-data:matrix` skill | 已收束为 MatrixAdapter + MatrixBuilder CLI 入口, 范围限定 matrix/temp_matrix | 后续迁移消费者时继续保持 factor score cache 独立于 matrix |

## 6. 建议迁移顺序

1. **冻结口径**: 确认本报告列出的 P0/P1/例外分类, 不改代码。
2. **设计 matrix 接口**: 先定义 `MatrixAdapter` 目标面, 范围限定为 `matrix` 与 `temp_matrix`。
3. **实现 MatrixBuilder**: 包装 raw_to_matrix、MatrixUpdater、temp matrix builder、metadata、catalog、staging route, 但不立即切换全量 matrix。
4. **补 CLI 与守卫**: 给 MatrixAdapter / MatrixBuilder 增 CLI；matrix/temp_matrix 的 read/write guard 同步收紧。
5. **独立设计 cache/factor 入口**: factor score cache 不进 matrix, 另行定义 score cache reader/writer 和 dependency 表达。
6. **迁 P0 消费者**: matrix 消费先迁 Web/data preview 和 AI committee 的 matrix 输入；factor score 消费按 cache/factor 入口迁 FactorRunner/cache pipeline/Web/AI committee。
7. **迁 source builder**: source pipeline 从直接 raw_to_matrix 改为 MatrixBuilder 调用, 同时绑定 registry 契约。
8. **matrix staging 正式化**: 用 `matrix_new` 执行全量分类和审计, temp_matrix 正常构建。
9. **替换 base matrix**: `matrix_new` 审计通过后再替换 `.data/matrix`。
10. **StateIndex / DQ / data-pipeline-update 对齐**: 确认 dependency 中 `matrix`、`temp_matrix`、`factor_cache`、`runner_artifact` 可区分。
11. **清理旧脚手架**: 消费者迁完后, 删除或 deprecated 旧 matrix/cache 直读脚本和文档口径。

下一步建议先做第 1 步的确认: 只审这个报告的分类是否漏掉了你关心的入口。如果分类确认, 再进入第 2 步设计 matrix/temp_matrix 接口, 不直接开始大规模改代码。
