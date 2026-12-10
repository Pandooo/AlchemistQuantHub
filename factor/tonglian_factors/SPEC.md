# SPEC — tonglian_factors

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py 主类 `Factor` 一一对应)**:
> - **factor_code**: `L2_TAIL_LCVOLES1`
> - **factor_name**: `小单改进卖出反弹占比尾盘`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `liquidity`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `尾盘 14:30 起小单 (单笔成交额<2万) 主动卖出成交中 成交价<收盘价 的笔数占比; 通联 LCVOLES1 复现 (主动卖口径按 HCVOLES2 对称推断); 反向 (越低越好)`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: (§1-§10) FAA 上收用 standalone 因子脚本三个 (`L2_TAIL_LCVOLES1.py` / `L2_TAIL_HCVOLES2.py` / `L2_TAIL_LCPES.py`, 用户 2026-11-21 提供), 复现通联 (DataYes) L2 因子 LCVOLES1 / HCVOLES2 / LCPES; **只有一句话定义, 无公式文档**
> - **文献ID**: 无 (来源是内部因子脚本, 不是研报, 未入文献池)
> - **因子族**: `tonglian_factors` (通联因子复现批次, 用户 2026-11-21 指定; 本项目收拢同一批 FAA 脚本: L2 尾盘小单 3 个 + H2L 分钟派生 35 个)
> - **风格预分类**: 日内微观结构 / 尾盘小单成交价相对收盘价
> - **架构路径**: `single_stage` (因子层) + matrix 层日频中间量
> - **架构依据**: 计算拓扑 `NAS al2_store 成交配对 (逐笔) → [第一层: 尾盘成交按 方向 × 相对收盘价 × 委托金额档 计数] → [第二层 matrix: 6 个日频中间量] → 因子层 比值`。
>   第一层是逐笔级汇总, 只能在数据管线做 (P3: 因子不读 raw); 第二层把「小单 = 委托成交额 < 2 万」等参数落成 matrix;
>   因子层只做两个中间量的比值, 单层。中间量与 21 机中间层的五列一一对应 (sr_n / sr_dn_n / bu_n / bu_up_n / sr_dn_dev)。
> - **复现起始**: `2020-01-02` (本地成交配对首日)
> - **复现截止**: `2026-10-22` (本地成交配对最新日)

---

## 1 来源

- **报告标题**: FAA standalone 因子脚本 `L2_TAIL_LCVOLES1` / `L2_TAIL_HCVOLES2` / `L2_TAIL_LCPES` (内部 AlchemistLevel2 维护者编写, 供 FAA 上收 / DBA 定时更新)
- **中文名**: 小单改进卖出反弹占比尾盘 / 小单改进买入浮亏占比尾盘 / 小单改进卖出反弹偏离尾盘
- **文献ID**: 无
- **作者/机构**: 内部 (AlchemistLevel2 21 机维护方); 因子原型为通联数据 L2 因子库
- **地址**: 用户本机 `~/Downloads/L2_TAIL_{LCVOLES1,HCVOLES2,LCPES}.py` (只读, 未复制进仓库)
- **原文数据源**: 21 机 AlchemistLevel2 中间层 `store/agg/tail_small_order/<年>/tail_small_order_<日>.parquet` (节点 `c.tail_small_order`; 上游是 21 机 `/data3/level2_ths`)
- **复现起止时间**: 2020-01-02 ~ 2026-10-22

### 1.1 依赖报告

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
|---|---|---|---|---|
| — | `L2_SMALL_ORDER_TAIL_MIDLAYER_OPS.md` (中间层运维文档, 脚本 docstring 引用) | 中间层五列的精确口径 (小单按什么金额判、买卖方怎么判、是否含集合竞价) | §4.4 | **[依赖报告缺失]** 本机与 AlchemistLevel2 各分支均无; 21 机本机不可达。缺失不阻断: 用户 2026-11-21 裁定「数据走 NAS 重算」, 口径歧义按 §4.4 消融 |
| — | 通联 L2 因子库字段说明 (LCVOLES1 / HCVOLES2 / LCPES) | 因子原始定义 | §4 | **[依赖报告缺失]** 网上检索无公开文档 (2026-11-21) |

### 1.2 关键章节摘录 (三个脚本的 docstring 与配置区)

- LCVOLES1 (📖 脚本 L8-10): 「尾盘 14:30-15:00 小单 (金额<2W) 卖出中 p<close 的笔数占比 (0~1)。方向: 反向 (值越大未来收益越低, 多头=低分组)」; 通联复现 ρ=0.848
- LCVOLES1 (📖 脚本配置区 L46-48): `lcvoles1 = sr_dn_n / sr_n`, 分子「尾盘小单卖出中 p<close 笔数」, 分母「尾盘小单卖出总笔数」; `DIRECTION = -1`
- HCVOLES2 (📖 脚本 L8-10 / L46-48): 「尾盘小单买入中 p>close 的笔数占比 (0~1)。方向: 越大越好」; `hcvoles2 = bu_up_n / bu_n`; 通联复现 ρ=0.896; `DIRECTION = +1`
- LCPES (📖 脚本 L8-10 / L46-48): 「尾盘小单卖出中 p<close 部分的量加权平均偏离 (bps, 恒≤0)。方向: 越大越好」; `lcpes = sr_dn_dev`; 通联复现 ρ=0.975; `DIRECTION = +1`
- 三个脚本 (📖 L92-96): 分母为 0 (无小单卖出 / 买入) 的股票不输出; LCPES 中间量缺失 (无 p<close 小单卖出) 的股票不输出; `IS_RAW = True` 输出原始值, 不做截面标准化

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

## 2 经济逻辑

- **市场低效来源**: 尾盘小单以散户为主。卖出价低于收盘价 = 卖完之后价格又回到更高的收盘价 (卖出「反弹」, 卖亏); 买入价高于收盘价 = 买完价格回落 (买入「浮亏」)。
  这两类成交多, 说明尾盘散户在价格冲击里站错了方向, 对手 (知情 / 机构资金) 在尾盘把价格往收盘方向推。
  LCVOLES1 高 = 尾盘价格从低处被抬到收盘 (收盘价高于大部分尾盘成交), 次日存在回吐 → 反向; HCVOLES2 高 = 收盘价被压到尾盘多数成交之下 → 正向 (📖 脚本方向, 机制为 [假设])。
  LCPES 是卖亏的幅度 (bps, ≤0): 越接近 0 越好 (📖 脚本方向)。
- **为何持续**: 尾盘价格操纵 / 收盘价「做价」与散户追涨杀跌在 A 股长期存在; 单只股票单日信号噪声大, 套利容量小。
- **失效条件**: 收盘集合竞价规则变更 (沪市 2018-08 起已有, 本区间不涉及); 尾盘量化做市占比上升使小单不再代表散户; 市场整体单边 (所有股票收盘都在尾盘高点) 时截面区分度下降。
- **结构观察 (2025-06-05 单日试算)**: LCVOLES1 与 HCVOLES2 截面秩相关约 −0.81 —— 两者主要都由「收盘价相对尾盘成交价的高低」驱动, 信息高度重叠。

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `TAIL_START` | 尾盘起点 (含) | 时刻 | `14:30:00` | — | 📖 脚本 L9; 便携包 `TAIL_START_MS` |
| `TAIL_END` | 尾盘终点: **无上界** (含收盘集合竞价与 15:05 起的盘后定价) | 时刻 | — | — | 📖 便携包 `compute_day` 只有下界 (docstring 写 < 15:00, 以代码为准) |
| `SMALL_ORDER_AMT` | 小单阈值: **单笔成交金额** p·q < 该值 | 元 | `20000` | > 0 | 📖 便携包 `SMALL_ORDER_YUAN` (0.3.0 起; r1 用的是委托累计成交额) |
| `CLOSE_PRICE` | 当日收盘价 = 按成交时刻排序的最后一笔成交价 | 元 | — | — | 📖 便携包 `close_map` |
| `DEV_UNIT` | 偏离单位 | bps | `1e4 × (p / close − 1)` | — | 📖 脚本「bps」 |
| `DEV_WEIGHT` | LCPES 加权方式 | — | 成交股数 | — | 📖 脚本「量加权」 |
| `ACTIVE_SIDE` | 主动方判定 | — | 委托时刻先后 (见 §4.1) | — | 📖 便携包 `active_buy`; 主动卖为对称推断 [假设] |

## 4 因子定义

### 4.1 数学公式 (0.3.0 起 = 内部便携包口径; r1 的旧口径见 §4.4 与版本记录)

📖 便携包 `h2l_standalone_portable/L2_TAIL_HCVOLES2.py` (2026-11-21, 内部注明与 21 机中间层 bu_n / bu_up_n 逐股一致) 的 `compute_day`:

记当日全部成交 (价 > 0 且量 > 0) 中, 成交时刻 ≥ 14:30:00.000 的为尾盘集合 W (**无上界**: 含 15:00 收盘集合竞价, 也含科创板 / 创业板 15:05 起的盘后定价成交);
收盘价 C = 当日按成交时刻排序的**最后一笔成交价**; 小单 = **单笔**成交金额 p·q < 20000 元。

- 主动买 (买方为主动方): 卖方委托时刻 < 买方委托时刻, 或 买方委托时刻缺失且卖方委托时刻存在 (📖)
- 主动卖 (卖方为主动方): 买方委托时刻 < 卖方委托时刻, 或 卖方委托时刻缺失且买方委托时刻存在 [假设: 按主动买对称推断, 用户 2026-11-21 裁定]
- B = {k ∈ W: 主动买 且 p_k q_k < 2 万};  S = {k ∈ W: 主动卖 且 p_k q_k < 2 万}
- `L2_TAIL_HCVOLES2 = #{k ∈ B: p_k > C} / #B`  (📖)
- `L2_TAIL_LCVOLES1 = #{k ∈ S: p_k < C} / #S`  [假设: 对称推断]
- `L2_TAIL_LCPES = Σ_{k ∈ S, p_k < C} q_k · 1e4 · (p_k / C − 1) / Σ_{k ∈ S, p_k < C} q_k`  (bps, ≤ 0) [假设: 对称推断]

`#B = 0` / `#S = 0` / S 中无 p<C → 对应因子缺失 (📖 不输出)。价比较按 0.001 元取整后比较。
★ 后果 (照口径, 不修补): 2021-07-23 前沪市无逐笔委托流, 买卖双方委托时刻都缺 → 没有任何成交算主动方 → **沪市 2021-07-23 前三个因子都缺失** (只有深市)。

### 4.2 伪代码

```python
# 第二层 matrix (6 个日频中间量, 由 matrix/ugreen/l2_tail_small_order.py 从新第一层 cn_eq_stock_l2_tail_taker 汇总; 0.3.0):
#   小单 = 单笔成交额 < 2 万 (tsb ∈ {0,1}), 只取主动方 (act = 1)
#   sell_n        = Σ n   [side=卖, act=1, 小单]                       ≙ 中间层 sr_n   [对称推断]
#   sell_below_n  = Σ n   [side=卖, act=1, 小单, prel=-1]              ≙ sr_dn_n       [对称推断]
#   buy_n         = Σ n   [side=买, act=1, 小单]                       ≙ bu_n   (便携包逐股一致)
#   buy_above_n   = Σ n   [side=买, act=1, 小单, prel=+1]              ≙ bu_up_n
#   sell_below_qty  = Σ qty  [side=卖, act=1, 小单, prel=-1]
#   sell_below_qdev = Σ qdev [side=卖, act=1, 小单, prel=-1]           (qdev = Σ 股数 × 偏离 bps)
class Factor(BaseFactor):           # L2_TAIL_LCVOLES1
    def calc(self, data):
        num, den = data["sell_below_n"].iloc[-1], data["sell_n"].iloc[-1]
        return (num / den).where(den > 0)

class HCVOLES2Factor(BaseFactor):   # L2_TAIL_HCVOLES2
    def calc(self, data):
        num, den = data["buy_above_n"].iloc[-1], data["buy_n"].iloc[-1]
        return (num / den).where(den > 0)

class LCPESFactor(BaseFactor):      # L2_TAIL_LCPES
    def calc(self, data):
        qd, q = data["sell_below_qdev"].iloc[-1], data["sell_below_qty"].iloc[-1]
        return (qd / q).where(q > 0)
```

### 4.3 时间对齐

- T 日因子值只用 T 日 14:30-15:01 的成交与 T 日收盘价, 盘后 (15:00 收盘后) 即可得
- 信号 T 日月末出, T+1 交易日收盘调仓 (P13), 不用当日收盘成交
- 输出截面: `pd.Series(index=symbol, value=score_T)`; 无窗口 (window=1), 不做平滑

### 4.4 口径歧义消融

脚本只给一句话定义, 21 机中间层的实现口径不可得 (§1.1)。下列选项在 2025-06-05 单日全市场试算 (约 5,100 只) 的截面秩相关:

| # | 歧义点 | 备选方案 | 选定方案 | 单日截面秩相关 (选定 vs 备选) | 来源 |
|---|---|---|---|---|---|
| ① | 「小单 (金额<2W)」按什么金额判 | A: 本方**委托**全天累计成交金额 < 2 万 / B: 单笔**成交**金额 < 2 万 | **A** | LCVOLES1: 0.99 | [假设]: 「改进」按通行用法理解为按委托还原 (大小单按委托不按逐笔); 用委托量 × 委托价会因沪市委托量是进簿量、2021-07-23 前沪市无委托流而口径不一致, 故用累计成交额 |
| ② | 「卖出 / 买入」指什么 | A: 卖方 / 买方委托 (每笔成交两边各算一次, 不论谁主动) / B: 只算主动卖出 / 主动买入 | **A** | LCVOLES1 0.97 / HCVOLES2 0.97 | [假设] 脚本未提主动方; B 在 2021-07-23 前的沪市无法判 (无委托时刻) |
| ③ | 15:00 收盘集合竞价成交是否计入 | A: 计入 (只进分母, 价=收盘) / B: 不计入 | **A** | LCVOLES1 1.00 / HCVOLES2 1.00 | [假设] 脚本写 14:30-15:00 |
| ④ | 收盘价取哪个 | A: 15:01 前最后一笔成交价 (收盘集合竞价价) / B: 米筐日线收盘价 | **A** | 待快速验证对账 (两者应逐只一致) | [假设] |
| ⑤ | 笔数按成交还是委托 | A: 成交笔数 / B: 去重委托数 | **A** | LCVOLES1 1.00 / HCVOLES2 1.00 | 📖 脚本「笔数」, 中间层列名 `_n` |
| ⑥ | LCPES 加权 | A: 股数加权 / B: 金额加权 | **A** | 待快速验证 | 📖 脚本「量加权」 |

第一层格子表保留了 委托金额 8 档 + 单笔成交 < 2 万标记 + 收盘集合竞价单独一档, ①③⑤⑥ 的备选都能在不重读 NAS 的情况下复算;
② 的主动方拆分只在快速验证的月末样本里另存 (`.data/tmp/l2tail_aggr/`)。

**快速验证 (2026-11-21, 77 个月末信号, `exploration/quick_verify.py`, 结果 `rounds/quick_verify/variant_ic.csv`)**:
全市场原始月度 Rank IC (方向调整后; 未剔 ST / 停牌, 仅作口径间相对比较) —

| 口径 | LCVOLES1 IC / t | HCVOLES2 IC / t | 与主口径秩相关 |
|---|---|---|---|
| A 主口径 | 0.61% / 1.02 | 0.80% / 1.26 | 1 |
| ①B 单笔成交 < 2 万 | 0.79% / 1.27 | 0.73% / 1.04 | 0.98 |
| ① 委托 < 1 万 / < 5 万 | 0.48% / 0.75% | 1.08% / 0.66% | 0.98–0.99 |
| ②B 只算主动方 | 0.23% / 0.48 | 0.56% / 1.08 | 0.96 |
| ② 只算被动方 | **2.44% / 3.02** | **−0.99% / −1.12** | 0.91–0.92 |
| ③B 不含收盘集合竞价 | 1.02% / 1.76 | 0.62% / 0.97 | 0.99 |
| ⑤B 按委托数 | 0.50% / 0.85 | 0.87% / 1.40 | 1.00 |
| LCPES ⑥B 金额加权 | — | — | 1.00 (IC 1.99% vs 2.00%) |

结论: ①③⑤⑥ 对结果无实质影响, 维持主口径; ② 被动方拆分是唯一明显分化的维度 (卖出侧被动小单的 p<close 占比 IC 是主口径的 4 倍, 买入侧反号),
但它是看过结果后的切片, 按「条件粗、样本大才算好因子」原则**不改主定义**, 记为候选口径, 由用户定是否另立因子。
收盘价 ④: 第一层收盘价与米筐日线收盘价 2025-06-05 全市场 5,123 只逐只一致。

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| L2_TAIL_LCVOLES1 | 反向: 值越低越好, 多头 = 低分组 (📖 脚本 `DIRECTION=-1`) | 升序 | 因子值不取负; 回测 `--direction low` |
| L2_TAIL_HCVOLES2 | 正向: 值越高越好 (📖 `DIRECTION=+1`) | 升序 | 回测 `direction=high` |
| L2_TAIL_LCPES | 正向: 值越高 (越接近 0) 越好 (📖 `DIRECTION=+1`) | 升序 | 回测 `direction=high` |

