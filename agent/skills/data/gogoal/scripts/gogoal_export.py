#!/usr/bin/env python3
"""朝阳永续 (GoGoal) 数据库一键导出脚本（自包含，单文件部署）。

> AQH 内置 (2026-05-12 从 AlchemistAutoQuant 物理迁移)
> 配套位置: agent/plugins/common/auto-data/skills/gogoal/scripts/gogoal_export.py
> 本机导入侧: agent/plugins/common/auto-data/skills/gogoal/scripts/{gogoal_import,gogoal_merge_incr,validate_import}.py
> 远端导出 → 邮件搬运 tar.gz → AQH 本地 gogoal_import → .data/raw/gogoal/

将此文件复制到 GoGoal Oracle RAC (10.70.13.27-29) 可达的环境中执行 (非 AQH 本机)。
Oracle → parquet (zstd) → tar.gz → ≤48MB 分片 → 邮件搬运。

依赖 (仅在远端 Oracle 服务器侧): pip install oracledb sqlalchemy pandas pyarrow

用法:
    python3 gogoal_export.py --list
    python3 gogoal_export.py --only consensus consensus_roll report
    python3 gogoal_export.py --only consensus --year-start 2015
    python3 gogoal_export.py --dry-run --only consensus
    python3 gogoal_export.py --max-mb 40

    # 增量模式 — 仅导出最近 N 天:
    python3 gogoal_export.py -i 30 --only consensus_roll
    python3 gogoal_export.py --incremental 15
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import traceback
from datetime import datetime, timedelta
import pathlib
from pathlib import Path

import pandas as pd

# oracledb / sqlalchemy 仅在远端 Oracle 服务器上需要;
# AQH 本机用 --list / --dry-run 时不应触发 ImportError.
try:
    import oracledb
    from sqlalchemy import create_engine, text
    _HAS_ORACLE = True
except ImportError:
    oracledb = None
    create_engine = None
    text = None
    _HAS_ORACLE = False

# =============================================================================
# 配置区
# =============================================================================
ORACLE_CLIENT_DIR = None
if _HAS_ORACLE:
    oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)

# 凭据一律外置 —— 2026-09-09 之前这里硬编码着用户名/密码/主机, 而本文件在 git 里。
# 用法与 gild_export.py 完全一致: 同目录放 gogoal_export_config.json,
# 或设 GOGOAL_ORACLE_USER / _PASSWORD / _HOST / _SERVICE_NAME 环境变量。
# ⚠ git 历史里仍有旧的明文凭据, 需要单独轮换密码, 改这个文件删不掉历史。
CONFIG_FILE_NAME = "gogoal_export_config.json"   # 与本脚本同目录 / CWD, 模板见 .example
CONFIG_PATH_ENV = "GOGOAL_EXPORT_CONFIG"         # 显式指定配置文件路径
DEFAULT_ORACLE_PORT = 1521

_CONN_HINT = f"""GoGoal Oracle 连接凭据未配置。任选一种 (优先级从高到低):

  1) 命令行直接给完整连接串:
       python3 gogoal_export.py --conn-str 'oracle+oracledb://<user>:<pwd>@(DESCRIPTION=...)' ...

  2) 配置文件 (默认在本脚本同目录或当前目录找 {CONFIG_FILE_NAME}, 或 --config <path>):
       {{
         "user": "<用户名>",
         "password": "<密码>",
         "host": "<主机 IP>",
         "port": {DEFAULT_ORACLE_PORT},
         "service_name": "<服务名>"
       }}
     模板见 {CONFIG_FILE_NAME.replace(".json", ".example.json")};
     该文件已被 AQH .gitignore 排除, 复制到远端后请自行创建 (chmod 600)。

  3) 环境变量:
       export GOGOAL_ORACLE_USER=<用户名>
       export GOGOAL_ORACLE_PASSWORD=<密码>
       export GOGOAL_ORACLE_HOST=<主机 IP>
       export GOGOAL_ORACLE_SERVICE_NAME=<服务名>
       export GOGOAL_ORACLE_PORT={DEFAULT_ORACLE_PORT}          # 可选
       # 或整串: export GOGOAL_ORACLE_CONN_STR='oracle+oracledb://...'

