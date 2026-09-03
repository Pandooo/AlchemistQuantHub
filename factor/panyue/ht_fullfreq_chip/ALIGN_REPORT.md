# ALIGN REPORT — ht_fullfreq_chip

> **当前复审（2026-07-10，SPEC v0.2.2）**：`STATIC_CONTRACT_REMEDIATED / PRODUCTION_ARCH_BLOCK`  
> 本节是当前有效结论；后续原 `v0.1.0 FAIL` 正文作为审计基线保留，用于追踪已修复差异，不再代表当前文件状态。

## §0 v0.2.2 重构复审

用户已裁决采用“方案 1”：保留项目名，A/B/C 上游分别忠实复现；`HT_FULLFREQ_CHIP` 仅是 `FullfreqFusion + ChipAge` 的自研 1:1 终端，不冒充报告 C 的终端组合，也不引用其终端绩效。SPEC 与 construct 已据此重构。

| 审计项 | v0.2.2 结论 | 当前证据/剩余门控 |
|---|---|---|
| 来源身份与拓扑 | **已修复** | 9 类拓扑；A/B/C 叶子分离；Terminal=`self_built`；C Investor/Dynamic 不进入 Terminal |
| A/B 参数 | **SPEC 已修复** | 1 层/hidden30、`-IC`、100/10、5 日抽样、4:1、半年、3 seeds；A30 22 项与 B L2 仍因原始输入缺失 BLOCK |
| C 参数与模型拆分 | **已修复** | ChipAge/Investor/Dynamic 三模型独立；32 bins、30 日、CNN32-k5/k3、GRU64×2、5 seeds、10+1+1 |
| C 单日三角分箱 | **代码已修复并定向通过** | 物理价格轴构造三角 CDF，再积分到 log bins；首末 bin 吸收尾部质量，随机质量守恒误差≤`2.2e-16` |
| C 有损历史递推 | **错误路径已删除** | 已删除“相对32-bin平移后继续递推”；固定维投影无法保存任意物理tail，存在 `Ω(D)` 信息下界 |
| C 精确黄金参考 | **PASS（仅 oracle）** | longdouble、直接 cohort×target、硬限 `D<=150/N<=8`；通过tail回流、`τ=1`清仓、停牌跨龄、2→3/10→11/100→101、复权不变性、随机质量守恒 |
| C 生产重投影/复杂度 | **P0 BLOCK** | 编译型分片事件树设计约 `O(N*T*33*logD)`、6～10GB；Python实现不可接受；`CHIP_EXACT_REBIN_PENDING + CHIP_INCREMENTAL_INFERENCE_PENDING` |
| C 101+ genesis | **P0 BLOCK（新增）** | 原文为`[101,+∞)`，当前6000日window会使输出依赖run起点；须固定可观测genesis/snapshot并验证分段/随机单日等价；`CHIP_GENESIS_STATE_PENDING` |
| C 停牌/真实缺口 | **参考语义部分通过** | 局部合成测试通过；生产版仍缺历史 PIT membership、listed_date 及 low/high/VWAP 异常容差契约 |
| checkpoint/PIT 合约 | **代码与合成契约通过，正式产物待验** | 版本/seeds/timeline/size/SHA/payload等值/strict load/cache、symbol inventory hash复算及Dependency-lineage代码侧逐项对照均已通过合成测试；真实 matrix lineage/checkpoint 尚无 |
| P14 resume | **通过 selftest** | 每 seed/period `.resume.pt`，每 epoch 原子覆盖，完成后删除；resume identity 绑定全部 metadata |
| P14 GPU pack | **部分完成 / 正式仍 BLOCK** | 共享`IndexedGpuWindowPack`、device-side lazy materialization、train/validation共享base、合成15m/LF gather、LF partial-period torch聚合与pandas推理parity已通过；正式matrix assembler、lineage、全链parity、CUDA显存/no-sync及Chip projection接入仍缺，入口继续前置抛`P14_GPU_WINDOW_PACK_PENDING` |
| matrix lineage | **BLOCK** | 正式 matrix version/schema SHA/coverage cutoff 未由 metadata contract 注入；禁止伪造 hash |
| CP0 | **PASS** | 9 个 Factor 类均通过 `validate_factor`；当前 `_checkpoints.json` 已作 blocked-state 重建 |
| CP1/CP2 | **BLOCK（未伪造 FAIL/PASS）** | 1min matrix、跨年预热 loader、A30、B L2、C exact/incremental/genesis state、正式 checkpoint 尚未齐 |
| backtest/结果锚点 | **未运行** | resolver 仍把 `fixed_interval` 解析成 `month_end`；无真实 score，不生成结果差距结论 |

当前裁决不是“可进入回测”，而是：**来源身份、参数、拓扑已重构；已知错误的筹码递推已删除并由精确黄金参考取代；GPU重叠窗口的公共底座已落地，但 C 生产状态服务、正式数据assembler与外部数据门仍在代码入口前硬阻断。** 正式训练、ChipAge 推理、CP1/CP2、backtest、standard 均不得放行。最早数据年份、L2 晚起后的首个可比期与 standalone 聚合交付契约以 SPEC.5.6–5.7 为准。

