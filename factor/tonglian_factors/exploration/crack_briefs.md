# 通联未破列 — 分组破解任务书 (2026-11-23)

> 上游: `factor/panyue/tonglian_factors/SPEC.md` §13 (尤其 13.5 ~ 13.9 已确认口径) · 下游: 主会话把各组结果并入 `data/pipeline/sources/ugreen/l2_cagg/der.py` / 分钟线管线与 SPEC

三组互不依赖, 可分别交给独立会话 (或子代理)。**同时最多跑两组** (第一层全历史构建在后台占着 NAS 带宽和约 14 GB 内存)。
建议顺序: B + C 先跑, A 等其中一组结束或第一层建完再跑。

---

## 三组共用的约束 (每份任务书都要带上)

- **目标**: 对每个列找到公式, 使其与通联真值在可用真值日上的「逐日截面秩相关中位数」≥ 0.95 (= 复现); 0.80 ~ 0.95 记「近似」; 每列试 3 个以上实质不同的假设仍 < 0.80 就停, 写清卡点和证据, 记「未破」。
  覆盖面要求: 至少 6 个真值日、跨 ≥ 2 个月、沪深两市都要有 (沪市逐笔委托 2021-07-23 前不存在)。比较一律看 |ρ| (通联部分列符号相反)。
- **只读不改**: 不改 `data/pipeline/sources/ugreen/l2_cagg/*.py`、`der.py`、`SPEC.md`、`exploration/factor.py`、`matrix/` 下任何类、`.data/raw/derived/` 下任何产出。合并由主会话做。
- **产出两件**:
  1. `exploration/crack_<组名>.py` — `FORMULAS = {列名: (状态 ok/partial/todo, 秩相关中位数, 计算函数或 SQL 字符串)}`, 函数输入用实验台现成的数据结构 (见下), 能直接被主会话照搬;
  2. `rounds/r6/align/crack_<组名>.csv` — 列: `col, status, median, min, days, formula_cn (中文口径一句话), needs (若需第一层新增字段, 写清字段定义与原始列), note`。
- **资源**: 不并发起子进程/子代理; DuckDB `SET memory_limit='3GB'; SET threads=2`; 重查询前看 `sysctl -n kern.memorystatus_level`, < 25 就等; NAS 最多再取 2 天原始 7z (每天 1~3 GB), 优先用本地已有数据。
- **通联口径已知坑** (SPEC §13.5 / 13.9): 分钟收益 = 单根 收盘÷开盘−1; 时段 `[a,b]` 两端都含; 峰度 = 四阶中心矩 ÷ 方差 (非标准化); 特质收益 = 对流通市值加权市场分钟收益回归残差; 主动方 = 买卖委托号较大的一侧; 大小单按「该委托当日累计成交额」分档 (小 < 4 万 / 中 4~20 万 / 大 20~100 万 / 特大 ≥ 100 万); 开盘成交量 = 截至 09:30:01 前累计成交; 通联竞价时钟比本地快照晚约 25 秒且不固定; 量纲提示 (「乘以1e4」等) 在字典里。
- **真值与字典**: 真值 `.data/tmp/tonglian_truth/{HF_DAILY_DER_TABLE_1..9, HF_DAILY_AUCTION_TABLE, EQU_H2L_FACTOR_T1..4}.parquet` (只能拿来对照, 不能当输入);
  字典 `~/Downloads/tonglian/_unpacked/x/tonglian_sample/HF_DAILY_DER_INFO.csv` (列名 / 表 / 分类 / 计算时段 / 数据层 / 量纲) 与 `EQU_H2L_FACTOR_INFO*.csv` (H2L 中文名)。
- **本地第一层** (`.data/raw/derived/cn_eq_stock_l2c_*/<yyyymmdd>.parquet`, 字段说明见 `data/pipeline/sources/ugreen/l2_cagg/README.md`): 已建的真值月 = 202001 · 202011 · 202103 · 202205 · 202207 · 202301 · 202405 · 202406 (部分) · 202409 (部分); 202503 未建。
- 规范: 中文回复; 在项目根运行脚本 (`.venv/bin/python3`); 测试脚本只放根目录 `tests/`; 不提交 git; 不用 AskUserQuestion, 遇到需要拍板的写进 csv 的 note 交主会话。

---

## A 组 — 快照 / 集合竞价类 (34 列)

