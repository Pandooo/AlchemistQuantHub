# ALIGN REPORT — factor_diff_dit_research

> 生成日期：2026-12-09
> 模式：spec-only
> 审计模式：标准增强审计（A/B/C/D subagents + 主进程综合复审）
> Round：—（spec-only，尚无 backtest 产物）
> SPEC 版本：0.1.0
> 原始来源：Gao et al. (2026), *Factor-Based Conditional Diffusion Model for Contextual Portfolio Optimization* (arXiv:2509.22088v3)

> **章节编号与 `agent/plugins/public/auto-factor-replicate/skills/align/SKILL.md` 一一对应** — `spec-only` 模式跳过 §0 / §3 / §5 / §6，完整执行 §4 SPEC 审计 + §7 综合结论 + §8 下一步路由。

---

## §4 SPEC 审计 (spec-only)

### §4.0 标准增强审计分工

| 组 | subagent | 输入重点 | 本次结论 |
|---|---|---|---|
| A | `quant-spec-auditor` | `SPEC.1` / `SPEC.2` / `SPEC.9` + 原文 `2509.22088.md` | **FAIL（待修订）**：发现 1 处页码截断错（表 6 在 p21）、SPEC.2 漏写原文核心失效边界（交易成本未入目标时高换手跑输 Emp）、SPEC.9 发现 2 处阻断级前视/逻辑缺陷（滚动验证年选参跨年泄漏 + A3 误用 2024 测试年；训练/推理 mask 未拆） |
| B | `quant-spec-auditor` | `SPEC.3` / `SPEC.4` / `SPEC.6` + 原文 `2509.22088.md` | **FAIL（待修订）**：发现 **3 项 P0 阻断缺陷**（AdaLN-Zero 照抄原文笔误漏 `1 +` 致零初始化梯度死锁；单一 `mask` 混用训练与推理致未来停牌/退市泄漏；`warm_start` L86 约束年份自相矛盾）及 6 项 P1（末端输出头误称 AdaLN-Zero、标签 4/19 天实际持仓差 1 天、`SHARPE` 负均值反噬、截尾与 `train_std` 顺序、DDIM 阈值矛盾与概念误区、验证年调参未锁年份） |
| C | `quant-spec-auditor` | `SPEC.5` / `SPEC.7` / `SPEC.8` / `§FIT` + `run_params_from_spec.py` 输出 + 引擎源码 | **FAIL（待修订）**：发现 **4 项 P0 阻断缺陷**（`barra_fields` 花括号简写解析必崩；`benchmark=equal_weight` 同时写 `benchmark_field` 致引擎静默劫持为上证综指 `000001.XSHG`；`runtime_env`/`artifact_inputs` 解析脏串；滚动验证年三轮调参未锁早期验证窗） |
| D | `dependency-report-auditor` | `SPEC.1` 依赖报告链 + `prism_vq_research/SPEC.md` 逐字穿透 | **FAIL（待修订）**：独立印证 AdaLN-Zero 缺 `1+` 与 `warm_start` 矛盾；额外揪出 4 处对 PRISM-VQ 的系统性转述漂移（混拼已作废云端 bug 数 `11.5%`、夸大“与变种一输入严格一致”、未披露 PRISM-VQ 沪深300 全程冷启动且热启动有退化教训、`feature_warmup_start` 实为 `2008-01-01`），以及 `ema_decay` 错引 Peebles & Xie（原文为 `0.9999`）与 `SPEC.1` 漏列 2 项必补依赖 |

**主进程综合复审**：主进程亲读 `quant_core/factor/backtest.py:1291-1313`、`quant_core/lightbacktest/schedule.py:385-392`、实测 `gild_cn_eq_stock_universe_1d_hs300_member` 历史单日最大成分股数（`min=0, median=300, max=300`，确认 `D_max=305` 安全充足），并复核 `2509.22088.md` p9–10 与 Table 1–8，**全部核心 P0 发现经主进程亲核 100% 坐实，四组子代理之间无矛盾结论，且多组在关键 P0 上独立交叉印证**。

---

### §4.1 跨因子 / 因子集一致性

#### A. 同族对照基准一致性（核对 `prism_vq_research/SPEC.md`）

