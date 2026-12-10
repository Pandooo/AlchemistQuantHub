-- 仅在已确认的本人只读连接中，由交互式 psql 执行。
-- 仅读取权限元数据，不证明全部权限安全，不读取业务行。
\set ON_ERROR_STOP on
\pset pager off

BEGIN READ ONLY;

SELECT current_database() AS database_name,
       session_user AS login_role,
       current_user AS effective_role,
       current_setting('default_transaction_read_only') AS default_read_only,
       current_setting('transaction_read_only') AS transaction_read_only,
       current_setting('statement_timeout') AS statement_timeout,
       current_setting('lock_timeout') AS lock_timeout;

SHOW server_encoding;
SHOW client_encoding;

SELECT rolname, rolsuper, rolcreatedb, rolcreaterole,
       rolreplication, rolbypassrls, rolinherit
FROM pg_catalog.pg_roles
WHERE rolname IN (session_user, current_user);

-- 成员关系与当前生效权限不同；可切换角色也需管理员另行审计。
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole,
       rolreplication, rolbypassrls,
       pg_has_role(current_user, oid, 'USAGE') AS privileges_inherited_now
FROM pg_catalog.pg_roles
WHERE rolname <> current_user
  AND pg_has_role(current_user, oid, 'MEMBER')
ORDER BY rolname
LIMIT 100;

SELECT has_database_privilege(current_user, current_database(), 'CONNECT') AS can_connect,
       has_database_privilege(current_user, current_database(), 'CREATE') AS can_create_in_database,
       has_database_privilege(current_user, current_database(), 'TEMP') AS can_create_temporary_objects;

SELECT nspname AS schema_name,
       pg_get_userbyid(nspowner) AS owner_role,
       has_schema_privilege(current_user, oid, 'USAGE') AS can_use,
       has_schema_privilege(current_user, oid, 'CREATE') AS can_create
FROM pg_catalog.pg_namespace
WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
ORDER BY nspname
LIMIT 100;

-- 返回任何业务对象写入/所有权风险即停止业务查询，交管理员复核。
-- 最多显示 100 项；无返回不能替代函数、序列、默认权限等完整审计。
SELECT n.nspname AS schema_name,
       c.relname AS relation_name,
       pg_get_userbyid(c.relowner) AS owner_role,
       has_table_privilege(current_user, c.oid, 'SELECT') AS can_select,
       has_table_privilege(current_user, c.oid, 'INSERT') AS can_insert,
       has_table_privilege(current_user, c.oid, 'UPDATE') AS can_update,
       has_table_privilege(current_user, c.oid, 'DELETE') AS can_delete,
       has_table_privilege(current_user, c.oid, 'TRUNCATE') AS can_truncate,
       has_table_privilege(current_user, c.oid, 'REFERENCES') AS can_reference,
       has_table_privilege(current_user, c.oid, 'TRIGGER') AS can_create_trigger,
       has_any_column_privilege(current_user, c.oid, 'INSERT,UPDATE,REFERENCES') AS column_write_risk,
       pg_has_role(current_user, c.relowner, 'USAGE') AS inherited_owner_risk
FROM pg_catalog.pg_class AS c
JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
  AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND (
      pg_has_role(current_user, c.relowner, 'USAGE')
      OR has_table_privilege(current_user, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
      OR has_any_column_privilege(current_user, c.oid, 'INSERT,UPDATE,REFERENCES')
  )
ORDER BY n.nspname, c.relname
LIMIT 100;

ROLLBACK;
