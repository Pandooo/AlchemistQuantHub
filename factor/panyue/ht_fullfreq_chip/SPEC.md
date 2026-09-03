# SPEC — ht_fullfreq_chip

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段（必填，主因子 = 自研终端合成因子）**:
> - **factor_code**: `HT_FULLFREQ_CHIP`
> - **factor_name**: `华泰全频段融合与筹码龄端到端合成因子`
> - **author**: `panyue`
> - **version**: `0.2.2`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `将忠实复现的华泰全频段融合因子2.0与筹码龄分层端到端因子做截面标准化后1:1合成的自研终端因子`
>
> **SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: `基于全频段量价特征的选股模型（华泰证券，2023-12-08）+ 如何捕捉长时间序列量价数据的规律（华泰证券，2024-03-14）+ 基于筹码分层结构的端到端AI因子（华泰证券，2026-06-02）`
> - **文献ID**: manual_20260331_962b87 + manual_20260331_7519ff + manual_20260710_2f9625
> - **因子族**: `huatai_ai_quant`
> - **风格预分类**: `机器学习 / 深度学习 / 多频率量价 + 筹码结构`
> - **架构路径**: `multi_stage`
> - **架构依据**: `A/B四个独立复现叶子 → HT_FULLFREQ_FUSION（1:1:1:3）；C筹码龄、投资者分层、动态筹码流分别独立复现；自研终端仅使用 FullfreqFusion 与 ChipAge（1:1），不冒充报告C的合成组合。`
> - **复现起始**: `2017-01-04`（原文锚点起始；真实执行起点受 Level2 覆盖门控）
> - **复现截止**: `2026-05-29`（不同来源锚点截止分别见 SPEC.1/8）
> - **当前门控**: `CP0_PASS / FORMAL_TRAIN_AND_CHIP_INFERENCE_BLOCKED`；公共 `IndexedGpuWindowPack` 与合成 15m/LF device-side gather、LF partial-period parity 已完成，但两 trainer 在正式 matrix assembler、lineage、全链 parity 与 CUDA 显存/no-sync 审计完成前仍于任何大矩阵读取/checkpoint 写入之前以 `P14_GPU_WINDOW_PACK_PENDING` 硬阻断；`FactorChipLayer.calc` 另以 `CHIP_EXACT_REBIN_PENDING + CHIP_INCREMENTAL_INFERENCE_PENDING + CHIP_GENESIS_STATE_PENDING` 阻断。当前只完成 `D<=150/N<=8` 的 longdouble 精确黄金参考，不把它冒充生产引擎。

---

## 1 来源

### 1.1 报告 A — Patch 改进与全频段融合因子 2.0

- **标题**: 《如何捕捉长时间序列量价数据的规律》（人工智能系列之 75）
- **文献 ID**: manual_20260331_7519ff
- **作者/机构**: 林晓明、何康、卢炯 / 华泰证券
- **发布日期**: 2024-03-14 📖 p1
- **稳定地址**: `.data/literature/docs/manual/20240314【华泰金工】人工智能75：如何捕捉长时间序列量价数据的规律.pdf`
- **原文样本外区间**: 2017-01-04 ～ 2024-02-29 📖 p10-p13
- **依赖内容**: 15 分钟/30 分钟 GRU、PatchModel1、PatchModel2，三模型合成，以及全频段 2.0 的 `1:1:1:3` 合成。

关键原文事实：

- p8（表11）: 15 分钟模型使用过去 20 日 × 每日 16 段 × 6 个量价特征，标签为未来 10 日收益。
- p10（表15）: 15 分钟 GRU、PatchModel1、PatchModel2 合成后 RankIC 为 9.58%，TOP 年化超额为 24.65%。
- p13（图表21）: 全频段 2.0 将 15m、30m、HF-DL、LF-MT 按 1:1:1:3 合成。
- 15 分钟输入为过去 20 日、每日 16 段、OHLC/VWAP/Volume 六特征；30 分钟输入为过去 40 日、每日 8 段、22 个高频特征。📖 p8 图表 11-13
- 三类模型均为 1 层 GRU、隐层 30；GRU 输出、PatchModel1 Attention 输出、PatchModel2 Concat 输出后均接 BN 与 FC。📖 p8-p9
- 损失为预测与标签截面 IC 的相反数；batch size 5000，Adam，学习率 0.005，最大 100 epoch，early stop 10。📖 p8-p9
- 样本内自 2013 年开始、每 5 个交易日抽样、按时间先后 4:1 划分训练/验证、每半年重训；不同随机种子训练 3 次后等权。📖 p8-p10
- 15 分钟与 30 分钟叶子均为 `GRU + PatchModel1 + PatchModel2` 三模型等权，不是只训练一个 Patch 模型。📖 p10-p11
- 全频段 2.0 的四叶权重为 `15m:30m:HF-DL:LF-MT = 1:1:1:3`。📖 p13

### 1.2 报告 B — 高频 27 因子与低频多任务模型

- **标题**: 《基于全频段量价特征的选股模型》（人工智能系列之 72）
- **文献 ID**: manual_20260331_962b87
- **作者/机构**: 林晓明、何康、卢炯 / 华泰证券
- **发布日期**: 2023-12-08 📖 p1
- **稳定地址**: `.data/literature/docs/manual/20231208【华泰金工】人工智能72：基于全频段量价特征的选股模型.pdf`
- **原文样本外区间**: 2017-01-04 ～ 2023-11-30 📖 p16-p21
- **依赖内容**: 高频 27 因子完整清单、HF-GRU 合成、日/周/月共享 GRU 多任务模型与全频段 1.0。

关键原文事实：

- 高频输入为 15 个分钟因子、8 个逐笔成交因子、4 个逐笔委托因子，共 27 项；模型输入过去 40 个交易日。📖 p6-p16、图表 44
- 高频预处理为中位数去极值、行业与市值中性化、截面 z-score、缺失填充；标签为 `T+1～T+11` 收益的截面 z-score。📖 p16 图表 44
- HF 模型是 1 层 GRU（hidden=30）→ BN → FC → Sigmoid，使用 `-IC` loss；训练和重训参数同 A，3 个随机种子等权。📖 p16
- 低频模型输入日频 40 日、周频 20 周、月频 12 月的 OHLC/VWAP/Volume；三频共享同一个 GRU，分别经 BN+FC 得到三个任务预测并等权。📖 p18 图表 50-51
- 低频损失为三任务各自 `-IC` 之和，加任务预测两两相关性惩罚，`lambda=0.01`。📖 p18
- B 报告名义训练自 2013 年开始，但逐笔数据说明显示实物覆盖约从 2014 年起；该内部覆盖不对称必须保留披露，禁止补零制造 2013 年 L2。📖 p6、p16

### 1.3 报告 C — 筹码分层端到端模型

- **标题**: 《基于筹码分层结构的端到端 AI 因子》（人工智能系列之 105）
- **文献 ID**: manual_20260710_2f9625
- **来源文件 ID**: `gangtise-file:452414751147446272`
- **作者/机构**: 何康、浦彦恒 / 华泰证券
- **发布日期**: 2026-06-02 📖 p1
- **稳定地址**: `.data/literature/docs/manual/20260602【华泰金工】人工智能105：基于筹码分层结构的端到端AI因子.pdf`
- **原文样本外区间**: 2016-12-30 ～ 2026-05-29 📖 p7-p14
- **依赖内容**: 筹码分布、筹码龄与投资者类型递推、CNN+GRU、动态筹码流对照模型。

关键原文事实：

- 日内新增筹码在 `[low, high]` 上用以 VWAP 为峰值的三角分布估计；筹码按换手率递推。📖 p4-p5
- 筹码龄分四组 `[1,2] / [3,10] / [11,100] / [101,+∞)`；投资者分层是另一套独立模型，不能与筹码龄拼成 8 通道主模型。📖 p5-p8
- 输入预处理依次为：以当日 close 重基准并取对数、映射到 `[-0.7,0.7]` 的 32 个价格格；所有通道联合归一化；平方根压缩。📖 p7
- 模型为两层 Conv1D（32 通道、kernel 5/3）+ 两层 GRU（hidden=64）+ Linear + BN；窗口 30 日、dropout 0.1、AdamW、lr `1e-3`、weight decay `1e-4`、`-IC` loss、5 个种子。📖 p7
- 训练/验证/测试是滚动 `10 年 + 1 年 + 1 年`，股票池为中证全指。📖 p7
- 动态筹码流是 20 个手工特征过去 30 日输入 GRU 的独立对照模型，不是筹码龄端到端模型内部通道。📖 p9-p10 图表 13-14

