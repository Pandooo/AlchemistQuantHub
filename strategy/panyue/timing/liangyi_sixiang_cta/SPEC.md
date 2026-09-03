# SPEC — liangyi_sixiang_cta

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `LIANGYI_SIXIANG_CTA_V1`
> - **strategy_name**: `两仪四象自适应趋势择时`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `timing`
> - **horizon**: `D`
> - **asset**: `fund`
> - **turnover**: `mid`
> - **description**: 市场效率→动态周期→量价动能自适应趋势跟随, LYSX>0 满仓持宽基ETF, <0 清仓
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `self_designed`
> - **来源报告**: 社交媒体公开通达信公式《两仪四象量化策略》(无正式研报/PDF, 仅公式描述)
> - **文献ID**: —
> - **策略族**: —
> - **研究类型**: reproduction

---

## 1. 来源

- **来源性质**: 外部公开通达信(TDX)公式策略《两仪四象量化策略》的复现; 仅有公式描述与文字说明, **无正式研报 PDF / 文献池条目**, 故 `来源类型 = self_designed`, 不挂文献ID, 不做 align(spec-only) 原文锚点对齐.
- **原始公式 (TDX 语法, 逐字摘录自来源描述)**:
  ```
  EF   := MAX(HHV(CLOSE,N1) - LLV(CLOSE,N1), ABS(CLOSE - REF(CLOSE,N1))) / SUM(ABS(CLOSE - REF(CLOSE,1)), N1);
  EFMA := EMA(EF, N1);
  MER  := INTPART(N1 - (EFMA - 0.5) * N2);
  LY   := SUM((CLOSE - REF(CLOSE,1)) * VOL, MER);
  LYSX := EMA(LY, N1);
  LYSX > 0, BPK;   // 平空 + 做多
  LYSX < 0, SPK;   // 平多 + 做空
  ```
- **来源未指定项 (本 SPEC 经用户决策补全, 见各章)**: ① N1/N2 数值 (走网格搜索, 见 SPEC.3) ② 交易标的 (宽基 ETF, 见 SPEC.5) ③ 多空落地方式 (引擎限制下的拆腿方案, 见 SPEC.4.5).
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 是
- **废弃原因**: 2026-06-17 用户判定无效废弃。复现+评估完整 (公式忠实/P13/数值复算全 PASS), 但策略本身无投资价值: ① 纯"多/平"长头在三宽基均不能稳健跑赢买入持有 (仅 CSI500 风险调整后略胜, 本质是防御型降回撤, 非增收); ② 加股指期货空头腿在三标的全面摧毁价值 (年化转负/回撤恶化到 -70%~-78%), 该信号在 A股指数上无做空 alpha。根因: A股宽基趋势性弱、震荡为主, 滞后的自适应趋势信号 whipsaw 严重。不入库, research 留痕。

---

## 2. 策略逻辑

**市场低效来源**: 趋势的自相关性 (动量效应) — 价格在形成方向后, 资金的同向推动 (成交量配合) 使趋势在中短期具有惯性. 两仪四象用"市场效率系数 EF"度量趋势纯度: 价格走直线 (净位移 ≈ 总路程) 时 EF→1 判定强趋势, 原地震荡 (净位移 ≪ 总路程) 时 EF→0.

**自适应核心**: 用平滑后的效率 EFMA 动态调节量价动能的累加周期 MER —— 趋势强时缩短周期 (更快响应), 震荡时拉长周期 (过滤噪声), 是经典的 Kaufman 效率比 (Efficiency Ratio) 自适应思想的变体. 最终用"成交量加权的价格动能" LY (再平滑成 LYSX) 的符号决定多空方向.

**为何持续**: 机构资金调仓的连续性 + 信息扩散的滞后, 使宽基指数级别的趋势在数周~数月尺度具有可跟踪性; 成交量加权进一步过滤无量假突破.

