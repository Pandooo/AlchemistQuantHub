# SPEC — us_abcm_research

> **SPEC 版本**: `0.3.42` (2026-09-03) — **云训练吞吐优化: 同卡多 seed 并行 + CUDA MPS** (用户 2026-09-03 纠正: "一张卡两个 seed 相当于单位时间内增加了算力…因为钱是按照实际时钟计费, 而不是卡时间")。只动运维口径, **模型/特征/标签/损失/optimizer/早停/费率/universe 一律不变**, 且已验证 MPS 数值中立。① **同卡多 seed 并行必须配 CUDA MPS** —— 不开 MPS 时多进程是时间片轮转、kernel 互相排队, 2 并发 0.92× / 3 并发 0.91× (零增益还倒亏); 开 MPS 后真正共享 SM, 2 并发 **1.336×** / 3 并发 **1.615×**。5090 实测阶梯 (同一份活): 单进程 74 s/ep → 2 并发 110.8 s → 3 并发 137.5 s。4090 独立复现 1.325× (98.5 → 148.7 s/ep)。② **判据只用 ep 耗时, 禁用 `utilization.gpu`** —— util 单进程 74%、2 并发 98%, 但无 MPS 时吞吐完全相同。③ **计费口径是墙钟不是卡时**: 总卡时与并发数无关, 但墙钟压缩即省钱 —— 5 seed 全链从 13.1 h / ¥61 降到 **8.8 h / ¥41 (省 34%)**。④ 算力改用 featurize 双实例 (5090 + 4090) 共享同一 NFS, 零重传零重装; 按卡分配互不相交 seed。⑤ 记录早停实测: 2019 冷启动 **58 ep**, 热启动年 **约 22 ep** (best@2-3), 每 seed 全链 212 个真实 ep; **ep 耗时不随训练日线性增长**。详见 §3.6。
> **0.3.41 记录**: `0.3.41` (2026-09-03) — **掩码职能完全交给 gild, FMP 只出价格; 多链 ticker 保留全部区间按 PIT 消费** (用户 2026-09-03 两条裁定: "R1 就关掉, FMP 只提供价格, gild 提供掩码" 与 "不要取最长链, 而是一个 ticker 有两套 ipo 和 delist 信息, 在逐 bar 回测和构建 factor 时按照 PIT 信息来取对应信息")。① **清洗规则 R1 (`date < listedDate` → NaN) 关闭** —— 该规则用 FMP 的 `listedDate` 当上市日, 而 FMP 对分拆/改名后的实体只记新实体的挂牌日, 实测过度截断 252,451 bar / 1,137 只: CR (Crane) 被从 [1936-10-26 起] 削到 2023 起, IIVI / SNA / AA 同类。上市边界自此**唯一来自 gild** 的 `[ipo, delist]` 区间 (池层 `is_active` 载体), FMP 只提供四价与事件。R1 的历史证据保留在 `us_acs_quote_clean.py` 注释内, `drop_pre_listed` 恒 False 但结构保留以备回溯。② **多链 ticker 保留全部链, 不取最长** —— gild 的 `1201 代码变更`事件 + `[ipo, delist]` 夹取会把一个 ticker 切成多段 (改名、借壳、退市后 ticker 被无关公司复用)。0.3.40 取最长段, 会整段丢弃另一实体的历史 (ABX 上 Barrick 与 Abacus 相隔 2,554 天, AGC 827 天, ADPT 780 天, GOLD 207 天)。本版全部保留, 新增逐 bar `chain_index` 标识所属链, ipo/delist 也逐 bar 给出**该链自己的**区间端点, 消费端按 PIT 取值。实测 118 只多链 ticker / 30 个两侧都有价格的边界, **最小链间隔 55 交易日**; 间隔内 `is_active==0` 故价格为 NaN, 任何跨链特征窗都会被 `isfinite(window).all()` 门否决 —— 实测 `WEEKLY_LOOKBACK=150` 下跨链样本 **0 个**, 因此不需额外守卫。③ **gild 校验修复层判据定于收益率口径** (三次迭代见 §5)。④ 池规模由 gild 域给出: **7,042 列 × 5,445 交易日** (取代 0.3.38 的 6,053)。模型/特征/标签/损失/optimizer/早停口径/费率全部不变。
> **0.3.40 记录**: `0.3.40` (2026-09-03) — **引入聚源 (gild) 作辅助工具层清洗 FMP** (用户 2026-09-03 裁定: "使用 gild 作为辅助工具清洗 FMP, 并形成干净的美股日度市场数据 matrix 集")。分工: **gild 出身份与时序** (掩码 / ipo / delist / ticker 转换字典 / 价格校验源), **FMP 出价格与事件** (四价 / 分红 / 股权 → adjfactor)。① universe 判定整体移交 gild —— `secucategory == 74 普通股` ∩ `secumarket ∈ {76,77,78}`; FMP 侧身份轴与 Nasdaq 第五位字母优先股判据**退役** (gild 的 secucategory 是事实字段, 实测 FMP 池曾残留约 200 只非普通股含 127 只优先股, 而后缀判据只抓到 30 只)。ADR 曾于本版短暂纳入后撤回 —— FMP 侧无 ADR 价格 (其 us_acs_info universe 在拉取阶段按 isAdr 过滤掉 670 只, gild ADR 域 1,272 只里 1,107 只在 FMP 无任何行情)。② 支持区间改由 gild 的 ticker 区间解析给出: `1201 证券代码变更`事件切段 + `[ipo, delist]` 夹住 + 同 ISIN 合并 (换交易所) + 真复用取最长段。一次解决 OTC 转板 (PRTG 由 [2002-01-02 起] 收紧为 [2021-02-25 → 2025-09-04])、改名 (CLSN/IMNN 与 MMC/MRSH 按改名日切开)、借壳与 ticker 复用 (STRR 上 Star Equity 与 Hudson Global 分成两个主体)。③ **新增回测用 ipo/delist 静态表** `fmp_us_acs_eod_mdl_static_{ipo,delist}_date`, 与 `is_active` 边界严格一致 (实测不一致数 = 0)。④ 新增 **gild 校验修复层** `fmp_us_acs_eod_repaired_1d_*`, 池层四价改消费修复版。模型/特征/标签/损失/optimizer/早停口径/费率全部不变。
>
> **0.3.36 记录**: `0.3.36` (2026-09-03) — **universe 全局统一为可建模池** (用户 2026-09-03 裁定: "全局的 universe 有且只有可建模池的规模")。0.3.35 把 research 层 538 清单退役、排除职能上移 matrix 身份层, 但接入身份轴的代码门是 `_is_market_cap_early_stop_experiment()` —— 它只对 `MARKET_CAP_PACK_IDS` 候选为真, 完整链基线 (`HEAD_ABLATION_ID=None`) 走 else 分支、`identity_support` 恒 True, **身份轴根本不加载**。净效果是下层退役、上层未接, 排除职能整体消失, 实际 universe = 清洗价格全集 7,659 (比声明多 1,558 只未经 SPAC/ADR/不流动筛选的标的)。本版把 universe 门与 market-cap pack 谓词解耦, 身份轴在**所有候选 (含基线)** 无条件生效。
>
> **0.3.38/0.3.39 记录**: `0.3.38` matrix 层收敛到可建模池、universe 职能从 factor 侧下沉; `0.3.39` 改名重复按交易逻辑切开 (旧代码留改名前、新代码从改名日起算), 判据经三版迭代收于「比值分段恒定性」。两者的 universe 与改名职能均已于 0.3.40 移交 gild。
> **0.3.37 记录**: `0.3.37` (2026-09-03) — matrix 只出事实, 复权下移到消费层: 四个预复权 matrix `fmp_us_acs_eod_clean_1d_{open,high,low,close}_total_return_adj` 退役, factor 改读清洗名义四价 × 复权因子 (数值等价, 只改计算位置); 全收益因子的现金分红项换 as-traded 口径 (分子 raw `dividend`, 分母清洗名义 close), D/P 最大值 132,456 → 50.23。
> **0.3.35 记录**: `0.3.35` (2026-09-02) — 数据合约整体迁移到自建清洗链: 四价改 `fmp_us_acs_eod_clean_1d_{open,high,low,close}_total_return_adj`、成交量改 `..._clean_1d_volume`、身份轴改 `..._is_primary_common_non_adr_clean`、市值改 `fmp_us_acs_mkt_cap_clean_1d_market_cap`。research 层 538 排除清单退役 (职能上移 matrix 层)。**分组权重与早停权重一律改等权, 市值加权彻底退出** (用户 2026-09-02)。
>
> **0.3.34 记录**: `0.3.34` (2026-09-02) — 四项联动: 早停标签改 `rank_cdf(fwd_long)`、S2 样本池门撤销、标签窗回归母版 10/20、调仓周期解耦为独立 5/10。log1p 加权早停变体撤销 (动机由 rank 承担)。判据主口径改为 240 日量级的 α 增量与 IC, 分组结果须附 bootstrap CI。
>
> **0.3.33 记录**: `0.3.33` (2026-09-02) — 在 0.3.32 之上新增 §10.1 登记后续课题 Stage-2 树模型 (未启动), 并新增 v0333 消融集与 alpha/risk 解释力拆分旁路读数。模型、窗口、样本池、早停口径均不变。
>
> **0.3.32 记录**: `0.3.32` (2026-09-01) — 用户授权把双标签窗口从 `10/20` 缩短为 `5/10`，并把所有 horizon 绑定的字段名改为不含数字的 `short/long` 形式。`SHORT_HORIZON=5`、`LONG_HORIZON=10`、`VAL_TAIL_TRIM_DAYS=LONG_HORIZON+1`（派生式，取代惰性常量 12）；分组诊断从 `月末/周末` 改为 `5 日/10 日` 两档；诊断脚本的已实现波动窗口同步降为 10/5。pack 与 checkpoint schema 升 7、serving 升 4、epoch_metrics 升 v3，旧产物即使 shape 兼容也一律拒绝加载。模型结构、六维特征、rank-CDF 标签形式、损失公式、optimizer、patience20、`[1,alpha_mean,16risk]` 回归结构与 research-only 边界全部不变。本版**不含**数据污染修复与样本池筛选，二者仍待用户批次指令。
>
> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
> **定位**: 本项目是 `abcm_research` (A 股 ABCM 式 GRU 深度学习因子) 的**美股迁移版**。faithful daily 与 weekly 两条 Stage-1 路径共用六维 `[open, high, low, close, volume, ohlc4]`：daily=最近 30 个官方 session 组成 6×5 图像，weekly=最近 150 个官方 session 组成 30×5 图像；两者都消费日线，不做周 K 聚合。本轮纳入标签、pack、训练、checkpoint 与推理边界的代码对齐，但不在本地启动正式长训练或回测；intraday 与 Stage-2 仍不属于 US 同名 daily/weekly 对齐范围。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `US_ABCM_RGRU_COMBINED`
> - **factor_name**: `ABCM式GRU深度学习合成因子(美股)`
> - **author**: `panyue`
> - **version**: `0.3.14-r3-ex-atri`
> - **category**: `other`
> - **market**: `US_STOCK`
> - **frequency**: `D`
> - **description**: `150日weekly的[open,high,low,close,volume,ohlc4]六维复权日线，经 faithful ResNet1D+双向GRU+16α/16risk ASTGNN 打分的美股深度学习alpha因子；daily 同构路径当前落训练产物、不新增 BaseFactor 注册`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: 基于 abcm_research (华源/东方 ABCM 生产源码 tmp/ABCM + 东方证券 AI 量价系列) 架构迁移
> - **文献ID**: `self_built_us_abcm_research`
> - **因子族**: `nn_multifreq_alpha`
> - **风格预分类**: `multi_frequency_deep_alpha`
> - **架构路径**: `multi_stage` (Stage-1 包含 path-specific daily + weekly；本轮不含 intraday/Stage-2)
> - **架构依据**: daily=30 日日线分成 6×5 块图像，weekly=150 日日线分成 30×5 块图像；两路均为 faithful ResNet1D+GRU → 16α/16risk 双头 → alpha_mean 跨 seed 等权
> - **start_date_repro**: `2020-01-01`
> - **end_date_repro**: `2026-08-25` (FMP full、现金分红与复权量价的当前共同水位)

## 1 来源

**研究主体**: 基于 `abcm_research` (A 股 ABCM 式 GRU 深度学习因子, 当前对齐 r3) 的美股迁移版。方法论奠基于华源/东方证券 AI 量价系列 (2023-2026), 复现权威链与 abcm_research 共享: **ABCM 生产源码 `tmp/ABCM` (最高) > 报告图 > 报告文字 > 合理假设**。

**与 abcm_research 的关系**: 对同名 Stage-1 daily/weekly 路径，除美股字段定义、首个训练/正式年份、**以及 0.3.32 起的双标签窗口**外，模型、标签形式、mask、scaler 算法、滚动窗口、优化器、shuffle、早停结构、warm-start、seed、fp32 与 P14 工程语义均须逐项等价。**★ 0.3.32 显式偏离**: A 股 faithful 母版是 `short/long = 10/20`，美股自 0.3.32 起改为 `5/10`（用户 2026-09-01 授权）。这是比 0.3.29 市值加权更实质的偏离——早停目标本身换了预测窗口，因此美股的验证 R²、IC 与 A 股同名指标**不再是同一统计量**，跨市场横向比较一律作废，只能在美股自身的 r3/r4 之间按同窗口比较。验证裁尾也从母版硬编码 12 改为派生式 `LONG_HORIZON+1`（见 0.3.32 授权段）。美股字段固定为 `[open,high,low,close,volume,ohlc4]`，pre-roll/formal 由 A 股 2017/2018 等距平移为 2019/2020；2019 checkpoint 只服务 2020 warm-start。

**本轮用户授权 (2026-07-13)**: “对齐 abcm_research r3 的代码并到 aliyuncs 远端 GPU 训练”。据此新建 US `r2`，variant=`us_abcm_r2_r3_aligned`，训练/checkpoint 年为 2019–2026，正式发布年为 2020–2026。

**数据修复授权 (用户 2026-07-14 方案 1)**: 使用 FMP `holidays-by-exchange` 的 NASDAQ/NYSE/AMEX 官方交易所日历清除 matrix 中的非 session 日期；只做轴过滤与精确 reindex，不平移日期、不填行情值、不改候选/算法/参数。并将 `us_acs_info` 改为 screener 主行加 delisted 日期字段级合并，保留 provider provenance。

**快速回测授权（用户 2026-07-16）**: 当前以 FMP `us_acs_info.delistedDate` 静态快照和完整 OHLCV 回放构建 `NON_PIT_ORACLE_10D_LAST_LEGAL`。设 provider 退市日为 `D`，`P` 为严格早于 `D` 的倒数第 10 个官方 session。oracle 编译必须读取已落地官方 calendar 的完整可用水位（当前至 2026-07-14），不得在 `run_end` 截断后用越界 insertion point 近似 P。若 D 有效且 P 位于回测窗内，定义 `L_P=max{t | legal_ohlcv(t) ∧ t<=P}`；存在 L_P 时固定 `E=L_P`，P 本身合法时 E=P，否则前移到 P 之前最近的真实可成交 bar，P 后或 D 后的 ticker 复用行情不得参与解析。若回测起点至 P 从未有合法 bar，则该 ticker 不可能被本回测合法买入，P 日只生成 `no_prelead_legal_block` 永久禁买，不伪造成交；异常正持仓仍按强退/生效日硬门 fail-closed。P<run_start 只做首日 carry-in block，P>run_end 不产生本轮退出。仅当 D 缺失时，才以完整回放的 global last-legal `L` 作 fallback，且只允许 `L<run_end` 的未右删失 L。这是显式使用未来退市日/合法 bar 历史的 oracle，不声称历史当时可见；常规 score 的 T 日信号/T+1 调仓与全部交易费率不变。

**股票池与公司行为重构授权（用户 2026-08-25）**: 按 ABCM 纯量价方案和美股真实市场状态重建可训练、可回测、可实盘的历史 universe 与特征底座。证券身份必须能排除 ETF/ETN、开放式/封闭式基金、ADR/存托凭证、权证、rights、units、优先股、债券/票据、测试证券及其他非普通证券；逐日状态必须覆盖 penny stock、转 OTC、Chapter 11、停牌/长期停牌、退市和 ticker/证券身份变更；退市链必须同时提供 PIT 预警与退市后价值/收益，避免僵尸持仓；量价层必须从未复权事实与分红、拆股、送股、配股/rights 等 distribution 事件构建价格、股数/成交量复权因子。FMP 启发式分类、静态 `delistedDate` 和未来 last-legal bar 只能用于候选发现/历史审计，不得再作为正式 universe 或退出事实。

**数据源与参数化裁定（用户 2026-08-25，0.3.2 覆盖 0.3.1）**: WRDS 的月度更新频率不能支撑策略落地，因此不得作为生产依赖或启动门。生产主线优先使用 FMP 可日更数据；FMP 缺失的基础事实才接 SEC、交易所、FINRA 等稳定官方日频源。WRDS/CRSP 仅在可用时抽样对照本地结果，不阻塞历史构建、每日更新或实盘。此处早期的“split/share-adjusted 价格、VWAP 与成交量”概括已被 0.3.12 的逐字段口径覆盖：价格、实际成交量、本地 VWAP 分别处理，不再把三者视为同一种复权产品。penny、new-listing 与 long-halt 阈值仍只进入运行配置和 run identity，不 hardcode 到 raw、清洗或 source-normalized matrix。

**SEC 与分红异常授权（用户 2026-08-26）**: 允许仅在 SEC.gov 请求运行环境中使用本机 Git 配置邮箱组成可联系 User-Agent；邮箱不得写入代码、仓库、raw、matrix、manifest 或普通日志。对 FMP 现金分红 provider 日期矛盾采用不改 raw 的 matrix 层字段隔离：公告日晚于除息日则 `announcement_date=NaT`；支付日早于除息日则将支付基准回退为 ex-date，再按既有规则向后对齐首个官方 session。事件、`adjDividend`、原始 provider 日期均保留，输出增加异常原因标记并纳入 DQ。

**SEC 人工复核与非 session 除息日裁定（用户 2026-08-26，0.3.10）**: 对 exact accession + 原文 SHA 绑定的复核项，明示精确停牌/停止交易日期且证券对象匹配时接受该日期；申诉/听证/未来条件句、仅涉及其他证券、重复或已被更早明确事件覆盖的记录裁为 `no_exit`。原文能确认主上市证券存在停牌/退市风险、但没有可验证精确日期时裁为 `pit_warning`：仅从 filingDate 严格下一官方 US session 起生成永久风险警告，不生成 `effective_suspend_date`、`non_primary` 或可执行退出信号。MSCC 的 issuer notice 原日期 2018-03-29 作为 parser 审计值保留，最终生效日采用同日官方 25-NSE 的 2018-05-29。另将 167 条 provider ex-date 不在官方 US session 的现金分红向后映射至首个 session；原始 ex-date 保留在事件字段，增加 `non_session_ex_date` 标记，不删除事件、不修改 `adjDividend`。构建发现 6 组同 symbol/原始 ex-date/`adjDividend`/`dividend` 的 provider 重复行：经济现金只计一次，若仅一条含明确 paymentDate 则采用该支付日；若存在两个不同的明确支付日继续 fail-closed。所有原始行进入 `raw_event_sha256`，并输出经济事件数和重复行数。

**历史数据里程碑裁定（用户 2026-08-27；特征终态已被 0.3.13 覆盖）**: 当时只完成 `FMP full/nominal 量价辨识 → 现金全收益 adjfactor → OHLCVA → 本地 VWAP/turnover → US ABCM daily/weekly 特征`，标签、训练和回测仍后置。2026-08-29 用户已把特征终态改为 direct OHLC4 六维并授权训练代码对齐，因此旧 A/V、turnover 和“训练后置”描述只作决策历史，不再约束 0.3.13。WRDS 公共样本审计仍只覆盖 IBM/MSFT，不外推为全市场证明。

**特征与训练对齐授权（用户 2026-08-29，0.3.13 覆盖 0.3.12 的特征终态）**: amount 数据不存在。US Stage-1 六维输入严格冻结为 `[open,high,low,close,volume,ohlc4]`，ohlc4 直接由四个调整后价格求均值；旧 amount/VWAP/turnover/marketCap 依赖全部退出。daily/weekly 均 fresh build pack/scaler/checkpoint，不复用 r2。训练过程逐项对齐 A 股 faithful；唯一时间差为 2019 cold-start pre-roll、2020 首个正式模型，2019 不发布。

**ATRI 研究剔除授权（用户 2026-08-29，0.3.14）**: FMP `us_acs_eod` 与 `us_acs_eod_non_split_adjusted` 中 ATRI 的 2005-01-03—2024-08-30 OHLC 完全相同，且价格约为官方历史价格的 1/100 或 1/1000；同一 raw 行的 provider `vwap` 与 `change` 又分别按约 100/1000 倍尺度记录，期间没有可解释这些跳变的拆股事件。现金分红 `adjDividend` 与官方披露金额同量级，因此将错误低价与真实现金金额相乘会把累计现金因子放大至约 `9.07e41`。本次按用户授权作 `[数据妥协]`：只在 US ABCM 的 pack/scaler/train/serving/formal 股票轴排除 `ATRI`，原 SPEC universe 为“不作单 ticker 硬编码剔除”，现改为单一显式例外 `research_excluded_symbols=[ATRI]`；raw/matrix 不删列、不改值，训练起点、窗口、特征、标签、模型和超参均不变。恢复条件是 FMP 更正历史序列，或由可追溯的权威来源重建并通过 full/nominal/split/dividend/外部价格锚点复核；恢复必须另行 bump SPEC，禁止根据 100/1000 现象直接乘因子修价。其他扫描候选仅记 WARN，未经逐标的确认和用户裁定不得自动剔除。

**2019 测试训练与诊断推理授权（用户 2026-08-30，0.3.15）**: daily 与 weekly 均在阿里云 5000 Pro 上只训练第一非正式年 2019，保留完整 10 年训练窗、2018 验证窗、200 epoch 上限、patience=20、五个固定 seed 与原损失。每个 epoch 额外记录训练 loss、验证 R²、裁剪前梯度范数均值/最大值和触发 clip 的比例；这些只增加诊断，不改变反向传播、裁剪或优化器。五个 2019 checkpoint 验证通过后，允许对 2019 年做一次标签后验评价的 research diagnostic inference，输出每 seed 与五 seed 等权的样本外 R²/IC；结果固定落 `rounds/r3/results/stage1_diagnostic/`，不写 `stage1_serving`、不产 formal、不作为正式模型，也不自动进入 2020 年链。

**H20 执行切换授权（用户 2026-08-30，0.3.16）**: 用户将本次 2019-only 试训练硬件由资产 002 的 2×RTX PRO 5000 改为阿里云资产 001 的 GPU Pod（2×NVIDIA H20）。本次只覆盖执行硬件与运行环境门控，不改 0.3.15 已冻结的训练/推理语义；daily→GPU0、weekly→GPU1，两路并行，每路五 seed 串行。

**2019 诊断数据门执行口径（2026-08-30，0.3.17）**: 本次仅训练和评价 2019，因此启动前的完整 matrix DQ 固定扫描 2006-01-04 至 2019-12-31，并要求该区间恰有 3,522 个官方 US session。这个边界覆盖 2019 cold-start 所需历史、`<2019` scaler、2008–2017 十年训练窗、2018 验证窗和 2019 后验评价；2020 年后的 raw/matrix 最新水位差异只记审计警告，不得阻塞本次试训练。该口径不是数据妥协：训练年份、窗口、特征、标签、模型与超参数均不变；2019 仍不得进入 serving/formal，也不得自动续训 2020。默认正式数据门仍保持截至 2026-08-25 的完整范围。

**启动门范围一致性修正（2026-08-30，0.3.18）**: H20 首次启动在 trainer `data-preflight` 处暴露其默认正式截止日仍为 2026-08-25，而随后 matrix DQ 已使用 2019 诊断截止日。失败发生在 pack/训练之前，未生成 checkpoint。2019-only 启动器必须显式向两道门同时传入 `require_through=2019-12-31`；trainer 默认值不改，其他正式流程仍检查 2026-08-25。失败日志保留审计，重新启动使用新 run_id。

**嵌套 preflight 与 fail-fast 修正（2026-08-30，0.3.19）**: 第二次 H20 启动通过顶层 preflight 与完整 DQ 后，在 `knn-parity` / `build-pack` 内部再次调用 preflight 时仍回落到默认正式截止日，故继续在 pack 前失败。trainer 必须让这两个子命令与 `data-preflight` 共用显式 `require_start/require_through` 参数，2019-only 启动器向三处传同一冻结范围；默认值仍为正式门。并行准备/训练子 shell 必须启用 `set -euo pipefail`，首个失败立即结束对应路径，禁止继续制造缺 pack 等级联噪声。第二个失败 run 同样保留审计且未产 checkpoint。

**2019 单 seed 分阶段测试与暂停裁定（用户 2026-08-30，0.3.20）**: v0.3.19 H20 试训练立即暂停，不自动恢复、不进入 2020。已完成的 daily 五 seed、weekly 四 seed checkpoint、weekly seed 42 的 epoch 11 `.resume.pt` 以及 daily 2019 诊断产物全部原样保留，禁止为新试验覆盖或删除。后续超参候选在 daily/weekly 各自只训练 canonical 第一 seed `990203` 并立即做单 seed 2019 research diagnostic inference；单 seed 产物必须明确标为 `selected_seed`，不得称作 ensemble、不得进入 serving/formal。只有单 seed 候选通过后才允许扩到前三个固定 seed `[990203,3407,1729]`，三 seed 稳定后才扩到完整五 seed。此裁定只缩小研究诊断的 seed 宽度；正式年链与 formal 聚合仍严格使用五 seed。

**A 股母版优先、S1-only 与 head 宽度消融裁定（用户 2026-08-30，0.3.21，覆盖 0.3.20 的 S3/S5 与目标错位试验）**: 测试阶段的目的固定为判断 US 市场下超参数，而不是验证 seed 稳定性，因此 daily/weekly 的每个候选都只能跑 `S1=[990203]`，测试阶段不再存在 S3/S5 升级。模型训练与验证语义以 A 股 `abcm_research` faithful R3 为事实母版：训练联合优化 alpha 方向、alpha+risk 解释力与正交性；验证 R² 仍用 `[1, alpha_mean, risk heads]` 对 raw fwd20 做 L2 回归，并据此早停。训练 total loss 与验证 R² 不同是设计使然，二者走势不一致本身不能被直接判为过拟合，也不得据此另设 alpha-only 早停。ResNet1D、双向 GRU64×2、`out[:,-1]`、ASTGNN 拓扑、初始化、双标签、损失公式、窗口、shuffle、Adam 1e-4、clip15、200 ep、patience20 与 FP32 全部冻结。用户唯一额外授权的结构参数消融是 head 数量；采用 `alpha_count∈{8,16} × risk_count∈{8,16}` 的完整 2×2，并让每个候选使用隔离 identity/checkpoint/diagnostic，禁止覆盖 v0.3.19 证据或取得 serving/formal 资格。正式模型仍保持五 seed，head 最终值须在 2019 候选比较后另行裁定。

**daily-only 美股超参消融与双卡四进程裁定（用户 2026-08-31，0.3.22，覆盖 0.3.21 对测试路径和可消融参数的限制）**: 当前测试只使用 daily 与 `S1=990203`，不再训练 weekly，也不做 seed 扩展；目的，是在保持 ABCM 经济结构与 A 股 faithful 训练/验证语义完全不变的前提下，识别适合美股的容量、正则、记忆和学习速度。候选固定为 baseline `h64/a16/r16/dropout0.1/lookback30/lr1e-4`，head 2×2 的其余三点，`hidden∈{32,128}`、`dropout∈{0,0.2}`、`lookback∈{20,60}`、`learning_rate∈{5e-5,2e-4}`，共 12 个；除目标参数外其余全部回到 baseline，禁止把多个改动揉成一个候选。这里的 hidden/head 只是同一 GRU/双头拓扑内的宽度参数，不得删除、替换或重排任何模块。2×H20 每卡固定两个并发训练进程，每个进程内部候选串行；候选各自拥有 checkpoint/resume/epoch metrics/diagnostic identity，lookback 不同的 pack/scaler 也物理隔离。2019 固定为反复选参的 development set；冻结候选后才可另行批准 2020 一次性确认，本轮不得自动进入 serving/formal 或正式年链。

**停止 weekly 与临时结果复核（用户 2026-08-31，0.3.23 中间记录）**: 用户明确停止远端 weekly，并要求先检查上一版 daily/weekly 临时结果。旧 v0.3.21 的 daily/S1 四点均完成，weekly 完成三点、8/8 在训练中被终止。助理一度据非对称 8/16 的统计结果提出非对称新网格；该提案未同步、未启动，且已被 0.3.24 的结构裁定撤销，不得执行或作为正式参数选择依据。

**alpha/risk 同宽结构铁律与对称 head 网格（用户 2026-08-31，0.3.24，覆盖 0.3.21–0.3.23 的非对称 head 候选）**: 完整模型基础假设为 `r=beta*lambda+alpha`，神经网络只是以非线性方式实现该分解；alpha 是 risk 分解对应的特质收益项，因此 `alpha_count == risk_count` 是结构不变量，不是两个可独立调节的容量参数。任何 8/16、16/8 等非对称模型即使统计指标更好也不具可采纳性，只能保留为结构破坏诊断。旧结果中可比较的对称 daily 点为 16/16（`IC20=0.01371、R²=0.05292`）与 8/8（`IC20=0.01962、R²=0.02367`）：减容提高 alpha IC，但显著损失完整分解的解释 R²。新 suite 因此执行 `n_heads∈{8,12,16,24}`，并同时设置 alpha/risk 为 n：8/8 复验、12/12 检查 IC 与解释力的折中、16/16 保持 A 股母版、24/24 检查对称扩容。其余 hidden/dropout/lookback/lr 网格不变；全部候选继续 daily/S1、研究隔离、无 formal 资格。

**head 消融最终收口（用户 2026-08-31，0.3.25，覆盖 0.3.24 的四点 head 网格）**: head 维度只保留 8/8 与 16/16 两个结构合法版本。16/16 已在 v0.3.21 历史轮次完成 daily/S1 训练与推理，本轮将其 checkpoint、epoch metrics 与 diagnostic 作为只读冻结基线引用，严禁复制成新身份或重复训练；8/8 是本轮唯一新增 head 候选，用于复验减容结论。12/12 与 24/24 从计划中撤销。除 head 外，hidden/dropout/lookback/lr 的八个 OFAT 候选不变，因此新训练队列共 9 个候选，最终报告比较 9 个新候选与 1 个历史冻结基线。

**RankIC H20 依赖闭环（0.3.26）**: 启动前用新报告代码只读校验历史 16/16 时，确认阿里云训练环境未安装 SciPy，而原展示用 `rank_ic` 在函数内部临时调用 `scipy.stats.spearmanr`。为避免 9 个候选全部训练完成后才在报告阶段失败，改为 NumPy 实现同一数学定义：对预测值与实际值分别采用 average-tie rank，再计算两组秩的 Pearson 相关。该指标仍只用于逐 epoch 旁路观测和最终配对报告，不参与损失、反向传播、faithful 验证 R²、checkpoint 选择或早停；模型结构、数据、超参、候选身份与 suite `hyperparam_v0325` 均不变。

