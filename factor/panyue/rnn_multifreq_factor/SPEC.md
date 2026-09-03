# SPEC — rnn_multifreq_factor

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `RNN_MULTIFREQ_AVG`
> - **factor_name**: `RNN多频率因子等权合成`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
>   - 因子 score 日频推理输出; 原文 p15 表 8 的"每隔十个交易日"是 RankIC/调仓使用频率, 不限制模型每日推理. 双周频仅在回测/组合使用层生效. ★ 用户修订 2026-05-27
> - **description**: `GRU一元/多元×day/ms两数据集，4子因子等权合成的多频率alpha`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `基于循环神经网络的多频率因子挖掘 (因子选股系列之九十一, 东方证券)`
> - **文献ID**: manual_20260524_0ffd66
> - **因子族**: `dongfang_yang_nn_alpha` (同作者杨怡玲东方证券 NN alpha 系列, 与 [[abcm_alpha_beta_comining]] 共享 GRU 骨干 + 训练流程; 本报告是 abcm 引用的依赖报告)
> - **上游历史依赖报告**: 关键链条已补齐并入库 (2026-05-24)
>   - 《神经网络日频 alpha 模型初步实践》: 因子选股系列之七十四, 2021-03-11; 文献ID manual_20260524_b9c7e1, 已入库并补读. 该报告给出早期 RNN 因子单元、日线 rawbar 6 字段、60 日窗口、T+2 label、10 年训练 + 1 年验证与 3 次训练平均的历史底座.
>   - 《周频量价指增模型》: 因子选股系列之八十一, 2022-03-28; 文献ID manual_20260524_3d5b0d, 已入库并补读. 该报告是 day/ms/l2 数据集定义的关键上游, 明确 rawbar=复权 OHLC + VWAP + 成交量、seq_len=30、T+1~T+11 label、10 年训练 + 1 年验证、年度滚动训练.
>   - 《多模型学习量价时序特征》: 因子选股系列之八十三, 2022-06-13; 文献ID manual_20260524_3e9f2a, 已入库并补读. 该报告确认 rawbar/mschars/l2chars 三数据集、T+1~T+11 label、10 次独立训练平均、GRU/AGRU/LSTM/RESTCN/Transformer 模型族与 zscore 层面整合结论.
>   - **下游关联报告**: 《自适应时空图网络周频alpha模型》, 因子选股系列之一〇一, 2024-02-28; 文献ID manual_20260331_72f449, 已补精确 PDF 并关联. 该报告把本报告列为前期报告, 并确认后续框架使用 week/day/ms/l2 四数据集、每 10 交易日 RankIC 与周度调仓口径.
>   - **审计影响**: `seq_len` / `n_parallel_models` / `lambda_orth` / rawbar 6 字段 / label 口径已根据补读报告收敛; day 字段中 `amount` 已纠正为 `vwap`. 但 2023 主报告把 ms/l2 字段数写为 22/20, 而 2022-03 上游为 28/23, 精确字段删减规则仍未披露, 不得宣称 ms/l2 完全复原. ★ ALIGN(spec) §1-D1 P0 修订
> - **风格预分类**: `机器学习 / 深度学习 / 多频率合成`
> - **架构路径**: `multi_stage`
> - **架构依据**: `拓扑: (day rawbar 日度特征 → day_uni RNN, day_multi RNN) + (ms 分钟线日度特征 → ms_uni RNN, ms_multi RNN) → 4 子因子 → avg 等权平均. 4 个 RNN 子因子各自独立训练 (4 套权重 × 每年滚动 × 平行 3 次), 是终端 avg 因子的上游, 也是研报独立评估对象 (表 8 / 表 11 / 表 12), 5 个 Factor 类全部标 research_replication 且通过 §7 上下游关系表达 multi_stage 依赖.`

---

## 1 来源

- **报告标题**: 基于循环神经网络的多频率因子挖掘 (因子选股系列之九十一)
- **中文名**: RNN 多频率因子挖掘
- **文献ID**: manual_20260524_0ffd66
- **作者/机构**: 杨怡玲 / 东方证券
- **发布日期**: 2023-06-06 📖 p1
- **地址**: `.data/literature/docs/manual/2023-06-06_东方证券_金融工程_杨怡玲_因子选股系列之九十一_基于循环神经网络的多频率因子挖掘.pdf`
- **复现起止时间**: 2026-05-24 ~
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | manual_20260524_b9c7e1 | 神经网络日频 alpha 模型初步实践 | 东方 RNN 因子单元历史底座、rawbar 6 字段、60 日窗口、T+2 label、3 次训练平均 | SPEC.3 / SPEC.4 / SPEC.5 | 已读 |
  | manual_20260524_3d5b0d | 周频量价指增模型 | rawbar 字段、seq_len=30、T+1~T+11 label、年度滚动训练、ms/l2 特征族 | SPEC.3 / SPEC.4 / SPEC.5 | 已读 |
  | manual_20260524_3e9f2a | 多模型学习量价时序特征 | 三数据集框架、10 次独立训练平均、zscore 层面整合结论 | SPEC.3 / SPEC.4 / SPEC.8 | 已读 |
  | manual_20260331_72f449 | 自适应时空图网络周频alpha模型 | 下游框架确认每 10 交易日 RankIC 与周度调仓口径 | SPEC.7 / SPEC.8 | 已读 |
- **关键章节摘录**:
  - 第6页 (§1.1 模型结构): "RNN 由一系列 RNN cell 和一个 NN 层构成, RNN 是 Two-layers GRU (M×64)→(64×64) + Batch-Norm" 📖 p6-7
  - 第6页 (§1.1 一元/多元): "若每个时序数据对应的 RNN-output 是高维的 (本文中我们选为 64 维) 我们则称之为多元 RNN" 📖 p6, 一元输出 1 维, 多元输出 K=64 维
  - 第8页 (§1.1 多元损失): `Loss = (1/N)·Σ_i(batchnorm(c_i) - ŷ_i)² + (λ/(N·K²))·‖(z_{i,k})^T_{l,k} · (z_{i,k})_{l,k}‖_F` 📖 p8, λ=正交惩罚, K=64. ★ ALIGN(spec) §1-M1 P1 修订: 矩阵下标 l 是 batch 维度, `(z_{i,k})_{l,k}` 是把所有数据按 K 个因子重排成 N×K 矩阵, 转置后 K×N · N×K = K×K 即 K² 倍相关系数矩阵
  - 第8页 (§1.2 预处理): "中位数 ±7 倍离差去极值, 标准化, 0 补缺失值; 中位数/离差/均值/标准差参数使用 2016 年以前数据估计" 📖 p8
  - 第8页 (§1.2 样本切分): "样本内 day, ms 数据集涉及的输入数据开始于 20060101, 每年滚动训练一个新的模型. 前十年作为训练集后一年作为验证集" 📖 p8
  - 第9页 (表 1 训练设置): "Batchsize=每个交易日所有股, 优化器=Adam+梯度剪裁 clip_value=3, early stop=20 epoch, 预测目标=隔日未来十日收益率 (T+1 收盘 ~ T+11 收盘), 标签=目标收益率中性化截面标准化, 平行训练 3 次取平均" 📖 p9
  - 第10页 (§2.1 学习率结论): "考虑到时间成本, 我们通常在训练模型的时候选取学习率为 1e-3" 📖 p10
  - 第11页 (§2.2 丢弃率结论): "因此在使用量价特征训练 RNN 的时候, 我们通常选取丢弃率为 0.1" 📖 p11
  - 第12页 (§2.4 因子数结论): "综合上述结论, 训练多元 RNN 的时候, 我们一般设置输出因子数为 64" 📖 p12; 注意表 5 中 16 因子 RankIC 更高但因子间相关 0.81, 64 是过拟合/相关性折中, 不是 RankIC 绝对最优. ★ ALIGN(dep) §3-K1 修订
  - 上游报告《神经网络日频 alpha 模型初步实践》: 早期日频框架使用日线 rawbar 6 字段、60 个交易日窗口、T+2 label, 每年滚动训练, 10 年训练 + 1 年验证, 增强组合因子得分为 3 次训练平均. 该报告是 RNN 因子单元历史底座, 但 label 与窗口已在后续周频框架中演化. 📖 2021 p6-p9
  - 关键上游报告《周频量价指增模型》: rawbar=复权高开低收 + VWAP + 成交量共 6 字段; 时序长度从 60 降到 30 且选股表现几乎不变; mschars=28 个分钟线日度特征, l2chars=23 个 L2 日度特征; 默认 T+1~T+11 label; 每个数据集训练 GRU/AGRU/LSTM 三个因子单元, 10 年训练 + 1 年验证, 每年滚动. 📖 2022-03 p5-p7
  - 依赖报告《多模型学习量价时序特征》: 继承 rawbar/mschars/l2chars 三数据集, 默认 T+1~T+11 label, 所有模型表现为 10 次独立训练平均; Transformer 小节使用 30 个交易日的日线特征学习; zscore 层面整合优于因子层面整合. 📖 2022-06 p7-p10
  - 下游报告《自适应时空图网络周频alpha模型》: 后续 AI 量价框架扩展为 week/day/ms/l2 四数据集, 周度/分钟线经 ResNets 提取特征向量, RankIC 每隔十个交易日计算, 周度调仓. 📖 2024 p4/p7
  - 第8页 (§1.2 数据集): "day 数据集包含 6 个特征, ms 包含 22 个特征, l2 包含 20 个特征" 📖 p6, 三数据集
  - 第14页 (§3.2 等权合成): "我们对合成因子在以中证全指、沪深 300、中证 500、中证 1000 指数成分股为股票池进行 RankIC 分析" 📖 p16
  - 第17页 (表 13 RankIC): 中证全指一元 14.47% / 多元 14.63%, 沪深 300 一元 10.05% / 多元 10.24%, 中证 500 一元 11.03% / 多元 11.15%, 中证 1000 一元 14.45% / 多元 14.91% 📖 p17 (表 13)
  - 第17页 (表 14 分层): 中证全指 top 一元年化对冲 31.45% / 多元 32.61%, 中证 1000 top 一元 29.67% / 多元 30.17% 📖 p17 (表 14)
  - 第14页 (表 8 单数据集): 一元 day RankIC 13.42% / IR 1.41 / top 对冲 32.09%; 一元 ms 13.08% / 1.33 / 31.59%; 多元 day 13.28% / 1.42 / 31.72%; 多元 ms 13.46% / 1.42 / 33.58% 📖 p15 (表 8, 回测期 20170103~20230428)
  - 第16页 (表 11/12 衰减速度): 一元 day lag0=12.75%, lag10=6.10%, lag20=4.16%; 多元 day lag0=12.66%, lag20=4.28% 📖 p16, 因子半衰期~10 个交易日
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

