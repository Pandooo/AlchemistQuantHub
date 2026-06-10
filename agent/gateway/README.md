# agent/gateway — 调度网关

> 独立 daemon 启动, cron 触发 factor/strategy 标准包增量跑批 + 文档审计.

## 用途

把 `.data/factor/code/` 和 `.data/strategy/code/` 在 StateIndex 中注册的 cron 表达式真正驱动起来. **没有 gateway 的话, 标准化只是冻结了一个版本, 数据不会随行情自动延展.**

## 目录结构

```
agent/gateway/
├── README.md                       本文档
├── __init__.py                     导出 GatewayScheduler
├── __main__.py                     CLI 入口 (python -m agent.gateway)
├── scheduler.py                    主调度器 (asyncio 事件循环)
├── health.py                       PTY 终端健康监控 (M3+ web 就绪后启用)
├── notifier.py                     多通道通知 (iMessage / 提醒事项 / 文件日志)
├── hooks.py                        事件触发框架 (M2 默认无 hook)
└── tasks/                          任务定义 (subprocess 调用)
    ├── _increment_base.py          factor/strategy 增量共用底座
    ├── factor_increment.py         因子标准包增量
    └── strategy_increment.py       策略标准包增量
```

## 启动方式

```bash
# 1. 独立 daemon (推荐) — 阻塞主线程, Ctrl+C 退出
python -m agent.gateway daemon

# 2. 手动触发一次增量 (不起 daemon)
python -m agent.gateway run-now                   # 跑全部
python -m agent.gateway run-now --kind factor     # 仅 factor
python -m agent.gateway run-now --kind strategy   # 仅 strategy
python -m agent.gateway run-now --only BP_MRQ     # 指定单个
python -m agent.gateway run-now --dry-run         # 仅打印计划

# 3. 状态查询 (M2 仅看 registry, 完整 status 需 web API)
python -m agent.gateway status
```

## 默认 cron 任务

| 名称 | 默认 schedule | 说明 |
|---|---|---|
| factor_increment | `0 21 * * *` | 因子增量 (每日 21:00) |
| strategy_increment | `30 21 * * *` | 策略增量 (每日 21:30, 在 factor 之后) |
| scaffold_audit | `0 10 * * *` | 文档审计 (auto-scaffold/audit, 每日 10:00) |
| cache_refresh | `30 0 * * *` | Featurize 数据集刷新 (默认 disabled, 周日触发) |

均可由 `config/settings.yaml` 下 `gateway.cron_tasks.<name>` 覆盖 schedule / enabled / notify_on_red.

```yaml
# config/settings.yaml 示例
gateway:
  cron_tasks:
    factor_increment:
      enabled: true
      schedule: "0 21 * * *"
      notify_on_red: true
    strategy_increment:
      enabled: true
      schedule: "30 21 * * *"
```

## 任务执行模式

每个增量任务以 **subprocess** 形式启动:

```bash
.venv/bin/python3 -m agent.gateway.tasks.strategy_increment --only <strategy>
# task wrapper 从 registry + config/settings.yaml 解析 runner 参数:
# start_date=2026-05-09, end_date=2026-05-10, cache_root={paths.strategy.result}
```

- **隔离安全**: 任一标准包代码 bug 不会拖垮调度器主进程
- **失败处理**: subprocess 退出码 ≠ 0 → notifier 通知 + 结果对象落 settings 派生 cache 子目录
- **增量窗口推断**: 读 `{paths.strategy.result}/{style}/{name}/nav.parquet` 末日, `start_date = last + 1`, `end_date = today`

## 与因子/策略流水线协同

| skill | 何时把任务交给 gateway |
|---|---|
| `.data/factor/code` | `standardize.py` 触发 `scan_factor_standard()` 写入 StateIndex, gateway 自动接管增量 |
| `.data/strategy/code` | 同款, 触发 `scan_strategy_standard()` 写入 StateIndex |

## CC Hooks 守卫

`agent/gateway/cc_hooks/` 负责 Claude Code 会话级守卫。当前 matrix 相关规则:

- `Read .data/matrix/*.parquet` / `.data/temp_matrix/*.parquet` 会被阻断; 消费必须走 `MatrixAdapter` 或 `python -m quant_core.data.matrix get`。
- `Write|Edit|MultiEdit .data/matrix/**` / `.data/temp_matrix/**` 会在 PreToolUse 阶段阻断; 构建必须走 `MatrixBuilder` 或 `python -m quant_core.data.matrix build`。
- Bash 中直接 `pd.read_parquet` / `to_parquet` / `rm|mv|cp` matrix/temp_matrix 资产会被阻断。
- `rg/grep/sed/find/ls` metadata 和 `python -m quant_core.data.matrix ...` 标准 CLI 允许通过。

这层只防新增绕路; 历史消费者迁移仍按 matrix governance 计划分阶段执行。

## 占位与待实现

以下组件已设计但尚未实现, 在后续迭代中逐步落地:

| 组件 | 当前状态 | 待实现 | 优先级 |
|---|---|---|---|
| StateIndex 变更检测 | 手动触发 | hook: StateIndex entity 新增/变更 → 自动 init_factor | 高 |
| matrix 更新级联 | 无 | hook: matrix 落地 → 级联触发依赖该 matrix 的所有 factor 增量 | 高 |
| cache 路径迁移 | 无 | settings.yaml `paths.factor.result` 变更后自动迁移已有 cache | 中 |
| Web API 状态查询 | CLI `status` | HTTP endpoint `/api/gateway/status` (web 模块就绪后启用) | 中 |
| 任务队列 | file-based (subprocess) | Redis queue + 优先级 | 低 |
| 跨 worker 分布式 | 单机 asyncio | worker pool + 优先级抢占 | 低 |

> StateIndex entity 表的 `schedule` 字段当前仅作为占位声明 (由 scanner 从 factor.py 扫入), 由 gateway daemon 实际消费. 若 gateway 未启动, 增量更新需手动 CLI 触发.

## 路线图

| 阶段 | 内容 |
|---|---|
| **当前** | cron 调度 + factor/strategy 增量 + 文档审计 + 心跳框架 |
| 下一步 | web API 状态查询 / hook 事件触发 (matrix 落 → factor 增量) / 任务队列 (Redis) |
| 远期 | 跨 worker 分布式执行 / 优先级抢占 / 资源 quota |

## 禁忌

- ❌ **手工改 `.data/cache/<...>/nav.parquet`** 后再跑 daemon (会与 gateway 增量窗口推断冲突)
- ❌ **subprocess 调用方式不要改 import** (因子/策略代码 bug 会拖垮调度器)
- ❌ **不要在 gateway 里直接 import .data/factor/code 代码** (走 subprocess 隔离)
