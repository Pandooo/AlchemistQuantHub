# SPEC — xy_hf10_anomaly_dispersion

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py 主类 `Factor` 一一对应)**:
> - **factor_code**: `XYHF10_BAYES_HIGHVOL_ONSET`
> - **factor_name**: `贝叶斯放量分歧命中`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `liquidity`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `异常放量分钟之后 5 分钟内进入分歧的概率, 相对非放量分钟越低越好 (经验贝叶斯收缩, 10 日平滑)`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: 高频研究系列十—成交异常、分歧状态与成交分歧结合中的Alpha（兴业证券金工, 2026-10-21）
> - **文献ID**: `manual_20261118_dd7e3e`
> - **因子族**: `xyhf` (兴业高频研究系列; 本地另有系列六/八/九在文献池, 尚无复现项目)
> - **风格预分类**: 日内微观结构 / 分钟级异常成交 / 相对市场分歧
> - **架构路径**: `single_stage` (因子层) + matrix 层日频原始值
> - **架构依据**: 计算拓扑 `米筐 1 分钟 raw → [逐股逐日: 分位数回归残差 / CSAD 分组回归 / 分钟级稀疏回归 / 分歧命中计数 / 当日截面贝叶斯先验] → 11 个日频原始值 → 10 日均值 → score`。
>   中间层的上游是 raw 分钟线, 按 P3 只有 matrix 层可以读 raw, 所以 11 个日频原始值落成 **matrix** (一个 BaseMatrix 类一次扫描多产出, 见 §5.5),
>   不做 `matrix_derived` 中间因子 (那类只能读 matrix)。因子层每个类只做"读自己的日频原始值 → 10 日均值", 单层。
>   这样做也避免了 11 个因子各自重复跑一遍最贵的两步 (分位数回归 + 稀疏回归)。
> - **复现起始**: `2017-08-29` (📖 p5) — `XYHF10_SR_DISPERSION_STDNUMTRADES` 例外, 见 §5.3 ★
> - **复现截止**: `2026-09-30` (📖 p5, 与原文同窗口对账); 延伸口径到本地数据最新日 (用户 2026-11-18 裁定补拉到最新)

---

## 1 来源

- **报告标题**: 高频研究系列十—成交异常、分歧状态与成交分歧结合中的Alpha
- **中文名**: 成交异常 × 分歧状态
- **文献ID**: `manual_20261118_dd7e3e` (文献池 research 态); 路演纪要同目录 `2026-10-21_兴业证券_金融工程_高频研究系列十_路演纪要.txt`
- **作者/机构**: 郑兆磊、陈子轩 (分析师), 陈鹏 (研究助理) / 兴业证券经济与金融研究院
- **地址**: `.data/literature/docs/manual/2026-10-21_兴业证券_金融工程_郑兆磊 陈子轩 陈鹏_高频研究系列十—成交异常、分歧状态与成交分歧结合中的Alpha.pdf`
- **原文数据源**: Wind + 天软 (📖 各表脚注)
- **复现起止时间**: 2017-08-29 ~ 2026-09-30 (主口径); 延伸至本地最新交易日

### 1.1 依赖报告

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
|---|---|---|---|---|
| `manual_20261118_031b23` | 基于剪接交换算法的稀疏学习——机器学习系列十 (兴业, 2026-04-06) | 分钟级稀疏回归的求解算法 (剪接交换, Zhu 等 2020; 开源实现 abess / skscope) | §4.1.3 / §4.4 | 已读 p1-12 (算法章节 p5-9 全读; p10 起是指数复制/多因子应用, 与本因子无关) |
| `manual_20260331_3f3b0c` | 高频研究系列六—时序信息中的Alpha (兴业, 2023-06-29) | **代读《高频漫谈》**: 回测口径原文复述 (p5-6: 日频调仓; 日频因子 = 过去 ns 日高频指标均值; 多空 = 两分组按因子值加权「参见《高频漫谈》」) | §7 / §8 | 已读 p4-6 相关段 |
| — | 高频漫谈 (兴业, 2022-01-04) | 回测方法论 (多空两分组按信号加权) | §7 | **[依赖报告缺失]** 本地无 PDF; 冈底斯研报检索只开放近一年 (2022 年报告查询返回「超出时间范围限制」), 知识库检索无命中。用系列六的复述代读; 用户已裁定回测改用平台口径、对账只看 Rank IC (§7), 故缺失不阻断 |

### 1.2 关键章节摘录

- p5 (§1(二)): 回测区间 2017-08-29—2026-09-30; 剔除当期不在市、涨跌停以及特殊处理的股票, 以 T+1 日收盘价成交
- p6 (§正文): 多空是两分组并按照因子值加权 (参见《高频漫谈》); 年化波动/夏普/回撤为多空净值统计, 多头换手率为多头组单边换手
- p7 (§2(二)): 相对成交量 `V_rel = V_t / mean(V)`; 条件分位数回归 q ∈ {0.2, 0.8}; 解释变量 = 当分钟收益率、上一分钟相对成交量、开盘前 30 分钟与收盘前 30 分钟时段哑变量; 残差 `ε^q = V_rel − Q̂_q`
- p8 (§正文): 原始成交量与 low / high 残差的相关系数截面均值稳定在约 0.89 / 0.54 (图 4, 2025-01 ~ 2025-05)
- p9 (§2(三)): `vr_quantile_resid_corr = Corr(ε20, ε80)` 正向; `vr_q80_ret_corr = Corr(ε80, r)` 负向; 均 10 日平滑
- p11 (§正文): `CSAD_{i,d,t} = |r_{i,d,t} − r_{m,d,t}|`, `r_m` = 全市场股票分钟收益率等权平均; 回归 `CSAD = β0 + β1|r_m| + β2·100·r_m² + ε`; 分全部 / 10:00 及以前 / 10:00 以后估计
- p12 (§3(二)): `lr_score_mor` = 早盘 (10:00 及以前) 回归 R², 10 日均值, 方向负; `lr_beta2_aft_minus_mor = β2,aft − β2,mor`, 10 日均值, 方向正
- p14 (§3(四)): 稀疏回归 `min_{β∈R, γ∈R^T} (1/2T)‖y − X[β;γ]‖² s.t. ‖γ‖₀ ≤ s`, `y_t = |r_t − r_{m,t}|`, `X = [|r_m| , diag(r_m²)]`, T = 240; 剪接交换算法求解; γ>0 分歧, γ<0 收敛, γ=0 线性
- p15 (§3(五)): 三个分歧分钟因子 (成交笔数标准差 / 平均 VWAP / 量与绝对收益相关), 均 10 日均值, 方向均为负
- p17 (§4(二), p17-18): 分歧状态 `D = 1(γ>0)`; 放量 `H = 1(ε80>0)`, 缩量 `L = 1(ε20<0)`, `N = 1−H−L`; 未来五分钟分歧命中 `Y_t = 1(max_{k=1..5} D_{t+k}=1)`; 有效分钟 `A_t = 1{γ_t ≤ 0, γ_{t+1:t+5} 全部有效}`; `highVol_onset = log[((h_{N+L}+0.5)/(n_{N+L}+1)) / ((h_H+0.5)/(n_H+1))]` 正向; 缩量因子负向
- p19 (§正文): 2026 年 116 个交易日统计, 典型股票每日约 34 个有效放量事件, 放量后 5 分钟分歧激活概率约 38.7%, 二项抽样标准误约 8.35 个百分点
- p20 (§4(四), p20-22): 贝叶斯六步 (见 §4.1.5); 先验估计用当日该组 n>0 的股票, 输出因子要求放量组 ≥3、非放量组 ≥5 个有效分钟; `κ = clip(m(1−m)/v_between − 1, 5, 200)`; `F = log p̃_{H̄} − log p̃_H`; 缩量镜像: 事件组 L, 对照组 `L̄ = N + H`
- p23 (§4(五), p23-24): 2026-01-01 ~ 2026-06-30 方差分解, 放量事件真实异质性占比中位数 47.34% / 噪声 52.66% / 事件分钟数中位数 34; 缩量 61.53% / 38.47% / 42
- p26 表 16-17: 与兴业底层因子库的正交化版本 — **不复现** (无该底层因子库)
- 路演纪要: 「本报告所有因子均做 10 日平滑」「因子方向均调整为正向」「稀疏度 s 当前设为 40, 敏感性应该不会特别强」「现有开源包可以较好地解决这一问题」

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 2 经济逻辑

**一、个股自身的异常成交 (vr_*)**。分钟成交量受日内 U 型季节性、当分钟价格变化、成交惯性 (母单拆子单 / VWAP 执行) 和个股流动性基底共同驱动 (📖 p6)。
剥离这些可解释部分后的分位数残差才代表"净意外放量 / 缩量"。
- 两个尾部残差同步移动 (`vr_quantile_resid_corr` 高) = 成交量整体平移, 对应持续性的潜在交易需求或机构订单执行, 信息逐步扩散 → 后续延续, 正向 (📖 p9)。
- 异常放量集中在上涨分钟 (`vr_q80_ret_corr` 高) = 追涨与注意力驱动买入, 未来买力被透支 → 负向 (📖 p9)。

**二、相对市场的分歧 (lr_* / sr_*)**。羊群效应文献的 CSAD 框架: 市场剧烈波动时个股相对市场的偏离若收敛 = 跟随市场 (羊群), 若加速扩大 = 独立定价 (📖 p11)。
- 早盘偏离几乎都被市场共同波动解释 (`lr_score_mor` 高) 的股票, 个股信息含量低; 市场奖励低 R² (信息含量高) 的股票 → 负向 (📖 p12)。
- 早盘共性主导、10 点后转向个股信息主导 (`lr_beta2_aft_minus_mor` 高) = 信息未在早盘一次性反映, 后续持续释放 → 正向 (📖 p12-13)。
- 分歧分钟内成交笔数集中爆发 (`sr_dispersion_stdnumtrades` 高) = 瞬时投机情绪释放, 持续性差 → 负向 (📖 p15)。分歧发生在日内高价区 = 追涨 / 估值争议 → 负向。分歧时放量伴随大幅波动 = 深度差、冲击成本高 → 负向。

**三、成交异常 × 分歧 (onset)**。关注的不是成交量大小, 而是异常成交之后股票是否在未来几分钟进入分歧 (📖 p16-17)。
放量后不容易激活分歧 = 大额成交被市场顺利承接 (冲击吸收能力强) → 正向; 缩量后容易激活分歧 = 流动性脆弱, 风险补偿更高 → 缩量因子负向 (📖 p18)。
贝叶斯收缩修正"每天只有几十个事件"造成的二项抽样噪声 (📖 p19-22)。

