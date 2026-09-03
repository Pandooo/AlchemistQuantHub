# SPEC — kuramoto_sync

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `KURAMOTO_SYNC`
> - **factor_name**: `Kuramoto截面同步因子`
> - **author**: `panyue`
> - **version**: `0.2.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `基于二阶Kuramoto耦合振子模型的截面相位同步因子，度量个股收益率瞬时相位与市场共识相位的对齐程度`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `physics_paper`
> - **物理分支**: `stochastic_process`
> - **模型假设**: 个股收益率 ≈ 振子角速度；市场耦合力驱动个股趋于同步运动；深度同步的个股丧失独立定价能力（拥挤）
> - **频率退化预检**: `PASS (with conditions) — 截面结构性度量不依赖高频; 日收益率宽带特性不满足窄带假设, 依赖截面聚合缓解`
> - **arXiv ID**: `2510.22597`
> - **因子族**: `kuramoto_sync` (首因子，无已有族)
> - **风格预分类**: `量价面 / 同步度 / 拥挤度`
> - **架构路径**: `single_stage`
> - **架构依据**: 相位提取 → 序参量 → 截面偏离度计算在单次 calc() 内完成，中间产物（瞬时相位、序参量）为临时变量

---

## 1. 来源

- **论文标题**: Cluster-Mediated Synchronization Dynamics in Globally Coupled Oscillators with Inertia
- **作者/机构**: Cook Hyun Kim, Jinha Park, Young Jin Kim, Sangjoon Park, S. Boccaletti, B. Kahng / KENTECH, KISTI, NUC, CNR
- **arXiv ID**: 2510.22597v1 (2025-10-28)
- **地址**: `/Users/panyue/Documents/Paper/paper.pdf`
- **复现起止时间**: 2026-05-27 ~
- **start_date_repro**: 2026-05-27
- **end_date_repro**: 2026-12-31
- **依赖报告**: 无

- **关键章节摘录**:
  - p2 Eq.(1): 二阶 Kuramoto 运动方程 $m\ddot{\theta}_i + \gamma\dot{\theta}_i = \omega_i + (K/N)\sum\sin(\theta_\ell - \theta_i)$
  - p2 Eq.(5): 序参量简化力矩 $\tau_{a,i} = KR_a\sin(\theta_{\bar{a}} - \theta_i)$，$R_a\exp(i\theta_{\bar{a}}) = (1/N)\sum_{j \in C_a}\exp(i\theta_j)$
  - p3 Eq.(9): 自洽方程确定序参量稳态值 $R_P = f(R_P)$
  - p3 Eq.(11): Ad hoc 势函数 $\mathcal{A}(R_P)$ 描述同步稳定性
  - p4 Eq.(12): 势能景观 $U(\theta_i) = -\sum_a KR_a\cos(\theta_i - \theta_{\bar{a}})$
  - Supp. p4 Eq.(S6): 惯性频率修正 $\delta\dot{\theta}_i = (KR_P)^2/(2m^2\omega_i^3)$
  - p5-6: 多簇 Devil's Staircase、Arnold's tongue、PC 崩溃动力学
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 2. 经济逻辑

**市场低效来源**: 股票市场中，个股在市场力量（信息传播、资金流动、情绪传染）驱动下趋于同步运动。Kuramoto 模型的序参量 $R$ 刻画了这种截面同步程度。回测实证表明：个股与市场共识相位高度对齐（$\cos(\phi_i - \Phi) \to 1$）意味着该股票处于市场主旋律的"顺势动量"中，而非简单的拥挤——同步的物理机制与动量效应高度一致：被市场耦合力拉入同步的个股，在惯性效应下持续跟随主趋势，产生正向预期超额收益。📖 p2 Eq.(5), Eq.(12)

**为何持续**:
- 同步度反映了市场结构性特征（资金集中度、情绪一致性），变化缓慢
- 二阶 Kuramoto 的惯性项 $m$ 使同步状态具有显著持续性——一旦被"锁入"市场主频，个股趋于维持同步状态，对应动量效应的物理基础 📖 Supp. p4 Eq.(S6)
- Hilbert 相位提取的是收益率的周期性结构，高同步意味着个股在周期节奏上与市场一致，而非简单的收益率方向一致

**何时失效**:
- 市场进入极端无序状态（恐慌性抛售导致所有股票同步下跌, $R \to 1$），此时同步度失去截面区分能力
- 动量因子整体回撤期（如 2014 年末风格急剧切换）
- 计算假设（弱耦合近似、独立 Hilbert 变换）在强耦合市场中失效

---

## 3. 参数词汇表

### 基础参数

| 参数名 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|--------|------|------|--------|------|------|
| W_HILBERT | Hilbert 变换窗口长度 | 交易日 | 60 | ≥ 40, 需覆盖多个特征周期 | [假设] 经济物理文献常用值; 论文特征时间 ~m/γ = 8 映射 ~60 日覆盖多周期 |
| L_AVG | 因子均值平滑窗口 | 交易日 | 20 | 与再平衡频率匹配 | [假设] 月频再平衡 = 20 交易日 |

### 多 Factor 类声明

本 SPEC 声明 2 个 Factor 类，基于同一物理模型的不同信号视角:

| Factor 类 | factor_code | 信号来源 | 描述 | 溯源 |
|-----------|-------------|---------|------|------|
| `KuramotoSyncCos` | `KURAMOTO_SYNC_COS` | Eq.(5) 序参量投影 | 截面相位对齐余弦 — 度量个股与市场共识方向的一致性 | 📖 p2 Eq.(5) |
| `KuramotoSyncEnergy` | `KURAMOTO_SYNC_ENERGY` | Eq.(12) 势能 | 截面势能 — 度量个股在同步势阱中的深度, 融合了同步度 R 的市场状态信息 | 📖 p2 Eq.(12) |

---

## 4. 因子定义

### 4.1 通用前处理: 相位提取

**输入**: 后复权收盘价 $P_i^{adj}(t) = \text{close}_i(t) \times \text{adj\_factor}_i(t)$

**Step 1 — 对数收益率**:
$$r_i(t) = \ln\frac{P_i^{adj}(t)}{P_i^{adj}(t-1)}$$

**Step 2 — Hilbert 变换提取瞬时相位**:

对每只股票 $i$，取最近 $W_{\text{HILBERT}}$ 天的收益率序列 $\{r_i(t-W+1), \ldots, r_i(t)\}$，计算解析信号:
$$a_i(t) = r_i(t) + i \cdot \mathcal{H}[r_i](t)$$
其中 $\mathcal{H}$ 为 Hilbert 变换算子。提取瞬时相位:
$$\phi_i(t) = \arg(a_i(t))$$

实现: `scipy.signal.hilbert` 后取 `np.angle`。Hilbert 变换在 $W_{\text{HILBERT}}$ 窗口上进行，取最后一个时间点的相位值。

**Step 3 — 截面序参量**:

在每个交易日 $t$，对所有 $N(t)$ 只有效股票计算复序参量 (对应论文 Eq.5):
$$Z(t) = \frac{1}{N(t)}\sum_{j=1}^{N(t)}\exp(i\phi_j(t))$$
$$R(t) = |Z(t)|, \quad \Phi(t) = \arg(Z(t))$$

- $R(t) \in [0,1]$: 市场同步度（0 = 完全无序，1 = 完全同步）
- $\Phi(t)$: 市场共识相位

### 4.2 Factor A: KuramotoSyncCos (KURAMOTO_SYNC_COS)

**每日截面值**:
$$s_i(t) = \cos(\phi_i(t) - \Phi(t))$$

**因子值** (L_AVG 日均值平滑):
$$\text{KURAMOTO\_SYNC\_COS}_i(t) = \frac{1}{L_{\text{AVG}}}\sum_{\tau=t-L_{\text{AVG}}+1}^{t} s_i(\tau)$$

- 取值范围: $[-1, 1]$
- $+1$: 个股完全与市场共识同步（"拥挤"）
- $-1$: 个股完全反向于市场共识
- $0$: 个股与市场共识正交（独立）
- **预期方向**: 正向（高同步 → 顺势动量 → 高预期收益）[回测实证修正: SPEC v0.1.0 原预期为负向(拥挤假说), r1 回测 IC=+0.071 ICIR=+2.26 证实正向(动量假说)]

### 4.3 Factor B: KuramotoSyncEnergy (KURAMOTO_SYNC_ENERGY)

**每日截面值** (对应论文 Eq.12 势能，简化为单主簇，省略 $K$):
$$U_i(t) = -R(t) \cdot \cos(\phi_i(t) - \Phi(t))$$

> 论文原式含耦合系数 $K$: $U = -KR\cos(\ldots)$。因子为截面排序信号，$K > 0$ 为全局常数，不影响截面排序，故省略。

**因子值** (L_AVG 日均值平滑):
$$\text{KURAMOTO\_SYNC\_ENERGY}_i(t) = \frac{1}{L_{\text{AVG}}}\sum_{\tau=t-L_{\text{AVG}}+1}^{t} U_i(\tau)$$

- 取值范围: $[-1, 1]$（因 $R \leq 1$）
- $U \ll 0$: 个股深陷同步势阱（强同步 + 市场高度有序）
- $U \approx 0$: 个股在势阱外或市场无序
- **预期方向**: 负向（低势能 = 深陷同步势阱 → 顺势动量 → 高预期收益）[回测实证修正: 与 COS 方向一致, Energy = -R×COS]
- **与 Factor A 的区别**: Factor B 融入了市场整体同步度 $R(t)$，在市场高度同步时放大信号，在市场混沌时压缩信号

---

## 5. 数据合约

### 5.1 Dependency 声明

| Dependency name | matrix 名 | field | window | 用途 |
|-----------------|-----------|-------|--------|------|
| `close_price` | `gild_cn_eq_stock_quote_1d_close_price` | `close_price` | W_HILBERT + L_AVG + 5 = 85 | 计算对数收益率 |
| `adj_factor` | `gild_cn_eq_stock_quote_1d_adj_factor` | `adj_factor` | W_HILBERT + L_AVG + 5 = 85 | 复权因子 |

> window 多留 5 天缓冲，防止对数收益率计算丢失首行 + 节假日。

### 5.2 数据消费说明

- **复权方式**: 后复权 `close_adj = close_price × adj_factor`
- **对数收益率**: `ret = diff(log(close_adj))` → 丢失第 1 行 → 有效窗口 84 天
- **Hilbert 变换**: 在 60 天窗口上独立对每只股票做 `scipy.signal.hilbert`
- **截面操作**: 序参量 $Z(t)$ 需要当日所有股票的相位值 — `calc(data)` 中 DataFrame 的列即为截面

---

### 5.3 Mask 声明

| mask | 条件 | matrix 字段 | 作用环节 | 理由 |
|------|------|-------------|----------|------|
| ST | 剔除 ST/*ST | `ricequant_cn_cs_st` | backtest eligibility | 异常波动干扰相位提取和收益评价 |
| 上市不足 120 日 | 剔除 | `ricequant_cn_cs_basicinfo_listed_date` | backtest eligibility | Hilbert 变换窗口需要足够历史 |
| 停牌 | 当日停牌则不可建仓/持仓评价 | `ricequant_cn_eq_stock_quote_1d_suspended` | backtest eligibility | 无交易无法计算有效收益率 |
| 全市场成员 | 当日上市且未退市 | `ricequant_cn_eq_stock_universe_1d_all_market_member` | score universe + backtest eligibility | 保持全市场截面口径 |

---

## 6. 因子集声明

本 SPEC 声明 2 个 Factor 类，均为同一 Kuramoto 单主簇物理映射下的终端评估因子，不拆 matrix_derived 中间产物。

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description | origin |
|---|---|---|---|---|---|---|
| `KuramotoSyncCos` | `KURAMOTO_SYNC_COS` | Kuramoto截面相位同步因子 | other | M | Eq.(5) 序参量投影的相位对齐余弦, 高值代表与市场共识相位同步 | physics_paper |
| `KuramotoSyncEnergy` | `KURAMOTO_SYNC_ENERGY` | Kuramoto截面同步势能因子 | other | M | Eq.(12) 单主簇势能 `-R*cos(phi_i-Phi)`, 低值代表深陷同步势阱 | physics_paper |

**方向说明**:
- `KURAMOTO_SYNC_COS`: 原始分数越高, 理论上同步/顺势越强, 预期 RankIC 为正。
- `KURAMOTO_SYNC_ENERGY`: 原始分数越低, 理论上势能越低/同步势阱越深, 预期 RankIC 为负。共享 backtest 目前每轮只能声明一个 `direction`, 因此标准产物统一使用 `direction=high`; physics-align 解释 `ENERGY` 时以原始 IC 负号为理论一致, 不把高分组合收益作为唯一裁决。

---

## 7. Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2011-01-01` | 必填 | [假设] | score 计算起点 | `gild` 行情 matrix 起点 2010-01-01, 预留约 1 年暖启动 |
| `end` | `2025-12-31` | 必填 | [假设] | score 计算终点 | 覆盖 2011-2025 完整牛熊周期 |
| `universe` | `all_market` | 必填 | [假设] | 全市场截面序参量 | Kuramoto 序参量需要宽截面估计市场共识相位 |
| `ids` | — | 非默认时必填 | [假设] | 指定股票列表 | 本轮不用, 与 `universe` 二选一 |
| `skip_post` | — | 非默认时必填 | [假设] | 跳过因子后处理 | 本轮不跳过, 保留 factor.py 后处理 |
| `close_field` | `gild_cn_eq_stock_quote_1d_close_price` | 建议显式 | SPEC.5 | score 日期/标的对齐价格 | 与因子依赖一致 |
| `adj_factor_field` | `gild_cn_eq_stock_quote_1d_adj_factor` | 必填 | SPEC.5 | score 阶段复权口径 | 因子用 `close_price × adj_factor` |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `21` | 无 | 必填 | [假设] | 收益评价窗口/持有期 | legacy 月频主 horizon=21d |
| `entry_lag` | `1` | `1` | 建议显式 | [假设] | T 日 score 到建仓日延迟 | T+1 建仓 |
| `n_groups` | `10` | `10` | 建议显式 | [假设] | 分组数量 | 十分组 |
| `direction` | `high` | `high` | 建议显式 | SPEC.6 | 高分做多方向 | `COS` 正向; `ENERGY` 原始 IC 预期为负, 见 SPEC.6 方向说明 |
| `benchmark` | `equal_weight` | `偏股混合基金指数` | 非默认时必填 | [工程约束] | 基准名称 | 当前缺 HS300 close matrix, 标准产物使用目标池等权基准 |
| `benchmark_field` | — | `None` | 非默认时必填 | [工程约束] | 基准收盘价 matrix | 若补 HS300 指数矩阵, 可在后续 round 改为显式指数基准 |
| `universe` | `all_market` | `None` | 非默认时必填 | [假设] | 回测股票池裁剪 | 与 score universe 一致 |
| `start` | `2011-01-01` | `None` | 非默认时必填 | [假设] | Backtest 起点 | 与 score 起点一致 |
| `end` | `2025-12-31` | `None` | 非默认时必填 | [假设] | Backtest 终点 | 与 score 终点一致 |
| `fuzzy_rebalance_start` | `true` | `true` | 建议显式 | [默认] | 多起点 staggered 组合 | 月频 score 下通常只有单一月末序列 |
| `winsorize_sigma` | `None` | `3.0` | 必填 | SPEC.7.2.1 | 评价层极值处理 | 因子值阶段已 `WINSORIZE_3SIGMA`, backtest 不重复 |
| `standardize` | `none` | `rank_pct` | 必填 | SPEC.7.2.1 | 评价层截面标准化 | 因子值阶段已 `STANDARDIZE_RANK`, backtest 不重复 |
| `neutralize_industry` | `false` | `false` | 建议显式 | SPEC.4 | 行业中性化 | 物理同步因子不在 backtest 层做行业中性化 |
| `industry_scheme` | — | `None` | 非默认时必填 | [假设] | 行业体系 | 未启用 |
| `industry_field` | — | `None` | 非默认时必填 | [假设] | 行业 matrix | 未启用 |
| `min_listing_days` | `120` | `None` | 非默认时必填 | SPEC.6 | IPO 剔除 | Hilbert 窗口需要足够历史, 严于 W_HILBERT+L_AVG |
| `exclude_st` | `true` | `false` | 非默认时必填 | SPEC.6 | ST 剔除 | 剔除异常交易状态 |
| `exclude_suspended` | `true` | `false` | 非默认时必填 | SPEC.6 | 停牌剔除 | 剔除不可交易样本 |
| `exclude_untradeable` | `true` | `true` | 建议显式 | SPEC.6 | 可交易池过滤 | 使用 all-market membership |
| `close_field` | `gild_cn_eq_stock_quote_1d_close_price` | `ricequant_cn_eq_stock_quote_1d_close` | 非默认时必填 | SPEC.5 | 收益计算价格 | 与 score 数据源一致 |
| `adj_factor_field` | `gild_cn_eq_stock_quote_1d_adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 必填 | SPEC.5 | 回测收益复权口径 | 与 score 复权口径一致 |
| `tradeable_field` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 同左 | 建议显式 | SPEC.6 | 可交易/全市场成员 | 当前 all-market membership matrix |
| `st_field` | `ricequant_cn_cs_st` | 同左 | 建议显式 | SPEC.6 | ST 状态 | 稀疏 ST matrix, 消费端缺失视为非 ST |
| `suspended_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | 同左 | 建议显式 | SPEC.6 | 停牌状态 | 稀疏 suspended matrix, 消费端缺失视为未停牌 |
| `listed_date_field` | `ricequant_cn_cs_basicinfo_listed_date` | 同左 | 建议显式 | SPEC.6 | 上市天数 | 静态 OV snapshot, backtest 层广播为每日上市天数 |
| `autocorr_lags` | `(1, 3, 6)` | `(1, 5, 20)` | 非默认时必填 | [假设] | 自相关诊断 | 月频 score 行频下 1/3/6 个月 |
| `require_universe_preprocess` | `true` | `true` | 建议显式 | [默认] | universe 回测预处理门控 | 预处理显式 no-op |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 是: `WINSORIZE_3SIGMA` | `winsorize_sigma=None` | score 阶段全市场截面 | 否 | 因子定义的一部分, backtest 显式不做 |
| standardize | 是: `STANDARDIZE_RANK` | `standardize=none` | score 阶段全市场截面 | 否 | 因子值统一为 rank score, backtest 仅分组 |
| neutralize | 否 | `neutralize_industry=false` | — | 否 | 物理同步信号不做行业中性化 |

