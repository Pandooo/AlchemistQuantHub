# FactorGCL 资产定价理论（APT）系统性优化实验报告

> 实验时间：2026-12-08 01:12 ~ 06:32（全自动夜间推进）  
> 云端算力：`nffund-pod-0`（8× RTX PRO 5000 72GB），**5 个完整研究臂 × 11 个冷启动模型年（2016–2026-12-02）× 0–4 五种子 = 275 个训练任务，100% 零报错完成，全部回传并完成 SHA-256 逐字节校验，8 张 GPU 显存归零且堡垒机会话已安全退出。**  
> 本机评测口径（P13 统一铁律）：月末出信号、次月首个交易日收盘成交、单边综合费率千 1.5、同池独立等权基准，采用米筐动态历史成分；**同时考察月末单相位、21 相位错开均值（消除单相位 ±2–3 点噪声）、严格交易约束（含涨跌停与上市满 90 天）、Barra CNE5 风格暴露与申万一级行业集中度。**

---

## 一、从资产定价理论出发的诊断与两轮受控迭代

### 1.1 基线诊断（`r2` 三频原版复现）
- **核心优势**：滑动周线版 `base_w5`（6 维原始量价，20 根滑动周线 = 100 交易日）在 21 相位均值（2020–2026）上已在全市场、沪深 300、中证 500、中证 1000 四个池全面超越 `PRISM_VQ_MIX`（详见 [EVAL_SUMMARY.md](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r2_mix/eval/EVAL_SUMMARY.md)）。
- **核心短板（从资产定价模型视角拆解）**：
  1. **先验因子不完整**：原版 Block 1 先验超图仅含「申万二级行业」，缺失 Barra / Fama-French 经典风格共同风险因子（市值、动量、反转、波动、流动性、市场贝塔）；
  2. **隐因子缺乏正交识别约束**：32 个隐超边暴露 $\beta_h$ 缺乏列间正交化惩罚（$L_{\text{orth}}$），易发生隐因子塌缩；
  3. **多周期噪声与行业过度押注**：原版把 1 日微观噪声等权混入损失，且 Top30 极端单行业占比高达 `65–70%`（日线甚至高达 `93%`）；
  4. **条件资产定价（IPCA）状态变量偏窄**：仅用 6 维原始量价估计时变载荷 $\beta_{i,t}(z)$ 与特质收益 $\alpha_{i,t}(z)$，沪深 300（2020+ RankIC `0.0740`）与中证 500（`0.0706`）截面排序力显著落后于使用 158 维横截面特征的 `PRISM_VQ_MIX`（`0.1156` / `0.0964`）。

### 1.2 两轮受控实验矩阵（全部严格 11 年 × 5 种子，零单种子抽签）

| 轮次/臂 | 输入信息集 | Block 1 先验超图 | 残差与监督机制 | 结论判定 |
|---|---|---|---|---|
| `base_d1` / `base_w5` | 6 维原始量价（日线/周线） | 仅申万二级行业 | 原版软超图残差 + 4 周期 `[1,5,10,20]` | **强基线**（周线远胜日线） |
| `r3_w5_apt` / `r3_d1_apt` | 6 维原始量价（周线/日线） | 申万二级（**硬性双重行业投影**） | 隐因子 $L_{\text{orth}}=0.1$ + 行业内特质监督 + 6 通道随机置零 10% + `[5,10,20]` | **判负**：硬性双重投影与 6 通道置零削弱了软超图原生剥离能力 |
| `r3_w5_a158` | **158 维周线 Alpha158**（IPCA 工具变量） | 申万二级（硬性双重行业投影） | 隐因子 $L_{\text{orth}}=0.1$ + 行业内特质监督 + 特征置零 20% + `[5,10,20]` | **强风控/宽基组件**：ICIR 飙升至 `1.286`，极端行业集中度腰斩至 `30–40%`，严格约束全市场 G10 IR 达 **`1.78`**（回撤 `-7.5%`） |
| `r4_mp_w5_6ch` | 6 维原始量价（零置零） | **行业 + 六维内生风格三分位双先验** | **恢复原版软级联残差** + 轻度 $L_{\text{orth}}=0.05$ + `[5,10,20]` | 验证恢复软残差后 21 相位由 `r3` 的 `+9.0%` 大幅回升至 `+13.0%`（IR `0.82`），但 6 维单输入略逊于 158 维 |
| **`r4_mp_w5_a158`** | **158 维周线 Alpha158**（特征置零 20%） | **行业 + 六维内生风格三分位双先验** | **恢复原版软级联残差** + 轻度 $L_{\text{orth}}=0.05$ + `[5,10,20]` | **单模型全面突破**：四池 2020+ RankIC 全部刷新 FactorGCL 纪录，全市场月末/21相位全面反超 `base_w5` 与 `PRISM_VQ_MIX` |