| 共享组件 | PRISM-VQ 实际值 | 本因子 SPEC 声明 | 是否一致 | 判定 | 来源 |
|---|---|---|---|---|---|
| 原始 Alpha158 算子公式与 VWAP/停牌基础口径 | `O/H/L/C×adj`, `V/adj`, `VWAP=turnover/volume×adj`, `Std(ddof=1)`, `min_periods=1` | 声称同公式（未展开公式细节） | 基础一致，缺细节展开 | ⚠️ | `[§DEP dependency-report-auditor]` |
| 特征标准化与输入形态 | 训练期全局 `RobustZScoreNorm (MAD ±3σ)` + **20 日序列** + 六风格先验 + 20% 置零 | 单日静态截面 Z-score ±3σ，但 SPEC.4.4 L176 误称“与变种一输入严格一致” | **否** | ❌ | `[§DEP dependency-report-auditor]` |
| `feature_warmup_start` | `2008-01-01`（r1 起点 `2009-01-01`） | `2009-01-01`（声称对齐 PRISM-VQ 预热口径） | **否**（技术够用但断言不符） | ⚠️ | `[§DEP dependency-report-auditor]` |
| `train_start` | r2/r3 为 `2010-02-02`（因六风格先验妥协） | `2010-02-02`（未说明本模型无先验依赖、系刻意同窗对齐） | 日期一致，缺前提说明 | ⚠️ | `[§DEP dependency-report-auditor]` |
| 标签公式与 `purge_gap` | $C_{t+H}/C_{t+1}-1$（实为 $H-1$ 日收益），段末剔除 $H$ 个交易日 | 同式，`purge_gap=H` | **是**（需显式注明 $H-1$ 日持有含义） | ✅/⚠️ | `[both]` |
| 沪深300 热启动 vs 冷启动 | **沪深300 全部对标轮次（r2/r5/r5b/MAIN）均为每年冷启动**；r3 全 A 热启动在 SPEC.8.9 出现早停选噪声与种子锁死 | 设定逐年热启动（用户上一轮裁定），且未提示 PRISM-VQ 沪深300 冷启动差异 | **否**（需请用户再确认） | ⚠️ | `[§DEP dependency-report-auditor]` |
| 回测基准与 `constraints` | SPEC.7.2 显式 `constraints=optimistic`；r5 对比终点 `2026-08-17` | 漏 `constraints` 行；L271 误写 r5 对齐窗止于 `2025-12-31` | **否** | ❌ | `[both]` |

#### B. SPEC.6 因子集声明一致性

| factor_code | origin | SPEC.6 声明 | SPEC 头部 / SPEC.7 / SPEC.8 对齐状态 | 判定 | 来源 |
|---|---|---|---|---|---|
| `FACTOR_DIFF_DIT_MEAN` | `research_replication` | `Factor` (`因子条件扩散 Transformer 打分 (条件均值, H=5)`, `D`) | 头部 `factor_name` 缺少 `, H=5`；SPEC.8.1 漏主回测周度第 10 组相对等权超额预期 | ⚠️ | `[both]` |
| `FACTOR_DIFF_DIT_SHARPE` | `research_replication` | `FactorSharpe` (`条件夏普, H=5`, `D`) | 公式 $\hat{\mu}/\hat{\sigma}$ 存在下跌市负均值低波反噬缺陷；SPEC.8.1 缺分项预期 | ❌ | `[§B quant-spec-auditor]` |
| `FACTOR_DIFF_DIT_H20_MEAN` | `research_replication` | `FactorH20Mean` (`条件均值, H=20`, `D`) | SPEC.7 未明确其主回测口径（月度 21 日 vs 周度 5 日）；SPEC.8 缺 H=20 预期与独立过优异常线 | ⚠️ | `[both]` |
| `FACTOR_DIFF_DIT_H20_SHARPE` | `research_replication` | `FactorH20Sharpe` (`条件夏普, H=20`, `D`) | 同上两项（公式反噬 + 预期/主回测映射缺失） | ❌ | `[both]` |

*(注：spec-only 阶段尚无 `factor.py`，代码侧核对留待 construct 后 full align。)*

---

### §4.2 因子参数与公式对齐

