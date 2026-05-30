---
name: improve
description: quant_core 改动入口 — 修子模块代码 / 加新 scorer 或 optimizer / 改 BacktestRunner / 添 form_handler / 修 结果对象 schema. 含契约兼容性自检 + 单测 + 模块 README 更新 + 版本 bump 提议. 触发词：/auto-quant-core:improve、改 quant_core、新增 scorer、改 BacktestRunner
argument-hint: "[<submodule>] [--bump major|minor|patch] [--alpha|--beta|--stable]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on: []
produces:
  - "quant_core/<sub>/<file>.py (改动)"
  - "quant_core/<sub>/tests/ (新增/补单测)"
  - "quant_core/<sub>/__init__.py (公开 API 暴露)"
  - "quant_core/README.md (模块职责更新)"
  - "提议: quant_core/version/current.yaml bump"
next: /auto-quant-core:align  # 改完必须 align
skip-allowed: false
---

# /auto-quant-core:improve — quant_core 改动 (forward)

> **核心定位**: quant_core 是横向标准化收束模块, 改动会**影响所有上层** (factor / strategy / data / agent skill). improve 不是简单写代码 — 而是包含 **契约兼容性自检 + 单测 + 文档更新 + 版本 bump 提议** 的工程闭环.
>
> **强约束**: 改 quant_core 后**必须**走 align (跑 standard 包 + cache 复算回归), 跳过 align 直接 archive 是禁忌.
>
> **不重叠的边界**: ops 公式 markdown 按 P8 作为公式文档评审, 本 skill 只管 Python 代码 + Public Interfaces 接口.
>
> **设计底线**: quant_core 更新必须从泛化视角给方案, 默认走静默更新并保持向前兼容。新增能力应以可选参数、能力 registry、兼容层或默认旧行为承载, 不为单一业务场景硬编码专门分支; 旧调用方不改配置、不重算无关产物时, 行为应保持稳定。

---

## §1 适用范围

| 改动类型 | 例子 | 走本 skill |
|--------|------|-----------|
| 新增 scorer | NN scorer 实现, tree scorer 调优 | ✅ |
| 改 BacktestRunner | 修 rqalpha_runner 引擎或新增 BacktestRunner 子类 | ✅ |
| 添 form_handler | matrix 新形态 (如 OHLC bar form) | ✅ |
| 改 结果对象 schema | 新增字段, 修 lineage 强制项 | ✅ |
| 改 raw_loader | 新增 RawSpec / 修 ParquetPartitionLoader | ✅ |
| 改 attribution | 新增 BarraStyle / 修 BHB 闭包 | ✅ |
| 改 optimizer | 新增 cvxpy 约束, 修 MV 协方差估计 | ✅ |
| **改算子公式** (`quant_core/factor/ops/operators/*.md`) | P8 公式文档评审, 不走本 skill ❌ | |
| 修业务因子代码 (`factor/research/`) | 走 `/auto-factor-replicate:construct` ❌ | |
| 修业务策略代码 (`strategy/research/`) | 走 `/auto-strategy-replicate:construct` ❌ | |
| 接入新数据源 | 走 `/auto-data:<source>` ❌ | |

---

## §2 入口脚本

```bash
# 改现有子模块 (主入口)
.venv/bin/python3 agent/skills/core/improve/scripts/improve.py <sub> \
    [--bump major|minor|patch] \
    [--alpha|--beta|--stable]

# 仅做契约自检 (Public Interfaces 是否破坏)
.venv/bin/python3 agent/skills/core/improve/scripts/check_contract.py
```

---

## §3 改动流程

### 3.1 步骤

```
Step 1: 解析意图
        - 用户描述要改什么 → AskUser 确认目标子模块
        - 检查改动是否属于本 skill (排除 ops / 业务代码)

Step 2: 契约影响自检 (★ 关键)
        - 跑 check_contract.py: diff quant_core/__init__.py 与 quant_core/README.md "Public Interfaces" 章节
        - 跑 grep, 反查改动符号在 factor/standard / strategy/standard / agent/skills 中的引用
        - 方案必须先回答: 是否能泛化为模块能力 / 参数 / registry / adapter, 是否默认静默且兼容旧行为
        - 影响范围 → AskUser:
          [1] 不破坏向后兼容 (新增功能 / 修 bug) → minor / patch bump
          [2] 破坏向后兼容 (改签名 / 删字段) → major bump + 写兼容层 / deprecation

Step 3: 改代码
        - 编辑目标文件
        - 新增功能默认不改变旧调用方行为: 新参数必须有兼容默认值, 新产物/新校验不能强制旧流程重算无关结果
        - 单点需求要抽象成泛化接口: 例如 output 控制应覆盖所有产物, 不只为某个具体产物开硬编码开关
        - 必须同步 quant_core/<sub>/__init__.py 公开 API 暴露
        - 任何新增 public 符号必须在 quant_core/README.md "Public Interfaces" 章节列出

Step 4: 单测
        - quant_core/<sub>/tests/test_<feature>.py 至少 1 个 case
        - 跑 .venv/bin/pytest quant_core/<sub>/tests/ 必须全绿

Step 5: 模块 README 更新
        - 改 quant_core/<sub>/README.md (若有) 的"职责 / API / 边界 / 测试"
        - 改 quant_core/README.md "模块职责边界" 表 (若有边界变化)

Step 6: 版本 bump 提议 (写 quant_core/version/current.yaml 的 _proposed 字段, 不直接改, 交给 archive 决定)
        - alpha/beta/stable 相同 → patch / minor / major (按破坏性)
        - alpha → beta / beta → stable 升级独立提议

Step 7: 输出 improve 报告 + 路由 align
```