---

## 历史基线：v0.1.0 审计（已被上节取代）

> 生成日期：2026-07-10  
> 模式：spec-only（存在 construct 草稿，但没有有效 score/backtest 标准产物）  
> 审计模式：标准增强审计（A/B/C/D subagents + 主进程综合复审）  
> SPEC 版本：v0.1.0  
> 总体裁决：**FAIL / BLOCK**  
> 审计对象：SPEC.md、exploration/factor.py、exploration/train_fullfreq.py、exploration/train_chip.py、exploration/_checkpoints.json、manifest.json、rounds/r1 现存产物  
> 原始来源：报告 A《如何捕捉长时间序列量价数据的规律》、报告 B《基于全频段量价特征的选股模型》、报告 C《基于筹码分层结构的端到端 AI 因子》

> 本报告替换 2026-07-09 的旧版 PASS 报告。旧报告建立在“尚无 factor.py”“报告 B 无全文”和多处错误摘录之上，已不再有效。本次只做审计并更新 ALIGN_REPORT.md，未修改 SPEC 或 construct。

---

## §4 SPEC 审计

### §4.0 标准增强审计分工

| 组 | 输入重点 | 本次结论 |
|---|---|---|
| A | SPEC.1 / SPEC.2 / SPEC.9；报告 A/C；前视控制 | **FAIL**：报告 A 的层数、损失、训练切分、重训频率、种子、预处理均被错误承载；SPEC.9 多项控制被代码反证 |
| B | SPEC.3 / SPEC.4 / SPEC.6；三份训练与因子代码 | **FAIL**：全频段、HF/LF、筹码递推、标签和终端拓扑均有阻塞级偏差 |
| C | SPEC.5 / SPEC.7 / SPEC.8；matrix 元数据；construct/round 状态 | **FAIL**：数据合约、评价口径和锚点混用；没有可供 full align 的真实产物 |
| D | SPEC.1 依赖链；报告 A/B/C 全文 | **FAIL**：报告 B 全文实际存在；旧 KB file-id 不是报告 B；报告 C 的终端因子集合和指标均被错读 |

**主进程综合复审**

- 已逐页读取报告 A、B、C 的完整正文并复核关键表格；报告 B 不再以 A 的转述或 KB 二手片段代替。
- 已读取全部相关 matrix 元数据，复核 Gild 档位、覆盖期、RiceQuant 价格/复权约束。
- 已运行 validate_spec.py、run_params_from_spec.py --require-valid、check_fitting_behavior.py，并人工消解启发式误报。
- 已检查当前 round：只有一个由 selftest 写入的合成 pack，没有 checkpoint、score、score_params.json、params.json、factor_quick_check.json 或 _metadata.json。
- exploration/_checkpoints.json 已记录 7 个因子 CP1 非空覆盖率均为 0%，CP2 均 FAIL；manifest.json 仍为 construct=pending、backtest=pending。

因此，本次严格保持 spec-only：不生成 §3 结果锚点对账，不执行 §5 backtest 引擎 parity，也不把合成 selftest 产物视作研究结果。

---

### §4.1 跨因子 / 因子集一致性

#### A. 研究对象身份与终端拓扑

| 对象 | 原文定义 | SPEC / construct 定义 | 判定 |
|---|---|---|---|
| 报告 A 全频段 2.0 | 15min 三模型因子 + 30min 三模型因子 + 报告 B 高频 DL + 报告 B 低频多任务，比例 1:1:1:3 | 名义上声明相同四组件，但四个叶子模型均未按原文实现 | ❌ |
| 报告 C 基准 AI 合成因子 | 日 K + 周 K + Alpha158 + 分钟频特征 | 被替换为 HT_FULLFREQ_FUSION | ❌ |
| 报告 C 加入筹码后的合成因子 | 基准 AI + 筹码龄分层端到端 + 动态筹码流动特征 | HT_FULLFREQ_FUSION + 单一 HT_CHIP_LAYER，外部 1:1 | ❌ |
| 报告 C 两类端到端因子 | 筹码龄分层端到端、投资者类型分层端到端分别训练和评价 | 4 个筹码龄通道与 4 个投资者通道拼成一个 8 通道模型 | ❌ |
| 当前终端 HT_FULLFREQ_CHIP | 三篇报告均没有直接定义 | 标为 research_replication，并挂接报告 C 的业绩锚点 | ❌ |

**裁决**：当前 HT_FULLFREQ_CHIP 是一个跨报告的自定义变体，不是报告 C 的原样复现。除非用户明确选择将其改标为衍生设计，否则不能保留 research_replication 身份，也不能使用报告 C 表 2/图表 26 的指增指标作为当前终端因子的复现锚点。

#### B. 7 个 Factor 类的声明与实际身份

