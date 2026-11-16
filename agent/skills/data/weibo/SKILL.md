---
name: weibo
description: 微博 (Weibo) 头条文章数据运维工具。带登录 Cookie 抓取指定账号 article tab (头条文章) 列表与正文, 文字 + 图片 URL 以 markdown 落 .data/literature/docs/weibo/ (文献型语料)。触发词：/auto-data:weibo、微博、weibo、头条文章。插件：auto-data。
argument-hint: [用户意图描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "微博登录 Cookie (SUB/SUBP), 由用户当次会话提供 — 不落盘/不写日志/不进 git"
  - "网络可达 weibo.com / card.weibo.com"
  - "Python 依赖: requests / beautifulsoup4 / lxml"
produces:
  - ".data/literature/docs/weibo/<author>/index.jsonl (列表 + 抓取状态清单)"
  - ".data/literature/docs/weibo/<author>/articles/*.md (frontmatter + 正文 markdown, 图片为 URL 外链)"
  - ".data/literature/docs/weibo/README.md + FIELD_INDEX.md + <author>/README.md (harness 文档)"
  - "(用户要求落图时) .data/static/weibo/<uid>/<pid>.<ext> + .data/weibo_cache/<数据集>/images.jsonl (fetch_images.py)"
---

# /auto-data:weibo — 微博头条文章数据运维

## ⚠ 硬约束

1. **Cookie 纪律**: 匿名接口全部被拦 (432/403/302), 必须用户提供登录 Cookie; Cookie 只经 `WEIBO_COOKIE` 环境变量或 `--cookie` 参数传入, **禁止写入任何文件/日志/代码/git**。
2. **频率纪律**: 每请求间隔 2-5s 随机抖动; 429/432/403 退避重试 ≤3 次后记 failed 继续, 不暴力重试。
3. **范围纪律**: 只抓 article tab (头条文章), 不抓普通微博/长微博 (除非用户显式扩范围)。
4. **产物纪律**: 默认图片只保留 URL 外链 (`![](https://...)`); 正文不做语义清洗, 保持源文。
   **用户显式要求落图时** (2026-11-16 起, 首例 @波浪理论学习): 图片二进制落 `.data/static/weibo/<uid>/<pid>.<ext>`
   (NAS 唯一副本), 博文落 `.data/weibo_cache/<数据集>/`, 用 `scripts/fetch_images.py` (幂等续跑, 清单含 sha256);
   普通微博流 (非头条文章) 一律落 weibo_cache, 不落 literature。
5. **Cookie 过期处置**: 批量中遇 login gate 立即停下, 告知用户更新 Cookie, 用 `--only-failed` 续跑。

## 用途

抓取指定微博账号的全部历史头条文章, 落 literature 文档层供后续研究 (宏观叙事/语料类; 文献型语料由 LLM 直接消费, 不属 P3 raw/matrix/cache 三层)。当前已接入账号:

| author | uid | 说明 |
|---|---|---|
| Degg_GlobalMacroFin | 2453509265 | 宏观研究长文 |

## 用法

```bash
# 0. 用户提供 Cookie 后 (当次会话, 勿落盘):
export WEIBO_COOKIE='SUB=...; SUBP=...; XSRF-TOKEN=...; ...'

# 1. 探测列表 endpoint (新账号/接口变更时先跑)
.venv/bin/python3 agent/skills/data/weibo/scripts/list_articles.py --probe

# 2. 抓列表 (增量, index.jsonl 去重)
.venv/bin/python3 agent/skills/data/weibo/scripts/list_articles.py --uid 2453509265

# 3. 抓正文 (断点续传; --limit N 试跑; --only-failed 重试失败)
.venv/bin/python3 agent/skills/data/weibo/scripts/fetch_articles.py --limit 3
.venv/bin/python3 agent/skills/data/weibo/scripts/fetch_articles.py

# 4. (用户要求落图时) 图片落 .data/static/weibo/<uid>/, 清单写回数据集目录; 无需 Cookie, 幂等续跑,
#    wx1..wx4 镜像节点自动轮换, 失败回退 960 宽图
.venv/bin/python3 agent/skills/data/weibo/scripts/fetch_images.py --dataset-dir .data/weibo_cache/<数据集> --uid <uid>
```

## 产物结构

```
.data/literature/docs/weibo/<author>/
├── index.jsonl     # 每行: article_id/title/publish_time/source_url/status(pending|done|failed)/file/error
└── articles/
    └── YYYY-MM-DD_<article_id>_<slug>.md   # frontmatter(article_id/title/author/uid/publish_time/source_url/capture_ts) + 正文
```

## 上下游

- 上游: 用户提供 Cookie; 微博 web 接口 (列表候选 endpoint 见 `scripts/list_articles.py` LIST_ENDPOINTS, 以 `--probe` 实测为准)
- 下游: 文献型语料, LLM 直接消费 (同 literature 的 gangtise/manual, P3 豁免); 语义检索经 `aqh-obsidian` MCP (agent/mcp/obsidian_data), frontmatter `publish_time` 支持日期筛选
- harness: `.data/literature/docs/weibo/README.md` (源级) / `FIELD_INDEX.md` / `<author>/README.md` (数据集级)
