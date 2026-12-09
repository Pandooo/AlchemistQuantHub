# 研究交付 (handoff) — pack / unpack skill 对设计文档

> status: **已审定** (2026-06-11 用户审定, 审定记录见 §11; 按 §10 实施计划施工)
> author: panyue + agent | date: 2026-06-11
> 决策来源: 用户确认 — 数据默认**混合模式** / 落点**独立 skill 对** (不开新 plugin) / **先审设计后实现**

---

## 1. 背景与目标

research 目录 (`factor/<author>/<name>/`、`strategy/<author>/<cat>/<name>/`) 原被整体
gitignore (`.gitignore` 的 `factor/*` / `strategy/*`)，代价是 **研究无法通过 git 分享给
同事** —— 这是本 skill 对最初立项的动机。

> **2026-09-03 修订**: gitignore 策略已改为「文档型入 git、运行产物排除」——
> `.py` `.md` `.sh` `.yaml` `.yml` 与 `manifest.json` 入库，`parquet` / `pt` / `npz` /
> `png` / `csv` / `jsonl` / `log` / `html` 与逐轮 `json` 仍排除 (rounds 计算产物非常重，
> 这部分不入 git 的判断依然成立)。因此本 skill 的定位收窄但未失效: SPEC 与代码同事可
> 直接 pull，**仍需 handoff 交付的是 matrix 数据依赖、运行产物、`ops/<user>` 个人算子，
> 以及带校验和与区间声明的自描述快照**。下文按最初动机撰写的表述请照此理解。

目标：提供一对标准 skill —

- **handoff-pack** (发送方): 把一个研究项目 (因子或策略) 连同其 matrix 数据依赖打成单个
  自描述的 `tar.gz` 包，保持 BaseFactor / BaseStrategy 结构不动。
- **handoff-unpack** (接收方): 在同事的 AQH 工作区解包、落位、注册、验收，解完即可
  `construct / backtest` 直接使用。

非目标 (out of scope，第一期不做):

- ❌ 不替代团队共享数据池 (`aqh data pull`) — handoff 是**点对点定向交付**，共享数据池是全团队
  最终一致通道，二者互补
- ❌ 不交付 standard 包 (standard 本身在数据池 code 域，有自己的分发模型)
- ❌ 不做增量 diff 包 / 包加密脱敏 / 跨版本迁移
- ❌ 不打包 raw 层 (raw 走 OSS `+ /raw/**` 共享；contract 重建依赖的 raw 由接收方 OSS pull)

## 2. 既有积木与复用关系

| 能力 | 现状位置 | handoff 复用方式 |
|---|---|---|
| 三层依赖发现 (AST → 因子类动态加载 → SPEC 兜底) | `agent/skills/compute/autodl/scripts/pack.py:148-360` (featurize 另有简版) | **下沉 quant_core** (§7)，三处共用 |
| 因子类加载 | `quant_core/factor/factor_class_registry.load_factor_classes()` | 直接复用 |
| matrix 回放契约 | `matrix_contract` 表 + `registry_sync.py` import/export | pack 导出子集，unpack `registry-import` |
| 凭契约重建 matrix | `python -m quant_core.data.matrix build <name> --from-registry` | unpack 调用 |
| research 实体注册 | `quant_core/state_index/scanner.py` (`scan_factor_research` 等) | unpack 后 `rebuild --type ...` |
| 落位验证 | construct skill 的 dry-load + 5-bar smoke | unpack 验收门 L3/L4 复用其脚本 |

与云打包 (auto-compute) 的三个关键差异:

1. **不带 quant_core / data 源码** — 接收方有自己的 AQH checkout；包内只记录
   `core_version` (pyproject version + git rev) 做兼容性 warn。
2. **落位走正规入口** — registry-import / StateIndex rebuild / CATALOG 同步，而非一次性
   `setup.sh` 裸解压。
3. **有验收门** — 解包不等于交付，dry-load + smoke 通过并产出报告才算完成。

## 3. 总体架构

