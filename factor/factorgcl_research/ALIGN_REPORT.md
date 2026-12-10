# ALIGN REPORT — factorgcl_research

> 生成日期：2026-12-07
> 模式：spec-only
> 审计模式：标准增强审计（A/B/C/D subagents + 主进程综合复审）
> Round：—（spec-only 阶段，尚无 backtest 产物）
> SPEC 版本：0.1.0
> 原始来源：FactorGCL (Duan, Wang & Li, AAAI 2025, arXiv 2502.05218) + Official Supplemental Materials (`2502.05218_supp.pdf`)

> **章节编号与 `agent/skills/factor/align/SKILL.md` 一一对应** — 本次为 `spec-only` 模式，跳过 §0 / §3 / §5 / §6，全量执行 §4 SPEC 审计、§7 综合结论与 §8 下一步路由。

---

## §4 SPEC 审计 (spec-only)

### §4.0 标准增强审计分工

| 组 | subagent | 输入重点 | 本次结论 |
|---|---|---|---|
| A | `quant-spec-auditor` | `SPEC.1` / `SPEC.2` / `SPEC.9` | **退回修订**（3 Critical / 4 Major / 4 Minor）：抓出隔离带 off-by-one、未来窗缺失删点致幸存者偏差与超图拓扑泄漏、BatchNorm 跨分支污染与 `eval()` 缺失、多处串页及 SPEC.2 漏写对比学习“完备性”机理 |
| B | `quant-spec-auditor` | `SPEC.3` / `SPEC.4` / `SPEC.6` | **退回修订**（4 Critical / 5 Major / 4 Minor）：抓出隔离带差 1 天、r1 两折与 r2 起点未定、12 项施工必填隐含超参缺失、式 (10) $e'_\alpha$ 偏离原文未标注、HyperGCN 零度保护 `(d+1e-12)^-0.5` 数值炸裂风险与未写结合律分解（差 150 倍速度）、GPU 4D 预展开 OOM 风险 |
| C | `quant-spec-auditor` | `SPEC.5` / `SPEC.7` / `SPEC.8` + `.data/matrix/*.md` | **退回修订**（3 Critical / 6 Major / 5 Minor）：抓出 `suspended` 稀疏矩阵缺失语义写反（会误杀 99.9% 股票）、聚源沪深300/中证500 成分表止于 `2026-08-17`、`SPEC.7.2` 缺 `benchmark`/`rebalance_mode`/`constraints`、2026 年 `vwap`/`circ_mv` 各缺 3 日、`listed_date` 快照止于 `2026-04-30`、锚点 A1–A5 缺少未年化 Pearson ICIR 与原始预测 $\hat{y}$ 计算口径声明 |
| D | `dependency-report-auditor` | `SPEC.1` 依赖报告链 + 同族 `PRISM_VQ_MAIN/MIX` | **退回修订**（3 P0 / 6 P1 / 5 P2）：抓出 `r2_rolling_mode` 误写“热启动对齐 `PRISM_VQ_MIX`”（同族冻结口径实为**每年冷启动**）、漏报核心架构灵感来源 **HIST `[37]`**、HGNN `[13]` 与基线 HyperGCN `[3]` 混称、SPEC.8.1 误引 `PRISM_VQ_MIX` 实测数、过优异常线未按全 A 与沪深300 分层 |

