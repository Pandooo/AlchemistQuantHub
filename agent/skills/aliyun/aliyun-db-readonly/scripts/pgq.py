"""aliyunDB —— 经阿里云堡垒机跳板对 PolarDB(PG 兼容) 做只读查询的纯 stdlib 工具 (长连接 + 并发 hub)。

一次登录 (堡垒机密码 + MFA), 之后多个窗口可同时下发请求, 互不干扰:

  Windows ─wsl─▶ bastion_session 守护进程 (持有 ssh; keepalive 注入 Ctrl-L 防 koko 空闲回收)
                   └─ 跳板机 shell 前台常驻本文件的 hub 进程 (内存里持有数据库密码与连接池)
                        ◀─ 每个请求 = 往会话 FIFO 写一行 `AQHQ:<b64 json>` (带随机 id, 加文件锁),
                           hub 为它开一个线程; 输出行都带 id, 各窗口从 out.log 只收自己的

hub 支持的请求: 数据库查询 (下面的动作, 每个并发请求各用一条连接)、exec (在跳板机上起
`bash -lc` 子进程, 输出以 base64 分块回传)、
cancel / jobs / info / auth。

本地 (WSL) 子命令:
  status    长连接各层是否还活着: 会话守护进程 / ssh / keepalive / hub (并探测 hub 回执)
  serve     把本文件源码经 heredoc 注入跳板机 shell, 以 `python3 -u /dev/fd/3 server <b64>`
            启动 hub (stdin 仍是终端, 用来收请求)。加锁, 多窗口同时调用只启动一个。
            跳板机上不落盘任何 .py 文件。
  auth      把本人数据库密码交给 hub（临时环境变量或交互输入）；不读取凭据文件。
  q         发一个查询请求, 等对应的结束标记, 还原中文后以 UTF-8 写结果文件
            (默认 <skill目录>/results/<action>_<请求id>.txt, 并发不互相覆盖)。
  shutdown  让 hub 退出 (还有任务在跑时需 --force)。

远端 hub: 关回显的 cbreak 模式从终端读请求行, 过滤控制字符 (keepalive 的 Ctrl-L 混不进去),
非规范模式下请求行不受 PTY 4096 字节行长限制。密码只存在于 hub 进程内存。连接按 (库, 用户)
懒建立, 断了自动重连, 空闲时定期 SELECT 1 保活; 会话级 default_transaction_read_only=on。
输出一律是 `TAG|<json, ensure_ascii>` 纯 ASCII 行 (多线程写有锁, 不会半行交错)。

动作 (--action):
  ping      连通性 + 版本 + 编码/排序规则 + 实例上的库名列表
  tables    列出关系 (表/视图/物化视图/外表), 含估算行数/大小/注释
  describe  字段 (类型/注释) + 估算行数 + 前 --limit 行样本 (--exact-count 才跑 count(*))
  encoding  对 --table 的每个文本列全表扫描: 非空/含汉字/Latin-1 区段/问号/U+FFFD 计数
  sql       执行一条只读语句 (SELECT/WITH/SHOW/EXPLAIN/TABLE/VALUES), 最多回显 --limit 行
  info      server 自身状态 (运行时长 / 已处理请求数 / 已建立的连接), 不访问数据库

注入约束: 源码经交互式 bash 的 heredoc 送入, 不得含 TAB (触发补全) 与感叹号
(触发历史展开), serve 会自检。struct 一律用 '>' (大端, 即网络序)。
"""
import argparse
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

# --------------------------------------------------------------------------- #
# 已知实例 / 库 (非机密)。密码不在此处, 运行时向用户索取。
# --------------------------------------------------------------------------- #
DEFAULT_HOST = "pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com"
DEFAULT_PORT = 1521
DB_ALIASES = {
    "gogoal": "gogoal_normal_quant",
    "gild": "gild_normal_quant",
    "mkt": "mkt_normal_quant",
}

MAX_MSG = 64 * 1024 * 1024
# 拆开写: 完整 token 只出现在远端输出里, 不出现在 heredoc 回显里
READY = "PG_PASSWORD" "_READY"
MARK_START = "SRV" "_START"
MARK_READY = "SRV" "_READY"
MARK_EXIT = "SRV" "_EXIT"
BEGIN_TAG = "BEG" "IN"
END_TAG = "EN" "D"
REQ_PREFIX = "AQHQ:"
HEREDOC = "__AQH_PG_EOF__"
PING_EVERY = 120          # hub 空闲多少秒对池里每个空闲连接 SELECT 1 一次
ACK_TIMEOUT = 15          # 发出请求后多少秒内必须看到 hub 回执 (大请求按字节数放宽)
HUB_VERSION = 4
MAX_WORKERS = 16          # 同时执行的 exec / 查询上限, 超出的排队 (控制类请求不排队)
IDLE_KEEP = 4             # 每个 (库, 用户) 最多保留的空闲连接
CHUNK = 3072              # exec 输出每块字节数 (base64 后约 4 KB 一行)
CONTROL_ACTIONS = ("info", "jobs", "cancel", "auth")
READ_ONLY_HEADS = ("select", "with", "show", "explain", "table", "values")
TEXT_TYPES = ("text", "character varying", "character", "name", "bpchar", "varchar", "char")
SYS_SCHEMA_SQL = (
    "n.nspname NOT IN ('pg_catalog', 'information_schema', 'sys', 'cron', 'dbms_job', 'utl_raw')"
    " AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname NOT LIKE 'polar\\_%'"
)

_HERE = os.path.dirname(os.path.abspath(__file__))
# scripts -> aliyunDB; 结果落在 skill 目录内, 不污染任何项目仓库
RESULTS_DIR = os.path.join(os.path.dirname(_HERE), "results")


class PgError(Exception):
    pass


class PgConnLost(PgError):
    """连接层面的失败 (对端关闭等), 该连接已不可用。"""


# --------------------------------------------------------------------------- #
# PG v3 wire protocol (最小实现: startup / md5 / SCRAM-SHA-256 / simple query)
# --------------------------------------------------------------------------- #
def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise PgConnLost("connection closed by server")
        buf += chunk
    return buf