| # | 参数 / 公式项 | SPEC 值 | 原文 / 依赖出处值 | 位置 | 状态 | 备注 |
|---|---|---|---|---|---|---|
| 1 | **DiT 块 AdaLN-Zero 调制式** | $\gamma \odot \text{LN}(h) + \beta$ + 六参数全零初始化 | 原文 p10 L442–454 漏写 `1+`；Peebles & Xie (2023) 原版为 **`(1 + γ) ⊙ LN(h) + β`** + `LN(elementwise_affine=False)` | SPEC.4.1 L119–126 | ❌ **P0** | `[both]` 若按字面写代码，第 0 步全零输入致梯度死锁；必须补 `1 +` 并在 SPEC.4.4 记录修正原文笔误 |
| 2 | **训练掩码 vs 推理掩码** | 单一 `mask[T, D_max]`（L104 含标签有效性过滤） | 原文 p11 固定 118 股无此问题；动态池推理日不可预知 $t+1..t+H$ 停牌/退市 | SPEC.4.1 L104 / SPEC.4.2 L143,155 | ❌ **P0** | `[both]` 必须硬拆 `infer_mask(<=T)` 与 `train_mask = infer_mask & isfinite(Y)`，否则推理端严重前视泄漏 |
| 3 | **`warm_start` 约束年份** | L86 写 `仅用 <= Y-2 训练、Y-1 验证的权重` | 模型年 $Y-1$ 权重实为 `<= Y-3 训练、Y-2 验证`（与 SPEC.9 L351 矛盾） | SPEC.3 L86 vs SPEC.9 L351 | ❌ **P0** | `[both]` 明显笔误，必须修正；并明确热启动载入 `model` 还是 `model_ema` |
| 4 | **验证年三轮调参年份边界** | 未锁定具体验证年，泛称“在验证年做 3 轮调参” | 滚动框架中 $Y \ge 2017$ 的验证年 $Y-1$ 恰为前一年测试年 | SPEC.3 L77,78,82 / SPEC.9 L352 | ❌ **P0** | `[both]` 必须锁定早期唯一调参窗（仅 `2015` 或 `2015–2017` 配 `FIRST_FORMAL_YEAR=2018`）与唯一选参指标 |
| 5 | **末端输出头结构** | 称“按股 AdaLN-Zero 调制 + Linear” | 原文 p9 L415–421 明确仅 **2 参数 AdaLN（scale + shift，无残差、无 gating）+ Linear** | SPEC.4.1 L127 | ❌ **P1** | `[§B quant-spec-auditor]` 改写为 `Linear((1 + γ_out) ⊙ LN(h^L) + β_out)`，两投影层零初始化 |
| 6 | **风险调整打分 `SHARPE`** | $\hat{\mu}_{i,t}^{(s)} / \sqrt{\text{Var} + 10^{-12}}$ | 原文无此单股打分（原文解全协方差 MV / CVaR） | SPEC.4.1 L132–136 | ❌ **P1** | `[§B quant-spec-auditor]` 下跌市 $\hat{\mu}<0$ 时产生低波反噬；分母 `1e-12` 过小易爆炸 |
| 7 | **标签公式与 `purge_gap`** | $C_{t+H}/C_{t+1}-1$ ($H\in\{5,20\}$)，段末剔除 $H$ 日 | 实为 $H-1$ 交易日持有（4 日 / 19 日，对齐 PRISM-VQ）；若改为真 5/20 日持有 $C_{t+H+1}/C_{t+1}-1$，则 `purge_gap` 需 `H+1` | SPEC.3 L69–70 / SPEC.4.1 L102 | ⚠️ **P1** | `[both]` 建议改用日期不等式硬约束 `label_end_date(t) <= split_end_date` 杜绝 off-by-one |
| 8 | **目标截尾与 `train_std` 顺序** | L71 仅提训练标签、L104 提训练与验证均截尾；未明写截尾中心与 purge 顺序 | 原文 p11 L495–498 训练期 3σ 截尾，未做 `train_std` 缩放 | SPEC.3 L71–72 / SPEC.4.1 L104 | ⚠️ **P1** | `[both]` 统一为：原始 `Y_raw` 存盘 → purge → 训/验逐日截面 $\mu_t \pm 3\sigma_t$ 截尾 → purged 且截尾后训练段拟合 `s_train`（纯比例不减均值）→ 测试评估始终用 `Y_raw` |
| 9 | **`sampler` 公式、概念与对账阈值** | L75 提 `η=1.0 或 0.0`、L180 仅提 `η=1.0` 且门槛 `>=0.98`、L340 门槛 `>=0.95` 且用 2024 测试年 | 原文 p8 仅给 DDPM 式(6)，未提 DDIM | SPEC.3 L75 / SPEC.4.4 L180 / SPEC.8.2 L340 | ❌ **P1** | `[both]` ① 补全 DDPM/DDIM-50 更新公式与子序列；② 纠正“仅 η=1 才能估 $\hat{\sigma}$”误区；③ 改名避开前向 $\eta_n$ 冲突；④ 统一门槛并补 $\hat{\sigma}$ 校验；⑤ 对账年迁回 2015 验证年 |
| 10 | **`diffusion_steps=1000` / `noise_schedule`** | 标 `📖 p8 §3` | 原文 p8 L347 为 `"For instance"` 举例 Ho et al. (2020)，§4.1 未披露实验选中值 | SPEC.3 L73–74 | ⚠️ **P1** | `[both]` 改标 `📖 p8 §3 举例引用 Ho et al. (2020) + [假设] 实证沿用` |
| 11 | **`ema_decay=0.999`** | 标 `[假设] Peebles & Xie (2023) 标配` | Peebles & Xie (2023) 标配实为 `0.9999`；原文 `2509.22088` 未提 EMA | SPEC.3 L88 | ⚠️ **P1** | `[§DEP dependency-report-auditor]` 保留 `0.999` 但更正来源说明，且建议加 EMA warmup 并明确早停用 `model` 还是 `model_ema` |
| 12 | **漏定义工程关键参数** | `D_max=305`、`early_stop_patience=25`、`lr_schedule`、`grad_clip`、`ffn_act`、`freq_embed_dim`、`val_t_grid`（固定验证时间步防早停方差爆炸）未在 SPEC.3 独立成行 | 原文未披露 | SPEC.3 / SPEC.4.1 | ⚠️ **P2** | `[§B quant-spec-auditor]` 全部补入 SPEC.3，尤其须锁定验证集固定分层时间步与固定噪声种子，防早停抖动 |
| 13 | **停牌股处理冲突** | L94 置空 → L98 填 0 → L192 掩码屏蔽，顺序冲突；未消融原文 p11 测试期停牌 ffill | 原文 p11 L506–508 测试期停牌前向填充并保留于 MHSA，仅优化端锁仓 | SPEC.4.1 L94,98 / SPEC.4.5 L192 | ⚠️ **P2** | `[both]` 明确：当日停牌/零量股置空、**不参与当日截面标准化统计量**、且 `infer_mask=0` 屏蔽出 MHSA（输入槽位填 `0.0` 防 `0*NaN`），并在 SPEC.4.4 对比原文 ffill |