### 7.3 legacy 参数换算记录

| 原写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| `再平衡频率=M（月末）` | `frequency=M`, `rebalance_period=21` | [假设] | score 月末计算, 收益评价约 1 个交易月 |
| `主 horizon=21d` (r1 legacy 报告) | `rebalance_period=21`, `entry_lag=1` | r1 BACKTEST_REPORT | 不再写 legacy `horizons` |
| `基准=沪深300` | 暂用 `benchmark=equal_weight`, `benchmark_field=None` | [工程约束] | 当前缺 HS300 close matrix; 补数据后另起 round 对齐 |

### 7.4 runtime / artifact inputs

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `none` | 必填 | [假设] | 是否训练/只推理 | 非模型/checkpoint 因子 |
| `runtime_env` | `local` | 非默认时必填 | [默认] | 运行环境 | 本地 CPU 计算 |
| `artifact_inputs` | — | `inference_only` 时必填 | [假设] | 外部 artifact | 无 |
| `required_env` | — | 非默认时必填 | [默认] | 必需环境变量 | 无 |
| `notes` | `Kuramoto physics factor is deterministic; no model artifact.` | 可选 | [记录] | 运行说明 | 仅依赖 matrix 数据 |

---

## 8. Backtest预期

### 8.1 回测区间

- **score 起始**: 2011-01-01 — `gild` 行情起点 2010-01-01, 留足 Hilbert/均值平滑暖启动。
- **score 截止**: 2025-12-31 — 覆盖 2011-2025。
- **因子 score 频率**: 月频 `M`。
- **收益评价窗口**: `rebalance_period=21`, `entry_lag=1`。
- **股票池**: 全市场 A 股。

