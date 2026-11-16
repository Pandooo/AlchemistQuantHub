# SPEC — buyback_cancel_intensity

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `BBC_W12_FACT_RAW`
> - **factor_name**: `注销回购强度因子`
> - **author**: `panyue`
> - **version**: `0.6.0` (0.5.0 → 0.6.0 [r6, 2026-06-12]: ① INT 系 4 因子**作废** — 巨潮金标准对账坐实米筐完成行 date=方案首公告日 (与聚源 FirstPublDate 同日率 96%), 其 procedure/buy_back_value 为终态回填 → INT=方案公告日使用终态金额=双重前视, IC 0.085 为前视假象; ② Wind 落地库断更确认 (水位 2025-01-25, 不再采购) → WIND 系 2 因子仅存档对照; ③ **聚源确立为权威生产源**, gild matrix 两步严格化 — v2 (currencyunit==1420 剔 H/B 股外币 65 计划 + eventprocedure==1022 防御脏行): GILD_RAW IC 0.0297→0.0342 / GILD_DPB 0.0543→0.0554; v3 (D9b 用户补充裁决: 外币事件改为纳入+注销公告日历史汇率折算 buyback_money_cny — H/B 股注销的股本收缩增厚对 A 股真实, HKD 米筐 get_exchange_rate 中间价 / USD ifind EDB, 65 事件折算回池, r6 因子结果按 v3 matrix 计); ④ 字段语义巨潮验证 (002001/000925 全生命周期): WriteOffPublDate=注销完成公告日(真 ann) / ChangeRegDate=注销登记日(真 biz) / buybackmoney=实际金额精确到分; 0.4.0 → 0.5.0: 增加 WIND 口径 ×{RAW,DPB} → 12 因子 — 结构化目的码(预案声明,PIT干净)×完成公告日锚定的杂交口径天然实现, ★Wind 落地库止于 2025-01 对比限共同区间, 2026-06-12; 0.3.0 → 0.4.0: 三源交叉验证 (米筐/聚源/Wind) 后增加 GILD 聚源权威口径 ×{RAW,DPB} 两档 → 10 因子; 聚源 LC_Buyback 计划级+结构化目的码+注销公告书发布日锚定, 2024/2025 与米筐互证 297vs268/334vs307, 2026 覆盖多 57% (米筐回填滞后实锤: 徐工 2026-05 注销米筐未回填), 2026-06-12; 0.2.0 → 0.3.0: 收敛 8 因子 + CFO sparse_ffill 修复; 0.1.0 → 0.2.0: 频率 M→D)
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `12月窗口注销型回购金额/总市值的事件强度因子, 2口径×4增强=8变体网格, 日频, 事件池内评价`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `self_built`
> - **来源报告**: — (源于本人策略研究 persistent_buyback_cancel, 见 1 来源)
> - **文献ID**: —
> - **因子族**: —
> - **风格预分类**: `事件驱动 / 股东回报 / 质量`
> - **架构路径**: `single_stage`
> - **架构依据**: `回购事件长表 + PB/市值/CFO_TTM 三个日频截面 panel → calc 内窗口聚合+比率/乘法增强, 一层计算无中间 matrix 产物`

---

## 1 来源

- **来源性质**: 自研 (self_built)。将已验证策略 `strategy/panyue/active/persistent_buyback_cancel` (SPEC v0.3.2, r3 回测) 的选股信号因子化。策略侧已完成的验证证据直接作为本因子的先验:
  - 策略 r3: W12N1×沪深300 年化 26.6% (超额 +24pp) / W12N1×中证800 24.2% (+21pp), 排序键即本因子 RAW 形态 `[策略证据]`
  - 漏斗消融 + 纯因子对照: 纯低估值+现金流 (无回购) 仅 10~13% 年化, 纯回购 (无因子) 仅 5~11% — **alpha 是回购×估值/现金流的交互项** → 本因子第三组超参 (PB/FCF 乘法增强) 直接把交互项连续化 `[策略证据]`
  - 注销事件两口径 (事实 1375 条 / 意图 1331 条, 交集 835) 的完整判定规则与单位陷阱已在策略 D1/D2 验证 `[策略证据]`