**何时失效**: ① 急速牛熊切换 / 政策冲击导致趋势反转快于 MER 周期 → 滞后挨打; ② 长期窄幅震荡市 → EF 持续低、MER 拉长、LYSX 频繁穿零 → 反复止损 (whipsaw); ③ 成交量结构异常 (如缩量阴跌后放量反弹) → 量价动能误判.

---

## 3. 参数词汇表

| 参数 | 单位 | 含义 | 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `N1` | 交易日 | 效率系数窗口 + 三处 EMA 平滑周期 (EF/EFMA/LYSX 共用) | **12** (网格定版, 三标的统一) | 整数 ≥2 | [网格定版] 原描述未给, SPEC.3.1 网格选定 |
| `N2` | 交易日 | 自适应摆幅系数 (控制 MER 随 EFMA 偏离 0.5 的伸缩幅度) | **20** (网格定版, 三标的统一) | 整数 ≥0 | [网格定版] 同上 |
| `MER` | 交易日 | 量价动能 LY 的动态累加窗口 = `INTPART(N1 - (EFMA-0.5)*N2)`, **实现强制 clip 到 [MER_MIN, MER_MAX]** | 派生量 | 见 `MER_MIN`/`MER_MAX` | [假设] clip 为实现护栏 |
| `MER_MIN` | 交易日 | MER 下界护栏 (防 SUM 窗口 ≤0) | 1 | ≥1 | [假设] 实现护栏 |
| `MER_MAX` | 交易日 | MER 上界护栏 | `N1 + ceil(0.5*N2)` | >MER_MIN | [假设] 实现护栏 |
| `signal_threshold` | — | 多空切换阈值 (LYSX 穿越该值翻向) | 0.0 | — | [假设] 原公式以 0 为界 |
| `target_long_weight` | — | LYSX>0 时多头目标仓位 | 1.0 | (0,1] | [假设] 满仓 |
| `rebal_period` | — | 调仓判定频率 (每日评估信号, 按需翻仓) | 每交易日 | — | [假设] 日频 CTA |
| `universe_refresh` | — | 交易标的固定单 ETF, 无品种刷新 | 不刷新 | — | [假设] |
| `cash_rebalance` | — | 资金再平衡与调仓同步 (全仓进出) | 同调仓 | — | [假设] |
| `handle_bar_frequency` | — | handle_bar 触发频率 | 1d | 当前 MatrixDataSource 仅支持 1d | [假设] |
| `start_date` | — | 回测起始 (各 ETF 自上市日起, 见 SPEC.5.4) | 2015-01-01 | — | 用户决策 |
| `end_date` | — | 回测截止 | 2025-12-31 | — | 用户决策 |

### 3.1 N1/N2 网格搜索 (参数选择, backtest 阶段执行)

用户要求**网格搜索找稳健区间** (非单点最优). 搜索协议:

- **网格**: `N1 ∈ {8, 10, 12, 15, 20}` × `N2 ∈ {10, 15, 20, 25}` (共 20 组); 对每个 ETF 独立搜.
- **目标**: 不取单点峰值, 而是定位**夏普/卡玛在网格上连成片的稳健高地** (邻域参数表现一致, 抗过拟合). 呼应经验 [[backtest_metric_rigor]] — 关注分期稳健性, 不被单格异常值误导.
- **评价口径**: 全区间超额(对买入持有)夏普 + 卡玛 + 分 (牛/熊/震荡) 子期稳健性; 口径统一不混用 (绝对/超额分开报).
- **防过拟合**: 报告网格热力图 + 选定区间的样本内/样本外 (前 ~70% 选参 / 后 ~30% 验证) 对比; 最终定版参数在 ALIGN 阶段确认.
- **MER 护栏**: 所有网格组合统一对 MER 做 `clip(MER, MER_MIN=1, MER_MAX=N1+ceil(0.5*N2))`, 防止强趋势期 (EFMA→1) 时 `N1-(EFMA-0.5)*N2` 归零/负导致 SUM 窗口非法.

#### 网格结果 (2026-06-17, exploration/grid_search.py, 60 组 = 5×4 N1/N2 × 3 ETF)

