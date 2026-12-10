# 项目目录 I/O 语义速查

> workflow-audit D6 维度的参考文档. agent 审计时按此表判断 plugin I/O 路径是否合理.

---

## 目录语义表

| 目录 | 语义 | 可写方 | 可读方 | 自动化写入? | 审计要点 |
|------|------|--------|--------|------------|---------|
| `factor/<name>/` | 因子研究 — SPEC + `EVOLUTION.jsonl` + `exploration/` + 本地轻量报告 | agent (`spec`/`construct`/`backtest`) | agent + 人 | Yes | 已去 `<user>` 层；云上 `workspace/<project>/factor/<name>/rounds/rN/` 为计算事实源 |
| `strategy/<cat>/<name>/` | 策略研究 — SPEC + `EVOLUTION.jsonl` + `exploration/` + 本地轻量报告 | agent (`spec`/`construct`/`backtest`) | agent + 人 | Yes | 保留 `<cat>`、已去 `<user>` 层；固定 P13 口径 |
| `/lakebase/public/{matrix,factors,ext_factor,data}/` | 云上公共数据快照（只读优先） | 管理员发布 | 只读消费（先锁定 `DATA_RELEASE.json`） | **No** | 严禁写入或覆盖 |
| `/lakebase/<user>/private/{matrix,pools,features}/` | 云上个人标准数据三层 | `aliyun-data-build`（按 `matrix`/`pool`/`feature` 规则） | 所有研究消费方 | Yes | 云上已废弃 `private/raw/`；命名禁带项目名/轮次号；更新写新版本路径 |
| `/lakebase/<user>/submit/` | 云上人工交付区 | `aliyun-submit`（用户显式调度） | 人工审核与离线校验 | Manual | 不嵌入研究主线；共享数据需打包成品 + 构建脚本 |
| `.data/raw/<source>/` | 本地原始数据（保留承接 API 源） | `auto-data` API 源 skill | `MatrixBuilder` | Yes | **不可直接消费（P3）**; 必须经 matrix 层转换 |
| `.data/matrix/<name>.parquet + .md` | 本地矩阵层（兼容多根读取） | `MatrixBuilder` | 所有消费方 | Yes | .md 4 节强制 |
| `.data/experience/<pipeline>/<user>/` | 研究经验库 | `experience` skill | `ExperienceRetriever` | Yes | 沿用历史目录键（`auto-factor-replicate`/`auto-strategy-replicate`/`auto-scaffold`/`shared`） |
| `artifacts/` | 轻量可视化产物中心与路由微服务 | agent / 人 | 浏览器 (经 `artifacts/server.mjs`) | Yes | 按门类/版本归档, 见 `artifacts/README.md` |
| `quant_core/` | 标准化确定性计算底座 | **仅人工审核 / `auto-quant-core`** | 所有 runner / skill | **No** | P1/P11: 不反向 import `agent.plugins`/`agent.skills` |
| `agent/skills/<domain>/<name>/` | skill 源码 | `plugin-build` / 人 | agent runtime | Yes | 每 skill 必有 `SKILL.md` |
| `agent/plugins/<auto-*>/` | 扁平 plugin 编排层（共 8 个） | `plugin-build` / 人 | agent runtime | Yes | `marketplace.json` + `commands/` + `skills/` (symlink) + `codex-skills/` |
| `agent/harness/` | 路标与前哨门禁单一事实源 | 人 / `sync_signposts.py` | 本地与云上 `AGENTS.md` | Yes | 禁止手工改派生子目录 `AGENTS.md` |
| `agent/subagents/` | subagent 定义 | 人 | agent runtime | Yes | 仅保留 `quant-spec-auditor` / `dependency-report-auditor` |
| `data/pipeline/` | 本地 API 数据源接入脚本 | `auto-data` 源 skill | raw fetcher | Yes | 禁止在此写 matrix 构建脚本 |
| `logs/` | 本地审计/运维报告与运行日志 | 审计/运维脚本 | 人 | Yes | 不入 git；云上日志落 `workspace/<project>/logs/` |
| `config/` | 项目与云上布局配置 | 人 | 所有模块 | Rare | `settings.yaml` / `lakebase_layout.yaml` |
| `tests/` | 本地单测（根目录统一） | 人 / agent | pytest | Manual | 不入 git；禁止在子目录建 `tests/` |

---

## 关键约束 (审计时必查)

### 绝对禁止的写入
| 目标 | 禁止来源 | 原因 |
|------|---------|------|
| `quant_core/` | 任何 auto-* plugin 的自动化脚本 | P1: 工具箱需人审, 不接受自动化更新 |
| `/lakebase/public/` 与 `/lakebase/<user>/private/raw/` | 任何脚本或 agent | 公共区只读；云上已废弃 `private/raw/` |
| `.data/raw/` | 因子/策略代码 | P3: raw 不可直接消费, 更不可被研究代码写入 |
| `/lakebase/<user>/submit/` | 绕过 `aliyun-submit` 的手工拷贝 | 必须经 `pack_submit.py` + `validate_submission.py` 离线校验 |
| 其他 plugin 的 `agent/skills/` | 跨 plugin skill 脚本 | P4: 模块间引用不串内部细节 |

### 重数据路径约束
| 判断 | 正确 | 错误 |
|------|------|------|
| parquet 数据文件 | `.data/` 目录下 | `factor/` `strategy/` 等 git 追踪目录 |
| 临时计算产物 | `rounds/r{N}/` (研究) 或 `.data/cache/` | 根目录散落 |
| 图表/报告 | `rounds/r{N}/` 或 `logs/` | quant_core/ |

### 目录消费链 (审计产物流向)
```
数据链:
  .data/raw/ → raw_to_matrix → .data/matrix/ → factor/strategy 消费

因子链:
  factor/ → [spec→construct→backtest→align] → .data/factor/code/ → .data/factor/result/

策略链:
  strategy/ → [spec→construct→backtest→align] → .data/strategy/code/ → .data/strategy/result/

经验链:
  研究过程 → .data/experience/<pipeline>/ → ExperienceRetriever 检索 → 下次研究
```
