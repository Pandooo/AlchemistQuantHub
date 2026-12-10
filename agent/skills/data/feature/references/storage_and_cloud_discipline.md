# Feature 存储路径、云上 Lakebase 与版本演进纪律

> 本参考文档随 `feature` skill 一并分发，不依赖任何外部项目文档。

---

## 1. 目标路径约定（本地 vs 阿里云 Lakebase）

- **本地研究环境**：由用户在 CLI `--root` 或 Python API `root=` 指定（如 `./data_store/features`），也可通过环境变量 `FEATURE_ROOT` 设置默认根目录。
- **阿里云 Lakebase 环境**：
  - **个人可写特征目录**：`/lakebase/<user>/private/features/`
  - **公共只读特征目录**：`/lakebase/public/features/`（多根读取时可按 `["/lakebase/public/features", "/lakebase/<user>/private/features"]` 公共优先）
  - **严禁写入**：`/lakebase/public/`、单研究项目的私有 `cache/` 目录，以及已废弃的 `/lakebase/<user>/private/raw/`。
- **Class-Based 脚本归口**：可复现构建脚本统一放在当前工作区的 `data/feature/<name>.py`，执行 `cli.py run data/feature/<name>.py --root <target_root>` 落盘。

---

## 2. 命名 3 条硬底线与 `_manifest.json` 维度分工

表名保持简短可读（建议 ≤ 64 字符），多源与收窄细节结构化写入 `_manifest.json`：

1. **字符安全**：非空，禁止空白与路径分隔符；
2. **禁止研究轮次号**（如 `r1`、`r5`）及私有任务标识（可通过 `forbidden_tokens` 扩展）；
3. **涉及常见指数一律用 Wind `{code}`**（如 `000300`、`000905`，禁 `hs300`、`zz500`）。

- **推荐精简命名示例**：
  - 全市场通用特征：`vendor_alpha158_1d_v1`、`mindata_ohlcv6_30m_v1`、`mix_trifreq_v1`
  - 特例收窄范围（须附 `narrowed_reason`）：`vendor_alpha158_1d_000300_v1`、`vendor_alpha158_1d_clean_v1`
- 运行 `cli.py catalog-scan --root <root>` 可只读扫盘所有 `_manifest.json` 随时重建 `CATALOG.json` 与 `CATALOG.md`。

---

## 3. 共享存储 / PolarFS 写盘与版本演进纪律

1. **两阶段原子落盘**：先写隐藏临时目录 `.tmp_<name>_<pid>/`，校验数值红线与统计信息并写完 `_manifest.json` 与 `README.md` 后，原子 `os.rename` 到目标目录；默认 `allow_overwrite=False`。
2. **严禁原地覆盖旧版本目录（防 GPU Pod `stale dentry`）**：
   - GPU 训练作业或并发评估进程可能持有旧目录 inode 缓存；原地覆写会导致训练中途 `FileNotFoundError`。
   - **纯时间追加**（历史值一字不变）：追加新日期分区后用 `append_watermark()` 原子推进 `_manifest.json` 水位；
   - **任何公式/口径/bug 修正**（历史值变化）：强制升版本号建新路径（如 `_v1` → `_v2` 或 `_v20261210`），旧版在 `_manifest.json` 标 `status="deprecated"` + `replaced_by` 保留冷静期（14–30 天）后再清理。
3. **严禁跨步随机写大 `memmap`**：先在主机内存组装连续数组，再一次性顺序写入 `.npy`。
