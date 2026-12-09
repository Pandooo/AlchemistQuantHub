---
name: aliyunDB
description: 阿里云 PolarDB PostgreSQL 兼容数据库只读访问共享版。使用本人数据库账号，经已授权堡垒机跳板机和并发 hub 查询 gogoal_normal_quant、gild_normal_quant 的库表、字段、样本、中文编码及单条只读 SQL。与 aliyunGPU 共用本机长连接，不含凭据，不提供管理员授权动作。用户明确要求查阿里云数据库、PolarDB、聚源或朝阳永续时使用。
---

# aliyunDB — 阿里云数据库只读访问（共享 hub 工具）

> **★ 与 AQH 数据规范（P3）的边界**：本 skill 仅用于只读探索、字段核验与编码排查；平台正式因子/策略/Web 消费必须经 `.data/matrix/`（`MatrixAdapter` / `Dependency`），不得用直连 SQL 绕过数据治理。若仅在已授权 CPU shell 下用 `psql` 交互查库并做权限自检，亦可使用 [aqh-db-readonly](../aqh-db-readonly/SKILL.md)。

## 入口、前置条件和上游

[完整说明](../README.md) · [统一入口](../access.py) · [查询与 hub 脚本](scripts/pgq.py)。由本 SKILL 目录向上一级定位 `agent/skills/aliyun/` 根目录；不需要原项目仓库。

- Windows：Python 3.10+，自动转发到 WSL2；WSL 内 Python 3.10+、OpenSSH 客户端。Linux/macOS 直接用 Python 3.10+。
- 本人堡垒机和数据库账号由管理员分别授权；数据库账号采用最小只读权限。不要使用作者或高权限生产账号。
- 根目录 `config.example.json` 复制为 `config.json`，填写本人 `bastion.user` 和 `database.user`，不添加密码。
- 本地不能直接访问数据库内网地址；上游是 [aliyunGPU 的跳板机登录入口](../aliyunGPU/SKILL.md)。仅查库也可用该入口，不必启动任何 GPU 计算。

以下示例从包根目录执行；Linux/macOS 用 `python3 access.py`，安装到别处时用入口完整路径。

## 先查连接，再认证

```powershell
py access.py db status
py access.py gpu status
```

- GPU state=hub：直接查库，不重登、不索取新 MFA。
- GPU state=shell：`py access.py db serve` 启动 hub。
- GPU state=down：`py access.py gpu login`；看到 MFA 提示后才 `py access.py gpu mfa`，由本人终端输入当前验证码。
- menu：screen 查看，配置目标资产及账号后 `gpu select`，不重新认证。
- hub 无回执：核对 screen，不能仅凭 pid 或旧 ready 标记推断可用；不随意中止或重登其他窗口会话。

首次查询自动通过本人交互终端提示数据库密码，不回显；也可在本人终端显式执行 `py access.py db auth --db gogoal`。密码仅用于本地请求与远端 hub 内存，不读取 credentials.md、不落盘。临时环境变量 AQH_DB_PASSWORD 可用于受控自动化，用后清除。

## 已知端点与数据范围

- 已知 PolarDB PostgreSQL 兼容版本 14.22。
- 端点：`pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com:1521`，仅内网。
- 历史实测不支持 TLS；只经已授权跳板机在内网使用，不暴露公网，不向公共服务转发。
- `gogoal` → `gogoal_normal_quant`（朝阳永续）；`gild` → `gild_normal_quant`（聚源）。账号能访问哪些库表以实际授权为准。
- 此包制作时未重新登录查库；不把过去的行数或库体积当作当前数据量。

## 常用查询

```powershell
py access.py db q --db gogoal --action ping
py access.py db q --db gogoal --action tables
py access.py db q --db gild --action describe --table secumain --limit 5
py access.py db q --db gild --action sql --sql 'SELECT secucode, chiname FROM secumain LIMIT 5'
```

| 动作 | 用途及主要参数 |
|---|---|
| ping | 版本、编码、排序规则和库清单 |
| tables | 表/视图/外表等关系；`--schema public`，含估算行数和大小 |
| describe | `--table` 字段和样本，`--limit` 控制样本数量 |
| sql | `--sql` 单条 SELECT/WITH/SHOW/EXPLAIN/TABLE/VALUES |
| encoding | `--table` 各文本列编码统计，会整表扫描，慎用 |
| info | hub 状态，不访问数据库 |

通用参数：`--user` 显式指定本人的数据库账号；`--db` 可用别名或完整库名；`--timeout` 默认 90 秒；`--out` 可指定本地结果路径。默认会话 `/tmp/aqh-team-access/db`，与 GPU 同机多窗口共享。

## 输出及下游

- 结果为 UTF-8 文件：`skills/aliyunDB/results/<action>_<id>.txt`，以文件中的 BEGIN/END、rc、FAIL 为准，不只看终端回显。
- 表行数默认是数据库估算，不是 count(*)；`--exact-count` 显式要求整表计数，可能很慢。
- 中文乱码先核对 server/client UTF8、invalid_utf8 标记及真实样本；encoding 扫描仅在确认成本后执行。
- 只读探索 SQL 可用于研究取数；平台正式因子/策略使用标准矩阵入口，不能以直接 SQL 绕过平台数据契约。
- 结果含业务数据，个人保管，不添加到再次分发的包、公共仓库或群附件。

## 查询和权限纪律

- 分享副本移除了管理员 grant / grantee 接口；SQL 使用只读会话及 READ ONLY 事务。不能宣称这替代了真实数据库权限配置，也不能保证任意 SELECT 函数无外部副作用。
- 不执行写库、授权、改表、删除、清空、同步程序管理或数据库配置变更。
- SQL 先加股票/日期/字段范围和 LIMIT，不并发扫全表；LIMIT 仅限制返回，不一定减少底层扫描成本。
- 超时先等远端 statement_timeout 或查看运行状态，不盲目重跑；不能用 Ctrl-C 终止共享 hub，其他窗口可能正在训练或取数。
- GPU/数据库共用连接，已存活时不 login --force、不 stop、不 interrupt --force。明确结束且无其他窗口任务时才 gpu stop。
- 账号、密码、MFA、私钥均不写入 skill、配置、日志或记忆。MFA 到远端提示时才请求。
- 本包没有更改服务器权限或端口；账号认证失败时向本人或管理员确认，不借用高权限账号绕过。

普通 ECS 操作走 [aliyuncs](../aliyuncs/SKILL.md) 的独立会话；不能把 ecs run / put 指向正在运行此 hub 的终端。完整安装、Windows 引号和长连接恢复说明见包根 README。