| ETF | 买入持有(ann/Sh) | 网格最佳(N1/N2) | 策略(ann/Sh/mdd) | 超额年化 | 样本内/外夏普 |
|---|---|---|---|---|---|
| HS300 | 4.4% / 0.31 | 10/20~25 | 2.5% / 0.22 / -33% | **-1.9%** | +0.18 / +0.32 |
| CSI500 | 5.1% / 0.32 | **12/20~25** | 5.7% / **0.40** / -45% | **+0.6%** | +0.40 / +0.42 |
| CSI1000 | 1.5% / 0.18 | 12~15/20 | 0.9% / 0.14 / -42% | -0.6% | 弱 / +0.4~0.57 |

**结论 (诚实)**: ① 纯"多/平"长头择时**在三标的均不能稳健跑赢买入持有** (严格超额夏普口径 0/20 稳健格) —— A股宽基趋势弱、震荡为主; ② 但普遍**降低回撤** + **样本外(2022-2025)显著更优** (sh_test ≫ sh_train, 趋势择时在近年熊/震荡市避跌); ③ CSI500 N1=12/N2=20 风险调整后胜出 (Sh 0.40>0.32); ④ **趋势跟随真正价值在空头腿** (SPEC.4.5 股指期货叠加).
**定版**: 统一 **N1=12, N2=20** (三标的共同稳健高地, 抗过拟合; 比基线 N1=10 更平滑, 翻向 ~11/年). 各 ETF 单独最优见上表, 为避免单点过拟合采用统一值.

---

## 4. 信号定义+调仓

### 4.1 数学公式 (日频, 单 ETF 序列)

记 `C[t]` = ETF 收盘, `V[t]` = ETF 成交量 (量价动能基于**所交易标的自身**的收盘与成交量, 符合原公式 "CLOSE/VOL 同源" 语义), 所有量在交易日历上按 `t` 索引.

```
# 1) 市场效率系数 (趋势纯度)
numer[t] = max( max(C[t-N1+1..t]) - min(C[t-N1+1..t]),  |C[t] - C[t-N1]| )
denom[t] = Σ_{i=t-N1+1..t} |C[i] - C[i-1]|
EF[t]    = numer[t] / denom[t]                      # denom==0 时置 EF=0 (无波动=无趋势)

# 2) 平滑效率
EFMA[t]  = EMA(EF, span≈N1)[t]                      # 见 4.2 EMA 口径声明

# 3) 自适应动态周期 (整数, clip 护栏)
MER_raw  = INTPART( N1 - (EFMA[t] - 0.5) * N2 )     # INTPART = 向零取整 (truncate)
MER[t]   = clip(MER_raw, 1, N1 + ceil(0.5*N2))

# 4) 成交量加权价格动能 (动态窗口累加)
LY[t]    = Σ_{i=t-MER[t]+1..t} (C[i] - C[i-1]) * V[i]

# 5) 两仪四象信号 (再平滑)
LYSX[t]  = EMA(LY, span≈N1)[t]
```

### 4.2 语义决策表 (原公式未明确但影响结果的实现选项)

| 决策点 | 方案 | 选定 | 理由 |
|---|---|---|---|
| TDX `EMA(X,N)` 口径 | (a) Wilder `α=1/N` vs (b) 标准指数 `α=2/(N+1)` | **(b) α=2/(N+1)** | TDX `EMA` 即标准指数移动平均 (`SMA` 才是 Wilder); pandas `ewm(span=N, adjust=False).mean()` 等价 |
| `HHV/LLV` 作用对象 | 最高价/最低价 vs **收盘价** | **收盘价 (CLOSE)** | 原公式写 `HHV(CLOSE,N1)`, 明确作用于 CLOSE, 非 HIGH/LOW |
| `INTPART` 取整 | floor vs **truncate-toward-zero** | **truncate** | TDX `INTPART` = 向零取整; 正数区间等价 floor |
| `denom==0` (连续 N1 日不变) | NaN vs **EF=0** | **EF=0** | 无价格移动 = 无趋势, 语义上 EF→0 |
| EMA warmup | 前 N 根 NaN vs **递归从首值起** | pandas `ewm(adjust=False)` 递归; 取足够 warmup 后再交易, 见 4.4 | 避免冷启动偏差 |
| 信号/交易标的 | 原公式单标的; 引擎不可交易指数, A股不可做空 | **宽基 ETF (信号+执行同源)** | 见 4.5; ETF 是真实可交易标的, 量价动能在 ETF 自身序列上算最忠实 |

