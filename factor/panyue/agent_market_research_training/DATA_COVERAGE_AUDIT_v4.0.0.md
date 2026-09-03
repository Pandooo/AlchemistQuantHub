# DATA COVERAGE AUDIT — agent_market_research_training v4.0.0

## 1. 结论

当前状态为 `AWAITING_DATA_COVERAGE_DECISION`，不是数据拉取失败。

- SPEC 首个训练目标月是 `2016-01`，固定回看 6 个自然月，因此最早需要
  `2015-07-01` 的有效研究语料；
- 三个既有源 matrix 的首条有效报告是 `2016-06-26 09:57:00`，相差 361 天；
- MAC raw 的 Article 并不缺 2015 年原文，但 `2015-07-01` 至
  `2016-06-26 09:57:00` 的 104 篇已发布 Article 全部由 `linyaheng` 上传；
- 这 104 篇均属于政府会议、政府工作报告、公共政策原文等已由研究员明确剔除的噪音，
  不能为了补齐日期而重新放回训练集。

因此，有效训练集的真实起点就是 `2016-06-26`。在研究员作出数据口径决策前，代码不得
缩短历史窗、静默跳过早期月份或重新引入公共原文噪音。

## 2. 审计证据

### 2.1 Matrix 事实源

| 项目 | 值 |
|---|---:|
| required history start | `2015-07-01 00:00:00` |
| actual source start | `2016-06-26 09:57:00` |
| actual source end | `2022-12-31 20:02:29` |
| leading gap | `361 days` |
| source rows through 2022 | `2,594` |
| automatic parameter compromise | `false` |

机器预检落点：
`.data/cache/panyue_agent_market_research_training_v4/runs/c84f9f43395160d921afcfb1bc228a06a84a64650387702f21fe6d12ee5b00ff/preflight/preflight_status.json`。

### 2.2 MAC raw 反查

审计通过 `quant_core.matrix.raw_loader.load_raw_frame` 读取已注册 MAC raw，而非由研究代码
直接消费 raw：

| 表 | 行数 | 最早 `v_publish_time` | 最晚 `v_publish_time` |
|---|---:|---|---|
| article | 13,333 | `1995-12-07` | `2026-07-24 16:04:55` |
| report | 1,243 | `2021-04-26 17:34:37` | `2026-07-24 11:00:09` |

在缺口区间内共命中 104 篇已发布 Article，`v_uploader` 分布严格为：

```text
linyaheng    104
```

这些记录通过发布门 `v_visible=1 / v_valid_id>=7 / v_level_id<=4`，但被
`MacReportCorpusBuilder.excluded_uploaders` 按已确认的数据清洗规则剔除。最早进入有效语料的
文档是 `mac:article:000000000000003`，发布时间为 `2016-06-26 09:57:00`。

## 3. 必须由研究员选择的覆盖方案

### 方案 A：补充真正的研究报告来源

从其他已授权数据源补入 `2015-07` 至 `2016-06` 的研究员原创市场报告，再经 MAC 同级
清洗、Topic 与三同构 Matrix 流程接入。训练参数完全不变，科学口径最佳；前提是确有此类
历史资料。

### 方案 B：首个 train-update 目标月改为 `2017-01`

保持 6 个月历史窗不变，使第一窗 `2016-07-01` 至 `2017-01-01` 被当前有效语料完整覆盖。
这是修改训练区间，必须先更新 SPEC/config 并产生新的 config identity；冻结 Topic 结果只能
通过 scope-equivalence 迁移，不能冒充原 config 的结果。

### 方案 C：保留原月份，但批准稀疏/空 mask

仍生成 `2016-01` 起的月窗；无目标的月份记 `SKIPPED_NO_TARGET`，有目标但历史不足的月份
保留完整六个月日期边界和稀疏 mask，不伪造资料。该方案不缩短日期窗，但属于明确的数据妥协，
必须在 SPEC、ALIGN 和 checkpoint identity 中标注，且早期训练样本的信息量明显不足。

## 4. 另一个尚未冻结的 Matrix 投影问题

TopicRegistry 正确保留 `(snapshot_year, document_id)` 多快照映射；共有 20/916 篇报告在出生
快照到 2021 快照之间改变 primary Topic。与此同时，SPEC §4.2 又要求三个静态 Matrix：

```text
index = (ann_date, biz_date, document_id)
ann_date = biz_date = root publish time
```

这两个合同无法同时表达“同一旧报告在后续快照被重新分类”。BaseMatrix 实现前必须冻结一种
投影：

1. `birth_snapshot_primary`：每篇报告采用首次进入 Registry 时的 primary Topic；保持
   `ann=biz=publish`，无未来标签，后续重分类只留在 Registry 审计；
2. `final_2021_primary`：采用 2021 冻结标签；结构最简单，但早期训练带入未来 taxonomy；
3. `versioned_label_event`：以分类生效日作为 `ann_date`、原报告日作为 `biz_date`；PIT 最严格，
   但直接违反当前 §4.2 的 `ann=biz=publish`，必须先升级 SPEC。

在该投影规则获批前，不构建三个 v4 Matrix，不把 20 篇迁移报告静默压平。

## 5. 当前不受阻的实现

年度多 epoch、strict-improvement accepted pointer、patience 回滚、原子 resume、上一年度热启动、
2022 只读推理、逐月 artifact 和年度统计控制面已经独立实现并通过 deterministic lifecycle 测试。
这些代码不改变训练区间或 Topic 投影，因此不受上述两个人工门影响。
