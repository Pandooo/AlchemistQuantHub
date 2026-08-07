# agent/mcp — 自托管 MCP 服务

AQH 自研 MCP server 落点 (区别于 skills/plugins: 这里是为外部 agent 客户端
提供工具接口的常驻服务)。当前服务:

| 服务 | 入口 | 用途 |
|---|---|---|
| `aqh-obsidian` | `obsidian_data/server.py` | `.data/` Obsidian vault 全库语义检索 (Qwen3-Embedding-0.6B + numpy 索引), 支持 start/end 日期筛选 |

## aqh-obsidian (obsidian_data/)

- **语义检索**: `semantic_search(query, top_k, start_date, end_date, path_prefix)`
  — 日期为 YYYY-MM-DD 闭区间; **有日期语料** (weibo 文章 frontmatter
  `publish_time`、gangtise 报告「报告日期」) 按区间过滤, **无日期语料**
  (matrix/raw 等纯数据描述) 恒通过。
- **运维工具**: `index_status()` 查看状态; `rebuild_index(full=False)` 增量重建。
- **索引落点**: `.data/.index/obsidian/` (vectors.npy + meta.jsonl + manifest.json
  + file_cache/), 已在 `config/oss_sync.rclone-filter` 排除, 不入同步。
- **冻结选型**: `Qwen/Qwen3-Embedding-0.6B` (revision 97b0c614, dim=1024,
  normalize, float32) — 与 `factor/panyue/agent_market_research_training/config_v4.yaml`
  同一冻结合同; query 侧用 `prompt_name="query"`, document 侧无前缀。

## 运维

```bash
# 依赖 (首次): sentence-transformers 在可选 extra
# 注意须 --all-extras: uv sync --extra X 会卸载其它 extra 的包
uv sync --all-extras

# 预下载模型 (HF 缓存, 仅首次)
.venv/bin/python3 agent/mcp/obsidian_data/build_index.py --download

# 构建/增量重建索引
.venv/bin/python3 agent/mcp/obsidian_data/build_index.py            # 增量
.venv/bin/python3 agent/mcp/obsidian_data/build_index.py --full     # 全量

# MPS 挂起/并发 GPU 冲突时钉 CPU (默认自动 cuda>mps>cpu)
AQH_EMBED_DEVICE=cpu .venv/bin/python3 agent/mcp/obsidian_data/build_index.py

# 注册三侧 MCP 配置 (幂等; 改完需重启各 agent 会话)
.venv/bin/python3 agent/mcp/register.py --dry-run
.venv/bin/python3 agent/mcp/register.py
```

注册落点: `~/.qoder/mcp.json` / `~/.claude.json` (项目级, 与既有
`data-obsidian` 并存) / `~/.codex/config.toml`; 另在 `.claude/settings.local.json`
放行 `mcp__aqh-obsidian__*`。

## 分工 (与 data-obsidian 互补)

| 能力 | 服务 | 依赖 |
|---|---|---|
| 语义/向量检索 (本服务) | `aqh-obsidian` (stdio, 自托管) | 无 — 不需 Obsidian 运行 |
| wiki-link 图谱遍历 / tag / JsonLogic 元数据检索 | `data-obsidian` (Local REST API 插件) | Obsidian App 常驻 |

## 测试

`.venv/bin/pytest tests/test_mcp_obsidian_data.py` (chunking/日期过滤单测 +
stdio 冒烟, 冒烟需 embedding extra 与已构建索引)。