- **用户决策记录** (2026-06-11):
  - 超参网格 = 窗口{12M,24M} × 口径{已完成注销=事实, 公布注销=意图} × 增强{RAW, ÷PB, ×FCF, ×FCF÷PB}, 共 2×2×4=16 因子 (raw 基线为 agent 建议用户采纳) `[用户决策]`
  - 口径第二维映射: 事实=write_off_date 锚定 / 意图=实施完成公告 date 锚定+强注销文本; "预案计划金额"理解被否决 (预案行仅 341 条不可行) `[用户决策]`
  - 稀疏事件因子覆盖域: **NaN 事件池内评价** (无事件股票=NaN 不参与 IC/分组), 不做 0 填充全市场排序 `[用户决策]`
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 2 经济逻辑

**市场低效来源**: 注销式回购 = 永久缩股, 机械性增厚 EPS/BVPS 且等效免税分红; 市场对"注销式 vs 激励式回购"标签不加区分、对"持续注销的累积效应"定价不足 `[策略证据]`。强度 (金额/市值) 衡量管理层"用真金白银确认低估"的力度 — 占市值比例越高, 缩股增厚与信号可信度越强。

**为何持续**: A 股回购制度 2018.10 才放开, 注销文化形成期机构定价框架未饱和; 政策面 (市值管理指引/回购增持再贷款) 持续强化信号供给。策略侧消融证明回购信号与估值/现金流交互后 alpha 倍增 (1+1>2) — 本因子第三组增强把策略的"硬指标过滤"连续化为乘法调整: ÷PB = 同等回购力度下越便宜越好 (买得越值); ×FCF收益率 = 现金流支撑的回购才可持续 (借钱回购减分, FCF 为负时因子转负)。

**何时失效**: 极端成长/小盘风格主导期 (低估值倾斜跑输); 回购信号被指数化产品系统性吸纳; 样本期短 (2019 起放量) — W24 口径早年覆盖塌缩, 因子值稀疏期 IC 噪音大 `[SPEC 推断]`。

> [历史经验] **[PIT 消费]** — 双 index matrix 手动消费易致覆盖率灾难; 财务数据一律走平台 PIT 切片接口
> 来源: low_vol_dividend_growth_pit_consumption | 类别: 失败经验
> 应用: CFO_TTM/PB/MV 全部走 runner 喂入的 PIT 安全 panel, calc 内不手动切 ann_date

> [历史经验] **[口径消融]** — 复现/自研因子口径歧义时做消融实验而非默认实现
> 来源: low_vol_dividend_growth_factor_semantics | 类别: 理论经验
> 应用: 本 SPEC 的 16 因子网格本身就是三组口径消融的实验设计

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `window_months` | 事件回看窗口 | 月 | {12, 24} 超参组1 | ∈{12,24} | `[用户决策]` |
| `event_basis` | 事件口径 | — | {FACT 事实, INT 意图} 超参组2 | — | `[用户决策]` 映射见 4.2 |
| `enhance` | 增强形态 | — | {RAW, DPB, XFCF, XFD, TFC, TFD} 超参组3 | — | `[用户决策]` raw 基线 + 0.2.0 加门槛式 TFC/TFD (FCF 乘法引入被质疑, 见 4.5 D5) |
| `fcfy_min` | TFC/TFD 门槛 | 小数 | 0.03 | ≥0 | `[策略沿用]` F4 阈值 3% |
| `min_bb_pct` | 单事件占总股本比例下限 | 小数 | 0.005 | ≥0 | `[策略沿用]` D2, 滤激励小额注销; ★字段为小数 (0.0176=1.76%) |
| `frequency` | 因子刷新频率 | — | M (月末) | — | `[策略沿用]` 与策略月调一致 |
| `winsorize_sigma` | 截面去极值 | σ | 3 | >0 | `[假设]` 事件池长尾 (小市值大额回购), rank IC 不受影响仅稳分组 |
| `neutralize` | 中性化 | — | 不做 | — | `[用户决策]` 事件池内评价, 池小 (100~600 只) 中性化自由度损耗大; align 阶段可补行业暴露观察 |

---

## 4 因子定义

### 4.1 公式 (16 变体统一框架)

对月末截面日 T, 股票 s:

```
events(s, T) = { e | e.symbol=s AND valid(e, basis) AND t(e) ∈ (T - window, T] }
base(s, T)   = Σ_{e ∈ events(s,T)} e.buy_back_value / MV(s, T)     # 回购强度 (金额元 / 总市值元)

factor(s, T) =
  RAW:  base(s, T)
  DPB:  base(s, T) / PB(s, T)                  # PB ≤ 0 或缺失 → NaN
  XFCF: base(s, T) × FCFY(s, T)                # FCFY = CFO_TTM(s,T) / MV(s,T); FCFY<0 → 因子<0 (现金流差减分)
  XFD:  base(s, T) × FCFY(s, T) / PB(s, T)
  TFC:  base(s, T)  where FCFY(s, T) > 3%      # 门槛式 (0.2.0): 现金流达标保留强度原值, 不达标 NaN — 策略 F4 复刻
  TFD:  TFC(s, T) / PB(s, T)                   # 门槛现金流 + 低估值 = 策略漏斗的完整因子化

|events(s,T)| = 0 → factor = NaN  (事件池内评价, 不填 0)
```

### 4.2 事件口径 (超参组2, 复用策略 D1 已验证规则)

| 口径 | 事件判定 | 时点 t(e) | 实测规模 |
|---|---|---|---|
| **FACT 事实** | procedure='实施完成' AND write_off_date 非空 AND 排除(激励对象\|限制性股票) AND 排除(业绩承诺\|业绩补偿) AND percent≥0.005 | `write_off_date` (注销登记日) | 1375 条 `[策略证据]` |
| **INT 意图** | procedure='实施完成' AND purpose 含强注销表述(减少注册资本\|用于注销\|予以注销\|全部注销\|注销减资) AND 排除激励 AND 排除条件性注销从句 AND percent≥0.005 | `date` (实施完成公告日) | 1331 条, 信号早 ~94 天 `[策略证据]` |

两口径交集仅 835 — 构成"纯度 vs 时效"对照实验: FACT 纯度高信号慢, INT 信号快但含 496 条未坐实样本 + 文本漏杀 540 条。

### 4.3 时间对齐声明

- 事件: t(e) <= T (公告/登记即可见); ★禁用快照 `write_off_date.notna()` 当时点判据 (字段事后回填, 必须日期比较)
- PB / MV / CFO_TTM: T 日截面值 (日频快照 ann==biz; CFO_TTM 为 PIT state panel, ann<=T)
- 因子值在 T 日收盘后生成, 评价用 T+1 起的远期收益 (backtest 引擎保证)

### 4.4 代码方向声明 (强制)

| 场景 | 语义 | 显式声明 |
|---|---|---|
| 因子方向 | 值越大越好 (强度高/便宜/现金流强) | IC 期望为正; 不取负号 |
| ×FCFY 符号 | FCFY<0 → 因子为负, 排序垫底 | `code: base * fcfy` 保留符号, 不 clip 不 abs |
| ÷PB 边界 | PB≤0 (资不抵债) 语义无效 | `code: pb.where(pb > 0)` → NaN |
| 窗口边界 | 左开右闭 (T-window, T] | `code: (t_e > lo) & (t_e <= T)` |
| 分组方向 | 组号大 = 因子大 (q5 多头) | 平台 backtest 默认升序分组, 不反转 |

### 4.5 口径歧义消融 (语义决策表)