### 1.4 依赖报告闭包

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
|---|---|---|---|---|
| manual_20260331_962b87 | 基于全频段量价特征的选股模型 | 27 高频因子、HF-GRU、LF 多任务、1:3 | SPEC.3-8 | 已读全文 |
| manual_20260331_7519ff | 如何捕捉长时间序列量价数据的规律 | 15m/30m Patch 模型、2.0 的 1:1:1:3 | SPEC.3-8 | 已读全文 |
| manual_20260710_2f9625 | 基于筹码分层结构的端到端AI因子 | 筹码递推、三类 C 因子、训练口径 | SPEC.3-8 | 已读全文 |

### 1.5 范围裁决与暂停状态

- **用户裁决（方案 1）**: 保留项目名 `ht_fullfreq_chip`；A/B/C 各上游忠实复现；终端 `HT_FULLFREQ_CHIP` 是跨报告自研变体，不引用报告 C 的终端组合绩效。
- **终端拓扑**: `zscore(HT_FULLFREQ_FUSION) : zscore(HT_CHIP_LAYER) = 1:1`。
- **C 的独立对照**: `HT_CHIP_INVESTOR` 与 `HT_CHIP_DYNAMIC_FLOW` 单独回测，不进入自研终端。
- **暂停推进**: 是（仅阻断真实训练、CP1/CP2、backtest 与 standard；允许完成静态 construct）。
- **暂停原因**:
  1. A 的 30 分钟 22 项输入名称/公式未在报告披露，未经资料补充不得用自创 22 项替代；
  2. B 的逐笔成交/委托 Level2 当前未接入；
  3. 用户将提供 Level2 数据结构样例后，才生成专有环境 standalone 聚合脚本并确定实际 matrix 契约；
  4. 正式 checkpoint 尚未训练，CP2 不得用随机模型、预计算 score 或动量 fallback 伪造通过；
  5. 固定相对 32-bin 递推把范围外质量压进首末 bin 后，无法在后续价格重基准时恢复尾部真实位置（`CHIP_EXACT_REBIN_PENDING`）；该已知错误路径已从 construct 删除，只保留有尺寸硬上限的精确黄金参考。逐 bar 重扫全部 cohort 又会形成二次复杂度（`CHIP_INCREMENTAL_INFERENCE_PENDING`），不能作为生产修复；
  6. 原文第四组为 `[101,+∞)`，而当前 `Dependency.window=6000` 是 run-start 相关的有限截断。生产状态必须固定可观测 genesis（股票上市日与最早完整上游覆盖的较晚者）并使随机单日重放、分段执行与长区间连续执行完全一致；该平台状态/恢复协议完成前标记 `CHIP_GENESIS_STATE_PENDING`。
- **是否废弃**: 否。

---

## 2 经济逻辑

### 2.1 全频段量价

- 量价序列包含非线性、时序性以及不同采样尺度的信息；分钟、日/周/月数据分别刻画不同时间尺度，模型合成旨在提取互补信息。📖 A p1-p3；B p5
- PatchModel1 将每个交易日视为 patch，先学习日内结构再在日期间做 Attention；PatchModel2 按特征拆 patch，学习单特征长序列。二者用于补充传统 GRU 的长序列信息遗忘与周期结构不足。📖 A p4-p7
- 报告只证明相关模型/因子的经验相关性与样本外表现；不把“截面 z-score”等同于行业/市值中性，也不声称四叶天然正交。

### 2.2 筹码结构

- 筹码分布刻画存量持仓成本、浮盈亏与价格区间上的压力/支撑，和只描述边际成交的传统量价信息不同。📖 C p3
- 筹码龄刻画持仓时间异质性；投资者类型刻画订单金额分层的交易行为差异。报告未证明机构成本必然领先市场，不在本 SPEC 添加该推断。📖 C p3-p6
- CNN 学习价格轴形态，GRU 学习筹码结构随时间变化；端到端筹码龄模型在报告内优于静态与动态手工筹码对照。📖 C p7-p10

### 2.3 自研终端

- `HT_FULLFREQ_CHIP` 的 1:1 合成是用户选择的跨报告设计，不是 C 报告的基准 AI 组合。
- 合成前分别做 T 日截面 z-score，使固定权重对应同量纲信号；缺任一上游时输出 NaN，保持固定权重含义，不对可用项重归一。
- 终端只在两条上游都具备真实数据与完整 checkpoint 的日期上评估，覆盖区间取严格交集。

### 2.4 失效条件

- 历史规律随市场结构变化而失效、模型可解释性有限、深度模型随机性。📖 A/C 风险提示
- 日频订单流颗粒度粗，投资者类型划分可能弱化；Level2 可改善但会显著缩短历史。📖 C p17
- 数据口径、订单阈值、主动买卖判定或公司行为处理改变会造成结构断点；必须版本化而不能跨版本拼接。

---

## 3 参数词汇表

### 3.1 A：15m / 30m Patch 模型

| 参数 | 15m | 30m | 来源/约束 |
|---|---:|---:|---|
| `lookback_days` | 20 | 40 | 📖 A p8 |
| `bars_per_day` | 16 | 8 | 📖 A p8；午休分段，不跨交易日/午休聚合 |
| `feature_count` | 6 | 22 | 📖 A p8；30m 22 项未披露，当前 BLOCK |
| `features_15m` | OHLC/VWAP/Volume | — | 📖 A p8 |
| `model_variants` | GRU/Patch1/Patch2 | GRU/Patch1/Patch2 | 📖 A p8-p11，三模型等权 |
| `gru_hidden` | 30 | 30 | 📖 A p8-p9 |
| `gru_layers` | 1 | 1 | 📖 A p8-p9 |
| `label` | `T+1～T+11` 10 日收益 | 同左 | 📖 A p8，训练标签截面 z-score |
| `sample_step` | 5 个交易日 | 5 个交易日 | 📖 A p8 |
| `train_val_split` | 时间顺序 4:1 | 时间顺序 4:1 | 📖 A p8 |
| `retrain_frequency` | 半年 | 半年 | 📖 A p8 |
| `batch_size` | 5000 | 5000 | 📖 A p8 |
| `optimizer/lr` | Adam / 0.005 | Adam / 0.005 | 📖 A p8 |
| `loss` | `-IC` | `-IC` | 📖 A p8-p9 |
| `max_epoch/early_stop` | 100 / 10 | 100 / 10 | 📖 A p8 |
| `seed_count` | 3（0,1,2） | 3（0,1,2） | 📖 A p10；使用连续 seed 适配 registry |

### 3.2 B：高频 27 因子与低频多任务

| 参数 | 当前值 | 来源/约束 |
|---|---:|---|
| `hf_feature_count` | 27 | 15 分钟 + 8 成交 + 4 委托，📖 B p6-p16 |
| `hf_lookback` | 40 交易日 | 📖 B p16 |
| `hf_model` | GRU(1层, hidden30)→BN→FC→Sigmoid | 📖 B p16 |
| `hf_preprocess` | median winsor → 行业市值中性化 → CS z-score → 缺失填充 | 📖 B p16；每个 T 只用 T 截面/训练期统计 |
| `lf_windows` | 日40 / 周20 / 月12 | 📖 B p18 |
| `lf_features` | OHLC/VWAP/Volume（6） | 📖 B p18 |
| `lf_preprocess` | 序列各值除以该序列最后值，再逐位置/特征 CS z-score | 📖 B p18；分母 0/缺失则该样本无效 |
| `lf_model` | 共享 GRU(hidden30,1层)+三个 BN/FC head | 📖 B p18 |
| `lf_loss_lambda` | 0.01 | 三任务 `-IC` + 两两预测相关惩罚，📖 B p18 |
| `train_protocol` | 2013起、5日抽样、4:1、半年重训、100/10、Adam 0.005 | 📖 B p16-p18 |
| `seed_count` | 3（0,1,2） | 📖 B p16 |

### 3.3 C：筹码模型

| 参数 | 当前值 | 来源/约束 |
|---|---:|---|
| `price_bins/range` | 32 / `[-0.7,0.7]` | log(cost/current_close)，📖 C p7 |
| `chip_age_groups` | `[1,2],[3,10],[11,100],[101,+∞)` | 📖 C p5 |
| `input_window` | 30 交易日 | 📖 C p7 |
| `age_channels` | 4 | 筹码龄主模型，📖 C p5-p8 |
| `investor_channels` | 4 | 独立模型，📖 C p6-p8 |
| `dynamic_feature_count` | 20 | 独立 GRU 对照，📖 C p9-p10 图表13 |
| `cnn` | Conv1D 32ch, kernel 5/3, padding 2/1 | 📖 C p7 |
| `gru` | 2层, hidden64, dropout0.1 | 📖 C p7 |
| `optimizer` | AdamW, lr `1e-3`, weight_decay `1e-4` | 📖 C p7 |
| `loss/label` | `-IC` / `T+1～T+11` 10日收益；训练时做 CS z-score | 标签区间见 📖 C p7；CS z-score 为 `[假设/实现等价]`，因同一截面正仿射变换不改变 Pearson IC |
| `split` | 10年训练 + 1年验证 + 1年测试 | 📖 C p7；不可因数据晚起缩短 |
| `seed_count` | 5（0,1,2,3,4） | 📖 C p7 |
| `universe` | 中证全指 | 📖 C p7；使用 PIT 历史成分 |
| `turnover_unit` | matrix 百分点 ÷100 后裁剪到 `[0,1]` | `[假设]` 本地 matrix 实值抽样验证后的实现口径 |

