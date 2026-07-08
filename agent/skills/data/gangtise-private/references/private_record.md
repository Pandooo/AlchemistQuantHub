# 录音速记 API（Open API · record）

## 简介

脚本 **`scripts/private_record.py`** 对接 Gangtise 终端**录音速记**数据（**不消耗积分**）：

- **getList**：分页检索录音列表，返回 `recordId` 及元信息。
- **download/file**：按 `recordId` + `contentType` 下载 **原始文件 / 语音识别 / AI 速记**。

## 模式（`-m` / `--mode`）

| 模式 | 说明 |
|------|------|
| `search` | 仅列录音，落盘 `private_record_list_*.csv`。 |
| `get` | 按 `--record-ids` 下载；须提供录音 ID。 |
| `combine` | **默认**：先检索；若指定 `--content-type` 则对命中录音自动下载。 |

筛选参数均可选；`combine` 未传 `--content-type` 时仅列列表。

## 参数

| 参数 | 说明 |
|------|------|
| `-k` / `--keyword` | 录音标题关键词。 |
| `-st` / `-et` | 文件**创建时间**（`yyyy-MM-dd` 可自动补全时分秒）。 |
| `--category-list` | `upload` `link` `mobile` `gtNote` `pc` `share`，或中文（上传文件、手机录音、与我分享等）。 |
| `--space-type-list` | `1` 我的速记、`2` 租户速记（可传中文）。 |
| `--content-type` | `original` / `asr` / `summary` / `both`（asr+summary）/ `all`（original+asr+summary）。 |
| `--record-ids` | 录音 ID（`get`）。 |
| `--record-ids-file` | CSV 含 `record_id` 列（`get`）。 |
| `-l` / `--limit` | 列表/下载条数上限（默认 100）。 |

**注意**：`category=share`（与我分享）的录音**无法下载 original** 原始文件。

## 调用示例

```bash
python3 scripts/private_record.py -m search -k "晨会" -st 2024-04-01 -et 2024-04-30 -l 30
```

```bash
python3 scripts/private_record.py -m get --record-ids 49412 --content-type summary
```

```bash
python3 scripts/private_record.py -m get --record-ids 49412,49413 --content-type asr,summary
```

```bash
python3 scripts/private_record.py -m combine -k "电子" --category-list upload,mobile --content-type summary -l 10
```

```bash
python3 scripts/private_record.py -l 20
```

## 返回说明

- **列表 CSV 列**：`record_id`, `title`, `create_time`, `category`, `record_duration`, `record_size`, `url`, `space_type`, `uploader`
- **下载内容**：`workspace/gangtise/private_record/private_record_content_*.md`（`GTS_SAVE_FILE=True` 时；否则在回复中展示）
- **原始文件**为二进制时，文案中提示字节大小，不内嵌全文