**列**: CROWD_FFTV20_3S · CROWD_FFTV5 · CROWD_FFTV50 · BREAK_LEVELS · BEHAVIOR_SENTIMENT (现 0.74) · VOLUME_RATIO_AUCTION · STAGE_TWO_LAST_UP · STAGE_TWO_LAST_DOWN · STAGE_ONE_COMMISSION · STAGE_TWO_COMMISSION · STAGE_TWO_LEAVE_RATIO · LAST_QUARTER_MINUTE_RET · OVERNIGHT_RET_BM · OVERNIGHT_RET_IND_1ST / 2ND / 3RD · RET_PRED · RET_PRED_0935 · CORR_PM · CORR_PV · CORR_PVPM · HP_DEAL_RATIO · HP_VOL_RATIO · LP_APB_RATIO · SPREAD · GAMMA_BIAS · OPEN_COM_MEAN · AFTERNOON_COM_STD · OPEN_COM_SKEWNESS · CLOSE_COM_CORR · REVERSE_APT_CUT; H2L: MPB (0.51) · MPC_MAX (0.80) · MPC_SKEW (0.48)。

**数据**:
- 原始 3 秒十档快照 1 天: `.data/tmp/tonglian_lab/raw3s_20201116.parquet` (wind time price cumvol cumamt n high low open preclose ap1..10 av1..10 bp1..10 bv1..10, 价格已是元);
  需要更多天时用 `snap.archive(date)` 取 7z, `7zz x -so <7z> '<日期>/*/行情.csv'` 解出, 列定义照 `l2_cagg/snap.py` 的 `COLS` (2020-01 66 列 / 2021 起 67 列, 价格 ÷ 1e4)。
- 第一层快照表: `cn_eq_stock_l2c_snap_min` (股票×分钟摘要) / `snap_auc` (竞价期每张快照: 虚拟价 / 一档量 / 二档量 / 累计量额) / `snap_day` (关键时点价)。
- 实验台: `exploration/snap_lab.py` (`S.day(日期)` → 分钟矩阵 + 日字段 + 竞价长表; `S.score(列名, 函数)` → 对真值逐日秩相关)。
- 行业 / 基准类 (OVERNIGHT_RET_IND_*, _BM): 行业用本地 matrix (申万 / 中信一级, 先读同名 `.md`), 基准先试沪深300 / 中证全指 / 全市场等权。

**提示**: MPB = 成交价相对中间价偏离 (Mid-Price Basis) 类; MPC = 中间价变化率; CROWD_FFTV* 名字像「频域 / 快速傅里叶」在 3 秒 / 5 / 20 / 50 窗口上的拥挤度; HP / LP = 高价 / 低价位成交; *_COM_* 可能是「成交额 / 委托」的组合量; 竞价 COMMISSION / LEAVE_RATIO 多半是竞价期委托量与未成交量 (二档量)。

---

## B 组 — 逐笔成交 / 逐笔委托类 (45 列)

**列**: 逐笔成交: RL_LONG_ORDER_RATIO · RL_OBC_ORDER_RATIO · AFH_OPEN · AFH_CLOSE · BUY_LAMBDA · SELL_LAMBDA · NET_INFLOW_L_RATIO_L · MOM_L_LARGE_ORDER · SELL_SUB_BUY · ORDER_RATIO_L · NET_BUY_CONCENTRATE · TRADE_IMB_ISOLATE · TRADE_IMB_FOLLOW (现 0.67) · NORMAL_BIG_BUY_RATIO · NORMAL_BIG_BR_OPEN · BIG_BUY_RATIO · BB_SB_BS_LS · BB_SB_BS_SS · BB_SB_SS_LS · SB_SB_BS_LS_BFC · SB_SB_SS_LS · SHORT_B_LONG_S_1P0 · BIGBUY_1P0_AFO · BIG_B_BIG_S_1P0_AFO · BIG_B_BIG_S_1P0_BFC;
成交 + 分钟线: LIQ_ELAS · BUY_RATIO_L_TRANS_O · NET_BUY_RATIO_L_TRANS_O · INTENT_INT_TRANS_O · NET_ACTIVE_INT_TRANS_O;
逐笔委托: LMS · MEMO_SKEW · MEMO_KURT (现 0.40) · TRIX · TOX · EARLY_BUY_SELL_RATIO (现 0.68) · RET_OPEN_2AL1;
主动买入率: ACTIVE_BUY_RATIO_INTRA · BUY_ACTIVE_RATE · SELL_ACTIVE_RATE (现 0.70, 委托号法判主动方在这三列上不对);
近似待提升: BIGBUY_BIGSELL_1P0 (0.86) · BUYSELL_SHEET (0.87) · BUY_RATIO_L / SELL_RATIO_L / NET_BUY_RATIO_L (0.85)。

**数据**:
- 全量逐笔委托 2 天: `.data/tmp/tonglian_lab/ord7z_20240520.parquet` / `ord7z_20230113.parquet` (wind time oid ty side price qty; 价格万分之一元, > 1e12 = 深市市价单无价格; 沪市 ty: A 新增 / D 撤单; 深市 ty: 0 限价 / 1 市价 / U 本方最优);
  委托级合成表 `ordx_<日>.parquet` (每委托一行: 成交额 / 量 / 笔数 / 作为主动方的量额 / 首末成交时刻 / 撤单量, 来自 al2 配对, **缺全天未成交未撤的挂单**) — 用法见 `exploration/order_lab.py` 顶部说明。