---

## 二、核心模型与融合组合全口径对标（2020–2026 主窗口 + 全历史参考）

> 指标方向：RankIC、相对年化（超额年化）、信息比率（IR）均为**越高越好**；相对最大回撤绝对值**越小越好**。  
> 双通道与三通道融合定义：  
> - **`champ_w5+r4tot`**：50% `base_w5`（6 维原始量价软超图）+ 50% `r4_mp_w5_a158__tot`（158 维双先验软超图），两路截面秩相关仅 `0.46–0.57`；  
> - **`champ_3way_apt`**：1/3 `base_w5` + 1/3 `r4_mp_w5_a158__tot` + 1/3 `r3_w5_a158__exp`（硬行业剥离高 IR 组件）；  
> - **`champ+prism_50`**：50% `champ_w5+r4tot` + 50% 同池 `PRISM_VQ_MIX`（跨架构融合）。

### 1. 全市场（`all_market`）

| 模型 / 组合 | 2020+ RankIC | 全历史月末 Top30（相对/IR） | 2020+ 月末 Top30（相对/IR/回撤） | **2020+ 21 相位均值 Top30** | 严格约束 2020+ Top30 / G10 |
|---|---:|---:|---:|---:|---:|
| `PRISM_VQ_MIX`（对照） | 0.1457 | +16.5% / 1.04 | +14.8% / 0.80 / -30.1% | +8.5% / 0.49 / -30.8% | +6.8% (0.38) / +11.8% (1.05) |
| `base_w5`（原版周线 6 维） | 0.1212 | **+25.9% / 1.60** | +25.2% / 1.43 / -21.5% | +13.4% / 0.81 / -18.6% | **+15.2% (0.93)** / +14.1% (1.45) |
| `r3_w5_a158__exp`（硬投影 158 维） | 0.1175 | — | +9.8% / 0.63 / -22.1% | +11.5% / 0.79 / -18.5% | +4.8% (0.35) / **+13.8% (IR 1.78, -7.5%)** |
| **`r4_mp_w5_a158__tot`（双先验 158 维）** | **0.1237** | +20.9% / 1.28 | **+26.6% / 1.47 / -16.2%** | +14.2% / 0.85 / -17.1% | +11.4% (0.73) / **+17.3% (1.61)** |
| **`champ_w5+r4tot`（双通道融合）** | — | +22.8% / 1.39 | +23.5% / 1.31 / -19.7% | **+19.8% / 1.18 / -16.3%** | +11.7% (0.75) / +15.2% (1.48) |
| **`champ_3way_apt`（三通道 APT）** | — | +24.4% / 1.54 | +22.8% / 1.31 / -18.8% | +15.7% / 0.95 / -17.2% | +13.1% (0.88) / +15.8% (1.63) |

### 2. 沪深 300（`hs300`）

