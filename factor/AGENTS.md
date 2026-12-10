<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 因子研究区路标 (`factor/`)

## 1. 用途
个人因子研究项目根目录（已去 `<user>` 层，每个因子独占 `factor/<name>/`）。本地是代码与 SPEC 事实源；云上 `rounds/rN/` 是计算结果事实源。

## 2. 允许写入与命名规范
- 新项目结构：`factor/<name>/{SPEC.md, manifest.json, EVOLUTION.jsonl, exploration/, rounds/rN/}`
- 代码构建放 `exploration/`；本地 `rounds/rN/` 仅回拉轻量报告、指标 JSON 与图表
- 每次试验须经 `python -m quant_core.evolution` 记录到 `EVOLUTION.jsonl`

## 3. 禁止事项
- [硬] 禁止新建 `factor/<user>/` 等 `<user>` 子目录
- [硬] 动代码前未读 `SPEC.md` 或遇数据缺口擅自降窗口/改超参（见 `docs/harness/spec-and-data-discipline.md`）
- [硬] 禁止在 `factor.py` 中直读原始数据、PolarDB 或绕过 `Dependency`
- [硬] 禁止把通用行情/股票池/特征存进单项目 `cache/`，或在本区建 `tests/`
- [软] 本区研究终点是 `experience`（经验沉淀），不在此执行标准化或自动提交

## 4. 必用 Skill
- 主线总控：`/auto-factor`（`spec` → `construct` → `backtest` → `align` → `experience`）
- 云上数据盘点/构建：`auto-aliyun:aliyun-data-ops` → `auto-aliyun:aliyun-data-build`
- 上云冒烟与正式计算：`auto-aliyun:aliyun-cloud-run`（GPU 走 `aliyun-gpu-queue` + `auto-compute:dl-train`）

## 5. 校验命令
```bash
.venv/bin/python3 agent/harness/research_preflight.py factor/<name> --gate all
.venv/bin/python3 agent/plugins/auto-factor/scripts/rebuild_catalog.py
```

## 6. 下一路口
定版沉淀经验后研究结束；若需交付公共流水线维护，由用户显式调度 `/auto-aliyun:aliyun-submit`。