**★ 范围决策记录** (与原文的偏离):
- **跳过 l2 数据集**: 平台 raw 层无 L2 (level-2) 数据, 本复现仅做 day + ms 两路, 等权合成为 4 子因子 (而非原文 6 子因子: day×{一元,多元} + ms×{一元,多元} + l2×{一元,多元}). 表 13 中证全指原值多元 14.63% 含 l2 贡献, 本复现预期值会略低.
- **特征清单**: 补读 2022-03 后, day/rawbar 6 字段已明确为复权 OHLC + VWAP + 成交量, 不再采用 OHLCV+amount 假设. ms/l2 仍有字段级 caveat: 2022-03 上游报告为 mschars=28 / l2chars=23, 2023 主报告为 ms=22 / l2=20 且未列逐项字段, 因此本复现 §5 的 ms 22 字段仍是“按上游特征族裁剪的暂定清单”, 不能宣称逐字段复原.

**★ 历史依赖报告学习结论 (2026-05-24 补读)**:
- 《神经网络日频 alpha 模型初步实践》已入库并补读: 该报告是东方 RNN 因子单元的早期源头, 给出“过去 T 个交易日输入 → RNN/GRU/LSTM/AGRU → batch norm → 多个 alpha 因子 → IC 损失 + 正交约束”的理论底座; 早期日线 rawbar 为高开低收、VWAP、成交量共 6 字段, 时序长度为 60, label 为 T+2 收盘收益, 因子得分为 3 次训练平均. 这些口径作为历史演化记录, 不覆盖 2023 主报告的 T+1~T+11 label 和 30 日窗口.
- 《周频量价指增模型》已入库并补读: 该报告把早期日频框架迁移到周频指增, 明确 seq_len 从 60 降至 30 后选股表现几乎不变, rawbar=复权 OHLC + VWAP + 成交量, mschars=28 个分钟线日度特征, l2chars=23 个 L2 日度特征, 预处理参数使用 2016 年以前数据估计, 默认 label=T+1 收盘至 T+11 收盘, 因子单元每年滚动训练且训练/验证为 10 年 + 1 年.
- 《多模型学习量价时序特征》已入库并补读: 该报告把东方 AI 量价框架拆成输入数据 / 因子单元 / 因子加权三段; 继承 rawbar、mschars、l2chars 三数据集和 T+1~T+11 label; 所有模型表现取 10 次独立训练平均; 同时说明 RNN 系列模型 (GRU/AGRU/LSTM) 与 RESTCN/Transformer 学得信息高度重叠, zscore 层面整合优于因子层面整合.
- 《自适应时空图网络周频alpha模型》已补精确 PDF 并关联: 该报告是本报告之后的下游扩展, 不是本报告的上游依据; 它确认后续框架包含 week/day/ms/l2 四数据集, 并继续使用每 10 个交易日 RankIC 与周度调仓口径.
- 依赖缺口状态: 关键历史报告已补齐; 当前不再是“未读依赖报告”问题. 剩余 caveat 是报告披露粒度问题: 2023 主报告没有列出 ms=22 / l2=20 的逐项字段删减规则, 因此 ms 22 清单仍需在 Phase A 对账中作为优先排查点.

---

## 2 经济逻辑

**市场低效来源**:

量价时序数据中蕴含着传统线性 / 截面统计因子无法表达的非线性 + 时序模式. RNN (特别是 GRU) 是为时序预测设计的网络结构, 通过门控机制学习短期记忆 + 长期模式, 能够从原始量价输入中挖掘潜在 alpha 信号. 📖 p5

**为何持续**:
1. **多频率信息互补**: 日线 (day) 反映波段动量 / 反转 / 截面排序信号, 分钟线聚合 (ms) 反映日内交易行为 / 流动性结构 / 高阶矩, l2 反映微观交易动机. 三数据集子因子两两相关系数: day-ms Pearson ~0.76 / Spearman ~0.71 (中高相关), day-l2 ~0.50, ms-l2 ~0.54 📖 p15 (表 9/10) — day 与 ms 同源于行情数据相关较高, l2 因来源不同 (微观交易) 与其他两组相关较低. 信息互补主要来自 l2 数据集; day+ms 两路 (本复现) 互补价值有限, 等权合成主要起降噪作用. ★ ALIGN(spec) §2-M1 P1 修订: 原 SPEC 误标"<0.6".
2. **多元 RNN 通过正交惩罚降低因子内部相关**: 多元 RNN 单次输出 K=64 维因子 + 正交惩罚 λ‖corr‖_F 使因子之间低相关 (验证集均值 < 0.4 📖 p15 表 7), 避免单一信号源依赖.
3. **滚动训练 + early stop**: 每年用过去 10+1 年滚动训练新模型 📖 p8, 抗住样本外分布漂移; 多次平行训练取均值 📖 p9 抗住神经网络训练随机性.
4. **预测目标中性化 + 截面标准化**: 标签经行业市值中性化后, alpha 不被市值 / 行业β 污染, 因子市值偏向性较低 (报告 §3.3 结论) 📖 p17.

**何时失效**:
1. 市场结构突变 (T+0 / 注册制 / 涨跌幅放宽), 历史量价模式断裂.
2. 极端市场环境 (单边暴跌 / 流动性枯竭), 训练窗口内无类似样本.
3. AI / NN 因子大规模拥挤后, alpha 衰减加速 (报告衰减速度 lag20 → 4-7%).
4. 数据频率失配: 日内特征质量随分钟数据噪声放大, ms 因子受冲击更大.

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|---|---|---|---|---|---|
| `seq_len` | RNN 输入时序长度 (lookback) | 交易日 | 30 | [依赖报告裁决] 2021 日频框架取 60; 2022-03 周频框架明确降为 30 且表现几乎不变; 2022-06 Transformer 小节也使用 30 个交易日. 因此本复现固定 30, 不再待消融 | 📖 2022-03 p6; 2022-06 p7 |
| `hidden_dim` | GRU 隐层维度 | — | 64 | 📖 p7 "Two-layers (M×64)→(64×64)" | 📖 p7 |
| `n_uni_out` | 一元 RNN 输出维度 | — | 1 | 📖 p6 "对于一元模型 RNN-output 是一维的" | 📖 p6 |
| `n_multi_out` (K) | 多元 RNN 输出因子数 | — | 64 | 📖 p7 公式取 K=64; p12 表 5 显示 16 因子 RankIC 19.65% 但相关 0.81, 64 因子 RankIC 19.00% 且相关 0.30. 原文结论“综合上述结论”选择 64, 这是过拟合/相关性折中, 不是 RankIC 绝对最优 | 📖 p7/p12 |
| `lambda_orth` (λ) | 多元 RNN 正交惩罚系数 | — | 1 | 📖 p12 表 4: λ=0.1→RankIC 19.12% / 相关 0.55; λ=1→19.14% / 0.28; λ=10→19.03% / 0.32; λ=100→19.02% / 0.33. λ=1 同时给出最高 RankIC 与更低相关性, 作为默认复现口径; λ=0.1/20 仅作为敏感性检查 | 📖 p12 |
| `learning_rate` | Adam 学习率 | — | 1e-3 | 📖 p10 "考虑到时间成本, 通常选取 1e-3" | 📖 p10 |
| `dropout_rate` | GRU 隐层 dropout | — | 0.1 | 📖 p11 "在使用量价特征训练 RNN 的时候我们通常选取丢弃率为 0.1" | 📖 p11 |
| `optimizer` | 优化器 | — | Adam + 梯度剪裁 clip_value=3 | 📖 p9 表 1 | 📖 p9 |
| `batch_size` | 训练批次 | — | 每个交易日所有股 (typically ~3000-5000) | 📖 p9 表 1 | 📖 p9 |
| `early_stop_patience` | 早停轮数 | epoch | 20 | 📖 p9 表 1 "迭代 20 步内若验证集 RankIC 不再提升则停止" | 📖 p9 |
| `max_epochs` | 最大训练轮数上限 | epoch | 200 | [工程上限] 原文仅给 early stop=20, 未定义固定 max_epoch; 表 2/4/5 训练终止 epoch 为 35-149. 200 只是防死循环上限, 不作为研究参数或消融项 | 📖 p9; [工程约束] |
| `n_parallel_models` | 平行训练数 (取均值) | — | 3 | 主报告 p9 明确每个数据集每年训练 3 个 RNN 取平均; 2021 日频框架也是 3 次训练平均; 2022-03 为 5 次、2022-06 为 10 次, 属不同报告实验口径, 不覆盖本报告主复现 | 📖 p9; 2021 p8; 2022-03 p5; 2022-06 p9-p10 |
| `pred_horizon` | 预测收益率窗口 | 交易日 | T+1 收盘 ~ T+11 收盘 (隔日 10 日收益率) | 📖 p9 表 1 | 📖 p9 |
| `entry_lag` | 回测建仓延迟 | 交易日 | 1 | [执行口径] T 日收盘后得到因子, T+1 收盘建仓, 评价 T+1→T+11 收益; 不把 T 日作为可交易收益起点 | 📖 p9 |
| `train_window_years` | 训练集年数 | 年 | 10 | 📖 p8 "对于 day, ms 数据集样本内数据为过去十一年的数据, 训练集和验证集按照时间顺序前十年作为训练集" | 📖 p8 |
| `val_window_years` | 验证集年数 | 年 | 1 | 📖 p8 "后一年作为验证集" | 📖 p8 |
| `history_window_bars_r1` | r1 单次 calc 可见历史窗口 | 交易日 | 1700 | [历史 r1 兼容] 该值来自迁源前 manual 1min 覆盖约束下的 r1 实现, 不把该值当作研报参数. 2026-06-15 ms 上游已迁至 RiceQuant `cn_cs_quote_1m` (2005 起覆盖), 数据层已可支持研报 day/ms 自 2006-01-01 开始的 10+1 年滚动训练口径; 若重训 r2/standard, 应单独评估是否恢复完整历史窗口, 不在本次管线迁源中静默改参数 | [历史 r1 兼容] |
| `train_rolling` | 滚动训练方式 | — | 年度冷启动 | 📖 p8-9 "每年滚动训练一个新的模型" | 📖 p8 |
| `train_start_year` | 训练样本起始年 | 年 | 2006 | 📖 p8 "day, ms 数据涉及的输入数据开始于 20060101" | 📖 p8 |
| `model_universe_source` | 年度模型候选池事实源 | — | per-universe membership matrix: `gild_cn_eq_stock_universe_1d_csi_all_member` 为默认训练/标准回测宽池; `..._hs300_member` / `..._csi500_member` / `..._csi1000_member` 用于锚点对账; matrix 缺失时才回退 gild `cn_eq_index_members` 区间 view | [假设] 工程围栏: 每个 universe 单独一个 `date × symbol` 0/1 matrix, 不使用 OOTV `index × symbol` 超宽表, 不使用当前快照或全历史固定列; all_market 用 `ricequant_cn_eq_stock_universe_1d_all_market_member` / IPO listed_date 兜底 | [假设] 用户审计 2026-05-27; 用户修订 2026-05-28 |
| `model_universe_asof` | 年度模型候选池截点 | — | `train_asof` 可见的 PIT 指数成分/已上市宽池; 不因当日 ST、停牌、上市未满 60 日永久剔除 | [假设] 工程围栏: 每个年度冷启动模型必须按 `train_asof` 重新计算 symbol universe; universe 只管理模型候选覆盖, 交易状态由样本/推理 mask 处理 | [假设] 用户审计 2026-05-27 |
| `sample_tradeable_filter` | 训练/验证标签样本过滤 | — | `close_adj` 有值、非 ST、非停牌、上市满 60 自然日 | [假设] 工程围栏: 训练前按 T 日状态过滤标签样本, 防止 ST/停牌/新股异常收益污染 NN 标签; 原文未披露但为 NN 训练常规样本清洗 | [假设] 用户审计 2026-05-27 |
| `inference_tradeable_filter` | 推理输出过滤 | — | 当前 T 日非 ST、非停牌、上市满 60 自然日、价格可得 | [假设] 工程围栏: 推理阶段必须按当日状态把未上市/退市/停牌/ST 股票输出为 NaN; IPO/退市事件随时间变化, 不得输出固定 4871 列有效值 | [假设] 用户审计 2026-05-27 |
| `min_listed_days` | 新股剔除窗口 | 自然日 | 60 | [假设] 原文未披露; 常规机器学习训练前样本池清洗, 避免新股无涨跌幅/价格跳变污染训练和回测 | 用户审计 2026-05-27 |
| `winsorize_threshold` | 去极值倍数 | 倍 | 7 | 📖 p8 "我们使用中位数 ±7 倍离差来进行去极值操作" | 📖 p8 |
| `preprocess_anchor_year` | 预处理统计量估计截止年 | 年 | 2016 | 📖 p8 "中位数、离差、均值和标准差参数是使用 2016 年以前数据进行估计的" | 📖 p8 |
| `fillna_value` | 缺失值填充值 | — | 0 | 📖 p8 "最后用 0 补缺失值" | 📖 p8 |
| `label_neut_industry` | 标签中性化行业体系 | — | 中信一级 (`gild_cn_eq_stock_industry_zx1_firstindustrycode`, PIT event + sparse ffill) | [假设+数据修正] 原文 §1.2 仅说"中性化", 未指定行业体系; 同作者 [[abcm_alpha_beta_comining]] 用中信一级. 2026-05-24 审计发现 RQ 申万行业为当前快照, 改用 gild 中信一级历史行业矩阵 | [假设] + 用户确认 2026-05-24 |
| `label_neut_size` | 标签中性化市值口径 | — | log(总市值) | [假设] 原文未指定; 沿用同作者 abcm 惯例 | [假设] |
| `factor_score_frequency` | 因子 score 推理输出频率 | — | **日频 (D, 每个交易日)** | [假设] 用户修订: RNN 模型每天都可在 T 日收盘后用 T 及以前数据推理 score; 双周频只约束策略使用/RankIC 抽样, 不约束因子值密度 | [假设] 用户修订 2026-05-27 |
| `strategy_rebal_period` | 策略使用 / RankIC 抽样周期 | — | **双周频 (biweekly, 每 10 个交易日)** | 📖 p15 表 8 脚注 "每隔十个交易日计算一次 RankIC" + p9 表 1 预测目标 T+1→T+11 (隔日 10 日收益率) — 频率与预测窗口对齐. 双周回测以 10 个起点分别构建净值后等权平均输出 charts | 📖 p15 + p9; 用户修订 2026-05-27 |
| `n_groups` | 分层回测组数 | 组 | 20 | [假设] 用户裁决: 分层分析按 20 组输出; 与本轮 post-hoc analysis 和后续 FactorRunner 标准口径一致 | [假设] 用户确认 2026-05-24 |
| `factor_combine_method` | 4 子因子合成方法 | — | 等权平均 | 📖 p16 "等权合成" (报告 §3.3) | 📖 p16 |
| `universe_for_anchor` | 锚点回测股票池 | — | 中证全指 / 沪深 300 / 中证 500 / 中证 1000 | 📖 p17 表 13 | 📖 p17 |
| `random_seed_count` | 平行训练随机种子数 | — | 3 | 📖 p9 + p15 表 7 (seed0/1/2 各训练一次) | 📖 p9/p15 |

