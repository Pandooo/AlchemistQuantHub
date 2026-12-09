# 阿里云访问 Skills 同事共享包

版本：1.0.0。用途：部门内部共享，不发布到公共市场。包内含内部连接地址，请勿外传。

## 包含什么

| Skill | 用途 | 入口 |
|---|---|---|
| [aliyuncs](skills/aliyuncs/SKILL.md) | 经堡垒机登录授权 ECS、执行命令、上传文件 | `access.py ecs` / `access.py put` |
| [aliyunGPU](skills/aliyunGPU/SKILL.md) | 经跳板机进入 ACK GPU Pod、查询显卡、运行任务 | `access.py gpu` |
| [aliyunDB](skills/aliyunDB/SKILL.md) | 经跳板机访问 PolarDB，查库、查表、字段和只读 SQL | `access.py db` |

配套 Python 源码全部在包内，仅依赖标准库，不需要原 AlchemistQuantHub 仓库或作者的个人目录。Windows 入口自动转发到 WSL；Linux/macOS 可直接运行。脚本不提供阿里云控制台 API、资源采购或管理账号权限。

## 同事先准备什么

1. 向管理员申请**本人**堡垒机账号、目标机登录账号及资产访问权限；需要取数时另申请本人数据库只读账号。GPU 使用需要目标机上的 `kubectl` 权限和 Pod 执行权限。
2. Windows：安装 Windows Python 3.10+、WSL2；WSL 内需 Python 3.10+ 和 OpenSSH 客户端。Linux/macOS：Python 3.10+、OpenSSH 客户端。无需安装 PyYAML、psycopg 或 torch 到本地。
3. 如果使用 SSH 密钥，每人自行生成自己的密钥并登记公钥；**不要复制作者或他人的私钥**。
4. 将 ZIP 完整解压到一个本机目录，例如 `D:\tools\aliyun-access-skills`，保持全部目录结构；不要只拷贝某一份 SKILL.md。

