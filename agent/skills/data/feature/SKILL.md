---
name: feature
description: 特征数据集与深度学习离线张量包（Features）标准化构建规则定义（短小命名 3 条硬底线 + _manifest.json 承载完整维度、全市场全历史最大化适用性、Wind 代码与数值契约、两阶段原子落盘、动态交集消费最佳实践）。本 skill 负责「怎么构建特征」的算法与结构规范；云上落盘路径与执行见 auto-aliyun 的 aliyun-data-build。触发词：/auto-data:feature、特征集构建、建 feature、离线特征包、张量包。插件：auto-data
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-data:feature — 特征数据集（Features）标准化构建规则

> **权责边界（双向 wiki-link）**：
> - **本 skill（`auto-data`）**负责：特征数据集/离线张量包的**统一命名规约、最大化适用性原则、跨层对接与数值硬契约、目录内 `_manifest.json` 原子落盘与组合消费最佳实践**。
> - **云上落盘位置与写盘执行** → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]（落 `/lakebase/panyue/private/features/`，遵守 PolarFS 新版本路径写盘铁律）。
> - 相关标准化规则：[[agent/skills/data/matrix/SKILL.md|matrix]] · [[agent/skills/data/pool/SKILL.md|pool]] · [[agent/skills/compute/dl-train/SKILL.md|dl-train]]。

---

## 一、命名原则与 `_manifest.json` 职责分工

目录名定位为**「短而稳的人类可读主键」**（建议 ≤ 64 字符），不再把多源供应商、完整分类和复杂过滤表达式硬塞进文件名；所有完整结构化维度（多源 `sources[]`、`region`、`asset_class`、`variant`、`constraints[]`）统一落盘在目录内同位 **`_manifest.json`** 中，供 `CATALOG.json` 按字段检索。

### 1.1 命名 3 条硬底线（代码自动拦截）

1. **严禁包含项目名或轮次号**：禁止出现 `factorgcl` / `prismvq` / `r5` / `r6` 等，严禁落进单项目 `cache/`；
2. **涉及指数范围一律用 Wind `{code}`**：如 `000300` / `000905` / `000852` / `881001.WI`，严禁 `hs300` / `zz500` / `csi1000` 等非标别名；
3. **字符集安全与精简长度**：无空格或路径分隔符，建议 ≤ 64 字符（超出给软提醒）。

### 1.2 精简命名风格与 `_manifest.json` 维度映射

- **推荐精简格式（按需省略高频缺省段，多源写 `mix`）**：
  - 全 A 全历史通用特征：`gild_alpha158_1d_v1`、`mindata_ohlcv6_30m_v1`、`barra_style_1d_v1`、`mix_trifreq_v1`
  - 特例收窄范围（命名用短标，精确过滤条件写入 `_manifest.json#contract.constraints`）：`gild_alpha158_1d_clean_v1`、`gild_alpha158_1d_000300_v1`、`gild_alpha158_1d_ipo365_v1`
- **完整七段参考模板（可选，用于需极强区分度的跨市场表）**：`{供应商}_{地区}_{一二级资产分类}_{数据指标名}[_{变种}][_{约束}][_{其他注释}]`；对应结构化维度均在 `_manifest.json` 中强制/默认记录：
  - `sources`：`["gild"]`、`["gogoal"]`、`["barra"]`、`["minData"]` 或多源列表 `["gild", "minData", "barra"]`
  - `region`：`cn` / `hk` / `us` / `eu` / `gb`(global) / `ea`(east asia)
  - `asset_class`：`eq_stock` / `eq_index` / `fund` / `fi_cb` / `fi_bond` / `edb`
  - `variant`（可选）：`TTM` / `QOQ` / `YOY`；`constraints`（可选）：收窄条件列表（如 `["ex_st", "ex_suspended", "ipo_days>365"]`）

---

## 二、最大化适用性原则、特例边界与动态交集最佳实践

1. **最大化适用性原则（资产全集 + 时间全历史）**：
   - **资产项默认取全市场全集**：A 股特征一律默认取**全 A**，其他市场一律默认取该市场**全部标的**，不在特征打包阶段按特定股票池预裁剪，确保后续其他研究和协作者可直接复用。
   - **时间范围尽可能覆盖引用源全历史**：默认从上游可用最早日期一直覆盖至最新水位，不因单个回测区间而截断历史。
2. **允许特例收窄落盘的客观边界**：
   - 仅当满足以下任一充分条件时，允许收窄标的域构建独立特征集，且**必须在命名 `{约束}` 段显式体现**并在 `_manifest.json#contract.narrowed_reason` 写明理由：
     1. **截面强依赖**：特征值本身随截面域变化（如在 `000300` 域内做行业市值中性化、域内截面图邻接边权），无法由全 A 特征事后取交集等价得到；
     2. **存储/I/O 量级差异**：全市场高频 3D 张量体量过大（如 > 50 GB）且团队高频复用固定子域。
