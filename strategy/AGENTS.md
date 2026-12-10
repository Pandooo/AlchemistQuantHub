<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 策略研究区路标 (`strategy/`)

## 1. 用途
个人策略研究项目根目录（保留 `<cat>` 分类层、已去 `<user>` 层：`strategy/<cat>/<name>/`，分类含 `active/enhancement/rotation/timing/tool`）。

## 2. 允许写入与命名规范
- 项目结构：`strategy/<cat>/<name>/{SPEC.md, manifest.json, EVOLUTION.jsonl, exploration/strategy.py, rounds/rN/}`
- 遵循 P13 回测口径铁律：T0 出信号 → T+1 收盘调仓，单边综合费率千 1.5（0.0015）
- 本地 `rounds/rN/` 仅回拉轻量报告、净值与指标摘要

## 3. 禁止事项
- [硬] 禁止新建 `strategy/panyue/` 等 `<user>` 子目录
- [硬] 禁止擅自偏离 P13 时点/费率口径或未问用户即改 SPEC/超参
- [硬] 禁止直读原始数据或在本区子目录建 `tests/`
- [软] 研究终点是 `experience`（经验沉淀），不自动触发提交

## 4. 必用 Skill
- 主线总控：`/auto-strategy`（`spec` → `construct` → `backtest` → `align` → `experience`）
- 云上数据与运行：`auto-aliyun:aliyun-data-ops` / `aliyun-data-build` / `aliyun-cloud-run`

## 5. 校验命令
```bash
.venv/bin/python3 agent/harness/research_preflight.py strategy/<cat>/<name> --gate all
.venv/bin/python3 agent/plugins/auto-strategy/scripts/rebuild_catalog.py
```

## 6. 下一路口
定版沉淀经验后研究结束；若需交付公共流水线维护，由用户显式调度 `/auto-aliyun:aliyun-submit`。
