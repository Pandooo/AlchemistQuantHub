---
name: aliyun-environment
description: 说明并核对 AQH 阿里云研究环境的 CPU/GPU 拓扑、Lakebase 公共与个人路径契约、运行环境初始化（CPU Python 3.13 与 GPU Pod 底座分离）以及 PolarFS 实战写盘纪律。适用于路径选择、目录权限核对、环境初始化、公共发布清单核查与权限排障。触发词：/auto-aliyun:aliyun-environment、Lakebase 目录、云上环境、环境初始化。
---

# aliyun-environment — 阿里云环境拓扑、Lakebase 路径契约与 PolarFS 纪律

> 完整账号表与权限细节见 [reference.md](reference.md)，只读检查示例见 [examples.md](examples.md)。

## 一、连接后必读云上公共说明

首次进入云上环境或遇到口径疑问时，在 `quant02` 读取管理员最新文档（以现场为准）：

```bash
cat /lakebase/public/docs/AGENT_GUIDE.md       # 情景总路由
cat /lakebase/public/docs/DAILY_STATUS.md      # 上线与核实状态
cat /lakebase/public/docs/DATA_CATALOG.md      # 公共文件数据清单
cat /lakebase/public/docs/DATA_ACCESS.md       # Matrix / PolarDB / ExtFactor 读取规范
cat /lakebase/public/docs/ENVIRONMENT_SETUP.md # CPU Python/uv 与 GPU 增量环境初始化
cat /lakebase/public/DATA_RELEASE.json         # 当前公共快照 release 与 SHA-256
```

## 二、算力拓扑

- **ECS CPU 机**：`quant02`（`172.16.0.209`，**默认主力**）与 `quant01`（`172.16.0.208`），共享同一 Lakebase 存储（`quant02` 真实挂载 `/mnt/lakebase`，`/lakebase` 为软链）。`panyue` UID/GID 在两机均已对齐为 `1002`，无 `sudo`。
- **GPU 算力**：StatefulSet 管理的 `nffund-pod-0` / `nffund-pod-1`（`openclip` 容器，各 8× RTX PRO 5000 72GB Blackwell，共 16 卡；根盘 10G，`/dev/shm` 64 MiB，无公网）。**一律走 `aqh-gpu` 整卡队列**（见 [[agent/skills/aliyun/aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]）。

## 三、Lakebase 目录契约（公共只读 vs 个人可写）

| 路径 | 权限与角色 | 用途与约定 |
|---|---|---|
| `/lakebase/public/` | 只读（`0755`，严禁写入） | 唯一公共消费入口：`current -> releases/<ver>`、`matrix/`、`factors/{code,result}/`、`ext_factor/`、`raw/`、**`data/`**（`minData` / `minDataHalfDay`）、`docs/`、`DATA_RELEASE.json` |
| `/lakebase/panyue/workspace/aqh/` | 个人可写（`0700`） | 与本地 AQH 仓库同构；代码由本地单向推送；**计算结果事实源**落 `workspace/aqh/{factor,strategy}/.../rounds/rN/` |
| `/lakebase/panyue/workspace/aqh/{logs,tmp,tests}/` | 个人可写 | 统一收口云上作业日志（`logs/`）、中间临时产物（`tmp/`）与临时测试脚本（`tests/`） |
| `/lakebase/panyue/private/{matrix,pools,features}/` | 个人可写 | 个人标准数据三层（命名禁带项目名/轮次号；**云上已废弃 `private/raw/`**） |
| `/lakebase/panyue/submit/{factors,features,models,strategies,...}/` | 个人可写（`0700`） | 人工审核交付区，由 [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]] 管理，遵循 `/lakebase/public/docs/SUBMISSION_SPEC.md` |
| `/lakebase/panyue/envs/` | 个人可写 | 个人增量包与 uv 缓存（不改公共底座） |
| `/lakebase/envs/torch29-cu128-py310` | root 管理（只读） | GPU 公共底座（PyTorch 2.9.1+cu128，Python 3.10）；**只能在 GPU Pod 容器内运行，ECS 宿主机上为容器断链不可直调** |

## 四、运行环境与 PolarFS 实战纪律

1. **CPU 与 GPU 环境分离**：
   - CPU AQH 环境（Python 3.13）按 `/lakebase/public/docs/ENVIRONMENT_SETUP.md` 及 `create_cpu_env.py` 建在本地系统盘（如 `~/.venvs/`），避免 PolarFS 元数据争用。
   - GPU 增量依赖仅在 `aqh-gpu shell` 容器内基于 `/lakebase/envs/torch29-cu128-py310` 构建，安装走阿里云内网 PyPI 镜像 `http://mirrors.cloud.aliyuncs.com/pypi/simple/`。
2. **PolarFS 写盘铁律**：
   - 更新共享标准数据时必须写**新版本路径**，禁止原地 `os.replace` 覆盖 GPU Pod 已缓存旧 inode 的目录（防 stale dentry `FileNotFoundError`）。
   - 禁止在共享存储上跨步随机写大 `memmap`（易陷入 D-state），大数组先在主机内存拼装后顺序落盘。
   - 同名 matrix 仅启一个 build owner（单写者），并行仅在单写者内按不重叠时间分区展开。
3. **公共快照固定版本**：正式消费 `/lakebase/public/matrix` 或 `factors` 时，先读 `DATA_RELEASE.json` 并锁定 `releases/<ver>` 绝对路径，不混读变动中的 `current` 软链。
