# 阿里云访问示例

## 本机 PowerShell 交互登录

先将 `REPLACE_ME` 改为本人堡垒机账号；密码和 MFA 仅在 SSH 当前提示中输入。两种客户端选一种，不同时重复登录。

```powershell
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$BastionUser = 'REPLACE_ME'
if ($BastionUser -eq 'REPLACE_ME') { throw '请先填写本人堡垒机账号' }
Get-Command ssh -ErrorAction Stop
ssh -p 60022 -o HostKeyAlias=cnlindvhpy-public.bastionhost.aliyuncs.com -o ServerAliveInterval=30 -o ServerAliveCountMax=3 "${BastionUser}@47.116.142.27"
```

若本人已有可用 WSL SSH，则将最后两行换成：

```powershell
wsl.exe -e ssh -p 60022 -o HostKeyAlias=cnlindvhpy-public.bastionhost.aliyuncs.com -o ServerAliveInterval=30 -o ServerAliveCountMax=3 "${BastionUser}@47.116.142.27"
```

在 koko 菜单选择本人获授权的 quant01/quant02 和本人系统账号，不按教程固定行号选机。

## CPU shell 身份与目录检查

```bash
hostname
id
cat /lakebase/public/docs/AGENT_GUIDE.md
u=$(id -un)
stat -c '%a %U:%G %n' /lakebase /lakebase/public "/lakebase/$u" "/lakebase/$u/workspace"
```

先人工对照账号发放信息；不能因为路径存在就认定身份正确。quant02 上 `/lakebase` 是软链，检查真实目录时另用 `stat -L` 或 `readlink -f`。

## 请求示例

- “使用 aqh-aliyun-access，复用我的 quant02 连接，只检查身份和公共说明。”
- “我在 koko 里看不到本人账号，帮我列出需要管理员确认的授权项，不要切到 root。”
- “上传我指定的代码到本人 workspace；先确认传输工具、目标已有文件和覆盖范围。”

## 输出示例

```text
资产：quant02 / 172.16.0.209
CPU 身份：本人账号，UID/GID 与发放信息一致
连接：已验证；仅执行身份和目录元数据检查
写入：无
下一步：按用户要求读取公共快照，或进入本人 workspace
```

未实际登录时把“已验证”改为“待本人交互登录”，不得沿用示例结果。
