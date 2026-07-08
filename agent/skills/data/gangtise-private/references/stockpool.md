# 自选股股票池 API（Open API · stock-pool）

## 简介

通过 Gangtise Open API 读取终端**自选股股票池**列表及池内证券明细。脚本 **`scripts/stockpool.py`**。

- **getPoolList**：当前用户全部股票池 `poolId` / `poolName`（**不消耗积分**）。
- **getStockList**：按 `poolIdList` 取 `securityCode` / `securityName`（**不消耗积分**）；`["all"]` 为全部池合并去重证券。

## 参数

| 参数 | 必填 | 说明 |
|------|------|------|
| `-m` / `--mode` | 否 | `search` \| `get` \| `combine`（默认 `combine`）。 |
| `-k` / `--keyword` | 视模式 | 股票池名称或 ID 子串过滤（`search` / `combine`）。 |
| `-l` / `--limit` | 否 | `search` / `combine` 参与处理的股票池数量上限（默认 100）。 |
| `--pool-ids` | 视模式 | 逗号分隔池 ID（`get`）。 |
| `--pool-ids-file` | 视模式 | CSV 含 `pool_id` 或 `poolId`（`get`）。 |
| `--all` | 否 | `get` / `combine` 使用 `poolIdList=["all"]`。 |

\* `mode=get` 时须 `--pool-ids`、`--pool-ids-file` 或 `--all` 之一。

## 模式说明

| 模式 | 接口 | 说明 |
|------|------|------|
| `search` | getPoolList | 仅列股票池，可 `-k` 过滤。 |
| `get` | getStockList | 按 ID 或 `--all` 取证券。 |
| `combine` | 两者 | 先匹配池再取证券（默认）。 |

## 调用示例

```bash
python3 scripts/stockpool.py -m search
```

```bash
python3 scripts/stockpool.py -m search -k 自选股 -l 20
```

```bash
python3 scripts/stockpool.py -m get --pool-ids 808477293,808477294
```

```bash
python3 scripts/stockpool.py -m get --all
```

```bash
python3 scripts/stockpool.py -m combine -k 自选股1
```

## 返回说明

- **成功**：CSV 写入 `workspace/gangtise/stockpool/`（`stockpool_pools_*.csv`、`stockpool_stocks_*.csv`）。
- **列**：`pool_id`, `pool_name`；`security_code`, `security_name`（多池已按代码去重）。
- **失败**：未授权、无股票池、无匹配、池内无证券等。

## 与 gangtise-data 衔接

将 `stockpool_stocks_*.csv` 的 `security_code` 列传给 `gangtise-data` 的 `--securities-file` 拉行情、财务等。