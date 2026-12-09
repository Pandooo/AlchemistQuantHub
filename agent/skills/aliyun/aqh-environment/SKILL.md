---
name: aqh-environment
description: 说明并核对 AQH 阿里云研究环境的 CPU/GPU 拓扑、共享盘目录用途、个人与公共路径权限、公共数据快照和个人工作区使用方法。适用于现有环境介绍、文件夹权限、路径选择、公共数据消费、环境准备和权限不足排查；不修改权限、不迁移存量目录、不把规划能力当成已经上线。
---

# 现有环境基础结构与使用方法

版本：1.0.0。以已验收环境和公共说明为依据，运行时重新核对；仅供团队内部分享。

将完整 `aqh-environment` 文件夹复制到本人 `~/.qoder/skills/` 或项目 `.qoder/skills/`。可要求“使用 aqh-environment 说明我应该把代码、环境和结果放在哪里”。本包不安装环境、不改权限、不自动同步数据。

- 完整目录、账号表与上线边界见 [reference.md](reference.md)。
- 只读检查和个人工作区示例见 [examples.md](examples.md)。

## 1. 连接后先读当前说明

复用本人 CPU 账号连接，核实 `hostname` 与 `id`，再读取：

```bash
cat /lakebase/README.md
cat /lakebase/public/docs/AGENT_GUIDE.md
cat /lakebase/public/docs/DAILY_STATUS.md
cat /lakebase/public/DATA_RELEASE.json
```

以上为远端 CPU 命令；文件不存在或无权限就如实报告，不改权限、不自行创建公共说明。事实冲突时以当前身份、真实目录权限、发布清单及运维确认优先，不能沿用旧架构蓝图或历史“空闲”采样。

## 2. 拓扑与身份

- 堡垒机 → quant01（`172.16.0.208`，已有 6 人）或 quant02（`172.16.0.209`，全部 14 人）的本人 CPU 系统账号。
- 两机共享同一盘。quant01 入口 `/lakebase`；quant02 真实挂载 `/mnt/lakebase`，`/lakebase` 是兼容软链，不是两套数据。
- 共同账号 UID/GID 已对齐；quant02 独有账号不代表已在 quant01 开户。普通研究员无 sudo；管理员身份不能用作同事通用入口。
- GPU 为 `nffund/nffund-pod-0`、`nffund/nffund-pod-1` 的 openclip 容器，由 StatefulSet 管理；各 8 张 RTX PRO 5000 72GB Blackwell，共 16 卡。研究运算只走本人 CPU 的 `aqh-gpu` 队列，不直接 kubectl exec，不删除/重启 Pod。

## 3. 目录选择与权限

| 路径 | 用途 | 已验收权限/普通用户边界 |
|---|---|---|
| `/lakebase` | 共享盘入口 | 实际目录 root:root 0755，普通用户不可在根目录新建文件 |
| `/lakebase/public` | 唯一公共消费入口 | 目录 root:root 0755；公共发布文件普通用户只读 |
| `/lakebase/<user>` | 本人私有空间 | 0700，本人 UID/GID；他人不能进入 |
| `.../<user>/workspace` | 代码、个人数据、实验、日志、checkpoint | 标准新目录 0700，本人可写 |
| `.../<user>/envs` | 本人增量环境与包缓存 | 标准新目录 0700，本人可写，不修改公共底座 |
| `.../<user>/submit` | features/factors/models/strategies 交付预留 | 0700，当前人工审核，不自动执行或发布 |
| `.../<user>/jobs` | 本人作业记录的可选副本 | 0700，不是 GPU 权威账本或日志入口 |
| `/lakebase/envs` | 已有共享 GPU 底座等 | root 管理；本人只消费，不安装/升级公共环境 |
| `/lakebase/ops` | 管理与运维资产 | root:root 0700，普通研究员不可进入 |

0700 是顶层隔离，不保证旧子文件均为本人属主/可写。除已专项核验内容外，不把私人历史文件迁移视为全部完成；不能通过递归 chmod/chown“修复”。软链显示 lrwxrwxrwx 不代表目标人人可写，须检查真实目标与各级目录权限。本人目录里的 public/README 软链可由本人删除，不代表能修改公共原文。

CPU 机系统 HOME 不等于本人共享盘工作区。`/home` 独立盘与硬配额尚未实施；个人空间仍应主动控制体积，不把“未设硬配额”视为无限资源许可。