- **为何持续**: 分钟级信号需要逐分钟建模 (分位数回归 + 稀疏回归), 构造成本高; 信号本质是微观结构上的交易冲击吸收能力与信息扩散速度, 与常见日频量价因子相关性中等 (📖 p25 图 16, 与底层高频因子多空收益相关中位数 0.4-0.6)。
- **失效条件**: 原文 2026 年 4 月出现明显回撤 (📖 p10/p19/p23), 路演归因为二季度行情极致、动量过强、科技板块集中, 高频量价因子普遍拥挤; lr_score_mor 与 sr_dispersion_stdnumtrades 当期无明显回撤 (📖 p13/p16)。

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `n_minutes` | 每只股票每天的分钟数 T | 分钟 | `240` | 不足 240 根的股票-日整日剔除 | 📖 p11/p14; 剔除规则 [假设] |
| `qr_quantiles` | 条件分位数回归的分位点 | — | `(0.2, 0.8)` | — | 📖 p7 |
| `open_dummy_minutes` | 开盘时段哑变量覆盖的分钟数 (09:31-10:00 共 30 根) | 分钟 | `30` | — | 📖 p7 |
| `close_dummy_minutes` | 收盘时段哑变量覆盖的分钟数 (14:31-15:00 共 30 根) | 分钟 | `30` | — | 📖 p7 |
| `csad_r2_scale` | CSAD 回归二次项缩放 (β2·100·r_m²) | — | `100` | 只改 β2 量级, 不改 R²/符号 | 📖 p11 |
| `morning_cutoff` | 早盘 / 后续时段的分界 | 时刻 | `10:00` (早盘 = 09:31-10:00 共 30 根; 后续 = 10:01-15:00 共 210 根) | — | 📖 p12 |
| `sparse_s` | 稀疏回归允许非零 γ 的分钟数上限 | 分钟 | `40` | — | 📖 路演纪要 |
| `splice_exchange_max` | 剪接交换每轮最多交换的变量数 | 个 | `5` | — | [假设] 沿用 abess 默认 `exchange_num=5`; 原文未给 |
| `splice_n_grid` / `splice_n_starts` | 稀疏回归起点: β 网格点数 / 取网格上剔除后损失最小的前几个 β 各跑一遍 | 个 | `96` / `4` | 取最终损失最小者 | [实现选择] 原文未给起点; 单起点在 5% 股票上落入次优局部解 (§4.4⑬) |
| `onset_horizon` | 未来分歧命中窗口 | 分钟 | `5` | 末 5 根分钟无完整窗口自动剔除; 午休不算间隔 | 📖 p17/p20 |
| `pseudo_hit` / `pseudo_n` | 基础分歧命中的伪计数 | 次 | `0.5` / `1` | — | 📖 p18 |
| `bayes_min_n_event` | 贝叶斯因子输出时事件组 (放量 / 缩量) 最少有效分钟数 | 分钟 | `3` | 不足则当日因子缺失 | 📖 p21 (缩量镜像沿用 [假设]) |
| `bayes_min_n_control` | 贝叶斯因子输出时对照组最少有效分钟数 | 分钟 | `5` | 同上 | 📖 p21 (缩量镜像沿用 [假设]) |
| `bayes_kappa_clip` | 先验浓度 κ 的截断区间 | — | `[5, 200]` | — | 📖 p22 |
| `bayes_vbetween_floor` | 真实方差下限 | — | `1e-8` | — | 📖 p21 |
| `smooth_days` | 日频原始值的滚动均值窗口 | 交易日 | `10` | — | 📖 p9/p12/p15 + 路演「所有因子均做 10 日平滑」 |
| `smooth_min_periods` | 10 日窗口内最少有效天数 | 交易日 | `5` | 不足则缺失 | [假设] 原文未给 |
| `corr_min_pairs` | 日内相关系数 / 标准差的最少有效样本 | 分钟 | `3` (相关) / `2` (标准差) | 不足则当日缺失 | [假设] |

---

## 4 因子定义

记号: 股票 i、交易日 d、分钟 t = 1…240 (按交易分钟排序, 午休不计间隔); `V` 成交量 (股), `A` 成交额 (元), `N` 成交笔数, `C` 收盘价, `O` 开盘价。

### 4.1 数学公式

#### 4.1.1 公共输入

```
分钟收益率    r_{i,t} = C_{i,t} / C_{i,t-1} − 1          (t ≥ 2)
              r_{i,1} = C_{i,1} / 昨收_{i} − 1            (首分钟含隔夜跳空; 昨收 = 交易所除权后的前收盘价) [全局采用, r2 已定 §4.4①; 日级缓存 v3 另存开盘价口径 C_{i,1}/O_{i,1}−1 的分歧类结果 (`fma_*` 列) 备查]
市场分钟收益  r_{m,t} = mean_i r_{i,t}                    (当日 240 根齐全且全天成交量 > 0 的全部 A 股等权; 含 ST, raw 若含北交所也计入 [假设]) 📖 p11
相对成交量    V^rel_{i,t} = V_{i,t} / mean_t V_{i,t}       📖 p7
分钟均价      VWAP_{i,t} = A_{i,t} / V_{i,t}               (V=0 时缺失; 凡对 VWAP 求均值只用有成交的分钟) 📖 p15
```

#### 4.1.2 个股自身异常时刻 — 条件分位数回归 (📖 p7-9)

```
对每只股票每天, 对 q ∈ {0.2, 0.8} 分别拟合 (t = 2…240, 首分钟无上一分钟成交量, 不入样本):
    Q_q(V^rel_t | X_t) = α_q + X_tᵀ β_q,   X_t = [ r_t , V^rel_{t−1} , D^open_t , D^close_t ]
    损失 ρ_q(u) = u (q − 1(u<0)), 精确线性规划解
ε^q_t = V^rel_t − Q̂_q(V^rel_t | X_t)

vr_quantile_resid_corr_raw(d) = Corr_t(ε^{0.2}_t, ε^{0.8}_t)        (Pearson 线性相关, §4.4⑩; Spearman 版另存为对照)
vr_q80_ret_corr_raw(d)        = Corr_t(ε^{0.8}_t, r_t)             (Pearson, r 有符号; Spearman 版另存为对照)
```

#### 4.1.3 相对市场异常时刻 — CSAD 分组回归 (📖 p11-13)

```
CSAD_{i,t} = | r_{i,t} − r_{m,t} |
对分钟集合 S ∈ {mor = 09:31-10:00 (30 根), aft = 10:01-15:00 (210 根)} 分别 OLS:
    CSAD_{i,t} = β0 + β1 |r_{m,t}| + β2 · 100 · r_{m,t}² + e,   t ∈ S
lr_score_mor_raw(d)            = R²(mor)
lr_beta2_aft_minus_mor_raw(d)  = β2(aft) − β2(mor)
```

#### 4.1.4 分钟级分歧状态 — 稀疏回归 (📖 p14-15; 算法 📖 机器学习系列十 p7-9)

```
y_t = | r_{i,t} − r_{m,t} |,  t = 1…240
min_{β∈R, γ∈R^240} (1/480) Σ_t ( y_t − β |r_{m,t}| − γ_t r_{m,t}² )²    s.t. ‖γ‖₀ ≤ s = 40
    (无截距 📖 p14 公式; r_{m,t} = 0 的分钟其二次项列全零, γ_t 固定为 0)
求解: 剪接交换 (splicing) —— 支撑集大小固定为 s, β 始终在模型内;
      每轮按「支撑集内变量的剔除代价 (backward sacrifice)」与「支撑集外变量的纳入收益 (forward sacrifice)」
      交换 k = 1…5 个变量, 取损失下降最大的一次; 剪接停住后再试一次整组重选 (当前 β 下残差最大的 s 个),
      两者都不再下降即停。起点: β 网格 (全样本 OLS + y/|r_m| 的 95 个分位点) 上剔除后损失最小的前 4 个 β,
      各跑一遍取最终损失最小者 (§4.4⑬)

状态: γ_t > 0 分歧 (dispersion) / γ_t < 0 收敛 (consensus) / γ_t = 0 线性
记 Disp = { t : γ_t > 0 }

sr_dispersion_stdnumtrades_raw(d)        = Std_{t∈Disp}(N_t) / Mean_{t=1..240}(N_t)          (ddof=1 [假设])
sr_dispersion_mean_vwap_raw(d)           = Mean_{t∈Disp}(VWAP_t) / Mean_{t=1..240}(VWAP_t)
sr_dispersion_volume_absret_corr_raw(d)  = Corr_{t∈Disp}(V_t, |r_t|)                         (Pearson; Spearman 版另存为对照)

缺失规则: 当日全天成交笔数合计为 0 (2021-06-25 前的转译段) → stdnumtrades 缺失, 不当作 0;
          有效样本不足 (§3 corr_min_pairs) 或分母为 0 → 缺失
```

结构说明 (写给实现与审计): X 的二次项部分是对角阵, 每个 γ_t 只影响第 t 个观测。支撑集 S 给定时, S 内分钟被各自的 γ_t 精确拟合 (残差为 0),
目标退化为「剔除 S 内分钟后, y 对 |r_m| 过原点回归的残差平方和」。因此 γ_t 的符号 = 该分钟相对线性拟合的残差符号,
γ>0 的分钟就是"个股相对市场的偏离明显高于线性响应"的分钟。此结构下两种剔除/纳入代价都等于该分钟残差平方的一半 (与列缩放无关),
剪接交换近似于逐轮把残差平方最大的分钟换入支撑集; 最终以开源 abess 抽样对拍为准 (§8.2 A9)。

#### 4.1.5 成交 × 分歧 — 分歧命中 (📖 p17-22)

```
分钟有效: γ_t, ε^{0.2}_t, ε^{0.8}_t 均有值 (即 t ≥ 2 且当日回归成功)
D_t = 1(γ_t > 0)
H_t = 1(ε^{0.8}_t > 0)      L_t = 1(ε^{0.2}_t < 0)      N_t = 1 − H_t − L_t
      分组按「是 / 否」二分: 放量类因子 事件组 = H, 对照组 = ¬H (= N + L);  缩量类因子 事件组 = L, 对照组 = ¬L (= N + H)
      (与 📖 p20「非放量对照组 = 所有不满足 ε80>0 的分钟」一致; 分位数交叉致 H、L 同时成立的极少数分钟,
       在放量因子里算放量、在缩量因子里算缩量, 不需要另行剔除)
Y_t = 1( max_{k=1..5} D_{t+k} = 1 )                  当前分钟 t 不计入窗口
A_t = 1{ γ_t ≤ 0 , t 有效 , t+1…t+5 均存在且 γ 有效 }   (末 5 根自动剔除)
对组 g:  n_g = Σ_t A_t 1(G_t = g),  h_g = Σ_t A_t 1(G_t = g) Y_t

基础分歧命中 (伪计数):
    highVol_onset_raw = log[ ((h_{¬H} + 0.5)/(n_{¬H} + 1)) / ((h_H + 0.5)/(n_H + 1)) ]      (📖 p18 写作 N+L)
    lowVol_onset_raw  = log[ ((h_{¬L} + 0.5)/(n_{¬L} + 1)) / ((h_L + 0.5)/(n_L + 1)) ]      (镜像 📖 p18, N+H)

贝叶斯分歧命中 (放量为例; 事件组 E = H, 对照组 C = H̄ = N + L; 缩量镜像 E = L, C = L̄ = N + H 📖 p22):
    ① 先验中心 (当日全市场, 只用该组 n>0 的股票):  m_{d,g} = (Σ_i h_{i,g} + 0.5) / (Σ_i n_{i,g} + 1)
    ② 原始事件率  r_{i,g} = h_{i,g} / n_{i,g}
    ③ 观测方差    s²_{d,g} = Σ_i n_{i,g} (r_{i,g} − m_{d,g})² / Σ_i n_{i,g}                   📖 p21 + p24 公式
       抽样噪声    v^noise_{d,g} = m_{d,g}(1 − m_{d,g}) · K_g / Σ_i n_{i,g}     (K_g = 该组 n>0 的股票数) 📖 p24
       真实方差    v^between_{d,g} = max( s² − v^noise , 1e-8 )
    ④ κ_{d,g} = clip( m(1−m)/v^between − 1 , 5 , 200 );  α = m κ;  β = (1−m) κ
    ⑤ 后验  p̃_{i,g} = (h_{i,g} + α) / (n_{i,g} + α + β)
    ⑥ bayesHighVol_onset_raw = log p̃_{i,C} − log p̃_{i,E}
       输出门槛: n_E ≥ 3 且 n_C ≥ 5, 否则当日缺失 (先验估计不受此门槛限制)
```