**对齐结论**：核心 DiT 思想（Token-wise 条件化 + 原始收益直连 + 无位置编码）与原文对齐，但存在 **4 项 P0 级公式/掩码/因果/调参边界阻断缺陷**与 **7 项 P1 级参数与细节偏差**，必须在进入 `construct` 前修订。

---

### §4.3 Backtest 参数与原文/产物对齐

> spec-only 阶段无 `score_params.json` / `params.json`，本节以 `run_params_from_spec.py --require-valid` 确定性解析结果作为“待执行产物契约”进行三方对齐。

#### A. score 参数 (`FactorRunner.run_many`)

| 参数 | 原文口径 | SPEC.7.1 值 | `run_params_from_spec.py` 解析值 | 来源标注 | 判定 | 处理 |
|---|---|---|---|---|---|---|
| `start` / `end` | 2024-01-02 ~ 2025-04-09（15 个月） | `2016-01-04` ~ `2026-08-17` | `2016-01-04` ~ `2026-08-17` | 用户裁定 + 数据末端 | ✅ | 接受（明确改造） |
| `universe` | 固定 118 只沪深300 股 | `hs300`（动态成分） | `hs300` | 用户裁定 | ✅ | 接受 |
| `close_field` / `adj_factor_field` | Wind 日收益 | 米筐 `close` / `adj_factor` | 完整匹配 | `[默认]` | ✅ | 接受 |

