# 微信消息 API（Open API · wechatgroupmsg）

## 简介

脚本 **`scripts/wechat_message.py`** 调用 Gangtise **open-vault** 接口（需已绑定并激活群消息助理且助理在群内）：

- **chatroomId**：按群名称查 **群 ID**（`search` / `combine` 第一步）。
- **list**：分页拉取**群消息**（`get` / `combine` 第二步）。

域名默认：`https://open.gangtise.com/application/open-vault`（可用环境变量 `GANGTISE_VAULT_DOMAIN` 覆盖）。**不消耗积分**（以服务端为准）。

## 模式（`-m` / `--mode`）

| 模式 | 说明 |
|------|------|
| `search` | 仅查微信群 ID 列表（`wechat_chatroom_*.md` 落盘）。 |
| `get` | 仅拉群消息；可用 `--group-ids` 限定群，`-k` 为消息关键词。 |
| `combine` | **默认**：有 `-n` 时先查群 ID 再拉消息；有 `--group-ids` 则跳过查群；均未传则在全部可访问群内拉消息。 |

## 参数

| 参数 | 说明 |
|------|------|
| `-m` / `--mode` | `search` \| `get` \| `combine`（默认 `combine`）。 |
| `-n` / `--room-name` | 群名称，逗号分隔（`search` / `combine` → `roomName`）。 |
| `-k` / `--keyword` | `search`：未传 `-n` 时作群名，或与 `-n` 并用作群列表过滤；`get`/`combine`：**消息内容**关键词。 |
| `-l` / `--limit` | `search`/`combine`：最多使用群数（默认 50）；`get`/`combine`：最多消息条数（默认 500）。 |
| `-st` / `-et` | 消息时间范围（仅 `get`/`combine`）。 |
| `--group-ids` | 群 ID，逗号分隔（`get`/`combine`，可跳过查群）。 |
| `--categories` | `text`,`image`,`documents`,`url`。 |
| `--tags` | 标签代码或中文（如 `路演`→`roadShow`）。 |
| `--page-from` / `--page-size` | 分页；`page-size` 最大 50。 |
| `-o` / `--output` | 指定保存路径（需 `GTS_SAVE_FILE=True`）。 |

## 调用示例

```bash
# 仅查群 ID
python3 scripts/wechat_message.py -m search -n "AI学习群,投研分享群"
```

```bash
python3 scripts/wechat_message.py -m search -k 投研
```

```bash
# 已知群 ID，直接拉消息
python3 scripts/wechat_message.py -m get --group-ids id1,id2 -k "半导体" -st 2024-03-01 -et 2024-03-31 -l 100
```

```bash
# 先按群名查 ID，再拉消息（默认 combine）
python3 scripts/wechat_message.py -m combine -n "AI学习群" -k "AI应用" -st 2024-03-01 -et 2024-03-31 -l 100
```

```bash
# 不指定群、不设关键词，拉取默认可访问群内的最近消息（受 -l 等限制）
python3 scripts/wechat_message.py -m get -l 50
```

```bash
# 仅在全部可访问群内按关键词搜消息
python3 scripts/wechat_message.py -m combine -k "业绩" -l 50
```

## 返回说明

- **成功（search）**：`workspace/gangtise/wechat_message/wechat_chatroom_*.md`（或内联展示）。
- **成功（get）**：`wechat_message_*.md`。
- **成功（combine）**：通常同时生成 **群列表** 与 **群消息** 两份结果。
- 设置 `GTS_SAVE_FILE=True` 时落盘 md/json；股票池类 CSV 逻辑不适用本脚本。
