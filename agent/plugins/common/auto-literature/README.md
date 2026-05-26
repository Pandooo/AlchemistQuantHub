# Plugin: auto-literature

## 用途

文献运维编排插件 — 管理外部研报 / 文献的获取、筛选和消费, 为中游因子 / 策略研究复现提供素材。

## 结构

```
auto-literature/
├── README.md                    本文档
├── commands/literature.md       /literature 主入口指令 + 路由表
└── marketplace.json             Claude/Codex 自动发现 (含 skills 清单)
```

## skill 清单 (2 个)

skill 物理位置在 `agent/skills/literature/`:

- `literature-screen` — 清单筛选: 拉取增量 → 三层规则筛选 → 通过入 triage / 不通过入 discard
- `literature-review` — 粗读评估: 从 triage 取条目 → 下载正文 → 评估 → 推荐入 research / 不推荐入 discard

共享 Python 模块 (skill 间复用): `agent/skills/literature/literature/`
- `PoolManager` — 三池 CRUD (triage/research/discard); research 池只存候选, 不存研究状态
- `UnifiedCatalog` — gangtise/manual 跨来源统一清单
- `enrich` — manual CSV 字段批量补全 (PDF 元数据 + 规则分类)

## 三池模型

```
[gangtise / manual 上游清单]
        ↓ literature-screen (规则筛选)
   ┌────────────┐    ┌──────────┐
   │  triage    │───▶│ discard  │  (不通过)
   └─────┬──────┘    └──────────┘
         ↓ literature-review (粗读)
   ┌────────────┐
   │  research  │  ──▶ 关联到 factor/research/<n> 或 strategy/research/<n>
   └────────────┘
```

## 数据落点 (.data/literature/)

```
.data/literature/
├── config.yaml             # 筛选规则 (categories_include / min_pages / keywords_exclude)
├── catalog/
│   ├── gangtise/2026.parquet   # gangtise 上游清单 (broker_name, security_codes, tags 等)
│   └── manual/index.csv        # 手动维护清单 (含 strategy_type / data_tags 等元数据; **不**含 linked_strategy / linked_factor — literature 与研究阶段解耦)
├── docs/
│   ├── gangtise/{doc_id}.md    # gangtise 正文 (markdown, agent 下载缓存)
│   └── manual/*.pdf            # manual 正文 (PDF, 用户手工放入)
├── pools/
│   ├── triage.parquet          # 初检池
│   ├── research.parquet        # 研究池 (只存"是否值得研究", 不存研究状态)
│   └── discard.parquet         # 废弃池 (含 discard_phase: screen/review/manual)
└── events/                     # 事件日志 (append-only, 多人安全)
    └── {YYYYMMDD}_{user}_{action}.jsonl
```

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | skill | 说明 |
|---|---|---|
| forward | `literature-screen` | 上游 → triage / discard |
| forward | `literature-review` | triage → research / discard |
| align | (隐式) | screen 三层规则 + review 评估口径在 SKILL.md 显式; agent 严格遵循, 不自行修改 config.yaml |
| backward | (隐式) | research 池条目被 `auto-factor-replicate` / `auto-strategy-replicate` 派发后, 由对应 plugin 在 `factor/research/<n>` 或 `strategy/research/<n>` 留痕; 研究池本身不维护状态 |

## 数据使用流程

```
1. 用户 /literature 看仪表盘 → 三池统计
2. /literature screen → 拉新增清单, 规则筛选 → triage 增量
3. /literature review → triage 中条目逐条粗读, 推荐入 research
4. research 池条目 → 由 auto-factor-replicate / auto-strategy-replicate plugin 派发 worker 复现
```

## 依赖

- 不依赖 quant_core (文献处理纯 I/O + 规则, 无 deterministic 计算)
- 依赖系统命令 `pdfinfo` / `pdftotext` (仅 enrich.py 用; screen/review 不强依赖)
- 依赖外部下载客户端 (gangtise client 等; 在 review skill 中按需调用, M2 接入)

## 状态

- ✅ M2 物理迁移自 AAQ (auto-literature plugin + skills + literature/ Python 包) + P11 改造完成
- ⬜ M2.5: gangtise client 接入 (下载正文)
- ⬜ M3: web 文献库页面 + 三池仪表盘 + worker 派发联动 auto-factor-replicate / auto-strategy-replicate
- ⬜ 后续: OSS 同步 (按 `feedback_oss_defer` 推迟到完整交付后再做)

## 与其他 plugin 的关系

- `auto-factor-replicate` / `auto-strategy-replicate`: research 池条目派发到对应 plugin 的 spec/construct skill 启动复现
- `auto-data`: 评估时若发现需要新数据, 通知 auto-data 拉 raw + 转 matrix
- `auto-scaffold`: 全局脚手架可统一查询 literature 池状态作为研究入口
