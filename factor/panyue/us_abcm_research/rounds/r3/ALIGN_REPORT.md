# US ABCM r3 六字段落地 × A 股 faithful 训练对齐报告

> 日期：2026-08-31
> 阶段结论：**六字段定义、代码、门禁和训练流程已完成确定性对齐；ATRI 按用户裁定仅从本次研究股票轴剔除。2019 / daily / S1 超参数消融及推理已完成，weekly 已停止，2020 与 serving/formal 均未启动。**

## 1. 对齐范围与身份

本轮以 factor/panyue/abcm_research r3 faithful 的 Stage-1 daily/weekly 路径为训练锚点。US 输入由用户冻结为且仅为：

[open, high, low, close, volume, ohlc4]

其中 ohlc4=(open+high+low+close)/4，在 pack/runtime 内由同日四张 cash-total-return-adjusted OHLC 直接派生；volume 来自 actual/as-traded volume。amount、provider/local VWAP、turnover、marketCap 均不得进入 pack、scaler、模型、runtime 或启动门。

A 股 daily/weekly 当前也恰为 6 通道，但字段身份是 [high, open, low, close, vwap, turnover]。因此两端输入维数碰巧相同，语义仍不同；shape 相容绝不构成复用旧 scaler/checkpoint 的依据。US r3 使用 fresh path identity：

- daily: us_abcm_daily_r3_ohlcv_ohlc4_ex_atri
- weekly: us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri
- pack schema 4；checkpoint/resume schema 4；serving schema 3

当前 BaseFactor 仍只注册 weekly 单类。daily 训练路径已经独立落地，但在用户裁定“独立 factor_code”或“与 weekly 的组合规则”前，不擅自新增发布身份。A 股 intraday/Stage-2 不属于本轮 daily/weekly 同源六字段对齐范围。

## 2. 六字段落地结果

| 检查项 | 结果 |
|---|---|
| 模型字段顺序 | PASS：open,high,low,close,volume,ohlc4 |
| 物理训练矩阵 | PASS：仅 adjusted O/H/L/C + actual volume 共 5 张 |
| OHLC4 公式 | PASS：四价 float64 算术均值后进入 fp32；与 volume 无关 |
| scaler 价格索引 | PASS：(0,1,2,3,5)；volume 索引 4 不除 close |
| daily 几何 | PASS：30 sessions → [N,6,6,5] |
| weekly 几何 | PASS：150 sessions → [N,30,6,5] |
| pack 语义身份 | PASS：字段名、价格索引、派生公式、物理依赖均进入 canonical hash |
| 研究股票轴 | PASS：ATRI 在 pack/scaler/训练/serving/formal 共同入口过滤；剔除列表进入 canonical hash，loader 二次拒绝 |
| runtime 语义门 | PASS：字段顺序、direct OHLC4、pack hash、checkpoint state 全部 fail-closed |
| 禁用依赖闭包 | PASS：active r3 无 amount/VWAP/turnover/marketCap |
| fp32 数据门 | PASS（代码）：任一 finite64→fp32 溢出均为硬错误，不再被宽横截面掩盖 |

旧 r2 launcher/backtest 固定使用 r2 identity；当前 trainer 只接受 --round r3，因此旧 launcher 会 fail-closed，旧 backtest 也不会误消费 r3 产物。旧 r2 文件和结果保留为历史事实，不覆盖、不迁移权重。

## 3. 训练流程严格对齐

除输入字段身份、年度轴平移，以及本次明确授权的 ATRI 研究股票轴例外外，US daily/weekly 已对齐 A 股 faithful。ATRI 例外只改变 symbol 轴，不改变任何训练参数、窗口、标签或年度链：

