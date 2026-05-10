# factor/standard — 第 2 层 标准化因子库

## 用途

成熟标准化因子, 不可变。两种来源 (★ M2 F4):

| 来源 | 路径 | 流程 | 典型用例 |
|---|---|---|---|
| **research_replication** | `factor/standard/from_research/<category>/<name>/v{N}/` | factor_assess → factor_construct → factor_align → factor_pack 4 步 | 复现研报因子 (有 SPEC + ALIGN_REPORT + 锚点验证) |
| **matrix_derived** | `factor/standard/from_matrix_derive/<category>/<name>/v{N}/` | 直接基于 matrix 公式衍生, 跳过 research | 经典基本面 / 量价因子 (CQ 19 个; 因子库的"基础设施层") |

后续消费 (strategy / pool) 通过 `tags.yaml.origin` 字段路由, 可以做不同审计强度。

## 包结构 (强制)

```
from_<source>/<category>/<name>/v{N}/
├── factor.py                     DAG 或 BaseFactor
├── SPEC.md                       规约文档
├── tags.yaml                     category/origin/style/horizon/capacity/freshness/data_env
├── metrics.json                  IC/IR/换手 (来自 quant_core.scorer)
└── MANIFEST.json                 core_version + origin + source_path + 审核
```

## 数据环境合约 (★ M2 F3, 与 SKILL.md 一致)

每个因子 `tags.yaml` 必须含 `data_env`:

```yaml
data_env:
  matrix_inputs: [...]            # 直接 matrix 字段依赖
  cache_inputs: [...]             # 其他因子 cache 依赖 (复合因子)
  cache_outputs: [...]            # 本因子 cache 产出
  prevent_self_loop: true         # 防自循环
  origin: matrix_derived          # 与父目录一致
```

跑前 `quant_core.factor.dependency_graph.FactorDependencyGraph` 做 DAG 检测, 拒绝循环。

## 入库自动写 cache (CacheWriter ↔ RunRecord 联动)

```
.data/cache/<user>_factor_<name>/
├── score.parquet                # 因子值矩阵
├── ic.parquet                   # IC 时序
├── groups.parquet               # 分组净值
└── meta.md                      # 含 lineage (上游 matrix + 上游因子)
```

## 上游 → 下游

- 上游 1 (research_replication): factor/research/<user>/<name>/ → factor_pack 入 standard
- 上游 2 (matrix_derived): 直接基于 matrix + factor_derive skill 入 standard
- 下游: strategy/standard/ (因子消费), web/ Factor 页面, factor_derive skill 内的复合因子

## 标签结构 (与 strategy 对齐)

详见 `_tags_schema.yaml` (M2 启动前冻结)。

## 当前状态

- ✅ M2 物理迁移 CQ 19 因子到 `from_matrix_derive/` (6 类: value 7 + profit 4 + liquidity 3 + growth 3 + momentum 1 + other 1)
- ⬜ M2 F7: 真实数据测试 + factor_align + metrics.json 填实
- ⬜ M2+: research_replication 类因子复现 (从 AAQ 31 因子选 5 个演练)