#### B. Backtest 参数 (`FactorScoreBacktestParams`)

| 参数 | 原文口径 | SPEC.7.2 值 | `run_params_from_spec.py` 实测解析与引擎行为 | 判定 | 处理 |
|---|---|---|---|---|---|
| `barra_fields` | 无风格归因 | `mkt_cn_eq_stock_barra_cne5_1d_{beta,...,non_linear_size}` | **解析损坏**：拆成 10 个非法字符串（首尾带 `{` / `}`、中间缺前缀），运行必抛 `FileNotFoundError` | ❌ **P0** | 立即展开为 10 个完整 matrix 名 |
| `benchmark` + `benchmark_field` | EW / Emp / ShrEmp / DCC-GARCH | `benchmark=equal_weight` 且 `benchmark_field=ricequant_cn_eq_index_quote_1d_close` | **灾难性静默劫持**（主进程亲核 `backtest.py:1291-1313` & `schedule.py:385-392`）：`benchmark_field` 非空时引擎加载指数表并回退 `iloc[:, 0]`（**上证综指 `000001.XSHG`**），`explicit_equal_weight` 变 `False`，等权基准被完全架空且零报错 | ❌ **P0** | SPEC.7.2 将 `benchmark_field` 改为 `None`；仅 SPEC.7.5 对照 `000300.XSHG` 时传入 |
| `runtime_env` / `artifact_inputs` (SPEC.7.4) | A30 单卡训练 | 含行内括号注释与 `{5,20}`/`{mean,sharpe}` 花括号逗号 | **解析损坏**：`runtime_env` 带残余反引号，`artifact_inputs` 被切碎为 5 个断残路径 | ❌ **P0** | `runtime_env` 仅填 `` `aliyuncs` ``；`artifact_inputs` 改目录或显式无花括号路径 |
| `use_flat_rate_cost` | 买 7.5bp / 卖 12.5bp（入优化目标） | 参数表写 `true` | `FactorScoreBacktestParams` **无此字段**，解析器直接忽略（引擎硬编码注入 P13 `0.0015`） | ⚠️ **P1** | 移出参数表改为表注 |
| `constraints` | 停牌与涨跌停锁仓 | 漏声明（仅 L280 备注提 `realistic`） | 解析为 `null`（即 `optimistic`，涨跌停约束不生效） | ⚠️ **P1** | 显式补行 `constraints=optimistic` |
| `fuzzy_rebalance_start` & SPEC.7.5 “20 相位均值” | 无 | 漏声明 | 解析器默认 `true`；且 `month_end` 不会自动产出 20 相位均值（仅 `fixed_interval` 生效） | ⚠️ **P1** | 显式补行 `fuzzy_rebalance_start=false`，SPEC.7.5 注明 20 相位需单独跑 `fixed_interval=20` |
| `neutralize_size` / `tradeable_field` / `st_field` / `suspended_field` | 无 | 未显式列出 | 走默认（`neutralize_size=false`，另 3 项已与 SPEC.5 一致） | ⚠️ **P2** | 建议显式补齐 |
| L271 r5 对比窗终点 | — | 写 `2018-01-02 ~ 2025-12-31 对齐 PRISM-VQ r5` | 与 PRISM-VQ r5 实际终点（`2026-08-17`）及自身 L316 冲突 | ❌ **P1** | 统一为 `2018-01-02 ~ 2026-08-17`（共同窗 `2016~2025-12-31` 单独标明对齐 r2） |

#### C. 截面处理阶段审计

| 操作 | factor post_process | backtest preprocess | 处理域/样本池 | 是否重复 | 判定 | 处理 |
|---|---|---|---|---|---|---|
| `winsorize` | 否（模型输入已在当日截面 $\pm 3\sigma$ 截尾） | `winsorize_sigma=None` | 沪深300 | 否 | ✅ | 接受 |
| `standardize` | 否（5 种子集成做截面秩均值） | `standardize=rank_pct` | 沪深300（回测多剔 ST/不可交易） | **非严格幂等，但严格保序** | ⚠️ | 修正 L291“幂等”措辞为“对分组与 RankIC 严格保序（对线性 Barra 回归会从钟形均值重映射为均匀分布）”，并标明 ST 域差 |
| `neutralize` | 否 | `neutralize_industry=false` | 沪深300 | 否 | ✅ | 接受（补充澄清：内置 `barra_fields` 归因为当期对齐，仅自定义中性后 RankIC 诊断脚本滞后 1 日） |