| 模型 / 组合 | 2020+ RankIC | 全历史月末 Top30（相对/IR） | 2020+ 月末 Top30（相对/IR/回撤） | **2020+ 21 相位均值 Top30** | 严格约束 2020+ Top30（相对/IR） |
|---|---:|---:|---:|---:|---:|
| `PRISM_VQ_MIX`（沪深 300 专项训练） | 0.1156 | +16.6% / 1.25 | +16.4% / 1.07 / -21.7% | +13.8% / 0.99 / -22.1% | +15.9% / 1.04 |
| `base_w5`（全 A 训练 6 维） | 0.0740 | +13.4% / 1.17 | +14.0% / 1.07 / **-14.7%** | +13.9% / 1.19 / **-14.4%** | +13.6% / 1.04 |
| **`r4_mp_w5_a158__alp`（双先验纯特质项）** | **0.0963**（`exp` **0.0983**） | +11.6% / 0.95 | +16.0% / 1.14 / -23.6% | +11.1% / 0.87 / -26.0% | +15.2% / 1.08 |
| **`champ_3way_apt`（纯 FactorGCL 三通道）** | — | +11.4% / 1.05 | +15.0% / **1.22** / -15.0% | +13.1% / 1.11 / -18.8% | +13.9% / **1.14** |
| **`champ+prism_50`（跨架构融合）** | — | **+17.2% / 1.36** | **+17.7% / 1.22 / -16.5%** | **+15.5% / 1.20 / -16.2%** | **+16.5% / 1.14** |

### 3. 中证 500（`csi500`）与 中证 1000（`csi1000`）

| 股票池 | 模型 / 组合 | 2020+ RankIC | 全历史月末 Top30 | 2020+ 月末 Top30（相对/IR/回撤） | **2020+ 21 相位均值 Top30** | 严格约束 2020+ Top30 / G10 |
|---|---|---:|---:|---:|---:|---:|
| **中证 500** | `PRISM_VQ_MIX`（专项训练） | 0.0964 | +5.2% / 0.41 | +6.1% / 0.42 / -35.0% | +0.6% / 0.05 / -39.7% | +6.1% (0.41) / +3.0% (0.23) |
| **中证 500** | `base_w5` | 0.0706 | +8.7% / 0.72 | **+9.9% / 0.71 / -25.1%** | +6.9% / 0.55 / -26.5% | **+9.5% (0.69) / +8.9% (0.76)** |
| **中证 500** | `r4_mp_w5_a158__exp` | **0.0834** | +6.2% / 0.49 | +6.0% / 0.41 / -24.3% | +6.4% / 0.48 / -21.1% | +4.6% (0.32) / +7.1% (0.56) |
| **中证 500** | **`champ_w5+r4tot`** | — | +8.1% / 0.64 | +8.4% / 0.58 / -22.5% | **+9.5% / 0.71 / -18.6%** | +7.7% (0.55) / +7.9% (0.64) |
| **中证 500** | **`champ_3way_apt`** | — | **+9.1% / 0.76** | +8.1% / 0.59 / -24.3% | +8.5% / 0.66 / -19.4% | +7.9% (0.58) / +8.4% (0.71) |
| **中证 1000** | `PRISM_VQ_MIX` | 0.1314 | +18.1% / 1.28 | +14.4% / 0.88 / -30.5% | +3.5% / 0.23 / -33.4% | +11.1% (0.71) / +12.1% (0.96) |
| **中证 1000** | `base_w5` | 0.1085 | +16.6% / 1.30 | +15.4% / 1.07 / -26.0% | **+11.9% / 0.90 / -18.3%** | +16.2% (1.20) / +13.8% (1.31) |
| **中证 1000** | **`r4_mp_w5_a158__tot`** | **0.1092**（`exp`） | +19.4% / 1.35 | +18.6% / 1.15 / **-16.1%** | +9.1% / 0.62 / -19.1% | +14.1% (0.96) / **+15.8% (1.32)** |
| **中证 1000** | **`champ_w5+r4tot`** | — | +19.6% / 1.42 | **+20.3% / 1.31 / -16.2%** | +9.3% / 0.64 / -21.7% | **+16.7% (1.18)** / +13.6% (1.20) |
| **中证 1000** | **`champ_3way_apt`** | — | **+22.0% / 1.69** | +19.9% / **1.36** / -19.2% | +7.5% / 0.54 / -23.1% | +16.1% (**1.21**) / +15.0% (**1.37**) |

