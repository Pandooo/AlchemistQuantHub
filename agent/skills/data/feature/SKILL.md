---
name: feature
description: 源无关、独立自包含、可跨项目/跨人分发的标准特征集与深度学习离线张量包（Feature）原子构建与读取 Skill。内置 7 个纯原子脚本（scripts/，零外部项目依赖、零跨 skill 依赖、包内全相对导入），支持 Parquet 特征面板（宽表/MultiIndex）与 DL 离线 .npy 张量包（含 build_tensor_pack_from_frames 与 mmap 零拷贝读取），脚本沉淀在 data/feature/，数据原子写入用户指定目标目录（阿里云环境落 /lakebase/<user>/private/features/），并提供 FeatureReader 支持消费时动态叠加 pool_mask。触发词：/auto-data:feature、特征集构建、建 feature、离线特征包、张量包。插件：auto-data
argument-hint: [操作: ingest | run | scaffold | list | inspect | get | validate-name | catalog-scan | delete]
allowed-tools: [Read, Glob, Grep, Bash, Edit, AskUserQuestion]
phase: forward
produces:
  - "data/feature/<name>.py (可选 Class-Based 构建脚本)"
  - "<target_feature_root>/<name>/ (data.parquet 或 *.npy 张量包 + _manifest.json + README.md)"
---

# Feature — 源无关、独立自包含的标准特征集 / 离线张量包 Skill

> **核心边界（独立、自包含、零外部框架依赖）**：
> - **唯一职责**：把任意来源计算出的特征面板（Parquet）或深度学习离线张量包（`.npy` 字典 / `(T, N, F)`），按「全市场全历史最大化适用性 + 数值红线」两阶段原子写入用户指定目标目录，并提供 `FeatureReader`（含零拷贝 `mmap` 与动态叠加 `pool_mask` 读取能力）。
> - **零外部依赖、不含宿主治理**：全部代码内置于本 skill 同级 `scripts/`（7 个纯 `.py` 文件，100% 相对导入，不依赖外部 `<project>` 平台代码也不强依赖其他 skill），完整张量契约与写盘纪律随包置于 [[feature/references/dl_tensor_pack_contract.md|dl_tensor_pack_contract]] 与 [[feature/references/storage_and_cloud_discipline.md|storage_and_cloud_discipline]]。拷贝整个 `feature/` 目录给同事即可独立开箱即用，治理交由用户自行维护。
> - **工作约定（共享给同事可直接照用）**：
>   - **Class-Based 脚本存放位置**：`data/feature/<name>.py`（继承零依赖 `BaseFeature`，可用 `cli.py scaffold --storage-mode panel|tensor` 生成、`cli.py run` 运行）；
>   - **数据写入目标位置**：由用户通过 `--root` 指定任意目录；**若在阿里云 Lakebase 环境下，默认落盘 `/lakebase/<user>/private/features/`**；
>   - **读取方法**：`FeatureReader(root).load_panel(name, pool_mask=...)` / `load_tensor_pack(name, mmap=True, pool_mask=...)` / `load(name)`。

---

## 一、内置 7 文件引擎结构 (`scripts/`)

| 文件 | 职责 |
|---|---|
| `symbols.py` | Wind 证券代码归一化（`.SH/.SZ/.BJ`，含北交所 `920xxx.BJ`）与出口风格翻译 |
| `manifest.py` | 3 条命名硬底线 + 特征硬规约（禁 `forward`、禁 `zero_fill`、收窄必写 `narrowed_reason`）、`_manifest.json`、自动 `README.md`、Parquet Footer `b"matrix_manifest"` 与目录扫盘 |
| `builder.py` | 双形态原子落盘 `save_feature` / `ingest_feature`（Parquet 面板 & `.npy` 离线张量包）、`build_tensor_pack_from_frames`（多特征宽表一键堆叠 `(T, N, F)`）、零依赖 `BaseFeature` / `run_feature_script` / `scaffold_feature_script` |
| `reader.py` | 单根/多根 `FeatureReader`（`load_panel` / `load_tensor_pack(mmap=True)` / `load`），原生支持消费时动态叠加 `pool_mask` |
| `cli.py` | 自举独立 CLI（`ingest` / `run` / `scaffold` / `list` / `inspect` / `get` / `validate-name` / `catalog-scan` / `delete`） |
| `__init__.py` / `__main__.py` | 统一公开 API 导出与 `python -m` 入口 |

---

## 二、开箱即用指南

设 `<SKILL_DIR>` 为本 `SKILL.md` 所在目录，`<TARGET_ROOT>` 为目标特征目录（本地如 `./data_store/features`，阿里云如 `/lakebase/<user>/private/features`）。

### 2.1 Class-Based 脚本工作流（脚本沉淀到 `data/feature/`）

```bash
# 1) 在 data/feature/ 生成 Class-Based 构建脚本模板（支持 panel 面板 或 tensor 离线张量包）
python3 <SKILL_DIR>/scripts/cli.py scaffold --name vendor_alpha158_1d_v1 --output-dir data/feature --storage-mode tensor

# 2) 编辑 data/feature/vendor_alpha158_1d_v1.py 实现 build() 后执行落盘至目标目录
python3 <SKILL_DIR>/scripts/cli.py run data/feature/vendor_alpha158_1d_v1.py --root <TARGET_ROOT>
```

### 2.2 常用 CLI 命令（含本地文件/.npz 直转与动态叠加 Pool 预览）