### 4.6 0.3.0 口径切换说明 (用户 2026-11-21 裁定)

- 触发: 内部便携包给出 HCVOLES2 的确切实现 (与 21 机中间层 bu_n / bu_up_n 逐股一致), 与 r1 的口径在三处不同: ① 小单按单笔成交额 (r1 按委托累计成交额) ② 只算主动方 (r1 买卖双方都算) ③ 收盘价取全天最后一笔、尾盘无上界 (r1 截在 15:01)。
- 用户裁定: 三个尾盘因子全部改新口径; LCVOLES1 / LCPES 按主动卖对称推断 [假设, 待内部确认]。
- 数据: 新建第一层 `cn_eq_stock_l2_tail_taker` (尾盘成交 × 主动方 × 相对收盘价 × 时段 × 单笔金额档), 旧第一层 `cn_eq_stock_l2_tail_small_order` 保留 (838 天, 不再更新)。
  matrix 名不变 (`ugreen_cn_eq_stock_l2tail_1d_*`), 定义随之改为新口径, 全量重建。先建 81 个月末出月度回测 (r4), 再后台补全量。
- r1 口径消融 (§4.4) 的结论仍可参考: 单笔 vs 委托累计 秩相关 0.98; 只算主动方 vs 双方 0.96; 当时「只算被动方」最强, 新口径恰好是另一侧。

### 4.7 r4 结果 (2026-11-21, 新口径, 月末 81 天信号, 月度调仓 2020-01 ~ 2026-10, 扣费千 1.5; 对照表 `rounds/r4/charts/r1_vs_r4.csv`)

| 因子 (方向) | 口径 | 月末 Rank IC | 胜率 | t | 多头年化 | 多头相对年化 | 最差组 G1 / 最好组 G10 年化 | 分组单调 ρ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| LCVOLES1 (反向) | r1 旧 | 0.98% | 57% | 1.65 | 7.4% | 6.5% | 7.6% / 7.4% | 0.47 |
| LCVOLES1 (反向) | **r4 新** | **0.03%** | 47% | 0.06 | 6.0% | 4.7% | 10.0% / 6.0% | 0.31 |
| HCVOLES2 (正向) | r1 旧 | 0.98% | 56% | 1.48 | 10.7% | 9.8% | 3.4% / 10.7% | 0.90 |
| HCVOLES2 (正向) | **r4 新** | **0.71%** | 57% | 1.29 | 11.4% | 10.0% | 4.0% / 11.4% | 0.35 |
| LCPES (正向) | r1 旧 | 1.90% | 59% | 2.18 | 4.6% | 3.7% | −2.9% / 4.6% | 0.09 |
| LCPES (正向) | **r4 新** | **1.95%** | 59% | 2.37 | 4.8% | 3.6% | −1.7% / 4.8% | 0.04 |

- LCVOLES1: 只算主动卖后信号消失, 与 §4.4 消融一致 (当时「只算被动卖」最强 2.44%)。主动卖是对称推断 [假设]; 若内部确认就是主动卖, 本地该因子无效。
- HCVOLES2 (口径已与便携包逐股一致): IC 略低于 r1; 多头组 G10 最好, 但中间八组持平; 累计 IC 的增长集中在 2025 ~ 2026。
- LCPES: 强度不变; 有效部分是剔除偏离最大的最差组 G1 (−1.7%), G2 ~ G10 持平, 属于「避雷」因子而非多头选股因子。
- 覆盖: 新口径要靠委托时刻判主动方, 沪市 2021-07-23 前无委托流 → 2020-01 ~ 2021-06 的 18 个月末只有深市股票入池。2021-07 之后 (沪深全覆盖) 的月末 IC: 0.33% / 0.85% / 2.15%。
- 日频全量第一层已补完 (2026-11-22, 1,647 天, 0 失败), 6 个 matrix 全量重建 (`build --force`, 77 秒); 新 matrix 重算三因子在 r4 有值的 269 天上与 r4 score 逐值一致 (最大差 3e-12), r4 / r5 结论不变。全区间整天置空 (上游成交配对缺时段): 深市 6 天 (2020-07-08/09/14, 2021-07-06, 2022-01-06, 2025-09-30), 沪市 (2021-07-23 后) 2 天 (2022-01-06, 2025-09-30)。


## 5 数据合约

### 5.1 Dependency 声明

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `sell_n` | `ugreen_cn_eq_stock_l2tail_1d_smallsell_n` | 1 | D | ann_date<=T (ann==biz==交易日) | 缺失 → 因子缺失 | — | §4.2 |
| `sell_below_n` | `ugreen_cn_eq_stock_l2tail_1d_smallsell_below_n` | 1 | D | 同上 | 无记录 = 0 (分母>0 时) | — | §4.2 |
| `buy_n` | `ugreen_cn_eq_stock_l2tail_1d_smallbuy_n` | 1 | D | 同上 | 缺失 → 因子缺失 | — | §4.2 |
| `buy_above_n` | `ugreen_cn_eq_stock_l2tail_1d_smallbuy_above_n` | 1 | D | 同上 | 无记录 = 0 (分母>0 时) | — | §4.2 |
| `sell_below_qty` | `ugreen_cn_eq_stock_l2tail_1d_smallsell_below_qty` | 1 | D | 同上 | 缺失 → 因子缺失 | — | §4.2 |
| `sell_below_qdev` | `ugreen_cn_eq_stock_l2tail_1d_smallsell_below_qdev` | 1 | D | 同上 | 缺失 → 因子缺失 | — | §4.2 |

matrix 写法: 计数类 matrix 对「当日尾盘有成交」的股票补 0 (分子为 0 时仍是有效观测), 当日尾盘无成交的股票缺失。

回测评价层依赖 (不进 calc, §7.2 用): `ricequant_cn_eq_stock_quote_1d_close` · `ricequant_cn_eq_stock_quote_1d_adj_factor` · `ricequant_cn_eq_index_quote_1d_close` ·
`ricequant_cn_eq_stock_universe_1d_all_market_member` · `ricequant_cn_cs_st` · `ricequant_cn_eq_stock_quote_1d_suspended` ·
`ricequant_cn_eq_stock_quote_1d_limit_up` · `ricequant_cn_eq_stock_quote_1d_limit_down` (均已就绪, 米筐日线)。

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | 未触发 (脚本不做过滤; ST / 停牌 / 涨跌停在回测评价层处理, 见 §7.2) |

### 5.3 数据源切换对照

| 原数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| 21 机 AL2 中间层 `tail_small_order` (上游 21 机 `/data3/level2_ths`) | `sr_n` / `sr_dn_n` / `bu_n` / `bu_up_n` / `sr_dn_dev` | NAS al2_store `trade_pair` (AlchemistLevel2 B 层成交配对) → 本地第一层 `cn_eq_stock_l2_tail_small_order` → matrix | §5.1 六个 | 中间层实现口径未知 (§4.4 歧义 ①-⑥); 原始逐笔源可能不同 (ths vs NAS 归档) | 无法与 21 机值对账; 与通联值也无法对账。只能在本地内部做口径消融。**21 机中间层若后续可取得, 应补一次逐值对账** |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| 第一层 `cn_eq_stock_l2_tail_small_order` | 2025-06-05 全市场 | 尾盘成交笔数 SH 540.5 万 / SZ 855.9 万, 收盘集合竞价 32.9 万 / 53.5 万笔; 委托号缺失 0 | ✅ | 快速验证阶段补: 收盘价与米筐日线逐只对账 (§4.4 ④) |

### 5.5 数据缺口表

| 缺口 | 状态 | 处理 |
|---|---|---|
| 第一层表 (新建) | 管线 `data/pipeline/sources/ugreen/l2_tail_small_order/` 已建; 月末 81 天先建 (快速验证), 全量 1,647 天后建 | 用户 2026-11-21 裁定: 先快速验证再全量重算 |
| 6 个 matrix (新建) | `matrix/ugreen/l2_tail_small_order.py` | 全量补建后 `build --force` (中间日期不能靠 update 行追加) — 2026-11-22 已完成, 1,647 天 |
| 上游成交配对缺时段日 [历史经验 `l2_upstream_gap_turnover_reconciliation`] | 已知 12 天 (2020-07-08/09/14, 2020-08-03 沪, 2021-05-10, 2021-07-06/14/22, 2021-08-04, 2022-01-06, 2025-09-30 下午, 2025-12-15 早盘) + 2021-10-25 / 2026-08-26 | 只有尾盘受影响的日子才影响本因子; 第一层质检记 尾盘成交额 ÷ 全天成交额, matrix 层把尾盘缺失日置空 (沿用 xy_hf10 用户裁定) |

## 6 因子集声明

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor` | `L2_TAIL_LCVOLES1` | `小单改进卖出反弹占比尾盘` | `liquidity` | `D` | `research_replication` | — | — | 主因子; 反向 |
| `HCVOLES2Factor` | `L2_TAIL_HCVOLES2` | `小单改进买入浮亏占比尾盘` | `liquidity` | `D` | `research_replication` | — | — | 正向 |
| `LCPESFactor` | `L2_TAIL_LCPES` | `小单改进卖出反弹偏离尾盘` | `liquidity` | `D` | `research_replication` | — | — | 正向 |
| `AmpStd` | `AMP_STD` | `振幅波动` | `volatility` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Bcvp15min` | `BCVP_15MIN` | `收盘前15min成交量占比` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 +1 |
| `Bcvp5min` | `BCVP_5MIN` | `收盘前5min成交量占比` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Illiq` | `ILLIQ` | `K线最短路径非流动性` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 +1 |
| `IntRet` | `INT_RET` | `日内收益` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `IntRet1h` | `INT_RET_1H` | `第1小时收益率` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `IntRet2h` | `INT_RET_2H` | `第2小时收益率` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `IntRet3h` | `INT_RET_3H` | `第3小时收益率` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `IntRet4h` | `INT_RET_4H` | `第4小时收益率` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `IntRetDe1` | `INT_RET_DE1` | `剥离开盘30分钟的收益` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinBeta` | `MIN_BETA` | `日内BETA` | `other` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1, **本地改 +1** (§11.9) |
| `MinIretSkewAve` | `MIN_IRET_SKEW_AVE` | `分钟特质收益偏度` | `other` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinIretSkewStd` | `MIN_IRET_SKEW_STD` | `分钟特质收益偏度稳定性` | `other` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinRetStdAve` | `MIN_RET_STD_AVE` | `分钟收益标准差` | `volatility` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinRetStdStd` | `MIN_RET_STD_STD` | `分钟收益方差稳定性` | `volatility` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinVolSkewAve` | `MIN_VOL_SKEW_AVE` | `分钟换手率偏度` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 +1, **本地改 −1** (§11.9) |
| `MinVolSkewStd` | `MIN_VOL_SKEW_STD` | `分钟换手率偏度稳定性` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinVolStdAve` | `MIN_VOL_STD_AVE` | `分钟换手率标准差` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `MinVolStdStd` | `MIN_VOL_STD_STD` | `分钟换手率方差稳定性` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Ocvp` | `OCVP` | `集合竞价成交量占比` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `OcBcvp` | `OC_BCVP` | `日内交易首尾成交量占比` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `PvCorr` | `PV_CORR` | `日内价格与成交量的相关性` | `other` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `RetVolW` | `RET_VOL_W` | `成交量加权反转` | `reversal` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `RsjRatio` | `RSJ_RATIO` | `分钟上下波动差` | `volatility` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `RvCorr` | `RV_CORR` | `涨跌幅与成交量的相关性` | `other` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Tr1h` | `TR_1H` | `第1小时流通换手率` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Tr2h` | `TR_2H` | `第2小时流通换手率` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Tr3h` | `TR_3H` | `第3小时流通换手率` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Tr4h` | `TR_4H` | `第4小时流通换手率` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Vwce` | `VWCE` | `单位成交额熵` | `liquidity` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |
| `Vwcr` | `VWCR` | `加权收盘价比` | `other` | `D` | `research_replication` | — | — | H2L §11; FAA 方向 -1 |

34 个因子互不依赖 (H2L 35 个去重后 31 个, 见 §11.7)。尾盘 3 个共享第一层格子表与 matrix 类 `L2_TAIL_SMALL_ORDER`; H2L 35 个共享 29 个 DER matrix (owner `TONGLIAN_H2L_DER`, §11)。

## 7 Backtest参数表

**用户 2026-11-21 裁定: 只跑月度。** 平台十分组等权 + 单边千 1.5 (P13) + T+1 收盘调仓 + 全市场 + 轻量引擎 (与本地其他 L2 因子一致)。

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 |
|---|---:|---|---|---|
| `start` | `2020-01-02` | 必填 | 本地成交配对首日 | score 起点 |
| `end` | `2026-10-22` | 必填 | 本地成交配对最新日 | score 终点 |
| `universe` | `all_market` | 非默认 | [假设] 脚本全市场输出 | score 阶段全市场计算 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [默认] | 日期/标的对齐 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [默认] | 因子是日内比值, 不受复权影响 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 |
|---|---:|---:|---|---|---|
| `rebalance_mode` | `month_end` | `month_end` | 必填 | 用户 2026-11-21 裁定 | 月末最后一个交易日出信号 |
| `rebalance_period` | `21` | — | 必填 | [默认] month_end 评价 horizon | 收益评价窗口 |
| `entry_lag` | `1` | `1` | 建议显式 | P13 | T+1 收盘建仓 |
| `n_groups` | `10` | `10` | 建议显式 | [平台口径] | 十分组 |
| `direction` | `high` | `high` | **必填** | §4.5 | HCVOLES2 / LCPES; LCVOLES1 用 CLI `--direction low` (§7.2.3) |
| `universe` | `all_market` | `None` | 必填 | [假设] | 全市场 |
| `benchmark` | `000985.XSHG` | — | 必填 | 沿用 xy_hf10 (用户 2026-11-18 裁定) | 中证全指; 只影响超额 |
| `benchmark_field` | `ricequant_cn_eq_index_quote_1d_close` | `None` | 必填 | 同上 | 米筐指数收盘 |
| `start` | `2020-01-02` | `None` | 必填 | §7.1 | 首个信号 2020-01-23 |
| `end` | `2026-10-30` | `None` | 必填 | [假设] | 最后信号 2026-09-30, 持有到 10 月末 (10 月末无 L2 数据, 不再出信号) |
| `winsorize_sigma` | `None` | `3.0` | 必填 | §7.2.1 | 显式 no-op (比值因子, 分组只看排序) |
| `standardize` | `none` | `rank_pct` | 必填 | §7.2.1 | 显式 no-op |
| `neutralize_industry` | `false` | `false` | 建议显式 | 📖 脚本 `IS_RAW=True` 原始值 | — |
| `exclude_st` | `true` | — | 必填 | [平台口径] | 剔 ST |
| `exclude_suspended` | `true` | — | 必填 | [平台口径] | 剔停牌 |
| `exclude_untradeable` | `true` | — | 必填 | [平台口径] | 剔不在市 |
| `constraints` | `{"price_limit": {"mode": "matrix", "limit_up_field": "ricequant_cn_eq_stock_quote_1d_limit_up", "limit_down_field": "ricequant_cn_eq_stock_quote_1d_limit_down"}, "suspension": {"mode": "matrix", "field": "ricequant_cn_eq_stock_quote_1d_suspended"}}` | `None` | **必填** | 沿用 xy_hf10 | 调仓日涨停买不进、跌停卖不出、停牌不成交 |
| `min_listing_days` | `None` | `365` | **必填** | [假设] 脚本不剔次新 | 不剔次新 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | — | 建议显式 | [默认] | 收益口径 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | — | 建议显式 | [默认] | 复权 |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | 与本地 L2 因子同引擎 | 引擎层公司行为默认见经验 `lightbacktest-vs-rqalpha-caliber` |
| `use_flat_rate_cost` | `true` | `true` | 建议显式 | P13 | 单边千 1.5 含印花税 |
| `barra_fields` | mkt_cn_eq_stock_barra_cne5_1d_beta, mkt_cn_eq_stock_barra_cne5_1d_momentum, mkt_cn_eq_stock_barra_cne5_1d_size, mkt_cn_eq_stock_barra_cne5_1d_earnings_yield, mkt_cn_eq_stock_barra_cne5_1d_residual_volatility, mkt_cn_eq_stock_barra_cne5_1d_growth, mkt_cn_eq_stock_barra_cne5_1d_book_to_price, mkt_cn_eq_stock_barra_cne5_1d_leverage, mkt_cn_eq_stock_barra_cne5_1d_liquidity, mkt_cn_eq_stock_barra_cne5_1d_non_linear_size | `None` | **必填** | [历史经验 `backtest-barra-fields-silent-empty`] | 风格归因 (Barra 只到 2026-08-17) |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否 | `winsorize_sigma=None` | 全市场 | 否 | 显式不做 |
| standardize | 否 | `standardize=none` | 全市场 | 否 | 显式不做 (📖 `IS_RAW=True`) |
| neutralize | 否 | `neutralize_industry=false` | 全市场 | 否 | 显式不做 |

### 7.2.3 运行矩阵 (单次运行只能有一个方向)

| 批次 | 因子 | CLI 覆盖 | 依据 |
|---|---|---|---|
| P 正向 | L2_TAIL_HCVOLES2, L2_TAIL_LCPES | 无 (`direction=high`) | §4.5 |
| N 负向 | L2_TAIL_LCVOLES1 | `--direction low` | §4.5 |
| H2L 正向 | BCVP_15MIN, ILLIQ, MIN_BETA | 无 (`direction=high`) | §11.4 (FAA 脚本 DIRECTION=+1); MIN_BETA 按 §11.9 本地翻转 |
| H2L 负向 | 其余 28 个 H2L 因子 (去重后, 含 MIN_VOL_SKEW_AVE) | `--direction low` | §11.4 (FAA 脚本 DIRECTION=−1); MIN_VOL_SKEW_AVE 按 §11.9 本地翻转 |

H2L 35 个与尾盘 3 个同一套 §7.2 参数 (月度、十组、千 1.5、T+1 收盘、全市场), 区间同为 2020-01-02 ~ 2026-10-30 (首个有效信号 = 2020-02 月末, 20 日窗口有效天≥10)。

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| — | — | 脚本不含回测口径 | — |

### 7.4 runtime / artifact inputs

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `none` | 必填 | — | 无模型 | — |

## 8 Backtest预期

### 8.1 终态预期

脚本无回测结果; 通联的公开表现不可得。以下为 [假设] 的异常检测基线 (按 §4.5 方向取正):

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 月度 Rank IC 均值 (方向调整后) | `1% ~ 5%` | [假设] 单日尾盘小单类高频因子, 无平滑 | 三因子同号 |
| IC 胜率 | `55% ~ 70%` | [假设] | — |
| 十组多空年化 | `5% ~ 20%` | [假设] | 参考值 |

### 8.2 中间验证锚点

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1 | 与通联秩相关 0.848 / 0.896 / 0.975 | 📖 脚本 docstring | unmatched | 本地无通联值, 不可对账 |
| A2 | LCPES 恒 ≤ 0 | 📖 LCPES 脚本 | 因子值上界 | 构造即成立, smoke 检查 |
| A3 | LCVOLES1 / HCVOLES2 ∈ [0, 1] | 📖 脚本「(0~1)」 | 因子值范围 | smoke 检查 |

### 8.3 过优异常线 [历史经验 `pt_severity_rankic_leakage_check_pending`]

月度 Rank IC 均值 (方向调整后) > 8% 或十组多空年化 > 40% → 判 SUSPECT, 先查前视 (收盘价是否混入次日、月末信号是否用到 T+1 成交) 再解读。

## 9 前视偏差清单

- [x] 收盘价 C: 取 T 日 15:00 收盘集合竞价成交价, T 日盘后可得
- [x] 委托累计成交额: 只用 T 日全天成交 (盘后可得), 不跨日
- [x] 未来收益: 只在 backtest 评价层使用, 不进入 calc
- [x] 横截面处理: 无 (原始值)
- [x] 调仓: T 日月末信号, T+1 收盘建仓 (P13)

---

## 11 H2L 分钟派生 35 个 (通联 H2L 复现, 同批 FAA 脚本; 用户 2026-11-21 并入本项目)

### 11.1 来源

- **来源**: 内部 FAA 包 `h2l_standalone.zip` (用户 2026-11-21 提供, 解包于本机临时目录, 未复制进仓库): 35 个因子脚本 + 共用调度
  `h2l_der_factor_common.py` + 公式引擎 `h2l_der_engine.py` (29 个 DER 列的分钟级公式; 包内记录「与事实源 der_repro_all_v2 逐列 corr=1.00000, 2026-11-18 全截面」)。
- **原始数据**: 内部 Windows 机 `D:\Project\AlchemistQuantHub\tests` (通联 DER 真值 d1-d9 2015-11~2025-12-03 + 分钟复算); 本机不可得。
  **用户 2026-11-21 裁定: 拿算法代码, 用本地数据重算。**
- 📖 包 README「因子值口径」: `raw DER 值 = f(当日分钟线 240 根)`; `因子值 = rolling20(raw, 日历对齐).mean()` (r20m) / `.std()` (r20s), `min_periods=10`
- 📖 包 README「数据输入」: 分钟线 `minute_bar_YYYYMMDD.parquet` (thscode, k, px, volume, amount; 240 根/日) —— 即 AlchemistLevel2 b 层分钟线
- 📖 `h2l_der_factor_common.py` L112-133: 窗口 = 最近 20 个交易日行, 缺天为空, 有效值 ≥ 10 才出值; 输出原始变换值, 方向只写在元数据

### 11.2 数据 (第一层 + matrix)

```
NAS al2_store/derived/minute_bar/minute_bar_<日>.parquet   (AlchemistLevel2 b 层, px = 分钟成交均价, 15:00 收盘集合竞价不在网格; 2020-01-02 ~ 2026-10-22)
   │ 管线 data/pipeline/sources/ugreen/l2_minute_der (约 1.4 秒/日)
   ▼ 公式逐行移植 h2l_der_engine.compute_der_day
