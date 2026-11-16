#!/usr/bin/env python3
"""在Wind Oracle 环境跑, 抓「表结构 + 行数 + 分年行数 + 数值校验和」快照。

    python3 snapshot_wind_db.py                    # 全部 (含校验和, 慢)
    python3 snapshot_wind_db.py --quick            # 跳过校验和 (少几次全表扫描)
    python3 snapshot_wind_db.py --only LC_Dividend SecuMain
    python3 snapshot_wind_db.py --resume           # 跳过已抓到的表, 断点续跑

产物: wind_db_snapshot.json  (搬回本机, 用 diff_wind.py 与 .data/raw/gild_new 对账)

自包含: 只依赖 oracledb + 标准库, 不 import 项目任何模块 —— 可以单独拷到 gild 环境跑。
连接串优先级: --conn-str > 环境变量 GILD_CONN_STR > 同目录 wind_export_config.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import re
import time
from pathlib import Path
from urllib.parse import unquote_plus

# Windows 控制台默认不是 UTF-8, 打印中文可能 UnicodeEncodeError 崩掉整轮 —— 先兜住
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

try:
    import oracledb
except ImportError:                      # noqa: BLE001
    # 不在这里 sys.exit —— 那样连 `--help` 都要装驱动才能看,
    # 而写命令行的机器 (mac) 和真正连库的机器 (Windows) 往往不是同一台。
    oracledb = None

HERE = Path(__file__).resolve().parent
OUT = HERE / "wind_db_snapshot.json"
ORACLE_CLIENT_DIR = os.environ.get("ORACLE_CLIENT_DIR", "/Volumes/panyue_ssd/oracle/instantclient_23_3")

# ── 要抓的表 + 各自的年份分片列 (由本地 gild_new 计划生成, 见文件末尾 TABLES) ──


# 凭据加载与 wind_export.py 完全一致 —— 同一个 wind_export_config.json, 同一组环境变量,
# 同样的查找顺序。区别只在最后一步: gild_export 走 SQLAlchemy (返回 oracle+oracledb:// URL),
# 本脚本走 oracledb 原生 connect(), 需要的是 user/password/dsn 三件套。
CONFIG_FILE_NAME = "wind_export_config.json"
CONFIG_PATH_ENV = "WIND_EXPORT_CONFIG"
DEFAULT_ORACLE_PORT = 1521

_CONN_HINT = f"""Wind Oracle 连接凭据未配置。与 wind_export.py 用的是同一套 (优先级从高到低):

  1) 命令行给完整连接串 (oracledb 原生格式, 注意不是 SQLAlchemy 的 oracle+oracledb://):
       python3 snapshot_wind_db.py --conn-str '<user>/<pwd>@<host>:{DEFAULT_ORACLE_PORT}/<service_name>'

  2) 配置文件 (脚本同目录或当前目录的 {CONFIG_FILE_NAME}, 或 --config <path>):
       {{
         "user": "<用户名>",
         "password": "<密码>",
         "host": "<主机 IP>",
         "port": {DEFAULT_ORACLE_PORT},
         "service_name": "<服务名>"
       }}
     ★ 直接把跑 wind_export.py 那份配置拷过来即可, 字段完全相同。

  3) 环境变量:
       WIND_ORACLE_USER / WIND_ORACLE_PASSWORD / WIND_ORACLE_HOST / WIND_ORACLE_SERVICE_NAME
       WIND_ORACLE_PORT (可选)"""


def _discover_config_path(explicit):
    """定位配置文件: --config > 环境变量 > 脚本同目录 > 当前目录 (与 gild_export 同序)。"""
    if explicit:
        return Path(explicit).expanduser()
    if os.environ.get(CONFIG_PATH_ENV):
        return Path(os.environ[CONFIG_PATH_ENV]).expanduser()
    for cand in (Path(__file__).resolve().parent / CONFIG_FILE_NAME,
                 Path.cwd() / CONFIG_FILE_NAME):
        if cand.exists():
            return cand
    return None


def resolve_conn(cli, config_path=None):
    """返回 oracledb.connect(**kwargs) 用的参数字典。"""
    if cli:
        return {"dsn": cli}          # 用户自带整串, 原样透传

    cfg = {}
    path = _discover_config_path(config_path)
    if path is not None:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg = data
            print(f"[配置] 读取 {path}")

    for key, env in (("conn_str", "WIND_ORACLE_CONN_STR"),
                     ("user", "WIND_ORACLE_USER"),
                     ("password", "WIND_ORACLE_PASSWORD"),
                     ("host", "WIND_ORACLE_HOST"),
                     ("port", "WIND_ORACLE_PORT"),
                     ("service_name", "WIND_ORACLE_SERVICE_NAME")):
        if not cfg.get(key) and os.environ.get(env):
            cfg[key] = os.environ[env]

    # 整串形态: gild_export 存的是 SQLAlchemy URL, 这里要拆回原生三件套
    if cfg.get("conn_str"):
        raw = str(cfg["conn_str"])
        m = re.match(r"(?i)^oracle\+oracledb://([^:]+):([^@]+)@(.+)$", raw)
        if m:
            return {"user": unquote_plus(m.group(1)),
                    "password": unquote_plus(m.group(2)),
                    "dsn": m.group(3)}
        return {"dsn": raw}

    missing = [k for k in ("user", "password", "host", "service_name")
               if not str(cfg.get(k) or "").strip()]
    if missing:
        print(f"\n[凭据] 缺少字段: {', '.join(missing)}\n", file=sys.stderr)
        print(_CONN_HINT, file=sys.stderr)
        sys.exit(1)

    port = int(cfg.get("port") or DEFAULT_ORACLE_PORT)
    return {"user": str(cfg["user"]), "password": str(cfg["password"]),
            "dsn": f"{cfg['host']}:{port}/{cfg['service_name']}"}


def q1(cur, sql, default=None):
    """跑一条只取单值的查询, 失败返回 default —— 一张表出问题不该中断整轮。"""
    try:
        cur.execute(sql)
        r = cur.fetchone()
        return r[0] if r else default
    except Exception as e:  # noqa: BLE001
        return f"ERR: {type(e).__name__}: {str(e)[:120]}"


def snap_table(cur, tbl, ycol, quick):
    rec = {"table": tbl}
    # ① 结构 (权威, 来自数据字典视图)
    # 表名可能带 schema 前缀 (MKT.T_XXX)。ALL_TAB_COLUMNS.table_name 只存表名,
    # owner 是单独一列 —— 整串传进去查不到, 会把表误报成"不存在", 让人以为是权限问题。
    owner, _, bare = tbl.rpartition(".")
    try:
        if owner:
            cur.execute("""
                SELECT column_name, data_type, data_length, data_precision, data_scale, nullable
                FROM ALL_TAB_COLUMNS WHERE table_name = UPPER(:t) AND owner = UPPER(:o)
                ORDER BY column_id""", t=bare, o=owner)
        else:
            cur.execute("""
                SELECT column_name, data_type, data_length, data_precision, data_scale, nullable
                FROM ALL_TAB_COLUMNS WHERE table_name = UPPER(:t) ORDER BY column_id""", t=bare)
        cols = [{"name": r[0], "type": r[1], "len": r[2], "prec": r[3],
                 "scale": r[4], "null": r[5]} for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        return {"table": tbl, "error": f"{type(e).__name__}: {str(e)[:200]}"}
    if not cols:
        return {"table": tbl, "exists": False}
    rec["exists"] = True
    rec["columns"] = cols
    rec["n_columns"] = len(cols)

    # ② 行数 + 分年行数 —— 合并成**一次**全表扫描。
    #    分年是最有价值的一项 (本地按年分片存, 能精确定位缺哪一年), 而它的
    #    GROUP BY 本身就覆盖了总行数, 没必要再单跑一次 COUNT(*) 扫第二遍。
    #    年份列为 NULL 的行不进任何年份桶, 用一次小查询单独补上。
    ok_by_year = False
    if ycol:
        rec["year_col"] = ycol
        try:
            cur.execute(f"""
                SELECT EXTRACT(YEAR FROM {ycol}), COUNT(*)
                FROM {tbl} GROUP BY EXTRACT(YEAR FROM {ycol}) ORDER BY 1""")
            by, nulls = {}, 0
            for y, c in cur.fetchall():
                if y is None:
                    nulls = int(c)
                else:
                    by[int(y)] = int(c)
            rec["rows_by_year"] = by
            # ★ 年份列为 NULL 的行: 按年导出的 SQL 是
            #   `WHERE EXTRACT(YEAR FROM col) = :year`, 这些行**永远导不出来**,
            #   本地按年分片也存不下它们 —— 是全表导出铁律的一个真实缺口。
            rec["rows_null_year"] = nulls
            rec["rows"] = sum(by.values()) + nulls
            rec["year_min"] = min(by) if by else None
            rec["year_max"] = max(by) if by else None
            ok_by_year = True
        except Exception as e:  # noqa: BLE001
            rec["rows_by_year_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    if not ok_by_year:
        rec["rows"] = q1(cur, f"SELECT COUNT(*) FROM {tbl}")

    if quick:
        return rec

    # ④ 数值校验和 —— 抓前 3 个 NUMBER 列的 SUM, 用来验证本地数值没有被静默改动
    #    (只做 SUM 不做逐行比对: 一次全表扫描, 而任何值错了 SUM 就对不上)
    nums = [c["name"] for c in cols if c["type"] == "NUMBER"][:3]
    if nums:
        expr = ", ".join(f"SUM({n})" for n in nums)
        try:
            cur.execute(f"SELECT {expr} FROM {tbl}")
            r = cur.fetchone()
            rec["checksums"] = {n: (float(v) if v is not None else None)
                                for n, v in zip(nums, r)}
        except Exception as e:  # noqa: BLE001
            rec["checksums_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    # ⑤ 主键候选的 distinct 数 (前 2 列), 用来验证本地没有丢行/重复
    rec["distinct"] = {}
    for c in [c["name"] for c in cols][:2]:
        rec["distinct"][c] = q1(cur, f"SELECT COUNT(DISTINCT {c}) FROM {tbl}")
    return rec


# ── inventory: 账号能看见的**全部**表/列/中文注释/主键/索引 ──────────────────
#    只读数据字典视图, 不扫任何业务表 —— 几秒到几分钟, 产出就是"这个实例真实
#    长什么样"。本地 references/ 只有 7 张表有全字段清单, 不足以支撑"raw 严格
#    对齐数据字典", 所以清单必须来自实例本身。
_SYS_OWNERS = (
    "SYS", "SYSTEM", "OUTLN", "DBSNMP", "APPQOSSYS", "AUDSYS", "CTXSYS",
    "DVSYS", "DBSFWUSER", "GGSYS", "ANONYMOUS", "XDB", "WMSYS", "GSMADMIN_INTERNAL",
    "OJVMSYS", "ORDDATA", "ORDSYS", "MDSYS", "OLAPSYS", "LBACSYS", "REMOTE_SCHEDULER_AGENT",
    "DIP", "ORACLE_OCM", "SYSBACKUP", "SYSDG", "SYSKM", "SYSRAC", "SI_INFORMTN_SCHEMA",
    "ORDPLUGINS", "MDDATA", "XS$NULL", "PUBLIC",
)


def _owner_clause(owners: list[str] | None, alias: str = "") -> tuple[str, dict]:
    a = f"{alias}." if alias else ""
    if owners:
        binds = {f"o{i}": o.upper() for i, o in enumerate(owners)}
        ph = ", ".join(f":{k}" for k in binds)
        return f"{a}owner IN ({ph})", binds
    ph = ", ".join(f"'{o}'" for o in _SYS_OWNERS)
    return f"{a}owner NOT IN ({ph})", {}


def _fetch_all(cur, sql, binds):
    cur.execute(sql, **binds) if binds else cur.execute(sql)
    return cur.fetchall()


def inventory(cur, owners: list[str] | None) -> dict:
    where, binds = _owner_clause(owners)
    out: dict = {}

    # ① 表清单 (num_rows 来自统计信息, 可能陈旧或为空 —— 只作量级参考, 不当事实)
    for owner, tname, nrows in _fetch_all(cur, f"""
            SELECT owner, table_name, num_rows FROM ALL_TABLES WHERE {where}
            ORDER BY owner, table_name""", binds):
        out[f"{owner}.{tname}"] = {
            "owner": owner, "table": tname,
            "num_rows_stat": int(nrows) if nrows is not None else None,
            "columns": [], "pk": [], "indexes": {},
        }
    n_tab = len(out)

    # 视图也要 —— Wind 有一部分对象是视图, ALL_TABLES 取不到, 漏了就等于"字典里没有"
    try:
        for owner, vname in _fetch_all(cur, f"""
                SELECT owner, view_name FROM ALL_VIEWS WHERE {where}
                ORDER BY owner, view_name""", binds):
            out.setdefault(f"{owner}.{vname}", {
                "owner": owner, "table": vname, "kind": "view",
                "num_rows_stat": None, "columns": [], "pk": [], "indexes": {},
            })
    except Exception as e:                    # noqa: BLE001
        print(f"  视图抓取失败 (不影响其余): {type(e).__name__}: {str(e)[:80]}")
    print(f"  表 {n_tab} 张 + 视图 {len(out) - n_tab} 个")

    # ② 列 (一次全取, 不逐表往返)
    n = 0
    for owner, tname, col, dtype, dlen, prec, scale, nullable, cid in _fetch_all(cur, f"""
            SELECT owner, table_name, column_name, data_type, data_length,
                   data_precision, data_scale, nullable, column_id
            FROM ALL_TAB_COLUMNS WHERE {where}
            ORDER BY owner, table_name, column_id""", binds):
        rec = out.get(f"{owner}.{tname}")
        if rec is None:
            continue
        rec["columns"].append({
            "seq": int(cid) if cid is not None else None, "name": col, "type": dtype,
            "len": int(dlen) if dlen is not None else None,
            "prec": int(prec) if prec is not None else None,
            "scale": int(scale) if scale is not None else None,
            "null": nullable,
        })
        n += 1
    print(f"  列 {n:,} 个")

    # ③ 中文注释 —— Wind 的表/列注释就是数据字典的中文名, 有它就不必再抄 PDF
    try:
        for owner, tname, cmt in _fetch_all(cur, f"""
                SELECT owner, table_name, comments FROM ALL_TAB_COMMENTS
                WHERE {where} AND comments IS NOT NULL""", binds):
            if (r := out.get(f"{owner}.{tname}")) is not None:
                r["comment"] = cmt
        cc = 0
        cmap: dict = {}
        for owner, tname, col, cmt in _fetch_all(cur, f"""
                SELECT owner, table_name, column_name, comments FROM ALL_COL_COMMENTS
                WHERE {where} AND comments IS NOT NULL""", binds):
            cmap.setdefault(f"{owner}.{tname}", {})[col] = cmt
            cc += 1
        for k, m in cmap.items():
            r = out.get(k)
            if r is None:
                continue
            for c in r["columns"]:
                if (t := m.get(c["name"])):
                    c["comment"] = t
        print(f"  列注释 {cc:,} 条")
    except Exception as e:                    # noqa: BLE001
        print(f"  注释抓取失败 (不影响其余): {type(e).__name__}: {str(e)[:80]}")

    # ④ 主键
    try:
        for owner, tname, col, pos in _fetch_all(cur, f"""
                SELECT c.owner, c.table_name, cc.column_name, cc.position
                FROM ALL_CONSTRAINTS c
                JOIN ALL_CONS_COLUMNS cc
                  ON c.owner = cc.owner AND c.constraint_name = cc.constraint_name
                WHERE c.constraint_type = 'P' AND {where.replace('owner', 'c.owner')}
                ORDER BY c.owner, c.table_name, cc.position""", binds):
            if (r := out.get(f"{owner}.{tname}")) is not None:
                r["pk"].append(col)
    except Exception as e:                    # noqa: BLE001
        print(f"  主键抓取失败 (不影响其余): {type(e).__name__}: {str(e)[:80]}")

    # ⑤ 索引首列 —— 选年份分片列时决定走不走 range scan, 直接影响导出耗时
    try:
        for owner, tname, iname, col, pos in _fetch_all(cur, f"""
                SELECT table_owner, table_name, index_name, column_name, column_position
                FROM ALL_IND_COLUMNS WHERE {where.replace('owner', 'table_owner')}
                ORDER BY table_owner, table_name, index_name, column_position""", binds):
            if (r := out.get(f"{owner}.{tname}")) is not None:
                r["indexes"].setdefault(iname, []).append(col)
    except Exception as e:                    # noqa: BLE001
        print(f"  索引抓取失败 (不影响其余): {type(e).__name__}: {str(e)[:80]}")

    return out


def _require_oracledb() -> None:
    if oracledb is None:
        sys.exit("需要 oracledb: pip install oracledb")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--conn-str", help="oracledb 原生连接串, 如 user/pwd@host:1521/service")
    ap.add_argument("--config", help=f"凭据配置文件路径 (默认找 {CONFIG_FILE_NAME})")
    ap.add_argument("--quick", action="store_true",
                help="跳过数值校验和与 distinct 统计 (仍会抓结构/行数/分年行数)")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--inventory", action="store_true",
                    help="只读数据字典视图, 列出账号可见的全部表/列/中文注释/主键/索引, "
                         "不扫任何业务表。产出 wind_db_inventory.json —— "
                         "raw 要「严格对齐数据字典」就以它为准")
    ap.add_argument("--owner", nargs="*",
                    help="限定 schema (如 --owner WIND); 不给则排除 Oracle 系统 schema 后全取")
    args = ap.parse_args()
    _require_oracledb()

    if os.path.isdir(ORACLE_CLIENT_DIR):
        try:
            oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)
        except Exception:  # noqa: BLE001
            pass

    if args.inventory:
        inv_out = Path(args.out) if args.out != str(OUT) else HERE / "wind_db_inventory.json"
        conn = oracledb.connect(**resolve_conn(args.conn_str, args.config))
        cur = conn.cursor()
        t0 = time.time()
        print(f"[inventory] 读数据字典视图 (不扫业务表) "
              f"owner={args.owner or '全部非系统 schema'}")
        inv = inventory(cur, args.owner)
        cur.close(); conn.close()
        inv_out.write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")
        size = inv_out.stat().st_size / 1024 / 1024
        print(f"\n[完成] {len(inv)} 张表, 耗时 {time.time()-t0:.0f}s "
              f"→ {inv_out} ({size:.1f} MB)")
        print("把这个 JSON 搬回本机 —— 它是新 wind raw 表清单与 harness 字段的唯一依据")
        return 0

    out = Path(args.out)
    done = {}
    if args.resume and out.exists():
        done = json.loads(out.read_text(encoding="utf-8"))
        print(f"[续跑] 已有 {len(done)} 张表")

    targets = {t: y for t, y in TABLES.items()
               if not args.only or t in args.only}
    todo = [t for t in targets if t not in done]
    print(f"目标 {len(targets)} 张表, 待抓 {len(todo)} 张 "
          f"({'quick' if args.quick else '含校验和'})")

    conn = oracledb.connect(**resolve_conn(args.conn_str, args.config))
    cur = conn.cursor()
    t0 = time.time()
    for i, tbl in enumerate(todo, 1):
        s = time.time()
        rec = snap_table(cur, tbl, targets[tbl], args.quick)
        done[tbl] = rec
        n = rec.get("rows")
        desc = "不存在" if not rec.get("exists") else (
            f"{n:,} 行 × {rec['n_columns']} 列" if isinstance(n, int)
            else f"{n} × {rec['n_columns']} 列")
        print(f"  [{i}/{len(todo)}] {tbl:32s} "
              f"{desc} "
              f"({time.time()-s:.1f}s)", flush=True)
        if i % 10 == 0:                       # 每 10 张落一次盘, 中断不白跑
            out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    cur.close(); conn.close()

    out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for v in done.values() if v.get("exists"))
    print(f"\n[完成] {len(done)} 张表 (存在 {ok} / 缺失 {len(done)-ok}), "
          f"耗时 {time.time()-t0:.0f}s → {out}")
    print("把这个 JSON 搬回本机, 跑 diff_wind.py 对账")
    return 0


# 要对账的Wind表 → 年份分片列 (None = 快照型, 不分年)
TABLES = {
    "AIndexDescription": None,
    "AIndexEODPrices": 'TRADE_DT',
    "AIndexMembers": None,
    "AIndexMembersWIND": None,
    "AIndexValuation": 'TRADE_DT',
    "AIndexWindIndustriesEOD": 'TRADE_DT',
    "ASHARESTOCKREPO": None,
    "ASHARETYPECODE": None,
    "AShareBalanceSheet": 'report_period',
    "AShareCapitalization": None,
    "AShareCashFlow": 'report_period',
    "AShareConsensusData": 'est_dt',
    "AShareConsensusRollingData": 'est_dt',
    "AShareDescription": None,
    "AShareDividend": None,
    "AShareEODDerivativeIndicator": 'TRADE_DT',
    "AShareEODPrices": 'TRADE_DT',
    "AShareFinancialIndicator": 'report_period',
    "AShareFinancialderivative": 'enddate',
    "AShareFreeFloat": None,
    "AShareIncome": 'report_period',
    "AShareIndustriesClass": None,
    "AShareMarginTrade": 'TRADE_DT',
    "AShareMoneyFlow": 'TRADE_DT',
    "AShareProfitExpress": 'report_period',
    "AShareProfitNotice": 's_profitnotice_period',
    "ChinaMutualFundAssetPortfolio": 'F_PRT_ENDDATE',
    "ChinaMutualFundDescription": None,
    "ChinaMutualFundNAV": 'PRICE_DATE',
    "ChinaMutualFundStockPortfolio": 'F_PRT_ENDDATE',
    "HKGSDBalanceSheet": 'REPORT_PERIOD',
    "HKGSDCashFlow": 'END_DT',
    "HKGSDIncome": 'END_DT',
    "HKShareDescription": None,
    "WIND": 'TRADE_DT',
}



if __name__ == "__main__":
    sys.exit(main())