| 场景 | 命令示例 |
|---|---|
| **表格文件或 `.npz` 张量归档一键落盘** | `python3 <SKILL_DIR>/scripts/cli.py ingest -i alpha158.parquet -n vendor_alpha158_1d_v1 -r <TARGET_ROOT> --sources vendor --adj-mode backward` |
| **列举 / 查看特征元数据、张量形状与缺失率** | `python3 <SKILL_DIR>/scripts/cli.py list -r <TARGET_ROOT>` · `inspect -n vendor_alpha158_1d_v1 -r <TARGET_ROOT> --json` |
| **读取特征并动态叠加股票池掩码** | `python3 <SKILL_DIR>/scripts/cli.py get -n vendor_alpha158_1d_v1 -r <TARGET_ROOT> --start 2024-01-01 --pool-mask <POOL_ROOT>/vendor_000300 --json` |
| **命名校验 / 扫盘目录索引** | `python3 <SKILL_DIR>/scripts/cli.py validate-name mix_trifreq_v1 --json` · `catalog-scan -r <TARGET_ROOT> --json` |

### 2.3 Python 写入与读取 API（支持面板 & 离线张量包双形态）

```python
import sys
sys.path.insert(0, "<SKILL_DIR>")  # 同事脱离宿主仓库独立使用时加此行
from scripts import (
    BaseFeature,
    FeatureReader,
    build_tensor_pack_from_frames,
    save_feature,
)

# 写入方式 A：多张全市场 date × symbol 特征表一键打包为 (T, N, F) 连续 float32 离线张量包
pack_build = build_tensor_pack_from_frames({"ret_1d": ret_df, "vol_20d": vol_df}, dtype="float32")
save_feature(
    pack_build,
    name="vendor_alpha_1d_v1",
    root="<TARGET_ROOT>",          # 阿里云环境填 "/lakebase/<user>/private/features"
    sources=["vendor"],
    description="全 A 全历史量价特征张量包",
)

# 写入方式 B：Parquet 特征面板（支持宽表 date×symbol 或 MultiIndex(date, symbol)×features）
save_feature(panel_df, name="vendor_panel_1d_v1", root="<TARGET_ROOT>", sources=["vendor"])

# 读取：按全市场一次构建，训练/回测消费时按需零拷贝加载并动态叠加任意股票池掩码
reader = FeatureReader(["/lakebase/public/features", "<TARGET_ROOT>"], code_style="wind")
pack = reader.load_tensor_pack(
    "vendor_alpha_1d_v1",
    mmap=True,
    start="2022-01-01",
    pool_mask="<POOL_ROOT>/vendor_000300",  # 自动对齐生成 (T, N) bool ndarray: pack.pool_mask
)
X = pack.arrays["X"]       # shape (T, N, F), float32
mask = pack.pool_mask      # shape (T, N), bool，与 (pack.dates, pack.symbols) 逐格对齐
```

> *配套标准数据技能：矩阵见 [[matrix/SKILL.md|matrix]]，股票池见 [[pool/SKILL.md|pool]]；深度学习训练门禁见 [[dl-train/SKILL.md|dl-train]]；云上落地规范见 [[aliyun-data-build/SKILL.md|aliyun-data-build]]。详细规范见随包参考文档：[[feature/references/dl_tensor_pack_contract.md|dl_tensor_pack_contract]] · [[feature/references/storage_and_cloud_discipline.md|storage_and_cloud_discipline]]。*

---

## 三、Feature 专属核心规范

1. **最大化适用性原则（默认全市场 + 全历史）**：
   - 资产项默认取全市场全集（如全 A），时间尽可能覆盖上游全历史，不在打包阶段按单一股票池预裁剪；消费时由 `FeatureReader(..., pool_mask=...)` 动态叠加。
   - **允许收窄落盘的唯一客观边界**：截面强依赖（如域内中性化/截面图边权）或体量极大（如高频 3D 张量），此时必须在命名中加短标并**强制同时填写 `constraints` 与 `narrowed_reason`**（引擎硬门拦截未写理由的收窄）。
2. **短小命名（3 条硬底线）+ `_manifest.json`**：
   - 字符安全、禁研究轮次号（`r1`/`r5`）、涉及指数一律采用 Wind `{code}`（如 `000300`，禁 `hs300`/`zz500`）；多源可简写 `mix_*`，完整源清单写入 `_manifest.json#identity.sources`。
3. **数值语义与防泄露红线（`FeatureContract.validate()` 硬拦截）**：
   - **禁存前复权（`adj_mode="forward"`）**：价格派生须基于稳定后复权（`backward`）或名义价+复权因子；
   - **禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）**：缺失统一保留 `NaN`（或独立掩码），填补策略留给训练代码；
   - **防跨期泄露**：严禁在离线特征包中用全样本拟合 scaler/码本；高频特征须声明 `calendar` / `tz` / `bar_anchor`。
4. **双存储形态与两阶段原子落盘**：
   - **列式特征面板**：`data.parquet`（Footer 同步写 `b"matrix_manifest"`）+ `_manifest.json` + `README.md`；
   - **深度学习离线张量包**：顺序连续 `float32` `.npy`（禁止共享盘跨步 `memmap` 写）+ `dates.npy` + Wind `symbols.npy` + `feature_names.json` + `_manifest.json` + `README.md`；
   - 默认 `allow_overwrite=False`，任何口径/公式修改必须升版本号写新目录（如 `_v1` → `_v2`），防止并发读取或 GPU Pod 缓存失效。

---

## 四、禁止项

- 禁止在 `scripts/` 内引入任何宿主 `<project>` 框架依赖、硬编码数据源或项目历史清单。
- 禁止无 `narrowed_reason` 擅自按单一股票池预裁剪特征集；禁止存前复权、禁止预填 0 掩盖缺失。
- 禁止原地覆盖已有特征版本目录，或绕过 `save_feature` / `BaseFeature` 裸写无 `_manifest.json` 的特征目录。
