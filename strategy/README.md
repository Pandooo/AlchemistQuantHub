# 策略研究模块 (`strategy/`)

> 个人自用、云上 Lakebase 优先架构（已去掉 `<user>` / `<author>` 层，保留 `<cat>` 分类层：`strategy/<cat>/<name>/`）。
> 本目录对应路标见 [strategy/AGENTS.md](AGENTS.md)；研究流程总控入口 `/auto-strategy`（终点为 `experience` 经验沉淀，不含标准化或自动提交；需交付公共流水线维护时，由用户显式调度 `/auto-aliyun:aliyun-submit`）。

---

## 一、目录结构与本地/云上分工

```text
strategy/                               # 本地代码与 SPEC 事实源（去 <user>，保留 <cat>）
├── AGENTS.md                           # 拐角路标（由 signposts.yaml 生成）
├── README.md                           # 本文档（给人 + agent 共读）
└── <cat>/                              # active / enhancement / rotation / timing / tool
    └── <name>/                         # 每个策略研究独占一目录
        ├── manifest.json               # 机读元信息（pipeline_method / gates 等，入 git）
        ├── SPEC.md                     # 规约（逻辑 / 数据层级合约 / 锚点 / 参数，入 git）
        ├── EVOLUTION.jsonl             # 试验台账（只经 python -m quant_core.evolution 写入，入 git）
        ├── ALIGN_REPORT.md             # 全局 SPEC 对齐审计（可选）
        ├── exploration/
        │   └── strategy.py             # StrategyBase 子类（init / prepare / handle_bar）
        └── rounds/
            └── r{N}/                   # 本地仅回拉轻量报告、净值与指标摘要；全量结果事实源在云上
```

- **云上映射**：`/lakebase/panyue/workspace/aqh/strategy/<cat>/<name>/`（全量 `rounds/r{N}/` 结果事实源落云上；日志/临时文件/临时测试落 `/lakebase/panyue/workspace/aqh/{logs,tmp,tests}/`）。
- **交付区（主线外）**：定版需提交公共流水线维护时，由用户显式调用 `/auto-aliyun:aliyun-submit` 打包至 `/lakebase/panyue/submit/strategies/<name>/v<N>/`。

---

## 二、Git 收录范围

研究目录仅**文档型与代码型文件入 git**，重型运行产物由 `.gitignore` 排除：

| 入库 | 排除 |
|---|---|
| `.py` `.md` `.sh` `.yaml` `.yml` `manifest.json` `EVOLUTION.jsonl` | `.parquet` `.pt` `.npz` `.npy` `.png` `.csv` `.log` `.html` 及除 `manifest.json` 外的 `.json` |

---

## 三、研究主线与三步飞轮（P7）

| 阶段 | 对应环节 | 负责 Skill |
|---|---|---|
| forward | 读报告/思路 + 经验/知识库检索 → `SPEC.md` → 云上数据盘点/构建 → `strategy.py` 构建 → 上云冒烟与正式回测 | `/auto-strategy`（`spec` / `construct` / `backtest`）+ `auto-aliyun`（`aliyun-data-ops` / `aliyun-data-build` / `aliyun-cloud-run`） |
| align | SPEC 对齐审计 + 4 层结果差距归因 + 关口预检 | `auto-strategy:align` + `agent/harness/research_preflight.py` |
| backward（终点） | 成功/失败/理论经验沉淀 + `EVOLUTION.jsonl` 与 StateIndex 刷新 | `auto-strategy:experience` + `knowledge` |

---

## 四、回测引擎与 P13 口径铁律

- **统一回测引擎**：`quant_core.strategy.RQAlphaPlusRunner`（基于 rqalpha 5.x），策略代码继承 `quant_core.strategy.StrategyBase`（实现 `init` / `prepare` / `handle_bar`），数据经 `MatrixDataSource` 注入，策略与底层数据存储解耦。
- **P13 回测口径铁律（禁止绕过）**：
  - **调仓时点**：固定 **T0 出信号 → T+1 收盘（close）调仓**（禁止信号日当日成交，杜绝未来信息）。
  - **交易费率**：固定单边综合费率 **千 1.5（0.0015）**（买卖对称、含印花税、纯比例无最低佣金，由 `RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入）。

```python
from quant_core.strategy import RQAlphaPlusRunner

runner = RQAlphaPlusRunner(use_flat_rate_cost=True)
result = runner.run(
    MyStrategy(),
    start_date="2020-01-01",
    end_date="2026-12-03",
    initial_cash=1_000_000,
    benchmark="000300.XSHG",
)
print(result.summary, result.nav.sharpe)
```

---

## 五、状态管理与红线纪律

1. **状态聚合**：`strategy/<cat>/<name>/manifest.json` + `SPEC.md` + `rounds/r*/_metadata.json` 由 `agent/plugins/auto-strategy/scripts/rebuild_catalog.py` 与 `python -m quant_core.state_index rebuild --type strategy_research` 同步至 StateIndex。
2. **禁止直读原始数据（P3）**：策略只能消费 `matrix` / `pool` / `feature` 或已有因子产物，严禁直读 `.data/raw`、PolarDB 或 `/lakebase/public/data/`。
3. **SPEC 对齐与数据妥协禁令**：动代码前先读 `SPEC.md`；数据缺失/越界严禁擅自缩区间或改超参，先 `AskUserQuestion`。
4. **测试目录纪律**：禁止在 `strategy/` 子目录新建 `tests/`，临时测试统一放根目录 `tests/`（云上放 `/lakebase/panyue/workspace/aqh/tests/`）。