**主进程综合复审与矛盾消解**：
1. **亲验坐实全部数据类 P0 缺陷**：主进程已直接查阅 `.data/matrix/ricequant_cn_eq_stock_quote_1d_suspended.md`（L24 确认 `absence means not suspended and is represented as NaN`）、`gild_cn_eq_stock_universe_1d_hs300_member.md`（L22 确认水位止于 `2026-08-17`）、`ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member.md`（L22 确认止于 `2026-11-23`），C 组全部阻断项 100% 坐实。
2. **消解 A 组 C1 与 B 组 C3 的方案分歧（未来窗/标签缺失处理）**：B 组提出“剔除未来窗无效样本或 masked MSE”，A 组指出在超图架构下按未来缺失删节点会同时引发**幸存者偏差（剔除退市前暴跌样本）与超图拓扑前视泄漏（改变同行业其他股票超边度）**。**主进程裁决采纳 A 组严密方案**：交易日 $t$ 的图节点集合 $V_t$ 严格仅由 $T$ 日可见信息决定，监督损失改用元素级 **masked MSE**、对比损失改用未来窗有效子集上的 **masked InfoNCE**，绝不因未来缺失反向删除图节点。
3. **协同收口 `r2` 滚动模式与 BatchNorm 漂移**：D 组发现 `PRISM_VQ_MAIN/MIX` 冻结口径为**每年冷启动**（且实证热启动 13/18 域偏弱并锁死多卡并行），A 组同时指出跨年热启动会导致 BatchNorm `running_stats` 漂移。将 r2 改为**每年冷启动**可同时消解同族冲突、消除跨年 BN 漂移并释放多卡并行（列为待用户确认项 1）。
4. **收口式 (10) $e'_\alpha$ 偏离与原文忠实度**：B/D 组均指出原文 p5 式 (10) 对未来分支 $e'_\alpha$ 未施加 $w_\alpha, b_\alpha$ + LeakyReLU，但 SPEC.4.1 直接改写并标了 `📖`。按复现对齐铁律，必须在 SPEC.4.1 如实呈现原文式 (10)，并将“严格原文式 (10) vs 对称过 `w_α, b_α + LeakyReLU`”交由用户决定首轮默认选项（列为待用户确认项 2）。
5. **去重后形成 8 项必须先修的 P0 阻断修订 + 3 项待用户裁定口径**，修复并重过 `validate_spec` / `post_spec_check` 后即可安全进入 `construct`。

---

### §4.1 跨因子 / 因子集一致性（`deep_factor_model`）

| 共享组件 | 同族因子值 (`PRISM_VQ_MAIN` / `PRISM_VQ_MIX`) | 本因子当前 SPEC 值 (`FACTORGCL_SW2`) | 是否一致 | 判定 |
|---|---|---|---|---|
| 随机种子与集成 | 固定 `0–4` 五种子，当日截面百分位秩等权均值 | 固定 `0–4` 五种子，当日截面百分位秩等权均值 | 是 | ✅ |
| 滚动训练初始化 | **每年冷启动**（`SPEC.4.42` 冻结，禁热启动冒充） | r2 误写为“热启动、对齐 `PRISM_VQ_MIX`” | **否** | ❌ 须修正为每年冷启动（需用户确认） |
| 全 A 可投池过滤 | 上市满 120 交易日 + 非 ST + 非停牌 + `total_turnover > 0` + `circ_mv > 0`（避开米筐 06-12/16/17 空日） | 上市满 60 交易日 + 非 ST + `suspended` 写反 + 缺 `total_turnover > 0` + `circ_mv notna` | **否** | ❌ 须修 `suspended` 语义、补 `total_turnover > 0` 并处理 2026 空日 |
| 回测主基准与 P13 | 同池独立等权（沪深300 并列全收益 `H00300`），`month_end` / `entry_lag=1` / 单边千 1.5 / `lightbacktest` / 20 相位均值 | `SPEC.7.2` 缺 `benchmark`（默认落偏股基金指数）、缺 `rebalance_mode` / `engine` / `constraints` | **否** | ❌ 须补齐 `SPEC.7.2` 全部显式参数 |
| 过优异常线 | 沪深300 5 日 RankIC > 0.10（曾因全 A 2016 年 0.166 触发误报） | 不分池写日度 20 日 RankIC > 0.12 | 部分 | ⚠️ 建议拆分全 A（> 0.14 RankIC / > 0.12 Pearson IC）与沪深300（> 0.12 RankIC / 年化 > 25%） |

