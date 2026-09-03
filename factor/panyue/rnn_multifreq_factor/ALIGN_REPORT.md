# ALIGN REPORT — rnn_multifreq_factor

> 生成日期: 2026-05-24
> 模式: spec-only
> 审计模式: 依赖报告补读后复审
> Round: — (Phase A 未执行)
> SPEC 版本: 0.1.0
> 主报告: `.data/literature/docs/manual/2023-06-06_东方证券_金融工程_杨怡玲_因子选股系列之九十一_基于循环神经网络的多频率因子挖掘.pdf`
> 依赖报告: `manual_20260524_b9c7e1` / `manual_20260524_3d5b0d` / `manual_20260524_3e9f2a` / `manual_20260331_72f449`

> spec-only 模式跳过 §3 结果差距审查 / §5 引擎合规 / §6 经验启示。本轮重点处理用户指出的“历史依赖报告未学习”缺口, 并回写参数与数据合约裁决。

---

## §4 SPEC 审计

### §4.1 本轮输入

| 输入 | 结果 |
|---|---|
| 主报告 2023-06-06 | 已学习; 当前 SPEC 主事实源 |
| 《神经网络日频 alpha 模型初步实践》2021-03-11 | 已搬入文献库, doc_id=`manual_20260524_b9c7e1`; 已补读 |
| 《周频量价指增模型》2022-03-28 | 已搬入文献库, doc_id=`manual_20260524_3d5b0d`; 已补读 |
| 《多模型学习量价时序特征》2022-06-13 | 已搬入文献库, doc_id=`manual_20260524_3e9f2a`; 已补读 |
| 《自适应时空图网络周频alpha模型》2024-02-28 | 已搬入文献库并更新原 catalog 记录, doc_id=`manual_20260331_72f449`; 已补读 |
| `validate_spec.py` | 历史记录: 初检 PASS_WITH_WARN; `ricequant_cn_eq_stock_vwap_1d_vwap` 已于 2026-05-25 重拉 2000 起 raw 后 matrix-build |
| `post_spec_check.py` | PASS_WITH_WARN, 2 条非阻塞 WARN |

### §4.2 依赖报告关系判定

| 报告 | 与本 SPEC 的关系 | 关键结论 |
|---|---|---|
| 《神经网络日频 alpha 模型初步实践》 | 上游历史底座 | 早期 RNN 因子单元; rawbar=OHLC+VWAP+volume; seq_len=60; label=T+2; 10 年训练 + 1 年验证; 3 次训练平均. 作为演化源头, 不覆盖 2023 的 30 日窗口与 T+1~T+11 label |
| 《周频量价指增模型》 | 关键上游依赖 | rawbar=复权 OHLC+VWAP+volume; seq_len 从 60 降至 30 且表现几乎不变; mschars=28; l2chars=23; 默认 T+1~T+11 label; 年度滚动训练, 10 年训练 + 1 年验证 |
| 《多模型学习量价时序特征》 | 上游历史依赖 | 继承东方 AI 量价框架; 继续使用 rawbar/mschars/l2chars 与 T+1~T+11 label; 模型表现为 10 次独立训练平均; zscore 层面整合优于因子层面整合 |
| 《自适应时空图网络周频alpha模型》 | 下游扩展 / 交叉校验 | 把本报告列为前期报告; 后续框架扩展 week/day/ms/l2 四数据集; 继续使用每 10 交易日 RankIC、周度调仓口径 |

结论: 用户指出的问题成立, 原 spec/align 之前确实没有完整学习历史依赖链。现在用户补充的 2021 / 2022-03 / 2022-06 / 2024 报告均已搬入文献库并补读, “缺报告未学习”问题已关闭。剩余问题不是缺报告, 而是 2023 主报告只披露 ms=22 / l2=20, 没有逐项字段删减表。

### §4.3 待消融项裁决

| 项 | 旧状态 | 新裁决 | 依据 |
|---|---|---|---|
| `seq_len` | 20, 弱假设 | 改为 30 | 2022-03 关键上游明确 60 降为 30 后选股表现几乎不变; 2022-06 继续使用 30 日窗口 |
| `lambda_orth` | 0.1, 待消融 | 改为 1 | 主报告表 4 中 λ=1 同时给出最高 RankIC 和更低因子间相关; λ=0.1/20 仅保留为敏感性检查 |
| `n_parallel_models` | 3, 但曾计划 r1 单 seed | 固定 3 | 主报告 p9 明确每个数据集每年训练 3 个 RNN 取平均; 2022-03 的 5 次与 2022-06 的 10 次是各自报告实验口径, 不覆盖本报告 |
| `max_epochs` | 待消融 | 工程上限 200 | 原文参数是 early stop=20; max_epochs 只防死循环, 不参与研究消融 |
| 合成前 zscore | 待消融 | 固定 zscore 后等权 | 2022 报告明确 zscore 层面整合优于因子层面整合 |
| day 第 6 字段 | amount, 假设 | 改为 VWAP | 2021 和 2022-03 均明确 rawbar 6 字段为高开低收、VWAP、成交量 |
| `label_neut_industry/size` | 中信一级 + log 总市值假设 | 仍保留假设 | 依赖报告没有给出行业体系 / 市值口径细节 |

### §4.4 数据合约复审

