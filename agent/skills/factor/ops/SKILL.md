---
name: ops
description: 算子库维护工具 — 维护 quant_core/factor/ops/operators/*.md 公式 markdown + catalog.yaml 索引。算子=公式描述, 不是代码 wrapper (P8). 触发词：/auto-factor:ops、算子维护、公式新增
argument-hint: [--action build|update|merge|delete|formula-add|formula-update|audit] [operator_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: null  # 非固定阶段, 按需触发
depends-on: []
produces: ["quant_core/factor/ops/operators/*.md", "quant_core/factor/ops/catalog.yaml"]
next: null  # 返回调用方
skip-allowed: false
---

# /auto-factor:ops — 算子库维护

> **核心定位 (P8)**: 算子是**公式 markdown 文档**, agent 看公式自己生成 pandas/numpy 代码. 算子库不是 Python 代码组件库 — 这是 AQH 与传统 quant 平台的关键差异.
>
> **唯一变更入口**: 任何对 `quant_core/factor/ops/operators/*.md` 的创建/修改/删除必须通过此 skill. 读取/引用算子文档不需此 skill, 任何 agent 直接 Read 即可.
>
> **触发场景**: construct 中发现公式描述缺失 / align 暴露算子语义偏差 / 季度审计巡检算子膨胀.

---

## §0 严格的算子收录原则 (P8 + 防膨胀)

> **审慎沉淀**: 算子库的价值不是越多越好, 而是**每条都经得起教科书/研报检验**. 简单 pandas 调参不应进入算子库.

### 0.1 收录门槛 — 三选一才允许沉淀

新增算子 (build / formula-add) 必须满足以下**任一**条件, 全不满足拒绝沉淀:

| # | 收录条件 | 说明 |
|---|---------|------|
| 1 | **教科书定义** | 在金融工程/统计/计量经济学教科书中有明确数学定义 (如 ATR / EMA / Z-Score / Spearman IC) |
| 2 | **研报标准化** | 至少 2 篇主流卖方研报使用同一算子名 + 同一公式 (如 BARRA 风格因子定义中的 Beta / Volatility / Liquidity) |
| 3 | **领域共识** | 业内公认计算口径, 有社区/官方算子库实现 (如米筐 RQFactor / 通联 alphafactor / WorldQuant Alpha101) |

### 0.2 拒绝沉淀清单 — 这些不进算子库

| 反模式 | 例子 | 应在何处实现 |
|-------|------|------------|
| **简单 pandas 调参** | `df.rolling(20).mean()`, `df.pct_change()`, `df.shift(-1)` | 因子代码内直接写, 不抽算子 |
| **业务参数耦合** | `compute_value_blend(weights=[0.5, 0.3, 0.2])` 含特定权重 | 因子内传参, 不抽算子 |
| **单一因子专属** | `momentum_1m_with_industry_neutral` | 因子内组合 momentum + industry_neutralize, 不抽组合算子 |
| **数据预处理** | `winsorize(0.01)` 单纯调 scipy + 一个阈值 | 因子内传参直接写 |
| **频率/单位耦合** | `annual_volatility(daily=True)` 含 252×√假设 | 算子用 bars 数, 调用方做单位换算 |
| **状态化逻辑** | 累积状态机, class 内部状态 | 不属于算子, 留在策略代码 |

### 0.3 已收录算子的"毕业"判据

某算子被收录后, 若发现以下情况, 应触发 audit 复审:

- 引用次数 6 个月内为零 → 候选删除
- 多个引用方各自传完全不同参数, 命名 / 默认值无共识 → 候选拆分或删除
- 公式描述与实际调用方代码不一致 → 候选公式更新或删除

---

## §1 算子的两种形态: 公式 markdown vs 代码组件

| 形态 | 文件位置 | 说明 | 收录策略 |
|------|---------|------|---------|
| **公式 markdown (主)** | `quant_core/factor/ops/operators/<NAME>.md` | 数学公式 + pandas 等价 + 边界 + 类型签名 + 飞轮注释. agent 看公式生成代码 | 默认形态, **绝大多数算子只到这一步** |
| **代码组件 (例外)** | `quant_core/factor/ops/<module>/<file>.py` | 真正的纯函数 + `@trace_io` + version 注释. **仅在多处调用且需保证位级一致时**毕业为代码 | 高门槛, **只允许少量"标杆算子"毕业** (如 BrinsonBHB / CovEstimator 等需精确数值一致的) |

> P8 设计意图: 把 "维护代码组件" 这种高成本工作降到最低; agent 看公式自己写代码本身就有微小变体的灵活性, 比维护一个超载的公共库更适合研究场景.

---

## §2 七种操作模式

| 模式 | 命令 | 用途 | 默认形态 |
|------|------|------|---------|
| `build` | `--action build` | 创建新算子 | **公式 markdown** (绝大多数情况) |
| `update` | `--action update` | 扩展已有算子 | 改公式 markdown 或代码组件 |
| `merge` | `--action merge` | 因子代码中的本地实现 → 公式 markdown | **公式 markdown** |
| `delete` | `--action delete` | 移除算子 | 同时删 markdown + 可能的代码 |
| `formula-add` | `--action formula-add` | 新增公式条目 (别名/变体) | 公式 markdown |
| `formula-update` | `--action formula-update` | 更新公式 (别名/变体/关联代码组件) | 公式 markdown |
| `audit` | `--action audit` | 季度巡检 + 防膨胀审计 | 全库扫描, 输出报告 |

---

## §3 前置步骤 (所有模式共用)

1. **Read `quant_core/factor/ops/catalog.yaml`** — 了解已有算子全景 (semantic_aliases / category)
2. **Glob `quant_core/factor/ops/operators/*.md`** — 看是否已有同义文档
3. **过 §0.1 收录门槛**: 教科书 / 研报 / 领域共识三选一. 不满足 → **拒绝继续, 用 AskUserQuestion 给替代方案** (因子内直接写)
4. **过 §0.2 反模式清单**: 命中任一 → **拒绝继续**

---

## §4 模式 1: build — 创建新算子

### 4.1 执行流程 (默认走公式 markdown 路径)

#### Step 1: 边界检查 (强制不可跳过)

| # | 规则 | 检查方法 | 不满足 |
|---|------|---------|--------|
| 1 | **过 §0.1 门槛** | 列出对应教科书/研报/算子库引用 | **拒绝** |
| 2 | **过 §0.2 反模式** | 自查不属于反模式 | **拒绝**, 建议因子内写 |
| 3 | **公式可数学化** | 必须能写出 LaTeX 或闭式 pandas 等价 | 拒绝, 重新设计 |
| 4 | **频率无关** | 时间窗口参数为 bars 数, 不含频率假设 | 拒绝, 改 bars |
| 5 | **类型签名清晰** | 输入 / 输出 dtype 明确 (Series / DataFrame / scalar) | 补完后再录 |

#### Step 2: 选定 category

按公式属性归入 catalog.yaml 中的 category:

| category | 适用 | 例子 |
|---------|------|------|
| `time_series` | 单序列时序计算 | REF, MA, EMA, STD_TS, ZSCORE_TS |
| `cross_section` | 同 bar 内横截面计算 | CSRANK, CSZSCORE, INDUSTRY_NEUTRALIZE |
| `arithmetic` | 算术 / 逻辑 | ABS, LOG, SIGN, IF_THEN_ELSE |
| `transform` | 时序变换 | DIFF, PCT_CHANGE, LOG_RETURN |
| `financial` | 财务专属 | TTM, QFA, QFA_TTM |

新 category 必须 AskUserQuestion 由用户授权.

#### Step 3: 写公式 markdown

模板见 `agent/plugins/auto-factor/skills/ops/templates/component.py` (4 节算子模板; 文件名 component.py 是历史命名, 内部按 markdown 4 节 + dataclass 定义). 必含 4 节:

1. **公式** — LaTeX 数学定义
2. **描述** — 一句话语义 + 引用 (教科书/研报)
3. **pandas 等价** — 5-15 行参考实现 (注释清楚边界处理)
4. **类型签名** — `(arg: pd.Series, window: int) -> pd.Series` + 边界 / NaN / dtype 处理

可选第 5 节: **用例** — 在哪些已知因子中被引用.
可选第 6 节: **飞轮** — 如果之后需要扩展, 加什么参数.

#### Step 4: 更新 catalog.yaml

在 `quant_core/factor/ops/catalog.yaml` 中追加:

```yaml
operators:
  - name: <NAME>
    category: <category>
    formula_md: operators/<NAME>.md
    semantic_aliases: [<别名 1>, <别名 2>]
    sources: ["教科书 / 研报名"]
    added_at: "<YYYY-MM-DD>"
```

#### Step 5: 跑同步脚本

```bash
.venv/bin/python3 agent/skills/factor/ops/scripts/catalog_sync.py --check
```

确保 catalog.yaml 与 operators/*.md 一致, 无孤儿文档.

### 4.2 何时毕业为代码组件 (高门槛)

只在以下条件**全部**满足时, 才考虑公式 markdown → 代码组件毕业:

1. **多处引用**: ≥ 5 个独立因子调用同一算子, 各自手写 pandas 实现
2. **数值一致性强需求**: 因子间需要位级一致 (如归因 / 比较实验)
3. **公式复杂**: pandas 等价超 30 行, 重写易出 bug (如 BrinsonBHB / Carino smoothing / WLS Barra)
4. **已存在 6 个月以上的稳定 markdown**: 公式语义已稳定, 不再变动

毕业流程: AskUserQuestion → 用户授权 → 走 `--action update` 在 markdown 中加 `code_module: <path>` 字段, 同步建代码文件.

---

## §5 模式 2-4: update / merge / delete

(沿用 build 的 §0 收录门槛 + §3 前置 + §4.1 步骤)

### 5.1 update — 扩展已有算子

只允许向后兼容修改:

| 变更 | 允许 | 不允许 |
|------|------|--------|
| 新增 keyword 参数 (默认值=旧行为) | ✅ | — |
| 公式增加边界处理子句 | ✅ | — |
| 新增 semantic_aliases | ✅ | — |
| 修改默认值 | ❌ | 拒绝, 走 build 新建 |
| 删除参数 | ❌ | 拒绝, 走 delete + build |
| 改类型签名 | ❌ | 拒绝, 走 build 新建 |

### 5.2 merge — 因子内本地实现 → 算子 markdown

**前提**: 满足 §0.1 收录门槛. **绝大多数本地实现不应被 merge** — 只在 §4.2 毕业条件 (5+ 因子重复) 时考虑.

流程:
1. 用 `scripts/scan_candidates.py` 扫描 `factor/research/*/*/exploration/*.py` 找重复
2. 对每个候选过 §0.1 + §0.2 门槛
3. 满足 → 走 build 流程创建公式 markdown
4. 因子代码可继续保留本地实现 (P8: agent 看公式生成代码自然有变体), **不强制改写引用**

### 5.3 delete — 移除算子

依赖检查强制. 流程同已有 (略).

---

## §6 模式 5-7: formula 操作 + audit

| 模式 | 一句话 | 触发场景 |
|------|--------|---------|
| `formula-add` | 新增公式条目 (canonical 名 + 别名) | construct/spec 中遇到新指标 |
| `formula-update` | 更新条目 (扩展别名 / 改 sources / 关联代码) | 发现新别名 / 公式毕业为代码 |
| `audit` | 季度巡检 + 防膨胀 | 算子条目数超 50 / 用户主动 |

### 6.1 audit 强化 — 防膨胀三检测

```bash
.venv/bin/python3 agent/skills/factor/ops/scripts/audit.py
```

| 检测维度 | 判据 | 处置 |
|---------|------|------|
| **僵尸算子** | 引用次数 6 个月内为零 | 候选删除 |
| **简单调参嫌疑** | pandas 等价 ≤ 3 行且 sources 仅"agent 自录" | 候选删除, 因子内写 |
| **语义碰撞** | 多个算子的 semantic_aliases 重叠 ≥ 50% | 候选合并 |
| **教科书引用缺失** | sources 字段为空或 placeholder | 候选补 sources / 删除 |
| **公式与代码不一致** | 若有 code_module, code 与 markdown 形式偏差 > 10% | 强制同步或删 code_module |

详细审计协议见 `references/formula_and_audit.md`.

### 6.2 季度巡检流程

每季度 (或 catalog 条目数突破 30 / 50 / 100) 触发一次:

1. 跑 `audit.py --scope all` 输出 `logs/ops_audit/<date>.md`
2. agent 读报告, 对每条候选给建议: `delete` / `merge` / `keep` / `补 sources`
3. AskUserQuestion 让用户裁决 candidate `delete` / `merge`
4. 执行 + 同步 catalog.yaml + 记录审计日志

---

## §7 ASK 触发点

- **§0.1 门槛不过** → 列出尝试匹配的教科书/研报/算子库, 询问用户是否手动提供来源依据 / 改在因子内写
- **§0.2 反模式命中** → 明确告知"这是简单 pandas 调参/单因子专属/单位耦合, 不应进算子库", 给出因子内实现示例
- **新 category** → 确认 category 名 + 适用范围
- **代码毕业** → 确认满足 §4.2 5 条
- **delete 有依赖** → 列出依赖因子, 让用户选迁移或放弃
- **audit 候选删除** → 列出依据 (僵尸 / 简单调参 / 引用为零) 让用户确认

---

## §8 配套工具

### scripts/catalog_sync.py

从 `quant_core/factor/ops/operators/*.md` 同步到 `catalog.yaml`. 校验孤儿文档 / 缺失 frontmatter / semantic_aliases 重复.

```bash
python agent/skills/factor/ops/scripts/catalog_sync.py [--check | --update]
```

### scripts/build_parameter_index.py (D3 算子参数化层, Plan E M1)

聚合每个 `operators/<NAME>.md` 顶部 `<!-- AQH-OPS-METADATA -->` 标记后的 yaml 代码块 (`parameters:` 节) → `catalog.yaml#parameter_index` 顶层节. 供 D4 `SearchSpace.enumerate()` 按算子枚举参数搜索点.

**算子 .md 内 yaml block 格式** (示例 MA.md 顶部):

```markdown
<!-- AQH-OPS-METADATA (D3 算子参数化层, schema 1.0.0) -->
```yaml
parameters:
  n:
    type: int
    search_bounds: [3, 5, 10, 20, 60]
    default: 20
    rationale: "短周期 (3-10) 反映短期均线..."
```

# MA — 简单移动平均
...
```

**无可调参数算子** (如 CSRANK 纯横截面 rank) 应显式声明 `parameters: {}`, 表示 "已审过, 无搜索维度", 与"未审过 D3 元数据" 区分.

**用法**:

```bash
# 默认 dry-run 打印聚合结果
python agent/skills/factor/ops/scripts/build_parameter_index.py

# 校验 catalog.yaml#parameter_index 与 .md 一致 (CI 用)
python agent/skills/factor/ops/scripts/build_parameter_index.py --check

# 把聚合结果写回 catalog.yaml
python agent/skills/factor/ops/scripts/build_parameter_index.py --update
```

退出码: 0=PASS / 2=FAIL (--check 模式) / 1=路径错.

### scripts/audit.py

§6.1 防膨胀五维度审计. 输出 markdown 报告.

```bash
python agent/skills/factor/ops/scripts/audit.py [--scope zombie|naive|collision|sources|all]
```

### scripts/formula_lookup.py

按名称/别名/category 查询算子.

```bash
python agent/skills/factor/ops/scripts/formula_lookup.py "ROE"
python agent/skills/factor/ops/scripts/formula_lookup.py --list --category time_series
```

### scripts/scan_candidates.py

扫描因子代码, 识别重复实现 (≥ 5 个因子写同一逻辑) 候选 merge.

```bash
python agent/plugins/auto-factor/skills/ops/scripts/scan_candidates.py factor/research/
```

### scripts/compat_check.py

检测算子实现与 quant_core 版本的兼容性 (signature / 入参语义变化).

```bash
python agent/plugins/auto-factor/skills/ops/scripts/compat_check.py
```

### templates/component.py + references/formula_and_audit.md

- `templates/component.py` — 新算子骨架 (4 节: 公式 / 描述 / pandas 等价 / 类型签名)
- `references/formula_and_audit.md` — 公式书写规范 + 审计原则 (Read-only 参考)

---

## §9 调用方式

```bash
# 公式 markdown 操作 (绝大多数情况)
/auto-factor:ops --action build ZSCORE_TS                       # 时序 z-score
/auto-factor:ops --action update MA --add-alias "moving average"
/auto-factor:ops --action delete deprecated_op
/auto-factor:ops --action formula-add "Sharpe Ratio" --category financial

# 代码组件操作 (高门槛, 只在毕业时使用)
/auto-factor:ops --action update BRINSON_BHB --add-code-module quant_core/factor/ops/financial/brinson.py

# 审计 (季度巡检)
/auto-factor:ops --action audit                              # 全量
/auto-factor:ops --action audit --scope zombie               # 仅查僵尸
/auto-factor:ops --action audit --scope naive                # 仅查简单调参嫌疑

# D3 参数搜索边界维护
/auto-factor:ops --action bounds-update MA                   # 更新 MA.md 内 parameters block + 同步 catalog
/auto-factor:ops --action bounds-update --all-rolling        # 批量补齐所有 rolling 类算子的 search_bounds
```

---

## §10 禁忌

- ❌ **绕过 §0.1 门槛沉淀算子** (没有教科书/研报/算子库依据 → 不录)
- ❌ **沉淀简单 pandas 调参** (`rolling/shift/pct_change` 这种不进算子库)
- ❌ **沉淀单因子专属逻辑** (只有一个因子用 → 因子内写)
- ❌ **公式 markdown 写代码组件级别细节** (markdown 给的是公式 + 参考 pandas, 不是 production 代码)
- ❌ **不更新 catalog.yaml 直接加 .md** (catalog_sync.py --check 会失败)
- ❌ **算子修改不更新 version 注释** (毕业为代码后必须 `# version: N+1`)
