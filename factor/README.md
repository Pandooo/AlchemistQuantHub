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
│   ├── _tags_schema.yaml              Barra 风格分类配置
│   ├── catalog.yaml                   唯一注册源 (FactorRegistry 派生, 不手改)
│   └── <style>/<factor_name>/         按 Barra 风格分类
│       ├── v{N}/                      版本目录 (不可变)
│       │   ├── factor.py              BaseFactor 子类 (单类, 从 research 拆散)
│       │   └── MANIFEST.json          元信息 (origin/matrix_inputs/upstream_factor_codes/audit_status)
│       └── latest -> v{N}             symlink 指向活跃版本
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

## standard/<style>/<factor_name>/v{N}/ 结构 (强制 3 层 + latest)

```
v{N}/
├── factor.py              BaseFactor 子类 (单类, calc(data) 或 calc(data, *, data_meta=None) 返 pd.Series)
└── MANIFEST.json           元信息 (origin/matrix_inputs/upstream_factor_codes/audit_status)
latest -> v{N}             symlink 指向活跃版本
```

多因子项目入库时拆散为多个独立目录, 按 Barra 风格分配, 不以报告名聚类。版本升级时新建 v{N+1}/, 旧版本保留不可变。

## 算子使用

调 `quant_core/factor/` (BaseFactor)。算子是 markdown 公式描述, 不是封装函数 — agent 看公式自己写 pandas/numpy。完整算子目录: `quant_core/factor/ops/` (34 个公式 markdown)。

## Cache 输出

入库时由 `data/pipeline/sources/factor_standard/` 管线自动跑 FactorRunner 落 cache:

```
.data/cache/factor/<style>/<factor_name>/
├── score.parquet           因子值矩阵 (date × symbol)
├── ic.parquet              IC 时序
├── groups.parquet          分组净值
├── meta.md                 lineage + 指标
└── _registry.json          cache 边界 (init_start/init_end/last_date)
```

cache 路径与 standard 路径对齐 (都是 2 层 `<style>/<factor_name>/`)。

## 注册与派生链

```
factor.py + MANIFEST.json (per-factor 事实源)
  ↓ FactorRegistry.rebuild_catalog()
catalog.yaml (唯一注册源, 聚合身份+状态)
  ↓ rebuild_pipeline_registry()
registry.yaml (管线配置, 派生 schedule/indicators/matrix_inputs; cache 路径从 settings 派生)
```

**触发时机**:
1. `standardize.py` 入库最后一步 — 自动串联 rebuild_catalog → rebuild_pipeline_registry
2. CLI 手动: `python -m data.pipeline.sources.factor_standard.cli rebuild`
3. 两个派生文件均可随时重建, 丢了不怕

## 操作规范 (给 agent / 自己)

1. **research / standard 严格分离**: 不能跨层混放代码或缓存
2. **research 不缓存到 .data/cache/** — 只在 `factor/research/<user>/<name>/rounds/r{N}/results/` 沉淀
3. **standard 入库前必须**: MANIFEST 完整; `research_replication` 需通过 align, `self_built` 需通过 backtest gate, `matrix_derived` 需确认 matrix 字段就绪
4. **入 standard 即自动写 cache**: 管线读 registry → 跑 FactorRunner → 落 `.data/cache/factor/<style>/<factor_name>/`
5. **catalog.yaml 是唯一注册源**: registry.yaml 从 catalog 派生, 不独立维护身份字段; cache 路径不进 registry

## 禁忌

- 禁止 standard 层直接读 raw (必须经 matrix)
- 禁止 research 跨用户 (`<user>/` 隔离)
- 禁止跳过 align 直接 pack (factor-align hard gate)
- 禁止 standard 包内文件残缺 (factor.py + MANIFEST.json 缺一不可)
- 禁止手改 catalog.yaml / registry.yaml (派生文件, 由 rebuild 链重建)

## 上下游

- 上游: `.data/matrix/` (因子计算输入), `quant_core/factor/` (BaseFactor + 算子公式)
- 下游: `strategy/` (策略消费 standard 因子), `web/` 因子模块页面

## 路线图

- M0: 仅骨架 ✅
- M1: quant_core 因子底盘就位 ✅
- M2: 5 个 AAQ 因子物理复制改造 (P11) 演练 (research → standard)