#### 4.1.6 平滑 (全部 11 个因子)

```
F_{i,T} = mean( X_{i,T−9}, …, X_{i,T} ),  只对有效天求均值, 有效天 ≥ 5 才输出      📖 路演 / [假设 min_periods]
```

### 4.2 伪代码

**matrix 层** (`matrix/derived/xyhf10_minute_anomaly.py`, 一个 BaseMatrix 类 11 个产出, 逐日处理):

```python
for day in trading_days:                         # 按年文件逐 row-group 流式读, 凑齐一天即处理
    bars = load_1m(day)                          # 全 A, (symbol, 240) 面板: O C V A N
    keep = symbols with exactly 240 bars and day volume > 0
    r   = minute_returns(C, O)                   # 首分钟 C/O−1
    r_m = r[keep].mean(axis=symbols)             # 等权市场分钟收益
    eps20, eps80 = batched_quantile_regression(V_rel, X=[r, V_rel_lag1, D_open, D_close], q=(0.2, 0.8))
    vr_* = row_corr(eps20, eps80), row_corr(eps80, r)
    lr_* = batched_ols(CSAD on [1, |r_m|, 100 r_m²], subsets mor / aft)
    gamma = batched_splicing(y=|r − r_m|, X=[|r_m|, diag(r_m²)], s=40)
    sr_*  = stats on minutes gamma > 0
    n, h  = onset_counts(gamma, eps20, eps80, horizon=5)
    onset_basic = pseudo_count_log_ratio(n, h)
    onset_bayes = beta_binomial_shrink(n, h, cross_section_prior(day))
    emit 11 daily columns for day
```

**因子层** (`exploration/factor.py`, 11 个类同一模板):

```python
class Factor(BaseFactor):                        # XYHF10_BAYES_HIGHVOL_ONSET
    dependencies = (Dependency("xyhf10_cn_eq_stock_anomaly_1d_bayes_highvol_onset", window=10),)
    def calc(self, data):
        w = data["xyhf10_cn_eq_stock_anomaly_1d_bayes_highvol_onset"]    # 最近 10 个交易日 × 全部股票
        out = w.mean(axis=0, skipna=True)
        out[w.notna().sum(axis=0) < 5] = np.nan
        return out
```

### 4.3 时间对齐

- T 日因子值只用 T−9 … T 日盘中分钟数据, T 日收盘后可得。
- 市场分钟收益 `r_m`、贝叶斯先验 (m, κ) 只用 **T 日当天的全市场截面**, 收盘后可得。
- 分歧命中的"未来 5 分钟"是 **T 日日内** 的后续分钟, 因子在收盘后才计算, 不跨日看未来。
- 回测 T+1 收盘建仓 (P13, 📖 p5)。
- 输出截面: `pd.Series(index=symbol, value=F_T)`。

### 4.4 口径歧义消融

| # | 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|---|
| ① | 首分钟收益率 | A: C₁/O₁−1 (不含隔夜跳空) / B: C₁/昨收−1 (含跳空) / C: 首分钟不入样本 | **B (全局采用, r2 2026-11-19 已定)** | 对早盘 30 根的 CSAD 回归是强杠杆点 | 原文只写"分钟收益率"; 路演"早盘模型重点关注隔夜信息和开盘时段信息"。**r1 消融 (2026-11-19, `rounds/r1/align_ablation/first_minute_ic.csv`)**: lr_score_mor A / B / C 的 IC = −0.0007 / **0.0188** / 0.0002 (原文 0.014), B 逐年全正; lr_beta2_aft_minus_mor 0.0085 / **0.0199** / 0.0036 (原文 0.015)。B 与「近 10 日相对隔夜跳空幅度」秩相关 0.34, 不是跳空幅度的替身。**用户 2026-11-19 裁定: 全局重算一版做对照再定** —— 首分钟收益也进入稀疏回归 (分歧状态), 日级缓存 v3 以 B 为主口径全局重算, 同时保存分歧状态用 A 时的分歧类 / 分歧命中类结果 (`fma_*` 列); r2 回测后按分歧类因子是否仍与原文一致, 决定 B 全局采用还是只用于两个分组回归。**r2 结论 (2026-11-19, `rounds/r2/compare_r1_r2.csv`)**: 7 个分歧类 / 分歧命中类因子在 B 下全部仍在 §8.1 容忍范围内, 其中 5 个 IC 提高、2 个基本持平 (放量分歧命中 −0.0005、贝叶斯放量分歧命中 −0.0002) (成交笔数离散度 0.0263→0.0294、日 ICIR 0.242→0.283, 由 ⚠️ 转 ✅; 分歧分钟量与波动相关 0.0298→0.0362), 两轮因子值截面秩相关 0.92-0.99; 分位数回归类不受影响 (回归从第 2 分钟起)。按预登记判据 **B 全局采用**, 11 个原文因子全部 ✅。A4 激活率在 B 下仍为 48.7%, 与首分钟口径无关 |
| ② | 稀疏回归有无截距 | A: 无截距 (原文公式) / B: 有截距 (与 p11 分组回归一致) | **A** | 无截距时 β 同时承担水平与斜率, 市场收益近零的分钟残差偏正, 更易被选为分歧分钟 | 📖 p14 公式 β∈R 为单个系数。**construct 探针 (2026-11-18, 2026 上半年 6 天)**: A 分歧/收敛分钟中位 36.5/3.5、放量后激活率 48.8%; B 40.0/0.0、49.6% —— B 更偏离原文 (反推约 28/12、38.7%), 截距不是锚点 A4 偏高的原因, 维持 A。待 align 查: 原文是否按信息准则在 ≤40 内自选个数 / 激活率是否为各股平均 |
| ③ | 分位数回归中的收益率 | A: 有符号 r / B: 绝对值 \|r\| | **A** | 有符号时放量与涨跌方向线性相关, 绝对值时与幅度相关 | 📖 p7 写 r_{i,d,t}; 路演"同分钟收益率" |
| ④ | 有效分钟条件 | A: γ_t ≤ 0 (当前未分歧, 含线性) / B: γ_t < 0 (只从收敛分钟出发) | **A** | B 每天只剩个位数有效分钟, 与原文"每日约 34 个有效放量事件"矛盾 | 📖 p17 公式与 p20 文字"当前尚未分歧" 均指 ≤0; p20 公式里的 "<0" 判为笔误 |
| ⑤ | p17 文字"前 5 分钟均不为分歧时刻" vs 公式 "当前不分歧且未来 5 分钟有效" | 按公式 | **公式** | — | 📖 p17 公式 + p20 文字一致 |
| ⑥ | 尾盘集合竞价 14:57-15:00 的零成交分钟 (深市全期 / 沪市 2018-08-20 起) | A: 保留 (T=240) / B: 剔除 | **A** | 收盘哑变量覆盖; 零成交分钟 VWAP 缺失, 不进均价 | 📖 p14 T=240 |
| ⑦ | 分位数交叉致 H、L 同时成立 | 剔除该分钟 / 按"是 / 否"二分 (放量因子里算 H, 缩量因子里算 L) | **二分** | 极少见; 二分时对照组 = ¬H / ¬L, 与 N+L / N+H 在无交叉时完全相同 | 📖 p20「所有不满足 ε80>0 的分钟」(自查 2026-11-18 由「剔除」改) |
| ⑬ | 稀疏回归起点与局部最优 | A: 单起点剪接 (abess 风格) / B: 多起点剪接 + 整组重选 | **B** | 2026-03-16 抽 200 只实测: A 有 22 只劣于「50 个随机起点的整组重选」的最好结果; B 0 只劣于、46 只更优。目标函数就是原文 p14 那个, B 只是解得更接近最优 | [实现选择] construct 2026-11-18 |
| ⑭ | 分位数回归求解器 | 精确线性规划 (逐股, 约 3.5 ms/个) / 批量内点法 (全市场一批) | **批量内点法 + 顶点还原, 未收敛者用精确 LP 兜底** | 200 只对拍: 目标函数与精确 LP 相对差 ≤ 3e-12; 分位数回归最优解常不唯一, 残差逐点可以不同, 但 ε80>0 判定一致率 99.97% / ε20 99.5% | [实现选择] |
| ⑫ | 分位数回归的首分钟 (无上一分钟成交量) | A: 不入样本 (239 根) / B: 用 0 填 / C: 用昨日最后一分钟 | **A** | 只差 1 根; 路演说"样本量为当天 240 个分钟" | [假设]; 首分钟残差缺失 → 不参与 H/L 判定 |
| ⑧ | 先验与噪声里的市场均值 | A: 平滑后的 m (+0.5/+1) / B: 无平滑合并概率 p̄ | **A** | 全市场合计分母上万, 两者差 < 1e-4 | 📖 p21 用 m; p24 用 p̄ (方差分解的诊断口径) |
| ⑨ | 剪接交换的交换规模 | 单变量交换 (系列十 p8 描述) / k = 1…5 (abess 默认) | **k = 1…5** | 只影响收敛路径; 本问题结构下二者都收敛到"剔除残差最大的 s 个分钟"的局部最优 | 📖 机器学习系列十 p7-8 + abess 默认; 构建时用开源 abess 抽样对拍 |
| ⑩ | 日内相关系数类型 | Pearson / Spearman (秩相关) | **Pearson** (主口径); Spearman 作对照, 同轮回测 | 影响 vr_quantile_resid_corr / vr_q80_ret_corr / sr_dispersion_volume_absret_corr 三个因子 | 原文"相关系数"未指定。诊断证据: 原文图 4「分位数相关系数」三条线只有秩相关吻合 (0.906/0.766/0.557 vs 0.89/0.75/0.54)。因子证据 (r1, 2026-11-19): 线性版三个全部达标 (0.0562 / 0.0138 / 0.0298 vs 原文 0.048 / 0.013 / 0.028); 秩版 vr_q80_ret_corr **逐年方向反**、分歧量价相关超界 48%, 两种口径的 vr_q80_ret_corr 因子值截面相关仅 −0.05。**用户 2026-11-18 裁定秩相关为主; 2026-11-19 依因子证据改裁: 三个都改线性相关为主口径, 秩相关保留对照**; 图 4 视为原文另用秩相关画的诊断图 |
| ⑪ | 正交化因子 (*_orth) | 复现 / 不复现 | **不复现** | 需要兴业 70 个底层高频因子库, 本地没有 | 📖 p24-26 |

### 4.5 代码方向声明

因子值一律按 §4.1 原始定义输出 (**不取负号**), 方向只在回测层用 `direction` 声明。原文表格是"方向调整为正向"之后的数值 (📖 路演), 所以负向因子的原文 IC 与我方原始 IC **符号相反**, 对账时比较 `|IC|`。