**参数裁决 (依赖报告补读后)**:
1. `seq_len`: 从 20 改为 30. 依据从弱交叉证据升级为关键上游证据: 《周频量价指增模型》明确说明早期 60 降为 30 后选股表现几乎没有变化, 同时降低训练时长和内存占用; 《多模型学习量价时序特征》继续使用 30 日窗口. 不再列为待消融项.
2. `lambda_orth`: 从 0.1 改为 1. 表 4 中 λ=1 的 RankIC 略高且相关性显著更低, 更符合“性能 + 低相关”的双目标. λ=0.1 和 §2.4 因子数实验中出现的 λ=20 只做敏感性检查, 不作为默认口径.
3. `n_parallel_models`: 固定为 3, 不再以 GPU 成本降级为 1. 若做本地 smoke 可临时单 seed, 但 Phase A 对账必须 3 seed 平均.
4. `max_epochs`: 作为工程上限保留 200, 不再列为待消融研究参数; early stop=20 才是原文参数.
5. `label_neut_industry / size`: 仍未被依赖报告解决, 保留中信一级 + log(总市值) 的显式假设; 行业数据必须使用 `gild_cn_eq_stock_industry_zx1_firstindustrycode` 事件型 PIT matrix 并在消费端 `sparse_ffill`, 禁止使用 RQ 当前行业快照.

---

## 4 因子定义

### 4.1 模型架构概览

本因子是**多频率多模型集成 alpha** — 对 day + ms 两个数据集分别训练**一元 / 多元 RNN**, 共 2×2=4 个独立 GRU 模型, 每年滚动重训, 截面输出 4 个子因子值, 最后等权平均得到 1 个合成因子值. 📖 p6, p13-14, p16

**★ 偏离原文范围决策** (ALIGN(spec) §4-M3 P0 修订显眼标注):
- **原文设计**: day + ms + **l2** 三个数据集, 各自一元/多元 = **6 子因子** + 1 等权合成 (avg)
- **本复现**: 仅 day + ms 两数据集 (平台 raw 层无 L2 数据), **4 子因子** + 1 等权合成
- **影响**: avg 因子预期略低于原文 (原文表 13 多元中证全指 14.63% 含 l2 贡献, 本复现预期 13.4~14.0%)
- **理由**: 平台未接入 L2 raw 数据 (米筐订阅未含 L2 / 内部数据库未补齐); l2 接入后可补 RNN_L2_UNI / RNN_L2_MULTI 两子因子升级 6 路

```
                       day raw 数据 (6 特征)              ms raw 数据 (22 特征)
                          │       │                         │       │
                  ┌───────┘       └───────┐         ┌───────┘       └───────┐
                  ▼                       ▼         ▼                       ▼
            ┌──────────┐            ┌──────────┐ ┌──────────┐         ┌──────────┐
            │ day_uni  │            │day_multi │ │ ms_uni   │         │ ms_multi │
            │ GRU(1)   │            │ GRU(K=64)│ │ GRU(1)   │         │ GRU(K=64)│
            └────┬─────┘            └────┬─────┘ └────┬─────┘         └────┬─────┘
                 │ MSE                   │ MSE+λ‖corr‖ │ MSE                │ MSE+λ‖corr‖
                 ▼                       ▼            ▼                    ▼
            score_day_uni           score_day_multi  score_ms_uni       score_ms_multi
                 │                       │            │                    │
                 └───────────────────────┼────────────┼────────────────────┘
                                         ▼
                              avg = (4 个子因子) / 4 (截面 zscore 后等权)
```

### 4.2 GRU 网络结构 (Two-layers)

每个 GRU 模型 (无论一元 / 多元 / 哪个数据集) 共享相同骨干:

```python
# 步骤 1: GRU 编码器 (两层堆叠 GRU Cell, M→64→64)
# 输入: x_seq shape = (batch, seq_len=30, M)
#   M = 6 (day) 或 22 (ms)
# 输出: rnn_output = (batch, hidden_dim=64), 取最后时刻输出
gru_layer = nn.GRU(input_size=M, hidden_size=64, num_layers=2, batch_first=True,
                   dropout=0.1)
rnn_output, _ = gru_layer(x_seq)
rnn_output = rnn_output[:, -1, :]  # 取最后时刻 (T)

# 步骤 2a: 一元 RNN — 单输出 + BatchNorm
# Loss = (1/N) Σ (batchnorm(h_i) - ŷ_i)²  📖 p7
fc_uni = nn.Linear(64, 64)            # NN-Layer (64×64) → 1 维输出取平均
h = fc_uni(rnn_output)                # (batch, 64)
score_uni = batchnorm_1d(h)            # batch normalization 标准化
loss_uni = mse(score_uni, y_neutralized)

# 步骤 2b: 多元 RNN — 64 输出 + 正交惩罚
# Loss = (1/N) Σ (batchnorm(c_i) - ŷ_i)² + (λ/(N·K²)) ‖z^T z‖_F  📖 p8 (图 4 顶端有 Batch-Norm 层)
fc_multi = nn.Linear(64, 64)          # NN-Layer (64×64), 输出 K=64 个因子
z = batchnorm_1d_K(fc_multi(rnn_output))  # (batch, 64), 逐因子 batch norm (K 个 BN1d 沿 batch 维)
c = z.mean(dim=1)                      # 等权求和取均值 → (batch,)
# 注意: z_{i,k} 是第 i 样本第 k 个因子, c_i = (1/K) Σ_k z_{i,k}
# ★ ALIGN(spec) §4-M2 P0 修订: 必须对 c 再做一次 batch norm (原文 p8 公式明确 batchnorm(c_i))
c_bn = batchnorm_1d_c(c)              # (batch,), c 二次 BN (原文图 4 顶端 BN)
loss_multi = mse(c_bn, y_neutralized) + (lambda_orth / (N * K**2)) * frobenius_norm(z.T @ z)
```

