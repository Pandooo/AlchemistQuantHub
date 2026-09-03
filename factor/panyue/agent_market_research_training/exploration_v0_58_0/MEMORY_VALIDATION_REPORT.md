# Codex Sol xhigh 首轮训练 memory 冻结验证报告

## 结论

首轮实验没有证明训练 memory 能提高整体金融研究能力。

2021 训练样本产生的 7 条 L1 memory 在冻结的 2023 未见样本上提高了数据覆盖和
逻辑还原，但削弱了核心矛盾捕捉。由于核心矛盾权重为 50%，最终
`S_total` 下降 `0.019919`，loss 同幅上升。该 bundle 判定为
`failed_to_improve`，所有单条 memory 保持 L1，不晋级、不更新半衰或计数。

这不是“训练已经有效”的正结果，但证明了当前流水线能够识别“局部指标改善、总体
能力退化”的非单调现象，并阻止有害 memory 进入冷启动。

## 冻结协议

- 执行器：`codex exec`
- 模型：`gpt-5.6-sol`
- reasoning effort：`xhigh`
- 输入协议：`codex_stdin_ephemeral.v1`
- 运行隔离：ephemeral、临时 cwd、read-only sandbox、JSON 事件审计
- 训练样本：2021 报告，只从 `keyword_context_no_memory` 误差学习
- 验证样本：2023 报告；生成完成前不读取 target 正文或 FeaturePack
- memory：64 张确定性 ErrorCard → 7 条 L1，冻结 snapshot
  `790d8e2045ccff76019c40a56da9a345e2bd7efb61d1392796d49a9d91bd6fdc`
- 注入：`l1_validation_candidate`，844 token；不等同 L3 生产冷启动
- 评价：Evidence/Edge/Chain/Condition/Conflict 逐 pair 离散语义判断，
  Hungarian 一对一匹配后由程序计算 `20% data + 30% logic + 50% conflict`

## 训练样本结果

2021 no-memory 基线中，加入 PIT keyword context 相对无外部上下文：

| 指标 | control | keyword context | 差值 |
|---|---:|---:|---:|
| `S_data` | 0.000000 | 0.108871 | +0.108871 |
| `S_logic` | 0.298438 | 0.258857 | -0.039581 |
| `S_conflict` | 0.406250 | 0.435714 | +0.029464 |
| `S_total` | 0.292656 | 0.317288 | +0.024632 |
| loss | 0.707344 | 0.682712 | -0.024632 |

这组误差被编译为 64 张 ErrorCard，覆盖 evidence、edge、chain、condition、
conflict 五域，再由 Codex 一次压缩为 7 条跨样本候选。LLM 不决定 ErrorCard
集合、memory_id、activation、半衰或生命周期。

## 2023 冻结消融

| 指标 | no-memory | L1 validation | 差值 |
|---|---:|---:|---:|
| `S_data` | 0.183882 | 0.221711 | **+0.037829** |
| `S_edge` | 0.278448 | 0.323889 | +0.045441 |
| `S_chain` | 0.405882 | 0.413333 | +0.007451 |
| `S_condition` | 0.301538 | 0.267619 | **-0.033919** |
| `S_logic` | 0.321297 | 0.339468 | **+0.018172** |
| `S_conflict_forces` | 0.571429 | 0.555556 | -0.015873 |
| `S_conflict_constraint` | 0.571429 | 0.500000 | **-0.071429** |
| `S_conflict_dominance` | 0.571429 | 0.388889 | **-0.182540** |
| `S_conflict_reversal` | 0.571429 | 0.611111 | +0.039683 |
| `S_conflict` | 0.571429 | 0.505556 | **-0.065873** |
| `S_total` | 0.418880 | 0.398960 | **-0.019919** |
| loss | 0.581120 | 0.601040 | **+0.019919** |
| citation grounded rate | 1.000000 | 0.909091 | **-0.090909** |

加权分解为：

```text
0.20 × (+0.037829) = +0.007566
0.30 × (+0.018172) = +0.005452
0.50 × (-0.065873) = -0.032937
----------------------------------
S_total delta          = -0.019919
```

memory 让答案的 edge 从 35 条收敛到 22 条、condition 从 81 条收敛到 56 条，
说明它确实抑制了部分无关扩写；但 conflict 从 3 条增加到 5 条，而目标为 4 条。
匹配结果显示主要损失集中在 binding constraint 和 dominant force，不是 reversal
signal。由于 7 条 memory 同时注入，本轮不能把退化确定性归因到某一条经验。

## Gate 结果

| Gate | 要求 | 结果 |
|---|---:|---|
| L1 bundle 正增益 | `delta S_total >= 0.01` | FAIL |
| 主分量回撤 | data/logic/conflict 均 `>= -0.02` | FAIL |
| 引用落地率 | `>= 0.95` | FAIL |
| 研究终态增益 | `delta S_total >= 0.05` | FAIL |
| PIT / target leakage | `0` | PASS |
| target/answer 协议与代码 hash | 完全一致 | PASS |

生命周期决定：

- 7 条 memory 全部保留为 L1；
- 不写 validation fold，不增加 success/failure count，不改变 180 天半衰；
- 不允许读取本次 2023 误差后改写 memory 并重跑同一目标；
- 后续证据必须来自新的独立样本，或在未来 validation 上预先声明的逐条/留一消融。

## 审计

- 2023 配对生成：2/2 有效，均一次通过，工具事件为零。
- target/answer 八段抽取：24/24 section 有效，均一次通过，代码 hash 相同。
- 语义评价：1,391/1,391 pair 有效；51/51 batch 有效。
- judge batch：50 个首试通过，1 个以完全相同输入第 3 次通过。
- 所有 Codex 事件审计 `context_contaminated=false`，工具事件列表为空。
- 目标仍是 `machine_proxy_uncalibrated`，尚未完成 100 份人工 gold 校准。

## 下一步

1. 增加至少两个独立训练样本，避免从单篇报告压缩出过强的通用约束。
2. 冻结新的 validation 样本后，预先声明逐条或 leave-one-out memory 消融，
   才能识别哪条经验改善数据/逻辑、哪条损害核心矛盾。
3. 给 conflict 评价补充人工 gold，重点校准 binding constraint、dominant force
   与“保留不确定性”之间的边界。
4. 维持图片退出训练主链；当前结论只适用于文本 PIT + 术语 + memory 方案。

## 产物

- 2021 评价：
  `.data/cache/panyue_agent_market_research_training_r1_train_2021_codex_sol_xhigh_semantic_evaluation_v2/`
- L1 snapshot：
  `.data/cache/panyue_agent_market_research_training_r1_train_2021_codex_sol_xhigh_l1_memory_v1/`
- 2023 配对生成：
  `.data/cache/panyue_agent_market_research_training_r1_validation_2023_codex_sol_xhigh_generation/`
- 2023 target/answer FeaturePack：
  `.data/cache/panyue_agent_market_research_training_r1_validation_2023_codex_sol_xhigh_{target,answer}_features_segmented_v2/`
- 2023 评价：
  `.data/cache/panyue_agent_market_research_training_r1_validation_2023_codex_sol_xhigh_semantic_evaluation/`
- 生命周期决定：
  `.data/cache/panyue_agent_market_research_training_r1_validation_2023_memory_decision/`