**FMP 身份/市值修复与 CN-US 统计口径门（用户 2026-08-31，0.3.27）**: 证券身份与市值数值分两条线处理。当前 FMP 主表是 2026-08-31 静态快照，不具历史 PIT 身份能力；修正当前分类器对 ADR/ADS、缩写票据等证券的误收，并用 symbol-change 事件显式审计 ticker 复用，但不得把当前 CIK/CUSIP/ISIN 倒填成历史永久身份。原始 provider marketCap 原样保留；修复矩阵只允许用 `marketCap/full_close` 的 implied-shares 前后锚点共同证明的 `10^k` 小岛缩放，跨长缺口、ADR 单位、share-class 重复和无双边证据的极端区间不得猜测，统一 quarantine 为 NaN。训练继续暂停，先用固定随机种子 `20260831` 在 2010—2019 每年从 CN/US 共同交易日各抽 1 日，共 10 日，比较 1 日收益及与 faithful 标签一致的 `T+1→T+21` H20 原始收益；每个市场同时报告等权经验分布、归一化且对币种/单位不变的 `log1p(marketCap / 当日横截面中位市值)` 观察权重和温度 1 的 `softmax(log marketCap)`（严格等于普通市值权重），并报告尾部、波动、集中度、有效样本数及 `log(marketCap)` 与绝对收益的关系。US 主视图用修复市值、当前普通股且非 ADR 分类并剔除 ATRI，同时输出按当前 CIK 去重的敏感性视图；二者均明确标记 NON_PIT，不取得 formal 训练资格。CN 使用米筐全市场历史 membership 与总市值。该门只回答 CN→US 迁移后的统计尺度是否可比；在用户审阅 HTML 前，不改六维特征、不改 `rank_cdf` 训练标签、不改 faithful R²/早停，不启动任何新训练。

**LEGACY 决策记录 — OHLCVA 与现金全收益复权口径（0.3.12；不约束 0.3.13）**: 令 `C^F_t` 为 FMP full 的 split-adjusted close，`D_t` 为映射至 effective ex-date、与 `C^F_t` 同尺度的税前 `adjDividend`，现金全收益价格因子为 `F^cash_t=TRP_t/C^F_t=Π_{e≤t}(1+D_e/C^F_e)`。四个价格字段统一 `P^TR_{x,t}=P^F_{x,t}×F^cash_t`（`x∈{open,high,low,close}`），其中调整后 close 必须逐点等于既有 `TRP_t`。实际成交量 `V^actual_t` 固定取 FMP `non-split-adjusted` volume，不乘现金因子，也不使用 full volume。FMP 没有日度真实成交额字段，因此只构造显式代理 `A^proxy_t=((O^TR_t+H^TR_t+L^TR_t+C^TR_t)/4)×V^actual_t`；本地 `VWAP^proxy_t=A^proxy_t/V^actual_t`，当 `V^actual_t<=0` 时为 NaN。FMP provider VWAP 不参与任何新矩阵或特征。`marketCap_t` 是当日总市值经济量，拆并股不会改变总值，禁止乘 split 或 cash adjfactor；经济 turnover 代理使用 `V^actual_t×OHLC4^nominal_t/marketCap_t`，不把累计现金因子注入量能。

**首轮分布失败门与身份端点敏感性（0.3.28）**: v0.3.27 固定十日首跑中，CEAD 在 2014-04-04 的 1 日收益约 2,081 倍、H20 约 12,231 倍；其 FMP full 与 nominal 价格同步出现多次百倍/万倍往返，split-calendar 无对应事件，属于价格链错误而不是经济尾部。REA 的 2015 历史又被当前 2026-05-06 listedDate/当前 CIK 认领，属于 ticker 复用。诊断 US eligibility 因此增加当前 snapshot 的 `listedDate <= T <= delistedDate` 支持区间（delistedDate 缺失只约束左端）；这只是 NON_PIT 保守敏感性过滤，不冒充历史身份事实。区间内数据不按收益阈值删除、不 winsorize；`abs(fwd1)>10` 或 `abs(fwd20)>100` 只触发报告 `DATA_INTEGRITY_FAIL` 并列出原值、日期、ticker、市值与身份端点。失败时禁止比较哪种权重“更优”，后续必须先建立可追溯的价格异常 quarantine 与永久身份桥，再重跑同一固定抽样。

**普通股 + 市值早停单轮授权（用户 2026-08-31，0.3.29，局部覆盖 0.3.28 的训练暂停）**: 只允许一个新的隔离 suite `common_stock_logcap_r2_v0329` 在阿里云 5000 Pro 上执行 `daily / 2019 / S1=990203 / baseline 16α+16risk`。股票轴取当前 `fmp_us_security_static_is_primary_common_non_adr == 1`，`0/NaN` 全部剔除，并排除既有 `[ATRI]`；逐日支持区间为 `listedDate` 非空且 `listedDate<=T<=delistedDate`，delistedDate 为空只约束左端。该身份门是 2026-08-31 当前快照的 NON_PIT 研究敏感性，不具历史存活/身份事实资格。市值取 `fmp_us_acs_mkt_cap_1d_market_cap_repaired` 的信号日 T 正有限值；当日有效截面先算 `u_i=log1p(cap_i/median_T(cap))`，再归一化为均值 1。早停仍回归 `[1,alpha_mean,16risk]` 对 raw fwd20，但改用 `u_i` 加权最小二乘与加权 SSE/SST；市值缺失只令该证券退出当天早停 R²，不改训练 mask/loss。禁止直接使用 `u_i*r_i` 作为新收益标签，因为该量随横截面宽度改变单位且不再是原收益率；“市值调整收益”在本轮严格解释为改变经验分布的观察权重。每 epoch 必须同时记录加权早停 R²、原等权 faithful R²、train/validation 的 total/mse/rsq/orth、IC/RankIC 与梯度；训练后立即做 2019 单 seed 诊断推理并输出 HTML。CEAD 2014 坏价仍作明确限制：训练的 fwd10/fwd20 先转横截面 rank-CDF，万倍幅度不会直接放大训练 loss；早停验证年固定为 2018，因此该 2014 raw 收益不直接进入早停，但这不等于数据已修复。

**2019 市值加权 20 组结果闭环（用户持续目标，0.3.30）**: 0.3.29 checkpoint 训练完成后，唯一 seed `990203` 的 `alpha_mean` 必须先完整推理 2019，再在同一隔离 `stage1_diagnostic/common_stock_logcap_r2_v0329` 根下生成月度与周度两套 20 组研究净值。月度/周度都以官方 session 的月末/周末最后一日 T 出信号、下一官方 session 收盘建仓；2019 年外建仓不进入结果，最后一段在 2019 最后 session 收盘结束。每个 T 先在 `finite(score) ∩ identity_support ∩ finite_positive(repaired_market_cap)` 内按 score 与 symbol 确定性升序等人数分为 G01…G20，G01 最低、G20 最高；组内目标权重与早停同口径，按信号日 `u_i=log1p(cap_i/median_T(cap))` 归一化。T+1 无有效正 close 的目标权重留在现金，不借未来数据重分配；期末无法估价的已执行权重收益按 0 记，同时把该权重逐期写入审计，禁止在幸存证券间事后再归一。净值消费 cash-total-return-adjusted close，故不再重复加入现金分红；股票权重换手按单边 `0.0015` 收费，首笔建仓、组间换仓和年末清仓均计费。`long=G20`；`short` 以 `-G01` 收益并承担 G01 腿换手费；`long_short=G20-G01`，承担两腿换手费。必须落 `group_nav/group_returns/long_short_nav/long_short_returns/turnover/period_audit/membership` 可复核产物及 SHA 汇总，并把两种频率的 20 组、长/短/多空曲线和最终指标嵌入训练 HTML。该结果只回答 2019 development set 的经济排序，不是 RQAlpha execution、不得称为 formal 或可实盘回测。

**rank 早停标签、S2 门撤销、标签窗回归 10/20 与调仓期解耦（用户 2026-09-02，0.3.34）**: 用户裁定四项联动变更, 目标是"尽可能纳入最多合理标的, 同时消除市值-波动率对 R² 的极端个股影响"。

**数据合约迁移到自建清洗链 + 市值加权彻底退出（用户 2026-09-02，0.3.35）**: 本版是**数据侧**的整体迁移，模型结构、六维特征语义、双标签形式、损失公式、optimizer、patience、`[1,alpha_mean,16risk]` 回归结构与 P14 工程语义**全部不变**。

① **复权链条改自建事件驱动**: 原链条 `raw us_acs_eod (FMP full, provider 已复权) → close → +adjDividend → cash_total_return_adj` 把拆股复权外包给 provider；自建的 `fmp_us_acs_eod_1d_adj_factor`（splits-calendar 事件推导）此前**没有任何下游消费**。实测两者在 **428 只证券上矛盾**（234 只偏离 >10x），其中 **318 只从未被任何排除清单发现**，而我们一律采信了 provider。0.3.35 起四价改为 `清洗名义价 × 自建 split 事件因子 × 自建现金分红因子`。

② **事件逐条经名义价验证**: provider 的 splits-calendar 有两类系统性问题 —— **17.4%（858/4,917）量级与价格矛盾**（ABVC 2015-08-13 登记 1:5000 而名义价两天都是 $0.006 完全没动，照搬会在价格没动的一天产生 −99.98% 假收益）、**9.7%（392/4,059）生效日偏移 1–5 个 session**（PRTG 2020-06-04 登记 1:100 而价格 06-05 才换算）。只接受名义价能证实的事件，生效日按实测跳变日归位。**清洗掩码与复权因子必须同源于已接受事件集** —— 曾用未验证掩码配验证后因子，被拒事件的价格跳变完全裸露，实测日收益 std 从 0.2393 恶化到 **0.4139**，比照搬错误比例还差。

③ **research 层 538 排除清单退役**: 该清单实测 **286 只（53.2%）名义价完全干净**（AIG/ABEO/AAIC 等），判据把市值层错误与价格层错误混在一张表。职能上移 matrix 层：身份层剔 SPAC/ADR/不流动，bar 层剔 pre-listed/垃圾价/孤立尖峰/拼接接缝。双层排除会对这 286 只二次误剔。

④ **市值加权彻底退出（本版核心口径变更）**: 早停 R² 与分组净值**一律等权**。`faithful_r2_logcap` 及其三处实现（torch GPU 两处 + numpy CPU 一处）从代码删除，不再计算不再记录；分组权重从 `log1p(cap/median_T)` 改为**组内等权**。0.3.30 要求的"市值加权 20 组"与后续"双口径（市值加权 + 等权）分析"**一并撤销**，只产等权一套。理由：加权动机（压制 raw 标签下微盘对 SST 的支配）已由 0.3.34 的 rank 变换承担，且 log1p 加权在交易层**没有可执行对应物** —— 它既不是等权也不是市值权，是一个无法实现的中间态。marketCap 自本版起只保留为 SST 归因等**只读诊断维度**。

⑤ **已知遗留（不在本版解决）**: (a) OTC→主板转板日 —— FMP 的 `ipoDate` 对转板证券给的是 OTC 时代上市日（PRTG 记 2002-01-02 而实际 2021-02 登陆 Nasdaq），R1 因此不截断那段 OTC 历史。**两次尝试均被证伪、均未施加**：

  - 第一次用 SEC Form 8-A12B 的"申报份数 + 申报前价格水平"启发式 —— 波音 1962 年上市，其 2004-2026 窗口内唯一那份 8-A12B 是债券注册，却因"只有一份"被截掉 20 年历史；Yahoo 交叉验证显示 **1,830 只（46.8%）被误截超过一年**。已从代码删除。
  - 第二次按用户要求改为**严格读申报正文**的 `Title of each class to be so registered`（抓取 2,543 份 SEC 正文，判定 non_equity 1,361 / equity 791 / mixed 226 / unknown 161）。**类别判定本身正确** —— AAPL 六份全判 non_equity（`1.000% Notes due 2022` 等）、BA 判 non_equity（`Depositary Shares`）、PRTG 判 equity @2021-02-18（`Ordinary Shares`）、APEN 判 equity @2012-10-18（`Class A Common Stock`），六个已知案例全对。**但"窗口内最早的股权类 8-A12B"≠ 主板上市日**：对 2004 年前上市的公司，其原始普通股 8-A12B 在抓取窗之外，窗口内任何股权类申报都是重新注册（控股公司重组/迁册/新股份类别）。若施加会把 Walmart 截到 2025-12-08、Public Storage 剩 26 个 bar、Fifth Third Bancorp 剩 54 个 bar；Yahoo 交叉验证 **432 只中 424 只（98%）过截超 250 天，gap 中位 5,597 天**。**故不施加。**

  结论：OTC→主板转板日需要按证券的上市历史事实源（valid_from/valid_to 的 exchange 归属），FMP 快照与 SEC 表单索引都不具备该能力；已在 §5「ticker/主上市历史」行登记为 `LIVE_GAP`。原启发式与类别数据均不进入生产链路 —— 8-A12B 是按证券类别注册的法律文件，用份数计数替代事实会毁数据（1962 年上市的波音在 2004-2026 窗口里唯一那份 8-A12B 是债券注册，却因"只有一份"被截掉 20 年历史；Yahoo 交叉验证显示 1,830 只被误截超过一年）。正确做法是读申报正文的 `Title of each class to be so registered`，只有注册标的为 common/ordinary shares 的那次申报才是股权上市事件，该类别数据待接入。(b) 并购换股对价与退市终止对价 —— `global_merger_acquisition_event` 已落地 4,711 条，但该端点只给身份关联（收购方/标的 symbol+cik、S-4 申报日、文件链接），**没有换股比例也没有并购完成日**，ORGO 这类 SPAC 并购缝仍不可复权。(c) 多股份类别共用发行人总股本导致市值双重计入（同 CIK 类别对的 21.3%）。

⑥ **交叉验证**: Yahoo 全轴拉取 6,317 只（4,170 只有数据 / 1,896 只退市 404 / 251 只无时序），印证 R1 的截断 **121/151 正确**（REA 我们 2026-05-06 vs Yahoo 2026-05-05、MAIR/BMNR/GLXY/CR/NUCL/ASTI/MEDS/GOVX/SNWV 精确吻合）。其余 30 只分两类：公司重组（SNA/AA/NEE/EVRG，Yahoo 延续前身序列而我们按新实体截断，是有意选择）与 **Yahoo 自身被 ticker 复用污染**（CVSA 的 Yahoo 首根 bar 是 1991-06-21，那是 ATGE/DeVry 的历史）。东财历史 K 线接口从本机被 IP 封锁，Stooq 加了 JavaScript 验证，akshare 的底层新浪日线 404，故只用 Yahoo。

**本版结果**: 名义价 bar 20,195,258 → 19,706,863（剔 2.42%）；干净轴 8,880 → 7,511，∩ 有清洗价格 = **6,074 可建模**（0.3.36 复核实测为 6,101 ∩，可建模池 6,086，以后者为准，见 §11）；2019 截面 3,671 只；日收益 std **170.6955 → 0.0433**，最大单日收益 **+49,999,900% → +998%**，`|r| > 1000%` 由 637 bar 归零。

① **早停标签改 rank**: `y_eval` 由 `raw fwd_long` 改为 `rank_cdf(fwd_long)`。动机与实证: raw 标签下单点对横截面 SST 的贡献无界 (一只 +9300% 的标的可贡献数万倍于中位股的平方和), 故此前需靠样本池门槛或市值加权压制; `rank_cdf` 是 (0,1) 均匀分布, zscore 后取值 ±1.73, 单点 y² 上限仅为均值的 3 倍, **贡献动态范围从无界压到有界**。实测 (2010-2019, 每 5 日抽样, 全普通股轴剔 253 污染): raw 标签下最小市值档独占 SST **58.74%**, 换 rank 后降至 **14.77%** (理想均匀 10%); "无门 + rank" 的偏离均匀度 **4.77** 已优于 "施 S2 门 + raw" 的 **6.36**。副效果: 训练损失本就用 `rank_cdf` (`y_mse`/`y_rsq`), 早停改 rank 后**选择目标与优化目标同口径**, 消除 0.3.29 起"加权 R² 升而等权 R² 掉 40%"的目标错位。代价: R² 语义由"解释收益方差"变为"解释排序方差", 丢失收益幅度信息; 与分组诊断(等人数分档, 本就纯排序)反而更一致。

② **S2 样本池门撤销**: 移除 `nominal close > $5` 与 `market_cap > $2 亿` 逐日门。原门是为保护 raw 标签的 R² 不被极端微盘主导, 该职能已由 rank 变换承担。更关键的是原门存在**内生筛选缺陷**: 被剔除的恰是价格/市值下跌的标的, 筛选方向与收益相关, 且逐日施加导致标的随市场周期进出 (实测两门合计通过率 2009 年仅 **57.0%**、2014 年 **69.1%**, 约 **21%** 标的年内进出池), 使模型在不同市场状态下看到不同构成的市场 —— 用户称之为"残缺语义"。撤销后日均标的由约 1970 回升至约 2400。**253 排除清单保留** —— 那是数量级错误的坏数据 (如 DGLY 市值记 1.02 万亿), rank 变换只能压制真实极端收益, 压不住错误价格序列 (其 fwd 收益本身是假的, rank 后照样排在两端)。

③ **标签窗回归 10/20**: `SHORT_HORIZON 5→10`、`LONG_HORIZON 10→20`, 回归 A 股 faithful 母版口径, 撤销 0.3.32 的 5/10。`VAL_TAIL_TRIM_DAYS = LONG_HORIZON + 1` 自动回升至 21 (验证日约 240 → 230)。依据: 0.3.33 的 v0333 消融在 lookback 10/20/30/45/60 上均未改善 α 增量 (恒在 0.0011–0.0022), 且分组单调性经 bootstrap 检验其标准误达 **0.270**、10 候选中 6 个 95% CI 跨 0, **单年 50 期样本无法区分任何配置**; 故窗口维度的探索收敛, 回归母版以恢复跨市场可比性。

④ **调仓周期与标签窗解耦**: 分组诊断保持 `hold_short=5` / `hold_long=10` 交易日持有, **不再从 `FM.SHORT/LONG_HORIZON` 派生**, 改为独立常量 `DIAGNOSTIC_GROUP_MODE_STEPS = {hold_short: 5, hold_long: 10}`。因此本版早停指标 (20 日排序) 与回测持有期 (5/10 日) 为**不同口径**, 报告与解读时不得混用: 早停回答"模型能否排序 20 日收益", 分组回答"按该排序做 5/10 日调仓的经济结果"。

⑤ **判据修正 (方法教训)**: 0.3.33 期间曾把事后按市值三分档挑出的"中盘 ρ"当作主判据, 该指标系 agent 自行构造、非 SPEC 亦非业界标准, 且经 bootstrap 证明不可靠 (标准误 0.270, 跨候选极差仅 0.813 ≈ 3 个标准误, 多数 CI 跨 0)。**主判据改为 240 交易日量级的读数**: `r2_alpha_incr` 及其随 epoch 走势、IC/RankIC 均值与 t 统计量; 分组结果降级为参考, 报告时必须附 bootstrap 置信区间。单年 50 期的分组数字不具区分能力。

**双标签窗口缩短、字段去数字化与两变体早停对照（用户 2026-09-01，0.3.32）**: 用户授权把预测窗口从 `short/long = 10/20` 缩短为 `5/10`，并把代码中所有 horizon 绑定的标识符改为不含数字的形式（`alpha_ic10/alpha_ic20 → alpha_ic_short/alpha_ic_long`，`alpha_rankic10/20 → alpha_rankic_short/alpha_rankic_long`，局部变量 `fwd10/fwd20/raw10 → fwd_short/fwd_long/raw_short`，掩码 `ic10_mask/ic20_mask → ic_short_mask/ic_long_mask`，聚合键 `ic20 → ic_long`），理由是常量改值后带数字的字段名会与实际语义脱钩、令下游报告与审计脚本静默读错。`VAL_TAIL_TRIM_DAYS` 同时由硬编码 `12` 改为派生式 `LONG_HORIZON + 1`。分组诊断退役 `month_end`，只保留 `5 日` 与 `10 日` 两档，分别对齐 `SHORT_HORIZON` 与早停口径；诊断脚本 `cn_us_market_cap_distribution.py` 与 `audit_logcap_round_v0331.py` 的已实现波动窗口与字段名同步降为 `vol10`（主档）/`vol5`（辅档）。模型结构、六维特征、16α+16risk、rank-CDF 标签形式、损失公式、Adam 1e-4、clip15、200 ep、patience20 与 FP32 全部不变；用户明确裁定**不优化 best_epoch 选点逻辑**（patience 取平台最大值是业内常规），也**不改 `[1,alpha_mean,16risk]` 回归结构**（该结构是 `r = beta*lambda + alpha` 的模型理念约束，alpha 折为一列是设计而非缺陷）。

本版授权的验证训练为**两个并列变体**，除早停口径外全部一致，用于在新窗口下重测市值调整的作用：`h10_equal_r2`（早停用 raw `fwd_long` 的逐日等权 L2 R²，回到 0.3.29 之前的口径）与 `h10_logcap_r2`（早停用 T 日 `log1p(cap/median)` 加权 WLS R²，延续 0.3.29）。两者共享同一 suite 与同一份 pack（pack identity 不含 ablation，由 `PACK_OWNER` 单写者建一次，另一变体只读校验后复用），checkpoint / serving / diagnostic / log 根按 candidate 完全隔离，禁止交叉复用；每 epoch 都必须同时记录两种 R²，只有本变体的那个参与早停与 checkpoint 选择。

**执行方式为并行，不是串行**：两变体之间无 warm-start 依赖、无产物依赖，唯一共享资源是只读 pack，因此在 2×H20 上 `h10_equal_r2` 钉物理 GPU0、`h10_logcap_r2` 钉物理 GPU1 同时训练（`CUDA_VISIBLE_DEVICES` 逐 lane 重映射，与既有 `run_r3_2019_daily_ablation_h20.sh` 的四 lane 模式同源）。共享前置（数据门 / 双变体 selftest / KNN parity / pack / smoke）在 lane 之前串行执行一次；0.3.31 的「单候选只占 GPU0、GPU1 保持空闲」只适用于单候选轮次，不得套用于本 A/B 轮。

**★ 训练前置门（用户 2026-09-01 明确）**: 本版的代码/契约变更（窗口、命名、schema、分组档、A/B 变体骨架）已完成，但 **两个变体的训练必须等到数据污染修复与美股常规样本池筛选落地、且细节调整到位之后才允许启动**。数据污染指 126 个价格/市值数量级异常标的与 69 组 138 个重复证券线（r3 实测占 G01 权重 39%、贡献该组收益 83%）；样本池筛选指 nominal 价格 > $5（必须用 `fmp_us_acs_eod_nominal_1d_close`，用复权价会放过 90% 污染标的）与市值 > $2 亿。在此之前启动的任何 r4 训练都不构成有效证据，其绝对水平与变体间对照都不得作为结论依据。

> 执行记录：2026-09-01 曾在数据修复前误启动 `h10_equal_r2` 与链式 `h10_logcap_r2`，已在训练早期（KNN parity 阶段）终止并确认两张 H20 显存归零，未产生任何 checkpoint / diagnostic / 报告产物；该次运行不计入证据链。

**H20 最终执行口径（用户持续目标，0.3.31，覆盖 0.3.29 的 5000 Pro 硬件文字）**: 本轮唯一执行入口改为 `run_r3_2019_common_cap_h20.sh`，运行于资产 001 的授权 GPU Pod。启动前必须证明环境中恰有两张 NVIDIA H20、两卡均无 compute 进程、个人 Lakebase 项目/`.venv`/`.data` overlay 与部署配置正确，并把启动器、trainer、factor、reporter、DQ validator 和 SPEC 的 SHA 写入环境审计。由于只有一个 `daily/2019/S1/common_logcap_r2` 候选，训练固定映射到物理 GPU0，GPU1 不并发其他任务；这只改变调度，不改变浮点精度、随机种子、optimizer、resume/checkpoint 或任何研究口径。旧 5000 Pro 启动器保留为历史执行证据，不得用于本轮启动。

**数据适配决策 (用户 2026-07-10 裁定)**:

> **LEGACY 边界**：下表 amount/vwap/turnover 行只记录 0.3.12 及更早的数据适配决策，不是 0.3.13 训练输入；当前唯一训练口径见“特征与训练对齐授权”及 §4。

| 适配项 | abcm r2 (A 股) | us_abcm (美股) | 来源 |
|---|---|---|---|
| 数据源 | 米筐 ricequant | 生产主源=FMP 日频；缺失事实按需接 SEC/交易所/FINRA 官方日频源；WRDS/CRSP 只作抽样对照，不进入生产 DAG | [用户 2026-08-25 0.3.2 裁定] |
| 价格口径 | 后复权 (adj_factor) | 当前特征只消费 FMP full split-adjusted OHLC × 现金全收益 `F^cash_t`；FMP provider VWAP 禁用；标签与组合结算不在当前阶段 | [用户 2026-08-27 0.3.12 裁定] |
| volume / amount | A 股后复权量价配对 | V 取 FMP non-split-adjusted 实际成交股数；A 无源生字段，明确按 `OHLC4_adjusted×V_actual` 构造代理，不冒充真实逐笔成交额 | [用户 2026-08-27 0.3.12 + FMP 缺口] |
| vwap | (O+H+L+C)/4 | 禁止使用 FMP provider VWAP；由本地 `A_proxy/V_actual` 计算，数值等于调整后 OHLC4，零成交量时 NaN | [用户 2026-08-27 0.3.12] |
| turnover | 成交额/流通市值 | `V_actual×OHLC4_nominal/marketCap`；分母为实际总市值而非流通市值，不使用现金调整价 | [用户 2026-08-27 0.3.12 + FMP 限制] |
| universe | A 股全市场 (宽留存) | raw/source-normalized matrix 全覆盖；训练/回测/实盘在各 T 时点选 NYSE/NASDAQ/NYSE American 主上市普通股并按配置逐日处理非普通证券、penny、OTC、Chapter 11、halt/long-halt 与退市后状态 | [用户 2026-08-25；阈值参数化] |
| 交易日/session 轴 | RiceQuant 中国市场交易日 | FMP 三所各自 `工作日 - isClosed=True`，全市场取三所并集；早收市保留 | [用户 2026-07-14 方案 1] |
| serving 期 | 2018-2026 (2017 pre-roll) | 2020-2026 (2019 pre-roll) | [用户裁决 + r3 年链等价迁移] |

**依赖数据集**:

| 数据集 | 说明 | 状态 |
|---|---|---|
| WRDS/CRSP CIZ 2.0 schema snapshot | 可选只读探测；仅用于抽样对照 FMP/本地因子、收益与退市口径 | **NON-PRODUCTION / NON-BLOCKING**：公共数值候选37条，固定随机20条与全候选均PASS，但只覆盖IBM/MSFT；无凭证或MFA不影响生产DAG |
| CRSP broad raw families | 仅在研究对照需要时按最小样本获取，不建设为每日生产依赖 | **OPTIONAL AUDIT**：不得作为训练、回测或实盘的唯一事实源 |
| FMP `us_acs_eod` | 美股日度 provider-adjusted OHLCV+vwap | **RAW/MATRIX PASS / NEW FEATURE RESTRICTED**：OHLC 与 volume 均为 split-adjusted；provider VWAP 已发现与 OHLC 价格尺度不稳定，0.3.12 起禁止进入 US ABCM 新特征；raw 仍原样保留用于审计 |
| FMP `us_acs_mkt_cap` | 美股日度总市值 (historical-market-capitalization) | **RAW PRESERVED / REPAIR MATRIX PASS**：provider 历史值原样保留；修复层仅改有双边 implied-shares 锚点证明的十进制错位，其余异常区间 NaN；5,000 行上限、ticker 永久身份、ADR 单位与 share-class issuer 重复仍是显式局限 |
| FMP `us_acs_info` | 旧冻结 snapshot 与启发式普通股过滤 | **LEGACY / SUPERSEDED FOR CURRENT SNAPSHOT**：旧 7,897-symbol 口径只读；当前宽主表改由完整 `profile-bulk` 四分片合并 `delisted-companies` 构建 |
| FMP `us_security_master_snapshot` / `us_security_profile_snapshot` | 当前宽证券主表、分类与身份字段 | **CURRENT SNAPSHOT BUILT / NON-PIT**：23,018 symbols；落地 ETF/fund/ADR/active/common-candidate/listed/delisted/CIK/CUSIP/ISIN 等 14 张矩阵，不能回填历史 |
| FMP `us_exchange_calendar` | 三所休市/早收市稀疏事实与查询 provenance | **PASS**：711 条稀疏事实与 manifest/market-hours sidecar；session matrix 覆盖 2005-01-03—2026-08-25 |
| FMP `us_acs_lifecycle_event` | FMP filing 索引 + SEC accession 原文的 PIT 研究线 | **REVIEW AUTHORIZED / BUILDING**：SEC User-Agent、exact-SHA append-only review、`pit_warning` 与四张 matrix 口径均已确认；正式 raw/matrix 仍须实际 PASS |
| FMP `us_acs_dividend_event` | 现金分红事件 | **RAW / CASH MATRIX PASS**：143,208 条、3,086 symbols、2005-01-03—2026-08-25；145 条 provider 日期顺序矛盾与 167 条非 session ex-date 已按授权隔离/向后映射，不删事件、不改 `adjDividend` |
| security master history | 永久 security ID、ticker/名称/交易所/证券类型有效区间 | **CURRENT SNAPSHOT BUILT / PIT HISTORY GAP**：当前 FMP 主表 23,018 symbols；CIK 只能标识 issuer，不能替代 share-class/permanent security ID |
| nominal EOD | 未复权 OHLCV，用于实际成交量、历史 penny 判定与复权锚点 | **RAW/MATRIX PASS**：20,196,844 行、7,659 symbols、2005-01-03—2026-08-25；open/high/low/close/volume 五矩阵已建，V 明确作为实际成交股数；provider 不提供该 endpoint 的 amount/VWAP |
| listing/trading status | 主上市、OTC 迁移、Chapter 11、halt/suspend、恢复、退市状态 | **[缺]**；缺 bar 不得直接解释为停牌或退市 |
| FMP `global_split_event` | `splits-calendar` 全市场比例事件；拆股/反拆、股票股利、spin-off、rights、bonus、ADR change | **PASS**：2005—2026 共 71,774 行、22 个同 schema 分区、完整事件键无重复；日更实测单窗口 43 行 |
| 本地 split/share adjustment | 事件累计 `..._adj_factor` / `..._volume_adj_factor`；价格对校准 `..._adj_factor_price_implied` / `..._volume_adj_factor_price_implied` | **BUILT / TWO-LINE AUDIT**：事件线保留可解释性；价格对线直接对齐 FMP adjusted/nominal，二者均不冒充全市场 WRDS 证明；ticker 复用异常仍需永久证券 ID 隔离 |
| distribution history | 现金/特别/股票分红、拆股/反拆、送股、rights/配股、并购换股 | **PARTIAL**：FMP 现金分红 raw 已 PASS；现金 total-return 本阶段闭合；退市价值、换股对价和无法定价的非现金分配仍缺 |
| delisting value/return | 退市原因、最后交易日、终止现金/换股对价、`DLRET/DLRETX` | **[缺]**；FMP 无 CRSP `DLRET` 等价 endpoint，替代估计必须另名并显式标注 |
| shares history | outstanding shares、float shares、价格/股数/成交量累计复权因子 | **PARTIAL / MATRIX BUILT**：已建 `marketCap/close` 隐含日度总股本、当前 outstanding/float/free-float 快照和两套量股因子；真实 PIT 历史 outstanding/float shares 仍缺 |
| FMP `global_index_info` | `index-list` 当前全部全球指数目录严格快照；每次原子 replace；已退出当前目录的标的只在既有 EOD raw 中保留，不伪装成当前目录成员 | **RAW PASS / CURRENT SNAPSHOT**：2026-08-26 共 425 个唯一 symbol |
| FMP `global_benchmark_eod` | `global_index_info` 全部 symbol ∪ 显式 `SOXX` 的日度 OHLCV/change/changePercent/vwap；manifest 标注 SOXX=`etf_proxy/phlx_semiconductor_proxy` | **RAW/MATRIX PASS**：426/426 symbols、1,082,297 行、0 空响应、0 错误；八字段 matrix 均为 4,627×426 |
| FMP `global_benchmark_dividend_adjusted_eod` | `^IXIC` 与 `SOXX` 的 FMP `historical-price-eod/dividend-adjusted` OHLCV；仅作双基准总收益消费 | 2026-07-17 新增；2010-01-01 至动态水位 |

