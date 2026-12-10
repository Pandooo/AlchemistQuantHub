# US ABCM r2 × `abcm_research` r3 weekly 代码对齐报告

> 日期：2026-07-13  
> 阶段结论：**代码与训练语义已对齐；r1 权重不可复用，必须完成 r2 clean training 后才能做结果锚点与 CP2 审计。**

## 1. 对齐范围

本轮以 `factor/panyue/abcm_research` r3 的 weekly/server-aligned 路径为代码锚点，仅迁移美股单 weekly 路径。daily、intraday 与 Stage2 不在本轮范围。美股保留 FMP 七张动态 matrix、2019 pre-roll、2020 起正式发布等已写入 SPEC 0.2.0 的市场适配边界。

由于当前尚未生成 r2 checkpoint、serving score 与正式因子，本报告是**训练前代码/SPEC 对齐审计**，不是收益、IC 或回测结果对齐报告。

## 2. r1 重大差异与处置

| 语义锚点 | r1 | r2 处置 | 判定 |
|---|---|---|---|
| 因子头维度 | 6 alpha / 6 risk | 16 alpha / 16 risk | 已对齐 |
| GRU 输出 | `h_n` 加 projection | `out[:, -1]`，无 projection | 已对齐 |
| 双标签 | 单一 rank-cdf 20 日标签 | MSE 用 rank-cdf fwd10；R-square 用 rank-cdf fwd20 | 已对齐 |
| early stop | 与训练标签混用 | raw fwd20 截面 R-square | 已对齐 |
| 训练准入 | 上市日与窗口有效日近似门槛 | KNN240 availability 与 feat-day availability | 已对齐 |
| 年度链 | 2020 cold-start | 2019 cold-start；2020 起同 seed 逐年 warm-start | 已对齐 |
| 发布边界 | 首年语义不严 | 2019 只作 pre-roll；2020-2026 才可发布 | 已对齐 |
| checkpoint 血缘 | 字段不足、弱校验 | 完整 manifest、上一年文件摘要、pack/code/scaler 摘要 fail-closed | 已对齐 |
| serving mask | 存在读标签风险 | 仅特征可用性；与 train/eval mask 物理隔离 | 已对齐 |

这些差异会改变网络结构、训练目标、样本域与优化路径，因此 r1 checkpoint 不能转换或热启复用。

## 3. 确定性代码证据

| 检查项 | 结果 |
|---|---|
| US 模型 state dict 键、形状与同随机种子权重，对拍 r3 weekly | PASS |
| 同权重前向的 `alpha/alpha_pred/risk/all_factors` | PASS |
| `total/mse/rsq/orth` loss 与 r3 weekly 对拍 | PASS |
| fwd10 与 fwd20 两个 loss 分支隔离 | PASS |
| train 与 factor runtime 的 code/pack canonical digest 一致 | PASS |
| pack 内容篡改拒绝 | PASS |
| train/eval/serving mask 标签隔离 | PASS |
| 2019 cold-start 与 2020 warm-start 完整血缘及负测 | PASS |
| 2019 pre-roll 的公开发布拒绝 | PASS |
| P14 真实 CPU fallback 1 epoch、resume、原子写闭环 | PASS |

回归入口：`tests/test_us_abcm_r3_alignment.py`，共 7 项，全部通过。Factor 框架静态契约、Python 编译、Ruff 与 shell 语法检查也全部通过。

## 4. 数据与防前视审计

- 七张 FMP 动态 matrix 的同名元数据均已先读；本地 footer preflight 为 7/7 PASS，训练所需共同覆盖为 2006-01-04 至 2026-07-08。
- pack 以 close 的完整日期/股票轴为固定轴，训练、验证与 serving 不按请求截面动态收缩模型输入。
- scaler 固定使用 2017-01-01 之前候选样本；年度训练仅使用对应 serving 年之前的数据。
- KNN240 mask 与 feat-day mask 只决定训练样本/特征可用性；serving 不读取任何 forward label。
- listed-date matrix 仅用于审计，不作为 r3 server-literal 训练门槛。当前缺少等价的美股 ST、停牌与可交易状态 matrix，SPEC 已显式固定回测边界为不排除，后续若接入必须先升级 SPEC，不能静默改变本轮模型。

## 5. P14 与远端执行门禁

- 每个 epoch 末原子覆盖 `.resume.pt`，包含模型、优化器、early-stop 与 RNG 状态；正式 checkpoint 成功后才删除 resume。
- fields、close、labels、mask、scaler 常驻 GPU；epoch 内采样、loss 与 metric 使用 torch，epoch 末仅同步一次。
- 训练计划固定 2×H20、每卡最多 2 个进程；五条 seed 链各自年度串行，跨 seed 并行。
- 启动器先执行完整 matrix DQ、selftest、KNN parity、pack build 与 smoke；发现任一 GPU 已有 compute process 时立即拒绝启动，不抢占现有任务。

## 6. 尚未完成的结果门禁

2026-07-13 已将 r2 代码上传至 `/lakebase/panyue/aqh`，五个关键文件的 SHA-256 与本地逐项一致；Pod 内 Python 3.10 环境的 P14 synthetic 1 epoch selftest 通过，两张 H20 在自检前后均为空闲。

正式启动被数据门禁阻断：`/lakebase/data` 与 `/lakebase/panyue/aqh-data` 均缺少七张 FMP 动态 matrix，两个 raw 根的 `FIELD_INDEX.md` 也没有 FMP 数据源，无法在云端原地 class-base 重建。按照 aliyuncs 数据纪律，不从本地上传约 4.6 GiB 的完整 matrix；SPEC 训练窗口、年份与模型参数均未改动。

以下项目必须在阿里云训练完成后补审，不得以本报告替代：

1. 40 个年度 checkpoint（2019-2026 × 5 seeds）及无残留 resume 的完整性验证。
2. 40 组 serving score/weak 产物的 readback、摘要、有限值与年份边界验证。
3. exact 5 seed formal 合成，仅允许 2020-2026。
4. CP2 非 NaN、因子 IC/业务嗅探、P13 费率及时点口径回测。
5. 有结果锚点后的完整 factor-align verdict 与 standard 入库 gate。

## 7. Verdict

当前 verdict 为 **CODE_ALIGNED / CLEAN_TRAINING_REQUIRED**。代码层没有发现阻断 r2 clean training 的未解释偏差；在训练与结果门禁完成前，项目仍不得进入 standard。
