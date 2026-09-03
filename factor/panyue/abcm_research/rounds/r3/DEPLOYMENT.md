# ABCM r3 — 阿里云 2×H20 部署运行手册

> 目标：`weekly_r3_server_aligned` / `daily_r3_faithful` / `intraday30m_r3_faithful`，每条路径 5 seeds，2017 冷启动、2018–2026 同 seed 连续 warm-start；2017 serving 仅作内部审计，正式 formal 从 2018 开始。  
> 远端事实源：GPU Pod `/lakebase/panyue/aqh`；团队数据只读 `/lakebase/data`。  
> 工作流状态：阿里云部署已完成，训练进度由运行日志与整点权威采样记录；瞬时基础设施健康态不写入本文。

## 已完成的本地门控

- weekly 模型 forward 与 `tmp/abcm_server` 五项输出逐位相等。
- ABCM loss 四项逐位相等；weekly 图像张量误差 ≤ `2.38e-7`。
- daily / intraday faithful 训练逻辑已实现；r3 三路径均启用 2017 clean-start、严格年度链、代码指纹与 fail-closed resume。
- DAG 用 `CUDA_VISIBLE_DEVICES` 显式绑卡；每张 H20 同时运行 2 个互斥 worker，两卡总并发 4 条 seed 年链。
- 正式 checkpoint 与 serving 产物均 tmp→atomic replace；verify 门控拒绝缺年份、缺 seed、错误 warm-start 或代码指纹漂移。
- `deployment/run.sh` 覆盖 selftest → KNN parity → 三 pack → 三 smoke → 双 H20 15 seed 链 → 150 checkpoint verify → 2017–2026 内部 infer → 300 serving verify → 2018–2026 三 formal。
- 共享运行时配置位于 `exploration/runtime/aliyuncs/`，不含本地数据源密钥、数据库凭据或 OSS 配置。

## 稳定访问配方

1. 通过 `auto-compute:aliyuncs` 持久 PTY 完成 MFA，进入唯一资产 `launch-advisor-20260626`。
2. 已知 Pod 时直接执行：
   `kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v -c demo -n nffund -- bash`
3. 确认两张 GPU 都是 H20，且 `/lakebase/data`、`/lakebase/panyue` 可访问。
4. 将最小代码包上传到 `/lakebase/panyue/aqh`；禁止上传本地 `.data`。
5. 若共享 matrix 缺失，必须由 canonical matrix class 补建；`deployment/build_required_matrices.sh` 仅保留当轮调用顺序，不是 raw→matrix 事实源。
6. 当前 H20 镜像复用 Alibaba CUDA/PyTorch；个人 venv 只补 pandas/pyarrow/PyYAML/pytest/SQLAlchemy，并由 `exploration/runtime/aliyuncs/sitecustomize.py` 提供 Python3.10 的等价 UTC 别名；不重装 torch。
7. 后台启动：`AQH_EXPECTED_DATA_ROOT=/lakebase/panyue/aqh-data nohup bash factor/panyue/abcm_research/rounds/r3/deployment/run.sh > factor/panyue/abcm_research/rounds/r3/logs/master.log 2>&1 &`。

## 双卡静态负载分配

| GPU / worker | seed 年链（链内 2017→2026 串行） |
|---|---|
| H20 / GPU0 worker0 | weekly: `990203,1729,42` → intraday: `3407` → daily: `1729` |
| H20 / GPU0 worker1 | weekly: `1447` → intraday: `1447` |
| H20 / GPU1 worker0 | intraday: `990203,1729,42` → weekly: `3407` → daily: `3407` |
| H20 / GPU1 worker1 | daily: `990203,1447,42` |

两张卡分别承载 7/8 条链；weekly+intraday 重链各为 5/5，避免只用 `--max-parallel 2 --device cuda` 导致两进程都落 GPU0。

## 完成判据

- `run_r3.exitcode == 0`，两个训练 supervisor exitcode 均为 0。
- 3 paths × 5 seeds × 10 年 = **150/150** 正式 checkpoint 可读，manifest 的 path/variant/year/seed/code hash 一致。
- 每条链 2017 为 `cold-start@2017`，2018–2026 均承接上一年同 seed；`best_val_r2` finite、`best_epoch >= 1`。
- 正式树中 **0 个** `.resume.pt`。
- 3 paths × 5 seeds × 10 年 × (score + weak) = **300/300** serving 文件通过自描述校验。
- 三个 formal parquet 均由 2018–2026 每年恰好 5 seed 等权生成，日期轴不得包含 2018-01-01 以前的整段 2017 数据。

## 临时故障不持久化

单次网络策略异常、API timeout 或 PolarFS 卡顿只留在 gitignored `logs/bastion/<remote>/` 和当次运行日志；恢复后关闭事件，不把“不可用”写进本手册、资产盘点或配置。只有管理员确认的长期拓扑/策略变更才更新稳定访问配方。

## 远端写入边界

- 只写 `/lakebase/panyue/`；不写 `/lakebase/data`、其他用户目录或 shared。
- checkpoint、pack、日志都写 Lakebase，不写 Pod 临时盘。
- 不上传本地 `.data`；共享数据通过只读链接消费。
- intraday 必须远端确认 canonical 48/48 slot matrix；缺失时停止，不得用 vol30、直读 raw 或缩参数替代。
