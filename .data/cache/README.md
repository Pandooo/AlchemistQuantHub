# .data/cache — 第三层缓存

> 导航: [[MOC|← 数据总览]]

标准化产物的持续生产数据, 由数据管线自动维护。

## 目录结构

```
.data/cache/
├── factor/                          标准因子 cache (config/settings.yaml paths.cache.factor)
│   └── <style>/<factor_name>/       Barra 风格分类, 与 factor/standard/ 路径对齐
│       ├── score.parquet            因子值矩阵 (date × symbol)
│       ├── ic.parquet               IC 时序
│       ├── groups.parquet           分组净值
│       ├── meta.md                  lineage + 指标
│       ├── _registry.json           cache 边界 (init_start/init_end/last_date)
│       └── artifacts/               可选: 模型类因子的 checkpoint / scaler / symbol universe
├── strategy/                        标准策略 cache (config/settings.yaml paths.cache.strategy)
│   └── <style>/<strategy_name>/     预留, 结构待策略标准化时定义
├── _replay/                         FactorRunner 计算缓存 (hash 命名, 跨 factor 复用)
└── README.md                        本文档
```

## factor / strategy 隔离

- `factor/` 和 `strategy/` 是独立的命名空间, 互不干扰
- 路径基准由 `config/settings.yaml` 的 `paths.cache.factor` 和 `paths.cache.strategy` 配置
- 二层约定: `{cache_root}/{style}/{name}/`, 与 standard 入库路径对齐
- 模型类因子的权重资产随对应因子 cache 存放在 `{cache_root}/{style}/{name}/artifacts/`, 不进入 `factor/standard/`

## 维护方式

- **不手动管理** — 由数据管线 (`data/pipeline/sources/factor_standard/`) 根据 registry 自动 init / update
- **可随时重建** — 删除后重跑管线即可恢复
- `_replay/` 是 FactorRunner 的中间计算缓存, 安全删除不影响 score

## 相关配置

- 路径配置: `config/settings.yaml` → `paths.cache`
- 因子注册: `factor/standard/catalog.yaml` (唯一注册源)
- 管线配置: `data/pipeline/sources/factor_standard/registry.yaml` (从 catalog 派生)
- 管线 CLI: `python -m data.pipeline.sources.factor_standard.cli {list|init|update|status}`