| 维度 | 当前状态 | 判定 |
|---|---|---|
| day 6 特征 | 2022-03 已明确 rawbar=复权 OHLC + VWAP + volume | 已裁决; SPEC 已把 `amount` 改为 `vwap` |
| VWAP 数据 | ricequant raw `cn_cs_vwap_1d` 已补至 2000-01-04 起, 同名 matrix 已构建 | 数据缺口关闭; 仍需在回测中用统一复权口径 |
| ms 22 特征 | 2022-03 是 mschars=28; 2023 主报告改为 22 但未列逐项字段 | 可构建骨架, 但标“字段级 caveat” |
| l2 数据 | 主报告 / 2024 报告均说明 l2 有增量, 但平台无 L2 数据 | 范围偏离已标注 |
| 1min raw 读取 | SPEC 已改为 factor.py 不直接消费 raw | construct 阶段必须先由 matrix-build/pipeline 生成日度 ms 特征 matrix/cache |

### §4.5 回测锚点复审

| 锚点组 | 状态 |
|---|---|
| 表 8 单数据集 | A20 max_dd 已从 `-5.55%` 修为 `-5.72%` |
| 表 11/12 衰减 | 已标注 2020-2023 子区间 |
| 表 13/14 合成因子 | 数值保留; 跳 l2 后预期下调已标注 |
| 表 15/16 传统量价相关 | `sdvhhi/sdvvol` 已进入 ms 特征清单; 可后续补为中间锚点 |

### §4.6 拟合行为审计

本轮参数变更均有报告证据, 不属于为贴指标调参:

| 变更 | 是否拟合 | 说明 |
|---|---|---|
| `seq_len: 20 -> 30` | 否 | 2022-03 关键上游参数证据驱动 |
| `lambda_orth: 0.1 -> 1` | 否 | 主报告表 4 证据驱动 |
| 固定 `n_parallel_models=3` | 否 | 主报告 p9 明文 |
| zscore 后等权 | 否 | 2022 报告整合方式结论 |
| day `amount -> vwap` | 否 | 2021 / 2022-03 rawbar 字段证据驱动 |

工具备注: `check_fitting_behavior.py` 命中 `spec_params:missing_source_column`, 原因是脚本硬查“来源页”列; 当前 SPEC 参数表使用“溯源”列且每行已含页码/假设标记, 复核为工具口径假阳性。

---

## §7 综合结论

当前 SPEC 不再是 `blocked_dependency_gap`。关键历史依赖报告已经补读并入库, 更准确的状态是:

**放行判定**: `yes_with_data_contract_caveat`

可以进入 construct 骨架准备, 前提是:

1. VWAP matrix 已补齐并重建; 后续不得继续把 amount 当 rawbar 第 6 字段。
2. 代码里把 ms 22 特征清单标成“按 2022-03 特征族裁剪的暂定清单”, 不得写成完全复原。
3. 训练正式对账必须 3 seed 平均; 单 seed 只允许用于 smoke。

| 维度 | 状态 |
|---|---|
| 结构合规 | PASS |
| 参数待消融 | 主要项已裁决; 行业/市值中性化仍是假设 |
| 历史依赖 | 2021 / 2022-03 / 2022-06 / 2024 已补读并入库 |
| 数据合约 | rawbar 已裁决; VWAP matrix 已补; ms 22 精确字段仍有披露粒度 caveat |
| 拟合风险 | 未发现 |

---

## §8 下一步路由

| 路由 | 是否触发 | 说明 |
|---|---|---|
| `/auto-data:matrix-build` | 已触发 | `ricequant_cn_eq_stock_vwap_1d_vwap` 已补齐; 22 个 ms 日度特征 matrix/cache 已由 internal pipeline 管理 |
| `/auto-factor:construct` | 条件触发 | 可做骨架; 训练/回测时保留 ms 字段级 caveat |
| `/auto-factor:experience` | 可选 | 沉淀“历史依赖报告必须先补读”与 NN 因子参数裁决经验 |
| `/auto-factor:ops` | 不触发 | PyTorch GRU / 训练流程, 非 ops markdown 问题 |

---

## 附录 A: 文献入库记录

| doc_id | file_path | linked_strategy |
|---|---|---|
| `manual_20260524_b9c7e1` | `manual/2021-03-11_东方证券_金融工程_朱剑涛 王星星_因子选股系列之七十四：神经网络日频alpha模型初步实践.pdf` | `rnn_multifreq_factor` |
| `manual_20260524_3d5b0d` | `manual/2022-03-28_东方证券_金融工程_朱剑涛 王星星_因子选股系列之八十一：周频量价指增模型.pdf` | `rnn_multifreq_factor` |
| `manual_20260524_3e9f2a` | `manual/2022-06-13_东方证券_金融工程_朱剑涛 王星星_因子选股系列之八十三：多模型学习量价时序特征.pdf` | `rnn_multifreq_factor` |
| `manual_20260331_72f449` | `manual/2024-02-28_东方证券_金融工程_杨怡玲 陶文启_因子选股系列之一〇一：自适应时空图网络周频alpha模型.pdf` | `astgcn_adaptive_alpha;rnn_multifreq_factor` |

## 附录 B: 剩余 caveat

| 项 | 影响 |
|---|---|
| 2023 主报告 ms=22 / l2=20 未列逐项字段 | ms 22 只能按 2022-03 的 28 特征族裁剪, Phase A 偏差时优先检查特征工程 |
| 平台未接入 L2 | 本复现跳过 l2 两个子因子, 合成因子预期低于原文 6 路合成 |
| VWAP matrix 初检未发现 | 已于 2026-05-25 补齐并重建为 `ricequant_cn_eq_stock_vwap_1d_vwap` |