| factor_code | SPEC 声明 | construct 实际 | 判定 |
|---|---|---|---|
| HT_FULLFREQ_15M | GRU + PatchModel1 + PatchModel2 等权 | 只训练 PatchModel1 | ❌ |
| HT_FULLFREQ_30M | GRU + PatchModel1 + PatchModel2 等权 | 只训练 PatchModel2 | ❌ |
| HT_FULLFREQ_HF_DL | 报告 B 的 27 高频因子模型 | 与 LF 共用日频 6 特征 GRUBaseline | ❌ |
| HT_FULLFREQ_LF_MT | 日/周/月共享 GRU 多任务 | 与 HF 共用日频 6 特征 GRUBaseline，无多任务头 | ❌ |
| HT_FULLFREQ_FUSION | 上述四因子 1:1:1:3 | 合成算式正确，但四个输入身份不成立 | ❌ |
| HT_CHIP_LAYER | 报告 C 筹码分层端到端 | 自创 age+investor 8 通道联合模型 | ❌ |
| HT_FULLFREQ_CHIP | 报告复现终端因子 | 当前类名为 Factor；1:1 合成是无原文依据的设计 | ❌ |

另有两项结构性问题：

1. SPEC.6 声明终端类名 FactorFullfreqChip，代码实际为 Factor，名称契约不一致。
2. 四个叶子因子的 dependencies 只有日频 close/vwap/volume；calc() 再从固定 rounds/r1/scores 路径读取 parquet。真实输入依赖没有进入 Dependency，且 calc() 并非只消费 data，违反 construct 的单执行路径与 standalone 合约。

---

### §4.2 因子参数与公式对齐

#### §4.2.1 报告 A：15min / 30min / 全频段 2.0

| 参数或步骤 | 报告 A 原文 | SPEC 值 | construct 值 | 判定 |
|---|---|---|---|---|
| GRU 层数 | 15min、30min 的 GRU/Patch GRU 均为 1 层；输出 30 | 5 层 | GRU_LAYERS=5 | ❌ |
| BatchNorm | GRU、Attention/Concat 输出后均有 BN | 伪代码未完整登记 | PatchModel1/2 无 BN | ❌ |
| 损失函数 | 预测与标签 IC 的相反数 | MSE | 训练显式传 mse | ❌ |
| 最大 epoch / 早停 | 100 / 10 | 参数表遗漏 | 200 / 20 | ❌ |
| 训练起点与切分 | 2013 起，每 5 日采样，按时间先后 4:1 划分 | 8 年训练 + 1 年验证的表述互相矛盾 | 固定 10 年训练 + 1 年验证 | ❌ |
| 重训频率 | 每半年 | 未登记 | 按年度 checkpoint | ❌ |
| 随机训练次数 | 3 次，预测等权 | 混用报告 C 的 5 seeds | 5 seeds，且未真正设置随机种子 | ❌ |
| 15min 预处理 | 每个特征时序除以自身均值，再做截面 z-score；标签截面 z-score | 摘录不完整 | 未实现 | ❌ |
| 30min 预处理 | 中位数去极值、行业市值中性化、截面 z-score、缺失填充；标签截面 z-score | 未完整承载 | 未实现 | ❌ |
| 15min 模型合成 | GRU + Patch1 + Patch2 等权 | 声称三模型 | 只训练 Patch1 | ❌ |
| 30min 模型合成 | GRU + Patch1 + Patch2 等权 | 声称三模型 | 只训练 Patch2 | ❌ |
| 内部融合比例 | 15m:30m:HF:LF = 1:1:1:3 | 1:1:1:3 | 1:1:1:3 | ✅ |

公式层面的细分结论：

- PatchModel1 的分块与 attention 聚合、PatchModel2 的按特征分支与 concat 思路方向一致。
- 但缺少 BN、层数错误、仅训练单个 Patch 分支，使“数学局部相似”不能挽救最终因子身份。
- SPEC 把“标签截面 z-score”解释为不会受行业/市值 beta 污染，该推论不成立；z-score 不等于行业市值中性化。

#### §4.2.2 报告 B：高频 DL 与低频多任务

报告 B 完整 PDF 已在文献池中，当前不再存在“清单未获取”的证据缺口。

| 参数或步骤 | 报告 B 原文 | SPEC 值 | construct 值 | 判定 |
|---|---|---|---|---|
| 高频输入 | 完整 27 因子：15 个分钟、8 个逐笔成交、4 个逐笔委托；过去 40 日 | 称清单未获取，以 mamba 22 + 日频 6 近似 | 实际只有日频 OHLCV/VWAP 6 特征，SEQ_D=30 | ❌ |
| 高频预处理 | 中位数去极值、行业市值中性化、截面 z-score、缺失填充；标签 z-score | 未完整承载 | 未实现 | ❌ |
| 高频网络 | 1 层 GRU，hidden=30，BN→FC→Sigmoid | 概述为 GRU | 5 层 GRUBaseline，无 Sigmoid | ❌ |
| 高频训练 | -IC；100/10；半年重训；3 seeds | MSE、年度、5 seeds | MSE、200/20、年度、5 seeds | ❌ |
| 低频输入窗口 | 日 40、周 20、月 12；均为 OHLCVWAP 六特征 | 未登记精确窗口 | 单一日频 30 日、6 特征 | ❌ |
| 低频时序归一 | 每条序列除以最后一个值，再做截面 z-score | 未登记 | 未实现 | ❌ |
| 低频网络 | 共享 GRU；日/周/月各自 BN+FC 三个头；预测等权 | 只概述共享 encoder + 3 heads | HF/LF 均为同一个单头 GRUBaseline | ❌ |
| 低频损失 | 三个任务各自 -IC + 两两预测相关性惩罚，λ=0.01 | 未登记 λ 与完整公式 | MSE | ❌ |
| B 内部融合 | 高频 DL : 低频多任务 = 1:3 | 已记录 | 被 A 的 1:1:1:3 外层合成间接使用 | ✅ / 但叶子失真 |

