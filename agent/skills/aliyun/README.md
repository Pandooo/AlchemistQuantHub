# agent/skills/aliyun — 阿里云 8 技能体系（`auto-aliyun` 插件）

> 自 2026-12-10 起，原 `aliyuncs`、`aliyunGPU`、`aliyunDB` 及 `aqh-*` 全部合并并统一收敛为以下 **8 个 `aliyun-*` skill**，由扁平插件 `agent/plugins/auto-aliyun/` 统一编排。

| # | Skill | 定位 | 核心入口 / 关联 |
|---|---|---|---|
| 1 | [aliyun-access](aliyun-access/SKILL.md) | 连接与传输 | `aliyun-access/scripts/aqh_bastion.py`（默认 `--line 2` 连 `quant02`）+ `access.py` |
| 2 | [aliyun-environment](aliyun-environment/SKILL.md) | 拓扑与目录契约 | `/lakebase/public/docs/*`、路径权限、CPU/GPU 环境分离与 PolarFS 写盘铁律 |
| 3 | [aliyun-db-readonly](aliyun-db-readonly/SKILL.md) | PolarDB 只读查库 | `gild_normal_quant` / `gogoal_normal_quant` / `mkt_normal_quant` 只读查询 + `pgq.py` |
| 4 | [aliyun-gpu-queue](aliyun-gpu-queue/SKILL.md) | GPU 整卡队列 | `aqh-gpu smoke/submit/logs/shell/verify-resume`，衔接 `auto-compute:dl-train` |
| 5 | [aliyun-data-ops](aliyun-data-ops/SKILL.md) | 云上全域数据盘点 | `public` → `private` → PolarDB & `public/data` 分层盘点 |
| 6 | [aliyun-data-build](aliyun-data-build/SKILL.md) | 云上标准数据构建与落地 | PolarDB / `public/data` → `private/{matrix,pools,features}`（无 `private/raw`）；规则互链 `auto-data` |
| 7 | [aliyun-cloud-run](aliyun-cloud-run/SKILL.md) | 上云执行编排 | 代码同步、CPU/GPU 作业、日志/临时/测试与 `rounds/rN` 结果回拉 |
| 8 | [aliyun-submit](aliyun-submit/SKILL.md) | 人工交付与增量更新 | `/lakebase/panyue/submit/` 打包校验与已提交产物更新（用户显式调度，不嵌入研究主线） |
