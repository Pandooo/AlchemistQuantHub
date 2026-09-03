# SPEC — dtlc_rl_decoupled_contrastive

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应, 这里描述主因子 DTLC_RL)**:
> - **factor_code**: `DTLC_RL`
> - **factor_name**: `DTLC强化学习解耦时序对比融合因子`
> - **author**: `panyue`
> - **version**: `0.3.8`
> - **changelog**: `0.1.0→0.2.0 (2026-07-02): RL 训练加 early-stop max200/patience20 [假设] + 冻结 encoder 预计算优化 (见 §3.6); 0.2.0→0.2.1 (2026-07-02): RL 训练加 epoch 级断点缓存 (year_<Y>.epoch_cache.pt, 中断无缝中继, 含 RNG 状态恢复) [工程优化, 不改训练语义]; 0.2.1→0.3.0 (2026-07-02, r1 align full 修正, 用户决策): ① Beta 5/5 + Alpha 10/13 特征公式按研报表1 (📖 p11) / 表3 (📖 p13) "特征计算方法"列逐项修正 (v0.2.x 因 SPEC 未转录公式列而按助记符臆测, 见 rounds/r1/ALIGN_REPORT §4.2) — 见 §4.1 ⓪; ② gap 特征修正为 (open_T - close_{T-1})/close_{T-1} (v0.2.x 误转录为 open_T-close_T); ③ TCN 残差块补"求和后激活" (📖 §1.1 Block(X)=Activation(X+F(X))); ④ GRN 主路径首层去多余 ELU (📖 §1.3 x̃=W1x+b1 无激活); ⑤ PPO 动作粒度混合实现入 §4.4 消歧表; ⑥ **benchmark 修正 885001.WI→881001.WI (万得全A)** — 885001 实为偏股混合基金指数且止于 2019-11, "万得全A缺数据"系拉错代码 (align A/C 组交叉发现), A1 锚点自 r2 恢复可对账; ⑦ §2 为何持续③ 2024 例证修正 + §9.1#4 切分描述修正 + §5.1 index_turnover 行同步 + rl_patience/rl_max_epochs/lambda_orth 标注补依赖链溯源 (align A/C/D 组); ⑧ ckpt 版本校验 CKPT_VERSION=2 (旧 ckpt 拒载); 0.3.0→0.3.1 (2026-07-02, r2 alpha 训练发散修复): ① ts_normalize fallback 修正为差值 + 比值限幅 100 (原实现误退回原始值混入原生量纲, v0.3.0 新 alpha 特征量纲达 1e5/比值达 1e30 → float32 截面统计溢出 → 2009-2018 窗训练发散 val_ic=NaN, 本地迷你训练复现+修后验证); ② _cs_zscore 改 float64 统计 + ±3σ 截面去极值 [工程数值稳定, 原文仅对基本面明示去极值] — 与 theta 口径一致化; ③ NaN val_ic 计早停耐心 (防发散空转); ④ 归一化输入 epoch 级缓存 (查表替代每 epoch CPU 重算, 数值一致 [工程优化] — 消除 epoch 间 GPU 空挡); ⑤ CKPT_VERSION/FUSION_CKPT_VERSION=3; 0.3.1→0.3.2 (2026-07-02, 用户决策): **多 seed 模型融合** [借鉴华源多seed融合经验] — 训练 RNG 改 `_seed_training(serving_year)`: 未设 `AQH_DTLC_SEED` 保持 legacy 固定 seed(0) (r2 基线口径不变); 设 seed=n 用 `42+n+serving_year*100` (分年 walk-forward 逐年错开); round 隔离 `r2_s<n>`; ckpt 元数据记 ensemble_seed; run.sh 支持 `AQH_DTLC_SEEDS="0 1"` 逐 seed 顺序全链; seed 间 score 融合评估待各成员出齐后进行 (不改 CKPT_VERSION, seed 是 run 级溯源非格式变更); 0.3.2→0.3.3 (2026-07-03, 用户决策"训练集中到 4090a + 全训练器 ep 中继"): epoch 级断点缓存从 RL 推广到**子空间 + DTLC_Linear 训练器** (统一 `_load_epoch_cache`/`_save_rl_epoch_cache`: 每 epoch 原子落 model/opt/best_state/patience/RNG → 中断后从断点年份断点 epoch 热启动, 轨迹与不中断一致; 年度 ckpt 落盘即清理) [工程优化, 不改训练语义]; 0.3.3→0.3.4 (2026-07-03, r2 模型设计审计修复, 用户决策 P0+P1): **修复 3 条经对抗复核确认的复现忠诚度缺陷** (rounds/r2/ALIGN_REPORT §1): **P0 归一化去污** — ① `_cs_zscore` 移除 v0.3.1 引入的 ±3σ 时序特征 winsorize, 回研报 p11 字面纯 zscore (研报"去极值仅限基本面"; ±3σ 削 alpha 重尾特征 pvo/rvr/liq 判别性), 数值稳定改 ±20σ 纯溢出护栏; ② `_ts_normalize` 去 diff/ratio 逐元素混尺度 fallback, 改单一比值口径 + 分母 \|last\| 下限 eps 保号 (原混尺度污染同截面 zscore); **P1 InfoNCE 真相关重构** — ③ 正负样本对按研报 p18 本义用**未来20日收益序列两两 Pearson 相关**(有界[-1,1], 正>0.80/负<0.00) 替代旧版单期标量收益 z-score 乘积套 0.80(无界→语义错/常清零, r2 alpha 塌陷头号偏差); ④ **InfoNCE 接入子空间独立训练** (`CONTRAST_IN_SUBSPACE`, 研报 §1.4 对比学习是核心机制, 旧版仅 DTLC_Linear 联合阶段用致 standalone 编码器缺对比塑形) — 新增 `_label_future_ret_series`; ⑤ CKPT_VERSION/FUSION_CKPT_VERSION=4。**验证策略**: P0+P1 合并先重训 ALPHA 单空间验 IC 回补 (用户决策); PPO 动作粒度 (#4 偏差) 留 P2 后做。**诚实前提**: 因果链未验证 + 研报 transformer 超参不可复刻, 即使全修也可能达不到 0.114 (见 rounds/r2/ALIGN §3); 0.3.4→0.3.5 (2026-07-04, 本轮修复): ① 二次 PDF 视觉复核修正 Alpha `pvo` 原文转录: `(close_T - EMA5(close)_T)/MA20(volume)`，仅 Alpha ckpt 版本前推到 5，Beta/Theta v4 ckpt 可复用; ② DTLC_RL PPO 废弃“逐股融合 + 截面均值 logp”混合动作，改为全市场单一随机三维权重动作 (Dirichlet policy) [假设], 预测融合、reward、logπ、GAE/ratio 使用同一 action，FUSION_CKPT_VERSION=5; ③ SPEC §4.4 消歧表同步 v0.3.4 实际标准化口径和 881001.WI 基准; ④ `train_only` score NaN 污染风险标注为兼容路径限制，后续优先走 artifact-only 训练调度; 0.3.5→0.3.6 (2026-07-04, Alpha 锚点差距消融): 默认 DTLC60/13 特征不变, 新增 `AQH_DTLC_ALPHA_MODE=pinn80` 诊断开关 (Alpha seq_len=80, scales=20/40/80, upsample_base=80, include bread=1), Alpha/融合 checkpoint 写入 `alpha_config_tag`/`alpha_seq_len`/`alpha_scales` 并用 v6 隔离, 用于执行 §4.4 已声明的 Alpha IC<0.110 强制消融; 非 standard 默认口径; 0.3.6→0.3.7 (2026-07-05, PDF 图示复核修复): Alpha Transformer 补显式 sinusoidal positional encoding (📖 §1.2 Transformer 图4/正文"加入位置编码以保留时序信息"; 旧实现仅 input_proj→TransformerEncoder→均值池化, 缺时序位置信息, 是 Alpha IC 大幅偏低的结构嫌疑), Alpha/Fusion checkpoint 版本提升到 7, 默认 DTLC60 与 PINN80 均需重训; 0.3.7→0.3.8 (2026-07-05, PINN80 bread 语义修复): `bread` 为全市场同日常数, 若按普通时序特征逐日期截面 zscore 会被抹为 0, 导致 PINN80 名义 14 特征实际无 bread; 在 `alpha_include_bread=true` 诊断口径中, `bread` 仅做时序比值归一化并跳过截面去均值, 保留市场宽度状态调制信息; Alpha/Fusion checkpoint 版本提升到 8, 重启 PINN80 消融。`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `三解耦空间(Beta-TCN/Alpha-多尺度Transformer/Theta-门控残差MLP)+对比学习+正交约束端到端训练, PPO强化学习动态融合空间权重`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `强化学习驱动下的解耦时序对比选股模型 (西南证券)`
> - **文献ID**: manual_20260629_5ca3e2
> - **因子族**: `—` (新方法; 借鉴 [[abcm_alpha_beta_comining]] / [[xlstm_factorvae_multifreq]] / [[rnn_multifreq_factor]] 的 panel 构建 + 训练框架 + 截面 IC 损失基础设施, 但解耦三空间 + 对比学习 + PPO 融合为本报告独有范式, 不构成同族)
> - **风格预分类**: `机器学习 / 深度学习 / 强化学习 / 多空间解耦表征`
> - **架构路径**: `single_stage`
> - **架构依据**: `6 个 Factor 类 (BETA_TCN / ALPHA_TRANSFORMER / THETA_RESMLP / DTLC_EQUAL / DTLC_LINEAR / DTLC_RL) 均为 research_replication, 每个在 calc() 内加载自己训练好的 checkpoint 做端到端前向推理输出截面 score, 不存在 matrix→matrix 的多阶段拓扑。三空间编码器在 DTLC_Linear/DTLC_RL 内部是同一端到端模型的联合训练组件 (训练阶段事务, 非 calc 阶段 matrix 依赖)。DTLC_RL 直接加载完整融合模型 checkpoint 推理。子因子被研报独立评估 (📖 表2/4/7), 通过 SPEC.6 多因子声明描述, 不构成 multi_stage matrix_derived 拓扑。`

---

## 1 来源

- **报告标题**: 强化学习驱动下的解耦时序对比选股模型
- **中文名**: DTLC_RL (Decoupled Temporal Contrastive Learning with Reinforcement Learning)
- **文献ID**: manual_20260629_5ca3e2
- **作者/机构**: 郑琳琳、祝晨宇 / 西南证券 (机器学习应用系列)
- **发布日期**: 2025-12-25 📖 p1
- **地址**: `.data/literature/docs/manual/2025-12-25_西南证券_金融工程_计算机_郑琳琳_祝晨宇_机器学习应用系列_强化学习驱动下的解耦时序对比选股模型.pdf`
- **复现起止时间**: 2026-06-29 ~

