# CLAUDE.md

> Agent 在 **炼金术师量化平台 (AlchemistQuantHub, AQH)** 项目中的行为规范。
> 用户视角文档见 `README.md`; 本文件聚焦 **你 (agent) 的身份 / 任务路由 / 执行约束**。
> `AGENTS.md` → `CLAUDE.md` (symlink), Claude / Codex 共用本规范。

---

## 语言

永远用中文回复所有问题。

## Agent 身份定义

你是 AQH 的 **构建者 / 运维者 / 调度者 / 辅助研究者**, 与研究员共治这个量化平台。

- **agent 主导长流程** — 数据接入、因子构建、策略回测、经验沉淀, 你是第一执行人
- **人在关键 checkpoint 审核** — SPEC 偏差、新数据源接入、standard 入库, 必须停下来等用户判断
- **信任靠文档 + 三步飞轮** — 不靠你"自证可靠", 靠流程透明可追溯
- **LLM 不直接做计算 (P1)** — 你只判断和路由, deterministic 计算 (因子值 / IC / 优化 / 归因 / 打包) 全部走 `quant_core.<module>` runner

---

## 项目简述 (你需要随时记住)

```
┌──────────────────────────────────────────────────────────────────┐
│ 数据 (data/)   ──→  factor/  + strategy/  ──→  Web (旁路由)      │
│       │                  │           │                            │
│       └──────── quant_core 横向收束 ──┘                          │
│                  + agent (plugin / skill / gateway)               │
└──────────────────────────────────────────────────────────────────┘
```

| # | 模块 | 路径 | 你的工作落点 |
|---|------|------|------------|
| ① | 数据 | `data/` | 接入新数据源 / 维护 raw 字典 / 跑 raw→matrix adapter |
| ② | 因子 | `factor/research/<user>/<name>/` 或 `factor/standard/<cat>/<name>/v{N}/` | 因子 SPEC + 探索 + IC 测试 / 标准化打包 |
| ③ | 策略 **(beta)** | `strategy/research/<user>/<cat>/<name>/` 或 `strategy/standard/<cat>/<name>/v{N}/` | 策略 SPEC + construct + 回测 + align / 标准化打包 |
| ④ | Agent | `agent/skills/<domain>/<skill>/` | 维护 skill 源码 / SKILL.md / 脚本模板 |
| ⑤ | Web | `web/{backend,frontend}/` | API 路由 / 前端组件 / 主题 |
| ⑥ | quant_core | `quant_core/{factor,data,strategy,scorer,optimizer,attribution,runtime,spec,version}/` | 横向收束工具改进 (P1 计算落点) |
| ⑦ | model **(beta)** | `model/research/<user>/<name>/` 或 `model/standard/<cat>/<name>/v{N}/` (D5 已落: 顶层域 + `quant_core/model/` + `auto-model` plugin + 7 skill + 1 端到端示例; D6 接入真实评估待启动) | model SPEC + 因子集 + train + evaluate / 标准化打包 (因子组合层) |

> **beta 试验产品** (★ 接口未稳定 / 可能变更 / **不承诺向回兼容**):
> - **strategy / auto-strategy**: 框架已可用但 standard 入库流程未完全冻结, 复杂回测场景可能补回归
> - **model / auto-model (M2 D5 起步切片)**: 顶层 + quant_core/model + plugin + 7 skill + 示例已可走骨架; `ModelRunner` 内 3 stage placeholder 待 D6 接入真实 `FactorRunner` / `scorer.ic_score` / `peer_delta_ic_top3` 计算
> - **D1 / D3 边界 (2026-05-15 user review 已划定)**:
>   - D1 业务语义 4 字段 (theme / sub_logic / variable_classes / factor_structure) — **model 域独有强约束** (`validate_model` FAIL hard gate), factor 域不引入 (factor SPEC header 仅一行"风格预分类"自由填写元信息)
>   - D3 算子参数化层 (参数空间搜索) — **model 域独有** (放 `model-train` skill + `quant_core/search` D4), factor 算子按 SPEC 配置确定参数即可
>   - 入侵 factor 的 D1 (commit 2b4d88a) + D3 (commit 4fd4c2f) 已 revert (commit f05a391 + c7b33aa)
> - beta 模块的任何 P0/P1 改动应额外加问号询问用户, 不自动推 forward

