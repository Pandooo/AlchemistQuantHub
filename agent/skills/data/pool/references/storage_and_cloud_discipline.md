# Pool 存储路径、云上 Lakebase 与版本演进纪律

> 本参考文档随 `pool` skill 一并分发，不依赖任何外部项目文档。

---

## 1. 目标路径约定（本地 vs 阿里云 Lakebase）

- **本地研究环境**：由用户在 CLI `--root` 或 Python API `root=` 指定（如 `./data_store/pools`），也可通过环境变量 `POOL_ROOT` 设置默认根目录。
- **阿里云 Lakebase 环境**：
  - **个人可写股票池目录**：`/lakebase/<user>/private/pools/`
  - **公共只读股票池目录**：`/lakebase/public/pools/`（若存在公共发布清单 `/lakebase/public/DATA_RELEASE.json`，优先锁定对应版本路径）
  - **严禁写入**：`/lakebase/public/` 与已废弃的 `/lakebase/<user>/private/raw/`。
- **Class-Based 脚本归口**：可复现构建脚本统一放在当前工作区的 `data/pool/<name>.py`，执行 `cli.py run data/pool/<name>.py --root <target_root>` 落盘。

---

## 2. 物理形态与同位 `_manifest.json`

- **默认目录形态**：`<root>/<name>/` 内含 `data.parquet`（Footer 同步写入 `b"matrix_manifest"`）+ `_manifest.json` + 自动渲染的 `README.md`。
- **兼容单文件形态**（`single_file=True`，如全 A `ALL.parquet`）：`<root>/<name>.parquet`（Footer 内嵌 `b"matrix_manifest"`）+ 边车 `<name>.manifest.json` + `<name>.md`。
- 运行 `cli.py catalog-scan --root <root>` 可只读扫盘所有 `_manifest.json`，随时重建轻量 `CATALOG.json` 与 `CATALOG.md`。

---

## 3. 共享存储 / PolarFS 写盘与版本演进纪律

1. **两阶段原子写入**：先写隐藏临时目录 `.tmp_<name>_<pid>/`，统计每日成分覆盖度并落盘 `_manifest.json` 与 `README.md` 后，原子 `os.rename` 到目标目录，失败不留半成品。
2. **默认禁止原地覆盖（防 `stale dentry`）**：
   - 在共享文件系统（PolarFS / NFS）下，原地删除/替换既有目录会导致正在读取该池的训练或回测作业触发 `FileNotFoundError`。
   - **纯时间追加**（历史成分一字不变）：追加新交易日后用 `append_watermark()` 原子推进水位；
   - **任何过滤口径或历史成分修正**：升版本号写新路径（如 `vendor_000300_v2`），旧版在 `_manifest.json` 标 `status="deprecated"` + `replaced_by` 保留冷静期（14–30 天）后再清理。
