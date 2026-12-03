# 用 Claude / 其他 agent 访问阿里云 (aliyuncs) 上手指南

> 适用对象：在自己的 AQH 工作区里，想让 Claude Code、Codex 等 agent 帮你登录阿里云堡垒机、在跳板机上跑 CPU 任务、或进 GPU Pod 训练模型的同事。
> 核实日期：2026-11-27。文中 `<用户名>` 一律替换成**你自己的**堡垒机账号；本文不含任何账号、密码或 MFA 密钥，凭据向管理员申请。
> 技术细节的事实源是 [SKILL.md](../SKILL.md)；本文只讲「怎么配、怎么用、哪些事不能做」。

---

## 1. 整体结构

```
你的电脑 (AQH 工作区 + agent)
  └─ SSH → 阿里云堡垒机 cnlindvhpy-public.bastionhost.aliyuncs.com:60022 (SSH 公钥 + MFA 动态码)
       └─ 资产菜单 → 跳板机 ECS: quant01 (172.16.0.208) / quant02 (172.16.0.209)
            ├─ CPU 任务: 直接在跳板机上跑 (32 核 / 247 GiB, 无 GPU)
            └─ sudo -n kubectl exec → GPU Pod: nffund-pod-0 / nffund-pod-1
                                      (每个 8× RTX PRO 5000 72GB, 容器 openclip)
```

堡垒机要先过 MFA、再从菜单里选机器，普通的一次性 `ssh host cmd` 走不通。AQH 的 `aliyuncs` skill 用一个本地后台进程把登录会话一直开着，agent 每次调用只是往这个会话里送命令、读输出。所以无论用哪个 agent，**都是让它去调同一套脚本**：

| 脚本 | 作用 |
|---|---|
| `agent/skills/compute/aliyuncs/scripts/bastion.py` | 统一入口：连接、跑命令、起后台任务、进 GPU Pod、断开 |
| `agent/skills/compute/aliyuncs/scripts/mfa_totp.py` | 在本机按 MFA 密钥算动态码 (密钥只存在 macOS 钥匙串里) |

---

## 2. 前提条件 (一次性, 找管理员办)

| # | 需要什么 | 怎么确认 |
|---|---|---|
| 1 | 堡垒机账号 `<用户名>`，并授权 quant01 / quant02 两台资产 | 登录后资产菜单里能看到这两台 |
| 2 | MFA 绑定为 **OTP 令牌**，并**保存好绑定时给出的密钥** (一串 Base32 字符，或 `otpauth://totp/...` 链接) | 绑定页面一般会同时给二维码和密钥文本；只扫了二维码没留密钥的，请管理员重置 MFA 后重新绑定 |
| 3 | **SSH 公钥登录**：把本机公钥 (`~/.ssh/id_ed25519.pub` 等) 加到堡垒机账号上 (堡垒机运维门户的个人设置里，或请管理员添加；入口以控制台实际为准) | 手动 `ssh -p 60022 <用户名>@cnlindvhpy-public.bastionhost.aliyuncs.com` 时**不问密码、直接出现 MFA 提示** |
| 4 | 跳板机上能用集群凭据：你的账号有免密 sudo (`sudo -n true` 不报错)，或者管理员单独给了你的 kubeconfig | 见 §4.4 |
| 5 | 本机是 **macOS** (自动算 MFA 码依赖钥匙串)；其他系统只能手动输码，见 §7 | — |
| 6 | 本机有 AQH 工作区和 `.venv` (`bin/start.sh init` 装好) | `.venv/bin/python3 -V` ≥ 3.13 |

> **为什么必须用公钥、不能用密码**：agent 不会、也不应该替你输入密码；脚本里没有处理密码提示的逻辑，账号如果只支持密码登录，会一直卡在密码提示上。

---

## 3. 一次性配置

以下命令都在 AQH 项目根目录执行。

```bash
PY=.venv/bin/python3
B=agent/skills/compute/aliyuncs/scripts/bastion.py
T=agent/skills/compute/aliyuncs/scripts/mfa_totp.py
```

### 3.1 写连接配置

编辑 `config/auto_compute.yaml` (不入 git)，**合并**加入下面的 `aliyuncs` 段；文件里已有 featurize / autodl 等段的不要整体覆盖。