#### D. 参数一致性结论

| 项 | 数量 |
|---|---|
| ✅ 确定性解析与口径一致 | 9 |
| ⚠️ 漏显式声明 / 措辞不严谨 | 6 |
| ❌ 阻断级解析损坏或引擎静默误路由 | **3**（`barra_fields`、`benchmark_field` 劫持、`runtime_env`/`artifact_inputs`） |

**处理结论**：**必须先修 SPEC.5.1 / SPEC.7.2 / SPEC.7.4 / SPEC.7.5，并重跑 `run_params_from_spec.py --require-valid` 复核 JSON 全干净后，方可进入 `construct`。**

---

### §4.4 数据合约与实现细节

| 维度 | 原文描述 | SPEC 覆盖情况 | 遗漏影响 | 来源 |
|---|---|---|---|---|
| 数据预处理 | 训练期截面标准化+±3σ+填均值；测试期停牌前向填充；训练收益 ±3σ 截尾 | 已覆盖主体，但漏评测试期停牌 ffill 差异、未锁 `purge → 截尾 → train_std` 顺序、SPEC.5.1 用非法花括号简写 | **高** | `[both]` |
| 参数优化 | Adam，A30 约 20 分钟，超参网格搜索未披露 | 已标 `[假设]` 并安排 3 轮验证年调参，但未锁早期验证年窗、缺 `lr_schedule`/`grad_clip`/固定验证时间步协议 | **高** | `[both]` |
| 标的筛选 | 118 固定液态股；停牌/涨跌停锁仓；退市合并（600837）手工置零 | 已改动态沪深300（实测历史日最大 300 股），但 SPEC.5.3 漏评退市/维度变化与停牌机制差异 | **中** | `[§C quant-spec-auditor]` |
| 调仓与执行 | 日频 MV/CVaR 优化；买 7.5bp / 卖 12.5bp 入优化目标 | 已改周度/月度选股打分 + P13 单边千 1.5；但 **SPEC.2 漏写“无换手惩罚时扣费跑输 Emp”这一核心失效边界** | **高** | `[§A quant-spec-auditor]` |
| 资金管理 | 纯多头 $\sum w_i=1, w_i \ge 0$，MV ($\gamma=100/50$) 与 CVaR ($\Gamma=1/0.5, \beta=0.95$) | 裁剪为纯因子等权十分组/二十分组（符合用户裁定）；SPEC.2 应坦承放弃了协方差 $\Sigma$ 与组合级 CVaR 消费 | **中** | `[§A quant-spec-auditor]` |
| 评价方式 | 日均收益、日夏普、索提诺、卡玛、RtC；4 个统计基线含 DCC-GARCH；表 1–8 | SPEC.1 漏表 6 所在 p21、漏 DCC-GARCH 与表 6/7/8；SPEC.8.1 漏主回测周度多头等权预期与 H=20 预期，且混拼了 PRISM-VQ 云端 bug 废弃数 `11.5%` | **高** | `[both]` |
| 数据过滤 mask | 118 股固定池 + 优化端剔除停牌/涨跌停 | SPEC.5.2 与 SPEC.4 混用单一 `mask`（未拆分训练标签掩码与推理输入掩码）；SPEC.7.2 漏 `constraints=optimistic` | **高** | `[both]` |
| 训练工程合规 (P14) | — | spec-only 阶段尚无 `train_*.py`（N/A；已在 SPEC.7.4 预设 P14 约束，construct 完成后由 full align 逐行审计源码） | — | `[综合复审]` |

---

### §4.5 参数拟合行为审计

> `check_fitting_behavior.py` 确定性扫描：`total = 0`（无代码文件、无指标导向调参话术）。主进程综合复审（C.6）重点排查跨年滚动下的结构性拟合隐患：

#### A. SPEC 参数来源可追溯性与滚动防泄漏审查