### 3.4 合成与 artifact 参数

| 参数 | 当前值 | 来源/约束 |
|---|---:|---|
| `fullfreq_weights` | `1:1:1:3` | 📖 A p13 |
| `terminal_weights` | `1:1` | `[假设]` 用户裁决：FullfreqFusion : ChipAge |
| `combine_scale` | 每个上游先做 T 日 CS z-score | `[假设]` 实现契约：固定权重可比 |
| `combine_missing` | 严格交集；任一上游缺失则结果 NaN | `[假设]` 实现契约：禁止 available-weight 重标 |
| `checkpoint_version` | 2 | `[假设]` 实现契约：每个 factor/variant/serve_period/seed 可追溯 |
| `checkpoint_policy_A_B` | 半年 serving period，exact-period only | 📖 A/B；禁止“最新可用”fallback |
| `checkpoint_policy_C` | 年度 10+1+1 rolling，exact-period only | 📖 C |
| `checkpoint_required_meta` | identity + timeline + universe + lineage + recipe + artifact SHA256 | `[假设]` 实现契约：完整字段与不等式见 SPEC.4.5，不能只做 manifest 自洽检查 |

---

## 4 因子定义

### 4.1 A：15m / 30m 三模型

设输入 `X∈R^(N×D×B×F)`：

```text
GRU:       flatten(D,B) → GRU(1层,hidden30) → BN → FC
Patch1:    每日 B×F → shared GRU → 日隐状态序列 → tanh-attention → BN → FC
Patch2:    每特征 D×B → feature-specific GRU → concat(F个隐状态) → BN → FC
leaf_score = mean(seed_ensemble(GRU), seed_ensemble(Patch1), seed_ensemble(Patch2))
```

- 15m 预处理：每个样本每条特征时序除以自身均值，再对相同时间位置/特征做 T 日截面 z-score。📖 A p8
- 30m 预处理：22 特征分别做中位数去极值、行业/市值中性化、截面 z-score、缺失填充。📖 A p8
- 30m 的 22 项名称/公式仍未披露；HT_FULLFREQ_30M 在资料补齐前必须显式抛出数据契约 BLOCK，禁止用“日频6项+自创16项”替代。

### 4.2 B：HF-GRU 与 LF-MT

高频叶子：

```text
X_hf[T] = 过去40日 × 27个已聚合高频因子
pred_hf = Sigmoid(FC(BN(GRU_1layer(X_hf).last)))
loss_hf = -corr_cs(pred_hf, zscore_cs(label_10d))
```

低频叶子：

```text
h_d = shared_GRU(preprocess(daily_40)).last
h_w = shared_GRU(preprocess(weekly_20)).last
h_m = shared_GRU(preprocess(monthly_12)).last
y_d,y_w,y_m = FC_d(BN_d(h_d)), FC_w(BN_w(h_w)), FC_m(BN_m(h_m))
pred_lf = (y_d+y_w+y_m)/3
loss = -[corr(y_d,y)+corr(y_w,y)+corr(y_m,y)]
       +0.01*[corr(y_d,y_w)+corr(y_d,y_m)+corr(y_w,y_m)]
```

周/月 K 线确定性聚合：open=首日、high=max、low=min、close=末日、volume=sum、VWAP=`sum(total_turnover)/sum(volume)`；VWAP 禁止简单平均。推理日为 T 时，周频与月频都使用**截至 T 已可见的当周/当月 partial period**，不等待自然周/月结束，也不读取 T 后数据；训练与推理必须保持同一 partial-period 口径。

### 4.3 C：筹码递推与三个独立模型

对日 `t`，先在**物理价格轴** `[low_t, high_t]` 上构造以 `vwap_t` 为众数的归一化三角分布，其 CDF 记为 `F_t(p)`；禁止先取 log 再在 log 轴上重新构造三角形。先令 32 个 log-price bin 中心 `g_i` 等距覆盖 `[-0.7,0.7]`，再定义 33 个边界 `b_0=-∞`、`b_32=+∞`、`b_i=(g_(i-1)+g_i)/2 (i=1..31)`，使首末 bin 吸收范围外质量。对目标日 T，先将来源日 s 的 low/high/vwap 按 `adj_s/adj_T` 转成 T 日物理价格口径，再按 `q_i=close_T*exp(b_i)` 用物理价格 CDF 积分：

```text
D_(s→T)[i] = F_(s→T)(q_(i+1)) - F_(s→T)(q_i),  i=0..31
```

因此每个 bin 保存的是概率质量而非中心点密度；低于 `-0.7` 的质量并入首 bin，高于 `0.7` 的质量并入末 bin，总质量必须守恒。随后才进行筹码递推：

```text
C_t(p) = (1-turnover_t) C_(t-1)(p) + turnover_t D_t(p)
A_t(1,p) = turnover_t D_t(p)
A_t(a+1,p) = (1-turnover_t) A_(t-1)(a,p)
C_t^g(p) = sum_{a in g} A_t(a,p)
```

四个 age 通道联合归一化后取平方根，过去 30 日张量进入 `ChipCNNGRU(4 channels)`，得到 `HT_CHIP_LAYER`。

停牌与真实数据缺口必须分开处理：当 `suspended_t=1` 且价格/VWAP/换手缺失时，按合法停牌处理（当日换手为 0、筹码状态原样留存）；当股票在当日已上市且属于运行股票池、`suspended_t!=1`，但任一递推必需字段缺失时，视为真实数据缺口，该 symbol 自该日起及后续状态全部无效，禁止用 forward-fill 或 `turnover=0` 静默续算。恢复计算必须从一段完整、已验证的历史重新初始化。

**生产状态引擎硬门**：32 个 log bin 是模型输入投影，不得直接充当丢失尾部位置的唯一递归状态。若把 `(-∞,b_1)` / `(b_31,+∞)` 的全部质量压到首末 bin 中心，再随次日 close 移动，会在极端价格变化或长期持仓时产生不可逆偏差。该固定维状态不可能精确修补：仅考虑不同物理价格上的退化三角形，D 个 cohort 已形成 D 个可独立取权的 CDF 跳点，而未来 close 产生的查询边界可落在任意跳点之间，因此精确状态至少保留 `Ω(D)` 个位置/权重自由度。

黄金参考固定在绝对复权价格轴，来源 cohort `s` 保存：

```text
L_s = low_s*adj_s/P0, M_s = vwap_s*adj_s/P0, H_s = high_s*adj_s/P0
w_s(T) = turnover_s * product_(u=s+1..T)(1-turnover_u)
q_i(T) = close_T*adj_T/P0 * exp(b_i)
C_(g,T)(q) = sum_(s in group_g(T)) w_s(T) * F_triangle(q; L_s,M_s,H_s)
bin_(g,i,T) = C_(g,T)(q_(i+1)) - C_(g,T)(q_i)
```

这一路径直到目标日查询才投影 32 bins，所以曾离开有限 grid 的质量可以重新进入。construct 现有 `build_chip_age_history_golden` 使用独立 scalar CDF、`np.longdouble`、直接 source×target 扫描，并硬限制 `D<=150/N<=8`；它只用于质量守恒、tail 回流、`turnover=1` 清仓、停牌跨龄、2→3/10→11/100→101、复权不变性和未来生产引擎 parity，超过上限必须失败。

可生产的精确增量结构可利用三角 CDF 在 `L/M/H` 间的分段二次多项式：每个 cohort 写入三处 `(ΔA,ΔB,ΔC)` 事件，按物理价格做 prefix query，同时维护四个年龄组；统一生存衰减用 lazy global scale，日更只迁移 `T-2/T-10/T-100` 三个 cohort 并插入当日 cohort。复杂度下界约为 `O(N*T*33*log D)`、状态 `O(ND)`。5000 股×6000 日最坏约 3000 万 cohort / 9000 万断点事件，紧凑编译型分片实现连同索引/输入预计约 6～10GB；Python object 版会显著超过 20GB，不能放进 `factor.py`。

因此生产放行条件是另行评审的编译型/分片状态服务或等价高效实现，并保证 `Factor.calc` 的逐 bar 语义纯度；当前项目不修改冻结的 BaseFactor 生命周期，也不把研究特征塞入 matrix。正式引擎必须一次顺序扫描或从固定 genesis 的可审计 snapshot 恢复，禁止每个 output bar 重扫全部历史。`FactorChipLayer.calc` 同时标记 `CHIP_EXACT_REBIN_PENDING`、`CHIP_INCREMENTAL_INFERENCE_PENDING` 与 `CHIP_GENESIS_STATE_PENDING`。

