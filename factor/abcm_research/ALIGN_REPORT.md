# ABCM Research 收束对齐报告

## 结论

- 当前事实源为 `SPEC.md` v1.5.2，当前轮次为 `r4`。
- `r1` 是迁移基线，`r2` 是 faithful weekly 历史轮，`r3` 是 weekly/daily/intraday 的 clean retrain，`r4` 是只将 Stage-1 Weekly ASTGNN 的 alpha/risk 头从 16/16 改为 8/8 的受控消融。
- R3 与 R4 的正式训练、推理和产物门禁均已通过；R4 只新跑自身 monthly/weekly 回测，R3 Weekly 结果按 SPEC v1.5.2 只读复用。
- 本次任务只做目录、运行态和报告收束，没有修改训练、推理、标签、mask、P13 费率/时点或回测算法。

## 轮次索引

| 轮次 | 定位 | 状态 | 证据 |
|---|---|---|---|
| r1 | 迁移基线 | 历史保留 | `rounds/r1/_metadata.json` |
| r2 | faithful weekly | 历史保留；已被 r3 的语义修复路径取代 | `rounds/r2/_metadata.json`、`rounds/r2/snapshots/` |
| r3 | weekly/daily/intraday clean retrain | 训练与正式产物门禁通过 | `rounds/r3/ALIGN_REPORT.md`、`rounds/r3/_metadata.json` |
| r4 | Weekly 8/8 头宽消融 | 训练、推理、R3 复用对比均完成 | `rounds/r4/ALIGN_REPORT.md`、`rounds/r4/BACKTEST_REPORT.md` |

## 持久化边界

- 稳定研究实现留在 `exploration/`。
- 轮次启动器、部署手册、修复工具和历史源码快照留在对应 `rounds/rN/`。
- checkpoint、serving、formal 与最终比较产物保留在阿里云 `/lakebase/panyue/aqh/factor/panyue/abcm_research/rounds/`；本地只保存远端索引，不复制大型二进制文件。
- `cloud_deploy/`、运行日志、pid/lock/exitcode、smoke checkpoint、`__pycache__` 和失效监控不属于持久化产物。

## 后续门控

研究收束不等于 standard 入库。若未来入库，仍须按 `auto-factor-replicate` 重新执行当前版本的 backtest、align 与 standard 门控。