**📖 公式来源** (p8 复述):
- `z_{i,k} = batchnorm(h_{i,k})` — 每个因子单独 batch norm
- `c_i = (1/K) Σ_k z_{i,k}` — K 个因子等权求和
- `Loss = (1/N) Σ (batchnorm(c_i) - ŷ_i)² + (λ / (N·K²)) ‖z^T · z‖_F`
- `z^T · z` 是因子间相关系数矩阵的 K² 倍, Frobenius 范数惩罚相关性

**代码方向声明**:
- 因子值越大 → 预期未来收益越高 (与标签 y 同方向, MSE 损失不需要变号)
- batch norm 是逐 batch 标准化 (mean=0, std=1), 与截面标准化效果近似但不完全等价 (batch 内股票数 ≠ 截面股票数)
- 多元 RNN 取 K 个因子均值, 等价于 K 维子空间的等权合成, 与外层 4 子因子等权合成形成两级合成

### 4.3 输入特征预处理

每个特征单独做 3 步预处理 (无论 day 还是 ms): 📖 p8

```python
# 步骤 1: 去极值 — 中位数 ±7 倍离差 (MAD)
median = X.median(axis=0, anchor='2016-12-31')  # 用 2016 年前数据估计
mad = (X - median).abs().median(axis=0, anchor='2016-12-31')
X_clip = X.clip(lower=median - 7 * mad, upper=median + 7 * mad)

# 步骤 2: 标准化 — z-score
mean = X.mean(axis=0, anchor='2016-12-31')
std = X.std(axis=0, anchor='2016-12-31')
X_std = (X_clip - mean) / std

# 步骤 3: 缺失值填 0 (标准化后 0 即"截面均值")
X_final = X_std.fillna(0)
```

**关键**: 中位数 / 离差 / 均值 / 标准差**统一用 2016 年以前数据**估计 📖 p8, 之后样本期外推, 这是为了让 2017+ 推理时预处理参数固定, 避免预处理本身引入未来信息.

### 4.4 标签构造 (中性化 + 截面标准化)

**环节裁决**: 主报告 p9 表 1 明确“标签=目标收益率中性化截面标准化”, 因此中性化和标签 zscore 都属于**训练标签构造**。输入特征的 z-score 属于 §4.3 特征预处理; 4 子因子的 zscore 属于 §4.6 等权合成; `SPEC.7 standardize=rank_pct` 只属于 backtest 分组排序, 不是报告里的标签或合成标准化。backtest 层不再做 `neutralize_industry`, 防止把已经学习“中性化标签”的模型输出再剥离一次行业信息。

```python
# 步骤 1: 计算未来 10 日收益率 (T+1 收盘 → T+11 收盘) 📖 p9 表 1
adj_close = close_price * adj_factor   # 前复权
y_raw = adj_close.shift(-11) / adj_close.shift(-1) - 1   # T+11 / T+1 - 1

# 步骤 2: 行业市值中性化 (回归残差) 📖 p9
# y_neu = y_raw - X·β, X = [industry_dummy (29 个), log(total_mv)]
y_neu = neutralize(y_raw, X=[industry_dummy_zx1, np.log(total_mv)])

# 步骤 3: 截面标准化 (zscore)
y = (y_neu - y_neu.mean(axis='symbol')) / y_neu.std(axis='symbol')
```

### 4.5 训练流程 (年度冷启动 Walk-Forward)

```
for year in [2017, 2018, ..., 2024, 2025]:  # 每年滚动训练一个新模型 📖 p8
    # 1. 构建样本: 用 [year-11, year-1] 共 11 年数据
    train_data = [year-11, year-2]   # 前 10 年训练
    val_data = [year-1, year-1]      # 后 1 年验证
    train_asof = last_trading_day(year - 1)

    # 1a. 年度模型候选池: 必须按 train_asof 重新计算 PIT 宽池
    #     universe 不负责当日交易状态, 不因 train_asof 临时停牌/ST/刚上市未满 60 日永久剔除.
    model_universe = gild_index_members_view(index_code='000985', T=train_asof)
    model_universe = model_universe ∩ listed_symbols(asof=train_asof)
    
    # 2. 对每个 (数据集, 模型类型) 组合训练
    for dataset in ['day', 'ms']:
        for model_type in ['uni', 'multi']:
            # 3. 平行训练 3 个 GRU 取均值 (防随机性) 📖 p9
            for seed in [0, 1, 2]:
                set_seed(seed)
                model = build_gru(input_size=6 if dataset=='day' else 22,
                                  hidden=64, n_layers=2, dropout=0.1)
                optimizer = Adam(lr=1e-3, clip_value=3)
                
                best_rankic = -inf
                no_improve = 0
                for epoch in range(200):
                    # 训练标签只在 T 日可交易池内生成, 且 label_end <= train_asof
                    train_one_epoch(model, train_data, optimizer, universe=model_universe)
                    val_rankic = eval_rankic(model, val_data)
                    if val_rankic > best_rankic:
                        best_rankic = val_rankic
                        save_checkpoint(model, ckpt_path)
                        no_improve = 0
                    else:
                        no_improve += 1
                    if no_improve >= 20:
                        break  # early stop
            
            # 4. 年内所有交易日用当年 3 个 model 的平均预测
            for t in trading_dates_in_year:
                preds = [load(seed).predict(t) for seed in [0, 1, 2]]
                # 推理输出再按 T 日可交易状态过滤; IPO/退市/停牌/ST 事件不可沿用固定列
                score[dataset, model_type, t] = mean(preds).where(tradeable_mask(t))
```

**样本池硬约束 (2026-05-27 P0 修订; 2026-05-28 universe matrix 修订)**:
- 年度模型的 `symbols` 不是全历史固定列, 必须在每个 `model_year` 的 `train_asof` 重新计算 PIT 宽池: 默认使用 `gild_cn_eq_stock_universe_1d_csi_all_member` 的中证全指成分; 锚点对账可切换 `gild_cn_eq_stock_universe_1d_hs300_member` / `..._csi500_member` / `..._csi1000_member`. 指数成分按“每个 universe 一个 matrix”落 `date × symbol` 0/1 面板, 避免稀疏 OTV 转 OOTV 后形成 `index × symbol` 超宽表; matrix 缺失时才允许通过 data pipeline / quant_core view resolver 按 `in_date <= T < out_date` 动态解析, 不得用当前快照替代.
- `model_universe` 只管理模型候选覆盖, 不把 `非 ST / 非停牌 / 上市满 60 日` 作为年度永久剔除条件; 这些交易状态只在训练样本、推理输出和回测建仓层逐日过滤.
- 训练/验证 label 生成时, 每个标签日 T 要套用当日 `tradeable_mask(T)`, 再做行业市值中性化和截面 zscore; ST/停牌/未上市/上市不满 60 日的样本不得进入 loss 或 val RankIC.
- 当前 RNN 按原始报告结构不包含股票 ID embedding/图节点参数, 不新增股票代码本身作为可训练输入; GRU 权重对所有股票共享. 因此服务年内若有新成分股且满足 `SEQ_LEN` 特征窗口和 `tradeable_mask(T)`, 可以动态推理. 本复现不引入报告外的股票 embedding 变量.
- 如果回测/标准 cache 看到每个调仓日有效 score 数量恒定, 或 coverage 随 A 股上市数增长单调下降, 视为 universe 未更新/推理未 mask 的硬失败, 不能进入 standard 定版。

### 4.6 等权合成

4 个子因子在每个交易日截面 zscore 后等权平均: 📖 p16

```python
# 截面标准化 (避免不同 model 输出量级不同)
day_uni_z   = cs_zscore(score_day_uni)
day_multi_z = cs_zscore(score_day_multi)
ms_uni_z    = cs_zscore(score_ms_uni)
ms_multi_z  = cs_zscore(score_ms_multi)

# 等权
avg = (day_uni_z + day_multi_z + ms_uni_z + ms_multi_z) / 4
```

**依赖报告裁决**: 合成前做截面 zscore 后等权. 主报告 §3.3 仅写"等权", 但《多模型学习量价时序特征》明确比较因子层面整合与 zscore 层面整合, 结论为 zscore 层面整合更优; 因此本复现采用 4 子因子各自截面 zscore 后等权, 不再列为待消融.

### 4.7 训练 / 推理分离 (ML 因子特殊契约)

| 阶段 | 触发时机 | 位置 | 产物 |
|---|---|---|---|
| 训练 (train) | 每年初一次；与调仓 bar 独立 | GPU (auto-compute featurize) | `checkpoints/{dataset}/{model_type}/year_{YYYY}_seed_{i}.pt` (4 数据集×模型组合 × 3 seed × N 年 = 12·N 个 checkpoint) |
| 推理 (predict) | 每个交易日；只加载已训练权重 | CPU (本地 factor.py calc) | 5 indicator 列 (day_uni / day_multi / ms_uni / ms_multi / avg) |

**Checkpoint 持久化要求 (2026-05-24 用户补充; 2026-05-26 前视审计修订; 2026-05-27 universe 修订)**: 每个年度 seed 模型训练完成后必须立即落盘到 `rounds/r{N}/checkpoints/{dataset}/{model_type}/year_{YYYY}_seed_{i}.pt`, 并记录 scaler / symbol universe / `symbol_universe_asof` / `eligibility_policy` / train-val span / `train_asof` / `label_cutoff` / `serving_start` / `serving_end` / `train_stats` 等复现元数据. `ready_from` 仅作为旧字段兼容, 语义等同 `serving_start`, 不得再写成触发训练的调仓 bar. Featurize 回迁必须把 `checkpoints/` 与 `logs/` 一并下载; 后续持续更新当前年度因子值时, factor.py 优先加载这些权重, 不能依赖已结束训练进程的内存 cache.

