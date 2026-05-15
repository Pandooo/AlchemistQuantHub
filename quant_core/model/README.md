# quant_core.model — model 计算 + 编排核心 (M2 D5 起步切片, beta)

> **beta 试验产品**, 接口未稳定不承诺向回兼容. 详见 `model/README.md` 与 `CLAUDE.md` "beta 试验产品" 段.

## 模块定位

```
agent/skills/model/<skill>/  ──编排──→  quant_core.model  ──委托──→  quant_core.{factor, scorer, search}
                                            │
                                            └──→  model/{research,standard}/<name>/model.py (BaseModel 子类)
```

## 公开接口

| 类别 | 接口 | 用途 |
|---|---|---|
| 声明 | `BaseModel`, `ModelFactorDep`, `ModelMetadata` | model.py 的唯一范式 (类比 BaseFactor) |
| 计算 | `ModelRunner.run(start, end, horizons)` → `ModelResult` | 4 stage: materialize → normalize → predict → evaluate |
| 注册 | `ModelRegistry.discover() / .load(model_code, layer)` | research + standard 双层发现 |
| 加载 | `load_model_class(path)` | 动态 import model.py (返回首个 BaseModel 子类) |
| 校验 | `validate_model(cls)` (FAIL) / `validate_model_warnings(cls)` (WARN) | model.py 静态合规 |
| 模板 | `DEFAULT_MODEL_TEMPLATE` / `render_default_template(**kwargs)` | model-construct skill 渲染用 |

## D5 边界 vs D6 待接入

| Stage | D5 状态 | D6 接入计划 |
|---|---|---|
| materialize_factors | placeholder, 返回 `{}` | 调 `FactorRegistry.load(dep.factor_code).run(start, end)` 取 `factor_values` |
| normalize | placeholder, 透传 | 调 `quant_core.scorer.transform` 实现 zscore / rank / raw |
| predict | **完整**, 走 `model.predict(factors)` | 不变 (本来就是 model.py 实现) |
| evaluate | placeholder, 返回 NaN IC + `metrics={d5_skeleton:True}` | 调 `quant_core.scorer.ic_score` + 算 peer_delta_ic_top3 |

D5 起步切片完整保证: 接口契约 (signatures + 返回类型 + 字段) 全部稳定, D6 只
替换 stage 内部实现, 不改 ModelRunner 对外签名.

## P1 / P5 / P11 纪律

- **P1**: LLM 不直接做训练 / IC 计算, 必走 ModelRunner. model.py 内只声明 + 实现 predict.
- **P5**: research model 走 `model/research/<user>/<name>/`, standard model 必经 align hard gate 入 `model/standard/<cat>/<name>/v{N}/`.
- **P11**: 零外部仓库依赖 — 仅依赖 quant_core.factor.legacy.Dependency / quant_core.factor.legacy 内部其他符号 (本仓库内).

## D1 业务语义 (model 域独有强约束)

`BaseModel` 4 字段 (theme / sub_logic / variable_classes / factor_structure) 由
`validate_model` **FAIL 级** 强制非空 — model 域独有 hard gate, factor 域不引入
(factor SPEC header 仅保留一行"风格预分类"自由填写元信息). 该边界经 2026-05-15
用户 review 划定, 同期 D1 入侵 factor-spec 已 revert. 详见 `model/README.md`.

## 端到端冒烟

```bash
.venv/bin/python3 -c "
from quant_core.model import BaseModel, ModelFactorDep, validate_model

class TestModel(BaseModel):
    model_code = 'TEST'
    model_name = '冒烟测试'
    author = 'agent'
    version = '0.1.0'
    category = 'test'
    market = 'cn_eq'
    frequency = 'daily'
    description = '冒烟'
    factor_dependencies = (ModelFactorDep('MOM_20', normalize='rank'),)
    def predict(self, factors, data=None):
        return factors.get('MOM_20')

ok, errs = validate_model(TestModel)
print('valid:', ok, '| errors:', errs)
print('signature:', TestModel.semantics_signature())
print('factor_codes:', TestModel.factor_codes())
"
```

## 反模式

- ❌ 在 model.py 内 import `MatrixAdapter` / `FactorRunner` 直接绕过 `ModelDependency` 取数 — 破坏 P0
- ❌ 在 model.py 内做训练 (训练放 model-train skill, 训完回写 hyperparameters)
- ❌ 跳过 evaluate stage 直接 standard 入库 — peer_delta_ic_top3 是 model 的核心评估维度
- ❌ predict() 内部跑 IC 计算 — IC 是 evaluate stage 的事, predict 只输出 score