| factor_code | origin | SPEC.6 声明 | factor.py 实际 | 判定 |
|---|---|---|---|---|
| `FACTORGCL_SW2` | `research_replication` | 单主类（默认输出 20 日预测头，离线产物同步保存 1/5/10/20 四头） | 尚未施工（`spec-only`） | ⚠️ 需在 SPEC.6 明确周度（5d）/双周（10d）对照通过 `head` 参数或独立评估脚本读取，避免误用 20d 头跑短周期换仓 |

---

### §4.2 因子参数与公式对齐

| 参数 / 公式 | SPEC 值 | 原文 / 补材值 | 原文位置 | 状态 | 备注 |
|---|---|---|---|---|---|
| `seq_len` / `future_seq_len` / `num_features` | `60` / `20` / `6` | `60` / `20` / `6` | 📖 p6 + 补材 p1 | ✅ | [B/D 组核验一致] |
| `rnn_layers` / `hidden_size` / `num_hidden_factors` | `2` / `32` / `32` | `2` / `32` / `32` | 📖 补材 p1 + **p7** Fig.6 | ⚠️ | 页码误写 `p6 Fig.6`，应改为 **`p7 Fig.6`** |
| `label_horizons` / `τ` / `γ` / `lr` / `max_epochs` / `patience` | `[1,5,10,20]` / `0.1` / `0.1` / `1e-3` / `100` / `20` | 完全一致 | 📖 p6 + 补材 p1 | ⚠️ | `patience=20` 补材原文写 `20 steps`，需补充 `[假设]` 单位=epoch、监控指标=`val_mse_4h` |
| `purge_gap_days` | `21`（伪代码写 `<= next_start - 21`） | 原文未写（假设） | SPEC.3 / 4.2 | ❌ | **Critical off-by-one 泄漏**：20 日标签用到 `t+21` VWAP，取等号踩中验证/测试首日，必须改为索引差 **`>= 22`**（空出 21 个完整交易日） |
| `r1_rolling_split` & `r2_rolling_mode` | `5:1:2`（未列折表）/ r2 起点“2009 或 2010”+ 热启动 | p6 仅写 `5:1:2`（测试 `2020-01~2023-06`） | 📖 p6 | ❌ | **Critical 未冻结**：须补 r1 两折精确日期表（Fold1 `2014–2018 / 2019 / 2020–2021`；Fold2 `2016–2020 / 2021 / 2022–2023.06`，尾部扣隔离带）并锁定 r2 唯一数据起点与冷启动 |
| 12 项施工隐含超参 | 未入 SPEC.3 | 原文未写 | — | ❌ | **Critical 漏列**：须补入 `leaky_relu_slope=0.01`、`proj_head=Linear(32,32)->LeakyReLU->Linear(32,32)`（末层无激活）、`batch_unit=1 trading day`、`weight_decay=0.0`、`lr_scheduler=none`、`early_stop_metric=val_mse_4h`、`rnn_dropout=0.0`、`hypergcn_layers=1/bias=False`、历史/未来独立 BN、原型 Xavier 初始化、`dtype=float32` |
| 未来序列 $x'_t$ 与缺失处理 | 未定义 $C_{i,t+20}$ 缺失及部分标签缺失 | 补材 p1 仅写“similar”与定性丢弃 | 补材 p1 | ❌ | **Critical**：须改为 $T$ 日可见节点固定 + 元素级 masked MSE + 未来窗有效子集 masked InfoNCE；$C_{i,t+20}$ 缺则回退未来窗末有效收盘价；标签用 `vwap_adj` 严禁填 0 |
| HyperGCN 零度保护与结合律 | “未知桶或全 0”、`(d+1e-12)^-0.5`、未写结合律 | 式 (1)(5)(6) | 📖 p3–4 | ❌ | **Major**：统一无行业行全 0 + `where(d>0, ...)` 安全掩码逆；强制从右向左结合律计算（提速 >150×，显存降 >100×）；补显式软超边度矩阵 $D_{n,h}, D_{e,h}$ |
| 式 (10) 未来残差 $e'_\alpha$ | 正文写成带 `w_α, b_α + LeakyReLU` 并标 `📖` | 原文式 (10) 为纯线性二重残差 $e'_s - e'_p - e'_h$ | 📖 p5 式 (10) | ❌ | **Major**：正文不能将修改后公式标为原文 `📖`；且需声明未来分支复用 $\beta_h$ **不 `detach()`** |
| 式 (11) InfoNCE 实现细节 | 写出数学式 | 单向历史→未来、共享 $p(\cdot)$、分母含正样本 | 📖 p5 式 (11) | ⚠️ | 补注：`F.cross_entropy` 数值稳定实现、`F.normalize(..., eps=1e-8)`、单向共享 $p(\cdot)$ |
| 标签标准化与截断顺序 | 先 Z-score 后 clip `±5` | 补材 p1 仅定性写 clip | 补材 p1 | ⚠️ | 建议先按物理边界/分位去极端值再 Z-score 再兜底 clip `±5`，防止单只异常股拉偏当日 $\sigma_t$ |