**训练/推理边界 (2026-05-26 P0 修订)**:
- 模型冷启动频率为年度, 因子推理频率为日频; 二者互不共享调度状态. 例如 2025 年模型的服务区间为 `2025-01-01 <= T <= 2025-12-31`, 2025 年第一个交易日若为 `2025-01-02`, 必须能加载 2025 年模型并输出日频 score. 双周频只在策略使用/RankIC 抽样层将日频 score 切成 10 个起点进行等权平均评估.
- 训练 2025 年模型时, `train_asof` 是 2024 年最后一个可见交易日; 训练/验证标签样本必须满足 `label_end = dates[i+11] <= train_asof`, 防止 2024 年末样本标签跨入 2025 年后再回填服务 2025 年初.
- `factor.py calc()` 是纯推理入口: 默认只加载 checkpoint 并输出 score; checkpoint 缺失返回 NaN 并 log warning. 训练只能通过显式训练入口/显式 `AQH_RNN_ALLOW_TRAINING=1` 的训练任务触发, 不允许普通回测逐 bar 隐式冷启动训练.
- checkpoint 首次加载时必须同时加载模型权重与 checkpoint 内 scaler; 不能先用当前推理窗口重新 fit scaler 再预测, 否则首次/后续推理口径不一致.

**GPU 调度要求 (2026-05-24 用户补充; 2026-05-26 续跑调度修订)**: 为提高 4090 显存和算力利用率, 允许在不改变研究口径的前提下做工程并行: 独立子因子可并行进程训练; 同一 `(dataset, model_type, year)` 下 seed 0/1/2 可并行训练, 但 seed 集合、early stop、损失函数、3 seed 均值合成与 checkpoint 命名必须保持不变. r2 续跑在当前子因子完成后采用 `factor_parallel=2` + `seed_parallel=3` 的默认云端调度, 即每批同时训练 2 个独立子因子, 每个子因子内部并行 3 个 seed, 合计最多 6 个模型训练任务并发; 若监控发现 OOM 或 CPU/I/O 饱和, 只能降低并行度, 不得改模型参数.

**训练日志可观测性 (2026-05-26 用户补充)**: 每个 `(dataset, model_type, model_year, seed, epoch)` 必须记录训练损失下降状态, 至少包括 `train_loss_mean`、`mse_mean`、`orth_mean`、`train_batches`、`train_obs`、`val_ic`、`best_ic`、`patience` 和 `lr`. 日志写入普通 run log, 同时追加到 `logs/rnn_train_metrics.jsonl` 便于后续画 loss/IC 曲线; 该日志只做可观测性, 不参与 early stop 判定, 不改变研究参数.

**factor.py calc 内的推理逻辑**:
```python
def calc(self, data, *, data_meta=None):
    # data 含 day rawbar 日度特征 + 已预生成的 ms 日度特征 + 行业 + 市值
    # 1. 预处理输入特征 (使用 anchor=2016-12-31 估的统计量, 从 manifest 加载)
    # 2. 按截面日期 T 找 serving_start <= T <= serving_end 的 checkpoint
    # 3. 加载 4 个模型 × 3 seed = 12 个 checkpoint, 推理 → 4 个 score
    # 4. 截面 zscore 等权合成 → avg
    # 5. 返回 5 列 DataFrame: [day_uni, day_multi, ms_uni, ms_multi, avg]
```

**Checkpoint 缺失保护**: 若 T 对应服务区间 checkpoint 不存在 (e.g. 训练未完成), calc 返回 NaN 并 log warning, **不**回退到训练或 heuristic score (P1 — LLM 不直接做计算, 训练独立流程).

---

## 5 数据合约

### 5.1 day 数据集 (6 个日度特征)

> 数据源: 日行情 OHLC/volume + VWAP + 复权因子. OHLC/volume 当前可用 gild/ricequant matrix; VWAP 已由 ricequant raw `cn_cs_vwap_1d` 通过 `raw_to_matrix.convert()` 补成 `ricequant_cn_eq_stock_vwap_1d_vwap` (2026-05-25 重拉 2000 起全量 raw 后重建).
>
> **[依赖报告裁决]** 主报告只写 "day=6" 未列字段, 但关键上游《周频量价指增模型》明确 rawbar 包括原始日线复权后的高开低收、VWAP 和成交量共 6 个字段. 因此 day 第 6 字段为 `vwap`, 不是 `amount`. 📖 2022-03 p6

| 序号 | 字段 | 语义 | matrix 名 | 状态 |
|---|---|---|---|---|
| 1 | `open` | 日开盘价 (未复权, calc 内前复权) | `ricequant_cn_eq_stock_quote_1d_open` | ✅ |
| 2 | `high` | 日最高价 (同上) | `ricequant_cn_eq_stock_quote_1d_high` | ✅ |
| 3 | `low` | 日最低价 (同上) | `ricequant_cn_eq_stock_quote_1d_low` | ✅ |
| 4 | `close` | 日收盘价 (同上) | `ricequant_cn_eq_stock_quote_1d_close` | ✅ |
| 5 | `volume` | 日成交量 | `ricequant_cn_eq_stock_quote_1d_volume` | ✅ |
| 6 | `vwap` | 日成交量加权平均价 (元/股, calc 内前复权或与 OHLC 统一复权口径) | `ricequant_cn_eq_stock_vwap_1d_vwap` | ✅ 已构建 (raw: `ricequant/cn_cs_vwap_1d`, 2000-01-04~2026-05-22) ★ ALIGN(dep) §5-D1 P0 修订: 2022-03 上游报告明确 rawbar 第 6 字段为 VWAP, 原 SPEC 使用 `amount` 错误 |

**辅助 matrix**:

| 字段 | matrix 名 | 用途 |
|---|---|---|
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 前复权 |
| `total_mv` | `ricequant_cn_eq_stock_valuation_1d_market_cap` | 标签中性化 + winsorize anchor |
| `industry` | `gild_cn_eq_stock_industry_zx1_firstindustrycode` | 标签中性化; 事件型 PIT matrix, 消费端 `sparse_ffill=True` 展开到交易日历 |

### 5.2 ms 数据集 (22 个分钟线合成的日度特征)

> 数据源: 2026-06-15 起 ms 上游 raw 统一迁至 RiceQuant `cn_cs_quote_1m` 年度 parquet (2005~2026; 历史 manual 1min 包已转译并完成缺口回补, 原 `.data/raw/manual/cn_eq_stock_mktinfo_1min` 已删除). **factor.py 不直接消费 raw**; construct/backtest 前由 `data/pipeline/sources/internal/cn_eq_stock_ms_1d/build_ms_matrices.py` 读取 `cn_cs_quote_1m`, 通过 `raw_to_matrix.convert()` 生成 22 个 `manual_cn_eq_stock_ms_1d_*` 日度 matrix. `manual_` 前缀仅为兼容既有 `factor.py` dependencies 和历史 round, 不再表示 raw 来源; `exploration/build_ms_matrices.py` 仅保留为兼容 wrapper, 不再是事实源.
>
> **[依赖报告裁决 + 字段级 caveat]** 2022-03 上游 mschars 为 28 个分钟线日度特征, 包括日内偏度、峰度、日内波动率、极端收益、APB、ARPP 等; 2023 主报告将 ms 写为 22 个特征但未列逐项字段. 因此下表是“按 2022-03 特征族裁剪到 22 个”的暂定清单, 不再是未读报告导致的空想, 但仍不是逐字段复原. 📖 2022-03 p6; 2023 p6

| 类别 | # | 特征名 | 公式 (基于当日 240 根 1min bar) | 经济含义 |
|---|---|---|---|---|
| 基础动量 | 1 | `ret_mean` | mean(ret_1min) | 日内分钟收益均值 |
| | 2 | `ret_std` | std(ret_1min) | 日内波动 |
| | 3 | `ret_skew` | skew(ret_1min) | 日内偏度 (尾部不对称) |
| | 4 | `ret_kurt` | kurt(ret_1min) | 日内峰度 (尾部肥胖) |
| | 5 | `intraday_ret` | C_last/O_first - 1 | 日内首尾收益 |
| | 6 | `overnight_ret` | O_first/C_yesterday_last - 1 | 隔夜跳空 |
| 振幅 / 价格结构 | 7 | `high_low_range` | (H_max - L_min)/O_first | 日内振幅 |
| | 8 | `upper_shadow` | (H_max - max(O_first, C_last))/O_first | 上影线 |
| | 9 | `lower_shadow` | (min(O_first, C_last) - L_min)/O_first | 下影线 |
| | 10 | `body_pct` | abs(C_last - O_first)/(H_max - L_min) | K 线实体占比 |
| 成交 | 11 | `volume_mean` | mean(vol_1min) | 分钟成交均值 |
| | 12 | `volume_std` | std(vol_1min) / mean(vol_1min) | 成交波动率 |
| | 13 | `volume_morning_pct` | sum(vol[0:120])/sum(vol[0:240]) | 上午成交占比 |
| | 14 | `volume_close_pct` | sum(vol[210:240])/sum(vol[0:240]) | 尾盘成交占比 |
| 价量协同 | 15 | `vwap_close_ratio` | vwap_day / close_day - 1 | vwap 偏离 |
| | 16 | `corr_ret_vol` | corr(ret_1min, vol_1min) | 价量同步 |
| | 17 | `corr_ret_dvol` | corr(ret_1min, vol_diff_1min) | 价格-成交量变化协同 |
| | 18 | `up_vol_ratio` | sum(vol[ret>0])/sum(vol) | 上涨成交占比 |
| 高阶 / 尾部 | 19 | `extreme_ret_sum` | sum(ret[abs(ret) > 3σ]) | 极端收益累和 |
| | 20 | `jump_count` | count(abs(ret_1min) > 3σ) | 跳跃次数 |
| 成交结构 HHI | 21 | `sdvhhi` | std(daily HHI of intraday volume across 240 min) — 原文表 16 列重点 | 日内成交集中度时序稳定性 (★ §5-M3) |
| | 22 | `sdvvol` | std(daily intraday volume std) — 原文表 16 列重点 | 日内成交量波动率的时序稳定性 (★ §5-M3) |
| ~~原 #21~~ | — | ~~`arpp`~~ | ~~(close - low_5d) / (high_5d - low_5d)~~ | ★ ALIGN(spec) §5-M2 P1 修订: arpp 是 5 日传统日度因子 (原文表 17), 不属 ms 分钟聚合, 已剔除 |
| ~~原 #22~~ | — | ~~`amihud`~~ | ~~mean(abs(ret_1min) / dvol_1min)~~ | (移至 day 派生候选, 不入 ms 主清单) |

**注**: 上述 22 字段是**作为参考清单**, 实际入参与 construct 阶段一致, SPEC 锚定的是"22 个 ms 特征"语义, 而非具体公式细节. align 阶段如果发现 IC 偏离锚点严重, 可调整 ms 特征清单.