```yaml
aliyuncs:
  remote_base: /lakebase/<用户名>/aqh          # 你在共享存储上的代码目录
  lakebase:
    cloud_host_mount: /lakebase
    gpu_pod_mount: /lakebase
    personal_ns: <用户名>                       # 必填: 个人目录名, 脚本只往这里写
    shared_data_dir: data
  gpu_k8s:
    pod: nffund-pod-0                           # gpu 子命令默认进入的 Pod
    pods: [nffund-pod-0, nffund-pod-1]
    namespace: nffund
    container: openclip
    kubectl: sudo -n kubectl                    # 管理员给了你自己的 kubeconfig 时改成 kubectl
  remotes:
    <用户名>:                                   # 连接配置名, 只配一个时命令里可省略 --remote
      ssh:
        host: cnlindvhpy-public.bastionhost.aliyuncs.com
        port: 60022
        user: <用户名>
        mfa_code: true
        mfa_source: totp_keychain
        run_as: <用户名>                        # 所有任务在个人账号下跑; 以 root 落地时会自动 su
        keepalive:
          server_alive_interval: 30
          server_alive_count_max: 6
        session:
          auto_reconnect: true
          app_keepalive_sec: 0
          keeper_hours: 12
          keeper_interval_sec: 30
        default_machine_name: quant01-172.16.0.208
        machines:                               # 键 = 你看到的资产菜单行号, 见 3.3
          "001":
            name: quant01-172.16.0.208
            ip: 172.16.0.208
            port: 22
            login_user: <用户名>
            role: ecs_k8s_control
          "002":
            name: quant02-172.16.0.209
            ip: 172.16.0.209
            port: 22
            login_user: <用户名>
            role: ecs_k8s_control
```

### 3.2 登记 MFA 密钥到钥匙串

```bash
$PY $T enroll      # 无回显提示, 粘贴 Base32 密钥或 otpauth:// 链接后回车
$PY $T status      # 显示 "Keychain entry is valid" 即成功
```

- 密钥只写进 macOS 登录钥匙串，不进项目文件、命令行参数或聊天记录。
- 第一次读钥匙串时 macOS 可能弹窗询问是否允许 python 访问，点「始终允许」；否则 agent 每次登录都会卡在这个弹窗上。
- 本机时间不准会导致动态码失败；如果连续失败，先校准系统时间。

### 3.3 第一次连接，并核对资产菜单行号

**每个账号看到的资产菜单不一样**。管理员账号每台机器有 root 和普通账号两行 (共 4 行)，普通账号通常只有 2 行，行号以你自己看到的为准。

```bash
$PY $B connect                 # 约 6 秒: 连堡垒机 → 自动输动态码 → 选第 1 行 → 校验身份
$PY $B run 'whoami; hostname'  # 期望: <用户名> / quant01-208
```

把你看到的菜单行打印出来核对：

```bash
$PY - <<'EOF'
import re
t = open('logs/bastion/<用户名>/out.log', encoding='utf-8', errors='replace').read()
t = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '\n', t)
for row in sorted(set(re.findall(
        r'(\d{3})\s*:\s*(\S+)\s+(\d+\.\d+\.\d+\.\d+:\d+)\s+(\w+)\s+(\w+)', t))):
    print(row)   # (行号, 资产名, IP:端口, 协议, 登录账号)
EOF
```

如果行号或登录账号和 3.1 的 `machines` 不一致 (例如你的第 1 行是 root 入口)，按实际情况改配置：普通账号那一行填 `login_user: <用户名>`；只有 root 行时填 `login_user: root`，脚本会自动 `su - <用户名>`。改完执行 `$PY $B connect --force`。

### 3.4 记下自己的个人目录与权限

```bash
$PY $B run 'id; ls -ld /lakebase/<用户名>; sudo -n true && echo SUDO_OK'
```

- `/lakebase/<用户名>` 应当属于你、可写；不存在或不可写的，找管理员创建或修正属主。**不要自己 chown**。
- 没有 `SUDO_OK` 又没有自己的 kubeconfig 的，进不了 GPU Pod，找管理员。

### 3.5 本机开了 Clash / FlClash 之类的代理 TUN 模式

TUN 模式会把堡垒机域名解析成 `198.18.x.x` 假地址，表现为连接秒断或 90 秒左右无响应。二选一：

