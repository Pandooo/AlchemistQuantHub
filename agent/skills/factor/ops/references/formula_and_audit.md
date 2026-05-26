# ops skill 模式 5-7 详细规范 (formula-add / formula-update / audit)

> AQH 设计 (P8): 算子默认形态是公式 markdown (`quant_core/factor/ops/operators/<NAME>.md`).
> 索引由 `catalog.yaml` 维护, 公式毕业为代码组件是高门槛例外 (SKILL §4.2).

## 模式 5: formula-add — 新增公式条目

### 适用场景

- spec / construct 阶段遇到 catalog.yaml 中未收录的金融指标
- 因子代码使用的计算口径未被记录
- 用户指示补充新的指标定义

### 执行流程

#### Step 1: 过 SKILL §0 收录门槛 (强制)

- §0.1 教科书 / 研报 / 领域共识 三选一才允许沉淀
- §0.2 反模式排除: 简单 pandas 调参 / 业务参数耦合 / 单因子专属 / 频率单位耦合
- 不通过 → AskUserQuestion 给替代方案 (因子内直接写)

#### Step 2: 查重

运行 `scripts/formula_lookup.py "{指标名}"` 检查是否已存在:

- **已存在且定义一致** → 无需操作
- **已存在但缺少别名/变体** → 转 formula-update
- **不存在** → 继续创建

#### Step 3: 创建 operators/<NAME>.md

按 SKILL §4.1 Step 3 模板写公式 markdown, 必含 4 节:

1. **公式** — LaTeX 数学定义
2. **描述** — 一句话语义 + 引用 (frontmatter `sources` 字段)
3. **pandas 等价** — 5-15 行参考实现 (注释清楚边界处理)
4. **类型签名** — `(arg, window) → returns` + 边界 / NaN / dtype

frontmatter 必含 `sources` 字段 (P8 §0.1 收录追溯):

```yaml
---
canonical: <NAME>
category: <time_series | rolling | cross_section | ...>
sources:
  - "Bollerslev (1986) ARCH"
  - "BARRA Risk Model Handbook"
aliases: ["别名 1", "别名 2"]
---
```

#### Step 4: 更新 catalog.yaml

在 `quant_core/factor/ops/catalog.yaml` 对应 category 下加入算子名;
若是新 category, 必须 AskUserQuestion 用户授权后再加.

如果是常用 pandas 表达式 → 同时在 `semantic_aliases` 反向映射注册:

```yaml
semantic_aliases:
  "x.rolling(n).mean()": MA
```

#### Step 5: 一致性校验

```bash
python agent/skills/factor/ops/scripts/catalog_sync.py --check
```