### 4.3 代码方向声明 (强制)

- **信号符号 → 仓位**: `LYSX[t] > signal_threshold(=0)` → 目标多头 `order_target_percent(obid, target_long_weight=1.0)`; `LYSX[t] <= 0` → **清仓** `order_target_percent(obid, 0.0)` (标准版**不做空**, 空头腿见 4.5).
- **EMA 方向**: pandas `series.ewm(span=N1, adjust=False).mean()` (recursive, 与 TDX EMA 一致); 不用 `adjust=True`.
- **动态窗口 LY**: `MER[t]` 逐 bar 变化, 需逐点变长度累加 (非定长 rolling); 实现用 `(C.diff()*V)` 的累积和差分 `cumsum[t] - cumsum[t-MER[t]]` 向量化, 或显式循环.
- **REF(CLOSE,1)**: `C[t-1]` = 昨收, pandas `C.shift(1)`; `REF(CLOSE,N1)` = `C.shift(N1)`.
- **HHV/LLV**: `C.rolling(N1).max()` / `C.rolling(N1).min()`.

### 4.4 调仓时点 (P13 铁律: T0 出信号, T+1 收盘调仓)

- **信号日 T0**: 用**截至 T0 收盘**的完整 bar 序列 (含 T0) 计算 `LYSX[T0]`.
- **执行 T+1 收盘**: 下一交易日 T0+1 收盘价撮合调仓.
- **handle_bar 实现 (1 日滞后等价)**: 在 bar 日 `D` 的 `handle_bar` 内, 用 `history_bars` 取**截至 D-1** 的收盘/成交量序列计算 `LYSX`(= T0=D-1 的信号), 当根 `D` 以 `current_bar` 收盘价撮合 → 等价 "T0=D-1 出信号 / T0+1=D 收盘调仓". 即信号序列对执行**整体右移 1 根**, 杜绝当日未来信息.
- **始终在场 (标准版退化语义)**: 原策略"始终多空在场"; 标准版受 A 股引擎限制 (股票账户禁做空, 见 4.5) 退化为 **多/平** —— LYSX>0 满仓 ETF、LYSX≤0 持现金. 这是与原策略的**已知偏差**, 已经用户确认.

### 4.5 交易标的 + 空头腿处理 (引擎约束 + 研究叠加方案)

**约束事实**: ① 引擎 `MatrixDataSource` 不能交易指数 (INDX 仅作 benchmark), 需用可交易标的; ② rqalpha 股票账户硬禁做空 (`StockPosition` raise "not supposed to be short"); 做空必须期货账户, 而当前引擎不支持期货 instrument (需 ~7-10 工作日新建期货 DataSource, 属 beta 引擎 P0 大改). 经用户决策:

- **交易标的 = 宽基 ETF**: 信号与执行均在 ETF 自身序列 (close+volume) 上; ETF 经 `stock_fields` 注册为可交易 CS 标的. 实盘即买卖该 ETF, 无跟踪误差中间层 (最忠实可落地形态). 各 ETF 回测自上市日起 (见 SPEC.5.4).
- **标准版 (入库主体, 走 rqalpha 引擎)**: 仅"多/平"长头腿 (本 SPEC.4.1-4.4 定义), 引擎现成、无前视、可标准化.
- **研究叠加 (临时脚本, 不入库、不走引擎)**: backtest 完成后, 额外临时脚本 (`exploration/short_leg_overlay.py`) 简单构建"空/平"股指期货腿 —— `LYSX≤0` 时做空对应股指期货连续合约 (IF/IC/IM, prev_close_ratio 乘法连续), 解析法计算空头收益序列 (空头日收益 ≈ -期货收益 - 费率, 多空切换 round-trip 千3), 再与多头组成"完整多空" (>0 多 ETF / ≤0 空期货) **研究** NAV. 仅供研究观察, **不作为 standard 产物**; 期货腿受合约上市时间限制 (IF 全程 / IC 2015-04+ / IM 2022-07+, IM 前 ≤0 退化持现金).

