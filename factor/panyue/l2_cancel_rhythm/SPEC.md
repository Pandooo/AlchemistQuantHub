# SPEC — l2_cancel_rhythm

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `L2CR_M3_RATIO_N5`
> - **factor_name**: `撤单节奏·三倍数秒占比·5日`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `liquidity`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `整数秒撤单占委托总数的比例, 度量机构算法拆单的三秒节拍强度`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `self_built`
> - **来源报告**: 无 (基于自有 level2 数据的实证观察)
> - **文献ID**: 无
> - **因子族**: 无 (查重已确认: `buyback_cancel_intensity` 为股份回购注销, `ht_fullfreq_chip` 仅在数据描述中提及逐笔语义, 均非同源)
> - **风格预分类**: 微观结构 / 订单流 / 交易行为
> - **架构路径**: `single_stage`
> - **架构依据**: 计算拓扑为 `matrix (每标的每日各整数秒撤单笔数 + 委托总数) → calc() 内聚合+平滑+标准化 → score`, 单层, 中间结果 (三档聚合值) 是临时变量, 不被其他因子引用, 不满足 matrix_derived 三条件

---

## 1 来源

**自研因子, 无研报。** 因子假设来自对自有 level2 数据的实证观察。

| 项 | 内容 |
|---|---|
| 类型 | self_built |
| 提出人 | panyue (2026-09-10) |
| 实证依据 | 本 SPEC §2 与 §4.1 引用的全样本统计, 由 agent 于 2026-09-10 在 204.9 亿条撤单对上完成 |
| 数据自建 | 上游 `cn_eq_stock_l2_unknow_cancel_pair` 数据集由本项目自建 (见 `data/pipeline/sources/ugreen/l2_cancel_pair/`), 非外部供应商产品 |
| 复现起止 | 2025-01-02 ~ 2026-03-31 (299 个交易日, 受上游 level2 加工覆盖限制) |
| 暂停推进 | 否 |
| 是否废弃 | 否 |

### 1.1 实证观察 (因子假设的事实基础)

全样本 204.9 亿条撤单对 (299 交易日 × 6671 标的), 按撤单间隔统计:

| 观察 | 数值 | 说明 |
|---|---|---|
| 时间戳真实分辨率 | **10 ms** | 间隔对 10 取模恒为 0 (占比 100%)。**1 ms 直方图是分辨率假象**, 一切统计按 10ms 格点 |
| 3 的倍数秒尖峰 | **9.8x** (3/6/9/12/15/30 秒, 单点 9.0–12.2x) | 相对邻域基线 (该点前后 50–250ms 内各格计数的中位数) |
| 5 秒尖峰 | **10.8x** (深市 14.5x / 沪市 7.7x) | 唯一挤进高档的非 3 倍数 |
| 其他整数秒 | **4.3x** (1/2/4/7/8/10/11/20 秒, 单点 3.4–5.4x) | 对照组 |
| 整数秒撤单占比 | 1~10 秒合计占全部撤单 **1.91%**, 占 10 秒内撤单 **4.91%** | 信号载体的样本体量 |
| 双市场一致性 | 沪深各自都显现同一结构 | 非单市场artifact |

---

## 2 经济逻辑

**市场低效来源**: 机构的投资与交易职能分离 —— 投资经理负责发现价值, 交易员负责在合规约束下把单子下完。交易员的手法高度依赖经验与内部规范, 一旦成型不轻易变动。大多数机构交易台以 L1 行情驱动算法, 而 **L1 快照的推送间隔是 3 秒**: 算法拆单提交后, 每 3 秒检查一次成交进度与市场状态, 必要时撤单重下。这使得「撤单发生在下单后整 3 秒倍数」成为机构算法参与的可观测印记。

**因子推断**: 一只标的当日在 3 倍数秒上的撤单越密集, 说明当日有越多受纪律约束的算法资金在该标的上执行拆单; 这类资金的建仓/减仓方向带有信息, 会在随后的价格中体现。

**为何持续**:
1. 交易台的执行规范是流程性资产, 变更需要合规与风控评审, 换代周期以年计
2. L1 行情的 3 秒推送频率是交易所侧的固定设施, 短期不会改变
3. 该信号需要逐笔 level2 数据重建订单簿才能观测, 数据门槛高 (本项目自建该数据集耗时约 13 小时机时), 不易被广泛套利

