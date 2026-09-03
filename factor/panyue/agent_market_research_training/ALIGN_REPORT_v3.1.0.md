# ALIGN REPORT — agent_market_research_training v3.1.0

> **状态**: `AWAITING_V3_FORMAL_TRAINING_APPROVAL`
>
> **协议事实源**: [[SPEC|SPEC v3.1.0]] · [[SPEC_v3.0.0|v3.0.0 只读基线]]

## 1 审计结论

v3.1 的数据、embedding 等价、规则候选迁移、28 项 fixture 与真实 Luna/Sol canary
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
| Backward | 1 Beta → 4 Alpha → 8 Workflow → 13 Luna RuleFusion；训练/验证每窗共 39 次调用 | PASS |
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
| v2 规则候选 | 91 active / 96 attempted / 49 eligible for Luna |
| v2 源保护 | before=after，source_read_only=true；不迁移 cursor、Prompt state 或 call cache |

## 4 Fixture 与真实模型 Canary

| 门 | 结果 |
|---|---|
| 28 项机械 fixture | 28/28 PASS；hash `cee7a9dc2f5189b3aafbdc71df27287a225922b62fadc977db09c1b4f8520d6e` |
| Seatbelt PIT canary | PASS；hash `1aa1469c0846f9f4f2fa31ef9ace31df137d16d571df7af4a454a3dcd9689d79` |
| Luna Forward | 13/13；barrier `[8,4,1]`；`gpt-5.6-luna` / `high` |
| Sol Backward | 13/13；barrier `[1,4,8]`；`gpt-5.6-sol` / `high` |
| Luna RuleFusion | 13/13；barrier `[13]`；`gpt-5.6-luna` / `high` |
| schema/runtime 纠错 | 3/39 个逻辑调用发生重试；额外 4 次物理尝试；最大 attempt=3≤12；最终 39/39 成功，terminal failure=0 |
| Prompt checkpoint | 未写入；applied_patch_count=0 |
| real canary hash | `5dba56bbb353b566e968783176df713fee27fcce20d91473521f261cc5a00caf` |

## 5 工具能力与信息边界

所有节点继承运行环境实际可用的工具，不设工具白名单，也不按命令总量冻结能力。
本次各类节点实际最大命令数为 11，该值只作成本与行为审计，不构成上限。
安全边界落在 PIT 输入、隐藏 teacher/未来资料隔离、读写根、外部副作用、单命令超时、
完整 ledger，以及连续相同失败的无进展循环保护。

## 6 身份与哈希闭环

| 产物 | SHA256 |
|---|---|
| SPEC.md | `b6e067cb1cd37584ef3477f51c9063590eb6a320e6cff5cff509cbb547e8410a` |
| config_v3.yaml bytes | `5ac6b651b52de4e84a7648998d0d203a2bc4e32fea13bea45f73b7beefbbd2db` |
| resolved config | `ffde252c72a3f63553b6aa25fe0192cfd11f6729bdbba2e95a18d215d882ac0d` |
| data readiness | `5c8748d461957489d0325fbd5ef734529a904cd4f0d3ecfe032d31bd16d93d7d` |
| embedding compatibility | `f5da80c9e4dc4cf44cf42adda7089b4bce072d6c51e6dbe51ed969a8ead2c147` |
| preflight bundle | `6a6e9d7b8e61fc2fd9e876bc2dec6999021847d899e348e218cf3504613d8767` |
| rule migration | `8f48865503546e10bb707344f44dff80c358a95994cc2e94529441de7758ae27` |
| fixture | `cee7a9dc2f5189b3aafbdc71df27287a225922b62fadc977db09c1b4f8520d6e` |
| real Codex canary | `5dba56bbb353b566e968783176df713fee27fcce20d91473521f261cc5a00caf` |

## 7 当前边界与下一 checkpoint

当前唯一合法状态是 `AWAITING_V3_FORMAL_TRAINING_APPROVAL`。只有研究员明确批准后，主任务才能生成一次性、
绑定上述 SPEC/config/fixture/sandbox/canary/align 哈希的 approval artifact，再从
v3 首折历史训练开始；不得恢复 v2 cursor，也不得跳过 2021 validation 直接运行
2022。完成 2022 十二个月统计后必须再次停在 `AWAITING_POST_2022_ALIGNMENT`。