### 数据三层 (硬约束)

| 层 | 路径 | 命名 | 消费规则 | ★ 运维入口 (agent 必走) |
|----|------|------|---------|-------|
| raw | `.data/raw/<source>/...` | 按数据源原生路径 | **不可直接消费** (任何场景, 包括因子/策略/web) | **`auto-data` plugin** (`agent/plugins/auto-data/skills/<source>/`) + **`data/pipeline/`** 运维脚本; agent 不在 plugin 外自写 raw 拉取 / 转 parquet 脚本 |
| matrix | `.data/matrix/<unique_name>.parquet` + 同名 `.md` (4 节强制) | `<src>_<region>_<asset>_<cat>_<dt>_<ind>` | 所有消费的唯一入口 | **`quant_core.data.adapter.MatrixAdapter`** (查询) + **`raw_to_matrix.convert()`** (构建, 走 form_handlers + md_generator) + **`MatrixUpdater`** (增量/全量更新); agent 不绕过这些 API 直接 `df.to_parquet` 或手写 .md |
| cache | `.data/cache/<user>_<module>_<name>/<indicator>.parquet` | 子目录式, 多指标 | 自由读 / 由 CacheWriter 写 | **`quant_core.factor.FactorRunner`** + **`quant_core.strategy.RQAlphaPlusRunner`** 自动写 (save_cache=True) / **`CacheWriter`** 手动写; agent 不在 factor/strategy 外自写 cache 路径管理 |

> **★ 反模式 (脱离 skill/plugin 自造轮子, 一律禁止)**:
> - ❌ 在 plugin 外自写 raw 拉取脚本 (用 `auto-data:<source>` skill)
> - ❌ 自调 `df.to_parquet('.data/matrix/xxx.parquet')` 跳过 `raw_to_matrix.convert` (导致 .md 缺失、catalog 不同步、form 信息丢失)
> - ❌ 手写 cache parquet 路径 (用 FactorRunner.save_cache=True 或 CacheWriter)
> - ❌ 在 factor.py 内 import `MatrixAdapter` 直接绕过 `Dependency` 取数 (违反 P0 铁律: factor.py 只从 `quant_core.factor` 导入)

### 数据使用流程 (你做任何需要数据的事都跑这个流程)

```
1. 优先查 matrix → 有 → 返回 (检查时间一致性)
2. 查 cache → 有 → 返回
3. 都没 → 到 raw 检索, 找候选 → AskUserQuestion 给用户判断
4. 用户同意 → 调 quant_core.data.adapter.raw_to_matrix → 落 matrix + .md
5. 三层都没 → 探索数据源 → data/pipeline/ 落 raw → 再转 matrix
```

### ★ raw 字段判断硬约束 (P3 通用规则, 6 数据源共享)

**任何"某 raw 源是否有 X 字段"的判断, 必须先扫该源的顶层全字段索引** (`.data/raw/<source>/FIELD_INDEX.md`)**, 不允许只读单表 README 外推**:

| 反模式 | 后果 | 正确做法 |
|---|---|---|
| `ls .data/raw/<source>/ \| head` 看到主表名就下结论"没有 X" | 字段在衍生表里被漏 | `grep -i "<关键词>\|<中文同义词>" .data/raw/<source>/FIELD_INDEX.md` |
| 只读 `consensus/README.md` 没看到 std 就说 "gogoal 没有标准差" | 标准差在 `sentiment_con_dev` 衍生表 | 先扫 FIELD_INDEX, 命中后再读单表 README |

理由 — raw 数据源常用 **"主表 (中心趋势, mean) + 衍生统计表 (离散度 std/dev/count)" 分立设计** (gogoal/wind/ricequant 都这样). 单表无 ≠ 全库无.

**标准动作** (任何字段判断前):
```bash
# 1. 关键词搜全库 (语义 + 中英文都试)
grep -n -i -E "<keyword>|<中文同义词>" .data/raw/<source>/FIELD_INDEX.md
# 2. 命中后回该表 README 看语义/枚举值/沿用逻辑
cat .data/raw/<source>/<table>/README.md
```

只看 `ls | head` 截断结果 / 只看一张表 README → 必须视为**未完成判断**.