**固定 genesis**：第四组 `101+` 从 `max(股票上市日, 最早完整 low/high/close/VWAP/turnover/adj 覆盖日)` 开始积累，并跨 FactorRunner 分段保持同一状态语义；6000 只可作为当前 loader 的显式 blocker，不得解释为 `+∞`。首次、随机单日、倒序、日期断档必须从固定 genesis/snapshot 重放；连续运行的实例级 memo 只能作为优化，输出须与无缓存重放完全相等。退池状态不得冻结后直接复用，复入必须由固定 genesis/snapshot 恢复。

生产 gap 状态还必须显式接收历史 PIT membership 与上市日。当前参考 builder 只用首个有效 `close+adj` 近似上市起点，不能证明“已上市且当日属于运行池”的完整语义；low>high 或 VWAP 超出 `[low,high]` 也不得无条件 swap/clip，容差需在真实数据 DQ 后冻结，超容差作为数据缺口。上述条件在状态引擎完成前均保持 BLOCK。

投资者分层独立递推：

```text
BuyTurn_t^b  = turnover_t * BuyVolume_t^b / TotalVolume_t
SellTurn_t^b = turnover_t * SellVolume_t^b / TotalVolume_t
VWAP_t^b     = BuyValue_t^b / BuyVolume_t^b * AdjFactor_t
C_t^b(p)     = (1-SellTurn_t^b) C_(t-1)^b(p) + BuyTurn_t^b D_t^b(p)
```

四个投资者通道进入独立 ChipCNNGRU，得到 HT_CHIP_INVESTOR。Gild 5/30/100 万档只能作为 gild-2009-proxy 数据变体；原文 Wind 4/20/100 万口径的锚点不能与 proxy 直接对账。

动态筹码流按 C 图表 13 的 20 个特征（换手/留存、新流入与流出成本、盈利比例、成本/峰值变化、集中度/熵及变化、低/近/高成本净流、winner/loser outflow）构造过去 30 日序列，进入与 C 训练参数一致的独立 GRU，得到 HT_CHIP_DYNAMIC_FLOW。原文未披露“主峰区域”和低/近/高成本区间阈值，资料补齐前这些阈值标记 BLOCK，不擅自取数。

### 4.4 合成公式

令 `Z_T(s)` 为只使用 T 日有效截面的 z-score（样本数不足或标准差为 0 返回 NaN）：

```text
HT_FULLFREQ_FUSION_T = [Z(F15)+Z(F30)+Z(FHF)+3*Z(FLF)] / 6
HT_FULLFREQ_CHIP_T   = [Z(HT_FULLFREQ_FUSION)+Z(HT_CHIP_LAYER)] / 2
```

两式均采用严格交集。HT_CHIP_INVESTOR 与 HT_CHIP_DYNAMIC_FLOW 不进入终端。

### 4.5 训练、推理与 checkpoint 单执行路径

```text
训练器：Dependency 对应 matrix → 与 factor.py 共享特征函数 → GPU pack → train
      → exact serving-period checkpoint + manifest
推理：Factor.calc(data) → 同一特征函数 → 精确解析 serving period
      → 校验全部 seed/schema/scaler/PIT metadata → model.eval/no_grad → Series
```

- `factor.py` 不读 raw、cache、pack 或预计算 score parquet，不导入 MatrixAdapter/训练器。
- 训练器只读 matrix，不读 raw；不输出年度 score parquet。
- 缺任一 seed、manifest、scaler或 exact serving period 时硬失败；禁止选“最新 checkpoint”、随机/动量/上一年分数 fallback。
- 标签样本只有在 `label_end <= train_asof` 时才可进入训练/验证。

checkpoint manifest 与 payload 的强制校验分为六组：

1. **identity**：`checkpoint_version`、SPEC/code version、`factor_code`、`model_variant`、`seed`、精确 `expected_seeds`；payload 与 manifest 逐项相等。
2. **timeline**：`train_start/end`（含 `train_asof`）、`label_start/end`（含 `label_cutoff`）、validation/test start/end、`serving_start/end`；强制 `label_cutoff <= train_asof < serving_start <= current_date <= serving_end`。A/B 还须验证半年 serving period，C 须验证滚动 `10年训练+1年验证+1年测试`。
3. **universe**：按 factor_code 固定 `universe_policy`（A/B=`all_market`，C=`csi_all`）及固定 membership matrix 名；`membership_cutoff == symbol_universe_asof <= train_asof`；记录 membership version/SHA256、eligibility policy、symbol_count，并用可审计 symbol inventory/sidecar 复算 symbol-list hash，不能只校验 64 位字符串长度。
4. **lineage**：全部 matrix 名、版本/schema hash、数据 coverage cutoff、feature order/hash、预处理与 scaler hash、`scaler_fit_cutoff <= train_asof`、单位与复权口径；resolved matrix inventory 必须与代码冻结的 Dependency/glob 集合逐项对照，不能只做 manifest 内部自洽。
5. **recipe**：与代码侧冻结常量比较的 architecture/config hash，以及 loss、optimizer/lr、epoch/patience、sample_step、train/validation split、seed；禁止只对 manifest 自带 `model_config` 再算一次 hash 作为通过依据。
6. **integrity**：每个 checkpoint 的相对路径、字节数、SHA256；`state_dict` strict load；manifest `complete=true` 且 seed inventory 精确完整。

模型内存缓存键固定为“resolved manifest path + manifest SHA256（或等价不可变 artifact version）”，同一 serving period 只加载一次；禁止把逐日 `current_date` 放进缓存键导致每个交易日重复加载并永久驻留。

#### 4.5.1 P14 indexed GPU window 契约

- 公共 `IndexedGpuWindowPack` 的常驻对象仅为 base fields、labels、PIT/eligibility mask、sample/window index 与 scaler torch buffer；train/validation 是共享同一 base storage 的 sample-axis view。
- `date_batches()` 只把 device-side sample index 传给 pure-torch materializer；重叠窗口不作为持久张量物化。正式固定 `batch_dates=1`，保持“一日全截面约 5000 股”的原文 batch 语义及 BN 不跨日期。
- 15m 常驻 base 是从 1min 确定性聚合后的 `[D,S,16,6] float32`，lineage 仍逐项锚定六个 1min matrix；窗口索引 `[N,20]`。完整 `20×16×6` 且 T 日 PIT active 的 symbol 才能参与 CS 统计。当前 pure-torch core 与合成 indexed gather 已通过，但正式分块 assembler、跨年 lookback、lineage/parity 尚未完成。
- LF 常驻 base 是 `[D,S,7]` 日频 raw（OHLC/VWAP/volume/amount）及截至每个 T 的日/周/月索引；step 内 gather 日40，并按 PIT partial period 聚合周20/月12。不得预聚合完整自然周/月后给周中/月中样本使用。当前 pure-torch 周/月聚合、共同完整性 mask、pandas 推理构建器 parity 与合成 indexed pack 已通过；正式 matrix assembler/CUDA 审计仍未放行。
- Chip 先由精确固定-genesis状态引擎生成每日 `[D,S,4,32]` projection base，再用 `[N,30]` 索引组窗；indexed pack 只消除 30 日重叠物化，不解除 exact rebin、incremental inference 或 genesis 三个独立门。
- 合规分块只发生在 epoch 0 前：host 可分年/月聚合并各元素一次 H2D 写入预分配 GPU base；所有 epoch 内不得按年重载、CPU pinned streaming 或只驻留“当前年”。epoch 内 loss/IC 留在 GPU，epoch 末 metrics 统一一次 `.cpu()`；resume/checkpoint 属于 epoch boundary I/O。

按本地物理列上界（all_market=5526、CSI-all=5411）的保守估算：

| 模块 | 常驻 base | 旧重叠窗口 | 建议设备 |
|---|---:|---:|---|
| 15m（2012～2026H1，`D≈3516`） | 约 6.95GiB；labels/mask/close 后约 7.1GiB | 约 25.8GiB | 24GB 稳妥；原始 1min 六字段约 104GiB，禁止常驻 |
| LF | 约 0.51GiB；含 labels/mask/index 约 0.62～0.72GiB | 约 5.81GiB | 8GB 足够 |
| Chip（10y train+1y val，`D≈2674`） | projection 约 6.90GiB；辅助约 0.07GiB | 约 206GiB | CNN/GRU 反传峰值建议 24GB 实测 |

未经 recipe/version/parity 审计不得把 base 静默改成 fp16；Chip fp16 虽可约减至 3.45GiB，仍属于模型口径变更。

### 4.6 时间对齐与方向