**何时失效**:
1. 机构普遍升级到逐笔行情驱动 (L2/逐笔委托) 后, 3 秒节拍消失
2. 交易所改变行情推送频率
3. 该模式被广泛认知后, 反向利用 (故意在整数秒撤单制造噪声)
4. **[历史经验注入 #35]** 若因子实为活跃度代理, 则会呈现「小盘禁锢」: 宽域 IC 高但在大中盘指数域内归零甚至转负

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `int_seconds` | 纳入统计的整数秒集合 | 秒 | `1..10` | 上界 10 秒由用户指定; 上游数据实际记录到 30 秒 | [假设] 用户指定 |
| `agg_m3` | 3 的倍数聚合口径 | — | `{3, 6, 9}` | 10 秒内的 3 的倍数 | [假设] 用户指定 |
| `agg_nm3` | 非 3 倍数聚合口径 | — | `{1,2,4,5,7,8,10}` | 按用户原文**含 5 秒** | [假设] 用户指定 |
| `agg_s5` | 5 秒单独口径 | — | `{5}` | agent 依实证增补 (10.8x 与 3 倍数同级) | [假设] agent 依实证增补 |
| `smooth_n` | 日均平滑窗口 | 交易日 | `[1, 5, 10]` | N=1 即不平滑 | [假设] 用户指定 |
| `denominator` | 占比口径的分母 | 笔 | 当日委托总数 `orders` | 见 §4.4 消融 D1 | [假设] 用户裁定 |
| `standardize_group` | 截面标准化的分组键 | — | 笔数路=全市场; 占比路=**交易所** | 见 §4.4 消融 D2 | [假设] agent 依实证, 用户知情 |
| `min_orders` | 参与占比计算的最小委托数 | 笔 | `100` | 分母过小则占比数值不稳 | [假设] |
| `dir_kind` | 方向拆分构造集合 | — | `{NET, IMB, BUY, SELL}` | NET=买撤−卖撤; IMB=(买撤−卖撤)/(买撤+卖撤); BUY/SELL=单侧笔数 | [假设] 用户裁定 (2026-09-11, 三种构造全选) |
| `min_dir_cancels` | 参与失衡比计算的最小买+卖撤单数 | 笔 | `20` | 分母过小则失衡比数值不稳 | [假设] |

---

## 4 因子定义

### 4.1 数学公式

对标的 $i$ 在交易日 $t$:

**笔数路 (CNT)**:
$$\text{raw}_{i,t}^{(A)} = \sum_{s \in A} C_{i,t,s}, \quad A \in \{\{3,6,9\}, \{1,2,4,5,7,8,10\}, \{1\}, \{10\}, \{5\}\}$$

其中 $C_{i,t,s}$ = 标的 $i$ 在日 $t$ 撤单间隔**恰好等于** $s \times 1000$ 毫秒的撤单笔数。

**占比路 (RATIO)**:
$$\text{raw}_{i,t}^{(A)} = \frac{\sum_{s \in A} C_{i,t,s}}{O_{i,t}}, \quad O_{i,t} \ge \text{min\_orders}$$

其中 $O_{i,t}$ = 标的 $i$ 在日 $t$ 的委托总笔数。$O_{i,t} <$ min_orders 时该 (i,t) 置 NaN。

**平滑**: $\text{sm}_{i,t}^{(A,N)} = \frac{1}{N}\sum_{k=0}^{N-1} \text{raw}_{i,t-k}^{(A)}$ (N=1 即恒等)

**标准化** (截面 z-score, 分组键 $g$):
$$\text{score}_{i,t} = \frac{\text{sm}_{i,t} - \mu_{g(i),t}}{\sigma_{g(i),t}}$$
笔数路 $g \equiv$ 全市场; 占比路 $g =$ 标的所属交易所 (SH / SZ)。

### 4.2 伪代码

```
输入: 12 个 matrix (intsec01..intsec10, order_count, cancel_count), 频率 D
1. cnt[A] = sum(intsec_s for s in A)                  # 按聚合口径求和
2. if 统计量 == RATIO:
       raw = cnt[A] / order_count
       raw[order_count < min_orders] = NaN            # 分母过小置空
   else:
       raw = cnt[A]
3. sm = raw.rolling(N, min_periods=N).mean()          # 只用 t 及之前, 无 center
4. if 统计量 == RATIO:
       score = groupby(exchange).transform(zscore)    # 分交易所截面标准化
   else:
       score = zscore(sm, axis=1)                     # 全市场截面标准化
5. 返回 score  (index=date, columns=symbol)
```

### 4.3 时间对齐

- $C_{i,t,s}$ 与 $O_{i,t}$ 均为**日 $t$ 收盘后**才完整可得的当日统计量, 不含任何未来信息
- 平滑窗口 `rolling(N).mean()` 只取 $t$ 及之前的 $N$ 个交易日, `center=False`, 无 `shift(-k)`
- T 时刻可用: 所有 ann_date ≤ T 的日频统计。上游 matrix 的 `ann_date == biz_date == 交易日`
- 信号在 T 日收盘后生成, 按 P13 于 **T+1 收盘**调仓 (`entry_lag=1`)

### 4.4 口径歧义消融

| # | 歧义点 | 备选 | 选定 | 理由 |
|---|---|---|---|---|
| D1 | 占比的分母 | (a) 当日委托总数 (b) 当日撤单总数 (c) 10 秒内撤单数 | **(a) 当日委托总数** | 用户 2026-09-10 裁定。★ 代价见 D2 |
| D2 | 占比路的标准化分组 | (a) 全市场 (b) 分交易所 | **(b) 分交易所** | 沪市 `orders` 只含进簿委托、深市为全量 —— 实测撤单率沪市中位 43.83% vs 深市 26.37%, 且**分布几乎不重叠** (沪 p25 37.4% > 深 p75 32.1%)。全市场标准化会让排序几乎完全由「是不是沪市股」决定, 因子退化成交易所哑变量。笔数路不受此影响 (撤单两市均全量观测) |
| D3 | 5 秒的归属 | (a) 并入非 3 倍数 (按用户原文) (b) 单独成路 | **两者都保留** | 用户原文的 `NM3` 含 5 秒, 予以保留; 同时增设 `S5` 独立一路, 因实证 10.8x 与 3 倍数同级, 混入对照组会稀释纯净度。分析时可用 `NM3 − S5` 得到纯净对照 |
| D4 | 「整数秒」的容差 | (a) 恰好 N×1000ms (b) N×1000±10ms | **(a) 恰好** | 时间戳分辨率即 10ms, 尖峰是单格 delta, 无需容差窗 |
| D5 | 平滑的最小样本 | (a) min_periods=1 (b) min_periods=N | **(b) N** | 避免开头 N-1 日用不足窗口产生量纲不可比的值 |

### 4.5 代码方向声明

| 场景 | SPEC 描述 | 库默认 | 代码显式声明 |
|---|---|---|---|
| 因子方向 | 高分 = 3 倍数秒撤单更密集 | — | `direction="high"`, 不取负号 |
| 平滑窗口 | 只用过去 N 日 | `rolling` 默认 center=False | `code: .rolling(N, min_periods=N).mean()` (显式不 center) |
| 截面标准化 | 按日在横截面上做 | — | `code: axis=1` (按行=按日) |
| 时序 shift | 因子值不做任何前移 | — | `code: 无 shift; 建仓延迟由 entry_lag=1 承担` |

### 4.6 方向拆分定义 (2026-09-11 追加, 用户裁定)

撤单配对明细记录了每笔撤单的方向 (`direction` +1 = 买单撤单, −1 = 卖单撤单); 整数秒计数表按方向拆成 `sec_XX_buy` / `sec_XX_sell`, 买 + 卖 = 原 `sec_XX` (逐值验证)。实证 (2025-01-02 全市场): 3 秒撤单里买单占 53.9%, 10 秒撤单买卖各半 —— 3 秒节拍偏买方。

对每个聚合口径 A (§6.1 五路), 令 `B_t = Σ_{s∈A} sec_s_buy`, `S_t = Σ_{s∈A} sec_s_sell`:

| 构造 | 原始量 | 平滑 | 标准化 | 方向 |
|---|---|---|---|---|
| `NET` 净方向 | `B_t − S_t` | 过去 N 日均值 (min_periods=N) | 全市场截面 z-score (post_processing) | 高分 = 买单撤单相对更多 |
| `IMB` 买卖失衡 | `(B_t − S_t)/(B_t + S_t)`, `B_t + S_t < min_dir_cancels` → NaN | 同上 | 同上 | 同上 (已剥掉总量) |
| `BUY` 买撤笔数 | `B_t` | 同上 | 同上 | 高分 = 买单撤单多 |
| `SELL` 卖撤笔数 | `S_t` | 同上 | 同上 | 高分 = 卖单撤单多 (方向含义留待回测判读, 不预设取负) |

四种构造均只用买/卖撤单笔数 (两市全量观测), 不用委托总数分母 (占比路在六域回测中弱于笔数路, 用户 2026-09-11 判定), 故不需要分交易所标准化。

---

## 5 数据合约

### 5.1 Dependency 声明

**12 个 matrix 已于 2026-09-10 建成** (`matrix/ugreen/l2_cancel_rhythm.py`, 形状 299 × 6671, 与 raw 逐值对账一致; 列键为池内统一的 `000001.XSHE` 形式)。

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 状态 |
|---|---|---:|---|---|---|---|
| `intsec01` | `ugreen_cn_eq_stock_l2cancel_1d_intsec01` | 10 | D | ann=biz=交易日 | 缺日不填充 | 已建 |
| `intsec02` | `ugreen_cn_eq_stock_l2cancel_1d_intsec02` | 10 | D | 同上 | 同上 | 已建 |
| `intsec03` | `ugreen_cn_eq_stock_l2cancel_1d_intsec03` | 10 | D | 同上 | 同上 | 已建 |
| `intsec04` | `ugreen_cn_eq_stock_l2cancel_1d_intsec04` | 10 | D | 同上 | 同上 | 已建 |
| `intsec05` | `ugreen_cn_eq_stock_l2cancel_1d_intsec05` | 10 | D | 同上 | 同上 | 已建 |
| `intsec06` | `ugreen_cn_eq_stock_l2cancel_1d_intsec06` | 10 | D | 同上 | 同上 | 已建 |
| `intsec07` | `ugreen_cn_eq_stock_l2cancel_1d_intsec07` | 10 | D | 同上 | 同上 | 已建 |
| `intsec08` | `ugreen_cn_eq_stock_l2cancel_1d_intsec08` | 10 | D | 同上 | 同上 | 已建 |
| `intsec09` | `ugreen_cn_eq_stock_l2cancel_1d_intsec09` | 10 | D | 同上 | 同上 | 已建 |
| `intsec10` | `ugreen_cn_eq_stock_l2cancel_1d_intsec10` | 10 | D | 同上 | 同上 | 已建 |
| `order_count` | `ugreen_cn_eq_stock_l2cancel_1d_order_count` | 10 | D | 同上 | 同上 | 已建 ★分母 |
| `cancel_count` | `ugreen_cn_eq_stock_l2cancel_1d_cancel_count` | 10 | D | 同上 | 同上 | 已建 备用/诊断 |

**方向拆分字段** (2026-09-11 追加, 仅 `L2CRD_*` 消费):

| field | matrix_name | window | 说明 |
|---|---|---|---|
| `intsec{s}_buy` / `intsec{s}_sell`, s=01..10 | `ugreen_cn_eq_stock_l2cancel_1d_intsec{s}_buy` / `_sell` | N (1/5/10) | 间隔恰好 s 秒的买单 / 卖单撤单笔数; 上游 `cn_eq_stock_l2_unknow_cancel_intsec` 的 `sec_{s}_buy` / `sec_{s}_sell` 列, 20 个 matrix, 建法与 `intsec{s}` 相同 |

**backtest 层字段** (不进 `calc()`, 由 `FactorScoreBacktestParams` 直接消费):

| field | matrix_name | 用途 | 状态 |
|---|---|---|---|
| `tradeable_field` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | `exclude_untradeable` | 已有 |
| `st_field` | `ricequant_cn_cs_st` | `exclude_st=true` | 已有 |
| `suspended_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | `exclude_suspended=true` | 已有 |
| `listed_date_field` | `ricequant_cn_cs_basicinfo_listed_date` | `min_listing_days=365` | 已有 |
| 回测域成分 | `gild_cn_eq_stock_universe_1d_hs300_member` / `..._csi500_member` / `..._csi1000_member` | `universe` 三域 | 已有, 覆盖至 2026-07/08 |
| 风格归因 | `mkt_cn_eq_stock_barra_cne5_1d_*` (10 风格 + industry) | §10 Barra 归因 | 已有, 覆盖至 2026-08-17 |

> `window=10` 取自最大平滑窗口 `smooth_n=10`。
> **交易所归属**不另建 matrix —— 由 symbol 后缀在 `calc()` 内派生 (上游数据集的 symbol 后缀已按代码前缀校正, 见该数据集 README「归档的交易所后缀不可信」)。

### 5.2 Mask 声明

本因子在 `calc()` 内不做 ST / 停牌 / 涨跌停过滤; 相关剔除全部交由 backtest 层 (`SPEC.7.2` 的 `exclude_st` / `exclude_suspended` / `min_listing_days`), 避免同一处理在两个阶段重复执行。

### 5.3 数据源切换对照

不适用 (自研因子, 无原文数据源)。

### 5.4 字段语义验证记录

上游数据集的字段语义已在数据层完成验证并写入 `.data/raw/ugreen/cn_eq_stock_l2_unknow_cancel_pair/README.md` 与 `.../cn_eq_stock_l2_unknow_order_daily/README.md`。**本因子必须知晓的三条上游限制**:

| 限制 | 内容 | 对本因子的影响 |
|---|---|---|
| 委托口径两市不同 | 沪市 `orders` **只含进簿委托** (即时全额成交的主动单不发布, 实测主动方 91.5% 缺失), 深市为全量 | 占比路必须分交易所标准化 (§4.4 D2) |
| 委托流成段丢包 12 天 | 2025-09-25 (32.37%) / 09-29 (16.19%) / 09-30 (13.99%) / 12-15 (3.86%) 及另 8 天 0.12–0.70% | 这些日的撤单-委托配对不完整, 整数秒计数偏低。**首轮回测保留, 在 §8 异常检测时单独标注**; 若这些日的因子值明显离群, 再决定是否剔除 |
| 归档只含 A 股的 10 天 | 20250731 / 0804 / 0919 / 0922 / 0923 / 0924 / 0926 / 20251009 / 1013 / 20260210 缺 ETF 与债券 | **A 股覆盖完整**, 本因子域为 A 股, 不受影响 |

> **[历史经验注入 #2 matrix 字段映射前必须读 .md 交叉验证]** —— 12 个 matrix 尚未建立, 建成后**必须**在 construct 前逐个读其 `.md` 复核字段语义与本表一致。

### 5.5 数据缺口表 (Phase 2 数据支线)

| 缺口 | 补齐路径 | 上游事实源 | 状态 |
|---|---|---|---|
| 12 个 matrix | `matrix/ugreen/l2_cancel_rhythm.py` 12 个 `BaseMatrix` 类 | raw 数据集 `cn_eq_stock_l2_unknow_cancel_intsec` (由撤单对全期扫描回填 + 委托总数 join) | ✅ 已建 |

---

## 6 因子集声明

单 factor.py 内 **30 个 Factor 类**, 主类 `Factor` = `L2CR_M3_RATIO_N5`。全部 `origin = self_built`, 无 matrix_derived, 无跨因子依赖 (DAG 为 30 个孤立节点)。

### 6.1 聚合口径 (5 路)

| 键 | 名称 | 公式 | 来源 | 实证依据 |
|---|---|---|---|---|
| M3 | 3的倍数 | `sec_03 + sec_06 + sec_09` | 处理1 · 用户原文 | 机构 L1 三秒节拍的直接度量; 实证 9.8x |
| NM3 | 非3倍数 | `sec_01+sec_02+sec_04+sec_05+sec_07+sec_08+sec_10` | 处理2 · 用户原文(含5秒) | 对照组; 实证平均 4.3x(含5秒后被抬高) |
| S1 | 1秒 | `sec_01` | 处理3 · 用户原文 | 最快的一档; 实证 3.5x |
| S10 | 10秒 | `sec_10` | 处理3 · 用户原文 | 10秒边界; 实证 5.4x |
| S5 | 5秒 | `sec_05` | agent 依实证增补 | 唯一挤进高档的非3倍数, 实证 10.8x(深14.5/沪7.7); ★个股稀疏 |

### 6.2 因子网格 (5 口径 × 2 统计量 × 3 平滑 = 30)

| factor_code | factor_name | category | frequency | 口径 | 统计量 | 平滑 | 标准化域 | origin |
|---|---|---|---|---|---|---|---|---|
| `L2CR_M3_CNT_N1` | 撤单节奏·3的倍数笔数·1日 | liquidity | D | M3 | 原始笔数 | 1 日 | 全市场截面 | self_built |
| `L2CR_M3_CNT_N5` | 撤单节奏·3的倍数笔数·5日 | liquidity | D | M3 | 原始笔数 | 5 日 | 全市场截面 | self_built |
| `L2CR_M3_CNT_N10` | 撤单节奏·3的倍数笔数·10日 | liquidity | D | M3 | 原始笔数 | 10 日 | 全市场截面 | self_built |
| `L2CR_M3_RATIO_N1` | 撤单节奏·3的倍数占比·1日 | liquidity | D | M3 | 占委托总数比 | 1 日 | **分交易所**截面 | self_built |
| `L2CR_M3_RATIO_N5` | 撤单节奏·3的倍数占比·5日 | liquidity | D | M3 | 占委托总数比 | 5 日 | **分交易所**截面 | self_built |
| `L2CR_M3_RATIO_N10` | 撤单节奏·3的倍数占比·10日 | liquidity | D | M3 | 占委托总数比 | 10 日 | **分交易所**截面 | self_built |
| `L2CR_NM3_CNT_N1` | 撤单节奏·非3倍数笔数·1日 | liquidity | D | NM3 | 原始笔数 | 1 日 | 全市场截面 | self_built |
| `L2CR_NM3_CNT_N5` | 撤单节奏·非3倍数笔数·5日 | liquidity | D | NM3 | 原始笔数 | 5 日 | 全市场截面 | self_built |
| `L2CR_NM3_CNT_N10` | 撤单节奏·非3倍数笔数·10日 | liquidity | D | NM3 | 原始笔数 | 10 日 | 全市场截面 | self_built |
| `L2CR_NM3_RATIO_N1` | 撤单节奏·非3倍数占比·1日 | liquidity | D | NM3 | 占委托总数比 | 1 日 | **分交易所**截面 | self_built |
| `L2CR_NM3_RATIO_N5` | 撤单节奏·非3倍数占比·5日 | liquidity | D | NM3 | 占委托总数比 | 5 日 | **分交易所**截面 | self_built |
| `L2CR_NM3_RATIO_N10` | 撤单节奏·非3倍数占比·10日 | liquidity | D | NM3 | 占委托总数比 | 10 日 | **分交易所**截面 | self_built |
| `L2CR_S1_CNT_N1` | 撤单节奏·1秒笔数·1日 | liquidity | D | S1 | 原始笔数 | 1 日 | 全市场截面 | self_built |
| `L2CR_S1_CNT_N5` | 撤单节奏·1秒笔数·5日 | liquidity | D | S1 | 原始笔数 | 5 日 | 全市场截面 | self_built |
| `L2CR_S1_CNT_N10` | 撤单节奏·1秒笔数·10日 | liquidity | D | S1 | 原始笔数 | 10 日 | 全市场截面 | self_built |
| `L2CR_S1_RATIO_N1` | 撤单节奏·1秒占比·1日 | liquidity | D | S1 | 占委托总数比 | 1 日 | **分交易所**截面 | self_built |
| `L2CR_S1_RATIO_N5` | 撤单节奏·1秒占比·5日 | liquidity | D | S1 | 占委托总数比 | 5 日 | **分交易所**截面 | self_built |
| `L2CR_S1_RATIO_N10` | 撤单节奏·1秒占比·10日 | liquidity | D | S1 | 占委托总数比 | 10 日 | **分交易所**截面 | self_built |
| `L2CR_S10_CNT_N1` | 撤单节奏·10秒笔数·1日 | liquidity | D | S10 | 原始笔数 | 1 日 | 全市场截面 | self_built |
| `L2CR_S10_CNT_N5` | 撤单节奏·10秒笔数·5日 | liquidity | D | S10 | 原始笔数 | 5 日 | 全市场截面 | self_built |
| `L2CR_S10_CNT_N10` | 撤单节奏·10秒笔数·10日 | liquidity | D | S10 | 原始笔数 | 10 日 | 全市场截面 | self_built |
| `L2CR_S10_RATIO_N1` | 撤单节奏·10秒占比·1日 | liquidity | D | S10 | 占委托总数比 | 1 日 | **分交易所**截面 | self_built |
| `L2CR_S10_RATIO_N5` | 撤单节奏·10秒占比·5日 | liquidity | D | S10 | 占委托总数比 | 5 日 | **分交易所**截面 | self_built |
| `L2CR_S10_RATIO_N10` | 撤单节奏·10秒占比·10日 | liquidity | D | S10 | 占委托总数比 | 10 日 | **分交易所**截面 | self_built |
| `L2CR_S5_CNT_N1` | 撤单节奏·5秒笔数·1日 | liquidity | D | S5 | 原始笔数 | 1 日 | 全市场截面 | self_built |
| `L2CR_S5_CNT_N5` | 撤单节奏·5秒笔数·5日 | liquidity | D | S5 | 原始笔数 | 5 日 | 全市场截面 | self_built |
| `L2CR_S5_CNT_N10` | 撤单节奏·5秒笔数·10日 | liquidity | D | S5 | 原始笔数 | 10 日 | 全市场截面 | self_built |
| `L2CR_S5_RATIO_N1` | 撤单节奏·5秒占比·1日 | liquidity | D | S5 | 占委托总数比 | 1 日 | **分交易所**截面 | self_built |
| `L2CR_S5_RATIO_N5` | 撤单节奏·5秒占比·5日 | liquidity | D | S5 | 占委托总数比 | 5 日 | **分交易所**截面 | self_built |
| `L2CR_S5_RATIO_N10` | 撤单节奏·5秒占比·10日 | liquidity | D | S5 | 占委托总数比 | 10 日 | **分交易所**截面 | self_built |

### 6.3 方向拆分因子网格 (5 口径 × 4 构造 × 3 平滑 = 60, 2026-09-11 追加)

代码前缀 `L2CRD_`; 全部 origin=self_built, category=liquidity, frequency=D, 全市场截面 z-score (post_processing)。

| 类名 | factor_code | factor_name | 口径 | 构造 | 平滑 |
|---|---|---|---|---|---|
| `L2CrdM3NetN1` | `L2CRD_M3_NET_N1` | 撤单节奏·3的倍数秒·净方向·1日 | M3 | 净方向 | 1 日 |
| `L2CrdM3NetN5` | `L2CRD_M3_NET_N5` | 撤单节奏·3的倍数秒·净方向·5日 | M3 | 净方向 | 5 日 |
| `L2CrdM3NetN10` | `L2CRD_M3_NET_N10` | 撤单节奏·3的倍数秒·净方向·10日 | M3 | 净方向 | 10 日 |
| `L2CrdM3ImbN1` | `L2CRD_M3_IMB_N1` | 撤单节奏·3的倍数秒·买卖失衡·1日 | M3 | 买卖失衡 | 1 日 |
| `L2CrdM3ImbN5` | `L2CRD_M3_IMB_N5` | 撤单节奏·3的倍数秒·买卖失衡·5日 | M3 | 买卖失衡 | 5 日 |
| `L2CrdM3ImbN10` | `L2CRD_M3_IMB_N10` | 撤单节奏·3的倍数秒·买卖失衡·10日 | M3 | 买卖失衡 | 10 日 |
| `L2CrdM3BuyN1` | `L2CRD_M3_BUY_N1` | 撤单节奏·3的倍数秒·买单撤单笔数·1日 | M3 | 买单撤单笔数 | 1 日 |
| `L2CrdM3BuyN5` | `L2CRD_M3_BUY_N5` | 撤单节奏·3的倍数秒·买单撤单笔数·5日 | M3 | 买单撤单笔数 | 5 日 |
| `L2CrdM3BuyN10` | `L2CRD_M3_BUY_N10` | 撤单节奏·3的倍数秒·买单撤单笔数·10日 | M3 | 买单撤单笔数 | 10 日 |
| `L2CrdM3SellN1` | `L2CRD_M3_SELL_N1` | 撤单节奏·3的倍数秒·卖单撤单笔数·1日 | M3 | 卖单撤单笔数 | 1 日 |
| `L2CrdM3SellN5` | `L2CRD_M3_SELL_N5` | 撤单节奏·3的倍数秒·卖单撤单笔数·5日 | M3 | 卖单撤单笔数 | 5 日 |
| `L2CrdM3SellN10` | `L2CRD_M3_SELL_N10` | 撤单节奏·3的倍数秒·卖单撤单笔数·10日 | M3 | 卖单撤单笔数 | 10 日 |
| `L2CrdNm3NetN1` | `L2CRD_NM3_NET_N1` | 撤单节奏·非3的倍数秒·净方向·1日 | NM3 | 净方向 | 1 日 |
| `L2CrdNm3NetN5` | `L2CRD_NM3_NET_N5` | 撤单节奏·非3的倍数秒·净方向·5日 | NM3 | 净方向 | 5 日 |
| `L2CrdNm3NetN10` | `L2CRD_NM3_NET_N10` | 撤单节奏·非3的倍数秒·净方向·10日 | NM3 | 净方向 | 10 日 |
| `L2CrdNm3ImbN1` | `L2CRD_NM3_IMB_N1` | 撤单节奏·非3的倍数秒·买卖失衡·1日 | NM3 | 买卖失衡 | 1 日 |
| `L2CrdNm3ImbN5` | `L2CRD_NM3_IMB_N5` | 撤单节奏·非3的倍数秒·买卖失衡·5日 | NM3 | 买卖失衡 | 5 日 |
| `L2CrdNm3ImbN10` | `L2CRD_NM3_IMB_N10` | 撤单节奏·非3的倍数秒·买卖失衡·10日 | NM3 | 买卖失衡 | 10 日 |
| `L2CrdNm3BuyN1` | `L2CRD_NM3_BUY_N1` | 撤单节奏·非3的倍数秒·买单撤单笔数·1日 | NM3 | 买单撤单笔数 | 1 日 |
| `L2CrdNm3BuyN5` | `L2CRD_NM3_BUY_N5` | 撤单节奏·非3的倍数秒·买单撤单笔数·5日 | NM3 | 买单撤单笔数 | 5 日 |
| `L2CrdNm3BuyN10` | `L2CRD_NM3_BUY_N10` | 撤单节奏·非3的倍数秒·买单撤单笔数·10日 | NM3 | 买单撤单笔数 | 10 日 |
| `L2CrdNm3SellN1` | `L2CRD_NM3_SELL_N1` | 撤单节奏·非3的倍数秒·卖单撤单笔数·1日 | NM3 | 卖单撤单笔数 | 1 日 |
| `L2CrdNm3SellN5` | `L2CRD_NM3_SELL_N5` | 撤单节奏·非3的倍数秒·卖单撤单笔数·5日 | NM3 | 卖单撤单笔数 | 5 日 |
| `L2CrdNm3SellN10` | `L2CRD_NM3_SELL_N10` | 撤单节奏·非3的倍数秒·卖单撤单笔数·10日 | NM3 | 卖单撤单笔数 | 10 日 |
| `L2CrdS1NetN1` | `L2CRD_S1_NET_N1` | 撤单节奏·1秒·净方向·1日 | S1 | 净方向 | 1 日 |
| `L2CrdS1NetN5` | `L2CRD_S1_NET_N5` | 撤单节奏·1秒·净方向·5日 | S1 | 净方向 | 5 日 |
| `L2CrdS1NetN10` | `L2CRD_S1_NET_N10` | 撤单节奏·1秒·净方向·10日 | S1 | 净方向 | 10 日 |
| `L2CrdS1ImbN1` | `L2CRD_S1_IMB_N1` | 撤单节奏·1秒·买卖失衡·1日 | S1 | 买卖失衡 | 1 日 |
| `L2CrdS1ImbN5` | `L2CRD_S1_IMB_N5` | 撤单节奏·1秒·买卖失衡·5日 | S1 | 买卖失衡 | 5 日 |
| `L2CrdS1ImbN10` | `L2CRD_S1_IMB_N10` | 撤单节奏·1秒·买卖失衡·10日 | S1 | 买卖失衡 | 10 日 |
| `L2CrdS1BuyN1` | `L2CRD_S1_BUY_N1` | 撤单节奏·1秒·买单撤单笔数·1日 | S1 | 买单撤单笔数 | 1 日 |
| `L2CrdS1BuyN5` | `L2CRD_S1_BUY_N5` | 撤单节奏·1秒·买单撤单笔数·5日 | S1 | 买单撤单笔数 | 5 日 |
| `L2CrdS1BuyN10` | `L2CRD_S1_BUY_N10` | 撤单节奏·1秒·买单撤单笔数·10日 | S1 | 买单撤单笔数 | 10 日 |
| `L2CrdS1SellN1` | `L2CRD_S1_SELL_N1` | 撤单节奏·1秒·卖单撤单笔数·1日 | S1 | 卖单撤单笔数 | 1 日 |
| `L2CrdS1SellN5` | `L2CRD_S1_SELL_N5` | 撤单节奏·1秒·卖单撤单笔数·5日 | S1 | 卖单撤单笔数 | 5 日 |
| `L2CrdS1SellN10` | `L2CRD_S1_SELL_N10` | 撤单节奏·1秒·卖单撤单笔数·10日 | S1 | 卖单撤单笔数 | 10 日 |
| `L2CrdS5NetN1` | `L2CRD_S5_NET_N1` | 撤单节奏·5秒·净方向·1日 | S5 | 净方向 | 1 日 |
| `L2CrdS5NetN5` | `L2CRD_S5_NET_N5` | 撤单节奏·5秒·净方向·5日 | S5 | 净方向 | 5 日 |
| `L2CrdS5NetN10` | `L2CRD_S5_NET_N10` | 撤单节奏·5秒·净方向·10日 | S5 | 净方向 | 10 日 |
| `L2CrdS5ImbN1` | `L2CRD_S5_IMB_N1` | 撤单节奏·5秒·买卖失衡·1日 | S5 | 买卖失衡 | 1 日 |
| `L2CrdS5ImbN5` | `L2CRD_S5_IMB_N5` | 撤单节奏·5秒·买卖失衡·5日 | S5 | 买卖失衡 | 5 日 |
| `L2CrdS5ImbN10` | `L2CRD_S5_IMB_N10` | 撤单节奏·5秒·买卖失衡·10日 | S5 | 买卖失衡 | 10 日 |
| `L2CrdS5BuyN1` | `L2CRD_S5_BUY_N1` | 撤单节奏·5秒·买单撤单笔数·1日 | S5 | 买单撤单笔数 | 1 日 |
| `L2CrdS5BuyN5` | `L2CRD_S5_BUY_N5` | 撤单节奏·5秒·买单撤单笔数·5日 | S5 | 买单撤单笔数 | 5 日 |
| `L2CrdS5BuyN10` | `L2CRD_S5_BUY_N10` | 撤单节奏·5秒·买单撤单笔数·10日 | S5 | 买单撤单笔数 | 10 日 |
| `L2CrdS5SellN1` | `L2CRD_S5_SELL_N1` | 撤单节奏·5秒·卖单撤单笔数·1日 | S5 | 卖单撤单笔数 | 1 日 |
| `L2CrdS5SellN5` | `L2CRD_S5_SELL_N5` | 撤单节奏·5秒·卖单撤单笔数·5日 | S5 | 卖单撤单笔数 | 5 日 |
| `L2CrdS5SellN10` | `L2CRD_S5_SELL_N10` | 撤单节奏·5秒·卖单撤单笔数·10日 | S5 | 卖单撤单笔数 | 10 日 |
| `L2CrdS10NetN1` | `L2CRD_S10_NET_N1` | 撤单节奏·10秒·净方向·1日 | S10 | 净方向 | 1 日 |
| `L2CrdS10NetN5` | `L2CRD_S10_NET_N5` | 撤单节奏·10秒·净方向·5日 | S10 | 净方向 | 5 日 |
| `L2CrdS10NetN10` | `L2CRD_S10_NET_N10` | 撤单节奏·10秒·净方向·10日 | S10 | 净方向 | 10 日 |
| `L2CrdS10ImbN1` | `L2CRD_S10_IMB_N1` | 撤单节奏·10秒·买卖失衡·1日 | S10 | 买卖失衡 | 1 日 |
| `L2CrdS10ImbN5` | `L2CRD_S10_IMB_N5` | 撤单节奏·10秒·买卖失衡·5日 | S10 | 买卖失衡 | 5 日 |
| `L2CrdS10ImbN10` | `L2CRD_S10_IMB_N10` | 撤单节奏·10秒·买卖失衡·10日 | S10 | 买卖失衡 | 10 日 |
| `L2CrdS10BuyN1` | `L2CRD_S10_BUY_N1` | 撤单节奏·10秒·买单撤单笔数·1日 | S10 | 买单撤单笔数 | 1 日 |
| `L2CrdS10BuyN5` | `L2CRD_S10_BUY_N5` | 撤单节奏·10秒·买单撤单笔数·5日 | S10 | 买单撤单笔数 | 5 日 |
| `L2CrdS10BuyN10` | `L2CRD_S10_BUY_N10` | 撤单节奏·10秒·买单撤单笔数·10日 | S10 | 买单撤单笔数 | 10 日 |
| `L2CrdS10SellN1` | `L2CRD_S10_SELL_N1` | 撤单节奏·10秒·卖单撤单笔数·1日 | S10 | 卖单撤单笔数 | 1 日 |
| `L2CrdS10SellN5` | `L2CRD_S10_SELL_N5` | 撤单节奏·10秒·卖单撤单笔数·5日 | S10 | 卖单撤单笔数 | 5 日 |
| `L2CrdS10SellN10` | `L2CRD_S10_SELL_N10` | 撤单节奏·10秒·卖单撤单笔数·10日 | S10 | 卖单撤单笔数 | 10 日 |

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2025-01-02` | 必填 | [数据边界] | score 起点 | 上游 level2 加工覆盖起点 |
| `end` | `2026-03-31` | 必填 | [数据边界] | score 终点 | 上游 level2 加工覆盖终点 |
| `universe` | `all_market` | 非默认 | [假设] | score 阶段全市场计算 | 回测域裁剪在 backtest 层做 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [默认] | 日期/标的对齐 | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [默认] | score 阶段复权 | — |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

**双频率跑 (用户裁定)**: 下表为**主口径 = 周度**。另跑一遍**月度对照口径**, 仅以下两参数不同, 其余全部共用:

| 口径 | rebalance_mode | rebalance_period | 调仓次数 | 用途 |
|---|---|---:|---:|---|
| 主口径 | `week_end` | `5` | 约 60 | 与日频微观信号的衰减速度匹配, 样本量支撑 10 分组 |
| 对照口径 | `month_end` | `21` | 约 14 | 看信号能拿多久; ★ 调仓次数过少, 组间差异难达统计显著, 结论仅作定性参考 |


| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 |
|---|---:|---:|---|---|---|
| `rebalance_mode` | `week_end` | `month_end` | 必填 | [假设] 用户裁定 | 信号日调度 (主口径) |
| `rebalance_period` | `5` | `5` | 必填 | [假设] 用户裁定 | 收益评价 horizon (主口径) |
| `entry_lag` | `1` | `1` | 建议显式 | P13 硬约束 | T+1 收盘调仓 |
| `n_groups` | `10` | `10` | 建议显式 | [假设] 用户指定 | 分 10 组 |
| `direction` | `high` | `high` | 建议显式 | §4.5 | 高分做多 |
| `universe` | `hs300` / `csi500` / `csi1000` | `None` | 必填 | [假设] 用户指定 | 三个回测域各跑一遍 |
| `benchmark` | `equal_weight` | `偏股混合基金指数` | 必填 | [假设] | 域内等权基准, 用于算相对收益 |
| `start` / `end` | `2025-01-02` / `2026-03-31` | `None` | 必填 | [数据边界] | 同 score |
| `winsorize_sigma` | `None` | `3.0` | 必填 | §7.2.1 | 因子已在 post_processing 完成, 显式 no-op |
| `standardize` | `none` | `rank_pct` | 必填 | §7.2.1 | 同上 |
| `neutralize_industry` | `false` | `false` | 建议显式 | [假设] | 行业中性留待归因阶段分析, 不在回测层做 |
| `exclude_st` | `true` | `false` | 必填 | [假设] | 剔 ST |
| `exclude_suspended` | `true` | `false` | 必填 | [假设] | 剔停牌 |
| `min_listing_days` | `365` | `None` | 必填 | [假设] | 剔次新 (实证显示次新股上有大量天价挂单, 撤单行为异常) |
| `use_flat_rate_cost` | `true` | `true` | 建议显式 | P13 硬约束 | 单边千 1.5 含印花税 |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | 用户裁定 (2026-09-11) | 执行引擎: `quant_core.lightbacktest` 向量化轻量引擎; 撮合语义与 RQAlpha 对照模式一致 (10 组终值差 ≤ 0.35%), 单因子 0.2 s vs 12 min |
| `constraints` | `optimistic` | `optimistic` | 建议显式 | [假设] 与 r1 (RQAlpha) 同口径 | 涨跌停 / 停牌 / 成交量全关; 分红送转由引擎默认 `corporate_actions=adj_factor` 折算 (r1 RQAlpha 路径未接事件流, 沪深300 等权少算 3.6%, 见 §7.2.3) |
| `barra_fields` | mkt_cn_eq_stock_barra_cne5_1d_beta, mkt_cn_eq_stock_barra_cne5_1d_momentum, mkt_cn_eq_stock_barra_cne5_1d_size, mkt_cn_eq_stock_barra_cne5_1d_earnings_yield, mkt_cn_eq_stock_barra_cne5_1d_residual_volatility, mkt_cn_eq_stock_barra_cne5_1d_growth, mkt_cn_eq_stock_barra_cne5_1d_book_to_price, mkt_cn_eq_stock_barra_cne5_1d_leverage, mkt_cn_eq_stock_barra_cne5_1d_liquidity, mkt_cn_eq_stock_barra_cne5_1d_non_linear_size | `None` | 必填 | [假设] 用户指定 (风格归因) | Barra CNE5 十维风格暴露: 多头截面内因子值-暴露相关性 + 逐日截面回归, 见 §7.2.2 |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 处理 | 阶段 | 处理域 | 说明 |
|---|---|---|---|
| winsorize | **不做** | — | 撤单笔数分布右偏但极值是真实行为 (活跃股), 截尾会抹掉信号。首轮不做, 若结果被极值主导再在 r2 加 |
| 标准化 (z-score) | `BaseFactor.post_processing` | 笔数路=全市场; 占比路=**分交易所** | 见 §4.4 D2。backtest 端显式 `standardize=none` 不重复 |
| 行业中性 | **不做** | — | 留待 §10 Barra 归因阶段单独分析 |
| ST/停牌/次新剔除 | backtest 层 | 回测域内 | `calc()` 内不做, 避免双重执行 |

### 7.2.2 风格归因声明 (Barra CNE5)

| 项 | 取值 | 说明 |
|---|---|---|
| 暴露矩阵 | `mkt_cn_eq_stock_barra_cne5_1d_{beta, momentum, size, earnings_yield, residual_volatility, growth, book_to_price, leverage, liquidity, non_linear_size}` | MSCI 官方十维风格暴露 (供应商模型输出, 不缩放不插补; 覆盖 2000-01-04 → 2026-08-17) |
| 行业 | **不进回归** | `mkt_cn_eq_stock_barra_cne5_1d_industry` 是 CNE5S 32 分类的数值编号 (类别变量), 标准归因把字段当连续量处理, 直接放入会得到无意义系数; 行业维度留待 align 阶段按需做哑变量分析 |
| 对齐口径 | 同日 (T 日因子值 vs T 日暴露) | 只做暴露相关/回归, 不做收益传导, 故不需要 matrix .md 要求的「传导须滞后一日」 |
| 产物 | `barra_correlation.parquet` / `barra_regression.parquet` (由 `run_score_backtest` 标准产出) | 首次 r1 试跑发现未声明 `barra_fields` 时两表为空 (0 列), 故此处显式声明 |

### 7.2.3 执行引擎切换记录 (2026-09-11)

| 项 | 说明 |
|---|---|
| 触发 | RQAlpha 逐单撮合 6 轮 × 30 因子需 ≈ 27 h 并占满 14 核; 用户裁定改用轻量向量化引擎 |
| r1 (沪深300/周度) | 已用 RQAlpha 跑完并回检 PASS, **保留作引擎对照参照**; 其余评价域轮次 (r2–r7) 全部用 lightbacktest |
| 精度证据 | 同一 processed_score 回放: 对照模式 (关复权连续/退市清算) 10 组终值差 ≤ 0.35%, G10 日收益相关 0.99998; 默认模式高 2–5%, 全部来自 r1 RQAlpha 路径未接分红/拆股事件流 (RQAlpha 补接事件流后等权基准 1.2061 vs lightbacktest 1.2075) |
| 口径影响 | 除权日跳空不再记为亏损 → 多头 / 基准 / 分组净值整体上移约 3%/年, 相对收益与多空基本不变 (r1 多空终值差 0.0025); 读 r1 与 r2+ 绝对数时注意此系统差 |

### 7.3 legacy 参数换算记录

不适用 (新因子, 无 legacy horizons 写法)。

### 7.4 runtime / artifact inputs

| 参数 | 值 |
|---|---|
| `training_mode` | `none` |
| 说明 | 非模型类因子, 无训练/推理产物 |
| `runtime_env` | `local` |
| `artifact_inputs` | 无 |
| `required_env` | 无 |

---

## 8 Backtest预期

### 8.1 终态预期

**用户裁定: 不设先验预期区间** —— 首轮回测结果作为后续迭代的基线。

> **★ 但过优异常线必须设** —— [历史经验注入 #32 `pt_severity_rankic_leakage_check_pending`]:
> *"自研因子没有研报锚点, SPEC 预期带必须双向设线: 低于下限是失效, 高于上限是疑似前视/泄漏; 只设下限等于给泄漏开绿灯。"*
> 该经验的教训来自 price_turbulence_hazard 的 Severity 因子 (RankIC 0.417 越线后未完成泄漏审计, 成为待查项)。

| 异常线 | 阈值 | 命中后动作 |
|---|---|---|
| **过优 · IC** | 全期 RankIC > **0.06** | **强制泄漏审计**: ① 复核 `calc()` 内无 shift(-k) / bfill ② 用 T-1 暴露打乱做对照实验 ③ 复核上游 `cancel_time_ms > order_time_ms` 恒成立 (数据层已验 0 反例) |
| **过优 · 多空** | 多空组合年化 > **40%** | 同上 |
| **过优 · 单调性** | 10 组年化收益完全单调 (Spearman ρ = 1.0) | 同上 —— 真实微观因子极少完全单调 |
| 失效 | 不设下限 (用户裁定) | — |

### 8.2 中间验证锚点

自研因子无原文锚点。以下为**数据层已验证的事实**, 作为实现正确性的交叉验证:

| 编号 | 锚点 | 期望值 | 来源 |
|---|---|---|---|
| **A1** | 全市场 3 倍数秒撤单占全部撤单 | **0.95%** | §1.1 全样本统计 (204.9 亿条) |
| **A2** | 全市场 5 秒撤单占全部撤单 | **0.23%** | 同上 |
| **A3** | 20250102 深市标的 3 倍数秒中位笔数 | **76 笔** | 基础数据自检 |
| **A4** | 20250102 沪深 3 倍数秒占委托总数中位 | 沪 **42.31 bp** / 深 **22.27 bp** | 基础数据自检 |

> construct 阶段用这四个锚点验证 matrix 构建与 `calc()` 聚合的正确性; **不**用于判断因子有效性。

### 8.3 域检验预期 (历史经验注入 #35)

[历史经验注入 `us_deep_alpha_smallcap_confined`]: 美股纯量价深度因子出现「小盘禁锢」—— 宽域 RankIC +0.1066 / 胜率 80.1%, 但在 S&P500 内只剩 +0.0037 / 49.7%, 多头超额 −4.88%。

**本因子同族风险**: 撤单笔数本质是**活跃度驱动**的, 极可能与市值/流动性高度相关。用户指定的三个回测域 (沪深300 / 中证500 / 中证1000) 正好构成大→中→小的域梯度, 自带这道检验。

**判读规则**: 若「宽域 IC 显著 但 hs300 域内 IC ≈ 0 且多头超额为负」, 则判定为活跃度代理而非独立 alpha, 应转向占比路 (RATIO) 或考虑对市值中性化, 而**不是**接受宽域结果。

---

## 9 前视偏差清单

- [x] **撤单间隔的定义** — 风险: 若 latency 用到当日之后的撤单事件。防御: `latency = cancel_time_ms − order_time_ms`, 二者同属日 t 的日内事件; 数据层已验**负存活 0 条**
- [x] **平滑窗口方向** — 风险: `rolling(center=True)` 会把未来 N/2 日卷进来。防御: §4.5 显式声明 `center=False`, `min_periods=N`
- [x] **截面标准化的统计量** — 风险: 用全期 μ/σ 而非当日截面即为前视。防御: `axis=1` 按日截面, 不跨日
- [x] **分母的可得时点** — 风险: `orders` 若晚于分子可得。防御: 与分子同源同日, 当日收盘后同时可得, 无跨期
- [x] **建仓时点** — 风险: T 日信号当日成交 = 未来信息。防御: P13 硬约束 `entry_lag=1`, T+1 收盘调仓
- [x] **universe 成分的 PIT** — 风险: 用最新成分回溯历史 = 幸存者偏差。防御: 用 `..._member` matrix 的历史成分序列, 不用当前快照
- [x] **上游数据的 PIT** — 风险: matrix 的 ann_date 晚于实际可得日。防御: 上游 `ann_date == biz_date == 交易日`, 日内数据当日收盘即全量可得
- [x] **[经验 #18] 事件表终态回填** — 风险: 上游数据被后续修订回填造成快照前视。防御: 本数据集**一日一文件、写定不可变** (数据层落地契约第 2 条), 无回填通道
- [x] **公告日 PIT** — 风险: 财务/事件类数据用公告日之前的信息即为前视。**本因子不适用**: 全部输入均为日内撮合统计量 (撤单笔数 / 委托笔数), 无公告日维度, ann_date 恒等于交易日本身
- [x] **[经验 #8] 数据问题绕道改参数** — 风险: 遇数据缺口时擅自降参数。防御: 12 天委托流缺口、10 天缺 ETF 已在 §5.4 显式登记; 任何因此产生的参数调整必须先 AskUserQuestion

## 历史经验

| # | 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|---|
| 32 | 过优异常线 | 失败 | §8.1 | 自研因子必须双向设线; 本 SPEC 依用户裁定不设下限, 但设了三条过优线 + 泄漏审计动作 |
| 35 | 小盘禁锢 | 理论 | §2 失效条件 / §8.3 | 活跃度代理风险; 用户选的三域梯度自带检验, 增加判读规则 |
| 2 | matrix 字段映射前读 .md | 失败 | §5.4 | 12 个 matrix 建成后必须逐个复核 .md |
| 18 | 事件表快照回填前视 | 失败 | §9-8 | 确认上游无回填通道 |
| 8 | 数据问题擅自改参数 | 失败 | §9-9 | 数据缺口已登记, 调参须先问 |

**检索记录**: `ExperienceRetriever.retrieve(user="panyue", phase="spec", concern="level2 微观结构 撤单 ...")`, 扫描 38 条经验池条目, 命中 5 条, 全部内联。

---

## 版本记录

| 日期 | 变更 |
|---|---|
| 2026-09-10 | 0.1.0 初版: 30 因子网格 (§6), 周/月双口径 (§7.2) |
| 2026-09-11 | SPEC.7 新增 `barra_fields` (十维 CNE5 风格) + §7.2.2 风格归因声明; 因子定义不变, factor.py version 保持 0.1.0 |
| 2026-09-11 | SPEC.7 新增 `engine=lightbacktest` / `constraints=optimistic` + §7.2.3 引擎切换记录 (r1 RQAlpha 保留作参照, r2+ 用 lightbacktest); 因子定义不变 |
| 2026-09-11 | 追加方向拆分: §3 `dir_kind`/`min_dir_cancels`, §4.6 定义, §5.1 20 个买/卖 matrix, §6.3 60 个 `L2CRD_*` 因子 (净方向/买卖失衡/买撤/卖撤 × 5 窗 × N); 原 30 因子与主因子不变, version 保持 0.1.0 |
