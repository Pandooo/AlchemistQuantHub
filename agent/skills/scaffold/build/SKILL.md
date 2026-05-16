---
name: build
description: 全局脚手架生成工具 — 按统一模板创建新的 skill / plugin / factor 池条目 / strategy 池条目 / quant_core 子模块, 自动注册 marketplace.json + 索引. 触发词：/auto-scaffold:build、新建 skill、新建 plugin、脚手架
argument-hint: [--target skill|plugin|factor|strategy|core] [name] [--domain data|factor|strategy|core|scaffold|shared]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on: []
produces:
  - "agent/skills/<domain>/<name>/ (SKILL.md + scripts/ + templates/)"
  - "agent/plugins/<plugin>/skills/<name> -> ../../../skills/<domain>/<name>/ (symlink)"
  - "agent/plugins/<plugin>/marketplace.json (skills 清单注册)"
  - "factor/research/<user>/<name>/ 或 strategy/research/<user>/<cat>/<name>/ (池条目)"
  - "quant_core/<sub>/ (子模块骨架)"
next: /auto-scaffold:audit  # 建完跑 audit 校验
skip-allowed: false
---

# /auto-scaffold:build — 脚手架生成 (forward)

> **核心定位**: AQH 项目所有"新对象"的统一入口. 命名约定 / 目录结构 / SKILL.md frontmatter / marketplace.json 注册 / 索引更新 全部走此 skill 模板化生成, 避免散落手抄.
>
> **强约束**: 任何新建作业**必须**通过 `scripts/build.py` 执行 — 文字描述无强约束力, 脚本是唯一执行通道. 手工 mkdir + 手抄 SKILL.md 会被 audit 标记为不合规.

---

## §1 用途与适用

| target 类型 | 触发场景 | 落地形态 |
|-----------|---------|---------|
| **skill** | 新增一个业务能力 (如 factor/derive 已删, 或新加 strategy/optimize) | `agent/skills/<domain>/<name>/SKILL.md + scripts/ + templates/` + plugin skills/ symlink + marketplace.json 注册 |
| **plugin** | 新增一个业务编排 (实际不常发生 — 当前 8 个 plugin 已覆盖核心模块) | `agent/plugins/<plugin>/{commands,skills,codex-skills}/ + marketplace.json + README.md + .codex-plugin/plugin.json` + 顶层 `.claude-plugin/marketplace.json` / `.agents/plugins/marketplace.json` 注册 |
| **factor** | 新建一个因子研究池条目 | `factor/research/<user>/<name>/SPEC.md + exploration/ + rounds/` + `_path_index.yaml` 注册 |
| **strategy** | 新建一个策略研究池条目 | `strategy/research/<user>/<cat>/<name>/SPEC.md + exploration/ + rounds/` + `_path_index.yaml` 注册 |
| **core** | 新建一个 quant_core 子模块 | `quant_core/<sub>/__init__.py + README.md + tests/` |

---

## §2 命名约定 (强约束)

### 2.1 skill 命名

| 字段 | 规则 |
|------|------|
| `<domain>` | ∈ {`data`, `factor`, `strategy`, `core`, `scaffold`, `shared`, `compute`} |
| `<name>` | 小写连字符 (kebab-case) — 如 `matrix-build` / `dq` / `experience` |
| 入口指令 | `/auto-<plugin-stem>:<name>` (如 `/auto-data:matrix-build`) |

### 2.2 plugin 命名

| 字段 | 规则 |
|------|------|
| 目录名 | `auto-<stem>` (如 `auto-scaffold` / `auto-data`) |
| 命令文件 | `commands/<stem>.md` (与 plugin stem 一致, 如 `scaffold.md` / `data.md`) |
| 主入口指令 | `/<stem>` (如 `/scaffold` / `/data`) |

### 2.3 factor / strategy 池条目命名

| 类型 | 路径模板 |
|------|---------|
| factor | `factor/research/<user>/<name>/` (`<user>` 为 `git config user.name`, `<name>` 小写下划线) |
| strategy | `strategy/research/<user>/<cat>/<name>/` (`<cat>` ∈ {timing, rotation, multifactor, arbitrage, ...}) |

### 2.4 quant_core 子模块命名

`quant_core/<sub>/` 单层小写, 如 `quant_core/factor/` / `quant_core/scorer/`. 不支持 nested 二级.

---

## §3 SKILL.md frontmatter 强制字段

`build` 生成的所有 SKILL.md 都含以下 frontmatter (照搬现有 auto-data / auto-factor 标准):

```yaml
---
name: <skill-name>
description: <一句话用途, 含触发词清单>
argument-hint: [<可选参数说明>]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: forward | align | backward | null
depends-on: [<上游 skill 或前置条件>]
produces:
  - <产物路径模板>
next: /auto-<plugin>:<下一步 skill> | null
skip-allowed: true | false
---
```