- T 日 `calc` 只看到 `ann_date <= T` 且业务日不晚于 T 的 matrix 数据；分钟数据最多到 T 日收盘。
- 训练标签使用 T+1～T+11；评价按原文 5 日收益时使用 T+1～T+6。交易执行遵守 AQH P13：T 出信号、T+1 收盘成交。
- 高预测值代表高未来收益，分组/排名为高值做多；代码如需降序排名，显式 `rank(ascending=False)`。
- universe 是运行合约而不是说明文字：A/B 原文锚点必须单独以 `all_market` 运行；C 叶子及自研 Terminal 必须以 `csi_all` 运行。Terminal 的一次 DAG 运行中，A/B 上游模型仍使用其 `all_market` 训练 checkpoint，但推理截面由 Terminal run 的 `csi_all` PIT 成分物理裁列；不得在同一 machine profile 单元格混写两个 universe。

代码字段映射固定引用：`ricequant_cn_eq_stock_quote_1d_open`、`ricequant_cn_eq_stock_quote_1d_high`、`ricequant_cn_eq_stock_quote_1d_low`、`ricequant_cn_eq_stock_quote_1d_close`、`ricequant_cn_eq_stock_quote_1d_volume`、`ricequant_cn_eq_stock_quote_1d_total_turnover`、`ricequant_cn_eq_stock_vwap_1d_vwap`、`ricequant_cn_eq_stock_turnover_1d_today`、`ricequant_cn_eq_stock_quote_1d_adj_factor`、`ricequant_cn_eq_stock_valuation_1d_market_cap`、`ricequant_cn_eq_stock_industry_sw1_firstindustrycode`、`gild_cn_eq_stock_universe_1d_csi_all_member`、`ricequant_cn_eq_stock_universe_1d_all_market_member`、`ricequant_cn_cs_st`、`ricequant_cn_eq_stock_quote_1d_suspended`、`ricequant_cn_cs_basicinfo_listed_date`。这些名字只用于声明 Dependency/评价过滤，不允许在因子内自行加载 matrix。

### 4.7 口径歧义与裁决

| 歧义 | 裁决 | 状态 |
|---|---|---|
| A 30m 的 22 项 | 不做代理；等待原始清单/公式 | BLOCK |
| B Level2 字段与订单阈值 | 等用户 schema 后按原文公式生成 standalone 聚合脚本 | BLOCK |
| C 投资者数据 | 当前可做 Gild 2009 proxy；精确 L2 另起数据版本，不混合锚点 | 待用户选源 |
| C 动态特征区域阈值 | 等补充资料，不自行设阈值 | BLOCK |
| A/B 半年 checkpoint 与平台 annual registry | mode 编码 half-year 并保留 exact serving 日期；standard 前需 registry v2/调度兼容审计 | BLOCK_STANDARD |
| A/B 量价输入公司行动口径 | 原文未披露分钟/日周月模型输入的复权处理；当前本地 1min/1d matrix 为未复权，不擅自改为复权序列，作为数据源差异与 anchor 偏差归因项；若取得一手证据须先 bump SPEC | ANCHOR_ATTRIBUTION |
| 终端 1:1 | 明确标 self-built，不引用 C 终端业绩 | 已确认 |

---

## 5 数据合约

### 5.1 数据使用边界

- 因子与训练器唯一消费入口是 matrix；raw 不可被 factor/训练器直接读取。
- 现有分钟 raw 可经 `/auto-data:matrix` 构建按年分块的 1min matrix。当前 `Dependency` 只支持 `intraday_1min=True` + glob，因此 15m/30m 在 `calc` 内从 1min 确定性聚合；不得把普通 15m/30m DatetimeIndex matrix 冒充日频依赖。
- 巨量 Level2 明细只在用户专有环境处理。用户提供 schema 样例后，本项目生成不依赖 AQH 的 standalone 聚合脚本；专有环境只输出可审计的日/分钟聚合时序，再按数据 skill 接入 raw → BaseMatrix → matrix。
- Level2 聚合脚本不得输出模型 score；它只输出原文因子所需的中间统计/时序与质量 manifest。

### 5.2 A：1min → 15m / 30m

计划中的年度分块 matrix glob（均为 `[缺]`，最终名称由 matrix class 事实源确认）：

| field key | matrix glob | window | 频率/shape | PIT | 缺失处理 | 特殊选项 |
|---|---|---:|---|---|---|---|
| `open_1m` | `ricequant_cn_eq_stock_quote_1m_*_open` | 40日 | 1min | 行情日=T | 整个股票样本无效 | `intraday_1min=True` |
| `high_1m` | `ricequant_cn_eq_stock_quote_1m_*_high` | 40日 | 1min | 同上 | 同上 | 同上 |
| `low_1m` | `ricequant_cn_eq_stock_quote_1m_*_low` | 40日 | 1min | 同上 | 同上 | 同上 |
| `close_1m` | `ricequant_cn_eq_stock_quote_1m_*_close` | 40日 | 1min | 同上 | 同上 | 同上 |
| `volume_1m` | `ricequant_cn_eq_stock_quote_1m_*_volume` | 40日 | 1min | 同上 | 同上 | 同上 |
| `turnover_1m` | `ricequant_cn_eq_stock_quote_1m_*_total_turnover` | 40日 | 1min | 同上 | 同上 | 同上 |

聚合约束：每个交易日分别对 09:31～11:30、13:01～15:00 编号；15m 每日恰 16 根、30m 恰 8 根；open=first、high=max、low=min、close=last、volume=sum、VWAP=`sum(turnover)/sum(volume)`。不跨午休、不跨日；异常根数直接使该日样本无效。

现有 1min 上游物理覆盖为 2005-01-04～2026-07-07，字段具备 OHLC/volume/total_turnover；历史 `num_trades` 大面积为 0，不能用于 B 的成交笔数类因子。

当前 `quant_core.factor.execute` 对 `intraday_1min` 年度 glob 只按 score `start/end` 所在年份筛选分块，没有按 `Dependency.window=20/40` 将起始日前一年的分块纳入路由。例如 score 从 `2017-01-04` 开始时会漏载 2016 年预热数据，导致开端窗口不完整。此项标记 `BLOCK_INTRADAY_LOOKBACK_YEAR`：不得通过前移 score 起点、缩短窗口或跳过开端日期绕过；CP1/backtest 前必须修复 loader 的 lookback-year 分块路由，并用跨年 20/40 日窗口测试验证。

A/B 原文未披露分钟与日/周/月模型输入的公司行动处理。当前本地 1min 与下述 1d 价格/VWAP 均按未复权口径消费；这不是对原文口径的推断，而是明确的数据源差异，必须在 anchor 偏差归因中单列。取得原文复权证据前禁止静默切换输入口径。

### 5.3 B：27 个高频聚合因子

精确特征清单：

```text
分钟15项:
late_skew_ret, down_vol_perc, corr_ret_lastret, corr_close_nextopen,
volume_perc2, volume_perc3, volume_perc4, volume_perc5, volume_perc6,
volume_perc7, corr_volume_item, early_corr_volume_ret, bigorder_ret,
down_single_amt_perc, corr_volume_amplitude

逐笔成交8项:
bigorder_amt_perc, early_bigorder_buy_perc, bigorder_ret2,
early_active_bigorder_ret, concentration_diff, early_active_buy_perc,
corr_netactivebuy_lastret, corr_netactivebuy_nextret

逐笔委托4项:
skew_order_diff, kurt_order_diff, early_kurt_order,
corr_buyorder_volume_price
```

- 每项最终是 `date × symbol` 日频 matrix，模型 Dependency.window=40。
- matrix 名暂记 `<l2_source>_cn_eq_stock_ht_hf_1d_<feature>`；`<l2_source>` 与字段语义必须在用户提供 schema 后确定，当前全部 `[缺/BLOCK]`，不在代码中假装已存在。
- HF 预处理另依赖 `ricequant_cn_eq_stock_valuation_1d_market_cap`（2005-01-04 起）与 `ricequant_cn_eq_stock_industry_sw1_firstindustrycode`（event-state，需 `sparse_ffill=True` 或等价 PIT state panel）。两者元数据已核验。

### 5.4 B：低频日/周/月

| field | matrix | window | 状态/语义 |
|---|---|---:|---|
| open | `ricequant_cn_eq_stock_quote_1d_open` | 252 | HIT，未复权，2000-01-04 起 |
| high | `ricequant_cn_eq_stock_quote_1d_high` | 252 | HIT，未复权 |
| low | `ricequant_cn_eq_stock_quote_1d_low` | 252 | HIT，未复权 |
| close | `ricequant_cn_eq_stock_quote_1d_close` | 252 | HIT，未复权 |
| volume | `ricequant_cn_eq_stock_quote_1d_volume` | 252 | HIT |
| turnover value | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 252 | HIT；仅用于周/月 VWAP 聚合 |
| daily VWAP | `ricequant_cn_eq_stock_vwap_1d_vwap` | 252 | HIT，停牌日缺行 |

上述 matrix 均为 `ann_date==biz_date` 行情数据；停牌缺失不做未来填充。

