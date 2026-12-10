---
name: aliyun-submit
description: 阿里云成熟产物提交发布与增量更新总入口（已合并原 aqh-factor-update 与原 auto-data:factor-standard 更新职责，并扩展为全资产提交与维护）。仅在用户显式下达提交/发布/更新指令时执行，不嵌入 auto-factor / auto-strategy 研究主线。支持将定版研究脚本（factor/strategy/model）及共享标准数据（matrix/features/pools 的成品与构建脚本）打包至 /lakebase/panyue/submit/ 并执行官方离线校验，以及已提交/标准产物的水位检查与增量更新。触发词：/auto-aliyun:aliyun-submit、提交到 submit、发布因子、发布策略、发布标准数据、更新标准因子。
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# aliyun-submit — 阿里云成熟产物提交发布与增量更新

> **调度原则**：本 skill **不嵌入 `auto-factor` / `auto-strategy` 研究主线**，完全由用户主观显式调度。
> 已合并原 `aqh-factor-update`（公共快照消费与个人隔离更新）与原 `auto-data:factor-standard`（标准因子水位/增量维护）能力，并将提交范围扩展至全品类研究与数据资产。
> 详细增量更新参考见 [reference.md](reference.md)、[examples.md](examples.md) 与 [settings.personal.example.yaml](settings.personal.example.yaml)。

---

## 一、先判别本次意图（提交新版本 vs 增量更新）

| 意图 | 核心动作 | 目标落点 / 边界 |
|---|---|---|
| **A. 新提交 / 修订版发布** | 打包研究脚本与依赖标准数据 → 生成 `MANIFEST.json` 与 SHA-256 → 离线校验 → 输出人工交付申请文本 | `/lakebase/panyue/submit/<category>/<name>/v<N>/`（版本不可覆盖，修订建 `v2`） |
| **B. 已提交 / 标准资产增量更新** | 检查依赖水位、规划增量区间、执行增量更新或个人隔离副本复算 | 公共区只读；个人隔离更新写本人可写区；生产回执需明确授权 |

---

## 二、新提交 / 发布规范（对齐 `/lakebase/public/docs/SUBMISSION_SPEC.md`）

### 2.1 提交目录与分类

```text
/lakebase/panyue/submit/
├── factors/<name>/v<N>/        # 因子研究脚本（standalone，个人算子已内联）
├── strategies/<name>/v<N>/     # 策略研究脚本（standalone）
├── models/<name>/v<N>/         # 模型代码与权重
├── features/<name>/v<N>/       # 共享特征集（已建成品 + 构建脚本一起打包）
├── matrix/<name>/v<N>/         # 共享矩阵（已建成品 + 构建脚本一起打包；提交前与管理员确认准入）
└── pools/<name>/v<N>/          # 共享股票池（已建成品 + 构建脚本一起打包；提交前与管理员确认准入）
```

> 注：管理员现行预留目录为 `factors / features / models / strategies`；若提交 `matrix` 或 `pools` 类共享数据，先确认是放入 `features/` 还是新建 `matrix/`、`pools/` 子目录并与管理员对齐。

### 2.2 版本包必备结构

每个 `v<N>/` 必须包含：
1. **`MANIFEST.json`**（遵循 `/lakebase/public/docs/SUBMISSION_MANIFEST.example.json` 的 `aqh-manual-review/v1` schema：`author`、`category`、`name`、`version`、`dependencies`（含来源/版本/PIT）、`data_range`（含 `as_of`）、`environment`、`entrypoint`、`evidence`、`files` 全量相对路径 + 字节数 + SHA-256）。
2. **`SPEC.md`**（公式、数据/PIT 契约、区间、参数、约束）。
3. **`requirements.lock`**（精确依赖版本，不含凭据/私有 URL）。
4. **`code/`**：
   - 因子/策略：满足 P5 **standalone 铁律**（禁止 import research 内部路径、个人算子经 `quant_core.factor.ops_inline` 自动内联、严禁私人绝对路径或硬编码凭据）。
   - 共享标准数据（`matrix` / `features` / `pools`）：**已建好的数据成品（`data/`，连同同位 `_manifest.json` 与 `README.md`）+ 可复现的构建脚本（`code/`，含数据源/表/过滤/schema 声明）必须一并打包**；`MANIFEST.json` 的 `dependencies` / `data_range` 可直接从 `_manifest.json` 提取，确保规约、状态与血缘在交付链路上零失真。
5. **`evidence/`**：验收样本与关键指标摘要（不含敏感凭据）。

### 2.3 一键打包预检与官方离线校验（必跑）

先使用本 skill 自带的打包预检工具生成符合 `aqh-manual-review/v1` 的完整版本包与 SHA-256 清单（自动拦截明文凭据、软链、research 反向 import、缺数据成品/构建脚本）：

```bash
.venv/bin/python3 agent/skills/aliyun/aliyun-submit/scripts/pack_submit.py \
  --category factors --name <name> --version v1 \
  --code <standalone_script_or_dir> \
  --spec factor/<name>/SPEC.md \
  --data-start 2020-01-01 --data-end 2026-12-03 --as-of 2026-12-03 \
  --out-root <staging_or_submit_root>
```

上传/落盘至 `/lakebase/panyue/submit/<category>/<name>/v<N>/` 后，在 `quant02` 运行管理员官方只读校验脚本（检查目录闭包、日期与必填字段、全量文件 SHA-256、无软链/越界路径、≤ 10,000 文件 / 单文件 ≤ 1 GiB / 总量 ≤ 10 GiB）：

```bash
/lakebase/public/envs/cpu-python/bin/python3.13 /lakebase/public/docs/validate_submission.py \
  /lakebase/panyue/submit/<category>/<name>/v<N>
```

通过（`CHECKSUM_PASS_NOT_APPROVED`）后，保持 `/lakebase/panyue/submit` 权限 `0700`（不改为 `0755`），按 `SUBMISSION_SPEC.md §4` 输出标准人工交付申请文本供用户发送给管理员审核。

---

## 三、已发布快照消费与增量更新（合并自 `aqh-factor-update` & `factor-standard`）

1. **消费公共快照**：先读 `/lakebase/public/DATA_RELEASE.json` 与 `readlink -f /lakebase/public/current`，锁定具体 `releases/<ver>`，核对 `target_date`、`factor_codes` 与 `files`；不修改公共目录。
2. **个人隔离环境增量计划检查**（本地/云上隔离项目）：
   - 先核对 `config/settings.yaml` 的 `paths` 与 `state_db.url` 指向本人可写区（避免误触生产根）；
   - 按需执行 `factor_standard` CLI 查看水位与增量计划（默认只维护 raw score，回测/图表须用户显式要求）：
     ```bash
     .venv/bin/python3 -m data.pipeline.sources.factor_standard.cli status <FACTOR_CODE>
     .venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan <FACTOR_CODE>
     .venv/bin/python3 -m data.pipeline.sources.factor_standard.cli watermark <FACTOR_CODE> --json
     ```
   - 遇到 `init`（历史全量初始化）或重建计划时，先按 `docs/harness/change-accounting-and-gates.md` 算清四笔账并经用户确认后再执行；不自动全池更新、不重建历史、不擅自修改调度。
