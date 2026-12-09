# GPU 队列研究员参考

适用实现：`v1-20261208-a`。先遵守 SKILL.md 的本人身份、授权和整卡队列边界；服务或公共规范变化时以现场为准。

## 拓扑与账号

`本人电脑 → SSH 堡垒机 → quant01/quant02 本人 CPU 账号 → /run/aqh-gpu/gateway.sock → quant01:8444 mTLS → 普通 UID Pod 监督器`。

身份由本机 socket 的 `SO_PEERCRED` 决定，修改 `USER`、YAML 或请求体不能切换 owner。机器证书由管理员管理，不向研究员发 token，不需要 sudo/kubectl。

| CPU 用户名 | UID=GID | 可用 CPU 机 |
|---|---:|---|
| wuhengfeng | 1000 | quant01、quant02 |
| xierui | 1001 | quant01、quant02 |
| panyue | 1002 | quant01、quant02 |
| lintuoyu | 1003 | quant01、quant02 |
| qianziwen | 1004 | quant01、quant02 |
| youtao | 1005 | quant01、quant02 |
| fujiongyi | 1006 | quant02 |
| chenjiemin | 1007 | quant02 |
| zuoyafei | 1014 | quant02 |
| zhangjiaqi1 | 1015 | quant02 |
| xugonglei | 1016 | quant02 |
| wanghansheng | 1017 | quant02 |
| shizhanshuo | 1018 | quant02 |
| niyukai | 1019 | quant02 |

此表是上线时映射，不代替本人堡垒机资产授权。管理员研究作业也以 UID 1000 执行，root 不提交研究作业。

quant02 的 `/lakebase` 是到 `/mnt/lakebase` 的兼容软链；研究 YAML 仍使用 `/lakebase/<user>/workspace/...`，不能因此尝试进入受保护的运维真实路径。两 Pod 使用同一共享存储。

## YAML 字段

| 字段 | 规则 |
|---|---|
| command | 非空 shell 命令；默认 PATH 优先所选环境的 bin；不要包含密码 |
| workspace | 必须在本人 `/lakebase/<user>/workspace/`，入口和文件实际存在 |
| environment | 公共 `/lakebase/envs/torch29-cu128-py310` 或本人 `/lakebase/<user>/envs/` 的合规环境 |
| entry_files | 相对 workspace 或绝对的本人 workspace 文件路径列表，最多 64 项；CLI 计算 SHA-256 |
| gpus | 1–8 整数，同一 Pod；换卡数后重跑 smoke |
| walltime | 秒，train ≤86400，shell ≤7200，smoke/resume_test ≤300；排队等待不计运行时限 |
| estimated_minutes | 真实预计运行分钟，0–1440；train >10 须成功 smoke，不以 walltime 替代该字段 |
| resumable | 是否确实实现业务续训；默认 false |
| resume_command | 真正读取 checkpoint 的续训入口，不是重新初始化后从头训练 |
| checkpoint | 本人 workspace 中的 checkpoint 文件路径；验证要求可读、非空 |
| allow_restart | 默认 false；启用前先获得用户授权和匹配的中断续训验证 |
| resume_verified_id | 成功的 verify-resume 作业 ID；不是 smoke_id |
| shareable | 必须 false；不开放同卡共享 |
| priority | 训练默认 P2；smoke、续训验证、shell 自动 P1；P0 仅管理员，不由本 skill 使用 |

不要填 owner/user/uid、Pod、物理卡号、机器证书或 HTTP token。未知字段会被拒绝。提交时 `--profile` 绑定 smoke，不是环境名称。

队列的 profile 摘要绑定 command、workspace、environment、gpus、entry_files、entry_hashes、resumable、resume_command、checkpoint。只改变时限或 allow_restart 不改变 profile，但用同一幂等键重试必须是同一完整规范和作业类型；新实验使用新键。

## 多卡与内存

多卡任务使用同一节点的 torchrun，例如把正式 command 设置为：

```yaml
command: torchrun --standalone --nproc_per_node=2 train.py
gpus: 2
```

入口必须实现真正的分布式训练和短时 smoke 分支，不能只启动 2 个互不协同的训练。修改 command/gpus 后重跑成功 smoke。卡的显存不自动合并；单卡显存不足不能假设多申请几卡就解决。

`CUDA_VISIBLE_DEVICES` 由队列写入 GPU UUID；PyTorch 内部用逻辑编号 0 到 `device_count()-1`。nvidia-smi 可能显示整机设备，不能据此使用未分配卡，也不直接执行默认遍历全部 GPU 的管理员 gpu_check.py。

公共底座只读。额外依赖仅装到本人合规增量环境，先确认保留 torch 2.9.1+cu128 的 Blackwell 支持；不会自行初始化全套替代环境。获授权后，在已分配 shell 中的安装示例：