- 在代理里给 `*.bastionhost.aliyuncs.com` 加直连 (DIRECT) 规则 (推荐)；
- 或把 3.1 里的 `host` 改成堡垒机真实 IP `47.116.142.27`。

---

## 4. 在 Claude Code 里使用

AQH 工作区已经通过 `auto-compute` 插件注册了这个 skill，打开项目就能用。

### 4.1 怎么叫它

- 直接用命令：`/auto-compute:aliyuncs connect`，后面可以接要做的事，例如
  `/auto-compute:aliyuncs connect 看一下两个 GPU Pod 的显卡占用`
- 或者用自然语言，提到「阿里云」「堡垒机」「aliyuncs」「GPU Pod」「lakebase」等词，Claude 会自动加载 skill。

### 4.2 常见说法示例

| 你说 | Claude 会做 |
|---|---|
| 连一下阿里云，看看 quant01 的磁盘和内存 | `connect` → `run 'df -h; free -g'` |
| 看看两个 GPU Pod 现在有没有人在用 | `connect` → `sudo -n kubectl exec ... nvidia-smi` 逐个查 |
| 把 `factor/<用户名>/xxx` 传上去，在 GPU 上跑训练 | 小包用 `upload`；进 Pod 后用 `launch` 后台起任务，并汇报任务名与日志位置 |
| 训练跑到哪了 | `jobs --job <任务名> --tail 40` |
| 用完了，断开 | `logout` |

### 4.3 Claude 按规范会做 / 不会做的事

- **不会向你要动态码**：动态码由脚本在本机钥匙串里算，不经过聊天。
- **长任务一律后台跑** (`launch`)：前台跑的命令会在网络断开时被杀掉。
- **只写 `/lakebase/<用户名>/`**：公共数据 `/lakebase/data/` 只读，其他人的目录不碰。
- **sudo 只用来调 kubectl**，不用 sudo 改文件属主或系统配置。
- **绝不删除或重建 GPU Pod**：这两个 Pod 没有上层控制器托管，删了就没了，根盘数据一起丢。Pod 异常时 Claude 只会报告，由你联系管理员。

### 4.4 进 GPU Pod

```bash
$PY $B connect
$PY $B gpu                         # 进 nffund-pod-0; 另一个用 --pod nffund-pod-1
$PY $B run 'hostname; nvidia-smi'  # 现在命令在 Pod 里执行
$PY $B send 'exit' --enter         # 退回跳板机
```

报 `the server has asked for the client to provide credentials`，说明用的是你自己账号的 kubectl，而这个账号没有集群凭据：确认 3.1 里 `kubectl: sudo -n kubectl`，并且 3.4 的 sudo 检查通过。

---

## 5. 在其他 agent 里使用 (Codex 或任何能执行 shell 的 agent)

脚本是普通命令行程序，只要 agent 能在本机跑 shell 命令就能用。

- **Codex**：AQH 通过 `.agents/plugins/marketplace.json` 注册了 `auto-compute` 插件，对话中提到 aliyuncs / 阿里云堡垒机即可触发。没有触发时，用下面的提示词。
- **其他 agent**：把下面这段作为任务开头发给它：

```text
请用 AQH 的 aliyuncs skill 访问阿里云。先完整阅读
agent/skills/compute/aliyuncs/SKILL.md，然后只通过
.venv/bin/python3 agent/skills/compute/aliyuncs/scripts/bastion.py 的子命令操作:
connect 连接 (自动 MFA, 不要向我要验证码) → run 执行短命令 →
超过 5 分钟的任务用 launch / jobs → GPU 用 gpu 子命令进 Pod → 用完 logout。
不要自己写一次性 ssh 命令；不要在聊天或命令行参数里出现任何密码或密钥；
只写 /lakebase/<用户名>/；不要删除或重建任何 K8s Pod；sudo 只用于 kubectl。
任务是: <你要做的事>
```

**对 agent 运行环境的要求**：

| 要求 | 原因 |
|---|---|
| 允许访问外网 (至少堡垒机 60022 端口) | 有的 agent 默认沙箱禁网，需要放开或逐次批准 |
| 允许在多次命令之间保留后台进程 | 登录会话由一个后台进程持有，被沙箱回收会导致每次重登 |
| 允许读 macOS 钥匙串 (`security` 命令) | 自动算动态码 |
| 在 AQH 项目根目录执行 | 脚本按项目相对路径找配置和会话目录 |