确认: catalog ↔ operators/*.md 一致, 无孤儿 .md, 无别名重叠.

---

## 模式 6: formula-update — 更新公式条目

### 适用场景

- 发现已有指标的新别名 (不同研报使用不同名称指代同一指标)
- 发现新的计算变体
- 公式"毕业"为代码组件, 需更新 markdown 关联代码字段

### 执行流程

1. 用 `scripts/formula_lookup.py` 定位目标条目
2. 编辑对应 `operators/<NAME>.md` (Edit)
3. 如果是"毕业"更新 → 同时在 markdown frontmatter 加 `code_module: quant_core.factor.ops.<module>.<file>` 字段
4. 如果修改了 canonical → 检查其他算子文件 / 因子代码中是否有引用 (全文搜索)
5. 跑 `catalog_sync.py --check` 确认无新增冲突

---

## 模式 7: audit — 审计防止算子膨胀

### 适用场景

- **定期巡检**: 季度/半年度对算子库做一次健康度审计, 防止反复 build/merge 导致冗余堆积
- **catalog 膨胀预警**: 观察到某一类算子 (如 neutralize_*) 数量偏多, 或命名开始混乱时
- **用户主动触发**: "算子库看起来有点乱, 清理一下"

### 核心定位

**audit 是"审计-建议"模式, 不修改任何代码**. 运行后产出一份 Markdown 报告,
agent/用户 review 后通过其它 action (update / delete / formula-update) 执行具体改造, 保留完整变更轨迹.

### 审计三维度

| 维度 | 检测什么 | 数据来源 | 典型产出 |
|------|---------|---------|---------|
| `algorithms` | 代码组件同类高相似度候选 (AQH 中代码组件极少, 通常仅几个毕业算子) | OPS_ROOT 下子目录的 .py | 相似度 > 阈值的函数对, 建议合并或重命名 |
| `semantics` | 代码组件计算语义通用性 | 同上 + AST | 硬编码频率/策略名, rolling 缺 min_periods, 无 version, 有状态依赖 |
| `formulas` | ★ 公式 markdown 健康度 (主审计维度) | `quant_core/factor/ops/operators/*.md` | canonical 冲突, 别名重叠, 变体无决策锚, 关联组件断链, **简单 pandas 调参嫌疑** |

### 执行流程

#### Step 1: 明确审计范围

默认运行全量审计 (`--scope all`). 如果用户只关心某一维度, 可缩小范围:

```bash
python agent/skills/factor/ops/scripts/audit.py --scope all                # 全量 (默认)
python agent/skills/factor/ops/scripts/audit.py --scope algorithms         # 只查代码组件高相似
python agent/skills/factor/ops/scripts/audit.py --scope semantics          # 只查代码组件语义
python agent/skills/factor/ops/scripts/audit.py --scope formulas           # ★ 公式 markdown 全审计
python agent/skills/factor/ops/scripts/audit.py --scope algorithms --min-score 0.7  # 提高阈值
```

#### Step 2: 运行审计脚本

```bash
python agent/skills/factor/ops/scripts/audit.py
```

报告默认写入 `logs/ops_audit/{YYYY-MM-DD}.md`, 终端同时打印 summary.

#### Step 3: Review 报告并分类处理

打开报告, 对每项发现做决策:

| 发现类型 | 处理方式 |
|---------|---------|
| 算子高相似 (同语义) | `/auto-factor-replicate:ops --action update` 扩展保留其一 + `--action delete` 删冗余 |
| 算子高相似 (语义不同但命名混淆) | `/auto-factor-replicate:ops --action update` 改名 + 更新 catalog.yaml 描述 |
| 硬编码频率字面量 | `/auto-factor-replicate:ops --action update` 加 `bars_per_year` 参数 |
| 缺失 `# version: N` 注释 | `/auto-factor-replicate:ops --action update` 补注释 |
| 函数依赖策略特定 token | 回退到因子代码或抽象为通用参数 (视情况 `update` 或 `delete`) |
| canonical 冲突 / 别名重叠 | `/auto-factor-replicate:ops --action formula-update` 归一 |
| 公式关联代码组件断链 | `/auto-factor-replicate:ops --action formula-update` 修正引用或标注"无" |
| 变体过多且无决策锚 | `/auto-factor-replicate:ops --action formula-update` 补充 `**关键决策**` 段或拆分条目 |
| ★ **简单 pandas 调参嫌疑** (pandas≤3 行 + sources 缺失) | `/auto-factor-replicate:ops --action delete` 删除, 让因子内直接写 |
| ★ **僵尸算子** (6mo 0 引用) | `/auto-factor-replicate:ops --action delete` 候选淘汰, 保留 _deprecated/ 痕迹 |

#### Step 4: 决策时主动询问

如果单次审计发现项过多 (> 10 项), 或涉及标准包引用的代码组件, 必须 AskUserQuestion:

- 列出发现清单概要
- 分类 (可立即处理 / 需用户决策 / 需迁移依赖)
- 询问用户想处理哪一类, 避免一次性大规模改动打破已发布的标准包

### 关键规则

- **audit 不修改代码** — 严格只读, 所有改动走其它 action
- **报告留档** — 历次审计报告沉淀在 `logs/ops_audit/`, 用于观察算子库演化趋势
- **假阳性可接受** — 宁可多报 (低阈值) 由 agent 过滤, 不可漏报
- **新字面量纳入检测** — 若发现新的频率/策略关键词, 应在 audit.py 中补充常量
- **每季度审计后必跑** `catalog_sync.py --check` 验证一致性
