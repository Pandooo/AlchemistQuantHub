---
name: workflow-audit
description: 插件工作流语义审计工具 — 对指定 auto-* plugin 执行 14 维度深度审计 (quant_core 耦合 / 缺失集成 / 脚本扩展 / 语义冲突 / 技能边界 / I/O 结构 / P7 飞轮 / P9 经验 / 门控协议 / 产物链 / 跨插件边界 / 文档自洽 / 脚本成熟度 / subagent 职责), 生成富 HTML 报告. 触发词：/auto-scaffold:workflow-audit、工作流审计、语义审计、plugin审计
argument-hint: --plugin <auto-factor-replicate|auto-data|auto-strategy-replicate|...> [--baseline auto-factor-replicate] [--open-dims D1,D2,...|all]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: align
depends-on: ["目标 plugin 存在 + marketplace.json 已注册"]
produces:
  - "logs/plugin_audit_report/<plugin>_workflow_audit_<YYYY-MM-DD>.html (富 HTML 审计报告)"
next: /auto-scaffold:evolve
skip-allowed: false
---

# /auto-scaffold:workflow-audit — 插件工作流语义审计

> **核心定位**: 对指定 auto-* plugin 执行 **工作流级语义审计**, 产出与 `factor_pipeline_audit.html` 同等质量的富 HTML 报告.
>
> **与 scaffold/audit 的关系**: 互补不重叠.
> - `audit` = **基础设施级** (P11/SKILL.md/marketplace/池索引/matrix/standard/cache 7 项确定性检查)
> - `workflow-audit` = **工作流级** (14 维度语义审计, 需 agent 理解设计意图和业务逻辑)

---

## §0 调用入口

```
/auto-scaffold:workflow-audit --plugin auto-strategy-replicate
/auto-scaffold:workflow-audit --plugin auto-strategy-replicate --baseline auto-factor-replicate
/auto-scaffold:workflow-audit --plugin auto-data --open-dims D1,D2,D6
```

| 参数 | 说明 | 默认 |
|------|------|------|
| `--plugin` | 目标 plugin 名 (如 `auto-strategy-replicate`) | 必填 |
| `--baseline` | 对比基线 plugin | `auto-factor-replicate` |
| `--open-dims` | 报告中默认展开的维度 | `all` (首次全展开) |

---

## §1 14 维度审计矩阵

| # | 维度 | 审什么 | 判据详见 |
|---|------|--------|---------|
| D1 | **quant_core 耦合正确性** | skill scripts 是否 inline 了 quant_core 已有能力 | `references/audit_checklist.md` D1 |
| D2 | **遗漏的 quant_core 集成** | 应联动但未联动的 quant_core 模块 | D2 |
| D3 | **脚本/模板/参考扩展需求** | 哪些 skill 缺 scripts/templates/references | D3 |
| D4 | **语义矛盾/逻辑冲突** | SKILL.md 之间或 SKILL.md 与代码之间的不一致 | D4 |
| D5 | **Skill 权责边界清晰度** | 每个 skill 的 I/O 和交付物是否标准化 | D5 |
| D6 | **Plugin I/O 结构** | 输出是否到达正确目录 (参见 directory_semantics.md) | D6 |
| D7 | **三步飞轮 (P7) 覆盖度** | forward/align/backward 三阶段是否全覆盖 | D7 |
| D8 | **经验闭环 (P9) 集成度** | 是否接入 quant_core.experience 读+写双向闭环 | D8 |
| D9 | **CheckPoint/门控协议** | construct 类 skill 是否有 CP0/1/2 及 hard/soft gate | D9 |
| D10 | **产物链完整性** | 事实源 → 派生索引 → cache 链路是否完整 | D10 |
| D11 | **跨 plugin 边界正确性** | 与其他 plugin 交互是否走标准接口 (P4) | D11 |
| D12 | **SKILL.md 交叉引用自洽性** | depends-on/next/produces 链是否一致, 有无死链 | D12 |
| D13 | **脚本成熟度指标** | 以基线对比的覆盖率百分比 | D13 |
| D14 | **subagent 职责边界** | subagent 工具边界和职责是否清晰且不越权 | D14 |

**判据等级**: PASS (合格) / WARN (可接受需改进) / FAIL (阻塞性缺陷) / N/A (不适用)

---

## §2 执行流程

> **完全 agent 驱动** — 无收集脚本, agent 直接通过 Read/Glob/Grep/Bash 分析目标 plugin.

### §2.1 准备

1. 确认目标 plugin 存在: 读 `agent/plugins/common/<plugin>/marketplace.json` 或 `agent/plugins/private/<plugin>/marketplace.json`
2. 提取 skill 列表: `marketplace.json.skills[]`
3. 确认每个 skill 对应 `agent/skills/<domain>/<skill>/SKILL.md` 存在
4. 读基线 plugin 的 `marketplace.json` 获取基线 skill 列表