---

## 6. 常用命令速查

```bash
$PY $B connect                        # 连接 (健康就复用, 断了就自动重连)
$PY $B connect --session gpu --line 2 # 另开一个会话连菜单第 2 行 (quant02), 不影响默认会话
$PY $B status                         # 会话状态
$PY $B run '<命令>' --timeout 120     # 跑短命令 (≤5 分钟), 回收输出和退出码
$PY $B launch --job <任务名> '<命令>' # 后台长任务, 日志落 /lakebase/<用户名>/aqh/logs/jobs/<任务名>/
$PY $B jobs --job <任务名> --tail 40  # 查任务状态 (RUNNING / EXITED=退出码 / DEAD) 与日志尾部
$PY $B signal --job <任务名> --sig TERM   # 结束任务
$PY $B upload <路径1> [路径2...]      # 传小代码包 (压缩后 ≤4 MiB), 保持 AQH 相对路径
$PY $B gpu [--pod nffund-pod-1]       # 进 GPU Pod
$PY $B screen                         # 看当前终端画面 (排障)
$PY $B keeper start --hours 6         # 需要长时间在线时: 本地守护, 掉线自动重连, 到时自退
$PY $B logout                         # 断开 (会先停 keeper)
```

只配了一个连接配置时可以省略 `--remote`；配了多个时每条命令都要带 `--remote <配置名>`。

---

## 7. 没有 macOS 钥匙串时 (Windows / Linux)

自动算码只支持 macOS。其他系统可以手动分两步登录：

```bash
$PY $B login              # 拉起连接, 停在 MFA 提示
$PY $B mfa --code-stdin   # 由你本人在终端里运行, 输入令牌上的 6 位码后回车
```

动态码请你自己在终端里输入，不要发到聊天里让 agent 代输。登录成功后，`run` / `launch` / `gpu` 等命令照常交给 agent。注意掉线后 agent 无法自动重连，需要你再手动登录一次，所以长任务一定要用 `launch`。

---

## 8. 在 GPU Pod 里训练

### 8.1 环境

| 项 | 说明 |
|---|---|
| Python | **必须用** `/lakebase/envs/torch29-cu128-py310/bin/python` (torch 2.9.1+cu128，支持这批 Blackwell 卡)。镜像自带的 `/opt/ac2/bin/python` 一跑 GPU 算子就报 `no kernel image is available` |
| 自检 | `/lakebase/envs/torch29-cu128-py310/bin/python /lakebase/envs/tools/gpu_check.py`，输出 `GPU_CHECK PASS` 即正常 |
| 已装的包 | numpy / pandas / pyarrow / scipy / scikit-learn；**没有 PyYAML** |
| 装包 | Pod 没有公网，只能走内网镜像：`pip install -i http://mirrors.cloud.aliyuncs.com/pypi/simple/ --trusted-host mirrors.cloud.aliyuncs.com <包名>`。上面这个公共环境是团队共用的，**不要往里装包**，个人依赖另建环境放到 `/lakebase/<用户名>/` 下 |
| AQH 代码 | 公共环境是 Python 3.10，而 AQH 要求 3.13 以上，`quant_core` 还依赖 PyYAML：要 import `quant_core` 的训练脚本需要先建个人环境；只依赖 torch / numpy / pandas 的脚本可以直接跑 |

### 8.2 资源约束

| 约束 | 应对 |
|---|---|
| 根盘只有 10G，Pod 重建就丢 | 代码、数据、日志、checkpoint 一律放 `/lakebase/<用户名>/`；`HF_HOME`、`TORCH_HOME`、pip 缓存也指过去 |
| `/dev/shm` 只有 64M | DataLoader 用 `num_workers=0` 或 `torch.multiprocessing.set_sharing_strategy('file_system')`；NCCL 报共享内存错时设 `NCCL_SHM_DISABLE=1` |
| 两个 Pod 是团队共用的 | 起任务前先 `nvidia-smi` 看占用，用 `CUDA_VISIBLE_DEVICES` 只占需要的卡 |
| 两个 Pod 挂同一个 `/lakebase` | 目录按人、按实验分开，避免互相覆盖 |

### 8.3 文件属主

Pod 里的身份是 root，直接写出的文件在跳板机上显示为 root 所有，你自己的账号之后改不动。训练命令前面加 `setpriv`，以你个人目录的属主身份运行：