| 因子 | 原文方向 | 回测 `direction` | 我方原始 IC 预期符号 |
|---|---|---|---|
| vr_quantile_resid_corr | 正 📖 p9 | `high` | + |
| vr_q80_ret_corr | 负 📖 p9 | `low` | − |
| lr_score_mor | 负 📖 p12 | `low` | − |
| lr_beta2_aft_minus_mor | 正 📖 p13 | `high` | + |
| sr_dispersion_stdnumtrades | 负 📖 p15 | `low` | − |
| sr_dispersion_mean_vwap | 负 📖 p15 | `low` | − |
| sr_dispersion_volume_absret_corr | 负 📖 p15 | `low` | − |
| highVol_onset | 正 📖 p18 | `high` | + |
| lowVol_onset | 负 📖 p18 | `low` | − |
| bayesHighVol_onset | 正 📖 p22 | `high` | + |
| bayesLowVol_onset | 负 [假设, 镜像 lowVol_onset] | `low` | − |

其余: 平滑用 `mean(axis=0)` (按股票列), 不涉及排序方向。

---

## 5 数据合约

### 5.1 Dependency 声明

因子层每个类只有 1 个依赖 (自己的日频原始值 matrix):

| field (= matrix 名) | 对应因子 | window | 频率 | PIT | 缺失处理 |
|---|---|---:|---|---|---|
| `xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr` | XYHF10_VR_QUANTILE_RESID_CORR | 10 | 1d | ann==biz | 窗口内有效天 ≥ 5 才输出 |
| `xyhf10_cn_eq_stock_anomaly_1d_vr_q80_ret_corr` | XYHF10_VR_Q80_RET_CORR | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_lr_score_mor` | XYHF10_LR_SCORE_MOR | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_lr_beta2_aft_minus_mor` | XYHF10_LR_BETA2_AFT_MINUS_MOR | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_stdnumtrades` | XYHF10_SR_DISPERSION_STDNUMTRADES | 10 | 1d | 同上 | 同上; 2021-06-25 前整列缺失 (§5.3 ★) |
| `xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_mean_vwap` | XYHF10_SR_DISPERSION_MEAN_VWAP | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_volume_absret_corr` | XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_highvol_onset` | XYHF10_HIGHVOL_ONSET | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_lowvol_onset` | XYHF10_LOWVOL_ONSET | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_bayes_highvol_onset` | XYHF10_BAYES_HIGHVOL_ONSET | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_bayes_lowvol_onset` | XYHF10_BAYES_LOWVOL_ONSET | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr_spearman` | XYHF10_VR_QUANTILE_RESID_CORR_SPEARMAN (对照) | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_vr_q80_ret_corr_spearman` | XYHF10_VR_Q80_RET_CORR_SPEARMAN (对照) | 10 | 1d | 同上 | 同上 |
| `xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_volume_absret_corr_spearman` | XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN (对照) | 10 | 1d | 同上 | 同上 |

**matrix 层上游** (只在 BaseMatrix 类的 build 内读, 因子层不碰):

| 上游 | 字段 | 说明 |
|---|---|---|
| raw `.data/raw/ricequant/cn_cs_quote_1m/{year}.parquet` | `secu_code, datetime, open, close, volume, total_turnover, num_trades` | 1 分钟 bar, 不复权, 240 根/日 (集合竞价并入首尾 bar); 按年分区, 年内按交易日成块 |
| matrix `ricequant_cn_eq_stock_quote_1d_prev_close` | 前收盘价 (交易所除权后) | 首分钟收益 B 口径的分母 (v3 起); 缺失的股票该日 B 口径首分钟缺失, 不参与市场首分钟均值 |

不复权对日内统计无影响 (同一天内复权因子为常数, 收益率、相对成交量、VWAP 比值均不变)。

**回测层字段** (不进 `calc`, 由 `run_score_backtest` 使用):
`ricequant_cn_eq_stock_quote_1d_close` / `ricequant_cn_eq_stock_quote_1d_adj_factor` / `ricequant_cn_eq_index_quote_1d_close` (000985.XSHG 中证全指) /
`ricequant_cn_eq_stock_universe_1d_all_market_member` / `ricequant_cn_cs_st` / `ricequant_cn_eq_stock_quote_1d_suspended` /
`ricequant_cn_eq_stock_quote_1d_limit_up` / `ricequant_cn_eq_stock_quote_1d_limit_down` / `ricequant_cn_cs_basicinfo_listed_date` /
Barra CNE5 十维 `mkt_cn_eq_stock_barra_cne5_1d_{beta, momentum, size, earnings_yield, residual_volatility, growth, book_to_price, leverage, liquidity, non_linear_size}`。

### 5.2 Mask 声明

无。ST / 停牌 / 涨跌停 / 不在市的剔除全部在回测层做 (📖 p5, 见 §7.2), 因子计算阶段全市场照算 —— 市场分钟收益和贝叶斯先验都需要完整截面。

### 5.3 数据源切换对照

| 项 | 原文 | 本地 | 语义差异 | 影响 |
|---|---|---|---|---|
| 分钟行情 | Wind + 天软 | 米筐 1 分钟 raw `cn_cs_quote_1m` | 2010-2025 为历史分钟包转译 ("准米筐口径"), 2026 为真米筐 | 转译段与真米筐逐分钟成交量完全相等仅 57%-68%, 但**同一分钟口径** (错位 ±1 分钟后相关骤降到 0.35-0.41), 逐分钟相关中位 0.994-0.999, 日合计 100% 一致 —— 差异是边界成交归属 (2026-11-18 实测, 2021-08-16 / 2023-03-15 / 2025-06-18 各 60 只) |
| 成交笔数 | 天软分钟 | 米筐 `num_trades` | 米筐官方只从 2021-06-25 起提供; 本地转译段 (2010-2025) 该列为 0 | ★ 见下 |
| 市场收益 | "全市场股票等权" | 当日分钟线齐全 (240 根且有成交) 的全部 A 股 | 原文未说明是否含 ST / 停牌 | 等权约 5000 只, 个别股票影响 < 1e-5 |
| 回测引擎 | 兴业自有 (两分组因子值加权多空) | 平台十分组等权 + 千 1.5 | 多空收益不可比 | 用户 2026-11-18 裁定: 对账只看 Rank IC (§7) |

★ **成交笔数数据边界 (用户 2026-11-18 裁定)**: 选"补拉 2021-06 起"。用米筐 `get_price(fields=['num_trades'])` 只拉成交笔数一列
(2021-06-25 ~ 2025-12-31), 原地回填进现有年分区 (`agent/skills/data/ricequant/scripts/backfill_num_trades_cs_quote_1m.py`, 其余列逐字节不动);
回填用的米筐真分钟线与本地转译分钟线同口径 (见上行实测)。
因此 `XYHF10_SR_DISPERSION_STDNUMTRADES` 的复现起点是 **2021-06-25** (平滑满窗后约 2021-07-08), 比原文晚近 4 年; 其余 10 个因子不受影响。
与原文的 IC 对账只能在 2021-07 ~ 2026-09 子窗口上做, 原文表 7-8 是 2017-2026 全期数值, **不是同窗口对账**, 只判方向与量级。

### 5.4 字段语义验证记录

| 对象 | 验证 | 结论 |
|---|---|---|
| raw `num_trades` 转译段 | 2017 / 2021 / 2022 / 2024 / 2025 年文件 `num_trades>0` 占比 6.5% / 4.4% / 2.6% / 0.7% / 0.8% (只来自个别回补股票日); 2026 年 97.9% | ✅ 确认转译段为 0, 需回填 (2026-11-18 实测) |
| 米筐只拉 `num_trades` | `get_price(..., frequency='1m', fields=['num_trades'])` 2023-03-15 前 200 只 → 48,000 行单列, 值合理 (000001.SZ 09:31 3100 笔) | ✅ 可单列拉取 |
| 转译 vs 真米筐 bar 对齐 | 见 §5.3 第 1 行 | ✅ 同分钟口径 |
| 1m raw 覆盖 | 2017-01-03 起; 本地截至 2026-07-07 (补拉至 2026-11-17 进行中) | 见 §5.5 |

### 5.5 数据缺口表

| 缺口 | 处理 | 状态 |
|---|---|---|
| 11 个日频原始值 matrix `xyhf10_cn_eq_stock_anomaly_1d_*` | **本项目新建**。BaseMatrix 类 `matrix/derived/xyhf10_minute_anomaly.py` (owner `XYHF10_MINUTE_ANOMALY`, `matrix_class="factor"`, 上游 raw 1m 按年文件流式装载, 与 `mamba_factorvae.py` 同模式), `-m quant_core.matrix build` 落盘 + 自动生成 .md。构建区间 2017-01-03 起 (留足平滑窗口) | construct 阶段 |
| `num_trades` 2021-06-25 ~ 2025-12-31 | 米筐单列补拉 + 原地回填 (§5.3 ★) | 拉取中 (`logs/runs/xyhf10_rq1m_fetch.log`) |
| 1m raw 2026-07-08 ~ 2026-11-17 | `rq_fetcher.py fetch-daily` 按日追加进 2026 年分区 (历史分区不动) | 拉取中 (同上) |
| 回测层日频 matrix 截止 2026-08-17 (收盘价 / 复权 / ST / 停牌 / 涨跌停 / 指数 / Barra), 全市场成员表截止 2026-06-24 | 延伸口径需要先更新到 2026-11-17 (`MatrixUpdater` / `-m quant_core.matrix update`, 上游 raw 可能需先从 NAS 拉) | 待办; **主口径 (截至 2026-09-30) 同样需要**: 成员表至少要更新到 09-30 |
| NAS 上的 1m raw 副本 | 本地补拉 / 回填后 NAS 副本仍是旧版 (成交笔数为 0、止于 07-07) | 待用户决定是否推送 NAS |

---

## 6 因子集声明

单文件 `exploration/factor.py` 含 14 个 Factor 类 (11 个原文因子 + 3 个相关系数口径对照), 共享 author / market, 各自 1 个依赖 + 同一 10 日均值 calc。

| 类名 | factor_code | factor_name | category | frequency | origin | 原文名 |
|---|---|---|---|---|---|---|
| `Factor` (主) | `XYHF10_BAYES_HIGHVOL_ONSET` | 贝叶斯放量分歧命中 | liquidity | D | research_replication | bayesHighVol_onset |
| `VrQuantileResidCorr` | `XYHF10_VR_QUANTILE_RESID_CORR` | 上下分位残差相关 | liquidity | D | research_replication | vr_quantile_resid_corr |
| `VrQ80RetCorr` | `XYHF10_VR_Q80_RET_CORR` | 异常放量与收益相关 | liquidity | D | research_replication | vr_q80_ret_corr |
| `LrScoreMor` | `XYHF10_LR_SCORE_MOR` | 早盘相对市场偏离拟合优度 | other | D | research_replication | lr_score_mor |
| `LrBeta2AftMinusMor` | `XYHF10_LR_BETA2_AFT_MINUS_MOR` | 午后减早盘非线性响应 | other | D | research_replication | lr_beta2_aft_minus_mor |
| `SrDispersionStdNumTrades` | `XYHF10_SR_DISPERSION_STDNUMTRADES` | 分歧分钟成交笔数离散度 | liquidity | D | research_replication | sr_dispersion_stdnumtrades |
| `SrDispersionMeanVwap` | `XYHF10_SR_DISPERSION_MEAN_VWAP` | 分歧分钟相对均价 | other | D | research_replication | sr_dispersion_mean_vwap |
| `SrDispersionVolumeAbsretCorr` | `XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR` | 分歧分钟量与波动相关 | liquidity | D | research_replication | sr_dispersion_volume_absret_corr |
| `HighVolOnset` | `XYHF10_HIGHVOL_ONSET` | 放量分歧命中 | liquidity | D | research_replication | highVol_onset |
| `LowVolOnset` | `XYHF10_LOWVOL_ONSET` | 缩量分歧命中 | liquidity | D | research_replication | lowVol_onset |
| `BayesLowVolOnset` | `XYHF10_BAYES_LOWVOL_ONSET` | 贝叶斯缩量分歧命中 | liquidity | D | research_replication | bayesLowVol_onset |
| `VrQuantileResidCorrSpearman` | `XYHF10_VR_QUANTILE_RESID_CORR_SPEARMAN` | 上下分位残差相关 (秩相关对照) | liquidity | D | research_replication | §4.4⑩ 对照 |
| `VrQ80RetCorrSpearman` | `XYHF10_VR_Q80_RET_CORR_SPEARMAN` | 异常放量与收益相关 (秩相关对照) | liquidity | D | research_replication | §4.4⑩ 对照 |
| `SrDispersionVolumeAbsretCorrSpearman` | `XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN` | 分歧分钟量与波动相关 (秩相关对照) | liquidity | D | research_replication | §4.4⑩ 对照 |

