# 我的会议 API（Open API · my-conference）

## 简介

脚本 **`scripts/private_meeting.py`** 对接 Gangtise **会议助理**录制的个人会议：

- **getList**：分页检索会议列表，返回 `conferenceId` 及元信息（约 **0.5 积分/条**）。
- **download/file**：按 `conferenceId` 下载 **语音识别（asr）** 或 **AI 速记（summary）**（约 **5 积分/篇**；asr+summary 各计一次）。

## 模式（`-m` / `--mode`）

| 模式 | 说明 |
|------|------|
| `search` | 仅列会议，落盘 `private_meeting_list_*.csv`。 |
| `get` | 按 `--conference-ids` 下载内容；须提供会议 ID。 |
| `combine` | **默认**：先按条件列会议；若指定 `--content-type` 则对命中会议自动下载。 |

`search` / `combine` 的筛选参数均为可选；`combine` 未传 `--content-type` 时等同只列会。

## 参数

| 参数 | 说明 |
|------|------|
| `-k` / `--keyword` | 会议标题关键词。 |
| `-st` / `-et` | 会议**创建时间**范围（日期可只传 `yyyy-MM-dd`）。 |
| `--securities` | 证券代码，逗号分隔，如 `000001.SZ`。 |
| `--institutions` | 牵头机构 ID，逗号分隔。 |
| `--research-areas` | 研究方向 ID，逗号分隔。 |
| `--category-list` | 会议类别：`earningsCall` 等，或中文（业绩会、策略会…）。 |
| `--content-type` | `asr` / `summary` / `both`（`get` 默认 `summary`）。 |
| `--conference-ids` | 会议 ID（`get`）。 |
| `--conference-ids-file` | CSV 含 `conference_id` 列（`get`）。 |
| `-l` / `--limit` | 最多列出/参与下载的会议条数（默认 100）。 |
| `--page-from` / `--page-size` | 分页，`page-size` 最大 50。 |

## 调用示例

```bash
python3 scripts/private_meeting.py -m search -k "AI" -st 2024-01-01 -et 2024-12-31 -l 30
```

```bash
python3 scripts/private_meeting.py -m get --conference-ids 4444816 --content-type summary
```

```bash
python3 scripts/private_meeting.py -m get --conference-ids 4444816,43319 --content-type both
```

```bash
python3 scripts/private_meeting.py -m combine -k "业绩" --category-list earningsCall --content-type summary -l 10
```

```bash
python3 scripts/private_meeting.py -l 20
```

## 返回说明

- **列表**：`workspace/gangtise/private_meeting/private_meeting_list_*.csv`
- **下载内容**：`private_meeting_content_*.md`（`GTS_SAVE_FILE=True` 时落盘；否则在回复中展示）
- 列：`conference_id`, `title`, `publish_time`, `category`, `institution_*`, `security_*`, `research_area_*`, `guest`

## 权限

试用账号一般仅近 **1 个月** 数据；正式账号以购买服务为准。
