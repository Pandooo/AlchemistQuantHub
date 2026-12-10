<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# Feature 构建脚本区路标 (`data/feature/`)

## 1. 用途
Class-Based 特征集与深度学习离线张量包（Feature）构建脚本目录。由独立可分发的 `agent/skills/data/feature/scripts/`（7 文件，零 `quant_core` 依赖）完成原子写入与零拷贝读取；暂不在 `quant_core` 中增设治理支持。

## 2. 允许写入与命名规范
- 在此目录编写继承零依赖 `BaseFeature` 的构建脚本（`data/feature/<name>.py` 或 `data/feature/<source>/<name>.py`），可用 `cli.py scaffold --storage-mode panel|tensor` 生成、`cli.py run --root <target>` 执行
- 遵循全市场全历史最大化适用原则（Parquet 面板或 `.npy` 离线张量包）；确需收窄须同步填写 `constraints` 与 `narrowed_reason`
- 数据写入用户指定目标目录；阿里云环境下默认落 `/lakebase/<user>/private/features/`

## 3. 禁止事项
- [硬] 严禁存前复权价格派生（`adj_mode='forward'`）或预填 0 掩盖缺失（`missing_policy='zero_fill'`）
- [硬] 禁止无理由按单一股票池预裁剪特征（应消费时由 `FeatureReader(..., pool_mask=...)` 动态叠加）；禁止原地覆盖已有版本目录
- [硬] 禁止在 `agent/skills/data/feature/scripts/` 引入 `quant_core` 依赖或宿主项目历史

## 4. 必用 Skill
- 源无关原子引擎 Skill：`auto-data:feature`（内置 7 文件 `scripts/`）
- 云上落地指引：`auto-aliyun:aliyun-data-build`；训练门禁：`auto-compute:dl-train`

## 5. 校验命令
```bash
.venv/bin/python3 agent/skills/data/feature/scripts/cli.py --help
.venv/bin/pytest tests/test_asset_manifest_and_wind_style.py
```

## 6. 下一路口
经 `FeatureReader.load_panel` / `load_tensor_pack(mmap=True, pool_mask=...)` 动态叠加股票池供训练与回测消费。