| 语义锚点 | A 股 | US | 判定 |
|---|---|---|---|
| scaler anchor | <2017 | <2019 | 等距 +2 年 |
| cold-start pre-roll | 2017 | 2019 | 等距 +2 年 |
| 首个 formal 年 | 2018 | 2020 | 等距 +2 年 |
| 模型 | 16 alpha / 16 risk；BiGRU out-last；无 projection | 相同 | PASS |
| 初始化与 seeds | fp32；990203,3407,1729,1447,42 | 相同 | PASS |
| daily/weekly 几何 | 30/150 daily sessions | 相同 | PASS |
| 标签 | rank-cdf fwd10 / rank-cdf fwd20；raw fwd20 val R² | 相同 | PASS |
| 窗口 | 10 年 train + 1 年 val；val 尾部裁 12 日 | 相同 | PASS |
| 优化 | Adam 1e-4；clip 15；200 ep；patience 20 | 相同 | PASS |
| 日期 shuffle | 每 ep 在完整训练日期域 RandomState permutation，再 batch 内跳无效日 | 相同 | PASS |
| 年链 | 同 seed 上一年 checkpoint warm-start | 相同 | PASS |
| resume | epoch 原子保存；优先于 warm-start；恢复 optimizer/early-stop/RNG | US 按 P14 加固 | PASS |
| GPU 调度 | pack 常驻 GPU、epoch 末单次同步 | US 按 P14 落地 | PASS |

年度边界被代码与测试同时锁定：

- 2019 checkpoint：train 2008–2017，val 2018，clean cold-start；只作 2020 预训练。
- 2020 checkpoint：train 2009–2018，val 2019；强制承接 2019 同 path、同 seed、同 r3 identity。
- serving/formal：只允许 2020–2026；2019 请求直接拒绝。
- 2019 checkpoint 不进入正式模型集合，也不参与 exact 5-seed formal 合成。

US 额外保留两项平台硬化：resume 保存/恢复 RNG；非有限梯度 fail-closed。它们用于满足 P14，不应为了机械贴合 A 股当前实现而回退；后续宜反向同步到 A 股 canonical。

## 4. A/B/C/D 审计结论

- A — 特征实现审计：PASS。五物理矩阵、direct OHLC4、exact order、CPU/GPU scaler 和 zero-volume 语义一致。
- B — SPEC 审计：PASS_WITH_WARN。SPEC 0.3.14 已冻结六字段、ATRI 研究剔除边界与 2019/2020 年链；结构校验仅有来源标注类 WARN，不阻塞实现。
- C — 训练对拍审计：PASS。daily/weekly 模型 state、初始化、前向、损失、标签、窗口、shuffle、early-stop 与 A 股 faithful 对拍；发现的 resume 优先级、pack/checkpoint 深校验和低覆盖语义差异均已修正。
- D — 依赖闭包审计：PASS。active r3 无旧代理依赖，r2/r3 产物隔离；遗留文案与 SPEC 状态已更新。

## 5. 本地确定性门

- pytest tests/test_us_abcm_r3_alignment.py tests/test_us_abcm_data_gates.py：**54/54 PASS**。
- pytest tests/test_fmp_eod_integrity_audit.py：**4/4 PASS**。
- Python py_compile：PASS。
- Ruff 运行级错误 F821,E9：PASS。完整 Ruff 仍有 18 条继承自 A 股 faithful 代码形状的 N806/N812 命名告警；未做会扰动对拍的纯命名重构。
- validate_spec.py：PASS_WITH_WARN（66 行研报来源标注缺失）。
- post_spec_check.py：PASS_WITH_WARN（3 条非阻塞历史/章节启发式告警，FAIL=0）。
- 5/5 metadata+footer preflight：PASS，公共覆盖 2006-01-04→2026-08-25。
- 官方 session：5192。
- 过滤 ATRI 后真实 matrix 全量 DQ：**PASS，0 findings**；源统计仍观察 ATRI，研究副本过滤 25,965 cells，其中 972 个为 fp32 溢出值；ATRI 之外无 fp32 溢出。
- pack 半成品：无。

## 6. ATRI 诊断、研究剔除与全市场扫描

ATRI 已由多条互相独立的证据确认是 FMP 历史价格十进制尺度错误，而不是普通拆股导致的合理历史差异：

- full 与 nominal 的 4,949 个 OHLC 日点逐点相同；2005 年以后没有 FMP split 事件，因此不能用“full 被拆股调整”解释。
- SEC 2023-06-30 官方收盘锚点为 565.70 美元，FMP close 为 0.5657；同季现金分红 2.20 美元与 FMP `adjDividend=2.20` 一致，说明价格被缩小、分红却没有一起缩小。
- provider `vwap` 和 `change` 与 OHLC 的比值长期稳定在 100 或 1000，`changePercent` 又与低尺度 OHLC 的涨跌幅一致，形成独立的内部尺度证据。
- 81 次现金事件按 `1+D/C` 累乘把现金复权因子推至约 9.07e41；2023-09-14 至 2024-08-30 四张调整后 OHLC 共 972 个单元溢出 fp32，volume 不受影响。