旧报告将“高频 27 因子清单未获取”的风险降为低，结论错误：一手全文已经给出清单，当前问题是已知原文与实现明确冲突，属于阻塞级偏差。

#### §4.2.3 报告 C：筹码分层

| 参数或步骤 | 报告 C 原文 | SPEC / construct | 判定 |
|---|---|---|---|
| 基本模型超参 | 32 price bins、[-0.7,0.7]、30 日、CNN 32/k5/k3、GRU 64×2、dropout 0.1、AdamW、lr 1e-3、wd 1e-4、IC loss、5 seeds | 基本一致 | ✅ |
| 数据集划分 | 10 年训练 + 1 年验证 + 1 年测试 | SPEC 仅写 10+1；代码以 serving year 前 10 年与前 1 年切分，未显式登记测试语义 | ⚠️ |
| 筹码总分布 | C_t(p)=(1-t_t)C_{t-1}(p)+t_tD_t(p) | 形式写对，但历史分布坐标未随“相对当前收盘价”重映射 | ❌ |
| 筹码龄递推 | A_t(1,p)=t_tD_t(p)，A_t(a+1,p)=(1-t_t)A_{t-1}(a,p) | 代码对总筹码 C 的历史切片求均值 | ❌ |
| 投资者买入成本分布 | BuyValue/BuyVolume×AdjFactor 得到各类型 VWAP，再构造 D_t^b(p) | 训练只读 buy/sell volume，D_t 直接复用总筹码 C[t] | ❌ |
| 投资者数据性质 | 原文明确使用日度大小单资金流，并指出颗粒度较粗 | SPEC 反称原文使用 tick/逐笔，Gild 日频是近似 | ❌ |
| 两类端到端模型 | 筹码龄、投资者类型分别训练 | 8 通道拼接为单模型 | ❌ |
| 价格分布支持宽度 | 原文未给固定三角半宽 | half_width=0.05 | ⚠️ 无依据设计 |
| 终端筹码合成 | 报告 C 最终加入“筹码龄分层端到端 + 动态筹码流动特征” | 使用 age+investor 联合 CNN 因子 | ❌ |

当前筹码坐标还存在一个独立数学问题：代码在每个 t 用 VWAP_t / close_{t-1} 生成当天 D_t，却直接与上一日坐标系下的 C_{t-1} 混合；原文要求把存量成本映射到相对当前收盘价的统一价格轴。未重映射旧筹码时，不同日期的 bin 含义不一致。

#### §4.2.4 标签、随机性与推理公式

| 检查项 | SPEC 声明 | construct 证据 | 判定 |
|---|---|---|---|
| 10 日 forward label | T+1～T+11 的 10 日收益 | 四个 pack builder 均先 np.full(..., nan)，再用 += 累加；NaN 加任何值仍为 NaN | ❌ P0 |
| 标签公式 | 单个 10 日 forward return | 代码平均 h=1..10 的多段 close[t+h+1]/close[t+1]-1 | ❌ |
| 标签截止 | label_end ≤ train_asof | 仅按观测年份切分，未剔除年度边界最后 10 日 | ❌ P0 |
| 年度 PIT universe | 每年重建指数成分 | 使用全历史矩阵列交集，无指数成分依赖 | ❌ P0 |
| 随机种子 | A/B 三次、C 五次；应可复现 | args.seed 只进入路径，未调用 torch/manual_seed 或 numpy seed | ❌ |
| 完整 seeds 门控 | 五个 seed 全部完成才可注册 | infer 遇缺 checkpoint 直接 skip，再平均剩余 seed | ❌ |
| checkpoint manifest | train_asof、label_cutoff、serving、scaler | 正式 checkpoint 只有 state_dict；无 manifest/scaler | ❌ |

---

### §4.3 Backtest 参数与原文/产物对齐

本节没有实际 score_params.json / params.json，因此“实际产物值”均为 N/A。下表中的“解析值”来自 run_params_from_spec.py 对当前 SPEC.7 的确定性投影，不代表已完成回测。

#### A. score 参数