不允许偷懒省略字段 — `audit` 会逐字段校验 (§3 第 2 项检查).

---

## §4 模板入口

```bash
# 新建 skill
.venv/bin/python3 agent/skills/scaffold/build/scripts/build.py skill <name> \
    --domain <data|factor|strategy|core|scaffold|shared|compute> \
    --plugin <auto-data|auto-factor|...> \
    --description "<一句话用途>" \
    --phase <forward|align|backward> \
    [--dry-run]

# 新建 plugin (慎用, 当前 7 plugin 已覆盖)
.venv/bin/python3 agent/skills/scaffold/build/scripts/build.py plugin <stem> \
    --description "<一句话用途>" \
    [--dry-run]

# 新建 factor 研究池条目
.venv/bin/python3 agent/skills/scaffold/build/scripts/build.py factor <name> \
    --user $(git config user.name) \
    [--from-doc <doc_id>]   # 关联 .data/literature/ 中的文献

# 新建 strategy 研究池条目
.venv/bin/python3 agent/skills/scaffold/build/scripts/build.py strategy <name> \
    --user $(git config user.name) \
    --category <timing|rotation|multifactor|...>

# 新建 quant_core 子模块
.venv/bin/python3 agent/skills/scaffold/build/scripts/build.py core <sub> \
    --description "<一句话用途>"
```

参数 `--dry-run` 仅打印 plan 不写文件; 默认实写.

---

## §5 模板内容 (templates/)

```
agent/skills/scaffold/build/templates/
├── skill.SKILL.md                 # skill SKILL.md 模板 (含 frontmatter 占位)
├── skill.script.py                # scripts/<skill>.py 最小入口
├── plugin.commands.md             # commands/<stem>.md 主入口模板
├── plugin.marketplace.json        # plugin marketplace.json 模板 (Claude 兼容源)
├── plugin.README.md               # plugin README.md 模板
├── factor.SPEC.md                 # factor/research/<>/SPEC.md 模板
├── strategy.SPEC.md               # strategy/research/<>/SPEC.md 模板
└── core.module.README.md          # quant_core/<sub>/README.md 模板
```

模板内**所有占位变量**用 `{{VAR_NAME}}` 形式 (如 `{{SKILL_NAME}}`, `{{DOMAIN}}`, `{{USER}}`, `{{DATE}}`), `build.py` 用 jinja2-style 字符串替换 (不引入 jinja 依赖, 简单 `str.replace`).

---

## §6 build.py 执行步骤

```
Step 1: 解析参数 + 校验命名 (§2)
Step 2: 检查目标路径是否已存在
        - 已存在 → AskUserQuestion: 覆盖 / 跳过 / 取消
Step 3: 加载对应模板 (templates/<target>.*)
Step 4: 替换占位变量 → 生成目标文件
Step 5: 注册到 marketplace.json (skill 类型) / _path_index.yaml (factor/strategy) / .claude-plugin + .agents/plugins marketplace (plugin)
Step 6: 创建 plugin/skills/ symlink (skill 类型)
Step 7: 重跑 bin/sync_agent_context.py 生成 Codex wrapper/manifest + 输出 build 报告 + 路由 audit
```

---

## §7 ASK 触发点

| 条件 | 行为 |
|------|------|
| 目标路径已存在 | AskUserQuestion: 覆盖 / 跳过 / 取消 |
| domain 不在标准清单 | AskUserQuestion: 列候选 / 取消 |
| plugin 名与现有冲突 | 拒绝 + 给出已有清单 |
| factor/strategy 用户名为空 | 取 `git config user.name`, 失败则 AskUser 输入 |

---

## §8 禁忌

- ❌ **手工 mkdir + 手抄 SKILL.md** (必须走 build.py, audit 会标记不合规)
- ❌ **跳过 marketplace.json 注册** (skill 不在 plugin skills 清单 = 不可见)
- ❌ **创建 nested domain** (只允许单层, 如 `data/` 而不是 `data/raw/`)
- ❌ **用拼音 / 中文做 skill 名**
- ❌ **build 后不跑 audit** (验证脚手架完整性)

---

## §9 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/build.py` | 主入口 | §4 + §6 五种 target 生成 |
| `templates/*` | build 内部 | §5 模板池 |

---

## §10 上下游

- **上游**: 用户意图 (新建 X) / `/auto-factor:spec` 检测到需要新池条目时回调 / `/auto-data:matrix-build` 检测需要新算子时回调 `/auto-factor:ops --action build`
- **下游**: `/auto-scaffold:audit` (建完即审计) / 对应 plugin 的 forward skill (skill 创建后立即可用)