- **依赖报告** (★ 跨报告依赖, P0 优先):
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | manual_20260629_ef76c9 | 《PINN 信息约束与时序截面双流网络选股模型》(西南证券, 2025-04-09, 郑琳琳/祝晨宇, 同系列同作者) | Alpha 空间多尺度 Transformer = 本报告 §2.2 明确"参考...多尺度 Transformer 模型" 📖 p12。**已读关键证据**: ① 尺度来源 PINN 明确 20/40/80 日, 80 日为上采样基准 (📖 PINN p7-8 图6); DTLC_RL seq_len=60 故调整为 20/40/60 (见 SPEC.4.4)。② 特征: PINN Multi-Transformer 用 **14 个量价特征** (表1, 多一个 `bread` 市场宽度), DTLC_RL Alpha 取其前 13 个**去 bread** (表3)。③ 训练设定 DTLC_RL 完全沿用 PINN: 5 天采样 / 标签 20 日 / 时序标准化(除最后时间步) / 截面 zscore / lr=1e-4 / 损失 1-IC / 一年更新月频 📖 PINN p7。④ **transformer 微观超参 PINN 同样未披露** (仅标准 Transformer 结构图), 层数/d_model/head 仍属 `[假设]` + 借鉴 [[xlstm_factorvae_multifreq]]。⑤ PINN Multi-Transformer 锚点 IC 10.95% (全A 2019-01~2025-02) vs DTLC_RL Alpha_Transformer IC 11.37% (差异因 13 vs 14 特征 + 区间) | SPEC.3.3 / SPEC.4 (ALPHA_TRANSFORMER) | **已读** (2026-06-29 入库 + 精读 §2 多尺度 Transformer) |
  | manual_20260629_3d0f85 | 《识时通变: 宏微同频成长价值风格轮动策略》(风格择时系列二, 西南证券, 2025-01-10, 郑琳琳/王天业, 同作者) | **RL state `market_env_t` 市场状态刻画证据来源** (DTLC_RL §3 仅称"当前市场环境特征"无字段定义; 用户决策 2026-06-29 检索此关联报告补证据)。**已读关键证据**: 同作者团队用"宏微同频"刻画市场状态 — ① 国内流动性: 隔夜 Shibor (5日均值的过去3年历史分位, 前1/4分位=宽松→成长) 📖 §2.1.1; ② 海外流动性: 美债收益率1月 (10日均值的过去1年历史分位, 前40%分位=宽松) 📖 §2.1.2; ③ 相对市净率动量: 国证成长/价值成分股流通市值加权 PB 之差, 5日 vs 240日均线 📖 §2.2.1; ④ 相对扩散指数: 成长/价值扩散指数比, 15日 vs 60日均线 📖 §2.2.2; ⑤ 宏微同频信号 = 4信号算术平均 📖 §3。结合 [[PINN]] §4.1 宏观状态方程 (M2货币增速+缺口 + 10年国债利率缺口) → **market_env_t 采用方案B 9维** (用户决策 2026-06-29, 见 SPEC.4 RL state + SPEC.3.6) | SPEC.3.6 / SPEC.4 (DTLC_RL state) / SPEC.5 | **已读** (2026-06-29 入库 + 精读 §2-3 择时信号) |

- **关键章节摘录** (主报告):
  - 第1页 (摘要 + §1 图1 DTLC_RL 网络结构): 模型四部分 — ① 多层次因子解耦与表征学习 (β/α/θ 三正交潜在空间, 各配专门编码器 TCN/Transformer/门控残差MLP); ② 对比学习增强表征稳健性 (收益率相似正负样本对 + InfoNCE); ③ 正交约束保障因子独立性 (正交化损失强制三空间统计独立); ④ 强化学习驱动空间融合 (DRL 智能体作融合控制器, PPO 输出随时间/市场状态自适应的空间融合权重) 📖 p1
  - 第10页 (§2 通用模型设定): "训练数据及数据处理: 所有个股过去 10 年内的时序特征, 做 5 天采样, 预测标签为未来一个月 (20 个交易日) 的累计收益率"; "训练集验证集比例 80%:20%"; "时序尺度选择: 时序特征长度 60 天, 基本面特征仅包含截面特征" 📖 p10
  - 第11页 (§2 通用模型设定续): "数据处理: 时序特征需时序标准化 (与最后一个时间步比值)、截面标准化 (均值标准差), 基本面特征仅作截面去极值及 zscore 标准化"; "模型训练及调仓频次: 一年更新, 月频调仓"; "模型超参数: batch=截面个股数, lr=1e-4, 损失函数 1-IC" 📖 p11
  - 第11页 (表1 Beta 空间 5 量价时序特征 + §2.1 TCN 编码器): **表1 含完整"特征计算方法"列 (v0.3.0 补转录, 此前仅抄助记符是 r1 全线 IC 偏低根因)**: ① beta_mkt=个股60日收益率与市场收益率(中证全指)**相关系数**; ② beta_vol=个股滚动20日波动率**/市场滚动20日波动率**(中证全指); ③ beta_liq=个股滚动60日换手率变化与市场滚动60日换手率的**相关系数**; ④ beta_size=个股截面流通市值**分位数**; ⑤ beta_sent=个股收益率与市场滚动20日波动率的**相关系数**, 窗口计算长度60。"两个 TCN 块依次处理时序信息: 第一个 TCN 块膨胀率 1 捕捉短期市场趋势, 第二个膨胀率 2 捕捉中期; 每个 TCN 块包含两层卷积, 配批归一化和激活函数, 残差连接; 全局平均池化压缩时间维度, 输出 32 向量" 📖 p11 (★ 表1 标题写"6 个特征"但仅列 5 个 — 原文不一致, 见 §4.4 歧义消融)
  - 第12页 (表2 Beta_TCN 回测): IC 0.0969***, ICIR 3.73, Top10% 年化 27.73%, 年化波动 27.19%, IR 1.02, maxdd 45.80%, 单边月均换手 0.79X (2019-01 ~ 2025-11, 截至 2025-11-28) 📖 p12
  - 第12-13页 (表3 Alpha 空间 13 量价时序特征 + 图14 多尺度 Transformer): **表3 含完整"特征计算方法"列 (v0.3.5 二次 PDF 视觉复核修正 pvo)**: ① pvo=T收盘价减去收盘价的5日指数移动平均值后, 除以成交量20日移动平均; ② sse=过去20日最高收盘价减最低收盘价, 除以成交量20日移动平均; ③ liq=|T成交量-昨日成交量|除以过去20日成交量标准差; ④ skew=日收益率过去20日三阶标准化矩; ⑤ gap=(T开盘价-昨日收盘价)/T-1收盘价; ⑥ vts=过去10日日收益率标准差/过去30日日收益率标准差; ⑦ vcll=T成交量/过去20日成交量移动平均; ⑧ rvr=T收益率/过去20日日收益率标准差; ⑨ csl=(T收盘价-60日收盘均线)/60日收盘均线; ⑩ rev=过去20日内当日收益率与昨日收益率的相关系数; ⑪ vclb=过去5日日收益率标准差/过去20日日收益率标准差; ⑫ kurtosis=日收益率过去20日四阶标准化矩; ⑬ lip=连三日流动性冲击系数(liq)加权求和。"区分三个尺度: 20 日、40 日以及 60 日 (正文), 图14 标 20/40/80 日; 各尺度 Transformer 编码, 以 60 长度为基准线性时间序列上采样, 可学习参数门控融合层加权求和, 全连接输出收益率预测" 📖 p12-13 (★ 尺度 20/40/60 vs 20/40/80 矛盾, 见 §4.4)
  - 第14页 (表4 Alpha_Transformer 回测): IC 0.1137***, ICIR 4.19, Top10% 年化 32.66%, 波动 23.04%, IR 1.42, maxdd 27.59%, 换手 0.83X 📖 p14
  - 第15-16页 (表6 Theta 空间 8 基本面截面特征 + §2.3 + 图18 门控残差 MLP): pe / pb / roemeantostd / dividendyield / roemom / epsyoy / operatingprofit / roic; (★原文表6助记符为 `roemeantostd` 即 mean-to-std [align C组M3]) "输入投影层 8 维→32 维隐空间; Gated Residual Blocks (主路径学习特征变换 + 门控路径动态调制特征重要性 + 残差连接); 输出层 Linear+Tanh, 输出 32 维" 📖 p15-16
  - 第16页 (表7 Theta_ResMLP 回测): IC 0.0485***, ICIR 1.87, Top10% 年化 23.88%, 波动 23.96%, IR 0.99, maxdd 37.41%, 换手 0.41X 📖 p16
  - 第8页 (§1.4 对比学习 + InfoNCE): `L_InfoNCE = -E[log(exp(f(x)ᵀf(x⁺)/τ) / (exp(f(x)ᵀf(x⁺)/τ) + Σexp(f(x)ᵀf(xᵢ⁻)/τ)))]`; sim(u,v)=uᵀv/(|u||v|) 余弦相似度; "温度 τ 通常设置为 0.07 或 0.1" 📖 p8
  - 第18页 (§2.4 + 图20 DTLC_Linear + 对比学习/正交约束设置): "正样本: 未来 20 日收益率相关系数大于 80% 设为正样本; 负样本: 未来 20 日收益率相关系数小于 0% 设为负样本"; "对比学习损失函数: InfoNCE"; "正交约束损失: 三空间输出编码信息的协方差矩阵非对角线元素平方和"; DTLC_Linear 多任务损失 = IC 最大化 + 对比学习 + 正交约束 📖 p18
  - 第18页 (表8 DTLC 非强化融合): DTLC_Linear IC 0.1239***, ICIR 4.25, 年化 32.95%, 波动 24.39%, IR 1.35, maxdd 35.94%, 换手 0.76; DTLC_Equal IC 0.1202***, ICIR 4.06, 年化 32.46%, 波动 25.29%, IR 1.28, maxdd 40.65%, 换手 0.71 📖 p18-19
  - 第20-21页 (§3 + 图25 PPO 强化学习空间融合 6 步): Step1 三子空间编码 + 市场环境特征 → 综合状态 s_t → Actor (三层 FC + Softmax) → 三维空间权重 a_t; Step2 Critic 评估 V(s_t); Step3 三空间原始编码按权重加权求和 → 融合特征 → 预测头 → ŷ_t; Step4 奖励 `r_t = R_t^IC(ŷ_t,y_t) + λ_s·R_t^stable + λ_d·R_t^div` (R^IC 预测与实际收益相关系数, R^stable 惩罚权重突变, R^div 鼓励权重分散); Step5 经验回放存 (s_t, a_t, r_t, s_{t+1}, logπ(a_t|s_t), V(s_t)); Step6 PPO 更新 (GAE 优势 + 新旧概率比 + 裁剪损失 L^CLIP + 价值损失 L^VF=MSE(V,V_target)) 📖 p20-21
  - 第22页 (表10 DTLC_RL 回测): IC 0.1250***, ICIR 4.38, Top10% 年化 34.77%, 波动 25.41%, IR 1.37, maxdd 40.65%, 换手 0.71X 📖 p22
  - 第23页 (表11 DTLC_RL 多头分年度超额, vs 万得全A): 2019 6.29% / 2020 17.32% / 2021 40.85% / 2022 31.04% / 2023 23.80% / 2024 3.23% / 2025 23.64% 📖 p23
  - 第13-16页 (各空间与 Barra 因子相关性, 中间锚点): beta_TCN 与 Barra-beta 10.99% / 流动性 -9.86% / 残差波动率 -13.80% 📖 p12; Alpha_Transformer 与流动性 -22.78% / 残差波动率 -19.01% / beta_TCN 50.56% 📖 p14; Theta_ResMLP 与 BTOP 32.42% / 与 beta_TCN 5.37% / 与 Alpha 7.73% 📖 p16-17
  - 第9-10页 (§1.5 PPO 算法基础): 目标函数 J(θ)=E[Σγᵗrₜ]; r_t(θ)=π_θ(aₜ|sₜ)/π_θold(aₜ|sₜ); L^CLIP=E[min(rₜÂₜ, clip(rₜ,1-ε,1+ε)Âₜ)]; GAE A^GAE(γ,λ); δₜ=rₜ+γV(s_{t+1})-V(sₜ) 📖 p9-10