```bash
# 快速定位
cat agent/plugins/private/<plugin>/marketplace.json
ls agent/skills/<domain>/*/SKILL.md
```

### §2.2 信息收集 (逐 skill)

对目标 plugin 的每个 skill, 依次执行:

**a) SKILL.md 全文阅读**
```
Read agent/skills/<domain>/<skill>/SKILL.md
```
提取: frontmatter (phase / depends-on / produces / next) + 执行流程 + quant_core 引用 + 禁忌

**b) scripts 盘点**
```bash
ls agent/skills/<domain>/<skill>/scripts/ 2>/dev/null
```
对每个 .py 文件, grep 关键信息:
```bash
grep -n "from quant_core\|import quant_core\|def \|class " agent/skills/<domain>/<skill>/scripts/*.py
```

**c) templates + references 盘点**
```bash
ls agent/skills/<domain>/<skill>/templates/ 2>/dev/null
ls agent/skills/<domain>/<skill>/references/ 2>/dev/null
```

**d) 实际代码深读** (针对 scripts/ 中的关键文件)
- 重点关注: runner 调用 / scorer 调用 / 数据加载方式 / 文件写入路径

### §2.3 基线对比

对基线 plugin (默认 auto-factor-replicate) 执行同样的信息收集, 构建对比表:

| 维度 | 基线 (auto-factor-replicate) | 目标 (auto-strategy-replicate) | 覆盖率 |
|------|----|----|-----|
| skills 数 | 7 | 6 | ~86% |
| scripts 总数 | 34 | ? | ?% |
| templates | 10 | ? | ?% |
| references | 6 | ? | ?% |

逐 skill 功能映射:
| 功能 | 基线 skill | 目标 skill | 备注 |
|------|-----------|-----------|------|
| 规约 | factor:spec | strategy:spec | 相同职责 |
| 构建 | factor:construct | strategy:construct | 相同职责 |
| 计算 | factor:backtest | strategy:backtest | 相同职责 |
| 对齐 | factor:align | strategy:align | 相同职责 |
| 入库 | factor:standard | strategy:standard | 相同职责 |
| 算子 | (无独立 skill) | (无) | factor / strategy 仅只读参考 `quant_core/factor/ops` 已有公式 |
| 经验 | factor:experience | strategy:experience | 相同职责 |

### §2.4 逐维度审计

按 `references/audit_checklist.md` 的 14 维度逐条执行. 每维度:

1. 执行检查项 (Read/Grep/分析)
2. 根据判据确定等级 (PASS/WARN/FAIL/N/A)
3. 记录发现详情 (具体位置 + 当前状态 + 应有状态)
4. 生成建议 (改进方向 + 优先级)

**顺序**: D1 → D2 → ... → D14 (按编号顺序, 因为后续维度依赖前面的发现)

### §2.5 交叉审计

在单维度审计完成后, 做三个交叉分析:

**a) 跨 Skill 依赖矩阵**
构建 `quant_core 模块 × skill` 矩阵:
- `●` = 已联动
- `✗` = 本应联动但未联动 (从 D1/D2 发现中提取)
- `NEW` = 建议新增的 quant_core 模块

**b) 数据流全景图**
按 pipeline 顺序, 标注每阶段的:
- 输入来源
- 处理步骤 (✅ 已到位 / ⚠ 部分实现 / ✗ 缺失)
- 输出产物

**c) 路线图优先级**
将所有 FAIL/WARN 发现按优先级分类:
- 立刻 (FAIL 项, 影响闭环)
- 中期 (WARN 项, 能力增强)
- 长期 (增强建议, 生态完善)

### §2.6 报告生成

1. 读 `templates/report_skeleton.html`
2. 按以下顺序填充各 section:
   - `{{PLUGIN_DISPLAY_NAME}}` → 目标 plugin 展示名 (如 "Auto-Model")
   - `{{VERSION}}` → marketplace.json 版本号
   - `{{DATE}}` → 当前日期
   - `{{STATS_SUMMARY}}` → "14 维度, N PASS / M WARN / K FAIL"
   - `{{SCORE_BAR}}` → 14 维度的 PASS/WARN/FAIL 评分条
   - `{{STATS_DASHBOARD}}` → 8 张统计卡片
   - `{{PIPELINE_VIS}}` → Pipeline 可视化 HTML
   - `{{DIMENSION_SECTIONS}}` → 14 个维度的可折叠段
   - `{{DEPENDENCY_MATRIX}}` → quant_core × skill 矩阵
   - `{{BASELINE_COMPARISON}}` → 基线对比表
   - `{{DATA_FLOW_PANORAMA}}` → 数据流全景 (monospace 流程图)
   - `{{ROADMAP_KANBAN}}` → 路线图三栏看板
   - `{{CONCLUSION}}` → 结论性评价
3. 写入 `logs/plugin_audit_report/<plugin>_workflow_audit_<YYYY-MM-DD>.html`