主类选 `bayesHighVol_onset`: 原文标题与结论落点是"分歧命中时刻因子" (📖 p1/p26), 贝叶斯放量版是其最终形态。
上游 matrix 由 §5.5 的 BaseMatrix 类产出, 不是 `matrix_derived` 因子, 故本节无 matrix_derived 子段。

---

## 7 Backtest参数表

**用户 2026-11-18 裁定: 平台口径, 对账看 IC。** 原文的"两分组按因子值加权多空"平台不支持, 原文看起来也未扣费;
本复现用平台十分组等权 + 单边千 1.5 (P13), 与原文的硬对账只看 Rank IC 均值 / ICIR (不受费率和分组方式影响), 多空收益只作参考。

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 |
|---|---:|---|---|---|
| `start` | `2017-08-29` | 必填 | 📖 p5 | score 起点; matrix 从 2017-01-03 起建, 平滑窗口已满 |
| `end` | `2026-11-17` | 必填 | 用户裁定补拉到最新 | score 终点 (延伸口径); 主口径回测截至 2026-09-30 |
| `universe` | `all_market` | 非默认 | 📖 p5 全市场 | score 阶段全市场计算 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [默认] | 日期/标的对齐 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [默认] | score 阶段复权 (因子本身是日内比值, 不受复权影响) |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

两套窗口各跑一遍: **主口径** `2017-08-29 ~ 2026-09-30` (与原文同窗口, 用于对账) / **延伸口径** `2017-08-29 ~ 2026-11-17`。
`XYHF10_SR_DISPERSION_STDNUMTRADES` 两套的起点都改为 `2021-07-09` (§5.3 ★)。

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 |
|---|---:|---:|---|---|---|
| `rebalance_mode` | `fixed_interval` | `month_end` | 必填 | 📖 p5/p10「日度组合测试」 | 每个交易日出信号 |
| `rebalance_period` | `1` | — | 必填 | 📖 同上 | 日频调仓, 收益评价 1 日 |
| `entry_lag` | `1` | `1` | 建议显式 | 📖 p5 T+1 收盘成交 / P13 | T 日信号 T+1 收盘建仓 |
| `n_groups` | `10` | `10` | 建议显式 | [平台口径] 用户裁定 | 原文是两分组, 不可比 |
| `direction` | `high` | `high` | **必填** | 📖 §4.5 | 正向因子批次; 负向因子批次用 CLI `--direction low`, 见 §7.2.3 |
| `universe` | `all_market` | `None` | 必填 | 📖 p5 | 全市场 |
| `benchmark` | `000985.XSHG` | 偏股混合基金指数 | 必填 | **用户 2026-11-18 裁定** (原 [假设] 万得全A 881001: 人工导出源本地只到 09-14, 覆盖不了主口径截止 09-30) | 中证全指, 全市场宽基; 只影响超额收益, 不影响 IC |
| `benchmark_field` | `ricequant_cn_eq_index_quote_1d_close` | `None` | 必填 | 同上 | 米筐指数收盘 |
| `start` | `2017-08-29` | `None` | 必填 | 📖 p5 | 成交笔数因子用 CLI `--start 2021-07-09`, 见 §7.2.3 |
| `end` | `2026-09-30` | `None` | 必填 | 📖 p5 (主口径, 与原文同窗口) | 延伸口径 (至 2026-11-17) 另开轮次, 见 §7.2.3 |
| `winsorize_sigma` | `None` | `3.0` | 必填 | §7.2.1 | 显式 no-op |
| `standardize` | `none` | `rank_pct` | 必填 | §7.2.1 | 显式 no-op |
| `neutralize_industry` | `false` | `false` | 建议显式 | 📖 原文未中性化 (正交化另做, 不复现) | — |
| `exclude_st` | `true` | — | 必填 | 📖 p5「特殊处理」 | 剔 ST |
| `exclude_suspended` | `true` | — | 必填 | 📖 p5「不在市」 | 剔停牌 |
| `exclude_untradeable` | `true` | — | 必填 | 📖 p5「不在市」 | 剔不在市 (`tradeable_field` 默认 = 全市场成员表, **不含涨跌停**, construct 2026-11-18 核实) |
| `constraints` | `{"price_limit": {"mode": "matrix", "limit_up_field": "ricequant_cn_eq_stock_quote_1d_limit_up", "limit_down_field": "ricequant_cn_eq_stock_quote_1d_limit_down"}, "suspension": {"mode": "matrix", "field": "ricequant_cn_eq_stock_quote_1d_suspended"}}` | `None` (全关) | **必填** | 📖 p5「剔除…涨跌停」 | 调仓日涨停买不进、跌停卖不出、停牌不成交 (米筐涨跌停价 matrix); 成交量上限关、滑点 0 (原文未提) [假设] |
| `min_listing_days` | `None` | `365` | **必填** | 📖 p5 未要求剔次新 | 不剔次新 (平滑 min_periods=5 已挡掉上市不足 5 天的) |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | — | 建议显式 | [默认] | 收益口径 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | — | 建议显式 | [默认] | 复权 |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | [假设] 日频调仓 9 年 × 11 因子, RQAlpha 不可行 | 与本地其他高频因子同引擎; 引擎层公司行为默认见经验 `lightbacktest-vs-rqalpha-caliber` |
| `use_flat_rate_cost` | `true` | `true` | 建议显式 | P13 | 单边千 1.5 含印花税 |
| `barra_fields` | mkt_cn_eq_stock_barra_cne5_1d_beta, mkt_cn_eq_stock_barra_cne5_1d_momentum, mkt_cn_eq_stock_barra_cne5_1d_size, mkt_cn_eq_stock_barra_cne5_1d_earnings_yield, mkt_cn_eq_stock_barra_cne5_1d_residual_volatility, mkt_cn_eq_stock_barra_cne5_1d_growth, mkt_cn_eq_stock_barra_cne5_1d_book_to_price, mkt_cn_eq_stock_barra_cne5_1d_leverage, mkt_cn_eq_stock_barra_cne5_1d_liquidity, mkt_cn_eq_stock_barra_cne5_1d_non_linear_size | `None` | **必填** | §7.2.2 | 风格归因 (Barra 数据只到 2026-08-17, 之后的日期不参与归因) |

### 7.2.3 运行矩阵 (单次运行只能有一个方向 / 起点, 按批次跑)

score 一次算全 14 个因子 (`start=2017-08-29`, `end=2026-11-17`); 回测按下表分批, 批内参数与 §7.2 表相同, 仅列出的 CLI 覆盖不同:

| 批次 | 因子 (factor_code 去掉 `XYHF10_` 前缀) | CLI 覆盖 | 依据 |
|---|---|---|---|
| P 正向 | BAYES_HIGHVOL_ONSET, VR_QUANTILE_RESID_CORR, VR_QUANTILE_RESID_CORR_SPEARMAN, LR_BETA2_AFT_MINUS_MOR, HIGHVOL_ONSET | 无 (`direction=high`) | §4.5 |
| N 负向 | VR_Q80_RET_CORR, VR_Q80_RET_CORR_SPEARMAN, LR_SCORE_MOR, SR_DISPERSION_MEAN_VWAP, SR_DISPERSION_VOLUME_ABSRET_CORR, SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN, LOWVOL_ONSET, BAYES_LOWVOL_ONSET | `--direction low` | §4.5 |
| T 成交笔数 | SR_DISPERSION_STDNUMTRADES | `--direction low --start 2021-07-09` | §4.5 / §5.3 ★ |
| 延伸 | 全部 14 个, 同上三批 | 另开轮次 (`init_round.py --from-round r1`), `--end 2026-11-17` | 用户裁定补拉到最新; 原文窗口之后约 1.5 个月, 只作样本外观察 |
| 20 日调仓对照 | 全部 14 个, 同上三批 (方向 / 起点覆盖不变) | 另开轮次 r3 (`init_round.py --from-round r2`, 因子值硬链接复用 r2), `--rebalance-period 20` (`fixed_interval`; `fuzzy_rebalance_start=true` 默认, 即 20 个调仓起点各跑一遍取平均), 其余同 §7.2 (T+1 收盘、单边千 1.5) | **用户 2026-11-19 要求补跑**; 原文为日频 (📖「日度组合测试」, 路演「日换手、因子值加权」), 本对照只看低频持有下是否仍有效, IC 评价期随之变为 20 日收益, **不对账原文、不替代主口径** |
| 股票池对照 | 仅 SR_DISPERSION_STDNUMTRADES (`--direction low`) | 另开轮次 r4-r7 (因子值硬链接复用 r2): 300 域 = 聚源沪深300成分 (`--target-universe-file`, 基准 000300.XSHG) / 1800 域 = 聚源中证800 ∪ 中证1000 成分 (无官方 1800 指数; 基准沿用 000985.XSHG); 各跑日频与 `--rebalance-period 20`; 窗口 `--start 2021-07-09 --end 2026-07-08` (聚源中证800 / 中证1000 成分表止于 2026-07-08, 沪深300 止于 08-17; 两域统一截到 07-08, 不外推成分) | **用户 2026-11-19 要求**; 只看该因子在大中盘域的多头绝对净值, 不对账原文 |
| L2 扩展 (§10.4) · 初步 | 10 个 `XYHF10_L2_*`, `--direction high` | r8 = 日频, r9 = `--rebalance-period 20` (因子值硬链接 r8); 窗口 `--start 2021-08-05 --end 2025-11-12` —— 第一层分钟流量表 2026-11-19 19:00 只连续建到 2025-11-12, 先跑通全流程; 第一层建完后 matrix 按行追加 (`update --since 2025-11-13`), 以 §10.4 全窗口 (至 2026-10-22) 重跑定论, **结论以全窗口为准** | 2026-11-19 主 agent 安排 (等待第一层期间利用空闲机器); 预登记定义与判据不变 |
| 合成对照 (§10.5) | 14 个 `XYHF10_CMP_*` (含 2026-11-19 追加的权重对照 `CMP_ALL_PAPER_REWEIGHT`) + 基线单因子 BAYES_HIGHVOL_ONSET / VR_QUANTILE_RESID_CORR, 全部 `--direction high` (合成值已含方向号; 两个基线本就是正向) | r10 = 日频, r11 = `--rebalance-period 20` (因子值硬链接 r10); 窗口同 L2 行 (初步截至 2025-11-12, 全窗口至 2026-10-22); `run_factor` 须把 21 个成员因子一并算 (同一次 run 内先算成员) | **用户 2026-11-19 要求**, 非预登记 |
| L2 / 合成 · 股票池对照 | L2 三个 (DISP_FASTCANCEL_SHARE / CANCEL_QUANTILE_RESID_CORR / NEWORDER_QUANTILE_RESID_CORR, 因子值硬链接 r8) + 合成七个 (CMP_ALL_PAPER / CMP_ALL_PAPER_REWEIGHT / CMP_ALL_PAPER_L2 / CMP_SR_PAPER / CMP_SR_DISP_FASTCANCEL_SHARE / CMP_VR_CANCEL_QRC + 单因子 VR_QUANTILE_RESID_CORR, 硬链接 r10), 全部 `--direction high` | r12 / r13 = 300 域 日频 / 20 日 (基准 000300.XSHG), r14 / r15 = 1800 域 日频 / 20 日 (基准 000985.XSHG); 域文件同「股票池对照」行; 窗口 `--start 2021-08-05 --end 2026-07-08` (成分表止日, 不外推); `--no-charts` | 2026-11-19 主 agent 安排 (此前答应用户「大中盘里是否还有效」同标准检验); 不对账原文 |
| 风格归因 | 仅 SR_DISPERSION_STDNUMTRADES, 全市场最优十分之一组 (等权, 日频) | 米筐风险模型十维风格暴露 (滞后一日) × 米筐风格因子日收益; 窗口 2021-07-09 ~ 2026-07-02 (暴露数据止日) | **用户 2026-11-19 要求**; mkt 源 Barra CNE5 无因子收益 (已弃用), 暴露与收益须同一模型 |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 处理 | 阶段 | 说明 |
|---|---|---|
| winsorize | **不做** | IC 与分组都是秩口径; 原文未提极值处理 |
| 标准化 | **不做** | 同上 |
| 行业 / 市值中性 | **不做** | 原文基础因子未中性化; 正交化版本不复现 (§4.4⑪) |
| ST / 停牌 / 涨跌停剔除 | backtest 层 | 因子计算阶段全市场照算 (§5.2) |