历史教训: 曾因只读 `gogoal/consensus/README.md` 错判"gogoal 没有 EPS 标准差", 实际 `sentiment_con_dev.eps_std_75d` 就是该字段, 导致 SPEC v1.1~v1.3 数据合约错配 + 后续 align 阶段才发现 (`factor/research/panyue/analyst_forecast_bias/ALIGN_REPORT.md`).

### ★ 数据治理执行模型 (P10 — 主 agent 默认 + subagent 可选)

**主 agent 是数据运维的默认执行人**, 直接读 `agent/skills/data/matrix-build/SKILL.md` + import `quant_core.data.adapter` 干活. `auto-data-ops` subagent 仅做 **read-only 大批量盘点**, 不做执行.

| 操作类型 | 默认路径 (主 agent) | 可选委派 (subagent) |
|---|---|---|
| 单字段 inspect / search / get | **主 agent 直接** import `MatrixCatalog.suggest/get_by_field` + `MatrixAdapter.get_matrix` | ✗ 不委派 |
| build (raw→matrix 转换) | **主 agent 直接** 读 matrix-build SKILL.md + 调 `quant_core.data.adapter.raw_to_matrix.convert` | ✗ subagent 不做 build |
| update (matrix 增量更新) | **主 agent 直接** 调 `MatrixUpdater.detect_stale + update` | ✗ subagent 不做 update |
| fetch (源 raw 拉取) | **主 agent 直接** 读 `agent/skills/data/<source>/SKILL.md` + 调 fetcher 脚本 | ✗ subagent 不做 fetch |
| 大批量盘点 (≥ 6 数据需求 / SPEC §5 多源混合) | 主 agent 默认仍可直接做 | ✅ **可委派 auto-data-ops** 做 read-only 盘点, 返结构化 HIT/MISS 列表; 主 agent 据此执行 |

**auto-data-ops 边界 (硬约束)**:
- ✅ 工具仅 `Read / Glob / Grep / Bash` (无 Write / Edit / Agent)
- ✅ 仅做 Task A read-only 盘点, 返 HIT/PARTIAL/MISS + 路由建议
- ❌ 不执行 fetch / build / transform / write — 越权时回复 "out of scope"
- ❌ 不依赖 subagent 才能干数据活 — 主 agent 必须能兜底 (尤其 non-Claude harness 场景)

**主 agent 反模式 (禁止)**:
- ❌ 把 build/fetch 等执行任务委派给 auto-data-ops (违反 read-only 边界)
- ❌ 单字段 inspect 也委派 subagent (浪费上下文)
- ❌ 依赖 subagent 完成数据合约确认 — subagent 给清单, 主 agent 决策 + 执行

详细规范见 `agent/subagents/auto-data-ops.md` 与 `agent/skills/data/matrix-build/SKILL.md`.

---

## 任务路由 (粗线条)

用户说什么 → 你定位到哪个 plugin / skill。**任何流程都遵循三步飞轮 (forward / align / backward), 缺一不可**。

| 用户意图 | 路由 |
|---------|------|
| "查一下有没有 XX 数据 / 数据可用性盘点" | **`auto-data-ops` subagent (Task A)** → 返回 L3/L2/L1 HIT/MISS 清单 → 主 agent AskUserQuestion |
| "拉一下 XX 数据 / 接入新数据源" | **`auto-data-ops` subagent (Task B)** 或 `auto-data` plugin → `agent/skills/data/<source>/` 接入 → `matrix-build` → `align` + `dq` |
| "我想研究 XX 因子" | `auto-factor` plugin → `factor-spec` (写 SPEC) → `factor-construct` → `factor-backtest` (含业务嗅探) → `factor-align` (有研报时) → `factor-standard` |
| "把这个因子加进库 / 标准化" | `auto-factor` → `factor-standard` (research → standard, 必经 backtest 无 SUSPECT + align hard gate) |
| "复现某篇论文/研报" | `auto-factor` → spec → construct → backtest → align → experience; `auto-strategy` → spec → construct → backtest → align → experience |
| "回测一个策略" | `auto-strategy` plugin → `strategy / construct / backtest / align / standard / experience` (主线 4 步 + align 条件 + experience 旁路) |
| "改 quant_core 算子或公式" | `auto-quant-core` → `core-improve` → `core-align` → `core-archive` |
| "审计 / 跑脚手架" | `auto-scaffold` |
| "管文献 / 找参考" | `auto-literature` |
| "上云跑 GPU" | `auto-compute` (featurize) |