- **指增策略锚点 (★ 属 strategy 层, 不在本因子复现范围)**: 沪深300 指增年化超额 13.72%, 个股权重偏离≤1%, 行业偏离≤3%, 成分股权重≥80%, 单边千分之二, 月频调仓当日 wvap 成交 📖 p24; 中证1000 指增年化超额 20.37% 📖 p1。**本因子复现聚焦全 A 选股的 DTLC 因子 score + RankIC/分层锚点; 指增策略后续走 strategy 模块, 回测口径按平台 P13 (T+1 close / 千1.5), 不沿用研报 wvap/千2。**

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 2 经济逻辑

**核心范式**: 个股收益由 ① 市场系统性风险 (β 空间) ② 个股特异 alpha 信号 (α 空间) ③ 个股基本面安全边际 (θ 空间) 三类驱动力解耦构成。传统多因子/端到端深度模型把三者混在单一表征里, 导致风格切换时不稳定、极端行情下因子融合失效 📖 p1。

**市场低效来源**:
1. **解耦表征 + 正交约束**: 三个专门编码器 (TCN 抓时序市场风险 / Transformer 抓多尺度量价 alpha / 门控残差 MLP 抓基本面) 各自从对应数据模态提取最有效特征, 正交约束 (协方差非对角平方和) 强制三空间统计独立, 缓解多重共线性, 增强经济含义可解释性 📖 p1 §正交约束。
2. **对比学习增强稳健性**: 以未来收益率相似度构建正负样本对 (相关>80% 正 / <0% 负), InfoNCE 驱动编码器拉近同类、推远异类, 提升截面区分能力与面对未知样本的泛化鲁棒性, 避免过拟合数据噪声 📖 p8 / p18。
3. **强化学习自适应融合**: 区别于固定权重或简单可学习线性层, DRL 智能体 (PPO) 以三空间表征 + 市场环境状态为输入, 输出随时间与市场状态自适应变化的空间融合权重, 在极端行情下动态调整三空间贡献 📖 p1 §强化学习 / p20。

**为何持续**:
1. 多空间解耦 + 正交约束使各空间信息冗余度低、互补性强 (子空间间相关性: Alpha-Beta 50.56% 中等, Theta 与 Beta/Alpha 仅 5.37%/7.73% 低), 融合信息增量大 📖 p14 / p16-17。
2. 对比学习 + 正交损失提升表征泛化, 衰减相对单一端到端模型更缓。
3. PPO 动态融合针对市场状态自适应调整空间权重, 长期看融合因子优于单一子空间 (📖 表10 vs 表2/4/7)。(★ v0.3.0 修正: 原引 2024 年超额 3.23% 作正面例证不当 — 📖 p23 原文将 2024 定性为"超额表现较差"年份, 且同期 DTLC_Linear 超额 5.46% 高于 RL; 该年份属"何时失效"② 的失效案例, 不作韧性证据 [r1 align A组 F2])。

**何时失效**:
1. 市场结构突变 (注册制 / 涨跌幅放宽 / T+0), 历史量价 + 基本面模式断裂, 三空间编码器同时失准。
2. 极端单边行情 (2024-01~02 / 2025-08 超额回撤), PPO 融合权重无对应训练样本, 自适应失灵 📖 p22-23。
3. 大量同质化机器学习选股策略竞争, alpha 衰减加速。
4. 基本面财务数据滞后/缺失 (θ 空间), 小盘股/次新股编码失真。

[历史经验] 同平台 NN 因子族 [[abcm_alpha_beta_comining]] / [[rnn_multifreq_factor]] 在 2023 后 RankIC 有衰减趋势 — DTLC_RL 因引入对比学习 + RL 动态融合, 理论上衰减稍缓, 但仍受市场环境制约。深度学习复现的最大风险是**数据泄露** (标签未来信息、训练/推理日期边界、cache 跨年污染), 见 SPEC.9。

---

## 3 参数词汇表

### 3.1 通用训练设置 (三空间共享, 📖 p10-11)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `train_history_years` | 训练使用的历史时序长度 | 年 | `10` | `>0` | 📖 p10 (★ PINN 依赖报告用 8 年, DTLC_RL 主报告 p10 有意扩展为 10 年 [align D组]) |
| `sample_stride` | 样本采样步长 (5 天采样) | 交易日 | `5` | `>0` | 📖 p10 |
| `label_horizon` | 预测标签: 未来累计收益窗口 | 交易日 | `20` | `>0` | 📖 p10 (未来一个月) |
| `seq_len` | 时序特征序列长度 | 交易日 | `60` | `>0` | 📖 p10 |
| `train_val_split` | 训练:验证 比例 | — | `0.8:0.2` | `(0,1)` | 📖 p10 |
| `learning_rate` | 学习率 | — | `1e-4` | `>0` | 📖 p11 |
| `batch_mode` | batch 规模 = 当日截面个股数 | — | `cross_section` | — | 📖 p11 |
| `loss_main` | 主损失函数 | — | `1 - IC` | — | 📖 p11 |
| `model_refresh` | 模型更新频次 | — | `年度滚动` | — | 📖 p11 |
| `ensemble_seed` | 多 seed 融合成员 RNG (v0.3.2) | — | `AQH_DTLC_SEED=n → 42+n+serving_year×100; 未设=legacy 固定 0` | `n≥0` | [假设][借鉴 华源多seed融合经验, 用户决策 2026-07-02]; 分年 walk-forward 逐年错开; round 隔离 r2_s<n> |
| `rebalance_freq` | 调仓频次 | — | `月频` | — | 📖 p11 |
| `ts_norm` | 时序标准化 (与最后一个时间步比值) | — | `last_step_ratio` | — | 📖 p11 |
| `cs_norm` | 截面标准化 (均值标准差 zscore) | — | `zscore` | — | 📖 p11 |
| `fund_norm` | 基本面特征处理 (仅截面去极值 + zscore) | — | `winsorize+zscore` | — | 📖 p11 |

### 3.2 Beta 空间 TCN 编码器 (📖 p11)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `beta_n_features` | Beta 空间输入特征数 | 个 | `5` | — | 📖 表1 (标题写6, 实列5; §4.4 歧义) |
| `beta_tcn_blocks` | TCN 块数 | 个 | `2` | — | 📖 p11 |
| `beta_tcn_dilations` | 各 TCN 块膨胀率 | — | `[1, 2]` | — | 📖 p11 |
| `beta_tcn_layers_per_block` | 每块卷积层数 | 层 | `2` | — | 📖 p11 |
| `beta_output_dim` | Beta 空间编码输出维度 | 维 | `32` | — | 📖 p11 |
| `beta_kernel_size` | 因果卷积核大小 | — | `3` | `>1` | [假设] 原文未给, TCN 常用值 |
| `beta_channels` | TCN 隐藏通道数 | — | `32` | `>0` | [假设] 原文未给 |
| `beta_tcn_norm` | TCN 块内归一化类型 | — | `BatchNorm` | — | 📖 p11 (原文"批归一化"; ≠ Theta GRN 用 LayerNorm) [align B组M1] |

### 3.3 Alpha 空间多尺度 Transformer 编码器 (📖 p12-13)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `alpha_n_features` | Alpha 空间输入特征数 | 个 | `13` | — | 📖 表3 (= PINN 表1 14 特征去 `bread` 市场宽度) |
| `alpha_scales` | 多尺度窗口 | 交易日 | `[20, 40, 60]` | — | 📖 p13 正文; PINN 原版 20/40/80 (📖 PINN p7), DTLC_RL 因 seq_len=60 调整最大尺度 80→60 (§4.4) |
| `alpha_upsample_base` | 上采样基准长度 | 交易日 | `60` | — | 📖 p13 正文 (PINN 用 80 基准; DTLC 用 60 与 seq_len 一致) |
| `alpha_fusion` | 尺度融合方式 | — | `可学习门控加权和` | — | 📖 p13 / PINN 图6 门控融合层 |
| `alpha_output_dim` | Alpha 空间编码输出维度 | 维 | `32` | — | [假设] 与 Beta/Theta 对齐 32 |
| `alpha_d_model` | Transformer 隐藏维度 | — | `64` | `>0` | [假设] PINN 已读但未披露超参 (仅标准 Transformer 结构), 借鉴 [[xlstm_factorvae_multifreq]] |
| `alpha_n_heads` | 注意力头数 | — | `4` | `>0` | [假设] PINN 未披露 |
| `alpha_n_layers` | Transformer 层数 (每尺度) | — | `2` | `>0` | [假设] PINN 未披露 |
| `alpha_pos_encoding` | Transformer 位置编码 | — | `sinusoidal` | — | 📖 §1.2 图4/正文: 输入嵌入后加入位置编码以保留时序信息 |

> **v0.3.8 Alpha PINN80 消融开关**: 默认仍为上表 DTLC60/13 特征主口径。若 `rounds/r2` Alpha 锚点对齐 `RankIC < 0.110`, 按 §4.4 已声明触发 `AQH_DTLC_ALPHA_MODE=pinn80` 诊断运行: `alpha_seq_len=80`, `alpha_scales=[20,40,80]`, `alpha_upsample_base=80`, `alpha_include_bread=true`。该模式用于验证 DTLC Alpha 表4是否实质继承 PINN 表2的 80日/14特征口径; `bread` 为全市场同日常数, 仅做时序比值归一化并跳过截面去均值, 否则会被截面 zscore 抹为 0。checkpoint 以 `ckpt_version=8 + alpha_config_tag` 与默认/旧诊断 ckpt 隔离, 未经 align 通过不得作为 standard 默认口径。