```
agent/skills/handoff/
├── DESIGN.md                 本文档 (审后保留为架构决策记录)
├── handoff/                  domain Python lib 子包 (pack/unpack 共享, 仿 literature/PoolManager 先例)
│   ├── __init__.py
│   ├── bundle_format.py      包目录布局常量 + BUNDLE_MANIFEST schema + 校验和
│   └── contract_subset.py    按 matrix 名过滤导出 contract 子集 yaml
├── pack/
│   ├── SKILL.md
│   └── scripts/pack.py       CLI 入口 (deterministic, P1)
└── unpack/
    ├── SKILL.md
    └── scripts/unpack.py     CLI 入口 (deterministic, P1)

quant_core/factor/dep_scan.py  (新增, §7) ← autodl/featurize/handoff 三处共用的依赖发现
```

- **形态判断**: 打包/解包是 deterministic 流程，主体是 Python 脚本，LLM 只做路由与门控
  (P1) — skill 正确，无需 subagent。
- **domain**: 新增 `handoff` domain (实现时同步更新 `agent/README.md` 的 domain 枚举)。
- **三步飞轮**: pack/unpack = forward；unpack 验收门 = align；交付经验沉淀
  `.data/experience/handoff/` = backward。
- **plugin 化**: 暂不开 plugin (用户决策)；跑通后若需要 `/auto-handoff:pack` 入口再走
  `auto-scaffold:plugin-build`。

## 4. 包格式规范

包名: `aqh_handoff_<target_type>_<author>_<name>_<yyyymmddHHMM>.tar.gz`

```
<package_root>/
├── BUNDLE_MANIFEST.json          自描述清单 (见下)
├── research/                     research 目录原样镜像 (相对项目根的原路径记录在 manifest)
│   ├── SPEC.md / manifest.json / ALIGN_REPORT.md
│   ├── factor.py | exploration/strategy.py 等          (保持 BaseFactor/BaseStrategy 结构)
│   ├── exploration/              (默认带, 但排除 _cache/checkpoints/*.parquet/*.pkl/*.pt)
│   └── rounds/r{N}/*.md          (默认只带报告 md; --include-rounds 时带全量含 results/)
├── contracts/
│   └── matrix_contracts.yaml     contract 模式 matrix 的契约子集 (registry-import 可直接消费)
└── data/
    ├── matrix/                   bundle 模式的 base matrix: <name>.parquet + <name>.md 成对
    └── result/                   (--include-result 时) result 域 research 产物镜像
                                  (`.data/<mod>/result/research/<author>/<name>/` 原样)
```

`BUNDLE_MANIFEST.json` schema (v1):

```jsonc
{
  "bundle_version": 1,
  "target_type": "factor | strategy",
  "research_relpath": "factor/panyue/my_factor",     // 接收侧落位的相对路径
  "author": "panyue",
  "packed_at": "2026-06-11T12:00:00+08:00",
  "core_version": {"pyproject": "1.0.0a3", "git_rev": "2eb9d2b3"},
  "pack_options": {"data_mode": "hybrid", "include_rounds": false, "include_result": false},
  "matrix_deps": [
    {
      "name": "ricequant_cn_eq_stock_quote_1d_close",
      "layer": "matrix",                              // matrix
      "delivery": "contract | bundle",                // 该依赖的交付方式
      "sources": ["factor_class.dependencies"],       // 依赖发现溯源 (ast/factor_class/spec/manual)
      "window": 250,
      "contract_id": "...",                           // delivery=contract 时
      "sha256": "...", "size_mb": 150.5,              // delivery=bundle 时 (parquet)
      "date_range": ["2010-01-04", "2026-06-10"],     // 打包时实测覆盖区间
      "downgraded_reason": null                       // hybrid 下 contract→bundle 自动降级原因
    }
  ],
  "files": [{"path": "research/SPEC.md", "sha256": "..."}]   // 全部文件校验和
}
```

## 5. pack 设计 (发送方)

CLI:

```bash
.venv/bin/python agent/skills/handoff/handoff-pack/scripts/pack.py <factor/panyue/my_factor> \
  [--data-mode hybrid|bundle|contract]   # 默认 hybrid
  [--include-rounds]                     # 默认只带 rounds/**/*.md
  [--include-result]                     # 默认不带; 开启时打包 result 域 research 产物 (raw score 等)
  [--extra-matrix <name>]...             # 依赖发现遗漏时手工补充 (autodl extra_data_paths 先例)
  [--out <dir>]                          # 默认 tmp/handoff_out/ (gitignore)
```

