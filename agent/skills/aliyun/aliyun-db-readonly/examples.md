# 只读数据库示例

## 在本人 CPU 的交互式 Bash 中连接

前提：已核实本人 CPU 身份、获管理员发放个人只读数据库账号，当前端点的 TLS 模式已确认。下面不在 Windows 本机执行；占位符需替换。用户名/库名仅使用管理员发放的普通标识符，不拼接特殊字符。

```bash
command -v psql
ReadonlyUser='REPLACE_WITH_ASSIGNED_READONLY_ROLE'
Database='gild_normal_quant'
if [ "$ReadonlyUser" = 'REPLACE_WITH_ASSIGNED_READONLY_ROLE' ]; then
    printf '%s\n' '请先填写管理员发放的本人只读角色'
else
    PSQL_HISTORY=/dev/null psql -X -W -v ON_ERROR_STOP=1 -P pager=off \
      "host=pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com port=1521 dbname=$Database user=$ReadonlyUser connect_timeout=10 sslmode=verify-full options='-c default_transaction_read_only=on -c statement_timeout=30000 -c lock_timeout=3000'"
fi
```

CA 由管理员按客户端标准配置提供。严格模式失败时停止，不执行下面的兼容方案，直到管理员明确批准无 TLS 内网访问。

经批准的无 TLS 兼容方案：保持上例的全部参数，只把 `sslmode=verify-full` 改成 `sslmode=disable`。这不是自动回退；CPU 到数据库链路此时不加密。另一业务库须单独确认授权后将 Database 改为 `gogoal_normal_quant`，不要借用供数账号。

## 在 psql 中先执行权限元数据检查

先阅读包内 safety-check.sql，并通过已授权传输方式放到本人 workspace 的 `db-check/safety-check.sql`。以下路径中的 `<user>` 换成本人 CPU 用户名，且此时不能处于未结束的其他事务中：

```text
\i /lakebase/<user>/workspace/db-check/safety-check.sql
```

该文件只查元数据，不查业务行。逐项审查结果，不能以脚本退出 0 判定账号已经安全；有越权迹象或未确认项时停止。两个库需分别确认授权/检查，不能外推。

## 只看已批准表的结构

以下仅适用于已获批的 `gild_normal_quant.public.secumain`：

```sql
BEGIN READ ONLY;
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'secumain'
ORDER BY ordinal_position
LIMIT 100;
ROLLBACK;
```

结构结果也可能截断；不要把没有显示某字段当作全表不存在。

## 查询少量样本

确认结构、权限和业务条件后：

```sql
BEGIN READ ONLY;
SELECT secucode, chiname
FROM public.secumain
WHERE secucode = '000001'
LIMIT 5;
ROLLBACK;
```

报错/超时后先 ROLLBACK。独立会话结束时在 psql 输入 `\q`，不关闭他人共享 SSH/hub。

## 请求与报告

请求：“使用 aliyun-db-readonly，只检查我在 gild_normal_quant 的身份与有效权限，未经确认不要读取业务行。”

报告包含：本人角色、库/schema/表范围、只读设置、角色及写权限风险、检查是否截断、待管理员审计项。不要包含密码、认证屏幕或原始业务样本；未执行则标记“未验证”。
