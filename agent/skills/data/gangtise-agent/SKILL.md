---
name: gangtise-agent
description: >
  通过 Gangtise Agent OpenAPI 统一拉取 Markdown 投研文本，面向「快速可读、少跳转」的研究与问答场景。
  各 Agent 能力概览：one-pager（公司一页通，单票核心要素与结论浓缩）；
  investment-logic（投资逻辑，主线叙事与关键假设）；
  peer-comparison（同业对比，竞争格局与可比公司差异）；
  earnings-review（绩点评，财报期业绩解读；需 getId 后轮询 getContent，最长约 600s）；
  viewpoint-debate（观点 PK，对给定观点的正反辨析与论据组织；同样异步轮询）；
  theme-tracking（主题跟踪，晨报/晚报式产业链与主题脉络）；
  research-outline（调研提纲，公司调研问题与访谈框架）；
  stock-one-line-summary（个股一句话总结，A 股/港股单票或全市场最新一句话投研摘要）；
  hot-topic-list（热点话题报告列表，按日期与报告类型分页拉取结构化热点，输出为多级 Markdown；核心标的为表格）；
  security-clue-list（投研线索列表，按证券/行业+时间范围提取研报、电话会议、公告、观点等结构化线索，输出为 Markdown 表格）。
  返回多为可直接引用的结论文本，适合纪要、速览、投研助理与 Agent 编排中的事实与观点补充。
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
          description: 用于配置ak/sk, 内容为{"accessKey":"<ak>", "secretKey":"<sk>"}。与GTS_ACCESS_KEY和GTS_SECRET_KEY使用其一即可。如果同时存在，则以GTS_ACCESS_KEY和GTS_SECRET_KEY为准，建议环境变量配置不成功时使用文件配置。
    envVars:
      - name: GTS_ACCESS_KEY
        required: true
        description: 用于和GTS_SECRET_KEY一起获取临时 authorization，推荐使用环境变量配置
      - name: GTS_SECRET_KEY
        required: true
        description: 用于和GTS_ACCESS_KEY一起获取临时 authorization，推荐使用环境变量配置
  homepage: https://open-platform.gangtise.com/ # 用于申请账号，审核后获取ak/sk
  latestVersionUrl: https://gts-download.obs.cn-east-3.myhuaweicloud.com/skills/gangtise-agent.zip
---

# Agent 接口调用

## 概览

本技能通过 `scripts/agents.py` 调用通用 Agent 接口；`hot-topic-list` 与 `security-clue-list` 为独立脚本调用（参数差异较大）。

支持接口：

- `stock-one-pager`：公司一页通
- `investment-logic`：投资逻辑
- `peer-comparison`：同业对比
- `earnings-review`：绩点评（自动串联 getId + 轮询 getContent，最长 600s）
- `viewpoint-debate`：观点 PK（自动串联 getId + 轮询 getContent，最长 600s）
- `theme-tracking`：主题跟踪（晨报/晚报）
- `research-outline`：公司调研提纲
- `stock-one-line-summary`：个股一句话总结（A 股/港股；支持批量证券或 `aShares` / `hkStocks` 全市场）
- `hot-topic-list`：热点话题报告（早报/午报/盘中快报/晚报等，分页与多维筛选，结构化话题与可选标的/精读）
- `security-clue-list`：投研线索列表（按证券/行业查询，支持时间与来源筛选，分页最大 500）

## 统一脚本

`scripts/agents.py`

`scripts/hot_topic.py`（仅 `hot-topic-list`）

`scripts/security_clue.py`（仅 `security-clue-list`）

## 参数说明

### `scripts/agents.py`

