# quant_core.scheduler — 池侧企业级任务调度

## 用途

**确定性调度守护进程** (P1: 无 LLM 参与): 基于每日 raw 多波次更新时间 + 数据拓扑,
patience 去抖合批后按三个 wave 推进增量 —

```
raw 到货 (工作站接入线 → OSS → 池)          ← 本模块不拉 raw (边界同 data-pipeline-update)
  └─ Wave1  matrix 重建   python -m quant_core.matrix build <name>       (stale 扫描, 并行限流)
      └─ Wave2  factor 增量  factor_standard cli update-all --parallel N  (CLI 内部按因子水位幂等)
          └─ Wave3  增量回测  factor_standard cli backtest-all --parallel N (已有产物跳过, 每日只增量)
```

## 入口

```bash
python -m quant_core.scheduler plan                 # 干跑: 打印当前批次计划
python -m quant_core.scheduler run [--line X]       # 前台立即执行一批
python -m quant_core.scheduler daemon               # 常驻循环 (systemd: bin/pool/aqh-scheduler.service)
python -m quant_core.scheduler status [--run-id N]  # 运行记录 (统一状态库)
python -m quant_core.scheduler trigger [--line X]   # 手动触发投递 (web POST /api/schedule/trigger 同源)
```

## 配置

`config/schedule.example.yaml` (示例, 入 git) ← `config/schedule.yaml` (实机覆盖, gitignore)。
调度线两种: `window: "16:00-18:30"` 窗口内水位轮询 + patience 收敛发车 (一窗一批);
`at: "08:00"` 定点触发 (兜底线, 唯一默认开 Wave3 的线)。

## 状态与产物

- **状态库三表** (P12): `schedule_run` / `schedule_task` / `schedule_trigger` — web `/api/schedule/*` 直读
- **完整日志**: `logs/runs/scheduler/run_<id>/w<wave>_<kind>_<name>.log` (非持久化, 表内只存尾部摘要)
- **监控页**: web `/schedule` (自包含 HTML; 手动触发需 `web.schedule_token` 第二重验证)

## 纪律 / 边界

- 不拉 raw (工作站授权网络职责); 不绕过 matrix / factor_standard runner; 不手写产物路径
- Wave 前做 `.data` 探针 (PolarFS fuse 死亡会永久阻塞 I/O, 探针失败整批 failed 并告警)
- 失败语义: 单 matrix 任务重试 1 次后隔离 (不阻断批), 隔离名单入 run stats + 页面标红
- 单实例: `logs/runs/scheduler/daemon.lock` (fcntl); systemd `Restart=always` 托管
- 与 `bin/factor_daily_maintenance.sh` 的关系: 该脚本是工作站单发 cron 链, 本模块是其池侧常驻演进
  (多线时间窗 + patience + web 触发); 两者共享同一批底层 CLI, 不重复实现

## 上下游

- 上游: `quant_core.matrix` (stale 检测 / build), 统一状态库 `matrix_contract` (raw→matrix 血缘)
- 下游执行体: `data/pipeline/sources/factor_standard/cli.py` (经子进程, 保持 quant_core 不反向 import)
- Web: `web/backend/routers/schedule.py`
