# ③ 策略模块 (strategy/)

## 用途

策略两层架构:
- **research** (git 层): `strategy/<author>/<cat>/<name>/` — 一级目录即 research, 探索性策略 (主动量化/资产轮动/指数增强/择时); 个人研究过程不入主仓库 git
- **standard** (数据池层): `.data/strategy/code/` (策略包) + `.data/strategy/result/` (nav/returns/positions) 两域 — RQAlphaPlus 风格 init+handle_bar Class 封装

## 目录

```
strategy/                                git 层 — 整个目录即 research (author 直隔离)
├── README.md                            本文档 (含操作规范 — 给人 + agent 共读)
└── <author>/<cat>/<name>/               (cat: timing/rotation/enhancement/active...; 文档型入 git)
    ├── manifest.json
    ├── SPEC.md
    ├── ALIGN_REPORT.md
    ├── rounds/r{N}/{BACKTEST,ALIGN}_REPORT.md + results/ + snapshots/
    └── exploration/
        ├── strategy.py
        ├── notebook.ipynb
        └── notes.md

.data/strategy/                          数据池层 — standard 唯一落点 (settings paths.strategy.*)
├── code/<category>/<name>/
│   ├── v{N}/                            版本目录 (不可变)
│   │   ├── strategy.py                  Class (init + handle_bar, 继承 quant_core.strategy.StrategyBase)
│   │   ├── SPEC.md
│   │   ├── tags.yaml                    strategy 自有标签 schema (web/backend/strategy_tags_schema.yaml)
│   │   └── metrics.json
│   └── latest -> v{N}
└── result/
    ├── <category>/<name>/               nav/returns/positions.parquet + meta.md (锚定 code v{N})
    └── research/<author>/<name>/        探索期临时结果 (research 为保留字)
```

## git 收录范围 (2026-09-03 起)

research 目录**文档型文件入 git**, 运行产物排除 (`.gitignore` 内 `factor/**` /
`strategy/**` 段):

| 入库 | 排除 |
|------|------|
| `.py` `.md` `.sh` `.yaml` `.yml` + `manifest.json` | `parquet` `pt` `npz` `npy` `png` `csv` `jsonl` `log` `html`, 以及除 `manifest.json` 外的 `json` (`score_summary` / `warnings` / `params` / `leakage_audit` 等逐轮产物) |

`manifest.json` 入库是因为它是 CLAUDE.md 要求的 `pipeline_method` 声明, 由 StateIndex
聚合。模型权重与逐轮结果继续走 handoff-pack 点对点交付, 不入 git。

新增文件类型前先确认它落在哪一侧 —— `.gitignore` 是先 `**` 全排除再按扩展名逐项
放行, 未列入的扩展名默认**不入库**。

## 两层分离的原因

策略研究非标性强, research 层允许探索性构建; standard 层统一为 RQAlphaPlus 接口便于跟踪。

## Private Plugin 边界

策略研究过程同样允许由 private plugin 承载。平台层只约束:

- 输入只能来自 `.data/matrix` / `.data/cache` / 已入库 standard 因子或策略产物
- 中间过程必须写入 `manifest.json#pipeline_method`, 并能被 StateIndex 扫描发现
- 最终入库必须走 `standard` skill, 落 `.data/strategy/code/` (包) 与 `.data/strategy/result/` (结果)
- plugin 只能单向依赖 `quant_core`, 禁止 `quant_core` 反向依赖任意 plugin

## research 内部结构 (强制, 同 factor)

```
manifest.json  SPEC.md  ALIGN_REPORT.md
rounds/r{N}/{BACKTEST_REPORT, ALIGN_REPORT}.md + results/ + snapshots/
exploration/{strategy.py, notebook.ipynb, notes.md}
```

research 层的状态管理:

```
strategy/<author>/<cat>/<name>/manifest.json + SPEC.md + rounds/r*/_metadata.json
  ↓ quant_core.state_index.scanner.scan_research()
.data/state_index.sqlite (StateIndex 统一聚合 pipeline_method + 阶段状态)
```

## standard 包结构 (.data/strategy/code/<cat>/<name>/v{N}/)

```
strategy.py        Class 继承 StrategyBase (init + handle_bar)
SPEC.md            与 research 一致
tags.yaml          category/horizon/asset/turnover (strategy 自有标签 schema)
metrics.json       sharpe/maxdd/turnover/return
```

## 三步飞轮

| 步骤 | research | standard |
|------|---------|---------|
| forward | strategy / construct / backtest | strategy-standardize |
| align | align (7 层审计) | strategy-standard-audit |
| backward | experience | strategy-pool-update |

## 回测引擎

唯一引擎: `RQAlphaPlusRunner` (米筐 rqalpha 5.x 开源, Apache 2.0).
- 数据走 `.data/matrix/*.parquet`, 通过 `quant_core.data.rqalpha_bridge.MatrixDataSource` 适配
- strategy 模块与数据源强隔离; 策略代码 0 数据感知

```python
from quant_core.strategy import RQAlphaPlusRunner

runner = RQAlphaPlusRunner()
result = runner.run(MyStrategy(), start_date="2020-01-01", end_date="2024-12-31",
                    initial_cash=1_000_000, benchmark="000300.XSHG")
print(result.summary, result.nav.sharpe)
```

## standard 示例

```python
from quant_core.strategy.strategy_base import StrategyBase

class SectorRotationStrategy(StrategyBase):
    strategy_code = "SECTOR_ROT_V1"
    tags = {"category": "rotation", "horizon": "month", "asset": "sector"}

    def init(self, context): ...
    def handle_bar(self, context, bar_dict): ...
```

## Cache 输出

`.data/strategy/code/<cat>/<name>/v{N}/` 入库时自动落:
```
{paths.strategy.result}/{category}/{name}/
├── nav.parquet
├── attribution.parquet
├── positions.parquet
└── meta.md (CacheWriter 联动 结果对象 自动写)
```

## 操作规范 (给 agent / 自己)

1. **research / standard 严格分离**
2. **<author>/<cat>/<name>/ 内部结构强制** (与 factor 对齐): SPEC + ALIGN_REPORT + rounds + exploration
3. **standard 必须用 RQAlphaPlus 风格** (init + handle_bar, 继承 StrategyBase)
4. **standard tags.yaml 必须符合 strategy-standard 自有标签结构** (schema 见 web/backend/strategy_tags_schema.yaml)
5. **回测必须经 quant_core.strategy.BacktestRunner**, 不直接调底层引擎
6. **standard 入库 → 自动写 `{paths.strategy.result}/{category}/{name}/`**
7. **research manifest 是流程路由事实源**: `pipeline_method` 记录由哪个 private plugin / 哪套方法驱动; StateIndex 从 manifest 扫描聚合

## 禁忌

- 禁止 standard 直接读 raw (必须经 matrix)
- 禁止 research 跨用户 (`<user>/` 隔离)
- 禁止 standard 包内文件残缺
- 禁止跳过 align 直接 standardize

## 上下游

- 上游: `.data/factor/code|result/` (standard 因子消费), `.data/matrix/` (数据), `quant_core/strategy/`
- 下游: `web/` 策略页面, 未来 product 模块 (v5.1+)

## 路线图

- M0: 仅骨架 ✅
- M1: quant_core 策略底盘 + 双引擎一致 ✅
- M2: 5 个 AAQ 策略物理复制改造 (P11) 演练 (carry_cta / 红利低波 / sector_rotation 等)