| 风险项 | SPEC 位置 | 审查结论 | 判定 | 处理建议 |
|---|---|---|---|---|
| 1. 滚动框架下“三轮调参”验证年跨年反哺 | SPEC.3 L77/78/82、SPEC.4.4 L181、SPEC.9 L352 | 模型年 $Y\ge 2017$ 的验证年 $Y-1$ 即前一年测试年；未锁早期验证窗会导致 2016–2025 全部失去严格样本外资格 | ❌ **高危** | 必须二选一锁死：① 仅在 `2015` 验证年定型（2016–2026 全样本外）；或 ② 在 `2015–2017` 三年验证窗稳健定型并设 `FIRST_FORMAL_YEAR=2018`（2016–2017 标 `formal_eligible=false`） |
| 2. A3 采样器对账使用 `2024` 测试年 | SPEC.8.2 L340 | 用 2024 测试年检验 DDIM 50 步并决定是否提高步数，把测试期信息引入推理配置 | ❌ **高危** | 迁回 `2015` 验证年（或方案 ② 的 2015–2017 调参窗）执行，严禁触碰测试年 |
| 3. 三轮调参的选参判据未事前冻结 | SPEC.3 L85、SPEC.4.4 L181 | 未写死 3 轮选参是看 `val_loss` 还是验证年采样 RankIC，存在事后挑指标空间 | ⚠️ **中危** | 在 SPEC.4.4 事前冻结唯一选参判据（如 `val_loss` 过收敛线后按早期验证年 5 日采样 RankIC 择优） |
| 4. `diffusion_steps=1000` / `noise_schedule` / `ema_decay` 来源过标或误标 | SPEC.3 L73–74, L88 | 前两项为原文 p8 举例引用，后项错引 Peebles & Xie (`0.9999`) | ⚠️ **中危** | 诚实降级为 `[假设]` 并注明出处边界 |
| 5. `H=5 / 20` 双周期、固定 `0–4` 五种子 | SPEC.3 L69, L87 | 用户显式裁定双频持有与固定 5 种子，不违背“禁扫标签周期”铁律 | ✅ **合法** | 保持，且要求 4 个 Factor 类全部并行报告不藏弱项 |

**统计**：确定性脚本命中 0；主进程跨节复审发现 **2 项高危（须先锁定窗口）+ 2 项中危（须先修正标注/判据）**。

---

### §4.6 依赖报告链审计

| 参数 / 口径 | SPEC 现标注 | 依赖报告 / 姊妹 SPEC 核验事实 | 判定 | 修复建议 |
|---|---|---|---|---|
| **AdaLN-Zero 调制式** | `📖 p9–10 §3 Fig 1` (`γ⊙LN+β`) | Peebles & Xie (2023) 原版为 **`(1+γ)⊙LN+β`**；主论文 p10 存在记号简写笔误 | ❌ **P0** | 改为 `(1+γ)⊙LN+β` 并在 SPEC.4.4 记录修正原文简写 |
| **PRISM-VQ 月度等权基准 (`6%~11.5%`)** | SPEC.8.1 L331 参照 `PRISM-VQ r2/r5` | `6%` 系 r2（非 r5）2018 起 20 相位均值 `5.9%`；`11.5%` 系 r2 全期云端空仓 bug **废弃数字**（本机重算 `13.8%`）；2018 起本机 r5b 候选一全相位 `8.9%` / 标准 `13.0%` | ❌ **P0** | 按精确口径拆分引用，删除已作废的 `11.5%` |
| **“与 PRISM-VQ 变种一输入严格一致”** | SPEC.4.4 L176 | PRISM-VQ 变种一为 20 日序列 + 训练期全局 MAD 标准化 + 六风格先验 + 20% 置零，与本模型单日截面 Z-score 仅原始 158 维底表相同 | ❌ **P0** | 改写为“仅原始未标准化 Alpha158 底表相同，预处理遵循主论文 §4.1 截面 Z-score” |
| **沪深300 热启动 vs 冷启动** | SPEC.3 L86 逐年热启动 | `prism_vq_research` 沪深300 全部对标轮次均为**冷启动**，且 SPEC.8.9 实证记录热启动致早停选噪声与种子锁死 | ⚠️ **P1** | 向用户摊开此本机教训，确认继续热启动还是改冷启动对齐 PRISM-VQ |
| **`SPEC.1` 依赖报告表** | 仅列 4 项 | 漏列实质“第二事实源” `prism_vq_research/SPEC.md` 及主采样出处 `Song et al. (2021) DDIM`（主论文零次提 DDIM）；另 `2603.10385` 称影响 SPEC.2 却在 SPEC.2 悬空 | ❌ **P1** | 补列两项必补依赖，并在 SPEC.2 落实 `2603.10385` 维数偏差-方差权衡 |
| **`ema_decay=0.999`** | `[假设] Peebles & Xie 标配` | Peebles & Xie (2023) 标配为 `0.9999`，主论文未提 EMA | ⚠️ **P1** | 保留 `0.999` 但如实标注为适配小步数的工程调快 |
| **`feature_warmup_start=2009-01-01`** | `[假设] 对齐 PRISM-VQ 预热口径` | `prism_vq_research` 实际为 `2008-01-01` | ⚠️ **P2** | 保留 `2009-01-01` 并改写来源说明（较 `train_start` 提前 1 年） |
| **`SPEC.8.1 L323` r2 超额数字** | `+18.6~20.3%` / `+10.7~14.8%` | 实为相对 `000300.XSHG` 价格指数（非域内等权），周度 RankIC 应为 `0.078~0.079` | ⚠️ **P2** | 补注基准口径 |