--list / --dry-run 不连库, 无需凭据。"""


def _read_json_config(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"聚源导出配置文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"配置文件顶层必须是 JSON object: {path}")
    return data


def _discover_config_path(explicit: str | None) -> Path | None:
    """定位配置文件: --config > 环境变量 > 脚本同目录 > 当前目录。"""
    if explicit:
        return Path(explicit).expanduser()
    if os.environ.get(CONFIG_PATH_ENV):
        return Path(os.environ[CONFIG_PATH_ENV]).expanduser()
    for candidate in (Path(__file__).resolve().parent / CONFIG_FILE_NAME,
                      Path.cwd() / CONFIG_FILE_NAME):
        if candidate.exists():
            return candidate
    return None


def resolve_conn_str(conn_str: str | None = None, config_path: str | None = None) -> str:
    """解析 Oracle 连接串。优先级: --conn-str > 配置文件 > 环境变量。"""
    if conn_str:
        return conn_str

    cfg: dict = {}
    path = _discover_config_path(config_path)
    if path is not None:
        cfg = _read_json_config(path)
        print(f"[配置] 读取 {path}")

    env_map = {
        "conn_str": "GOGOAL_ORACLE_CONN_STR",
        "user": "GOGOAL_ORACLE_USER",
        "password": "GOGOAL_ORACLE_PASSWORD",
        "host": "GOGOAL_ORACLE_HOST",
        "port": "GOGOAL_ORACLE_PORT",
        "service_name": "GOGOAL_ORACLE_SERVICE_NAME",
    }
    for key, env_name in env_map.items():
        if not cfg.get(key) and os.environ.get(env_name):
            cfg[key] = os.environ[env_name]

    if cfg.get("conn_str"):
        return str(cfg["conn_str"])

    missing = [k for k in ("user", "password", "host", "service_name")
               if not str(cfg.get(k) or "").strip()]
    if missing:
        print(f"\n[凭据] 缺少字段: {', '.join(missing)}\n", file=sys.stderr)
        print(_CONN_HINT, file=sys.stderr)
        sys.exit(1)

    port = int(cfg.get("port") or DEFAULT_ORACLE_PORT)
    # quote_plus: 用户名/密码含 @ : / 等字符时不会破坏 URL 结构
    return (
        f"oracle+oracledb://{quote_plus(str(cfg['user']))}:{quote_plus(str(cfg['password']))}@"
        "(DESCRIPTION="
        f"(ADDRESS=(PROTOCOL=TCP)(HOST={cfg['host']})(PORT={port}))"
        f"(CONNECT_DATA=(SERVER=DEDICATED)(SERVICE_NAME={cfg['service_name']})))"
    )


YEAR_END = datetime.now().year + 1

OUTPUT_DIR = Path("./gogoal_packages")
STAGING_DIR = Path("./gogoal_staging")
MAX_MB = 48
_INCR_META: dict[str, dict] = {}
_FAILURES: list[dict] = []
#: scan 模式完成标记 —— --resume 判断"这张表导完了没"的唯一依据
SCAN_DONE = "_scan_done.json"
_LOCK = threading.Lock()
#: Ctrl+C 后置位。worker 在任务与 chunk 边界主动退出 —— 光靠 KeyboardInterrupt
#: 不够: 它只送到主线程, worker 阻塞在 pandas.read_sql 的 C 层, 且
#: ThreadPoolExecutor 退出 with 块时会 shutdown(wait=True) 等完所有排队任务。
_STOP = threading.Event()


def _log(msg: str) -> None:
    with _LOCK:
        print(msg, flush=True)


def _install_sigint():
    """第一次 Ctrl+C 优雅停, 第二次强杀。"""
    import signal

    def handler(sig, frame):  # noqa: ANN001, ARG001
        if _STOP.is_set():
            print("\n[中断] 再次收到 Ctrl+C, 强制退出", flush=True)
            os._exit(130)
        _STOP.set()
        print("\n[中断] 收到 Ctrl+C —— 正在跑的分片会在下一个 chunk 边界停下, "
              "已完成的表保留。再按一次立即强退。", flush=True)

    try:
        signal.signal(signal.SIGINT, handler)
    except Exception:  # noqa: BLE001
        pass

# 所有表共有的系统列。
#
# GoGoal 的 entrytime/updatetime/tmstamp 是 PIT 可见性与增量合并的关键元数据。
# 历史版本曾默认丢弃这些列，导致报告/调整类因子无法复原旧 SQL 的
# ENTRYTIME 过滤。新版默认保留系统列；如个别静态表确认无用，可在
# 数据导入或 matrix 构建阶段显式裁剪。
SYSTEM_COLS = {"id", "entrytime", "updatetime", "tmstamp"}

# =============================================================================
# 工具函数
# =============================================================================

def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def _probe_min_year(engine, table: str, date_col: str):
    """查表的真实数据起点 —— 起点不靠猜, 去库里问。

    ★ 本脚本没有 year_start 配置项 (2026-09-06 用户裁定): 任何人工设定的起点都是
      范围截断, 会造成静默丢历史。探测失败返回 None, 由调用方跳过该数据集并报错。
    """
    try:
        with engine.connect() as conn:
            v = conn.execute(text(f"SELECT MIN({date_col}) FROM {table}")).scalar()
        return v.year if v is not None else None
    except Exception:
        return None


def _extract_tables(sql: str) -> list[str]:
    """从 SQL 提取涉及的真实表名 (排除子查询别名)。"""
    out = []
    for m in re.finditer(r"(?mi)\b(?:FROM|JOIN)\s+([A-Za-z_][\w$]*)", sql):
        t = m.group(1)
        if t.upper() in {"SELECT", "DUAL", "TABLE"} or len(t) <= 3:
            continue
        if t.islower() and "_" not in t:      # 形如 cf / ksp 的别名
            continue
        if t not in out:
            out.append(t)
    return out


def _err_digest(err) -> dict:
    """把异常压成"必定含 ORA 码"的摘要。

    2026-09-08 教训: 原来只存 `str(err)[:3000]`, 而 SQLAlchemy 异常串里 `[SQL: ...]`
    会把整条几千字符的 SQL 塞进中段, 3000 字一刀切后 **ORA 码经常被挤掉**, 导致
    notes_bs / notes_is 各失败 31 次却一个错误码都拿不回来。改为三层保底:
      1. ora   — 正则单独抠出所有 ORA-xxxxx 码及其后 200 字说明 (最关键, 绝不丢)
      2. head  — 异常串前 1500 字 (通常已含首个 ORA 行)
      3. tail  — 异常串后 800 字 (Oracle 有时把位置信息放在末尾)
    另存 orig (原始 DBAPI 异常) 与 statement 的 position 提示。
    """
    raw = str(err)
    d = {
        "ora": [m.group(0)[:260] for m in
                re.finditer(r"ORA-\d{5}[^\n]{0,200}", raw)][:10],
        "head": raw[:1500],
        "tail": raw[-800:] if len(raw) > 2300 else "",
        "len": len(raw),
    }
    orig = getattr(err, "orig", None)
    if orig is not None:
        d["orig"] = f"{type(orig).__name__}: {orig}"[:1200]
    return d

def capture_failure(engine, name, sql, err, staging):
    """记录失败 + **自动抓取涉及表的真实列结构**, 随包搬回本机。

    2026-09-08 用户反馈: 远端失败只打印在屏幕上, 无法带回; 且多数失败是"表不存在"或
    "列不存在"。故失败时直接查 Oracle 数据字典视图 ALL_TAB_COLUMNS / ALL_TABLES ——
    任何账号都能查自己有权限的对象, 拿到的就是权威结构, 本机据此改 SQL, 不必再人工抄。
    """
    info = {
        "dataset": name,
        "error_type": type(err).__name__,
        "error": _err_digest(err),
        "sql": sql[:5000],
        "tables": {},
    }
    for tbl in _extract_tables(sql):
        rec = {}
        try:
            with engine.connect() as conn:
                n = conn.execute(text(
                    "SELECT COUNT(*) FROM ALL_TABLES WHERE table_name = UPPER(:t)"),
                    {"t": tbl}).scalar()
                nv = conn.execute(text(
                    "SELECT COUNT(*) FROM ALL_VIEWS WHERE view_name = UPPER(:t)"),
                    {"t": tbl}).scalar()
                rec["exists"] = bool(n or nv)
                rec["kind"] = "table" if n else ("view" if nv else "缺失")
                if rec["exists"]:
                    rows = conn.execute(text(
                        "SELECT column_name, data_type, data_length, data_precision, "
                        "data_scale, nullable FROM ALL_TAB_COLUMNS "
                        "WHERE table_name = UPPER(:t) ORDER BY column_id"), {"t": tbl}).fetchall()
                    rec["columns"] = [
                        {"name": r[0], "type": r[1], "length": r[2],
                         "precision": r[3], "scale": r[4], "nullable": r[5]} for r in rows]
                    rec["n_columns"] = len(rows)
        except Exception as e2:  # noqa: BLE001
            rec["probe_error"] = f"{type(e2).__name__}: {e2}"[:300]
        info["tables"][tbl] = rec

    _FAILURES.append(info)
    d = staging / "_failures"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    miss = [t for t, r in info["tables"].items() if not r.get("exists")]
    print(f"  [已捕获失败结构 → _failures/{name}.json"
          + (f"; 表缺失: {miss}" if miss else "") + "]", flush=True)

def create_manifest(staging, file_results, incremental=False, lookback_days=None):
    manifest = {
        "export_time": datetime.now().isoformat(),
        "incremental": incremental,
        # ★ 单位是**交易日**不是自然日 (用户 2026-09-16 定); since 是实际窗口起点
        "lookback_trading_days": lookback_days if incremental else None,
        "since": since if incremental else None,
        "incr_meta": dict(_INCR_META) if incremental else {},
        "datasets": {},
        "files": [],
        "total_rows": 0,
        "total_size": 0,
    }
    for rel_path, rows in file_results:
        full_path = staging / rel_path
        if not full_path.exists():
            continue
        size = full_path.stat().st_size
        ds_name = rel_path.split("/")[0]
        if ds_name not in manifest["datasets"]:
            manifest["datasets"][ds_name] = {"files": 0, "rows": 0, "size": 0}
        manifest["datasets"][ds_name]["files"] += 1
        manifest["datasets"][ds_name]["rows"] += rows
        manifest["datasets"][ds_name]["size"] += size
        md5 = hashlib.md5(full_path.read_bytes()).hexdigest()
        manifest["files"].append({"path": rel_path, "size": size, "rows": rows, "md5": md5})
        manifest["total_rows"] += rows
        manifest["total_size"] += size
    with open(staging / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


def _tune_fetch(engine, arraysize: int) -> None:
    """把每次网络往返取回的行数从默认 100 调到 arraysize。

    **这是导出速度的最大杠杆, 不是微调。** python-oracledb 默认 `arraysize=100`,
    意味着每 100 行就是一次客户端↔Oracle 的网络往返。按库快照:
      LC_IndexComponentsWeight 2.59 亿行 → 259 万次往返
      即使单次往返只要 1ms, 光延迟就 43 分钟, 数据本身还没算。
    调到 5 万后往返降到 5188 次, 同一张表的延迟从 43 分钟压到 5 秒量级。

    prefetchrows 设成 arraysize+1: 让 Oracle 在返回第一批时就预取下一批,
    省掉每批之间的一次空等。
    """
    from sqlalchemy import event

    @event.listens_for(engine, "before_cursor_execute")
    def _set_arraysize(conn, cursor, statement, params, context, executemany):  # noqa: ANN001
        try:
            cursor.arraysize = arraysize
            cursor.prefetchrows = arraysize + 1
        except Exception:  # noqa: BLE001
            pass          # 非 Oracle 驱动或不支持时静默跳过, 不该因为调优而中断导出

def _build_year_sql(table: str, date_col: str, year: int) -> str:
    """按年取一片。用**半开区间**而不是 EXTRACT(YEAR FROM col) = :year ——
    对列套函数会让索引失效, 每个年份分片都退化成一次全表扫描 (2026-09-10 DBA 告警)。
    半开区间而不是 BETWEEN: 后者会把次年元旦零点那一刻算进来, 同一行落进两个分片。"""
    return (f"SELECT * FROM {table} "
            f"WHERE {date_col} >= :y0 AND {date_col} < :y1 ORDER BY {date_col}")


def _build_snapshot_sql(table: str) -> str:
    return f"SELECT * FROM {table}"


# ─────────────────────────────────────────────────────────────────────
# 增量 (-i N = 最近 N 个**交易日**)
# ─────────────────────────────────────────────────────────────────────
#: 交易日历来源, 按顺序探测实例里第一个存在的 —— (表, 日期列, 附加条件)。
#: ★ 朝阳永续是研究数据库, 大概率**没有**交易日历表 —— con_date 看着像日频, 实测
#:   2025 年 296 个不同取值里 16.2% 落在周末, 拿它当交易日历会把窗口算错。所以这里
#:   只列真正的日历表名, 探不到就走下面 resolve_since 的自然日放宽兜底, 不将就。
TRADING_DAY_SOURCES = (
    ("qt_trade_date", "trade_date", None),
    ("trade_calendar", "trade_date", None),
)

#: 「这一行是什么时候变的」列。实测落地的 84 张表 updatetime / tmstamp / entrytime
#: 三者都是 84/84 全覆盖, 取 updatetime。
#: ★ 不能用 con_date 这类业务日期开窗口 —— 今天新入库的旧日期研报/预测会漏掉。
SINCE_COL_CANDIDATES = ("UPDATETIME", "ENTRYTIME")


def _table_exists(engine, table: str) -> bool:
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql(f"SELECT * FROM {table} WHERE 1=0")
        return True
    except Exception:                        # noqa: BLE001
        return False


def _day_of(v):
    """把日历查询返回值化成 datetime。DATE 列直接是 datetime; VARCHAR 列是
    'YYYYMMDD' / 'YYYY-MM-DD' 字符串。"""
    if isinstance(v, datetime):
        return datetime(v.year, v.month, v.day)
    t = str(v).strip().replace("-", "")
    if len(t) >= 8 and t[:8].isdigit():
        return datetime(int(t[:4]), int(t[4:6]), int(t[6:8]))
    return None


def _nth_latest_trading_day(engine, n: int):
    """最近 n 个交易日里**最早**的那一天。取不到返回 None。

    ORDER BY + ROWNUM 而不是 FETCH FIRST —— 后者要 Oracle 12c。
    """
    for tbl, col, extra in TRADING_DAY_SOURCES:
        if not _table_exists(engine, tbl):
            continue
        today = datetime.now()
        for span in (2, 4, 12):
            lo = today - timedelta(days=n * span + 30)
            where = [f"{col} IS NOT NULL", f"{col} >= :lo", f"{col} <= :hi"]
            if extra:
                where.append(extra)
            sql = (f"SELECT MIN(d), COUNT(*) FROM ("
                   f"  SELECT d FROM ("
                   f"    SELECT DISTINCT {col} AS d FROM {tbl} WHERE {' AND '.join(where)}"
                   f"    ORDER BY d DESC"
                   f"  ) WHERE ROWNUM <= :n)")
            try:
                with engine.connect() as conn:
                    got = conn.execute(text(sql), {"lo": lo, "hi": today, "n": n}).fetchone()
            except Exception as e:           # noqa: BLE001
                print(f"  ⚠ 交易日历 {tbl}.{col} 查询失败, 换下一个: "
                      f"{type(e).__name__}: {str(e)[:80]}")
                break
            if not got or got[0] is None:
                continue
            cnt = int(got[1] or 0)
            if cnt < n and span != 12:
                continue
            d = _day_of(got[0])
            if d is None:
                continue
            print(f"[增量] 交易日历取自 {tbl}.{col} —— 最近 {n} 个交易日实得 {cnt} 天, "
                  f"起点 {d:%Y-%m-%d}")
            return d
    return None


def resolve_since(engine, trading_days: int, since_arg: str | None) -> datetime:
    """确定增量窗口起点 (含)。

    实例里找不到交易日历时**不静默降级成 N 个自然日** —— 那会少覆盖约四成日历天数,
    是漏数据。改用 ceil(N*7/5)+5 个自然日, 宁可多覆盖: 合并是按主键去重的,
    多捞的行只是重写一遍, 少捞的行才是永久缺失。
    """
    if since_arg:
        d = _day_of(since_arg)
        if d is None:
            sys.exit(f"错误: --since 格式不对 ({since_arg!r}), 要 YYYY-MM-DD 或 YYYYMMDD")
        print(f"[增量] 起点由 --since 指定: {d:%Y-%m-%d}")
        return d
    d = _nth_latest_trading_day(engine, trading_days)
    if d is not None:
        return d
    days = -(-trading_days * 7 // 5) + 5
    d = datetime.now() - timedelta(days=days)
    d = datetime(d.year, d.month, d.day)
    print(f"[增量] 本库没有交易日历表, {trading_days} 个交易日按 {days} 个自然日折算 "
          f"(向上放宽, 宁多勿少) → 起点 {d:%Y-%m-%d}")
    return d


def _since_col_of(engine, table: str, date_col: str) -> str:
    """这张表用哪一列做增量条件。拿不到库类型时退回配置的业务日期列。"""
    kinds = _dbtypes_cached(engine, table) if engine is not None else {}
    for c in SINCE_COL_CANDIDATES:
        if kinds.get(c) in ("date", "str"):
            return c
    if kinds:
        print(f"  ⚠ {table}: 没有 {SINCE_COL_CANDIDATES} 任何一列, 增量退化到业务日期列 "
              f"{date_col} —— 今天新入库的旧日期数据会漏掉")
    return date_col


def _build_incremental_sql(table: str, col: str) -> str:
    """整张表按更新时间开窗, 其余一个条件都不加。绑定值直接给 datetime, 不对列套
    TRUNC/TO_CHAR —— 套了索引就失效, 增量退化成全表扫描。"""
    return f"SELECT * FROM {table} WHERE {col} >= :since ORDER BY {col}"


# =============================================================================
# DATASETS 注册
# =============================================================================
# =============================================================================
# 本实例没有的表 (2026-09-11, 证据: probe_index --src gogoal 实测)
# =============================================================================
# 这 18 张全是 _cicc (中金) / _gics 两套行业分类的衍生表, 在 ALL_TABLES 查不到
# 统计信息、也没有任何索引 —— 整组未部署或未授权, 不是零散缺失。本地一条数据都没有,
# 说明从来没导出成功过, 每轮全量都在白跑并留下一串失败。
#
# 不删 DATASETS 定义 —— 日后开通权限, 去掉这里的登记即可恢复; 删了反而丢失
# 「我们要过这个数据、它的表名和口径长什么样」的记录。
# 默认全量导出时自动跳过; --only 显式点名时仍然尝试, 用来复查权限是否已开通。
UNAVAILABLE_TABLES = {
    "sentiment_adjust_speed_cicc": "der_adjust_speed_cicc",
    "sentiment_adjust_speed_gics": "der_adjust_speed_gics",
    "sentiment_con_dev_cicc": "der_con_dev_cicc",
    "sentiment_con_dev_gics": "der_con_dev_gics",
    "sentiment_con_dev_roll_cicc": "der_con_dev_roll_cicc",
    "sentiment_con_dev_roll_gics": "der_con_dev_roll_gics",
    "sentiment_conf_cicc": "der_conf_cicc",
    "sentiment_conf_gics": "der_conf_gics",
    "sentiment_const_adjust_cicc": "der_const_adjust_cicc",
    "sentiment_const_adjust_gics": "der_const_adjust_gics",
    "sentiment_diver_cicc": "der_diver_cicc",
    "sentiment_diver_gics": "der_diver_gics",
    "sentiment_focus_cicc": "der_focus_cicc",
    "sentiment_focus_gics": "der_focus_gics",
    "sentiment_organ_focus_cicc": "der_organ_focus_cicc",
    "sentiment_organ_focus_gics": "der_organ_focus_gics",
    "sentiment_rating_strength_cicc": "der_rating_strength_cicc",
    "sentiment_rating_strength_gics": "der_rating_strength_gics",
}


DATASETS: dict[str, dict] = {
    # ─── 一致预期 (核心) ─────────────────────────────────────────────
    "consensus": {
        "desc": "个股一致预期数据 (con_forecast_stk, 按年度+预测年拆分)",
        "type": "by_year",
        "table": "con_forecast_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "consensus_roll": {
        "desc": "个股一致预期滚动TTM (con_forecast_roll_stk, = MKT forecast源)",
        "type": "by_year",
        "table": "con_forecast_roll_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date"],
    },
    "consensus_rating": {
        "desc": "个股一致预期评级 (con_rating_stk)",
        "type": "by_year",
        "table": "con_rating_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "consensus_target_price": {
        "desc": "个股一致预期目标价 (con_target_price_stk)",
        "type": "by_year",
        "table": "con_target_price_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "consensus_idx": {
        "desc": "指数一致预期数据 (con_forecast_idx)",
        "type": "by_year",
        "table": "con_forecast_idx",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "consensus_roll_idx": {
        "desc": "指数一致预期滚动 (con_forecast_roll_idx)",
        "type": "by_year",
        "table": "con_forecast_roll_idx",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date"],
    },
    # ─── 卖方预测 ─────────────────────────────────────────────────────
    "report": {
        "desc": "卖方预测数据 (rpt_forecast_stk, 含EPS/PE/评级/目标价)",
        "type": "by_year",
        "table": "rpt_forecast_stk",
        "date_col": "create_date",
        "path": "{year}",
        "dedup_keys": ["report_id", "report_year", "report_quarter"],
        "preserve_system_cols": ["id", "entrytime", "updatetime", "tmstamp"],
    },
    "rating_adjust": {
        "desc": "报告评级调整 (rpt_rating_adjust)",
        "type": "by_year",
        "table": "rpt_rating_adjust",
        "date_col": "current_create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
    },
    "earnings_adjust": {
        "desc": "报告盈利预测调整 (rpt_earnings_adjust)",
        "type": "by_year",
        "table": "rpt_earnings_adjust",
        "date_col": "current_create_date",
        "path": "{year}",
        "dedup_keys": ["report_id", "report_year", "previous_create_date"],
        "preserve_system_cols": ["id", "entrytime", "updatetime", "tmstamp"],
    },
    "target_price_adjust": {
        "desc": "报告目标价调整 (rpt_target_price_adjust)",
        "type": "by_year",
        "table": "rpt_target_price_adjust",
        "date_col": "current_create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
    },
    "report_author": {
        "desc": "研报与研究员对应 (rpt_report_author)",
        "type": "snapshot",
        "table": "rpt_report_author",
        "path": "all",
    },
    "report_capital": {
        "desc": "报告股本 (rpt_report_capital)",
        "type": "by_year",
        "table": "rpt_report_capital",
        "date_col": "create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
    },
    "report_event": {
        "desc": "报告事件提示 (rpt_report_event)",
        "type": "by_year",
        "table": "rpt_report_event",
        "date_col": "create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
    },
    "rating_compare": {
        "desc": "卖方评级对照表 (rpt_rating_compare)",
        "type": "snapshot",
        "table": "rpt_rating_compare",
        "path": "all",
    },
    "gogoal_rating": {
        "desc": "Go-Goal评级表 (rpt_gogoal_rating)",
        "type": "snapshot",
        "table": "rpt_gogoal_rating",
        "path": "all",
    },
    "report_type": {
        "desc": "报告分类表 (rpt_report_type)",
        "type": "snapshot",
        "table": "rpt_report_type",
        "path": "all",
    },
    "report_reliability": {
        "desc": "非个股报告可信度 (rpt_report_reliability)",
        "type": "snapshot",
        "table": "rpt_report_reliability",
        "path": "all",
    },
    "new_fortune_author": {
        "desc": "新财富研究员 (der_new_fortune_author)",
        "type": "snapshot",
        "table": "der_new_fortune_author",
        "path": "all",
    },
    "crystalball_author": {
        "desc": "水晶球奖研究员 (der_crystalball_author)",
        "type": "snapshot",
        "table": "der_crystalball_author",
        "path": "all",
    },
    # ─── 基础数据 (快照) ──────────────────────────────────────────────
    "stk_info": {
        "desc": "股票基础信息 (bas_stk_information)",
        "type": "snapshot",
        "table": "bas_stk_information",
        "path": "all",
    },
    "organ_info": {
        "desc": "机构信息 (rpt_organ_information)",
        "type": "snapshot",
        "table": "rpt_organ_information",
        "path": "all",
    },
    "author_info": {
        "desc": "研究员信息 (rpt_author_information)",
        "type": "snapshot",
        "table": "rpt_author_information",
        "path": "all",
    },
    "trade_date": {
        "desc": "交易日期表 (qt_trade_date)",
        "type": "snapshot",
        "table": "qt_trade_date",
        "path": "all",
    },
    # ─── 基础数据 (时序) ────────────────────────────────────────────────
    "stk_daily": {
        "desc": "股票历史行情日频 (qt_stk_daily)",
        "type": "by_year",
        "table": "qt_stk_daily",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
    },
    "perf_forecast": {
        "desc": "业绩预告 (fin_performance_forecast)",
        "type": "by_year",
        "table": "fin_performance_forecast",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
    },
    "perf_express": {
        "desc": "业绩快报 (fin_performance_express)",
        "type": "by_year",
        "table": "fin_performance_express",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
    },
    "fin_main": {
        "desc": "主要财务数据 (fin_main_indicators)",
        "type": "by_year",
        "table": "fin_main_indicators",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
    },
    "idx_constituents": {
        "desc": "指数成分股 (qt_idx_constituents)",
        "type": "by_year",
        "table": "qt_idx_constituents",
        "date_col": "into_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "into_date"],
    },
    "indus_categories": {
        "desc": "行业分类标准 (qt_indus_categories)",
        "type": "snapshot",
        "table": "qt_indus_categories",
        "path": "all",
    },
    "indus_constituents": {
        "desc": "行业成分股 (qt_indus_constituents)",
        "type": "by_year",
        "table": "qt_indus_constituents",
        "date_col": "into_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "into_date"],
    },
    "cap_structure": {
        "desc": "公司股本结构 (bas_comp_capstructure)",
        "type": "by_year",
        "table": "bas_comp_capstructure",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
    },
    "distribution": {
        "desc": "股票分配历史 (bas_stk_hisdistribution)",
        "type": "by_year",
        "table": "bas_stk_hisdistribution",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
    },
    "risk_perf": {
        "desc": "业绩风险标签 (fin_stk_risk_perf)",
        "type": "by_year",
        "table": "fin_stk_risk_perf",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
    },
    "risk_mgmt": {
        "desc": "经营风险标签 (fin_stk_risk_mgmt)",
        "type": "by_year",
        "table": "fin_stk_risk_mgmt",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
    },
    "risk_ann": {
        "desc": "公告风险标签 (fin_stk_risk_ann)",
        "type": "by_year",
        "table": "fin_stk_risk_ann",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
    },
    "risk_dflt": {
        "desc": "违约风险标签 (fin_stk_risk_dflt)",
        "type": "by_year",
        "table": "fin_stk_risk_dflt",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
    },
    "risk_delisting": {
        "desc": "退市风险标签 (fin_stk_risk_delisting)",
        "type": "by_year",
        "table": "fin_stk_risk_delisting",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
    },
    # ─── 衍生库: 情绪-个股 ──────────────────────────────────────────
    "sentiment_conf": {"desc": "个股市场信心 (der_conf_stk)", "type": "by_year", "table": "der_conf_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_focus": {"desc": "个股市场关注度 (der_focus_stk)", "type": "by_year", "table": "der_focus_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_diver": {"desc": "个股市场分歧度 (der_diver_stk)", "type": "by_year", "table": "der_diver_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev": {"desc": "个股一致预期标准差和偏离度 (der_con_dev_stk)", "type": "by_year", "table": "der_con_dev_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_roll": {"desc": "个股一致预期标准差和偏离度-滚动 (der_con_dev_roll_stk)", "type": "by_year", "table": "der_con_dev_roll_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    # ─── 衍生库: 情绪-指数 ──────────────────────────────────────────
    "sentiment_conf_idx": {"desc": "指数市场信心 (der_conf_idx)", "type": "by_year", "table": "der_conf_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_focus_idx": {"desc": "指数市场关注度 (der_focus_idx)", "type": "by_year", "table": "der_focus_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_organ_focus_idx": {"desc": "指数分机构关注度 (der_organ_focus_idx)", "type": "by_year", "table": "der_organ_focus_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_diver_idx": {"desc": "指数市场分歧度 (der_diver_idx)", "type": "by_year", "table": "der_diver_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_idx": {"desc": "指数一致预期标准差和偏离度 (der_con_dev_idx)", "type": "by_year", "table": "der_con_dev_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_roll_idx": {"desc": "指数一致预期标准差和偏离度-滚动 (der_con_dev_roll_idx)", "type": "by_year", "table": "der_con_dev_roll_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_adjust_speed_idx": {"desc": "指数调整速度和广度 (der_adjust_speed_idx)", "type": "by_year", "table": "der_adjust_speed_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_rating_strength_idx": {"desc": "指数一致预期评级强度 (der_rating_strength_idx)", "type": "by_year", "table": "der_rating_strength_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_const_adjust_idx": {"desc": "指数成分股盈利预测调整 (der_const_adjust_idx)", "type": "by_year", "table": "der_const_adjust_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    # ─── 衍生库: 情绪-行业 (4分类×9指标=36表) ─────────────────────────
    "sentiment_conf_sw": {"desc": "申万行业市场信心 (der_conf_sw)", "type": "by_year", "table": "der_conf_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_conf_gics": {"desc": "GICS行业市场信心 (der_conf_gics)", "type": "by_year", "table": "der_conf_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_conf_cicc": {"desc": "中金行业市场信心 (der_conf_cicc)", "type": "by_year", "table": "der_conf_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_conf_citic": {"desc": "中信行业市场信心 (der_conf_citic)", "type": "by_year", "table": "der_conf_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_focus_sw": {"desc": "申万行业市场关注度 (der_focus_sw)", "type": "by_year", "table": "der_focus_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_focus_gics": {"desc": "GICS行业市场关注度 (der_focus_gics)", "type": "by_year", "table": "der_focus_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_focus_cicc": {"desc": "中金行业市场关注度 (der_focus_cicc)", "type": "by_year", "table": "der_focus_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_focus_citic": {"desc": "中信行业市场关注度 (der_focus_citic)", "type": "by_year", "table": "der_focus_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_organ_focus_sw": {"desc": "申万行业分机构关注度 (der_organ_focus_sw)", "type": "by_year", "table": "der_organ_focus_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_organ_focus_gics": {"desc": "GICS行业分机构关注度 (der_organ_focus_gics)", "type": "by_year", "table": "der_organ_focus_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_organ_focus_cicc": {"desc": "中金行业分机构关注度 (der_organ_focus_cicc)", "type": "by_year", "table": "der_organ_focus_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_organ_focus_citic": {"desc": "中信行业分机构关注度 (der_organ_focus_citic)", "type": "by_year", "table": "der_organ_focus_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_diver_sw": {"desc": "申万行业市场分歧度 (der_diver_sw)", "type": "by_year", "table": "der_diver_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_diver_gics": {"desc": "GICS行业市场分歧度 (der_diver_gics)", "type": "by_year", "table": "der_diver_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_diver_cicc": {"desc": "中金行业市场分歧度 (der_diver_cicc)", "type": "by_year", "table": "der_diver_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_diver_citic": {"desc": "中信行业市场分歧度 (der_diver_citic)", "type": "by_year", "table": "der_diver_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_sw": {"desc": "申万行业标准差和偏离度 (der_con_dev_sw)", "type": "by_year", "table": "der_con_dev_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_gics": {"desc": "GICS行业标准差和偏离度 (der_con_dev_gics)", "type": "by_year", "table": "der_con_dev_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_cicc": {"desc": "中金行业标准差和偏离度 (der_con_dev_cicc)", "type": "by_year", "table": "der_con_dev_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_citic": {"desc": "中信行业标准差和偏离度 (der_con_dev_citic)", "type": "by_year", "table": "der_con_dev_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_roll_sw": {"desc": "申万行业标准差和偏离度-滚动 (der_con_dev_roll_sw)", "type": "by_year", "table": "der_con_dev_roll_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_roll_gics": {"desc": "GICS行业标准差和偏离度-滚动 (der_con_dev_roll_gics)", "type": "by_year", "table": "der_con_dev_roll_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_roll_cicc": {"desc": "中金行业标准差和偏离度-滚动 (der_con_dev_roll_cicc)", "type": "by_year", "table": "der_con_dev_roll_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_con_dev_roll_citic": {"desc": "中信行业标准差和偏离度-滚动 (der_con_dev_roll_citic)", "type": "by_year", "table": "der_con_dev_roll_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_adjust_speed_sw": {"desc": "申万行业调整速度和广度 (der_adjust_speed_sw)", "type": "by_year", "table": "der_adjust_speed_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_adjust_speed_gics": {"desc": "GICS行业调整速度和广度 (der_adjust_speed_gics)", "type": "by_year", "table": "der_adjust_speed_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_adjust_speed_cicc": {"desc": "中金行业调整速度和广度 (der_adjust_speed_cicc)", "type": "by_year", "table": "der_adjust_speed_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_adjust_speed_citic": {"desc": "中信行业调整速度和广度 (der_adjust_speed_citic)", "type": "by_year", "table": "der_adjust_speed_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_rating_strength_sw": {"desc": "申万行业一致预期评级强度 (der_rating_strength_sw)", "type": "by_year", "table": "der_rating_strength_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_rating_strength_gics": {"desc": "GICS行业一致预期评级强度 (der_rating_strength_gics)", "type": "by_year", "table": "der_rating_strength_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_rating_strength_cicc": {"desc": "中金行业一致预期评级强度 (der_rating_strength_cicc)", "type": "by_year", "table": "der_rating_strength_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_rating_strength_citic": {"desc": "中信行业一致预期评级强度 (der_rating_strength_citic)", "type": "by_year", "table": "der_rating_strength_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_const_adjust_sw": {"desc": "申万行业成分股盈利预测调整 (der_const_adjust_sw)", "type": "by_year", "table": "der_const_adjust_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_const_adjust_gics": {"desc": "GICS行业成分股盈利预测调整 (der_const_adjust_gics)", "type": "by_year", "table": "der_const_adjust_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_const_adjust_cicc": {"desc": "中金行业成分股盈利预测调整 (der_const_adjust_cicc)", "type": "by_year", "table": "der_const_adjust_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "sentiment_const_adjust_citic": {"desc": "中信行业成分股盈利预测调整 (der_const_adjust_citic)", "type": "by_year", "table": "der_const_adjust_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    # ─── 衍生库: 统计类 ──────────────────────────────────────────────
    "stat_forecast_rank": {"desc": "个股一致预期数据同业位序 (der_forecast_rank)", "type": "by_year", "table": "der_forecast_rank", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "stat_rating_strength_rank": {"desc": "个股一致预期评级强度同业位序 (der_rating_strength_rank)", "type": "by_year", "table": "der_rating_strength_rank", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "stat_forecast_roll_rank": {"desc": "个股一致预期数据同业位序-滚动 (der_forecast_roll_rank)", "type": "by_year", "table": "der_forecast_roll_rank", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "stat_forecast_adjust_num": {"desc": "个股一致预期数据调整报告数 (der_forecast_adjust_num)", "type": "by_year", "table": "der_forecast_adjust_num", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "stat_rating_adjust_num": {"desc": "个股一致预期评级调整报告数 (der_rating_adjust_num)", "type": "by_year", "table": "der_rating_adjust_num", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "stat_report_extre": {"desc": "个股报告预测数据极值 (der_report_extre)", "type": "by_year", "table": "der_report_extre", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "stat_report_num": {"desc": "个股报告数量统计 (der_report_num)", "type": "by_year", "table": "der_report_num", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    # ─── 衍生库: 超预期 ──────────────────────────────────────────────
    "prob_excess": {"desc": "可能超预期信息提示 (der_prob_excess_stock)", "type": "by_year", "table": "der_prob_excess_stock", "date_col": "declare_date", "path": "{year}", "dedup_keys": ["stock_code", "declare_date"]},
    "prob_below": {"desc": "可能低预期信息提示 (der_prob_below_stock)", "type": "by_year", "table": "der_prob_below_stock", "date_col": "declare_date", "path": "{year}", "dedup_keys": ["stock_code", "declare_date"]},
    # ─── 衍生库: 核心机构+研究员 ──────────────────────────────────────
    "organ_forecast": {"desc": "核心机构指数/行业预期 (der_organ_forecast)", "type": "by_year", "table": "der_organ_forecast", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"]},
    "author_acc_eval": {"desc": "研究员准确度评价 (der_author_acc_eval)", "type": "snapshot", "table": "der_author_acc_eval", "path": "all"},
    "author_rating_eval": {"desc": "研究员评级回报评价 (der_author_rating_eval)", "type": "snapshot", "table": "der_author_rating_eval", "path": "all"},
    "author_honor": {"desc": "研究员荣誉明细 (der_author_honor)", "type": "snapshot", "table": "der_author_honor", "path": "all"},
    "core_author": {"desc": "核心研究员 (der_core_author)", "type": "snapshot", "table": "der_core_author", "path": "all"},
    # ─── 因子库 ───────────────────────────────────────────────────────
    "factor_profit": {
        "desc": "盈利因子 (t_factor_profit_stk)",
        "type": "by_year",
        "table": "t_factor_profit_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "factor_growth": {
        "desc": "成长因子 (t_factor_growth_stk)",
        "type": "by_year",
        "table": "t_factor_growth_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "factor_value": {
        "desc": "估值因子 (t_factor_value_stk)",
        "type": "by_year",
        "table": "t_factor_value_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "factor_emotion": {
        "desc": "情绪因子 (t_factor_emotion_stk)",
        "type": "by_year",
        "table": "t_factor_emotion_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "factor_scale": {
        "desc": "规模因子 (t_factor_scale_stk)",
        "type": "by_year",
        "table": "t_factor_scale_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
    },
    "factor_score": {
        "desc": "确定性因子/个股评分 (T_Api_Stock_Score)",
        "type": "by_year",
        "table": "T_Api_Stock_Score",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date"],
    },
    # ─── 超预期/统计 ──────────────────────────────────────────────────
    "excess": {
        "desc": "业绩超预期统计 (der_excess_stock, PIT: appraisal_date)",
        "type": "by_year",
        "table": "der_excess_stock",
        "date_col": "appraisal_date",  # 评估生效日 (含实际+预测), 用作 PIT 切片
                                       # 该表 DDL 字段: declare_date(申报日, NULL when IS_PREDICTION=1)
                                       #             / appraisal_date(评估日, 一直有值)
                                       #             / entrytime/updatetime(系统时间, 不用)
        "path": "{year}",
        "dedup_keys": ["id"],  # 表主键 ID (NUMBER), 天然唯一
    },
}


def _set_dedup_keys(names: list[str], keys: list[str]) -> None:
    """Patch DATASETS merge keys for DQ and incremental merge manifests."""
    for name in names:
        if name in DATASETS:
            DATASETS[name]["dedup_keys"] = list(keys)


# GoGoal derived tables are often multi-dimensional. The historical default
# stock_code/con_date key is too narrow and can collapse valid rows during
# incremental merge; DQ also reports those valid dimensions as duplicates.
_set_dedup_keys(["consensus_rating", "consensus_target_price"], ["stock_code", "con_date"])
_set_dedup_keys(["rating_adjust", "target_price_adjust"], ["report_id", "previous_create_date"])
_set_dedup_keys(["report_capital"], ["report_id", "report_year"])
_set_dedup_keys(["cap_structure"], ["stock_code", "declare_date", "chg_startdate", "chg_type"])
_set_dedup_keys(
    ["distribution"],
    ["stock_code", "declare_date", "distri_year", "distridate_type", "distri_type", "object_type", "scheme_type", "spedistri_number"],
)
_set_dedup_keys(["fin_main"], ["stock_code", "report_year", "report_quarter", "report_type", "declare_date"])
_set_dedup_keys(
    ["idx_constituents"],
    ["index_code", "stock_code", "into_date", "out_date", "first_entrydate", "is_valid", "use_status"],
)
_set_dedup_keys(
    ["indus_constituents"],
    ["stock_code", "industry_code", "standard_code", "into_date", "out_date", "use_status"],
)
_set_dedup_keys(["perf_express"], ["stock_code", "declare_date", "report_year", "report_period"])
_set_dedup_keys(["perf_forecast"], ["stock_code", "declare_date", "report_year", "report_period", "announce_type"])
_set_dedup_keys(
    ["prob_below", "prob_excess"],
    ["stock_code", "declare_date", "report_year", "report_quarter", "information_code", "information_description"],
)
_set_dedup_keys(
    ["risk_ann"],
    ["stock_code", "trade_date", "report_date", "label_code", "title", "ann_type", "event_type"],
)
_set_dedup_keys(
    ["risk_delisting"],
    ["stock_code", "trade_date", "report_date", "label_code", "change_reason", "notice_type", "audit_opinions"],
)
_set_dedup_keys(["risk_dflt", "risk_mgmt", "risk_perf"], ["stock_code", "trade_date", "report_date", "label_code"])

_set_dedup_keys(
    ["sentiment_conf", "sentiment_diver", "sentiment_con_dev",
     "stat_forecast_adjust_num", "stat_forecast_rank", "stat_report_extre"],
    ["stock_code", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_focus", "sentiment_con_dev_roll",
     "stat_forecast_roll_rank", "stat_rating_adjust_num", "stat_rating_strength_rank", "stat_report_num"],
    ["stock_code", "con_date"],
)
_set_dedup_keys(
    ["sentiment_adjust_speed_idx", "sentiment_con_dev_idx", "sentiment_conf_idx",
     "sentiment_const_adjust_idx", "sentiment_diver_idx"],
    ["index_code", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_focus_idx", "sentiment_rating_strength_idx", "sentiment_con_dev_roll_idx"],
    ["index_code", "con_date"],
)
_set_dedup_keys(["sentiment_organ_focus_idx"], ["index_code", "organ_id", "con_date"])

_set_dedup_keys(
    ["sentiment_con_dev_citic", "sentiment_con_dev_gics", "sentiment_con_dev_cicc", "sentiment_con_dev_sw",
     "sentiment_conf_citic", "sentiment_conf_gics", "sentiment_conf_cicc", "sentiment_conf_sw",
     "sentiment_const_adjust_citic", "sentiment_const_adjust_gics", "sentiment_const_adjust_cicc", "sentiment_const_adjust_sw"],
    ["industry_code", "industry_level", "index_code", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_con_dev_roll_citic", "sentiment_con_dev_roll_gics",
     "sentiment_con_dev_roll_cicc", "sentiment_con_dev_roll_sw"],
    ["industry_code", "industry_level", "index_code", "con_date"],
)
_set_dedup_keys(
    ["sentiment_adjust_speed_citic", "sentiment_adjust_speed_gics", "sentiment_adjust_speed_cicc", "sentiment_adjust_speed_sw",
     "sentiment_diver_citic", "sentiment_diver_gics", "sentiment_diver_cicc", "sentiment_diver_sw"],
    ["industry_code", "industry_level", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_focus_citic", "sentiment_focus_gics", "sentiment_focus_cicc", "sentiment_focus_sw",
     "sentiment_rating_strength_citic", "sentiment_rating_strength_gics",
     "sentiment_rating_strength_cicc", "sentiment_rating_strength_sw"],
    ["industry_code", "industry_level", "con_date"],
)
_set_dedup_keys(
    ["sentiment_organ_focus_citic", "sentiment_organ_focus_gics",
     "sentiment_organ_focus_cicc", "sentiment_organ_focus_sw"],
    ["industry_code", "industry_level", "organ_id", "con_date"],
)
_set_dedup_keys(["organ_forecast"], ["group_code", "group_type", "organ_id", "con_date", "con_year"])

_set_dedup_keys(["author_acc_eval", "author_rating_eval"], ["author_id", "organ_id", "stock_code", "stock_type", "report_year"])
_set_dedup_keys(["author_honor"], ["author_id", "organ_id", "stock_code", "stock_type", "honor_type", "begin_date", "end_date"])
_set_dedup_keys(["author_info"], ["author_id", "organ_id", "y1", "m1"])
_set_dedup_keys(["core_author"], ["author_id", "organ_id", "stock_code", "report_year", "character_type"])
_set_dedup_keys(
    ["crystalball_author"],
    ["author_id", "organ_id", "report_year", "list_type", "industry_code", "prize_awarded", "is_in_team"],
)
_set_dedup_keys(
    ["new_fortune_author"],
    ["author_id", "organ_id", "report_year", "industry_code", "prize_awarded", "is_in_team"],
)
_set_dedup_keys(["stk_info"], ["id"])
_set_dedup_keys(["organ_info"], ["organ_id"])
_set_dedup_keys(["gogoal_rating"], ["gg_rating_code"])
_set_dedup_keys(["indus_categories"], ["standard_code", "industry_code", "industry_level"])
_set_dedup_keys(["rating_compare"], ["organ_id", "organ_rating_code", "gg_rating_code"])
_set_dedup_keys(["report_author"], ["report_id", "author_id"])
_set_dedup_keys(["report_reliability"], ["report_id"])
_set_dedup_keys(["report_type"], ["report_type"])
_set_dedup_keys(["trade_date"], ["exchange", "trade_date"])


# =============================================================================
# 导出引擎
# =============================================================================

def _get_engine(conn_str=None, config=None, workers=1, arraysize=50000):
    eng = create_engine(resolve_conn_str(conn_str, config),
                        pool_size=workers, max_overflow=0, pool_pre_ping=True)
    _tune_fetch(eng, arraysize)
    return eng


def _postprocess(df: pd.DataFrame, cfg: dict = None) -> pd.DataFrame:
    """统一后处理: 列名转小写, 可按数据集显式丢弃系统列。"""
    drop_system_cols = bool((cfg or {}).get("drop_system_cols", False))
    cols_to_drop = [
        c for c in df.columns
        if drop_system_cols and c.lower() in SYSTEM_COLS
    ]
    if cols_to_drop:
        df = df.drop(columns=cols_to_drop)
    df.columns = [c.lower() for c in df.columns]
    return df


def write_failure_log(staging):
    if not _FAILURES:
        return
    d = staging / "_failures"
    d.mkdir(parents=True, exist_ok=True)
    lines = [f"# 导出失败汇总 ({len(_FAILURES)} 个)", ""]
    for f in _FAILURES:
        lines.append(f"## {f['dataset']}")
        e = f["error"]
        if isinstance(e, dict):
            for code in e.get("ora") or ["(未解析出 ORA 码)"]:
                lines.append(f"- **{code}**")
            lines.append(f"- 异常: {f['error_type']} (原文 {e.get('len', 0)} 字)")
        else:
            lines.append(f"- 错误: {f['error_type']}: {str(e)[:300]}")
        for t, r in f["tables"].items():
            lines.append(f"- {'✓' if r.get('exists') else '❌'} 表 `{t}` "
                         f"{r.get('kind', '?')}, {r.get('n_columns', '?')} 列")
        lines.append("")
    (d / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n[失败汇总] {len(_FAILURES)} 个 → _failures/SUMMARY.md (含各表真实列结构)")



def _db_column_types(engine, table: str) -> dict[str, str]:
    """问数据库要每列的真实类型 —— 不从数据猜。返回 {列名大写: 'date'|'num'|'str'}。

    2026-09-09 故障: 首个 chunk 里全是 NULL 的列, pyarrow 推成 null 类型, 旧代码
    一律当数值提升为 float64; 后续 chunk 该列出现真实日期时 cast 直接失败
    (Unsupported cast from timestamp[us] to double), C_EX_Stock / C_EX_TargetPrice
    整张表导不出来。

    `SELECT * FROM t WHERE 1=0` 只取元数据不取行, 成本可以忽略。
    拿不到时返回空 dict, 调用方退回旧的推断逻辑 (不因为取不到类型就中断导出)。
    """
    try:
        with engine.connect() as conn:
            res = conn.exec_driver_sql(f"SELECT * FROM {table} WHERE 1=0")
            desc = res.cursor.description
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for col in desc or []:
        name, tcode = col[0], col[1]
        t = str(tcode).upper()
        if "DATE" in t or "TIMESTAMP" in t:
            out[name.upper()] = "date"
        elif "NUMBER" in t or "FLOAT" in t or "BINARY_DOUBLE" in t or "BINARY_FLOAT" in t:
            out[name.upper()] = "num"
        else:
            out[name.upper()] = "str"
    return out


def _coerce_by_db_types(df, dbtypes: dict):
    """按数据库类型把全 NULL 的列转成正确 dtype, 这样 arrow schema 一次定对。

    只动"整列都是空"的列 —— 有值的列 pandas 已经推对了, 强转反而可能损坏
    (如把带前导零的代码列转成数值)。
    """
    if not dbtypes:
        return df
    for c in df.columns:
        kind = dbtypes.get(str(c).upper())
        if not kind or not df[c].isna().all():
            continue
        if kind == "date":
            df[c] = pd.to_datetime(df[c], errors="coerce")
        elif kind == "num":
            df[c] = pd.to_numeric(df[c], errors="coerce")
        else:
            df[c] = df[c].astype("string")
    return df



#: 表 → 列类型 的进程内缓存。按年分片时同一张表要写 30+ 个分片, 每片都问一次库
#: 没必要 (`SELECT * WHERE 1=0` 虽只取元数据, 也是一次往返)。
_DBTYPE_CACHE: dict[str, dict] = {}
_DBTYPE_LOCK = threading.Lock()


def _dbtypes_cached(engine, table: str) -> dict:
    if not table:
        return {}
    key = table.upper()
    with _DBTYPE_LOCK:
        hit = _DBTYPE_CACHE.get(key)
    if hit is not None:
        return hit
    got = _db_column_types(engine, table)
    with _DBTYPE_LOCK:
        _DBTYPE_CACHE[key] = got
    return got

def _save_scan_split(engine, key, cfg, staging, chunksize=200_000):
    """**一次全表扫描**, 边读边按年份分流写各自的 parquet。

    替代原来的"每年一次 EXTRACT(YEAR FROM col) = :year"。两个问题一起解决:

    ① 重复扫描: 对列套函数让索引失效, 每个年份分片都退化成一次全表扫描。
       gild 那边实测过总账 —— 分年 592.8 亿行 vs 一次扫描 19.6 亿行, **30 倍**。
       gogoal 的 SQL 是同一个写法, 同一个坑。
    ② 整年进内存: 原来 `pd.read_sql(sql, engine)` 不带 chunksize, 一年的数据
       整块载入。这里改成流式, 内存只占一个 chunk。

    顺带去掉了 `ORDER BY {date_col}` —— 排序纯粹是 Oracle 的额外开销,
    落地后本地按年份文件组织, 顺序没有意义。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    table, date_col = cfg["table"], cfg["date_col"]
    out_dir = staging / key
    if out_dir.exists():
        stale = [f for f in out_dir.rglob("*") if f.is_file()]
        if stale:
            _log(f"  [清理] {key} 有 {len(stale)} 个未完成的旧分片, 重导前清空")
            for f in stale:
                f.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)

    path_tmpl = cfg["path"]
    dbtypes = _db_column_types(engine, cfg["table"])
    writers, schema, counts = {}, None, {}
    TMP = ".__writing__"

    def _rel(key_year: str) -> str:
        if key_year.startswith("_null_"):
            return f"{key_year}.parquet"
        return path_tmpl.format(year=key_year) + ".parquet"

    try:
        for chunk in pd.read_sql(text(f"SELECT * FROM {table}"), engine, chunksize=chunksize):
            if _STOP.is_set():
                raise KeyboardInterrupt("用户中断")
            chunk = _coerce_by_db_types(_postprocess(chunk, cfg), dbtypes)
            if chunk.empty:
                continue
            col = next((c for c in chunk.columns if c.lower() == date_col.lower()), None)
            if col is None:
                raise KeyError(f"{table} 无日期列 {date_col}; 实际列 {list(chunk.columns)[:10]}")
            ser = pd.to_datetime(chunk[col], errors="coerce")
            keys = ser.map(lambda t: f"_null_{date_col.lower()}" if pd.isna(t) else str(t.year))
            for kk, sub in chunk.groupby(keys, sort=False):
                tb = pa.Table.from_pandas(sub, preserve_index=False)
                if schema is None:
                    schema = pa.schema([pa.field(f.name, pa.float64(), nullable=True)
                                        if pa.types.is_null(f.type) else f for f in tb.schema],
                                       metadata=tb.schema.metadata)
                tb = tb.cast(schema)
                if kk not in writers:
                    fp = out_dir / _rel(kk)
                    fp.parent.mkdir(parents=True, exist_ok=True)
                    writers[kk] = pq.ParquetWriter(str(fp) + TMP, schema, compression="zstd")
                    counts[kk] = 0
                writers[kk].write_table(tb)
                counts[kk] += len(sub)
    finally:
        for w in writers.values():
            w.close()

    out = {}
    for kk, n in counts.items():
        fp = out_dir / _rel(kk)
        pathlib.Path(str(fp) + TMP).replace(fp)
        out[str(fp.relative_to(staging))] = n
    # 完成标记: --resume 只认这个, 不认"目录里有 parquet" (那可能是导到一半的残留)
    (out_dir / SCAN_DONE).write_text(json.dumps({
        "dataset": key, "table": table, "date_col": date_col, "mode": "scan",
        "rows": sum(out.values()), "files": len(out),
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False), encoding="utf-8")
    return out


def _export_by_year(engine, key: str, cfg: dict, years: list[int],
                    dry_run: bool = False, since: datetime | None = None,
                    trading_days: int | None = None):
    """按年导出时序数据集。"""
    table = cfg["table"]
    date_col = cfg["date_col"]
    path_tmpl = cfg["path"]

    staging = STAGING_DIR / key
    staging.mkdir(parents=True, exist_ok=True)

    if since is not None:
        # dry-run 连不上库, 选不出真实的条件列 —— 那就把候选摆出来, 别打印一条
        # 落在业务日期列上的 SQL 让人以为正式跑也是这么跑的
        incr_col = ("<" + "|".join(SINCE_COL_CANDIDATES) + f"|{date_col}>" if dry_run
                    else _since_col_of(engine, table, date_col))
        sql = _build_incremental_sql(table, incr_col)
        _INCR_META[key] = {
            "schema_version": "raw_incremental_v2",
            "date_col": date_col,  # legacy
            "partition_col": cfg.get("partition_col") or cfg.get("biz_date_col") or date_col,
            "biz_date_col": cfg.get("biz_date_col") or cfg.get("partition_col") or date_col,
            "pit_col": cfg.get("pit_col") or cfg.get("ann_date_col") or cfg.get("watermark_col") or date_col,
            "watermark_col": cfg.get("watermark_col") or cfg.get("pit_col") or date_col,
            "merge_key": cfg.get("merge_key") or cfg.get("dedup_keys") or [],
            "path_tmpl": f"{key}/{path_tmpl}.parquet",
            "since_col": str(incr_col).lower(),
        }
        if dry_run:
            print(f"  [DRY-RUN] SQL:\n    {sql}\n")
            return
        print(f"  增量模式: {trading_days} 个交易日 → {since:%Y-%m-%d} 起 (条件列 {incr_col})")
        df = pd.read_sql(text(sql), engine, params={"since": since})
        df = _postprocess(df, cfg)
        if df.empty:
            print(f"  无增量数据")
            return
        out_path = staging / "incr.parquet"
        df.to_parquet(out_path, compression="zstd", index=False)
        print(f"  → incr.parquet ({len(df)} rows, {_sizeof_fmt(out_path.stat().st_size)})")
        return

    total_rows = 0
    for year in years:
        sql = _build_year_sql(table, date_col, year)
        if dry_run:
            if year == years[0]:
                print(f"  [DRY-RUN] SQL:\n    {sql.replace(':year', str(year))}\n")
            continue

        try:
            df = pd.read_sql(text(sql), engine, params={"y0": datetime(year, 1, 1), "y1": datetime(year + 1, 1, 1)})
        except Exception as e:
            print(f"  ✗ {year}: {e}")
            continue

        # ★ 按库类型校正全 NULL 列 (原先只做在 _save_scan_split 里, 而默认是按年分片):
        #   某一年该列恰好全空, pyarrow 会写成 null 类型列, 与其它年份的真实类型不一致,
        #   消费端按目录整读就炸。
        df = _coerce_by_db_types(_postprocess(df, cfg), _dbtypes_cached(engine, table))
        if df.empty:
            continue

        rel = path_tmpl.format(year=year) + ".parquet"
        out_path = staging / rel

        out_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out_path, compression="zstd", index=False)
        total_rows += len(df)
        print(f"  ✓ {year}: {len(df)} rows ({_sizeof_fmt(out_path.stat().st_size)})")

    if not dry_run:
        print(f"  合计: {total_rows} rows")