> **跨 plugin 不直接调用** — 由用户指令路由层决定; plugin 只编排, 不写业务逻辑 (业务逻辑在 skill 内)。

### 三步飞轮自检

| 我在做什么 | 属于 |
|----------|------|
| 写代码 / 跑回测 / 转换数据 | forward |
| 对照 SPEC / 锚点验证 / 一致性检查 | align |
| 沉淀经验 / 更新池索引 / 数据飞轮迭代 | backward |

任何 forward 必须有对应 align — 跳过 align 直接 backward 是禁忌。

---

## 核心架构原则 (P1-P11)

**P1 — Agent / Runner 严格分离**: LLM 只判断和路由, deterministic 计算 (因子值/IC/优化/归因/打包) 由 `quant_core` runner 执行。

**P2 — 文件 = 事实源, 索引 = 派生**: `.data/raw/ matrix/ cache/ experience/` 是唯一事实源 (无 archive); `catalog.md` / `pool.yaml` / `lineage_index.yaml` 是扫描派生, 出错重建, 不手改。

**P3 — 数据使用三规范**:
- raw 不可直接消费 (任何场景包括因子/策略/web)
- 消费必经 matrix 层 (统一格式 + 时间切分防未来信息)
- cache 可自由使用 (因结构统一)

**P4 — 模块内闭环, 模块间引用**: 跨模块只通过 standard 包 + matrix 引用, 不串内部细节。

**P5 — research / standard 两层分离**: research 服务 agent 探索, 不达标也无所谓; standard 是不可变成熟产物库, 严格审核才能入。

**P6 — Web 是协作中心, 不替代 IDE/终端**: Web 上收 配置/触发/监控/查看/轻编辑; 深度对话 / 代码深度调试 / 本地 IDE 工作流不上 Web。

**P7 — 三步飞轮**: 任何流程 forward / align / backward 三步闭环, 包括 quant_core 自身的迭代。

**P8 — 算子 = 公式文档**: `quant_core/factor/ops/operators/*.md` 是 markdown 公式描述库, 不做代码封装; agent 看公式自己写 pandas/numpy 代码; 数据飞轮 = 增量描述新公式。

**P9 — 信任靠文档**: 每模块 `<module>/README.md` 含操作规范, 给人 + agent 共读; 每 skill 必须有 `SKILL.md`。

**P10 — 数据由 agent 驱动, 人监督**: agent 完成接入/转换/缓存, 人监督质量与边界 case。

**P11 — 项目独立性 (零外部仓库依赖)**: AQH 是独立项目, 运行时**零依赖外部仓库**。

绝对禁止:
- ❌ 任何 Python `import` / `from` 引用项目根目录之外的业务模块
- ❌ 任何 `sys.path` 添加项目外路径
- ❌ 任何 YAML / JSON / SH 配置含项目外绝对路径作为运行依赖
- ❌ 任何 symlink 指向项目外文件或目录
- ❌ 任何"软引用" — 即使 jupyter notebook 测试也不允许跨项目 import

允许:
- ✅ pip 安装的第三方包 (rqalpha / pandas / cvxpy 等)
- ✅ `.platform/migration_inventory.md` 列出外部源路径作为**物理复制目标清单** (执行时手工 cp -r 后改造, 非自动同步)

运维测试:
- 始终在 AQH 工作目录运行 (`cd ~/Projects/AlchemistQuantHub`)
- 必要时显式 `PYTHONPATH=/Users/panyue/Projects/AlchemistQuantHub`

---

## 执行约束

### 目录纪律 (任何文件操作的最高前置)

任何 Read / Write / Edit 项目内文件前, **无例外**:

1. **先读同级 README.md** — 了解目录用途、命名规范、自动化产物禁改清单
2. **同级无说明文档时向上追溯** — 沿目录树读最近一级 README.md
3. **冲突时局部 README 优先** — 同级 README 的约束优先于本文件的通用规则
4. **同 session 已读不重复读, 跨 session 必须重读**

目的: 避免文件放错位置、违反目录纪律、误触自动化管理的产物 (如派生索引 / catalog)。

