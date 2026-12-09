# quant_core.evolution — 研究试验记录 (研究进化树)

> 用户 2026-12-02 提出: 研究从一个想法或一次复现出发, 依据结果与经验不断调整, 链条长且像树枝一样多线延伸,
> 中途容易搞混、走远、偏离初心。本模块给**每个因子 / 策略研究**记一棵试验树: 每次试验 (r[N] 与 r[N][X]) 的
> 出发点、动机、改动、口径、结果、判定与结论, 以及初心和目标的变化。状态库汇总成跨项目总表,
> 研究过程看板 (`artifacts/board/research_evolution/v1.0.0/`) 展示。

## 1. 事实源与分工

| 层 | 位置 | 角色 |
|---|---|---|
| 试验记录 (事实源) | `<研究目录>/EVOLUTION.jsonl` | 只追加的事件日志, 随 git, 与研究同命名空间 |
| 写入 / 读取 / 校验 | `python -m quant_core.evolution …` | **唯一写入入口** (文件锁 + 写前校验, 一批要么全写要么全不写) |
| 跨项目汇总 | 状态库 `research_ledger` / `research_node` 表 | `scanner.scan_research_evolution()` 从文件扫描, 可随时重建 |
| 展示 | `artifacts/board/research_evolution/v1.0.0/` | 读状态库生成看板数据 |

- 研究目录 = `factor/<author>/<name>/` 或 `strategy/<author>/<cat>/<name>/` (含 manifest.json)。
- **不手改 EVOLUTION.jsonl** (既有行永不修改; 改错了用 update 覆盖字段)。
- 节点只存结构化摘要 + 指向 SPEC 条目, **不复制 SPEC 正文**; SPEC 第 4 章 (设计) / 第 8 章 (结果) 仍是叙述事实源。
- manifest.json 的结论列表 (review_gates) 自本模块起不再追加, 新结论写进节点。

## 2. 概念

- **初心 (origin)**: 研究问题、初始目标、目标指标 (targets)、标杆 (benchmarks)、不变约束、核心指标定义 (metrics) 与主指标 (primary_metric)。每个研究第一条事件必须是它。
- **节点 (node)** = 一次试验。编号沿用轮次目录名 (`r5`、`r4b_k16`、`r5_a_fd2_h20mh`), 历史目录不改名; 没有独立目录的试验 (如放在 `rounds/r3/report/` 下的消融) 也是节点, 用 `dirs` / `artifacts` 指向产物。
- **出发节点 (parents)**: 这次试验从哪个版本改起 (根节点写 `origin`; 合并类可多个, 第一个为主出发节点)。**树按"从哪改起"连, 不按编号**。
- **动机来源 (motive_from)**: 促成这次试验的那条先前结论在哪个节点 (可与出发节点不同)。
- **口径 (caliber)**: 一个短标签, 如 `沪深300·2018起·5种子·本机`。**口径不同的数字不互比**, 看板只在同口径节点间比较。
- **主线 (mainline)**: 当前定版末端节点及其全部祖先。由 `mainline` 事件设定 (通常是用户拍板)。
- **目标变更 (goal)**: 单独留痕 (原因、谁拍板、在哪个节点), 看板显示「现目标与初心不同」。

## 3. 字段

### 初心 (origin)

| 字段 | 必填 | 说明 |
|---|---|---|
| question | ✓ | 研究问题 (一句话) |
| goal | ✓ | 初始目标 |
| targets | | `[{metric, value, label}]` 目标指标, 如 `{"metric": "top10_excess", "value": 18.8, "label": "华源 V3"}` |
| benchmarks | | `[{label, caliber, metrics: {…}}]` 标杆数字 |
| constraints | | 不变约束 (文字列表), 如「平台周度口径为主结论」 |
| metrics | | 核心指标定义 `[{key, name, unit, better: higher/lower, desc}]`, 全项目统一一组; name 写短名 (看板标签用), 口径说明放 desc |
| primary_metric | | 主线走势图用的指标 key |
| source / started | | 来源 (论文 / 研报 / 想法) / 起始日期 |

### 节点 (node / update)

| 字段 | 登记时 | 说明 |
|---|---|---|
| id | 必填 | 节点编号 (字母数字开头, 可含 `_ . -`) |
| title | 必填 | 短标题 (中文业务含义, 不写代码变量名) |
| kind | 必填 | `replicate` 起点复现 / `improve` 改进 / `ablation` 消融 / `control` 对照 / `diagnosis` 诊断 / `extend` 扩展 / `merge` 合并 |
| parents | 默认 origin | 出发节点列表 |
| motive / motive_from | 建议 | 为什么做、依据哪个节点的结论 |
| change | 建议 | 相对主出发节点改了什么 (原则上一处) |
| caliber | 建议 | 口径标签 |
| dirs / spec / artifacts | | 轮次目录名 / SPEC 条目号 (如 `4.23`、`8.26`) / 报告与图表路径 |
| batch | | 同批筛选的分组名 (如 `r5 第一批`) |
| status | 默认 planned | `planned` 已登记 / `running` 进行中 / `done` 完成 / `aborted` 中止 |
| verdict | 完成后 | `adopted` 采纳 / `rejected` 判负 / `neutral` 无差别 / `inconclusive` 待定 / `info` 提供信息 (诊断、对照类) |
| metrics | 完成后 | `{指标key: 数值}`, key 用初心里定义的 |
| delta / delta_ref | | `{指标key: {diff, t}}` 相对 delta_ref (默认主出发节点) 的差与 t 值 |
| conclusion | 完成后 | 一句话结论, 方向写死在句子里 |
| decided_by | 默认写入者 | `user` / `agent` —— 用户拍板的试验写 user |
| date / tags / notes | | 试验日期 / 标签 / 备注 |