def _export_snapshot(engine, key: str, cfg: dict, dry_run: bool = False):
    """导出快照数据集。"""
    table = cfg["table"]
    sql = _build_snapshot_sql(table)

    staging = STAGING_DIR / key
    staging.mkdir(parents=True, exist_ok=True)

    if dry_run:
        print(f"  [DRY-RUN] SQL:\n    {sql}\n")
        return

    df = pd.read_sql(text(sql), engine)
    df = _coerce_by_db_types(_postprocess(df, cfg), _dbtypes_cached(engine, table))
    out_path = staging / "all.parquet"
    df.to_parquet(out_path, compression="zstd", index=False)
    print(f"  ✓ all.parquet: {len(df)} rows ({_sizeof_fmt(out_path.stat().st_size)})")


# =============================================================================
# 打包 & 分片
# =============================================================================

def _package(max_mb: int = MAX_MB, incremental: bool = False,
             lookback_days: int | None = None, since: str | None = None,
             target_n: int = 0, keep_staging: bool = False,
             resume_split: bool = False, low_disk: bool = False):
    """将 staging 打包为 tar.gz，按 max_mb 分片。"""
    if not STAGING_DIR.exists():
        print("无 staging 目录，跳过打包。")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    tar_path = OUTPUT_DIR / f"gogoal_export_{ts}.tar.gz"

    # 生成 manifest
    manifest = {
        "export_time": datetime.now().isoformat(),
        "source": "GoGoal Oracle RAC (10.70.13.27-29:1521/hqdb_cs)",
        "schema": "GOGOAL2",
        "incremental": incremental,
        "lookback_days": lookback_days if incremental else None,
        "incr_meta": dict(_INCR_META) if incremental else {},
        "datasets": {},
        "files": [],
        "total_rows": 0,
        "total_size": 0,
    }

    with tarfile.open(tar_path, "w:gz") as tar:
        for parquet_file in sorted(STAGING_DIR.rglob("*.parquet")):
            arcname = f"gogoal/{parquet_file.relative_to(STAGING_DIR)}"
            tar.add(parquet_file, arcname=arcname)
            rel_key = str(parquet_file.relative_to(STAGING_DIR))
            size = parquet_file.stat().st_size
            rows = len(pd.read_parquet(parquet_file, columns=[]))
            md5 = _md5(parquet_file)
            manifest["datasets"][rel_key] = {
                "size": size,
                "md5": md5,
                "rows": rows,
            }
            manifest["files"].append({"path": rel_key, "size": size, "rows": rows, "md5": md5})
            manifest["total_rows"] += rows
            manifest["total_size"] += size

        # 写入 manifest
        manifest_path = STAGING_DIR / "manifest.json"
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        tar.add(manifest_path, arcname="gogoal/manifest.json")

    tar_size = tar_path.stat().st_size
    print(f"\n📦 打包完成: {tar_path.name} ({_sizeof_fmt(tar_size)})")

    # 分片
    max_bytes = max_mb * 1024 * 1024
    if tar_size > max_bytes:
        print(f"   文件超过 {max_mb}MB，自动分片...")
        if _split_file(tar_path, max_bytes, resume=_resume_split,
                       low_disk=_low_disk) and not _low_disk:
            tar_path.unlink(missing_ok=True)
    else:
        print(f"   无需分片 (< {max_mb}MB)")

    # 清理 staging —— 只在**确实全部导完且打包分片成功**时才删。
    # 2026-09-14 实测事故: 用户 staging 已全部导完、tar.gz 也打好了, 切分时磁盘满
    # 导致进程终止; 但本行是无条件执行的, staging 连同完成标记一起被删,
    # --resume 重启后无从判断哪些导完了, 于是把 100 多个数据集全部重拉一遍。
    # 判据用"完成标记数 == 本轮目标数", 不是"没抛异常" —— 磁盘满那次也没抛到这里。
    _target_n = target_n
    _resume_split, _low_disk = resume_split, low_disk
    _keep_staging = keep_staging or incremental
    _done_n = len(list(STAGING_DIR.glob(f"*/{SCAN_DONE}"))) if STAGING_DIR.exists() else 0
    if _keep_staging or _done_n < _target_n:
        print(f"\n[保留] {STAGING_DIR} 未清理 "
              f"(完成 {_done_n}/{_target_n}) —— 用 --resume 续跑, 已完成的会跳过")
    else:
        shutil.rmtree(STAGING_DIR, ignore_errors=True)
    print(f"\n✅ 产出目录: {OUTPUT_DIR}")


