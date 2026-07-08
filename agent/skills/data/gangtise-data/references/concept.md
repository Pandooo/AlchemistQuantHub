# 题材指数 API（Open API · concept/info & concept/securities）

## 简介

通过 Gangtise Open API 查询**题材指数**的最新截面信息，脚本 **`scripts/concept.py`**。

覆盖两个接口：

| 接口 | 说明 | 积分 |
|------|------|------|
| `concept/info` | 题材定义、投资逻辑、行业空间、竞争格局、催化事件 | 50 积分/次（成功返回后） |
| `concept/securities` | 当前成分股列表（按分组展示，含重点个股标记与纳入理由） | 50 积分/次；**无成分股时不扣分** |

与其他 data 脚本不同，本脚本将结果**组装为 Markdown 文档**（非 CSV 宽表），便于直接阅读与引用。

## 参数

| 参数 | 必填 | 说明 |
|------|------|------|
| `-t` / `--type` | 否 | 查询类型，默认 **`all`**。可选：`info`（仅基本信息）、`securities`（仅成分股）、`all`（两者都查）。 |
| `-c` / `--concept-ids` | 否* | 题材指数 ID，逗号分隔，如 `121000130`。 |
| `-n` / `--concept-names` | 否* | 题材名称，逗号分隔，如 `机器人`。 |
| `--concepts-file` | 否* | CSV 须含列 **`concept_id` / `conceptId` / `concept_name` / `conceptName`** 之一。 |
| `--top` | 否 | 名称搜索返回条数上限，默认 **10**，最大 **10**（仅 `-n` 时生效）。 |

\* 须至少提供 `-c`、`--concept-names` 或 `--concepts-file` 之一。

## 题材指代

- 可直接传入 **conceptId**（如 `121000130`）。
- 可传入 **题材名称**（如 `机器人`）、拼音/首字母或分组名称。
- 本接口**仅返回最新截面**，不支持历史交易日回溯。

## 约束与说明

- `--type=all`（默认）时，对每个题材并发调用 info 与 securities 两个接口。
- 多题材批量查询时，每个题材独立请求；结果在 Markdown 中以 `---` 分隔。
- 成分股按接口返回顺序展示：分组按 `groupName` 字母序，组内重点个股（`isKey=true`）在前，再按证券代码升序。
- 部分字段（定义、投资逻辑、纳入理由等）若题材未配置，接口返回 `null`，对应 Markdown 章节会省略。

## 调用示例

```bash
# 默认：基本信息 + 成分股
python3 scripts/concept.py -n 机器人
```

```bash
# 按 conceptId 查询
python3 scripts/concept.py -c 121000130
```

```bash
# 仅查基本信息（投资逻辑、催化事件等）
python3 scripts/concept.py -n 机器人 --type info
```

```bash
# 仅查成分股
python3 scripts/concept.py -n 机器人 --type securities
```

```bash
# 批量查询
python3 scripts/concept.py -n 机器人,固态电池 --type all
```

```bash
python3 scripts/concept.py --concepts-file ./concepts.csv
```

## 返回说明

- **成功**：在 `workspace/gangtise/concept/`（或当前环境解析出的 gangtise 工作目录下）生成 **`concept_*.md`**；终端返回文案中含文件绝对路径及完整 Markdown 正文。
- **失败**：如未配置授权、题材无法解析、接口错误等，返回错误说明字符串。

## 返回数据示例（Markdown 结构）

```markdown
# 机器人（121000130）

## 题材定义
机器人是人工替代与具身智能的核心载体……

## 投资逻辑
需求刚性：全球老龄化、用工荒……

## 行业空间
全球
2025 年：约150-180 亿元人民币……

## 竞争格局
行业0-1阶段，中美主导……

## 催化事件
- 2026-12-01：小鹏预计26年Q4量产高阶人形机器人
- 2026-07-01：预期宇树科技实现上市

## 成分股（共 121 只）

### 灵巧手
- **雷赛智能**（002979.SZ，重点）：特斯拉 Optimus 灵巧手核心供应商……
- 隆盛科技（300680.SZ）

### 丝杠
- **北特科技**（603009.SH，重点）：行星滚柱丝杠量产领先……
```

- 重点个股以 **加粗** 标注，并在括号中注明「重点」。
- 有纳入理由时在冒号后展示；未配置则仅列证券名称与代码。