| 参数 | 原文口径 | SPEC / 解析值 | 实际产物 | 判定 |
|---|---|---|---|---|
| start/end | A: 2017-01-04～2024-02-29；B: 2017-01-04～2023-11-30；C: 2016-12-30～2026-05-29 | 2017-01-04～2026-07-09 | N/A | ❌ 单一区间不能精确对账三组锚点；end 是设计扩展 |
| universe | A/B: 全 A 股；C 筹码模型: 中证全指；C 指增: 对应指数成分 | all_market；SPEC 多处误写“申证全指” | N/A | ❌ |
| close / adj factor | 原文按各自数据源和复权口径 | RiceQuant close + adj_factor | N/A | ⚠️ 可作为替代，但须记录供应商与复权差异 |
| score 输入 | 原文各自真实特征 | 7 个 15m/30m matrix 尚未构建；叶子 calc 旁路读 score | N/A | ❌ |

#### B. backtest 参数

| 参数 | 原文口径 | SPEC / 解析值 | 实际产物 | 判定 |
|---|---|---|---|---|
| 调仓 | A/B 因子评价为周度；C 为 5 日调仓；AQH P13 为 T0 信号、T+1 close | rebalance_period=5、entry_lag=1，但解析出的 rebalance_mode=month_end | N/A | ❌ 内部矛盾 |
| 费用 | A/B 分层结果不计交易成本；C 为双边千三；AQH 为单边 0.0015 | cost_rate=0.0015 | N/A | ⚠️ 对 C/AQH 可解释，对 A/B 原锚点不可直接比较 |
| 分组 | A/B 十分组；C 因子表也为分层评价 | n_groups=10 | N/A | ✅ |
| benchmark | A/B/C 的因子锚点与指数增强锚点各有不同基准 | SPEC 未明确；解析默认“偏股混合基金指数” | N/A | ❌ |
| 截面预处理 | A/B 特征要求行业市值中性化、z-score；各报告还有各自 mask | winsorize=3、rank_pct、neutralize_industry=false、neutralize_size=false | N/A | ❌ |
| 标的过滤 | A/B 排除 ST，并考虑次日停牌/涨跌停不可交易；C 考虑停牌等不可交易 | 默认 ST/suspended/tradeable/listed60 | N/A | ⚠️ SPEC.5 未登记 4 个依赖，且未完整表达次日不可买卖规则 |

#### C. 截面处理阶段

| 操作 | factor post_process | backtest 解析值 | 风险 | 判定 |
|---|---|---|---|---|
| winsorize | 叶子因子 MAD 3σ | winsorize_sigma=3 | 可能重复；且原文是中位数去极值，不等同固定 3σ | ❌ |
| standardize | 叶子 rank，融合再 rank | rank_pct | 多次 rank 改变原文等权合成尺度 | ❌ |
| neutralize | 无行业/市值中性化 | 均 false | A/B 明确要求，缺失 | ❌ |

#### D. 参数一致性结论

| 项 | 结论 |
|---|---|
| 原文 / SPEC 一致 | 仅部分通用项：十组、C 的 5 日与 P13 entry lag 等 |
| 原文模糊且已标假设 | 30min 22 项具体语义、外部自定义融合比例等，但风险被低估 |
| SPEC 与原文冲突 | 区间、universe、benchmark、训练/评价混用、截面处理、A/B 费用口径 |
| 产物与 SPEC 冲突 | 无真实产物，无法判定；当前只可判定 construct 未完成 |

**处理结论**：先修 SPEC.7，至少拆分“原文复现评价口径”和“平台 P13 标准化扩展口径”；在此之前不得进入 backtest。

---

### §4.4 数据合约与实现细节

#### A. 来源与 matrix 合约

| 维度 | 原文 / 平台要求 | 当前状态 | 判定与影响 |
|---|---|---|---|
| 报告文件稳定性 | 来源应可持续读取 | SPEC 把 A/C 地址写成 /tmp；机器崩溃后文件确实消失 | ❌ 可复现性 |
| 报告 B 登记 | 应引用本地完整 PDF | SPEC 写“未单独检索”，并重复使用报告 A 的 doc_id | ❌ 来源链 |
| KB file-id | 193646956306894866 实为《量化多资产 ETF 组合构建》 | 被当作报告 B 的确认依据 | ❌ 证据身份 |
| 15m/30m 数据 | 消费只能走 matrix | train_fullfreq.py 直接读取 .data/raw/ricequant/cn_cs_quote_1m | ❌ P3/P0 |
| matrix 完整性 | SPEC.5 引用的 matrix 应已注册并有元数据 | validate_spec 报告 7 个 15m/30m matrix 未构建 | ❌ |
| Gild 档位 | 报告 C 为 4万/20万/100万分界 | matrix 元数据为 5万/30万/100万；SPEC 误写“阈值一致” | ❌ 数据替代 |
| Gild 历史 | C 的 2016/2017 样本外若保留 10+1+1，需要更早训练历史 | capflow 从 2009-01-05 起，早期 serving 窗口不足 | ❌ 数据缺口；不得自行缩窗口或改起点 |
| 价格复权 | 成本分布与 forward label 必须统一价格口径 | close/vwap 元数据均为不复权；chip label 未使用 adj factor | ⚠️ 公司行动可能造成伪跳变 |
| PIT 读取 | MatrixAdapter 应按 T 切片 | 训练脚本全量读取 matrix，并自行压平索引 | ❌ SPEC.9 声明未落实 |