**对齐结论**：核心学术超参 10/10 数值与原文/补材一致；存在 4 项阻断级公式/切分/超参未冻结项与 4 项重要数学实现细节缺陷，全部可明确修正。

---

### §4.3 Backtest 参数与原文/产物对齐

> 本次为 `spec-only` 模式，尚无 `score_params.json` / `params.json` 产物；下方对照“原文口径 ↔ `SPEC.7` ↔ `run_params_from_spec.py` 解析出的实际默认值”。

#### A. score 参数 (`FactorRunner.run_many`)

| 参数 | 原文口径 | SPEC.7 值 | `run_params_from_spec` 解析值 | 来源标注 | 判定 | 处理 |
|---|---|---|---|---|---|---|
| `start` / `end` | `2020-01-01 ~ 2023-06-30` (r1) | `2020-01-01 ~ 2023-06-30`（备注含 r2） | `2020-01-01 ~ 2023-06-30` | 📖 p6 + A1 | ⚠️ | 建议在 SPEC.7 显式列 r1 / r2 双阶段参数对照表 |
| `universe` | 全 A 5,028 只 | `all_market` | `all_market` | 📖 p6 + A1 | ✅ | 分池回测严禁裸传聚源 `hs300`/`csi500` |
| `close_field` / `adj_factor_field` | VWAP / 未明言复权 | 写在 7.1 与 7.2 | 合法解析 | [默认] | ⚠️ | 保留以兼容 `validate_spec`，备注其为回测及对齐共享字段 |

#### B. Backtest 参数 (`FactorScoreBacktestParams`)

| 参数 | 原文口径 / 平台要求 | SPEC.7.2 值 | `run_params_from_spec` 解析值 | 判定 | 处理 |
|---|---|---|---|---|---|
| `benchmark` / `benchmark_field` | 同池等权（对标 `PRISM_VQ_MIX`；沪深300 可并列 `H00300`） | **缺失** | **`"偏股混合基金指数"` / `null`** | ❌ | **Critical**：必须显式写入 `benchmark="equal_weight"`（沪深300 并列 `H00300`） |
| `rebalance_mode` / `rebalance_period` | 月末为主 + 周度/双周对照（用户裁定 A4） | 缺 `rebalance_mode`；`rebalance_period=20` | `month_end` / `20` | ❌ | **Major**：补齐 `rebalance_mode`（月度 `month_end` + `rebalance_period=21`；周度 `week_end/5`；双周 `fixed_interval/10`） |
| `constraints` / `exclude_untradeable` | 剔除一字涨跌停不可交易股 | `exclude_untradeable=true`，缺 `constraints` | `constraints=null` (`optimistic`，不检涨跌停) | ❌ | **Major**：`exclude_untradeable` 仅按 `all_market_member` 过滤；补齐 `constraints` 口径并更正备注 |
| `engine` / `use_flat_rate_cost` / `long_methods` | P13 统一口径 + 前 30 只等权 | 缺失 | `rqalpha` / 默认 / `group_top,top30,top50,top100` | ⚠️ | 补齐显式声明（对齐同族 `lightbacktest` 或 `rqalpha` + `use_flat_rate_cost=true` + `top30`） |
| `winsorize_sigma` / `min_listing_days` | 显式不做 / 上市满 60 交易日 | 当前 `None` / `60`；默认错写 `3.0` / `60` | `null` / `60`（**自然日**，引擎默认 `5.0` / `365`） | ❌ | **Major**：修正默认值列为 `5.0` / `365`，并将自然日单位写清（60 交易日 ≈ `90` 自然日；若对齐同族 120 交易日 ≈ `180` 自然日） |
| `entry_lag` / `n_groups` / `direction` / `standardize` | T+1 收盘 / 10 组 / 高分做多 / 秩均值 | `1` / `10` / `high` / `none` | 一致 | ✅ | 补 `neutralize_size=false` 与 `barra_fields`（十维 CNE5） |