raw cn_eq_stock_l2_minute_der/<日>.parquet: 23 个 DER + 6 个分钟侧原料 (vol_std / vol_h1..h4 / vol_last6 / vol_sum)
   │ matrix/ugreen/tonglian_h2l_der.py (+ 米筐流通 A 股股本 / 日成交量)
   ▼
29 个 matrix ugreen_cn_eq_stock_h2lder_1d_<der 小写>
```

- **为什么用 NAS 分钟线而不用米筐 1 分钟线**: 引擎的输入就是 AlchemistLevel2 分钟线 (px = 分钟成交均价, 收盘集合竞价不进网格,
  BCVP 用「日成交量 − 分钟成交量」补收盘集合竞价量); 米筐 1 分钟线的价格是分钟收盘价且末根含收盘集合竞价, 收益类指标会系统性不同。
  代价: 只能从 2020-01-02 起 (内部回测 2015-11 起的前段用的是通联真值, 本地无)。
- **移植验证 (2026-11-21)**: 同一天 (2025-06-05) 同一分钟线、股本与日成交量喂两边, 原版 `DerEngine.compute_der_day` 与本地管线 + matrix 合成的 29 列
  **空值位置全部一致, 最大相对差 2.4e-15** (验证脚本在本机临时目录, 结论记于此)。
- **因子值抽查 (r2, `exploration/check_h2l_score.py`)**: 平台 score 与「按 FAA common 逻辑直接从第一层做 20 日滚动」对比,
  5 个因子 × 3 个日期 (2021-06-30 / 2025-06-30 / 2025-10-20, 后者窗口含整天置空的 2025-09-30) 最大绝对差 ≤ 2e-10 (浮点量级);
  每日仅 1 只股票只在 FAA 侧 (不在全市场成员表)。整天置空日在 matrix 中保留全空行, 消费端不会沿用前一日。
- 缺时段识别结果 (按市场): 2020-07-08 沪 / 07-09 / 07-14 / 08-03 沪 / 2021-04-26 沪 (0.64, 新发现) / 2021-07-06 / 07-14 / 07-22 / 2025-09-30 / 2025-12-15 / 2026-08-26。
- 静态依赖: 流通 A 股 `ricequant_cn_eq_stock_shares_1d_circulation_a` (原版用 mktinfo_shares FLOAT_A_SHARES), 日成交量 `ricequant_cn_eq_stock_quote_1d_volume` (原版用聚源 quotes VOLUME)。
  **股本 matrix 截至 2026-07-10, 之后按最后已知值向前沿用** (股本极少变动; 按时点取值, 无前视)。
- **与原版的两处有意差别** [假设]: ① 股本缺失时原版用 1 代替 (TR_xH / TRVOL 退化成原始成交量量级, 截面排序失真), 这里记空值;
  ② 上游成交配对缺时段的日子 (分钟成交量 ÷ 日成交量 < 邻近中位 0.9 倍, 按市场判) 29 列整体置空 (沿用本项目 §5.5 与 xy_hf10 的用户裁定), 原版不处理。

### 11.3 因子定义

`factor_value = T(DER)`, `T ∈ {20 日均值, 20 日样本标准差 (ddof=1)}`, 窗口 = 截至 T 日的最近 20 个交易日, 有效天 ≥ 10 才出值 (📖 包 README / common L32-33, L130-133)。
29 个 DER 的分钟级公式见 `data/pipeline/sources/ugreen/l2_minute_der/build.py` 与 matrix `.md` §1「派生公式」, 与原版逐行一致。

注意 (照原版, 不改):
- 「特质」只是名字: ISKEW_MIN / IVOL_MIN 是分钟收益本身的偏度 / √Σr², 没有剔除市场收益; INTRADAY_BETA 实为与市场分钟收益 (当日全部标的等权) 的**相关系数**。
- FUZZY_VOV (std of r[1:]) 与 RVOL (std of r, 首分钟记 0, ×1e8) 几乎是同一个量; MIN_RET_STD_AVE 与 FUZZY_VOV 预计高度相关。
- **UP_VOL_RATIO 与 RSJ_RATIO 读同一 DER 列 (RSJ_RATIO)、同一变换 → 两个因子值完全相同** (FAA 包两版都如此; 名字「分钟上行波动占比」暗示本应是另一列, 疑为生成脚本映射错误, 待内部确认)。

| 类名 | factor_code | factor_name | DER | 变换 | FAA 方向 |
|---|---|---|---|---|---|
| `AmpStd` | `AMP_STD` | 振幅波动 | `AMP_VOLATILITY` | 20 日标准差 | -1 |
| `Bcvp15min` | `BCVP_15MIN` | 收盘前15min成交量占比 | `BCVP15MIN` | 20 日均值 | +1 |
| `Bcvp5min` | `BCVP_5MIN` | 收盘前5min成交量占比 | `BCVP` | 20 日均值 | -1 |
| `FuzzyVov` | `FUZZY_VOV` | 风险模糊程度 | `FUZZY_VOV` | 20 日均值 | -1 |
| `Illiq` | `ILLIQ` | K线最短路径非流动性 | `TRAJ_LIQ` | 20 日均值 | +1 |
| `IntRet` | `INT_RET` | 日内收益 | `RET_INTRADAY` | 20 日均值 | -1 |
| `IntRet1h` | `INT_RET_1H` | 第1小时收益率 | `INTRADAY_MOMENTUM_1H` | 20 日均值 | -1 |
| `IntRet2h` | `INT_RET_2H` | 第2小时收益率 | `INTRADAY_MOMENTUM_2H` | 20 日均值 | -1 |
| `IntRet3h` | `INT_RET_3H` | 第3小时收益率 | `INTRADAY_MOMENTUM_3H` | 20 日均值 | -1 |
| `IntRet4h` | `INT_RET_4H` | 第4小时收益率 | `INTRADAY_MOMENTUM_4H` | 20 日均值 | -1 |
| `IntRetDe1` | `INT_RET_DE1` | 剥离开盘30分钟的收益 | `IMPROVED_REVERSE` | 20 日均值 | -1 |
| `MinBeta` | `MIN_BETA` | 日内BETA | `INTRADAY_BETA` | 20 日均值 | -1 (本地 +1, §11.9) |
| `MinIretSkewAve` | `MIN_IRET_SKEW_AVE` | 分钟特质收益偏度 | `ISKEW_MIN` | 20 日均值 | -1 |
| `MinIretSkewStd` | `MIN_IRET_SKEW_STD` | 分钟特质收益偏度稳定性 | `ISKEW_MIN` | 20 日标准差 | -1 |
| `MinIretStdAve` | `MIN_IRET_STD_AVE` | 分钟特质收益标准差 | `IVOL_MIN` | 20 日均值 | -1 |
| `MinIretStdStd` | `MIN_IRET_STD_STD` | 分钟特质收益标准差稳定性 | `IVOL_MIN` | 20 日标准差 | -1 |
| `MinRetStdAve` | `MIN_RET_STD_AVE` | 分钟收益标准差 | `RVOL` | 20 日均值 | -1 |
| `MinRetStdStd` | `MIN_RET_STD_STD` | 分钟收益方差稳定性 | `RVOL` | 20 日标准差 | -1 |
| `MinVolSkewAve` | `MIN_VOL_SKEW_AVE` | 分钟换手率偏度 | `TRSKEW` | 20 日均值 | +1 (本地 −1, §11.9) |
| `MinVolSkewStd` | `MIN_VOL_SKEW_STD` | 分钟换手率偏度稳定性 | `TRSKEW` | 20 日标准差 | -1 |
| `MinVolStdAve` | `MIN_VOL_STD_AVE` | 分钟换手率标准差 | `TRVOL` | 20 日均值 | -1 |
| `MinVolStdStd` | `MIN_VOL_STD_STD` | 分钟换手率方差稳定性 | `TRVOL` | 20 日标准差 | -1 |
| `Ocvp` | `OCVP` | 集合竞价成交量占比 | `OCVP` | 20 日均值 | -1 |
| `OcBcvp` | `OC_BCVP` | 日内交易首尾成交量占比 | `OBCVP_ORI` | 20 日均值 | -1 |
| `PvCorr` | `PV_CORR` | 日内价格与成交量的相关性 | `INTRADAY_CORR` | 20 日均值 | -1 |
| `RetVolW` | `RET_VOL_W` | 成交量加权反转 | `REVERSE_VOLUME` | 20 日均值 | -1 |
| `RsjRatio` | `RSJ_RATIO` | 分钟上下波动差 | `RSJ_RATIO` | 20 日均值 | -1 |
| `RvCorr` | `RV_CORR` | 涨跌幅与成交量的相关性 | `RV_CORR` | 20 日均值 | -1 |
| `Tr1h` | `TR_1H` | 第1小时流通换手率 | `TR_1H` | 20 日均值 | -1 |
| `Tr2h` | `TR_2H` | 第2小时流通换手率 | `TR_2H` | 20 日均值 | -1 |
| `Tr3h` | `TR_3H` | 第3小时流通换手率 | `TR_3H` | 20 日均值 | -1 |
| `Tr4h` | `TR_4H` | 第4小时流通换手率 | `TR_4H` | 20 日均值 | -1 |
| `UpVolRatio` | `UP_VOL_RATIO` | 分钟上行波动占比 | `RSJ_RATIO` | 20 日均值 | -1 |
| `Vwce` | `VWCE` | 单位成交额熵 | `VWCE` | 20 日均值 | -1 |
| `Vwcr` | `VWCR` | 加权收盘价比 | `VWCR` | 20 日均值 | -1 |

### 11.4 方向

FAA 脚本: 32 个 `DIRECTION=-1`, 3 个 `+1` (BCVP_15MIN / ILLIQ / MIN_VOL_SKEW_AVE); 包 README 的方向列却写「+1」(如 MIN_IRET_SKEW_AVE +1, 脚本 −1) —— **两处矛盾, 以脚本为准回测**,
用月末信号 Rank IC 的符号核对 (方向调整后 IC < 0 即脚本方向与本地数据不符, 汇报时列出, 不自行改方向)。
因子值不取负号; 回测层按 §7.2.3 分批 `direction`。

### 11.5 预期

📖 包 README: 20 日收益日度 ICIR 0.08 ~ 0.86 (前几名 MIN_IRET_SKEW_AVE 0.859 / RSJ_RATIO 0.806 / MIN_IRET_STD_STD 0.765 / MIN_RET_STD_STD 0.762 / RET_VOL_W 0.733 / INT_RET 0.724; 区间 2015-11~2026-11, 含通联真值段)。
本地是月度调仓 (信号 = 月末), 区间 2020-01 起, IC 口径不同, 只比方向与相对强弱, 不做硬对账。过优异常线同 §8.3。

### 11.6 r2 结果 (2026-11-21, 月度调仓 2020-02 ~ 2026-10, 汇总表 `rounds/r2/charts/h2l_summary.csv`)

- 35 个回测全部完成, 前视审计 35 个 WARN (唯一原因 = 2020 年初窗口不足 10 天时截面为空), 产物齐全。
- 按 FAA 方向调整后的月末信号 Rank IC: 32 个为正; t ≥ 5 的有 MIN_IRET_SKEW_STD / MIN_IRET_SKEW_AVE / RET_VOL_W / RSJ_RATIO (=UP_VOL_RATIO) / AMP_STD / MIN_*_STD_STD / RV_CORR。
- **过优异常线 (§8.3, IC > 8%) 命中 14 个, 判定为风格而非前视**: 与 Barra 残差波动秩相关 0.43–0.58、流动性 0.37–0.70 (低波动 / 低换手效应); 前视审计无 FAIL。
  风格暴露较轻且 t ≥ 5 的: MIN_IRET_SKEW_AVE / _STD (残差波动 0.21 / 0.31)、RET_VOL_W (0.28)、RSJ_RATIO (0.24)、RV_CORR (0.22)。
- **完全重复 (月末截面秩相关 1.00)**: FUZZY_VOV = MIN_IRET_STD_AVE = MIN_RET_STD_AVE; MIN_IRET_STD_STD = MIN_RET_STD_STD; RSJ_RATIO = UP_VOL_RATIO。
  高度重复 (≥ 0.94): AMP_STD ~ MIN_*_STD_STD (0.99); TR_1H..TR_4H 两两 0.97–0.98, 与 MIN_VOL_STD_AVE 0.94–0.97。
- **方向与 FAA 脚本相反**: MIN_BETA (脚本 −1, 本地 IC −2.84%, 十组单调 −0.96 → 本地数据上高日内相关反而更好)。按 §11.4 不自行改方向, 待用户定。
- **无效**: MIN_VOL_SKEW_AVE (IC −0.24%)、BCVP_5MIN (−0.69%); 偏弱: INT_RET_4H (1.07%, t 1.09)。
- 信息多在空头端: 多数因子 G1 (空头) 相对十组均值年化 −10% ~ −19%, 多头相对十组均值 +2% ~ +5%; 少数 (INT_RET / MIN_*_STD_AVE / FUZZY_VOV) 多头组不是最好的一组。

### 11.7 去重 (用户 2026-11-21 裁定「只留一个」)

r2 月末截面秩相关 = 1.00 的 3 组, 每组保留名字与实际公式一致的那个, 其余从 factor.py 删除 (r2 产物保留作记录):

| 重复组 | 保留 | 删除 | 理由 |
|---|---|---|---|
| 分钟收益标准差 (20 日均值) | `MIN_RET_STD_AVE` (RVOL) | `FUZZY_VOV`, `MIN_IRET_STD_AVE` (IVOL_MIN) | 引擎里「特质」未剔市场、「模糊」也只是分钟收益标准差, 三列秩完全相同 |
| 分钟收益标准差 (20 日标准差) | `MIN_RET_STD_STD` | `MIN_IRET_STD_STD` | 同上 |
| 上下行波动差 | `RSJ_RATIO` | `UP_VOL_RATIO` | 两个脚本读同一列 RSJ_RATIO; UP_VOL_RATIO 疑为对方生成脚本映错 |

高度相关但不完全相同的 (AMP_STD ~ MIN_RET_STD_STD 0.99; TR_1H..TR_4H 两两 0.97) 按用户裁定范围保留。

### 11.8 风格中性 IC (2026-11-21, `exploration/neutral_ic.py`, 结果 `rounds/r2/charts/neutral_ic.csv`)

月末因子秩对 Barra CNE5 十个风格截面回归取残差, 残差与下月收益的 Rank IC (2020-02 ~ 2026-07, 78 个月; 不剔 ST/停牌, 只作原始 vs 中性同口径对照):
- 中性后 IC 普遍剩 40–55%, 但 t 值多数不降反升 (中性 IC 更稳): AMP_STD 5.1% (t 7.5) · MIN_IRET_SKEW_STD 2.8% (t 7.2) · MIN_RET_STD_STD 5.1% (t 7.2) ·
  MIN_VOL_SKEW_STD 2.4% (t 6.6, 几乎不受风格影响) · MIN_VOL_STD_STD 4.8% (t 6.6) · MIN_IRET_SKEW_AVE 3.6% (t 6.3) · RET_VOL_W 4.5% (t 5.3) · RSJ_RATIO 4.2% (t 5.1)。
- 原始 IC 全是风格、中性后反号: ILLIQ / BCVP_15MIN / VWCE (原始 2.7–4.5%, 中性 −1.1 ~ −1.9%)。
- 原始看不出、中性后显著: BCVP_5MIN (原始 0.1% → 中性 2.9%, t 4.9)。
- 中性后与 FAA 方向显著相反: MIN_BETA (−3.4%, t −3.4)、MIN_VOL_SKEW_AVE (−2.4%, t −4.4)。
- 尾盘 3 个: LCPES 中性 1.7% (t 3.6) 仍在; HCVOLES2 0.7% (t 2.2); LCVOLES1 ≈ 0。

### 11.9 方向按本地数据翻转 (用户 2026-11-21 裁定)

| 因子 | FAA 脚本方向 | 本地方向 | 依据 (月末信号, 2020-02 ~ 2026-07) |
|---|---|---|---|
| `MIN_BETA` 日内BETA | −1 (越低越好) | **+1 (越高越好)** | 按脚本方向: 原始 IC −2.84% (t −1.5), 十组单调 −0.96; 风格中性 IC −3.4% (t −3.4) |
| `MIN_VOL_SKEW_AVE` 分钟换手率偏度 | +1 | **−1** | 按脚本方向: 原始 IC −0.24% (t −0.2, 不显著); 风格中性 IC −2.4% (t −4.4) |

因子值不取负号, 只改回测方向与 description; r3 用新方向重跑这两个 (r2 的原方向结果保留作记录)。

**r3 结果 (新方向, 月度 2020-02 ~ 2026-10)**:
- MIN_BETA (high): 月末 IC 2.84% (t 1.52, 胜率 55%), 十组单调 0.96, 多头组年化 13.6%, 多头比十组均值 +6.8%/年, 多空 13.4%/年 —— 多头端是全项目最好的之一, 但原始 IC 的 t 不到 2。
- MIN_VOL_SKEW_AVE (low): 月末 IC 0.24% (t 0.18), 十组呈倒 U (只有偏度最高的一组明显差, 年化 −1.9%), 多头组 5.3% 低于十组均值 —— 原始口径下仍无可用信号, 仅风格中性后显著 (§11.8)。
⚠️ 这是看过本地结果后的改动, 与 FAA / 内部 (2015-11 起含通联真值段) 的方向学习口径不同; 若内部方向学习在长样本上确为原方向, 说明 2020 年后方向发生了变化, 应把这两个视为不稳定因子。

### 11.10 便携包 (h2l_standalone_portable, 2026-11-21) 对 H2L 35 个的影响

- 公式引擎 `h2l_der_engine.py` 与上一版逐字节相同 → 29 个 DER 与已建 matrix 无需重算。
- 新增「校准」: 因子值 = α + β × 20 日滚动值 (`calib.parquet`, 60 日窗每 20 日一档), 包内方向 (多数 +1) 是**在校准值上**定的; 校准表未提供。
  **用户 2026-11-21 裁定: 保持现方向** —— 本项目因子值仍是未校准的滚动值, 方向沿用旧包 + §11.9 两个翻转 (均经本地 IC 验证); 便携包方向只适用于校准值, 不套用。

## 12 多域评价看板 (r5, 用户 2026-11-21 要求)

用户要求: 汇总全部因子, 做 HTML 看板, 可选评价域 (000300 / 000852 / 000905 / 000016 等) 与方向, 图含 IC 序列 / 相对走势 / 绝对走势 / 分组净值 / 多空稳定性, 每行两图。

| 项 | 取值 | 说明 |
|---|---|---|
| 因子 | factor.py 现存 34 个 | H2L 分数用 r2, 尾盘用 r4 (0.3.0 口径) |
| 评价域 | 全市场 (基准 000985) / 沪深300 / 中证500 / 中证1000 / 中证2000 / 上证50 / 创业板指 / 科创50 (基准 = 指数本身) | 成分 = 聚源成分表 (`gild_cn_eq_stock_universe_1d_*_member`, 按生效日); 截止日 (2026-08 / 中证1000·2000 2026-07) 之后沿用最后一天 |
| 分组 | 10 组; 上证50 / 创业板指 / 科创50 为 5 组 | [假设] 成分 50~100 只, 10 组每组仅 5~10 只 |
| 方向 | 高分做多 / 低分做多各跑一遍; 看板默认 SPEC 方向 (§4.5 / §11.4 / §11.9), 可切换或单因子翻转 | — |
| 其余回测参数 | 同 §7.2 (r4 params.json): 月末信号 T+1 收盘、单边千 1.5、涨跌停/停牌约束、剔 ST/停牌/不在市、lightbacktest | 全市场结果与 r2 / r4 逐位一致 (已验证) |
| 风格中性 IC | `exploration/neutral_ic.py --out rounds/r5/results/neutral_ic.csv` (全市场, 方向取最新一轮回测记录, 尾盘用 r4) | §11.8 同法 |
| 判定 | 有效 = 月末 IC t ≥ 2 且多空年化 > 0 且多空逐年为正 ≥ 60%; 偏弱 = IC > 0 且 t ≥ 1; 其余无效 | [假设] 看板展示用的分档 |
| 产物 | 脚本 `exploration/build_dashboard.py {run,export}`; 回测 `rounds/r5/results/<域>/<方向>/<因子>/`; 看板 `rounds/r5/dashboard/index.html` + `data/*.json` | — |

### 12.1 r5 结果 (2026-11-21, 544 次回测 0 失败; 看板 artifact 4hGi38bmo4k8yV5frsvPcX)

- 评价起点随域不同: 中证2000 指数 2023-08 才发布 (该域约 3 年样本), 科创50 2020-07 起, 尾盘三因子在上证50 / 科创50 2021-07 起; 统计从组合净值第一次变动起算 (导出层裁掉建仓前平段, 全期因子与平台年化中位差 0.04%)。
- **全市场 · SPEC 方向: 34 个里 24 个有效, 其中 23 个扣掉 Barra 风格后仍显著**; 风格主导 1 个 (ILLIQ, 中性 t −1.14); 偏弱 7 个 (BCVP_15MIN / L2_TAIL_HCVOLES2 / INT_RET_4H / MIN_BETA / PV_CORR / VWCE / VWCR); 无效 3 个 (L2_TAIL_LCVOLES1 / BCVP_5MIN / MIN_VOL_SKEW_AVE)。
- 原始不达标但中性后显著 5 个: BCVP_5MIN / INT_RET_4H / MIN_BETA / MIN_VOL_SKEW_AVE / PV_CORR (信号被风格暴露掩盖)。
- 各域有效个数 (SPEC 方向): 沪深300 10 / 中证500 8 / 中证1000 18 / 中证2000 24 / 上证50 9 / 创业板指 1 / 科创50 1 —— 信号集中在中小盘。
- 跨域最稳 (8 个域里有效的个数): AMP_STD / MIN_RET_STD_STD / MIN_VOL_STD_AVE / MIN_VOL_STD_STD 各 6 个; TR_1H~TR_4H / MIN_IRET_SKEW_STD / MIN_RET_STD_AVE 各 5 个。

## 13 通联全库复现 (0.4.0, 用户 2026-11-22 立项)

### 13.1 来源与对照数据

- **出处**: 通联 (DataYes) 原表采样包 `tonglian_sample.zip` (用户 2026-11-22 提供, 40 分卷 SHA-256 与整体哈希 `841e7eb2…` 已验; 解包于本机 `~/Downloads/tonglian/_unpacked/x/tonglian_sample`, 未复制进仓库)。
  内容: H2L 因子字典 122 (`EQU_H2L_FACTOR_INFO`) / DER 日频特征字典 247 (`HF_DAILY_DER_INFO`, 含 9 张 DER 表 223 列 + 集合竞价表 24 列) + 15 个采样月的三类真值 (2016-05 ~ 2025-03; **2020 年后 10 个月** 与本地 L2 重叠, 约 195 个交易日)。
- 字典只有 英文名 / 中文名 (仅 H2L) / 分类 / 计算时段 (如 `[14:55,15:00]`) / 数据层 (分钟线 / 逐笔成交 / 逐笔委托 / 快照) / 量纲 (如「乘以1e8」), **无公式文档** —— 每列公式须对真值反推。
- 真值转存 `.data/tmp/tonglian_truth/<表>.parquet` (只做格式转换, 只用于对照, 不进因子计算); 工具 `exploration/truth_align.py {convert,der,h2l}`。
- 包内另一助理的复现状态说明 (README_因子复现状态): 「81 个 R²≥0.90」是 **通联 DER 真值 → H2L 真值** 的拟合, 「29 列公式已破 corr=1」是对 **其自身复算版本**; 对通联真值重核见 §13.3。

### 13.2 范围与验收 (用户裁定 2026-11-22)

| 项 | 取值 |
|---|---|
| 范围 | **三类一次全做**: H2L 122 + DER 247 (含尾盘 3 列) + 集合竞价 24, 都作为因子 |
| 已有 29 列 DER | 按通联真值重新破解公式, 6 个 / 29 个 matrix 原地重建; 已有 31 个 H2L 与 r2~r5 结论重跑 |
| 盘口挂单量 (快照类 ~65 列 DER + 10 个 H2L + 竞价 24) | **AQH 用逐笔委托 (成交配对 + 撤单配对) 自建订单簿**, 不等 AlchemistLevel2 (用户明确选择, 破例) |
| 验收 | 2020 年后 10 个样本月逐日截面 **秩相关中位数 ≥ 0.95 = 复现**; < 0.95 = 未破, 写清卡点 |
| 通联 H2L 符号 | 通联 H2L 值多与 20 日均值反号 (ρ≈−0.999), 比较一律看 \|ρ\|; 因子方向按本地回测另定 |
| 复现区间 | 2020-01-02 起 (本地 L2 首日; 分钟线类可更早, 但 H2L 统一从 2020 起) |

### 13.3 对已有 29 列 / 31 个 H2L 的真值重核 (2026-11-22, `rounds/r6/align/`)

- DER 层 (本地 matrix vs 通联 DER, 195 天截面秩相关中位数): ≥0.99 的 8 列 (TR_1H~4H / TRVOL / BCVP / BCVP15MIN / VWCE 0.989); 0.95~0.99 7 列; **< 0.95 的 14 列**, 最低 ISKEW_MIN 0.58 / RSJ_RATIO 0.64 / INTRADAY_BETA 0.67 / OBCVP_ORI 0.68 / OCVP 0.72。
- 根因 ①: 本地用 L2 分钟线的 **成交均价** 当价格, 通联用 **分钟收盘价** —— 2024-05-15 单日试算, 换米筐 1 分钟收盘价后 第 2/3/4 小时收益 0.97→**1.000**, 秩相关直接对上;
  根因 ②: 部分锚点 / 公式不同 (第 1 小时收益、日内收益的起点; 偏度 / 上下波动差 / 日内 BETA 换收盘价后仍只有 0.40~0.71)。
- H2L 层 (r2 score vs 通联 H2L): \|ρ\| ≥ 0.95 的 13 个, 0.90~0.95 9 个, < 0.90 11 个 (最低 MIN_IRET_SKEW_* 0.67); 尾盘三列对 T9 真值 0.89 / 0.90 / 0.98。

### 13.4 数据层与施工顺序

| 阶段 | 数据层 (字典 CATEGORY3) | 列数 | 本地原料 |
|---|---|---|---|
| A | 分钟线 (含 FF3) | DER 88 + 对应 H2L | 米筐 1 分钟线 `cn_cs_quote_1m` (OHLCV + 笔数, 2005 起) + 日线 / 流通股本 |
| B | 逐笔成交 (含 成交+分钟线) | DER 55 | NAS `al2_store/derived/trade_pair` |
| C | 逐笔委托 | DER 39 | 成交配对 ∪ 撤单配对 (+ 委托日汇总); 收盘仍挂着的未成交未撤委托不可见 [待量化] |
| D | 快照 (含 快照+分钟线 / 快照+成交+分钟线) + 集合竞价 | DER 65 + 竞价 24 | 自建订单簿 (逐笔委托重建, 见 [[l2-book-rebuild-traps]] 四坑) |
| E | H2L 122 | — | DER 的 20 日变换 (均值 / 标准差, 部分为组合), 逐个对 H2L 真值核 |

每列流程: 名称 + 时段 + 量纲 → 候选公式 → 6 个抽样日对 DER 真值 → ≥0.95 后进管线全量 → 195 天全量核对 → matrix → H2L 变换 → H2L 真值核 → 回测。

### 13.5 阶段 A 进度 (2026-11-22, 分钟线类首轮)

工具: 实验台 `exploration/der_lab.py` (6 个抽样日 2020-01-14 / 2021-03-16 / 2022-07-15 / 2023-01-13 / 2024-05-20 / 2025-03-17 缓存于 `.data/tmp/tonglian_lab/`);
公式 `exploration/der_min_formulas.py` (列 → 状态 / 公式); 记分表 `rounds/r6/align/der_min_scorecard.csv`。

**确认的通联口径** (对真值反推, 均为抽样日截面秩相关):
- 分钟收益 = 单根 K 线 **收盘 ÷ 开盘 − 1** (不是相邻收盘之比), 首根保留; 换成单根收益后 分钟收益标准差 0.96→0.99, 上行波动占比 0.76→0.93
- 时段 `[a,b]` 两端都含: 尾盘 5 分钟占比 `[14:55,15:00]` = 6 根 (精确 1.000); 开盘成交量占比 = 前 10 根 (精确 1.000)
- 高阶矩: 偏度 = 三阶中心矩 ÷ 方差^1.5; **峰度 = 四阶中心矩 ÷ 方差** (非标准化峰度, 量纲 ×1e8 恰好对上)
- 特质收益 = 对 **流通市值加权** 市场分钟收益回归残差 (特质波动 0.985); 日内 BETA = 与该市场收益的相关系数 (0.934)
- 「先量后价」类相关 = 上一分钟量变满足符号条件的样本上 corr(上一分钟量变, 本分钟价变 / 量)
- K 线最短路径 (单根内 开→高→低→收 与 开→低→高→收 取短) ÷ 成交额 ×1e8 = `TRAJ_LIQ_1` (0.9998)
- 开盘集合竞价量额取米筐 `cn_cs_open_auction` (与逐笔成交竞价成交额逐元一致); 收盘集合竞价 = 米筐 15:00 那根
- **深市开盘价** 通联取的是 09:30 后最初一两秒的成交价 (非集合竞价价), 无固定时间截点可复现 → 依赖开盘价的列 (隔夜收益 0.947 等) 深市有系统偏差

**首轮结果**: 分钟线类 83 列 (另 5 列需要逐笔主动方, 挪阶段 B): **≥0.95 的 46 列**; 结构已定但 < 0.95 的 26 列 (多为高阶矩 / 价格差分相关, 对分钟数据差异敏感);
未破 11 列 (一致交易族 TCV / TCV_L / PCV_GE / NCV_GE、量比 VOLUME_RATIO、日内动量 INTRADAY_MOMENTUM、大成交量反转 REVERSE_STRUCTURE、方差比、价格弹性、模糊度)。

### 13.6 阶段 B / C 进度 (2026-11-22, 逐笔成交 / 逐笔委托类)

管线 `data/pipeline/sources/ugreen/tonglian_der/build_l2.py` (NAS 成交配对 + 撤单配对 ssh 拉取, 用完即删) → `.data/raw/derived/cn_eq_stock_tonglian_der_l2/`;
分钟线类同管线 `build_min.py` → `cn_eq_stock_tonglian_der_min` (1665 天, 已建) → 6 个 matrix 类 `matrix/ugreen/tonglian_h2l_der.py` (原 29 个原地重建 + 新增, 共 76 个)。

**确认的通联口径**:
- 主动方: 一侧委托缺失 → 缺失侧主动; 两侧都在 → 委托号较大 (后到) 的一侧 (按价格涨跌判方向的 tick 规则明显更差)
- 大小单: 按 **该委托当日累计成交额** 分 小 < 4 万 / 中 4~20 万 / 大 20~100 万 / 特大 ≥ 100 万; 各档 (主动买 − 主动卖) ÷ (主动买 + 主动卖) 即 S/M/L/X_ACT (0.94~0.998);
  全天 ACT = 中 + 大 + 特大 合计 (不含小单, 0.973)
- 开盘半小时 [09:30, 10:00) 的 (主动买 − 主动卖) ÷ 成交额 = 开盘买入意愿占比 / 净主买强度 (0.955~0.976)
- 买 / 卖单笔数 = 当日有成交的不同委托数 (1.000); 集中度 = 当日成交额最大的前 500 笔委托占比 (0.965~0.971); 委托平均单笔成交额 80 分位 (0.965)
- 市价单类全部按 **委托数量** 比 (0.998~1.000, 只有深市有委托类型, 覆盖率与通联同为约 55%); 各档委托占比按委托金额 (0.953~0.970)
- 尾盘小单三列 (HCVOLES2 / LCVOLES1 / LCPES) 沿用已有尾盘管线 (§4)

**4 个抽样日结果**: 逐笔类管线 45 列中 27 列 ≥ 0.95; 结构已定但 < 0.95 的 18 列 (孤立 / 跟随成交失衡、大单买卖比例、撤单与成交比、主动买入率等, 0.63~0.94);
主动买入率 (BUY_ACTIVE_RATE / ACTIVE_BUY_RATIO_INTRA) 只有 0.70, 通联的主动方判定在这两列上与委托号法不同, 未破。
集合竞价各阶段成交率 / 撤单率 (T_OR_* / W_OR_* / AUCTION_CANCEL_RATIO) 只有 0.2~0.58: 收盘仍挂着的委托在成交配对与撤单配对里都看不到, 竞价阶段委托集合不全 —— 需要自建订单簿阶段补。

### 13.7 阶段 D 进度 (2026-11-22, 快照 / 集合竞价类)

- NAS 衍生库的 `book_snap_1s` 只有两列参考价 (实为最新成交价, 买卖两列几乎相同), **没有买卖报价与挂单量** —— 快照类必须自建订单簿。
- 订单簿重建 `data/pipeline/sources/ugreen/tonglian_der/book.py` (numba): 只维护各价位挂单总量; 挂单 = 成交配对首笔成交行 ∪ 撤单配对中从未成交的委托
  (沪市要排除已在成交配对出现的委托 —— 沪市委托量是进簿量, 部分立即成交后剩余被撤的委托撤单量 = 委托量, 否则重复挂单);
  成交按两侧委托价各扣成交量, 撤单按委托价扣撤单量; 3 秒快照 (连续竞价时段), 买卖各 5 档。单日约 30 秒。
  2024-05-20 / 2025-03-17: 交叉盘口 0%, 两侧都有报价 98.5%; 2022-07-15 / 2023-01-13 交叉 5~7%。
- 快照类口径破解 (4 个抽样日): 只有 5 档订单失衡率 (0.83) 与 3 秒成交额标准差 (0.85) 接近; 订单失衡量 / 市价偏离度 / 立即交易成本 / 中间价变化率 / 价差等 0.0~0.53,
  无公式文档且量纲显示做过标准化或回归处理, **暂停, 记为未破**; 集合竞价 24 列未开始 (需竞价阶段虚拟撮合)。
- 「快照 + 分钟线」资金流类改用米筐分钟线 + 笔数: 大单资金净流入率 (平均单笔金额前 20% 分钟的 (上涨额 − 下跌额) / 成交额) 0.926、
  大单驱动涨幅 (平均单笔金额前 30% 分钟的单根收益之和) 0.937 (2022 年后抽样日; **米筐分钟笔数 2020~2021 年基本为空**, 这两年此类列缺失)。

### 13.8 H2L 层与因子收录规则 (2026-11-22)

- **H2L = DER 的 20 日变换**: 用全量 DER matrix 做 20 日均值 / 样本标准差 (有效天 ≥ 10), 对通联 H2L 真值 (2020 年后 10 个采样月) 逐日截面秩相关;
  包内另一助理给的 H2L → DER 对应表多处错配 (如早盘温和收益用 20 日均值仅 0.13, 换标准差 0.81), 改为「对应表 + 全 DER 交叉搜索前 2 名」精确评分择优
  (`exploration/h2l_align.py` / `h2l_xsearch.py` / `h2l_pick.py` → `rounds/r6/align/h2l_best.csv`)。
- **H2L 直接日值**: 部分 H2L 在 247 列 DER 里没有对应列, 用 H2L 实验台 (`exploration/h2l_lab.py`, 10 个采样月逐日算候选日值再滚动) 直接对 H2L 真值反推,
  定稿的日值以 `D_` 前缀并入分钟线管线 (如开盘后 5 分钟占比 = 前 5 根成交量 / 日成交量, **10 日**均值, 秩相关 1.000)。
- **收录规则** [假设, 本项目统一口径]: 对通联真值 |截面秩相关| ≥ 0.95 记「复现」; 0.80~0.95 记「近似」, 照样收录进 factor.py (描述里标明);
  < 0.80 不收录, 列入 `rounds/r6/align/unreplicated.csv` 并写明卡点。
- **因子命名**: H2L 用通联原名 (已有 31 个沿用原 factor_code); DER 加前缀 `DER_` (与同名 H2L 区分); 尾盘三列沿用 `L2_TAIL_*`; 竞价特征 (未破) 预留 `AUC_`。
  DER 因子取 **当日值** (不平滑) [假设]; H2L 取规定窗口变换。
- **方向** [假设]: 通联 H2L 值本身多与本地 20 日均值反号, 不能拿来定方向; 统一按本地全样本月末 Rank IC 符号定 (同 §11.9 的用户裁定思路), 回测与看板两个方向都跑。
- 生成方式: `exploration/build_specs.py` 汇总 → `exploration/_factor_specs.csv` → `exploration/gen_factor_py.py` 生成 factor.py 的 H2L / DER 段 (尾盘段手写保留)。

### 13.9 第一层细颗粒度聚合与全量逐笔口径 (2026-11-22 晚)

**架构切换 (用户裁定「放本地; 我们的 L2 有快照; 现在就切」)**: 不再用逐笔委托重建订单簿, 改用 NAS 7z 原始归档里的真快照;
所有高频原料先压成**第一层**细颗粒度聚合 (管线 `data/pipeline/sources/ugreen/l2_cagg/`, 本地 `.data/raw/derived/cn_eq_stock_l2c_*`, 约 130 MB/天),
第二层按参数聚合成日频中间量, 因子只读第二层 / matrix。每天的 7z 只从 NAS 读一次 (先整包拷本地, 再依次解出 行情 / 逐笔委托 / 逐笔成交)。
第一层表: 快照分钟摘要 / 竞价快照 / 日内关键时点 (`snap_*`), 分钟流量 / 委托金额分档 / 成交双方分档 / 日级统计 (`flow_min` `ord_size` `trd_pair` `flow_day`)。

**关键发现: 委托类必须用 7z 全量逐笔委托** — al2 成交配对 ∪ 撤单配对看不到「全天既未成交也未撤」的挂单 (笔数 6~8%, 金额 10~13%),
这正是 §13.6 竞价 / 市价 / 撤单类卡在 0.2~0.89 的原因。换全量委托后 (抽样日 2024-05-20 / 2023-01-13):

| 列 | 口径 (通联) | 秩相关 |
|---|---|---|
| T_OR_OP1 / BUY_ / SELL_ | **开盘成交量** ÷ 开盘竞价阶段一 [09:15, 09:20) 委托量 ×1e4 (全量 = 2 × 量 ÷ (买 + 卖)); 开盘成交量 = **截至 09:30:01 之前**的累计成交 (集合竞价 + 连续竞价第一秒, 逐股逐值精确) | 1.000 |
| T_OR_OP2 / BUY_ / SELL_ | 同上, 分母换阶段二 [09:20, 09:25) 委托量 | 0.9999~1.000 |
| T_OR_CP / BUY_ / SELL_ | 收盘集合竞价成交量 ÷ [14:57, 15:00) 委托量 (全量 ×2), **不乘 1e4** | 1.000 |
| W_OR_OP1 / BUY_ / SELL_, AUCTION_CANCEL_RATIO | 阶段一内撤单量 ÷ 阶段一委托量 ×1e4 (AUCTION_CANCEL_RATIO 与 W_OR_OP1 相同, 记别名) | 1.000 |
| MARKET_OR / MARKET_LIMIT_OR / MARKET_B(S)_LIMIT_B(S)_OR 等 8 列 | 市价委托量 (深市类型 1 / U, 有成交) ÷ 全量限价委托量 ×1e8; 只有深市有值 | 1.000 |
| LIMIT_BUY_LIMIT_OR | 全量限价买委托量 ÷ 全量限价委托量 | 0.999 |
| TRADE_CBUY / CSELL / C_RATIO | 撤单量 (买 / 卖 / 合计) ÷ 全天成交量; 深市逐值精确, 沪市差在个别股的成交量口径 | 0.999 |
| S / M / L / XLS_ORDER_RATIO | 全量新增委托金额分档占比 | 0.970~0.990 |
| ORDER_ISLAND_BUY(SELL)_MU / SD | 全天新增委托按 (时刻, 委托号) 排序后**连续同向的游程长度**均值 / 标准差 (卖方均值取负) | 0.994~0.998 |
| OIR | 3 秒快照 **五档**挂单失衡 (买 − 卖) ÷ (买 + 卖) 的日均 (连续竞价分钟均值再平均) | 0.984 |
| DEAL_AMOUNT_VOL | 分钟成交额标准差 (快照分钟线) | 0.924 (近似) |

数据完整性: 2020-01 快照 66 列 (无行尾逗号)、2021 起 67 列; 沪市逐笔成交的代码字段是空字节 (awk 会截断, pyarrow 不受影响);
2021-07-23 前沪市无逐笔委托, 委托类沪市缺失 (与 al2 同); 深市市价委托价格为负数, 文件里以无符号整数写出 (按无价格处理)。

**快照 / 竞价类续破** (原始 3 秒快照系统扫描 + 竞价快照; 2020-11-16 等):

| 列 | 口径 | 秩相关 |
|---|---|---|
| PRESSURE | 五档挂单失衡在 [14:00, 14:57) 的均值 | 0.965 |
| PRSI | 平均相对价差 ÷ 平均 3 秒成交额 | 0.991~0.998 |
| CPQSI | 平均相对价差 ÷ 全天成交额 | 0.960~0.965 |
| SPREAD_DATE / MCI_IMB | 与 OIR (五档失衡日均) 截面排序 0.97 / −0.96, 记 OIR 的别名, 不单独成因子 | 0.97 / 0.96 |
| STAGE_TWO_CLOSE | 09:25 前最后一张快照的虚拟成交价 | 1.000 |
| STAGE_ONE_RET | 阶段一最后虚拟价 ÷ 阶段一首个有效虚拟价 − 1 | 0.992~1.000 |
| STAGE_ONE / 阶段二 UP / DOWN_LIMIT | 虚拟价触及涨跌停 (米筐涨跌停价) | 逐值命中 0.999+ |
| OVERNIGHT_RET | 09:24:30 虚拟价 ÷ 前收 − 1 | 0.969 |
| VOI (近似) | 五档 VOI 日均 (第一层补列 voi5) | 0.906 |
| STAGE_TWO_RET / LAST_MINUTE_RET / LAST_HALF_MINUTE_RET / JUMP_RET (近似) | 通联竞价时钟比本地快照晚约 25 秒且不固定, 取 09:24:33~36 附近最优时点 | 0.81~0.93 |
| DEAL_AMOUNT_VOL / ESI (近似) | 分钟成交额标准差 / 有效价差 ÷ 平均 3 秒成交额 | 0.93 / 0.84 |

**第二层**: `data/pipeline/sources/ugreen/l2_cagg/der.py` 只读第一层 + 米筐日线 (前收 / 涨跌停价) → `.data/raw/derived/cn_eq_stock_tonglian_der_l2c/`
(每股每日一行, 列与状态见 `der.STATUS` / `der.ALIAS`), 替代 §13.6 的 al2 配对口径管线; 真值核对 `exploration/der_l2c_align.py` → `rounds/r6/align/der_l2c_vs_truth.csv`。
2020-01 的 12 个真值日首核: 48 列 ≥ 0.95 (竞价成交 / 市价 / 孤岛 / 委托金额分档 / 撤单比多为 0.9999~1.000)。
曾发现并修正: DuckDB 整数除法对负数向零截断, 竞价段分钟号错位一分钟 (竞价撤单比 0.87 → 修后应回 1.000, 已跑的天由补列命令重算)。

**仍未破** (2026-11-23 盘点, 扣除当日新破后共 113 列 + 8 列依赖逐笔类): 快照 / 竞价类 34 (MPB / MPC_* / BREAK_LEVELS / BEHAVIOR_SENTIMENT 0.74 / CROWD_* / HP_* / LP_APB / CORR_* / RET_PRED* / *_COM_* / 竞价委托与未成交量等);
逐笔类 45 (大单族 BIG_* / BB_SB_* / SHORT_B_LONG_S 成交份额穷举 ≤ 0.53 需按委托级重新定义大单、TOX / TRIX / LMS / LAMBDA、MEMO_SKEW / KURT 0.40、早盘买卖比 0.68、孤立 / 跟随成交失衡 0.67、主动买入率 0.70 等);
分钟线 + H2L 低一致度 34 (TR_PURE_* / GMM_* / MINTVAL_* / RESILIENCY / ILLIQ 买卖版等)。分组任务书 `exploration/crack_briefs.md` (A 快照 / B 逐笔 / C 分钟线, 三组互不依赖, 同时最多两组)。

**2026-11-23 全历史构建事故与修复** (首晚只成 166 天):
- 内存: 2024-09 下旬起大成交量日 (单日委托 1.3~1.6 亿笔) 逐笔聚合第一步溢出 (132 天) —— 深市撤单回查委托价要拿全部委托建哈希表, 2 GB 上限不够。
  改为按股票哈希分 4 块、只用深市委托、落临时 parquet 供后续步骤共用; 另加溢出后单线程重跑兜底。2025-03-04 实测聚合 133 秒、进程峰值 6.5 GB。
- NAS 掉线: 04:05 起 SMB 挂载丢失, 工作进程逐天拷贝失败空转 4.5 小时 (541 天记失败)。重挂后挂载点改变 (钥匙串凭据被拒, 改用配置凭据挂到另一路径),
  7z 路径改走 `.data/raw/level2_xianyu` 链接不再写死; 工作进程与预取在 NAS 不可读时原地等待, 连续 5 天失败熔断。

**r6 有效因子的逻辑与风格** (2026-11-23, 143 个, 全市场月末 IC t ≥ 2 共 113 个 (看板严口径再加多空条件为 98 个); 本表「有效」只看 IC t ≥ 2; Barra 暴露 = 按 SPEC 方向的月末截面秩相关均值, `rounds/r6/results/style_expo.csv`):

| 族 | 个数 / 有效 | 全市场 t | 沪深300 t | 上证50 t | 中证2000 t | 中性化 t | 市值 | 流动性 | 残差波动 |
|---|---|---|---|---|---|---|---|---|---|
| 分钟量变→下一分钟量 / 价的传导相关 | 24 / 24 | 6.3 | 2.6 | 2.3 | 3.8 | 6.9 | −0.02 | −0.31 | −0.26 |
| 分钟收益 / 成交量分布形态 (峰度 / 偏度 / 波动的波动) | 35 / 31 | 4.3 | 1.9 | 1.7 | 3.6 | 5.4 | +0.10 | −0.28 | −0.25 |
| 换手与成交量节奏 | 17 / 17 | 4.3 | 2.2 | 2.1 | 3.2 | 5.2 | +0.19 | −0.60 | −0.40 |
| 开收盘成交量占比 | 11 / 9 | 3.7 | 0.7 | 0.2 | 2.7 | 3.3 | −0.05 | −0.18 | −0.12 |
| 日内 / 隔夜收益反转 | 27 / 15 | 2.5 | 1.2 | 0.5 | 2.1 | 2.9 | 0.01 | −0.05 | −0.05 |

- 有效因子整体市值暴露中位 +0.01 (不是小盘因子), 共同点是**流动性 −0.29 / 残差波动 −0.22**: 方向一致指向「换手低、分钟级波动平稳、量的冲击消退快、价格不被追着走」的股票;
  换手 / 波动形态族市值 +0.2 左右, 所以在沪深300 / 上证50 仍有效 (300 域 63 个、50 域 50 个 t ≥ 2)。
- 真正的小盘因子只有流动性水平类 (K 线路径非流动性 / 成交量波动 / 集合竞价占比, 市值 −0.3~−0.4): 中证2000 t 2.3~4.7, 沪深300 / 上证50 为负。
- 中性化后 IC 剩 36~55%, 中性 t 不降反升 —— 一半是低波动 / 低换手风格, 另一半是 Barra 日频风格解释不了的分钟级信息。

### 13.10 B 组 (逐笔成交 / 逐笔委托类) 破解与合入 (2026-11-23)

任务书 `exploration/crack_briefs.md` B 组 45 列; 公式 `exploration/crack_B.py`, 总表 `rounds/r6/align/crack_B.csv` (6~20 个真值日)。合入: 第一层第 3 版 + 第二层 `der.py`。

**确认的通联口径**:
- 主动买入率类 = **逐分钟**主动买量 ÷ (主动买 + 主动卖) 的**分钟均值** (全天加总后相除只有 0.70; 字典标「分钟 K 线」层即此): BUY_ACTIVE_RATE [09:30, 15:00] / ACTIVE_BUY_RATIO_INTRA [10:00, 14:26) 0.998; SELL_ACTIVE_RATE ≡ 1 − BUY (别名)。
- 「1P0 大单」= 委托全天累计成交额 ≥ **同方向** (买单 / 卖单分开) 有成交委托成交额的 均值 + 1σ (买卖合并 0.93; 时段内重算 0.6):
  BIGBUY_BIGSELL_1P0 (全天双方大单成交额占比) 0.998 / BIGBUY_1P0_AFO (开盘竞价 + 09:30~10:00 买方大单) 0.997 / BIG_B_BIG_S_1P0_AFO 0.997 / _BFC (14:30~14:57) 0.991。
- EARLY_BUY_SELL_RATIO = ln([09:30, 10:30) 买方新增委托平均单笔量 ÷ 卖方) 逐值相等; SELL_SUB_BUY = SELL_NUMBER − BUY_NUMBER (真值逐值恒等) 0.9997。
- LMS = 全天新增委托方向序列 (按 时刻, 委托号 排序, 买 +1 卖 −1) 1~10 阶去均值自相关的均值 0.984 (4 天全量委托, 2022~2025)。
- 孤立 / 跟随成交按**主动委托**计数 (同一主动委托多笔成交合并, 时刻取首笔): ISOLATE = 与前后相邻主动委托都不在同一毫秒 0.946 (近似); FOLLOW = 与前或后一个同一秒 0.952 (2022 后 0.955~0.970, 2020~2021 0.84~0.91)。
- RL_OBC_ORDER_RATIO = −(开盘竞价 + 09:30~10:00 成交额) ÷ 连续竞价成交额 0.959 (排序口径; 真值 ≈ 0.8 − 1.8 × 占比, 精确变换未破)。
- 近似收录: BUYSELL_SHEET = 卖单数 − 买单数 (连续竞价有成交, 不归一化) 0.90; NET_INFLOW_L_RATIO_L = 按分钟大单成交额选前 30% 分钟的 (涨额 − 跌额) ÷ 全天成交额 0.868;
  BUY / SELL_RATIO_L (前 500 大占比) 0.853; ORDER_RATIO_L (两侧前 500 大占比均值) 0.83; NET_BUY_RATIO_L 维持 ≥2 万元占比之差 0.865 (前 1000 大之差 0.864, 日表已备);
  BB_SB_BS_SS 记 BIGBUY_BIGSELL_1P0 的近似别名 (0.824)。
- **TOX 按近似收录 (0.92), 但它是代理量「1 ÷ 全天新增委托笔数」, 不是通联公式** (按用户定的「0.80~0.95 记近似照样收录」规则执行); 字面「订单流毒性」VPIN (50 桶, 委托 / 成交) 只有 0.69~0.70。

**挂单时长假设判负** (主会话提出, 限 1 小时验证): 名字带 LS / SS 的 5 列 + RL_LONG_ORDER_RATIO 四个字母位 = 买方大小 · 买方挂单时长长短 · 卖方大小 · 卖方挂单时长长短 (长 = 同方向均值 + 1σ);
委托存续 (撤单或末笔成交 − 委托时刻) / 首笔成交等待 / 成交时已挂时长 三种定义, 4 天最高 0.51, 加长短维度反比只看大小 (0.82) 更差 → 大单分档表不加长短标记。

**第一层第 3 版** (`l2_cagg/flow.py`, 2026-11-23 副本开发 → 单日两关验证 → 整文件原子替换):
- 新表 `cn_eq_stock_l2c_trd_big` (股票 × 粗时段 × 主动方 × 买方大 × 卖方大: 笔 / 量 / 额), 不计入「已建完」判定;
- 分钟流量表原地加列 `a_tk_bb / a_tk_sb` (该分钟、该主动方成交中买方 / 卖方是大单的成交额; 挂在主动方那一行, 行数不变);
- 日表加 `top1000_B/S`、`osgn_n / osgn_ss / osgn_p1..p10 / osgn_c1..c10` (委托方向滞后积)、`aggr_n / aggr_iso_B/S / aggr_fol_B/S`; schema_v = 3。
- **补列标记改看 `osgn_p1`** (原标记是 schema_v 列, 判定只看列在不在, 改值不会触发补列); 替换后状态显示 216 个已建天全部「待补」。
- 单日验证 (2024-05-20, 同一份解析结果新旧版各跑一次): ① 行数一致, 计数 / 文本列逐值相同, 空值位置一致, 浮点求和列相对差 ≤ 1e-13
  (未改动的查询同样有此差异 = DuckDB 多线程求和次序不定; 落盘多为单精度); ② 新列 → 公式对真值: LMS 0.980 / 大单族 0.991~0.998 / 孤立 0.947 / 跟随 0.962 / 大单净流入 0.870。
- 代价: 单日逐笔聚合 165 → 271 秒。真值月另起补列进程 (`logs/runs/l2_cagg/backfill_truth.sh`), 其余月份由主流程结束后的 after_all.sh 补。

**未破列的价值筛选** (`exploration/truth_ic_screen.py`, B 组提出、主会话同意): 直接拿通联真值算预测力 —— 真值日 T 出信号、T+1 收盘起持有 5 / 20 日, 逐日截面秩 IC 按月平均,
|跨月均值| ≥ 0.02 且 |t| ≥ 2 = 有预测力 [假设: 只有 10 个采样月]。B 组 24 个未破列: **有预测力 11 个** (TRIX −0.067 / BUY_RATIO_L_TRANS_O −0.070 / MEMO_KURT、MEMO_SKEW /
SHORT_B_LONG_S_1P0 / SB_SB_SS_LS / BB_SB_BS_LS / BUY、SELL_LAMBDA / RL_LONG_ORDER_RATIO / NORMAL_BIG_BUY_RATIO, 继续破); **无预测力 13 个记不收录**
(MOM_L_LARGE_ORDER / NET_ACTIVE_INT_TRANS_O / INTENT_INT_TRANS_O / NET_BUY_RATIO_L_TRANS_O / NET_BUY_CONCENTRATE / LIQ_ELAS / AFH_OPEN / AFH_CLOSE / NORMAL_BIG_BR_OPEN / BIG_BUY_RATIO /
SB_SB_BS_LS_BFC / BB_SB_SS_LS / RET_OPEN_2AL1)。结果 `rounds/r6/align/truth_ic_screen_B.csv`, `build_specs.py` 生成 unreplicated.csv 时写入卡点。

**第二轮** (2026-11-23 下午; 公式 `crack_B.py` 的 `FORMULAS_R2`, 6 个抽样日 2020~2025):
- **长短族 6 列破解**: 名字每方两位 = 大 / 小 (B / S) + 短 / 长 (S / L), 依次买方、卖方; **长 = 委托成交跨度 (末笔 − 首笔成交毫秒, 全天含竞价) ≥ 同方向全部有成交委托跨度的 均值 + 1σ**,
  大单仍是第 3 版的同方向 1σ; 分子 = 对应组合的成交额, 分母 = 同时段全部成交额。SHORT_B_LONG_S_1P0 (买短卖长, 不限大小) 0.987 / BB_SB_BS_LS 0.989 /
  BB_SB_BS_SS 0.986 (由 BIGBUY_BIGSELL_1P0 的近似别名升为正式列) / BB_SB_SS_LS 0.978 / SB_SB_BS_LS_BFC (14:30~14:57) 0.989 / SB_SB_SS_LS 0.985。
  第一轮「从委托时刻起算的挂单时长」三种定义都 ≤ 0.51, 换成「成交跨度」即对上。BB_SB_SS_LS、SB_SB_BS_LS_BFC 第一轮按预测力筛为不收录,
  但与另 4 列共用同一字段、零额外成本到了 ≥ 0.97, 按「≥ 0.95 即复现」收录 (主会话决定: 预测力筛选只决定要不要花时间破)。
- BUY_RATIO_L_TRANS_O = 09:30~10:00 成交笔数 0.988 (排序口径; 真值 ≈ 笔数 × 0.0025, 约 15% 个股的缩放差异未解释), 第一层现有字段。
- TRADE_IMB_ISOLATE: 孤立 = 与前后相邻主动委托都不在同一毫秒 **且该主动委托只成交 1 笔** → 0.946 升为 **0.979** (每年 ≥ 0.974); 跟随加「单笔 / 多笔」条件都更差, FOLLOW 维持 0.952。
- 未破 (最好成绩与卡点): TRIX 0.77 (真值 ≈ 换手^0.96 × 残差, 残差与竞价撤单率 +0.37、股价 −0.32 相关); MEMO_SKEW 0.47 (新增委托到达间隔的形态; 补充轮由 0.40 提高) / MEMO_KURT 0.30 (连「对哪个分布求矩」都没定);
  BUY_LAMBDA 0.58 / SELL_LAMBDA 0.33 (分钟回归 / Amihud / 逐笔冲击 / Hasbrouck 都试过); RL_LONG_ORDER_RATIO 0.66 (长单成交额占比最近);
  NORMAL_BIG_BUY_RATIO 0.52 (真值紧贴 0.5、偏离按 1/√N 缩小, 是约 1/9 委托的样本比例, 大单集合必须与通联逐一致才会高相关)。
  SECTVAL_KURT (C 组转来): 候选日值作为第 4 版 `sec_av_*` 上线, 待真值月补列后验 20 日变换。OVAL_MBSR 无预测力, 不收录。

**第一层逐笔第 4 版** (2026-11-23 13:44) 与 **第 5 版** (同日 14:12), 均为 副本开发 → 单日两关验证 (2020-11-16, 同一份解析结果新旧版各跑一次) → 整文件原子替换:
- 第 4 版: 大单分档表 `trd_big` 再加 买方长 `bl` / 卖方长 `sl` 两个分组键 (单日 23 万 → 42 万行, 约 +3 MB/天); 日表加 连续竞价每秒平均单笔成交额 (额 ÷ 笔) 的对数 1~4 阶和
  `sec_av_l1..l4` (双精度: 算峰度要从原始矩扣均值) 与有成交秒数 `sec_av_n`。验证: 原有四表逐值一致 (浮点相对差 ≤ 1e-13, 大单分档表按旧键汇总回去逐值一致); 6 个长短列 0.983~0.997。聚合 +11%。
- 第 5 版: 日表加 孤立且只成交 1 笔的主动买 / 卖委托数 `aggr_iso1_B/S`; 验证: 原有各表逐值一致, TRADE_IMB_ISOLATE 0.948 → 0.987 (单日)。补列标记改看 `aggr_iso1_B`。
- 第二层 `der.py` 合入长短族 6 列、BUY_RATIO_L_TRANS_O, TRADE_IMB_ISOLATE 改用新口径 (第一层旧天自动退回只看时间孤立)。
- 已建的天全部变「逐笔待补」; 真值月补列进程里第 4 版前已补的 2020-01 约 10 天也重新变待补, 由主流程结束后的 after_all.sh 补, 故真值全量核对里这几天缺第 4 / 5 版列。

### 13.11 A 组 (快照 / 集合竞价类) 破解与合入 (2026-11-23)

任务书 `exploration/crack_briefs.md` A 组 34 列; 公式 `exploration/crack_A.py`, 总表 `rounds/r6/align/crack_A.csv`。结果: 3 列复现 + 4 列近似 + 27 列未破。合入: 第一层快照第 4 版 + 第二层 `der.py`。

**确认的通联口径**:
- **竞价取数时点分交易所**: 阶段二「最后一张」= 深市 09:24:36、沪市 09:24:33 (含) 之前最后一张竞价快照 (深市竞价快照固定每 9 秒一张, 沪市时刻错开; 通联时钟比本地晚约 25 秒)。
  按此取数未成交比逐值相等 96~99.6%; 余下多为「通联记 0、本地有变动」= 个别股票通联少收一张快照, 规则补不了。
- STAGE_TWO_LEAVE_RATIO = (买方未成交量 − 卖方未成交量) ÷ 虚拟成交量, 取阶段二最后一张 —— 0.985 (10 天, 最低 0.975)。
- VOLUME_RATIO_AUCTION (通联竞价表列名 VOLUME_RATIO) = 阶段二最后一张虚拟成交量 ÷ (过去 5 个交易日平均日成交量 ÷ 240), 停牌日不计 —— 0.958 (10 天, 最低 0.915)。
- BEHAVIOR_SENTIMENT = 连续竞价「最新价 ≥ 上一张快照卖一」的成交量 ÷「最新价 ≤ 上一张快照买一」的成交量 —— 0.996 (2020-11-16 第一层段表单日; 真值 IC 无预测力)。
- 近似收录 (10 天中位): LAST_QUARTER_MINUTE_RET (最后一张 ÷ 深 09:24:27 / 沪 09:24:20 前最后一张 − 1) 0.869 / STAGE_TWO_LAST_UP (收于阶段二最高且高于阶段二首张, 二值) 0.837 /
  STAGE_ONE_COMMISSION (首张 → 09:20 买方未成交量对数变化 − 卖方) 0.827 / STAGE_TWO_COMMISSION (09:20 → 最后一张, 同上) 0.817。
- 分交易所截止时点顺带改进已有列 (10 天中位, 旧 → 新): LAST_MINUTE_RET 0.904 → 0.912、LAST_HALF_MINUTE_RET 0.873 → 0.883、OVERNIGHT_RET 0.970 → **0.976 (升为复现)**;
  JUMP_RET 用新时点反而降 (0.794 → 0.780) 维持原式; STAGE_TWO_RET 不变。
- 行业隔夜三列 OVERNIGHT_RET_IND_1ST / 2ND / 3RD = 同行业 OVERNIGHT_RET 等权平均 (2020-11-16 用通联分组复算逐值 100%), 行业是**申万 2014 版** (2020~2025 恒为 28 / 104 / 227 组);
  本地 matrix 2021 年后只有 2021 版一级; 聚源 `LC_ExgIndustry` 有申万 2014 版 (分类标准 24, 5158 家, 最后一次发布 2022-01-05, 之后新上市股票无此分类)。
  IC 弱 (三级 t 1.95), 暂不收录; 要补时用标准 24 建一 / 二 / 三级 matrix, 2022 年后新股记缺失。

**第一层快照第 4 版** (`l2_cagg/snap.py`, 2026-11-23 副本开发 → 单日两关验证 → 整文件原子替换, 12:10 上线):
- A 组需要的四类字段都只用于全天 [09:30, 15:00] 的列, 不按分钟存 (按分钟存会让分钟表每天 55 → 111 MB, 全历史多约 100 GB, 磁盘逼近停机线), 落三张新表:
  `cn_eq_stock_l2c_snap_seg` 股票 × 半小时段 (8 段) 的主买 / 主卖量额笔数快照数、吃穿档数、3 秒序列一~四阶和与交叉积 / 一阶滞后积 (含价格水平和, 双精度);
  `cn_eq_stock_l2c_snap_px` 股票 × 最新价价位的成交量额笔数 / 停留快照数 / 主买主卖量 / 首末分钟; `cn_eq_stock_l2c_snap_fft` 股票 × 4 种成交量序列 × 4 种频谱统计 × K 档累计占比。
  三表每天合计约 12 MB (2020), 全历史约 20 GB。分钟表 / 竞价表不变; 日表加版本列 `snap_v` = 4, **快照补列标记改看它**。
- 单日验证 (2020-11-16): ① 原有三表逐值相同; ② 行为情绪 0.996, 频谱表复现 A 组单日最好结果 (FFTV50 0.891 / FFTV5 0.844 / FFTV20_3S 0.783), 段表 / 分钟表 / 价位表三方成交量相对差 ≤ 1e-7。
  代价: 快照阶段 63 → 72~96 秒, 内存峰值不变 (约 4 GB)。
- 已建的天全部变「快照待补」, 与逐笔补列在主流程结束后的 after_all.sh 里共用一次 7z 读取。

**未破 27 列的去向** (预测力 = A 组用真值算的截面 IC): 有预测力、需要新字段才能继续试的 12 列 —— CORR_PM / PV / PVPM、HP_DEAL_RATIO / HP_VOL_RATIO / LP_APB_RATIO、MPC_MAX / MPC_SKEW、
CROWD_FFTV5 / 50 / 20_3S、BREAK_LEVELS —— 第 4 版字段已备, 待全量后在多日上继续破; 有预测力、不需新字段: RET_PRED / RET_PRED_0935 (用到当日隔夜收益与个股历史, 逐股回归最高 0.48)、
REVERSE_APT_CUT (0.77); 公式已定缺数据: 行业隔夜三列; **无预测力记不收录**: COM 四列、SPREAD、GAMMA_BIAS、MPB 日值、STAGE_TWO_LAST_DOWN、OVERNIGHT_RET_BM (全市场同值, 不能做截面)。

**第二轮** (2026-11-23 下午; 新表当时只补到 2020-01 的 5 天, 需要逐张快照的假设另用 2020-11-16 原始快照): **无新破列, 不提新字段**。
- BEHAVIOR_SENTIMENT 在段表上复核: 5 天中位 0.995 (最低 0.991), 数值比例 1.002 → 复现。
- 未破列都卡在「定义不明」, 不是字段不够: 频域三列频谱表稳定在 0.85 / 0.88 / 0.73 但量级差 4~7 倍 (FFTV50 恰为 1 的都是冷门股 → 通联序列很短, 未找到是什么序列);
  CORR 三列段表拼出的 13 种日级相关 ≤ 0.63; 高位 / 低位成交三列价位表 7 种门槛 ≤ 0.56; MPC_MAX 分钟末中间价全天最大回升 0.58 (2023~2024 单日 0.74~0.79, 真值与本地倍数逐年变 → 另有标准化),
  MPC_SKEW ≤ 0.17; BREAK_LEVELS (向上 − 向下吃穿档数) ÷ 有成交快照数 0.764; REVERSE_APT_CUT 0.771 (C 组另给出快照分钟表口径 0.79~0.83, 见 §13.12);
  RET_PRED 两列: 真值内部用「个股 + 三级行业隔夜收益 + 竞价其他 6 列」截面回归 R² 只有 0.3~0.6 且系数逐日变 → 疑为通联自有模型输出;
  BUY / SELL_ILLIQ 快照口径日值 ≤ 0.74, 维持 C 组分钟线近似。
- 能覆盖任意定义的只有逐张快照原序列 (每天 60~140 MB, 全历史 100~230 GB), 磁盘放不下, 不存。

### 13.12 C 组 (分钟线类 DER + H2L 低一致度) 破解与合入 (2026-11-23)

任务书 `exploration/crack_briefs.md` C 组 34 列; 公式 `exploration/crack_C.py`, 总表 `rounds/r6/align/crack_C.csv`。
DER 列在 6 个抽样日 (2020-01-14 … 2025-03-17) 上核, H2L 列在 10 个采样月逐日核 (186~195 天; 依赖分钟笔数的列只有 2022 年后 156 天)。
结果: **8 列复现 + 8 列近似 + 18 列未破**; 另顺带 TCV 复现、TR_PURE_2H 由近似升为复现、TR_PURE_0H 略升。合入: 分钟线管线 `tonglian_der/formulas_min.py` (原地扩列) + matrix 新组 + H2L 新变换。

**范围更正** (按字典「数据层」): BUY_ILLIQ / SELL_ILLIQ 属快照层 (应归 A 组; 本组给分钟线近似), SECTVAL_KURT / OVAL_MBSR 属逐笔层 (转 B 组);
APT_INFLOW / OUTFLOW / NET_INFLOW_RATIO 字典标分钟线, 归本组 (任务书原记为依赖逐笔)。

**DER 分钟线类** (r = 单根 K 线 收盘 ÷ 开盘 − 1; 一字 K 线 = 最高 = 最低):

| 列 | 口径 | 秩相关 |
|---|---|---|
| INTRADAY_MOMENTUM | −0.476·隔夜 −0.588·第 1 小时 +0.76·第 2 小时 +1.5·第 3 小时 +1.0·第 4 小时 (各段 = 段末收盘 ÷ 段首价 − 1) **[拟合值]** 权重为 6 天全样本 OLS (R² 0.9994); 取整 −0.5 / −0.6 / 0.75 / 1.5 / 1.0 为 0.9995 | 0.9996 |
| TCV | 1 − 第 2~239 根中实体 ÷ 振幅 ≥ 95% 的 K 线成交量 ÷ 全天成交量 (真值层逐值 = 1 − PCV_GE − NCV_GE) | 0.991 |
| TCV_L | 1 − 全部 240 根中「实体 ÷ 振幅 ≥ 95% 或一字 K 线」的成交量 ÷ 全天成交量 (不算一字 K 线时 0.83) | 0.991 (195 天 0.995) |
| VWPIN (近似) | 成交量加权的 r⁶ 均值 × 1e16 —— 经验近似, 真值跨 15 个数量级, 4~8 次方秩相关相同, 结构未定 | 0.938 (195 天 0.927) |
| ACTIVE_SELL_OPEN (近似) | 开盘 30 根: −Σ 成交量 × 主动买比例 ÷ 同时段成交量; 主动买比例 = 0.5·Φ(r ÷ 全天 r 标准差) + 0.5·(实体 ÷ 振幅 × 0.5 + 0.5)。真值恒负、实为「主动买占比」取负; 逐笔主动方只有 0.54 | 0.819 (195 天 0.802) |

**H2L** (宽表 = 日期 × 标的; r20m = 20 日均值, 有效天 ≥ 10):

| 列 | 口径 | 秩相关 |
|---|---|---|
| TR_PURE_1H / 2H / 3H | **新变换「先滚动、再截面对数回归取残差」**: 各小时换手 (DER TR_kH) 与全天换手 (TR_0H~TR_4H 之和) 先各自 r20m, 再逐日横截面 OLS log(小时) ~ log(全天), 取残差 (原小时占比 r20m 0.72 / 0.848 / 0.79) | 0.969 / 0.984 / 0.994 |
| TR_PURE_REFORM | 五段纯净换手加权和 −0.243·第 0 −0.213·第 1 +1.0·第 2 +0.957·第 3 −1.209·第 4 **[拟合值]** 186 个真值日逐日回归的中位权重 (逐日 R² 0.91~0.98, 第 1 / 4 段权重较不稳) | 0.971 |
| TR_PURE_4H / 0H (近似) | 同上 (通联值与残差反号); 0H 现以 OCVP r20m 作别名 (0.9365), 改用此式略好 | 0.941 / 0.941 |
| APD_STD | cv20(D_N_SD): 20 日 标准差 ÷ 均值 (原 TRVOL 20 日标准差 0.71) | 0.997 |
| MINTVAL_MTS | r20m(D_MTS) | 0.964 |
| GMM_MEAN | r20m(D_R_MEAN) (通联值反号; 未见高斯混合或跳价筛选) | 0.954 |
| GMM_DMEAN (近似) | 暂用 r20m(D_R_MEAN); 真值 ≈ 0.5·GMM_MEAN + c·60 日均值, 疑为「短期 − α·长期」均值差, 长窗口 > 60 日待验 | 0.844 |
| MINTVAL_QUA (近似) | r20m(D_APT_Q50_MEAN) (真值与 MINTVAL_SKEW 互相关 0.97, 本质为偏度类) | 0.877 |
| CDPP (近似) | (DP_POS_P_CORR − DP_NEG_P_CORR) 的 20 日均值, 窗口须满 20 天; 上限受两列 DER 的分钟线差异限制 | 0.863 |
| BUY_ILLIQ / SELL_ILLIQ (近似) | 40 日均值(D_AMIHUD) —— 快照层列的分钟线近似 (买卖不分) | 0.938 / 0.914 |

**新登记日值** (§13.8 D_ 前缀, 分钟线管线逐日算):
`D_N_SD` 分钟成交笔数日内标准差 · `D_MTS` corr(分钟平均单笔成交额, 分钟成交量) · `D_R_MEAN` r 日内均值 · `D_APT_Q50_MEAN` 分钟平均单笔成交额 中位数 ÷ 均值 · `D_AMIHUD` |收盘 ÷ 开盘 − 1| ÷ 日成交额。
**米筐分钟笔数 2020~2021 年基本为空**: D_N_SD / D_MTS / D_APT_Q50_MEAN 这两年为空 (与已有 D_MTE / NET_INFLOW_L_RATIO / MOM_L 同), 对应 H2L (APD_STD / MINTVAL_MTS / MINTVAL_QUA) 2020~2021 无值,
回测这三个因子实际起点为 2022 年 (前 20 个交易日为窗口预热); 核对也只用了 2022 年后的采样月。

**未破 18 列** (卡点见 crack_C.csv): DP_POS / NEG_P_CORR 及其 H2L (DPP / DPN_P_CORR) —— 结构已对 (数值比 1.000, 39% 股票逐值一致), 差在米筐与通联分钟线, 待用第一层快照分钟线复算;
ACTIVE_BUY_CLOSE 0.63 / VARIANCE_RATIO 0.75 / REVERSE_STRUCTURE 0.64 / MIN_VOL_KURT_STD 0.72 (同日值的均值版 0.987) / VWCS 0.75 / MINTVAL_SKEW 0.75 / V_AR_CORR 0.70 / AR_V_CORR 0.55 /
RET_HVOL_REV 0.63 / RET_APT_C 0.7998 (差一点到近似线) / RESILIENCY 0.13 / SMART_MONEY 0.28 / SECTVAL_KURT、OVAL_MBSR (转 B 组)。「H2L 由 20 日合并分钟数据直接算」的假设已试, 多数列反而更差。

**合入** (2026-11-23): 分钟线管线 `formulas_min.py` 加 5 列 DER + 5 个 D_ 日值 (INTRADAY_MOMENTUM 由占位公式改为拟合式), `build_min.extend_month` + CLI `min-extend` 对已有 1665 天产出原地扩列
(逐日读 + 只算新列 + 按 symbol 横向拼 + 临时文件原子替换, 已扩的天跳过; 单进程 nice 10); 2 个真值日核对新列与 crack_C.py 秩相关 1.000000、旧 88 列逐值不变;
全量 83 个月 / 1665 天 47 分钟跑完 (0 失败), 6.2 → 6.8 GB; 195 个真值日核对: INTRADAY_MOMENTUM 0.9996 / TCV 0.991 / TCV_L 0.995 / VWPIN 0.927 / ACTIVE_SELL_OPEN 0.802 (写入 `cn_eq_stock_tonglian_der_min_vs_truth.csv`)。
matrix 新类 `TonglianDerMinCGroupMatrix` (9 列, 主名 `ugreen_cn_eq_stock_h2lder_1d_tcv`, 新建 3 分 51 秒); INTRADAY_MOMENTUM 所在 Mom 组 `--force` 重建 4 分 38 秒 (组内其余 13 列重建前后校验值相同)。
新 matrix 做窗口变换后对 H2L 真值: APD_STD 0.997 / MINTVAL_MTS 0.964 / GMM_MEAN 0.955 / MINTVAL_QUA 0.877 / BUY_ILLIQ 0.939 / SELL_ILLIQ 0.918 (与研究阶段一致)。
H2L 层: `build_specs.py` 新增 `H2L_TRANSFORM` (cslogres / cslogres_reform / diffmean) 与 C 组 `H2L_DIRECT`, 规格表加 `refs` 列; `gen_factor_py.py` 模板加 `cv` 统计量与三个多输入函数
(模板生成代码在 2024-05-20 上与研究结果最大差 ≤ 2e-10)。

**第二轮** (未破列先用真值算预测力, `truth_ic_screen_C.csv`; 有预测力 14 列, 无预测力记不收录 9 列: ACTIVE_BUY_CLOSE / REVERSE_STRUCTURE / DP_POS_P_CORR (其 H2L 有预测力) / VWCS / APT 三列 / RESILIENCY / OVAL_MBSR):
- DP_*_P_CORR: 换第一层快照分钟收盘价复算与米筐同 (0.74 / 0.76) → 不是数据源问题; 逐值命中 39% 与无成交分钟 / 样本数 / 价位无关; 序列前补开盘价最好 (0.771 / 0.780), 未破。
- GMM_DMEAN: 扩列后用 2020 起全历史, 20 日减 60 / 120 / 250 日均值都不如单用 20 日; 多窗口均值线性回归 R² 0.60 → 不是「短期 − 长期均值」, 维持近似。
- MIN_VOL_KURT_STD: 用通联自己的 DER TRKURT 算 20 日标准差也只有 0.729 → 不是任何单个 DER 日值的 20 日统计量 (247 列交叉搜索)。
  **旁证**: MIN_VOL_SKEW_STD / MIN_RET_KURT_STD (现近似 0.887 / 0.907) 用通联 DER 真值算 20 日标准差可到 0.972 / 0.954 → 瓶颈是本地 TRSKEW / RKURT 日值的尾部精度 (对真值皮尔逊 0.94), 提升这两列 DER 即可升级。
- RET_HVOL_REV = DER REVERSE_STRUCTURE 的 20 日均值 (真值层 0.943), RET_APT_C = DER REVERSE_APT_CUT 的 20 日均值 (0.976); REVERSE_STRUCTURE 5 类思路 ≤0.637 未破;
  REVERSE_APT_CUT (A 组列) 日值「单笔金额前 20% 分钟收益和」把单笔金额来源从米筐分钟笔数换成第一层快照分钟表 成交额 ÷ 笔数: 0.773 → 0.79~0.83 (2022 后), 且 2020~2021 也有值 (0.70)。
- V_AR_CORR / AR_V_CORR 名字疑似对调 (对调后 0.737 / 0.567, 仍未破); SMART_MONEY 按约定再试 1 次 (|r| ÷ ln 成交量) 无效。
- 字段需求: 无需第一层新字段 (REVERSE_APT_CUT / RET_APT_C 用快照分钟表已有的 amt / n)。

### 13.13 逐笔 / 快照 / 竞价类全量真值核对 (2026-11-25)

第一层真值月补列完成后, 用 `exploration/der_l2c_align.py` 对 195 个真值日 (2020 起 10 个样本月) 全量核对第二层 104 列 (含别名), 结果 `rounds/r6/align/der_l2c_vs_truth.csv`;
此前 `der.py` 状态表里的一致度来自几个抽样日。**逐笔 / 快照 / 竞价类的收录等级以这张全量核对表为准。**

- 95 列档位与抽样一致; 复现 83 / 近似 20 / 未破 1 (含 4 个涨跌停 0/1 标记, 按逐值命中率计)。
- 档位变动 9 列 (已同步改 `der.py` 状态表):

| 列 | 抽样 | 全量 | 档位变化 |
|---|---|---|---|
| STAGE_ONE_UP_LIMIT / STAGE_ONE_DOWN_LIMIT / UP_LIMIT / DOWN_LIMIT | 未核对 | 逐值命中 0.999 / 0.999 / 0.999 / 1.000 | 未破 → 复现 |
| ACTIVE_NET_BUY_INT_OPEN / ACTIVE_NET_BUY_INT_INTRA | 0.949 / 0.941 | 0.955 / 0.957 | 近似 → 复现 |
| JUMP_RET | 0.794 | 0.803 | 未破 → 近似 |
| CPQSI | 0.965 | 0.945 | 复现 → 近似 |
| ESI | 0.837 | 0.797 | 近似 → 未破 (不收录) |

- 全库口径随之更新: 复现 188 / 近似 93 / 未破 88 (可用 281); DER 128 / 42 / 53, H2L 51 / 43 / 28, 竞价 9 / 8 / 7。
- **覆盖限制**: 上交所 2021-07-23 前无逐笔委托, 竞价委托类 (T_OR / W_OR 族等) 在此前只有深市有值 (2020-01-02 抽查: 沪市 1565 只全空, 深市 2182 只有值), 这批列全量核对覆盖率约 0.88 即此原因; 入库说明须注明。
  X_ACT (超大单主动成交) 覆盖率 0.71, 本地在无超大单时为空、真值有值, 待查是否应填 0。

**接入 matrix 与规格表 (2026-11-27)**: 第一层 2020-01 ~ 2026-03 共 1511 天建完 (7 个归档格式漂移日逐日修复并核对, 见 l2_cagg README), 第二层 1511 天全部产出。
- matrix: `matrix/ugreen/tonglian_der_l2.py` 改读第二层 `cn_eq_stock_tonglian_der_l2c`, 5 组 99 列 (复现 + 近似; ESI 不收录), 名称前缀沿用 `ugreen_cn_eq_stock_tlder_1d_`;
  别名列 (AUCTION_CANCEL_RATIO = W_OR_OP1, SPREAD_DATE = OIR, MCI_IMB = −OIR, SELL_ACTIVE_RATE = −BUY_ACTIVE_RATE) 不单建 matrix, 规格表指向源列后按「同来源同变换」去重记别名。
- 规格表 `build_specs.py` 逐笔类: 状态取第二层状态表, **一致度取全量核对中位数** (旧管线状态表退役)。
- **上游时段缺失**: 33 天原始归档缺时段 (提前结束 / 晚开始 / 中段丢包), 清单 `rounds/r6/align/l2c_gap_days.csv`; ≥10 分钟的 15 天全天计数类列偏小。
  **默认保留原值并标注, 不置空**; 是否在因子层对这些天置空, 留到标准入库审核时定。
- 规格表重跑 (2026-11-27): 收录 255 (H2L 79 / DER 176; 复现 178 / 近似 77) + 尾盘 3 = 258 个因子类, factor.py 已重新生成;
  r6 新增 116 个分数 (逐笔类 99 个暂到 2026-03-31, 待 2026-04 ~ 10 第一层建完补算; 分钟线类 17 个含 TR_PURE_2H 改新变换) 全部完成, 无失败。
- **0/1 标记类 5 个** (DER_UP_LIMIT / DER_DOWN_LIMIT / DER_STAGE_ONE_UP_LIMIT / DER_STAGE_ONE_DOWN_LIMIT / DER_STAGE_TWO_LAST_UP) 截面每天只有 0 / 1:
  对真值复现, 但分组回测会因大量并列按股票代码切组而不可解读 → 按特征 / 过滤条件收录, 看板不做分组排名解读。
- 多域看板回测 (8 域 × 正反方向) 等逐笔类分数补到 2026-10 后统一跑, 保证全部因子回测区间一致。

**2026-04 ~ 10 续存与快照累计量缺陷 (2026-11-28)**: 第一层 / 第二层延伸到 2026-10-23, 共 1648 天。
- 续存归档有两份重复拷贝: 20260701(1) 与正本相同 (删去); 20260707 两份逐笔一致、正本快照累计成交额截断, 改用较早的完好那份。
- **快照累计成交额 / 量归档缺陷** (全历史对米筐日线核对): 截在 32 位下限 (2025-09/10 七天、2026-02-10、2026-07-06)、32 位绕回 (2026-01-30 ~ 03-30)、
  定宽截尾 (2024 年 6 天), 共 49 天, 每天几十到三百多只大成交额股票; 第一层快照阶段第 5 版修复 (本期量额累加 / 2^32 解绕) 后只重建这 49 天的快照阶段,
  修后对米筐全部吻合, 正常日逐值不变。受影响的因子: PRSI / CPQSI / DEAL_AMOUNT_VOL (成交额类, ESI 不收录) 与 BEHAVIOR_SENTIMENT (成交量越界时), 快照类 matrix 整组重建。
  其中 2024-06-17 在真值核对日内, 修后重跑全量核对。
- 科创板 2020-05 ~ 2023-06 快照日末状态混有盘后固定价格交易, 只影响第一层日表日末字段, 第二层不用, 未重建 (见 l2_cagg README)。
- 缺时段审计固化为 `exploration/gap_audit.py`, 全量 41 天 (新增 2026 续存归档 8 天开盘竞价委托整分钟缺失 + 2026-08-26 开盘 10 分钟逐笔成交缺失), 仍默认保留并标注。
- 逐笔类 99 个分数重算到 2026-10-22 (与分钟线类同终点), TR_PURE_2H 旧回测作废重跑; 看板 258 个因子 × 8 域 × 正反方向全部跑完
  (7 个市价委托类只有深市, 在上证50 / 科创50 无值, 记为不适用); 新增 55 个因子方向按全市场月末 IC 符号定 (原为占位 high), 老因子方向不变。
  全市场按 SPEC 方向: 258 个有效 173 (风格中性后仍显著 155); 新增 116 个有效 76 (中性后仍显著 68), 其中逐笔类 99 个有效 66 / 偏弱 12 / 无效 21。
  快照累计量修复涉及的 PRSI / CPQSI / DEAL_AMOUNT_VOL 全市场 IC t 5.8 / 6.1 / 6.7, 中性后仍 > 5。
  涨跌停类 0/1 标记 (UP_LIMIT / STAGE_ONE_UP_LIMIT) IC t ≈ 7 但中性 t 为负, 属已知风格, 且分组不可按排序解读。
- 全量真值核对重跑 (195 个真值日): 104 列无档位变化, 中位数最大变动 0.0008。

### 13.14 标准入库 (用户 2026-11-28 批准「标准化」)

- **范围**: 有通联真值锚点的 255 个 (复现 178 / 近似 77), 每个 factor_code 一个标准包 `.data/factor/code/<factor_code>/v1/`, research score 作种子。
  **尾盘小单三个 (L2_TAIL_*) 本批不入库**: 复现的是 FAA 脚本、无通联真值, 按入库规则只能算「暂定通过」须逐个单独批准, 且 LCVOLES1 新口径全市场无效 (agent 决定, 待用户另行批准)。
- **入库门槛产物** (r6): 每个因子补跑标准回测 (SPEC §7.2 参数, 方向按 `_factor_specs.csv`; 驱动 `logs/runs/l2_cagg/r6_std_backtest_1128.py`
  只多做「同进程缓存取数」, 与 run_backtest.py 逐位一致, 已对 DER_PRSI 核对); `rounds/r6/ALIGN_REPORT.md` 由 `exploration/align_report.py` 从规格表与真值核对表汇总。
- **入库时的处理决定** (agent 按 SPEC 默认决定, 记录在此):
  ① 41 个缺时段日保留原值不置空 (§13.13 默认, 与「默认保留 + 标注」原则一致);
  ② 0/1 标记 5 个照收 (逐值复现), 只作特征, 不做分组排名解读;
  ③ 市价委托类 7 个只有深市, 照收, 沪市域不适用;
  ④ 近似类按「通过但有已解释残差」入库 (validation_status = accepted_with_residual);
  ⑤ 分类标注: 资金流 / 买卖压力类 14 个记 `sentiment` (入库分类清单无 money_flow; 只改标注, 公式与分数不变)。
- r6 下 6 个已不在规格表的旧分数目录 (规格合并前留下) 挪到 `rounds/r6/factors_retired/`, 不入库。
- **入库结果 (2026-11-28)**: 标准回测 258 个全通过、整轮无异常标记 (`rounds/r6/BACKTEST_REPORT.md`); 255 个全部入库 v1, 标准包校验 11/11 全过, 依赖契约无缺口;
  状态库 255 个均为 registered / passed / accepted_with_residual (复现类一致度也不是 1, 状态机里没有更高一档, 与近似类同记), 全部可增量;
  种子 2020-01-02 ~ 2026-10-22, 入库时增量追平: 分钟线类 156 个到 2026-11-17, 逐笔 / 快照 / 竞价类 99 个到 2026-10-23 (第二层末日);
  分类标注 liquidity 116 / other 56 / reversal 35 / volatility 34 / sentiment 14。驱动 `logs/runs/l2_cagg/standardize_r6_1128.py` (逐个调入库脚本, 3 路并行)。
  数据层事实 (缺时段日 / 快照修复 / 沪市委托起点) 已在逐笔聚合 matrix 类的已知局限里, 入库阶段无新的 matrix 事实需回写。

## 历史经验

| 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|
| `l2_upstream_gap_turnover_reconciliation` | 失败经验 | §5.5 | 上游缺时段按 成交额 ÷ 日线额 逐日对账, 不能只看行数; 本因子只看尾盘份额 |
| `stable_ic_not_tradeable_long` | 理论经验 | §8 | 高频类因子 IC 稳定不等于多头可交易, 汇报时多头与多空分开看 |
| `pt_severity_rankic_leakage_check_pending` | 失败经验 | §8.3 | 设过优异常线 |
| `backtest-barra-fields-silent-empty` | 失败经验 | §7.2 | 风格归因必须显式声明 barra 字段 |

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.1.0 | 2026-11-21 | 初版: 三因子定义按 FAA 脚本; 数据走 NAS 成交配对本地重算 (用户裁定); 月度回测 (用户裁定); 口径歧义 ①-⑥ 按单日试算选定 |
| 0.5.0 | 2026-11-28 | §13.14 标准入库: 有真值锚点的 255 个入库 (尾盘三个暂缓); 入库处理决定 ①~⑤; 资金流类分类标注改 sentiment (公式不变) |
| 0.4.8 (计划) | 2026-11-28 | §13.13: 第一层 / 第二层延伸到 2026-10-23 (1648 天); 快照累计量归档缺陷 49 天在第一层修复重建 (快照第 5 版), 快照类 matrix 整组重建; 缺时段清单 41 天; 因子定义不变 |
| 0.4.7 (计划) | 2026-11-27 | §13.13: 逐笔 / 快照 / 竞价类接入 matrix (5 组 99 列, 改读第二层) 与规格表 (一致度取全量核对); 上游时段缺失 33 天清单, 默认保留并标注 |
| 0.4.6 (计划) | 2026-11-25 | §13.13: 逐笔 / 快照 / 竞价类 195 个真值日全量核对 —— 9 列档位变动 (4 个涨跌停标记与开盘 / 盘中主动净买入强度升为复现, JUMP_RET 升为近似, CPQSI 降为近似, ESI 降为未破不收录); 收录等级改以全量核对表为准; 注明沪市 2021-07-23 前竞价委托类无值 |
| 0.4.5 (计划) | 2026-11-23 | §13.10 / §13.11 第二轮: B 组长短族 6 列 (长 = 委托成交跨度 ≥ 同方向均值 + 1σ) + BUY_RATIO_L_TRANS_O 破解, TRADE_IMB_ISOLATE 升为复现 (孤立且单笔成交); 第一层逐笔第 4 版 (大单分档表加长短两键 + 秒级平均单笔额对数矩) 与第 5 版 (孤立单笔计数), 补列标记改 aggr_iso1_B; A 组第二轮无新破列、不加字段; BEHAVIOR_SENTIMENT 段表 5 天复核 0.995 |
| 0.4.4 (计划) | 2026-11-23 | §13.12: C 组破解合入 —— 8 列复现 + 8 列近似 (另 TCV 复现、TR_PURE_2H 升为复现); 日内动量与结构化纯净换手权重为 [拟合值]; H2L 新变换「先滚动、再截面对数回归取残差」; 新日值 D_N_SD / D_MTS / D_R_MEAN / D_APT_Q50_MEAN / D_AMIHUD (依赖分钟笔数的 2020~2021 年空); 分钟线 raw 原地扩列; 范围更正 (ILLIQ 买卖归 A、SECTVAL_KURT / OVAL_MBSR 归 B、APT 三列归 C) |
| 0.4.3 (计划) | 2026-11-23 | §13.11: A 组破解合入 —— 3 列复现 + 4 列近似; 竞价按交易所分截止时点, 顺带 OVERNIGHT_RET 升为复现、最后一分钟 / 半分钟小幅提升; 第一层快照第 4 版 (半小时段表 / 价位分布表 / 频谱表, 每天约 +12 MB), 快照补列标记改 snap_day.snap_v; 未破 27 列按预测力分流 |
| 0.4.2 (计划) | 2026-11-23 | §13.10: B 组破解合入 —— 12 列复现 + 9 列近似 (TOX 为代理量); 第一层第 3 版 (大单分档表 / 分钟大单额 / 委托方向滞后积 / 主动委托孤立跟随 / 前 1000 大), 补列标记改 osgn_p1; 挂单时长假设判负; 未破列真值 IC 筛选, B 组 13 个无预测力记不收录 |
| 0.4.1 (计划) | 2026-11-22 | §13.9: 第一层细颗粒度聚合 (7z 快照 + 全量逐笔, 本地) 替代自建订单簿; 全量委托口径破解竞价 / 市价 / 撤单 / 孤岛类 30 列 (≥0.97, 多数逐值精确) + OIR; 全历史构建中 |
| 0.4.0 (计划) | 2026-11-22 | 通联全库复现立项 (§13, 用户裁定): H2L 122 + DER 247 + 竞价 24 全做; 真值验收 ≥0.95; AQH 自建订单簿; 已有 29 列 DER 真值重核 14 列 < 0.95, 按真值重破并重建 |
| 0.3.1 (r5) | 2026-11-21 | 多域评价看板 (§12, 用户要求): 34 因子 × 8 域 × 正反方向; 全市场 SPEC 方向 24 个有效 (23 个风格中性后仍显著); `neutral_ic.py` 改为尾盘取 r4、方向取最新一轮回测记录 |
| 0.3.0 (r4) | 2026-11-21 | r4 = 新口径月末回测 (§4.7): LCVOLES1 信号消失 (IC 0.03%), HCVOLES2 0.71% (t 1.29), LCPES 1.95% (t 2.37); 沪市 2021-07-23 前因无主动方缺失 |
| 0.3.0 | 2026-11-21 | 尾盘三因子改便携包口径 (§4.1 / §4.6): 单笔<2万 + 主动方 + 末笔成交价作收盘 + 尾盘无上界; LCVOLES1 / LCPES 主动卖为对称推断 [假设]; 新第一层 cn_eq_stock_l2_tail_taker; H2L 方向维持 (§11.10) |
| 0.2.2 | 2026-11-21 | 方向按本地数据翻转 (§11.9, 用户裁定): MIN_BETA −1→+1, MIN_VOL_SKEW_AVE +1→−1; r3 重跑这两个 |
| 0.2.1 | 2026-11-21 | 去重 (§11.7): 删 FUZZY_VOV / MIN_IRET_STD_AVE / MIN_IRET_STD_STD / UP_VOL_RATIO, 项目 34 个因子 |
| 0.2.0 (r2) | 2026-11-21 | r2 = H2L 35 个月度回测 (§11.6): 32 个方向与脚本一致, 14 个过优异常线判定为低波动/低换手风格; 3 组完全重复; MIN_BETA 方向与脚本相反待定 |
| 0.2.0 | 2026-11-21 | 项目更名 tonglian_factors (原 l2_tail_small_order), 并入同批 H2L 分钟派生 35 个 (§11; 用户裁定: 拿算法代码用本地数据重算); SPEC.6 / §7.2.3 扩到 38 个 |
| 0.1.0 (r1) | 2026-11-21 | r1 = 月末 81 天快速验证 (2025-09-30 上游尾盘全缺, 置空); 月度回测三因子方向与脚本一致但偏弱: 月末信号 Rank IC LCVOLES1 0.98% (t 1.65) / HCVOLES2 0.98% (t 1.48) / LCPES 1.90% (t 2.18); 口径消融见 §4.4。全量 1,647 天第一层后台补建中 (月度调仓结果不受影响, 只用月末值) |