### 7.2.2 风格归因声明 (Barra CNE5)

| 项 | 取值 |
|---|---|
| 暴露矩阵 | `mkt_cn_eq_stock_barra_cne5_1d_{beta, momentum, size, earnings_yield, residual_volatility, growth, book_to_price, leverage, liquidity, non_linear_size}` |
| 行业 | 不进回归 (类别码) |
| 对齐 | 同日 |
| 为什么必做 | `sr_dispersion_stdnumtrades` / onset 类涉及成交笔数与放量, 与流动性 / 市值同源; 需先排除"只是流动性代理"的解释 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算 | 依据 |
|---|---|---|
| 日度组合测试, T+1 日收盘价成交 | `rebalance_mode=fixed_interval, rebalance_period=1, entry_lag=1` | 📖 p5 |
| 多空 = 两分组按因子值加权 | 不换算; 平台十分组等权, 多空收益只作参考 | 用户 2026-11-18 裁定 |

### 7.4 runtime / artifact inputs

| 参数 | 值 |
|---|---|
| `training_mode` | `none` |
| `runtime_env` | `local` |
| `artifact_inputs` | 无 |
| `required_env` | 无 |
| `notes` | 逐日横截面统计 + 逐股逐日回归, 无跨期训练, 无 checkpoint |

---

## 8 Backtest预期

### 8.1 终态预期 (主口径窗口; 负向因子的原文 IC 已按 §4.5 取绝对值比较)

原文数值 (📖 表 3/4/5/6/7/8/10/11/13/14):

| 因子 | 原文 IC | 原文 ICIR | 原文多空年化 | 原文多空夏普 | 原文多头年化 | 原文多头换手 |
|---|---:|---:|---:|---:|---:|---:|
| vr_quantile_resid_corr | 0.048 | 0.591 | 34.60% | 4.16 | 14.89% | 14.62% |
| vr_q80_ret_corr | 0.013 | 0.418 | 7.49% | 2.41 | 7.07% | 22.10% |
| lr_score_mor | 0.014 | 0.360 | 12.17% | 3.46 | 10.17% | 19.58% |
| lr_beta2_aft_minus_mor | 0.015 | 0.399 | 11.31% | 2.67 | 7.65% | 22.32% |
| sr_dispersion_stdnumtrades | 0.027 | 0.471 | 29.31% | 5.40 | 15.83% | 13.52% |
| sr_dispersion_mean_vwap | 0.029 | 0.394 | 16.26% | 2.18 | 10.97% | 20.86% |
| sr_dispersion_volume_absret_corr | 0.028 | 0.362 | 18.12% | 2.67 | 12.63% | 16.65% |
| highVol_onset | 0.027 | 0.410 | 19.33% | 3.065 | 8.73% | 18.52% |
| lowVol_onset | 0.028 | 0.426 | 20.17% | 3.141 | 8.93% | 18.02% |
| bayesHighVol_onset | 0.039 | 0.510 | 32.22% | 4.189 | 11.82% | 13.04% |
| bayesLowVol_onset | 0.008 | 0.209 | 3.88% | 0.916 | 3.90% | 21.18% |

**口径说明**: 原文 ICIR = 日 IC 均值 ÷ 日 IC 标准差, **未年化** (表 3: 0.048 / 0.081 = 0.59); T 统计量 = ICIR × √天数 (27.779 / 0.591 ≈ 47 → 约 2,200 个交易日, 与 2017-08-29 ~ 2026-09-30 吻合)。平台产出的 ICIR 若为年化口径, 对账前先换算。

**判定口径** (硬对账只用 IC, 用户裁定):

| 等级 | 条件 |
|---|---|
| ✅ 复现成立 | 原始 IC 符号与 §4.5 预期一致, 且 `\|IC\|` 与原文差 ≤ max(0.01, 原文 × 30%), ICIR 差 ≤ 0.2 [假设] |
| ⚠️ 方向成立量级偏离 | 符号一致, 量级超出上条 → 走 align `--mode full` 归因 (优先查数据源差异与 §4.4 待消融项) |
| ❌ 不成立 | 符号相反或 `\|IC\|` < 0.005 → 停, 不擅自改公式 |

- `sr_dispersion_stdnumtrades`: 只能在 2021-07 ~ 2026-09 子窗口对账, 只判方向与量级 (§5.3 ★)。
- 多空 / 多头收益: 平台十分组等权 + 千 1.5, 原文两分组因子值加权 + 疑似零费率; 日换手 13-22% 的因子扣费后年化会比原文低约 10 个百分点, **不作判据**。
- 排序关系参考: 原文 IC 最高的是 vr_quantile_resid_corr (0.048) 与 bayesHighVol_onset (0.039); 贝叶斯版放量优于基础版 (0.039 vs 0.027), 缩量贝叶斯版明显变差 (0.008 vs 0.028) —— 这两条是原文 §4(五) 的核心结论, 复现时同样要看是否重现。

### 8.2 中间验证锚点

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| **A1** 原始成交量与 q=0.2 残差的日内相关, 截面均值 | ≈ 0.89 | 📖 p8 图 4 (low 线) | 诊断脚本, 窗口 2025-01 ~ 2025-05 | 判据 [假设]: 时序均值 ∈ [0.80, 0.95] — **实测 (97 天): 秩相关 0.904 ✅ / Pearson 0.957 (略超)** |
| **A2** 原始成交量与 q=0.8 残差的日内相关, 截面均值 | ≈ 0.54 | 📖 p8 图 4 (high 线) | 同上 | 判据 [假设]: ∈ [0.40, 0.68], 且 A1 > A2 — **实测 (97 天): 秩相关 0.548 ✅ / Pearson 0.641** |
| **A2b** 同上, q=0.5 (中位数回归, 只作诊断, 不进因子) | ≈ 0.75 (读图) | 📖 p8 图 4 (mid 线) | 同上 | 判据 [假设]: 落在 A1 与 A2 之间 — **实测 (97 天): 秩相关 0.761 / Pearson 0.866**。结论: 图 4 是秩相关 (三条线与原文差 ≤ 0.02), 原文标题「分位数相关系数」即秩相关; 牵连 §4.4⑩ (待用户裁定) |
| **A3** 每只股票每日有效放量事件数 (n_H) 中位数 | ≈ 34 | 📖 p19 / p24 表 15 | 诊断脚本, 窗口 2026-01-01 ~ 2026-06-30 | 判据 [假设]: ∈ [25, 45] — **实测 33 (116 天, 与原文天数一致)** ✅ |
| **A4** 放量后 5 分钟分歧激活概率 (全市场合并) | 38.7% | 📖 p19 | 同上 | 判据 [假设]: ∈ [30%, 48%] — **实测 48.7%** ❌ 偏高; 截距口径已排除 (§4.4②), 待 align |
| **A5** 有效缩量事件数 (n_L) 中位数 | 42 | 📖 p24 表 15 | 同上 | 判据 [假设]: ∈ [32, 52], 且 > A3 — **实测 40** ✅ |
| **A6** 放量事件率的真实异质性占比中位数 | 47.34% | 📖 p24 表 15 | 同上 | 判据 [假设]: ∈ [35%, 60%] — **实测 40.1%** ✅ (偏低) |
| **A7** 缩量事件率的真实异质性占比中位数 | 61.53% | 📖 p24 表 15 | 同上 | 判据 [假设]: ∈ [50%, 75%], 且逐日缩量占比 > 放量占比的天数占比 ≥ 90% (原文"2026 年上半年每一个交易日都更高") — **实测 57.6%, 116 天中 100% 缩量 > 放量** ✅ |
| **A8** 每只股票每日分歧分钟 (γ>0) 数 | — (原文未给) | 诊断记录 | 诊断脚本, 全期 | 应在 (0, 40]; 中位数接近 40 说明 γ 几乎全正, 需复查截距口径 (§4.4②) — **实测中位 38 / 收敛分钟中位 2 (2017-2020+2026, 448 万股票-日)** ⚠️ 已触发复查, 截距已排除; 按原文激活率反推原文约 28 分歧 / 12 收敛 |
| **A9** 稀疏回归目标函数 vs 50 个随机起点整组重选的最好结果 | — | 实现正确性 | construct 自检 `tests/xyhf10_solver_check.py`, 抽样 200 个股票-日 | 判据: 劣于的比例 ≤ 1% — **2026-03-16 实测 0/200 劣于, 46/200 更优** ✅。(原计划对拍开源 abess, 本地未装; abess 是单起点局部搜索, 已由 ⑬ 的单起点对照覆盖) |
| **A10** 批量分位数回归目标函数 vs 精确线性规划 (scipy HiGHS) | — | 实现正确性 | 同上 | 判据: 目标函数相对差 ≤ 1e-9 — **实测 q=0.2 ≤ 2.8e-12 / q=0.8 ≤ 1.6e-12, 收敛 200/200** ✅ (残差逐点不比: 最优解不唯一) |

A1-A8 在 matrix 构建后由 exploration 诊断脚本产出; A9-A10 是 construct 阶段的实现自检。锚点数值对账统一在 align(full) 做。

### 8.3 过优异常线

任何因子主口径 `|IC| > 0.08` 或多空夏普 > 8 → 视为可疑, 先做泄露审计 (尤其 §9 第 3、4 项) 再看结果。

---

## 9 前视偏差清单

