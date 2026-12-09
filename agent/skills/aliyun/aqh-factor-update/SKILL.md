---
name: aqh-factor-update
description: 指导 AQH 标准因子的公共快照消费、个人隔离环境更新及获授权的生产维护，按真实 factor_standard CLI 检查注册表、依赖水位、增量计划、raw score 和更新回执。适用于因子更新、SM_MKT_CAP、标准因子日更、StateIndex 水位及更新受阻排查；不自动全池更新、不重建历史、不训练模型、不发布公共数据或修改调度。
---

# 因子更新（同事共享版）

版本：1.0.0。将完整 `aqh-factor-update` 文件夹放到本人 `~/.qoder/skills/` 或项目 `.qoder/skills/`。可要求“使用 aqh-factor-update 核对 SM_MKT_CAP 是否需要更新”。本包不附生产配置、业务凭据或因子实现；实际计算依赖获授权的 AQH 项目与其 CPU 环境。

- 命令参数、水位语义、维护风险见 [reference.md](reference.md)。
- 分层使用示例见 [examples.md](examples.md)。
- 个人隔离配置片段见 [settings.personal.example.yaml](settings.personal.example.yaml)，仅供合并到本人项目配置，不覆盖生产文件。

## 1. 先判定用户要哪种“更新”

| 意图 | 默认做法 | 写入边界 |
|---|---|---|
| 看现有因子/获取已发布快照 | 读公共清单，固定 release，消费已发布 code/result | 公共只读；复制到本人目录也需明确范围 |
| 更新本人研究副本 | 本人独立 AQH 项目、私有结果与私有 StateIndex | 获授权后写本人 workspace，不写共享公共区 |
| 生产因子日更/回执重放 | 交由获授权维护者，先核对现有任务、配置、锁和候选根 | 需明确生产维护授权，不默认运行或改调度 |

仅问状态/使用方法时不得启动 update、训练、重算或发布。安装 skill 不代表已获得生产权限。未指定范围时先澄清因子代码、目标日期、环境及允许写入位置。

当前公共消费入口为 `/lakebase/public`；整理时清单是 `2026-12-03-951650593830`，仅 `SM_MKT_CAP`、5 组 Matrix，`automatic_refresh=false`、`source_published=false`。它是历史核验快照，不承诺最新日更。因子注册表更多不代表公共快照均已准入；服务存活不代表水位健康。

## 2. 普通研究员：先消费发布结果

```bash
cat /lakebase/public/DATA_RELEASE.json
readlink -f /lakebase/public/current
```

核对 target_date、factor_codes 和 files，固定真实 release（quant02 可能解析为 `/mnt/lakebase/...`）。读该代的 factor.py、meta.md、score.parquet 与依赖 Matrix 同名 .md；不修改公共 code/result，不把 ExtFactor 链接视为同代正式输入。

研究取数通过 MatrixAdapter/声明的 Dependency，不直接从业务库或 raw 拼凑因子。缺日期/字段时报告具体范围，走数据维护流程，不缩 SPEC 窗口、换供应商、删门禁或伪造水位。

需要将快照复制到本人项目时先确认文件白名单、摘要、目标已有内容与容量，按管理员提供的映射方式将公共 `factors/` 映射到本人 AQH 的 factor code/result 域；不得全盘同步生产 config/state/logs，不把公共目录设成可写结果根。发布切换与复制属于不同操作，本 skill 不自动发布新 current。

## 3. 在本人隔离项目中检查计划

前提：本人工作区已交付 AQH 项目、CPU Python3.13 环境、获批准标准包/Matrix 和本地注册状态。项目缺失/未登记就报告，不能复制生产凭据或全池 rebuild 来补齐。

先核对：项目根、解释器、代码版本、`config/settings.yaml` 中 paths、`state_db.url`、运行环境覆盖，以及解析后的真实路径。`paths.factor.result/analysis` 与状态库必须是本人可写空间；任何软链指向 public/ops/生产根时停止。配置片段和检查方法见 examples。

重要：当前路径解析器与 StateIndex 配置直接读取 settings YAML；不能仅设置 `AQH__...` 环境变量就宣称结果根或状态库已经隔离。默认 example 的状态库可能是本机 PostgreSQL，不等于个人 SQLite，须显式确认。

即使是 list/status/plan 等命令，也会构造 Pipeline 并可能创建结果根；plan 在有 score 但缺 StateIndex 水位时会自动修复登记。因此它们不是严格“零写入 dry-run”。只有确认了写入边界与用户许可才执行；只允许读取公共文件时不启动 Pipeline。

