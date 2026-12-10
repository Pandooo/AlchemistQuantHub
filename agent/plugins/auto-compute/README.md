# Plugin: auto-compute

> **入口命令**：`/auto-compute`
> **定位**：沉淀 AQH 标准深度学习构建技巧与本地门禁（`dl-train`），以及第三方租卡云 GPU 打包执行（`featurize`，已合并原 `autodl` 通用远程调度经验并卸载 `autodl`）。

## Skills 清单（2 个）

| # | Skill | 职责 |
|---|---|---|
| 1 | [dl-train](../../skills/compute/dl-train/SKILL.md) | **标准深度学习构建与 GPU 训练规范**（离线数据打包、显存预算、多卡分片、全 GPU 训练、ep 级原子断点续训与上云前本地硬门禁） |
| 2 | [featurize](../../skills/compute/featurize/SKILL.md) | 第三方云 GPU 打包同步、守护执行与结果回收（含通用 SSH 远程多 worker 调度技巧） |

## 与 `auto-aliyun` 边界

- 阿里云自有集群（`quant02`、`Lakebase`、`PolarDB`、`aqh-gpu` 整卡队列）由 `agent/plugins/auto-aliyun/` 负责；
- 凡提交至阿里云 `aqh-gpu` 队列的深度训练器，上云前必先过本插件 `dl-train` 本地两道硬门禁。