| 参数 | 必填 | 说明 |
|------|------|------|
| `-a` / `--agent-type` | 是 | 接口类型，见上方枚举。`earnings-review` 与 `viewpoint-debate` 会自动串联 getId + 轮询 getContent（最长 600s）。 |
| `--security` | 条件必填 | 单个证券名称或代码（如 `600519.SH`）。用于 `stock-one-pager`、`investment-logic`、`peer-comparison`、`research-outline`、`earnings-review`、`stock-one-line-summary`。 |
| `--securities` | 条件必填 | 多个证券名称或代码，逗号分隔（如 `贵州茅台,比亚迪`）；与 `--security` 可同时使用并去重合并。用于同上需证券的 agent 类型。`stock-one-line-summary` 另支持全市场标识 `aShares`（全部 A 股）或 `hkStocks`（全部港股），不可与具体证券混传。 |
| `-p` / `--period` | 条件必填 | 报告期（如 `2026q3`）。仅用于 `earnings-review`。 |
| `-d` / `--data-id` | 否 | 保留参数，当前无对外场景。 |
| `--viewpoint` | 条件必填 | 观点文本（最长 1000 字）。仅用于 `viewpoint-debate`。 |
| `-t` / `--theme-id` | 条件必填 | 主题 ID 或中文主题名。仅用于 `theme-tracking`。 |
| `--date` | 条件必填 | 查询日期（`yyyy-MM-dd`）。仅用于 `theme-tracking`。 |
| `--type` | 条件必填 | 资讯类型（`morning`/`night`，支持逗号分隔多选）。仅用于 `theme-tracking`。 |

### `scripts/hot_topic.py`
| 参数 | 必填 | 说明 |
|------|------|------|
| `--page-from` | 否 | 分页起始偏移，默认 `0`。 |
| `--page-size` | 否 | 分页条数，默认 `500`，最大 `500`。 |
| `-sd` / `--start-date` | 否 | 开始日期，支持 `yyyy-MM-dd`。 |
| `-ed` / `--end-date` | 否 | 结束日期，支持 `yyyy-MM-dd`。 |
| `--hot-category` | 否 | 热点类型，逗号分隔：`morning`、`noon`、`afternoon`、`evening`。 |
| `--with-securities` | 否 | 是否包含相关证券。 |
| `--with-close-reading` | 否 | 是否包含精读。 |

### `scripts/security_clue.py`

| 参数 | 必填 | 说明 |
|------|------|------|
| `--page-from` | 否 | 分页起始偏移，默认 `0`。 |
| `--page-size` | 否 | 分页条数，默认 `500`，最大 `500`。 |
| `-st` / `--start-time` | 否 | 开始时间，支持 `yyyy-MM-dd` 或 `yyyy-MM-dd HH:mm:ss`。 |
| `-et` / `--end-time` | 否 | 结束时间，支持 `yyyy-MM-dd` 或 `yyyy-MM-dd HH:mm:ss`。 |
| `-q` / `--query-mode` | 是 | 查询方式：`bySecurity`（按证券）或 `byIndustry`（按行业）。 |
| `--securities` | 是 | 证券/行业名称或代码列表，逗号分隔；也可传 `all`。例如 `000001.SZ,000063.SH` 或 `888888.CI,999999.CI`。 |
| `--source` | 否 | 来源多选，逗号分隔：`researchReport`、`conference`、`announcement`、`view`。 |
| `-o` / `--output` | 否 | 结果保存路径。 |

## 示例

```bash
python3 scripts/agents.py -a stock-one-pager --security 贵州茅台
```

```bash
python3 scripts/agents.py -a stock-one-pager --securities 贵州茅台,比亚迪,宁德时代
```

```bash
python3 scripts/agents.py -a investment-logic --security 比亚迪
```

```bash
python3 scripts/agents.py -a peer-comparison --security ndsd
```

```bash
python3 scripts/agents.py -a earnings-review --security 宁德时代 --period 2025q3
```

```bash
python3 scripts/agents.py -a viewpoint-debate --viewpoint "飞天茅台的批价低点是1500元"
```

```bash
python3 scripts/agents.py -a theme-tracking -t 23600839952306231 --date 2026-01-01 --type morning,night
```

```bash
python3 scripts/agents.py -a theme-tracking -t 核电 --date 2026-04-01 --type morning,night
```

```bash
python3 scripts/agents.py -a research-outline --security 比亚迪
```

```bash
python3 scripts/agents.py -a stock-one-line-summary --securities 600183.SH,00700.HK
```

```bash
python3 scripts/agents.py -a stock-one-line-summary --securities aShares
```

```bash
python3 scripts/hot_topic.py --page-from 0 --page-size 5 -sd 2026-03-22 -ed 2026-03-27 --hot-category morning,noon,afternoon --with-securities --with-close-reading
```

```bash
python3 scripts/security_clue.py --page-from 0 --page-size 10 -q bySecurity --securities 贵州茅台,比亚迪
```

```bash
python3 scripts/security_clue.py --page-from 0 --page-size 10 -st "2026-01-01 00:00:00" -et "2026-03-23 23:59:59" -q byIndustry --securities 888888.CI,999999.CI --source conference,view
```