def _recv_msg(sock):
    typ = _recv_exact(sock, 1)
    ln = struct.unpack(">I", _recv_exact(sock, 4))[0]
    if ln < 4 or ln - 4 > MAX_MSG:
        raise PgError("bad message length %d" % ln)
    return typ, _recv_exact(sock, ln - 4)


def _send(sock, typ, payload):
    sock.sendall(typ + struct.pack(">I", len(payload) + 4) + payload)


def _err_fields(body):
    out = {}
    for part in body.split(b"\x00"):
        if part:
            out[part[:1].decode("ascii", "replace")] = part[1:].decode("utf-8", "replace")
    return "%s %s: %s" % (out.get("S", "ERROR"), out.get("C", "?"), out.get("M", ""))


def _scram(sock, user, password, mechs):
    if b"SCRAM-SHA-256" not in mechs.split(b"\x00"):
        raise PgError("unsupported SASL mechanisms: %r" % mechs)
    nonce = base64.b64encode(os.urandom(18)).decode("ascii")
    first_bare = "n=,r=" + nonce
    first = ("n,," + first_bare).encode("ascii")
    _send(sock, b"p", b"SCRAM-SHA-256\x00" + struct.pack(">I", len(first)) + first)
    typ, body = _recv_msg(sock)
    if typ == b"E":
        raise PgError(_err_fields(body))
    if struct.unpack(">I", body[:4])[0] not in (11,):
        raise PgError("unexpected SASL step")
    server_first = body[4:].decode("ascii")
    attrs = dict(kv.split("=", 1) for kv in server_first.split(","))
    if not attrs["r"].startswith(nonce):
        raise PgError("SCRAM nonce mismatch")
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 base64.b64decode(attrs["s"]), int(attrs["i"]))
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    without_proof = "c=biws,r=" + attrs["r"]
    auth_msg = ",".join([first_bare, server_first, without_proof]).encode("ascii")
    sig = hmac.new(stored_key, auth_msg, hashlib.sha256).digest()
    proof = bytes(a ^ b for a, b in zip(client_key, sig))
    final = (without_proof + ",p=" + base64.b64encode(proof).decode("ascii")).encode("ascii")
    _send(sock, b"p", final)
    typ, body = _recv_msg(sock)
    if typ == b"E":
        raise PgError(_err_fields(body))
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    expect = base64.b64encode(hmac.new(server_key, auth_msg, hashlib.sha256).digest())
    if not hmac.compare_digest(body[4:].split(b"v=", 1)[-1].rstrip(b"\x00"), expect):
        raise PgError("SCRAM server signature mismatch")


def connect(host, port, database, user, password, timeout_ms, app):
    sock = socket.create_connection((host, port), timeout=30)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for name, val in (("TCP_KEEPIDLE", 60), ("TCP_KEEPINTVL", 15), ("TCP_KEEPCNT", 4)):
        if hasattr(socket, name):
            sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), val)
    options = "-c default_transaction_read_only=on -c statement_timeout=%d" % timeout_ms
    params = [("user", user), ("database", database), ("client_encoding", "UTF8"),
              ("application_name", app), ("options", options)]
    body = struct.pack(">I", 196608)
    for k, v in params:
        body += k.encode() + b"\x00" + v.encode("utf-8") + b"\x00"
    body += b"\x00"
    sock.sendall(struct.pack(">I", len(body) + 4) + body)
    auth = None
    while True:
        typ, body = _recv_msg(sock)
        if typ == b"E":
            raise PgError(_err_fields(body))
        if typ == b"R":
            code = struct.unpack(">I", body[:4])[0]
            if code == 0:
                continue
            if code == 3:
                auth = "password"
                _send(sock, b"p", password.encode("utf-8") + b"\x00")
            elif code == 5:
                auth = "md5"
                inner = hashlib.md5((password + user).encode("utf-8")).hexdigest()
                outer = hashlib.md5(inner.encode("ascii") + body[4:8]).hexdigest()
                _send(sock, b"p", b"md5" + outer.encode("ascii") + b"\x00")
            elif code == 10:
                auth = "scram-sha-256"
                _scram(sock, user, password, body[4:])
            elif code in (11, 12):
                continue
            else:
                raise PgError("unsupported auth code %d" % code)
        elif typ == b"Z":
            sock.settimeout(None)
            return sock, auth
        # 'S' ParameterStatus / 'K' BackendKeyData / 'N' Notice: 忽略


def query(sock, sql, max_rows=None):
    """Simple query. 返回 (cols, rows, total); rows 中的值是原始 bytes 或 None。"""
    _send(sock, b"Q", sql.encode("utf-8") + b"\x00")
    cols, rows, total, err = [], [], 0, None
    while True:
        typ, body = _recv_msg(sock)
        if typ == b"T":
            n = struct.unpack(">H", body[:2])[0]
            pos, cols = 2, []
            for _ in range(n):
                end = body.index(b"\x00", pos)
                cols.append(body[pos:end].decode("utf-8", "replace"))
                pos = end + 1 + 18
        elif typ == b"D":
            total += 1
            if max_rows is not None and len(rows) >= max_rows:
                continue
            n = struct.unpack(">H", body[:2])[0]
            pos, row = 2, []
            for _ in range(n):
                ln = struct.unpack(">i", body[pos:pos + 4])[0]
                pos += 4
                if ln < 0:
                    row.append(None)
                else:
                    row.append(body[pos:pos + ln])
                    pos += ln
            rows.append(row)
        elif typ == b"E":
            err = _err_fields(body)
        elif typ == b"Z":
            if err:
                raise PgError(err)
            return cols, rows, total


def _txt(v):
    if v is None:
        return None
    try:
        return v.decode("utf-8")
    except UnicodeDecodeError:
        return {"invalid_utf8_hex": v.hex()}


def scalar_rows(sock, sql):
    cols, rows, _ = query(sock, sql)
    return [[_txt(v) for v in r] for r in rows]


_OUT_LOCK = threading.Lock()
_TLS = threading.local()  # 当前线程处理的请求 id
JOBS = {}                 # 请求 id -> 正在运行的 exec 子进程


def _wline(text):
    data = (text + "\n").encode("ascii", "replace")
    with _OUT_LOCK:
        while data:
            data = data[os.write(1, data):]