#### C. 截面处理阶段审计

| 操作 | factor post_process | backtest preprocess | 处理域/样本池 | 是否重复 | 判定 | 处理 |
|---|---|---|---|---|---|---|
| winsorize | 仅特征/标签输入物理截断 | `winsorize_sigma=None` | `all_market` | 否 | ✅ | 保留（注意 r1 原始锚点对账需用未秩化 $\hat{y}$） |
| standardize | 五种子截面百分位秩等权均值 | `standardize=none` | `all_market` | 否 | ✅ | 保留 |
| neutralize | 无（模型内先验超图处理） | `neutralize_industry=false` | `all_market` | 否 | ✅ | 保留 |

#### D. 参数一致性结论

| 项 | 数量 |
|---|---|
| ✅ 显式一致 | 7 |
| ⚠️ 需补充明确（原默认值偏粗） | 4 |
| ❌ SPEC.7 与引擎/业务口径冲突（必须修） | 4（`benchmark`、`rebalance_mode`、`constraints`、`min_listing_days` 单位/默认值） |
| ❌ 产物与 SPEC.7 冲突 | —（`spec-only` 尚无产物） |

**处理结论**：**必须先修订 `SPEC.7.2` 再进入 construct**。

---

### §4.4 数据合约与实现细节

| 维度 | 原文描述 / 平台实测 | SPEC 覆盖情况 | 遗漏影响 |
|---|---|---|---|
| **数据预处理** | 6 维量价无量纲化 + 停牌缺失填 0 + 极值截断 + 标准化 VWAP 标签 | 已覆盖，但缺未来窗 $C_{i,t+20}$ 缺失回退、标签截断顺序、以及 `vwap` 2026-08-18/19/20 三日空洞兜底 | **高**（不修必出 NaN 或虚假 `-100%` 标签） |
| **数据过滤 mask** | 米筐 `suspended` 为**稀疏 OTV（`NaN=非停牌, 1.0=停牌`）**；`circ_mv` 缺 2026-06-12/16/17 三日；`listed_date` 快照止于 `2026-04-30` | **`suspended` 语义完全写反（`缺失视作停牌, eq 0`）**；缺 `total_turnover > 0`；未处理 2026 空日与快照滞后 | **极高（致命）**（按现 SPEC 会把 99.9% 股票判停牌踢出） |
| **标的筛选与成分水位** | 聚源 `hs300`/`csi500` 成分止于 **`2026-08-17`**；米筐 `000300` 到 `2026-12-02`、`000905` 到 `2026-11-23` | SPEC.5 误引聚源成分表，会静默截断 r2 末段 3.5 个月 | **高**（命中 `backtest_universe_source_silent_cutoff`） |
| **参数优化** | Adam `lr=1e-3`, 100 epochs, patience=20, 5:1:2 滚动 | 缺 r1 两折精确日期、12 项隐含超参、BatchNorm 隔离与 `eval()` 纪律 | **高**（施工会卡死或引发 BN 泄漏） |
| **调仓与执行** | P13 月末信号、T+1 收盘、单边千 1.5 | SPEC.9 把“T 日过滤”和“T+1 涨跌停撮合约束”混写一句，易导致 T 日预知 T+1 涨跌停的执行前视 | **高**（须物理拆分为信号层与撮合层） |
| **资金管理** | 前 30 只等权 / 十分组等权，无杠杆 | 已覆盖，补 `long_methods` 即可 | 低 |
| **评价方式** | Table 1 为**未年化 Pearson ICIR + 原始 $\hat{y}$ + VWAP 标签**；平台回测为年化 RankICIR + 秩均值 + Close 收益 | SPEC.8.2 未显式区分两套指标口径，易导致 A1–A5 对账数量级错位（3.5×~15.9×） | **高**（必须写明 r1 锚点由原始连续预测 + 未年化 Pearson 口径独立核验） |
| **GPU 常驻与 P14** | 4000 天 × 5500 股 × 60 × 6 预展开达 26 GB | 未约定仅常驻 2D 面板 `(days, N, 6)`（~530 MB）在 GPU 实时切片 | **中**（避免上云 OOM） |

