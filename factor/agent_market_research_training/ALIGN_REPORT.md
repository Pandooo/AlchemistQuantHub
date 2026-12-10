# ALIGN REPORT — agent_market_research_training v1.3.6

> **状态**: `READY_AT_PRE_FORMAL_TRAINING_STOP`
>
> **协议事实源**: [[SPEC|SPEC v1.3.6 随机上下文网络]]
>
> **历史证据**: [[SPEC_v0.58.0|v0.58.0 SPEC]] ·
> [[ALIGN_REPORT_v0.58.0|v0.58.0 ALIGN]]

## 1 审计结论

本项目所有训练前硬门已经通过，并由最终入口返回：

```text
status=READY_AT_PRE_FORMAL_TRAINING_STOP
exit_code=3
formal_ready=true
fixture_passed=true
formal_training_started=false
```

exit 3 是协议定义的成功硬停止，不是执行失败。正式 Context 训练、历史测试、
2022 封版推理、factor.py、FactorRunner、回测与 standard 均未启动。

## 2 用户要求对齐

| 用户要求 | 最终实现 | 结论 |
|---|---|---|
| RTX PRO 5000 执行 embedding | 两候选已在 RTX PRO 5000 隔离进程完成两次确定性评分；后续正式向量固定为同资产单进程 CUDA，H20 不回退、CPU 仅限 fixture/selftest/parity | 对齐 |
| 新闻不做 Topic 标注 | Smartag 与 RiceQuant API corpus 均无 Topic、无 LLM 标签 | 对齐 |
| 新闻作为被动、无状态素材 | `search_market_news` MCP 按需查询，不冷启动注入，不进入 ContextCompiler 或 2×8 Workspace | 对齐 |
| 按日期向前 N 日检索 | 强制 `as_of`、`lookback_days`；所有返回满足 `ann_date<=as_of` | 对齐 |
| 有关键词检索、无关键词返回重要新闻 | 关键词走确定性文本匹配；无关键词模式使用供应商证据或跨股票关联广度排序 | 对齐 |
| 控制上下文体积 | Top-K、单条摘要、总字符预算三重限流 | 对齐 |
| 研究只到 2025 边界 | 研究区间右开于 `2025-01-01 00:00:00`，只封版 2022/2023/2024；最后合法新闻 `as_of=2024-12-31` | 对齐 |
| 资料集只有四个同构矩阵 | title/body/summary/reference 均为 `(2594,5)`，共享 index 与 Topic 列轴 | 对齐 |
| readiness 后仍停止 | 最终 `--stage all` 返回 exit 3，明确 `formal_training_started=false` | 对齐 |

## 3 Embedding 冻结结果

| 项目 | 事实 |
|---|---|
| 设备 | RTX PRO 5000；选型用两个隔离进程，正式向量用一个冻结模型进程从 GPU0/1 按空闲显存择一并保留 8 GiB |
| 选型数据 | train-only 892 篇；test/sealed 读取数均为 0 |
| 胜者 | `Qwen/Qwen3-Embedding-0.6B` |
| revision | `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` |
| 胜者指标 | maximin/MRR `0.1804855`；R@1 `0.1367713`；Topic purity@5 `0.7538407` |
| bge-m3 对照 | maximin/MRR `0.1713891`；R@1 `0.1289238`；Topic purity@5 `0.7196525` |
| 重复稳定性 | 两候选 `max_abs_repeat_delta=0` |
| selection hash | `043db98e610d92511a3f2f9767bfbbd332124a968a963c4ad94cdfd42eabe065` |
| protocol hash | `4a0bc7a4c948a2b4e6ae33ee047f09a0e0f64b26668954cdc1fcd1534eb85cf6` |
| dataset hash | `af139a73023a6ffca20c28d4b13011c190bfdac48b27d5c209ff7766aaef3ece` |

本地回收产物与云端 SHA256 一致。最终 1024 维向量执行裁剪后的确定性 L2
归一化；模型只生成冻结向量，不做权重更新。本轮没有越过正式训练停止点，因而
尚未生成正式训练向量；未来一旦获准，只能走上述 RTX PRO 5000 执行合同。

## 4 被动新闻 MCP

