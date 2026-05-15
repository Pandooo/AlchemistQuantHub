# ⑦ model 模块 (model/) — beta 试验产品

> **status**: M2 起步切片 — D5 顶层域 + quant_core/model + auto-model plugin 落地中
> **接口未稳定 / 不承诺向回兼容**, beta 模块的 P0/P1 改动需额外问号询问用户

## 用途

model 是 **因子组合层** — 把多个 BaseFactor (来自 `factor/standard/`) 通过线性 / 树 / NN /
搜索算法组合成"资产打分器", 输出 `T×N` score matrix 供 strategy 消费。

```
factor/standard/ ──N──→  model/  ──1──→  strategy/ (用 score 替代单因子排序)
                                  └──→  evaluation (peer 增量 IC / 主题归并)
```

**与 factor 的区别**:
- factor: 单一指标公式, 输入 matrix 字段, 输出 T×N 因子值
- model: 多因子组合, 输入因子集 + (可选) raw 字段, 输出 T×N score (打分含训练参数)

**与 strategy 的区别**:
- model: 只产生打分 (asset scoring), 不做选股 / 加权 / 换手控制
- strategy: 接受 model.score (或单因子值), 配 holding rule + portfolio_optimize 输出 weights

## 两层架构 (与 factor / strategy 同构)

| 层 | 路径 | 关注点 |
|---|---|---|
| research | `model/research/<user>/<name>/` | model 探索 — IC + 简单评估, 失败也无所谓 |
| standard | `model/standard/<cat>/<name>/v{N}/` | 标准化 model — 入库需 align 通过 + tags + metrics + MANIFEST |

## 目录结构

```
model/
├── README.md                          本文档
├── research/                          第 1 层
│   └── <user>/<name>/                 每个 model 一目录
│       ├── SPEC.md                    规约 (因子集 / 算法 / 训练窗 / 评估锚点)
│       ├── ALIGN_REPORT.md            全局 SPEC 对齐审计
│       ├── rounds/                    多轮迭代
│       │   └── r{N}/{TRAIN,EVAL,ALIGN}_REPORT.md + results/ + snapshots/
│       └── exploration/
│           ├── model.py               model 代码 (BaseModel 子类)
│           ├── notebook.ipynb         (可选)
│           └── notes.md               (可选)
├── standard/                          第 2 层 (model 库)
│   └── <category>/<name>/v{N}/
│       ├── model.py                   BaseModel 子类
│       ├── SPEC.md
│       ├── tags.yaml                  category/style/horizon/factor_count (与 factor/strategy 对齐)
│       ├── metrics.json               IC/IR/peer_delta_ic (来自 quant_core.model.runner + scorer)
│       └── MANIFEST.json              core_version + 来源因子集 + 审核
└── catalog.yaml                       standard model 库目录 (派生)
```

## 三步飞轮 (forward / align / backward)

| 步骤 | research 层 | standard 层 |
|------|-----------|-----------|
| forward | model-spec → model-construct → model-train → model-evaluate | model-standard (research → standard) |
| align | model-align (本轮 + 全局 SPEC 偏差) | model-standard 内置完整性审计 |
| backward | model-experience (peer 增量 IC + 失败案例沉淀) | catalog.yaml rebuild |

详见 `agent/plugins/auto-model/commands/model.md` 流程总控.

## research/<user>/<name>/ 内部结构 (强制)

与 factor/research, strategy/research 完全同构 (SPEC + rounds + exploration), 便于
agent 复用脚手架。 不同点: rounds 内 `BACKTEST_REPORT.md` 改名 `TRAIN_REPORT.md` +
新增 `EVAL_REPORT.md` (含 peer 增量 IC).

## standard/<cat>/<name>/v{N}/ 结构 (强制)

| 文件 | 作用 | 来源 |
|---|---|---|
| `model.py` | BaseModel 子类 (predict 实现) | research/exploration/model.py 收束 |
| `SPEC.md` | 与 research 一致 (允许版本号升一档) | research/SPEC.md |
| `tags.yaml` | category / style / horizon / training_window / factor_count / market | model-standard skill 写入 |
| `metrics.json` | IC mean/IR/peer_delta_ic_top3 | quant_core.model.runner 输出 |
| `MANIFEST.json` | core_version / source_factors[] / origin / audited_by | model-standard skill 写入 |

## P1 落点

| 操作 | 落点 |
|---|---|
| 模型类型定义 | `quant_core.model.legacy.BaseModel` (类属性 + ModelDependency + predict(data)) |
| 模型计算 | `quant_core.model.runner.ModelRunner.run(start, end, horizons)` |
| 模型注册 | `quant_core.model.registry.ModelRegistry` |
| 搜索空间生成 | `quant_core.search.SearchSpace.from_catalog(operators=...)` (D4) |
| 评估 | `quant_core.scorer` (复用) + `quant_core.model.runner` 提供 peer 增量 IC |

## ★ 反模式

- ❌ 在 model.py 内 import `MatrixAdapter` / `FactorRunner` 直接绕过 `ModelDependency` 取数 — 破坏 P0
- ❌ 把 model 当 strategy 写选股逻辑 (model 只输出 score, 不做 weight allocation)
- ❌ 跳过 align 直接 standard (与 factor/strategy 一致, hard gate)
- ❌ standard 入库不补 source_factors 列表 (做不到与 factor pool 联动)

## 已知耦合问题 (待 review)

D1 业务语义层 4 字段 (theme / sub_logic / variable_classes / factor_structure) 当前
落到 `factor-spec` skill, 与 `factor-standard` 分类功能有重叠, 超出 model 试验
边界. 待用户 review 后决定:
- 回滚: 撤回 factor-spec D1 改动, 不再要求填语义字段
- 收窄到 model/: 仅 model spec 强制, factor spec 不引入
- 合并到 standard: 把语义字段挪到 factor-standard 分类内

详见 `CLAUDE.md` "beta 试验产品" 段.
