---
name: aqh-db-readonly
description: 指导团队成员通过本人 CPU 账号和管理员发放的个人只读数据库角色访问阿里云 PolarDB PostgreSQL 兼容业务库 gild_normal_quant、gogoal_normal_quant，检查身份与有效权限、查看表结构并执行受限只读查询。适用于只读用户访问、查库、查表、SecuMain 和中文编码排查；不使用供数账号、不开户、不授予权限、不执行写入或全库导出。
---

# 只读数据库用户访问（同事共享版）

版本：1.0.0，仅限内部分享。将完整 `aqh-db-readonly` 文件夹放到本人 `~/.qoder/skills/` 或项目 `.qoder/skills/`。可要求“使用 aqh-db-readonly 检查我的只读账号”。本包不附密码、数据库驱动、作者的查询 hub 或连接会话。

## 已知事实与必要条件

| 项目 | 口径 |
|---|---|
| 内网端点 | `pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com:1521` |
| 协议 | PolarDB，PostgreSQL 兼容；端口 1521 不代表 Oracle |
| 业务库 | `gild_normal_quant`（聚源）、`gogoal_normal_quant`（朝阳永续） |
| 网络 | 需本人已授权的内网 CPU 连接，不能从公网直接访问 |
| 个人只读账号 | 名称、是否已发放、两库授权和表范围尚未核实，必须向管理员确认 |
| TLS | 历史探测该端点不支持 TLS；当前状态与允许的安全连接方式须管理员确认 |

`gild`、`quant` 是既有供数/同步账号，不能作为个人只读角色的默认选择；CPU 用户名也不自动等于数据库用户名。没有本人只读账号则停止并提出申请，不借用服务账号，不自动创建角色或改权限。

先复用本人 CPU 会话并确认 `hostname`、`id`；连接方法见配套 `aqh-aliyun-access` 或本人授权客户端。本机/远端客户端是否存在须现场检查，不通过 sudo 自动装包。

- 连接与权限细节见 [reference.md](reference.md)。
- 交互式 psql、表结构和样本示例见 [examples.md](examples.md)。
- 可选权限元数据检查文件见 [safety-check.sql](safety-check.sql)，先读说明再由本人交互终端执行。

## 1. 建立本人只读连接

确认用户要查询的数据库、schema、表、字段、日期范围和最大行数。优先消费现有公共 Matrix/标准因子，直接查业务库不作为绕过平台数据治理的研究取数路径。

1. 在已授权 CPU shell 检查 `command -v psql`。没有客户端时请管理员提供可用客户端；不自行启动 root 查询 hub。
2. 以管理员确认的 TLS 模式连接，默认要求 `sslmode=verify-full`。若当前端点仍不支持 TLS，则默认停止；只有管理员明确批准该内网端点的无 TLS 访问后，才使用 examples 中的兼容模式。不能静默降级为 `prefer`/`disable`，也不忽略证书错误。
3. 使用 `psql -X -W`，密码在本人终端交互输入；不放到连接 URI、PGPASSWORD、命令参数、聊天、共享配置或日志。不读取作者凭据文件。无安全交互能力时让用户完成连接。
4. 连接选项开启 `default_transaction_read_only=on`，默认 statement_timeout 30 秒、lock_timeout 3 秒；查询在 `BEGIN READ ONLY` 内执行，完成后 `ROLLBACK`。

## 2. 先检查权限，再读业务数据

先读取 safety-check.sql 的元数据检查结果，对照管理员发放的权限清单：
- `session_user`/`current_user` 是本人只读角色，连接到正确数据库。
- `default_transaction_read_only` 和当前 `transaction_read_only` 为 on。
- 不能具有 superuser、CREATEDB、CREATEROLE、REPLICATION 或 BYPASSRLS 属性；不能继承/可切换到写入或管理角色，也不能拥有业务对象。
- 只允许指定数据库的 CONNECT、指定 schema 的 USAGE 和批准表/视图的 SELECT。不应有永久写入、schema CREATE、库 CREATE 等权限；TEMP 权限及函数 EXECUTE 范围另由管理员审计。

检查出现越权迹象、有效写权限、错身份或无法确认继承角色时停止，不通过执行 INSERT/DDL 来“试写”。元数据自检不是完备权限证明：还需管理员审计对象所有权、可 SET ROLE 的成员关系、默认权限、PUBLIC 授权及 SECURITY DEFINER/扩展/外部函数等。

只读会话可被有权用户关闭，SQL 开头白名单也不能保证函数无副作用；数据库层最小授权才是主防线。不声称此 skill 能把有写权限的账号变成安全只读账号。

## 3. 小范围查询

先看结构与授权，明确字段及必要日期/证券条件。表名和字段名必须从已确认的元数据选择，不能拼接未经检查的用户输入。

```sql
BEGIN READ ONLY;
SELECT secucode, chiname
FROM public.secumain
WHERE secucode = '000001'
LIMIT 5;
ROLLBACK;
```

仅在本人获准访问 `gild_normal_quant.public.secumain` 且字段确认存在时使用此例。其他表按其真实结构改写；不要为修查询错误改变数据定义。

- 默认只取 5–20 行，加入选择性 WHERE；LIMIT 限制返回行数，不保证服务器只扫描少量数据。
- 禁止写入、DDL、COPY、SELECT INTO、锁定业务行、维护命令、调用未知函数、全库导出或未经授权的大表全扫。
- `EXPLAIN` 需确认语句和授权；不自动使用 `EXPLAIN ANALYZE`，它会真正执行查询。
- 不为编码检查默认跑整列扫描/count(*)；先 `SHOW server_encoding`、`SHOW client_encoding`，再看少量样本。
- 查询超时/报错后先 `ROLLBACK`，保留脱敏错误，不取消其他人的数据库会话、不重启共享 hub。

## 4. 收尾与交付

独立 psql 会话正常 `\q`；不关闭其他窗口共享的 SSH/hub。必要导出需单独确认字段、行数、敏感级别与本人保存路径，禁止默认留下完整业务数据。结果仅写本人 workspace，按团队保留策略清理本次敏感临时文件。

报告数据库、本人角色（不含密码）、已核实的授权范围、只读事务状态、查询条件、返回/截断行数、耗时和未完成检查。权限未实测就写“待管理员确认”，不能声称角色已部署或尚未部署。本包仅完成离线文档与结构验证，未对接收者账号做线上授权验收。

## 与 AQH 相关数据工具的分工

| 工具 / Skill | 目标库与方式 | 适用场景 |
|---|---|---|
| **本 skill (`aqh-db-readonly`)** | 阿里云 PolarDB (PG 兼容)，在 CPU shell 内用 `psql` + `safety-check.sql` | 核验本人只读角色权限、交互式小范围表结构/样本/编码排查 |
| **[aliyunDB](../aliyunDB/SKILL.md)** | 阿里云 PolarDB，经本地 `access.py db` + 远端并发 hub | 多窗口并发只读查询、结果落本地 UTF-8 文件 |
| **`auto-data:gild` / `auto-data:gogoal`** | 本地传统 Oracle 落地库数据字典与搬运脚本 | 本地 raw 数据源表结构定位与历史补数 |
| **`auto-data:matrix` (`MatrixAdapter`)** | `.data/matrix/*.parquet` | **所有因子/策略/Web 研究的唯一正式消费入口（P3）**，只读查库不替代 matrix 层 |