validate_spec.py 另报 SPEC.7 启用的 all_market_member、ST、suspended、listed_date 四个字段未在 SPEC.5 数据合约中登记。

#### B. construct 的确定性阻塞错误

| 位置 / 逻辑 | 现状 | 后果 | 判定 |
|---|---|---|---|
| train_fullfreq.py 1min 分桶 | 午休未扣除；13:00 映射到 15m interval 14，13:30 映射到 16 后被过滤 | 午后大部分数据错位/丢失 | ❌ P0 |
| 15m pack 年度数组 | 代码用 s in arr.shape[1] | 对 int 做成员测试，运行时报 TypeError | ❌ P0 |
| 30m 输入维度 | pack 只产生 6 个 OHLCVWAP 特征，模型按 22 个分支读取 | IndexError / 模型输入不成立 | ❌ P0 |
| 年度局部数组映射 | 每年数组不保存自身 dates/symbols 映射，却用全局索引切片 | 日期与证券错位 | ❌ P0 |
| daily pack 类型 | pack 写入 numpy，train-daily 直接调用 .to(device) | AttributeError | ❌ P0 |
| infer 模型构造 | 把 pack 的 kmin 当 input_dim，且多处分支参数与训练不一致 | checkpoint 无法按同构模型加载 | ❌ P0 |
| selftest 命令 | train_chip.py 文档写 formal，CLI 实际无 formal 子命令 | 正式多 seed 编排缺失 | ❌ |
| factor calc | 固定从 rounds/r1/scores 读 parquet，缺失即全 NaN | CP2 全部失败；依赖不可追踪 | ❌ P0 |
| handle_artifacts | 只返回“training requested”字符串，不执行或登记训练 | runner 无法完成训练闭环 | ❌ |

#### C. 前视、状态与产物门控

| SPEC.9 声明 | 代码 / 产物反证 | 判定 |
|---|---|---|
| label_end ≤ train_asof | 年度切分未 embargo 最后 10 日标签 | ❌ |
| 年度 PIT universe | 用全历史列交集，无指数成分矩阵 | ❌ |
| checkpoint manifest / scaler | 不存在 | ❌ |
| 5 seeds 全完成才可用 | 缺 seed 时直接跳过并平均余下结果 | ❌ |
| 缺 checkpoint 返回 NaN | 实际只检查 score 文件，不验证 checkpoint 或 manifest | ❌ |
| 预处理统计只由训练期拟合 | 所需预处理与 scaler 均未实现 | ❌ |

当前 round 事实：

- exploration/_checkpoints.json：7 个因子 CP1 non_null=0.0%，7 个 CP2 均为全 NaN FAIL。
- rounds/r1/cache/pack_chip.pt：100 日 × 50 个 S0000.SZ 类合成证券，8×32 特征，无 provenance；它是 selftest 覆盖写入的合成 pack。
- rounds/r1 无正式 checkpoint、score、回测或元数据。
- manifest.json：spec=in_progress、construct=pending、backtest=pending。

因此 construct 尚未完成，旧 ALIGN 中“待 construct 后验证”的状态不能被解读为通过。

#### D. P14 深度学习训练工程标准

| 检查项 | train_chip.py | train_fullfreq.py | 判定 |
|---|---|---|---|
| 每 epoch 原子写 resume | 已实现并在 selftest 验证 | 已实现 | ✅ 核心实现 |
| 恢复 model/optimizer/early-stop | 已实现并验证 epoch+1 | 已实现但 selftest 未验证 | ⚠️ |
| 正式 checkpoint 后清理 resume | 已实现 | 已实现 | ✅ |
| 训练数据常驻 GPU、step 内 torch | 已搬入 device，epoch 末同步 | 核心 loop 搬入 device，epoch 末同步 | ✅ 结构上 |
| P14 自测覆盖 | 原子写与 resume 有测试 | selftest 仅 forward/backward | ❌ fullfreq 上云门控 |

P14 的局部实现不能覆盖前述标签全 NaN、输入维度、日期映射和模型拓扑错误。**当前两个训练器均不得上云正式训练**；train_fullfreq 还必须补 resume/atomic 的可执行自测。

---

### §4.5 参数拟合行为审计

#### A. 自动扫描与人工消解

check_fitting_behavior.py 命中 6 个“高风险 grid_scan”，全部来自遍历固定的四个投资者档位或四类字段。它们不是超参数搜索，也没有按回测指标择优，人工判定为合法枚举。

| 类型 | 自动命中 | 人工合法 | 可疑 | 违规 |
|---|---:|---:|---:|---:|
| 固定档位/字段循环 | 6 | 6 | 0 | 0 |
| 调参 API / grid/random/bayes search | 0 | 0 | 0 | 0 |
| 指标导向“为贴近原文而调参” | 0 | 0 | 0 | 0 |