周/月特征在每个推理日 T 用截至 T 的当周/当月 partial period 聚合；公司行动口径沿用未复权本地输入，并作为与原文未披露口径之间的 anchor 归因项。

### 5.5 C：筹码龄、动态流与投资者类型

筹码龄/动态流基础依赖：

| field | matrix | window | 状态/语义 |
|---|---|---:|---|
| low/high/close | `ricequant_cn_eq_stock_quote_1d_{low,high,close}` | 固定可观测 genesis→T；当前代码暂列6000日且 BLOCK | HIT，2000-01-04 起，未复权 |
| VWAP | `ricequant_cn_eq_stock_vwap_1d_vwap` | 同上 | HIT，未复权 |
| turnover | `ricequant_cn_eq_stock_turnover_1d_today` | 同上 | HIT；值为百分数点，公式前 `/100` |
| adj factor | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同上 | HIT；用于历史成本转到 T 日价格口径 |
| total volume | `ricequant_cn_eq_stock_quote_1d_volume` | 同上 | HIT；投资者买卖换手分母 |
| suspended | `ricequant_cn_eq_stock_quote_1d_suspended` | 同上 | HIT，稀疏1；只用于区分合法停牌与真实数据缺口，不把任意 NaN 都解释为停牌 |
| universe | `gild_cn_eq_stock_universe_1d_csi_all_member` | 1 | HIT，2000-01-04 起；成分生效日近似可见日 |

对已上市且属于当日运行股票池的 symbol，只有 `suspended=1` 才允许把缺失行情解释为零换手并原样保留筹码；非停牌日任一 low/high/close/VWAP/turnover/adj 缺失都使该 symbol 从缺口日起后续递推无效。不得用 forward-fill 或 NaN→0 掩盖真实缺口。

投资者分层两种候选数据：

| 方案 | 覆盖 | 口径 | 结论 |
|---|---|---|---|
| Gild 16 个 capflow matrix | 2009-01-05 起 | 5/30/100万，日频 Level1 主买主卖，不含大宗 | 可做长历史 proxy；不得对账原文 Wind 锚点 |
| 用户专有环境 Level2 | 通常 2015～2020 后起 | 待 schema 确认，可按原文 4/20/100万 | 语义更精确但历史显著更短；独立 data version |

当前 `HT_CHIP_INVESTOR` 在用户选源前标 `BLOCK_SOURCE_SELECTION`。禁止把两个来源按年份拼接为同一训练序列。

### 5.6 最早起始年份与可比期

这里区分“公式能算”“满足原文训练历史”“能与原文锚点对账”：

| 模块 | 原文窗口/划分 | 原文锚点所需最早 raw | 当前可用 | 晚起数据的影响 |
|---|---|---:|---|---|
| A 15m | 2013训练起点前20日 | 2012（推荐完整年度） | 1min raw 2005 起 | 足够 |
| A 30m | 2013训练起点前40日 | 2012 | 1min raw 2005 起，但22项定义缺 | 年份足够，语义 BLOCK |
| B HF 27 | 2013名义训练、40日；2017 OOS | 理想2013（预热需2012末）；报告实物约2014 | L2待提供 | 若从 `S` 年起，保守保留约4年训练史，首个可比 OOS=`S+4`；不得用更早年份作为妥协出口 |
| B LF | 2013训练；日40/周20/月12 | 2012 | 日频2000起 | 足够 |
| C ChipAge | 10年训练+1年验证+1年测试；101+龄组 | 2005（2006-2015 train、2016 val、2017 test） | 日频2000起 | 足够 |
| C DynamicFlow | 同 C 模型训练；递归预热 | 2005 | 日频2000起；部分阈值缺 | 年份足够，语义部分 BLOCK |
| C Investor | 同 C + 投资者订单流 | 2005 | Gild 2009 或晚起 L2 | 若 raw 从`S`起，留1年预热后首个严谨 test=`S+12` |

具体例子：

- L2 从 2015 起：B HF 首个保守可比年约 2019；C Investor 首个严谨测试年 2027。
- L2 从 2020 起：B HF 约 2024；C Investor 约 2032。
- 自研终端覆盖由必要叶子交集决定，当前主要受 B HF 限制；C Investor 不进终端，因此不阻断终端，但阻断其独立原文复现。
- 不通过缩短 40 日、10+1+1、改标签或用 0 填 L2 历史来提前起点。

### 5.7 Level2 standalone 聚合脚本契约（待 schema 后生成）

脚本必须：无 AQH import、无网络依赖、命令行可配置、分块/流式读取、确定性排序与聚合、支持断点/分区输出、输出 UTF-8 元数据；不要求专有环境暴露原始明细。

用户需提供：

1. 各表最早/最晚日期、字段字典、少量脱敏样例；
2. 时间戳时区、交易日/午休/集合竞价与跨日规则；
3. 逐笔成交价格/数量/金额、主动买卖标志或推断规则、买卖订单 ID；
4. 逐笔委托 side、price、volume、order type、cancel/event 语义；
5. 订单金额分档、大单定义、复权/公司行为处理、异常/重复记录规则；
6. A 30m 的 22 项准确名称/公式，以及 C 动态特征的主峰与成本区间阈值（若能提供）。

最小输出：

- `minute_bar_1m`：OHLC、volume、amount、num_trades 与覆盖/缺口统计；
- `ht_hf_27_1d`：27 项日频特征、公式版本、阈值版本；
- `investor_flow_1d`：四档 buy/sell value/volume 与 total volume；
- `QUALITY_MANIFEST.json`：输入分区、schema hash、起止日期、股票覆盖、重复/坏行/空值率、单位与聚合参数。

这些输出先进入新 raw 数据集并补 `FIELD_INDEX.md/README.md`，再由 `matrix/<source>/*.py` 的 BaseMatrix 类构建；不允许 standalone 脚本直接写 `.data/matrix`。

### 5.8 Mask 与股票池

- A/B 原文单因子评价为全 A，剔除 ST，并剔除下一交易日停牌/涨停不可买标的；过滤属于回测执行口径，不用 T+1 状态污染 T 日因子计算。📖 B p7
- C 模型训练使用中证全指 PIT 成分。`Factor.calc` 通过 runner 的 universe 物理裁列；不在训练脚本使用全历史固定 symbol 交集。
- 终端自研评价默认中证全指，以保持 ChipAge universe；A/B 原文锚点另在全 A 口径对账。
- 可执行路由固定拆分为：A/B 来源锚点 run=`all_market`；C 来源锚点 run=`csi_all`；Terminal active run=`csi_all`。任何运行前都要把该单一 universe 同时写入 score/backtest params，并核对 checkpoint manifest 的训练 universe policy；不允许用一个混合字符串代表多套 profile。

| 用途 | matrix | 语义/限制 |
|---|---|---|
| 全A历史成员 | `ricequant_cn_eq_stock_universe_1d_all_market_member` | HIT，2000-01-04起，不含北交所 |
| ST | `ricequant_cn_cs_st` | HIT，稀疏1；缺失须按0解释，2005-01-04起 |
| 停牌 | `ricequant_cn_eq_stock_quote_1d_suspended` | HIT，稀疏1；缺失须按未停牌解释 |
| 上市日 | `ricequant_cn_cs_basicinfo_listed_date` | HIT，静态属性；不代表历史membership |

### 5.9 数据源切换对照

| 原文数据 | AQH/拟接入数据 | 语义差异 | 影响 |
|---|---|---|---|
| 华泰 15m K线 | 米筐1min matrix确定性聚合 | 数据商不同；历史混源段存在分钟边界残差；原文公司行动口径未披露而本地输入未复权 | 中低，需 DQ + anchor 归因 |
| A 30m 22项 | 暂无 | 原文未披露，任何代理均不可视为复现 | 阻断 |
| 华泰/Wind Level2 | 用户专有环境聚合后 raw→matrix | 起始更晚；字段/阈值待 schema | 阻断至确认 |
| Wind 4/20/100万资金流 | Gild 5/30/100万日频 capflow | 阈值、颗粒度、大宗交易均不同 | 高，只能 proxy |
| 华泰日频量价 | RiceQuant 日频 | 数据商不同；原文公司行动口径未披露，本地日/周/月输入未复权 | 低至中，需 anchor 归因 |

---

## 6 因子集声明