### 3.2 contract 自检细节 (check_contract.py)

```python
# Public Interfaces 是 quant_core/__init__.py 中暴露的符号 + README.md 列出的 fully-qualified names
# 改动后:
#   - 新增符号 → 仅 minor 即可
#   - 删除符号 → 必须 major + deprecation 注释 (warnings.warn DeprecationWarning)
#   - 改签名 (位置参数 / 必填参数 / 返回类型) → 必须 major + 兼容层 (kwargs forwarding)
#   - 改字段语义 (如 结果对象 新增必填字段) → 必须 major + migration 文档
```

---

## §4 版本 bump 规则

参考 `quant_core/version/current.yaml`:

```yaml
core_version: "1.0.0a6"     # major.minor.patch + alpha/beta 标识
released_at: "2026-05-09"
status: "alpha"
```

| 改动性质 | bump 规则 |
|---------|---------|
| 修 bug (不改接口) | patch (1.0.0a6 → 1.0.0a7) |
| 新增功能 (向后兼容) | minor (1.0.0a6 → 1.1.0a0) |
| 破坏向后兼容 (改签名 / 删字段) | major (1.0.0a6 → 2.0.0a0) + deprecation 注释 |
| alpha → beta | status 升 + minor 重新归零 (1.x.x.alpha → 2.0.0.beta) |
| beta → stable | status 升 + major 重新归零 (1.x.x.beta → 1.0.0.stable) |

> 当前 alpha 阶段 — minor / patch 频繁, major 慎用. **archive 才真正写入 current.yaml**, improve 只写 `_proposed` 字段.

---

## §5 设计兼容条款

| 条款 | 要求 |
|------|------|
| 泛化视角 | 先抽象平台级能力, 再落具体实现；不得为了单个因子、单个数据源、单个产物写专门逻辑。 |
| 静默更新 | 默认参数、默认输出、默认调度必须保持旧行为；新增能力只有显式配置时生效, 且不引入无关重算或额外噪音。 |
| 向前兼容 | 旧 API、旧产物路径、旧配置继续可用；必要语义变化必须提供兼容层、deprecation 说明和版本 bump 提议。 |
| 局部刷新 | 增量/重算优化应按能力组或产物 registry 控制, 避免以单一业务名词污染 core。 |

---

## §6 ASK 触发点

| 条件 | 行为 |
|------|------|
| 用户意图模糊 (没指明改哪个子模块) | AskUser: 列 9 个子模块候选 |
| 需求看起来只服务单一业务场景 | AskUser: 是否抽象成通用能力；默认不接受硬编码方案 |
| 契约影响范围 > 5 处引用 | AskUser: 是否走破坏性改动 + 写兼容层 |
| Public Interfaces 改动但用户未声明 | AskUser: 是否要 major bump |
| 修改 ops markdown 文件 | 拒绝, 作为 P8 公式文档评审另行处理 |
| 修改业务模块代码 | 拒绝, 路由对应 plugin |
| 单测未通过 | AskUser: 修复 / 跳过 (慎用, 标记 audit_status: tests_skipped) |

---

## §7 禁忌

- ❌ **改完不跑 align** (必经 align hard gate)
- ❌ **直接改 quant_core/version/current.yaml** (archive 才能改)
- ❌ **删 Public Interfaces 不写 deprecation** (强制 major + 兼容层)
- ❌ **为单一产物/单一因子硬编码 core 分支** (必须抽象成泛化能力)
- ❌ **新增默认行为导致旧流程多算、多写、报错或重算无关产物** (静默更新优先)
- ❌ **不更新 quant_core/<sub>/__init__.py 公开 API**
- ❌ **不加单测就改 quant_core 代码**
- ❌ **修业务模块代码冒充 quant_core 改动**
- ❌ **修 ops markdown 文件** (P8 公式文档评审, 不走本 skill)

---

## §8 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/improve.py` | 主入口 | §3 步骤总编排 + 提示 |
| `scripts/check_contract.py` | improve 内 / 独立 | §3.2 Public Interfaces 影响范围扫描 |

---

## §9 上下游

- **上游**: 用户意图 (改 quant_core) / `/auto-factor-replicate:backtest` 业务嗅探 SUSPECT 或 `/auto-strategy-replicate:align` 反馈 quant_core bug / `/auto-data:dq` 暴露 align 算法缺陷
- **下游**: `/auto-quant-core:align` (必经) — 验证不破坏现有 standard 包 + cache