- [x] **未来日数据**: 因子层 `Dependency(window=10)` 由 `execute_factor` 切到 T 及之前; calc 不做 `.shift(-N)`
- [x] **当日收益误用**: 因子是 T 日盘后可得的日内统计量, 回测 `entry_lag=1` 于 T+1 收盘建仓 (📖 p5)
- [x] **日内"未来 5 分钟"**: 分歧命中的未来窗口只在 T 日日内, 因子在 T 日收盘后才计算; 末 5 根分钟无完整窗口直接剔除, 不跨到 T+1
- [x] **当日截面先验**: 市场分钟收益 `r_m` 与贝叶斯先验 (m, κ) 只用 T 日当天全市场截面, 不用 T 之后的截面, 也不用未来全样本统计量
- [x] **逐股逐日回归**: 分位数回归、CSAD 回归、稀疏回归都只用当天 240 根 bar 拟合, 不跨日共享参数
- [x] **成员表回填**: 回测股票池按日取全市场成员表, 不用期末成分反推
- [x] **退市/停牌幸存**: `exclude_suspended` / `exclude_untradeable` 在回测层逐日生效
- [x] **补拉数据**: 成交笔数为米筐历史分钟值, 只回填 2021-06-25 起, 不向前插补; 2021-06-25 前因子整列缺失而非填 0
- [x] **对账泄露**: 原文数值只用于对账, 不进入任何计算或参数选择
- [x] **公告日 PIT**: 不适用 —— 全部输入为行情类 (ann_date == biz_date), 无财报 / 公告类字段

---

## 10 迭代扩展: L2 分钟维度 (自研, 用户 2026-11-19 立项)

> 性质: 在复现框架上的**自研扩展** (`origin = self_built`), 不对账原文。用户原话: 「增加一分钟高频的特征维度，使用 L2 提供增量聚合，比如撤单量、挂单量、吃单量」。
> 用户裁定 (2026-11-19): 第一层分钟流量表建 **2021-08 起全窗口**; 四族因子全做 (10 个)。
> **预登记**: 本节定义在看到任何回测结果之前写定; 跑完全部报告, 不按结果挑因子、不按结果改阈值。

### 10.1 数据: 第一层分钟流量表 (研究专用派生统计, 不是 L2 基础表)

- 来源: NAS `al2_store/derived/{trade_pair, cancel_pair}` (AlchemistLevel2 产出, 只读), 逐日流到本地临时文件, 汇总后删除; 之后所有 L2 特征只读第一层 (经验 [[l2-research-two-layer-local-agg]])。
- 落点 (2026-11-20 起, 用户裁定迁入数据管线、只存 NAS): raw 数据集 `cn_eq_stock_l2_minute_flow`, NAS `/volume2/market/derived/cn_eq_stock_l2_minute_flow/<yyyymmdd>.parquet`;
  管线 `data/pipeline/sources/ugreen/l2_minute_flow/` (build / range / update / status / push / pull / prune), 本地 `.data/raw/derived/cn_eq_stock_l2_minute_flow/` 只是临时副本 (用时 pull, 用完 prune)。
  研究期 (2026-11-19) 落点 `.data/tmp/xyhf10_l2min/l2min_<yyyymmdd>.parquet` 的 1270 天已原样改名迁入 (不重算; 单日重建与旧产出逐值一致); `exploration/l2min.py` 改为调用管线的薄壳。
- 区间: **2021-07-23** (上交所逐笔委托首日) ~ 2026-10-22 (上游最新)。
- 一行 = 股票 × 分钟 k。分钟网格与米筐 1m 相同 (k = 0…239, bar 末锚定); 成交的 9:25 开盘集合竞价并入 k = 0, 15:00 收盘集合竞价并入 k = 239; 9:30 前下单 / 撤单记 k = −1 (不进分钟序列)。
- 列 (买 b / 卖 s 两侧各一套):

| 列 | 含义 |
|---|---|
| `taker_{b,s}_vol / _amt / _n` | 主动成交 (吃单) 量 / 额 / 笔数: 连续竞价内成交; 主动方 = 一侧委托缺失时的缺失侧 (沪市即时成交单不进委托流), 两侧都在时委托号较大 (后到) 的一侧 |
| `auction_vol / _amt` | 集合竞价成交 (无主动方) |
| `new_{b,s}_vol / _amt / _n` | 新增委托: 成交配对 ∪ 撤单对里出现过的委托, 按下单时刻归分钟; 深市市价 / 本方最优 (占位价) 委托的金额用首笔成交价 |
| `cxl_{b,s}_vol / _amt / _n` | 撤单: 按撤单时刻归分钟; 金额 = 委托价 × 撤单量 (占位价委托金额记 0) |
| `cxlfast_{b,s}_vol` | 撤单中存活 (撤单时刻 − 下单时刻) < 10 秒的股数 |

- 已知局限 (2026-11-19 单日实测): 新增委托覆盖官方当日委托总数 94.2% (缺挂到收盘既未成交也未撤的委托; 2026-03-16 深市 95.1% / 沪市 92.8%);
  沪市委托量是进簿量 (即时成交部分不在委托流), 两市新增委托 / 撤单率不可直接比; 分钟成交量与 AL2 分钟线逐分钟一致 (k = 239 多含收盘集合竞价, 与米筐同), 与米筐 1m 逐分钟相关 0.998 (边界归属差异)。
- 成本 (实测): 单日读 NAS 2.0-3.1 GB、4-8 分钟; 落盘约 35 MB/天 (约 45 GB 全窗口); 2 进程约 2 天。
- **上游缺时段日 (用户 2026-11-19 裁定: L2 单日值置空)**: 全窗口建完后对账「L2 成交额 (主动 + 集合竞价) ÷ 米筐日线成交额」(正常中位 0.9999),
  6 天明显偏低 —— 2021-08-04 (0.959)、2021-10-25 (0.952, 开盘半小时份额 0.80)、2022-01-06 (0.946)、2025-09-30 (0.709, 约 13:30 后无成交)、
  2025-12-15 (0.810, 早盘缺)、2026-08-26 (0.857, 开盘半小时份额 0.65)。前四个与 lhb_l2_fingerprint E31 的全区间对账一致, 2026-08-26 / 2021-10-25 为本次新发现。
  处理: 这 6 天 10 个 L2 单日原始值全部置空 (matrix 层不产出), 10 日平滑照常按「有效天 ≥ 5」; 不改任何参数与定义; 上游 (AlchemistLevel2) 修复后只需重算这 6 天。

### 10.2 L2 分钟序列与异常时刻

对股票 i、交易日 d、分钟 t (只用 k = 0…239):
```
TB_t = taker_b_vol      主动买入成交量 (吃卖单)
TS_t = taker_s_vol      主动卖出成交量 (吃买单)
NO_t = new_b_vol + new_s_vol         新增委托量
CX_t = cxl_b_vol + cxl_s_vol         撤单量
FX_t = cxlfast_b_vol + cxlfast_s_vol 10 秒内撤单量
X^rel_t = X_t / mean_t X_t            (当日均值为 0 → 该序列当日缺失)
```
异常时刻沿用 §4.1.2 的条件分位数回归, 只把被解释变量换成 X^rel (解释变量 = [r_t, X^rel_{t−1}, 开盘 30 分钟哑变量, 收盘 30 分钟哑变量], t = 2…240):
`ε^{X,q}_t = X^rel_t − Q̂_q(X^rel_t | ·)`; 异常放大 `H^X_t = 1(ε^{X,0.8}_t > 0)`。TB / TS 只做 q = 0.8; NO / CX 做 q = 0.2 与 0.8。
分歧状态 D 与原文放量 H 取自 §4.1.4-§4.1.5 (日级缓存 v3 的逐分钟状态, 首分钟口径随 §4.4① 的采用结论)。
有效分钟 (L1-L4): γ_t ≤ 0、t ≥ 2、t+1…t+5 存在, 且该序列的 ε^{X,0.8}_t 有值 (当日均值为 0 或回归无解则整日无效); L5 的有效分钟同原文 (γ_t ≤ 0、窗口完整、原文成交量回归有值)。
实现: `matrix/derived/xyhf10_l2_anomaly.py` (单日约 6.5 秒); 2026-03-16 单日核对: 四类异常事件数中位 34-35 / 天, L1-L4 与原文主因子单日截面秩相关 0.71-0.82 (共用分歧状态, 故 §10.4 增量检验是判据核心)。

### 10.3 因子定义 (10 个, 均做 §4.1.6 的 10 日平滑)

| # | factor_code | 名称 | 定义 |
|---|---|---|---|
| L1 | `XYHF10_L2_TAKERBUY_ONSET` | 主动买异常后分歧概率 | §4.1.5 贝叶斯六步, 事件组 E = H^{TB}, 对照组 C = ¬H^{TB}; 值 = log p̃_C − log p̃_E |
| L2 | `XYHF10_L2_TAKERSELL_ONSET` | 主动卖异常后分歧概率 | 同上, X = TS |
| L3 | `XYHF10_L2_NEWORDER_ONSET` | 新增委托异常后分歧概率 | 同上, X = NO |
| L4 | `XYHF10_L2_CANCEL_ONSET` | 撤单异常后分歧概率 | 同上, X = CX |
| L5 | `XYHF10_L2_HIGHVOL_BUY_MINUS_SELL_ONSET` | 放量按主动方向拆分 | 原文放量分钟 H 拆为 H_buy = H ∧ (TB_t > TS_t)、H_sell = H ∧ (TS_t > TB_t) (相等剔除); 两组各按贝叶斯六步 (各自当日截面先验) 得 p̃; 值 = log p̃_{H_buy} − log p̃_{H_sell}; 两组有效分钟均 ≥ 3 才输出 |
| L6 | `XYHF10_L2_DISP_TAKER_IMBALANCE` | 分歧分钟主动买卖失衡 | Σ_{Disp}(TB−TS) / Σ_{Disp}(TB+TS) − Σ_{全天}(TB−TS) / Σ_{全天}(TB+TS) |
| L7 | `XYHF10_L2_DISP_CANCEL_RATIO` | 分歧分钟撤单相对委托 | ln[ (Σ_{Disp} CX / Σ_{Disp} NO) / (Σ_{全天} CX / Σ_{全天} NO) ] |
| L8 | `XYHF10_L2_DISP_FASTCANCEL_SHARE` | 分歧分钟快撤占比 | Σ_{Disp} FX / Σ_{Disp} CX − Σ_{全天} FX / Σ_{全天} CX |
| L9 | `XYHF10_L2_CANCEL_QUANTILE_RESID_CORR` | 撤单上下分位残差相关 | Pearson Corr_t(ε^{CX,0.2}, ε^{CX,0.8}) |
| L10 | `XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR` | 委托上下分位残差相关 | Pearson Corr_t(ε^{NO,0.2}, ε^{NO,0.8}) |

- L1-L5 的伪计数、κ 截断、真实方差下限、输出门槛 (事件组 ≥ 3、对照组 ≥ 5) 同 §3; L6-L8 要求分歧分钟数 ≥ 3 且分母 > 0, 否则当日缺失; L9-L10 有效配对 ≥ §3 `corr_min_pairs`。
- 方向: 无原文依据, **不预设**; 一律 `direction=high` 回测, 报告原始 IC 符号, 不以 IC 符号以外的任何结果调整定义。
- 计算落点: 新 BaseMatrix 类 `matrix/derived/xyhf10_l2_anomaly.py` (读第一层 + 日级缓存 v3 的逐分钟状态), 产出 10 个日频原始值 matrix `xyhf10_cn_eq_stock_l2anomaly_1d_*`; 因子类加入 `exploration/factor.py` (`origin = self_built`)。

### 10.4 评价 (预登记)