流程:

1. **定位 + 读元数据**: 解析 target → research 目录；读 manifest.json / SPEC.md。
2. **依赖发现** (调 `quant_core.factor.dep_scan`, §7):
   AST 扫描 → `load_factor_classes()` 读 `dependencies/masks/post_processing`
   → 合并去重 + 文件存在性验证，每条记录 `sources` 溯源。
   **★ 2026-09-04 起 SPEC 不再并入载荷**: SPEC §5 是跨历史文档 (含已退役 matrix 与
   "中间层, 不直接消费"的溯源层)，只作咨询集，产出 `spec_only` / `code_only` 两向漂移告警。
3. **strategy 确认门 (唯一 LLM 介入点)**: StrategyBase 无声明式 Dependency (数据加载在
   `prepare()` 内命令式发生)，依赖发现只能靠 AST，**不完备** (SPEC 降为咨询后更是如此)。
   pack 脚本输出候选清单后以非零退出码停下，skill 流程层 `AskUserQuestion` 让用户确认/补充
   (`--extra-matrix`)，确认后 `--deps-confirmed` 重跑。factor 目标依赖来自类属性声明，
   可信，无需此门。
4. **交付方式判定** (hybrid 默认):
   - base matrix → **contract**: 用 `load_matrix_contracts_from_db()` + 名称匹配
     (含 `matrix_regex_json` 的 OTIV 多指标规则) 找到契约；
     **预检**: 契约存在、`status=auto_ready` 且接收侧可自动回放 — 有标准 build 节，
     或 build 节缺失但 contract_id 在 `MatrixBuildExecutor` 的 `CUSTOM_BUILDER_CONTRACTS`
     custom builder 白名单内 (universe membership / trading calendar / 行业矩阵等)
     → 进 `contracts/matrix_contracts.yaml`；
     不满足 (含 event-stream 等白名单外 custom 契约 — executor 对其返回
     `skipped_unsupported_external` 不构建) → **自动降级为 bundle** 并在 manifest 记
     `downgraded_reason` (避免接收侧才发现重建不了)。
   - `--data-mode bundle`: 全部 parquet+.md 进包 (开箱即用，U 盘级交付)；
     `--data-mode contract`: 全部走契约。
5. **research 镜像**: 复制目录，排除 `_cache/ __pycache__/ checkpoints/
   .ipynb_checkpoints/` 与 `*.parquet/*.pkl/*.pt`；rounds 按 §4 规则；
   `cloud_deploy/` 按**条目级**排除 (见下)。

   > **2026-09-04 修订**: `cloud_deploy/` 原被整目录排除 (与 `_cache/` 同列)，
   > 这是误判 —— 它是**共享目录**，云打包工具产物与研究员手写、已入 git 的部署资产
   > 同住一层 (所有权表见
   > [[agent/skills/compute/featurize/SKILL.md|featurize SKILL.md §5.3.1]])。整目录排除
   > 会漏交付真模块与运行脚本: `factor/panyue/us_abcm_research/cloud_deploy/` 下 25 个
   > 手写文件全部落空，其中 `us_execution.py` 被该项目 SPEC §7.3 `run_identity` 的 SHA
   > 组成显式引用，接收方缺它即无法复算 run identity。
   > 现改为只排除工具生成的 6 个条目 (`bundle_format.CLOUD_DEPLOY_GENERATED` =
   > 云 `pack.py#GENERATED_ENTRIES`): `code/ code.tar.gz data/ manifest.json run.sh
   > setup.sh` —— 其中 `data/` 是指向 `.data/matrix/` 的**符号链接目录**，matrix 依赖
   > 走 contract/bundle 独立通道 (§5-4)，不得从 research 镜像搭便车；其余为可由接收侧
   > 重新 `pack` 重建的中间物。排除**锚定在 `cloud_deploy/<entry>` 直接子条目**上，
   > 不按文件名全局匹配 (research 根的 `manifest.json` 是 pipeline_method 事实源)。
   > 回归门: `tests/test_handoff_pack_cloud_deploy_assets.py`。