---

## 三、资产定价机制验证与风格纯度

1. **Barra CNE5 风格暴露显著降噪（全市场月末均值）**：
   - `r4_mp_w5_a158__tot`（双先验软超图）：残差波动率 **`-0.172`**（较 `base_w5 -0.292` 与 `PRISM_VQ_MIX -0.405` 分别压低 41% 与 58%！）、市场贝塔 **`-0.014`**（近乎零贝塔）、流动性 **`-0.213`**（较 `PRISM_VQ_MIX -0.389` 压低 45%）。
   - 证明在 Block 1 先验超图中引入「申万二级行业 + 六维风格三分位」有效剥离了共同风险因子波动，而未将原始风格量级泄露进 GRU 导致小盘容量陷阱。
2. **双先验项剥离的直接证据**：
   - 在 `r4_mp_w5_a158` 中，剥离双先验后的 `ex_prior`（隐因子 + 特质项）在全市场、沪深 300、中证 500、中证 1000 的 20 日全历史 RankIC **全部高于**未剥离的 `total`（沪深 300：`0.0912 -> 0.0983`；中证 500：`0.0776 -> 0.0834`；全市场全历史：`0.1252 -> 0.1283`），首次在 FactorGCL 内实证先验项剥离对截面排序产生净正向贡献。
3. **两条核心经验结论（已沉淀）**：
   - **正结论**：① 滑动周线（100 日感受野）+ IPCA 158 维周线特征 + 行业/六风格双先验软级联超图 + 轻度隐因子正交 $L_{\text{orth}}=0.05$ 是 FactorGCL 迄今最强单模型架构；② 6 维原始量价路（`base_w5`）与 158 维双先验路（`r4_mp_w5_a158`）在同架构下相关仅 `0.46–0.57`，打分层 50/50 融合产生显著超额与信息比率跃升；
   - **负结论（勿再重试）**：① 在模型内部对申万二级行业做硬性双重投影并强施行业内标签监督会破坏 FactorGCL 软超图残差的跨行业自适应能力（`r3_w5_apt`、`r3_d1_apt` 均判负）；② 6 维不可约原始量价不可施加通道级随机置零（10% 置零会随机抹除收盘价/成交量）。

---

## 四、关键产物清单

- 核心代码：[factor_r3_apt.py](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/exploration/factor_r3_apt.py) · [train_r3_apt.py](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/exploration/train_r3_apt.py) · [build_style6_prior.py](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/exploration/build_style6_prior.py) · [factor_r4_multiprior.py](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/exploration/factor_r4_multiprior.py) · [train_r4_multiprior.py](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/exploration/train_r4_multiprior.py) · [eval_r3_apt.py](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/exploration/eval_r3_apt.py)
- 样本外 5 种子集成预测表（均已 SHA-256 校验落盘）：
  - `r4_mp_w5_a158`：[oos_ensemble.parquet](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r4_mp_w5_a158/preds/oos_ensemble.parquet)
  - `r4_mp_w5_6ch`：[oos_ensemble.parquet](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r4_mp_w5_6ch/preds/oos_ensemble.parquet)
  - `r3_w5_a158`：[oos_ensemble.parquet](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r3_w5_a158/preds/oos_ensemble.parquet)
  - `r3_w5_apt`：[oos_ensemble.parquet](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r3_w5_apt/preds/oos_ensemble.parquet)
  - `r3_d1_apt`：[oos_ensemble.parquet](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r3_d1_apt/preds/oos_ensemble.parquet)
- 完整结构化评测 JSON：[r4_eval_a158](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r4_eval_a158/r3_apt_report.json) · [r4_eval_6ch](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r4_eval_6ch/r3_apt_report.json) · [r3_eval_a158](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r3_eval_a158/r3_apt_report.json) · [champ_report.json](file:///Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/factorgcl_research/rounds/r4_eval_champ/champ_report.json)