- 回测参数同 §7.2, 窗口 **2021-08-05 ~ 2026-10-22** (第一层首日后满 10 个交易日), `direction=high`, 单独轮次。
- 增量检验: (a) 与原文同族因子的逐日截面秩相关 (L1-L5 对 bayesHighVol_onset, L6-L8 对 sr_* 三个, L9-L10 对 vr_quantile_resid_corr); (b) 对同族因子做逐日截面秩回归后, 残差的 IC。
- 判为「有效增量」需同时满足: |IC| ≥ 0.01; 2022-2025 四个完整年中至少 3 年 IC 同号; 增量检验 (b) 的残差 IC 与原 IC 同号且 |IC| ≥ 0.005。

### 10.5 合成对照 (用户 2026-11-19 要求; **非预登记**, 在看到 r8/r9 初步结果之后定义)

> 目的: 回答「L2 因子加进原文因子后, 多头能不能多赚」—— §10.4 的残差 IC 只说明有新信息, 不说明多头收益是否提高。
> 用户裁定 (2026-11-19): 逐族 + 总合成两层都做; 10 个 L2 全部纳入 (不按结果挑), 方向按全窗口 IC 符号。

- **合成方法**: 每个交易日截面上, 各成员因子值乘方向号后取百分位排名 (越高越好), 再等权平均; 某股票缺某成员时只对有值成员求平均, 全缺才缺。成员已做 10 日平滑, 合成值不再平滑。
- **方向号**: 原文 11 个按 §7.2.3 回测方向 (high = +1, low = −1); L2 10 个按 §10.4 全窗口平台 IC 符号 —— 严格说用了全样本信息 (通过增量判据的 8 个在 2021-2025 逐年同号, 方向不受影响; 「分歧分钟撤单相对委托」逐年翻转, 其方向号不可靠)。初步窗口暂用 r8 的 IC 符号; 全窗口跑完后若有符号翻转, 按全窗口改写并记版本。
- **逐族 (两层: 同族原文先等权合成, 再与 L2 因子各占一半)**:

| 基线 (同族原文) | 合成 = 基线 ⊕ L2 |
|---|---|
| HV = 贝叶斯放量分歧命中 (`XYHF10_BAYES_HIGHVOL_ONSET`, 单因子) | `XYHF10_CMP_HV_{TAKERBUY, TAKERSELL, NEWORDER, CANCEL, HIGHVOL_BUY_MINUS_SELL}` (L1-L5) |
| SR3 = 三个分歧分钟因子等权 (`XYHF10_CMP_SR_PAPER`) | `XYHF10_CMP_SR_{DISP_TAKER_IMBALANCE, DISP_CANCEL_RATIO, DISP_FASTCANCEL_SHARE}` (L6-L8) |
| VR = 上下分位残差相关 (`XYHF10_VR_QUANTILE_RESID_CORR`, 单因子) | `XYHF10_CMP_VR_{CANCEL_QRC, NEWORDER_QRC}` (L9-L10) |

- **总合成**: `XYHF10_CMP_ALL_PAPER` = 原文 11 个等权; `XYHF10_CMP_ALL_PAPER_L2` = 原文 11 个 + L2 10 个共 21 个等权。
- **权重对照** (用户 2026-11-19 追加, 在看到初步合成结果之后): `XYHF10_CMP_ALL_PAPER_REWEIGHT` —— 总合成的 21 个席位里, 每个 L2 席位换成它的同族原文因子, 其余不变; 即贝叶斯放量分歧命中占 6 席 (原 1 + L1-L5 五席)、上下分位残差相关 3 席 (原 1 + L9-L10)、三个分歧分钟因子各 2 席 (原 1 + L6-L8 三席均摊), 其余 6 个原文因子各 1 席, 共 21 席等权。
  目的: L1-L4 与贝叶斯放量截面相关约 0.9, 总合成加入 L2 会同时抬高「放量后分歧」这类信号的权重; 「总合成 − 权重对照」才是 L2 新信息带来的部分, 「权重对照 − 原文 11 因子」是族权重变化带来的部分。
- **回测**: 同 §10.4 (窗口、T+1 收盘、单边千 1.5、十分组、`direction=high`), 日频 (r10) 与 20 日调仓 (r11) 各一套; 两个单因子基线 (HV、VR) 在同一轮同一窗口重跑, 与合成完全可比。
- **判读 (事先写定, 不设通过门槛, 不用于挑因子)**: 主看多头组相对中证全指的年化与净值时序、合成减基线之差; 辅看 IC 与换手。
- 实现: `exploration/factor.py` 的 `_RankComposite` 及 14 个子类 (`origin = matrix_derived`, 依赖上游因子代码, 同一次 run 内先算成员)。

---

## 历史经验

检索范围: `ExperienceRetriever.retrieve(user="panyue", phase="spec", concern=...)` 5 组关键词 (分钟/成交量/分位数回归; 1min/成交笔数; 稀疏回归/L0/CSAD; 贝叶斯/收缩/事件; 10日平滑/高频回测) + `grep 1min|分钟` 全经验池。

| 经验 | 类别 | 注入位置 | 采纳 |
|---|---|---|---|
| `agent_data_compromise_violation` — 数据问题不得擅自改参数, 分钟线 / L2 起点晚是高发场景 | 失败 | §5.3 ★ | 成交笔数起点问题已停下询问, 用户选补拉; 未改任何参数 |
| `pt_severity_rankic_leakage_check_pending` — SPEC 必须含过优异常线 | 规范 | §8.3 | 已加 |
| `pt_calibration_slope_low_variance_degeneracy` — 低事件率概率因子数值退化 | 理论 | §4.1.5 | 贝叶斯先验对 v_between 设下限 1e-8、κ 截断 [5, 200], 原文已处理; 构建时检查 κ 落在上下界的天数占比 |
| 记忆 `local-backtest-oom-limits` / `macos-memory-metric` | 运维 | §5.5 | matrix 构建按日流式, 多进程并发按内存算 |
| 记忆 `backtest-barra-fields-silent-empty` | 运维 | §7.2 | 已显式声明十维 |
| 记忆 `lightbacktest-vs-rqalpha-caliber` | 运维 | §7.2 | 引擎选 lightbacktest, 两引擎数字不混比 |

---

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.1.0 | 2026-11-18 | 初版。11 个基础因子 (正交化版本不复现)。用户裁定: 成交笔数补拉 2021-06 起 (§5.3 ★)、分钟线补拉到最新、依赖报告《机器学习系列十》已提供 / 《高频漫谈》缺失改由系列六代读、回测走平台口径只对账 IC (§7)。 |
| 0.1.0 | 2026-11-18 | 主 agent 自查 (用户选「先自查再构建」, 逐节对照原文 p5-p26 与路演纪要): 公式 / 参数 / 方向 / 原文表格数值逐项一致。补强 6 处: ① 分歧命中改按「是 / 否」二分 (§4.1.5 / §4.4⑦, 依据 p20 对照组定义); ② 新增歧义 ⑫ 分位数回归首分钟; ③ 市场分钟收益样本写明「全天有成交」; ④ VWAP 均值只用有成交分钟、成交笔数合计为 0 的日子缺失; ⑤ 锚点补 A2b (中位数回归 ≈ 0.75) 并把 A7 改为逐日比较; ⑥ 写明原文 ICIR 未年化。未改任何原文参数值, 尚未写代码, version 不变 |
| 0.2.0 | 2026-11-18 | 回测口径 (用户裁定): 基准改中证全指 000985 (万得全A 本地只到 09-14); 涨跌停剔除改由回测交易约束实现 (平台「不可交易」只含不在市)。不影响因子值 |
| 0.2.0 | 2026-11-18 | **口径变更 (用户裁定)**: §4.4⑩ 日内相关系数由 [假设] Pearson 改为 Spearman (证据: 原文图 4 锚点), 涉及 3 个因子; Pearson 版保留为 3 个对照类与对照 matrix (`*_pearson`)。日级缓存升 v2 全量重算。其余 8 个因子定义不变 |
| 0.3.0 | 2026-11-19 | align(full) r1 后用户裁定: ① §4.4⑩ 三个日内相关系数因子主口径改 **Pearson** (依据: 线性版三个全部达标, 秩版 vr_q80_ret_corr 逐年方向反), Spearman 留作对照类 (`*_SPEARMAN`, 替代原 `*_PEARSON` 对照类); ② §4.4① 首分钟收益以含隔夜跳空为 r2 主假设 (r1 消融两个分组回归因子均达标), 日级缓存升 v3 全局重算并同时保存开盘价口径的分歧类结果, r2 后定采用范围; ③ 新增 §10 L2 分钟维度自研扩展 (第一层分钟流量表 2021-07-23 起 + 10 个因子, 预登记)。原文其余参数不变 |
| 0.3.0 | 2026-11-19 | r2 (全局 B 重算) 结论落定: 按 §4.4① 预登记判据 (分歧类在 B 下是否仍与原文一致) 首分钟含隔夜跳空口径**全局采用**, `DISPERSION_FIRST_MINUTE = "B"` 不变, matrix 已按此装配; 11 个原文因子 IC / 日 ICIR 全部落在 §8.1 容忍范围。因子定义无变化, version 不变 |
| 0.3.0 | 2026-11-19 | 用户要求补跑 20 日调仓对照 (§7.2.3 新增一行, 轮次 r3): 只加评价变体, 主口径仍为日频, 因子定义无变化, version 不变 |
| 0.3.0 | 2026-11-19 | 用户要求: 成交笔数离散度做风格归因 + 300 域 / 1800 域多头净值 (§7.2.3 新增两行, 轮次 r4-r7); 只加评价变体, version 不变 |
| 0.3.0 | 2026-11-19 | L2 扩展初步回测 (§7.2.3 新增一行, 轮次 r8/r9, 窗口截至 2025-11-12, 第一层未建完); 因子定义 / 方向 / 判据均按 §10 预登记, version 不变 |
| 0.3.0 | 2026-11-19 | 用户要求加做合成对照 (新增 §10.5, 非预登记): 逐族 + 总合成, 13 个合成类 (轮次 r10/r11); 主因子与原文复现口径不变, version 不变 |
| 0.3.0 | 2026-11-19 | 用户追加权重对照 (§10.5 `CMP_ALL_PAPER_REWEIGHT`): 总合成的 L2 席位换成同族原文因子, 分离「L2 新信息」与「族权重变化」; version 不变 |
| 0.3.0 | 2026-11-19 | 第一层建完后对账发现 6 个上游缺时段日, 用户裁定 L2 单日值置空 (§10.1); 参数与定义不变, version 不变 |
| 0.3.0 | 2026-11-20 | 用户定入库范围 (原文 4 个 + L2 快撤占比) 并裁定第一层分钟流量表迁入数据管线、只存 NAS (§10.1 落点); 计算逻辑与数值不变, version 不变 |
| 0.3.0 | 2026-11-20 | 入库前给 5 个入库类的 description 补方向标注 (standard 包无方向字段, 消费端只能从说明读): 贝叶斯放量分歧命中 / 上下分位残差相关 / 放量分歧命中 = 正向 (§7.2.3 direction=high); 分歧分钟量与波动相关 = 负向 (low); 快撤占比 = 负向 (§10.4 全窗口 IC −0.0366, 2021-2026 逐年为负)。不改计算 |
| 0.1.0 | 2026-11-18 | construct: 记录两个求解器的实现选择 (§4.4⑬⑭, §3 `splice_n_grid/n_starts`) 与对拍结果 (A9/A10 改为对目标函数对拍)。目标函数与原文参数均未变, 只是求解更接近最优; version 不变 |
