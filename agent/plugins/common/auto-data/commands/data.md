# /data — auto-data 主入口

## 用途

数据模块的统一入口, 路由到 7 源 skill + 5 数据 skill, 编排 forward / align / backward 三步飞轮。

## 触发

```
/data <subcommand> [args...]
/auto-data:<skill_name> [args...]    # 直接路由到 skill
```

## skill 路由表

### 源 skill (forward — 拉 raw)

| 入口 | 用途 | raw 落点 |
|---|---|---|
| `/auto-data:gild` | 聚源 JYDB 本地落库运维 (用户授权网络手动搬运) | `.data/raw/gild/` |
| `/auto-data:ricequant` | 米筐 RQData API 拉数 (配额管控) | `.data/raw/ricequant/` |
| `/auto-data:ifind` | 同花顺 iFinD API (禁止猜指标名) | `.data/raw/ifind/` |
| `/auto-data:wind` | Wind 资讯 (慎用, 配额昂贵) | `.data/raw/wind/` |
| `/auto-data:mysteel` | 钢联商品 (现货/基差/利润/库存) | `.data/raw/mysteel/` |
| `/auto-data:gogoal` | 朝阳永续 (高财经一致预测) | `.data/raw/gogoal/` |
| `/auto-data:mkt` | 内部 MKT Oracle 库 (Barra/一致预期等) | `.data/raw/mkt/` |

### 核心数据 skill (forward+align+backward 链路)

| 入口 | 用途 | 阶段 |
|---|---|---|
| `/auto-data:matrix-build` | matrix 层唯一总入口 — 6 类操作 (build/search/get/inspect/view/update) | forward / lookup |
| `/auto-data:factor-standard` | standard factor 运维调度 — score cache 初始化/增量更新/标准回测/状态/影响反查 | forward / align / backward |
| `/auto-data:data-pipeline-update` | raw 更新后按血缘规划并执行 matrix → factor → strategy 全局增量更新 | forward / align / backward |
| `/auto-data:align` | 五方一致性审计 (registry/raw/parquet/.md/CATALOG) | align |
| `/auto-data:dq` | 数据质量检查 (full/incremental) | align |

## 三步飞轮 (P7) — 数据模块完整链路

```
[forward]
  1. 用户描述数据需求 → /auto-data:matrix-build (search 操作) 检索
  2. 若 matrix 不存在 → /auto-data:matrix-build (build 操作) 转换
  3. 若 raw 也不存在 → 调对应源 skill (gild/ricequant/...) 拉数据
  4. raw 拉好 → /auto-data:matrix-build (build) → matrix + .md 4 节
  5. raw 已更新后的全链路维护 → /auto-data:data-pipeline-update 规划 matrix/factor/strategy 拓扑更新
  6. standard factor cache 维护 → /auto-data:factor-standard 调度 FactorRunner / score backtest

[align]
  7. /auto-data:factor-standard status/state 校验 score cache 与 StateIndex
  8. /auto-data:align 审计五方一致性
  9. /auto-data:dq 检查 matrix 数据质量
  10. 报告写入 .data/dq_reports/<>__YYYY-MM-DD.json

[backward]
  11. align/dq/status 通过 → 更新 data/registry.yaml + .data/raw/<source>/README.md + 状态投影
  12. 失败 → 修复 (regenerate_md_alternatives / matrix-build 重生 / factor-standard repair-registry)
```

## 数据使用流程 (P3 三层)

```
任何数据需求:
1. 优先查 matrix → /auto-data:matrix-build (search 操作)
2. 查 cache → 看 `config/settings.yaml` 的 `paths.cache.*` 派生目录 (standard factor/strategy)；research/临时产物再查 legacy `<user>_<module>_<name>/`
3. 都没 → 到 raw 检索, 找候选给用户判断
4. 用户同意 → /auto-data:matrix-build (build 操作) 转换
5. 三层都没 → 调源 skill 落 raw → 转 matrix
```

## subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/data ls` | `/auto-data:matrix-build` (search 操作: `MatrixCatalog.list_by_*`) |
| `/data find <query>` | `/auto-data:matrix-build` (search 操作: `MatrixCatalog.suggest`) |
| `/data check <name>` | `/auto-data:dq full <name>` |
| `/data audit` | `/auto-data:align` |
| `/data factor status <code>` | `/auto-data:factor-standard status <code>` |
| `/data factor update <code>` | `/auto-data:factor-standard update <code>` |
| `/data update-lineage <raw-or-matrix>` | `/auto-data:data-pipeline-update plan/run <raw-or-matrix>` |

## 与 quant_core 的关系

agent 不直接拼 quant_core API, 而是调 skill, skill 内部调 quant_core:

```
用户意图
   ↓
plugin (auto-data) 路由
   ↓
skill (matrix-build / factor-standard / align / dq / 7 源)
   ↓
quant_core (.data.adapter / .raw_layer / .dq / .align / .views / .field_registry / factor / state_index)
   ↓
.data/ (raw / matrix / cache) + settings 派生 cache 子目录
```

## 状态

- M1.5b: 4 数据 skill + 7 源 skill 物理迁移 + P11 改造完成 ★ (matrix 与 matrix-build 已合并为 matrix-build, factor-standard 接入标准因子运维)
- M2: skill 内部脚本完整化 + 跨 plugin 联动 (与 auto-factor-replicate / auto-strategy-replicate)
- M3+: gateway 接入 (异步任务队列 + 优先级抢占)