### 3.4 Theta 空间门控残差 MLP 编码器 (📖 p15-16)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `theta_n_features` | Theta 空间输入特征数 | 个 | `8` | — | 📖 表6 |
| `theta_input_proj_dim` | 输入投影维度 | 维 | `32` | — | 📖 p16 (8→32) |
| `theta_grn_blocks` | Gated Residual Block 数 | 个 | `2` | `>0` | [假设] 原文未给 |
| `theta_output_dim` | Theta 空间编码输出维度 | 维 | `32` | — | 📖 p16 |
| `theta_output_act` | 输出层激活 | — | `Tanh` | — | 📖 p16 (Linear+Tanh) |

### 3.5 对比学习 + 正交约束 (📖 p8 / p18)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `contrast_pos_thresh` | 正样本: 未来20日收益相关系数阈值 | — | `>0.80` | `(0,1)` | 📖 p18 |
| `contrast_neg_thresh` | 负样本: 未来20日收益相关系数阈值 | — | `<0.00` | — | 📖 p18 |
| `infonce_tau` | InfoNCE 温度参数 | — | `0.1` | `>0` | 📖 p8 (0.07 或 0.1, 默认 0.1) |
| `lambda_contrast` | 对比学习损失权重 | — | `1.0` | `≥0` | [假设] 原文未给具体权重 |
| `lambda_orth` | 正交约束损失权重 | — | `1.0` | `≥0` | [假设=1.0, 类比 📖 rnn_multifreq_factor(系列91 p12 表4) 正交惩罚消融 λ=1 最优; 但该报告为 K 元同类因子去相关、本报告为 3 异质空间协方差, 结构不同不可直接等同 — 已检索认定不可透传为强证据, r2 后可补 1.0 vs 0.1/10 敏感性 [r1 align D组]] |

### 3.6 PPO 强化学习融合 (📖 p9-10 / p20-21)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `ppo_actor_layers` | Actor 网络全连接层数 | 层 | `3` | — | 📖 p21 (三层 FC + Softmax) |
| `ppo_action_dim` | 动作维度 (三空间权重) | 维 | `3` | — | 📖 p21 |
| `ppo_clip_eps` | PPO 裁剪 ε | — | `0.2` | `>0` | [假设] 原文未给, PPO 常用值 |
| `ppo_gamma` | 折扣因子 γ | — | `0.99` | `(0,1)` | [假设] 原文未给 |
| `ppo_gae_lambda` | GAE λ | — | `0.95` | `(0,1)` | [假设] 原文未给 |
| `reward_lambda_stable` | 稳定性奖励权重 λ_s (惩罚权重突变) | — | `[假设]` | `≥0` | [假设] 原文未给 📖 p21 |
| `reward_lambda_div` | 多样性奖励权重 λ_d (鼓励权重分散) | — | `[假设]` | `≥0` | [假设] 原文未给 📖 p21 |
| `rl_max_epochs` | RL rollout on-policy 迭代上限 | 轮 | `200` | `>0` | [假设][借鉴 rnn_multifreq_factor 工程上限惯例 — 同为"early-stop 决定实际轮数, 200 仅防死循环上限, 非消融参数"; 原文未给迭代轮数 [r1 align D组透传]] |
| `rl_patience` | early-stop 耐心 (val_ic 连续 N 轮不升则停) | 轮 | `20` | `>0` | [借鉴 rnn_multifreq_factor 训练框架惯例 (📖 系列91 p9 表1 "迭代20步内验证集RankIC不再提升则停止"); 监督学习惯例迁移至 PPO 场景, 非强消融证据 [r1 align D组透传]] |

> **训练实现 (2026-07-04, v0.3.5)**: ① **early-stop** — 逐 serving_year 训练取 val_ic (最近 20 个验证截面 RankIC 均值) 最优 epoch 的 state, 连续 `rl_patience` 轮不升则早停 (曾误设 20 轮固定上限致欠训练: 实测 y=2020 epoch20 best_ic=0.0705 vs epoch100 best_ic=0.0930)。② **冻结 encoder 预计算** — 三 encoder warm start 后冻结 (SPEC §4.1 ⑦ "可复用/冻结"), 各训练日 E_β/E_α/E_θ 恒定, 训练前一次性预计算, rollout/PPO/val 每 epoch 仅跑 actor_critic + 预测头 (与逐 epoch 重跑 encoder 数值一致, 已 smoke parity 验证差=0; 使 200 轮 early-stop 可行)。③ **PPO 动作一致性** — 每个月度截面先把 `[E_β,E_α,E_θ,market_env]` 聚合成全市场状态, Actor 输出 Dirichlet policy 的三维空间权重动作 [假设]; 同一个动作同时用于融合预测、reward、logπ、GAE/ratio, 不再使用逐股权重预测 + 截面均值权重记账的混合口径。④ **epoch 级断点缓存** (v0.2.1) — 每 epoch 原子落 `checkpoints/dtlc_rl/year_<Y>.epoch_cache.pt` {model/opt/best_state/patience/RNG 状态}, 临时中断后从下一 epoch无缝中继 (RNG 恢复保证与不中断的单次训练轨迹一致); 年度 ckpt 落盘后自动清理 [工程优化, 不改训练语义]。

---

## 4 因子定义

### 4.1 数学公式

**整体**: DTLC_RL(stock, T) = 加权融合(w_β·E_β + w_α·E_α + w_θ·E_θ) → 预测头 → 截面收益预测 ŷ_T; 其中 (w_β, w_α, w_θ) = Softmax(Actor(s_T)), s_T = [E_β; E_α; E_θ; market_env_T]。score = ŷ_T (高分预期高收益)。

**⓪ 输入特征计算公式 (v0.3.0, 📖 表1 p11 / 表3 p13 "特征计算方法"列逐项转录)**:

Beta 5 特征 (市场基准 = 中证全指 000985; ret = 日对数收益):

| # | 助记符 | 原文计算方法 (📖 表1 p11) | 实现公式 |
|---|---|---|---|
| 1 | beta_mkt | 个股60日收益率与市场收益率(中证全指)相关系数 | rolling60 corr(ret_i, ret_mkt), min_periods=20 [假设] |
| 2 | beta_vol | 个股滚动20日波动率/市场滚动20日波动率(中证全指) | std20(ret_i)/std20(ret_mkt) |
| 3 | beta_liq | 个股滚动60日换手率变化与市场滚动60日换手率的相关系数 | rolling60 corr(Δturnover_i, turnover_mkt) [消歧: "变化"施加于个股侧, 市场侧为换手率水平] |
| 4 | beta_size | 个股截面流通市值分位数 | circ_mv.rank(axis=截面, pct=True) |
| 5 | beta_sent | 个股收益率与市场滚动20日波动率的相关系数, 窗口60 | rolling60 corr(ret_i, std20(ret_mkt)) |

Alpha 13 特征 (价格用复权价; volume 原始成交量):

| # | 助记符 | 原文计算方法 (📖 表3 p13) | 实现公式 |
|---|---|---|---|
| 1 | pvo | T收盘价减去收盘价的5日指数移动平均值后, 除以成交量20日移动平均 | (close_T - EMA5(close)_T, adjust=False [假设])/MA20(volume) |
| 2 | sse | 过去20日最高收盘价减最低收盘价, 除以成交量20日移动平均 | (max20(close)-min20(close))/MA20(volume) |
| 3 | liq | \|T成交量-昨日成交量\|/过去20日成交量标准差 | \|Δvolume\|/std20(volume) |
| 4 | skew | 日收益率过去20日三阶标准化矩 | rolling20(ret).skew() |
| 5 | gap | (T开盘价-昨日收盘价)/T-1收盘价 | (open_T-close_{T-1})/close_{T-1} (复权价, v0.3.0 修正) |
| 6 | vts | 过去10日日收益率标准差/过去30日日收益率标准差 | std10(ret)/std30(ret) |
| 7 | vcll | T成交量/过去20日成交量移动平均 | volume/MA20(volume) |
| 8 | rvr | T收益率/过去20日日收益率标准差 | ret_T/std20(ret) |
| 9 | csl | (T收盘价-60日收盘均线)/60日收盘均线 | close/MA60(close)-1 |
| 10 | rev | 过去20日内当日收益率与昨日收益率的相关系数 | rolling20 corr(ret_t, ret_{t-1}), min_periods=10 [假设] |
| 11 | vclb | 过去5日日收益率标准差/过去20日日收益率标准差 | std5(ret)/std20(ret) |
| 12 | kurtosis | 日收益率过去20日四阶标准化矩 | rolling20(ret).kurt() |
| 13 | lip | 连三日流动性冲击系数加权求和 | liq_T+liq_{T-1}+liq_{T-2} [假设: 等权, 原文未给权重] |

Theta 8 特征: 与 📖 表6 p16 一致 (r1 align 审计 8/8 无偏差), 定义不变, 见 §4.4/§5。

**① Beta 空间编码 (TCN)** 📖 p11 / §1.1 p3:
```
X_β ∈ R^{N × 60 × 5}  (N 个股, 60 交易日, 5 市场特征)
→ 线性投影层映射统一维度
→ TCN block1 (因果卷积, dilation=1, 2 层, BatchNorm, ReLU, 残差)   # 短期市场趋势
→ TCN block2 (因果卷积, dilation=2, 2 层, BatchNorm, ReLU, 残差)   # 中期市场趋势
   每块: Block(X) = Activation(X + F(X))   # ★ v0.3.0: 残差求和后再激活 (📖 §1.1 p3 公式)
→ 全局平均池化 (压缩时间维)
→ 输出投影 → E_β ∈ R^{N × 32}
```

**② Alpha 空间编码 (多尺度 Transformer)** 📖 p13:
```
X_α ∈ R^{N × 60 × 13}  (N 个股, 60 交易日, 13 量价特征)
对每个尺度 s ∈ {20, 40, 60}:
  X_α^s = 截取到尺度 s 的子序列 → 线性投影 + sinusoidal 位置编码 → Transformer 编码 → Z_s
以 60 长度为基准对 Z_s 做线性时间序列上采样 → Z_s'
门控融合层 (可学习参数): E_α = Σ_s g_s ⊙ Z_s'  (g_s 门控权重)
→ 全连接 → E_α ∈ R^{N × 32}
```

**③ Theta 空间编码 (门控残差 MLP / GRN)** 📖 p16:
```
X_θ ∈ R^{N × 8}  (N 个股, 8 基本面截面特征, 无时序维)
→ 输入投影层 (8 → 32)
→ Gated Residual Blocks (×2):
    主路径: x̃ = W1·x + b1; s = ELU(W2·x̃ + b2)   # ★ v0.3.0: 首层无激活 (📖 §1.3 p6-7 公式; v0.2.x 伪代码误多加 ELU)
    门控路径: g = σ(Wg·x + bg)
    残差: x' = LayerNorm(s ⊙ g + x)
→ 输出层 Linear + Tanh → E_θ ∈ R^{N × 32}
```

