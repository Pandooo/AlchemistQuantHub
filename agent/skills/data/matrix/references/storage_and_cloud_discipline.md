# Matrix 存储路径、云上 Lakebase 与增量更新纪律

> 本参考文档随 `matrix` skill 一并分发，不依赖任何外部项目文档。

---

## 1. 目标路径约定（本地 vs 阿里云 Lakebase）

- **本地研究环境**：由用户在 CLI `--root` 或 Python API `root=` 显式指定（如 `./data_store/matrix`），也可通过环境变量 `MATRIX_ROOT` 设置默认根目录。
- **阿里云 Lakebase 环境**：
  - **个人可写标准矩阵目录**：`/lakebase/<user>/private/matrix/`
  - **公共只读矩阵目录**：`/lakebase/public/matrix/`（正式消费前建议先读 `/lakebase/public/DATA_RELEASE.json`，锁定具体 `/lakebase/public/releases/<ver>/matrix/`，避免运行中混读软链切换）
  - **严禁写入**：`/lakebase/public/` 与已废弃的 `/lakebase/<user>/private/raw/`。
- **Class-Based 脚本归口**：可复现构建脚本统一保存在当前工作区的 `data/matrix/<name>.py`，数据写入 `--root` 目标目录，代码与数据分离。

---

## 2. 共享文件系统 / PolarFS 写盘纪律

1. **禁止原地覆盖（防 `stale dentry`）**：
   - 分布式共享存储（如 PolarFS / NFS）下，其他计算节点或 GPU Pod 可能缓存旧目录 inode；原地删除并重建同名目录会触发 `FileNotFoundError`。
   - 本引擎默认 `allow_overwrite=False`：**任何口径/公式修订必须升版本号写新路径**（如 `_v1` → `_v2`），旧目录在 `_manifest.json` 中标 `status="deprecated"` + `replaced_by` 保留冷静期后再清理。
2. **两阶段原子落盘**：
   - 全量写入先落临时目录 `.__building__` / `.tmp_<name>_<pid>/`，校验通过且写完 `_manifest.json` 后再原子重命名，避免失败留下半成品。
3. **单写者原则**：
   - 同名矩阵同一时刻只启动一个构建进程；并行仅在单写者内部按不重叠分区展开。

---

## 3. 变更既有产物的增量优先级

修改已有矩阵前，优先评估存储峰值、算力耗时与破坏性，按以下优先级从高到低执行：

| 优先级 | 操作方式 | 适用场景 | 要求 |
|---|---|---|---|
| **1. 行追加（Row Append）** | `mode="append"` 追加新交易日文件 | 时间水位向前推进 | 历史年块零触碰，自动推进 `_manifest.json` 水位 |
| **2. 扩列 / 另起新指标** | 为新指标新建独立原子矩阵 | 同一标的主键新增字段 | 保持各原子矩阵正交，不把多个指标揉进一张巨宽表 |
| **3. 升版本新建** | 新建 `<name>_v2` | 口径/公式修复、历史值变化 | 保留旧版供在跑任务平滑过渡 |
| **4. 全量覆盖重建** | `allow_overwrite=True` | 仅限本地未共享数据或确认无并发消费者时 | 先确认无在跑任务读取该目录 |

---

## 4. 消费前自检清单

1. 先读 `<matrix_dir>/_manifest.json` 或 `<matrix_dir>/README.md`（或运行 `cli.py inspect`），核对时间覆盖、代码风格、复权口径与单位量纲。
2. 多根联合消费时按优先级传入 `MatrixAdapter(["/lakebase/public/matrix", "/lakebase/<user>/private/matrix"])`，公共优先、个人兜底。
3. 严禁为组合过滤条件（如指数成分 + 剔 ST/停牌/上市天数）预生成专用裁剪矩阵，应在消费代码中与股票池动态求交集。