## 4. 公共数据如何消费

1. 先读 `DATA_RELEASE.json`，记录 `release`、`target_date`、`mode`、`automatic_refresh`、准入因子与文件摘要。
2. 为可复现研究固定 `current` 的真实 release 目录，再消费其 Matrix 元数据和标准 factor code/result；不在运行中混用多个 release。
3. Matrix 先读同名 `.md`，了解字段、时间覆盖和 PIT 约束；AQH 研究通过 `MatrixAdapter`/声明的 Dependency 消费，不直接用 raw 绕过治理。
4. 公共目录存在不等于有数据；发布清单才是当前文件范围。不得根据文件名或 Parquet 末日断言全池到货。

整理时已核实的消费快照：`2026-12-03-951650593830`，target_date 为 `2026-12-03`，5 组 Matrix、20 个文件、5225 个有效证券；准入因子仅 `SM_MKT_CAP`。`historical_verified_snapshot`、`source_published=false`、`consumer_snapshot_exported=true`、`automatic_refresh=false`。这是历史核验消费快照，不是最新日更健康或源生产已发布承诺；每次使用重新读清单。

四个 ExtFactor 入口已接入，但最新业务日期未核实，不能把它们视为与上述快照同水位。`public/features`、`public/strategies` 和 `public/envs` 目录存在不代表已经发布内容。

## 5. 环境和作业

- 在本人 workspace 使用本人已交付的 AQH 项目与其环境；CPU AQH 项目要求 Python 3.13，现场检查，不假定 uv 或发行环境已安装。
- GPU 底座为 `/lakebase/envs/torch29-cu128-py310`（torch 2.9.1+cu128），是独立 Python 3.10 环境，不替代 CPU AQH 项目环境。
- GPU 队列规范见 `/lakebase/public/docs/GPU_QUEUE_GUIDE.md`；作业、卡数和等待实时查 `aqh-gpu status`。底座自检和业务冒烟须经队列获得 GPU。
- Pod 根盘小且临时，`/dev/shm` 约 64 MiB；代码、缓存、日志和 checkpoint 放本人共享盘。Pod 无公网，安装个人依赖需符合 GPU 队列规范，不改公共环境。
- 修改本人环境、复制数据、创建工作区或提交交付物都须在用户所要求范围内；仅询问环境时只做说明/只读检查。

## 6. 权限不足与交付

先记录本人 UID/GID、路径、目录各级权限与软链目标；只核对本人路径和获批公共路径。发现 root 属主旧文件、断链、跨机身份差异或目标不可读，交管理员处理，不借 sudo，不更改共享根权限，不映射到另一供应商数据以掩盖断链。

报告“已核实/未核实/未上线”，注明检查身份、公共 release、水位、允许写入路径、缺失能力和下一步。不得把服务存活视为供数健康，也不因 skill 存在声称接收者已具备权限。

## 7. AQH 云端实战运维纪律（本地沉淀）

- **个人 Workspace 与公共数据只读消费**：个人代码、matrix/cache、checkpoint 与临时结果只写本人 `/lakebase/<user>/workspace/`（或个人私有目录），公共数据通过 `/lakebase/public`（先读 `DATA_RELEASE.json` 固定 release）只读消费，不复制公共数据，不写入公共区。
- **venv 放本地系统盘，避免 PolarFS 元数据争用**：CPU 侧个人 Python 虚拟环境优先建在系统盘家目录（如 `~/.venvs/aqh-cpu`），代码与产物仍落 `/lakebase/<user>/workspace/`；严禁跨 ABI/系统复用 venv。
- **内网 PyPI 镜像**：云端装包优先使用阿里云内网源（Pod 内 `http://mirrors.cloud.aliyuncs.com/pypi/simple/`，ECS 可用 `mirrors.aliyun.com/pypi/simple`），避免直连 pythonhosted 限速或无公网失败。
- **PolarFS 写盘与 D-state 处置**：禁止在共享存储上跨步随机写大 `memmap`（易陷入不可中断 D-state），大数组应先在主机内存拼装完毕后一次性顺序落盘；遇到单次 PolarFS D-state 或 API 超时按运行态临时故障处置，关闭悬挂会话后复验，不将其升级为长期资产不可用结论。
- **同名 matrix 单写者**：多产出 matrix 构建仅启动一个 build owner，并行只在单写者内部按互不重叠时间分区展开，严禁多进程竞争写同名目录。