Windows 可先在本人 PowerShell 检查环境：

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
py --version
wsl.exe --status
wsl.exe -e python3 --version
wsl.exe -e ssh -V
py D:\tools\aliyun-access-skills\access.py doctor
```

本文后续示例假定 PowerShell 当前位于解压后的包根目录；也可始终使用 `access.py` 的完整路径。Linux/macOS 将 `py access.py` 替换为 `python3 access.py`。

## 配置本人账号

复制 `config.example.json` 为同级 `config.json`，仅填写非秘密连接配置：

| 字段 | 如何填写 |
|---|---|
| `bastion.user` | 本人堡垒机用户名；示例留空，不能使用作者账号 |
| `bastion.host` / `ip` / `port` | 堡垒机地址；示例保留团队已知端点。默认直连 IP，并使用域名作为 HostKeyAlias |
| `bastion.asset` | 本人可见的目标资产名称片段，例如 `quant01`，以实际菜单为准 |
| `bastion.asset_account` | 匹配目标登录账号的菜单文字；同一资产有多行时填写本人获授权的一行标识 |
| `database.user` | 本人数据库只读账号；示例留空 |
| `database.host` / `port` | 数据库内网端点，示例端口 1521 |
| `database.default_db` | `gogoal`、`gild` 或完整数据库名 |
| `gpu.pod` / `container` / `namespace` | 默认 `nffund-pod-0` / `openclip` / `nffund`，操作前实时核对 |

`config.json` 不应填写任何密码或验证码。密码默认在本人终端通过不回显提示输入；MFA 只在远端提示已出现后输入。脚本不读取现有 `credentials.md`。

如插件安装目录会被升级覆盖，可将个人配置放到独立位置，并设置 `AQH_ACCESS_CONFIG` 为该文件的完整路径。Windows 入口会将配置路径转换并传入 WSL。

## 1. 访问阿里云 ECS

```powershell
py access.py ecs status
py access.py ecs connect
```

- 已连接：直接执行命令，无需再次输入密码或 MFA。
- `NEED_PASSWORD`：运行 `py access.py ecs auth`，在本人终端输入密码。
- `NEED_MFA`：运行 `py access.py ecs auth`，此时才输入当前验证码。提示约两分钟有效。
- 认证后进入资产菜单：先 `py access.py ecs screen`，核对资产 IP **及目标登录账号**，再运行 `py access.py ecs select --line N`，将 `N` 换成实际菜单行号。
- 本分享版不自动选择菜单首行；认证成功但尚未指定资产时，非零退出表示“等待选机”，不代表密码错误。

```powershell
py access.py ecs run 'hostname; whoami; pwd'
py access.py ecs run 'nproc; free -h; df -h /lakebase'
```

命令含嵌套引号时，将短单行命令写到本地文件，再使用 `py access.py ecs run --file command.txt`。PTY 命令限定为短单行；长脚本应先上传，再执行远端脚本。

### 上传文件（可选）

先建立独立 ECS 会话，然后使用 `put`。以下远端路径只是示例，须换成本人已获授权的工作区：

```powershell
py access.py put .\train.py --to /lakebase/my-workspace/train.py --dry-run
py access.py put .\train.py --to /lakebase/my-workspace/train.py
```

`--dry-run` 仅生成分块计划，不连接远端；正式上传包含 SHA256 校验。上传可能覆盖目标文件，执行前确认目标属于本人。目标路径暂不支持空格或中文；多文件路径相对当前工作目录保留，目录外的文件仅保留文件名。大文件应按独立长任务处理，不能经命令 stdout 回传，也不要把任务的本地等待超时误判为传输终止。

## 2. 访问 GPU

GPU 和数据库共用本机共享包会话 `/tmp/aqh-team-access/db`。第一次建立会话后，两类操作无需重复堡垒机认证。不同同事、不同电脑仍各自登录，不能共享会话文件。

```powershell
py access.py gpu status
py access.py gpu login
```

仅状态为 `down` 时登录；如需要密码，脚本在本人终端提示输入。看到“已停在 MFA 提示”后才运行：

```powershell
py access.py gpu mfa
py access.py gpu run --host -- 'hostname; whoami; kubectl get pod -n nffund -o wide'
py access.py gpu run --pod nffund-pod-0 -- 'nvidia-smi'
py access.py gpu run --pod nffund-pod-1 -- 'nvidia-smi'
```

如果资产匹配不唯一，脚本停止选机。先 `gpu screen`，修改 `config.json` 的 `asset` / `asset_account`，再 `py access.py gpu select` 从已认证菜单继续；不要重新发送 MFA。

已知资源采用 **2026-12-01 报告快照**：`nffund-pod-0`（172.16.0.212）和 `nffund-pod-1`（172.16.0.213），每 Pod 8 张 NVIDIA RTX PRO 5000 72GB Blackwell。旧 `nffund-pod` 名称已不适用。此包制作时没有重新访问远端，Pod 名称、授权和状态以实时查询为准。

```powershell
py access.py gpu run -- '/lakebase/envs/torch29-cu128-py310/bin/python -V'
py access.py gpu run --file gpu-command.sh --timeout 600
py access.py gpu jobs
py access.py gpu wait TASK_ID --timeout 600
```

- 必须使用 `/lakebase/envs/torch29-cu128-py310/bin/python`，该 PyTorch 环境支持 Blackwell `sm_120`；不要使用镜像自带旧环境。
- 代码、数据、日志、checkpoint 放到 `/lakebase` 的本人授权目录。Pod 根盘约 10 GiB，为临时文件系统；`/dev/shm` 约 64 MiB。
- 多卡训练需预约资源并限制使用卡数；跨 Pod 16 卡联合训练未验收，不能默认当作一个训练节点。
- 数分钟任务可用 `--detach` + `wait`；更长任务使用远端 `nohup`，重定向输出到本人工作区日志。超时退出码 5 表示任务可能仍在运行，先 `wait` 或查进程，不能盲目重跑。
- `cancel TASK_ID` 仅用于本人确认可中止的任务；不能用 Ctrl-C、`interrupt --force` 或 `stop --force` 处理单个任务。
- Pod 报 NotFound 时核对新名称及权限；不创建、删除或重建 Pod。

## 3. 访问阿里云数据库

先通过上一节 GPU 登录入口建立跳板机会话；这并不要求实际使用显卡。仅查库也可使用该入口完成堡垒机登录。跳板机需能访问内网数据库。

```powershell
py access.py db status
py access.py db q --db gogoal --action ping
py access.py db q --db gogoal --action tables
py access.py db q --db gild --action describe --table secumain --limit 5
py access.py db q --db gild --action sql --sql 'SELECT secucode, chiname FROM secumain LIMIT 5'
```

第一次查询自动提示本人数据库密码。数据库与堡垒机是不同账号体系，不能假定两者用户名或密码相同。只有本人账号获准的库表可访问。

| 别名 | 完整数据库名 | 说明 |
|---|---|---|
| `gild` | `gild_normal_quant` | 聚源数据；字段中文注释以实际表为准 |
| `gogoal` | `gogoal_normal_quant` | 朝阳永续数据 |

当前已知实例为 PolarDB PostgreSQL 兼容 14.22，内网地址端口 1521；历史实测不支持 TLS，因此仅经已授权的跳板机在内网使用，不能暴露公网。包内不固定写入数据量，避免后续误用历史快照。

查询保留只读会话设置，用户 SQL 另包在 `READ ONLY` 事务中；分享副本移除了管理员 `grant` 动作。**这不是权限隔离系统**，仍须管理员发放数据库最小权限账号；也不能把 SQL 白名单当作任意函数无副作用的保证。

先加日期、股票、字段范围和 `LIMIT`；不要并发全库扫描。`--exact-count` 和 `encoding` 可触发整表扫描，使用前确认成本。默认查询超时 90 秒，可按需调整 `--timeout`。输出保存在各 skill 的 `results` 目录，包含业务数据，不得再次打包分享。

## 在 Qoder 中使用

此包包含 `.qoder-plugin/plugin.json`，三个 skill 保持独立。若已安装支持本地插件的 Qoder CLI，可在本人工作项目目录执行：

```powershell
qodercli plugin install --scope local D:\tools\aliyun-access-skills
qodercli plugin list --json
qodercli skills list
```

应确认 `aliyuncs`、`aliyunGPU`、`aliyunDB` 被发现。没有相应 CLI 时，保留完整解压目录，让助手读取对应 `skills/<名称>/SKILL.md` 并按其中入口执行；这属于手动使用，不等于已自动安装。不要把三类 skill 目录分别拷走，否则可能丢失共享脚本、根目录配置与统一入口。

本包未执行实际插件安装、账号登录或远端任务。插件离线结构检查不等于同事机器的安装/授权验收。若使用插件管理器安装，应从已安装 skill 路径向上定位实际包根目录，不假定作者的目录。

## 长连接与安全纪律

- `ecs` 默认使用 `/tmp/aqh-team-access/team`，其 ControlMaster 位于 `/tmp/aqh-team-cm`；GPU/数据库使用另一个会话 `/tmp/aqh-team-access/db`。两种会话各首次认证一次，不能承诺三类入口共用一次 MFA。
- GPU/数据库共用 hub；不要把 `ecs run` 或 `put` 指向该 hub 的终端。会话存活时优先复用，不要强制重登、断开或中止其他窗口。
- 选机期间暂停 Ctrl-L keepalive，落到目标 shell 后恢复；手动操作 koko 菜单同样遵守。pid 存活不代表远端链路可用，核对 `screen` 和 hub 回执。
- 需要断开本人 ECS 会话时运行 `ecs logout`；GPU/数据库先确认没有本人或其他窗口任务，再运行 `gpu stop`。
- 不把密码、MFA、私钥写进技能文件、配置、源码、工具日志、记忆或聊天；不通过群消息分发账号密码。凭据由管理员通过受控渠道逐人配置。
- 自动化可通过临时环境变量 `AQH_BASTION_PASSWORD`、`AQH_DB_PASSWORD` 输入密码；`AQH_MFA_CODE` 仅在实际 MFA 提示出现后短暂提供，用后从进程环境清除。不得预置或持久化 MFA。Windows 入口仅转发环境变量名，不把密码拼到终端命令里。
- 本地结果和会话日志可能含业务数据；仅本人保管，不上传公共仓库或附在再次分享的 ZIP 内。
- 不删除或覆盖他人工作区、共享环境、正式数据、因子版本。个人工作区与平台生产区的实际权限仍由管理员配置，本包不修改服务器权限。
- Windows PowerShell 5.1 不支持 `&&`，嵌套双引号可能被吞，复杂命令使用 `--file`。电脑睡眠、网络断开、WSL 停止后长连接可能失效。

可选环境变量：`AQH_WSL_DISTRO` 指定发行版；`AQH_WSL_PYTHON` 指定 WSL Python；`AQH_WSL_MNT` 指定 automount 根。不要把运行目录放到 `/mnt`（不支持 FIFO）。

## 来源、改动及验证边界

来源为当前项目团队版 `aliyuncs` 的编排器、PTY 驱动及 `bput.py`，以及作者本地 `aliyunGPU/gpu.py`、`aliyunDB/pgq.py`。Windows 项目专用 wrapper 被包内独立 `access.py` 取代；不复制原项目配置、不引用原项目路径。未新增第三方图片或 logo。

分享副本的改动：JSON 本人配置、移除凭据文件读取、更新 Pod 默认值、避免默认作者/管理员账号、独立会话目录、共享一个 PTY 驱动、只读查询边界和 Windows 转发。原始技能文件未改动。

明确排除：现有 `credentials.md`、密码、MFA、私钥、`.ssh`、运行结果、会话日志、浏览器数据、缓存；旧 `bput_solo*` 一次性登录版本、项目专用旧 wrapper、过时资产盘点及项目业务依赖也不打包。`bput` 只保留主版本，源码中的部分历史说明用于背景，实际使用以本文及配套 SKILL.md 为准。

已通过离线检查：Qoder manifest/三类技能结构；Windows Python 与 WSL Python 下的脚本编译、入口 help/doctor、包内相对依赖；配置缺失/空账号停止、明确选机、只读 SQL 拒绝写语句及异常回滚模拟；Windows 路径与参数转发模拟。打包仅包含固定白名单中的 14 个文件，并检查 ZIP CRC；不包含个人配置、凭据或运行产物。未安装到 Qoder，未对远端登录、MFA、账号权限、GPU 训练或真实数据库查询做端到端验收。