---

### §4.5 参数拟合行为审计

`check_fitting_behavior.py` 扫描结果：`total = 0`（0 命中、0 可疑、0 违规）。

- **A. SPEC 参数来源可追溯性**：10 项核心学术超参 100% 追溯至原文 p6 与官方补充材料 p1；其余工程假设均标 `[假设]` 或用户裁定（仅修复上述 4 处页码与正文式 10 漏标即可）。
- **B/C/D. 代码硬编码 / 扫描 API / 拟合话术**：`spec-only` 阶段尚无因子代码，SPEC 全文无任何基于样本外指标反推调参的违规话术；需在 SPEC.9 增补一条约束——`SPEC.4.4` 标记的 `[待消融]` 分支仅限在验证集选型，严禁在测试集反复试错。

**统计**：命中 0 / 合法全部 / 可疑 0 / 违规 0。

---

### §4.6 依赖报告链审计

| 参数 / 口径 | SPEC 当前标注 | 依赖报告 / 源码证据 | 判定 | 修复建议 |
|---|---|---|---|---|
| 级联双残差架构灵感 | 未列入 SPEC.1 依赖表 | 原文 p3–4 L214–216 明文引用 **Xu et al. (2021) HIST `[37]`** | ❌ 漏报 | 补入 SPEC.1 依赖报告表 |
| 超图卷积出处 | `Feng et al. (2019) (HGNN / HyperGCN)` | 原文式 (1) 引 **HGNN `[13]`**，Table 1 基线 HyperGCN 为 **Bai et al. (2021) `[3]`** | ⚠️ 混称 | 在依赖表区分 `[13]` HGNN 与 `[3]` HyperGCN |
| `e'_α` 施加 `w_α, b_α + LeakyReLU` | SPEC.4.1 标 `📖 p5 式 9–13` | 原文式 (10) 不含 `w_α, b_α + LeakyReLU` | ❌ 误标 | 正文回退或显式标 `[口径偏离/假设]` |
| `r2_rolling_mode` 热启动 | 标“对齐 `PRISM_VQ_MIX`” | `prism_vq_research/SPEC.md` L932/934 冻结为**每年冷启动** | ❌ 误引 | 改为每年冷启动（请用户确认） |
| `SPEC.8.1` `PRISM_VQ_MIX` 参照数 | `0.108~0.114` / `+16.4%` | 沪深300 全历史 `+16.6%`、2020 起域内等权 `+16.4%`（`MIX_SUMMARY.md` 为 `0.1638`，约 `16.4%`）；20 日 RankIC 2020–2023.06 实测 `0.1144`（确认有效，只需标明窗口！） | ⚠️ 需标窗口 | 在 SPEC.8.1 补清引用窗口（如 `MIX_SUMMARY.md` 2020–2026 域内等权 `+16.4%`、2020–2023.06 实测 20 日 RankIC `0.114`） |
| `Fig.6` / 补材 `Table 1` / `式 8` / `式 2–4` 页码 | `p6` / `p1` / `p4` / `三项分解` | 实为 `p7 Fig.6`、`补材 p2 Table 1`、`p5 式 8`、`p3 式 2–4 为两项分解` | ⚠️ 串页 | 逐条按精确页码修订 |

