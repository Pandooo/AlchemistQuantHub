# quant_core.search — D4 搜索空间生成层

> M2 Plan E 起步切片 — 把 D3 算子参数化层 + D1 业务语义层合成可枚举的"搜索点集合",
> 供 D5 ModelSearchRunner / D6 因子评估卡片消费.

## 模块定位

```
D1 (语义) ──┐
            ├──→  SearchSpace ──→  GridSearch ──→  SearchPoint 流 ──→  Evaluator (D5+ 注入)
D3 (参数) ──┘                       (algorithm)                          ↑
                                                                          └ 不在本层实现
```

**P1 边界**: 本模块只做"搜索点生成 + 编排", 不跑因子计算 / 回测 / IC. 评估回调
(`Evaluator = Callable[[SearchPoint], Any]`) 由 D5 ModelSearchRunner 或 D6 评估卡片
按需注入; dry_run 模式下完全不调用 evaluator, 用于校对空间规模.

## 上游契约

| 来源 | 字段 | 用途 |
|------|------|------|
| D3 `catalog.yaml#parameter_index` | `<OP>.<param>.{default,search_bounds,rationale,type}` | 生成 ParameterAxis (笛卡尔积候选) |
| D1 `BaseFactor.semantics_signature()` | `(theme, sub_logic, frozenset(variable_classes), factor_structure)` | semantics_filter 圈池 (D5 侧消费) |

## 入口示例

```python
from quant_core.search import GridSearch, SearchRunner, SearchSpace

# 1. 从 catalog 加载搜索空间 (MA n=[3,5,10,20,60] × STD_TS n=[10,20,60,120,252] = 25 点)
space = SearchSpace.from_catalog(operators=["MA", "STD_TS"])
print(space.cardinality())  # 25

# 2. dry_run 校对空间规模
runner = SearchRunner(space=space)
results = runner.run(dry_run=True)
for r in results[:3]:
    print(r.point.to_signature())  # "MA.n=3|STD_TS.n=10"

# 3. 注入评估器 (D5+ 真实场景: 把 SearchPoint 翻译成 BaseFactor 子类 + 跑 FactorRunner)
def my_evaluator(point):
    # placeholder — D5 会换成真因子构建 + IC 计算
    return {"ic_mean": 0.05, "params": dict(point.params)}

results = SearchRunner(space=space, evaluator=my_evaluator).run()
```

## 反模式

- ❌ 在 algorithms 内 import quant_core.factor / strategy — 跨域耦合, search 必须保持工具层中立
- ❌ 直接读 catalog.yaml 跳过 SearchSpace.from_catalog — 失去未声明算子 / 缺 parameter_index 顶层节的引导报错
- ❌ 把 evaluator 错误吞掉不记录 — SearchResult.error 字段保留 str(exc), 便于事后审计

## 当前能力 (M2 D4)

- [x] SearchSpace.from_catalog (已支持 5 算子: MA / STD_TS / ZSCORE_TS / CORR_TS / CSRANK)
- [x] GridSearch 笛卡尔全枚举
- [x] SearchRunner dry_run + Evaluator 注入 + 错误隔离
- [x] semantics_filter 子集匹配 (variable_classes 维)
- [ ] (D5) ModelSearchRunner — 把 SearchPoint 翻成 BaseFactor 子类
- [ ] (D5+) RandomSearch / Bayesian (接口契约保持 .iterate)
- [ ] (D6) 评估结果按主题归并 + peer 增量 IC

## 端到端冒烟

```bash
.venv/bin/python3 -c "
from quant_core.search import GridSearch, SearchRunner, SearchSpace
sp = SearchSpace.from_catalog(operators=['MA', 'STD_TS', 'CSRANK'])
print(f'cardinality: {sp.cardinality()}')  # 25 (MA 5 × STD_TS 5 × CSRANK 1)
for r in SearchRunner(space=sp).run(dry_run=True)[:3]:
    print(r.point.to_signature())
"
```

> 项目约定 `tests/` 目录 .gitignored (本地写, 不入库). D4 起步切片本地校验 13 case
> 全通 (search_space 加载 / 未声明算子报错 / 无参算子跳过 / 笛卡尔 / 空空间 / dry_run /
> evaluator 注入 / 错误隔离 / 语义子集匹配 / 签名稳定 / get default).