**漏报清单**：发现 3 项 P0 级跨文档/公式严重错位、4 项 P1 级漏列/误标、2 项 P2 级表述不精。

---

## §7 综合结论

- **整体评级**：**不通过（NO-GO for construct）** — 需先修订 `SPEC.md` 并请用户拍板 3 项关键口径分叉，再进入 `construct`。
- **关键量化统计**：
  - **P0 阻断级缺陷（7 项）**：① AdaLN-Zero 漏 `1 + γ` 零初始化死锁；② 训练/推理共享单一 `mask` 致未来停牌/退市泄漏；③ `warm_start` L86 年份约束自相矛盾；④ `barra_fields` 花括号简写解析必崩；⑤ `benchmark=equal_weight` + `benchmark_field` 非空致引擎静默劫持为上证综指；⑥ `runtime_env`/`artifact_inputs` 解析脏串；⑦ 滚动框架下三轮调参未锁早期验证窗 + A3 误用 `2024` 测试年。
  - **P1 高优先级修正（9 项）**：末端输出头改 2 参数 AdaLN、`SHARPE` 负均值低波反噬、标签 $H-1$ 日持有与日期不等式隔离带、目标截尾与 `train_std` 顺序、DDIM 公式与 `0.98/0.95` 阈值统一并补 $\hat{\sigma}$ 校验、SPEC.1 补页码 p21/DCC-GARCH/表 6–8 及两项必补依赖、SPEC.2 补原文高换手失效边界与 `[假设]` 标注、SPEC.7 补 `constraints`/`fuzzy_rebalance_start` 与 r5 截止日、SPEC.8 清除 PRISM-VQ 废弃数 `11.5%` 并补齐 4 个 Factor 类分项预期。
  - **核心结论**：本次 `spec-only` 增强审计成功在写第一行训练代码前拦截了 **1 个模型架构级零梯度死锁、1 个引擎级静默基准篡改、2 个前视泄漏洞口与 1 个解析器必崩错误**，ROI 极高。

---

## §8 下一步路由

| 路由 | 触发条件 | 本次建议 |
|---|---|---|
| **回 `spec` 修订 SPEC.md（主推荐）** | 存在 7 项 P0 阻断缺陷与 3 项需用户裁定的方法分叉 | **先由用户裁定 3 项业务/方法分叉**，随后一次性修订 `SPEC.md` 全部 P0/P1/P2 项，复跑 `validate_spec.py` + `post_spec_check.py` + `run_params_from_spec.py --require-valid` 全绿后直接转 `construct` |
| `/auto-factor-replicate:construct` | 上述 SPEC 修订完成并复验通过 | 滞后执行（先修 SPEC 再施工） |
| `/auto-factor-replicate:standard` / `backtest` | 尚无代码与回测产物 | 不适用 |