**辅助**:
- 原始数据: RiceQuant `cn_cs_quote_1m` (raw, 按年度 parquet 分区), 仅允许由 matrix-build 辅助脚本读取; 历史 manual 1min raw 已删除.
- 派生 matrix 命名: `manual_cn_eq_stock_ms_1d_{ret_mean,ret_std,ret_skew,ret_kurt,intraday_ret,overnight_ret,high_low_range,upper_shadow,lower_shadow,body_pct,volume_mean,volume_std,volume_morning_pct,volume_close_pct,vwap_close_ratio,corr_ret_vol,corr_ret_dvol,up_vol_ratio,extreme_ret_sum,jump_count,sdvhhi,sdvvol}`.
- 派生方式: `data/pipeline/sources/internal/cn_eq_stock_ms_1d/build_ms_matrices.py` 先把 1min raw 压缩为 22 个日度特征 long panel, 再逐字段调用 `raw_to_matrix.convert(form="OTV")` 落 matrix + `.md`; factor.py 在推理阶段读取 30 日窗口的日度特征, 不在因子代码内 ad-hoc 扫 raw parquet.
- r1 覆盖差异: 迁源前 manual 1min 起始为 2010, 曾导致 2017 年 ms 模型训练历史不足原文 10+1 年; 迁源后 `cn_cs_quote_1m` 覆盖 2005 起, 数据覆盖偏差不再是新管线约束. 迁源前已产出的 checkpoint / round 仍需在 align 中标注为旧数据口径.
- r1 计算窗口: `HISTORY_WINDOW=1700` 是迁源前 r1 兼容参数, 不代表当前 RiceQuant 1m 数据能力. 若重训 r2/standard 并使用完整 2006 起训练口径, 必须先更新 SPEC 版本和训练参数说明, 再动代码.
- r1 云端训练参数: 必须使用报告口径 `seq_len=30`、`K=64`、`lambda_orth=1`、`learning_rate=1e-3`、`dropout=0.1`、`early_stop=20`、`n_parallel_models=3`、每个交易日全股票 batch; 不允许通过 `AQH_RNN_*` 环境变量下调研究参数来换速度. 允许只调整 `OMP_NUM_THREADS` / `AQH_RNN_TORCH_THREADS` / `AQH_RNN_PRED_BATCH` 等不改变数值口径的运行参数.

### 5.3 标签数据 (训练用, factor.py 推理不需要)

| 字段 | 语义 | 来源 | 说明 |
|---|---|---|---|
| `y_raw` | T+1 → T+11 收盘前复权收益率 | close × adj_factor | 训练阶段计算 |
| `y_neu` | 行业 (中信一级) + log(总市值) 中性化后 y_raw | y_raw - regression residuals | 行业市值中性化 |
| `y_zscore` | y_neu 截面 zscore | (y_neu - mean) / std | GRU 标签输入 |

### 5.4 推理阶段 Dependency

`factor.py` calc() 在 rebal_date T 调用时需要的 matrix:

| matrix 字段 | 窗口 | 用途 |
|---|---|---|
| `ricequant_cn_eq_stock_quote_1d_open` | seq_len=30 | day 数据集 |
| `ricequant_cn_eq_stock_quote_1d_high` | 30 | day |
| `ricequant_cn_eq_stock_quote_1d_low` | 30 | day |
| `ricequant_cn_eq_stock_quote_1d_close` | 30 | day |
| `ricequant_cn_eq_stock_quote_1d_volume` | 30 | day |
| `ricequant_cn_eq_stock_vwap_1d_vwap` | 30 | day VWAP; 已 matrix-build |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | 30 | 前复权 |
| `manual_cn_eq_stock_ms_1d_*` (22 个分钟线日度特征 matrix) | 30 | ms 数据集; 由 RiceQuant `cn_cs_quote_1m` 派生, matrix 名前缀为 legacy 兼容 |
| `ricequant_cn_eq_stock_valuation_1d_market_cap` | 30 | 标签中性化 |
| `gild_cn_eq_stock_industry_zx1_firstindustrycode` | 30 | 标签中性化; PIT event matrix, `Dependency(..., sparse_ffill=True)` |

**说明**: `cn_cs_quote_1m` 是 raw 层, 不能被 factor.py 直接消费. 若后续因为体量不适合落完整 1min matrix, 也必须在数据 pipeline 中先压缩为日度特征 cache/matrix, 并由 FactorRunner/CacheWriter 管理路径.

### 5.5 数据源切换对照表

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| Wind / 同花顺 / 米筐 | rawbar=复权 OHLC + VWAP + volume (6 字段) | gild/ricequant 日行情 matrix + ricequant `cn_cs_vwap_1d` | OHLC/volume 已有 matrix; VWAP 待 matrix-build | 字段口径已由 2022-03 上游报告确认; 需补 VWAP matrix 或严格等价构造 | 低-中 |
| Wind / 米筐 1min | ms 22 个特征 | RiceQuant `cn_cs_quote_1m` 经 matrix-build 辅助脚本压缩 | `manual_cn_eq_stock_ms_1d_*` matrix (legacy 前缀) | 2022-03 给出 mschars=28 的特征族, 2023 主报告改为 22 但未列删减规则; 2026-06-15 起 raw 来源已从 manual 冻结快照迁至 RiceQuant 1m | ⚠️ **中** — 特征工程差异仍可能导致 ms 子因子 IC 漂移; 2010 起始历史不足只适用于迁源前 round, 新管线应优先检查特征清单 / 训练窗口是否已重训 |
| 不可用 (原文 l2) | l2 20 个特征 | **跳过** | — | l2 raw 平台未接入 | ⚠️ **影响合成因子 RankIC** — 多元 中证全指原值 14.63%, 跳 l2 后预期 14.0~14.5% |
| dfrisk2020 风格因子 (中性化用, 原文未明) | 行业 + 市值 | 中信一级行业 + log(总市值) | 中性化口径差异 | 低-中 |
| 行业分类历史 | 中信一级行业 | gild `cn_eq_stock_industry` → matrix `gild_cn_eq_stock_industry_zx1_firstindustrycode` | firstindustrycode, Standard=37 | 事件型 PIT 数据, 需按交易日历 ffill; 替代 RQ 当前快照以消除未来行业归属/幸存者偏差 | 高 — 必须使用 |

---

### 5.6 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| `suspended_mask` | 停牌过滤 | 由 volume=0 推断 | `eq` | 0 | 全局 | [假设] 原文未明确, 但停牌日的特征无意义 |
| `st_mask` | ST 过滤 | (matrix 待 build, raw 候选: ricequant cn_cs_special_treatment / cn_cs_st) | `eq` | False | 全局 | [假设] 原文未明确, 常规做法 |
| `model_universe` | NN 年度候选池 | `gild_cn_eq_stock_universe_1d_{csi_all,hs300,csi500,csi1000}_member` + `ricequant_cn_eq_stock_universe_1d_all_market_member`; 缺失时 fallback 到 gild cn_eq_index_members raw/form view | per-universe OTV membership matrix (`date × symbol` 0/1) | 默认中证全指 000985 成分; 锚点对账切 000300/000905/000852 | 年度模型候选覆盖 + 回测 universe | 2026-05-27 P0 修订; 2026-05-28 用户修订为“每个 universe 一个 matrix”, 禁止 OOTV 超宽表 |
| `tradeable_mask` | NN 训练/推理逐日样本过滤 | `close_adj` + `ricequant_cn_cs_st` + `ricequant_cn_eq_stock_quote_1d_suspended` + `ricequant_cn_cs_basicinfo_listed_date` | composite | 非 ST、非停牌、上市满 60 日、价格可得 | 训练标签 + 推理输出 + 回测分组 | 2026-05-27 P0 修订; 不再只靠 volume=0 推断停牌 |

**说明**: 涨跌停 mask 在原文未提及, 暂不加; 主要因为训练阶段标签会用到涨跌停日的收益率, 加 mask 会损失样本.

---

## 6 因子集声明

本 SPEC 含 5 个 Factor 类, 由同一套 GRU 训练管线产出 4 个独立子因子 + 1 个等权合成因子.

### 7.1 因子列表 (★ ALIGN(spec) §4-M3 P0 修订: 显眼标注暂跳 l2)

> **暂不实现 l2 (原文 6 子因子 → 本复现 4 子因子)** — 平台 raw 无 L2 数据. l2 接入后可补 `RnnL2UniFactor` / `RnnL2MultiFactor` 升级 6 路, avg 合成同步从 4 路→6 路.

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description | origin |
|---|---|---|---|---|---|---|
| `Factor` (主) | `RNN_MULTIFREQ_AVG` | RNN多频率等权合成 | other | D | 4 子因子截面 zscore 后等权平均 (跳 l2 后 4 路, 原文 6 路), 终端 alpha | research_replication |
| `RnnDayUniFactor` | `RNN_DAY_UNI` | RNN日线一元 | other | D | day 6 特征 + 一元 GRU (输出 1 维) | research_replication |
| `RnnDayMultiFactor` | `RNN_DAY_MULTI` | RNN日线多元 | other | D | day 6 特征 + 多元 GRU (K=64 + λ=1 正交) | research_replication |
| `RnnMsUniFactor` | `RNN_MS_UNI` | RNN分钟一元 | other | D | ms 22 特征 + 一元 GRU | research_replication |
| `RnnMsMultiFactor` | `RNN_MS_MULTI` | RNN分钟多元 | other | D | ms 22 特征 + 多元 GRU | research_replication |
| ~~`RnnL2UniFactor`~~ | ~~`RNN_L2_UNI`~~ | ~~RNN L2一元~~ | — | — | **暂未实现** (raw L2 数据缺失) | — |
| ~~`RnnL2MultiFactor`~~ | ~~`RNN_L2_MULTI`~~ | ~~RNN L2多元~~ | — | — | **暂未实现** (同上) | — |

> **实现备注 (2026-05-27)**: 5 个 RNN factor 的 `BaseFactor.frequency` 统一为 `D`, 表示 score 每个交易日可推理输出。双周频是策略使用/报告锚点抽样频率, 在回测图表层通过 10 个起点分别构建净值并等权平均, 不再让执行器过滤 score 日期。

### 7.2 依赖关系 (multi_stage 拓扑)