| # | 决策点 | 候选 | 选定 + 理由 | 标注 |
|---|---|---|---|---|
| D1 | 增强项量纲 | (a) 乘除原始值; (b) 截面排名后组合 | **(a)** — base/PB/FCFY 均为比率无量纲, 乘除语义直观 (每单位 PB 的回购力度 / 现金流加权力度); rank 组合留 align 消融 | `[假设]` |
| D2 | FCFY=0 附近噪音 | (a) 保留; (b) 死区 clip | **(a)** 保留 — XFCF 因子值≈0 自然排中性, 无需额外参数 | `[假设]` |
| D5 | FCF 引入方式 (0.2.0) | (a) 乘法连续加权 ×FCFY; (b) 门槛式 where(FCFY>3%); (c) rank 加权 ×rank(FCFY) | **(a)+(b) 双轨对照** — r1 乘法版 XFCF 表现差 (超额 -0.6%~+6.5%), 用户质疑结构问题: 策略消融证明的是门槛剔尾部有贡献 (去掉 F3F4 年化 -1.2pp), 非"FCFY 越高越好"的线性关系; 乘法让 FCFY 截面方差主导排序稀释强度信息。0.2.0 加 TFC/TFD 门槛档正面对照; (c) rank 加权留 r3 视门槛结果 | `[用户质疑驱动 2026-06-11]` |
| D3 | 同窗口多事件 | 金额求和 (Σ) | 累积力度语义, 与策略一致 | `[策略沿用]` |
| D4 | 事件长表消费方式 | (a) 口径化派生宽表 + Dependency 机制; (b) calc 内 MatrixAdapter 直读 (违反 P0 铁律) | **(a) 已落定** — data pipeline 派生两个稀疏宽表 (date×symbol, 值=当日有效注销金额合计, 口径过滤在 builder 内, ann==biz=事件日): `..._cancel_amount_fact` (896 事件日×967 股) / `..._cancel_amount_int` (767×976); factor 用 Dependency(field, window=250) 窗口切片后 sum; **窗口 sum=0 转 NaN** (稀疏宽表 skipna 语义, 事件池外) | `[已落定 2026-06-11]` builder: data/pipeline/sources/ricequant/build_event_stream_matrices.py |
| D6 | 双 index CFO 的 Dependency 消费 (0.3.0) | (a) 普通 Dependency(window=1)+iloc[-1]; (b) **sparse_ffill=True** (load_state_panel as-of 展开) | **(b)** — (a) 实测为披露日历切片: 双 index 普通扁平化后每行只含当天披露公司 (2026-04-01 行仅 37 家 / 4-15 仅 21 家 / 4-30 年报截止 1119 家), 含 CFO 因子覆盖被披露日历调制且 score 在"披露∩事件池=空"后被 trim 截断 (r2 止于 3-31 的根因); r1/r2 全部含 CFO 因子 (XFCF/XFD/TFC/TFD) 测的不是设计语义, **结果作废** | `[bug修复 2026-06-11]` 策略侧无此问题 (prepare 用 load_state_panel) |

---

## 5 数据合约


> ⚠ **上游 matrix 已删除 (2026-09-18)**: `whf_cn_eq_stock_profit_1d_cfo_ttm`, `wind_cn_eq_stock_valinfo_1d_s_val_mv`
> 这些 matrix 原本建自上一代 wind raw (`wind_legacy`), 那份 raw 已退役删除, matrix 类与产物
> 一并移除。**需要这些数据就基于新的 wind 原表镜像 (`.data/raw/wind/`, 90 张表) 重建 matrix**
> —— 不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 在导出时做过 WHERE 裁剪)。
> 重建方法见 `matrix/README.md` 与 `agent/skills/data/wind/SKILL.md`。
| 用途 | matrix unique_name | 字段语义 (已读 .md 交叉验证) | 状态 |
|---|---|---|---|
| 注销金额宽表-事实口径 (Dependency 主输入) | `ricequant_cn_eq_stock_buyback_1d_cancel_amount_fact` | 稀疏 date×symbol, 值=当日有效注销金额合计(元), 事件日=write_off_date, 口径过滤在 builder; ann==biz | ✓ 已建 (2026-06-11, 896×967) |
| 注销金额宽表-意图口径 (Dependency 主输入) | `ricequant_cn_eq_stock_buyback_1d_cancel_amount_int` | 同上, 事件日=实施完成公告 date, 强注销文本口径 | ✓ 已建 (767×976) |
| 回购事件长表 (上游/审计用, factor.py 不直读) | `ricequant_cn_eq_stock_buy_back_event` | raw_state 事件流, 宽表的上游 | ✓ 在位 (策略侧已建+验证) |
| PB | `gild_cn_eq_stock_valuation_1d_pb` | 聚源滚动市净率, 日频 ann==biz, 1991~2026 | ✓ 在位 |
| 总市值 | `wind_cn_eq_stock_valinfo_1d_s_val_mv` | Wind S_VAL_MV, **万元** → 与金额(元)运算时 ×1e4 | ✓ 在位 |
| CFO_TTM | `whf_cn_eq_stock_profit_1d_cfo_ttm` | factor-derived TTM (ricequant ALL 表上游), PIT MultiIndex, **元**; last-revision 口径 (修订滞后, 保守方向) | ✓ 在位 |