### 8.2 理论锚点

| 锚点 ID | 检查内容 | 预期 / 通过标准 | 来源 |
|---|---|---|---|
| **A1** | `KURAMOTO_SYNC_COS` 信号方向 | RankIC > 0; 高相位同步对应顺势动量 | Eq.(5) + SPEC.2 |
| **A2** | `KURAMOTO_SYNC_ENERGY` 原始信号方向 | RankIC < 0; 低势能代表深陷同步势阱 | Eq.(12) + SPEC.6 |
| **A3** | 序参量范围 | $R(t) \in [0.05, 0.6]$ 为常态; 若 $R>0.8$ 持续多日需查数据 | Eq.(5) |
| **A4** | 因子自相关 | 月频 lag-1 autocorr > 0.5 表明同步结构有持续性 | FDP |
| **A5** | 分组单调性 | `COS` 高组收益高于低组; `ENERGY` 低组收益高于高组 | SPEC.2 / SPEC.4 |

### 8.3 历史 r1 参考 (非新版合约锚点)

旧 r1 使用 legacy 回测脚本, 主 horizon=21d:
- `KURAMOTO_SYNC_COS`: IC=+0.0709, ICIR=+2.2636。
- `KURAMOTO_SYNC_ENERGY`: IC=-0.0738, ICIR=-2.3933, 因方向与 `direction=high` 相反被标 hard suspect。