```
day raw matrix (6) ──→ [GRU day_uni]   ──→ RNN_DAY_UNI   ──┐
                  ──→ [GRU day_multi] ──→ RNN_DAY_MULTI ──┤
                                                            ├──→ RNN_MULTIFREQ_AVG (终端)
ms raw 1min       ──→ [GRU ms_uni]    ──→ RNN_MS_UNI    ──┤
                  ──→ [GRU ms_multi]  ──→ RNN_MS_MULTI  ──┘

每个 GRU model 训练时:
  for year ∈ [2017, ..., 2025]:
    for seed ∈ [0, 1, 2]:
      cold-start → train(10y train + 1y val) → save ckpt
  推理: 当年 3 个 seed 模型预测均值
```

### 7.3 评估重点

- **RNN_MULTIFREQ_AVG**: 主评估指标 (表 13/14 锚点对账, 中证全指 RankIC ~14.5%, 中证 1000 top 对冲 ~30%)
- **RNN_DAY_UNI / DAY_MULTI / MS_UNI / MS_MULTI**: 辅助评估 (表 8 锚点对账 — 各自 RankIC 11~14%, IR 1.3~1.42)
- **衰减速度** (表 11/12): 4 子因子 + avg 各自 lag0/5/10/15/20 RankIC 半衰期 ~10 日

### 7.4 容忍度声明

按 align skill 默认容忍度宽松版 (`research_replication` 内多子因子, 因数据源差异 / l2 跳过 / 特征清单自定):

| factor_code | RankIC 容忍 | IR 容忍 | 备注 |
|---|---|---|---|
| RNN_MULTIFREQ_AVG | ±2.0% | ±0.5 | 跳过 l2 后预期略低于原值 |
| RNN_DAY_UNI/MULTI | ±2.0% | ±0.4 | day 6 特征清单近似一致, 容忍中等 |
| RNN_MS_UNI/MULTI | ±3.0% | ±0.5 | ms 22 特征清单自定, 容忍宽松 |

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2017-01-03` | 必填 | 📖 p17 表 13 | score 计算起点 | 样本外主回测起始 |
| `end` | `2023-04-28` | 必填 | 📖 p17 表 13 | score 计算终点 | 原文截止 |
| `universe` | `all_market` | 必填 | 📖 p16-p17 | score 先覆盖全市场 | 具体指数池在 backtest/align 切片 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | runner 日期/价格对齐 | 标签与回测收益价格 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | SPEC.5 | 前复权收益评价 | 与 day rawbar 前复权口径一致 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `10` | 无 | 必填 | 📖 p9 表 1 / p15 表 8 | 收益评价窗口/持有期 | T+1 收盘至 T+11 收盘 |
| `entry_lag` | `1` | `1` | 建议显式 | 📖 p9 表 1 | T 日 score 次日建仓 | T+1 建仓 |
| `n_groups` | `10` | `10` | 建议显式 | [假设] | 分层测试组数 | 原文 top/bottom 分层未明示组数, 先按十分组 |
| `direction` | `high` | `high` | 建议显式 | SPEC.4 | 高分做多 | 模型输出 alpha 正向 |
| `universe` | `all_market` | `None` | 非默认时必填 | 📖 p16-p17 | 回测股票池 | align 阶段另切 HS300/CSI500/CSI1000 |
| `start` | `2017-01-03` | `None` | 非默认时必填 | 📖 p17 表 13 | Backtest 起点 | 与 score 起点一致 |
| `end` | `2023-04-28` | `None` | 非默认时必填 | 📖 p17 表 13 | Backtest 终点 | 与 score 终点一致 |
| `fuzzy_rebalance_start` | `true` | `true` | 建议显式 | SPEC.8 | 10 个起点分别构建净值后平均 | 对应每 10 个交易日 RankIC / 双周频评估 |
| `winsorize_sigma` | `3.0` | `3.0` | 建议显式 | [默认] | 截面极值处理 | score 输出后分组前处理 |
| `standardize` | `rank_pct` | `rank_pct` | 建议显式 | [默认] | 截面标准化 | 用于分组排序 |
| `neutralize_industry` | `false` | `false` | 建议显式 | SPEC.4 | 不在 backtest 层重复中性化 | 标签训练已中性化, score 不再二次 neutralize |
| `min_listing_days` | `60` | `None` | 非默认时必填 | SPEC.5 / [假设] | IPO 样本过滤 | 与训练/推理 tradeable_mask 一致 |
| `exclude_st` | `true` | `false` | 非默认时必填 | SPEC.5 / [假设] | ST 过滤 | 与训练/推理 tradeable_mask 一致 |
| `exclude_suspended` | `true` | `false` | 非默认时必填 | SPEC.5 / [假设] | 停牌过滤 | 与训练/推理 tradeable_mask 一致 |
| `exclude_untradeable` | `true` | `true` | 建议显式 | SPEC.5 | 可交易池过滤 | 使用 all_market membership / tradeable matrix |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | 收益计算价格 | 米筐日频 close |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | SPEC.5 | 复权收益评价 | 前复权收益 |
| `tradeable_field` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 同左 | 建议显式 | SPEC.5 | 可交易/全市场成员 | 与 model_universe 约束一致 |
| `st_field` | `ricequant_cn_cs_st` | 同左 | 建议显式 | SPEC.5 | ST 状态 | 待 matrix-build/数据合约复核 |
| `suspended_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | 同左 | 建议显式 | SPEC.5 | 停牌状态 | 待 matrix-build/数据合约复核 |
| `listed_date_field` | `ricequant_cn_cs_basicinfo_listed_date` | 同左 | 建议显式 | SPEC.5 | 上市天数 | 上市满 60 日过滤 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| T+1 收盘至 T+11 收盘; 每隔十个交易日计算 RankIC | `entry_lag=1`, `rebalance_period=10`, `fuzzy_rebalance_start=true` | 📖 p9 表 1; 📖 p15 表 8 | 不再写 legacy `horizons` |

---

## 8 Backtest预期

### 8.1 回测区间

- **回测起始**: 2017-01-03 📖 p17 表 13 (注: 原文 §3.3 / §4 都用此区间)
- **回测截止**: 2023-04-28 📖 p17 (原文截止)
- **因子 score 频率**: **日频 (D, 每个交易日推理)** — 每个 T 日 score 只使用 T 及以前可见数据和当年已训练 checkpoint.
- **策略/评估频率**: **双周频 (biweekly, 每 10 个交易日一次调仓/RankIC 抽样)** — 原文 p15 表 8 脚注明文; 与 T+1→T+11 隔日 10 日预测窗口对齐. charts 输出时对 10 个起点分别构建策略净值并等权平均.
- **训练样本起始**: 2006-01-01 📖 p8
- **样本外起始**: 2017-01-03 (训练集到 2015, 验证集 2016, 推理 2017+)

### 8.2 预期指标 (中间锚点)

#### 8.2.1 终端合成因子 RNN_MULTIFREQ_AVG (表 13)

| 锚点 ID | 股票池 | 模型 | RankIC 均值 | IC_IR (未年化) | RankIC>0 占比 | 溯源 |
|---|---|---|---|---|---|---|
| **A1** | 中证全指 | 一元 | 14.47% | 1.46 | 93.46% | 📖 p17 表 13 |
| **A2** | 中证全指 | 多元 | 14.63% | 1.46 | 92.16% | 📖 p17 表 13 |
| **A3** | 沪深 300 | 一元 | 10.05% | 0.75 | 76.47% | 📖 p17 表 13 |
| **A4** | 沪深 300 | 多元 | 10.24% | 0.72 | 71.24% | 📖 p17 表 13 |
| **A5** | 中证 500 | 一元 | 11.03% | 0.95 | 85.62% | 📖 p17 表 13 |
| **A6** | 中证 500 | 多元 | 11.15% | 0.96 | 83.00% | 📖 p17 表 13 |
| **A7** | 中证 1000 | 一元 | 14.45% | 1.40 | 93.46% | 📖 p17 表 13 |
| **A8** | 中证 1000 | 多元 | 14.91% | 1.47 | 94.77% | 📖 p17 表 13 |

> **跳 l2 的预期偏离**: 上述锚点都是原文 day+ms+l2 三数据集合成. 本复现仅 day+ms 两数据集, 预期 RankIC 略低 (估计 -0.3 ~ -0.5%). 中证全指多元预期 14.0~14.4% (原值 14.63%).

#### 8.2.2 分层测试锚点 (表 14)

| 锚点 ID | 股票池 | 模型 | top 年化对冲 | 夏普 | 最大回撤 | top 周均换手 | bottom 年化对冲 | 溯源 |
|---|---|---|---|---|---|---|---|---|
| **A9**  | 中证全指 | 一元 | 31.45% | 4.14 | -5.80% | 66.65% | -60.43% | 📖 p17 表 14 |
| **A10** | 中证全指 | 多元 | 32.61% | 4.28 | -7.84% | 66.10% | -61.98% | 📖 p17 表 14 |
| **A11** | 沪深 300 | 一元 | 24.33% | 3.50 | -6.18% | 50.66% | -24.27% | 📖 p17 表 14 |
| **A12** | 沪深 300 | 多元 | 23.29% | 3.18 | -8.72% | 49.22% | -24.49% | 📖 p17 表 14 |
| **A13** | 中证 500 | 一元 | 16.68% | 2.93 | -6.91% | 49.33% | -25.36% | 📖 p17 表 14 |
| **A14** | 中证 500 | 多元 | 16.15% | 2.86 | -7.16% | 48.05% | -24.76% | 📖 p17 表 14 |
| **A15** | 中证 1000 | 一元 | 29.67% | 5.32 | -4.93% | 49.14% | -35.33% | 📖 p17 表 14 |
| **A16** | 中证 1000 | 多元 | 30.17% | 5.39 | -4.37% | 48.06% | -36.01% | 📖 p17 表 14 |

#### 8.2.3 单数据集子因子 (表 8)

| 锚点 ID | 子因子 | RankIC 均值 | IC_IR | RankIC>0 占比 | top 年化对冲 | 夏普 | 最大回撤 | bottom 年化对冲 | 溯源 |
|---|---|---|---|---|---|---|---|---|---|
| **A17** | RNN_DAY_UNI | 13.42% | 1.41 | 90.85% | 32.09% | 4.00 | -5.08% | -54.07% | 📖 p15 表 8 |
| **A18** | RNN_DAY_MULTI | 13.28% | 1.42 | 91.50% | 31.72% | 4.02 | -5.62% | -57.85% | 📖 p15 表 8 |
| **A19** | RNN_MS_UNI | 13.08% | 1.33 | 89.54% | 31.59% | 4.23 | -4.13% | -58.49% | 📖 p15 表 8 |
| **A20** | RNN_MS_MULTI | 13.46% | 1.42 | 92.81% | 33.58% | 4.68 | -5.72% | -58.55% | 📖 p15 表 8 |