**结论**：未发现已执行的指标拟合或参数扫描行为；但“没有拟合”不等于参数有来源。

#### B. 无来源或错来源常量

| 参数 | 当前值 | 原文状态 | 判定 |
|---|---:|---|---|
| fullfreq GRU_LAYERS | 5 | A/B 明确为 1 | ❌ 错来源 |
| fullfreq EPOCHS/PATIENCE | 200/20 | A/B 明确为 100/10 | ❌ 错来源 |
| fullfreq TRAIN_YEARS | 10 | A/B 为 2013 起、4:1 | ❌ 混用 C |
| fullfreq N_SEEDS | 5 | A/B 为 3 | ❌ 混用 C |
| daily SEQ_D | 30 | B 高频 40；低频日/周/月 40/20/12 | ❌ |
| chip half_width | 0.05 | C 未披露 | ⚠️ 应标设计 |
| chip BATCH_SIZE | 64 | C 未披露 | ⚠️ 应标工程设计 |
| chip EPOCHS/PATIENCE | 200/20 | C 未披露 | ⚠️ 应标工程设计 |
| gradient clip | 15 | A/B/C 未披露 | ⚠️ 应标工程设计 |
| external fusion ratio | 1:1 | C 未披露，且因子集合也不同 | ❌ 不能标原文复现 |

SPEC 缺少版本修订记录，无法从历史判断这些常量是否经过用户授权。修订时应将“原文参数”“平台强制口径”“工程设计”“数据妥协”分栏，不得继续以默认值或 A/C 的笼统标签混写。

---

### §4.6 依赖报告链审计

#### A. 来源链状态

| 来源 | 稳定位置 / 身份 | 当前 SPEC 状态 | 判定 |
|---|---|---|---|
| 报告 A | .data/literature/docs/manual/20240314【华泰金工】人工智能75：如何捕捉长时间序列量价数据的规律.pdf | 使用 /tmp 地址；关键摘录多处错误 | ❌ |
| 报告 B | .data/literature/docs/manual/20231208【华泰金工】人工智能72：基于全频段量价特征的选股模型.pdf | 写成“未单独检索”；重复挂报告 A doc_id | ❌ |
| 报告 C | Gangtise file-id 452414751147446272，可重取完整 PDF | 使用 /tmp 地址；直接正文被降级标作 KB 证据 | ⚠️ / ❌ |
| KB file-id 193646956306894866 | 《量化多资产 ETF 组合构建》 | 被当作报告 B | ❌ |

#### B. 正确锚点与当前承载

| 来源锚点 | 一手原文 | 当前 SPEC | 判定 |
|---|---|---|---|
| A 15min 三模型 | RankIC 9.58%；TOP 年化超额 24.65% | 把 24.33%写成三模型结果；24.33%实际是 GRU+Patch2 | ❌ |
| A 30min 三模型 | RankIC 8.62%；TOP 年化超额 21.64% | 部分有记录，但 construct 不是三模型 | ❌ |
| A 全频段 2.0 | RankIC 11.33%；TOP 年化超额 34.40% | 未形成可执行的组件级锚点门控 | ⚠️ |
| B 高频 DL | 周度 RankIC 9.10%；TOP 年化超额 26.20% | 缺少正式锚点与真实构造 | ❌ |
| B 低频多任务 | 周度 RankIC 10.44%；TOP 年化超额 31.05% | 缺少正式锚点与真实构造 | ❌ |
| B 全频段 1.0 | 周度 RankIC 11.47%；TOP 年化超额 32.25% | 只传递 1:3，未传递完整锚点 | ⚠️ |
| C 筹码龄端到端 | IC 10.5%、RankIC 12.3%、ICIR 0.93、多头超额 32.5% | 有部分摘录，但当前模型不是该因子 | ❌ |
| C 因子合成表 21 | IC 10.0→10.1；RankIC 14.0→14.0；ICIR 0.98→0.93；RankICIR 1.36→1.25；多头超额 34.7→36.8；多头信息比 5.17→5.12 | 未正确区分；报告实际显示 IC/IR 未提升甚至下降 | ❌ |
| C 中证1000指增表 2 | 年化超额 19.0%→21.2%；IR 3.29→3.53 | 写成 18.9%→21.2%、3.29→5.33 | ❌ |

特别说明：

1. C 表 2 的 18.9%是基准组合年化收益率，不是年化超额；年化超额是 19.0%。
2. C 表 2 的 21.2%与 IR 3.53 是指数增强组合指标，不是 HT_FULLFREQ_CHIP raw factor 的 IC/IR。
3. C 表 21 明确显示加入筹码后 RankIC 不变，ICIR、RankICIR和多头信息比略降，增量主要体现在多头收益。SPEC 当前“全面提升”的经济逻辑表述过强。
4. A/B 的周度、无费率分层锚点与 C 的 5 日、双边千三指增锚点必须分开登记，不能用一套 SPEC.7 直接混合验收。

#### C. 漏报与错标清单

