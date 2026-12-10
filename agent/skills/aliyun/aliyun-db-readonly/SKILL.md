---
name: aliyun-db-readonly
description: 阿里云 PolarDB PostgreSQL 兼容业务库只读查询入口（已合并原 aqh-db-readonly 与 aliyunDB）。支持在 quant02 经只读角色查询 gild_normal_quant（聚源）、gogoal_normal_quant（朝阳永续）、mkt_normal_quant，核对表结构、中文编码与受限只读 SQL，同时保留跨平台并发 hub 工具 pgq.py。触发词：/auto-aliyun:aliyun-db-readonly、PolarDB、查聚源库、查朝阳永续库、只读 SQL。
---

# aliyun-db-readonly — 阿里云 PolarDB 只读数据库查询

> 已合并原 `aqh-db-readonly` 与 `aliyunDB`（原 `pgq.py` 位于本目录 `scripts/pgq.py`）。表结构与业务字段语义查询请先配合 `auto-data` 的 [[agent/skills/data/gild/SKILL.md|gild]] / [[agent/skills/data/gogoal/SKILL.md|gogoal]] 离线数据字典。

## 一、实例与三库拓扑（2026-12-10 实测）

| 项目 | 口径 |
|---|---|
| 内网端点 | `pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com:1521`（仅阿里云 VPC 内网 `quant01`/`quant02` 可达） |
| 引擎与编码 | PolarDB PostgreSQL 14.22 兼容，UTF-8（端口 1521 非 Oracle） |
| 三库只读账号（隔离，不可跨库） | `gild_normal_quant`（`gild_readuser`）、`gogoal_normal_quant`（`gogoal_readuser`）、`mkt_normal_quant`（`mkt_readuser`） |
| TLS | 历史实测不支持 TLS；获批内网访问时显式 `sslmode=disable` |
| 凭据落点 | 本机 gitignored `config/settings.yaml#data_sources.{gild,gogoal,mkt}.aliyun_pg`（URL 密码中 `@` 转义为 `%40`；**严禁在文档/日志/对话中输出明文密码**） |

- 权限检查参考脚本：[safety-check.sql](safety-check.sql) · 详细参考：[reference.md](reference.md) · 示例：[examples.md](examples.md)。

## 二、两种查询方式

### 方式 A：在 `quant02` 直接使用 Python `psycopg` / `psql`（默认首选）

在 `quant02` 经 [[agent/skills/aliyun/aliyun-access/SKILL.md|aliyun-access]] 运行只读脚本或 `psql -X -W`，**必须同时附加只读事务与超时保护**：

```bash
# psql 只读示例（密码交互输入，不落命令行或历史）
PSQL_HISTORY=/dev/null psql -X -W -v ON_ERROR_STOP=1 -P pager=off \
  "host=pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com port=1521 dbname=gild_normal_quant user=gild_readuser connect_timeout=10 sslmode=disable options='-c default_transaction_read_only=on -c statement_timeout=60000 -c lock_timeout=3000'"
```

Python `psycopg` 连接必设 `options="-c default_transaction_read_only=on -c statement_timeout=300000"` 及 `conn.read_only = True`，查完立即关闭连接，禁止长挂空闲连接。

### 方式 B：跨平台并发 hub 查询（`access.py db` / `scripts/pgq.py`）

```bash
python3 agent/skills/aliyun/access.py db status
python3 agent/skills/aliyun/access.py db q --db gild --action tables
python3 agent/skills/aliyun/access.py db q --db gild --action describe --table secumain --limit 5
python3 agent/skills/aliyun/access.py db q --db gild --action sql --sql 'SELECT secucode, chiname FROM public.secumain LIMIT 5'
```

## 三、红线纪律

1. **禁止写入、DDL、`COPY`、试写与无条件全表扫描**：查表先看估算行数与字段注释，查样本必加日期/证券条件与 `LIMIT`。
2. **禁止借用供数账号**：不得使用 `gild`/`quant` 供数账号，不得越权提权。
3. **只做探索或供 `aliyun-data-build` 构建标准数据**：遵循 P3，严禁在 `factor.py` / `strategy.py` 中直接连库消费业务表；需构建标准数据时路由至 [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]。