#### 8.2.4 衰减速度 (表 11/12)

> **★ 回测区间**: 衰减锚点表 11/12 的回测期为 **20200101~20230428** (非主回测 20170103~20230428) — ALIGN(spec) §8-M4 P1 修订. 复现时必须用 2020-2023 子区间对账衰减, 不能用全样本.

| 子因子 | lag 0 | lag 5 | lag 10 | lag 15 | lag 20 | 溯源 |
|---|---|---|---|---|---|---|
| 一元 day | 12.75% | 9.07% | 6.10% | 5.84% | 4.16% | 📖 p16 表 11 (区间 2020-2023) |
| 一元 ms | 12.85% | 8.63% | 6.54% | 6.04% | 4.62% | 📖 p16 表 11 (区间 2020-2023) |
| 一元 avg | 13.72% | 9.98% | 7.68% | 7.26% | 5.62% | 📖 p16 表 11 (区间 2020-2023) |
| 多元 day | 12.66% | 8.60% | 6.11% | 5.83% | 4.28% | 📖 p16 表 12 (区间 2020-2023) |
| 多元 ms | 12.71% | 8.64% | 6.60% | 6.21% | 5.02% | 📖 p16 表 12 (区间 2020-2023) |
| 多元 avg | 13.70% | 9.96% | 8.02% | 7.69% | 6.21% | 📖 p16 表 12 (区间 2020-2023) |

#### 8.2.5 因子间相关 (表 9/10)

| 数据集对 | 一元 (Pearson) | 多元 (Pearson) | 溯源 |
|---|---|---|---|
| day - ms | 0.76 | 0.76 | 📖 p15 |
| day - avg | 0.88 | 0.87 | 📖 p15 |
| ms - avg | 0.90 | 0.91 | 📖 p15 |

(l2 行在本复现 N/A)

### 8.3 预期偏离原因 (复现差异)

| 偏离项 | 原值 | 预期值 | 原因 |
|---|---|---|---|
| 多元 avg 中证全指 RankIC | 14.63% | 14.0~14.4% | 跳过 l2 数据集, 信息量减少 |
| 多元 avg 中证 1000 RankIC | 14.91% | 14.3~14.7% | 同上 |
| ms 子因子 RankIC | 13.08-13.46% | 11.5~13.5% | ms 22 特征清单自定, 与原文细节差异 |
| 2017 年 ms 模型训练历史 | 2006-2016 | 新管线可覆盖; 迁源前 r1 为 2010-2016 | 2026-06-15 `cn_cs_quote_1m` 已覆盖 2005 起; 旧 r1 checkpoint / round 若未重训, 仍按迁源前 manual 起始偏差披露 |
| top 对冲年化 | 30%~33% | 28%~33% | 模型 / 数据细节差异累积 |

---

## 9 前视偏差清单

- [R1] **标签计算**: y_raw = close.shift(-11)/close.shift(-1) - 1 用到未来 11 日数据. 训练阶段没问题 (因为 y 是已知历史); 推理阶段不计算 y, 只输出 score.
- [R2] **标准化 anchor**: 预处理统计量用 2016 年前数据 — 防止 2017+ 推理用到未来分布. 📖 p8 明文要求, factor.py 必须从 manifest 加载固定 anchor.
- [R3] **Walk-forward 训练**: 每年模型用 [T-11, T-1] 训练, 推理 [T, T+1y] — 严格 cold start. 切勿用 [T-11, T+1y] 训练 (用了未来数据).
- [R4] **Early stop 验证集**: 用 [T-1] 年作为验证集选 best epoch — 不能用 [T+] 数据选. 早停依据严格在 T 前.
- [R5] **平行模型 ensemble**: 3 个 seed 平行训练取均值 — 必须 3 个都在 T 前训完. 不能后训的模型回填到前期.
- [R6] **行业 / 市值 中性化**: 中性化时 industry / log(mv) 用截面 PIT 值, 不能用未来. 行业分类必须使用 `gild_cn_eq_stock_industry_zx1_firstindustrycode` 并 `sparse_ffill` 到截面日, 禁止使用仅 2026 当前快照的 RQ 申万行业 snapshot matrix.
- [R7] **1min 数据 PIT**: ms 特征派生用当日 1min bar — 9:30~15:00 完整后才可用. 必须在 T 日收盘后才能计算 T 日特征, 不能在 T 日盘中用.
- [R8] **Checkpoint 加载与回迁**: T 日推理时只能加载 T 日前已经训练完成、且服务区间覆盖 T 的 checkpoint. checkpoint 必须记录 `train_asof` / `label_cutoff` / `serving_start` / `serving_end`; `ready_from` 仅作为旧字段兼容且等同 `serving_start`, 不得写成触发训练的调仓 bar. Featurize collect 必须回迁 `checkpoints/` 和 `logs/`. 后续持续更新当前年度因子值依赖这些权重与 scaler 元数据, missing 不能被误判为已复现完成.
- [R9] **截面 zscore 合成**: avg 合成时截面 zscore — 不能用整段历史标准化. cs_zscore 严格当日截面.
- [R10] **Random seed 固化**: 平行 3 个 seed 必须固化 (0,1,2), 防止重训 random 改变历史结果. 训练脚本 set_seed(i) 显式.
- [R11] **BatchNorm eval() 模式 (★ P0)**: GRU 模型含 Batch-Norm 层 (一元 / 多元 / 多元 c_bn). 推理时**必须** `model.eval()` 切到 eval 模式, BN 使用训练时累积的 running_mean / running_var; **不能**沿用 train 模式 (用当 batch 即时截面均值/方差). 否则推理截面会用 T 日所有股票的即时统计标准化, 等价于"用 T 日同截面横向信息预测 T+1 → T+11 收益", 严重引入未来截面信息. ★ ALIGN(spec) §9-R11 P0 修订: 这是 NN 因子最高频前视偏差源, 必须显式. factor.py calc 必须 `model.eval()` + `with torch.no_grad():`.
- [R12] **训练阶段标签中性化 PIT (★ P1)**: 训练时计算 y_neu 用到 industry_zx1 + log(total_mv), 这两个数据本身必须用截面 PIT 值 (T 日的 industry / mv, 不是 T+11 日的). 同样, T+1→T+11 收益率计算用前复权 close 必须严格使用 T+11 时点已知的 adj_factor (不能用未来 adj_factor 重算). ★ ALIGN(spec) §9-R12 P1 修订.
- [R13] **模型缓存时点保护 (★ P1)**: 年度模型 cache 只能服务于 `serving_start <= current_date <= serving_end` 的推理日期. 当前 FactorRunner 按日期顺序执行, 但 factor.py 仍需显式记录服务区间, 防止未来并行/乱序执行时把较晚日期训练出的模型回填到更早日期.
- [R14] **训练标签截止日 (★ P0)**: 年度模型的训练/验证标签必须满足 `label_end <= train_asof`. 对 T+1→T+11 标签, 若 `train_asof=2024-12-31`, 则 2024 年末最后若干交易日不能进入验证标签样本, 因为其 `T+11` 会跨入 2025. 这是模型服务年初因子值是否前视安全的核心围栏.
- [R15] **训练入口与推理入口分离 (★ P0)**: 普通回测/standard update 的 `calc()` 只能做 checkpoint 推理; checkpoint 缺失返回 NaN 并报警, 不允许逐 bar 触发训练或 heuristic fallback. 训练必须通过显式训练任务触发, 且训练任务需声明 `model_year`、`train_asof` 与服务区间.
- [R16] **年度 universe 更新 (★ P0)**: 年度冷启动模型不能复用首次训练的固定 symbol 列表. 每个 `model_year` 必须按 `train_asof` 从 per-universe membership matrix / 已上市宽池重新生成 `symbol_universe_asof`, checkpoint 必须记录该列表和筛选规则. 指数池优先使用 `gild_cn_eq_stock_universe_1d_{pool}_member`; matrix 缺失时才回退 view 按 `in_date <= T AND (out_date IS NULL OR out_date > T)` 动态解析. 禁止把所有指数塞进 OOTV `index × symbol` 超宽表, 也禁止全历史固定列占位后填 NaN. `非 ST / 非停牌 / 上市满 60 日` 是逐日 eligibility, 不是年度 universe 永久剔除条件. 若 score 每个调仓日有效 score 数量恒定、coverage 随上市股票数增长逐年递减, 判定为 universe 未更新或逐 bar symbol 裁剪失效.
- [R17] **训练/推理交易性过滤 (★ P0)**: 训练 loss / val RankIC / 推理 score / Web 标准因子测试回测均必须在当日可交易池上运行: 非 ST、非停牌、上市满 60 日、价格可得. 训练可使用 T 日 tradeable 过滤标签; 推理必须用当前 T 日 tradeable 把不可交易标的置 NaN. 该过滤只使用 T 及以前已知状态, 不引入未来信息.

---

## 历史经验

本节按 §1.4 检索协议执行, 关键词: `RNN GRU neural network multi-frequency factor multi_stage matrix_derived 深度学习 因子合成 中性化 截面标准化`. 命中: 0 条.

| 类别 | 标签 | 注入位置 | 建议 |
|---|---|---|---|
| 检索结果 | — | — | RNN / NN 深度学习因子是 panyue 用户的新方向, 经验池暂无对应模式. 本研究执行完毕后应通过 [[abcm_alpha_beta_comining]] + 本因子的双重落地, 通过 `/auto-factor:experience` 沉淀首批 NN 因子方法论 (训练/推理分离 / walk-forward / 等权合成 / 数据源切换补救等) |

---

## 备注

- **同作者 NN 系列依赖**: [[abcm_alpha_beta_comining]] 是同作者杨怡玲后续 (2024-12) 模型, 引用本报告作为依赖. abcm SPEC §3 参数取值很多直接 "📖依赖" 本报告 (如 lr=1e-3, dropout=0.1, K=64, seed×3). 本报告完成后, abcm 的"依赖待消融"项可以收敛.
- **跨报告依赖**: 本报告 §1.1 提到的"前期报告《周频量价指增策略》、《多模型学习量价时序特征》"等是早期 NN 框架报告 (📖 p1, p9), 训练流程相同, 仅 RNN 单元从 LSTM/GRU/AGRU/Transformer/TCN 中本报告锁定 GRU. 不另起 SPEC.