用户裁定后的边界是：raw 与 matrix 不修、不删 ATRI；ATRI 在 pack 之前从研究工作视图过滤，不进入 scaler、标签、KNN、训练、serving 或 formal。剔除列表写入 pack canonical hash，训练与 runtime loader 再次拒绝含 ATRI 的股票轴。不得按 100/1000 猜测修价，也不得自动剔除其他候选；FMP 更正后仍需重新核验并由用户决定是否恢复。

FMP 全市场 EOD 确定性扫描覆盖 22 个年度分区、20,491,522 行：日期、symbol、主键重复和读取错误均为 0；发现 14 行非正 OHLC（9 个 symbol）、1,196 行 OHLC 高低边界异常（256 个 symbol），以及 66,705 行联合尺度候选（42 个 symbol，其中 38 个持续至少 5 日）。联合尺度候选只是“OHLC 与 provider change/vwap 的调整口径可能不一致”的预警；只有 ATRI 具备 full=nominal、无同期 split、外部实价锚点和分红尺度错配的完整确认链，因此本轮只剔除 ATRI。

过滤后的真实 matrix 全量 DQ 已 PASS：六字段横截面、daily 30 日窗、weekly 150 日窗和 `<2019` scaler 可行性均通过，ATRI 之外没有 fp32 溢出。本轮按用户指令只推进 daily：2019 / S1 pack、训练、推理和统计报告均在远端原始 pack 上完成验证；weekly 训练已停止，2020 未启动。

## 7. 2019 / daily / S1 超参数消融结果

- 计算：2×H20，严格每卡 2 个训练进程；9 个新候选，另只读引用历史冻结 16/16。
- 结构：所有候选满足 `alpha_count == risk_count`；仅新增训练 8/8，16/16 不重训；模型拓扑、联合损失与 faithful 验证口径不变。
- 早停：全部候选最佳 faithful validation R² 位于 epoch 1；之后连续 20 轮未改善，epoch 21 触发 `patience=20` 并恢复 epoch 1。
- loss：全部候选的训练与验证 composite total loss 从 epoch 1 到 21 均下降，但 faithful validation R² 同期下降。该现象体现联合分解 loss 与完整收益样本外解释力并非同一目标，不构成梯度失效；真实训练的 gradient clip rate 全为 0。
- 推理：每个候选 252 个 2019 交易日、7,654 个股票，ATRI 不在股票轴；20 日循环区块 bootstrap，2,000 次。

| 配置 | Best val R² | 2019 OOS R² | 相对 16/16 | IC20 | RankIC20 | 结论 |
|---|---:|---:|---:|---:|---:|---|
| 冻结 16/16 | 0.06064 | 0.05292 | 0 | 0.01371 | 0.06109 | 基线 |
| LR 5e-5 | 0.06531 | 0.05899 | +0.00607 | 0.01649 | 0.06454 | 首选单变量调整 |
| Lookback 60 | 0.06053 | 0.05319 | +0.00027 | 0.01928 | 0.07208 | 组合确认候选 |
| 8/8 heads | 0.02825 | 0.02367 | -0.02925 | 0.01962 | 0.06297 | 不替换 16/16 |

完整交互图、所有候选训练/验证 loss 曲线及统计区间见 [DEBUG_REPORT.html](DEBUG_REPORT.html)。本轮仍属于反复使用的 2019 开发集单 seed 证据，不提供 seed 稳健性、2020、serving 或 formal 资格。

## 8. Verdict

当前 verdict：

**FEATURE_CONTRACT_PASS / TRAINING_CODE_ALIGNED / 2019_DAILY_ABLATION_PASS / FORMAL_PENDING**

当前只完成了 2019 / daily / S1 的超参数研究门。推荐先以 `LR=5e-5 + Lookback=60` 补一个同 seed、daily 的组合确认；未经用户新指令，不扩 seed、不恢复 weekly、不启动 2020 或 serving/formal。FMP 源级候选继续单独审计，不与 US ABCM 训练参数混在一起处理。