- **单位陷阱汇总** `[策略沿用 5.3]`: buy_back_value 元 / S_VAL_MV 万元 / CFO_TTM 元 → base = value/(mv×1e4); FCFY = cfo/(mv×1e4); percent 为小数
- **symbol 双轨**: 事件长表 .SZ/.SH, 截面 panel 列 .XSHE/.XSHG (MatrixAdapter 出口 ricequant style) → join 前后缀映射 `[策略沿用]`
- **Mask**: 不在因子层做 ST/停牌/上市过滤 — 事件池内评价天然窄域, universe 过滤交由 SPEC.7 backtest 引擎默认项; NaN 即非池
- **backtest 引擎默认过滤所需 matrix** (run_score_backtest 默认 exclude_st/exclude_suspended/min_listing_days/exclude_untradeable 消费, 全部在位):
  `ricequant_cn_cs_st` / `ricequant_cn_eq_stock_quote_1d_suspended` / `ricequant_cn_cs_basicinfo_listed_date` / `ricequant_cn_eq_stock_universe_1d_all_market_member`
- 数据缺口: 无

---

## 6 因子集声明 (8 变体网格, 0.3.0 收敛)

单 factor.py 含 8 个 Factor 类, 主类 `Factor` = BBC_W12_FACT_RAW (基线中的基线, 即策略排序键):

| factor_code | window | basis | enhance |
|---|---|---|---|
| BBC_W12_FACT_RAW (主) | 12 | FACT | RAW |
| BBC_W12_FACT_{DPB,XFCF,XFD} | 12 | FACT | ÷PB / ×FCFY / ×FCFY÷PB |
| BBC_W12_INT_{RAW,DPB,XFCF,XFD} | 12 | INT | 同上 4 档 |

- 0.3.0 收敛记录: W24 (与 W12 无显著差异) 与门槛档 TFC/TFD (压覆盖率致不可用) 经 r2 评价后由用户裁决移除; r1/r2 历史产物保留在 rounds/ 供审计
- **0.4.0 GILD 口径 (r4)**: BBC_W12_GILD_{RAW,DPB} — 聚源 LC_Buyback 权威口径 (WriteOffPublDate 注销公告书发布日锚定 + 结构化 purpose 码排除{5,9} + pct≥0.5%), matrix `gild_cn_eq_stock_buyback_1d_cancel_amount` (1494 计划/1060 公司); ×FCF 系已证伪不扩展
- 共享: 事件判定规则 / min_bb_pct / 单位换算 / 日频; 仅 basis/enhance 两轴不同
- 各类零状态共享 (模块级共享只读数据缓存允许, 与策略 _SHARED 模式同)
- 评价对比维度: 窗口轴 (12 vs 24) / 口径轴 (纯度 vs 时效) / 增强轴 (RAW 基线 vs 三种增强的边际贡献)

---

## 7 Backtest 参数表

### score 阶段 (FactorRunner.run_many)

| 参数 | 当前值 | 来源 |
|---|---|---|
| `start` | 2020-01-01 | 回测起始, 与策略一致 `[策略沿用]` |
| `end` | 2026-06-08 | 回测截止, 数据最新水位 `[策略沿用]` |
| `universe` | all_market | 全A 不传额外过滤; 因子值天然稀疏 (NaN 即非池), 评价仅在非 NaN 域 `[用户决策]` |

### backtest 阶段 (FactorScoreBacktestParams)

| 参数 | 当前值 | 来源 |
|---|---|---|
| `rebalance_period` | 20 | 交易日单位 ≈ 月频调仓/评价窗口, 与 header frequency=M 一致 `[策略沿用]` |
| `n_groups` | 5 | 事件池 100~600 只/截面, 10 组过碎 `[假设]` |
| `winsorize_sigma` | none | 显式 no-op — rank IC 不受单调变换影响, 分组按分位数天然抗极值 `[假设]` |
| `standardize` | none | 显式 no-op — 截面排序类评价无需 zscore `[假设]` |
| `entry_lag` | 1 | T 日收盘因子 → T+1 起持有 (引擎默认, 显式声明) `[假设]` |
| `direction` | 1 | 正向, 因子值越大越好 (见 4.4 代码方向声明) |