def _split_file(path: Path, chunk_size: int, *, resume: bool = False,
                low_disk: bool = False) -> int:
    """把 tar.gz 切成 .partNN.bin。返回分片数。

    resume: 已存在且大小正确的分片跳过 —— 切到一半磁盘满时不必从头再来。
    low_disk: **倒序切分**, 每写一片就把源文件尾部截掉。
        正序切分过程中 tar.gz 与全部分片同时存在, 峰值要 2 倍空间;
        倒序则峰值只多一片。代价是源文件被逐步销毁, 所以只在磁盘确实不够时开。
        (2026-09-14: 用户就是切分时磁盘满导致整个进程终止的。)
    """
    stem = path.stem
    total = path.stat().st_size
    n_parts = (total + chunk_size - 1) // chunk_size

    if low_disk:
        print(f"   [省磁盘] 倒序切分, 每片写完即截断源文件 (峰值只多 1 片)")
        for i in range(n_parts, 0, -1):
            part_path = path.parent / f"{stem}.part{i:02d}.bin"
            offset = (i - 1) * chunk_size
            size = min(chunk_size, total - offset)
            if resume and part_path.exists() and part_path.stat().st_size == size:
                print(f"   [跳过] {part_path.name} 已存在 ({size/1024/1024:.1f} MB)")
            else:
                with open(path, "rb") as f:
                    f.seek(offset)
                    part_path.write_bytes(f.read(size))
                print(f"   {part_path.name}: {size/1024/1024:.1f} MB")
            with open(path, "r+b") as f:      # 截掉刚写出去的尾部, 立刻还空间
                f.truncate(offset)
        path.unlink(missing_ok=True)
        print(f"   → {n_parts} 个分片, 源 tar.gz 已随切分释放")
        return n_parts

    for i in range(1, n_parts + 1):
        part_path = path.parent / f"{stem}.part{i:02d}.bin"
        offset = (i - 1) * chunk_size
        size = min(chunk_size, total - offset)
        if resume and part_path.exists() and part_path.stat().st_size == size:
            print(f"   [跳过] {part_path.name} 已存在 ({size/1024/1024:.1f} MB)")
            continue
        with open(path, "rb") as f:
            f.seek(offset)
            part_path.write_bytes(f.read(size))
        print(f"   {part_path.name}: {size/1024/1024:.1f} MB")
    print(f"   → {n_parts} 个分片 (.part01.bin ~ .part{n_parts:02d}.bin)")
    return n_parts