### 4.1 两个独立 source corpus

| source | 原始/关联记录 | 可检索文档 | quarantine / 聚合 | corpus version |
|---|---:|---:|---:|---|
| Smartag | 30,517,283 | 29,637,845 | 613,141 条整包重复折叠；266,297 条时间倒挂 | `d6a8de6f…3429` |
| RiceQuant API | 1,378,312 | 1,104,507 | 1,920 条时间倒挂；271,885 个重复股票关联被聚合 | `42d66562…bd27` |

RiceQuant API 的同一 `(news_id, datetime)` 先聚合股票关联，稳定文档键为
`ricequant:api-news:{news_id}`；保留 `related_secu_codes` 与
`related_security_count`，后者只作为确定性的市场广度证据，不解释情绪或
Topic。两个 source adapter 合成的查询 corpus version 为
`33a4a9de460fcd51c550430dc76c8149324f6b0a55d69d19a18700a46a6d081c`。

真实 FastMCP 回放中，2023-01-01～30 仍返回 0；2023-01-31～2023-02-02 命中
40,387 条 Smartag，2024-06-30 单日命中 8,166 条 Smartag。原本仅存在于
Smartag source 的 2024-07 缺口已由 RiceQuant API 填补：截至 2024-07-31、
回溯 31 日共匹配 193,683 篇去重文档。相同 7 月查询连续两次的 query/result
hash 完全一致，result hash 为
`ff738a57e47beae1aedfb224e94531529e5606aa2b7c75848bde08b57791a919`。

### 4.2 冻结研究区间与已声明缺口

- Smartag source 实际 `news_ts` 覆盖到 2024-06-30；2023-01-01～30 与
  2024-07 是明确交付缺口。TAR 文件名只是批次标识，不能当作业务月份。
- RiceQuant API 已取得 `2024-07～2024-12`，因此组合 corpus 的 7 月时间缺口
  已消除。本地 5 个账号逐一实测：`2024-12-31` 均可取数，`2025-01-02` 与
  `2026-07-31` 均返回 `PermissionDenied`。这是数据源事实，但 2025+ 已位于本研究
  `research_end_exclusive` 之外，不再构成项目 blocker。
- 当前安装的官方 `rqdatac_news` 模块除 `get_stock_news` 外没有第二条公共新闻
  API，因而不存在可在同一授权内切换的旁路端点。
- 组合 corpus 在冻结研究区间内仅保留 `2023-01-01～30` 的已声明来源缺口；
  `2025-01-01` 及以后不是空数据区间，查询器会显式返回
  `OUTSIDE_FROZEN_RESEARCH_HORIZON`，不会被填充为伪数据或误判为零新闻。

因此新闻 MCP 已可用，但不得宣称时间连续覆盖。该缺口不污染四个报告训练矩阵，
也不改变 `formal_ready=true`；它只限制被动新闻工具的可检索区间。

## 5 报告训练资料与 PIT

| 产物 | 事实 |
|---|---|
| Terra staging | 2,594 complete / 0 incomplete |
| 四资料矩阵 | title/body/summary/reference 均为 `(2594,5)` |
| TopicRegistry | 5 个 Topic；version `90537626…809ec` |
| DocumentRegistry | train/test/sealed/excluded = `892/150/672/880` |
| dataset hash | `af139a730…3ece` |
| 跨 split 近重复 / 同刻拆分 | `0 / 0` |

目标报告的标题、正文、摘要、参考数据与目标 FeaturePack 在 forward 前隔离；test
与 2022 sealed 数据没有参与 Prompt、Topic、embedding 或阈值选择。

## 6 最终身份与门控

| 门控 | 结果 |
|---|---|
| config hash | `5c6e2c8efae0a104e2aa1f660fc6a512a59ad7862b0692ecee428924db6d0669` |
| Qoder CLI | `1.1.9` |
| model-vintage canary | 3/3 PASS；hash `d87318d1b256551cc8cf558e31c1eed10b0a09ecb87c7dce687c34117fd6d8d3` |
| readiness | `formal_ready=true`；0 blocker |
| fixture | PASS；不消费正式数据，不调用外部模型 |
| `--stage all` | exit 3；`READY_AT_PRE_FORMAL_TRAINING_STOP` |