6. **manifest + 校验和**: 全文件 sha256；bundle parquet 实测 date_range 写入。
7. **tar.gz 输出** + 终端摘要 (包大小 / 依赖清单 / contract vs bundle 分布 / 降级警告)。

## 6. unpack 设计 (接收方)

CLI:

```bash
.venv/bin/python agent/skills/handoff/handoff-unpack/scripts/unpack.py <pkg.tar.gz> \
  [--prefer local|bundle]   # matrix 同名冲突策略, 默认无 → 报告差异并停
  [--force]                 # research 同名目录已存在时备份后覆盖
  [--skip-smoke]
```

流程 (验收门 L0→L4，任一 FAIL 即停并报告):

| 门 | 内容 |
|---|---|
| **L0 包完整性** | 解包 (tarfile `filter='data'` 防路径穿越) + 全文件 sha256 比对 |
| **L1 环境兼容** | `core_version` 比对本地 (不一致仅 **warn**，靠 L3/L4 兜底)；contract 模式依赖逐条预检: 契约 `registry-import matrix contracts/matrix_contracts.yaml --stage draft` 导入 + 对应 `raw_dataset` 在 `.data/raw/` 的水位覆盖检查，raw 缺失 → 提示先 `aqh data pull --raw <dataset>` 再续跑 |
| **L2 落位** | ① research → `<research_relpath>/` — **严格保持发送方原作者命名空间** `<factor\|strategy>/<原author>/<name>` (strategy 为 `strategy/<原author>/<cat>/<name>`)，不迁移到接收者 author 目录下 (多人多方案治理"人隔离"原则: SPEC / rounds / 经验归属原作者)；同名已存在 → **停** (skill 层 AskUserQuestion；`--force` 时旧目录移 `.bak_<ts>`)；② bundle matrix → `.data/matrix/` (parquet+.md 成对落位；同名已存在且 sha256 一致 → skip，不一致 → 报告两侧行数/日期区间差异并停，按 `--prefer` 决断)；③ contract matrix → `build <name> --from-registry` 逐个重建；④ `python -m quant_core.state_index rebuild --type factor_research|strategy_research` + matrix CATALOG 同步 |
| **L3 dry-load** | 复现 construct skill 的数据 dry-load: 每个 Dependency 经 `MatrixAdapter` 实际加载，窗口/字段可用 |
| **L4 smoke** | factor: 5-bar smoke (复用 construct 校验脚本)；strategy: `prepare()` smoke |

产出 `UNPACK_REPORT.md` 写入落位后的 research 目录顶层 (gitignore 区域内，对接收人即验收单):
L0-L4 各门结果 / matrix 落位与重建清单 / 警告 (版本差异、降级项、`--prefer` 决断记录)。

**关于"不绕过 raw_to_matrix 直接落 parquet"反模式的边界说明**: bundle 模式落位的 parquet
本身就是发送侧 `raw_to_matrix.convert()` 的产物，`.md` 成对在场、契约随包导入、CATALOG 与
StateIndex 在 L2-④ 同步 — 属于"搬运 convert 产物"而非"自建绕过"，由 unpack 脚本作为唯一
正规搬运入口。**在 unpack 脚本之外手工 cp parquet 进 `.data/matrix/` 仍是禁止反模式。**

## 7. quant_core 改动清单 (需随本设计一并评审)

唯一改动: **新增 `quant_core/factor/dep_scan.py`** — 把 autodl `pack.py` 的三层依赖发现
(`_scan_ast_matrix_dep_candidates` / `_scan_factor_class_dep_candidates` /
`_scan_spec_dep_candidates` / `_merge_dep_candidates` / `_resolve_data_deps` /
`_dedupe_data_deps`) 抽取下沉，对外暴露:

```python
def scan_research_deps(target_dir: Path, *, target_type: str,
                       extra_names: list[str] = ()) -> list[DepCandidate]
```

理由: 该逻辑当前在 featurize (简版) 与 autodl (增强版) **已重复两份**，handoff 若内嵌将成
第三份。按 agent/README.md 工程纪律 "真正跨域复用下沉 quant_core" 与既往共识"基础工程问题
不推迟"，第一期即下沉，并改造 featurize/autodl 两个 `pack.py` 转为调用 (行为不变，其增强
参数如 `score_raw_only` 留在各自脚本)。