**④ 对比学习 (InfoNCE)** 📖 p8 / p18:
```
正样本对: corr(ret_future_20d_i, ret_future_20d_j) > 0.80
负样本对: corr(ret_future_20d_i, ret_future_20d_j) < 0.00
sim(u,v) = uᵀv / (|u|·|v|)
L_InfoNCE = -E[ log( exp(sim(f(x),f(x⁺))/τ) / (exp(sim(f(x),f(x⁺))/τ) + Σ_{i=1..N⁻} exp(sim(f(x),f(xᵢ⁻))/τ)) ) ]
τ = 0.1
(★ Σ 仅对负样本 N⁻ 个求和 (batch 内 corr<0% 样本), 不含锚点/正样本 — 📖 原文 p8 Σ 上标 N-1; 实现勿把全 batch 当负样本 [align B组M3]
 ★ 对比学习施加层级: **各子空间内分别施加** InfoNCE (用户决策 2026-06-29 选 (a); 契合正交约束"三空间独立表征"设计 — Beta/Alpha/Theta 各空间内部各自拉近收益相似样本/推远异类)
 ★ 正负样本基于未来20日收益 — 仅训练集可用, 见 SPEC.9)
```

**⑤ 正交约束** 📖 p18:
```
设 E = [E_β, E_α, E_θ] 各空间编码; C = Cov(E) 协方差矩阵
L_orth = Σ_{i≠j} C_{ij}²   (非对角元素平方和)
```

**⑥ DTLC_Linear 监督融合** 📖 p18:
```
concat = [E_β; E_α; E_θ] → 线性层 → Softmax → 三维动态权重 (w_β, w_α, w_θ)
fused = w_β·E_β + w_α·E_α + w_θ·E_θ → 预测头 → ŷ
总损失 = L_main(1-IC) + λ_contrast·L_InfoNCE + λ_orth·L_orth
```

**⑦ DTLC_RL 强化学习融合 (PPO)** 📖 p20-21:
```
逐股编码先形成全市场状态: s_t = mean_i([E_β,i; E_α,i; E_θ,i; market_env_t])
Actor: Dirichlet policy π(a_t|s_t) [假设], a_t=(w_β,w_α,w_θ), Σw=1
Critic: V(s_t)
fused_i = w_β·E_β,i + w_α·E_α,i + w_θ·E_θ,i → 预测头 → ŷ_t,i
奖励 r_t = R^IC(ŷ_t, y_t) + λ_s·R^stable + λ_d·R^div
  R^IC: corr(ŷ_t, y_t);  R^stable: -|a_t - a_{t-1}|;  R^div: 权重熵/分散度
经验回放 → GAE Â_t → r(θ)=π_θ/π_θold → L^CLIP=E[min(r·Â, clip(r,1-ε,1+ε)·Â)]
价值损失 L^VF = MSE(V(s_t), V_target);  反传更新 Actor + Critic
```

### 4.2 伪代码 (calc 推理层, 每个 Factor 类独立)

```python
def calc(self, data, *, data_meta=None):
    # data: dict[field -> DataFrame(index=date, columns=symbol)]; 已按 Dependency.window 切片, PIT 安全
    # 1. 构建当前截面 T 的 panel 输入 (60 日时序 + 截面基本面)
    panel_ts = build_ts_panel(data, seq_len=60)        # [N, 60, n_feat]  (Beta/Alpha)
    panel_cs = build_cs_panel(data)                     # [N, 8]          (Theta)
    # 2. 时序标准化(与最后时间步比值) + 截面标准化(zscore); 基本面截面 winsorize+zscore
    panel_ts = ts_norm(panel_ts); panel_ts = cs_norm(panel_ts)
    panel_cs = winsorize_zscore(panel_cs)
    # 3. 加载本 Factor 对应的 checkpoint (serving_period 受 PIT 约束)
    model = load_checkpoint(self.factor_code, serving_date=T)   # eval() 关 dropout
    # 4. 前向推理输出截面 score
    score_T = model.infer(panel_ts, panel_cs)           # pd.Series(index=symbol)
    return score_T   # 高分=高预期收益
```

### 4.3 时间对齐

- **T 时刻可见数据**: 量价 ann_date ≤ T; 基本面 ann_date (公告日) ≤ T, MatrixAdapter `get_matrix(name, T)` 自动 PIT 切片 (ann_date≤T + groupby biz_date.last) 📖 双 index 架构。
- **时序窗口**: 60 交易日回看, 全部 ≤ T。
- **标签 (训练用)**: ret_future_20d = close_adj.pct_change(20).shift(-20), **含未来信息, 仅训练集可见, 推理时不计算** (SPEC.9 P0)。
- **模型 serving**: 年度滚动训练, 模型 i 仅服务 `T ≥ serving_start_i` (cache 跨年污染防护)。
- **输出截面**: `pd.Series(index=symbol, value=score_T)`, frequency=M (月末信号)。

### 4.4 口径歧义消融 (research_replication 必填)

| 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|
| **Beta 空间特征数** | 表1标题"6个特征" + 正文"上述六个特征" vs 表体实列 5 个 | **5 个** (beta_mkt/vol/liq/size/sent) | 编码器输入维度 | 📖 表1 + p11正文 (★脆弱: 标题与正文均称"6", 表体仅列5; 取表体5。若 construct 后 Beta IC 显著低于 0.0969 锚点, 优先排查是否漏列第6特征 [align C组M1]) |
| **Alpha 空间特征数** | PINN 14 特征 vs DTLC 13 特征 | **13 个** (PINN 前 13 去 `bread`) | Alpha 编码输入维度 | 📖 表3 vs PINN 表1 (bread 市场宽度=上涨-下跌股数/总数, 属市场层指标, DTLC 归 Beta/不入 Alpha) |
| **Alpha PINN80 `bread` 标准化** | 普通时序特征截面 zscore vs 市场级同日常数保留 | **仅 PINN80/`alpha_include_bread=true` 时保留 `bread` 的时序比值归一化结果, 跳过截面去均值** | 14 特征诊断是否真正包含市场宽度 | PINN 表1 `bread` 为市场宽度 (上涨-下跌股数/总数), 同日复制到个股截面后无截面差异; 若执行普通 `cs_norm` 会严格变成 0, 与“加入市场宽度指标”语义不等价。默认 DTLC60/13 不含 `bread`, 不受影响 |
| **Alpha 多尺度窗口** | 正文"20/40/60日" vs 图14"20/40/80日" (源 PINN 20/40/80) | **[20, 40, 60]** | Transformer 编码尺度 | 📖 p13; ★依据 PINN 依赖报告 (manual_20260629_ef76c9): PINN 原版尺度 20/40/80 + 80日上采样基准, 但 DTLC_RL 明确 seq_len=60 (📖 p10), 80 日尺度会越界 → 正文 20/40/60 + 60基准是**有意适配 seq_len 的调整**, 自洽; 图14 的 80 系沿用 PINN 原图未改 (📖 PINN §2.1 p7-8 字面"20/40/80日"+80日上采样基准)。**量化消融触发**: 若 construct 后 Alpha IC < 0.110 (锚点 0.1137 下偏 ~2.4pp), 强制消融恢复 seq_len=80 + 尺度 20/40/80 重测 [align B组M2/C组M2] |
| **Alpha Transformer 位置编码** | 通用 Transformer 图4/正文有位置编码, 旧实现缺显式位置编码 | **sinusoidal positional encoding** | 时序顺序信息 | 📖 §1.2 图4/正文"加入位置编码以保留时序信息"; PyTorch `TransformerEncoderLayer` 不内置位置编码, 旧实现 input_proj→encoder→mean pool 会削弱顺序识别 |
| **特征计算用价** | 原始价 vs 前复权价 | **前复权价** [假设] | 除权日跳变假信号 | [假设] 原文未明; DL 因子惯例用复权避免除权噪声 |
| **alpha gap 特征** | v0.2.x 误转录为 open_T-close_T | **(open_T - close_{T-1})/close_{T-1}** (标准隔夜跳空) | 隔夜跳空定义 | 📖 表3 p13 原文"T开盘价减去昨日收盘价后, 再除以 T-1 收盘价" (v0.3.0 修正: v0.2.x 的转录与原文不符, r1 align B组发现 + 主进程 PDF 复核确认) |
| **beta_liq "变化"归属** | corr(Δ个股换手, 市场换手) vs corr(Δ个股换手, Δ市场换手) | **corr(Δ个股换手率, 市场换手率水平)** | beta_liq | 📖 表1 p11 原文"个股滚动60日换手率变化与市场滚动60日换手率的相关系数" — "变化"仅修饰个股侧 [消歧] |
| **pvo EMA 口径** | EMA 是否包含 T 当日、span/alpha 未披露 | `(close_T - EMA5(close)_T)/MA20(volume)`, EMA span=5, adjust=False | pvo | 📖 表3; v0.3.5 二次 PDF 视觉复核修正。`adjust=False` 为 [假设], 原文仅"5日指数移动平均" |
| **lip 加权权重** | 权重未披露 | 等权求和 (liq_T+liq_{T-1}+liq_{T-2}) | lip | [假设] 原文"连三日...加权求和"未给权重 |
| **PPO 动作粒度** | a_t 逐股 vs 全市场单一动作 vs 混合记账 | **全市场单一随机三维权重动作** [假设]: Actor 对截面聚合状态输出 Dirichlet policy [假设], 同一 action 用于融合预测、reward、logπ、GAE/ratio | DTLC_RL | v0.3.5 修复。📖 p20-21 Step5/6 要求 experience tuple 中 action 与 logπ/ratio 同一对象; 原文未披露动作分布族, 也未明确逐股/全市场动作粒度 |
| **时序标准化 fallback** | 末端≈0 时比值无定义 | 单一比值口径: 分母 \|last\| 下限 eps 保号 + 比值限幅 \|ratio\|≤100, 不再混入差值尺度 | Beta/Alpha 全部时序特征 | v0.3.4 修复。原文只写"与最后一个时间步比值" (📖 p10), 差值 fallback 会在同截面混入有量纲数据 |
| **量价时序特征截面去极值** | 原文仅对基本面明示"去极值+zscore" (📖 p10) | 时序特征只做纯 zscore; ±20σ 仅作数值溢出护栏, 非 winsorize | Beta/Alpha 输入 | v0.3.4 修复。去极值仅限基本面特征; 时序特征 ±3σ winsorize 会削弱 pvo/rvr/liq 等重尾判别性 |
| **市场基准 (Beta)** | 中证全指 vs 万得全A | **中证全指 (000985)** | beta_mkt/vol/liq/sent | 📖 表1 (明确"中证全指") |
| **多头超额评估基准** | 中证全指 vs 万得全A | **Wind 全A (881001.WI)** | 分层超额评估 | 📖 表11 p23 (逐年超额对万得全A); `.data/raw/wind/cn_eq_index_wanda/README.md` 权威确认 881001.WI=万得全A, 885001.WI=偏股混合基金指数 |
| **ROE均值比标准差窗口** | roemeantostd = mean(roe_3y)/std(roe_3y) | 过去三年单季度 roe 的 mean/std | Theta 特征 | 📖 表6 (过去三年单季度) |
| **市场环境特征 (RL state) market_env_t** | 原文未明确定义 (DTLC_RL §3 仅称"当前市场环境特征") | **方案B 9维 (用户决策 2026-06-29, 基于关联报告证据 — 见 §4.4.1)** | RL Actor/Critic 输入 | 📖 p21 + 依赖报告 [[识时通变]] §2-3 (宏微同频) + [[PINN]] §4.1 (宏观状态) |
| **正负样本对粒度** | 个股两两 corr vs batch 内采样 | batch 截面内基于未来20日收益相关采样 | InfoNCE 构建 | 📖 p18 |