```bash
/lakebase/<user>/envs/<env>/bin/python -m pip install --cache-dir /lakebase/<user>/workspace/.cache/pip -i http://mirrors.cloud.aliyuncs.com/pypi/simple/ --trusted-host mirrors.cloud.aliyuncs.com <package>
```

环境不存在、不可写或导入 CUDA 不兼容时联系管理员。NCCL_SHM_DISABLE 默认 1；DataLoader 可按业务约定选 num_workers=0 或 file_system sharing strategy。显存峰值采样可能漏掉瞬时峰值，smoke 成功不是 OOM 永不发生的保证。

## 实际中断续训与自动重排

默认不开启自动重跑。仅在用户要求验证/启用续训时：

1. 业务入口先实现 checkpoint 写入及可靠续训（按业务需要保存模型、优化器、步数、随机数及数据进度）。在同一 YAML 声明 resumable、resume_command、checkpoint，保持 allow_restart=false。
2. 使用本人新实验/专用 checkpoint 路径，避免验证覆盖已有正式训练。验证会**实际中断训练**，不是只读检查。
3. 以包含续训声明的完整规范重跑 smoke 并确认 done；执行 `aqh-gpu verify-resume job.yaml --key <固定验证键> --wait 600`，记录返回 ID。
4. 通过 `get/logs` 确认验证终态 done 且 result 有 `resume_verified_key`，确认续训确实读取原 checkpoint。无法在 5 分钟内完成契约验证时停止，不放宽服务限制。
5. 经用户明确同意，在 YAML 加 `allow_restart: true`、`resume_verified_id: <成功验证id>`，用同规范成功 smoke_id 和新正式幂等键提交。

基础设施中断只有在旧代次及子进程确认消失后才可最多自动重排 3 次；使用原 job_id，generation/重试信息会变化。状态不确定保留租约；OOM、代码错误、取消和到期不自动重排。

verify-resume 的技术契约只证明实际中断、读取非空 checkpoint 和续训命令执行成功；不自动证明模型指标、RNG 或训练数值无损。完整恢复质量仍由业务测试验收。

## 状态与排障

| 现象 | 处理 |
|---|---|
| queued / 额度不足 | status/list 查本人及队列状态，等待；同级按近 24 小时 GPU 秒公平排序，不承诺固定启动时间 |
| free / external / unknown | 设备状态以实际 status 为准；external 为队列外占用，unknown 不可分配，不自行 kill |
| starting / running | 保留 job_id，logs/get；不重复提交 |
| recovering / 断网 / 状态未知 | 先恢复本人连接再 get；不要根据 TTL 或等待超时释放资源、重新训练 |
| cancelling | 取消尚在处理，继续 get 到终态；不要认为请求一发出 GPU 就空闲 |
| done | 进程正常结束；另验收模型/推理产物，不只看 CLI 返回码 |
| failed / lost / cancelled / timed_out | 查看 result.reason 与日志，修复或处理须获得相应授权；新任务前确认旧任务终态 |
| smoke 摘要不匹配 | 同 command/环境/workspace/卡数/入口和续训声明重测，不伪造 profile |
| no kernel image | 检查所选底座和 torch 版本，不升级公共环境 |
| shm / DataLoader 错误 | 检查小共享内存限制；业务改动需确认 |
| command not found / socket 拒绝 / mTLS 失败 | 核实本人 CPU 机和 UID，联系管理员，不 sudo 或复制证书 |
| attach 没有 TTY | 用 --no-attach 提交，在交互 SSH 终端 attach；不重复新建 shell |
| SSH 秒断、198.18.x.x | 代理 fake-IP 可能干扰，使用已知公网 IP 和 HostKeyAlias，保持指纹校验 |

全局最多 200 排队；每人最多 20 排队、2 活跃作业、合计 8 卡。活跃 shell 和尚未完成清理的作业也可能占配额。超 10 分钟老任务可触发单 Pod 保留，短任务不保证总能插队；本轮不抢占。

权威状态在中心本地 SQLite，可信作业日志在运维目录；研究员通过 CLI 查看本人记录。`logs` 单次最多 1 MiB，会分块读取；日志累计上限 1 GiB，截断提示需如实报告，不视为完整业务输出。

## 快速交付模板

```text
CPU机/本人账号：...
job_id / 幂等键：...
smoke_id / 续训验证id（如有）：...
卡数 / 当前状态 / 采样时间：...
checkpoint或产物：本人workspace路径；是否已验证...
下一步：等待 / get / logs / 用户授权的取消或修复
```

不贴完整敏感业务日志，不携带他人作业信息。CPU 端 Ctrl-C 只停止等待；已 attach 的 Pod shell 内 Ctrl-C 会传给前台程序，不混淆两者。Ctrl-] 为 detach，仍占卡；正常 exit 或显式 cancel 才结束 shell。