- IC 口径: rank IC (spearman), 次月收益, 事件池内截面
- 评价产物: run_score_backtest → ic_series / group_nav / summary (平台标准两段式)

---

## 8 Backtest 预期

| 指标 | 合理区间 | 异常线 |
|---|---|---|
| 月度 rank IC 均值 (事件池内) | 0.01 ~ 0.08 | >0.15 → 查前视 |
| ICIR (月频原始口径) | 0.1 ~ 0.6 | >1.0 → 查前视 |
| ICIR (平台年化口径 = 月频×√12.6, summary.icir 字段) | 0.35 ~ 2.1 | >3.5 → 查前视 (0.1.1 注: 平台 icir 为年化, 原区间按月频写就, 已对照换算) |
| q5-q1 多空年化 | 3% ~ 25% | >40% 或多空夏普>2.5 → 查前视 |
| 截面非 NaN 数 (W12) | 2020 年 ~100 → 2025 年 ~500 (随回购放量) | 长期 <50 → 覆盖率断崖复查 |

**预期排序假设** (供评价对比, 非硬锚点):
1. 增强轴: DPB / XFD ≥ RAW > XFCF≈RAW (策略消融: 估值是 alpha 核心, 现金流贡献小) `[策略证据]`
2. 口径轴: 无先验定论 — FACT 纯度优势 vs INT 时效优势, 本实验首次正面对比
3. 窗口轴: W12 覆盖更好; W24 平滑但稀释近期信号

**中间锚点 (自研替代验证)**:
- 2024-12 月末截面 BBC_W12_FACT_RAW 非 NaN 股票数 ≈ 256 (全A, 与策略漏斗 u4 一致) `[策略证据]`
- 美的 000333 / 格力 000651 在 2025 年截面应为非 NaN (事件池命中) `[策略证据]`

---

## 9 前视偏差清单

- [x] **事件公告日 PIT**: t(e) <= T 日期比较 (FACT 用 write_off_date 注销登记日, INT 用 date 实施完成公告日 — 公告日即可见日); ★禁用快照 notna() 判据 — 字段事后回填, 历史时点未必已发生 `[策略沿用 SPEC.10#2]`
- [x] **截面数据**: PB/MV 用 T 日快照 (ann==biz 无滞后); CFO_TTM 走 PIT state panel (ann<=T), last-revision 修订滞后为保守方向 (漏看非偷看)
- [x] **收益对齐**: 因子 T 日收盘生成, IC/分组用 T+1 起远期收益 — 平台 run_score_backtest 引擎保证, calc 内不触碰收益数据
- [x] **无拟合环节**: 16 变体为预注册网格 (本 SPEC 即预注册), 评价后不回头改判定规则凑 IC; 增强公式无可调权重
- [x] **变体隔离**: 16 类共享只读数据缓存, 无跨类可变状态
- [x] **供应商回填**: 米筐 2019-2023 事件为 2024 年建库批量回填 (rice_create_tm 滞后中位 980 天) — 回测有效 (字段=历史事实), 实盘可得性需单独验证 `[策略沿用]`

---

## 历史经验

| 标签 | 类别 | 注入位置 | 应用 |
|---|---|---|---|
| low_vol_dividend_growth_pit_consumption | 失败经验 | 2 / 9 | 财务 PIT 走平台接口, calc 不手切 ann |
| low_vol_dividend_growth_factor_semantics | 理论经验 | 2 / 4.5 | 口径歧义网格化消融 (本实验设计本身) |
| low_vol_dividend_growth_field_mapping | 失败经验 | 5 | matrix .md 交叉验证 (策略侧已完成, 直接沿用) |
| structural_model_coverage_trap (策略侧) | 失败经验 | 8 | 截面非 NaN 数监控 + 覆盖率断崖异常线 |

> 检索记录: ExperienceStore(pipeline=auto-factor-replicate) phase=spec, 命中 8 条, 注入 3 条 + 跨管线沿用 1 条, 其余弱相关 (ML 类) 排除。策略侧验证证据 (D1/D2 口径、单位陷阱、消融结论) 经 `strategy/panyue/active/persistent_buyback_cancel/` SPEC v0.3.2 + rounds/r3 直接继承。