### 4.4.1 market_env_t 市场环境特征定义 (RL state, 方案B 9维)

> DTLC_RL §3 对 market_env 零字段定义。用户决策 2026-06-29 采用**方案B (完整宏微同频, 9维)**, 基于同作者团队关联报告证据 — [[识时通变]] 宏微同频 §2-3 (流动性+风格) + [[PINN]] §4.1 宏观状态方程 (M2货币+10年国债)。标 **[基于关联报告证据]** (非主报告直接定义), align(full) 核对 DTLC_RL 锚点 IC 0.1250。所有指标窗口 ≤ T (SPEC.9 P0)。market_env_t 为**全市场单值时序** (非个股截面), 推理时所有个股共享同一 market_env_t 向量后与各自 [E_β;E_α;E_θ] 拼接。

| # | 维度 | 指标定义 | 证据来源 | 数据源 |
|---|---|---|---|---|
| 1 | 国内利率 | 10年国债到期收益率 (当日值 + 减250日滚动均值的缺口) | PINN §4.1 (r-r*) + 识时通变 | `ricequant_cn_macro_yield_1d_tenor` 10Y ✅已有 |
| 2 | 市场动量 | 中证全指 (000985) 近20日收益率 | RL state 常规 | `ricequant_cn_indx_quote_1d_close` ✅已有 |
| 3 | 市场风险 | 中证全指 近20日日收益率波动率 (rolling std) | RL state 常规 | 同上派生 ✅已有 |
| 4 | 市场活跃度 | 中证全指 近20日换手率均值 | RL state 常规 | ✅ `ricequant_cn_indx_turnover_1d_rate` (000985, beta_liq 共用) |
| 5 | 大小盘 | 中证1000 (000852) − 沪深300 (000300) 近20日收益差 | RL state 风格 | 指数行情 ✅已有 |
| 6 | 风格动量 | 相对市净率动量 = 全指成长(000990)/价值(000991) PB 之差, 5日 vs 240日均线 (★原 SPEC 国证成长/价值 ricequant 无 PB, 穷尽检查 wind/gild/申万均无指数估值, 用全指替代; 用户决策 2026-06-29) | 识时通变 §2.2.1 | ✅ `ricequant_cn_indx_valuation_1d_pb` (000990/000991/000985) |
| 7 | 货币缺口 | M2 同比增速 − HP滤波趋势 (lnM−lnM* 近似) | PINN §4.1 (M2) | ✅ `ricequant_cn_macro_money_supply_1d_indicator` (m2_growth_yoy, 月频 info_date PIT) |
| 8 | 国内流动性 | Shibor隔夜 5日均值的过去3年历史分位 | 识时通变 §2.1.1 | ✅ `ricequant_cn_macro_shibor_1d_tenor` (ON列; ★ricequant `get_interbank_offered_rate` 已有, 无需 ifind) |
| 9 | 海外流动性 | 美债收益率(1月) 10日均值的过去1年历史分位 | 识时通变 §2.1.2 | ⏳ **[待补]** ifind 需 Chrome 登录 iFinD; 用户决策 2026-06-29 **8维先跑通, 美债待补** (RL state 少1维不阻塞 construct, 美债到位后增量重训) |

> **标准化**: 分位类指标 (8/9) 已天然 [0,1]; 其余维度按历史滚动 zscore 归一化后入 RL state。**PIT**: M2 用 info_date (发布日) ≤ T; 宏观日频指标当日值 ≤ T。**数据补齐**: 维度 4/6/7/8/9 需补 (见 SPEC.5.5), 其中 8/9 跨 ifind 源。

### 4.5 代码方向声明 (强制)

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 分层 | 高 score = 高预期收益 = 多头 | qcut 升序 (组0=最小) | Top10% = G(n_groups-1); `direction='high'` |
| 排名 | score 越大越好 | 升序 | 评估层 `direction='high'` |
| 损失 | 最大化 IC → 最小化 (1-IC) | — | `loss = 1 - soft_rank_ic(pred, label)` |
| 标签 shift | T 信号 → 未来20日收益 | 当期无 shift | `label = close_adj.pct_change(20).shift(-20)` (仅训练) |

---

## 5 数据合约

> ★ 所有 matrix 经 §盘点 (2026-06-29 auto-data-ops) 确认; ricequant 源, 覆盖 2005~2026, 满足回测 2019-2025。

### 5.1 Dependency 声明

**A. 日频量价 (Alpha 13 特征 + Beta 部分 + 标签, 均 seq_len=60 回看)**

| field | matrix_name | window | 频率 | PIT | 缺失处理 | 来源 |
|---|---|---:|---|---|---|---|
| `open` | `ricequant_cn_eq_stock_quote_1d_open_adj` | 60 | D | ann≤T | runner | 📖 表3 (前复权) |
| `high` | `ricequant_cn_eq_stock_quote_1d_high_adj` | 60 | D | ann≤T | runner | 📖 表3 |
| `low` | `ricequant_cn_eq_stock_quote_1d_low_adj` | 60 | D | ann≤T | runner | 📖 表3 |
| `close` | `ricequant_cn_eq_stock_quote_1d_close_adj` | 80 | D | ann≤T | runner | 📖 表3 (csl 需 60 日均线; 标签需未来20) |
| `close_raw` | `ricequant_cn_eq_stock_quote_1d_close` | 1 | D | ann≤T | runner | 回测收益/对齐 |
| `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 60 | D | ann≤T | runner | 📖 表3 (pvo/liq/vcll) |
| `turnover` | `ricequant_cn_eq_stock_turnover_1d_today` | 60 | D | ann≤T | runner | 📖 表1 (beta_liq 换手率) |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 1 | D | ann≤T | runner | 复权口径 |

**B. 截面市值 (beta_size)**

| field | matrix_name | window | 频率 | PIT | 缺失处理 | 来源 |
|---|---|---:|---|---|---|---|
| `circ_mv` | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | 1 | D | ann≤T | runner | 📖 表1 (流通市值分位数) |

**C. 指数行情 (Beta 市场基准: 中证全指 000985)**

| field | matrix_name | window | 频率 | PIT | 缺失处理 | 来源 |
|---|---|---:|---|---|---|---|
| `index_close` | `ricequant_cn_indx_quote_1d_close` (000985.XSHG) | 60 | D | ann≤T | runner | 📖 表1 (市场收益率/波动率, beta_mkt/vol/sent) |
| `index_turnover` | `ricequant_cn_indx_turnover_1d_rate` (000985.SH) | 60 | D | ann≤T | runner | 📖 表1 (beta_liq 市场换手); §5.5 缺口① 已建 (v0.3.0 同步此行, 原标 [缺] 为文档漂移 [r1 align C组]) |

**D. 基本面财务 (Theta 8 特征, 季频 PIT)**

| field | matrix_name | window | 频率 | PIT | 缺失处理 | 来源 |
|---|---|---:|---|---|---|---|
| `pe` | `ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm` | 1 | D | ann≤T | runner | 📖 表6 (滚动一年市盈率) |
| `pb` | `ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr` | 1 | D | ann≤T | runner | 📖 表6 (市净率) |
| `roe_q` | `ricequant_cn_eq_stock_profit_1d_roe_q` | 12Q | Q | ann≤T | sparse_ffill | 📖 表6 (过去三年单季 roemeantostd + roemom 环比) |
| `dividend_yield` | `ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm` | 1 | D | ann≤T | runner | 📖 表6 (滚动一年股息率) |
| `eps_q` | `ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share` | 8Q | Q | ann≤T | sparse_ffill | 📖 表6 (epsyoy 单季同比, 需 -4Q) |
| `op_profit_q` | `ricequant_cn_eq_stock_fin_is_all_profit_from_operation` | 4Q | Q | ann≤T | sparse_ffill | 📖 表6 (营业利润率分子) |
| `op_revenue_q` | `ricequant_cn_eq_stock_fin_is_all_operating_revenue` | 4Q | Q | ann≤T | sparse_ffill | 📖 表6 (营业利润率分母) |
| `roic_q` | `ricequant_cn_eq_stock_profit_1d_roic_q` | 1 | Q | ann≤T | sparse_ffill | 📖 表6 (单季资本回报率) |

**E. Backtest 样本处理辅助字段**

| field | matrix_name | window | 频率 | PIT | 缺失处理 | 来源 |
|---|---|---:|---|---|---|---|
| `listed_date` | `ricequant_cn_cs_basicinfo_listed_date` | 1 | D | ann≤T | runner | AQH standard backtest `min_listing_days=60` 样本过滤 |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | 因子级 RankIC 评估不剔除 ST/停牌 (与研报全A口径一致); 可执行性约束留 strategy 层 |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| wind/恒生聚源/ifind | 量价 OHLCV | ricequant | `ricequant_cn_eq_stock_quote_1d_*` | 数据商差异 | 量价口径基本一致, align 时关注极端日差异 |
| wind/恒生聚源 | 基本面财务 | ricequant | `ricequant_cn_eq_stock_*` | PIT 公告日口径 | ricequant fin matrix 双 index PIT 安全 |
| 中证全指/万得全A | 指数 | ricequant | `ricequant_cn_indx_quote_1d_close` | 指数编制一致 | — |

### 5.4 字段语义验证记录

| matrix | 待验证 | 验证方式 | 状态 |
|---|---|---|---|
| `ricequant_cn_eq_stock_profit_1d_roe_q` | 单季 vs TTM 口径 | construct 前抽 1 (stock,date) 对照 raw | 待 construct |
| `ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share` | 单季 vs 累计口径 (epsyoy 需单季) | 抽样对照 | 待 construct |
| `ricequant_cn_indx_quote_1d_close` | 含 000985 中证全指 | grep .md symbol 列表 | 待 construct |

### 5.5 数据缺口表

| 缺口 | 影响特征 | 处理方案 | 路由 |
|---|---|---|---|
| **① 指数换手率序列** (中证全指市场换手率) | beta_liq + market_env#4 市场活跃度 | 中证全指 `get_price(total_turnover) / index_indicator(circulation_market_value)` (验证 1.16%/日) | ✅ **已建** `ricequant_cn_indx_turnover_1d_rate` (000985/300/852/905, 2010-2026) |
| **指数波动率** | beta_vol + market_env#3 市场风险 | 消费端从 `ricequant_cn_indx_quote_1d_close` (000985) 派生 (close→日收益→rolling std), 非缺口 | 消费端计算 |
| **② 指数 PB (成长/价值)** | market_env#6 相对市净率动量 | ★国证成长/价值(399370/399371) ricequant 无 PB; 穷尽检查 wind/gild/申万均无指数估值 → 用全指成长/价值(000990/000991)替代 (用户决策 2026-06-29) | ✅ **已建** `ricequant_cn_indx_valuation_1d_pb` (000990/000991/000985, 2010-2026) |
| **③ M2 货币供应** | market_env#7 货币缺口 | `econ.get_money_supply` (m2_growth_yoy, 月频, info_date PIT); 重拉全量 1993-2026 | ✅ **已建** `ricequant_cn_macro_money_supply_1d_indicator` |
| **④ Shibor 隔夜** | market_env#8 国内流动性 | ★实为 ricequant 源 (`get_interbank_offered_rate`, raw 已有), 非 ifind | ✅ **已建** `ricequant_cn_macro_shibor_1d_tenor` (ON列, 2006-2026) |
| **⑤ 美债收益率** | market_env#9 海外流动性 | ★ ricequant 无; ifind `search_edb` 需 Chrome 登录 iFinD (Session cookie), 当前无登录态。用户决策 2026-06-29: **8维先跑通, 美债待补** | ⏳ **待补** (ifind, 需用户 iFinD 登录态; 不阻塞 construct) |
| **营业利润率单季** | operatingprofit | 消费端 `op_profit_q / op_revenue_q` (两 matrix 均 HIT), 季度差分取单季 | 消费端计算 |
| ~~万得全A 超额基准~~ ✅已解决 | 多头分层超额评估 (非因子计算) | wind 指数 matrix `wind_cn_eq_index_1d_s_dq_close` 已含 881001.WI (1990-2026), 消费侧按 wind_code 切列, 无需新建 | 已解决, SPEC.7 benchmark 指向 881001.WI |

---

## 6 因子集声明 (6 个 Factor 类)

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description | origin |
|---|---|---|---|---|---|---|
| `BetaTCNFactor` | `BETA_TCN` | Beta空间TCN市场风险编码 | other | M | TCN 编码 5 市场特征, 独立监督训练 (1-IC) 输出 score | research_replication |
| `AlphaTransformerFactor` | `ALPHA_TRANSFORMER` | Alpha空间多尺度Transformer量价编码 | other | M | 多尺度 Transformer 编码 13 量价特征, 独立监督训练 | research_replication |
| `ThetaResMLPFactor` | `THETA_RESMLP` | Theta空间门控残差MLP基本面编码 | other | M | 门控残差 MLP 编码 8 基本面特征, 独立监督训练 | research_replication |
| `DTLCEqualFactor` | `DTLC_EQUAL` | DTLC三空间等权融合(对照) | other | M | 三子 score 直接等权和 (不加 zscore, 📖 p18 字面"直接等权求和"; 用户决策 2026-06-29) | research_replication |
| `DTLCLinearFactor` | `DTLC_LINEAR` | DTLC三空间线性Softmax监督融合 | other | M | 端到端联合训练 (三编码器+对比+正交+线性Softmax融合) | research_replication |
| `Factor` (主) | `DTLC_RL` | DTLC强化学习解耦时序对比融合因子 | other | M | PPO 强化学习动态融合三空间权重 (最终模型) | research_replication |

**拓扑依赖** (复现分阶段, calc 层各自加载 checkpoint):
```
量价/基本面 matrix
   ├─ BETA_TCN          (独立编码器, 监督训练)  ┐
   ├─ ALPHA_TRANSFORMER (独立编码器, 监督训练)  ├─ 阶段1: 验证各空间 IC 锚点
   └─ THETA_RESMLP      (独立编码器, 监督训练)  ┘
        │
        ├─ DTLC_EQUAL   (三子 score 等权, 无需训练)        ┐ 阶段2: 监督融合
        └─ DTLC_LINEAR  (端到端联合训练: 三编码器+对比+正交) ┘
                │
                └─ DTLC_RL (PPO 融合, 继承/联合三编码器)     ── 阶段3: 强化学习
