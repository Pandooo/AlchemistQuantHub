---
name: aqh-aliyun-access
description: 指导团队成员使用本人堡垒机账号和 MFA 访问阿里云 quant01、quant02，确认 CPU 系统身份、复用本人会话并安全执行远端命令和传输个人文件。适用于阿里云登录、堡垒机连接、koko 资产选择、SSH 排障及 ECS 访问；不借用管理员会话、不配置云权限、不直接进入 GPU Pod。
---

# 阿里云访问（同事共享版）

版本：1.0.0。仅供团队内部分享，含内部资产地址。权限和资产以管理员发放及当前菜单为准。

## 安装与范围

将整个 `aqh-aliyun-access` 文件夹复制到本人 `~/.qoder/skills/` 或项目 `.qoder/skills/`，保留相对文件。新会话可要求“使用 aqh-aliyun-access 帮我连接 quant02”。本文件夹不附自动登录脚本，不依赖作者个人 skill 或凭据。

需要本人堡垒机账号、MFA 接收方式、授权资产与 CPU 系统账号，以及本机交互式 SSH 客户端。本 skill 不开户、不授予 sudo、不部署服务，也不代表已为接收者安装或验收。

- 连接与客户端说明见 [reference.md](reference.md)。
- PowerShell、WSL 和身份核对示例见 [examples.md](examples.md)。

## 1. 先确认输入与现有会话

确认本人堡垒机用户名、目标资产、本人 CPU 用户名和具体操作。两种用户名可能不同；不默认使用 `wuhengfeng`、`root`、账号 001 或他人身份。

已有本人授权连接时先核实状态并复用。使用团队连接工具时先执行其状态查询，核对远端 UID；活跃共享连接不得重登、stop、interrupt、强制替换 hub 或清除任务记录。仅有作者管理员 hub 时不能将它当作普通研究员连接。

无交互输入能力时请用户在本人终端登录，或使用已授权的本人连接工具。不能读取旧技能的 credentials 文件，也不能通过聊天、命令参数或日志传递密码、验证码和私钥。

## 2. 交互登录

以下为本机终端命令；尖括号占位符须替换，不能原样执行：

```bash
ssh -p 60022 -o HostKeyAlias=cnlindvhpy-public.bastionhost.aliyuncs.com -o ServerAliveInterval=30 -o ServerAliveCountMax=3 <本人堡垒机账号>@47.116.142.27
```

1. 首次连接向管理员核对 SSH 指纹；指纹变化立即停止。不得禁用主机密钥校验或删除 known_hosts 条目来绕过告警。
2. 密码在本人终端输入。只有出现当前 MFA 提示后才输入验证码，不提前索要、不记录。超时后先确认状态，再重新走必要的认证步骤。
3. 在 koko 菜单选择本人可见的资产：`quant01-172.16.0.208` 或 `quant02-172.16.0.209`，再选择本人系统账号。逐屏核实，不按他人的固定行号、数字或资产顺序自动选机。
4. quant02 覆盖全部 14 个 CPU 账号；quant01 为既有 6 个账号。未见资产/账号就联系管理员，不能借用别人或切到 root。

## 3. 落到 CPU shell 后先自检

以下在远端 CPU shell 执行，不在 Windows 本机或 GPU Pod：

```bash
hostname
id
pwd
cat /lakebase/public/docs/AGENT_GUIDE.md
cat /lakebase/public/docs/DAILY_STATUS.md
```

核对主机、用户名、UID/GID 与授权。root、错账号、错机或个人目录不可访问均停止；不能通过 sudo/su、修改权限或旁路控制面解决。

随后只执行用户要求的操作：
- 代码、文件和 CPU 实验放本人 `/lakebase/<CPU用户名>/workspace/`。
- 环境与目录使用遵循 `aqh-environment`；查业务库遵循 `aqh-db-readonly`。
- GPU 运算使用本人 CPU 账号的 `aqh-gpu` 队列，遵循 `aqh-gpu-queue`。不使用旧 Pod 直连、root、旧 8443 `/v1/run` 或自行 nohup 训练。
- 因子更新遵循 `aqh-factor-update`；连接成功不等于授权修改生产流水线。

这些是配套 skill 名称，不是本文件夹必需依赖；未安装时仍可阅读远端公共规范。

## 4. 文件传输与等待

先确认文件清单、体积、本人目标目录、覆盖意图和连接 UID。只用管理员提供且已确认可用的个人传输方式；不假定堡垒机菜单支持通用 scp、SFTP、ProxyJump 或公网直连内网 ECS。传输不可用时报告限制，不开放端口或借用 root 上传。

不得上传密码、私钥、带连接串的配置、个人会话、缓存或未获许可的业务数据。覆盖前核对目标已有文件；上传后核对大小与 SHA-256。复杂命令优先用工具支持的脚本文件/参数数组，避免 PowerShell 与 WSL 多层引号损坏。

连接工具等待超时不等于远端任务结束。先查对应任务 ID 与输出，不换 ID 重复执行有写入的命令；传输请求 ID 与 GPU 队列 job_id 不同。长 CPU 任务必须先确认获批准的运行及日志方式，不能自动改为后台执行。

## 5. 收尾与异常

- 默认保持已认证的共享连接，不中止其他窗口；本人独立交互 SSH 且无依赖任务时可正常 exit。
- 只清理本人本次结果和临时文件，保留必要脱敏审计记录；不清空共享会话目录。
- 网络切换、睡眠或 WSL 停止可能断开连接。先查状态，不能把客户端存活当作远端 shell 可用。
- 主机密钥变化、MFA 超时、权限不足、会话回到 koko 或无回执时，记录脱敏错误并按 reference 排查；不得强制重启共享 hub、服务或 Pod。

## 输出

报告目标资产、本人 CPU 身份、连接是否已验证、操作结果/仍在运行状态、本人产物路径和下一条安全命令。无法登录则说明阻塞条件，不声称已访问。不附凭据、原始登录屏幕、其他人的会话或数据。

## AQH 本机自动化快捷入口

在已配置 macOS 钥匙串 TOTP 与 `config/auto_compute.yaml` 的 AQH 本机环境中，可通过同插件内的 [aliyuncs](../aliyuncs/SKILL.md) 执行全自动无交互连接、保活与长跑托管（仍严格遵循本 skill 的身份核对、个人目录边界与安全纪律）：

```bash
B=agent/skills/aliyun/aliyuncs/scripts/aqh_bastion.py
.venv/bin/python3 $B connect              # 自动过 TOTP MFA、选资产并校验 whoami
.venv/bin/python3 $B run 'hostname; id'   # 短命令同步执行（≤ 5 分钟）
.venv/bin/python3 $B upload <paths...>    # ≤ 4 MiB 小包保留相对路径上传 + SHA-256 校验
```

Windows / WSL 或未登记钥匙串的环境，可走 `agent/skills/aliyun/access.py ecs` / `put`。