**是否废弃**: 否。

## 2 经济逻辑

量价时序包含收益形成过程在不同时间尺度上的投影。当前数据阶段从同一套日度复权量价矩阵构造两条 faithful 输入：daily 使用最近 30 个官方 session，weekly 使用最近 150 个官方 session；两者均按连续 5-session 块保留周内日线形态，不聚合成周 K。ResNet1D 前端做块内局部形态提取，双向 GRU 汇聚窗口内序列上下文（窗口内全为 ≤T 历史，无未来信息）。

ABCM 框架核心经济假设 (与 abcm_research 一致): 个股收益可分解为 `Ret = α + β + ε`; alpha 头直接吃个股自身序列表征 (特质信息), risk 头经 ASTGNN 截面交互吸收系统性/风格共动; 联合损失让 alpha 学方向 (MSE)、alpha+risk 共同学解释力 (R²)、因子间正交 (L_orth) 剥离冗余。终端因子 = alpha 头均值跨 seed 等权。

美股与 A 股的市场结构差异对模型的影响:
- 美股市场制度更成熟 (T+0 交易、无涨跌停), 量价形态更连续, 短周期噪音可能更低
- 美股 universe ~5000 活跃标的 vs A 股 ~5000, 截面宽度相当
- 0.3.13 的模型输入固定为四个 cash-total-return-adjusted OHLC、non-split-adjusted actual volume 与由四价直接求均值得到的 cash-adjusted OHLC4。amount/VWAP/turnover/marketCap 不属于模型特征或训练依赖；volume=0 且四价有效时 OHLC4 仍保持有限。

失效条件:
- 交易制度/流动性结构变化使历史量价形态失稳
- 单数据集单结构的信息上限 (与 abcm 一致)
- 训练资源不足导致口径漂移或 loss 发散

## 3 参数词汇表

> 来源标记: `[继承 abcm r2]` = 与 abcm r2 忠实复刻口径一致; `[用户裁决]` = 用户批准口径; `[FMP 限制]` = 因数据源限制的适配; `[假设]` = 待证。

### 3.1 数据表示

| 参数 | 当前值 | 单位 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|---|
| `feature_paths` | `daily, weekly` | 路径 | 共用同一日度复权量价底座；均不聚合周 K | [用户 2026-08-27 + 继承 abcm faithful] | 两套特征集 |
| `diagnostic_feature_path` | `daily only` | 路径 | 0.3.22 的 2019/S1 超参消融不得启动 weekly；不改变正式模型仍有 daily/weekly 两路径的定义 | [用户 2026-08-31] | 把当前算力全部用于 US daily 单因素比较 |
| `daily_geometry` | `lookback=30, group_size=5, sequence_steps=6` | 官方全市场 session | 最近 30 日按 6×5 正序分块 | [继承 abcm daily faithful] | 输入 [N,6,6,5] |
| `weekly_geometry` | `lookback=150, group_size=5, sequence_steps=30` | 官方全市场 session | 最近 150 日按 30×5 正序分块 | [继承 abcm weekly faithful] | 输入 [N,30,6,5] |
| `d_in` | `6` | 维 | 纯量价，字段顺序不可漂移 | [用户 2026-08-29] | open/high/low/close/volume/ohlc4 |
| `session_axis` | `fmp_us_all_market_trading_calendar_1d_is_open` | 日 | 支持 matrix，不进入 `d_in` | [用户 2026-07-14 方案 1] | 5 张物理输入矩阵公共行轴；ohlc4 内存派生 |
| `price_norm` | `÷ 各路径窗口末日 clean total-return-adjusted close` (0.3.35; **0.3.37 起该价格在消费层由 `清洗名义 close × total_return_adj_factor` 现算**, 数值不变) | - | open/high/low/close/ohlc4 五个价格型通道统一；volume 保持原值 | [继承 abcm faithful + 用户 2026-08-29] | 相对价格形态 |
| `volume_repr` | `fmp_us_acs_eod_clean_1d_volume` (0.3.35) | 股 | 当日实际成交量；不乘复权因子，不消费 split-adjusted full volume；掩码与清洗四价完全一致 | [用户 2026-08-27/29 + 0.3.35] | 第 5 通道，保持原值后进入位置级 scaler |
| `ohlc4_repr` | `(open_adj+high_adj+low_adj+close_adj)/4` | 调整价 | 直接由四价派生；与 volume 是否为 0 无关；不经过 amount/V | [用户 2026-08-29] | 第 6 通道 |
| `forbidden_feature_inputs` | `amount, provider_vwap, vwap_proxy, turnover, marketCap` | - | 不进入六维特征、scaler、模型或训练 loss。**0.3.35: marketCap 亦不再作为任何权重** —— 早停 R² 与分组净值一律等权，market cap 仅保留为 SST 归因等只读诊断维度 | [用户 2026-08-29；0.3.29；0.3.35] | 防止把旧 r2 身份静默复用；市值彻底退出加权 |
| `feature_identity` | `us_abcm_r3_ohlcv_ohlc4_ex_atri` | - | 新 pack/scaler/checkpoint/serving identity；绑定研究剔除规则，禁止复用 0.3.13/r2 权重 | [用户 2026-08-29] | fresh round |
| `scaler` | daily `(30,6)`、weekly `(150,6)` 位置级均值中心 MeanAD±7.5·MAD 截尾 + zscore | - | 两路径独立拟合，非 per-feature | [继承 abcm faithful] | 预处理 |
| `preprocess_anchor` | `< 2019 全样本` | - | 相对 A 股 `<2017` 随首个预训练年平移两年；不含 2019 pre-roll | [用户 2026-08-29 + A 股等距迁移] | scaler 拟合窗, 防前视 |
| `fillna_value` | `0` | - | 模型 scaler 后处理保持不变；raw→matrix 日历修复禁止 ffill/bfill/interpolate/日期平移 | [继承 abcm r2] | 缺失处理 |
| `history_window_bars` | `3000` | 官方 session bar | 不得因数据缺口下调 (P13) | [继承 abcm r2 + 方案 1] | matrix 拉取窗 |
| `universe` | 历史主上市普通股 broad master ∩ PIT eligibility；保留后来退市股，逐日排除非普通证券、penny、OTC、Chapter 11、停牌/长期停牌和退市后状态 | - | security master、eligibility、train/eval/serving mask 三层分离 | [用户 2026-08-25] | 避免幸存者偏差、身份污染和不可执行样本 |
| `research_excluded_symbols` | `[]` (0.3.35 退役) | symbol | **0.3.35: research 层清单整体退役**。原 538 只硬编码清单实测 286 只 (53.2%) 名义价完全干净 (AIG/ABEO/AAIC 等), 判据把市值层错误与价格层错误混在一张表; 职能上移到 matrix 层的有原则判据 (身份层剔 SPAC/ADR/不流动, bar 层剔 pre-listed/垃圾价/尖峰/接缝)。双层排除会对这 286 只二次误剔 | [用户 2026-08-29，0.3.14；0.3.35 退役] | 防止已确认的 FMP 十进制错位与真实分红叠加污染训练 |
| `security_identity_rule` | `SecurityType=equity ∧ SecuritySubType=common ∧ ShareType=ordinary ∧ US-incorporated` 或等价官方证据 | - | ETF/ETN/fund/ADR/ADS/warrant/right/unit/preferred/debt/test 全排除；ticker 后缀/名称只作候选，不能单独成为正式事实 | [用户 2026-08-25] | 历史普通股身份门 |
| `universe_v0338` | **matrix 层池投影** —— factor 直接取 `fmp_us_acs_eod_mdl_1d_close` 的 columns 作股票轴, 不再自行施加身份门与支持区间。池定义 = `fmp_us_security_static_is_modelable == 1` (身份轴==1 ∩ 有 listedDate ∩ **支持区间内**至少一根清洗价格 bar) | NON_PIT | universe 职能已整体下沉 matrix 层 (0.3.38): 上游身份轴剔未并购 SPAC 1,100 只 / provider 漏标 ADR 与 OTC 外国股 34 只 / 既薄又常无成交 159 只; 池层再施加 `[max(listedDate, 轴起点), delistedDate]` 统一支持区间。**已退市证券保留** —— 轴内占 32.8%, 整体剔出会引入生存者偏差 | [用户 2026-09-03] | 身份轴 7,511 → 候选 6,086 → 剔「支持区间内无 bar」33 只 → **可建模池 6,053**。★ 三个数字的区别: 6,086=候选 (清洗价格里有该列, 列可能全 NaN) · 6,074=再要求全轴任意处有非 NaN 价格 (0.3.36 曾用) · **6,053**=再要求支持区间内有 bar (0.3.38, 唯一与「只存在于 IPO→退市区间内的数据」自洽的定义) ★ **0.3.41**: 池定义已整体移交 gild, 现值 7,042; R1 关闭后上市边界不再取自 FMP `listedDate`。 |
| `diagnostic_universe_v0329` | 当前 `is_primary_common_non_adr==1` ∩ 当前 listed/delisted 支持区间 ∩ `symbol!=ATRI` | NON_PIT | 0/NaN 身份 fail-closed；listedDate 必须存在；仅限 `daily/2019/S1`，不得 formal | [用户 2026-08-31] | 本轮只保留正股并减少 ticker 复用污染 |
| `penny_threshold` | `runtime parameter; default=unset` | USD | 不进入 raw/matrix 构建；启用时用 T 日名义未复权 close 判定 T+1，值与 enabled 状态必须进入 run identity | [用户 2026-08-25；参数化] | 可选低价股逐日 eligibility |
| `new_listing_min_sessions` | `runtime parameter; default=unset` | 官方 session | 不进入 raw/matrix 构建；模型的 150-bar 特征可用性与额外上市冷却期分离，启用值进入 run identity | [用户 2026-08-25；参数化] | 可选新股 eligibility |
| `long_halt_threshold` | `runtime parameter; default=unset` | 连续官方 session | 不进入 raw/matrix 构建；active halt 事实仍立即禁买，long-halt 计数只基于权威状态，启用值进入 run identity | [用户 2026-08-25；参数化] | 可选长期停牌 eligibility |
| `chapter11_policy` | 最早公开 SEC 8-K Item 1.03/等价官方事件后严格下一 session 起永久禁入并尝试退出 | event | 公告日仅作 T 日信息；若无合法退出窗口则保留 pending/终止结算，不伪造成交 | [用户 2026-08-25] | 破产股票池过滤 |
| `otc_migration_policy` | 最早公开转板/摘牌通知后严格下一 session 尝试退出；主板生效日起永久 non-primary | event | OTC 价格可用于退市价值/DLRET，但不得重新进入主板 universe | [用户 2026-08-25] | OTC 迁移与终端价值 |
| `feature_adjustment` | **0.3.35**: OHLC=`清洗名义 OHLC × 自建全收益因子`；V=`清洗成交量`；OHLC4=`mean(O,H,L,C)`。复权因子 = 自建 split 事件因子 × 自建现金分红因子, **不再继承 provider 的 full close**。**0.3.37: 该乘法由 `cmd_build_pack` 在消费层执行** (matrix 只提供名义价与因子两个事实, 不出预复权价) | - | 只依赖清洗后四价与成交量；amount/VWAP/turnover/marketCap 全部退出 | [用户 2026-08-29；0.3.35] | daily/weekly 新特征身份，禁止复用 legacy scaler/checkpoint |
| `knn_availability` | 过去 240 日 `close.ffill().pct_change(fill_method=None)`, 相关最高 30 个同伴的 fwd10 非退化 | - | 数值 y_neu 不进 Stage-1 loss, 仅其 finite availability 进训练门 | [对齐 abcm r3] | server literal 样本域 |
| `feat_day_available` | `[open,high,low,close,volume,ohlc4]` 各自 `ffill(limit=5)`，用 `<2019` 固定 MeanAD 标准化后末日任一维非 0 | - | serving 可用；不得读取 forward label | [用户 2026-08-29 + A 股过程对齐] | 特征准入 |
| `label` | `rank_cdf(fwd_total_ret_short)` / `rank_cdf(fwd_total_ret_long)`；**早停目标 0.3.34 起亦为 `rank_cdf(fwd_long)`** (与训练损失同口径); pack 另存 `y_eval_raw = raw fwd_long` 仅供 IC 旁路 | 0.3.34: short=10, long=20 | 标签**形式**与 A 股 faithful 一致（双标签 + rank-CDF + raw 早停），**窗口**自 0.3.32 起偏离母版；0.3.29 只改验证经验分布的观察权重，不改目标值 | [用户 2026-08-29 + 0.3.29 + 0.3.32] | 训练对齐 |

### 3.2 编码器 (对齐 abcm r3 faithful weekly 骨架)

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `encoder_type` | `gru` (ResNet1D+双向GRU) | - | [继承 abcm r2] | 循环核心 |
| `resnet_out_channels` | `16` | >0 | [继承 abcm r2] | ResNet1D 前端输出通道 |
| `resnet_blocks` | `1` faithful valid 块: k3→ELU→k3 + shortcut k5, 无 BN/bias | 5 宽精确塌到 1 | [对齐 abcm r3] | ResNet 内部结构 |
| `rnn_hidden_dim` | `64` | >0 | [对齐 abcm r3] | GRU 隐层 (输出 128=64×2, 无 projection) |
| `diagnostic_hidden_grid` | `32, 64, 128` | 64 为 baseline；32/128 各自只改 hidden 宽度，仍为双向 2 层 out-last GRU | [用户 2026-08-31，0.3.22] | 检验弱信号容量不足与容量过剩 |
| `rnn_layers` | `2` | >0 | [继承 abcm r2] | GRU 层数 |
| `bidirectional` | `true` | 窗口内 ≤T 无泄漏 | [继承 abcm r2] | 双向 GRU |
| `gru_dropout` | `0.1` | [0,1) | [继承 abcm r2] | 层间 dropout |
| `diagnostic_dropout_grid` | `0, 0.1, 0.2` | 0.1 为 baseline；不得改变层数或增加其他正则项 | [用户 2026-08-31，0.3.22] | 检验美股短寿命噪声是否需要更强层间正则 |
| `gru_pool` | `out[:, -1]` | 不用 `h_n` | [对齐 abcm r3] | faithful 双向 GRU 输出 |
| `projection` | 无 | 128 维直接进双头 | [对齐 abcm r3] | 禁止 128→64 proj |
| `n_alpha` / `n_risk` | `16` / `16` | 对称 | [对齐 abcm r3] | 32 个弱因子 |
| `diagnostic_head_grid` | new=`(8,8)`；frozen reference=`(16,16)` | `alpha_count == risk_count` 为结构铁律；16/16 读取 v0.3.21 历史产物且不重训；12/12、24/24 撤销 | [用户 2026-08-31，0.3.25] | 用最小必要训练复验减容，并以 A 股母版宽度作冻结锚点 |
| `risk_head` | `astgnn` (非对称 `m1·m2ᵀ`, 去自环 + risk 空间残差) | - | [对齐 abcm r3] | 截面交互 |
| `alpha_head_bn` | 裸 Linear + 手工截面 zscore | - | [对齐 abcm r3] | alpha 头结构 |
| `weight_init` | Conv=Kaiming normal(fan_out/relu)；GRU weight=orthogonal、bias=0；head Linear=Xavier uniform、bias=0 | 与 A 股 faithful 逐参数同构 | [对齐 abcm r3] | 初始化 |

### 3.3 损失与口径 (继承 abcm r2 定型 recipe)

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `L_mse` | `F.mse_loss(alpha_mean, zscore(rank_cdf(fwd_total_ret_short)))` | 标准 MSE | [对齐 abcm r3 形式；窗口见 0.3.32] | alpha 学短周期方向 |
| `L_r2` | L1 相对残差 `Σ|resid|/Σ|y|`, 回归列 `[1, alpha_mean, 16risk]`, y=`rank_cdf(fwd_total_ret_long)` | - | [对齐 abcm r3 形式；窗口见 0.3.32] | alpha+risk 学解释力 |
| `L_orth` | `0.5·mean(corr²)`, 作用全 32 因子含对角 | λ_orth=0.5 | [对齐 abcm r3] | 因子正交 |
| `rankic_weight` | `0` (L_rankic 关) | - | [继承 abcm r2] | 定型口径 |
| `turnover_penalty` | 无 | - | [继承 abcm r2] | — |
| `short_horizon` / `long_horizon` | `10` / `20` | 0.3.32 曾改 5/10, **0.3.34 回归 A 股 faithful 母版 10/20** (用户 2026-09-02) | [用户 2026-09-01，0.3.32] | 双标签窗；缩短后代码内所有 horizon 绑定字段名一律用 `short`/`long`，禁止再出现带数字的 `ic10`/`ic20` 式命名 |
| `val_metric` | **`rank_cdf(fwd_long)` 的逐日等权 L2 R²** (0.3.34)。log1p 市值加权变体撤销 (0.3.34) 并于 **0.3.35 从代码整体删除** —— 其动机(压制 raw 标签下微盘对 SST 的支配)已由 rank 变换承担, 且加权无可交易对应物; 不再计算、不再记录 `faithful_r2_logcap` | 两者回归列均为 `[1,alpha_mean,16risk]`；逐日有效值不少于 30；val 年末裁尾见 `val_tail_trim` | [对齐 abcm r3；用户 2026-08-31 + 2026-09-01] | 在新窗口下重测市值调整对早停选型的作用，不动模型/训练 loss |

### 3.4 训练

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `learning_rate` | `1e-4` Adam 固定 | - | [继承 abcm r2] | 优化器 |
| `diagnostic_learning_rate_grid` | `5e-5, 1e-4, 2e-4` | Adam 其余设置不变；1e-4 为 baseline | [用户 2026-08-31，0.3.22] | 区分弱信号稳定学习与快速适应 |
| `grad_clip_norm` | `15` | - | [继承 abcm r2] | 梯度裁剪 |
| `max_epochs` | `200` | 工程上限 | [继承 abcm r2] | 防死循环 |
| `early_stop_patience` | `20` | - | [继承 abcm r2；用户 2026-09-01 明确不优化选点逻辑] | 早停 |
| `val_tail_trim` | `LONG_HORIZON + 1`（派生, 0.3.34 起 = 21） | 0.3.32 曾 = 11 | [用户 2026-09-01，0.3.32] | 前视纪律。`_forward_returns` 定义 `out[t]=close[t+h+1]/close[t+1]-1`，标签完全落在验证年内需 `t+h+1<=L`，故末尾恰好 `h+1` 天不可用。前视守卫 `t+LONG_HORIZON+1>val_year_last_t → y_eval=NaN` 已按此条件精确执行，且被置空日经 `val_metric_mask` 与 `val_eligible` 整天跳过；旧值 12 因小于 `h+1` 而始终不生效（实测 2018 年 251−21=230 = `effective_days`）。改派生式后数值行为等价、自文档化，并防止未来被设成 `> h+1` 而真正丢失有效验证日 |
| `early_stop_min_epochs` | 无 | patience 从 ep1 开始 | [对齐 abcm r3] | faithful 早停 |
| `train_window_years` | `10` | - | [继承 abcm r2] | 滚动训练窗 (serving 2020 → 训练 2009-2018 + val 2019) |
| `val_window_years` | `1` | - | [继承 abcm r2] | 验证窗 |
| `train_schedule` | `2019 cold-start pre-roll; 2020–2026 同 seed 前一年 checkpoint 强制 warm-start` | 年链连续, 缺前一年即 fail；2019 只可作为 2020 初始化来源 | [用户 2026-08-29 + r3 等价迁移] | 年度热启 |
| `checkpoint_years` | `2019–2026` | 8 年连续 | [用户 r3 对齐指令] | 正式年链要求 2019 五个预训练 checkpoint；当前超参筛选只生成选中 seed 的隔离诊断 checkpoint |
| `formal_years` | `2020–2026` | 2019 不产 serving/formal，不计入正式模型集合 | [用户 2026-08-29] | 正式发布边界 |
| `formal_n_seeds` | `5: [990203,3407,1729,1447,42]` | 顺序固定；不得被诊断模式改写 | [继承 abcm r2] | 正式 seed 集成宽度 |
| `diagnostic_seed_policy` | `S1=[990203] only` | 测试阶段禁止 S3/S5 或任意多 seed；seed 稳定性不属于当前消融目标 | [用户 2026-08-30，0.3.21] | 单 seed 筛选美股超参 |
| `epoch_shuffle` | 每个模型年以 canonical seed 初始化 NumPy RNG；每 epoch 对完整 train_idx 调用 permutation，再在 batch 内跳过不足截面日 | 禁止预先过滤日期或改用 `seed*100003+year` | [严格对齐 A 股 faithful] | 样本顺序 |
| `optimizer_lifecycle` | 每个模型年新建 Adam；跨年只 warm-start model state；同年 `.resume.pt` 才恢复 optimizer/early-stop/RNG | resume 优先 warm-start | [A 股 faithful + P14] | 年度边界 |
| `batch_size_dates` | `1` (每批 1 个交易日全截面) | - | [继承 abcm r2] | 截面损失域 |
| `precision` | fp32 | 全模型/损失 | [对齐 abcm r3 faithful] | 数值口径 |
| `stage1_train_resume_policy` | `disjoint_worker_ownership + verified_skip_existing + epoch_resume` | resume 优先 warm-start; 损坏/指纹漂移 fail-closed | [P14 + r3] | 多终端调度 |
| `artifact_schema` | `pack=8; checkpoint/resume=8; serving=5; epoch_metrics=v4; diagnostic_summary=5; group=3` | v0.3.29 pack 锁普通股轴、逐日身份支持 mask、修复市值和早停权重口径；**v0.3.32 因双标签窗口与字段命名变更再次全量升版**，旧 pack/checkpoint 即使 shape 兼容也禁止加载，旧 `epoch_metrics.v2` 必须被 reporter 显式拒绝而非按新语义解析 | [0.3.14 + 0.3.25 + 0.3.29 + 0.3.32] | 防股票轴、几何、结构、早停身份与**预测窗口**漂移 |
| `diagnostic_lookback_grid` | `20, 30, 60` sessions | group_size=5 不变，对应 4/6/12 个块；30 为 baseline；每种几何独立 scaler/pack | [用户 2026-08-31，0.3.22] | 检验快速信息扩散与较慢宏观/财报状态记忆 |
| `diagnostic_train_years` | `2019 only` | 当前阶段只训练 daily 与 seed `990203`；禁止 weekly、seed 扩展或自动进入 2020 | [用户 2026-08-31，0.3.22] | 首年学习能力测试 |
| `epoch_diagnostics` | `train_total/mse/rsq/orth + val_total/mse/rsq/orth + early_stop_R2 + 旁路 R2 + alpha_ic_short/alpha_rankic_short/alpha_ic_long/alpha_rankic_long + grad_norm_mean/max + grad_clip_rate + effective_days` | 只有当前变体的 R² 决定早停，另一口径与其余指标只记录、不反向传播；0.3.32 起字段名不含 horizon 数字 | [用户 2026-08-30/31 + 2026-09-01 + 经验池 ml_training_observability] | 拆解学习过程与市值调整的实际影响 |
| `diagnostic_inference_years` | `2019 only` | 标签仅用于后验评价；单 seed 产物标记 `selected_seed`；与 serving/formal 物理隔离 | [用户 2026-08-30，0.3.20] | 观察首个未见年份泛化能力 |
| `diagnostic_candidate_suite` | 9 个新训练 OFAT 候选 + 1 个冻结基线 | new=head 8/8 + 2 hidden + 2 dropout + 2 lookback + 2 lr；frozen=历史 16/16；所有非目标参数回到 baseline | [用户 2026-08-31，0.3.25] | 避免重复训练，同时维持逐参数可归因比较 |
| `structure_freeze` | `ResNet1D + BiGRU×2 + out-last + ASTGNN + faithful training loss` | 模块、连接、层数、池化、projection、16/16 宽度和训练损失全冻结；0.3.29 只对同一 faithful 验证回归施加市值观察权重 | [用户 2026-08-31，0.3.22/0.3.29] | 保证 US 仍属于 A 股 ABCM 同一模型族 |

### 3.4.1 2019 美股优化防线（0.3.25）