contract 子集导出**不动 quant_core**: `registry_sync.export_registry()` 保持全量语义，
handoff 用现成 `load_matrix_contracts_from_db()` 在 domain lib (`contract_subset.py`) 过滤。

## 8. 风险与边界 case

| # | 风险 | 处置 |
|---|---|---|
| R1 | strategy 依赖发现不完备 | §5-3 确认门强制人审 + `--extra-matrix` 补充；L3 dry-load 兜底 |
| R2 | 接收侧 raw 水位不足 → contract 重建出的 matrix 区间短于发送侧 | manifest 记录发送侧 `date_range`，L2 重建后比对，短缺 → warn + 写入报告 (不静默) |
| R3 | 同名 matrix 两侧数据不一致 | 默认不决断，报告差异停下，`--prefer` 显式选择 |
| R4 | 两侧 quant_core 版本漂移 | core_version warn + L3/L4 行为验证；不做硬阻断 (接口稳定性非 handoff 职责) |
| R5 | 动态 field 名 (calc 内拼接) 逃逸依赖发现 | 已知限制，文档声明；L3 dry-load 报 ImportError/KeyError 时指引 `--extra-matrix` 重打包 |
| R6 | rounds 全量包过大 | 默认 md-only；`--include-rounds` 打印 size 预估后再执行 |
| R7 | tar 路径穿越 | `tarfile.extractall(filter='data')` (Python ≥3.12 语义) |

## 9. 测试计划 (`tests/handoff/`, 合成数据)

1. `test_dep_scan.py` — 合成 factor.py (静态类 + `type()` 动态类 + masks/post_processing)
   断言三层发现与溯源；featurize/autodl 改造回归 (现有行为快照对比)。
2. `test_pack.py` — mini research 目录 + 合成 matrix + 内存 sqlite contract:
   hybrid 分流正确 / auto_ready 缺失自动降级 / manifest schema / 校验和 / rounds 过滤。
3. `test_unpack.py` — tmp 目录模拟接收端 `.data/`: L0 篡改检测 / L2 同名冲突三分支
   (skip、停、`--prefer`) / contract 重建调用 / StateIndex rebuild 调用 / 报告生成。
4. `test_roundtrip.py` — pack → unpack 端到端: 落位文件集与发送侧逐字节一致，dry-load 通过。
5. `tests/test_handoff_pack_cloud_deploy_assets.py` (2026-09-04 补) — `cloud_deploy/`
   条目级排除边界: 手写资产进包 / 6 个生成条目与符号链接不进包 / 排除锚定不误伤根
   `manifest.json` / 与云 `pack.py#GENERATED_ENTRIES` 防漂移。

## 10. 实施计划 (审过后)

1. **PR-1**: `quant_core/factor/dep_scan.py` 下沉 + featurize/autodl 改调用 + `test_dep_scan.py`
2. **PR-2**: handoff domain lib + pack skill (scripts + SKILL.md) + `test_pack.py`
3. **PR-3**: unpack skill (scripts + SKILL.md + 验收门 + UNPACK_REPORT 模板) + `test_unpack.py` + `test_roundtrip.py`
4. **PR-4**: `agent/README.md` domain 枚举更新 + 经验沉淀目录约定；视使用反馈决定是否 plugin 化

## 11. 审定记录 (2026-06-11 用户审定)

1. **result 域产物**: 可选，CLI 控制 — `--include-result` 打包
   `.data/<mod>/result/research/<author>/<name>/`，默认不带 (接收方重算，符合 P1/P8)。
2. **rounds 默认**: 确认 — 默认只带 `rounds/**/*.md` 报告，`--include-rounds` 带全量。
3. **包输出目录**: `tmp/handoff_out/` (tmp/ 已在 .gitignore)。
4. **落位命名空间** (新增要求): 解压必须保持发送方原作者命名空间
   `<factor|strategy>/<author>/<name>`，不迁移到接收者 author 下 (已落实 §6 L2-①)。