## 7 数据与代码校验

- RiceQuant API matrix DQ：`1,104,507×19`，重复 index 0，时间单调，inf 0、
  全空行 0，结论 PASS；`distinct_event_count`、`max_event_importance`、
  `whitelist_flag` 是跨 source 统一 schema 的零值占位，`related_security_count`
  长尾是同一新闻关联多股票的真实广度，不是数据错误。审计耗时 2.35 秒、峰值
  RSS 3.14 GB、0 swap。
- RiceQuant 2024-07 增量拉取产生 241,276 条原始股票关联，耗时 166.95 秒、
  峰值 RSS 731 MB、0 swap；API matrix 全量重建耗时 23.40 秒、峰值 RSS
  1.62 GB、0 swap。July 单月含 209 条 PIT 倒挂，按既定合同进入 quarantine。
- Smartag raw 229 份 import manifest 全为 success；13 张表 197,071,564 行与
  116 个年分区 Parquet footer 逐表一致。新闻 corpus 为 `29,637,845×17`、192
  个物理文件、单一 schema、60.8 GB；matrix 全池结构审计 `680/680`、0 finding。
- Smartag corpus 全量重建耗时 2,124.69 秒，峰值 RSS 5.56 GB、峰值 footprint
  7.87 GB、0 swap；没有靠缩数据或改业务口径绕过资源限制。
- 旧 `matrix inspect` 对该 corpus 整表物化并以 exit 137 被系统杀死；已修为只读
  Parquet footer，同一命令 0.47 秒、峰值 RSS 219 MB、0 swap。年度分区 PIT
  查询增加通用 row-group min/max 保守剪枝后，六次真实 MCP 查询总耗时 1.07 秒，
  单次 0.01～0.22 秒、峰值 RSS 622 MB、0 swap。新增 2024-07 全月 MCP 回放
  连续两次分别耗时 0.707/0.655 秒，进程峰值 RSS 370 MB、0 swap。
- `auto-quant-core:align --scope all --strict`：PASS；接口、quant_core 内部测试与
  2 个 standard 合同均通过；平台脚本尚未实现的 cache 复算项保持 `SKIP`，不
  冒充 PASS。
- `validate_spec.py` / `post_spec_check.py`：均为 `PASS_WITH_WARN`、0 FAIL；1 条
  来源标注提示与 2 条因子公式解析提示来自通用因子校验器对本研究基础设施
  SPEC 的保守识别，不改变任何运行合同。
- 本项目 v1、基础检索/特征、Smartag/RiceQuant importer 与大矩阵资源回归：
  132 PASS。
- 根目录回归在排除仅由可选 `lightgbm` 依赖门控的
  `tests/test_abcm_r4_stage2_gate.py` 后为 1,037 PASS；完整调用中剩余的 29 个
  failure 全部来自该文件在当前核心环境未安装 `lightgbm`，本轮未为无关的 abcm
  可选 ML 套件扩张环境。该文件共 39 个 case，因此不把 1,037 PASS 表述为
  “全量无条件通过”。同时修复了 5 份历史测试对已封存 v0.58.0 模块或迁移后 abcm
  文件路径的陈旧引用，相关 81 个 case 单独复跑通过。
- 本轮实际改动 Python 文件 targeted ruff：PASS。探索目录尚有与本轮无关的历史
  lint 债务，不把它误写成当前改动通过了全目录 lint。

DQ 对 pandas nullable integer 的通用崩溃已在 `quant_core.data.dq.checker` 修复；
本轮另将 `MatrixCatalog.inspect` 改为 metadata-only，并为
`iter_frame_batches_between` 增加 fail-safe row-group 剪枝，两者都有根目录回归
测试。

## 8 当前边界与下一 checkpoint

当前研究可安全停留在训练前 checkpoint。若未来继续，必须由新的明确指令启动
正式 Context 训练；新闻 MCP 是否开放给 Workspace 也必须另立 Harness/RL 协议，
不能因工具已存在而自动接入。后续可独立补齐 2023 年 1 月来源缺口；RiceQuant
的 2025+ 新闻权限属于冻结研究边界外的扩展课题，不影响本研究训练前结论。