本轮参数方向以市场差异为先验、以实验结果为裁决。美股可在保证金账户内同日买卖，监管以日内保证金管理风险；A 股主板则采用普遍的日涨跌幅限制。美国 LULD 是针对异常波动的动态价格带与暂停机制，并非 A 股式逐日固定涨跌幅。因此先验上，美股日线价格信息可能更快被交易、短寿命噪声更多，但财报、利率与行业共同状态仍可能形成较慢记忆；这些只用于规定候选方向，不能替代 2019 配对诊断结果。依据：[FINRA Day Trading](https://www.finra.org/investors/investing/investment-products/stocks/day-trading)、[SEC LULD](https://www.sec.gov/about/divisions-offices/division-economic-risk-analysis/staff-papers-analyses/10mar17_moise_flaherty_luld)、[SSE Stock Trading Mechanism](https://english.sse.com.cn/start/trading/mechanism/)。

v0.3.19 的 daily 五 seed 均在 epoch 1 取得最佳验证 R²（`0.0606–0.0662`），随后训练 total loss 持续下降而验证 R² 下降，并于 epoch 21 因连续 20 轮未改善触发 patience。weekly 四个已完成 seed 同样是 epoch 1 最优，第五 seed 在 epoch 11 暂停。梯度均值约从 `0.8` 降至 `0.47`、clip 触发率始终为 `0`，说明当时没有梯度爆炸证据。但 A 股母版的训练目标本来就是 `MSE(alpha)+R²(alpha+risk)+orth(alpha+risk)`，验证则是 raw fwd20 的 faithful L2 R²；两个标量不相同，走势分离不能单独证明过拟合。daily 的 2019 后验单 seed IC20 均值为 `0.0137–0.0352`，也说明必须拆开观察损失分项、faithful 验证指标与最终 alpha 经济输出。

防线按以下顺序执行；当前候选全部只跑 daily/S1：

1. **母版对齐防线（最高优先）**：A 股 faithful R3 的 `[1, alpha_mean, risk heads]` raw-`fwd_long` L2 R² **回归结构**仍是唯一 early-stop 指标形式；训练损失、mask、shuffle、warm-start 与 optimizer lifecycle 都逐项镜像。禁止新增 alpha-only 早停、双 checkpoint 选择或替换正式验证指标。**0.3.32 已授权的两处偏离**：① 窗口 `10/20 → 5/10`；② 验证裁尾由硬编码 12 改为派生 `LONG_HORIZON+1`。除此之外不得再新增偏离。回归列固定为 `[1, alpha_mean, 16risk]` 是模型理念约束——alpha 头预测特质收益、risk 头分解共性波动，alpha 折为一列正因其为单一特质分量的集成估计，**不是待优化的缺陷**（用户 2026-09-01 裁定）。
2. **测量防线（不改变学习）**：逐 epoch 记录 train/val 的 `total/mse/rsq/orth`，并旁路记录 `alpha_pred` 对 fwd10/fwd20 的 IC/RankIC、有效截面数和 faithful val R²；这些旁路指标只帮助解释，不参与反向传播或 checkpoint 选择。
3. **时间防线**：2008–2017 训练、2018 验证、2019 后验诊断边界不变。2019 因反复用于选参，报告中固定标为 development set；候选冻结后才允许对未参与选择的 2020 做一次性确认，且该确认不等于自动开启正式年链。
4. **统计防线**：9 个新候选与历史冻结 baseline 按同日配对比较 faithful R²、IC/RankIC 和损失分项；用连续交易日 block bootstrap 估计差值区间，不以单个均值的小幅上升宣称改进。流动性、价格与覆盖年限只作评价分层，不加入六维输入。
5. **head 同宽受控消融**：任何候选都必须满足 `alpha_count == risk_count`。旧非对称 8/16、16/8 只记为不可采纳的结构破坏诊断；新 suite 只训练 8/8，并与历史冻结的 16/16 比较，不训练 12/12、24/24，也不重训 16/16。head 数是一个共同的分解维度参数，除同时改两侧为同一个 n 外，所有参数回到 baseline。
6. **其他参数严格单因素**：hidden 32/128 检验容量不足与过剩；dropout 0/0.2 检验短寿命噪声正则；lookback 20/60 检验快速信息扩散与较慢财报/利率/行业状态；lr 5e-5/2e-4 检验弱信号稳定学习与快速适应。GRU 层数、ASTGNN、损失权重、horizon、验证口径、clip、patience 和初始化不参与消融。
7. **选择边界**：先看 identity/DQ/P14 是否通过，再看训练分项和梯度是否具有学习能力，最后以 faithful val R² 与 2019 alpha IC/RankIC 的方向、一致性和 block-bootstrap 区间综合判断；不得只按一个最优 epoch 或单一均值选胜者。

`patience=20` 保持 A 股母版值不变：它只决定连续多少 epoch 没有刷新 faithful 验证 R² 后停止，最终恢复最佳 epoch。测试阶段无论候选好坏都不扩 seed；S1 结果只用于超参比较，不能证明 seed 稳定性，也不能取得 formal 资格。

### 3.5 终端合成与评价

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `formal_aggregation` | 每个 path 内 5 seed 的 `alpha_mean` 等权；daily/weekly 分别产出 path-specific formal | 禁止跨 path 混成一个无身份产物 | [继承 abcm r2 + 0.3.13] | 终端因子 |
| `diagnostic_aggregation` | 直接输出唯一 seed `990203` score | 必须标记 `selected_seed`，禁止写成 ensemble；不存在诊断多 seed 聚合，不具 formal 资格 | [用户 2026-08-30，0.3.21] | 超参筛选结果 |
| `diagnostic_group_modes` | `month_end + week_end`，各 20 组 | T 日信号、T+1 close 建仓；只覆盖 2019，G01 低分、G20 高分 | [用户持续目标 + P13] | 同时检查中低频经济排序 |
| `diagnostic_group_weight` | 组内按信号日 `log1p(cap/median_T(cap))` 归一 | 与市值加权早停改变经验分布的口径一致；不使用未来 cap | [用户 2026-08-31 + 0.3.29] | 降低微盘极端收益对组合诊断的支配 |
| `diagnostic_group_cost` | 单边 `0.0015`，首建/换手/年末清仓均计 | long/short 各承担本腿费用，long-short 承担两腿费用 | P13 | 输出 NET 研究净值 |
| `eval_horizons` | 月度 (G20/top5%, month_end, T+1) + 周度 (5日, T+1) + IC20/IC5/ICIR/胜率 | P13 NET 口径 | [r3 当前统一口径] | 对比表 |
| `serving_granularity` | 年度硬切 (1/1 换 checkpoint, 全年冻结) | - | [继承 abcm r2] | 时变响应 |

### 3.6 运维

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `compute` | 本次 2019-only 诊断使用阿里云资产 001 GPU Pod（2×NVIDIA H20） | [用户 2026-08-30，0.3.16] | 堡垒机持久 PTY → 资产 001 ECS → 精确进入授权 Pod；Lakebase 个人代码/数据 overlay |
| `gpu_processes_per_card` | `2`，共 4 个 daily worker lane | [用户 2026-08-31，0.3.22] | GPU0/GPU1 各两个进程；lane 内候选串行，lane 间并行；所有候选只跑 seed `990203` |
| `current_common_cap_gpu_policy` | `GPU0: 1 process; GPU1: idle` | [用户持续目标，0.3.31] | 只适用于 `common_stock_logcap_r2_v0329/common_logcap_r2` 单候选；启动前仍核验两张 H20 均空闲，不沿用旧四 lane 消融调度 |
| `local_policy` | 本地只做静态、门禁、selftest 与短 smoke；完整候选训练经 cloud skill 上 H20 | [P14 + 用户 2026-08-31] | v0.3.19/v0.3.21 产物只读保留；新 suite 使用独立 identity |
| `compute_featurize` | RTX 5090 (¥3/h, 32 GB) 跑 seeds 990203/3407/1729 + RTX 4090 (¥1.87/h, 25 GB) 跑 seeds 1447/42；两实例共享同一 NFS `/home/featurize/work`（`nfs_addr` 相同），matrix / pack / `envs/aqh-5090` venv 开机即用，**零重传零重装** | [用户 2026-09-03] | 阿里云到期后的替代算力。**按卡分配互不相交的 seed** —— `_checkpoint_ownership` 用 `fcntl.flock`，跨 NFS 主机不可靠，不能靠它防两台同跑一个 seed |
| `cuda_mps` | **必开**。`nvidia-cuda-mps-control -d` + `CUDA_MPS_PIPE_DIRECTORY` / `CUDA_MPS_LOG_DIRECTORY`，须在启动 dag **之前** export（dag 用 `base_env = dict(os.environ, ...)` 传给子进程）。确认生效看 `pgrep -af nvidia-cuda-mps-server` 有输出 —— 只有守护没 server 等于没生效 | [实测 2026-09-03] | **同卡多 seed 并行的前提**。不开 MPS 时多进程是时间片轮转、kernel 互相排队：2 并发 0.92×、3 并发 0.91×（零增益还倒亏）；开 MPS 后真正共享 SM：2 并发 **1.336×**、3 并发 **1.615×** |
| `seeds_per_card` | 5090 = `3`（MPS）；4090 = `2`（MPS，只分到 2 个 seed） | [实测 2026-09-03] | 5090 实测阶梯（同一份活）: 单进程 74 s/ep → 2 并发 MPS 110.8 s → 3 并发 MPS 137.5 s，吞吐 0.01351 → 0.01805 → **0.02182 ep/s**。4090 独立复现 1.325×（98.5 → 148.7 s/ep），说明增益不是单卡偶然。**显存从不是瓶颈**（单进程占 21%，3 并发 64%），瓶颈是算力调度 |
| `throughput_metric` | **只用 ep 耗时判据，禁用 `nvidia-smi utilization.gpu`** | [教训 2026-09-03] | util 单进程报 74%、2 并发报 98%，但**无 MPS 时两者吞吐完全相同** —— 那 26% 的"空闲"不是自动可用余量。曾据 3 并发无 MPS 的 3.14× 减速就否掉并行，漏掉 MPS 这个前提，被用户纠正 |
| `billing_basis` | **墙钟计费，非卡时** | [用户 2026-09-03 裁定] | 总卡时与并发数无关，但墙钟被压缩即直接省钱。5090 三并发 + 4090 二并发把 5 seed 全链从单进程 13.1 h / ¥61 压到 **8.8 h / ¥41（省 34%）**。评估并发方案必须按墙钟算，不能只看"总卡时不变" |
| `mps_numerical_neutrality` | 已验证中立 | [实测 2026-09-03] | MPS 只改 kernel 调度，不改算法选择与归约顺序；`cudnn.deterministic=True` / `benchmark=False` 已设。实证: seed 990203 的 2022 跨越单进程→2并发→3并发三阶段，`best_R2=0.1733@ep4` 始终不变、patience 单调累积、无断点。且 resume 保存并恢复 **numpy / torch CPU / CUDA 全设备三条 RNG 流**（`train_r1.py:1729-1732`），故中途重启切换并发度不破坏可复现性 |
| `early_stop_observed` | 2019 冷启动 **58 ep**（best@38）；热启动年 **约 22 ep**（best@2-3） | [实测 2026-09-03] | 热启模型开局即接近最优，只改善 2-3 ep 就把 `EARLY_STOP_PATIENCE=20` 耗尽。每 seed 全链 = 58 + 7×22 = **212 个真实 ep**。★ **训练窗是固定长度滚动窗**：实测 `train.effective_days` 各年恒为 **2,516~2,518 日**，故 ep 耗时各年恒定（74~78 s）、各年 epoch 可直接相加。`validation.effective_days` 亦近乎恒定（**229~232 日**），故 R² 年际差异不是验证样本量造成的。**勘误**：初稿曾写 2021 为 3,022 日并归因于「每 ep 固定采样批数」，两者均错 —— 日数系从「逐年 +252 扩张窗」的假设推得而非实测。冷启动早停实测离散：990203 best@38/58 ep、1447 best@36/56、3407 best@28/48（**48~58 ep**），而三者 best_r2 收在 0.0677~0.0692（σ≈0.0006）：**结果一致性显著好于收敛路径一致性**。热启动 best 亦非定值（2023 为 best@8） |
| `serving_is_separate_step` | **推理是独立命令, 训练编排不含它** | [教训 2026-09-03] | `cmd_dag` / `cmd_train_stage1` 只调 `train_one`, 全文 0 处提及 `cmd_infer`; serving 落 `rounds/r{N}/results/stage1_serving/<variant>/<year>/seed_<N>_score.parquet`。40 个 checkpoint 训完即释放两台实例后才发现 serving 从未产出 —— **凡后续要出分 / 回测 / 归因, `infer` 必须在释放实例前于远端完成** (GPU 上快, 且用的就是训练时那份 pack)。已写入 featurize skill §6.6 释放前清单 |
| `pack_sha256_cross_arch` | **跨架构不可复现**; 本地消费 serving 时只放行该项 | [实测 2026-09-04, 用户裁定] | `_validate_checkpoint` 的 identity 元组含 `pack_sha256`, 是 fail-closed 门。x86_64 Linux 训练时 `c24101c2…`, macOS ARM 本地重建 `cdfc564f…` —— 已排除数据原因 (pack 依赖 9 个 matrix 全未变; 期间唯一重建的市值 matrix 不在 pack 内, 基线 `HEAD_ABLATION_ID=None` 不启用市值早停实验), 形状 / universe 审计 / 三文件 `code_sha256` 全同, 差异纯为 BLAS 求和顺序。同机 `knn-parity` 的 CPU/CUDA 逐位一致**不可外推到跨架构**。用户裁定本地绕过: 偏差限于覆盖内存中 pack 的该标签值, 磁盘内容不动、pack 内容自校验照常通过、identity 其余各项严格比对、`train_r1.py` 不改 —— 实现见 `exploration/infer_local_cpu.py`。**该偏差对 alpha_pred 的影响未验证** (要验证需原 pack), 凡用其产出的下游结论须带此声明 |
| `ensemble_group_backtest` | 5 seed alpha 头 `nanmean` → 全期 20 分组, 回测起 **2020-01-01** | [用户 2026-09-04] | 2019 是模型冷启动设定年, **不进回测**。口径沿用 `_simulate_logcap_group_mode`: 每 5 (`hold_short`) / 10 (`hold_long`) 交易日出信号、T0 出信号 T+1 收盘建仓、持有收盘到收盘、组内等权、多头 G20 / 空头 G01、费率 `DIAGNOSTIC_SINGLE_SIDE_COST = 0.0015` 按 turnover 事件扣。**未复用该函数本体** (它硬锁 `year == FIRST_MODEL_YEAR` 且只接受单 seed, 是 SPEC 定义的 2019 诊断产物), 独立实现于 `exploration/ensemble_group_backtest.py` 以免改动 SPEC 锁定路径。基准 `^IXIC` 取自 `fmp_global_benchmark_dividend_adjusted_eod_1d_close` (股息调整口径, 与 `close_adj` 可比), 其轴止于 2026-07-16、短于池轴 2026-08-25, 末段前向填充并在报告显式标注 |

## 4 因子定义

### 4.0 当前特征集（本里程碑交付）

日度与周度两路共用同一套日度六通道 `[open, high, low, close, volume, ohlc4]`。四个 OHLC 来自 cash-total-return-adjusted 矩阵，volume 来自 non-split-adjusted actual volume，`ohlc4=(open+high+low+close)/4` 在 pack/runtime 内直接派生。amount、FMP provider VWAP、本地 VWAP proxy、turnover 与 marketCap 均不得进入本路径。对任一截面日 T：daily 使用 `[T-29,T]` 组成 6 个连续 5-session 块，输出 `[N,6,6,5]`；weekly 使用 `[T-149,T]` 组成 30 个连续 5-session 块，输出 `[N,30,6,5]`。

块内日期和块间日期均严格升序；open/high/low/close/ohlc4 五个价格型通道统一除以 T 日 cash-total-return-adjusted close，volume 保持原值。daily 与 weekly 分别使用 `(30,6)` 和 `(150,6)` 的位置级 scaler，候选域固定为 `<2019`。本轮完成特征、标签、pack、训练与推理边界的代码门禁；正式 GPU 长训练与回测另行触发。

### 4.1 Stage-1 模型（daily/weekly faithful 对齐）

对交易日 T，每股按路径构造 `X(i,T) ∈ R[lookback, 6]`：daily lookback=30，weekly lookback=150；字段严格为 `[open,high,low,close,volume,ohlc4]`。五个价格型字段除以窗口末日调整后 close，volume 保持原值，再进入各路径独立的位置级 scaler：

```text
X -> ResNet1D(valid k3→k3 + shortcut k5, 无BN) -> 双向GRU(hidden64, 2层) -> out[:,-1] (128)
alpha = cs_zscore(alpha_head(h))       # [N,16] 特质
risk  = cs_zscore(ASTGNN(h))           # [N,16] 系统性 (risk 空间非对称图交互)
score = alpha.mean(dim=1)             # 对外发布的单因子 score
```

单日截面联合损失 (定型口径 rankic_weight=0):

```text
L = F.mse_loss(alpha_mean, zscore(rank_cdf(fwd_total_ret_short)))   # 0.3.32: short=5
  + L_r2_L1([1, alpha_mean, 16risk] OLS 重构 rank_cdf(fwd_total_ret_long))  # 0.3.32: long=10
  + 0.5 · mean(corr(all_32_factors)²)
```

0.3.25 的 daily/S1 诊断在同一计算图内一次只改一个参数：成对相等的 head 数、GRU hidden 宽度、既有 GRU 层间 dropout、输入 lookback 或 Adam learning rate。ResNet/GRU/ASTGNN 的模块与连接、alpha_mean 定义、联合损失、orth 对实际 head 数的计算，以及验证的 `[1,alpha_mean,risk heads]` 回归完全不变。本轮 9 个新候选的 checkpoint/resume/metrics/diagnostic 与 baseline/formal 物理隔离；历史 16/16 只读引用其 v0.3.21 原始 identity，二者都不能被 `Factor.calc()` 或 serving loader 使用。

### 4.2 终端合成

每个 path 独立执行 `formal_path = 5 个 seed 的 alpha_mean 截面等权平均`。daily 与 weekly 的 score、32 维 weak、checkpoint、serving 与 formal 均带 path/variant 身份；2019 仅有内部 pre-roll checkpoint，formal 从 2020 开始。

### 4.3 训练/推理边界

- `calc()` 只能加载 checkpoint 推理, 不能隐式训练; checkpoint 缺失时返回 NaN 并写 warning。
- checkpoint manifest 必须记录 `train_asof / label_cutoff / serving_start / serving_end / symbol_universe_asof / eligibility_policy / scaler_path`; 年度训练标签必须满足 `label_end <= train_asof`。
- serving 年评价必须用该年 checkpoint 对该年每个交易日推理 (缓存 `stage1_serving`), 禁止用 OOS 段替代。
- train/eval/serving mask 必须显式分离；serving 只消费 `feat_day_available`，不得复用 `y_eval/fwd10/fwd20/KNN` 标签门。
- 2019 必须 clean cold-start，只产 2020 同 seed warm-start 所需正式 checkpoint；不得生成 2019 serving/formal，也不得计入正式模型集合。0.3.25 的 9 个新候选只允许 daily/S1 另落隔离 `stage1_diagnostic/hyperparam_v0325` 后验评价；历史 16/16 仍留在原 v0.3.21 identity，只读进入比较报告，二者均不得被 serving/formal loader 消费。2020–2026 缺上一年同 seed checkpoint 时响亮失败。
- 0.3.30 的 2019 诊断 score 完成后必须原子生成月度/周度 20 组与 long/short/long-short 序列；其输入只能是已落盘 score、pack 内 identity support/修复市值/cash-total-return-adjusted close 和官方 session 轴。所有 future return 只在 score 已冻结后进入后验评价，组别与信号日权重不得读取 T+1 以后数据。
- pack/resume/checkpoint/serving/formal 全部原子写并带 code+pack identity；formal 不足 5 seed、diagnostic 不是唯一 canonical seed、候选完整参数 identity 不匹配、无 finite best或年份越界均 fail-closed。

## 5 数据合约

| 字段组 | matrix | window | PIT 口径 | 缺失处理 | 状态 |
|---|---|---:|---|---|---|
| 支持交易日历（不进 `d_in`） | `fmp_us_all_market_trading_calendar_1d_is_open` | 全量 | ann_date==biz_date | 三所 session 并集；早收市保留 | **BUILT / PASS**：2005-01-03—2026-08-25；当前 adjfactor 正式日期轴 |
| FMP 股本比例事件 | `raw/fmp/global_split_event` | 2005 起 | ann_date==biz_date==provider event date | 只接收正 `numerator/denominator`；非官方 session 事件从其后首个官方 session 生效 | **PASS**：71,774 行；首次 30 日窗全量，日更回看 5 日 |
| 本地价格复权因子 | `fmp_us_acs_eod_1d_adj_factor` | 全量 | 官方 US session 轴 | `nominal_price × adj_factor`；每股首个有效 close 锚定 1；现有 split-adjusted FMP EOD 禁止再次相乘 | **BUILT / FULL DQ PASS**：5,445×7,869，覆盖至 2026-08-25 |
| 本地量股复权因子 | `fmp_us_acs_eod_1d_volume_adj_factor` | 全量 | 与价格因子同轴 | `nominal_volume_or_shares × volume_adj_factor`，且 `volume_adj_factor=1/adj_factor` | **BUILT / FULL DQ PASS**：倒数最大绝对误差 8.2e-8 |
| broad security master | `fmp_us_security_static_{listed_date,delisted_date,is_actively_trading,is_common_stock_candidate,filter_reason,as_of}` | 当前快照 | 2026-08-26 当前可见快照；不得回填历史 | 23,018 symbols 全保留；永久 security ID 与 ticker/name/exchange 历史仍须补官方源 | **CURRENT SNAPSHOT BUILT / PIT HISTORY GAP** |
| 运营普通股轴 *(中间层, 池定义的输入)* | `fmp_us_security_static_is_primary_common_non_adr_clean` | 当前快照 | NON_PIT, 不得回填历史 | 上游轴单调收窄: 剔 `industry=="Shell Companies"` 1,100 只 + 公司名/改名表证据的 ADR 与 OTC 外国股 34 只 + 既薄又常无成交 159 只。ADR 判据须有**退市日印证**才采信 (否则误伤 COIN/EVTC —— 记录属该 ticker 前任持有者或 provider 记录本身错误) | **BUILT / PASS**：8,880 → 7,511；∩ 有清洗价格 = 6,101；再 fail-closed 剔未知身份 39 与缺 listedDate 者 → 候选 6,086 → 再剔「支持区间内无 bar」33 只 → **可建模池 6,053** (0.3.38 实测, 身份轴快照 2026-08-31) |
| 证券类型状态 | `fmp_us_security_static_{is_etf,is_fund,is_primary_common_non_adr}` + `fmp_us_security_profile_static_is_adr` | 当前快照 | 2026-08-26 当前可见快照；不得回填历史 | ETF/fund/ADR 独立保留，unknown fail-closed；名称和 suffix 只生成候选 | **CURRENT SNAPSHOT BUILT / PIT HISTORY GAP**：当前 primary common non-ADR 为 8,893，unknown 13 |
| 当前身份字段 | `fmp_us_security_profile_static_{cik,cusip,isin,as_of}` | 当前快照 | 2026-08-26 当前可见快照 | CIK 保留前导零；CUSIP/ISIN 原样保留；不能替代历史永久 share-class ID | **BUILT / NON-PIT**：主表 23,018 symbols |
| ticker/主上市历史 | `[待选生产源 us_acs_listing_identity_hist_*]` | 全量 | symbol/name/exchange 的 valid_from/valid_to | ticker 复用按永久 security ID 隔离；OTC/主上市状态保留为事实 | **LIVE_GAP**；当前 FMP snapshot 和 ticker 域行情不能回填历史 |
| 名义未复权 OHLCV | `fmp_us_acs_eod_nominal_1d_{open,high,low,close,volume}` ← FMP `historical-price-eod/non-split-adjusted` | 全历史 | FMP 日事实 ann_date==biz_date | raw 全保留；只做 session/结构规范化，缺值 NaN，不平移/填值；penny 下游消费 nominal close | **BUILT / MATRIX PASS**：2005-01-03—2026-08-25，7,659 symbols；endpoint 无源生成交额/VWAP，0.3.12 下游按明确代理公式派生 |
| 价格/股数/成交量累计复权因子 | 事件线 `fmp_us_acs_eod_1d_adj_factor` / `...volume_adj_factor`；价格对线 `...adj_factor_price_implied` / `...volume_adj_factor_price_implied` | 全量 | 官方 session 轴；事件线按 provider event date，价格对线按同日 adjusted/nominal close | 两线分别保留：事件线可解释，价格对线校准 FMP adjusted/nominal；量股因子均为对应价格因子倒数 | **BUILT / PRICE PASS / VOLUME DIAGNOSTIC NEAR-MISS**：价格对线 99.6599% 观测误差≤0.1%；其倒数量股线对 FMP adjusted volume 为 98.9537%，略低于99%门；事件线量股对齐为99.1615%。不改写原始量凑门 |
| 调整后现金分红 | `fmp_us_acs_distribution_1d_adj_cash_dividend` ← FMP `us_acs_dividend_event.adjDividend` | 全量 | provider ex-date；非官方 session 向后映射首个官方 US session | 同 symbol/effective date 求和；非事件且有有效 close 为 0；4 个多金额歧义事件日置 NaN | **BUILT / DQ PASS**：5,444×7,869；138,671 个可定价现金事件单元 |
| legacy RQAlpha 分红事件 | `fmp_us_acs_dividend_event` | 全量 | provider ex-date 若非官方 session，向后映射首个官方 US session；映射后日期决定持仓闭合日，支付日同样向后对齐 | provider 公告日>ex 时公告日置空；支付日<ex 时支付基准回退 ex；同 symbol/原始 ex/现金金额的重复行只计一次；保留 provider 公告/支付/原始 ex-date、原始行哈希与 `date_anomaly_flags` | **AUTHORIZED / BUILDING**：日期顺序异常固定为 97/48、合计145条；非 session ex-date 固定167条；provider 经济重复固定6组/6条冗余行 |
| 日度除息收益 | `fmp_us_acs_stock_return_1d_retx` ← FMP full close | 全量 | ann_date==biz_date | 仅相邻官方 session 的两端 close 均有限且为正时计算 `C_t/C_{t-1}-1`，不填价、不跨缺口猜收益 | **BUILT / DQ PASS**：公式有限值/数值逐点一致，最大绝对误差 0 |
| 日度现金总收益 | `fmp_us_acs_stock_return_1d_total_return` ← FMP full close + adjusted cash dividend | 全量 | 现金只在 effective ex-date 进入 | `(C_t+D_t)/C_{t-1}-1`；退市收益和缺失非现金分配尚未加入，产物标 `cash-total-return-partial` | **BUILT / DQ PASS**：现金增量恒等式最大误差 7.1e-15 |
| 累计现金全收益价格 | `fmp_us_acs_stock_return_1d_total_return_price` ← FMP full close + adjusted cash dividend | 全量 | 与 full close 同轴 | `C_t×Π(1+D_e/C_e)`；首个有效 close 锚定；事件日无有效 close 后 fail-closed；不把研究价格冒充名义可交易价 | **BUILT / DQ PASS**：递推最大误差 1.4e-14；61 symbols 因事件日缺价保守截断 |
| 现金全收益 adjfactor (legacy) | `fmp_us_acs_eod_1d_cash_total_return_adj_factor` ← total-return price / full close | 全量 | ann_date==biz_date；与 full close 同轴 | `F^cash_t=TRP_t/C^F_t=Π(1+D_e/C^F_e)`；首个可定价 bar=1；未解决事件后保持 NaN | **BUILT / FULL DQ + FORMULA PASS**：5,445×7,869；20,374,215 个可比点 |
| OHLCVA-OHLC (legacy) | `fmp_us_acs_eod_1d_{open,high,low,close}_cash_total_return_adj` | 全量 | 与 FMP full OHLC 同轴 | 四价格分别乘 `F^cash_t`；调整后 close 必须逐点等于 TRP | **SUPERSEDED BY 0.3.35 / AUDIT ONLY**：该链继承 provider 的 full close 复权判断, 实测与自建事件因子在 **428 只证券上矛盾** (234 只偏离 >10x), 其中 318 只从未被任何排除清单发现 |
| 清洗名义 OHLCV *(0.3.38 起**中间层**, 不直接消费)* | `fmp_us_acs_eod_clean_1d_{open,high,low,close,volume}` | 全量 | 官方 US session 轴, ann_date==biz_date | bar 级清洗五规则: R1 `date<listed_date`→NaN (433,690 bar / 728 只)、R2 `nominal<$0.005`→NaN (43,204 bar)、R3 孤立尖峰→NaN、R4 拼接接缝→NaN、R5 改名去重 (11,644 bar / 233 对)。**只置空不插值不改比例**; 五字段掩码逐点一致 | **BUILT / PASS**：5,445×7,659；名义价 bar 20,195,258 → 19,706,863 (剔 2.42%) |
| 自建拆股因子 *(中间层)* | `fmp_us_acs_eod_clean_1d_split_adj_factor` | 全量 | 同上 | 逐条事件经名义价验证: 事件日 ±5 session 内最佳匹配的对数误差须 <0.3, 否则整条丢弃且其邻域跳变按接缝置空。实测 provider 事件表 **17.4% 量级矛盾 / 9.7% 生效日偏移**; 清洗掩码与因子**必须同源于已接受事件集** (用未验证掩码配验证后因子会让 std 从 0.2393 恶化到 0.4139) | **BUILT / PASS**：首值锚定精确 = 1.000000 |
| 全轴全收益因子 *(0.3.38 起**中间层**)* | `fmp_us_acs_eod_clean_1d_total_return_adj_factor` | 全量 | 同上 | `A_t = 自建 split 因子 × ∏(1 + D_e/P_e)`；**0.3.37: 分红项改 as-traded 同尺度** —— 分子取 raw `dividend` (原始金额), 分母取清洗名义 close。原口径分子分母同为 provider split-adjusted, 靠"比值是尺度不变量"成立, 但 provider 的 split 错误会同时放大分子 (`adjDividend` 最大 4.8e8), 实测 D/P 最大 132,456; 新口径 D/P 最大 50.23、q0.9999 由 32.4 降到 20.9、中位数不变。自此不依赖 provider 复权判断；单日全收益 \|r\| > +1000% 的 bar 置空 (11 bar / 10 只) | **BUILT / PASS**：日收益 std 170.6955 → 0.0433, 最大单日 +49,999,900% → +998% |
| **★ 池成员轴 (0.3.38)** | `fmp_us_security_static_is_modelable` | 当前快照 | NON_PIT, 不得回填历史 | 静态 1/0, 池边界的机读事实源。池 = 身份轴==1 ∩ 有 listedDate ∩ 支持区间内至少一根清洗价格 bar; 三者任一未知即判 0 (fail-closed) | **BUILT / PASS**: 23,054 轴上池内 6,053 / 池外 17,001 / NaN 0 ★ **0.3.41 现值**: 域改由 gild 给出 (`secucategory==74` ∩ 主板), 池 = **7,042 列 × 5,445 交易日**; 下列 6,0xx 系列数字为 0.3.38 FMP 自建身份轴时代的实测, 保留作沿革。 |
| **★ 池层行情 (0.3.38, 下游唯一入口)** | `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}` | 全量 | 官方 US session 轴, ann_date==biz_date | 清洗链投影到可建模池 + 统一支持区间 `[max(listedDate, 轴起点), delistedDate]`。as-traded 名义价, **未复权** | **BUILT / PASS**: 5,445×6,053; 四价与成交量掩码在全部 6,053 只上**逐字节一致**; 有效 bar 落在支持区间外 **0**; 零 bar 的列 **0**; 有效 bar 17,761,170 → 17,733,... (相比全轴池内少的 26,956 bar 即退市后 bar, 712 只) ★ **0.3.41 现值**: 域改由 gild 给出 (`secucategory==74` ∩ 主板), 池 = **7,042 列 × 5,445 交易日**; 下列 6,0xx 系列数字为 0.3.38 FMP 自建身份轴时代的实测, 保留作沿革。 |
| **★ 池层支持区间掩码 (0.3.38)** | `fmp_us_acs_eod_mdl_1d_is_active` | 全量 | 同上 | 1/0 掩码, 「每只标的有效期一致」这条契约的载体; 与四价 NaN 边界一致, 但不含个别停牌日的 bar 级缺失 | **BUILT / PASS**: 支持区间 stock-days 18,673,237 / 32,958,585 (56.7%) |
| **★ 池层全收益因子 (0.3.38)** | `fmp_us_acs_eod_mdl_1d_total_return_adj_factor` | 全量 | 同上 | 与全轴版同一套 split×分红累乘逻辑, 但**分母改用池约束 close** (用户 2026-09-03 裁定) —— 支持区间外的分红事件因此取不到分母而不计入。消费层用 `池层名义价 × 本因子` 得复权价 | **BUILT / PASS**: 复权日收益 std **0.0431**, max **+998.08%**, min −97.79%, `\|r\|>1000%` **0**; 首值锚定 = 1.0 (6,053/6,053) ★ **0.3.41 现值**: 域改由 gild 给出 (`secucategory==74` ∩ 主板), 池 = **7,042 列 × 5,445 交易日**; 下列 6,0xx 系列数字为 0.3.38 FMP 自建身份轴时代的实测, 保留作沿革。 |
| **★ 池层日度市值 (0.3.38)** | `fmp_us_acs_mkt_cap_mdl_1d_market_cap` | 全历史 | 同上 | 清洗市值投影到池 + 同一支持区间, 结构与行情完全一致。**只读诊断, 不得用于生成信号** (居中窗含有意前视)。★ provider 侧 `historical-market-capitalization` 单次响应硬上限 5,000 行且**静默丢弃最早部分**, 旧的单请求写法使 1,917 只标的早期市值被削掉 (1,664 只起点被统一顶到 2006-08-22); 已改按 8 年窗分段拉取, 窗内撞上限即报错 | **待重建** (市值 raw 补拉中) |
| **★ 池层链标识 (0.3.41)** | `fmp_us_acs_eod_mdl_1d_chain_index` | 全量 | 官方 US session 轴, ann_date==biz_date | 逐 bar 标识该 bar 属于该 ticker 的第几条链 (gild `1201 代码变更`切段 + `[ipo, delist]` 夹取后, 同一 ticker 可对应多个互不相干主体)。**保留全部链, 不取最长** (用户 2026-09-03 裁定); 消费端按 PIT 取值 | **BUILT / PASS**: 118 只多链 ticker; 链间隔 min 55 / p50 410 / max 1,635 交易日; `WEEKLY_LOOKBACK=150` 下全 finite 且跨链的样本 **0 个** (间隔内 `is_active==0` → 价格 NaN → 被 `isfinite(window).all()` 门否决), 故无需额外守卫 |
| **★ 池层逐 bar 上市/退市 (0.3.41)** | `fmp_us_acs_eod_mdl_1d_{ipo_days,delist_days}` | 全量 | 同上 | 回测处理组合内上市/退市所需 (用户 2026-09-03 要求)。**逐 bar 给出该 bar 所属链自己的区间端点**, 非该实体最早挂牌日 —— 后者与掩码边界矛盾 (0.3.40 曾如此)。float32 存 1970-01-01 起的天数 (float32 对 ~20,000 精确; datetime64 铺满全轴约 1 GB 且 NaT 过 parquet 不稳) | **BUILT / PASS**: 与 `is_active` 边界不一致数 **0**。★ 取代 0.3.40 的静态表 `fmp_us_acs_eod_mdl_static_{ipo,delist}_date` 与 `gild_us_eq_stock_static_{ipo,delist}_date` (静态形态无法表达一 ticker 多套区间, 已退役) |
| ~~清洗全收益四价~~ **(0.3.37 退役)** | ~~`fmp_us_acs_eod_clean_1d_{open,high,low,close}_total_return_adj`~~ | - | - | **matrix 不做业务的事情**: 复权改由消费层执行 —— factor 读清洗名义四价 × `..._total_return_adj_factor`, 数值等价。matrix 与类产出均已删除 | **BUILT / PASS**：19,706,846 点四价同时有效；OHLC 序关系零违反；`close == 清洗名义价 × 因子` 最大偏差 1.176e-07 |
| OHLCVA-V (legacy) | `fmp_us_acs_eod_1d_volume_actual` ← `fmp_us_acs_eod_nominal_1d_volume` | 全量 | 对齐 full close 的日期/证券轴 | 当日真实成交股数，不是代理；不乘 cash factor；不得以 FMP full volume 代替 | **BUILT / FULL DQ + FORMULA PASS**：5,445×7,869；20,195,258 个可比点与 nominal volume 逐点误差 0 |
| 历史 amount proxy artifact | `fmp_us_acs_eod_1d_amount_ohlc4_cash_total_return_adj_proxy` | - | 非源生 amount；0.3.13 起不属于特征、pack、DQ 或启动门 | **LEGACY AUDIT ONLY / NON-TRAINING** |
| 历史 VWAP proxy artifact | `fmp_us_acs_eod_1d_vwap_ohlc4_cash_total_return_adj_proxy` | - | 旧 A/V 语义在 volume<=0 时为 NaN，与 direct OHLC4 不同；严禁改名复用 | **LEGACY AUDIT ONLY / NON-TRAINING** |
| 历史 turnover artifact | `fmp_us_acs_eod_1d_turnover_total_market_cap` | - | 0.3.13 起 marketCap/turnover 不进入 US ABCM Stage-1 | **LEGACY AUDIT ONLY / NON-TRAINING** |
| US ABCM daily/weekly 特征集 | 四张 cash-total-return-adjusted OHLC + `volume_actual`；OHLC4 在 pack/runtime 内直接派生 | daily=30、weekly=150 | 截至 T 的官方 session；无 forward 字段 | 字段顺序 `[open,high,low,close,volume,ohlc4]`；先从研究股票轴剔除 ATRI，再拟合两路径独立 `<2019` 位置级 scaler；daily 6×5、weekly 30×5 | **SPEC FROZEN / PACK PASS / v0.3.21 TEMP RESULTS AUDITED / v0.3.25 DAILY S1: NEW 8/8 + FROZEN 16/16** |
| legacy split-adjusted OHLCV（0.2.x 对照） | `fmp_us_acs_eod_1d_{open,high,low,close,vwap,volume}` | 3000 | ann_date<=T | 已按 calendar 重建；provider VWAP/full volume 只作历史审计，0.3.12 新特征严禁消费；旧 checkpoint 仍只读 | **BUILT / LEGACY ONLY**：2005-01-03—2026-08-25 |
| outstanding/float shares | `fmp_us_acs_shares_1d_outstanding_implied` + `fmp_us_acs_float_static_{outstanding_shares,float_shares,free_float_pct,provider_as_of}` | 全量/当前快照 | implied 日序列 ann_date==biz_date；float 为 2026-08-26 当前快照 | implied outstanding=`marketCap/close`，另名且不冒充 provider-reported shrout；当前 float 不回填历史 | **PARTIAL / MATRIX BUILT**：真实 PIT 历史 outstanding/float 仍缺 |
| 上市年龄 | `fmp_us_acs_universe_1d_calendar_days_since_listing` | 全量 | 当前 provider listed date 投影，非历史 PIT 身份证据 | 仅供参数化 new-listing gate 候选研究；不得单独证明当时主上市普通股身份 | **BUILT / NON-PIT INPUT LIMITATION** |
| 清洗日度市值 *(0.3.38 起**中间层**)* | `fmp_us_acs_mkt_cap_clean_1d_market_cap` | 全历史 | 同清洗价格轴 | 对齐清洗价掩码 + 隐含股数物理边界 (<1e3 或 >5e10 股) + 偏离居中 251 日中位数 >5x 剔离群。**居中窗含有意前视**, 只作截面规模度量与只读诊断, 不得用于生成信号 | **BUILT / PASS**：>3x 市值日变 7,629 → 2,110 处。四类成因: 披露台阶 (股数不变日占 91.2%)、尺度错位 (968 处)、物理越界 (60,845 bar)、多股份类别共用总股本 (同 CIK 类别对 21.3%, **本层未处理**) |
| 日度总市值 (legacy) | `fmp_us_acs_mkt_cap_1d_market_cap_repaired`（上游 provider 原值 `..._market_cap` 保留） | 全历史 | FMP 日事实 ann_date==biz_date；身份另行过滤 | 只修复双边锚定的 `10^k` implied-shares 小岛；无证据异常整段 NaN，不 winsorize/插值，不跨长缺口 | **REPAIR MATRIX PASS / IDENTITY NON-PIT**：31,518 个 stock-day 被证据化修复，17,143 个 unresolved stock-day 被 quarantine；5000 行上限、ticker 复用、ADR/share-class 仍需消费端显式处理 |
| halt/交易状态 | 行情代理 `fmp_us_acs_trade_1d_{legal_bar,sessions_since_legal_bar}`；权威事件仍待交易所/FINRA PIT 日更源 | 全量 | 行情代理 ann_date==biz_date；权威公告需另分 ann/biz | legal bar 只描述 OHLCV 是否可成交，不把缺 bar 解释为停牌；long-halt 阈值仍参数化 | **PROXY MATRIX BUILT / AUTHORITATIVE STATUS GAP** |
| Chapter 11/OTC/非主板状态 | `[缺；SEC/交易所/FINRA 分源 matrix]` | 全量 | filing/announcement 为 ann_date，生效日为 biz_date | 只做各源事实；跨源 eligibility 在项目 deterministic runner 合成，不在 matrix 层跨源融合 | **[缺]** |
| PIT 退市预警/生效状态 | `fmp_us_acs_lifecycle_1d_warning`、`..._exit_signal`、`..._non_primary`、`..._security_1d_non_common` | 2010 起 | warning/exit 均从最早公开 filing 后严格下一 session；只有明确生效日前才允许退出 | `pit_warning` 只永久禁买/触发人工处置，不含伪造生效日；无可执行窗口时保留 pending/settlement 状态，禁止伪造成交 | **AUTHORIZED / BUILDING**：人工复核口径已确认，raw 与四张 matrix 待实际 PASS |
| 退市价值/收益 | `[规划 us_acs_delist_event]` ← FMP候选 + SEC/交易所官方事件 + 可日更终止对价源 | 全量 | delist、next value/payment 与来源可见日分列 | 原样保留终止现金/换股/successor；缺失不得填0；代理只能另名 `delist_return_proxy` | **LIVE_GAP**；WRDS `DLRET` 仅作事后抽样对照 |
| distribution事件 | `raw/fmp/global_split_event` + `raw/fmp/us_acs_dividend_event` + 后续官方补源 | 全量 | 比例事件 date；现金事件 declaration/record/ex/payment 分列 | 股本比例事件与现金/特别分红已全量保留；换股/rights 价值仍分链，不因 universe 参数裁剪 | **PARTIAL**：split/share ratio 与 cash PASS；换股及其他非现金价值仍缺 |
| 全球 benchmark 日线（全量事实） | `fmp_global_benchmark_eod_1d_{open,high,low,close,volume,change,change_percent,vwap}` | 全量 | ann_date==biz_date | raw/matrix 保留全部指数与显式 SOXX；消费侧筛列 | **BUILT / MATRIX PASS**：426 symbols，八张均为 4,627×426；混合市场 provider-date union，不填充 |
| 双基准分红复权 close | `fmp_global_benchmark_dividend_adjusted_eod_1d_close` | 2010 起 | provider date；只用于 benchmark NAV | 仅保留 `^IXIC` 与 `SOXX`；SOXX 标 `ETF proxy` | 已有本地 matrix；不替代股票公司行为链 |

- 消费一律走 `MatrixAdapter` (P0 铁律: factor 代码只从 `quant_core.factor` 导入依赖)。
- **0.3.14 当前完成门**只检查五张物理训练矩阵（四个 cash-adjusted OHLC + actual volume）、显式 ATRI 研究剔除、direct OHLC4 逐点公式、daily/weekly 几何、`<2019` scaler、fresh pack identity 与训练 recipe 对齐；amount/VWAP/turnover/marketCap 不能成为依赖或启动门。正式 GPU 长训练和回测不在本次本地完成门。
- 0.2.x turnover=`volume × close / marketCap` 与 split-adjusted 撮合/现金分红口径只作 legacy 对照；0.3.2 的本地 adjfactor 已完成，但 nominal EOD、total-return、security master 与 universe 状态全链 DQ 通过后才能另起 checkpoint identity，禁止复用旧 scaler/checkpoint。
- **生产源与对照源必须分层**：FMP 与 SEC/交易所/FINRA 等可日更源组成生产 DAG；WRDS/CRSP 只做离线抽样对照和口径研究，不进入日更、训练启动或实盘门禁。实时快照仍不能回填历史。
- **公司行为四层并存**：raw nominal OHLCV、distribution event、price/share/volume adjustment factor、total-return series 分开保存；模型特征、标签、撮合/持仓账务各自声明消费层，任何现金/拆股/换股不得重复计入。
- **退市双链**：PIT warning 决定“何时停止买入/尝试卖出”；`DLRET` 或终止对价决定“未能退出时组合最终价值”。两者不能互相替代，且事后 `DLRET` 绝不进入退市前信号。
- **legacy oracle 隔离**：`NON_PIT_ORACLE_10D_LAST_LEGAL` 及静态 FMP `delistedDate` 结果全部只读归档，0.3.0 起不再是正式启动门、实盘证据或新回测可选模式。
- **0.3.2 PIT 主线**：FMP/SEC 方案 A 的 filing 索引、SEC 原文、append-only review ledger 与 `ann_date=filingDate` 契约仍是待补齐的生产路径；同时补入 Chapter 11、OTC/主上市迁移和交易所/FINRA halt/status 日更事件。未完成 partial 仍只读归档，必须 fresh run。
- **跨源合成边界**：每个数据源只构建自己的 source-normalized matrix；项目 deterministic universe runner 在 T 截面用 PIT 切片合成 eligibility，不在 `matrix/<source>` 内跨源融合。
- **0.3.7 FMP 数据底座实施结果**：完整 `profile-bulk` 四分片合并 `delisted-companies` 得到 23,018-symbol 当前宽主表，替代会在10,000行截断的 broad screener；名义 EOD 20,196,844 行、7,659 个有数据标的、27 个确认空标的、0 错误。已建名义 OHLCV、当前证券分类/身份、隐含总股本、当前 float、上市年龄、合法 bar/距最近合法 bar和价格对校准因子等矩阵；全球基准另落 425-symbol 当前指数目录和含 SOXX 的 426-symbol 八字段日线矩阵。全市场价格校准 20,183,007 个观测中 99.6599% 在0.1%误差内通过；价格因子倒数对 FMP adjusted volume 的同阈值覆盖 98.9537%，略低于99%门，保留为数据源差异而不改写。未落盘项已缩至两个 class 入口：SEC 生命周期类需用户授权可联系 User-Agent，legacy 分红事件类被145条供应商日期矛盾严格阻断；不得静默删行或猜日期。当前快照和行情代理均不得冒充历史 PIT 身份或权威停牌事实。
- **0.3.6 现金全收益实施结果**：`官方 calendar → FMP full close → adjusted cash dividend → RETX/现金 total return/累计全收益价格 → CRSP/WRDS 多公开样本审计 → full DQ/公式 provenance` 已完成。官方公开候选为 22 条 IBM/MSFT 月末价格相对变化、11 条 IBM 日度全收益水平、4 条 IBM 现金分红金额；固定种子 `20260826` 无放回抽20条，抽样20/20与全候选37/37均PASS。三类最大误差依次为 `8.12e-5`、`0.00615` 指数点、`7.28e-6`；IBM FMP/CRSP价格尺度中位数 `0.95603455`，现金金额尺度中位数 `0.956025`，两者差 `9.56e-6`。CRSP官方25证券样本文件需申请且未取得，故只能记 `PASS_PUBLIC_EXAMPLE_AUDIT`，不得写成20只股票或全市场WRDS对齐。下一阶段仍是 `security master → 交易所/FINRA halt/OTC/Chapter 11/lifecycle → 退市终止对价 → 非现金 distribution 补齐 → 参数化 universe/feature 合成`。
- **0.3.2 数据清洗门**：raw 必须 `COMPLETE` 且请求范围/分页/失败清单可复算；identity 有效区间不得重叠，ticker 复用不得跨 permanent ID 串接；证券类型必须互斥且 unknown fail-closed；nominal OHLCV 必须通过 session、重复、有限值及 OHLC 结构检查；股本比例事件必须正值、唯一且可与 adjusted/nominal 价格及成交量比率逐事件对账；累计 price/volume factor 必须互为倒数；total return 必须能与资本利得、现金及非现金 distribution、退市终止对价逐日勾稽；PIT 事件必须校验 ann_date、biz_date 与严格 T+1；实盘增量源必须有 freshness/watermark 门。
- **Lifecycle document selector v2（用户确认本地 FMP+SEC 获取，2026-07-16）**：对合法静态 `delistedDate=d` 的候选，FMP filing 索引仅查询闭区间 `[d-366d,d+91d]`（裁剪到数据集 `queryFrom..queryTo`）；`25/25-NSE` 按 `|filingDate-d|, filingDate, accession` 确定性排序，最多 2 份。以 `d` 与已选 Form 25 日期为 discovery anchors，对 `8-K/8-K/A/6-K/6-K-A` 每个 anchor 只保留前 183 日内最近 2 份与后 31 日内最早 1 份，跨 anchor/accession 去重后 K 类总上限 3；base form 优先，只有 base 缺失才取 amendment。名称/符号形态候选及 required `non_common` 才选择 identity evidence：IPO 附近的 registration/prospectus family 与截至退出锚/当前水位最近的 annual family 各最多 1 份，总上限 2；两族都缺失才取 1 份 `S-3/F-3` fallback。identity tier 的 parser 输出只允许保留 `security_classification`，不把同一身份文档中的退市风险措辞升级成 lifecycle 事件；退市事实仅由 status/issuer-notice tier 产生。静态 `d/ipoDate`、选择距离和候选名只写 sidecar/manifest，禁止进入 event 事实列。
- **Required SEC evidence 兜底**：FMP filing 索引未将 warrant/unit 等附属 ticker 关联到 issuer accession 时，仅 `required_symbols` 可使用 config 中显式 `required_external_sec_filings`；每项必须完整给出 `symbol/cik/filingDate/acceptedDate/formType/finalLink/accession`，URL 必须是官方 SEC HTTPS，metadata、原始 bytes SHA、选择规则与来源类型全部进入 manifest。该入口只补文档定位，不预填 `effective_suspend_date/security_type/extraction_status`；这些事实仍由下载后的同 accession bytes parser 产生。当前正式配置不使用 external fallback：HGEN 必须覆盖 FMP 索引中的 `0001214659-23-009927`；GMBLZ 由 FMP 当前索引中的 2023-10-13 `10-K` SEC 原文确认 `warrant/non_common`，不得把已 404 的旧测试 URL 假装成正式证据。
- **Selector 请求与中继门**：manifest 必须保存 canonical `symbolQueryPlans`、`symbolQueryPlansSha256`、selector/config SHA、逐 symbol index 页数/行数/form 计数、planned/downloaded/skipped accession、FMP index 与 SEC bytes 请求总数、cap violation 与 empty-evidence 计数。FMP symbol filing 查询固定 `limit=1000`、每个 query 最多 50 页；只有短页/空页才证明翻页完整，满 50 页仍未结束必须失败。provider 返回请求闭区间外的 filing 时不得污染事件候选，只能过滤并在 query audit 记录行数、日期范围与 canonical SHA；非法日期、symbol 不匹配、非相邻重复页、页预算耗尽、选择数越界或 required evidence 缺失均 fail-closed。`document_url_resolver_version` 必须进入 selectorConfig/contract SHA。`finalLink` 非空时保持 direct 路径：FMP `cik` 作为被摘牌发行人 `officialCik` 原样审计；Form 25/25-NSE 的 SEC Archive CIK 可能属于提交人/交易所，因此从 URL 单独记录 `archiveCik`，不得要求二者相等。若 FMP direct `finalLink` 是 SEC 官方 `/ix?doc=<exact archive path>#<page-anchor>` 包装，只允许丢弃不参与 HTTP 文档身份的页面锚点并取唯一 exact `doc` 参数，之后仍按 direct Archive URL 全部门禁审计；provider 原值继续由 metadata SHA 锁定，canonical URL 单独进入 resolution audit。direct URL 必须是官方 SEC HTTPS，路径必须具有 `/Archives/edgar/data/<archiveCik>/<compact-accession>/...` 前缀，compact accession 与 provider accession 精确一致；其后必须是非空、无 `.`/`..`、无编码绕过的 accession 内相对文档路径，HTTP 最终 URL 仍须留在同 host、同 archiveCik/compact-accession 根。仅在 `finalLink` 为空时，允许使用同 provider 行的官方 SEC HTTPS `link`，且 resolver index 的 accession、CIK、filingDate、form 必须与 FMP 行及 index 官方页精确一致。resolver 必须保存 filing index 原始字节，解析唯一 `Seq=1` 且 `Type` 与 FMP form 精确一致的 document/href；`/ix?doc=` 只允许取其 exact doc 参数，最终 URL 必须仍在同 CIK/compact-accession 目录且 basename 与表格一致。provider row 的 canonical SHA 不得因 resolved URL 改写；只给 parser 副本注入 resolved primary URL。逐 accession audit 至少包含 `resolutionMethod/providerIndexUrl/providerMetadataSha256/resolverIndexSha256/resolverIndexBytesRelpath/officialCik/archiveCik/officialAccession/seq/type/documentName/resolvedPrimaryUrl/primarySha256`；resolution map key 必须精确等于 `officialAccession`。最终门必须从全部逐 accession resolution audit 聚合所有 downloaded primary SHA（含 parser 无 event）与全部 resolver index SHA，形成完备 content-addressed object 清单，逐文件重算 SHA/byte count，并核对 `secPrimaryDocumentRequestCount + secResolverIndexRequestCount == secBytesRequestCount`；raw event 的 primary 引用集合只能是该完整 primary 集的子集，不能反向充当物理对象总清单。任何 index 空/歧义、form/CIK/accession/date 不符、href 越权、redirect 跨 accession、bytes 缺失或 SHA 漂移都失败；禁止拼接 accession 猜主文档 URL。未完成 run 的 query-plan/selector config SHA 漂移时不得静默清空/复用 marker，只能用显式 fresh/force 新 run；同计划中继才可 skip-existing。正式本地抓取最多 4 个 symbol worker，SEC 请求全局起始间隔至少 0.125 秒并遵循 retry/backoff。
- **Resolver 契约身份**：SPEC 0.2.26 的 `document_url_resolver_version` 固定为 `sec-filing-index-primary-v2`，并进入 selectorConfig/contract SHA；任何旧 `v1` partial 都不得中继或通过正式门，只能保留归档后显式 fresh/force。
- **退出时点**：SEC 来源的 `ann_date` 固定取公开 `source_filing_date`，`accepted_at_et` 只作时序审计；warning/exit 的可见起点固定为官方 session 轴中严格晚于 `ann_date` 的首日，不因 accepted 在盘前/盘中/盘后改变这条 T+1 日级规则。只有公告明确给出 `effective_suspend_date`，且 `exit_session < effective_suspend_date` 才能生成正式可执行退出；无精确日期但风险事实可信的复核项只生成 `pit_warning`，不得填造生效日、`non_primary` 或退出成交。退市原因列表中的破产/重组日期不得当作生效日；解析生效日早于 filingDate 时必须保留 parser 原日期并转 `review_required`，不得自动夹到公告日。首次退出信号即永久禁买；退出日 bar 无效时进入 `pending_liquidations` 逐日重试；到生效日仍未合法成交时不得按 stale close 或 RQAlpha 自动返现伪造成交，任务 fail-closed 并保留审计。普通调仓目标清零同样不得忽略失败返回，必须进入相同重试与终态清零门。
- **证券类型**：官方注册/cover-page 明确为 warrant/unit/right/preferred/debt 等非普通证券时，从证据可见日起进入 `non_common` 状态并从普通股回测池排除；禁止把单个异常 ticker、后缀或价格阈值硬编码进 driver。已完成模型/formal 不回溯重训，本修复仅作用于回测执行与持仓门禁。
- **普通股重筛（用户 2026-07-14 选择方案 1）**：`us_acs_info` 以 FMP `etf-list` 的 `(symbol, normalized_name)` 复合证据、FMP 类型字段及高置信名称/交易所后缀规则分类；正式修复是对 2026-07-09 已上传 snapshot 的保守子集重筛，不用 2026-07-14 新候选静默扩张历史样本。EOD 与 marketCap 年分区只按同一 allowed symbol 集做行过滤，不排序、不去重、不改值。
- **基础信息字段级合并（用户 2026-07-14 方案 1）**：canonical `merge_us_acs_info_sources` 对重叠 symbol 保留 screener 身份/分类字段，仅 `ipoDate/delistedDate` 优先取按最新 `delistedDate` 选出的完整 delisted 行；`universe_source` 记录三态，日期字段另记 `fmp:company-screener` / `fmp:delisted-companies` provenance。UOKA 的 FMP `delistedDate=2026-04-16` 等仅称 provider-reported，不得冒充交易所/SEC 官方日期，也不得驱动行情日期平移。
- **基础信息冻结与可恢复缺口（方案 1 门禁）**：刷新后的 symbol 集必须精确绑定已提交 refilter 的 `allowed_symbols_sha256=91b61cdb4fb22c2371443d17e4d820e054c7f2452b58d27a39f15755e8570660`，不能只校验 7,681 行。选行优先级固定为 `current_filtered → current_unfiltered_preserved → existing_snapshot_carry_forward`，三类完整 symbol 清单、计数与旧集合 SHA 写入 `snapshot_meta.json#universeFreeze` 并互斥全覆盖。carry 行值原样中继；为使新旧 schema 可写，旧 ISO `ipoDate/delistedDate` 字符串只允许做语义等价的日级 datetime normalization，禁止邻日平移、时区偏移、数值日期猜测或无效值静默转空。若旧 snapshot 早于 provenance 字段，非空日期对应的空 source 不得猜测为某个 endpoint，必须逐 symbol+field 写入 `legacy_provenance_gaps(reason=pre_provenance_snapshot)`，且正式 gate 只允许 carry 集内被精确枚举的这类历史缺口。当前 endpoint 行不得用旧 snapshot 值回填。
- **无效值 source-normalization（0.3.14 当前口径）**：legacy full EOD 仍按既有规则隔离坏 bar，但不构成 provider VWAP 可消费证据。四张 cash-adjusted OHLC 必须有限且严格为正，并满足 `high>=max(open,low,close)`、`low<=min(open,close)`；actual volume 必须有限且 `>=0`。direct OHLC4 仅在四价有效时按算术均值生成，与 volume 是否为 0 无关。source-normalized matrix 继续保留 ATRI；研究门在所有结构检查前仅对 US ABCM 工作副本删去 ATRI 列。禁止用 max/min、前值、十进制猜测或旧 amount/VWAP/turnover 代理“修好”供应商事实。
- **官方 session 轴（用户 2026-07-14 方案 1；0.3.13 输入收窄）**：对每所 `e`，`S_e = weekdays(queryFrom..queryTo) - {date | isClosed=True}`；全市场 `S_all = S_NASDAQ ∪ S_NYSE ∪ S_AMEX`。`isClosed=<NA>, isFullyClosed=False` 的早收市日保留。当前五张物理输入（四张 cash-adjusted OHLC + actual volume）过滤并精确 reindex 到同一 `S_all` 主轴；官方 session 完全缺行情时整行 NaN。禁止 Sunday→Friday 或任何邻日映射，禁止 raw→matrix ffill/bfill/interpolate。
- 原始上传归档在清理临时 `transfer/` 前转存为 `/lakebase/data/raw/fmp/_archive/us_abcm_fmp_raw_2005_2026.tar.gz`，字节必须保持不变，SHA-256=`25c830140e6d904878937d10b5a3cc11a0d81d733d4773340a96b2b4fea1da92`；计划/输入任一 SHA 漂移即 fail-closed。
- 0.3.14 训练启动 DAG 只检查 `calendar → adjusted close → adjusted open/high/low + actual volume → research exclusion`；上云前必须读取五张输入及 calendar 的四节 `.md`，经 store/footer 核验覆盖与水位，再记录 ATRI 在各矩阵是否出现及被过滤的列/单元格数，随后在研究工作副本做 duplicate/inf/OHLC/volume/direct-OHLC4 结构 DQ。ATRI 之外任何 fp32 overflow 仍须失败；历史 7/8-matrix 门只作 r2 审计。
- Raw calendar gate 必须确认 NASDAQ/NYSE/AMEX 三所齐全、三所 query 范围一致、`(queryExchange,date)` 唯一、日期不越界，且 full-close/early-close 三态语义合法。
- 正式 matrix gate 以调整后 close 的官方 session 轴为主轴；四个调整后 OHLC 必须完全同轴，actual volume 允许证券覆盖不同但必须确定性 reindex。OHLC4 只能在 pack/runtime 内由同日四价直接派生，不新增物理 matrix 依赖。
- 当前特征门只统计五张物理输入矩阵，并验证 direct OHLC4 公式。以调整后 close 的日期/股票轴对齐、确定性排除 ATRI 后，按正式字段顺序 `[open_adj,high_adj,low_adj,close_adj,volume_actual,ohlc4_adj]` 构造 `<2019` 六通道联合 finite mask；每个日期至少有 `MIN_CROSS_SECTION=30` 个有限标的，并证明至少存在 50 个 daily 30-session 与 weekly 150-session 完整 stock-date 窗口。
- **WLL 异常处置已裁定（用户 2026-07-14 方案 1；0.3.13 门更新）**：WLL Sunday 等非 session 记录保留在 raw 供审计，但不进入 matrix；缺失的 Friday/官方 session 保持 NaN，不映射、不补值、不删除 WLL、不缩短 daily 30/weekly 150 窗口。正式 GPU 训练只由当前五张物理输入、calendar、direct-OHLC4 与 path-specific pack 完整门控制。
- 训练前必须核验五张物理输入 matrix 的 metadata/store/footer/覆盖期，并验证 fresh path-specific pack 的字段顺序、scaler 形状、`research_excluded_symbols=[ATRI]`、symbol 轴无 ATRI 及 code+content identity；旧 pack、旧 7/8 张输入门和 r2 checkpoint 不得作为 0.3.14 成功证据。
- gate 运行状态必须绑定当次 `run_id`，启动时原子覆盖为 `RUNNING`，失败覆盖为 `FAILED`，只有当次 exitcode=0 才能覆盖为 `COMPLETE`；不得将旧 complete 标记当成当次成功。
- ECS 数据 gate 与正式训练启动前须记录 `lakebase-mount.service` 当前恢复基线（本轮已知 `NRestarts=3`），且 gate/构建期间不得增长；PTY daemon 退出不得误报为远端任务退出。
- 用户 2026-07-14 最新存储裁定：FMP raw 事实源固定为 `/lakebase/data/raw/fmp/`；`/lakebase/panyue/aqh-data/raw/` 是个人 overlay 实目录，其中 `fmp -> ../../../data/raw/fmp` 与其他共享源一致。项目链接仍为 `/lakebase/panyue/aqh/.data -> ../aqh-data`，matrix 仍落 `/lakebase/panyue/aqh-data/matrix/`。
- 禁止上传本地约 4.6GB matrix，禁止携带 `_symbol_cache`、`_state*.json` 或无关 FMP 数据集；`/lakebase/panyue/transfer/` 仅是临时传输面，归档转存且验 SHA 后整体清理。
- 若任一 matrix 起点/缺口不满足窗口要求, **停下 AskUserQuestion** (修数据/改区间/改参数三选), 不得自行降参 (P13 同级硬约束)。

### 5.1 0.2.x legacy 数据源切换对照

> 下表仅解释既有 r2 checkpoint/回测，不是 0.3.2 新数据契约。FMP 日更生产链全门通过后必须另增正式对照表；WRDS 只作抽样验证，不得覆盖 legacy 身份。

| 原字段 (abcm r2 / 米筐) | 实际字段 (us_abcm / FMP) | 语义差异 | 影响评估 |
|---|---|---|---|
| `ricequant_cn_eq_stock_quote_1d_high` (后复权) | `fmp_us_acs_eod_1d_high` (split-adjusted) | FMP 仅 split-adjusted, 不含 dividend adjustment | 分红日价格有跳口; scaler per-position 可部分吸收; 长期回测可能有微小偏差 |
| `ricequant_cn_eq_stock_vwap_1d_vwap` (后复权) | `A_proxy/V_actual = OHLC4_cash_adjusted` | FMP 无真实 amount，故是与 A 股 ABCM 既有 OHLC4 一致的明确代理；provider VWAP 禁用 | 不声称逐笔真实 VWAP；保持模型输入公式可复算 |
| `ricequant_cn_eq_stock_turnover_1d_today` (成交额/流通市值) | `OHLC4_nominal×V_actual/marketCap` (代理成交额/总市值) | 分母用总市值而非流通市值；总市值 ≥ 流通市值，导致 turnover 偏小 | 量级差异由 scaler 归一化吸收；排名信息保留 |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | 股票 `adj_factor=None`，另用 `fmp_us_acs_dividend_event` 现金入账 | 价格已 split-adjusted；`adjDividend` 与该股数口径一致 | 不对价格二次复权；回测总收益含税前现金分红 |
| `ricequant_cn_eq_stock_shares_1d_circulation_a` | 无 (FMP 无历史流通股) | 用 marketCap 近似 turnover | 如上 |
| `ricequant_cn_cs_basicinfo_listed_date` | `fmp_us_acs_info_static_listed_date` (ipoDate) | FMP provider-reported，字段 source 可审计；非交易所/SEC 官方日期，coverage 以当次 DQ 为准 | 仅审计参考；r3 server-aligned 样本门不消费该字段 |

## 6 因子集声明

当前 BaseFactor 注册保持单类：`factor.py` 的 `Factor` 继续对应 weekly 路径，不新增未经用户裁决的 factor_code。daily 与 weekly 已在 trainer 中以独立 variant/pack/checkpoint/formal 落地；daily 是研究训练产物，待后续决定“独立注册”或“与 weekly 的组合规则”后再进入 BaseFactor 发布。

| 类名 | factor_code | factor_name | category | frequency | origin | 角色 | 下游 |
|---|---|---|---|---|---|---|---|
| `Factor` | `US_ABCM_RGRU_COMBINED` | `ABCM式GRU深度学习合成因子(美股)` | other | D | self_built | 0.3.14 weekly faithful 五 seed 合成 runtime，研究股票轴显式排除 ATRI；daily 暂不注册 | standard raw score |

## 7 Backtest 参数表

### 7.0 0.3.30 当前 2019 research diagnostic

| 参数 | 月度 | 周度 |
|---|---:|---:|
| `n_groups` | `20` | `20` |
| `rebalance_mode` | `month_end` | `week_end` |
| `entry_lag` | `1` | `1` |
| `direction` | `high` | `high` |
| `group_weight` | signal-T log-relative market cap | 同左 |
| `close` | cash-total-return-adjusted close | 同左 |
| `single_side_cost` | `0.0015` | `0.0015` |
| `boundary` | 2019 selected-seed research only；NON_PIT；no serving/formal | 同左 |

组别按 signal-T score 确定，不能按未来收益、T+1 可成交结果或期末价格重排；执行失败权重留现金，期末无价权重按 0 收益并单列审计。输出是市值调整后的后验研究净值，不替代下述 0.2.x RQAlpha legacy 口径，也不声称解决退市终止价值缺口。

> 以下 7.1–7.4 为 0.2.x legacy。0.3.3 后正式 RQAlpha 回测仍暂停。

> 0.3.3 正式回测暂停。下表的 `adj_factor_field=None`、`exclude_suspended=false`、`NON_PIT_ORACLE_10D_LAST_LEGAL` 仅用于解释既有产物；新数据和新 universe 全部门禁 PASS 后，必须建立新 run identity 与独立参数表。

### 7.1 score 计算 (FactorRunner.run_many)

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `start` | `2020-01-01` | [用户裁决] | serving 起点；formal 首个有效 session 为准 |
| `end` | `2026-07-08` | [动态 matrix 公共水位] | serving 与行情公共终点 |
| `universe` | formal 冻结普通股列轴；逐日以 `finite(score) & finite(close)` 为有效池 | [用户裁决] | 不调用 A 股 `all_market` resolver；与推理 mask 和 FMP 行情可用性一致 |
| `close_field` | `fmp_us_acs_eod_1d_close` | [FMP 限制] | FMP split-adjusted close；同时提供官方 US session 轴 |
| `adj_factor_field` | `None` | [FMP 口径] | 该 legacy close 已 split-adjusted；虽然 0.3.3 已有独立本地 adjfactor，也禁止再次相乘 |
| `dividend_event` | `fmp_us_acs_dividend_event` | [用户 2026-07-17 分红复权指令] | 只改变回测现金账务，不改变 score、formal、训练输入或成交价 |

### 7.2 标准 Backtest (FactorScoreBacktestParams)

| 参数 | 月度 | 周度 | 来源 |
|---|---:|---:|---|
| `n_groups` | `20` | `20` | [继承 abcm r2] |
| `rebalance_mode` | `month_end` | `week_end` | P13；月末/周末最后一个交易日出信号 |
| `rebalance_period` | `20` | `5` | [继承 abcm r2]；标准产物整数字段 |
| `entry_lag` | `1` | `1` | P13 (T+1 close 调仓) |
| `direction` | `high` | `high` | [继承 abcm r2] |
| `standardize` | `rank_pct` | `rank_pct` | [继承 abcm r2]；评价层排序 |
| `winsorize_sigma` | `None` (显式 no-op, post_process 内处理) | 同左 | [继承 abcm r2] |
| `fuzzy_rebalance_start` | `false` | `false` | [继承 abcm r2]；单一信号时点 |
| `exclude_st` | `false` | `false` | [FMP 限制]；不引用 A 股 ST matrix |
| `exclude_suspended` | `false` | `false` | [FMP 限制]；当前无等价美股停牌 matrix |
| `exclude_untradeable` | `false` | `false` | [FMP 限制]；当前无等价美股可交易状态 matrix |
| `benchmark` | `^IXIC` + `SOXX` 代理 | 同左 | 两套结果隔离并消费 dividend-adjusted close；`^IXIC` 仍是 NASDAQ Composite 价格指数（本轮起止点总回报与 full 端点相同），`SOXX` 明确为含分红的 SOX ETF proxy；不生成 `equal_weight` 基线，禁止 runner fallback |
| 费率 | 单边 `0.0015`、买卖对称、含印花税、纯比例 | 同左 | P13；所有 NAV/年化/回撤报 NET |

> `exclude_*` 仍保持标准 `FactorScoreBacktestParams` 的显式 no-op，因为本轮不扩展平台 US 标准；方案 A 的生命周期、证券类型与当日可成交门全部由 US 项目 driver 经现有 matrix 参数/消费接口执行。官方全市场 calendar 只定义交易所 session，不能替代个股状态。

### 7.3 US RQAlpha 执行覆盖（项目层）

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `matrix_root` | 由 CLI 显式传入个人 matrix 根 | [用户裁决] | ECS 当前为 `/lakebase/panyue/aqh-data/matrix`；不写入平台默认 |
| `stock_fields` | `open/high/low/close/volume → fmp_us_acs_eod_1d_*` | [FMP legacy 口径] | 输入已 split-adjusted，故 `adj_factor=None`；本地因子只与后续 nominal EOD 配对，禁止二次复权 |
| `listed_date_mapping` | `matrix_name=None` | [SPEC §5] | IPO 日期只作审计参考，不进入本轮 serving/backtest gate |
| `matching_type` | `current_bar` | P13 | 日频 FMP close 撮合；信号日与成交日由 `entry_lag=1` 分离 |
| `stock_t1` | `false` | [美股制度] | 关闭 A 股账户 T+1 限制；不改变 T 日信号、下一 US session 收盘成交 |
| `round_lot` | `1` | [美股制度] | 仅在项目 worker 内包装合成 instrument；禁止使用默认 100 股手数 |
| `integer_sizing` | `max_affordable_integer_shares` | [用户 2026-07-16 修复授权] | 以实际单边费率做有界整数求解并用公开 `order_shares` 下单；复杂度至多 O(log shares)，禁止进入 RQAlpha `order_target_percent` 的逐股手续费扣减循环；数量域固定 `0..2^53-1`（RQAlpha analyser/Parquet float 路径可精确表示的整数上限）。非正/非有限价格、既有持仓数量超域或金额本身不可表示仍响亮失败；仅“正目标/可负担股数超域”转换为 `quantity_domain_blocked`：拒绝买入、已有持仓立即真实清仓并永久禁入，不截断为 2^53-1，不用最低美元价格阈值替代 |
| `execution_bar_gate` | `finite positive OHLC ∧ high>=max(open,low,close) ∧ low<=min(open,close) ∧ volume>0` | [方案 A] | `volume=1` 允许成交 1 股；不设置任意最低美元价格，不用 vwap 越界一刀切 close |
| `dividend_accounting` | `DividendConfig(matrix=fmp_us_acs_dividend_event)` + `dividend_reinvestment=false` | [用户 2026-07-17 分红复权指令] | 除息日前一官方 session 收盘持仓获得应收；支付日首个官方 session 按 `shares×adjDividend` 入现金；税前 gross dividend，不代扣税、不自动买股；拆股事件 `off`，禁止与 split-adjusted 价格双计 |
| `dividend_artifact_gate` | `consumed_dividend_events.parquet + dividend_receivables.parquet + dividend_audit.json + portfolio.parquet` | [0.2.35] | preflight 先强制正式 universe×窗口内 consumer event 非零、ticker 为 canonical 大写、engine close calendar 与 formal/官方 session 精确一致；随后逐事件复算 entitlement，逐日/逐证券核对 ex-date 至 payable 前的应收分红，并核对应付日现金及组合 cash/value 变化；非持有人零入账、同事件不得重复、事件总额与引擎入账逐日一致；缺失/漂移 fail-closed |
| `lifecycle_exit` | `fmp_us_acs_info_static_delisted_date` + `oracle_lead_sessions=10` + 合法 OHLCV mask | [用户 `NON_PIT_ORACLE_10D_LAST_LEGAL` + 0.2.32] | 有 D 且存在 `L_P=max(legal bar<=D-10)` 时在 L_P 真实退出；无 L_P 时 P 日仅永久 block；无 D 且 global `L<run_end` 才取 L；P 后 bar 禁止参与，`L==run_end` 禁止 fallback；真实卖出失败逐日重试 |
| `reentry_gate` | `exit_triggered ∨ oracle_non_primary ∨ quantity_domain_blocked` | [用户 `NON_PIT_ORACLE_10D_LAST_LEGAL` + 0.2.30] | 首次 oracle 退出信号后永久禁止买入；FMP 退市日起的 `oracle_non_primary` 是终验硬门；last-legal fallback 从 L 起同样永久禁入；正目标数量首次超出精确域时从当日永久进入 `quantity_domain_blocked`；当前 `non_common_from={}`；已有持仓只允许卖出。non-primary 生效日的顺序固定为：禁止新买 → 仅重试此前已经登记的 lifecycle/quantity 强制 pending → 立即断言硬门持仓为零 → 普通调仓 → 终态再断言；普通调仓清仓不得掩盖缺失的提前强退 |
| `liquidation_retry` | `forced_pending_before_hard_gate + scheduled_pending_after_hard_gate + persistent_latest_target` | [用户 2026-07-16 僵尸持仓核验 + 0.2.30] | 生命周期强退、数量域强退和普通调仓移除的未完成卖单统一进入 `pending_liquidations` 并逐日重试，但执行顺序分层：reason 非 `scheduled_rebalance_remove` 的既有强制 pending 允许在当日 non-primary 断言前只卖不买；卖出失败、非法 bar、拒单或部分成交时紧随其后的硬断言必须当日 fail-closed。普通 pending 必须等硬门通过后才处理，不能替代提前强退。driver 持久保存最近一次正式调仓目标集合；后续正式调仓重新纳入目标时，生命周期/数量域原因永不取消，普通原因在非法 bar 期间继续保留并阻止 task PASS，但因仍属于最新目标不得执行迟到卖出，首次恢复合法 OHLCV 时取消。若更新后的最新目标再次移除该标的，则恢复逐日卖出。禁止把“目标重新出现”当作可交易证明，也禁止旧卖单覆盖最新目标意图 |
| `delist_settlement` | `no_stale_refund` | [`NON_PIT_ORACLE_10D_LAST_LEGAL`] | 不依赖 RQAlpha 以旧市值自动返现；oracle 强制退出须产生真实整数股成交与 0.0015 费用，否则任务失败；持仓数量下降必须能与 trades 逐股对账 |
| `position_lifecycle_gate` | `fail_closed` | [用户 2026-07-16 僵尸持仓核验] | task 终验重算最后正式 session 的正持仓、禁持持仓、未决清仓、三类静态状态及动态 `quantity_domain_blocked` 生效后重买、无成交持仓消失和 NAV/positions 提前终止；每个终端正持仓的 `last_legal_bar` 必须精确等于最后正式 session，否则列入 `terminal_untradeable_holdings` 并 FAIL；所有明细写入独立审计产物 |
| `artifact_reconciliation` | `order_book_id + exact_integer + unconditional_order_set + precommit_replay` | [用户 2026-07-16 僵尸持仓核验 + 0.2.33] | `order_book_id` 是 BRK.B 等点号 ticker 的唯一证券主键，展示用 `symbol` 不得要求与之相等；无论 filled event 是否为空，都必须证明非零 execution event 的 order_id 集与 trades order_id 集精确一致，整股数量与 0.0015 费用逐 order 一致。execution audit 必须持久化 runtime `quantity_domain_blocked`，artifact reload 只能从该独立 lineage 重建 position audit，禁止从 recorded position audit 自证；task `_SUCCESS.json` 只可在写后完整 replay PASS 后提交。标准输出 JSON 按文件 schema 校验：`warnings.json` 根为 list，其余 `REQUIRED_JSON` 根为 dict；不得放宽身份/marker/audit 的 dict 门 |
| `worker_isolation` | `spawn + max_tasks_per_child=1` | [RQAlpha 状态隔离] | 每个子进程只执行一个组合任务 |
| `max_workers` | `5 total` | [用户最新裁决 2026-07-16] | ECS CPU 节点同时最多 5 个 spawn 业务 worker；monthly/weekly 各 20 个 group task，两套 benchmark 复用同一组 group marker；控制进程与 `resource_tracker` 不计入 5 个业务 worker |
| `matrix_preload` | `None` | [用户指定直接接口] | 最多 5 个隔离 worker 直接读取显式 FMP matrix；保持每子进程 OMP/BLAS/Arrow 线程为 1，不创建或清理额外预载目录 |
| `mode_scheduling` | `single all-mode coordinator: monthly(5) → weekly(5)` | [用户最新裁决 2026-07-16] | 全新独立 run 只启动一个 `all` coordinator；monthly 20 个 task 与对应双基准门通过后，顺序执行 weekly 20 个 task，最后由同一 coordinator 写根最终门。任一时刻业务 worker 不超 5；不恢复、不复用、不触碰任何旧 run |
| `run_identity` | `NON_PIT_ORACLE_10D_LAST_LEGAL_GROSS_DIVIDEND` + 新契约版本 + driver/`us_execution.py`/formal/OHLCV/static-delisted-date/dividend/benchmark-total-return/fee/sizing/position-audit SHA | [用户快速 oracle + 0.2.34] | lead=10、last-legal、分红现金流、helper SHA 与合法 bar 映射进入 task/mode/root identity；旧 run/marker 永不复用 |

执行方式固定为 US 项目层 driver 临时包装现有 runner；退出后恢复父进程内的函数引用，不修改 `quant_core` 文件。`Factor.post_processing` 仍是 `MAD_WINSORIZE_3SIGMA → rank_pct`。driver 对 formal 逐日执行该链，并证明对结果再次 `rank_pct` 精确幂等后，作为 `preprocessed_score` 交给标准分析器；任何日期不幂等即 fail-closed。

### 7.4 Runtime / artifact 输入

| 参数 | 当前值 | 备注 |
|---|---:|---|
| `training_mode` | `inference_only` | 回测严禁触发训练或重写 checkpoint |
| `runtime_env` | `aliyuncs_ecs_cpu` | 推理已由 GPU 正式 run 完成；回测在 ECS CPU 执行 |
| `artifact_inputs` | `rounds/r2/results/formal_factor.parquet` + `formal_factor.meta.json` | 启动前校验 SHA、shape、日期轴、symbol 轴与元数据身份 |
| `output_root` | 新 run 显式传入的独立绝对目录 | 必须与旧 `rounds/r2/backtests` 及旧 run 的任何输出根物理隔离；run identity 必须含 `NON_PIT_ORACLE_10D_LAST_LEGAL`；禁止 seed、复制或复用旧 marker |
| `monthly_output` | `<output_root>/monthly/benchmarks/` | 月度双基准聚合目录；根 `_SUCCESS.json` 仅在两分支均 PASS 后落盘 |
| `weekly_output` | `<output_root>/weekly/benchmarks/` | 周度双基准聚合目录；与月度隔离，禁止互相覆盖 |
| `index_benchmark_outputs` | `<output_root>/{monthly,weekly}/benchmarks/{nasdaq_composite,soxx_proxy}/` | 完整标准 DataFrame、图表、审计与分支 `_SUCCESS.json` 均落在这两个子目录；复用同一 score、含分红 group NAV 与交易口径，只替换 dividend-adjusted `benchmark_field`/选中列 |

## 8 Backtest 预期 (锚点)

| 锚点 | 判定口径 | 参考值 |
|---|---|---|
| A1 基线复算一致 | r2 formal 复算 IC/多头与训练输出一致 | 待训后填入 |
| A2 口径防漂移 | pack/resume/checkpoint 存 code+pack SHA；2019 cold-start、2020+严格 warm-start | - |
| A3 预期 IC 范围 | 月度 IC20 预期 0.05-0.15, 周度 IC5 预期 0.04-0.12 [假设] | 美股量价效率可能低于 A 股 |
| A4 预期多头收益 | 月度 top5% NET 年化预期 5%-15% [假设] | 待训后校准 |
| A5 NASDAQ Composite 相对表现 | 月度/周度 long NAV 相对 `^IXIC` 的年化、Sharpe、回撤与相对净值 | 待正式指数比较后填入 |
| A6 SOXX 代理相对表现 | 月度/周度 long NAV 相对 `SOXX` ETF 的年化、Sharpe、回撤与相对净值 | 仅称 SOX proxy，不冒充精确 PHLX SOX |

> ⚠️ `SOXX` 跟踪的指数口径并非精确 PHLX Semiconductor/SOX；本轮只将其作为用户裁定的可交易代理。任何报告、JSON、图表标题均必须保留 `proxy` 标识。`^IXIC` 为 NASDAQ Composite 价格指数。

## 9 前视偏差清单

- [x] **当前阶段无 RQAlpha**: 特征、pack、训练与推理只使用截至 T 的四张 cash-adjusted OHLC 和 actual volume，并在内存直接派生 OHLC4；不读取 amount/VWAP/turnover/marketCap、paymentDate 应收、组合持仓或任何回测账户状态。
- [x] **两路径无周化前视**: daily/weekly 都从截至 T 的连续官方日线切片；weekly 只是 150 日窗口按 5 日成块，不使用未来周末或周 K 聚合。
- [x] **现金因子不改量**: `F^cash_t` 只乘四个 full OHLC；V 固定为 nominal actual volume，禁止乘 cash factor 或改用 full volume。
- [x] **训练依赖最小化**: daily/weekly 只依赖四张 cash-adjusted OHLC 与 actual volume；amount、provider/local VWAP、turnover、marketCap 不得进入 pack/scaler/model/runtime/启动门。
- [x] **direct OHLC4**: `ohlc4=(open_adj+high_adj+low_adj+close_adj)/4` 只使用同日截至 T 可见的四价；volume=0 不得把 OHLC4 置 NaN。
- [ ] **未来收益对齐**: `fwd_total_ret_long` 只用于训练/验证; 推理与 `calc()` 禁止访问 T+1~T+1+LONG_HORIZON 收益 (0.3.32 起即 T+1~T+11)。
- [ ] **训练标签截止**: `label_end <= train_asof`; 年末标签跨年样本不得进入服务下一年的训练集。
- [ ] **公告日 PIT**: 所有 matrix 消费用 `ann_date <= T` 切片。
- [x] **scaler 前视**: daily/weekly scaler 候选域只用 `<2019`，相对 A 股 `<2017` 随 pre-roll 年平移；2019 及以后不得参与拟合。
- [ ] **横截面时序**: 损失只在单日 batch 内计算 (`batch_size_dates=1`); 推理必须 `model.eval()`。
- [ ] **双向 GRU 边界**: 双向仅作用于 [T-149, T] 窗口内, backward 方向不越过 T。
- [ ] **serving 一致性**: serving 年逐日推理, 特征/scaler/universe 与训练同源。
- [ ] **serving mask 无标签**: serving 仅由截至 T 的 `feat_day_available` 决定，禁止读取 `fwd10/fwd20/y_eval/KNN`。
- [ ] **年度链**: 2019 clean cold-start 只产 pre-roll checkpoint；2020–2026 同 seed、同 path、同 fresh r3 variant 只承接上一年 checkpoint；2019 不产 serving/formal，仅允许物理隔离的 `stage1_diagnostic` 后验评价。
- [ ] **数据妥协**: matrix 越界必须停下询问, 不得降窗口/缩年限/改起点 (P13 同级)。
- [x] **ATRI 数据妥协隔离**: 仅 US ABCM pack/scaler/train/serving/formal 排除 ATRI；raw/matrix 原样保留，pack 契约锁定排除清单，其他候选不自动排除；恢复须另行数据复核与 SPEC bump。
- [x] **旧代理隔离**: amount/VWAP/turnover/marketCap 旧产物只读审计，不得被 0.3.14 代码、manifest 或启动门引用。
- [ ] **session 轴**: raw→matrix 只按官方 `S_all` 过滤/reindex，禁止邻日映射或行情填充；早收市保留。
- [ ] **永久证券标识**: 全历史 join 以 permanent security ID 为主键，ticker 只作展示；ticker/name/exchange 的有效区间不得重叠或跨证券复用串接。
- [ ] **证券分类 PIT**: T 日 universe 只能消费截至 T 可见且在 T 生效的分类证据；当前 snapshot、最新名称或后缀不得回填历史。
- [ ] **universe 阈值参数化**: penny/new-listing/long-halt 的 enabled/value 必须来自运行配置并写入 run identity；raw 与 source-normalized matrix 禁止 hardcode 或据此删行删证券。
- [ ] **penny PIT**: 启用阈值时，T 日名义未复权 close 仅决定 T+1 eligibility；禁止用未来拆股已改写的 adjusted history 判定历史 penny 状态。
- [ ] **交易状态 PIT**: 缺 bar 不等于 halt；halt、恢复、OTC 迁移与退市必须分别消费权威公告可见日和生效日。
- [ ] **公司行为复算**: nominal OHLCV + distribution + factor 必须可重建调整序列，price/share/volume 因子与现金/非现金分配逐事件对账，禁止价格与现金账务双计。
- [ ] **退市双链隔离**: PIT warning 只使用退市前已公开信息；`DLRET`、终止对价及 successor value 仅用于事后组合结算/标签，不得进入退市前 score 或 universe。
- [ ] **源时效性**: 月度/修订型历史源不得单独承担实盘门禁；每日增量源必须通过 watermark、延迟与缺口门后才可发布 eligibility。
- [ ] **0.2.x legacy 隔离**: 以下静态退市日、未来 last-legal bar 与旧现金分红条款只用于解释已归档产物，不得进入 0.3.0 正式 run。
- [ ] **状态日期语义**: FMP `delistedDate` 仅是 provider-reported 当前快照；完整 OHLCV 的最后合法 bar 同样是未来事实；当前变体必须标记 `NON_PIT_ORACLE_10D_LAST_LEGAL` |
- [ ] **退市前视隔离**: 本次不声称 SEC/PIT；静态 `delistedDate` 与 last-legal 只允许进入隔离的 oracle run identity，不得混入后续 PIT 正式结果 |
- [ ] **退出执行**: 常规 score 仍为 T 日信号/T+1 close；有 D 且存在 `L_P=max(legal bar<=D-10)` 时在 L_P 真实卖出；从回测起点至 P 无合法 bar 时只永久禁买且不伪造成交；无 D 但 global L 未右删失时执行 L；P 后/退市后 bar 不参与解析，真实 E 当日必须通过合法 OHLCV 门 |
- [ ] **退市后不可重入**: 首次 oracle 退出信号后永久禁买；FMP 退市日起的 `oracle_non_primary` 状态下任何组均不得买入 |
- [ ] **证券类型局限**: 当前快速 oracle 不消费未完成 SEC 非普通证券证据，`non_common_from` 显式为空；该局限必须进入报告 |
- [ ] **分红无信号前视**: FMP 当前事件快照只允许由引擎在真实 ex-date/支付日触发现金账务，不进入 score、universe、目标权重或成交价；`declarationDate` 仅作来源审计。provider 公告日晚于 ex 时只将 matrix 公告字段置空并保留原值/异常标记，不据此前移可见日。 |
- [ ] **分红不双计**: 股票 OHLCV/成交价继续 split-adjusted，`adj_factor_field=None`、split event=off；只加一次 `adjDividend` 现金。benchmark 才使用独立 dividend-adjusted close。 |
- [ ] **分红持仓时点**: entitlement 固定为 ex-date 前一官方 session 收盘持仓；ex-date 当日新买不得得息，前一 session 收盘已卖不得得息；合法 paymentDate 非 session 向后对齐首个官方 session，禁止向前平移；provider paymentDate<ex 时按 0.3.8 授权将支付基准回退为 ex-date，并保留原值/异常标记。 |

## 10 历史经验

| 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|
| abcm r1/r2 全流程 | 成功 | SPEC.3-4 (参数/因子定义) | 美股直接继承 r2 忠实口径, 首轮不引入新变体 |
| r3 中性化错误 | 失败 | SPEC.9 (前视) | 保持原始收益标签, 不擅自中性化 |
| scaler 越界降参 | 失败 | SPEC.9 (数据妥协) | 首尾覆盖正常仍可能被非 session 脏轴破坏完整窗；必须用官方 calendar + 150 session DQ，禁止降参 |
| abcm r3 literal runtime 审计 | 成功/修正 | SPEC.3-4/9 | 采用 16+16、out-last、双标签、KNN240/feat-day、mask 隔离与 clean pre-roll；拒绝旧 6+6/h_n+proj/上市日门。 |
| 机器学习动态 universe | 失败经验 | SPEC.3/4/9 | broad master 不能冻结成全服务期固定股票列；每个训练年度按 `train_asof` 重建 model universe，逐日 eligibility 另行参数化，checkpoint 记录 `symbol_universe_asof/universe_source/eligibility_policy`。 |
| checkpoint manifest 审计 | 方法经验 | SPEC.4/9 | 0.3.x 新生产数据 checkpoint 除代码/pack SHA 外，继续强制 `train_asof/label_cutoff/serving_start/end/universe_policy` 机器门，旧 FMP checkpoint 不得静默复用。 |
| 事件表快照前视陷阱 | 失败经验 | SPEC.5/9 | distribution/delist/lifecycle 每个字段必须区分公告、除权、生效、支付和来源可见时点；终态字段不得锚定早期日期回填历史，需以事件流与原文样本对账。 |
| ABCM alpha/beta 分解溯源 | 理论经验 | SPEC.2/3.3/3.4.1 | alpha 用方向损失、risk 参与解释力与正交剥离具有明确经济依据；不能把 train total 与 faithful val R² 的差异直接解释为错误。 |
| ML 训练可观测性 | 方法经验 | SPEC.3.4/3.4.1 | 逐 epoch 同时记录损失分项、验证指标、样本数与梯度，结构化产物只解释训练过程，不改变 early stop。 |

## 10.1 后续课题 — Stage-2 树模型 (未启动, 仅登记设计)

> **状态**: 课题登记, **不进入当前轮次**。用户 2026-09-02 裁定: 树模型是**选股模型定型之后的延伸课题**;
> 在 ABCM Stage-1 (窗口 / 早停 / 样本池 / 超参) 收敛定型前不启动。本节只冻结设计意图与已勘定的事实, 供将来立项时直接引用。

**定位**: ABCM 在美股的实测结论是 risk 块解释力主导、alpha 增量恒定在 0.0011–0.0022 (联合 R² 的 1.3%–4.3%, 8 候选跨 4 倍 w_mse / 20 倍 λ_orth / 3 倍头数 / 3 倍 lookback 均不敏感)。因此 Stage-1 的产出重新定位为**弱因子集**, 由 Stage-2 树模型承担"在当前市场状态下选择最合适的弱因子"这一职能。

**构造范式 (参考 `factor/panyue/abcm_research/exploration/tree_r1.py`)**

A 股 abcm 有两条已验证路径, 差别**只在重训频率**, 特征结构相同 —— 两者的特征都是**当期截面的弱因子**, 均**不做 W 日回看展开 (flatten)**; 时序性通过模型参数随时间重训体现, 而非特征的时序展开。

| | 长树 `cmd_fit` | 短树 `cmd_fit_hy` (华源式) |
|---|---|---|
| 重训频率 | 年度 (一年一个模型) | **逐月** |
| 训练窗 | 验证年 Y−1 整年 | 滚动 12 个月 |
| embargo | 无 (年度粒度天然隔离) | **有** — 训练窗裁到窗内倒数第 12 个交易日, 防 10 日标签前视 |
| 标签 | `cs_zscore(fwd_ret20)`, 可选行业+市值中性化 | `fwd_ret10` 行业(SW1)+log市值中性化 + 截面 zscore |
| 特征预处理 | 逐列按 trade_date 截面 `rank_pct − 0.5` | 同左 |
| 样本门槛 | — | 窗内交易日 < 60 跳过; 训练样本 < 5000 跳过 |
| 聚合 | per-seed 预测 → 截面 zscore → 跨 seed 等权 | 同左 |
| A 股战绩 (r4, weekly) | Sharpe **1.055** (R4 8×8) / **1.087** (R3 16×16) | Sharpe **1.006** (R4 8×8) |

A 股结论: **长树略优于短树**, 且 weekly 全面优于 monthly。另注: `xlstm_factorvae_multifreq` 的 a6 上华源短树曾全 horizon 判负, 但那是 **12 头 (6α+6risk)**; abcm 为 16/16 或 8/8, 差异符合"信息上限由 Stage-1 宽度决定"的既有结论, 两者不矛盾。

**美股 Stage-2 设计意图 (用户 2026-09-02)**

| 项 | 取值 | 说明 |
|---|---|---|
| 重训方式 | **滚动重训** | 对齐短树范式; 用户直觉"树选择最合适的弱因子进行择时"对应的正是参数时变, 而非特征 flatten |
| 特征维度 | **Seeds × 32** | 每个 seed 的 16 alpha + 16 risk; 当期截面, 不做 W 日 flatten |
| 特征预处理 | 逐列截面 `rank_pct − 0.5` | 对齐 abcm; LGB 按 rank 分裂, 对单调变换不变 |
| 标签 | 未来 N 日收益, **口径待消融** | 候选三档: raw / `cs_zscore(raw)` / raw 减当日等权市场收益。**注意**: Stage-1 的 alpha 与 risk 头输出均已做截面 zscore (`AlphaHead.forward` 与 `_cs_zscore(risk_head)`), 特征横截面中性; 若标签取 raw (含市场共同成分), 树无法从中性特征预测市场方向, 只会转去拟合 beta 暴露 —— 而这正是 risk 头已在做的事。此机制从本仓库代码结构即可推出, 不依赖外部研报 |
| 超参 | 以 abcm `LGB_PARAMS` 为起点, **按美股数据量微调** | 见下方样本量与已知缺陷 |
| 判负诊断 | **强制内置** | `corr(delta, fwd)` 与升权名/降权名实际收益。xlstm hytree 判负时为 −0.021 (t=−11.69) 与 0.453% vs 0.750%。两者为负即停, 不看 IC |

**美股样本量 (当前 universe 口径实测, 2026-09-02)**

口径 = `pack.identity_support` (当前普通股非 ADR + listed/delisted 区间 + 253 排除清单 + S2 门 nominal close > $5 且 market_cap > $2 亿, 逐日施加)。

| 年 | 日均标的 | 全年出现过 | 始终在池 | 股票-日 |
|---|---:|---:|---:|---:|
| 2006 | 761.0 | 1612 | 265 | 191,006 |
| 2010 | 1548.6 | 1740 | 1388 | 390,238 |
| 2014 | 2121.4 | 2333 | 1911 | 534,587 |
| 2017 | 2415.2 | 2704 | 2181 | 606,214 |
| 2018 | 2529.4 | 2836 | 2195 | 634,870 |
| 2019 | 2537.8 | 2865 | 2253 | 639,534 |
| 2021 | 3470.3 | 4292 | 2694 | 874,520 |
| 2024 | 2742.3 | 3259 | 2343 | 691,056 |

全期合计 **11,408,439 股票-日** (2006-01-04 → 2026)。要点: ① **2006 实质不可用** (日均 761, 可训练日均仅 11.4, 年初 KNN240 历史不足), 故 walk-forward 最早可用模型年为 **2017** 而非 2016; ② 2021 是 SPAC/IPO 潮异常峰 (日均 3470, 较 2019 高 37%), 跨年训练需留意风格差异; ③ 样本量随年份单调上升, 早年天然低权重; ④ 约 21% 标的年内进出池 (2019: 始终在池 2253 vs 出现过 2865), 因 S2 门逐日施加。

**超参微调方向 (相对 abcm `LGB_PARAMS`)**

abcm 现值: `num_leaves=200, min_data_in_leaf=1000, subsample=0.5, colsample_bytree=0.8, num_boost_round=200`, 无 early stopping / 无 L1L2 / lr 默认 0.1。

- **★ 已勘定缺陷**: abcm 的 `"subsample": 0.5` **从未生效** —— LightGBM 中 `subsample` (= `bagging_fraction`) 必须配 `subsample_freq` (= `bagging_freq`) > 0 才启用。本地实测 (lightgbm 4.6.0): 只设 `subsample` 时预测结果与完全不设 bagging **逐位相同**。美股实现必须显式设 `subsample_freq`, 并知悉 abcm 历史结果是在**无 bagging** 下取得的。此项应回告 A 股线。
- 样本量: 滚动 12 月窗在美股约 2500 标的 × 250 日 ≈ **62 万样本/窗** (A 股 abcm 约 125 万/年窗), 故 `min_data_in_leaf` 不宜简单沿用 1000, 需按窗内实际样本比例重定。
- **有效独立样本远小于名义值**: 标签重叠 (N 日标签使相邻 N 日样本高度相关) + 横截面共同因子驱动, 有效独立观测约在**几千量级**。树复杂度须按有效样本量而非名义样本量设定; CV 必须严格按时间切分, 且保留 embargo。
- 建议新增 abcm 未用的 `early_stopping_rounds` 与 L2 正则, 具体值待立项时消融。

**对照实验 (照搬 abcm 现成设计)**: abcm `cmd_fit` 有 `--alpha-only` 变体 (只喂 16 alpha 不含 risk)。美股 alpha 增量近乎为零而 risk 主导, 此对照可直接回答"树能否从 risk 头榨出 alpha 之外的信息" —— 若 alpha-only ≈ all-32 则不能, 若 all-32 显著更优则支撑"Stage-1 转 risk 模型 + Stage-2 树"的整体设想。

## 11 版本记录

- `0.3.42` (2026-09-03): **云训练吞吐优化 — 同卡多 seed 并行 + CUDA MPS**。纯运维改动,
  **模型 / 特征 / 标签 / 损失 / optimizer / 早停口径 / 费率 / universe 全部不变**。
  **① 必开 CUDA MPS。** 不开 MPS 时同卡多进程是时间片轮转, 各自 kernel 互相排队, 并行等于零增益:
  实测 5090 上 2 并发 161 s/ep (0.92×)、3 并发 245 s/ep (0.91×) —— 做 N 倍的活慢 N 倍多一点。
  开 MPS 后多进程 kernel 进同一 server 上下文、真正共享 SM: 2 并发 110.8 s/ep (**1.336×**)、
  3 并发 137.5 s/ep (**1.615×**), 三个 seed 的 ep 耗时高度一致 (137.3/137.8/137.8 s) 无饥饿。
  RTX 4090 独立复现 2 并发 **1.325×** (98.5 → 148.7 s/ep), 增益非单卡偶然。
  **显存从来不是瓶颈** —— 单进程仅占 6,956 MiB (21%), 3 并发 20,901 MiB (64%); 瓶颈是算力调度。
  开启方式与"确认生效"判据 (须见 `nvidia-cuda-mps-server`, 只有守护没 server 等于没生效) 见 §3.6。
  **② 吞吐判据只用 ep 耗时, 禁用 `nvidia-smi utilization.gpu`。** util 在单进程报 74%、2 并发报 98%,
  但无 MPS 时两者吞吐完全相同 —— 那 26% 的"空闲"不是自动可用的余量。**历史教训**: 曾仅凭
  "3 并发无 MPS 减速 3.14×"就判定"单进程已喂满卡、并行无意义", 并据此退回单进程; 漏掉的前提是 MPS。
  由用户指出后重测才发现并行确有增益 —— 与"数据问题不得绕道改参数"同类, 属于**用单一指标下结论**的错误。
  **③ 计费口径是墙钟, 不是卡时** (用户裁定)。总卡时确与并发数无关, 但墙钟被压缩即直接省钱:
  5090 三并发 + 4090 二并发把 5 seed 全链从单进程的 13.1 h / ¥61 压到 **8.8 h / ¥41, 省 34%**。
  此后评估任何并发/分卡方案一律按墙钟算, 不得只看"总卡时不变"。
  **④ 算力落点**: 阿里云到期后改用 featurize 双实例 —— RTX 5090 (¥3/h) 跑 seeds 990203/3407/1729,
  RTX 4090 (¥1.87/h) 跑 seeds 1447/42。两实例共享同一 NFS `/home/featurize/work` (`nfs_addr` 相同),
  matrix (6.05 GB) / pack (1.7 GB) / `envs/aqh-5090` venv 开机即用, **零重传零重装**。
  **必须按卡分配互不相交的 seed** —— `_checkpoint_ownership` 用 `fcntl.flock`, 跨 NFS 主机不可靠,
  不能靠它防两台机器同跑一个 (year, seed)。4090 用同一 venv (torch 2.8.0+cu128); 其
  `get_arch_list()` 不含 4090 的 sm_89, 靠同 major 族 sm_86 cubin 二进制兼容运行, 数值正常。
  **⑤ MPS 数值中立性已验证**: MPS 只改 kernel 调度, 不改算法选择与归约顺序,
  `cudnn.deterministic=True` / `benchmark=False` 已设。实证 seed 990203 的 2022 跨越
  单进程 → 2 并发 → 3 并发三个阶段, `best_R2=0.1733@ep4` 始终不变、patience 单调累积、无断点。
  且 `train_one` 的 resume 保存并恢复 **numpy / torch CPU / CUDA 全设备三条 RNG 流**
  (`train_r1.py:1729-1732`), 故中途重启切换并发度不破坏可复现性 (P14 中继保护完备)。
  **⑥ 早停与 ep 耗时实测基线** (定总时长的量, 此前只能猜): **2019 冷启动 58 ep** (best@38);
  **热启动年约 22 ep** (best@2-3 —— 热启模型开局即接近最优, 只改善 2-3 ep 就把
  `EARLY_STOP_PATIENCE=20` 耗尽)。每 seed 全链 = 58 + 7×22 = **212 个真实 ep**。
  ★ **训练窗是固定长度滚动窗, 不是扩张窗** —— 实测 `train.effective_days` 各年恒为
  **2,516~2,518 日** (2019 2518 / 2020 2516 / 2021 2516 / 2022 2517 / 2023 2517 / 2024 2518),
  故 ep 耗时各年恒定 (74~78 s), 各年 epoch 可直接相加而无需按训练日折算。
  **勘误**: 本条初稿曾写"2021 3,022 日、2026 4,282 日"并归因于"每 ep 固定采样批数", 两者均错 ——
  那些日数是从"逐年 +252 扩张窗"的**假设**推得而非实测, 真实机制是训练集大小恒定。
  `validation.effective_days` 同样近乎恒定 (**229~232 日**), 因此 R² 的年际差异**不是验证样本量
  造成的**, 是各年可预测性的真实差异。
  逐年 val_R2 (seed 990203): 2019 0.0680 → 2020 0.0955 → 2021 0.1193 → 2022 0.1733;
  seed 间方差小 (2019: 990203 0.0680 vs 1447 0.0692; 2020: 0.0955 vs 0.0966)。

- `0.3.41` (2026-09-03): **掩码职能完全交给 gild, FMP 只出价格; 多链 ticker 保留全部区间按 PIT 消费**。
  **① 清洗规则 R1 关闭** (用户裁定 "R1 就关掉, FMP 只提供价格, gild 提供掩码")。R1 = `date < listedDate` → NaN,
  以 FMP 的 `listedDate` 作上市日。问题在于 FMP 对分拆 / 改名后的实体只登记**新实体**的挂牌日, 于是把该 ticker
  更早的真实历史整段判成"上市前"。实测过度截断 **252,451 bar / 1,137 只**, 典型: `CR` (Crane Co.) 有 1936-10-26
  起的连续行情, 却因 FMP 把 2023 年分拆后的 Crane Company 挂牌日当作上市日而被削到 2023 起; `IIVI` (→ COHR 改名)
  / `SNA` / `AA` 同类。自此上市与退市边界**唯一来自 gild**: `secucategory==74 普通股` ∩ `secumarket ∈ {76,77,78}`
  主板, 区间由 `1201 代码变更`事件切段并被 `[ipo, delist]` 夹取, 载体是池层 `fmp_us_acs_eod_mdl_1d_is_active`。
  FMP 退回到只提供四价 / 成交量 / 分红 / 股权事件。`drop_pre_listed` 在 `us_acs_quote_clean.py` 内恒 False,
  结构与上述证据保留在注释中以备回溯 (不删代码, 便于将来对照)。
  **② 多链 ticker 保留全部链, 不取最长** (用户裁定 "不要取最长链, 而是一个 ticker 有两套 ipo 和 delist 信息,
  在逐 bar 回测和构建 factor 时按照 PIT 信息来取对应信息")。gild 侧切段后一个 ticker 可能对应多个互不相干的主体
  —— 改名、借壳, 以及**退市后 ticker 被无关公司复用**: `ABX` 上 Barrick Gold 与 Abacus Life 相隔 2,554 天,
  `AGC` (Advent Claymore → Grab) 827 天, `ADPT` 780 天, `GOLD` 207 天。0.3.40 的"取最长段"会把另一主体的历史
  整段丢弃。本版全部保留, 新增逐 bar `fmp_us_acs_eod_mdl_1d_chain_index` 标识该 bar 属于哪条链, 并让
  `ipo_days` / `delist_days` 逐 bar 给出**该链自己的**区间端点 (而非该实体最早的挂牌日 —— 后者会与掩码边界矛盾,
  0.3.40 曾如此, 修正后边界不一致数 = 0), 消费端按 PIT 取值。
  **跨链污染实测为 0**: 118 只多链 ticker、30 个两侧都有价格的边界, 链间隔 min **55** / p50 410 / max 1,635 交易日;
  间隔内 `is_active==0` 故四价为 NaN, 而特征窗要求 `isfinite(window).all()`, 因此任何跨链窗口都会被自动否决。
  按 `WEEKLY_LOOKBACK=150` 逐 ticker 滚动实测, 全 finite 且 `chain_index` 有变化的样本 **0 个** (daily 路径
  `DAILY_LOOKBACK=30` + ffill 5 与 `LONG_HORIZON=20` 更远小于 55), 故**不引入额外的 chain 守卫**。
  **③ gild 校验修复层判据定于收益率口径**, 经三次迭代 (详见 §5 与 `us_acs_modelable.py` 注释):
  「价位偏差」判据误改 **311,074 bar (池内 1.93%)** —— 根因是 **gild 的美股日行情做过拆股回溯调整**
  (其 README "无复权信息, OHLCV 为原始价"不准), 两源的比值台阶与 FMP 登记的拆股日精确对齐 (ON 2014-03-11 10:1、
  HUN 2014-07-04 10:1、SGU 2013-12-23 20:1), 判据把**口径差**当成 FMP 错误; 改用 FMP 自建 split 因子抹平口径更差
  (偏差标的 375 → 1,746 只, 因该因子只含验证通过的事件, 与 gild 的复权集不同); 现行判据 = **收益不符 + 登记事件
  排除**, 对任何常数尺度不变故不受两源拆股集差异影响, 且只改被标记 bar 的**收益**、不改价位比例。实测标记
  **1,818 bar / 19,603,557 (0.0093%)**, 纯口径差标的 (ON/HUN/SGU/J/ARC/CMT/NWFL) 标记数全为 0。四价共用一个
  由 close 推出的 per-bar 尺度因子, 以免独立修复破坏 OHLC 序关系 (曾因逐字段独立修复产生 105 个 `ohlc_order` DQ 错误)。
  **④ 池规模** 由 gild 域给出: **7,042 列 × 5,445 交易日** (2005-01-03 → 2026-08-25), 取代 0.3.38 的 6,053。
  成员判据回到"全轴任意处有非 NaN 价格" (用户裁定: matrix 不只服务本项目, 其他消费周期可能不同, 且
  `MatrixAdapter` 会按消费截面做 columns PIT 切割, 不存在未来上市标的泄露)。
  **⑤ 数据质量门实测**: 复权日收益 `|r| > 1000%` **0 处**; 隐含股数日跳变 > 3× 占 **0.0143%**; 池内非普通股 **0**;
  gild 域外标的 **0**; 池列与 `is_modelable` 完全一致; OHLC 序关系无违反; `pytest tests/test_fmp_us_mdl_*.py` 6 passed;
  DQ checker **PASS / 0 errors**; `data-preflight` **PASS** (dynamic=6 static=3, 9 个全 partitioned)。
  **新增 matrix**: `fmp_us_acs_eod_mdl_1d_{chain_index,ipo_days,delist_days}` (池层逐 bar 链与区间端点)。
  **退役 matrix**: `fmp_us_acs_eod_mdl_static_{ipo,delist}_date` 与 `gild_us_eq_stock_static_{ipo,delist}_date`
  —— 0.3.40 引入的静态形态无法表达「一个 ticker 多套区间」, 被上面三个逐 bar 表取代。
  **gild 工具层现行 6 个输出**: `gild_us_eq_stock_{1d_is_active, 1d_ipo_days, 1d_delist_days, 1d_chain_index,
  static_secu_category, ticker_lineage}`。
  模型/特征/标签/损失/optimizer/早停口径/费率全部不变。

- `0.3.40` (2026-09-03): **引入聚源 (gild) 作辅助工具层清洗 FMP**。
  **分工** (用户裁定): gild 出身份与时序 (掩码 / ipo / delist / ticker 转换字典 / 价格校验源), FMP 出价格与事件 (四价 / 分红 / 股权 → adjfactor)。
  **为什么必须引入外部源**: FMP 有三类无法自证的缺陷 —— ① 无证券类别字段 (优先股/baby bond/权证混在正股里, 启发式只抓到 30 只而实际残留约 200 只); ② 无永久证券 ID (ticker 复用与改名无法区分); ③ ipoDate 是原始上市日而非主板上市日 (两版 SEC 8-A12B 判据均已证伪)。聚源 US_SecuMain 把三者都作为事实字段给出, 且**换交易所即新建 innercode**, 主板过滤后的 listeddate 天然是主板上市日。
  **新增 matrix**: `gild_us_eq_stock_{1d_is_active, static_ipo_date, static_delist_date, static_secu_category, ticker_lineage}` (工具层) + `fmp_us_acs_eod_repaired_1d_{o,h,l,c,is_repaired}` (校验修复层) + `fmp_us_acs_eod_mdl_static_{ipo,delist}_date` (回测用)。
  **ADR 反复**: 用户先要求纳入 (universe = 74+75) 后撤回 ("算了, 不要 ADR 了")。撤回的实测原因: FMP 的 us_acs_info universe 在拉取阶段按 isAdr 过滤掉 670 只 ADR, gild ADR 域 1,272 只里 1,107 只在 FMP 一根 bar 都没有。要纳入须先补拉这批 FMP 价格。
  **★ 校验判据经三版迭代, 前两版都被证伪且第二版污染过数据**:
    v1 裸价位比值 — **错**。实测 gild 的美股日行情是**拆股回溯复权**的 (其 README 那句"无复权信息, OHLCV 为原始价"不准), FMP/gild 比值台阶与 FMP 登记的拆股日精确对齐 (ON 10 @2014-03-11 · HUN 10 @2014-07-04 · SGU 20 @2013-12-23)。该版把口径差当错误, **已顶替池内 311,074 bar (1.93%)** 后回滚, HUN 2,363 / SGU 2,259 全属误改。
    v2 用 FMP 自建 split 因子或"期望比值"抹平口径 — 仍**错**。FMP 登记的拆股集 ≠ gild 应用的拆股集 (provider 事件表 17.4% 量级矛盾被自建链拒绝), 标记率反而升到 12.2~12.5%, J 0.5 / CMT 1.2 / NWFL 1.5 / IRM 2/3 这些拆股比例仍被误标。
    v3 (现行) **收益判据 + 登记事件排除** — 收益对任何常数尺度不变, 故不受两源拆股集差异影响。判 FMP 异常: `|r_fmp| > 30%` 且 `|r_fmp − r_gild| > 25%` 且 `|r_gild| < 15%`, 再排除±3 日内有登记拆股且幅度匹配的 bar。实测 1,899 条原始不符 → 92 条有拆股解释 → **1,799 bar / 102 只**真异常; ON/HUN/SGU/J/ARC/CMT/NWFL 标记数全为 0。
  **修复只改收益不改价位**: 被标记 bar 用 gild 的收益重建价格, 其余沿用 FMP 自身收益, 以 FMP 首个有效价为锚。研究口径关心收益序列; 强行对齐价位需要一份完整权威的拆股集, 两源都不具备。实测 BHAT 2022-08-18 由 **+853.61% → −4.64%** (与 gild 一致)。
  **外部源可用性记录**: Yahoo 全线 429 (连 getcrumb 都拿不到, IP 级限流); stooq 返回 JS 工作量证明的机器人验证 (绕过属规避 bot 检测, 不做); provider 自己的 split-adjusted full close 不构成独立证据 (对 BHAT 同样跳 853%, 隐含因子恒为 5000)。**gild 是本地、完整、不限流的唯一可用独立源**。
  模型/特征/标签/损失/optimizer/早停口径/费率全部不变。
- `0.3.38` (2026-09-03): **matrix 层收敛到可建模池, universe 职能彻底下沉** (用户裁定 "把项目中从 FMP → matrix 收敛为只包含可建模池并且每个标的只存在于已经清洗过的主板 IPO 到退市这个区间内的数据的 matrix" + "所有给下游的日度市场数据集都应该长一样")。① 新建**池投影层** `matrix/fmp/us_acs_modelable.py`: `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume,is_active,total_return_adj_factor}` + `fmp_us_acs_mkt_cap_mdl_1d_market_cap` + `fmp_us_security_static_is_modelable`。统一 **6,053 列 × 5,445 交易日**、统一支持区间 `[max(listedDate, 轴起点), delistedDate]`。实测: 四价与成交量掩码在全部 6,053 只上**逐字节一致**, 有效 bar 落在支持区间外 **0**, 零 bar 的列 **0**, 复权日收益 std 0.0431 / max +998.08% / `|r|>1000%` 为 0。② **universe 门从 factor 侧移除**: 0.3.36 把 `_common_stock_symbol_axis()` / `_current_identity_support()` 从 market-cap 谓词解耦使其对基线生效, 0.3.38 则让这两个函数整体退出 —— 职能由 matrix 层承担, factor 直接取池层 columns 作股票轴。③ 池判定收紧为「**支持区间内**至少一根清洗价格 bar」: 候选 6,086 → 剔 33 只 → **6,053**。三个历史数字自此定义清楚: 6,086 = 候选 (清洗价格里有该列, 列可能全 NaN, 0.3.36 用的就是这个); 6,074 = 再要求全轴任意处有非 NaN 价格; **6,053** = 再要求支持区间内有 bar。被剔的 33 只中 21 只价格 bar 全部落在退市日之后 (JW-A 退市 2022-04-01 却在 2025-04-24 有一根 bar, RDS-A 同日 —— provider 批量幻影报价), 12 只全轴全 NaN。旧口径会把这 33 只作为全 NaN 列留在池里, 与「可建模」语义矛盾。④ 全收益因子分母改用**池约束 close** (用户裁定 "分红项的分母改用可建模版本的价格数据"), 支持区间外的分红事件不再计入。⑤ `fmp_us_acs_eod_clean_1d_*` / `..._mkt_cap_clean_*` / 身份与流动性静态轴降级为**中间层** (全轴 7,659 列, 只供溯源与重建, 不得直接消费)。**不能原地收窄** —— `eod_clean` 是池定义的输入 (→ liquidity_static → 身份轴 → 池), 收窄会成环, 故池层必须是独立的下游投影层。⑥ 退役 8 个零消费者/重复事实源 matrix (`fmp_us_acs_info_static_{listed,delisted}_date` 与 `fmp_us_security_static_*` 重复 —— 交集 1,182 只零分歧而后者覆盖 5,375 只; `fmp_us_acs_float_static_*` 4 个; `fmp_us_security_profile_static_{cusip,isin}`), 类代码同步移除 (`us_acs_info.py` / `us_acs_float.py` 整文件删除)。⑦ 修 provider 市值端点的静默截断: `historical-market-capitalization` 单次响应硬上限 5,000 行且丢弃最早部分, 实测全库 7,865 只无一超过 5,000 行、1,917 只恰好 5,000 行、其中 1,664 只起点同为 2006-08-22。fetcher 与 skill 脚本均改按 8 年窗分段 (窗内约 2,016 行), 窗内撞上限即报错; AAPL 实测 5,000 行/2006-08-22 → 5,451 行/2005-01-03。模型/特征/标签/损失/optimizer/早停口径/费率全部不变。
- `0.3.37` (2026-09-03): **matrix 只出事实, 复权下移消费层** (用户裁定 "matrix 不做业务的事情")。① 退役四个预复权 matrix `..._clean_1d_{o,h,l,c}_total_return_adj`; `factor_r1` 的 `MX_OPEN/HIGH/LOW/CLOSE` 改指清洗名义四价, 新增 `MX_TOTAL_RETURN_ADJ_FACTOR`, 由 `cmd_build_pack` 做 `名义价 × 因子`。**数值等价**, 模型/特征/标签/损失/早停口径全不变。② 现金分红项改 as-traded 同尺度口径: `∏(1 + dividend / clean_nominal_close)` 取代 `∏(1 + adjDividend / provider_full_close)`。原口径分子分母同为 provider split-adjusted、靠"比值是尺度不变量"成立, 但 provider 的 split 错误会同时放大分子 (adjDividend 最大 4.8e8) —— 实测 D/P 最大 132,456。新口径分子分母同为 as-traded, D/P 最大降到 50.23、q0.9999 由 32.4 降到 20.9、中位数不变。副作用: clean 价格被 bar 层清洗置空的事件日取不到分母, 约 2,000 条分红事件 (1.4%) 不进因子, 已记入 matrix 已知限制。③ 自此复权链彻底不依赖 provider 复权判断, `fmp_us_acs_eod_1d_close` 退出 clean 链依赖。
- `0.3.36` (2026-09-03): **universe 全局统一为可建模池** (用户裁定)。0.3.35 退役 research 层 538 清单、把排除职能上移 matrix 身份层, 但没有把身份轴接进基线路径 —— 接入门 `_is_market_cap_early_stop_experiment()` = `HEAD_ABLATION_ID in MARKET_CAP_PACK_IDS`, 而完整链**不带 `--ablation`** 时该 ID 为 `None`, `cmd_knn_parity` / `cmd_build_pack` 均走 else 分支 (`filter_research_symbols` 在清单退役后是恒等函数), `identity_support = np.ones(...)`。**下层退役、上层未接, 排除职能整体消失**: 实际 universe 是清洗价格全集 7,659, 比 SPEC 声明多 1,558 只未经 SPAC/ADR/不流动筛选的标的, 反而比 0.3.14 更宽。本版把 universe 门从 market-cap pack 谓词中解耦, `_common_stock_symbol_axis()` 与 `_current_identity_support()` 对所有候选 (含基线) 无条件生效; pack provenance 记录身份三矩阵与 universe 审计。实测 7,659 → 6,086 (身份轴==1 且有清洗价格 6,101, 再 fail-closed 剔未知身份 39 与缺 listedDate 者)。pack/checkpoint schema 9 → **10**, 拒绝旧 universe 口径产物被静默复用。模型/特征/标签/损失/optimizer/早停口径/费率全部不变。
- `0.3.35` (2026-09-02): 数据合约迁移到自建清洗链 (四价/成交量/身份轴/市值全部改 clean 版); research 层 538 排除清单退役; **市值加权彻底退出** —— 早停 R² 与分组净值一律等权, `faithful_r2_logcap` 三处实现删除, 0.3.30 的市值加权 20 组与双口径分析一并撤销。模型/特征/标签/损失/optimizer 不变。

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.3.34 | 2026-09-02 | 用户裁定四项联动变更 (详见 §1 授权段)。① 早停标签 `y_eval` 由 raw 改 `rank_cdf(fwd_long)`, 与训练损失同口径, 消除 0.3.29 起的目标错位; pack 另存 `y_eval_raw` 仅供 IC 旁路以保住"对 raw 收益预测力"读数。② 撤销 S2 门 (nominal>$5 & cap>$2亿) —— 其压制微盘的职能由 rank 承担, 且原门是与收益相关的内生筛选、逐日进出致"残缺语义"(2009 通过率仅 57%, 21% 标的年内进出); 253 排除清单保留。③ 标签窗回归 A 股母版 `10/20`, `VAL_TAIL_TRIM` 自动回 21。④ 分组诊断持有期解耦为独立常量 5/10, 不再从标签窗派生 —— 早停(20日排序)与回测(5/10日持有)为不同口径, 不得混用。⑤ log1p 加权早停变体撤销, 仅留旁路读数。⑥ 判据修正: "中盘 ρ" 经 bootstrap 证伪 (SE 0.270, 10 候选中 6 个 CI 跨 0, 跨候选极差仅 3 个标准误), 主判据改 240 日量级的 α 增量与 IC, 分组须附 CI。⑦ schema 全量升版 pack/checkpoint 8, serving 5, epoch_metrics v4, diagnostic_summary 5, group 3。 |
| 0.3.33 | 2026-09-02 | ① 新增消融集 v0333 (suite `h10_ablation_v0333`): 预测窗口冻结 5/10、早停统一等权, 三层 10 候选 —— alpha/risk 平衡 (`w_mse` 0.5/2.0, `λ_orth` 0.1/2.0)、时间几何 (lookback 10/20/45/60)、头容量 (8/8, 24/24); 为此在 `abcm_loss` 新增 `w_mse` 旋钮 (原 mse 与 rsq 隐含 1:1 不可调), 缺省 1.0 = 母版。② 逐 epoch 新增 alpha/risk 解释力拆分旁路读数 `r2_alpha_only` / `r2_risk_only` / `r2_alpha_incr` / `r2_risk_incr` (同样本同权重同 y 标准化解三次最小二乘, 增量为归因量); **不改早停、不改损失、不改 `[1,alpha_mean,risk×16]` 回归结构**。③ 实测结论: α 增量在 8 候选上恒定于 0.0011–0.0022 (联合 R² 的 1.3%–4.3%) 且随训练下降, risk 增量 0.047–0.078 —— 联合 R² 的增长由 risk 块贡献, 加容量 (`heads24`) 使联合 R² 最高 0.0821 而 α 增量最低 0.0011, **联合 R² 是选型陷阱指标**。④ 新增 §10.1 登记后续课题 Stage-2 树模型 (未启动): 滚动重训 + 特征 Seeds×32 + 参考 abcm 长短树构造 + 按美股样本量微调超参; 含美股逐年 universe 样本量实测 (合计 11,408,439 股票-日) 与 abcm `subsample` 未配 `subsample_freq` 致 bagging 静默失效的勘定。⑤ 顺带修复 `quant_core` 8 个文件的 `from datetime import UTC` (3.11+ 别名) 在远端 GPU Pod (Python 3.10) 的 ImportError, 加 `UTC = timezone.utc` 兼容垫片。 |
| 0.3.32 | 2026-09-01 | 用户授权缩短双标签窗口并统一字段命名。`SHORT_HORIZON 10→5`、`LONG_HORIZON 20→10`；`VAL_TAIL_TRIM_DAYS` 由惰性硬编码 `12` 改为派生 `LONG_HORIZON+1`（旧值因小于 `h+1` 从未生效，实测 2018 年 251−21=230 与 `effective_days` 吻合）。所有 horizon 绑定标识符去数字化为 `short/long`，避免常量改值后字段名与语义脱钩。分组诊断退役 `month_end`，改 `5 日 + 10 日` 两档；诊断脚本波动窗口同步降为 10/5。pack/checkpoint 升 7、serving 升 4、epoch_metrics 升 v3、diagnostic_summary 升 4，旧产物一律拒绝加载。授权两个并列早停变体 `h10_equal_r2` 与 `h10_logcap_r2` 各跑一轮 daily/2019/S1 对照。模型、六维、16/16、损失公式、optimizer、patience20 不变；明确不优化 best_epoch、不改回归结构。**数据污染修复与样本池筛选不在本版内**，绝对数值仍受污染影响，仅变体间对照有效。 |
| 0.3.31 | 2026-08-31 | 用户持续目标明确使用 H20。仅将 `common_stock_logcap_r2_v0329/common_logcap_r2` 的执行硬件从 RTX PRO 5000 切换到资产 001 GPU Pod：新 H20 启动器核验两张 H20、两卡空闲、个人 Lakebase 环境和研究文件 SHA，单候选固定使用 GPU0、GPU1 留空。模型、16/16 结构、训练 loss、市值加权 faithful R² 早停、2019/S1、即时推理、月/周 20 组、费用、HTML 与 research-only 边界全部不变；旧 5000 启动器不得用于本轮。 |
| 0.3.30 | 2026-08-31 | 闭合持续目标中的 2019 结果链：selected-seed 推理后，按月末/周末信号、T+1 close、20 等人数分组和同一 `log1p(cap/median)` 组内权重生成 G01–G20 NET 净值；单边 0.0015 作用首建/换手/年末清仓，另生成 G20 多头、`-G01` 空头和 G20−G01 多空序列。T+1 无价权重留现金、期末无价按 0 收益且单列审计，不做幸存者再归一；所有 parquet/SHA、两频率曲线与训练/验证 loss 一并进入 HTML。仍是 NON_PIT 2019 research diagnostic，不恢复 RQAlpha/formal/2020。 |
| 0.3.29 | 2026-08-31 | 用户授权只保留正股，并用市值调整后的收益口径做一轮早停测试。新增隔离 suite `common_stock_logcap_r2_v0329`：当前 FMP 明确普通股非 ADR==1、未知 fail-closed，并施加当前 listed/delisted 支持区间；使用修复市值在信号日 T 构造单位不变的 `log1p(cap/median)` 权重，以加权 WLS/SSE/SST 计算早停 R²，同时记录原等权 R²。模型、16/16 双头、六维特征、rank-CDF 训练标签和联合 loss 不变；只跑 5000 Pro 上 daily/2019/S1，训练后立即推理并生成含 train/val loss 曲线的 HTML。当前身份仍 NON_PIT，CEAD/永久身份问题未修复，结果无 serving/formal/2020 资格。 |
| 0.3.28 | 2026-08-31 | v0.3.27 首轮真实对比发现 CEAD 1 日/H20 约 2,081/12,231 倍的 FMP full/nominal 同步坏价，以及 REA 当前身份认领 2015 历史的 ticker 复用。新增 NON_PIT 当前 listed/delisted 支持区间敏感性过滤和极端收益失败门；区间内异常不删除、不截尾，1 日绝对收益>10倍或 H20>100倍即 `DATA_INTEGRITY_FAIL`，报告只列根因、不选择权重。永久身份与价格异常修复前训练继续暂停，模型/六维特征/标签/faithful R²/早停均不变。 |
| 0.3.27 | 2026-08-31 | 按用户要求暂停训练并先修复 FMP 身份/历史市值。冻结保守修复契约：原值不覆盖，只修双边 implied-shares 锚定的十进制小岛，其余异常区间 NaN；当前静态普通股/ADR 分类与 CIK 去重只作 NON_PIT 诊断。训练前新增 CN-US 统计口径门：固定种子在 2010—2019 每年各抽一个共同交易日，比较 1 日/H20 原始收益在等权、单位不变的 `log1p(marketCap/median)` 权重和普通市值权重下的分布、尾部、集中度与市值-波动关系。市值不进入六维特征；HTML 审阅前不改标签、faithful R²、早停、模型或训练队列，也不恢复远端训练。 |
| 0.3.26 | 2026-08-31 | H20 启动前冻结基线只读门发现远端未安装 SciPy，而展示/报告用 RankIC 临时依赖 `scipy.stats.spearmanr`。改为依赖无关的 NumPy average-tie ranks + Pearson 实现，与 Spearman 数学定义等价；只影响旁路指标计算的可运行性，不改变模型、损失、faithful val R²、早停、候选、训练数据或 `hyperparam_v0325` identity。 |
| 0.3.25 | 2026-08-31 | 用户将 head 消融收口为 8/8 与 16/16 两个结构合法版本：历史 v0.3.21 的 daily/S1 16/16 已完成训练与推理，本轮只读引用、不重训；本轮唯一新增 head 训练为 8/8，12/12 与 24/24 撤销。hidden/dropout/lookback/lr 八个 OFAT 候选不变，所以训练队列从 12 个收紧为 9 个新候选，最终报告含 9 个新结果与 1 个冻结 16/16 基线。其余 daily/S1、2×H20 四进程、A 股 faithful 模型/损失/验证/早停与无 formal 资格约束不变；新 identity 为 `hyperparam_v0325`。 |
| 0.3.22 | 2026-08-31 | 用户要求同步后继续训练，并把当前消融明确为 daily/S1、2×H20 每卡 2 进程；核心结构继续严格对齐 A 股 ABCM research，不做模块、连接、损失或验证口径消融。新增 12 个 OFAT 候选：baseline、head 2×2 的其余三点、hidden 32/128、dropout 0/0.2、lookback 20/60、lr 5e-5/2e-4；以美股更快信息交易、异常波动动态限制和较强共同状态为先验，所有候选仍由 faithful val R² 与 2019 alpha 经济指标裁决。pack/checkpoint schema 升至 5 并锁定完整候选参数；weekly、seed 扩展、2020/serving/formal 均不在本轮。 |
| 0.3.24 | 2026-08-31 | 用户纠正 ABCM 的结构约束：完整假设为 `r=beta*lambda+alpha`，alpha 是 risk 分解对应的特质收益项，故 alpha/risk 头数必须严格相同；非对称结果即使有统计意义也不能被采纳。撤回未执行的 0.3.23 非对称提案，新 head 网格固定为 8/8、12/12、16/16、24/24；旧非对称结果只作结构破坏诊断。其余 hidden/dropout/lookback/lr、daily/S1、双卡四进程和 A 股 faithful 拓扑/损失/验证/早停全部不变；新 identity 为 `hyperparam_v0324`。 |
| 0.3.23 | 2026-08-31 | 用户停止远端 weekly 后，助理曾依据非对称候选的临时统计提出 8/16、4/16、16/24 定向网格。该提案未同步、未启动，并因破坏 alpha/risk 同宽的收益分解结构被用户否决；0.3.24 已完整撤销，不得执行。 |
| 0.3.21 | 2026-08-30 | 用户明确 US 结构核心以 A 股 `abcm_research` 为母版：保留 `[1,alpha_mean,risk]` faithful 验证 R²，不做 alpha-only 早停或模型拓扑消融；训练 total loss 与验证 R² 的差异按经济设计解释。测试阶段永久只跑 S1=990203，取消 S3/S5。新增 `16/16、8/16、16/8、8/8` head 宽度 2×2 受控消融、完整损失/经济指标观测与候选隔离身份；正式五 seed、2019→2020 pre-roll、patience20 和发布边界不变。 |
| 0.3.20 | 2026-08-30 | 用户在观察到 daily 五 seed 与 weekly 已完成四 seed 均为 epoch 1 验证 R² 最优后暂停 H20 训练。保留 v0.3.19 全部 checkpoint、weekly seed 42 epoch 11 resume 与 daily 后验诊断；后续 2019 超参测试默认只跑 seed 990203，通过后按 S1→S3→S5 扩展。补充目标错位、时间隔离、配对 block-bootstrap、正则化与损失重配的有序防线；正式五 seed、patience=20、模型/损失/优化器/窗口和 2020 发布边界均不变。 |
| 0.3.19 | 2026-08-30 | 第二次 H20 启动通过顶层 2019 preflight/DQ 后，`knn-parity` 与 `build-pack` 的嵌套 preflight 仍使用默认正式截止日，因而在 pack 前失败；并行子 shell 又未首错即停，产生缺 pack 连带报错。现让三个 preflight 入口共用显式 2019 范围，并为并行子 shell 启用 `set -euo pipefail`。训练窗口、特征、模型、超参数、GPU 分配和发布边界不变。 |
| 0.3.18 | 2026-08-30 | H20 首次启动在 pack/训练前由 trainer metadata/footer preflight 按默认 2026-08-25 水位失败，暴露其与 0.3.17 诊断 matrix DQ 的范围不一致。2019-only 启动器现显式把 2019-12-31 传给 trainer preflight 与完整 DQ；trainer 默认正式门、训练窗口、模型、超参数、硬件分配和发布边界均不改，失败 run 保留且用新 run_id 重启。 |
| 0.3.17 | 2026-08-30 | 冻结 2019-only 诊断数据门：完整扫描 2006-01-04 至 2019-12-31，官方 US session 固定为 3,522。仅移除 2020 年后最新水位对本次试训练的无关阻塞；10 年训练窗、2018 验证窗、六维特征、五 seed、200 epoch、patience=20、梯度诊断、训后 2019 推理与“不进入 serving/formal、不续训 2020”的边界全部不变；默认正式门仍截至 2026-08-25。 |
| 0.3.16 | 2026-08-30 | 用户将 2019-only 日频/周频试训练从资产 002 的 2×RTX PRO 5000 切换为阿里云资产 001 GPU Pod 的 2×NVIDIA H20。只替换执行硬件与环境门控；daily→GPU0、weekly→GPU1，五 seed、10 年训练窗、2018 验证窗、200 epoch、patience=20、梯度诊断、训练后立即做 2019 research diagnostic inference，以及“不得 serving/formal/续训 2020”的边界全部保持不变。 |
| 0.3.15 | 2026-08-30 | 用户授权在阿里云资产 002 的 2×RTX PRO 5000 上先执行 daily/weekly 两条 2019-only 完整五 seed 测试训练，逐 epoch 记录 loss、验证 R²、裁剪前梯度范数均值/最大值与 clip 比例；训练后允许对 2019 做物理隔离的 research diagnostic inference，评价每 seed 与五 seed 等权的样本外 R²/IC。2019 仍不产 serving/formal，不计入正式模型集合，不自动进入 2020；模型、标签、窗口、损失、优化器和超参均不变。 |
| 0.3.14 | 2026-08-29 | 用户授权本次 US ABCM 研究剔除 ATRI。FMP full/nominal OHLC 对 ATRI 全期相同且与同 raw 行 change/VWAP、SEC 价格锚点存在 100/1000 倍十进制错位；真实现金分红叠加错误低价令现金因子约达 `9.07e41`。raw/matrix 不改，只在 pack/scaler/train/serving/formal 排除；pack schema 升为 4 并锁定 exclusion policy，其他异常候选仅 WARN。训练起点、窗口、特征、标签、模型、超参及 2019→2020 pre-roll 关系均不变。 |
| 0.3.13 | 2026-08-29 | 用户最终冻结 US 输入为 `[open,high,low,close,volume,ohlc4]`；OHLC4 由调整后四价直接求均值，amount 不存在，amount/VWAP/turnover/marketCap 全部退出训练依赖。daily/weekly fresh r3 identity 对齐 A 股 faithful 训练；scaler anchor 平移为 `<2019`；2019 仅 cold-start pre-roll，不产 serving/formal，2020 为首个稳定正式年份。pack schema 3 绑定特征语义，checkpoint/resume schema 4 绑定 heads 与完整 fp32 state contract。 |
| 0.3.12 | 2026-08-27 | 用户纠正 FMP 量价口径：full OHLC 是 split-adjusted、full volume 也经拆并股调整，不能称为原始市场量价；marketCap 是经济总值，不再复权。当前只构建 OHLCVA：四个 full OHLC 乘现金全收益因子，V 取 non-split-adjusted 实际成交量，A 因 FMP 缺真实日度成交额而按 `OHLC4_adjusted×V_actual` 明确构造 proxy；VWAP 仅由 A/V 计算，彻底禁用 FMP provider VWAP；turnover 改为 `OHLC4_nominal×V_actual/marketCap`。 |
| 0.3.11 | 2026-08-27 | 用户将当前工作收窄到 FMP/WRDS 公共样本差异审计、FMP 现金全收益 adjfactor、复权量价及 US ABCM daily/weekly 特征集；明确本阶段不依赖 RQAlpha、不处理支付日应收、不做 universe/lifecycle/标签/训练/回测。冻结 `A_t=TRP_t/C_t`、五价格乘因子、volume 不乘现金因子、turnover 使用 full close，以及 daily 30 日 6×5 / weekly 150 日 30×5 几何。 |
| 0.3.10 | 2026-08-26 | 用户完成 SEC lifecycle 人工复核口径裁定：精确日期且证券匹配才形成生效事实；条件性、证券不匹配与重复项裁为 `no_exit`；可信但无精确日期的风险项裁为 `pit_warning`，仅从 filingDate 严格下一 session 起永久警告，不生成生效日/non-primary/退出信号；MSCC 采用官方 25-NSE 的 2018-05-29 并保留 parser 原值审计。另批准167条非 session provider ex-date 向后映射首个官方 US session，保留原日期/事件/金额并新增异常标记；用户进一步批准6组 provider 经济重复行现金只计一次，原始证据/哈希/重复计数保留，明确支付日冲突继续 fail-closed。 |
| 0.3.9 | 2026-08-26 | SEC fresh full 门禁发现 ALFIW 原文中 Chapter 7 申请日被误识别为停牌日，以及 MSCC issuer filing 将 2018-05-29 误写为 2018-03-29。解析规则升级为 `sec_lifecycle.2026-08-26.v2`：忽略退市原因列表日期并继续寻找真正 suspension 语句；生效日早于 filingDate 时转 exact-SHA 人工复核且保留 parser 原日期。该技术修复不自动作出任何人工裁定。 |
| 0.3.8 | 2026-08-26 | 用户授权仅在 SEC 请求运行时使用本机 Git 邮箱作为可联系 User-Agent，并批准145条 FMP 分红日期矛盾的 matrix 层字段隔离：公告日晚于 ex 则公告字段置空，支付日早于 ex 则支付基准回退 ex 后向后对齐官方 session；raw、事件、现金金额和 provider 原始日期均不改，输出异常标记。SEC direct `/ix?doc=<exact archive path>#anchor` 只做安全 canonicalization，仍执行同 accession/CIK/host/path 全门禁。 |
| 0.3.7 | 2026-08-26 | 完成 FMP 可覆盖的 raw→matrix：20,196,844 行名义 EOD、23,018-symbol 当前宽证券主表/身份分类、隐含总股本/当前 float、上市年龄、合法 bar、价格对校准因子，以及 426-symbol 全球基准八字段矩阵。全市场价格校准门通过（99.6599%≤0.1%误差）；倒数量股线对 provider adjusted volume 为98.9537%，如实保留近门差异。明确当前快照非 PIT、合法 bar 非权威停牌，模型参数与训练窗口未改。 |
| 0.3.6 | 2026-08-26 | 扩展CRSP/WRDS官方公开对照：从37条可数值候选中以固定种子20260826无放回抽20条，20/20通过，且全候选37/37通过。覆盖22条月末价格相对变化、11条IBM日度全收益水平、4条IBM现金分红金额；三类最大误差为8.12e-5、0.00615指数点、7.28e-6。明确20条仍只含IBM/MSFT，官方25证券样本文件需申请，未取得前不声称20只股票或全市场WRDS对齐。 |
| 0.3.5 | 2026-08-25 | 完成 FMP `dividends-calendar` 全市场短窗增量、45 日修订回看、full close/调整后现金/RETX/现金 RET/累计 TRP 五矩阵与全量 DQ；公式误差 ≤1.4e-14。WRDS Demo 仅以 IBM/MSFT 24 行验证价格相对变化和 8 个分红月份，状态固定为 `PASS_WEAK_ANCHOR`。4 个多金额歧义事件与 61 个事件日缺价证券 fail-closed；退市收益和非现金终止价值仍缺。 |
| 0.3.4 | 2026-08-25 | 用户确认无 WRDS 账号，改用公共 Demo 做非阻塞弱锚点；冻结 FMP full close + adjDividend 的 CRSP 方法一致现金全收益公式、矩阵产物和缺口边界，开始 class-first 构建与 Demo 对齐。 |
| 0.3.3 | 2026-08-25 | 第一阶段复权因子切换到已落地的 NASDAQ/NYSE/AMEX 官方 session 轴：日历 raw 711 条并构建至 2026-08-25；两张因子矩阵为 5,445×7,869、全覆盖、无重复/Inf，逐点倒数最大绝对误差 8.2e-8。FMP EOD 仅确定证券列与首次有效 close 锚点，其较旧水位不再阻塞因子日更。 |
| 0.3.2 | 2026-08-25 | 用户撤销 WRDS 生产依赖：WRDS/CRSP 降为非阻塞抽样对照；生产主线改为 FMP 日更，缺失再接 SEC/交易所/FINRA 官方日频源。第一阶段完成 `global_split_event` 2005+ 全量与 5 日重叠日更、价格/量股复权矩阵构建及全量 DQ；现有 FMP EOD 已 split-adjusted，禁止二次复权；ticker 非永久 ID、nominal EOD、现金分红、total return 与退市结算列为后续阶段。 |
| 0.3.1 | 2026-08-25 | 用户确认历史主源采用 CRSP CIZ 2.0/WRDS，并要求构建稳定访问 skill；接受 split/share-adjusted 量价特征 + total-return 标签/结算；penny/new-listing/long-halt 阈值改为下游运行参数，raw 与 source-normalized matrix 全覆盖且不得 hardcode。新增 WRDS MFA只读客户端、schema指纹门和CIZ候选字段契约；账号真实 schema/DQ 完成前暂停业务 raw、matrix、训练与正式回测。 |
| 0.3.0 | 2026-08-25 | 用户要求按 ABCM 与美股实际状态重构可训练、可回测、可实盘的数据底座。冻结 0.2.x legacy，新增永久证券标识/历史分类、名义 OHLCV、penny/新股/OTC/Chapter 11/halt、PIT 退市预警、DLRET/终止对价、distribution 与 price/share/volume/total-return 四层合约；本地盘点确认 FMP/raw/matrix 漂移及多项缺口，选源、阈值和模型复权消费方式待用户 checkpoint，未确认前禁止 fetch/build/train/backtest。 |
| 0.2.35 | 2026-07-17 | 对抗复核发现正式 dividend consumer 空集仍能自洽 PASS，且 event ticker 大小写、engine close calendar 与预检官方 session 可能条件性漂移。新增 consumer_rows>0、canonical ticker 与精确 calendar 三道启动门；group/output contract 升级，旧 marker 不得复用。现金口径、模型/formal、T+1、费率、分组和双基准不变。 |
| 0.2.34 | 2026-07-17 | 用户要求增加分红复权。训练/推理/formal 与 split-adjusted 撮合价不变；新增 FMP `us_acs_dividend_event` raw/class-base 事件 matrix，RQAlpha 只按 ex-date 前持仓把 split-adjusted `adjDividend` 税前现金计入支付日且不自动再投资，split event 继续关闭。SOXX proxy 改用 dividend-adjusted close，^IXIC 保持明确价格指数身份；新增逐事件现金流/portfolio 独立审计，新 run 不复用 v8 或任何旧 marker。 |
| 0.2.33 | 2026-07-17 | v7 在最多 5 worker 下完成 monthly 20/20 task 且逐 task lifecycle audit PASS，mode gate 随后发现 `warnings.json` list 被误按 dict 读取，以及非空 `quantity_domain_blocked` 未进入 execution audit lineage、导致 group_0 reload 独立复算漂移。仅修标准 JSON schema 门、动态数量拦截 lineage 与 task marker 提交前 replay；不改模型/formal、交易结果、退市 oracle、T+1、费率、分组、双基准或并发。v7 证据保留且新 run 不复用 marker。 |
| 0.2.32 | 2026-07-17 | 0.2.31 远端 preflight 发现 93 个有 D ticker 从回测起点至 P 没有任何合法 bar，因此不可能在 P 前被本回测合法持有。由全局失败改为 P 日 no-prelead block：永久禁买、防止后续 ticker 复用买入，不伪造成交；异常持仓仍 fail-closed。有 L_P 的真实退出、缺 D fallback 与 5-worker 调度不变。失败 preflight 证据保留且 marker 不复用。 |
| 0.2.31 | 2026-07-16 | v5 monthly 18/20 PASS，唯一失败 HXCZ 暴露 global last-legal 被退市后 ticker 复用 bar 污染。有效 D 的退出改为只在 P=D-10 及之前解析最近合法 bar `L_P`；缺 D 才保留 global L fallback。窗内无 `L_P` fail-closed，P<run_start carry-in，P>run_end 不猜测。v5 证据保留且 marker 不复用；新 v6 仍固定全局 5 worker、monthly→weekly。 |
| 0.2.30 | 2026-07-16 | v4 暴露 lifecycle 强退 pending 在 non-primary 生效日恢复合法 bar 时，被开头硬断言抢先阻断。调整为强制 pending 先只卖、立即硬断言、再处理普通 pending/调仓；普通清仓不得掩盖 HGEN 类无提前强退的问题，失败仍当日 fail-closed。按用户最新要求，正式 ECS 调度改为单一 all-mode coordinator、全局最多 5 个 worker、monthly→weekly 顺序执行。v4 失败证据保留且 marker 不复用。 |
| 0.2.29 | 2026-07-16 | v2 在 GMBLZ 极低价 bar 上触发正目标股数超过 `2^53-1`。不引入最低价格阈值或 ticker 特判；仅把“正目标/可负担股数超出精确整数域”转换为动态 `quantity_domain_blocked`，从首次触发日永久拒绝新买、已有持仓真实清仓并逐日重试，且纳入 post-block-buy/terminal-forbidden 审计。既有持仓数量超域及其他数值异常仍 fail-closed；v2 证据保留且 marker 不复用。 |
| 0.2.28 | 2026-07-16 | v1 首批任务证明 D-10 对 ticker 更名/长期停牌可能晚于最后合法 bar，且 16 个终端未决 ticker 缺 FMP `delistedDate`。用户要求粗略前视且两小时内出结果，因此升级为 `NON_PIT_ORACLE_10D_LAST_LEGAL`：有 D 取 `min(D-10,L)`；无 D 且 `L<run_end` 取 L；`L==run_end` 视为右删失。该口径显式承认双重前视，旧 v1 证据保留且 marker 不复用。 |
| 0.2.27 | 2026-07-16 | 用户为两小时内获得美股回测结果，明确改用 FMP 当前静态 `delistedDate` 前视 oracle。新增 `fmp_us_acs_info_static_delisted_date` 机械 matrix，项目 driver 固定在退市日前第 10 个 US session 收盘退出并永久禁入；所有结果强制标记 `NON_PIT_ORACLE_10D`。SEC/PIT partial 只归档为后续研究，不再是当前启动门。不改模型/formal、T+1 常规调仓、0.0015 费率、20 组或双基准。 |
| 0.2.26 | 2026-07-16 | 新 resolver 的正式 raw smoke 在 Form 25 direct URL 上暴露身份域混淆：FMP 行 CIK 是发行人，SEC Archive CIK 可为提交人/交易所，且真实主文档可位于 accession 下的 `xslF25X02/` 子目录。拆分 `officialCik/archiveCik`，direct 只严格绑定官方 host、accession 根与安全相对路径；同时把 parser 无 event 的 primary 也纳入最终完整物理原文清单，增加 resolution key、redirect、全量 SHA/byte count 门。失败 partial 只归档，必须重新 fresh run。 |
| 0.2.25 | 2026-07-16 | 0.2.23 的再次对抗复核发现：普通清仓 pending 在无合法 bar 的重新入选日虽不会被取消，但下一非调仓日 bar 恢复时仍会按旧指令迟到卖出，违背最新目标组合。新增持久 `latest_target_symbols`：重新入选期间 pending 仅作不可交易证据且跳过卖出，合法 bar 恢复时取消；后续目标再次移除才恢复卖出。生命周期强退永不取消；旧 task identity 因 driver SHA 自动失效。 |
| 0.2.24 | 2026-07-16 | 正式 fresh raw 在 CCAC accession `0001193125-22-016724` 发现 FMP `finalLink` 为空，但同一行 `link` 指向官方 filing index；该 index 唯一 Seq=1/Type=8-K 主文档，官方 submissions 可独立交叉确认。新增 accession-scoped SEC index resolver：index 与 primary 原字节双落盘/双 SHA 门禁，严格校验 CIK/accession/form/目录/href，禁止猜 URL；resolver 版本进入 contract，因此保存当前 partial 后重新 fresh run。CCAC 主文档 parser 结果为 no_exit；事件/PIT/回测口径不变。 |
| 0.2.23 | 2026-07-16 | 对抗回放证明 0.2.21 门禁仍可在四条路径静默 PASS：`>2^53` 整股经 analyser float 路径失真、non-primary/non-common 生效后买入再卖出未被追溯、非零成交事件为空时跳过 trade/event 对账、普通清仓 pending 在无合法 bar 的重新入选日被取消；另有 BRK.B 展示 symbol 与 order_book_id 不同导致误杀。新增精确整数上限、order_book_id 主键、无条件逐 order 复算、三类 blocked-from 买入门、重新入选合法 bar 门与终端 last-legal-bar 门；旧 marker 再次失效，不改模型/formal、T+1、费率、分组或双基准。 |
| 0.2.22 | 2026-07-16 | 正式本地 raw 首跑发现 FMP filing symbol endpoint 偶发返回查询窗口外 1 天，且 AMNA 两年窗口实测 19,428 行使旧 `100×10` 页预算必败。窗口外行改为审计后过滤；分页改为实测支持的 `1000×50`，仍以短页/空页为完成证据并保留预算耗尽硬失败。selector 选择、SEC 原文与回测口径不变。 |
| 0.2.21 | 2026-07-16 | 用户要求确认 lifecycle 数据接入后是否仍有僵尸股。合成回放复现普通调仓卖出失败未入 pending、退出信号后可重买及终态 positions 只验可读性三条静默路径；因此统一所有清仓失败为逐日 pending、首次 exit 永久禁买，并新增 positions/trades/execution 的逐股对账与正式终止 session 终验。旧 marker 因新 identity 不得复用；不改模型/formal、T+1、费率、分组或双基准。 |
| 0.2.20 | 2026-07-16 | 用户确认远端无外网：FMP+SEC lifecycle raw 改为本地 canonical pipeline 抓取后上传。新增 deterministic selector v2 的窄窗口、Form 25/K/identity 硬上限、identity/classification 与 lifecycle 事件域隔离、可选显式 SEC accession 兜底、完整 query-plan SHA 与中继漂移 fail-closed；允许 4 个本地 worker并设 SEC 全局节流。所有静态字段仅作 discovery，事件与 matrix PIT 口径不变。 |
| 0.2.19 | 2026-07-16 | 闭合方案 A 工程门：acceptedDate 审计字段允许 provider 缺失但禁止回填；review_required 仅能由 accession+source SHA 锁定的人工 ledger 裁定并保留完整审计；lifecycle raw registry fail-closed；整数 sizing helper SHA 进入 task/mode/root identity；benchmark 终验移除 ffill。模型/formal、样本、标签、T+1、费率、20组与双基准均不变。 |
| 0.2.16 | 2026-07-16 | 用户选择方案 A：新增 FMP filing 索引 + SEC 官方 accession 的 PIT 生命周期 raw/matrix 契约；公告后下一官方 session、且在明确生效日前强制退出，生效后禁止重入，静态 delisted/active 与未来 last-bar oracle 全禁。项目 driver 改用有界整数股数 + `order_shares`、合法 OHLCV 门和逐日 pending-exit；旧 run 永久暂停且 marker 不复用。不改 quant_core、模型/formal、T+1、0.0015 费率、20 组或双基准。 |
| 0.2.17 | 2026-07-16 | 修正 SEC PIT 可见性：`acceptedDate` 只作审计，SEC 来源 `ann_date` 取公开 `filingDate`；退出仍严格执行 T+1。HGEN accepted=2023-07-24 21:25 ET、filed=2023-07-25、suspended=2023-07-26，因此无生效前合法退出窗口，明确作为不得前移公告或伪造成交的负例。其余方案 A、模型/formal、费率、分组与双基准口径不变。 |
| 0.2.18 | 2026-07-16 | 明确 raw `exit_candidate` 与可执行退出信号分层：原文明确生效日即保留事件候选，matrix 再按严格 T+1 判定是否置退出信号；HGEN 因无合法窗口只生成 2023-07-26 起 non-primary 硬门。新回测要求显式独立 output root，彻底移除 seed/旧 marker 复用口。 |
| 0.2.15 | 2026-07-15 | 用户要求并行计算 weekly：新增同一正式 run 的 single-mode coordinator 调度契约，weekly 的 PID/exit/progress/阶段门与根 master 隔离，根 `_SUCCESS` 仍只由原 all-mode master 在双 mode 完整复验后写；为规避已加载旧代码的 coordinator 竞态，仅暂停 coordinator 且必须证明 monthly worker 持续计算，weekly PASS 后恢复。每 mode 仍为 20 worker，不改 quant_core、算法、数据、基准、费率或输出门禁。 |
| 0.2.14 | 2026-07-15 | 用户再次明确 `equal_weight` 基线无意义：正式回测彻底移除 equal-weight 参数、独立任务与结果；每个 mode 只允许 `group_0..group_19` 共 20 个 RQAlpha task，`^IXIC` 与 `SOXX proxy` 两个隔离分支经 `benchmark_field` 复用同一 marker 集，旧 equal-weight marker 只忽略不删除。同步冻结当前 index-list snapshot 为严格 replace，历史退出目录的 EOD raw 保留。 |
| 0.2.13 | 2026-07-15 | 用户锁定正式基准为 NASDAQ Composite (`^IXIC`) 与 FMP `SOXX` ETF 代理，明确拒绝 `equal_weight` 基线，并要求 raw 层保存 FMP `index-list` 全部指数自 2010-01-01 至今的完整日度市场字段、消费侧再筛选。`global_benchmark_eod` 取全指数并集显式 SOXX，并在 manifest 区分代理角色；新增全量 raw→matrix 与隔离 benchmark 输出，不改 formal、分组交易、T+1、费率、模型或训练产物。 |
| 0.2.12 | 2026-07-15 | 用户明确要求回测留在 ECS CPU 并开 20 个并行进程：项目 driver/launcher 改为 `max_workers=20`，继续使用 `spawn + max_tasks_per_child=1` 与每子进程单线程；成功 task marker 通过既有 SHA 门原样复用。仅改变调度并发，不改模型、数据、标签、候选、回测算法、T+1、费率或输出门禁。 |
| 0.2.11 | 2026-07-15 | 用户确认不扩展 US 回测标准：项目层直接向现有 `RQAlphaPlusRunner` 传 FMP matrix 覆盖；worker 固定美股整股、T+0 账户限制与两进程隔离，信号仍按 P13 T+1 close；formal 身份门及月/周隔离产物 fail-closed。模型、数据、标签、候选、因子后处理、费率及回测参数不变。 |
| 0.2.10 | 2026-07-15 | serving 日期数组固定为 `U8`，消除 `object` dtype 对 pickle 的依赖；兼容身份门扩展为精确归一化两处 serving I/O 补丁。第二次失败的 score/weak/meta 只改名保留审计后续跑，不改训练产物与研究口径。 |
| 0.2.9 | 2026-07-15 | 修复 serving NPZ 原子写的 `path` 形参/元数据同名冲突；新增仅限 infer/verify-serving/formal 的严格兼容入口，以源码块归一化证明训练身份不变，并记录实际 runtime/patch SHA。保留既有 pack 与 40 个 checkpoint 原样，不改模型、数据、标签、年份、超参或回测口径。 |
| 0.2.8 | 2026-07-14 | 修复 legacy carry 的日期物理类型冲突：ISO 日期字符串与当前 datetime 统一为等值日级 datetime；数值/非法日期 fail-closed，禁止日期平移或静默丢值。只做 raw schema 收口，不改候选、日期值语义、matrix/session、模型、标签、年份、窗口或超参。 |
| 0.2.7 | 2026-07-14 | 收紧方案 1 raw 身份/来源门禁：冻结 symbol 集绑定 committed refilter SHA，三段选行清单互斥全覆盖；legacy carry 缺失日期 provenance 时不猜 endpoint，改为 sidecar 逐项审计。只修数据可追溯与 fail-closed 门禁，不改候选、matrix/session、模型、标签、年份、窗口或超参。 |
| 0.2.6 | 2026-07-14 | 用户批准方案 1：新增 FMP 三所官方 session 支持 matrix，按无平移/无 raw→matrix 填值原则强制重建 7 张训练输入；`us_acs_info` 改为字段级 merge 并记录 provider provenance；完整 DQ 通过前不恢复 GPU。模型、候选、标签、费率、年份、窗口与超参不变。 |
| 0.2.5 | 2026-07-14 | WLL 异常日期使 scaler 完整窗为零后补 fail-closed：正式 DQ 强制 finite count、每日最小截面与 `<2017` 150 日联合完整窗；仅收紧门禁，不改 raw、matrix、候选、calendar、模型或参数。 |
| 0.2.4 | 2026-07-14 | 用户裁定 FMP raw 迁移到共享 `/lakebase/data/raw/fmp`，个人 `aqh-data/raw/fmp` 改为相对 symlink；原始 tar 转存 FMP `_archive` 后清理 `transfer/`；模型、标签、年份、窗口、超参均不变。 |
| 0.2.3 | 2026-07-14 | 数据修复后收紧正式训练门：refilter audit/tar 复验、2006–2026 逐年分区非空与轴连续性、当次 run_id 状态、Lakebase `NRestarts=0`；模型、标签、年份、窗口、超参均不变。 |
| 0.2.2 | 2026-07-14 | 用户选择方案 1：同时修正普通股候选集与无效行情/市值；原始 tar 固定 SHA 保留，raw universe 用可恢复重筛事务，matrix 用 NaN quarantine；模型、标签、年份、窗口、超参均不变。 |
| 0.2.1 | 2026-07-14 | 用户确认 ECS Lakebase 挂载与 GPU Pod 统一为 `/lakebase`；批准上传白名单 FMP raw 到 `/lakebase/panyue/aqh-data`，由 ECS class-first 构建 7 张动态 matrix；模型、样本、标签、年份与训练参数均不变。 |
| 0.2.0 | 2026-07-13 | 用户指令对齐 abcm r3：新建 r2 单路 server-aligned 语义；16α+16risk、out-last 无 proj、rank-CDF10/20、KNN240+feat-day、2019 pre-roll、fp32、P14 fail-closed 与 aliyuncs 2×H20。 |
| 0.1.0 | 2026-07-10 | 初始 US r1 baseline。 |