```bash
# 确保目录存在
mkdir -p logs/plugin_audit_report
```

**报告质量基准**: 参考 `logs/factor_pipeline_audit.html` 的信息密度和可视化质量. 每个维度 section 应包含:
- 判定提示框 (PASS=.ao / WARN=.aw / FAIL=.ad)
- 发现详情表 (table)
- 如有建议改进, 附 flow diagram (.fl) 展示"现状 vs 应改"

---

## §3 报告结构规范

### 3.1 统计仪表盘 (8 卡片)

| 卡片 | 颜色 | 内容 |
|------|------|------|
| Skills | --ac | 目标 plugin skill 数 + vs 基线 |
| Scripts | --gn 或 --rd (按覆盖率) | 总脚本数 + vs 基线 |
| Templates | --gn 或 --rd | 总模板数 + vs 基线 |
| References | --gn 或 --rd | 总参考文档数 + vs 基线 |
| quant_core 模块 | --pr | 已联动的 quant_core 模块数 |
| PASS | --gn | PASS 维度数 |
| WARN | --yl | WARN 维度数 |
| FAIL | --rd | FAIL 维度数 |

### 3.2 维度 section (D1-D14)

每个维度 section 结构:
```
[badge D{N}] [标题] [verdict PASS|WARN|FAIL] [expand toggle]
  [判定提示框: 一句话总结]
  [h3: 发现详情]
  [table: 逐项发现]
  [h3: 建议] (如有)
  [flow diagram: 现状 vs 应改] (如有)
```

维度 badge 颜色分配:
| D1-D2 | D3 | D4 | D5-D6 | D7-D9 | D10-D12 | D13-D14 |
|-------|-----|-----|-------|-------|---------|---------|
| b1 b5 | b3 | b4 | b2 b6 | b1 b3 b4 | b5 b6 b2 | b7 b4 |

### 3.3 依赖矩阵

行: quant_core 模块 (按域分组: factor / data / scorer / search / strategy / experience / utils / runtime)
列: 目标 plugin 的每个 skill
标记: `●` 已联动 / `✗` 应联动未联动 (红色背景行) / NEW 建议新增 (粉色背景行)

### 3.4 路线图看板

三栏:
- **立刻** (k-now, 红色左边框): 所有 FAIL 维度的关键修复项
- **中期** (k-mid, 黄色左边框): WARN 维度的改进项
- **长期** (k-far, 绿色左边框): 超出当前范围的增强建议

---

## §4 ASK 触发点

| 条件 | 行为 |
|------|------|
| 目标 plugin 不存在 | AskUserQuestion: 确认 plugin 名 |
| 功能映射不明确 (目标 skill 无法对应基线 skill) | AskUserQuestion: 确认映射关系 |
| 发现疑似 quant_core 应新增的模块 | 在报告中标注 NEW, 不自动创建 (P1: quant_core 需人审) |
| 发现跨 plugin 依赖但对方 plugin 不存在 | 报告中标注, 不 block 审计 |

---

## §5 目录语义速查

参见 `references/directory_semantics.md`. D6 维度审计时必须参照此表.

核心规则:
1. **factor/strategy/data** = 量化脚本、临时研究结果、数据运维脚本
2. **.data** = 重数据, 通过 OSS 共享给团队
3. **artifacts** = 轻量可视化产物中心与路由微服务
4. **quant_core** = 标准化工具箱, 需严格人工审核, **不可接入自动化更新结果**
5. **其他目录** 有清晰边界, 审计时按需查 README.md 确认

---

## §6 禁忌

- ❌ **猜测代码意图** — 不确定某段 inline 代码是否等价于 quant_core API 时, 标 WARN 而非 FAIL
- ❌ **在 quant_core 自动添加代码** — 审计发现的"应新增"模块只记录在报告, 不执行 (P1: quant_core 需人审)
- ❌ **混淆基础审计与工作流审计** — 本 skill 不检查 P11/SKILL.md frontmatter/marketplace schema (那是 scaffold/audit 的事)
- ❌ **跳过维度** — 14 维度全部执行, 不适用的标 N/A
- ❌ **低质量报告** — 每维度至少有判定提示框 + 发现详情表; 不允许空 section
- ❌ **修改目标 plugin 代码** — 审计是只读操作, 唯一写入是报告文件

---

## §7 上下游

### 上游 (谁触发 workflow-audit)
- 用户显式调用 `/auto-scaffold:workflow-audit --plugin <name>`
- build 新 plugin 后自动路由 (初始评估)
- 周期复查 (plugin 达到新里程碑时)

### 下游 (workflow-audit 之后)
- 有 FAIL 项: 路由 `/auto-scaffold:evolve` 处置, 或由用户手动修复后重审
- 全 PASS: 报告归档, 无进一步动作
- 报告供研究员/开发者参考, 指导 plugin 迭代优先级