```

**为什么 6 个都标 research_replication 而非 matrix_derived**:
- 三子空间 (BETA_TCN/ALPHA_TRANSFORMER/THETA_RESMLP) 各被研报独立评估 (📖 表2/4/7), 是终端评估对象, 非中间宽表降维
- DTLC_EQUAL/LINEAR/RL 是研报三种融合对照, 各有独立 IC/超额评估 (📖 表8/10)
- 拓扑层级仅反映"融合因子上游需要三子空间编码" 的因子间数据依赖, 不是 matrix_derived "宽表降维"语义

**主类选 DTLC_RL 的理由**: 报告标题核心模型, 最强锚点 (IC 0.1250, 年化 34.77%), 用户已确认完整复现含 PPO。

**分阶段执行映射** (round 级, 非 SPEC 拓扑): r1 = 三子空间 + DTLC_Equal; r2 = DTLC_Linear; r3 = DTLC_RL。

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2019-01-01` | 必填 | 📖 p12 | score 计算起点 | 研报回测起始 |
| `end` | `2025-11-28` | 必填 | 📖 p12 | score 计算终点 | 研报截至 2025-11-28 |
| `universe` | `all_market` | 必填 | 📖 p12 (全A范围) | score 覆盖全 A | 主锚点全 A |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | 日期/标的对齐 | 标签与收益价格 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | SPEC.5 | 前复权收益评价 | 标签用 adj_close |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | 📖 p11 | 收益评价窗口/持有期 | 月频调仓 ≈ 20 交易日; 标签未来20日 |
| `entry_lag` | `1` | `1` | 建议显式 | 📖 P13 平台铁律 | T 信号次月首日收盘建仓 | 月末信号→次月首交易日 close |
| `n_groups` | `10` | `10` | 建议显式 | 📖 p12 (多头前10%) | 十分组 | Top10% = G9 |
| `direction` | `high` | `high` | 建议显式 | SPEC.4 | 高分做多 | score 正向 |
| `benchmark_field` | `wind_cn_eq_index_1d_s_dq_close` | `None` | 非默认时必填 | 📖 表11 p23 | 多头超额基准价格 matrix | 研报基准万得全A; 消费侧按 wind_code 切列 |
| `benchmark` | `881001.WI` | `None` | 非默认时必填 | 📖 表11 p23 | 基准列选择 (wind_code) | **881001.WI = 万得全A** (`.data/raw/wind/cn_eq_index_wanda/README.md` 权威确认, 覆盖 1990→2026 完整)。★ v0.3.0 修正 (r1 align A/C 组交叉发现 + 主进程复核): v0.2.x 误用 `885001.WI` — 该代码实为**偏股混合型基金指数**且数据止于 2019-11-21, 此前"万得全A数据缺失"结论是拉错代码的症状, 非真实数据缺口; A1 逐年超额锚点 (📖 表11) 自 r2 起恢复可对账。**华源远端因子V3** 同参数多头净值保留为竞品实用基准 (用户决策 2026-07-02, 工具 `exploration/hyv3_benchmark_compare.py`), 与研报锚点基准双轨并行 |
| `universe` | `all_market` | `None` | 非默认时必填 | 📖 p12 | 回测股票池 | 全 A |
| `start` | `2019-01-01` | `None` | 非默认时必填 | 📖 p12 | Backtest 起点 | — |
| `end` | `2025-11-28` | `None` | 非默认时必填 | 📖 p12 | Backtest 终点 | — |
| `winsorize_sigma` | `None` | `3.0` | 必填 | [显式不做] | 评价层不重复 winsorize | 因子值已在模型内截面标准化 |
| `standardize` | `none` | `rank_pct` | 必填 | [显式不做] | 评价层不重复标准化 | 模型输出已截面处理; 分组用 rank |
| `neutralize_industry` | `false` | `false` | 建议显式 | 📖 p12 | 不在 backtest 层中性化 | 全A RankIC 口径, 中性化分析留 align |
| `exclude_st` | `false` | `false` | 建议显式 | 📖 p12 | 因子级评估不剔 ST | 可执行性留 strategy 层 |
| `exclude_suspended` | `false` | `false` | 建议显式 | 📖 p12 | 不剔停牌 | 同上 |
| `exclude_untradeable` | `false` | `true` | 非默认时必填 | 📖 p12 | 保持全A RankIC 口径 | — |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | SPEC.5 | 收益计算价格 | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 建议显式 | SPEC.5 | 前复权收益 | — |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否 (模型输入端做特征 winsorize, score 输出不再) | `winsorize_sigma=None` | 全市场 | 否 | 显式不做 |
| standardize | 是: 模型输出截面已对齐 (1-IC 损失隐含 rank) | `standardize=none` | 全市场 | 否 (域一致但 backtest 用 rank 分组) | 显式不做, 分组层自带 rank |
| neutralize | 否 (研报不做人工中性化, 与 Barra 相关性是事后分析) | `neutralize_industry=false` | — | 否 | 不做 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 月频调仓, 标签未来20日累计收益 | `rebalance_period=20`, `entry_lag=1` | 📖 p11 / P13 | 不写 legacy `horizons` |
| 多头组合前 10% | `n_groups=10`, Top=G9 | 📖 p12 | — |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `train_and_infer` | 必填 | 📖 p10-11 | 需训练 NN+RL 后推理 | 首轮训练; 后续可 inference_only |
| `runtime_env` | `featurize` / `autodl` | 非默认必填 | [假设] | 云 GPU 训练 | 深度学习+RL 需 GPU; 双通道可选 |
| `artifact_inputs` | `checkpoints/{factor_code}/v{N}/*.pt` (六模型各自) | inference 时必填 | 📖 p10 | 各 Factor 加载自己 checkpoint | 年度滚动 serving_period |
| `required_env` | — | 非默认必填 | [假设] | — | 不把权重路径藏环境变量 |
| `notes` | 三子空间独立训练 + 端到端联合训练 (Linear) + PPO 微调 (RL); 年度滚动 | 可选 | [记录] | — | serving 受 PIT 约束 |
| `训练编排` ★ | 兼容路径: `DTLC_PHASE=train_only run_factor.py --filter-exact <FACTOR>` 仅触发训练并返回 NaN score → `DTLC_PHASE=infer_only` 全量推理才写可回测 score | 必填 | 对齐 [[abcm_alpha_beta_comining]]/[[rnn_multifreq_factor]] PHASE 范式 | 训练落 ckpt 实际路径 | ★ v0.3.5 明确限制: train_only 产物视为 artifact 训练阶段, 不得进入 backtest/align; 若 runner 支持 `--artifact train:<year>|all` 真训练入口, 优先用 skip_score=True 的 artifact-only 调度 |

