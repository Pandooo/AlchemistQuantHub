# factor/standard — 第 2 层 标准化因子库

## 用途

成熟标准化因子, 不可变。两种来源 (M2 F4) — 通过 `tags.yaml.origin` 字段区分, 不分目录:

| origin | 流程 | 典型用例 |
|---|---|---|
| **research_replication** | factor-spec → factor-construct → factor-align → factor-standard 4 步 | 复现研报因子 (有 SPEC + ALIGN_REPORT + 锚点验证) |
| **matrix_derived** | 直接基于 matrix 公式衍生, 跳过 research | 经典基本面 / 量价因子 (CQ 19 个 + AQH composite 1 个; 因子库的"基础设施层") |

后续消费 (strategy / pool) 通过 `tags.yaml.origin` 字段路由, 可以做不同审计强度。

---

## 包结构 (强制)

```
factor/standard/<category>/<name>/v{N}/
├── factor.py                     继承 quant_core.factor.BaseFactor (calc 必返 pd.Series, 严格逐 bar)
├── SPEC.md                       规约文档 (含第 4 节 yaml data_env)
├── tags.yaml                     category/origin/style/horizon/capacity/freshness
├── metrics.json                  IC/IR/turnover/coverage (由 align skill 填)
└── MANIFEST.json                 core_version + origin + source_path + audit_status
```

> 历史上 README 写过 `from_research/` / `from_matrix_derive/` 顶层子目录, **实际已合并**, 仅靠 tags.yaml.origin 区分。

`catalog.yaml` 由 `quant_core.factor.FactorRegistry().rebuild_catalog()` 派生重建, **不手改**。

---

## 数据环境合约 (★ M2 F3, SPEC.md 第 4 节)

每个因子 `SPEC.md` 必须含第 4 节 yaml 代码块:

```yaml
matrix_inputs:                          # 直接 matrix 字段依赖 (走 quant_core.data.field_registry)
  - close
  - turnover_d
cache_inputs: []                        # 其他因子 cache 依赖 (复合因子)
cache_outputs:                          # 本因子 cache 产出
  - "lty_factor_<name>/score.parquet"
prevent_self_loop: true                 # 防自循环 (cache_outputs ∩ cache_inputs == ∅)
```

跑前 `quant_core.factor.dependency_graph.assert_factor_no_self_loop` (轻量, FactorRunner 自动跑) 或 `build_graph_from_registry().assert_no_cycle()` (完整, align skill 用) 做 DAG 检测。

---

## 入库自动写 cache (FactorRunner → 结果对象 联动)

`quant_core.factor.FactorRunner` 跑完后落盘:

```
.data/cache/<user>_factor_<name>/                 ← P3 子目录式 cache
├── score.parquet                  因子值矩阵 (date × symbol)
├── ic.parquet                     IC 时序 (各 horizon 一列, ic_1d/ic_5d/ic_20d)
├── groups_<h>d.parquet            分组净值 (各 horizon 一份)
├── meta.json                      机读摘要 (summary / from_cache / metrics)
└── meta.md                        人读 4 节 (元信息 / lineage / 指标表 / 时间戳)
```

同时 结果对象 落 `.data/cache/<user>_<module>_<name>/ (含 lineage / duration / status)。

ReplayCache 走独立 KV 命名空间 `.data/cache/_replay/<sha>.parquet`, 跨 user/factor_name 命中复用。`force=True` 跳过命中。

---

## 上游 → 下游

- 上游 1 (research_replication): factor/research/<user>/<name>/ → factor-standard skill 入 standard
- 上游 2 (matrix_derived): 直接基于 matrix + factor-construct skill 入 standard
- 下游: strategy/standard/ (因子消费), web/ Factor 页面, factor-derive skill 内的复合因子 (如 QUALITY_SCORE 依赖 roe_ttm/gpm_ttm/npm_ttm 三个 matrix)

---

## 注册器接口 (FactorRegistry)

```python
from quant_core.factor import FactorRegistry

reg = FactorRegistry().discover()   # 扫 factor/standard + factor/research
print(len(reg))                      # 当前因子数
for e in reg:
    print(e.factor_code, e.source, e.category, e.version)

# 按 code 取出 Factor 类
entry = reg.get("MOMENTUM_1M", source="standard")
factor_cls = entry.factor_cls         # → BaseFactor 子类

# 重建 catalog (派生不手改)
reg.rebuild_catalog()  # → factor/standard/catalog.yaml
```

详见 `quant_core/factor/README.md`。

---

## 标签结构 (与 strategy 对齐)

详见 `_tags_schema.yaml` (M2 启动前冻结)。

---

## 当前状态 (2026-05-11)

- ✅ M2 物理迁移 CQ 19 因子: value 7 + profit 4 + liquidity 3 + growth 3 + momentum 1 + other 1
- ✅ M2-P2 新增 1 个 AQH composite 因子: profit/quality_score (合成 zscore(roe_ttm)+zscore(gpm_ttm)+zscore(npm_ttm))
- ✅ catalog.yaml 共 20 个因子, FactorRegistry 自动派生重建
- ⬜ M2-P4: 真实数据 align + metrics.json 填实 (当前所有因子 `status: pending_align`)
- ⬜ M2-P5: research_replication 类因子复现 (从 AAQ 31 因子选 5 个演练)