# ALIGN REPORT — agent_market_research_training v3.0.0

> **状态**: `AWAITING_V3_FORMAL_TRAINING_APPROVAL`
>
> **协议事实源**: [[SPEC|SPEC v3.0.0]] · [[SPEC_v2.1.2|v2.1.2 只读基线]]

## 1 审计结论

v3 的数据、embedding 等价、规则候选迁移、22 项 fixture 与真实 Luna/Sol canary
均已闭合。当前 runner 必须成功硬停止：

```text
status=AWAITING_V3_FORMAL_TRAINING_APPROVAL
formal_training_started=false
approval_artifact_written=false
```

尚未启动历史训练、Prompt optimizer step、年度 checkpoint 或 2022 封版推理。

## 2 冻结计算图与损失

| 合同 | 对齐事实 | 结论 |
|---|---|---|
| Forward | 8 Workflow 并行 → 确定性匿名融合 → 4 Alpha 完整报告并行 → 1 Beta/4 核心矛盾 | PASS |
| Backward | 1 Beta → 4 Alpha → 8 Workflow；训练/验证每窗共 26 次调用 | PASS |
| Loss | `L_alpha + L_r + L_div`，三项权重均为 1 | PASS |
| Prompt optimizer | `zero_grad → backward → step` 只更新 13 个节点 Prompt 描述 | PASS |
| validation | 只生成诊断，Prompt hash 不变 | PASS |
| inference | 每月仅 13 次 Forward，不允许 Backward 或 Prompt 更新 | PASS |

## 3 数据、Embedding 与迁移

| 项目 | 冻结事实 |
|---|---|
| data readiness | 23 READY / 1 SKIPPED |
| 三矩阵 dataset hash | `f6c19d5bbafce271b7ea260ac9d847a5887ebf417fc90956074d5c8cdc1bc1fe` |
| teacher migration | 1738 verified，856 quality-excluded，0 mismatch |
| teacher migration hash | `ad7b7404c5d709f3e72e630c0f3df05c87f3dde8af743d2a8f81bec00e316a67` |
| embedding | `Qwen/Qwen3-Embedding-0.6B@97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3#dim=1024#max_tokens=8192`；RTX5000Pro 精确缓存命中，动态文本本地同 revision MPS |
| embedding indexed hashes | 200778 |
| v2 规则候选 | 91 active / 96 attempted / 34 accepted unique |
| v2 源保护 | before=after，source_read_only=true；不迁移 cursor、Prompt state 或 call cache |

## 4 Fixture 与真实模型 Canary

| 门 | 结果 |
|---|---|
| 22 项机械 fixture | 22/22 PASS；hash `b39957454d5e3a16310e0f9c288332d629e5e813c407b8df1175fae5ebfb0ffb` |
| Seatbelt PIT canary | PASS；hash `d48c9a9262810d03f87f60b1db5c1587406a890bf03c52184b033c023cecce9f` |
| Luna Forward | 13/13；barrier `[8,4,1]`；`gpt-5.6-luna` / `high` |
| Sol Backward | 13/13；barrier `[1,4,8]`；`gpt-5.6-sol` / `high` |
| schema/runtime 重试 | 0；26 个逻辑调用均一次成功 |
| Prompt checkpoint | 未写入；applied_patch_count=0 |
| real canary hash | `7dec1893ace084a5164bac63b7bcfd008cdedd458a44df0c06fa0820d4c8f6ae` |

## 5 工具预算校准

初次真实 canary 在 Workflow 节点导航阶段触发旧上限 `9 > 8`；失败账本被保留，
没有进入 Alpha/Beta/Backward。依据真实 ledger 将基线扩为 30 次后，
本次各类节点实际最大命令数为 9，26 个节点调用全部一次通过，未接近新上限。
后续若 `command_budget_exceeded` 频繁出现，应继续依据 ledger 分布放宽；安全 profile、
只读根、网络策略、单命令超时和审计要求不得随之放松。

## 6 身份与哈希闭环

| 产物 | SHA256 |
|---|---|
| SPEC.md | `21ac3488c17436f6628c6b77b3a60002b0b78d96d63253f2dfbdf5ed2fe271db` |
| config_v3.yaml bytes | `4c54f84712e1aa5bc63e4409a39900833c9710cf62628de05be85fe91cc31c67` |
| resolved config | `5af38113be71723cf293035781085e6ffb266193d33902df15e9a56ff898036b` |
| data readiness | `56b3b9644fc2fe89afd9974bfd9f5fe566d0e42e69433fc59da925eac71e4e49` |
| embedding compatibility | `f5da80c9e4dc4cf44cf42adda7089b4bce072d6c51e6dbe51ed969a8ead2c147` |
| preflight bundle | `3fd1e86d9fb925fe49e2f1dd4ffdb5c6d7329ca1ed8ce90ceaf49ae2e78b666a` |
| rule migration | `a07a00589befa3bb573793754ab69e397124ea963eed97a886d93fc2756ed466` |
| fixture | `b39957454d5e3a16310e0f9c288332d629e5e813c407b8df1175fae5ebfb0ffb` |
| real Codex canary | `7dec1893ace084a5164bac63b7bcfd008cdedd458a44df0c06fa0820d4c8f6ae` |

## 7 当前边界与下一 checkpoint

当前唯一合法状态是 `AWAITING_V3_FORMAL_TRAINING_APPROVAL`。只有研究员明确批准后，主任务才能生成一次性、
绑定上述 SPEC/config/fixture/sandbox/canary/align 哈希的 approval artifact，再从
v3 首折历史训练开始；不得恢复 v2 cursor，也不得跳过 2021 validation 直接运行
2022。完成 2022 十二个月统计后必须再次停在 `AWAITING_POST_2022_ALIGNMENT`。