> **★ 空头叠加结论 (2026-06-17, 与预期相反)**: 解析"多/平"完美复现 rqalpha 标准版 (时点校验通过). **加股指期货空头腿在三标的上全面摧毁价值**: HS300 完整多空 ann -5.4%/Sh -0.11/mdd -70% (vs 多/平 +2.2%/0.22/-40%), CSI500 -4.9%/-0.03/-78% (vs +5.8%/0.41/-45%), CSI1000 +0.5%/0.13 (vs +0.9%/0.14). 原因: A股震荡市里滞后的趋势"看空"信号频繁踩错 (看空时 V 形反弹), 空头放大信号错误 + 翻倍换手成本。**"多/平" (下跌转现金、不做空) 才是最优表达** —— 反向印证平台引擎"只多/平"约束是对的, 空头腿不值得期货引擎大改。空头研究为方向性近似 (展期/基差成本未单列, 对空头略偏乐观, 实际更差)。

### 4.6 前视清单子段 (详见 SPEC.10)

T+1 收盘执行 (信号右移 1 根) / 动态窗口 LY 只用过去 bar / 成交量 volume 为当根已实现值, 无未来泄露.

---

## 5. 数据合约

### 5.1 universe + 数据源

- **universe**: 单标的 × 3 个并行子策略, 各自只交易一只宽基 ETF:
  - 沪深300 → `510300.XSHG` (华泰柏瑞沪深300ETF)
  - 中证500 → `510500.XSHG` (南方中证500ETF)
  - 中证1000 → `512100.XSHG` (广发中证1000ETF; 若上市更早/更流动者优先, 数据构建阶段确认)
- **数据源**: ricequant (ETF 日线 close + volume); 股指期货连续合约 (IF/IC/IM, 仅研究叠加临时脚本用).
- **matrix 构建范式 (用户决策)**: **不**按 ETF 单独建 matrix; 按平台范式**构建全市场 ETF 的同字段面板 matrix** (一个 matrix = 一个字段 × 全部 ETF × date), 策略**按需消费**对应 ETF 列. 产出可复用的全市场 ETF 行情 matrix.

### 5.2 字段映射 (matrix → rqalpha 字段 / 信号计算)

| 用途 (步骤) | rqalpha/计算字段 | matrix unique_name | 状态 | 元数据要点 |
|---|---|---|---|---|
| 撮合 - close + 信号 C | `close` | `ricequant_cn_etf_quote_1d_close` | ✅ | 全市场 ETF (1689 只) **后复权**收盘面板 (biz_date×secucode, .XSHG); 510300 自 2012-05 / 510500 自 2013-03 / 512100 自 2016-11 |
| 撮合 - volume + 信号 V | `volume` | `ricequant_cn_etf_quote_1d_volume` | ✅ | 全市场 ETF 成交量面板 (份); 同上覆盖 |
| 空头腿 (研究脚本) - 期货 close | (临时脚本, 不入引擎) | `ricequant_cn_fut_index_1d_close_continuous` (IF/IC/IM 主连) | **[缺]** | 研究叠加用; 走 `/auto-data:ricequant` 期货连续合约 + matrix; 受合约上市时间限制 |

> **解析规则**: StrategyRunner 从本表提取 rqalpha 标准字段 (close/volume) → `stock_fields` (ETF 注册为可交易 CS). benchmark = 所交易 ETF 自身买入持有 (ETF 非指数代码, 无 CS/INDX 解析冲突, 可直接设 benchmark obid). 全市场面板 matrix 通过 `universe` 限定只加载所需 ETF 列.

