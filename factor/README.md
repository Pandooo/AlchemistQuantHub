# ② 因子模块 (factor/)

## 用途

因子两层架构:
- **research** (第 1 层): agent 驱动的因子探索, 关注 IC + 简单因子策略化回测, 不缓存
- **standard** (第 2 层): 标准化因子库, 只关注 IC + 标签化, 入 `.data/cache/`

## 目录

```
factor/
├── README.md                          本文档 (含操作规范 — 给人 + agent 共读)
├── research/                          第 1 层
│   └── <user>/<name>/                 每个因子一目录
│       ├── SPEC.md                    规约 (源/公式/锚点/IC 阈值)
│       ├── ALIGN_REPORT.md            全局 SPEC 对齐审计
│       ├── rounds/                    多轮迭代
│       │   └── r{N}/{BACKTEST,DEBUG,ALIGN}_REPORT.md + results/ + snapshots/
│       └── exploration/
│           ├── factor.py              因子代码 (任意风格)
│           ├── notebook.ipynb         (可选)
│           └── notes.md               (可选)
├── standard/                          第 2 层 (因子库)
│   └── <category>/<name>/v{N}/
│       ├── factor.py                  BaseFactor 子类 (从 research 收束)
│       ├── SPEC.md
│       ├── tags.yaml                  category/style/horizon/capacity (与 strategy 对齐)
│       ├── metrics.json               IC/IR/换手 (来自 quant_core.scorer)
│       └── MANIFEST.json              core_version + 来源 + 审核
└── catalog.yaml                       standard 因子库目录 (派生)
```

## 两层分离的原因

1. research 非标可能不达标, 失败也无所谓
2. 不污染成熟因子库
3. 关注点不同: research 关注"能不能用", standard 关注"标签和质量"
4. agent 角色不同: research 主观参与, standard 客观执行

## 三步飞轮 (forward / align / backward)

| 步骤 | research 层 | standard 层 |
|------|-----------|-----------|
| forward | factor-research / factor-quick-test | factor-standardize (research → standard) |
| align | factor-align (本轮 + 全局) | factor-standard-audit |
| backward | factor-experience | factor-pool-update |

## research/<user>/<name>/ 内部结构 (强制)

```
SPEC.md                   规约 (源/公式/锚点/IC 阈值)
ALIGN_REPORT.md           全局 SPEC 对齐 (跨 round)
rounds/r{N}/
  ├── BACKTEST_REPORT.md   含业务嗅探节 (单调性 / 极端 IC/Sharpe SUSPECT, 阻 standard)
  ├── ALIGN_REPORT.md
  ├── results/             中间产物 + 结果
  └── snapshots/           本轮代码快照
exploration/
  ├── factor.py            因子代码 (任意风格, agent 协助)
  ├── notebook.ipynb       (可选) 测试
  └── notes.md             (可选) 笔记
```

## standard/<category>/<name>/v{N}/ 结构 (强制)

```
factor.py                  BaseFactor 子类 (calc 返 pd.Series, 严格逐 bar)
SPEC.md                    与 research 一致, 强制冻结
tags.yaml                  category/style/horizon/capacity/freshness
metrics.json               IC/IR/换手/覆盖率
MANIFEST.json              core_version + 来源 + 审核状态
```

## 算子使用

调 `quant_core/factor/` (BaseFactor)。算子是 markdown 公式描述, 不是封装函数 — agent 看公式自己写 pandas/numpy。完整算子目录: `quant_core/factor/ops/` (34 个公式 markdown)。

## Cache 输出

`factor/standard/<name>/v{N}/` 入库时, 走 FactorRunner 自动算并落 (子目录式 P3 cache, 全 parquet):
```
.data/cache/<user>_factor_<name>/
├── score.parquet           因子值矩阵 (date × symbol)
├── ic.parquet              IC 时序 (各 horizon 一列)
├── groups_<h>d.parquet     各 horizon 分组净值
├── coverage.parquet        每日 coverage 序列
├── meta.json               机读摘要
└── meta.md                 人读 4 节 (元信息 / 数据规模 / 指标表 / 时间戳)
```

## 操作规范 (给 agent / 自己)

1. **research / standard 严格分离**: 不能跨层混放代码或缓存
2. **research 不缓存到 .data/cache/** — 只在 `factor/research/<user>/<name>/rounds/r{N}/results/` 沉淀
3. **standard 入库前必须**: 通过 align (本轮 + 全局), MANIFEST 完整, tags.yaml 与 strategy 标签结构对齐
4. **入 standard 即自动写 cache**: agent 调 `quant_core.scorer` 算 IC/分组/score 落 `.data/cache/<user>_factor_<name>/`

## 禁忌

- 禁止 standard 层直接读 raw (必须经 matrix)
- 禁止 research 跨用户 (`<user>/` 隔离)
- 禁止跳过 align 直接 pack (factor-align hard gate)
- 禁止 standard 包内文件残缺 (factor.py + SPEC + tags + metrics + MANIFEST 缺一不可)

## 上下游

- 上游: `.data/matrix/` (因子计算输入), `quant_core/factor/` (BaseFactor + 算子公式)
- 下游: `strategy/` (策略消费 standard 因子), `web/` 因子模块页面

## 路线图

- M0: 仅骨架 ✅
- M1: quant_core 因子底盘就位 ✅
- M2: 5 个 AAQ 因子物理复制改造 (P11) 演练 (research → standard)