以下在已核验 AQH 项目根执行，使用该项目 CPU 解释器；不使用 GPU 底座替代：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli status SM_MKT_CAP
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan SM_MKT_CAP
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli watermark SM_MKT_CAP --json
```

检查 `mode/reason/start/end`、StateIndex.last_date、score 末日、dependency_end、交易日历和近 60 交易日缺口：
- `update`：有可算增量，再核对授权与依赖。
- `skip`：仅相对于当前依赖水位已到位，不证明最新市场日健康。
- `init`：会触发历史初始化；停止确认区间和资源，不自动当小日更执行。
- `blocked`/`requires_training`/`failed`：停止并报告来源、上游或模型障碍，不绕门禁、不自动训练。

## 4. 获授权后更新显式因子子集

更新前确认没有同根并发 writer、调度任务或未结束回执；记录代码/依赖版本、更新前水位、结果与 StateIndex 的一致备份及资源预算。不能仅靠当前 shell 没有进程认定生产空闲。

建议使用显式名单的严格入口（下例只有一个因子）：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update-all SM_MKT_CAP --strict --parallel 2 --factor-timeout 300
```

只有预计资源适合且并行执行路径已核验时用此参数；`--factor-timeout` 在进程池路径生效，串行路径不提供等价强制超时。不能为“看计划”执行此命令。

默认只更新 raw score，不跑回测。不得使用无名单 update-all、init-all、init --force、--artifact、模型训练或调度 trigger/run 作为普通更新快捷方式。

单因子 `update SM_MKT_CAP` 也是真实入口，但其返回 0 不保证 result.status 成功；维护自动化优先显式名单 + strict。update 不支持 --start/--end/--dry-run；需要日期限制不能编造参数，应选择经批准的初始化/回执流程。

## 5. 验收与生产维护门禁

1. 对照请求名单核查每因子结果，blocked/failed/requires_training/unknown 或缺结果均不能标记成功；skipped 要看 reason，因上游失败而 skipped 不算健康。
2. 再查 status/plan/watermark，确认 raw score 的证券、日期、缺口、依赖上限与 StateIndex 一致，不超实际可见数据；按已批准锚点/确定性验收核对历史段没有意外变化。
3. raw score 是 calc 原始输出；标准化、中性化、IC、分组和回测为独立派生分析，不能把 postprocess 分数拼入原始历史。
4. 本人更新成功不等于公共发布成功；submit/factors 仍为人工审核预留，不能自行切 current 或写公共清单。

生产维护者另需确认当前服务/任务、实际 schedule、显式因子白名单、输入回执摘要、候选根、上代绑定、完成协议和发布审批。真实 `quant_core.scheduler run-receipt --config ...` 可执行通用 argv 阶段，不是单纯查询；只能使用已审核配置，不能从快照标识推导配置路径。旧 run/trigger/daemon 与新回执路径不得混用重跑，具体参考 reference。

任何重建/回退都需单独授权并同时处理结果与 StateIndex；不直接改状态 SQL，不用提高水位掩盖失败，不删除锁或强杀未知任务。GPU 模型训练必须另经 aqh-gpu 队列及研究授权，本 skill 不自动占卡。

## 输出

记录操作层级、本人身份、项目/解释器、代码版本、因子名单、公共 release/目标日期、更新前后 score/依赖/StateIndex 水位、结果摘要、产物位置、阻断原因及未做的发布动作。未运行就写“未执行”；仍运行或状态 partial/unknown 时如实报告。无凭据、无自动 git 提交、无公共调度/权限修改。

## 与 AQH `factor-standard` 的水位口径融合与分工

1. **核心分工**：
   - **本 skill (`aqh-factor-update`)**：负责阿里云 `/lakebase/public` 快照消费、个人隔离项目（`settings.personal.example.yaml`）增量更新以及获授权的云端生产回执维护。
   - **本地 [auto-data:factor-standard](../../data/factor-standard/SKILL.md)**：负责本地/通用 AQH 仓库的标准因子全生命周期运维（全网格 `backtest`/`backtest-all`、`affected-by-matrix`、`plan-model`、Windows 内部 AI 29 因子导出/导入以及每日定时脚本 `bin/factor_daily_maintenance.sh`）。
2. **统一增量水位语义（`plan` / `update` / `watermark`）**：
   - `dependency_end` 取各常规依赖 matrix 的 `max(ann_date)`（轻量索引读取，财务 PIT 不被 `biz_date` 截断）；离散超 5 天时按稀疏标记剔除低频快照后再取 min。
   - **低频原表空档核验**：季报/年报/事件类 OTV 声明式直译字段在最新公告期内全空时，仅当原表在该区间确无非空值才抬升水位；有非空值则保持卡住待 `matrix update`。
   - **任一依赖缺失必须 `blocked`**，绝不 fallback 到 `today()` 伪造水位。
   - **`watermark` 五类状态**：`at_watermark` / `data_bounded` / `lagging` / `blocked` / `no_cache`，并对日频 score 检测近 60 交易日 `recent_gaps`。
3. **必须停下来问用户的业务决策（ASK 触发点）**：
   - 涉及 `--force` 覆盖已有 cache、`repair-registry` 重写运行记录、数据缺失/窗口不足（不得静默缩窗口或换源绕过）、模型类因子缺 checkpoint 需触发训练计划、或未明确授权的并行度/生产发布动作时，均须先经用户明确确认。