### 5.3 数据缺口表

| matrix | 用途 | 缺口 | 补齐路由 | 阻塞阶段 |
|---|---|---|---|---|
| ~~`ricequant_cn_etf_quote_1d_close`~~ | 信号 C + 撮合 | ✅ 已补 (cn_etf_quote_1d post 复权 + contract build) | 完成 | — |
| ~~`ricequant_cn_etf_quote_1d_volume`~~ | 信号 V (量价动能 LY) | ✅ 已补 | 完成 | — |
| `ricequant_cn_fut_index_1d_close_continuous` | 研究叠加空头腿 (临时脚本) | 无期货 matrix | `/auto-data:ricequant` (期货主连) → `/auto-data:matrix` | 仅研究脚本阶段需要, 不阻塞标准版 |

### 5.4 数据局限 (写入前已读相关 matrix .md + 待补字段语义复核)

- **ETF 上市时间 → 各子策略有效区间** (按需消费, 自然截断):
  - 510300 (沪深300ETF): 2012-05 上市 → 覆盖 2015-2025 全区间 ✅
  - 510500 (中证500ETF): 2013-03 上市 → 覆盖 2015-2025 全区间 ✅
  - 512100 (南方中证1000ETF): 2016-11-04 上市 → **中证1000 子策略有效区间约 2016-11 ~ 2025** (~9 年), 此为数据现实, 据实记录不绕道.
- **复权**: ETF 信号需价格连续 (除权跳空会污染 EF/LY), build 时确认采用前复权或后复权; 撮合用对应复权一致.
- **成交量**: ETF volume 单位 (手/份) 补齐后读新 .md 复核, 确认与原公式 VOL 语义一致.
- **期货连续合约**: IF (沪深300期指) 2010-04 全程; IC (中证500期指) 2015-04-16; IM (中证1000期指) 2022-07-22 → **中证1000 空头叠加仅 2022-07 后有效**.

---

## 6. 回测约束声明

**目标模式**: `optimistic`

> **理由**: 标准版交易单一高流动性宽基 ETF, 不涉及个股层面的涨跌停 / 停牌 / ST / 退市 / 拆股. 全约束关闭, 偏差极小且方向已知.

### 6.1 价格约束 (PriceLimitConfig)
- mode: `off`
- **偏差方向 (off 时)**: 宽基 ETF 极少触及 ±10% 板, 偏差可忽略 (略偏乐观).

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)
- suspension.mode: `off`
- volume_limit_pct: `None`
- slippage_bps: `0`
- **偏差方向 (off 时)**: 头部宽基 ETF 流动性充足、极少停牌; 单边全仓进出冲击成本主要由滑点体现, 此处置 0 略偏乐观, 真实冲击由 align 阶段定性评估.

### 6.3 universe 过滤 (STConfig + DelistConfig)
- st.mode: `off`
- delist.mode: `off`
- **偏差方向 (off 时)**: 宽基 ETF 不存在 ST/退市, 无偏差.

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)
- dividend.mode: `off`
- split.mode: `off`
- **偏差方向 (off 时)**: 用前复权 ETF 序列已隐含分红再投/除权调整, 不再单独建模事件, 无重复.

### 6.5 commission 设置
- 交易费率: 平台铁律 (CLAUDE.md P13) — 单边千 1.5 (0.0015), 买卖对称、含印花税、纯比例, round-trip = 0.003.
- 落地: `RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入, **SPEC 不声明 commission_multiplier**.
- 与现实偏差: ETF 实际费率 (佣金万0.5 单边 + 无印花税) **低于**铁律 30bps round-trip → 本策略费率口径**偏保守** (高估成本), 对趋势策略是更严格的检验, 可接受.

---

## 7. rqalpha 集成

### 7.1 Strategy 类骨架

```python
from quant_core.strategy.strategy_base import StrategyBase