```bash
setpriv --reuid=$(stat -c %u /lakebase/<用户名>) --regid=$(stat -c %g /lakebase/<用户名>) --clear-groups <训练命令>
```

`launch` 自己写的 `run.pid` / `run.log` / `run.exitcode` 三个记录文件仍是 root 所有，这不影响训练产物。

### 8.4 完整流程示例

```bash
$PY $B connect
$PY $B upload factor/<用户名>/my_model                # 小代码包; 大文件见 SKILL.md §4 的 SFTP 方式
$PY $B gpu
$PY $B run 'nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv'
$PY $B launch --job my-train 'cd /lakebase/<用户名>/aqh && \
  setpriv --reuid=$(stat -c %u /lakebase/<用户名>) --regid=$(stat -c %g /lakebase/<用户名>) --clear-groups \
  /lakebase/envs/torch29-cu128-py310/bin/torchrun --nproc_per_node=8 factor/<用户名>/my_model/train.py'
$PY $B jobs --job my-train --tail 40
$PY $B send 'exit' --enter
$PY $B logout
```

- 断线后脚本会自动重连，但重连回到的是**跳板机**而不是 Pod；要在 Pod 里继续操作，先再执行一次 `gpu`。`jobs` 查进度不受影响，日志在共享存储上，跳板机也能看。
- AQH 的深度学习训练脚本上云前必须满足项目规范 P14：每个 epoch 存断点续训文件，训练数据常驻 GPU (见 SKILL.md §10)。

---

## 9. 安全与协作纪律

- 密码、MFA 密钥、动态码**不进** `config/`、脚本、命令行参数、日志或聊天记录；MFA 密钥只放 macOS 钥匙串。
- `config/auto_compute.yaml` 和 `logs/` 不入 git，不要 `git add -f`。
- 共享存储只写 `/lakebase/<用户名>/`；`/lakebase/data/` 等公共目录默认只读，写公共 raw 数据必须有管理员对具体数据集的授权。
- 不删除、不重建 K8s Pod，不改集群资源；sudo 只用于 `kubectl`。
- 用完 `logout`；需要长期在线用带寿命上限的 `keeper`，不要无限期挂着会话。

---

## 10. 常见问题

| 现象 | 原因与对策 |
|---|---|
| `connect` 返回 2 | 钥匙串里没有 MFA 密钥或密钥无效：`$PY $T status` 检查，必要时重新 `enroll` |
| 动态码连续被拒 | 本机时间不准，或密钥登记错了 (绑定的是另一枚令牌)；校准时间后重试，仍不行就重新绑定 MFA |
| 卡在密码提示 | 账号没配 SSH 公钥登录，见 §2 第 3 项 |
| 连接秒断 / `Connection closed by 198.18.x.x` | 代理 TUN 劫持 DNS，见 §3.5 |
| `asset line N is not configured` | `machines` 里没有这一行号，按 §3.3 核对后补上 |
| `N remotes under aliyuncs.remotes ... pass --remote` | 配了多个连接配置，命令里加 `--remote <配置名>` |
| `personal_ns is not set` | 3.1 里漏填 `lakebase.personal_ns` |
| `[gpu] REFUSED ... not the ECS/K8s control host` | 该资产的 `role` 不是 `ecs_k8s_control`，改配置后 `connect --force` |
| 进 Pod 报凭据错误 | 见 §4.4 |
| `pods "nffund-pod" not found` | 旧 Pod 名已废弃，现在是 `nffund-pod-0` / `nffund-pod-1` |
| 命令返回 75 | 另一个 agent 或 keeper 正在用同一个会话，等一会儿，或另开 `--session <名字>` |
| 训练中断后产物没了 | 写到了 Pod 根盘，必须写 `/lakebase/<用户名>/` |

---

## 11. 已知现状 (2026-11-27)

- **quant02 暂不建议用来读写共享存储**：它把共享存储挂在 `/mnt/lakebase` (quant01 和 GPU Pod 是 `/lakebase`)，且账号编号与 quant01 不一致，个人目录在 quant02 上可能显示为别人所有、不可写。管理员统一前，日常操作用 quant01。
- quant02 上有一块未格式化的 500G 数据盘，用途待管理员说明。
- 两台跳板机本身都没有 GPU，GPU 只在两个 Pod 里。