def _find_existing_tar() -> Path | None:
    """找 OUTPUT_DIR 里已打好且完整的 tar.gz —— --resume 据此跳过导出和打包。

    完整性用 tarfile 实际读一遍目录判定: 打包中断留下的半截 tar.gz 会在这里报错,
    不会被当成成品切分出去 (那种分片装到本地才发现坏, 代价大得多)。
    """
    if not OUTPUT_DIR.exists():
        return None
    cands = sorted(OUTPUT_DIR.glob("gogoal_export_*.tar.gz"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for c in cands:
        try:
            with tarfile.open(c, "r:gz") as tf:
                tf.next()          # 能读出第一个成员就算结构完好
            return c
        except Exception as e:  # noqa: BLE001
            print(f"   [忽略] {c.name} 不完整 ({type(e).__name__}), 不能当成品切分")
    return None


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="朝阳永续 GoGoal 一键导出")
    parser.add_argument("--list", action="store_true", help="列出所有可导出数据集")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集")
    parser.add_argument("--year-end", type=int, default=None, help="结束年份")
    parser.add_argument("-i", "--incremental", nargs="?", const=10, type=int, metavar="N",
                        help="增量模式: 只导最近 N 个**交易日**内变动过的行 (默认 10)。"
                             "条件落在 UPDATETIME 而不是业务日期列 —— 所以今天新入库的"
                             "旧日期研报/预测也会带出来。产出 <数据集>/incr.parquet, "
                             "本地 gogoal_merge_incr.py 按主键去重合并。")
    parser.add_argument("--since", metavar="YYYY-MM-DD",
                        help="直接指定增量窗口起点 (含), 跳过交易日历回推; 与 -i 二选一")
    parser.add_argument("--split-only", action="store_true",
                        help="跳过导出和打包, 直接切分 %s 里已有的 tar.gz。"
                             "用于打包成功但切分中断 (如磁盘满) 的续跑。" % OUTPUT_DIR)
    parser.add_argument("--low-disk", action="store_true",
                        help="倒序切分, 每片写完就截断源 tar.gz —— 峰值只多一片而不是 2 倍。"
                             "磁盘不够时用; 源文件会被逐步销毁, 所以切完才有完整分片。")
    parser.add_argument("--dry-run", action="store_true", help="仅打印SQL不执行")
    parser.add_argument("--scan", action="store_true",
                       help="一次全表扫描内部按年分流。**默认关闭** —— DBA 对全表扫描告警 (2026-09-10)。仅在 probe_index.py 确认该表日期列无索引 (按年分片同样是全表扫描, 且要扫 N 次) 时才值得开。")
    parser.add_argument("--workers", type=int, default=2,
                        help="并发连接数 (默认 2)。GoGoal 是共享库, 调高前确认不挤占他人")
    parser.add_argument("--arraysize", type=int, default=50000,
                        help="每次网络往返取回行数 (oracledb 原生默认才 100)")
    parser.add_argument("--resume", action="store_true", help="跳过已完成的数据集")
    parser.add_argument("--conn-str", help="连接串 (最高优先级)")
    parser.add_argument("--config", help=f"凭据配置文件 (默认找 {CONFIG_FILE_NAME})")
    parser.add_argument("--max-mb", type=int, default=MAX_MB, help="分片上限MB")
    parser.add_argument("--no-package", action="store_true", help="不打包(仅导出到staging)")
    args = parser.parse_args()

    max_mb = args.max_mb

    # ★ 必须放在所有 staging 操作之前: --split-only 只碰 package 目录,
    #   绝不能走到下面那句 rmtree(STAGING_DIR) —— 曾因放在流程末尾,
    #   一条 --split-only 把跑了几十小时的完整 staging 删了并重新导出。
    if args.split_only:
        tar = _find_existing_tar()
        if tar is None:
            print(f"[切分] {OUTPUT_DIR} 里没有完整的 tar.gz —— 无从切起。"
                  f"\n       先正常跑一轮 (staging 在的话 --resume 会跳过已导完的数据集)")
            return 1
        size = tar.stat().st_size
        print(f"[切分] 复用已有 {tar.name} ({size/1024/1024:.1f} MB), "
              f"跳过导出与打包")
        n = _split_file(tar, max_mb * 1024 * 1024, resume=True, low_disk=args.low_disk)
        if n and not args.low_disk:
            tar.unlink(missing_ok=True)
        print(f"\n✅ 产出目录: {OUTPUT_DIR} ({n} 个分片)")
        return 0

    if args.list:
        print(f"\n可导出数据集 ({len(DATASETS)} 个):\n")
        print(f"  {'Key':<25s} {'类型':<10s} {'表名':<30s} {'说明'}")
        print(f"  {'─'*25} {'─'*10} {'─'*30} {'─'*30}")
        for key, cfg in DATASETS.items():
            print(f"  {key:<25s} {cfg['type']:<10s} {cfg['table']:<30s} {cfg['desc']}")
        return

    # 确定要导出的数据集
    keys = args.only if args.only else list(DATASETS.keys())
    # 本实例无此表的数据集: 全量跑时跳过 (省一轮白跑), --only 点名时仍尝试 (复查权限是否已开通)
    if not args.only:
        _skip = [k for k in keys if k in UNAVAILABLE_TABLES]
        if _skip:
            keys = [k for k in keys if k not in UNAVAILABLE_TABLES]
            print(f"[跳过 {len(_skip)} 个: 本实例无此表 "
                  f"(非朝阳永续没有, 是本实例未部署/未授权)]")
            for _k in _skip:
                print(f"    {_k:34s} ← {UNAVAILABLE_TABLES[_k]}")
            print("    要复查权限是否已开通, 用 --only 显式点名即可强制尝试")
    invalid = [k for k in keys if k not in DATASETS]
    if invalid:
        print(f"错误: 未知数据集 {invalid}")
        print(f"可用: {list(DATASETS.keys())}")
        sys.exit(1)

    # 清理旧 staging —— --resume 时必须保留, 否则完成标记连同已导数据一起被删,
    # "续跑"变成"从头再来"且毫无提示。
    if STAGING_DIR.exists() and not args.resume:
        shutil.rmtree(STAGING_DIR)

    year_end = args.year_end or YEAR_END

    print(f"\n{'='*60}")
    print(f"  GoGoal Export — {len(keys)} 数据集")
    print(f"  年份: 起点由库实测 (无 year_start 配置) ~ {year_end}")
    if args.incremental is not None or args.since:
        print(f"  模式: 增量 ("
              + (f"起点 {args.since}" if args.since
                 else f"最近 {args.incremental} 个交易日") + ")")
    if args.dry_run:
        print(f"  模式: DRY-RUN (仅打印SQL)")
    print(f"{'='*60}\n")

    _install_sigint()
    _T0 = time.time()
    engine = None
    if not args.dry_run:
        print("连接 GoGoal Oracle RAC...")
        try:
            engine = _get_engine(args.conn_str, args.config,
                                 args.workers, args.arraysize)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM DUAL"))
            print("  ✓ 连接成功\n")
        except Exception as e:
            print(f"  ✗ 连接失败: {e}")
            sys.exit(1)

    incr_days = args.incremental
    if args.since and incr_days is None:
        incr_days = 0                        # --since 单用也算增量模式
    since_dt = None
    if incr_days is not None:
        since_dt = (resolve_since(engine, incr_days, args.since) if not args.dry_run
                    else datetime.now() - timedelta(days=incr_days * 2))

    # 增量模式保持逐个串行 (窗口很短, 本来就快, 且要写 _INCR_META)
    if incr_days is not None or args.dry_run or not args.scan:
        # ★ 这条是**默认**路径 (按年分片)。2026-09-14 之前它完全没有 resume 判断 ——
        #   --resume 只在下面的 scan 分支生效, 于是默认跑法下续跑会把所有数据重拉一遍。
        #   用户实测: staging 已导完并打包, 切分时磁盘满中断, --resume 重启后从头重拉。
        if args.resume and incr_days is None and not args.dry_run:
            _done = [k for k in keys if (STAGING_DIR / k / SCAN_DONE).exists()]
            if _done:
                keys = [k for k in keys if k not in set(_done)]
                print(f"[续跑] 跳过已完成的 {len(_done)} 个数据集, 待导 {len(keys)} 个")
            if not keys:
                print("[续跑] 所有数据集都已导完 —— 直接进入打包分片")
        for key in keys:
            cfg = DATASETS[key]
            print(f"─── {key} ({cfg['desc']}) ───")
            # 增量模式不探起点 —— 那是一次全表 MIN() 扫描, 而增量根本不按年切
            if cfg["type"] == "by_year" and not args.dry_run and incr_days is None:
                _ys = _probe_min_year(engine, cfg["table"], cfg["date_col"])
                if _ys is None:
                    # 记进 _FAILURES —— 只 print 的话, 屏幕被后续日志冲走后
                    # manifest 里少了这个数据集不会有任何人发现
                    print("  ✗ 跳过: 无法从库中探测数据起点 (表不存在/无权限)。"
                          "不猜起点以免静默截断")
                    capture_failure(
                        engine, f"{key}[probe]",
                        f"SELECT MIN({cfg['date_col']}) FROM {cfg['table']}",
                        RuntimeError("探测数据起点失败 —— 本数据集整个未导出"),
                        STAGING_DIR)
                    continue
                ds_years = list(range(_ys, year_end + 1))
            else:
                ds_years = list(range(1990, year_end + 1))
            try:
                if cfg["type"] == "by_year":
                    _export_by_year(engine, key, cfg, ds_years, dry_run=args.dry_run,
                                    since=since_dt, trading_days=incr_days)
                else:
                    _export_snapshot(engine, key, cfg, dry_run=args.dry_run)
                # 完成标记 —— --resume 只认它。增量/dry-run 不写: 前者只取最近 N 天
                # 不代表整表导完, 后者根本没落数据。
                if not args.dry_run and incr_days is None:
                    _d = STAGING_DIR / key
                    _d.mkdir(parents=True, exist_ok=True)
                    (_d / SCAN_DONE).write_text(json.dumps(
                        {"dataset": key, "table": cfg.get("table"),
                         "mode": "by_year" if cfg["type"] == "by_year" else "snapshot",
                         "finished_at": datetime.now().isoformat(timespec="seconds")},
                        ensure_ascii=False), encoding="utf-8")
            except Exception as e:  # noqa: BLE001
                print(f"  ✗ 导出失败: {e}")
                traceback.print_exc()
            print()
    else:
        # 全量: 一表一任务并发 (by_year 走一次扫描分流, snapshot 整表一片)
        todo = [k for k in keys
                if not (args.resume and (STAGING_DIR / k / SCAN_DONE).exists())]
        if len(keys) - len(todo):
            print(f"[续跑] 跳过已完成的 {len(keys) - len(todo)} 个数据集")
        print(f"[导出] {len(todo)} 个数据集 "
              f"(并发 {args.workers} / arraysize {args.arraysize:,})\n")

        def _one(key):
            if _STOP.is_set():
                return None
            cfg = DATASETS[key]
            t0 = time.time()
            try:
                if cfg["type"] == "by_year":
                    got = _save_scan_split(engine, key, cfg, STAGING_DIR)
                    _log(f"  ✓ {key} [一次扫描] {sum(got.values()):,} 行 → "
                         f"{len(got)} 片 ({time.time()-t0:.0f}s)")
                    return list(got.items())
                _export_snapshot(engine, key, cfg)
                (STAGING_DIR / key / SCAN_DONE).write_text(
                    json.dumps({"dataset": key, "mode": "snapshot"}, ensure_ascii=False),
                    encoding="utf-8")
                return []
            except KeyboardInterrupt:
                return None       # 中断不算失败: 没有完成标记, 下次自然重导
            except Exception as e:  # noqa: BLE001
                with _LOCK:
                    capture_failure(engine, key,
                                    f"SELECT * FROM {cfg.get('table', '?')}", e, STAGING_DIR)
                _log(f"  ✗ {key} 失败: {type(e).__name__}: {str(e)[:100]}")
                return None

        ex = ThreadPoolExecutor(max_workers=args.workers)
        interrupted, done = False, 0
        try:
            futs = {ex.submit(_one, k): k for k in todo}
            for f in as_completed(futs):
                done += 1
                try:
                    f.result()
                except KeyboardInterrupt:
                    pass
                except Exception as e:  # noqa: BLE001
                    _log(f"  ✗ {futs[f]} worker 异常: {type(e).__name__}: {e}")
                if done % 10 == 0 or done == len(todo):
                    el = time.time() - _T0
                    _log(f"  ── {done}/{len(todo)} 个数据集, 已用 {el/60:.1f} 分, "
                         f"预计还需 {el/done*(len(todo)-done)/60:.1f} 分")
                if _STOP.is_set():
                    interrupted = True
                    break
        except KeyboardInterrupt:
            interrupted = True
            _STOP.set()
        finally:
            # 不用 with: 那样退出时 shutdown(wait=True) 会等完所有排队任务,
            # 表现就是"Ctrl+C 按了没反应"
            ex.shutdown(wait=True, cancel_futures=True)
        write_failure_log(STAGING_DIR)
        if interrupted:
            print(f"\n[已中断] staging 保留在 {STAGING_DIR}, 下次加 --resume 接着跑。"
                  f"\n          **不打包** —— 半成品 tar.gz 装到本地会被当成完整包。")
            return 130

    if not args.dry_run and not args.no_package:
        # 目标数 = 本次点名的全部数据集 (不是本轮待导的 —— resume 时那已剔掉完成的),
        # 这样"完成标记数 == 目标数"才真正代表全导完了
        _target = args.only if args.only else list(DATASETS.keys())
        _target = [k for k in _target if k not in UNAVAILABLE_TABLES]
        _package(max_mb=max_mb, incremental=incr_days is not None,
                 lookback_days=incr_days,
                 since=since_dt.strftime("%Y-%m-%d") if since_dt else None,
                 target_n=len(_target),
                 resume_split=args.resume, low_disk=args.low_disk)


if __name__ == "__main__":
    sys.exit(main())