class _LiangyiSixiangBase(StrategyBase):
    """两仪四象自适应趋势择时 — 多/平长头版 (标准, 走引擎). 子类指定 ETF."""
    OBID = None          # 子类覆盖: 交易 ETF
    N1 = 10              # 网格搜索定版后覆盖
    N2 = 20

    def init(self, context):
        context.obid = self.OBID
        context.warmup = self.N1 + self.N1 + (self.N1 + 13) + 5   # EF/EMA/MER 充分预热

    def handle_bar(self, context, bar_dict):
        from rqalpha.apis import order_target_percent, history_bars
        # 取截至 D-1 的 close/volume (右移 1 根 → T+1 收盘执行), 计算 LYSX
        lysx = self._compute_lysx(context)   # 见 prepare() 注入的纯函数
        if lysx is None:                      # warmup 不足
            return
        target = 1.0 if lysx > 0 else 0.0
        order_target_percent(context.obid, target)

class Strategy(_LiangyiSixiangBase):          # 主类 = 沪深300ETF 实例
    strategy_code = "LIANGYI_SIXIANG_CTA_HS300_V1"
    tags = {"category": "timing", "horizon": "D", "asset": "fund", "turnover": "mid"}
    OBID = "510300.XSHG"
```

> 子策略 CSI500 / CSI1000 见 SPEC.8 (同 strategy.py 内并列 Strategy 子类).

### 7.2 handle_bar 频率
- frequency: `1d` (当前 MatrixDataSource 唯一支持; handle_tick 不可用).
- 调 `history_bars`: 是 — `history_bars(obid, warmup+MER_MAX+2, "1d", fields=["close","volume"])`, 内部右移 1 根取截至 D-1 的序列.

### 7.3 调仓时点
- handle_bar 内逐日自判 (不依赖 scheduler mod): 每根 bar 计算 `LYSX`, 与当前持仓方向不一致才下单 (减少无谓换手).
- 时点遵循 SPEC.4.4: 信号用截至 D-1 序列, 当根 D 收盘撮合 → T+1 收盘调仓.

### 7.4 下单 API
- `order_target_percent(obid, 1.0 | 0.0)` — 全仓进出单一 ETF, 目标权重式 (自动算差额下单).

### 7.5 RQAlphaPlusRunner.run() 参数

```python
result = Strategy().run(
    start_date="2015-01-01",
    end_date="2025-12-31",
    initial_cash=1_000_000,
    benchmark="510300.XSHG",        # ETF 自身买入持有 (无 INDX 冲突)
    universe=["510300.XSHG"],       # 子策略各自单 ETF
    frequency="1d",
    matching_type="current_bar",
    use_flat_rate_cost=True,        # P13 单边千1.5
    validate_cash=True,             # 多/平不做空, 现金风控保留
    stock_fields={"close": "ricequant_cn_etf_quote_1d_close",
                  "volume": "ricequant_cn_etf_quote_1d_volume"},
    constraints=None,               # optimistic 全关
)
```

> **context 状态**: rqalpha 注入 `portfolio` / `now` / `universe`; 自定义 `context.obid` / `context.warmup` 在 init 写入. 信号纯函数由 construct 的 prepare() hook 注入 (零数据耦合).

---

## 8. 策略集声明

单 strategy.py 内含 **3 个 Strategy 子类** (同一两仪四象方法 × 3 个宽基 ETF), 触发多策略声明:

| 标识符 | strategy_code | 中文名 | category | OBID (交易 ETF) | benchmark | 一句话用途 |
|---|---|---|---|---|---|---|
| `hs300` (主类 `Strategy`) | `LIANGYI_SIXIANG_CTA_HS300_V1` | 两仪四象·沪深300择时 | timing | `510300.XSHG` | 510300 买入持有 | 大盘蓝筹趋势择时 |
| `csi500` | `LIANGYI_SIXIANG_CTA_CSI500_V1` | 两仪四象·中证500择时 | timing | `510500.XSHG` | 510500 买入持有 | 中盘成长趋势择时 |
| `csi1000` | `LIANGYI_SIXIANG_CTA_CSI1000_V1` | 两仪四象·中证1000择时 | timing | `512100.XSHG` | 512100 买入持有 | 小盘高波趋势择时 (2016-11 起) |

**约束**: 主类命名 `Strategy` (= hs300); 3 子类共享 author=panyue / 共用 `_LiangyiSixiangBase` 信号逻辑, strategy_code 全局唯一; N1/N2 各 ETF 独立网格定版 (可不同).

---

## 9. 回测区间与预期

- 起止时间: 2015-01-01 ~ 2025-12-31 (各 ETF 自上市日起, 中证1000 约 2016-11 起; SPEC.3 `start_date`/`end_date` 为机读源)
- 初始资金: 1_000_000
- benchmark: 各子策略对应 ETF **买入持有** (510300/510500/512100).
- 预期 Sharpe: 0.3 ~ 1.0 (单标的日频趋势择时, 网格定版后取稳健区间中值)
- 预期 maxdd: 20% ~ 45% (趋势策略震荡市回撤显著)
- 预期 turnover: 3 ~ 12 (年化双边; 双重平滑信号翻仓不频繁, 震荡市偏高)
- 预期 annualized_return: 3% ~ 18%
- **核心检验标的**: 不是绝对收益高低, 而是**择时是否跑赢买入持有** (超额夏普/卡玛为正) + **多空叠加研究结果**是否显著优于纯多头 (验证空头腿价值).

> **★ 实测结论 (定版 N1=12/N2=20, 2015-2025)**: 见 `exploration/overlay_results/_overlay_summary.csv`.
> - **多/平 (标准入库版)**: 三标的均显著**降低回撤** (HS300 -40% vs 买入持有 -45%; CSI500 **-45% vs -63%**; CSI1000 -42% vs -51%); CSI500 **风险调整后跑赢买入持有** (Sh 0.41>0.32, ann 5.8%>5.1%); HS300/CSI1000 收益略低于买入持有但回撤更小 (防御型择时).
> - **完整多空 (研究, 不入库)**: 三标的全面劣于多/平 (空头腿摧毁价值, 见 SPEC.4.5). 验证**该信号在 A股指数上无做空 alpha**.
> - **定性**: 两仪四象在 A股宽基上是**防御型趋势择时** (降回撤为主, 非增强收益), 最佳用法为"多/平"; CSI500 适配性最好.

> **无中间锚点**: `来源类型 = self_designed`, 原公式无回测数值, 故不设原文锚点; 以"超额买入持有"为对齐基准, 由 align(full) 阶段判定.

---

## 10. 前视偏差清单

- [ ] **T+1 持仓时序 (P13)**: 信号 `LYSX[T0]` 用截至 T0 收盘序列算, 执行在 T0+1 收盘; handle_bar 内对 history 序列**右移 1 根** (用截至 D-1 数据), 当根 D 收盘撮合, 严禁用当日 D 的 close 算信号又当日成交.
- [ ] **调仓时点 / 信号日定义**: 每根 bar 用 `context.now` 触发, 信号源仅含已完成 bar (D-1 及以前); 不引用未来月/未来 bar 信息.
- [ ] **未来收益对齐**: `LY` 累加 `(C[i]-C[i-1])*V[i]` 仅在 `i ≤ t` 的过去窗口; `MER[t]` 由 `EFMA[t]` (过去 EMA) 决定; 全链不含 `shift(-k)` 类未来项.
- [ ] **EMA / 动态窗口 warmup**: 前 `warmup` 根 bar (≈3×N1 + MER_MAX) 信号未收敛, 期间不交易 (返回 None), 避免冷启动伪信号污染早期回测.
- [ ] **成交量同步性**: `V[i]` 为当根已实现成交量, 与 `C[i]` 同 bar, 无跨期错配; volume matrix 补齐后须读 .md 确认对齐方式 (ann==biz=date).
- [ ] **研究叠加空头腿**: 临时脚本的期货空头 PnL 用期货连续合约**当根收盘后**确定的方向 + 次日收益, 同样遵循信号右移, 不得用未来期货收益反推方向.