3. **动态交集消费最佳实践（Feature / Pool / Matrix 解耦）**：
   - **典型示例**：模型回测需要在沪深 300 域内「剔除 ST、剔除停牌、上市天数 > 500 天」：
     1. 从 `features/` 读取全 A 全历史特征集（如 `gild_cn_eq_stock_alpha158_1d_v1`）；
     2. 从 `pools/` 读取对应指数成分池（如 `gild_cn_eq_index_universe_000300`）；
     3. 从 `matrix/` 读取原子状态/基础信息矩阵（ST、停牌、上市天数等各自独立的原子 matrix）；
     4. **在训练/回测代码中经 `quant_core.matrix.load_universe_mask()` 动态取交集**，避免预烘专用裁剪特征包或专用 matrix。

---

## 三、跨层对接与数值语义硬契约

1. **统一 Wind 证券代码风格**：标准三层（`matrix`/`pools`/`features`）物理存储与 `MatrixAdapter` 全局默认出口一律统一为 **Wind 风格**（`000001.SZ`、`600519.SH`、`430047.BJ`，含北交所 `920xxx.BJ`），确保跨层动态交集零转换、不丢票（`rqalpha_bridge` 在引擎边界按需内部翻译，不污染标准层）。
2. **时间戳锚点明确**：分钟/高频特征必须在 `_manifest.json#contract` 中显式声明 `calendar`、`tz`（默认 `Asia/Shanghai`）与 `bar_anchor`（bar 起点 vs 终点，是否含集合竞价），杜绝高低频拼接差一根 bar 造成前视泄露。
3. **复权与缺失值红线**：
   - **严禁存前复权（`adj_mode="forward"`）**：前复权随未来分红不断漂移，共享特征价格派生只允许基于「名义价 + 独立复权因子」或稳定后复权（`adj_mode="backward"`）；
   - **严禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）**：缺失统一保持 `NaN`（或配独立有效掩码），将填补策略留给具体模型训练代码；
   - **防跨期泄露**：涉及训练集拟合参数（时序 scaler、均值/方差、码本）严禁在离线特征包中全样本拟合；特征与未来收益率标签严格分离（label 仅用复权后 T+1→T+1+H 口径，对齐 P13）。

---

## 四、统一 `_manifest.json` 原子落盘与版本演进纪律

规约、运行时状态与血缘不放 PolarDB，统一收敛为数据所在目录内同生共死的唯一机器事实源 **`_manifest.json`**（人读 `README.md` 由其自动渲染，禁止手工双写）：

| 形态 | 适用场景 | 结构要点与落盘入口 |
|---|---|---|
| **列式特征面板（Parquet）** | 表格类/树模型/截面因子研究 | `data.parquet`（footer 同步内嵌 `b"aqh_manifest"`）+ `_manifest.json` + 自动渲染 `README.md` |
| **深度学习离线张量包** | PyTorch 全 GPU 训练（P14 `_GpuPack`） | `dates.npy`、`symbols.npy`（Wind 风格）、`feature_names.json`、顺序连续 `float32` `.npy`（禁 PolarFS 跨步 `memmap`）+ `_manifest.json` + `README.md` |

- **统一写入入口（自动校验 + 两阶段原子落盘）**：统一调用 `quant_core.matrix.save_feature(...)`：
  1. 写前自动校验 3 条命名硬底线、禁前复权、禁填 0、收窄理由，并将多源 `sources` / `region` / `asset_class` / `variant` / `constraints` 写入 `_manifest.json`；
  2. 自动归一化 `symbols` 为 Wind 风格并统计 `date_min`/`date_max`/`n_dates`/`n_symbols`/`null_rate`/`git_commit`；
  3. 先写隐藏临时目录 `.tmp_<name>_<pid>/`，校验通过且落盘 `_manifest.json` + `README.md` 后原子 `os.rename` 到目标目录（默认 `allow_overwrite=False`，**严禁原地覆盖旧目录 inode**）。
- **版本演进纪律（防炸共享作业）**：
  - **纯时间追加（历史值一字不变）**：按日期分区 append-only 追加后，经 `append_watermark()` 原子推进 `_manifest.json` 水位；
  - **任何公式/口径/bug 修正（历史值变化）**：强制升版本号建新路径（如 `_v1` → `_v2` 或 `_v20261210`），旧版在 `_manifest.json` 标 `status="deprecated"` + `replaced_by` 并保留冷静期（14–30 天）再清理。
- **最小共享元数据与扫盘投影**：`_manifest.json` 必须完整记录 `owner`、`status`（`experimental`/`stable`/`deprecated`）、`build_script`、`git_commit`、`upstream` 与 `known_limitations`；构建完成后跑 `rebuild_asset_catalog()` 刷新轻量 `CATALOG.json`/`CATALOG.md`（纯派生视图，随时可重建）。

---

## 五、质量校验与发布衔接

- 落盘后必须检查：特征覆盖率、极端值/全 NaN/全常数列、跨日对齐与日期单调性、复权一致性。
- 保留确定性构建脚本与目录内 `_manifest.json`，后续按需经 [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]] 将成品、`_manifest.json` 与构建脚本一并打包发布。