def emit(tag, obj):
    rid = getattr(_TLS, "rid", None)
    if rid is None:
        _wline(tag + "|" + json.dumps(obj, ensure_ascii=True))
    else:
        _wline(tag + "|" + json.dumps({"id": rid, "d": obj}, ensure_ascii=True))


def qlit(s):
    return "'" + s.replace("'", "''") + "'"


def qident(s):
    return '"' + s.replace('"', '""') + '"'


# --------------------------------------------------------------------------- #
# 动作
# --------------------------------------------------------------------------- #
def find_tables(sock, table):
    if "." in table:
        schema, name = table.split(".", 1)
        cond = "lower(n.nspname) = lower(%s) AND lower(c.relname) = lower(%s)" % (
            qlit(schema.strip('"')), qlit(name.strip('"')))
    else:
        cond = "lower(c.relname) = lower(%s) AND %s" % (qlit(table.strip('"')), SYS_SCHEMA_SQL)
    return scalar_rows(sock, (
        "SELECT n.nspname, c.relname, c.relkind, c.reltuples::bigint "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE c.relkind IN ('r','p','v','m','f') AND %s ORDER BY 1, 2" % cond))


def act_ping(sock, a):
    env = scalar_rows(sock, (
        "SELECT current_database(), current_user, version(), "
        "current_setting('server_encoding'), current_setting('client_encoding'), "
        "d.datcollate, d.datctype, current_setting('default_transaction_read_only') "
        "FROM pg_database d WHERE d.datname = current_database()"))[0]
    keys = ["database", "user", "version", "server_encoding", "client_encoding",
            "datcollate", "datctype", "read_only"]
    emit("ENV", dict(zip(keys, env)))
    emit("DBS", [r[0] for r in scalar_rows(
        sock, "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1")])
    emit("SCHEMAS", scalar_rows(sock, (
        "SELECT n.nspname, has_schema_privilege(n.oid, 'USAGE'), count(c.oid) "
        "FROM pg_namespace n LEFT JOIN pg_class c ON c.relnamespace = n.oid "
        "AND c.relkind IN ('r','p','v','m','f') WHERE %s GROUP BY n.oid, n.nspname ORDER BY 1" % SYS_SCHEMA_SQL)))
    return 0


def act_tables(sock, a):
    cond = SYS_SCHEMA_SQL if a.schema == "*" else "n.nspname = %s" % qlit(a.schema)
    rows = scalar_rows(sock, (
        "SELECT n.nspname, c.relname, c.relkind, c.reltuples::bigint, "
        "pg_total_relation_size(c.oid), obj_description(c.oid, 'pg_class'), "
        "has_table_privilege(c.oid, 'SELECT') "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE c.relkind IN ('r','p','v','m','f') AND %s ORDER BY 1, 2" % cond))
    keys = ["schema", "name", "kind", "est_rows", "bytes", "comment", "can_select"]
    for r in rows:
        emit("REL", dict(zip(keys, r)))
    emit("REL_COUNT", len(rows))
    return 0


def _resolve(sock, a):
    if not a.table:
        raise PgError("--table is required for this action")
    found = find_tables(sock, a.table)
    emit("FOUND", found)
    if not found:
        emit("FAIL", {"table": a.table, "error": "table not found"})
    return found


def _columns(sock, schema, name):
    return scalar_rows(sock, (
        "SELECT a.attname, format_type(a.atttypid, a.atttypmod), "
        "col_description(a.attrelid, a.attnum) "
        "FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = %s AND c.relname = %s AND a.attnum > 0 AND NOT a.attisdropped "
        "ORDER BY a.attnum" % (qlit(schema), qlit(name))))


def act_describe(sock, a):
    found = _resolve(sock, a)
    for schema, name, kind, est in found:
        fq = qident(schema) + "." + qident(name)
        emit("COLS", {"table": fq, "kind": kind, "cols": _columns(sock, schema, name)})
        cnt = {"table": fq, "est_rows": est}
        if a.exact_count:
            cnt["rows"] = scalar_rows(sock, "SELECT count(*) FROM " + fq)[0][0]
        emit("COUNT", cnt)
        cols, rows, _ = query(sock, "SELECT * FROM %s LIMIT %d" % (fq, a.limit))
        for r in rows:
            emit("ROW", {"table": fq, "row": dict(zip(cols, [_txt(v) for v in r]))})
    return 0 if found else 1


def act_encoding(sock, a):
    found = _resolve(sock, a)
    for schema, name, _, _ in found:
        fq = qident(schema) + "." + qident(name)
        for col, typ, _ in _columns(sock, schema, name):
            if not typ.split("(")[0].strip() in TEXT_TYPES:
                continue
            c = qident(col)
            r = scalar_rows(sock, (
                "SELECT count(%s), "
                "count(*) FILTER (WHERE %s ~ U&'[\\4E00-\\9FFF]'), "
                "count(*) FILTER (WHERE %s ~ U&'[\\00C0-\\00FF]'), "
                "count(*) FILTER (WHERE strpos(%s, '?') > 0), "
                "count(*) FILTER (WHERE strpos(%s, U&'\\FFFD') > 0) FROM %s"
                % (c, c, c, c, c, fq)))[0]
            emit("ENC", dict(zip(["table", "col", "non_null", "cjk", "latin1_range",
                                  "question_mark", "replacement_char"], [fq, col] + r)))
    return 0 if found else 1


def act_sql(sock, a):
    sql = a.sql.strip().rstrip(";").strip()
    head = re.split(r"\s+", sql, 1)[0].lower() if sql else ""
    if head not in READ_ONLY_HEADS or ";" in sql:
        raise PgError("only a single read-only statement is allowed (%s)" % "/".join(READ_ONLY_HEADS))
    query(sock, "BEGIN READ ONLY")
    try:
        cols, rows, total = query(sock, sql, max_rows=a.limit)
    finally:
        query(sock, "ROLLBACK")
    emit("COLS", {"cols": cols})
    for r in rows:
        emit("ROW", dict(zip(cols, [_txt(v) for v in r])))
    emit("ROWCOUNT", {"returned": total, "shown": len(rows)})
    return 0


ACTIONS = {"ping": act_ping, "tables": act_tables, "describe": act_describe,
           "encoding": act_encoding, "sql": act_sql}


REQ_DEFAULTS = {"table": None, "schema": "public", "sql": None, "limit": 20,
                "exact_count": False, "timeout": 90}
_CTL_BYTES = re.compile(rb"[\x00-\x1f\x7f]")

# --------------------------------------------------------------------------- #
# 远端 (跳板机) 侧: 常驻 hub —— 并发执行请求, 每行输出都带请求 id
# --------------------------------------------------------------------------- #
class LineReader(object):
    """从 cbreak 模式的终端按行读; 行内控制字符 (如 keepalive 的 Ctrl-L) 一律丢弃。"""

    def __init__(self, fd):
        self.fd, self.buf = fd, b""

    def readline(self, timeout=None):
        while True:
            m = re.search(rb"[\r\n]", self.buf)
            if m:
                line, self.buf = self.buf[:m.start()], self.buf[m.end():]
                return _CTL_BYTES.sub(b"", line)
            r, _, _ = select.select([self.fd], [], [], timeout)
            if not r:
                return None
            chunk = os.read(self.fd, 65536)
            if not chunk:
                raise EOFError("terminal closed")
            self.buf += chunk


def _close(sock):
    try:
        sock.close()
    except OSError:
        pass


class Pool(object):
    """(库, 用户) -> 空闲连接列表。并发请求各取各的连接, 用完归还; 密码只在本对象里。"""

    def __init__(self, cfg):
        self.cfg, self.passwords, self.idle = cfg, {}, {}
        self.lock = threading.Lock()

    def _open(self, key, password):
        return connect(self.cfg["host"], self.cfg["port"], key[0], key[1], password,
                       REQ_DEFAULTS["timeout"] * 1000, "aqh_aliyundb")

    def authenticate(self, key, password):
        sock, auth = self._open(key, password)  # 先验证, 失败则保持原状
        with self.lock:
            self.passwords[key[1]] = password  # 密码按用户持有, 不同账号可用不同密码
            old = dict((k, v) for k, v in self.idle.items() if k[1] == key[1])
            for k in old:
                del self.idle[k]
        for socks in old.values():
            for s in socks:
                _close(s)
        self.checkin(key, sock)
        return auth

    def checkout(self, key):
        with self.lock:
            password = self.passwords.get(key[1])
            if password is None:
                raise PgError("database not authenticated for user %s: run `pgq auth` first" % key[1])
            socks = self.idle.get(key)
            if socks:
                return socks.pop()
        sock, auth = self._open(key, password)
        emit("CONNECT", {"database": key[0], "user": key[1], "auth": auth})
        return sock

    def checkin(self, key, sock):
        with self.lock:
            socks = self.idle.setdefault(key, [])
            if len(socks) < IDLE_KEEP:
                socks.append(sock)
                return
        _close(sock)

    def ping_idle(self):
        with self.lock:
            taken, self.idle = self.idle, {}
        for key, socks in taken.items():
            for sock in socks:
                try:
                    sock.settimeout(30)
                    query(sock, "SELECT 1")
                except (PgError, OSError):
                    _close(sock)
                    continue
                self.checkin(key, sock)

    def summary(self):
        with self.lock:
            return {"auth": bool(self.passwords), "auth_users": sorted(self.passwords),
                    "idle_conns": dict(("%s/%s" % k, len(v)) for k, v in self.idle.items() if v)}

    def close_all(self):
        with self.lock:
            taken, self.idle = self.idle, {}
        for socks in taken.values():
            for sock in socks:
                try:
                    _send(sock, b"X", b"")
                except OSError:
                    pass
                _close(sock)


def _do_db(pool, req):
    action = req.get("action")
    key = (req.get("database"), req.get("user"))
    a = argparse.Namespace(**dict(REQ_DEFAULTS, **req))
    sock = None
    for attempt in (1, 2):  # 只在正式执行前重连, 避免重复输出
        try:
            sock = pool.checkout(key)
            sock.settimeout(int(a.timeout) + 60)
            query(sock, "SET statement_timeout = %d" % (int(a.timeout) * 1000))
            break
        except (PgConnLost, OSError) as exc:
            if sock is not None:
                _close(sock)
                sock = None
            if attempt == 2:
                raise
            emit("RECONNECT", {"reason": "%s: %s" % (type(exc).__name__, exc)})
    try:
        rc = ACTIONS[action](sock, a)
    except PgConnLost:
        _close(sock)
        raise
    except PgError:  # 服务端报错且已读到 ReadyForQuery, 连接仍可复用
        pool.checkin(key, sock)
        raise
    except Exception:  # 协议状态未知, 丢弃
        _close(sock)
        raise
    pool.checkin(key, sock)
    return rc


def _do_auth(pool, req):
    key = (req.get("database"), req.get("user"))
    auth = pool.authenticate(key, req.get("password") or "")
    emit("AUTH", {"ok": True, "database": key[0], "user": key[1], "auth": auth})
    return 0


def _do_exec(req):
    rid = _TLS.rid
    cmd = req.get("cmd") or ""
    # stdin 不能继承终端 (会抢走发给 hub 的请求); 新会话: 终端信号打不到它, 也便于整组 kill
    proc = subprocess.Popen(["bash", "-lc", cmd], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True, cwd=req.get("cwd") or None)
    JOBS[rid] = {"proc": proc, "cmd": cmd[:160], "started": time.time()}
    emit("JOB", {"pid": proc.pid})
    seq = 0
    try:
        fd = proc.stdout.fileno()
        while True:
            chunk = os.read(fd, CHUNK)
            if not chunk:
                break
            emit("OUT", {"s": seq, "b": base64.b64encode(chunk).decode("ascii")})
            seq += 1
        rc = proc.wait()
    finally:
        proc.stdout.close()
        JOBS.pop(rid, None)
    emit("EXIT", {"rc": rc, "chunks": seq})
    return rc


def _kill_job(proc, grace=3.0):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            return
        deadline = time.time() + grace
        while time.time() < deadline:
            if proc.poll() is not None:
                return
            time.sleep(0.1)


def _do_cancel(req):
    target = req.get("target")
    job = JOBS.get(target)
    if job is None:
        emit("CANCEL", {"target": target, "found": False})
        return 1
    _kill_job(job["proc"])
    emit("CANCEL", {"target": target, "found": True, "rc": job["proc"].poll()})
    return 0


def _jobs_list():
    now = time.time()
    return [{"job": k, "pid": v["proc"].pid, "age_s": int(now - v["started"]), "cmd": v["cmd"]}
            for k, v in sorted(JOBS.items())]


def _worker(pool, req, stats, sem):
    rid = str(req.get("id", "?"))
    _TLS.rid = rid
    action = req.get("action")
    _wline(BEGIN_TAG + "|" + json.dumps({"id": rid, "action": action, "database": req.get("database"),
                                         "user": req.get("user")}, ensure_ascii=True))
    gated = action not in CONTROL_ACTIONS  # 控制类请求不排队, 满载时也能 cancel
    rc = 1
    if gated:
        sem.acquire()
    try:
        if action == "info":
            info = {"hub": HUB_VERSION, "pid": os.getpid(), "uptime_s": int(time.time() - stats["started"]),
                    "requests": stats["requests"], "host": pool.cfg["host"], "jobs": len(JOBS),
                    "threads": threading.active_count()}
            info.update(pool.summary())
            emit("INFO", info)
            rc = 0
        elif action == "jobs":
            emit("JOBS", _jobs_list())
            rc = 0
        elif action == "cancel":
            rc = _do_cancel(req)
        elif action == "auth":
            rc = _do_auth(pool, req)
        elif action == "exec":
            rc = _do_exec(req)
        elif action in ACTIONS:
            rc = _do_db(pool, req)
        else:
            raise PgError("unknown action %r" % action)
    except Exception as exc:  # 单个请求失败不影响 hub 继续服务
        emit("FAIL", {"error": "%s: %s" % (type(exc).__name__, exc)})
        rc = 1
    finally:
        if gated:
            sem.release()
    stats["requests"] += 1
    _wline(END_TAG + "|" + json.dumps({"id": rid, "rc": rc}))


def run_server(blob):
    import termios
    cfg = json.loads(base64.b64decode(blob).decode("utf-8"))
    _wline(MARK_START + "|" + json.dumps({"hub": HUB_VERSION}))
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    new = termios.tcgetattr(fd)
    new[3] = new[3] & ~(termios.ICANON | termios.ECHO)  # 保留 ISIG: Ctrl-C 仍可紧急中止
    new[6][termios.VMIN], new[6][termios.VTIME] = 1, 0
    termios.tcsetattr(fd, termios.TCSANOW, new)  # TCSANOW: 不冲掉已排队的输入
    rd, pool, rc, err = LineReader(fd), Pool(cfg), 1, None
    stats = {"started": time.time(), "requests": 0}
    sem = threading.Semaphore(MAX_WORKERS)
    try:
        _wline(MARK_READY + "|" + json.dumps({"hub": HUB_VERSION, "pid": os.getpid(), "host": cfg["host"]}))
        while True:
            line = rd.readline(PING_EVERY)
            if line is None:
                threading.Thread(target=pool.ping_idle, daemon=True).start()
                continue
            if not line.startswith(REQ_PREFIX.encode("ascii")):
                continue
            try:
                req = json.loads(base64.b64decode(line[len(REQ_PREFIX):]).decode("utf-8"))
            except Exception as exc:
                emit("BAD_REQUEST", {"error": "%s: %s" % (type(exc).__name__, exc)})
                continue
            if req.get("action") == "quit":
                break
            threading.Thread(target=_worker, args=(pool, req, stats, sem), daemon=True).start()
        rc = 0
    except KeyboardInterrupt:
        rc, err = 130, "interrupted"
    except Exception as exc:
        err = "%s: %s" % (type(exc).__name__, exc)
    finally:
        for job in list(JOBS.values()):
            _kill_job(job["proc"], 1.0)
        termios.tcsetattr(fd, termios.TCSANOW, old)
        pool.close_all()
        _wline(MARK_EXIT + "|" + json.dumps({"rc": rc, "error": err}))
    return rc


# --------------------------------------------------------------------------- #
# 本地 (WSL) 侧: 客户端库 + CLI。多个窗口可同时调用, 互不干扰:
#   写 FIFO 加文件锁 (请求不会交错); 每个请求有随机 id, 只收集带自己 id 的输出行。
# --------------------------------------------------------------------------- #
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()][A-Z0-9]|\x1b[=>]")
_CTL_STR = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_TAG_LINE = re.compile(r"^([A-Z_]+)\|(.*)$")
SKILL_DIR = os.path.dirname(_HERE)
PACKAGE_ROOT = os.path.dirname(SKILL_DIR)


class HubError(Exception):
    pass


class HubTimeout(HubError):
    pass


def _paths(run):
    return dict((k, os.path.join(run, v)) for k, v in (
        ("fifo", "in.fifo"), ("log", "out.log"), ("pid", "daemon.pid"),
        ("exit", "child.exit"), ("ka_pid", "keepalive.pid"),
        ("fifo_lock", "fifo.lock"), ("serve_lock", "serve.lock")))


class FileLock(object):
    def __init__(self, path, blocking=True):
        self.path, self.blocking, self.f = path, blocking, None

    def __enter__(self):
        import fcntl
        self.f = open(self.path, "a")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | (0 if self.blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            self.f.close()
            raise
        return self

    def __exit__(self, *exc):
        import fcntl
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def _pid_alive(path):
    try:
        pid = int(open(path).read().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def _session_problem(p):
    if not _pid_alive(p["pid"]):
        return "会话守护进程不在 (从未登录 / WSL 已重启 / 已 stop)"
    if os.path.exists(p["exit"]):
        return "ssh 已退出 (被堡垒机断开)"
    return None


def _server_state(p, since=0):
    """按 out.log (从 since 偏移起) 最后出现的 server 标记判断:
    none / starting / ready / exited / legacy(旧版串行 server)。"""
    try:
        with open(p["log"], "rb") as f:
            f.seek(since)
            data = f.read()
    except OSError:
        return "none"
    pos = dict((m, data.rfind((m + "|").encode("ascii"))) for m in (MARK_START, MARK_READY, MARK_EXIT))
    last = max(pos, key=pos.get)
    if pos[last] < 0:
        return "none"
    if last == MARK_EXIT:
        return "exited"
    is_hub = b'"hub"' in data[pos[last]:].split(b"\n", 1)[0]
    if not is_hub:
        return "legacy"
    return "starting" if last == MARK_START else "ready"


def _write_fifo(p, data):
    with FileLock(p["fifo_lock"]):
        with open(p["fifo"], "wb") as f:
            f.write(data)


class LogTail(object):
    """从 offset 起增量读 out.log, 只吐出完整的 TAG 行。"""

    def __init__(self, path, offset):
        self.path, self.pos, self.buf = path, offset, b""

    def lines(self):
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read()
        self.pos += len(data)
        parts = (self.buf + data).split(b"\n")
        self.buf = parts.pop()
        out = []
        for raw in parts:
            ln = _CTL_STR.sub("", _ANSI.sub("", raw.decode("utf-8", "replace")).replace("\r", ""))
            m = _TAG_LINE.match(ln)
            if m:
                try:
                    out.append((m.group(1), json.loads(m.group(2))))
                except ValueError:
                    pass
        return out


def new_id():
    return binascii.hexlify(os.urandom(5)).decode("ascii")


def ack_timeout(nbytes):
    # 请求要经 PTY 慢速上行 (实测约 3 KB/s), 大请求放宽回执等待
    return ACK_TIMEOUT + nbytes / 1500.0


def send_request(p, req):
    """把请求写进会话 (hub 必须已 ready), 返回 (发送前的日志偏移, 请求字节数)。"""
    if not _server_state(p) == "ready":
        raise HubError("[pgq] hub 未就绪 (state=%s), 先 serve" % _server_state(p))
    offset = os.path.getsize(p["log"])
    line = (REQ_PREFIX + base64.b64encode(json.dumps(req).encode("utf-8")).decode("ascii") + "\r").encode("ascii")
    _write_fifo(p, line)
    return offset, len(line)


def collect(p, rid, offset, wait_s, ack_s=None):
    """收集请求 rid 的输出直到 END。返回 ([(tag, data)], rc)。"""
    tail = LogTail(p["log"], offset)
    t0, acked, items = time.time(), ack_s is None, []
    while True:
        for tag, obj in tail.lines():
            if tag == MARK_EXIT:
                raise HubError("[pgq] hub 已退出: %s → 重新 serve" % json.dumps(obj))
            if not isinstance(obj, dict) or not obj.get("id") == rid:
                continue
            if tag == BEGIN_TAG:
                acked = True
            elif tag == END_TAG:
                return items, obj.get("rc")
            else:
                items.append((tag, obj.get("d")))
        if os.path.exists(p["exit"]):
            raise HubError("[pgq] ssh 在请求过程中断开 → 重新登录")
        if not acked and time.time() - t0 > ack_s:
            raise HubError("[pgq] %.0fs 内 hub 无回执: 会话可能已被踢回 koko 菜单或 hub 已死, "
                           "用 bastion_session screen 检查" % ack_s)
        if time.time() - t0 > wait_s:
            raise HubTimeout("[pgq] %ss 内未完成 (请求 %s 仍在远端执行)" % (wait_s, rid))
        time.sleep(0.3)


def request(p, req, wait_s):
    req.setdefault("id", new_id())
    offset, n = send_request(p, req)
    return collect(p, req["id"], offset, wait_s, ack_timeout(n))


def _need_session(p):
    bad = _session_problem(p)
    if bad:
        raise HubError("[pgq] 长连接已断: %s → 按 SKILL §2 Step 1 重新登录" % bad)


def _fail_text(items):
    return "; ".join(str((d or {}).get("error")) for t, d in items if t == "FAIL")


def hub_info(run, wait_s=12):
    items, rc = request(_paths(run), {"action": "info"}, wait_s)
    for tag, d in items:
        if tag == "INFO":
            return d
    raise HubError("[pgq] info 失败: %s" % _fail_text(items))


def hub_jobs(run, wait_s=12):
    items, _ = request(_paths(run), {"action": "jobs"}, wait_s)
    for tag, d in items:
        if tag == "JOBS":
            return d
    raise HubError("[pgq] jobs 失败: %s" % _fail_text(items))


def _legacy_quit(p):
    offset = os.path.getsize(p["log"])
    blob = base64.b64encode(json.dumps({"id": "quit", "action": "quit"}).encode("utf-8")).decode("ascii")
    _write_fifo(p, (REQ_PREFIX + blob + "\r").encode("ascii"))
    tail = LogTail(p["log"], offset)
    for _ in range(60):
        time.sleep(0.3)
        for tag, obj in tail.lines():
            if tag == MARK_EXIT:
                return obj
    raise HubError("[pgq] 18s 内未见旧 server 退出标记, 用 bastion_session screen 检查")


def ensure_hub(run, force=False, host=DEFAULT_HOST, port=DEFAULT_PORT):
    """确保跳板机 shell 上跑着 hub (加锁, 多个窗口同时调用只会启动一个)。返回 0 成功。"""
    p = _paths(run)
    _need_session(p)
    with FileLock(p["serve_lock"]):
        state = _server_state(p)
        if state == "starting":
            for _ in range(60):
                time.sleep(0.5)
                state = _server_state(p)
                if not state == "starting":
                    break
        if state == "ready":
            try:
                hub_info(run, ACK_TIMEOUT)
                print("[pgq] hub 已在运行")
                return 0
            except HubError as exc:  # 标记还在但 hub 已死 (如被踢回 koko 后重新进了 shell)
                if not force:
                    raise HubError("[pgq] hub 标记在但无回执 (%s); screen 确认停在跳板机 shell 后加 --force 重新注入" % exc)
                print("[pgq] hub 无回执, 重新注入")
        if state == "legacy":
            if not force:
                raise HubError("[pgq] 跳板机上是旧版串行 pgq server (不支持并发): 加 --force 让它退出并换成 hub "
                               "(不需要 MFA; 之后需 pgq auth)")
            print("[pgq] 旧 server 已退出: %s" % json.dumps(_legacy_quit(p)))
        src = open(os.path.abspath(__file__), encoding="utf-8").read().replace("\r\n", "\n")
        if "\t" in src or chr(33) in src or HEREDOC in src.splitlines():
            raise HubError("[pgq] source contains TAB / '%s' / heredoc terminator line; cannot inject" % chr(33))
        blob = base64.b64encode(json.dumps({"host": host, "port": port}).encode("utf-8")).decode("ascii")
        # 源码走 fd 3 的 heredoc, stdin 留给终端 (hub 从这里收请求)
        payload = "python3 -u /dev/fd/3 server %s 3<<'%s'\n%s\n%s\n" % (blob, HEREDOC, src.rstrip("\n"), HEREDOC)
        since = os.path.getsize(p["log"])  # 只看本次注入之后的标记, 旧 hub 的退出标记不算
        _write_fifo(p, payload.encode("utf-8"))
        print("[pgq] hub injected (%d bytes), 等待就绪 (源码经 PTY 慢速上行, 约需十几秒)..." % len(payload))
        for _ in range(500):
            time.sleep(0.3)
            state = _server_state(p, since)
            if state in ("ready", "exited"):
                break
        if state == "ready":
            print("[pgq] hub READY — 多个窗口可同时 q / gpu run; 查库前需 auth 一次 (q 会自动做)")
            return 0
        print("[pgq] hub 未就绪 (state=%s): 用 bastion_session screen 确认是否停在跳板机 shell" % state)
        return 1


def hub_auth(run, db="gogoal", user=""):
    """密码仅从本人交互终端或临时环境变量获取；按账号存入远端 hub 内存。"""
    if not user:
        raise HubError("[pgq] 在 config.json 填写本人数据库账号，或显式指定 --user；不使用作者账号")
    password = os.environ.get("AQH_DB_PASSWORD")
    if not password:
        import getpass
        if not sys.stdin.isatty():
            raise HubError("[pgq] 请在本人交互终端输入数据库密码，或通过临时环境变量提供")
        password = getpass.getpass("本人数据库密码（不回显）：")
    req = {"action": "auth", "database": DB_ALIASES.get(db, db), "user": user, "password": password}
    items, rc = request(_paths(run), req, 90)
    if rc == 0:
        print("[pgq] auth OK (%s as %s)" % (req["database"], user))
        return 0
    print("[pgq] auth 失败: %s → 请本人核对账号、密码及授权，不保存密码到分享包" % _fail_text(items))
    return 1


def cmd_status(a):
    p = _paths(a.run)
    sess = _pid_alive(p["pid"])
    ka = _pid_alive(p["ka_pid"])
    bad = _session_problem(p)
    state = _server_state(p) if not bad else "-"
    size = os.path.getsize(p["log"]) if os.path.exists(p["log"]) else 0
    idle = int(time.time() - os.path.getmtime(p["log"])) if size else -1
    print("[pgq] run       : %s" % a.run)
    print("[pgq] session   : %s" % ("ALIVE pid=%s" % sess if not bad else "DOWN (%s)" % bad))
    print("[pgq] keepalive : %s" % ("ON pid=%s" % ka if ka else "OFF"))
    print("[pgq] server    : %s" % state)
    print("[pgq] out.log   : %d bytes, 最后输出 %ss 前" % (size, idle))
    info = None
    if state == "ready":
        try:
            info = hub_info(a.run)
            print("[pgq] hub       : pid=%s uptime=%ss requests=%s jobs=%s db_auth=%s idle_conns=%s" % (
                info["pid"], info["uptime_s"], info["requests"], info["jobs"], info["auth"],
                json.dumps(info.get("idle_conns", {}))))
        except HubError as exc:
            print("[pgq] hub       : 无响应 (%s)" % exc)
    if bad:
        nxt = "重新登录 (Step 1-2), 再 serve"
    elif state == "ready" and info is not None:
        nxt = "直接 q 查询 (多窗口可并发)" + ("" if info["auth"] else "; 首次查询会自动 auth") + \
              ("" if ka else "; 先开 keepalive")
    elif state == "ready":
        nxt = "hub 标记在但无回执: screen 检查 (可能被踢回 koko 菜单)"
    elif state == "legacy":
        nxt = "旧版串行 server: serve --force 升级为 hub (不需 MFA)"
    elif state == "starting":
        nxt = "hub 启动中, 稍等再 status"
    else:
        nxt = "screen 确认停在跳板机 shell 后 serve (若在 koko 菜单则先做 Step 2)"
    print("[pgq] next      : %s" % nxt)
    return 0 if (not bad and info is not None) else 1


def cmd_serve(a):
    return ensure_hub(a.run, a.force, a.host, a.port)


def cmd_auth(a):
    _need_session(_paths(a.run))
    return hub_auth(a.run, a.db, a.user)


def cmd_q(a):
    p = _paths(a.run)
    _need_session(p)
    state = _server_state(p)
    if not state == "ready":
        raise HubError("[pgq] server 状态=%s, 先 serve (见 SKILL §2 Step 3)" % state)
    if a.action == "sql" and not a.sql:
        raise HubError("[pgq] --action sql 需要 --sql")
    if a.action in ("describe", "encoding") and not a.table:
        raise HubError("[pgq] --action %s 需要 --table" % a.action)
    if a.action not in ("info",) and not a.user:
        raise HubError("[pgq] 请配置本人数据库账号或显式指定 --user")

    def make_req():
        return {"id": new_id(), "action": a.action, "database": DB_ALIASES.get(a.db, a.db),
                "user": a.user, "table": a.table, "schema": a.schema, "sql": a.sql, "limit": a.limit,
                "exact_count": a.exact_count, "timeout": a.timeout}

    req = make_req()
    got, rc = request(p, req, a.timeout + 60)
    if rc and "not authenticated" in _fail_text(got):
        print("[pgq] hub 尚未持有数据库密码, 自动 auth")
        if hub_auth(a.run, req["database"], a.user):
            return 1
        req = make_req()
        got, rc = request(p, req, a.timeout + 60)
    # 默认结果文件按请求 id 区分, 并发窗口不会互相覆盖
    out_path = a.out or os.path.join(RESULTS_DIR, "%s_%s.txt" % (a.action, req["id"]))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    counts = {}
    with open(out_path, "w", encoding="utf-8") as out:
        out.write(BEGIN_TAG + "|" + json.dumps({"id": req["id"], "action": a.action}) + "\n")
        for tag, obj in got:
            counts[tag] = counts.get(tag, 0) + 1
            out.write(tag + "|" + json.dumps(obj, ensure_ascii=False) + "\n")
        out.write(END_TAG + "|" + json.dumps({"id": req["id"], "rc": rc}) + "\n")
    print("[pgq] %s %s on %s as %s -> rc=%s" % (req["id"], a.action, req["database"], a.user, rc))
    print("[pgq] tags: %s" % json.dumps(counts, sort_keys=True))
    print("[pgq] result -> %s" % out_path)
    return 0 if rc == 0 else 1


def hub_shutdown(run, force=False):
    p = _paths(run)
    _need_session(p)
    state = _server_state(p)
    if state == "legacy":
        print("[pgq] 旧 server exited: %s" % json.dumps(_legacy_quit(p)))
        return 0
    if not state == "ready":
        print("[pgq] server 未在运行")
        return 0
    jobs = hub_jobs(run)
    if jobs and not force:
        print("[pgq] hub 上还有 %d 个任务在跑 (可能属于别的窗口), 拒绝退出; 确认要中止它们加 --force:" % len(jobs))
        for j in jobs:
            print("  %s pid=%s %ss  %s" % (j["job"], j["pid"], j["age_s"], j["cmd"]))
        return 1
    offset = os.path.getsize(p["log"])
    blob = base64.b64encode(json.dumps({"id": "quit", "action": "quit"}).encode("utf-8")).decode("ascii")
    _write_fifo(p, (REQ_PREFIX + blob + "\r").encode("ascii"))
    tail = LogTail(p["log"], offset)
    for _ in range(60):
        time.sleep(0.3)
        for tag, obj in tail.lines():
            if tag == MARK_EXIT:
                print("[pgq] hub exited: %s" % json.dumps(obj))
                return 0
    print("[pgq] 18s 内未见退出标记, 用 bastion_session screen 检查")
    return 1


def cmd_shutdown(a):
    return hub_shutdown(a.run, a.force)


def _load_db_cfg():
    explicit = os.environ.get("AQH_ACCESS_CONFIG", "").strip()
    if explicit:
        if not os.path.exists(explicit):
            raise SystemExit("AQH_ACCESS_CONFIG 指定的配置文件不存在")
        with open(explicit, encoding="utf-8-sig") as f:
            return (json.load(f).get("database") or {})
    candidates = (
        os.path.join(os.getcwd(), "config.json"),
        os.path.join(SKILL_DIR, "config.json"),
        os.path.join(PACKAGE_ROOT, "config.json"),
        os.path.join(SKILL_DIR, "config.example.json"),
        os.path.join(PACKAGE_ROOT, "config.example.json"),
    )
    for path in candidates:
        if os.path.isfile(path):
            with open(path, encoding="utf-8-sig") as f:
                return (json.load(f).get("database") or {})
    return {}


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "server":
        return run_server(sys.argv[2])
    db_cfg = _load_db_cfg()
    db_host = db_cfg.get("host") or DEFAULT_HOST
    db_port = int(db_cfg.get("port", DEFAULT_PORT))
    db_user = db_cfg.get("user") or ""
    db_name = db_cfg.get("default_db") or "gogoal"
    ap = argparse.ArgumentParser(description="aliyun-db-readonly read-only query via a shared concurrent bastion hub")
    sub = ap.add_subparsers(dest="mode")
    sub.required = True
    run_help = "共享包的会话目录，默认 /tmp/aqh-team-access/db"

    s = sub.add_parser("status", help="检查长连接各层状态")
    s.add_argument("--run", default="/tmp/aqh-team-access/db", help=run_help)
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("serve", help="在跳板机 shell 上启动常驻 hub (已在运行则直接返回)")
    s.add_argument("--run", default="/tmp/aqh-team-access/db", help=run_help)
    s.add_argument("--host", default=db_host)
    s.add_argument("--port", type=int, default=db_port)
    s.add_argument("--force", action="store_true", help="跳板机上是旧版 server 时先让它退出")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("auth", help="本人数据库密码交互输入或取自临时环境变量，仅驻留 hub 内存")
    s.add_argument("--run", default="/tmp/aqh-team-access/db", help=run_help)
    s.add_argument("--db", default=db_name, help="用来验证密码的库")
    s.add_argument("--user", default=db_user, help="本人的已授权数据库账号")
    s.set_defaults(fn=cmd_auth)

    s = sub.add_parser("q", help="发一次查询, 结果 UTF-8 落盘")
    s.add_argument("--run", default="/tmp/aqh-team-access/db", help=run_help)
    s.add_argument("--db", default=db_name, help="gogoal | gild | 完整库名")
    s.add_argument("--user", default=db_user, help="本人的已授权数据库账号")
    s.add_argument("--action", required=True, choices=sorted(list(ACTIONS) + ["info"]))
    s.add_argument("--table", help="describe/encoding: 表名 或 schema.表名 (大小写不敏感)")
    s.add_argument("--schema", default="public", help="tables: schema 名, '*' 表示全部非系统 schema")
    s.add_argument("--sql", help="sql: 单条只读语句")
    s.add_argument("--limit", type=int, default=20, help="样本/回显行数上限")
    s.add_argument("--exact-count", action="store_true", help="describe: 额外跑 count(*) (大表慢)")
    s.add_argument("--timeout", type=int, default=90, help="statement_timeout 秒 (本地等待 = 此值 + 60)")
    s.add_argument("--out", help="结果文件 (默认 <skill目录>/results/<action>_<请求id>.txt)")
    s.set_defaults(fn=cmd_q)

    s = sub.add_parser("shutdown", help="让 hub 退出 (有任务在跑时需 --force)")
    s.add_argument("--run", default="/tmp/aqh-team-access/db", help=run_help)
    s.add_argument("--force", action="store_true", help="即使还有任务在跑也退出 (会中止它们)")
    s.set_defaults(fn=cmd_shutdown)

    a = ap.parse_args()
    os.umask(0o077)
    try:
        return a.fn(a)
    except HubError as exc:  # 打到 stdout: PowerShell 会把 wsl 的 stderr 中文解码成乱码
        print(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