| 类名 | factor_code | factor_name | origin | 上游 | 下游 | 备注 |
|---|---|---|---|---|---|---|
| `FactorFullfreq15m` | `HT_FULLFREQ_15M` | 15分钟三模型合成因子 | `research_replication` | 1min OHLCV amount | Fusion | 3 variants × 3 seeds |
| `FactorFullfreq30m` | `HT_FULLFREQ_30M` | 30分钟三模型合成因子 | `research_replication` | 1min + 未决22项定义 | Fusion | 当前 BLOCK |
| `FactorFullfreqHfDl` | `HT_FULLFREQ_HF_DL` | 高频27因子GRU合成 | `research_replication` | L2聚合27项 | Fusion | 当前 BLOCK |
| `FactorFullfreqLfMt` | `HT_FULLFREQ_LF_MT` | 低频多任务因子 | `research_replication` | 日频 OHLCV/amount | Fusion | 日/周/月共享GRU |
| `FactorFullfreqFusion` | `HT_FULLFREQ_FUSION` | 全频段融合因子2.0 | `research_replication` | 上述四叶 | Terminal | `1:1:1:3` |
| `FactorChipLayer` | `HT_CHIP_LAYER` | 筹码龄分层端到端因子 | `research_replication` | 日频价格/VWAP/换手/复权 | Terminal | age-only 4通道 |
| `FactorChipInvestor` | `HT_CHIP_INVESTOR` | 投资者类型分层端到端因子 | `research_replication` | 四档订单流 | 独立对照 | 不进Terminal |
| `FactorChipDynamicFlow` | `HT_CHIP_DYNAMIC_FLOW` | 动态筹码流GRU因子 | `research_replication` | 日频筹码递推 | 独立对照 | 不进Terminal |
| `Factor` | `HT_FULLFREQ_CHIP` | 全频段与筹码龄自研合成 | `self_built` | Fusion + ChipLayer | — | `1:1`，无原文终端锚点 |

所有类共享 `author=panyue / market=CN_STOCK / frequency=D / version=0.2.2`；DAG 无环。标准化时必须拆成独立包，终端 origin 不得被改回 `research_replication`。

---

## 7 Backtest 参数表

本节的机器表只描述 **Terminal active profile**。A/B/C 来源锚点是独立运行口径，仅记录在 SPEC.7.3 非机器表中，不得把多套 start/end/universe 拼进同一个参数单元格。

### 7.1 Score 计算（FactorRunner.run_many）

| 参数 | 当前值 | 来源 |
|---|---|---|
| `start` | `2017-01-04` | Terminal reference profile |
| `end` | `2026-05-29` | Terminal target upper bound |
| `universe` | `csi_all` | C/Terminal PIT 股票池 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 已核验 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 已核验 |
| `stage` | `research` | round 自动派生 |
| `skip_post` | — | 不跳过已声明 postprocess；合成尺度在 calc 内显式完成 |

机器 `start` 单元格只保存可解析日期。解释字段写在表外：

- `reference_start = 2017-01-04`：A/B 来源锚点的参考起点，不表示当前 Terminal 已具备从该日起运行的数据。
- `effective_start_rule = max(reference_start, B_HF 首个 S+4 年交易日, 所有必要 matrix 与 exact-period checkpoint 的共同起点)`：S 是最终选定 Level2 数据的首个覆盖年份，固定采用 S+4，禁止以覆盖不对称为由提前可比起点。
- 当前 S 未确定且 Level2/checkpoint 未就绪，因此本表仍是 reference profile。用户提供 schema 并确定 S 后，必须先 bump SPEC，把 `start` 改成真实交易日，再解除 CP1/backtest block；禁止通过前移 score 起点、缩窗口或补零制造历史。
- `end=2026-05-29` 是目标上限；正式运行前同样要收敛为必要上游数据与 checkpoint 的共同可用末日并 bump SPEC。

### 7.2 因子评价（FactorScoreBacktestParams）

