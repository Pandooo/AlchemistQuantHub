---
name: gangtise-private
description: 通过 Gangtise Open API 读取终端个人私有数据（自选股股票池、微信群消息、我的会议、录音速记、AI云盘等），结果可落盘 CSV/md，便于衔接 gangtise-data、gangtise-file 等技能。仅可访问当前授权用户本人数据。
version: 1.6.6
source:
  name: Gangtise
  url: https://open-platform.gangtise.com/
metadata:
  openclaw:
    requires:
      env:
        - GTS_ACCESS_KEY
        - GTS_SECRET_KEY
      config:
        - path: scripts/.authorization
          required: false
          description: 内容为 {"accessKey":"<ak>", "secretKey":"<sk>"}。与 GTS_ACCESS_KEY / GTS_SECRET_KEY 二选一；同时存在时以环境变量为准。
    envVars:
      - name: GTS_ACCESS_KEY
        required: true
        description: 与 GTS_SECRET_KEY 一起换取临时 authorization
      - name: GTS_SECRET_KEY
        required: true
        description: 与 GTS_ACCESS_KEY 一起换取临时 authorization
  homepage: https://open-platform.gangtise.com/
  latestVersionUrl: https://gts-download.obs.cn-east-3.myhuaweicloud.com/skills/gangtise-private.zip
---

# 个人数据检索

## 概览

| 脚本 | 能力 |
|------|------|
| `scripts/stockpool.py` | 自选股股票池列表 + 池内证券（`search` / `get` / `combine`） |
| `scripts/wechat_message.py` | 微信群消息：`search` / `get` / `combine`（默认） |
| `scripts/private_meeting.py` | 我的会议：列表 + 下载 ASR/速记，`search` / `get` / `combine`（默认） |
| `scripts/private_record.py` | 录音速记：列表 + 下载原始/ASR/速记，`search` / `get` / `combine`（默认） |
| `scripts/private_cloud.py` | AI 云盘：列表 + 下载文件，`search` / `get` / `combine`（默认） |

结果由 `scripts/utils.py` 的 `format_response` 写入 `workspace/gangtise/` 下对应子目录：

- **股票池**：始终保存 **CSV**（`stockpool/`）。
- **群消息**：默认在回复中展示摘要；设置环境变量 **`GTS_SAVE_FILE=True`** 时另存 **md/json**（`wechat_message/`），与 `gangtise-file` 行为一致。

**与其它技能**：股票池导出的 `security_code` → `gangtise-data`；群消息为终端私有线索，与 `gangtise-file`（公开文件库）互补。

调用各脚本前，请阅读 **[references](./references/)** 中的参数说明。

## 使用说明

### 1. 自选股股票池

基于 **getPoolList** / **getStockList**；`-m` 三种模式（默认值：`combine`）：

| 模式 | 说明 |
|------|------|
| `combine` | **默认**：根据 `-k` 匹配股票池后拉证券，或者 `--all` 取全部股票池的证券 |
| `search` | 仅列出有哪些股票池，`-k` 可按名称/ID 过滤 |
| `get` | 按 `--pool-ids` 取特定股票池的证券；`--all` 取全部股票池的证券 |

```bash
python3 scripts/stockpool.py -k 自选股1
```

```bash
python3 scripts/stockpool.py -m search
```

```bash
python3 scripts/stockpool.py -m get --pool-ids 808477293,808477294
```

详见 [自选股股票池调用指导](./references/stockpool.md)。

### 2. 微信群消息

需已绑定并激活**群消息助理**且助理在群内。`-m` 三种模式（默认值：`combine`）：

| 模式 | 说明 |
|------|------|
| `combine` | **默认**：`-n` 查群ID使用的关键词，未传则拉全部可访问群的消息 |
| `search` | 仅按 `-n` 查群ID使用的关键词 |
| `get` | 按 `--group-ids` 取特定群的消息；`-k` 为消息内容关键词 |

```bash
python3 scripts/wechat_message.py -n "AI学习群" -k "半导体" -st 2026-03-01 -et 2026-03-31 -l 100
```

```bash
python3 scripts/wechat_message.py -m search -n "AI学习群,投研分享群"
```

```bash
python3 scripts/wechat_message.py -m get --group-ids YOUR_GROUP_ID -k "AI应用" -st 2026-03-01 -et 2026-03-31 -l 100
```

落盘（可选）：`export GTS_SAVE_FILE=True` 后，结果写入 `workspace/gangtise/wechat_message/`。

详见 [微信消息调用指导](./references/wechat_message.md)。

### 3. 我的会议

会议助理录制列表与内容下载。`-m` 三种模式（默认 `combine`）：

| 模式 | 说明 |
|------|------|
| `search` | 仅列会议（CSV） |
| `get` | 按 `--conference-ids` 下载 `asr` / `summary` |
| `combine` | 先列会；有 `--content-type` 时自动下载命中会议内容 |

```bash
python3 scripts/private_meeting.py -k "业绩" --category-list earningsCall --content-type both -l 10
```

```bash
python3 scripts/private_meeting.py -m search -k "AI" -st 2024-03-01 -et 2024-03-31 -l 30
```

```bash
python3 scripts/private_meeting.py -m get --conference-ids 4444816 --content-type summary
```

详见 [我的会议调用指导](./references/private_meeting.md)。

### 4. 录音速记（`private_record.py`）

终端录音速记资产，**不消耗积分**。`-m` 三种模式（默认 `combine`）：

| 模式 | 说明 |
|------|------|
| `search` | 仅列录音（CSV） |
| `get` | 按 `--record-ids` 下载 `original` / `asr` / `summary` |
| `combine` | 先检索；有 `--content-type` 时自动下载 |

```bash
python3 scripts/private_record.py -m search -k "晨会" -st 2024-04-01 -et 2024-04-30 -l 30
```

```bash
python3 scripts/private_record.py -m get --record-ids 49412 --content-type summary
```

```bash
python3 scripts/private_record.py -m combine -k "电子" --content-type both -l 10
```

详见 [录音速记调用指导](./references/private_record.md)。

### 5. AI 云盘（`private_cloud.py`）

终端 AI 云盘文件（不含对话/速记/翻译目录），**不消耗积分**。`-m` 三种模式（默认 `combine` 会下载）：

| 模式 | 说明 |
|------|------|
| `search` | 仅列文件（CSV） |
| `get` | 按 `--file-ids` 下载 |
| `combine` | 先检索再下载；`--no-download` 则仅列列表 |

```bash
python3 scripts/private_cloud.py -m search -k "部门文档" --file-type-list document -l 30
```

```bash
python3 scripts/private_cloud.py -m get --file-ids 49412
```

```bash
python3 scripts/private_cloud.py -m combine -k "研报" --space-type-list 租户云盘 -l 10
```

详见 [AI云盘调用指导](./references/private_cloud.md)。

## 与 gangtise-data 衔接示例

```bash
python3 scripts/stockpool.py -m get --all
python3 ../gangtise-data/scripts/quote.py \
  --securities-file workspace/gangtise/stockpool/stockpool_stocks_1.csv \
  -sd 2026-01-01 -ed 2026-05-18
```
