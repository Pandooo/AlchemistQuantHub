# 项目目录 I/O 语义速查

> workflow-audit D6 维度的参考文档. agent 审计时按此表判断 plugin I/O 路径是否合理.

---

## 目录语义表

| 目录 | 语义 | 可写方 | 可读方 | 自动化写入? | 审计要点 |
|------|------|--------|--------|------------|---------|
| `factor/research/<user>/<name>/` | 因子研究 — 脚本 + SPEC + 探索产物 | agent (spec/construct/backtest) | agent + 人 | Yes | 临时研究产物, 不达标也无所谓 |
| `factor/standard/<style>/<name>/v{N}/` | 因子成熟产物库 — 不可变版本包 | standardize.py (原子事务) | FactorRegistry / 所有消费方 | Yes (脚本化) | P5: 必须严格审核才能入; 禁止手动 cp/mv |
| `model/research/<user>/<name>/` | 模型研究 — 同因子 | agent (spec/construct/train/evaluate) | agent + 人 | Yes | 同 factor/research |
| `model/standard/` | 模型成熟产物库 | standardize_model.py | ModelRegistry | Yes (待建) | 当前为空, auto-model 未实现 |
| `strategy/research/<user>/<cat>/<name>/` | 策略研究 | agent (spec/construct/backtest) | agent + 人 | Yes | 同 factor/research |
| `strategy/standard/<cat>/<name>/v{N}/` | 策略成熟产物库 | standardize 脚本 | StrategyRegistry | Yes | 同 factor/standard |
| `.data/raw/<source>/` | 原始数据 (重, OSS 共享) | data plugin fetcher | raw_to_matrix | Yes | **不可直接消费**; 必须经 matrix 层转换 |
| `.data/matrix/<name>.parquet + .md` | 消费入口 (重, OSS 共享) | raw_to_matrix.convert() | 所有消费方 (factor/model/strategy/web) | Yes | 唯一消费入口; .md 4 节强制 |
| `.data/cache/<indicator>.parquet` | 计算缓存 (重, OSS 共享) | Runner (save_cache=True) / CacheWriter | 自由读 | Yes (runner 自动) | 不手写路径; 不在 factor/strategy 外创建 |
| `.data/experience/<domain>/<user>/` | 经验库 | experience skill | ExperienceRetriever | Yes | domain 隔离 (factor/strategy/model/shared) |
| `web/backend/` | Web API 路由 | web skill / 人 | 浏览器 | Yes | 旁路由, 不替代 IDE/终端 |
| `web/frontend/` | Web 前端组件 | web skill / 人 | 浏览器 | Yes | 同上 |
| `quant_core/` | 标准化工具箱 | **仅人工审核后** | 所有 runner / skill / pipeline | **No** | P1: agent 不自动写; 需求记录后人审 |
| `agent/skills/<domain>/<name>/` | skill 源码 | build skill / 人 | agent runtime | Yes | 每 skill 必有 SKILL.md |
| `agent/plugins/<common\|private>/<auto-*>/` | plugin 编排层 | build skill / 人 | agent runtime | Yes | marketplace.json + commands/ + skills/ (symlink) |
| `agent/subagents/` | subagent 定义 | build skill / 人 | agent runtime (Agent tool) | Yes | 每 subagent 一个 .md 定义 |
| `data/pipeline/` | 数据管线配置 | standard skill / data skill | pipeline runner | Yes | registry.yaml 等派生配置 |
| `logs/` | 审计/运维报告 | 审计 skill | 人 | Yes | 富视觉报告 (HTML); 不存机读 JSON (那在 .platform/) |
| `.platform/scaffold_reports/` | 基础设施审计 | scaffold audit skill | 人 + evolve skill | Yes | 机读 JSON + 人读 MD |
| `config/` | 项目配置 | 人 / 初始化脚本 | 所有模块 | Rare | settings.yaml 优先级低于环境变量 |
| `tests/` | 测试代码 | 人 | pytest | Manual | 合成数据, 不依赖 .data/ |

---

## 关键约束 (审计时必查)

### 绝对禁止的写入
| 目标 | 禁止来源 | 原因 |
|------|---------|------|
| `quant_core/` | 任何 auto-* plugin 的自动化脚本 | P1: 工具箱需人审, 不接受自动化更新 |
| `.data/raw/` | 因子/模型/策略代码 | P3: raw 不可直接消费, 更不可被研究代码写入 |
| `factor/standard/` | 非 standardize.py 路径 | P5: 入库必须走 10 步原子事务 |
| 其他 plugin 的 `agent/skills/` | 跨 plugin skill 脚本 | P4: 模块间引用不串内部细节 |

### 重数据路径约束
| 判断 | 正确 | 错误 |
|------|------|------|
| parquet 数据文件 | `.data/` 目录下 | `factor/` `model/` `strategy/` 等 git 追踪目录 |
| 临时计算产物 | `rounds/r{N}/` (研究) 或 `.data/cache/` | 根目录散落 |
| 图表/报告 | `rounds/r{N}/` 或 `logs/` | quant_core/ |

### 目录消费链 (审计产物流向)
```
数据链:
  .data/raw/ → raw_to_matrix → .data/matrix/ → factor/model/strategy 消费

因子链:
  factor/research/ → [spec→construct→backtest→align] → factor/standard/ → .data/cache/factor/

模型链:
  model/research/ → [spec→construct→train→evaluate→align] → model/standard/ → .data/cache/model/

策略链:
  strategy/research/ → [spec→construct→backtest→align] → strategy/standard/ → .data/cache/strategy/

经验链:
  研究过程 → .data/experience/<domain>/ → ExperienceRetriever 检索 → 下次研究
```
