---
name: feature
description: 特征数据集与深度学习离线张量包（Features）标准化构建规则定义（全 A 统一构建不区分 pool、命名铁律、PIT 与前处理规范、张量/面板格式与元数据契约）。本 skill 负责「怎么构建特征」的算法与结构规范；云上落盘路径与执行见 auto-aliyun 的 aliyun-data-build。触发词：/auto-data:feature、特征集构建、建 feature、离线特征包、张量包。插件：auto-data
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-data:feature — 特征数据集（Features）标准化构建规则

> **权责边界（双向 wiki-link）**：
> - **本 skill（`auto-data`）**负责：特征数据集/离线张量包的**命名规范、全 A 解耦口径、防泄露与 PIT 规则、数据结构与元数据契约**。
> - **云上落盘位置与写盘执行** → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]（落 `/lakebase/panyue/private/features/`，遵守 PolarFS 新版本路径写盘铁律）。
> - 相关标准化规则：[[agent/skills/data/matrix/SKILL.md|matrix]] · [[agent/skills/data/pool/SKILL.md|pool]] · [[agent/skills/compute/dl-train/SKILL.md|dl-train]]。

---

## 一、核心设计铁律

1. **全 A 统一构建，不区分 Pool**：所有特征集一律按全 A 股票全集构建，**不在特征打包阶段按特定股票池裁剪或命名**；训练与回测消费时再叠加 [[agent/skills/data/pool/SKILL.md|pool]] 的 `<pool_code>.parquet` 掩码，确保跨研究直接复用。
2. **命名严禁带项目名或轮次号**：仅按 `<数据源>_<市场>_<频率>_<特征体系>_v<N>` 语义命名（如 `gild_cn_1d_alpha158_v1`、`rq_cn_30m_ohlcv6_v1`），严禁出现 `factorgcl` / `prism` / `r5` / `r6` 等项目或轮次标识，严禁落进单项目 `cache/`。
3. **禁止跨期泄露**：
   - 截面标准化 / 去极值 / 行业中性化若在特征层预计算，**必须明确记录所用截面域与当日可见性**；涉及训练集拟合参数（如时序 scaler、均值/方差、码本）严禁在离线特征包中用全样本拟合，必须在训练循环内按严格样本内窗口计算。
   - 特征与未来收益率标签（label）严格分离，label 计算只使用复权后 T+1→T+1+H 口径（对齐 P13），严禁把未来信息混入特征张量。

## 二、存储形态与元数据契约

| 形态 | 适用场景 | 结构要点 |
|---|---|---|
| **列式特征面板（Parquet 分区）** | 表格类/树模型/截面因子研究 | 按年或按日分区，统一 `(date, symbol)` 或 `(ann_date, biz_date)` 键，float32/float64 显式声明 |
| **深度学习离线张量包** | PyTorch 全 GPU 训练（P14 `_GpuPack`） | 附 `dates.npy`、`symbols.npy`、`feature_names.json`、连续 `float32` 数组（顺序写盘，禁止 PolarFS 跨步 `memmap`）与 `meta.json` |

每个特征目录必须包含 **`README.md` / `meta.json`**，记录：上游 matrix/数据源版本、特征名列表及公式口径、时间覆盖、有效率与缺失值编码（`NaN` vs `0`）、构建脚本路径与 SHA-256 摘要。

## 三、质量校验与发布衔接

- 落盘后必须检查：特征覆盖率、极端值/全 NaN/全常数列、跨日对齐与日期单调性、复权一致性。
- 保留确定性构建脚本，以便后续按需经 [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]] 将成品与构建脚本打包发布。