| 参数 | 当前值 | 来源 |
|---|---|---|
| `rebalance_mode` | `fixed_interval` | 5 个交易日固定间隔 |
| `rebalance_period` | `5` | A/B/C 原文 RankIC/分层评价为 5 日；标签仍为 10 日 |
| `benchmark` | `equal_weight` | Terminal 工程基准；来源锚点另行对账 |
| `benchmark_field` | — | equal-weight 不读取外部 benchmark matrix |
| `n_groups` | `10` | A/B/C 主表 |
| `universe` | `csi_all` | Terminal active profile |
| `start` | `2017-01-04` | 与 score reference profile 一致 |
| `end` | `2026-05-29` | 与 score target upper bound 一致 |
| `entry_lag` | `1` | AQH P13，T 信号/T+1 收盘成交 |
| `fuzzy_rebalance_start` | `false` | 固定单一起点，避免多 offset 混合口径 |
| `direction` | `high` | 高预测值做多 |
| `winsorize_sigma` | `3.0` | AQH 评价口径；模型内部预处理另行执行 |
| `standardize` | `rank_pct` | 评价排序；不替代复合 calc 的 z-score |
| `neutralize_industry` | `false` | 不在评价层重复执行模型特征中性化 |
| `neutralize_size` | `false` | 不在评价层重复执行模型特征中性化 |
| `min_listing_days` | `None` | 原文未声明额外上市天数剔除，不引入 60/365 日默认筛选 |
| `exclude_st` | `true` | 原文过滤 + AQH 执行口径 |
| `exclude_suspended` | `true` | 原文过滤 + AQH 执行口径 |
| `exclude_untradeable` | `true` | 原文过滤 + AQH 执行口径 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 已核验 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 收益评价使用复权因子 |
| `tradeable_field` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 评价 mask 数据 |
| `st_field` | `ricequant_cn_cs_st` | 评价 mask 数据 |
| `suspended_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | 评价 mask 数据 |
| `listed_date_field` | `ricequant_cn_cs_basicinfo_listed_date` | 已登记但因 `min_listing_days=None` 不触发天数剔除 |
| `require_universe_preprocess` | `true` | universe 评价口径显式化 |

`cost_rate` 不属于 `FactorScoreBacktestParams` 的自由参数，统一服从 AQH P13 单边 `0.0015`。原文不计费的 TOP 收益只作为带口径差异的来源锚点。

**BLOCK_BACKTEST**：当前 `run_params_from_spec.py` 尚未读取或传递 `rebalance_mode`，即使本表已固定 `fixed_interval`，解析对象仍会落到默认 `month_end`，使 `rebalance_period=5` 被忽略。修复 resolver 并验证解析 JSON 明确为 `fixed_interval` 前，不得运行或接受 backtest；不得把月末结果冒充 5 日来源锚点。

### 7.3 来源锚点 profiles（非机器表，分别运行）

| profile | 因子组 | 对账区间 | 单一运行股票池 | 状态 |
|---|---|---|---|---|
| A-source | A 15m/30m/Fusion2 | 2017-01-04～2024-02-29 | `all_market` | 30m 定义未齐，BLOCK |
| B-source | B HF/LF/Fusion1 | 2017-01-04～2023-11-30 | `all_market` | Level2 未齐，BLOCK |
| C-source | C age/investor/dynamic | 2016-12-30～2026-05-29 | `csi_all` | investor/threshold 部分 BLOCK |
| Terminal-active | FullfreqFusion + ChipAge | 按 SPEC.7.1 effective rule 的共同交集 | `csi_all` | data/checkpoint/resolver 未齐，BLOCK |

### 7.4 Runtime / artifact inputs

| 参数 | 当前值 | 来源 |
|---|---|---|
| `training_mode` | `inference_only` | 正式训练由独立 trainer 先完成；FactorRunner 不隐式冷启动训练 |
| `runtime_env` | `local_inference` | 正式训练在独立 GPU 环境完成 |
| `artifact_root` | `AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR` | research 显式环境变量；禁止硬编码 round 路径 |
| `artifact_inputs` | `checkpoint,manifest,registry,scaler,schema_metadata` | `inference_only` 必填；任一缺失即硬失败 |
| `artifact_layout` | `<root>/<factor_code>/<variant_or_half>/year_YYYY_seed_N.pt` + `year_YYYY_manifest.json` | 兼容现 registry 盘点；manifest 用 exact serving_start/end |
| `required_env` | `AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR` | 仅 research；standard 使用 sibling artifacts |
| `complete_seed_gate` | `strict` | A/B=0..2、C=0..4 全齐，部分 seed 不推理 |

现有 registry 只能表达 annual year/seed，不能完整调度半年 serving period、factor_code/variant 与不同 seed 数；正式训练产物可按 mode 分 half-year 盘点，但 standard 前仍需平台 registry v2/standardizer filtering 审计。checkpoint 的完整 timeline/universe/lineage/recipe/integrity 合约见 SPEC.4.5。

---

## 8 Backtest 预期

### 8.1 终态预期

| 产物 | 预期/判定 |
|---|---|
| A/B/C 复现叶子 | 由下表对应原文锚点做 align；先判断口径和覆盖，再判断数值偏差 |
| `HT_FULLFREQ_CHIP` | 无原文终端数值范围；首轮只做异常检测与相对增量分析 |

### 8.2 中间验证锚点（只对对应复现叶子/组合）

| ID | 锚点 | 原文值 | 来源 | 对账限制 |
|---|---|---:|---|---|
| A1 | A 15m GRU RankIC | 8.86% | 📖 A p10 | 全A、5日、不计费 |
| A2 | A 15m 三模型 RankIC / TOP超额 | 9.58% / 24.65% | 📖 A p10 | 24.33%只是两模型，不作终值 |
| A3 | A 30m 三模型 RankIC / TOP超额 | 8.62% / 21.64% | 📖 A p11 | 22项定义补齐后才可对账 |
| A4 | A Fusion2 RankIC / TOP超额 | 11.33% / 34.40% | 📖 A p13 | 四叶1:1:1:3 |
| A5 | B HF RankIC / TOP超额 | 9.10% / 26.20% | 📖 B p16-p17 | L2覆盖差异需归因 |
| A6 | B LF RankIC / TOP超额 | 10.44% / 31.05% | 📖 B p18-p19 | 日/周/月共享GRU |
| A7 | B Fusion1 RankIC / TOP超额 | 11.47% / 32.25% | 📖 B p21 | HF:LF=1:3 |
| A8 | C ChipAge IC / RankIC / ICIR | 10.5% / 12.3% / 0.93 | 📖 C p8/p10 | 中证全指、10+1+1 |
| A9 | C ChipAge 多头超额 | 32.5% | 📖 C p10 图表14 | 原文不计费口径 |
| A10 | C Investor IC / RankIC | 9.0% / 10.7% | 📖 C p8 | 只对精确Wind口径；Gild proxy不直接对账 |
| A11 | C DynamicFlow IC / RankIC / 多头超额 | 9.7% / 10.8% / 30.1% | 📖 C p10 图表14 | 区域阈值需补齐 |

### 8.3 报告 C 的终端拓扑不适用

报告 C 的终端组合使用其自身基准 AI 特征集合，并加入筹码龄端到端与动态筹码流；本项目 Terminal 则是 `FullfreqFusion + ChipAge`。两者拓扑和成分均不同，因此报告 C 的终端绩效不适用于本项目，SPEC 不登记任何 C 终端数值，也不把它设为验收锚点。

### 8.4 自研终端预期

- 暂无原文 IC、IR、收益锚点；不得把 C 表 21/26 数值复制过来。
- 首轮真实 backtest 只做异常检测与增量评估：分别报告 Fullfreq、ChipAge、Terminal 的 IC/RankIC、相关性、分组单调性、换手及成本后多头表现。
- 在 L2/data/checkpoint gate 完成前不设数值通过阈值，不以合成后“必然提升”为假设。

---

## 9 前视偏差清单

以下 `[x]` 仅表示已在 SPEC 明确；运行控制在真实代码/产物验证前保持 `[ ]`：

- [x] **来源身份**: Terminal 明确为 `self_built`；C 终端数值不进入本 SPEC。
- [x] **数据不妥协**: 晚起 L2 不补零、不缩训练窗、不改标签；执行起点随覆盖后移。
- [ ] **1min 跨年预热路由**: `intraday_1min` 年度 glob 必须按 Dependency lookback 加载 score 起始日前一年的分块；当前 loader 对 2017 起点漏载 2016，标记 `BLOCK_INTRADAY_LOOKBACK_YEAR`。
- [ ] **公告日 PIT matrix**: 训练器与 factor 只通过 Dependency/MatrixAdapter 的 `ann_date<=T` 视图消费数据。
- [ ] **1min 日内切片**: 只加载 T 及以前，15/30m 聚合不跨日/午休且根数严格。
- [ ] **未来收益对齐与标签截止**: 每个训练/验证样本满足 `label_end<=train_asof`，serving 期标签不可进入训练。
- [ ] **PIT universe**: 每个训练截面使用当日可见成分，不使用全历史 symbol 交集。
- [ ] **预处理时点**: 横截面处理只用同日截面；训练 scaler 只用训练期并固化进 checkpoint。
- [ ] **训练/推理单路径**: `calc(data)` 直接特征构造+checkpoint推理，不读预计算 score。
- [ ] **Checkpoint 完整性**: exact serving period、完整 seeds，以及 SPEC.4.5 的 identity/timeline/universe/lineage/recipe/SHA256/cache-key 合约全部验证。
- [ ] **模型推理模式**: `model.eval()` + `torch.no_grad()`；BN/Dropout 不处于训练态。
- [ ] **C 递归**: 只用 t 及以前价格、换手、订单流；公司行为通过 as-of adj factor 转换。
- [x] **C 分箱**: 已按物理价格三角 CDF 积分到 32 个 log bins；首末 bin 保留边界外质量，并通过定向数值测试。
- [ ] **C 停牌/缺口**: 参考 builder 已通过上市前空窗、显式停牌与真实缺口合成测试；生产版仍缺历史 PIT membership、listed_date 及 low/high/VWAP 异常容差契约。
- [x] **复合缺失**: 叶子合成固定严格交集，不以可用项重归一掩盖缺失。
- [x] **P14 resume**: 共享训练器已实现每 seed/period 独立 `.resume.pt`、逐 epoch 原子覆盖、正式 checkpoint 后删除，并通过中断续训 selftest；尚无正式训练产物。
- [ ] **P14 GPU pack**: 公共 indexed base/view、合成15m/LF gather、LF partial-period聚合与推理parity已通过；正式matrix assembler、lineage、全链parity、CUDA显存/no-sync及Chip projection接入仍未完成。
- [x] **C 黄金参考**: 已删除已知错误的递归32-bin shift，bounded longdouble oracle 通过 tail回流、满换手清仓、停牌跨龄、2→3/10→11/100→101、复权不变性、随机质量守恒。
- [ ] **C 生产状态引擎**: 内部保留物理位置并支持一次顺序扫描/增量投影，且101+从固定可观测genesis恢复；当前 `CHIP_EXACT_REBIN_PENDING + CHIP_INCREMENTAL_INFERENCE_PENDING + CHIP_GENESIS_STATE_PENDING`。
- [ ] **训练/推理一致性**: trainer 与 `Factor.calc` 对同一 checkpoint/输入输出一致。
- [x] **无 fallback**: 缺数据、exact serving manifest、完整 seed 或完整性字段时硬失败，不返回动量、随机、旧年或部分 seed 结果。

### 9.1 Construct / standard 硬门

| 门 | 当前状态 | 放行条件 |
|---|---|---|
| CP0 静态 | PASS（2026-07-10） | 9类metadata/import/calc签名全部通过；物理CDF、停牌/缺口、checkpoint契约另有定向测试 |
| 正式训练 | BLOCK | `P14_GPU_WINDOW_PACK_PENDING` + `MATRIX_LINEAGE_METADATA_PENDING`；blocker 位于任何 matrix I/O / checkpoint 写入之前 |
| ChipAge 正式推理 | BLOCK | `CHIP_EXACT_REBIN_PENDING + CHIP_INCREMENTAL_INFERENCE_PENDING + CHIP_GENESIS_STATE_PENDING`；另行评审编译型/分片精确状态实现，完成固定genesis/snapshot、历史PIT/listed语义、一次扫描/增量32-bin投影及训练/推理parity |
| CP1 data dry-load | BLOCK | 1min年度matrix、A30定义、B L2 matrix/投资者源选择完成；修复并验证 `BLOCK_INTRADAY_LOOKBACK_YEAR` |
| CP2 5-bar | BLOCK | 正式checkpoint或平台明确的临时 smoke artifact 协议；禁止假模型 |
| backtest | BLOCK_BACKTEST | CP0-2 + 完整 checkpoint registry；resolver 必须实际解析 `rebalance_mode=fixed_interval`，且 1min lookback-year 路由已修复 |
| standard | BLOCK | align无高风险偏差 + registry v2/半年checkpoint与per-factor过滤问题解决 |

### 9.2 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.1.0 | 2026-07-09 | 初稿；后经审计发现来源身份、参数、数据和代码多处偏差 |
| 0.2.0 | 2026-07-10 | 按完整 A/B/C 原文与审计重写；固定9因子拓扑；Terminal改为self_built；更正A/B/C参数与锚点；加入Level2专有环境聚合契约和起始年份门控 |
| 0.2.1 | 2026-07-10 | 审计收口：§7改为Terminal单一profile并声明resolver block；固定S+4、LF partial period与完整checkpoint/PIT/缓存契约；删除C终端数值；加入intraday跨年预热、Chip精确重投影/增量推理、历史PIT/listed及P14 GPU blocker |
| 0.2.2 | 2026-07-10 | 深层生产审计：删除已知有损的32-bin递归shift，加入bounded longdouble黄金参考与定向测试；证明精确筹码状态为Ω(D)并新增固定genesis硬门；落地共享IndexedGpuWindowPack、15m/LF共同完整性先mask的pure-torch core、LF partial-period推理parity及显存/P14正式assembler契约。 |

---

## 历史经验

本轮按 `phase=spec, concern=ht_fullfreq_chip multi_stage deep learning checkpoint PIT Level2` 检索经验库，当前存量 0 条、无可注入匹配。已直接吸收本项目审计教训：数据缺口不改参数、checkpoint 不可由 score 旁路替代、跨报告终端不得盗用来源锚点。