新版 r2 起以 SPEC.7 + 共享 `run_factor.py` / `run_backtest.py` 标准产物为准。

---

## 9. 前视偏差清单

- [ ] **F1 Hilbert 变换窗口 + 端点效应**: `scipy.signal.hilbert` 对有限窗口数据做 FFT→相移→IFFT。端点效应 (Gibbs phenomenon) 使窗口首尾 5-10 个点的相位估计误差偏大，而因子恰好取最后一个点。缓解: L_AVG=20 日均值平滑覆盖部分端点区域；可考虑增加 W_HILBERT 到 80-90 以推远端点。风险: **中**
- [ ] **F2 截面序参量时间对齐**: $R(t), \Phi(t)$ 必须只用 $t$ 日及之前截面。`calc()` 中 $Z(t)$ 仅用当日截面，不做跨日截面池化。风险: 中
- [ ] **F3 均值平滑窗口**: L_AVG 均值平滑为后视窗口 $[t-L+1, t]$，确认无前视。风险: 低
- [ ] **F4 复权因子 adj_factor**: 部分数据源的 adj_factor 在分红除权日回溯调整历史值。使用后复权（历史不变、最新值调整），或在 PIT 框架下取 adj_factor(ann_date ≤ T)。风险: 中
- [ ] **F5 截面股票池**: mask 使用当日状态（ST 标记、上市时间），不依赖未来 ST/退市信息。风险: 中