---

## 8 Backtest预期

### 8.1 回测区间

- **回测起始**: 2019-01-01 📖 p12
- **回测截止**: 2025-11-28 📖 p12
- **频率**: 月频 (rebalance_period=20)
- **股票池**: 全 A (主锚点); 子应用沪深300/中证1000 指增属 strategy 层
- **分组**: 10 组, 多头 Top10% (G9)
- **超额基准**: 万得全A (881001) 📖 表11

### 8.2 因子级核心预期 (📖 表2/4/7/8/10) — align(full) 锚点

| 因子 | RankIC | ICIR | Top10% 年化 | 年化波动 | IR | maxdd | 月均换手 | 容忍度 (实际 vs 锚点) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **BETA_TCN** | 0.0969 | 3.73 | 27.73% | 27.19% | 1.02 | 45.80% | 0.79X | IC ±2pp / 年化 ±8pp |
| **ALPHA_TRANSFORMER** | 0.1137 | 4.19 | 32.66% | 23.04% | 1.42 | 27.59% | 0.83X | IC ±2pp / 年化 ±8pp |
| **THETA_RESMLP** | 0.0485 | 1.87 | 23.88% | 23.96% | 0.99 | 37.41% | 0.41X | IC ±2pp / 年化 ±8pp |
| **DTLC_EQUAL** | 0.1202 | 4.06 | 32.46% | 25.29% | 1.28 | 40.65% | 0.71 | IC ±2pp |
| **DTLC_LINEAR** | 0.1239 | 4.25 | 32.95% | 24.39% | 1.35 | 35.94% | 0.76 | IC ±2pp |
| **DTLC_RL (主)** | 0.1250 | 4.38 | 34.77% | 25.41% | 1.37 | 40.65% | 0.71X | IC ±2pp (0.105~0.145) / 年化 ±8pp |

### 8.3 中间验证锚点 (align(full) 验证细项)

| 锚点 ID | 锚点 | 锚点值 | 验证方式 | 溯源 |
|---|---|---|---|---|
| **A1** | DTLC_RL 多头逐年超额 (vs 万得全A) | 2019 6.29% / 2020 17.32% / 2021 40.85% / 2022 31.04% / 2023 23.80% / 2024 3.23% / 2025 23.64% | 逐年 G9 vs 万得全A 超额 | 📖 表11 p23 |
| **A2** | beta_TCN 与 Barra 因子相关 | beta 10.99% / 流动性 -9.86% / 残差波动率 -13.80% | corr 矩阵 | 📖 p12 图13 |
| **A3** | Alpha_Transformer 与 Barra/beta_TCN 相关 | 流动性 -22.78% / 残差波动 -19.01% / beta_TCN 50.56% | corr 矩阵 | 📖 p14 图15 |
| **A4** | Theta_ResMLP 与 Barra/子空间相关 | BTOP 32.42% / 与 beta_TCN 5.37% / 与 Alpha 7.73% | corr 矩阵 | 📖 p16-17 图19 |
| **A5** | 三空间互补性 (融合增益) | DTLC_Linear IC 0.1239 > 单空间 max 0.1137 | 融合 vs 子空间 IC | 📖 表8 |
| **A6** | PPO 增益方向 | DTLC_RL 年化 34.77% > DTLC_Linear 32.95% (IC 仅 +0.001, 主要改善多头组合) | RL vs Linear | 📖 p21 表10 |

### 8.4 预期范围 (业务嗅探基线)

- RankIC 单期标准差: 4% ~ 10% (类似深度学习量价因子)
- 累计 IC 年化斜率: < 0.6 (避免前视虚高 SUSPECT)
- 分组单调性: G0 < G1 < ... < G9 (正向, 至少 ≥ 60% 单调)
- IC 胜率: 锚点未直接给, 预期 > 75% (ICIR 4+ 对应高胜率)
- DTLC_RL ICIR 4.38 极高 — align 时重点核查是否前视泄露 (深度学习 + 未来收益标签 + 对比学习正负样本均涉及 future ret, P0 风险)

---

## 9 前视偏差清单

### 9.0 风险点 quick checklist (P0=必修, P1=已规避验证, P2=待 align 验证)

- [P0] **对比学习正负样本用未来20日收益** — 正样本 corr>80% / 负样本 corr<0% 基于 future_ret_20d, **仅训练集可见**; 推理时不可计算正负样本, 编码器已训好直接前向。必须保证 future ret 不泄露进 calc 推理路径。
- [P0] **标签 future_ret_20d 泄露** — `close.pct_change(20).shift(-20)` 仅训练集; 训练/验证/推理严格按年滚动切分, 推理日 T 不使用 T 之后数据。
- [P0] **模型 cache 跨年/serving 污染** — 年度滚动训练, `_MODEL_READY_FROM` 字典, cached model 仅服务 `current_date ≥ serving_start`; 防止未来训练的模型服务历史日期。
- [P0] **RL state 市场环境特征前视** — market_env_t 各聚合指标 (指数收益/波动/换手) 窗口 ≤ T, 不用未来。
- [P1] **时序标准化(与最后时间步比值)前视** — 比值基准是序列末端 T, 不含未来; 截面 zscore 用当日截面, 不跨日。
- [P1] **基本面公告日 PIT** — ricequant fin matrix 双 index (ann_date, biz_date), MatrixAdapter T 切片按公告日 ann≤T (公告日 PIT); roe/eps 单季统计量 (3年均值/环比/同比) 用 biz_date 序列 ≤ T。
- [P0] **财务事件表快照回填前视** ([历史经验] 事件表前视陷阱) — roe_q/roic_q 是因子衍生 matrix, eps_q/op_profit_q/op_revenue_q 是 raw fin 全版本表。须确认其结构: 若为"快照表"(一报告期一行, 终态回填), 早期日期锚定消费终态字段 = 结构性前视; ricequant fin 标称"季频PIT全版本"(事件流表, 天然 PIT), construct/align 必抽样 `groupby(事件ID).size()` 验证均值>1 (事件流) 而非 ≈1 (快照)。
- [P1] **前复权 adj_factor 未来重写** — 抽样验证除权事件日 adj_factor 跳变正确 + matrix PIT 安全 (construct 前抽 1 历史除权股)。
- [P2] **5天采样 stride** — panel 构建 stride=5, 验证采样点对齐, 不引入未来样本。
- [P2] **InfoNCE batch 内正负样本** — batch=当日截面, 正负样本对在同一截面 T 内基于 future_20d, 训练阶段事务, 不进推理。
- [P2] **dropout/BatchNorm 推理一致性** — 推理 model.eval() 关 dropout + 固定 BN running stats。
- [P2] **GRN/TCN/Transformer 初始化** — 训练/推理截面间状态不延续 (无 RNN hidden 跨截面问题, 但 BN running mean 需冻结)。
- [P2] **营业利润率单季差分** — op_profit/op_revenue 季度累计值需差分取单季, 差分窗口 ≤ T。

### 9.1 已识别 + 已规避

| # | 风险点 | 规避方式 | 验证 |
|---|---|---|---|
| 1 | 标签未来收益泄露 | future_ret 仅训练; calc 推理不计算标签; 年度滚动日期边界 | LEAKAGE_AUDIT |
| 2 | 对比学习正负样本未来收益 | 正负样本对仅训练阶段; 推理直接前向编码器 | 代码审计 calc 路径无 future ret |
| 3 | 模型 cache 跨年污染 | `_MODEL_READY_FROM` serving_start 约束 | Dependency.window ≤ T |
| 4 | 训练/验证/推理日期边界 | 按年滚动: panel=[year-10, year-1] 内按时间序 80:20 切 train/val (📖 p10 "80%:20%"), 标签末端 ≤ year-1/12/31 (PIT), serving=[year,∞) (★ v0.3.0 文字修正: 原"三段式 [year-10,year-2]/[year-1]"描述与实现不符, 实现即 80:20, 与原文一致 [r1 align A组 F3]) | LEAKAGE_AUDIT 表 |
| 5 | 基本面 PIT | 双 index ann≤T 切片 + sparse_ffill | matrix .md 元数据 + 抽样 |

### 9.2 已识别 + 待 align 验证

| # | 风险点 | 待验证方式 |
|---|---|---|
| 6 | adj_factor 复权事件 PIT | construct 前抽 1 历史除权样本股验除权日前后 adj_factor 不被未来改写 |
| 7 | RL market_env 特征窗口 | 确认各市场聚合指标窗口 ≤ T |
| 8 | roe/eps 单季统计 PIT | 验证 roemeantostd(3年)/roemom(环比)/epsyoy(同比) 用 biz_date ≤ T 序列 |
| 9 | 营业利润率单季差分时点 | 季度累计→单季差分窗口 ≤ T |
| 10 | ICIR 异常高 (4.38) 嗅探 | align 核查是否前视虚高 (深度学习 + future 标签 + 对比学习三重 future 涉及) |
| 11 | 财务事件表结构 (快照 vs 事件流) | construct 抽 roe_q/eps_q 等 `groupby(事件ID).size()`, 验事件流 (>1) 防快照终态回填前视 |

---

## 历史经验

> §1.4 经验前视检索 (执行 construct 前补充): 检索 `.data/experience/` 关键词 `深度学习 / 强化学习 / PPO / 对比学习 / TCN / Transformer / 数据泄露 / 模型 cache / 训练日期边界 / 云GPU训练 / 数据妥协`。已知相关经验:

| 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|
| `agent_data_compromise_violation` | 失败 | SPEC.9 + §确认门控 | 数据缺口 (指数换手率/起点截断) 不得 agent 自行降参数/缩窗口, 必 AskUser (P13 铁律) |
| NN 因子 cache 跨年污染 (rnn/abcm 经验) | 失败 | SPEC.9 #3 | `_MODEL_READY_FROM` serving 约束 |
| `事件表前视陷阱` (buyback INT) | 失败 | SPEC.9.0 [P0] | Theta 财务季频表须验事件流 vs 快照, 防终态回填前视 |
| 标签中性化误读 (abcm C1) | 失败 | SPEC.4 | 本报告标签是原始收益率, 对比学习/正交在表征层, 不在标签层中性化 |
| panel 构建 + 训练框架复用 (xlstm/rnn) | 成功 | SPEC.4 / construct | 复用 `_make_panel` / scaler / checkpoint / serving_period 基础设施 |
| `ml_multi_device_dag_training` | 方法 | backtest 云训练 | 多机训练原子锁 owner 不用 hostname (Featurize 全叫 featurize 会误删活锁), 用 UUID; 机器数按 DAG 就绪前沿宽度规划 |

> construct 前正式执行 `ExperienceRetriever.retrieve(user='panyue', phase='spec', concern='深度学习 强化学习 PPO 对比学习 数据泄露 云GPU训练')` 补全。
