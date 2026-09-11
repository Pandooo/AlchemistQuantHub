#!/usr/bin/env python3
"""探测各表的日期列索引与分区 —— 决定「按年分片」到底走索引还是全表扫描。

    python3 probe_index.py --src gild            # 用哪个源的表清单
    python3 probe_index.py --src gild --explain  # 额外对每张表跑一次执行计划

背景 (2026-09-10 DBA 反馈): 全表扫描会被告警, 要改回按年分片。但按年分片有两种,
执行计划天差地别:

    WHERE EXTRACT(YEAR FROM col) = :year        对列套函数 → 索引失效 → 全表扫描
    WHERE col >= :y0 AND col < :y1              sargable  → 有索引才走 range scan

如果日期列**没有索引**, 第二种照样是全表扫描 —— 而且要扫 N 次 (N = 年份数),
比一次扫描更糟, DBA 只会更不满。所以改之前必须先知道:

  ① 日期列上有没有索引 (ALL_IND_COLUMNS)
  ② 表是不是按日期分区的 (ALL_TAB_PARTITIONS) —— 分区表按分区取是最优解,
     连索引都不需要, Oracle 直接做 partition pruning
  ③ 表有多大 (ALL_TABLES.num_rows / blocks) —— 小表全表扫描根本不值得优化

产物 index_probe_<src>.json 搬回本机, 据此为每张表选分片策略。

自包含: 只依赖 oracledb + 标准库。凭据与各源 export 共用同一份配置。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import sys
from pathlib import Path
from urllib.parse import unquote_plus

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

try:
    import oracledb
except ImportError:
    sys.exit("需要 oracledb: pip install oracledb")

HERE = Path(__file__).resolve().parent


DEFAULT_ORACLE_PORT = 1521


def _discover_config_path(src: str, explicit: str | None):
    """定位配置文件: --config > <SRC>_EXPORT_CONFIG > 脚本同目录 > 当前目录。
    与各源 export / snapshot 完全同序, 不另起一套。"""
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get(f"{src.upper()}_EXPORT_CONFIG")
    if env:
        return Path(env).expanduser()
    name = f"{src}_export_config.json"
    for cand in (HERE / name, Path.cwd() / name):
        if cand.exists():
            return cand
    return None


def resolve_conn(cli, src: str, config_path: str | None = None) -> dict:
    """返回 oracledb.connect(**kwargs) 用的参数字典。

    支持的形态与各源 export / snapshot 完全一致 (2026-09-10 对齐):
      ① --conn-str 整串, 原样透传
      ② 配置文件 / 环境变量里的 `conn_str` —— export 存的是 SQLAlchemy URL
         (oracle+oracledb://user:pwd@dsn), 这里要拆回 oracledb 原生三件套
      ③ user / password / host / port / service_name 分字段
    """
    if cli:
        return {"dsn": cli}

    cfg: dict = {}
    path = _discover_config_path(src, config_path)
    if path is not None and path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg = data
            print(f"[配置] 读取 {path}")

    pfx = f"{src.upper()}_ORACLE_"
    for key, env in (("conn_str", "CONN_STR"), ("user", "USER"),
                     ("password", "PASSWORD"), ("host", "HOST"),
                     ("port", "PORT"), ("service_name", "SERVICE_NAME")):
        if not cfg.get(key) and os.environ.get(pfx + env):
            cfg[key] = os.environ[pfx + env]

    # 整串形态: export 存的是 SQLAlchemy URL, 拆回原生三件套 (含 %40 → @ 反转义)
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
        print(f"\n[凭据] 缺少字段: {', '.join(missing)}", file=sys.stderr)
        print(f"任选一种 (与 {src}_export.py 共用):\n"
              f"  1) --conn-str 'user/pwd@host:1521/service'\n"
              f"  2) 同目录放 {src}_export_config.json "
              f'{{"user":..,"password":..,"host":..,"port":1521,"service_name":..}}\n'
              f"     或整串 {{\"conn_str\": \"oracle+oracledb://...\"}}\n"
              f"  3) 环境变量 {pfx}USER / {pfx}PASSWORD / {pfx}HOST / {pfx}SERVICE_NAME\n"
              f"     或整串 {pfx}CONN_STR", file=sys.stderr)
        sys.exit(1)

    port = int(cfg.get("port") or DEFAULT_ORACLE_PORT)
    return {"user": str(cfg["user"]), "password": str(cfg["password"]),
            "dsn": f"{cfg['host']}:{port}/{cfg['service_name']}"}


def q(cur, sql, **kw):
    try:
        cur.execute(sql, **kw)
        return cur.fetchall()
    except Exception as e:  # noqa: BLE001
        return [("ERR", f"{type(e).__name__}: {str(e)[:120]}")]


def probe(cur, table: str, date_col: str | None) -> dict:
    owner, _, bare = table.rpartition(".")
    rec: dict = {"table": table, "date_col": date_col}

    # ① 规模: num_rows/blocks 来自统计信息, 可能过期, 仅供判断量级
    rows = q(cur, """
        SELECT num_rows, blocks, partitioned, last_analyzed FROM ALL_TABLES
        WHERE table_name = UPPER(:t)""" + (" AND owner = UPPER(:o)" if owner else ""),
             **({"t": bare, "o": owner} if owner else {"t": bare}))
    if rows and rows[0][0] != "ERR":
        r = rows[0]
        rec.update(num_rows=r[0], blocks=r[1], partitioned=r[2],
                   last_analyzed=str(r[3]) if r[3] else None)

    # ② 索引: 列出每个索引的列顺序, 重点看日期列是不是**首列**
    #    (复合索引里日期列不在首位时, 范围条件通常用不上它)
    idx = q(cur, """
        SELECT index_name, column_name, column_position FROM ALL_IND_COLUMNS
        WHERE table_name = UPPER(:t)""" + (" AND table_owner = UPPER(:o)" if owner else "") +
            " ORDER BY index_name, column_position",
            **({"t": bare, "o": owner} if owner else {"t": bare}))
    by_idx: dict[str, list] = {}
    if idx and idx[0][0] != "ERR":
        for name, col, pos in idx:
            by_idx.setdefault(name, []).append((int(pos), col))
    rec["indexes"] = {k: [c for _, c in sorted(v)] for k, v in by_idx.items()}

    dc = (date_col or "").upper()
    rec["date_col_indexed"] = bool(dc) and any(
        cols and cols[0].upper() == dc for cols in rec["indexes"].values())
    rec["date_col_in_any_index"] = bool(dc) and any(
        dc in [c.upper() for c in cols] for cols in rec["indexes"].values())

    # ③ 分区: 有日期分区的话按分区取最优, 连索引都不需要
    parts = q(cur, """
        SELECT COUNT(*) FROM ALL_TAB_PARTITIONS
        WHERE table_name = UPPER(:t)""" + (" AND table_owner = UPPER(:o)" if owner else ""),
              **({"t": bare, "o": owner} if owner else {"t": bare}))
    rec["n_partitions"] = parts[0][0] if parts and parts[0][0] != "ERR" else 0
    if rec["n_partitions"]:
        pk = q(cur, """
            SELECT column_name FROM ALL_PART_KEY_COLUMNS
            WHERE name = UPPER(:t) ORDER BY column_position""", t=bare)
        rec["partition_key"] = [r[0] for r in pk] if pk and pk[0][0] != "ERR" else []

    # ④ 建议
    if rec["n_partitions"] and dc and dc in [c.upper() for c in rec.get("partition_key", [])]:
        rec["verdict"] = "分区裁剪 — 按年范围条件即可命中分区, 不扫全表"
    elif rec["date_col_indexed"]:
        rec["verdict"] = "索引首列 — 范围条件走 INDEX RANGE SCAN"
    elif rec["date_col_in_any_index"]:
        rec["verdict"] = "日期列在复合索引非首位 — 范围条件多半用不上, 需实测执行计划"
    elif rec.get("num_rows") is None:
        # 统计信息缺失时不能当成 0 —— 那会把大表误判成"小表, 不必优化"
        rec["verdict"] = "? 统计信息缺失 (ALL_TABLES.num_rows 为空) — 规模未知, 建议 --timing 实测"
    elif rec["num_rows"] < 2_000_000:
        rec["verdict"] = "小表 — 全表扫描代价可接受, 不必分片"
    else:
        rec["verdict"] = "★ 大表且日期列无索引 — 按年分片会变成 N 次全表扫描, 比一次扫描更糟"
    return rec


def explain(cur, table: str, date_col: str, is_char: bool) -> str:
    """实测执行计划: 范围条件到底走没走索引。"""
    lo, hi = ("'20230101'", "'20240101'") if is_char else \
             ("DATE '2023-01-01'", "DATE '2024-01-01'")
    sql = f"SELECT * FROM {table} WHERE {date_col} >= {lo} AND {date_col} < {hi}"
    try:
        cur.execute(f"EXPLAIN PLAN FOR {sql}")
        cur.execute("SELECT plan_table_output FROM TABLE(DBMS_XPLAN.DISPLAY())")
        lines = [r[0] for r in cur.fetchall() if r[0]]
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "ORA-03180" in msg or "PLAN_TABLE" in msg.upper() or "ORA-00942" in msg:
            return ("EXPLAIN 不可用: 本库没有 PLAN_TABLE 或当前账号无权限 "
                    "(ORA-03180)。改用 --timing 实测耗时判断")
        return f"EXPLAIN 失败: {type(e).__name__}: {msg[:100]}"
    ops = [ln.strip() for ln in lines
           if "TABLE ACCESS" in ln or "INDEX" in ln or "PARTITION" in ln]
    return " | ".join(ops[:4]) or "(无关键算子)"


def timing(cur, table: str, date_col: str, is_char: bool, num_rows, year: int = 2023) -> dict:
    """实测走没走索引 —— 不依赖 PLAN_TABLE, 也不依赖任何吞吐阈值。

    方法: 跑两次 COUNT, 一次取有数据的年份, 一次取**必定空**的远古年份 (1900)。

      走索引   → 空年份在索引里直接定位到"没有", 几乎瞬间返回;
      全表扫描 → 不管哪个年份都要把表扫一遍, 两次耗时接近。

    所以「空年份耗时 / 有数据年份耗时」这个**比值**就是答案, 不需要知道
    "全表扫描应该多快" —— 那个阈值根本定不准: COUNT(*) 不传数据, 全表扫描
    吞吐能到千万行/秒, 跟取数时的几万行/秒差两个量级。

    只跑 COUNT 不取数据: 一次扫描的代价, 不占带宽。
    也不跑全表 COUNT 做对照 —— 那正是 DBA 不希望看到的全表扫描。
    """
    def _count(y: int) -> tuple[int, float]:
        lo, hi = ((f"'{y}0101'", f"'{y + 1}0101'") if is_char
                  else (f"DATE '{y}-01-01'", f"DATE '{y + 1}-01-01'"))
        sql = f"SELECT COUNT(*) FROM {table} WHERE {date_col} >= {lo} AND {date_col} < {hi}"
        t0 = time.time()
        cur.execute(sql)
        n = cur.fetchone()[0]
        return n, time.time() - t0

    try:
        n_year, t_year = _count(year)
        n_empty, t_empty = _count(1900)          # 必定空
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {str(e)[:100]}"}

    out = {"year": year, "rows_in_year": n_year,
           "seconds_year": round(t_year, 2), "seconds_empty_year": round(t_empty, 2),
           "rows_in_empty_year": n_empty}
    if n_empty:
        out["verdict"] = f"? 1900 年居然有 {n_empty} 行, 换个对照年份再测"
        return out
    if t_year < 0.05 and t_empty < 0.05:
        out["verdict"] = "? 两次都太快, 可能命中缓存 — 换张大表或换年份再测"
        return out
    ratio = t_empty / max(t_year, 1e-6)
    out["empty_to_year_ratio"] = round(ratio, 3)
    # 阈值按 gogoal 29 张大表的实测分布校准 (2026-09-11):
    #   走索引的实测落在 0.0~0.22, 中位数 0.172, **没有一张超过 0.25**;
    #   全表扫描的特征是 ratio ≈ 1.0 (取哪年都要扫一遍, 耗时当然一样)。
    # 0.2~0.3 之间是同一类行为的抖动 (回表多少、缓存命中), 不该单独归一档报警 ——
    # 第一版把 0.2 当分界, 把 3 张 ratio≈0.21 的表误报成"可能有问题", 徒增噪音。
    if ratio < 0.35:
        out["verdict"] = "✓ 空年份快得多 → 用上索引了, 按年分片不会扫全表"
    elif ratio < 0.7:
        out["verdict"] = "? 介于两者之间 — 索引可能只覆盖部分条件, 建议实跑一年看耗时"
    else:
        out["verdict"] = "★ 空年份一样慢 → 没用上索引, 按年分片会扫 N 遍全表"
    return out


def _connect(params: dict, client_dir: str | None = None):
    """连库 —— thin 模式不支持的老服务端自动回退 thick 模式。

    python-oracledb 默认走 thin 模式 (纯 Python, 不需要 Oracle 客户端), 但它
    **不支持较老的 Oracle 服务端**, 会报 DPY-3010。wind 库就是这种情况
    (2026-09-11 实测), 而 gogoal 库版本新, thin 模式能连 —— 所以这个坑只在
    部分源上出现, 容易漏。

    thick 模式需要 Oracle Instant Client: 各源的 export 脚本本来就在用
    (wind_export.py 直接 init_oracle_client()), 所以能跑 export 的环境
    一定也能跑 thick。
    """
    try:
        return oracledb.connect(**params)
    except Exception as e:  # noqa: BLE001
        if "DPY-3010" not in str(e):
            raise
        print("[连接] 服务端版本较老, thin 模式不支持 → 切 thick 模式 "
              "(Oracle Instant Client)", flush=True)
        try:
            if client_dir:
                oracledb.init_oracle_client(lib_dir=client_dir)
            else:
                oracledb.init_oracle_client()
        except Exception as e2:  # noqa: BLE001
            sys.exit(
                f"\n切 thick 模式失败: {type(e2).__name__}: {str(e2)[:200]}\n"
                "thick 模式需要 Oracle Instant Client。既然同环境的 "
                "<src>_export.py 能连上, 说明客户端是装了的 —— 用 "
                "--oracle-client-dir 指到那个目录, 或设环境变量 ORACLE_CLIENT_DIR。")
        return oracledb.connect(**params)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, choices=["gild", "gogoal", "wind", "mkt"])
    ap.add_argument("--tables", nargs="*", help="只探这几张表 (默认全部)")
    ap.add_argument("--explain", action="store_true",
                    help="跑 EXPLAIN PLAN 看真实算子 (需要 PLAN_TABLE, 有些库没有)")
    ap.add_argument("--timing", action="store_true",
                    help="实测取一年的耗时反推走没走索引 —— 不依赖 PLAN_TABLE, "
                         "PLAN_TABLE 不可用时用这个")
    ap.add_argument("--timing-year", type=int, default=2023)
    ap.add_argument("--timing-min-rows", type=int, default=5_000_000,
                    help="只对这么大以上的表做实测 (小表没必要)")
    ap.add_argument("--char-date", action="store_true",
                    help="日期列是 VARCHAR 'YYYYMMDD' (wind/mkt 用)")
    ap.add_argument("--conn-str", help="oracledb 原生整串, 如 user/pwd@host:1521/service")
    ap.add_argument("--config", help="凭据配置文件路径 (默认找 <src>_export_config.json)")
    ap.add_argument("--oracle-client-dir",
                    help="Oracle Instant Client 目录 (老服务端要 thick 模式时用; "
                         "留空则让 oracledb 自己找)")
    ap.add_argument("--out")
    args = ap.parse_args()

    tabs = TABLES.get(args.src, {})
    if args.tables:
        tabs = {t: tabs.get(t) for t in args.tables}
    if not tabs:
        sys.exit(f"{args.src} 没有表清单 —— 本脚本的 TABLES 需要与对应 export 同步生成")

    conn = _connect(resolve_conn(args.conn_str, args.src, args.config),
                    args.oracle_client_dir or os.environ.get("ORACLE_CLIENT_DIR"))
    cur = conn.cursor()
    out = {}
    print(f"探测 {len(tabs)} 张表 ({args.src})\n")
    for i, (t, dc) in enumerate(tabs.items(), 1):
        rec = probe(cur, t, dc)
        if args.explain and dc:
            rec["plan"] = explain(cur, t, dc, args.char_date)
        if args.timing and dc and (rec.get("num_rows") or 0) >= args.timing_min_rows:
            rec["timing"] = timing(cur, t, dc, args.char_date,
                                   rec.get("num_rows"), args.timing_year)
        out[t] = rec
        nr = rec.get("num_rows")
        print(f"  [{i}/{len(tabs)}] {t:34s} "
              f"{(f'{nr:,}' if isinstance(nr, int) else '?'):>14s} 行  {rec['verdict']}")
        if rec.get("plan"):
            print(f"        计划: {rec['plan'][:120]}")
        if rec.get("timing"):
            tm = rec["timing"]
            print(f"        实测: {tm.get('seconds_year')}s({tm.get('rows_in_year', 0):,} 行) vs "
                  f"空年 {tm.get('seconds_empty_year')}s  "
                  f"{tm.get('verdict', tm.get('error', ''))}"
                  .replace("{year_s}", str(tm.get("seconds_year"))))
    cur.close()
    conn.close()

    p = Path(args.out or (HERE / f"index_probe_{args.src}.json"))
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    bad = [t for t, r in out.items() if r["verdict"].startswith("★")]
    print(f"\n★ 大表且日期列无索引: {len(bad)} 张")
    for t in bad[:15]:
        print(f"   {t}")
    print(f"\n→ {p}  (搬回本机决定各表的分片策略)")
    return 0


# 表清单: {表名: 日期列}。由 gen_probe_tables.py 从各 export 的 DATASETS 生成。
TABLES: dict[str, dict[str, str | None]] = {
    "gild": {
        "Bond_BondIndexQuote": 'TRADINGDAY',
        "Bond_CBYieldCurve": 'ENDDATE',
        "Bond_ChinaBondIndexQuote": 'TRADINGDAY',
        "Bond_Code": None,
        "Bond_ConBDBasicInfo": None,
        "Bond_ConBDExchangeQuote": 'TRADINGDAY',
        "Bond_Deriv": 'TRADINGDAY',
        "Bond_ExchangeQuote": 'TRADINGDAY',
        "Bond_IndexBasicInfo": None,
        "CT_IndustryType": None,
        "CT_Product": None,
        "CT_SystemConst": None,
        "C_ED_IDXSystemConst": None,
        "C_ED_IndicatorMain": None,
        "C_ED_IndicatorTree": None,
        "C_ED_MacroIndicatorData": 'ENDDATE',
        "C_EX_DataStock": 'ENDDATE',
        "C_EX_Stock": 'ENDDATE',
        "C_EX_TargetPrice": 'ENDDATE',
        "C_RR_ProfitForecast": 'WRITINGDATE',
        "ED_ConsumerPriceIndex": None,
        "ED_GrossDomesticProduct": None,
        "FIN_TTMDerivative": 'ENDDATE',
        "FS_USBalanceSheet": 'ENDDATE',
        "FS_USCashFlowState": 'ENDDATE',
        "FS_USDIndiForValue": 'TRADINGDAY',
        "FS_USDerivedData": 'ENDDATE',
        "FS_USIncomeState": 'ENDDATE',
        "Fut_ContractMain": None,
        "Fut_DailyQuote": 'ENDDATE',
        "Fut_FuturesContract": None,
        "Fut_MemberRankByContract": 'ENDDATE',
        "Fut_TradingQuote": 'TRADINGDAY',
        "Fut_WRStatByOption": None,
        "HK_AdjustingFactor": None,
        "HK_BalanceSheet": 'ENDDATE',
        "HK_CashFlowStatement": 'ENDDATE',
        "HK_Dividend": None,
        "HK_ExgIndustry": None,
        "HK_FinancialIndex": 'ENDDATE',
        "HK_IncomeStatement": 'ENDDATE',
        "HK_IndexComponent": None,
        "HK_IndustryCategory": None,
        "HK_SecuMain": None,
        "HK_StockArchives": None,
        "Index_CapitalFlow": 'TRADINGDAY',
        "LC_7PercentChange": 'TRADINGDAY',
        "LC_AreaCode": None,
        "LC_BalanceSheetPSCN": 'ENDDATE',
        "LC_BlockTrading": 'TRADINGDAY',
        "LC_Buyback": None,
        "LC_BuybackAttach": None,
        "LC_DIndicesForValuation": 'TRADINGDAY',
        "LC_Dividend": None,
        "LC_ExecutivesHoldings": 'ENDDATE',
        "LC_ExgIndChange": None,
        "LC_ExgIndustry": None,
        "LC_FSDerivedData": 'ENDDATE',
        "LC_FSPerformedLetters": 'ENDDATE',
        "LC_FinancialExpense": 'ENDDATE',
        "LC_FixedAssetsDepreciation": 'ENDDATE',
        "LC_FreeFloat": None,
        "LC_IncomeStatementPSCN": 'ENDDATE',
        "LC_IndexBasicInfo": None,
        "LC_IndexComponent": 'INDATE',
        "LC_IndexComponentsWeight": 'ENDDATE',
        "LC_IndexDerivative": 'TRADINGDAY',
        "LC_IntAssetsDetail": 'ENDDATE',
        "LC_IntangibleAsset": 'INFOPUBLDATE',
        "LC_IntangibleAssetNew": 'ENDDATE',
        "LC_LeaderPosition": None,
        "LC_MainOperIncome": 'ENDDATE',
        "LC_MainSHListNew": 'ENDDATE',
        "LC_PerformanceForecast": 'ENDDATE',
        "LC_RewardStat": None,
        "LC_SHNumber": 'ENDDATE',
        "LC_STIBBalanceSheetPS": 'ENDDATE',
        "LC_STIBIncomeStatePS": 'ENDDATE',
        "LC_STIBOpTradInfo": None,
        "LC_STIBStockArchives": None,
        "LC_ShareStru": None,
        "LC_SpecialTrade": None,
        "LC_StockArchives": None,
        "LC_StockHoldingSt": 'ENDDATE',
        "LC_SuppCustDetail": None,
        "LC_SuspendResumption": None,
        "MF_AdjustingFactor": None,
        "MF_AssetAllocation": 'REPORTDATE',
        "MF_BondPortifolioDetail": 'REPORTDATE',
        "MF_Dividend": None,
        "MF_FundArchives": None,
        "MF_FundFuturesDetail": 'REPORTDATE',
        "MF_FundManagerNew": None,
        "MF_InvestAdvisorOutline": None,
        "MF_KeyStockPortfolio": 'REPORTDATE',
        "MF_NetValue": 'ENDDATE',
        "MF_SharesChange": 'ENDDATE',
        "MF_StockPortfolioDetail": 'REPORTDATE',
        "MF_TrusteeOutline": None,
        "MT_TradingStat": 'TRADINGDAY',
        "Opt_DailyGreeks": 'TRADINGDATE',
        "Opt_DailyQuote": 'TRADINGDATE',
        "Opt_OptionContract": None,
        "PIT_BalanceSheet": 'ENDDATE',
        "PIT_CashFlowState": 'ENDDATE',
        "PIT_CashFlowStateTTM": 'ENDDATE',
        "PIT_IncomeState": 'ENDDATE',
        "PIT_IncomeStateTTM": 'ENDDATE',
        "PIT_QCashFlowState": 'ENDDATE',
        "PIT_QIncomeState": 'ENDDATE',
        "QT_DailyQuote": 'TRADINGDAY',
        "QT_HKDailyQuote": 'TRADINGDAY',
        "QT_HKDailyQuoteIndex": 'TRADINGDAY',
        "QT_IndexQuote": 'TRADINGDAY',
        "QT_OSIndexQuote": 'TRADINGDAY',
        "QT_PriceLimit": 'TRADINGDAY',
        "QT_StockAdjustFactor": None,
        "SecuMain": None,
        "US_AdjustedDailyQuote": 'TRADINGDAY',
        "US_CapEvents": None,
        "US_CodeRelationship": None,
        "US_CompanyChanges": None,
        "US_DailyQuote": 'TRADINGDAY',
        "US_Dividend": None,
        "US_ExgIndustry": None,
        "US_IPOIssue": None,
        "US_ItemCode": None,
        "US_SecuChanges": None,
        "US_SecuMain": None,
        "US_SecuMarking": None,
        "US_ShareStru": 'ENDDATE',
    },
    "gogoal": {
        "T_Api_Stock_Score": 'con_date',
        "bas_comp_capstructure": 'declare_date',
        "bas_stk_hisdistribution": 'declare_date',
        "bas_stk_information": None,
        "con_forecast_idx": 'con_date',
        "con_forecast_roll_idx": 'con_date',
        "con_forecast_roll_stk": 'con_date',
        "con_forecast_stk": 'con_date',
        "con_rating_stk": 'con_date',
        "con_target_price_stk": 'con_date',
        "der_adjust_speed_cicc": 'con_date',
        "der_adjust_speed_citic": 'con_date',
        "der_adjust_speed_gics": 'con_date',
        "der_adjust_speed_idx": 'con_date',
        "der_adjust_speed_sw": 'con_date',
        "der_author_acc_eval": None,
        "der_author_honor": None,
        "der_author_rating_eval": None,
        "der_con_dev_cicc": 'con_date',
        "der_con_dev_citic": 'con_date',
        "der_con_dev_gics": 'con_date',
        "der_con_dev_idx": 'con_date',
        "der_con_dev_roll_cicc": 'con_date',
        "der_con_dev_roll_citic": 'con_date',
        "der_con_dev_roll_gics": 'con_date',
        "der_con_dev_roll_idx": 'con_date',
        "der_con_dev_roll_stk": 'con_date',
        "der_con_dev_roll_sw": 'con_date',
        "der_con_dev_stk": 'con_date',
        "der_con_dev_sw": 'con_date',
        "der_conf_cicc": 'con_date',
        "der_conf_citic": 'con_date',
        "der_conf_gics": 'con_date',
        "der_conf_idx": 'con_date',
        "der_conf_stk": 'con_date',
        "der_conf_sw": 'con_date',
        "der_const_adjust_cicc": 'con_date',
        "der_const_adjust_citic": 'con_date',
        "der_const_adjust_gics": 'con_date',
        "der_const_adjust_idx": 'con_date',
        "der_const_adjust_sw": 'con_date',
        "der_core_author": None,
        "der_crystalball_author": None,
        "der_diver_cicc": 'con_date',
        "der_diver_citic": 'con_date',
        "der_diver_gics": 'con_date',
        "der_diver_idx": 'con_date',
        "der_diver_stk": 'con_date',
        "der_diver_sw": 'con_date',
        "der_excess_stock": 'appraisal_date',
        "der_focus_cicc": 'con_date',
        "der_focus_citic": 'con_date',
        "der_focus_gics": 'con_date',
        "der_focus_idx": 'con_date',
        "der_focus_stk": 'con_date',
        "der_focus_sw": 'con_date',
        "der_forecast_adjust_num": 'con_date',
        "der_forecast_rank": 'con_date',
        "der_forecast_roll_rank": 'con_date',
        "der_new_fortune_author": None,
        "der_organ_focus_cicc": 'con_date',
        "der_organ_focus_citic": 'con_date',
        "der_organ_focus_gics": 'con_date',
        "der_organ_focus_idx": 'con_date',
        "der_organ_focus_sw": 'con_date',
        "der_organ_forecast": 'con_date',
        "der_prob_below_stock": 'declare_date',
        "der_prob_excess_stock": 'declare_date',
        "der_rating_adjust_num": 'con_date',
        "der_rating_strength_cicc": 'con_date',
        "der_rating_strength_citic": 'con_date',
        "der_rating_strength_gics": 'con_date',
        "der_rating_strength_idx": 'con_date',
        "der_rating_strength_rank": 'con_date',
        "der_rating_strength_sw": 'con_date',
        "der_report_extre": 'con_date',
        "der_report_num": 'con_date',
        "fin_main_indicators": 'declare_date',
        "fin_performance_express": 'declare_date',
        "fin_performance_forecast": 'declare_date',
        "fin_stk_risk_ann": 'trade_date',
        "fin_stk_risk_delisting": 'trade_date',
        "fin_stk_risk_dflt": 'trade_date',
        "fin_stk_risk_mgmt": 'trade_date',
        "fin_stk_risk_perf": 'trade_date',
        "qt_idx_constituents": 'into_date',
        "qt_indus_categories": None,
        "qt_indus_constituents": 'into_date',
        "qt_stk_daily": 'trade_date',
        "qt_trade_date": None,
        "rpt_author_information": None,
        "rpt_earnings_adjust": 'current_create_date',
        "rpt_forecast_stk": 'create_date',
        "rpt_gogoal_rating": None,
        "rpt_organ_information": None,
        "rpt_rating_adjust": 'current_create_date',
        "rpt_rating_compare": None,
        "rpt_report_author": None,
        "rpt_report_capital": 'create_date',
        "rpt_report_event": 'create_date',
        "rpt_report_reliability": None,
        "rpt_report_type": None,
        "rpt_target_price_adjust": 'current_create_date',
        "t_factor_emotion_stk": 'con_date',
        "t_factor_growth_stk": 'con_date',
        "t_factor_profit_stk": 'con_date',
        "t_factor_scale_stk": 'con_date',
        "t_factor_value_stk": 'con_date',
    },
    "wind": {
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
        "WIND": None,
    },
    "mkt": {
        "MKT.EDBDATA": 'trade_date',
        "MKT.EDBINFO": None,
        "MKT.T_BARRA_CNE5S_LOCALID_RSK": 'trade_date',
        "MKT.T_BARRA_CNE5_LOCALID_DRET": 'trade_date',
    },
}

if __name__ == "__main__":
    sys.exit(main())