*(注：主进程复查核实 D 组对 `+16.4%` 和 `0.114` 的质疑——查阅本机 `MIX_SUMMARY.md` L10 实为 `0.1638`（四舍五入即 `+16.4%`），且我们前序在 `2020-01~2023-06` 实测 `PRISM_VQ_MIX` 沪深300 20 日 RankIC 确为 `0.1144`、中证500 为 `0.1080`，数值本身无错，仅需补充对应区间与基准口径说明。)*

---

## §7 综合结论

本次 `spec-only` 增强审计共发现 **8 项施工前必须修复的阻断级问题（Critical / P0）**、**7 项重要规范补全项（Major / P1）** 以及 **5 项页码/表述瑕疵（Minor / P2）**；拟合行为审计 **0 违规**，原文核心超参与表 1/表 2/补材表 1 锚点数值 **100% 准确无抄错**。

**最关键的 8 项阻断级发现（全部直接防致命事故）**：
1. **`suspended` 稀疏矩阵缺失语义写反**（会误杀 99.9% 正常股票）→ 改为 `缺失=非停牌 (0)`、`rule=ne, value=1`；
2. **`purge_gap_days = 21` 存在 off-by-one 泄漏 1 天** → 改为索引差 `>= 22`（严格空出 21 个完整交易日，确保 `prev_end_idx + 21 < next_start_idx`）；
3. **未来窗/标签缺失反向删点风险** → 锁定 $T$ 日可见节点集不变 + 元素级 masked MSE + 未来窗有效子集 masked InfoNCE（零幸存者偏差与图拓扑泄漏）；
4. **BatchNorm 泄漏与状态管理空白** → 历史/未来分支 BN 物理隔离、单日全截面 batch、验证/测试强制 `eval()`；
5. **沪深300 / 中证500 指数成分表误选聚源（止于 `2026-08-17`）** → 切换至米筐成分表并将 `000905` 增量更新至 `2026-12-02`（同时明确 2026 年 `vwap`/`circ_mv` 各 3 个空日与 `listed_date` 快照滞后的兜底规则）；
6. **`SPEC.7.2` 缺失 `benchmark` / `rebalance_mode` / `constraints` 及 `min_listing_days` 单位错配** → 补齐显式参数，杜绝默认落入“偏股混合基金指数”与无涨跌停约束；
7. **施工必备的 r1 两折精确日期表、12 项隐含超参、HyperGCN 安全掩码逆与结合律优化未冻结** → 一次性补齐进 SPEC.3 / SPEC.4；
8. **三项涉及设计偏离或同族一致性的口径需用户最终拍板**（见下节路由）。

---

## §8 下一步路由

**建议立即修订 `SPEC.md`（v0.1.0 → v0.2.0）并增量更新米筐中证500 成分矩阵后，再进入 `/auto-factor-replicate:construct` 施工。**

| 路由 | 状态 | 说明 |
|---|---|---|
| **先修 SPEC.md（必须）** | **当前阻断门** | 按本报告一次性修完 8 项阻断项 + 12 项隐含超参 + 页码/依赖表，重跑 `validate_spec.py` & `post_spec_check.py` 通过 |
| 补齐米筐 `000905` 成分矩阵 | 同步执行 | 跑 `quant_core.matrix update ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` 对齐 `2026-12-02` |
| `/auto-factor-replicate:construct` | 修订确认后进入 | 生成合规 `factor.py`、`build_pack.py` 与 P14 GPU 训练器（含 2D 面板常驻 GPU + 结合律 HyperGCN + epoch 断点续训） |