- 报告 B 的完整 27 因子、HF Sigmoid、三频窗口、λ=0.01、三套 BN/FC、100/10、半年重训、3 seeds 均未传递。
- 报告 A 的 1 层、-IC、4:1、半年、3 seeds、分频预处理均被反向写错。
- 报告 C 的日度大小单数据性质被写反；“Gild 阈值一致”与 matrix 元数据冲突。
- 报告 C 的三角分布、对数映射、全局归一、sqrt 压缩与消融数值均是一手 PDF 证据，不应继续写为 KB 确认。
- 外部 1:1、扩展至 2026-07-09、云端环境、checkpoint 文件名、梯度裁剪等属于设计项，不是 A/C 原文参数。

---

## §7 综合结论

### 最终状态：FAIL / BLOCK

| 审计维度 | 判定 | 核心原因 |
|---|---|---|
| 来源链完整性 | ❌ | B 全文被误判缺失；doc_id 与 KB 身份错误；/tmp 地址不稳定 |
| 研究对象身份 | ❌ | C 的真实基准/筹码组合被替换成跨报告 1:1 变体 |
| A 模型与训练 | ❌ | 1层/-IC/100-10/4:1/半年/3 seeds 被改成 5层/MSE/200-20/10+1/年度/5 seeds |
| B HF/LF | ❌ | 27 因子和三频多任务均未实现 |
| C 筹码公式 | ❌ | 筹码龄递推、投资者成本分布、坐标重映射与模型拆分均不等价 |
| 标签与前视 | ❌ | 标签确定性全 NaN；无边界 embargo；无 PIT universe/manifest/scaler |
| 数据合约 | ❌ | raw 旁路、7 个 matrix 缺失、档位与历史覆盖不符 |
| construct 可运行性 | ❌ | 多个静态 P0；7 个 CP2 全 FAIL；只有合成 pack |
| 回测锚点 | ❌ | C 的 18.9/19.0 与 5.33/3.53抄错；raw factor 与组合指标混用 |
| 参数拟合风险 | ✅ / ⚠️ | 未发现已执行的指标拟合，但存在大量无依据工程常量 |
| P14 | ⚠️ / ❌ | 核心 resume/GPU 结构部分合格；fullfreq 缺门控自测，且功能错误阻塞上云 |

本次至少存在多组相互独立的阻塞级偏差，不是“少数非阻塞假设”。旧版“0 FAIL、可进入 construct”的结论正式作废。

**硬门控**

- 不得进入 backtest：没有有效 score，且 SPEC.7 与原文评价口径未拆分。
- 不得上云训练：输入、标签、拓扑、PIT 与 P14 自测尚未通过。
- 不得进入 standard：研究对象身份未确认，construct/checkpoint/score/backtest/align 全链均未达标。
- 不得为解决 Gild 起点或档位问题自行缩短训练窗口、推迟回测起点或修改订单档位；任何数据妥协必须由用户选择并先写入 SPEC。

---

## §8 下一步路由

### 1. 先做研究对象 checkpoint

用户需要先在以下方向中选择一个，之后才能修 SPEC：

| 方向 | 定义 | 锚点处理 |
|---|---|---|
| A. 严格复现报告 C | 基准 AI=日K+周K+Alpha158+分钟频；加入筹码龄端到端+动态筹码流动特征 | 可保留 C 表 21/表 2 锚点 |
| B. 严格复现 A/B 全频段 2.0，并把 C 筹码研究作为独立分支 | A/B 四组件按 1:1:1:3；C 的 age/investor 因子分别实现 | A/B 与 C 分开验收，不声称 C 的终端组合 |
| C. 保留当前跨报告终端变体 | 全频段 2.0 + 用户指定的筹码因子/比例 | origin 改为 self_built/衍生设计；删除 C 表 2 对当前因子的直接锚定 |

### 2. 路由顺序

1. /auto-factor-replicate:spec  
   先修来源登记、研究对象、A/B/C 参数、公式、评价口径、锚点、版本记录与 SPEC.9。数据替代项须显式标 [DATA]/[设计]/[数据妥协]。

2. 数据 checkpoint  
   通过 /auto-data:matrix 正式构建 15m/30m matrix；决定 Gild 5万/30万/100万与 2009 起点如何处理。默认优先修/补报告兼容数据，不改训练窗口。

3. /auto-factor-replicate:construct  
   重做四个 fullfreq 叶子、两个独立筹码模型/动态特征、标签、PIT universe、checkpoint manifest、完整 seed 门控与 factor calc 单执行路径；CP0-2 必须全部非空 PASS。

4. /auto-factor-replicate:align spec-only  
   再次逐项核对修订后的 SPEC 与 construct，尤其验证拓扑、标签截止、matrix 依赖与 P14。

5. /auto-factor-replicate:backtest → /auto-factor-replicate:align full  
   只有在真实 checkpoint、score、score_params.json、params.json、leakage 审计齐全后执行；A/B/C 的原文评价配置分别对账。

当前正确路由是 **先回 spec，而不是继续现有 construct、backtest 或 standard**。