---

## 10. 物理因子扩展

- **详细理论推导**: 见同目录 [[THEORY|THEORY.md]]
- **物理分支**: `stochastic_process` (非线性动力学 / 同步理论)
- **论文核心贡献与因子关系**:
  - **本因子使用**: 序参量 $R$、共识相位 $\Phi$、势能 $U$ — 论文 Eq.(5), (12)
  - **未使用**: 多簇层级结构 (Devil's Staircase)、Arnold's tongue、PC 崩溃动力学 — 这些需要 ODE 仿真，计算量过大
  - **未使用 (可扩展 Factor C)**: 带通滤波预处理 — 对日收益率先做带通滤波以满足窄带假设，改善 Hilbert 相位估计质量
  - **未使用 (可扩展 Factor D)**: 惯性频率修正 Eq.(S6) — $\delta\dot{\theta}_i \propto \omega_i^{-3}$，低波动率股票受惯性同步力更强
  - **未使用 (可扩展 Factor E)**: 频率卷入判据 Supp. Eq.(S12) — 个股瞬时角频率 $\dot{\phi}_i = d\phi_i/dt$ 与截面均值 $\overline{\dot{\phi}}$ 的偏差，度量"个股是否以与市场相同速率旋转"，与 Factor A（相位对齐）在理论上正交互补
- **与计量经济物理文献的联系**: Kuramoto 序参量在股市同步性研究中已有先例（Reigneron et al. 2011; Harmon et al. 2015），本因子的创新在于引入势能景观视角和月频因子化
