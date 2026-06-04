# data-pipeline-update plan contract

当用户要求完整更新计划、任务需要 resume/status 支持，或本轮 raw/matrix 更新影响多个 matrix/factor/strategy 分支时，读取本参考。

## Plan 对象

```json
{
  "plan_id": "data-pipeline-update__YYYYMMDD_HHMMSS",
  "mode": "plan|run|resume|status",
  "trigger": {
    "kind": "raw|matrix|mixed",
    "source": "manual|hook|cron|plugin|user",
    "since": "YYYY-MM-DD|null"
  },
  "scan_summary": {
    "mode": "global|targeted",
    "matrix_total": 0,
    "ok": 0,
    "stale": 0,
    "metadata": 0,
    "top_stale_raw": []
  },
  "changed_raw": [],
  "changed_matrix": [],
  "nodes": [],
  "temp_matrix_nodes": [],
  "edges": [],
  "layers": [],
  "parallelism": {
    "requested_j": 1,
    "effective_j": 1,
    "reason": "serial default"
  },
  "acceptance": {
    "matrix_align": "pending",
    "dq": "pending",
    "state_index": "pending"
  }
}
```

## Node 字段

```json
{
  "id": "matrix:ricequant_cn_eq_stock_quote_1d_close",
  "type": "raw|matrix|temp_matrix|factor|strategy|align|dq|state_index",
  "code": "实体代码",
  "action": "noop|matrix_build|matrix_incremental|matrix_rebuild|temp_matrix_update|factor_update|strategy_update|align|dq|state_rebuild",
  "status": "planned|running|done|skipped|blocked|failed",
  "contract_status": "auto_ready|derived_auto_ready|contract_candidate|blocked_custom_builder|blocked_contract_missing|owner_pipeline|null",
  "contract_id": "raw-to-matrix-build-registry id|null",
  "runner": "确定性执行入口或 pending 标记",
  "build_spec": {
    "raw_dataset": "data/registry.yaml dataset id|null",
    "raw_path": ".data/raw/...",
    "form": "OV|OTV|OOTV|OTTV|OTIV|null",
    "loader": {},
    "fields_spec": {},
    "md_meta": {}
  },
  "reason": "",
  "previous_watermark": "YYYY-MM-DD|null",
  "current_watermark": "YYYY-MM-DD|null",
  "target_watermark": "YYYY-MM-DD|null",
  "command": "",
  "artifacts": [],
  "blockers": [],
  "ask_required": false
}
```

## Edge 字段

```json
{
  "from": "matrix:...",
  "to": "factor:...",
  "dep_type": "raw_to_matrix|matrix_to_temp_matrix|matrix_to_factor|temp_matrix_to_factor|factor_to_factor|matrix_to_strategy|temp_matrix_to_strategy|factor_to_strategy|validation"
}
```

## 状态规则

| status | 含义 |
|---|---|
| `planned` | 上游节点完成后可以执行 |
| `running` | 当前节点正在执行 |
| `done` | 产物与水位已通过本地验收 |
| `skipped` | 没有新增水位，或计划明确跳过 |
| `blocked` | 需要用户决策、缺数据、缺 artifact 或缺 runner |
| `failed` | 命令失败；依赖该节点的下游不得继续执行 |

## 不变量

1. 节点只能在所有上游边为 `done` 或 `skipped` 后执行。
2. `matrix_*` 节点必须在 `artifacts` 中引用 matrix `.md` 元数据路径。
3. `factor_update` 节点必须引用 `factor-standard plan/status/state` 结果。
4. `strategy_update` 节点必须引用 strategy StateIndex entity 和 runner 入口；若 runner 不存在，使用 `blocked_strategy_runner_pending`。
5. 每个 `run` plan 都必须包含 `align`、`dq` 和 `state_rebuild` 节点，即使本轮没有数据节点发生写入。
6. `temp_matrix_update` 节点必须引用 owner `runner`/`rebuild_hint`; 不允许把 temp 写入 `.data/matrix` 或使用 raw_to_matrix data pipeline 执行。