- 全量逐笔成交: 本地没有原样存档, 需要时用 `l2_cagg/flow.py` 的 `extract(7z, 日期, "逐笔成交", 输出)` 从 7z 解 (先 `snap.archive(日期)` 拷到本地), 最多 2 天。
- 第一层逐笔表: `flow_min` (股票×分钟×方向 新增 / 撤单 / 主动成交) · `ord_size` (粗时段×方向×委托金额档) · `trd_pair` (粗时段×主动方×买方委托档×卖方委托档 的成交) · `flow_day`。大单族若能用 `trd_pair` 的分档表达, 优先这样写 (主会话可直接接入第二层)。

**提示**: 大单族此前按「成交份额」穷举最高 0.53 —— 需改按**委托级**定义大单 (委托金额 / 委托累计成交额 / 原始委托量), 并试「大单 = 当日该股委托额分位数」与绝对门槛两种; 1P0 后缀疑为 1.0 倍标准差门槛, AFO / BFC 疑为 after open / before close 时段;
LAMBDA 类试 Kyle λ (分钟收益对带符号成交额回归斜率); TOX 试 VPIN (按成交量分桶的买卖失衡均值); TRIX 试三重指数平滑。

---

## C 组 — 分钟线类 + H2L 低一致度 (34 列, 另 8 列依赖 B 组)

**列**: DER 分钟线: ACTIVE_SELL_OPEN · ACTIVE_BUY_CLOSE · REVERSE_STRUCTURE · VARIANCE_RATIO · TCV_L · VWPIN · INTRADAY_MOMENTUM (0.66) · DP_POS_P_CORR / DP_NEG_P_CORR (0.73);
H2L (< 0.80): APD_STD · MIN_VOL_KURT_STD · AR_V_CORR · CDPP · DPN_P_CORR · DPP_P_CORR · V_AR_CORR · VWCS · BUY_ILLIQ · SELL_ILLIQ · RESILIENCY · TR_PURE_1H / 3H / 4H / REFORM · RET_APT_C · RET_HVOL_REV · GMM_DMEAN · GMM_MEAN · SMART_MONEY · MINTVAL_MTS · MINTVAL_QUA · MINTVAL_SKEW · SECTVAL_KURT · OVAL_MBSR。
(APT_* / INF_* / *_INTENT_* / NET_BUY_POWER_OPEN 依赖 B 组的逐笔列, 本组先跳过, 只记录依赖。)

**数据**:
- 米筐 1 分钟线 (开高低收量额 + 笔数, 2020~2021 笔数基本为空): 实验台 `exploration/der_lab.py` 的 `Lab` (6 个抽样日缓存 `m1_<日>.parquet`; `Lab.day(日)` / `Lab.score(列, 函数)`), 现成公式与辅助函数 `data/pipeline/sources/ugreen/tonglian_der/formulas_min.py` (照它的写法补)。
- H2L: 现成的 DER 全量 matrix (`ugreen_cn_eq_stock_h2lder_1d_*`, 读前看同名 `.md`) 与 `exploration/h2l_lab.py` (10 个采样月逐日候选日值 → 滚动 → 对 H2L 真值); 已有对应表与交叉搜索结果 `rounds/r6/align/h2l_best.csv` / `h2l_xsearch.csv`。
- H2L 先试「对应 DER 的 20 日均值 / 标准差 / 偏度 / 峰度 / 10 日窗」, 再试日值本身换定义 (以 `D_` 前缀登记, 同 SPEC §13.8)。

**提示**: TR_PURE_* = 剥离某种成分后的「纯净换手」(第 2 小时版已对上, 照它推其余三个); MINTVAL / SECTVAL / OVAL 疑为「分钟 / 时段 / 隔夜成交额」的矩; GMM_* 可能真是对分钟收益拟合两成分高斯混合 (先看真值分布是否离散); RESILIENCY 试价格冲击后回复速度 (半衰期)。

---

## 给会话 / 子代理的开场指令 (复制即用, 把 X 换成 A / B / C)

```
在 AlchemistQuantHub 项目根目录工作。先读 CLAUDE.md、factor/panyue/tonglian_factors/SPEC.md 的 §13 (13.5~13.9),
再读 factor/panyue/tonglian_factors/exploration/crack_briefs.md 的「三组共用的约束」与「X 组」两节, 按其执行:
逐列反推通联公式, 产出 exploration/crack_X.py 与 rounds/r6/align/crack_X.csv。只读不改管线 / SPEC / factor.py;
不并发起子进程或子代理; 不提交 git; 全部完成后用中文给出: 复现 / 近似 / 未破 各几列, 未破列的卡点一句话。
```
