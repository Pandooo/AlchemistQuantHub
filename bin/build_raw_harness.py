#!/usr/bin/env python3
"""为按**供应商原表**存放的 raw 生成 harness 文档 —— 字典融合进数据目录。

    .venv/bin/python3 bin/build_raw_harness.py --source gild
    .venv/bin/python3 bin/build_raw_harness.py --source wind --dry-run

一份脚本服务多个原表镜像源 (gild / wind): 扫描逻辑、matrix_schema 推断、4 节
模板、wiki-link 规则全部共用, 各源只差「字典长什么样 + 列名叫什么 + 怎么分业务域」
这三件事, 收在下面的 SOURCES 里。

产出 (对齐 CLAUDE.md 的 raw 层规范与 Obsidian wiki-link 硬约束):

    <root>/README.md                 数据源总览 + 全表索引 (按业务域分组)
    <root>/FIELD_INDEX.md            全字段索引 —— "某源有没有 X 字段" 必须 grep 这里
    <root>/<Table>/README.md         每表一份: matrix_schema 头 + 4 节 + 字段全表

为什么要把字典写进数据目录, 而不是只留在 skill 里:
  消费端 (matrix 构建 / 因子取数) 看到的是 `.data/raw/gild/LC_Dividend/`, 不会
  去翻 agent/skills 下的字典 JSON。字段中文名、口径、主键这些信息不在数据旁边,
  就等于不存在 —— 历史上就因为只读单表 README 外推而误判过"某源没有 X 字段"。

matrix_schema 头是硬要求 (CLAUDE.md 双 index 架构): 声明哪列是 ann_date (可见日)、
哪列是 biz_date (业务日)、哪列是 symbol。消费端 MatrixAdapter 按它做 PIT 切片。
推断不出来的表会在 README 里显式标注待人工确认, 不静默留空。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from collections import defaultdict

import pyarrow.parquet as pq

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

#: 判"这列像不像日期/代码"用的宽松特征 —— 只用于给人工确认列候选, 不参与自动判定
_DATEISH = ("DATE", "DAY", "TIME", "PERIOD", "MONTH", "YEAR", "_DT", "DT_")
_CODEISH = ("CODE", "ID", "SYMBOL", "MARKET")

def _load_dict_gild() -> dict:
    """聚源字典: 一表一个 JSON, meta + columns 两段。"""
    d_dir = ROOT / "agent/skills/data/gild_db/references/_raw/dict/tables"
    out = {}
    for f in d_dir.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        meta = d.get("meta") or {}
        name = meta.get("tableName")
        if not name:
            continue
        out[name.upper()] = {
            "table_id": meta.get("id"),
            "cn": meta.get("tableChiName") or "",
            "desc": (meta.get("description") or "").strip(),
            "update": meta.get("tableUpdateTime") or "",
            "cols": [
                {"name": c.get("columnName"), "cn": c.get("columnChiName") or "",
                 "type": c.get("columnType") or "", "rate": c.get("valueRate")}
                for c in (d.get("columns") or []) if c.get("columnName")
            ],
        }
    return out


def _load_dict_wind() -> dict:
    """万得字典: browse_winddict.py extract-all 从 PDF/MD 提出来的一表一 JSON。

    与聚源的差别: 没有 table_id / 中文表名单列, 表的中文说明散在 overview 字典里
    (所属模块 / 数据披露频率 / 历史长度), 字段用 chinese_name + field_name。
    """
    d_dir = ROOT / "agent/skills/data/wind/references/_raw"
    out = {}
    for f in d_dir.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        name = d.get("table_name")
        if not name:
            continue
        ov = d.get("overview") or {}
        def _ov(*keys):
            for k in keys:
                for ok, ov_v in ov.items():
                    if k in ok:
                        return str(ov_v).strip()
            return ""
        desc_bits = [f"{k.rstrip('：')}: {v}" for k, v in ov.items() if v]
        out[name.upper()] = {
            "table_id": None,
            "cn": d.get("title") or _ov("所属模块"),
            "desc": (" · ".join(desc_bits)).strip(),
            "update": _ov("数据披露频率", "更新频率"),
            "pk": d.get("primary_key") or [],
            "cols": [
                {"name": c.get("field_name"), "cn": c.get("chinese_name") or "",
                 "type": (c.get("type") or "").strip(), "rate": c.get("fill_rate"),
                 "desc": (c.get("description") or "").strip()}
                for c in (d.get("fields") or []) if c.get("field_name")
            ],
        }
    return out


#: 各源只差三件事: 字典长什么样 / 角色列叫什么 / 怎么分业务域。其余全共用。
#:
#: ★ 角色列顺序就是判定优先级, 排错了消费端 PIT 切片会静默取错数据, 所以
#:   wind 这组是从**落地的 90 张表实际列名**统计出来的 (2026-09-18), 不是照搬聚源。
SOURCES: dict[str, dict] = {
    "gild": {
        "root": ".data/raw/gild",
        "title": "gild (聚源 JYDB) — 原表镜像",
        "db": "聚源 JYDB",
        "table_label": "聚源表",
        "dict_label": "聚源数据字典",
        "export_script": "`gild_export.py` (按原表整表导出, 无 JOIN 无裁剪)",
        "join_hint": "需要证券代码 / 枚举中文名时, 在查询层 JOIN `SecuMain` / `CT_SystemConst`",
        "legacy": "旧数据归档在 NAS `market/gild_legacy/`。",
        "load_dict": _load_dict_gild,
        "ann": ("INFOPUBLDATE", "INFOPUBDATE", "PUBLDATE", "PUBDATE", "ANNDATE",
                "TRADINGDAY", "TRADINGDATE", "TRADEDATE", "CALDATE",
                "ACTPUBLTIME", "DECLAREDATE", "LISTEDDATE", "INDATE",
                # 事件表: 事件日即可见日
                "EXDIVIDATE", "EXCUTEDATE", "ESTABLISHMENTDATE", "LASTTRADINGDATE",
                "DELIVERYDATE", "BEGINDATE"),
        "biz": ("ENDDATE", "REPORTPERIOD", "REPORTDATE", "FISCALYEAR", "FORECASTYEAR",
                "TRADINGDAY", "TRADINGDATE", "TRADEDATE", "CALDATE",
                "EFFECTIVEDATE", "STATDATE", "STATISPERIOD", "INDATE",
                "EXDIVIDATE", "BEGINDATE", "DELIVERYDATE"),
        "symbol": ("SECUCODE", "INNERCODE", "COMPANYCODE", "SECUMARKET",
                   "CONTRACTINNERCODE", "CONTRACTCODE", "INDEXCODE", "STOCKCODE",
                   # 非证券主体轴: 宏观指标 / 收益率曲线 / 期货品种 / 基金管理人
                   "INDICATORCODE", "CURVECODE", "OPTIONCODE",
                   "INVESTADVISORCODE", "TRUSTEECODE", "AREAINNERCODE", "ITEMCODE"),
        "internal": (),
        # 与 wind 那三张同类: 供应商自算的财务衍生, 表里没有公告日
        "problem_tables": {
            "FS_USDerivedData": (
                "聚源自算的美股财务衍生指标 (无公告日列, 只有会计期 begindate/enddate)",
                "FS_USIncomeState 按 (innercode, enddate) 取 infopubldate —— "
                "实测 50,766,939/50,813,329 = 99.9%"),
        },
        # 纯码表 / 静态分类标准: 没有时间轴也没有主体轴 —— 走 INDEX, 不是推断失败
        "overrides": {
            "CT_SystemConst": ("INDEX", "系统常量表: 枚举码 ↔ 中文名, 无日期无主体"),
            "CT_IndustryType": ("INDEX", "行业类别码表"),
            "CT_Product": ("INDEX", "产品码表"),
            "C_ED_IDXSystemConst": ("INDEX", "宏观指标系统常量表"),
            "C_ED_IndicatorTree": ("INDEX", "宏观指标树: 节点 ↔ 父节点, 是层级结构不是数据"),
            "LC_AreaCode": ("INDEX", "国家城市代码表"),
            "US_ItemCode": ("INDEX", "美股科目码表"),
            "Fut_FuturesContract": ("INDEX", "期货品种表: 662 行品种字典, 不是合约行情"),
            "HK_IndustryCategory": ("INDEX", "港股行业分类标准表"),
        },
        # 区间型 member 表 (见 matrix_schema_spec.md 2b)
        "member_intervals": {
            "LC_IndexComponent": (
                "indexinnercode", "secuinnercode", "indate", "outdate",
                None, ("a_primary_per_matrix",),
                "A股指数历史成分: 一个指数一个 matrix, 成分股进列轴。"
                "★ 上一版把它判成 OTV 且 symbol 选了 secumarket (成份股市场代码) —— "
                "那是 83/90 这种市场码, 根本不是证券轴"),
            "HK_IndexComponent": (
                "indexinnercode", "secuinnercode", "indate", "outdate",
                None, ("a_primary_per_matrix",),
                "港股指数历史成分: 一个指数一个 matrix, 成分股进列轴"),
        },
        "domains": [
            ("LC_", "上市公司基本面"), ("PIT_", "财报 PIT 快照"), ("FIN_", "财务衍生"),
            ("QT_", "行情"), ("Bond_", "债券"), ("MF_", "基金"), ("Fut_", "期货"),
            ("Opt_", "期权"), ("HK_", "港股"), ("FS_US", "美股财务"), ("US_", "美股"),
            ("C_EX", "一致预期"), ("C_ED", "宏观"), ("ED_", "宏观"), ("CT_", "常量/字典"),
            ("SecuMain", "证券主表"), ("DZ_", "大宗/其他"),
        ],
    },
    "wind": {
        "root": ".data/raw/wind",
        "title": "wind (万得落地库) — 原表镜像",
        "db": "万得 Wind 落地库",
        "table_label": "万得表",
        "dict_label": "万得数据字典",
        "export_script": "`wind_export.py` (按原表整表导出, 无 JOIN 无裁剪)",
        "join_hint": "证券代码已是可读的 WindCode (`600519.SH`), **无需 JOIN 主表** —— "
                     "这是与聚源最大的不同",
        "legacy": "上一代按需求组织的 raw 归档在 NAS `market/wind_legacy/` "
                  "(本地已于 2026-09-17 删除)。",
        "load_dict": _load_dict_wind,
        # ANN_DT 25 张 / TRADE_DT 16 / ENTRY_DT 11 / ACTUAL_ANN_DT 4 (实测)
        "ann": ("ACTUAL_ANN_DT", "ANN_DT", "ANN_DATE", "F_ANN_DATE", "EST_DT",
                "S_PROFITNOTICE_DATE", "STR_ANNDATE",
                "TRADE_DT", "TRADE_DATE", "TRADE_DAYS",
                # 事件表: 事件发生日即可见日 (除权日/停牌日/龙虎榜起始日/板块纳入日)
                "EX_DATE", "S_DQ_SUSPENDDATE", "S_STRANGE_BGDATE",
                "S_INFO_SECTORENTRYDT", "S_INFO_FTDATE",
                "ENTRY_DT", "CHANGE_DT", "S_INFO_LISTDATE", "F_INFO_SETUPDATE"),
        # REPORT_PERIOD 15 / END_DT 3 / F_PRT_ENDDATE (基金持仓报告期)
        "biz": ("REPORT_PERIOD", "EST_REPORT_DT", "S_PROFITNOTICE_PERIOD",
                "END_DT", "ENDDATE", "F_PRT_ENDDATE", "STR_DATE",
                "TRADE_DT", "TRADE_DATE", "TRADE_DAYS",
                "EX_DATE", "S_DQ_SUSPENDDATE", "S_STRANGE_BGDATE",
                "S_INFO_SECTORENTRYDT", "S_INFO_FTDATE", "ENTRY_DT"),
        # ★ 刻意**不**把 S_CON_INDATE / S_CON_WINDCODE 往前排: 指数成分这类 OOTV 表
        #   的"代码轴"到底是指数还是成分股, 取决于消费端要什么, 猜错就是静默取错数据。
        #   宁可留在「待人工确认」里。
        # S_INFO_WINDCODE 69 / S_INFO_COMPCODE 14 / F_INFO_WINDCODE 11 / WIND_CODE 9
        "symbol": ("S_INFO_WINDCODE", "F_INFO_WINDCODE", "WIND_CODE",
                   "F_INFO_FEEDER_WINDCODE", "S_INFO_SCCODE", "S_CON_WINDCODE",
                   "S_INFO_INDEXWINDCODE", "S_INFO_COMPCODE", "S_INFO_CODE"),
        # 落地库的内部列: 90/90 张表都有, 但不是业务字段, 不能被选成角色列
        "internal": ("OBJECT_ID", "OPDATE", "OPMODE", "SEC_ID", "CRNCY_CODE"),
        # 本来就不是「时序 × 证券」两轴的表 —— 不是推断失败, 是它真没有那两根轴。
        # form: INDEX 是既有先例 (ricequant/cn_trading_calendar), 校验器对 INDEX
        # 不要求角色列。挂在「待人工确认」里只会让真正要确认的表淹没在噪音里。
        # member / 区间型表: 一行一段区间, ann/biz/symbol 那套表达不了 (见
        # matrix_schema_spec.md 2b)。**逐张写死而不是自动识别** —— 自动识别会把
        # AShareSEO / AShareRightIssue 这类"缴款起止日"也当成成分区间, 而这两类
        # 的下游结构完全不同, 猜错就是静默取错数据。
        # 值 = (主代码, 成分代码, 区间起, 区间止, 权重列, 下游结构, 说明)
        "member_intervals": {
            "AIndexMembers": (
                "s_info_windcode", "s_con_windcode", "s_con_indate", "s_con_outdate",
                None, ("a_primary_per_matrix",),
                "宽基指数历史成分: 一个指数一个 matrix, 成分股进列轴 —— 回测域限定的标准用法"),
            "AIndexMembersWIND": (
                "f_info_windcode", "s_con_windcode", "s_con_indate", "s_con_outdate",
                None, ("a_primary_per_matrix",),
                "万得指数历史成分: 同上"),
        },
        # 表自己没有公告日列 —— 拿报告期当可见日会引入未来函数 (2024Q1 的数据实际
        # 4 月底才披露)。标 PENDING 而不是硬填一个会被误用的 ann_date, 同时把**实测
        # 过的**接法写进头里, 转 matrix 的人不用再查一遍。
        # 值 = (能不能接上, 接法说明)
        # ★ 问题表 (用户 2026-09-18 裁定): 万得**自算**的财务衍生指标, 建表时
        #   本来就不是给量化用的 —— 表里根本没有公告日, 说明供应商没把"这个数
        #   什么时候能被看到"当回事。**只能做数值比较, 不可用于 PIT**。
        #   要这些指标就用原始 PIT 财务报表 + 指标逻辑自己重建, 重建结果再拿这
        #   三张表做数值对账。
        "problem_tables": {
            "AShareTTMAndMRQ": (
                "万得自算的 TTM / MRQ 财务指标",
                "AShareIncome 按 (s_info_windcode, report_period) —— 实测 110/110 = 100%"),
            "AShareFinancialderivative": (
                "万得自算的 A 股财务衍生指标 (124 列); 代码轴还是 s_info_compcode 公司ID 而非 Wind 代码",
                "AShareIncome 按 (s_info_compcode, enddate) —— 实测 89,886/89,940 = 99.9%"),
            "AIndexFinancialderivative": (
                "万得自算的**指数级**财务衍生 (5,498 个指数代码)",
                "接不上 —— 个股财报表按代码根本对不上指数; 指数的可见日要靠成分表逐日展开自己算"),
        },
        "overrides": {
            "AShareCalendar": ("INDEX", "交易日历: 只有交易日 + 交易所简称, 没有证券轴"),
            "AShareCalendarZL": ("INDEX", "交易日历 (ZL 版): 同上"),
            "HKEXCalendar": ("INDEX", "港交所日历: 同上"),
            "ASHARETYPECODE": ("INDEX", "纯码表: 类型代码 ↔ 名称, 无日期无证券"),
            "AShareIndustriesCode": ("INDEX", "纯码表: 行业代码 ↔ 名称, 无日期无证券"),
            "IndexContrastSector": ("INDEX", "指数 ↔ 板块静态映射, 无时间轴"),
        },
        "domains": [
            ("AIndex", "A股指数"), ("ASHARE", "A股"), ("AShare", "A股"),
            ("CDR", "CDR"), ("CHINAOPTION", "期权"), ("COPTION", "期权"),
            ("WINDCHINAOPTION", "期权"),
            ("CMFIndex", "基金指数"), ("CMF", "基金"), ("ChinaMutualFund", "基金"),
            ("ChinaClosedFund", "基金"), ("ChinaFeederFund", "基金"),
            ("ChinaETF", "基金"), ("ChinaMF", "基金"), ("CFundPchRedm", "基金"),
            ("LOFDescription", "基金"),
            ("HK", "港股"), ("IndexContrastSector", "板块映射"),
        ],
    },
}

def _no_dict() -> dict:
    """这些源没有可机读的表级字典 —— 字段中文名散在各自 skill 的 references 里,
    格式又各不相同。硬凑一个半吊子 loader 不如老实返回空: 生成器会明写
    「字典未收录, 以下仅为本地 parquet 的实际列」, 比编一个似是而非的中文名强。"""
    return {}


#: 非原表镜像的源 —— 只用 --only-missing 补**缺 README 的那几张**, 从不覆盖
#: 已有的 (那些是各自管线写的, 常带人工整理过的口径说明)。
for _name, _cfg in {
    "gogoal": dict(
        root=".data/raw/gogoal", title="gogoal (朝阳永续) — raw",
        db="朝阳永续", table_label="数据集", dict_label="朝阳永续字典",
        export_script="`gogoal_export.py`",
        join_hint="代码轴是 `stock_code` (6 位数字, 无交易所后缀), 与项目 Wind 风格列键不同, 转 matrix 时要补后缀",
        legacy="",
        ann=("CON_DATE", "DECLARE_DATE", "BEGIN_DATE", "ENTRY_DATE", "UPDATETIME"),
        biz=("CON_YEAR", "REPORT_YEAR", "CHG_STARTDATE", "CON_DATE"),
        symbol=("STOCK_CODE", "COMPANY_CODE", "AUTHOR_ID", "ORGAN_ID"),
        internal=("ID", "TMSTAMP", "ENTRYTIME", "UPDATETIME"),
        domains=[("author_", "分析师"), ("factor_", "一致预期因子"),
                 ("consensus", "一致预期"), ("report", "研报"), ("organ", "机构")],
    ),
    "fmp": dict(
        root=".data/raw/fmp", title="fmp — raw", db="FMP", table_label="数据集",
        dict_label="FMP 文档", export_script="`fmp_fetch.py`",
        join_hint="代码轴是 `symbol` (美股 ticker)", legacy="",
        ann=("DATE", "ANN_DATE", "ACCEPTEDDATE", "FILINGDATE", "TRANSACTIONDATE",
             "DATEADDED", "SOURCE_FILING_DATE"),
        biz=("DATE", "ANN_DATE", "TRANSACTIONDATE", "EFFECTIVE_SUSPEND_DATE", "DATEADDED"),
        symbol=("SYMBOL", "CIK"),
        internal=("SOURCE_ENDPOINT", "SNAPSHOT_AS_OF_DATE", "LINK", "FINALLINK"),
        overrides={
            "us_sp500_constituent": ("INDEX",
                "只有 date + members 两列, members 是当日成分**数组**, 没有单独的代码列 —— "
                "要当成分表用得先 explode 成 date × symbol"),
        },
        domains=[("us_", "美股"), ("global_", "全球")],
    ),
    "ricequant": dict(
        root=".data/raw/ricequant", title="ricequant (米筐) — raw", db="米筐 RQData",
        table_label="数据集", dict_label="米筐文档", export_script="`rq_fetcher.py`",
        join_hint="代码轴是 `secu_code` / `stock_code`", legacy="",
        ann=("DATE", "ANNOUNCEMENT_DATE", "INFO_DATE", "NEWS_TS"),
        biz=("DATE", "QUARTER", "END_DATE", "NEWS_TS"),
        symbol=("SECU_CODE", "STOCK_CODE", "ORDER_BOOK_ID"),
        internal=("OPERATION",),
        domains=[("cn_cs_", "A股"), ("cn_eq_", "A股"), ("cn_fund_", "基金"),
                 ("cn_cb_", "可转债"), ("cn_news_", "舆情"), ("cn_", "中国")],
    ),
    "mysteel": dict(
        root=".data/raw/mysteel", title="mysteel (上海钢联) — raw", db="上海钢联 Mysteel",
        table_label="品种", dict_label="钢联指标字典", export_script="`mysteel` skill 的取数脚本",
        join_hint="代码轴是 `index_code` (钢联指标编码), 不是证券代码", legacy="",
        ann=("PUBLISH_TIME", "DATE"), biz=("DATE",), symbol=("INDEX_CODE",),
        internal=(), nested=True,
        domains=[("cn_spot_", "现货品种")],
    ),
    "derived": dict(
        root=".data/raw/derived", title="derived — level2 衍生层", db="绿联 NAS 衍生层",
        table_label="数据集", dict_label="本层字典",
        export_script="`data/pipeline/sources/ugreen/l2_cancel_pair/`",
        join_hint="代码轴是 `symbol` (带交易所后缀), 与项目 matrix 列键一致", legacy="",
        ann=("DATE",), biz=("DATE",), symbol=("SYMBOL",), internal=(),
        domains=[("cn_eq_stock_l2_", "level2 撤单衍生")],
    ),
}.items():
    _cfg.setdefault("load_dict", _no_dict)
    _cfg.setdefault("overrides", {})
    SOURCES[_name] = _cfg


#: main() 选定后写进来, 供各处取用 (原来这些都是 gild 写死的常量)
SRC: dict = {}
DOMAINS: list = []
ANN_HINTS: tuple = ()
BIZ_HINTS: tuple = ()
SYMBOL_HINTS: tuple = ()


def load_provenance(root: pathlib.Path) -> dict:
    """读 <root>/_provenance.json —— 记"这批数据是哪次导出的、哪些表是补的"。

    这类事实推不出来 (parquet 里没有), 又必须跟数据放在一起: 消费端看到
    `Bond_Deriv/` 不会知道它比邻居旧一天。没有该文件就退化为空, 不报错。
    """
    f = root / "_provenance.json"
    if not f.exists():
        return {}
    return json.loads(f.read_text(encoding="utf-8"))


def export_time(root: pathlib.Path) -> str:
    f = root / "manifest.json"
    if not f.exists():
        return ""
    try:
        with f.open(encoding="utf-8") as fh:
            for _ in range(5):                    # export_time 在头几行, 不整读 (manifest 很大)
                line = fh.readline()
                if '"export_time"' in line:
                    return line.split('"')[3][:19].replace("T", " ")
    except Exception:                             # noqa: BLE001
        pass
    return ""


def domain_of(table: str) -> str:
    for pfx, dom in DOMAINS:
        if table.upper().startswith(pfx.upper()):
            return dom
    return "其他"


def pick_role(cols: list[str], hints: tuple[str, ...]) -> str | None:
    up = {c.upper(): c for c in cols}
    for h in hints:
        if h in up:
            return up[h]
    return None


def _has_dateish(cols) -> bool:
    """表里有没有任何像日期的列 (排除落地库内部列)。"""
    inter = set(SRC.get("internal", ()))
    return any(c.upper() not in inter and any(k in c.upper() for k in _DATEISH)
               for c in cols)


def rows_per_symbol(d: pathlib.Path, sym: str | None) -> float:
    """实测「平均每个代码几行」—— 判 OTV 还是 OV 的唯一可靠依据。

    ★ 原来用「文件有没有按年分片」判, 是拿**存储方式**当**数据形态**: LC_Dividend
      存成单个 all.parquet 却是逐年分红的时序表, 被判成 OV 后 parse_header 直接
      把 ann/biz 丢掉 (OV 分支硬编码空字符串), PIT 切片就没了。全库这样的有 73 张。
      反过来 HK_SecuMain 的 listeddate 是证券的属性不是时间轴, 判成 OTV 同样错。
      两者的区别只有一个: 同一个代码有没有多行。
    """
    if not sym:
        return 0.0
    import pyarrow.parquet as pq
    files = sorted(_parquets(d), key=lambda f: -pq.ParquetFile(f).metadata.num_rows)
    if not files:
        return 0.0
    try:
        t = pq.read_table(files[0], columns=[sym])
        n = t.num_rows
        if not n:
            return 0.0
        import pyarrow.compute as pc
        return n / max(pc.count_distinct(t.column(sym)).as_py(), 1)
    except Exception:                        # noqa: BLE001
        return 0.0


def _parquets(d: pathlib.Path):
    """本层的 parquet; nested 源 (钢联: 品种/子集/*.parquet) 要往下再找一层。"""
    files = sorted(d.glob("*.parquet"))
    if not files and SRC.get("nested"):
        files = sorted(d.rglob("*.parquet"))
    return files


def scan_table(d: pathlib.Path) -> dict:
    """读该表目录: 列名 / 行数 / 年份覆盖。按 num_rows 取最大的文件推断 schema ——
    每个目录都有 {当年+1}.parquet 这种零行空壳, 取错就把列类型推成 null。"""
    files = _parquets(d)
    if not files:
        return {}
    best, best_n, total, years = None, -1, 0, []
    for f in files:
        try:
            n = pq.ParquetFile(f).metadata.num_rows
        except Exception:  # noqa: BLE001
            continue
        total += n
        if n > best_n:
            best, best_n = f, n
        m = re.match(r"^(\d{4})\.parquet$", f.name)
        if m and n:
            years.append(int(m.group(1)))
    if best is None:
        return {}
    return {"cols": list(pq.read_schema(best).names), "rows": total,
            "files": len(files), "years": sorted(years), "_dir": d,
            "null_slice": [f.name for f in files if f.name.startswith("_null_")]}


def _freshness(table: str, prov: dict | None) -> str:
    """这张表的数据是哪一轮导出的。补拉过的表跟邻居不同批, 必须逐表写清楚。"""
    prov = prov or {}
    ov = (prov.get("table_overrides") or {}).get(table)
    if ov:
        return f"**{ov}** ← 与本源其余表不同批, 见 README「来源与鲜度」"
    return prov.get("_export_time") or "—"


def table_readme(table: str, info: dict, dct: dict | None, all_tables: list[str],
                 prov: dict | None = None) -> str:
    cols = info["cols"]
    ann = pick_role(cols, ANN_HINTS)
    biz = pick_role(cols, BIZ_HINTS) or ann
    sym = pick_role(cols, SYMBOL_HINTS)
    yrs = info["years"]
    span = f"{yrs[0]}–{yrs[-1]}" if yrs else "快照 (无年份分片)"
    dom = domain_of(table)
    # 同域的邻居做 wiki-link, 避免文档成孤岛
    peers = [t for t in all_tables if t != table and domain_of(t) == dom][:3]

    mi = (SRC.get("member_intervals") or {}).get(table)
    ovr = (SRC.get("overrides") or {}).get(table)
    pt = (SRC.get("problem_tables") or {}).get(table)
    head = ["---", "matrix_schema:"]
    if pt:
        what, join = pt
        head += ["  form: PENDING", "  vendor_computed: true",
                 f"  symbol_col: {(sym or '').lower()}",
                 f"  biz_date_col: {(biz or '').lower()}",
                 "  # ★★ 问题表: 不可用于 PIT —— ann_date 留空是**有意**的。",
                 f"  # {what}。表里没有公告日, 说明供应商没把「这个数什么时候能被看到」当回事。",
                 "  # 用途仅限**数值比较**; 要这些指标请用原始 PIT 财报自建, 再拿本表对账。",
                 f"  # 口径对齐时可用的公告日来源: {join}"]
    elif mi:
        o1, o2, st, en, val, layouts, why = mi
        head += ["  form: OOTV", "  storage: interval",
                 "  state_semantics: interval_state",
                 f"  # {why}",
                 "  # ★ 区间是压缩存储; 逐日消费前必须先展开成「发生日的完整成分」,",
                 "  #   展开层不落数据表 (expand.persist: false)。见 matrix_schema_spec.md 2b",
                 "  field_roles:",
                 f"    object1: {o1}", f"    object2: {o2}",
                 f"    start_date: {st}", f"    end_date: {en}"]
        if val:
            head.append(f"    value: {val}")
        head += ["  expand:", "    to: daily",
                 "    calendar: wind/AShareCalendar", "    grain: change_days",
                 "    persist: false",
                 "  downstream_layouts:"] + [f"    - {x}" for x in layouts]
    elif ovr:
        # 本来就没有那两根轴 —— 不是推断失败, 所以不进"待人工确认"
        form, why = ovr
        head += [f"  form: {form}", f"  # {why}"]
    elif ann and biz and sym:
        head += [f"  ann_date_col: {ann.lower()}", f"  biz_date_col: {biz.lower()}",
                 f"  symbol_col: {sym.lower()}",
                 f"  form: {'OTV' if info.get('is_series') else 'OV'}", "  field_roles:",
                 f"    ann_date: {ann.lower()}", f"    biz_date: {biz.lower()}",
                 f"    symbol: {sym.lower()}"]
    elif sym and not info.get("is_series"):
        # 静态档案/映射表: 有代码轴但**实测每个代码只有一行** —— 这就是 OV 快照。
        # 判据是实测的行/代码比, 不是"有没有像日期的列": us_nasdaq100_constituent
        # 有 datefirstadded (加入日, 是属性不是时间轴), 靠列名猜会误判成待确认。
        head += [f"  symbol_col: {sym.lower()}", "  form: OV", "  field_roles:",
                 f"    symbol: {sym.lower()}",
                 "  # 无时间轴 (整表一片, 且没有任何公告/业务日期列) → OV 快照"]
    else:
        miss = [n for n, v in (("ann_date", ann), ("biz_date", biz), ("symbol", sym)) if not v]
        head += ["  # ★ 待人工确认: 从列名推断不出 " + "/".join(miss),
                 "  # 不留空猜测 —— 角色列错了, 消费端 PIT 切片会静默取错数据"]
        # 把候选列连中文名列出来: 人工确认时不必再去翻 parquet 和字典
        dmap = {c["name"].upper(): c for c in (dct["cols"] if dct else [])}

        def _cands(keys):
            out = []
            for c in cols:
                if c.upper() in SRC.get("internal", ()):
                    continue          # 落地库内部列 (object_id/opdate…) 不是业务字段
                if any(k in c.upper() for k in keys):
                    m = dmap.get(c.upper())
                    out.append(f"{c}({m['cn']})" if m and m.get("cn") else c)
            return out

        if "ann_date" in miss or "biz_date" in miss:
            cd = _cands(_DATEISH)
            head.append("  # 候选日期列: " + (", ".join(cd) if cd else "(本表没有任何像日期的列)"))
        if "symbol" in miss:
            cc = _cands(_CODEISH)
            head.append("  # 候选代码列: " + (", ".join(cc) if cc else "(本表没有任何像代码的列)"))
        head += [f"  ann_date_col: {(ann or '').lower()}",
                 f"  biz_date_col: {(biz or '').lower()}",
                 f"  symbol_col: {(sym or '').lower()}"]
    head.append("---")

    cn = dct["cn"] if dct else ""
    title = f"# {table}" + (f" — {cn}" if cn else "")
    src = SRC["name"]
    nav = (f"> 导航: [[raw/{src}/README|← {SRC['db']}]] · [[raw/{src}/FIELD_INDEX|字段索引]]"
           + "".join(f" · [[raw/{src}/{p}/README|{p}]]" for p in peers))

    body = [title, "", nav, ""]
    if pt:
        what, join = pt
        body += [
            "> ## ⛔ 问题表 —— 不可用于 PIT 回测", "",
            f"> {what}。**表里根本没有公告日列**, 说明这张表建的时候就不是给量化用的。",
            ">", "> 拿报告期当可见日会引入未来函数 (2024Q1 的数据实际 4 月底才披露),",
            "> 而供应商自算口径本身也无从核对。",
            ">",
            "> **允许**: 数值比较 / 口径对账。",
            "> **禁止**: 作为因子或策略的 PIT 输入。",
            ">",
            "> 需要这些财务指标时, 走「原始 PIT 财报 (AShareIncome / AShareBalanceSheet /",
            "> AShareCashFlow 等) + 指标逻辑」自己重建 matrix, 重建结果再拿本表做数值对账 ——",
            "> 这样既有公告日可做 PIT 切片, 口径也在自己手里。",
            ">",
            f"> 对账时的公告日来源: {join}",
            "", "(用户 2026-09-18 裁定)", ""]
    warn = ((prov or {}).get("table_warnings") or {}).get(table)
    if warn:
        body += ["> " + warn, ""]
    if dct and dct["desc"]:
        body += [dct["desc"], ""]

    body += ["## 1. 数据来源", "",
             "| 项 | 值 |", "|---|---|",
             f"| 数据库 | {SRC['db']} |",
             f"| {SRC['table_label']} | `{table}`" + (f" (table_id={dct['table_id']})" if dct and dct.get("table_id") else "") + " |",
             f"| 中文名 | {cn or '—'} |",
             f"| 更新频率 | {dct['update'] if dct and dct.get('update') else '—'} |",
             f"| 导出脚本 | {SRC['export_script']} |",
             f"| 本批导出时间 | {_freshness(table, prov)} |", ""]

    body += ["## 2. 覆盖范围", "",
             "| 项 | 值 |", "|---|---|",
             f"| 年份 | {span} |", f"| 文件 | {info['files']} 个 parquet |",
             f"| 行数 | {info['rows']:,} |",
             f"| 列数 | {len(cols)}" + (f" (字典声明 {len(dct['cols'])})" if dct else "") + " |", ""]
    if info.get("null_slice"):
        body += [f"> 含 `{info['null_slice'][0]}` —— 日期列为 NULL 的行单独成片。",
                 "> 按年分片的 `WHERE col >= :y0 AND col < :y1` 对 NULL 恒为假, 不单独导就会静默丢行。", ""]

    body += ["## 3. 数据组织形式", "",
             "- 按供应商**原表**存放: 目录名 = 表名, 列名 = 字典原名 (全小写), 不含任何 JOIN 带出的列",
             f"- {SRC['join_hint']}",
             f"- {'按年份分片 (`<year>.parquet`)' if yrs else '整表单片 (`all.parquet`)'}", ""]

    body += ["## 4. 字段", ""]
    if dct:
        dmap = {c["name"].upper(): c for c in dct["cols"]}
        has_desc = any(x.get("desc") for x in dct["cols"])
        body += (["| 列 | 中文 | 类型 | 非空率 | 说明 |", "|---|---|---|---|---|"] if has_desc
                 else ["| 列 | 中文 | 类型 | 非空率 |", "|---|---|---|---|"])
        for c in cols:
            m = dmap.get(c.upper())
            row = (f"| `{c}` | {m['cn'] if m else '—'} | "
                   f"{m['type'] if m else '—'} | {m['rate'] if m and m.get('rate') else '—'} |")
            if has_desc:
                d_ = (m or {}).get("desc") or ""
                row += f" {d_.replace(chr(10), ' ')[:160]} |"
            body.append(row)
        extra = [c["name"] for c in dct["cols"] if c["name"].upper() not in {x.upper() for x in cols}]
        if extra:
            body += ["", f"> 字典里还有 {len(extra)} 个列本地没有: "
                     + ", ".join(f"`{e}`" for e in extra[:12])
                     + ("…" if len(extra) > 12 else ""),
                     "> 多为该实例未部署的字段, 或导出时表结构版本不同。"]
    else:
        body += [f"> ★ {SRC['dict_label']}未收录此表, 以下仅为本地 parquet 的实际列。", "",
                 "| 列 |", "|---|"] + [f"| `{c}` |" for c in cols]
    body.append("")
    return "\n".join(head + [""] + body)


def main() -> int:
    global SRC, DOMAINS, ANN_HINTS, BIZ_HINTS, SYMBOL_HINTS
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="gild", choices=sorted(SOURCES),
                    help="哪个原表镜像源 (决定字典 / 角色列 / 业务域划分)")
    ap.add_argument("--root", help="覆盖默认 raw 目录 (默认取该源的)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 张表 (试跑)")
    ap.add_argument("--only", nargs="+", metavar="TABLE",
                    help="只重生成点名的这几张 (用于修补个别不合规的头, "
                         "不碰同源其它已整理过的文档)")
    ap.add_argument("--emit-registry", metavar="OUT.yaml",
                    help="顺带产出 raw_registry 声明 yaml (给 "
                         "`state_index registry-import raw <yaml>` 用)。"
                         "角色列直接取自刚算出来的 matrix_schema —— 同一份事实不维护两遍")
    ap.add_argument("--only-missing", action="store_true",
                    help="只给**还没有 README** 的表生成, 且不动源级 README/FIELD_INDEX。"
                         "非原表镜像的源 (gogoal/fmp/ricequant/derived) 必须用这个 —— "
                         "它们已有的文档是各自管线写的, 常带人工整理过的口径, 不能覆盖")
    a = ap.parse_args()

    SRC = dict(SOURCES[a.source], name=a.source)
    DOMAINS = SRC["domains"]
    ANN_HINTS, BIZ_HINTS, SYMBOL_HINTS = SRC["ann"], SRC["biz"], SRC["symbol"]

    rel = a.root or SRC["root"]
    root = (ROOT / rel) if not pathlib.Path(rel).is_absolute() else pathlib.Path(rel)
    if not root.is_dir():
        sys.exit(f"目录不存在: {root}")
    dct = SRC["load_dict"]()
    prov = load_provenance(root)
    prov["_export_time"] = export_time(root)
    tables = sorted(d.name for d in root.iterdir()
                    if d.is_dir() and not d.name.startswith((".", "_")))
    if a.only:
        unknown = [t for t in a.only if t not in tables]
        if unknown:
            sys.exit(f"错误: --only 里这些表在 {root} 下不存在: {unknown}")
        tables = list(a.only)
        print(f"[--only] 只重生成 {len(tables)} 张: {tables}")
    if a.only_missing:
        before = len(tables)
        tables = [t for t in tables if not (root / t / "README.md").exists()]
        print(f"[--only-missing] {before} 张里 {len(tables)} 张没有 README, 只补这些")
    if a.limit:
        tables = tables[:a.limit]
    print(f"[{a.source}] 字典 {len(dct)} 张表 / 目标 {len(tables)} 张 → {root}")

    infos, unresolved, no_dict = {}, [], []
    for t in tables:
        info = scan_table(root / t)
        if not info:
            continue
        _sym = pick_role(info["cols"], SYMBOL_HINTS)
        # 分年存放的必然是时序; 单片的要实测每代码行数 (>1.5 行 = 时序, 不是快照)
        info["is_series"] = bool(info["years"]) or rows_per_symbol(root / t, _sym) > 1.5
        infos[t] = info
        d = dct.get(t.upper())
        if not d:
            no_dict.append(t)
        _a = pick_role(info["cols"], ANN_HINTS)
        # ★ 与 table_readme 保持同一套判据: biz 取不到时回落到 ann。
        #   之前这里少了回落, 计数把 20 张已经解出来的表也算成"待确认", 数字虚高。
        _b = pick_role(info["cols"], BIZ_HINTS) or _a
        _s = pick_role(info["cols"], SYMBOL_HINTS)
        _ok = (t in (SRC.get("overrides") or {})            # 本来就没有那两根轴
               or t in (SRC.get("member_intervals") or {})   # 区间型, 走 storage:interval
               or t in (SRC.get("problem_tables") or {})    # 问题表, 已标 PENDING
               or (_a and _b and _s)                         # OTV / OV 齐活
               or (_s and not info.get("is_series")))       # 实测快照 → OV
        if not _ok:
            unresolved.append(t)
        if not a.dry_run:
            (root / t / "README.md").write_text(
                table_readme(t, info, d, tables, prov), encoding="utf-8")

    print(f"  ✓ 生成 {len(infos)} 份表 README" + (" (dry-run 未写)" if a.dry_run else ""))
    print(f"  ★ matrix_schema 推断不全, 需人工确认: {len(unresolved)} 张")
    if unresolved:
        print(f"     {unresolved[:10]}")
    if no_dict:
        print(f"  ? 字典未收录: {no_dict}")

    if a.emit_registry:
        _emit_registry(a.emit_registry, a.source, root, infos, dct, tables)

    if a.only_missing or a.only:
        print("  · 源级 README / FIELD_INDEX **未改动**")
        print(f"  ★ 记得把新表补进 {root.name}/FIELD_INDEX.md, 否则"
              f"「本源有没有 X 字段」grep 不到它们")
    elif not a.dry_run:
        _write_index(root, infos, dct, tables, prov)
        _write_field_index(root, infos, dct, tables, prov)
        print(f"  ✓ README.md + FIELD_INDEX.md")
    return 0


def _emit_registry(out_path: str, source: str, root, infos, dct, tables) -> None:
    """把 matrix_schema 的角色列翻成 raw_registry 声明。

    ★ 不另起一套推断 —— 角色列是刚刚按实测列名 + 覆盖表算出来的, 再推一遍只会产生
      两份会分叉的事实。PENDING / INDEX 的表**不写进 registry**: 它们要么不该被
      直接消费 (问题表), 要么根本没有代码轴 (码表/日历), 登记了只会让下游以为能转 matrix。
    """
    import yaml as _yaml
    out: dict[str, dict] = {}
    skipped: list[str] = []
    for t in tables:
        info = infos.get(t)
        if not info:
            continue
        ann = pick_role(info["cols"], ANN_HINTS)
        biz = pick_role(info["cols"], BIZ_HINTS) or ann
        sym = pick_role(info["cols"], SYMBOL_HINTS)
        if t in (SRC.get("overrides") or {}) or t in (SRC.get("problem_tables") or {}):
            skipped.append(t)
            continue
        mi = (SRC.get("member_intervals") or {}).get(t)
        if mi:
            o1, o2, st, en, _val, _lay, _why = mi
            date_col, asset_col, uk = st, o1, [o1, o2, st]
        elif sym:
            date_col = (biz or "").lower()
            asset_col = sym.lower()
            uk = [x for x in (asset_col, date_col) if x]
        else:
            skipped.append(t)
            continue
        name = f"{source}_{t.rpartition('.')[2].lower()}"
        out[name] = {
            "source": source,
            "backend": "parquet",
            "cache_dir": f"{source}/{t.rpartition('.')[2]}",
            "date_col": date_col,
            "asset_col": asset_col,
            "unique_key": uk,
            "table": name,
            "partition_pattern": "{year}.parquet" if info["years"] else "all.parquet",
        }
    pathlib.Path(out_path).write_text(
        "# 由 bin/build_raw_harness.py --emit-registry 生成, 勿手改\n"
        "# 角色列取自同一轮算出来的 matrix_schema; PENDING/INDEX/问题表不登记\n"
        + _yaml.safe_dump({"datasets": out}, allow_unicode=True, sort_keys=True),
        encoding="utf-8")
    print(f"  ✓ registry 声明 {len(out)} 条 → {out_path}"
          f" (跳过 {len(skipped)} 张: 码表/日历/问题表/无代码轴)")


def _write_index(root, infos, dct, tables, prov=None):
    by_dom = defaultdict(list)
    for t in tables:
        if t in infos:
            by_dom[domain_of(t)].append(t)
    rows = sum(i["rows"] for i in infos.values())
    src = SRC["name"]
    L = [f"# {SRC['title']}", "",
         f"> 导航: [[raw/README|← raw]] · [[raw/{src}/FIELD_INDEX|字段索引]] · "
         f"[[agent/skills/data/{src}/SKILL|{src} skill]]", "",
         f"按供应商**原表**存放: {len(infos)} 张表 / {rows:,} 行。",
         f"目录名 = {SRC['table_label']}名, 列名 = 数据字典原名 (**全小写**), "
         "**不含任何 JOIN 带出的列**。", "",
         "## 为什么是原表而不是业务宽表", "",
         "上一代 raw 存的是按需求 JOIN 出来的业务宽表, 2026-09-09 对账发现两类问题:",
         "",
         "- **行数被 JOIN 放大**: 聚源侧 25 张表行数多于库, 最高 67 倍 "
         "(一个 CompanyCode 对应多个证券)",
         "- **字段在导出时就被裁掉**: 聚源侧 933 个字段当初没 SELECT, 涉及 89 张表",
         "",
         "从宽表反解回原表试过按 ID 去重和全列去重, 都有损 —— 列不全就无法确定行身份。",
         f"所以改为原样搬运, 消费端自行筛选。{SRC['legacy']}", "",
         "## 来源与鲜度", ""]
    prov = prov or {}
    L += ["| 项 | 值 |", "|---|---|",
          f"| 本批导出时间 | {prov.get('_export_time') or '—'} |",
          f"| 事实源 | {prov.get('pool') or '—'} |",
          f"| 旧版归档 | {prov.get('legacy_archive') or '—'} |", ""]
    for n in prov.get("notes") or []:
        L += [f"- {n}"]
    if prov.get("table_overrides"):
        warns = prov.get("table_warnings") or {}
        L += ["", "| 表 | 该表实际导出批次 | 能不能用 |", "|---|---|---|"]
        for t, v in sorted(prov["table_overrides"].items()):
            L.append(f"| [[raw/{src}/{t}/README\\|{t}]] | {v} | {warns.get(t, '—')} |")
    L += ["",
         "## 表索引", ""]
    for dom in sorted(by_dom):
        L += [f"### {dom}", "", "| 表 | 中文 | 行数 | 年份 |", "|---|---|---|---|"]
        for t in sorted(by_dom[dom]):
            i, d = infos[t], dct.get(t.upper())
            yrs = i["years"]
            L.append(f"| [[raw/{src}/{t}/README\\|{t}]] | {d['cn'] if d else '—'} | "
                     f"{i['rows']:,} | {f'{yrs[0]}–{yrs[-1]}' if yrs else '快照'} |")
        L.append("")
    (root / "README.md").write_text("\n".join(L), encoding="utf-8")


def _write_field_index(root, infos, dct, tables, prov=None):
    src = SRC["name"]
    L = [f"# {src} 字段索引", "",
         f"> 导航: [[raw/{src}/README|← {SRC['db']}]]", "",
         f"**判断「{src} 有没有 X 字段」必须 grep 本文件** —— 不允许只读单表 README 外推",
         "(历史教训: 曾因只读单表 README 误判某源无 EPS 标准差, 实际在衍生表里)。", ""]
    for t in tables:
        if t not in infos:
            continue
        i, d = infos[t], dct.get(t.upper())
        L += [f"## [[raw/{src}/{t}/README|{t}]]" + (f" — {d['cn']}" if d else ""), ""]
        w = ((prov or {}).get("table_warnings") or {}).get(t)
        if w and w.startswith(("★", "⚠")):
            L += ["> " + w, ""]
        if d:
            dmap = {c["name"].upper(): c["cn"] for c in d["cols"]}
            L.append(" · ".join(f"`{c}`({dmap.get(c.upper()) or '?'})" for c in i["cols"]))
        else:
            L.append(" · ".join(f"`{c}`" for c in i["cols"]))
        L.append("")
    (root / "FIELD_INDEX.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