update 时: 列表字段 (dirs / spec / artifacts / tags / motive_from / notes) 追加去重; metrics / delta 合并; 其余覆盖。

## 4. 命令

```bash
Q=".venv/bin/python3 -m quant_core.evolution"
$Q init  factor/panyue/x --json-file /tmp/origin.json --by user       # 初心
$Q add   x --id r6 --title "多周期输入" --kind improve --parent r2 \
         --motive "训练 5 日标签、按月调仓, 周期错配" --motive-from r5 \
         --change "输入加 60/120 日窗口" --caliber "沪深300·2018起·5种子·本机" --dir r6
$Q update x --id r6 --status running
$Q update x --id r6 --status done --verdict neutral --metric ic=0.068 --metric top10_excess=10.9 \
         --delta top10_excess=0.4:0.3 --conclusion "头部无增量 (t=0.3)" --spec 8.30
$Q goal  x --goal "全面超越主复现 r2" --reason "用户裁定改目标" --at-node r5b --by user
$Q mainline x --id r2 --reason "定版" --by user
$Q tree x            # 试验树
$Q path x --id r6    # 从初心到 r6
$Q check             # 全部研究的防偏离提示 + 无节点的轮次目录
$Q import x --events-file /tmp/backfill.jsonl   # 批量回填
.venv/bin/python3 -m quant_core.state_index rebuild --type research_evolution   # 刷新汇总表
```

中文参数含引号 / 换行较多时用 `--json-file` 传 JSON 对象 (字段同上表)。

## 5. 防偏离 (软提示, 用户 2026-12-02 裁定)

登记或更新试验后, 命令自动打印「初心 → 现目标 → 主线 → 从初心到出发节点的路径」与提示; 看板同样标出。**只提示, 不阻断。**

| 提示 | 规则 |
|---|---|
| 同一分支连续未采纳 | 沿主出发节点链, 连续 ≥3 个试验判负 / 无差别 / 待定 (采纳清零; 诊断、进行中、**中止且无判定**不计入也不清零 —— 用户 2026-12-02 裁定: 因改方案停掉的试验没有结果, 不算未采纳) |
| 距最近一次用户拍板过远 | 沿主出发节点链 ≥4 层没有 `decided_by=user` |
| 口径变了 | 节点口径与主出发节点不同 |
| 完成未判定 | status=done 但无 verdict |
| 目标已变更 | 项目级, 显示变更次数 |
| 轮次目录无节点 | 项目级, rounds/ 下的目录没被任何节点编号或 dirs 认领 (latest / report 等除外) |

## 6. agent 纪律

1. **开新试验前先登记** (`add`, status=planned 或 running): 写出发节点、动机、改动、口径。登记输出里的「从初心到出发节点」要读一遍。
2. **跑完补结果** (`update`): metrics、delta、verdict、conclusion、spec 条目号、产物路径。
   中止的试验: 因改方案 / 资源等原因停掉、没有结果的, 只记 `--status aborted` 并在 notes 写原因, **不写判定**; 因效果差提前停掉的, 记 `aborted` 同时写判定 (通常判负), 照常计入连续未采纳。
3. 用户拍板 (定版、改目标、选方向) 时: 对应节点写 `--decided-by user`; 改目标用 `goal`; 定版用 `mainline`。
4. 规划下一步前先看 `tree` / `check`, 有提示时在给用户的方案里说明。
5. 不手改 EVOLUTION.jsonl, 不在节点里复制 SPEC 正文。
6. **历史回填** (用户 2026-12-02 裁定): 只试点回填了 `factor/panyue/prism_vq_research`; 其他已有研究**下次动到时**先回填再继续 —— 从 SPEC 第 4 / 8 章、manifest 结论列表、各轮报告提炼, 写事件文件后 `import` 一次写入, 再 `check -v` 确认每个轮次目录都有节点认领。

## 7. 上下游

- 上游: 因子 / 策略复现插件的 spec / backtest / align 流程 (登记与补结果)。
- 下游: 状态库 `query.list_research_ledgers()` / `query.list_research_nodes()`; 研究过程看板 `artifacts/board/research_evolution/v1.0.0/`。
- 测试: 根目录 `tests/test_evolution_ledger.py` (合成数据, 不入 git)。