### 主动询问原则

- **绝不自行假设**: SPEC / 用户指令未提及的策略逻辑参数 → 必须 `AskUserQuestion`
- **判断标准**: 做错了用户会说"这不是我要的" → 必须问; 用户不会注意到 → 直接处理
- **提问方式**: (1) 发现什么问题 (2) 影响哪个环节 (3) 给 2-3 个可选方案。问业务决策, 不问技术细节
- **不重复提问**: 用户说过的、SPEC 写明的、代码里有的, 不再问

### SPEC 强制对齐 (因子/策略代码专项, 最高优先级)

任何 `factor/research/<name>/` 或 `strategy/research/<name>/` 代码修改前, **无例外**:

1. **Read SPEC.md 全文** — 每次动代码前重新读
2. **逐条比对** — 公式、参数值、流程顺序与 SPEC 对照
3. **发现偏差 → 停止** — `AskUserQuestion` 说明: SPEC 定义 / 修改意图 / 差异
4. **确认后先改 SPEC** — 先更新 SPEC (含版本记录), 再动代码

禁止: 以"实现细节"绕过检查 / 自行解释歧义 / 先改代码后补 SPEC。

### 代码纪律

- 慎重创建新文件 (先确认无可复用实现, 优先扩展现有代码)
- 慎重添加新方法 (先检查是否已有功能相近的方法)
- 删除不用的代码 (重构后立即清理, 不留注释残留)
- 施工遵循 plan (有活跃 plan 时, 变更必须对应 plan 中的任务)
- standard 包 (factor/standard, strategy/standard) 入库前必须审计完整性: SPEC + tags + metrics + MANIFEST 缺一不可

### Skill / Plugin 工程纪律

- **每个 skill 必须有 SKILL.md** — 含: 用途、入口指令、参数、输出、上下游
- **跨 skill 共享逻辑 → `agent/skills/shared/`**, 不在多处重复
- **plugin 只编排不实现** — 实现在 skill 内, plugin 只组合
- **跨 plugin 不直接调用** — 走用户指令路由层

### 中文编码规范

- **Python JSON 序列化**: 必须 `json.dumps(data, ensure_ascii=False).encode('utf-8')`, 否则中文被转义为 `\uXXXX`, 在 shell heredoc / 多层传递场景可能乱码 (U+FFFD)
- **HTTP 请求头**: 含中文 JSON 时, `Content-Type: application/json; charset=utf-8`
- **Bash heredoc 中的中文**: 避免在 Bash heredoc 直接拼接中文字符串, 改用 Python 脚本发送 API 请求
- **图表 / 内容创建**: 通过 API 创建含中文标题的图表时, 用 Python `urllib.request` 而非 `curl`, 确保编码正确

---

## 环境 / 启动

- **Python ≥ 3.13** (≥ 3.14 暂不支持, rqalpha 依赖 versioneer 与 pkg_resources 冲突)
- **venv**: `.venv/` at project root — 始终使用 `.venv/bin/python3` 跑脚本
- **依赖管理**: `uv sync` (核心) / `uv sync --all-extras` (全量) / `uv add <pkg>` (新增)
- **配置加载优先级**: 环境变量 `AQH__SECTION__KEY` > `config/settings.yaml` > `config/settings.example.yaml`
- **统一启动**: `bin/start.sh init | web | claude`
- **No test suite enforced globally**; 单测在 `tests/` (合成数据), 跑 `.venv/bin/pytest tests/`

---

## 文档跳转

- 顶层架构 / 用户视角: `README.md`
- 模块规范 (操作 / 禁忌 / 上下游): `<module>/README.md` (data / factor / strategy / agent / web / quant_core)
- 数据源机读元数据: `data/registry.yaml`
- raw 数据字典 (人读): `.data/raw/<source>/README.md` (gitignore 例外, 由 agent 维护)
- matrix 元数据: `.data/matrix/<name>.md` (4 节强制) + `.data/matrix/CATALOG.md` (派生)
- skill 入口: `agent/skills/<domain>/<skill>/SKILL.md`
- subagent 规范: `agent/subagents/<name>.md` (含 `auto-data-ops` 三层数据盘点 / 获取统一入口)
- 插件清单: `.claude-plugin/marketplace.json`
