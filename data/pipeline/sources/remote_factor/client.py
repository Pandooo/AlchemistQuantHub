"""远程三方因子池客户端 — 统一连接管理 + 因子数据拉取。

支持 GF / ZXJT / HY / DF / FZ 五家券商, 由 config/settings.yaml#data_sources.remote_factor 驱动。
GF/ZXJT/HY/DF 走 MySQL (pymysql), FZ 走 factor_reader SDK。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

_SETTINGS_DIR = Path(__file__).resolve().parents[4] / "config"


def _load_config() -> dict[str, Any]:
    """券商连接配置唯一事实源: config/settings.yaml#data_sources.remote_factor。

    与 quant_core.runtime.paths 同一口径: settings.example.yaml 先读 (脱敏模板),
    settings.yaml 后读并按 broker 整体覆盖。本源不再自带 config.yaml。
    """
    cfg: dict[str, Any] = {}
    for fname in ("settings.example.yaml", "settings.yaml"):
        path = _SETTINGS_DIR / fname
        if not path.exists():
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        section = (data.get("data_sources") or {}).get("remote_factor") or {}
        for key, value in section.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key] = {**cfg[key], **value}
            else:
                cfg[key] = value
    if not cfg.get("brokers"):
        raise RuntimeError(
            "缺少券商因子库配置 — 在 config/settings.yaml 的 data_sources.remote_factor.brokers 下填写"
        )
    return cfg


def _normalize_stock_code(code: str, fmt: str) -> str | None:
    """统一股票代码为 Wind 格式 (XXXXXX.SZ / XXXXXX.SH / XXXXXX.BJ)。"""
    if fmt == "wind":
        return code
    if fmt == "mixed":
        code = str(code).strip()
        if "." in code:
            return code
        if len(code) == 8 and code[:2] in ("SH", "SZ", "BJ"):
            return code[2:] + "." + code[:2]
        if len(code) == 6:
            if code[0] in ("6", "T"):
                return code + ".SH"
            elif code[0] in ("0", "3"):
                return code + ".SZ"
            else:
                return code + ".BJ"
    return None


class RemoteFactorClient:
    """单券商远程因子客户端。"""

    def __init__(self, broker: str) -> None:
        cfg = _load_config()
        if broker not in cfg["brokers"]:
            raise ValueError(f"未知 broker: {broker}, 可选: {list(cfg['brokers'])}")
        self.broker = broker
        self.cfg = cfg["brokers"][broker]
        self._conn = None
        self._fz_reader = None

    @property
    def name(self) -> str:
        return self.cfg["name"]

    def connect(self):
        if self.broker == "fz":
            return self._connect_fz()
        return self._connect_mysql()

    def _connect_mysql(self):
        import pymysql

        if self._conn is None or not self._conn.open:
            kwargs: dict[str, Any] = {
                "host": self.cfg["host"],
                "port": self.cfg["port"],
                "user": self.cfg["user"],
                "passwd": self.cfg["passwd"],
                "charset": self.cfg.get("charset", "utf8"),
                # 超时保护 (2026-06-12): 远端慢查询/网络挂起不允许无限阻塞 —
                # 定时链 (seed 刷新) 依赖此兜底; FZ SDK 卡死 40min 的同类教训
                "connect_timeout": int(self.cfg.get("connect_timeout", 15)),
                "read_timeout": int(self.cfg.get("read_timeout", 300)),
                "write_timeout": int(self.cfg.get("write_timeout", 60)),
            }
            if self.cfg.get("db"):
                kwargs["db"] = self.cfg["db"]
            self._conn = pymysql.Connect(**kwargs)
        return self._conn

    def _connect_fz(self):
        if self._fz_reader is None:
            import factor_reader

            self._fz_reader = factor_reader.FactorReader(self.cfg["token"])
        return self._fz_reader

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        self._fz_reader = None

    def __enter__(self) -> RemoteFactorClient:
        self.connect()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    # ── Factor listing ──────────────────────────────────────────────

    def list_factors(self) -> pd.DataFrame:
        """返回因子列表 DataFrame: columns=[factor_code, table_name, db_name] (+ fz 额外列)。"""
        conn = self.connect()
        if self.broker == "gf":
            return self._list_gf(conn)
        elif self.broker == "zxjt":
            return self._list_zxjt(conn)
        elif self.broker == "hy":
            return self._list_hy(conn)
        elif self.broker == "df":
            return self._list_df(conn)
        elif self.broker == "fz":
            return self._list_fz(conn)
        raise ValueError(f"不支持的 broker: {self.broker}")

    def _list_gf(self, conn) -> pd.DataFrame:
        sql = self.cfg["meta_query"]
        df = pd.read_sql(sql, conn)
        df.columns = ["factor_code", "table_name"]
        df["db_name"] = self.cfg["db"]
        return df

    def _list_zxjt(self, conn) -> pd.DataFrame:
        frames = []
        for tbl in self.cfg["tables"]:
            sql = (
                f"SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
                f"WHERE TABLE_SCHEMA = '{tbl['db']}' AND TABLE_NAME = '{tbl['table']}' "
                f"AND LOWER(COLUMN_NAME) NOT IN ('stockcode', 'date')"
            )
            df = pd.read_sql(sql, conn)
            df.columns = ["factor_code"]
            df["table_name"] = tbl["table"]
            df["db_name"] = tbl["db"]
            frames.append(df)
        return pd.concat(frames, ignore_index=True)

    def _list_hy(self, conn) -> pd.DataFrame:
        tables = pd.read_sql("SHOW TABLES", conn)
        table_names = tables.iloc[:, 0].tolist()
        return pd.DataFrame({
            "factor_code": [t.upper() for t in table_names],
            "table_name": table_names,
            "db_name": self.cfg["db"],
        })

    def _list_df(self, conn) -> pd.DataFrame:
        field_map = self.cfg.get("field_map", {})
        rows = []
        for factor_code, value_col in field_map.items():
            db = self.cfg.get("extra_db") if factor_code == "scores_v3" else self.cfg["db"]
            rows.append({
                "factor_code": factor_code.upper(),
                "table_name": factor_code if factor_code not in ("scores_day", "scores_ms", "scores_l2") else "scores",
                "db_name": db,
                "value_col": value_col,
            })
        return pd.DataFrame(rows)

    def _list_fz(self, reader) -> pd.DataFrame:
        info = reader.show_all_factors_information()
        df = pd.DataFrame({
            "factor_code": info["数据键名"].values,
            "factor_name": info["因子名称"].values,
            "report_title": info["报告题目"].values,
            "table_name": "factor_reader_sdk",
            "db_name": "fz",
        })
        return df

    # ── Factor stats ────────────────────────────────────────────────

    def get_factor_stats(self, factor_code: str) -> dict[str, Any]:
        """返回因子的 min_date, max_date, row_count。"""
        if self.broker == "fz":
            return {"min_date": self.cfg.get("min_date", "20170101"), "max_date": "unknown", "row_count": -1}
        conn = self.connect()
        table, db, schema = self._resolve_factor(factor_code)
        date_col = schema["date_col"]
        qualified = f"{db}.{table}" if db else table

        sql = f"SELECT MIN({date_col}), MAX({date_col}), COUNT(*) FROM {qualified}"
        row = pd.read_sql(sql, conn).iloc[0]
        return {
            "min_date": str(row.iloc[0]),
            "max_date": str(row.iloc[1]),
            "row_count": int(row.iloc[2]),
        }

    # ── Factor fetching ─────────────────────────────────────────────

    def fetch_factor(
        self,
        factor_code: str,
        start: str = "20100101",
        end: str = "20261231",
    ) -> pd.DataFrame:
        """拉取因子值, 返回 wide DataFrame (index=date, columns=stock_code, values=factor_value)。"""
        if self.broker == "fz":
            return self._fetch_fz(factor_code, start, end)
        return self._fetch_mysql(factor_code, start, end)

    def _fetch_mysql(self, factor_code: str, start: str, end: str) -> pd.DataFrame:
        conn = self.connect()
        table, db, schema = self._resolve_factor(factor_code)
        date_col = schema["date_col"]
        stock_col = schema["stock_col"]
        stock_fmt = schema["stock_format"]
        qualified = f"{db}.{table}" if db else table

        if self.broker == "zxjt":
            value_col = factor_code.lower()
            if factor_code.lower() != factor_code:
                value_col = factor_code
        elif self.broker == "df":
            value_col = self._get_df_value_col(factor_code)
        else:
            value_col = schema.get("value_col", "factor_value")

        sql = (
            f"SELECT {date_col}, {stock_col}, {value_col} "
            f"FROM {qualified} "
            f"WHERE {date_col} >= '{start}' AND {date_col} <= '{end}' "
            f"AND {value_col} IS NOT NULL "
            f"ORDER BY {date_col}, {stock_col}"
        )
        logger.info("Fetching %s.%s [%s ~ %s]", self.broker, factor_code, start, end)
        raw = pd.read_sql(sql, conn)

        if raw.empty:
            return pd.DataFrame()

        raw.columns = ["date", "stock", "value"]
        raw["date"] = raw["date"].astype(str).str[:10].str.replace("-", "")
        raw["stock"] = raw["stock"].apply(lambda x: _normalize_stock_code(str(x), stock_fmt))
        raw = raw.dropna(subset=["stock"])
        raw = raw.drop_duplicates(["date", "stock"])

        raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
        wide = raw.pivot(index="date", columns="stock", values="value")
        wide.index.name = "trade_dt"
        logger.info(
            "Fetched %s.%s: %d dates × %d stocks",
            self.broker, factor_code, wide.shape[0], wide.shape[1],
        )
        return wide

    def _fetch_fz(self, factor_code: str, start: str, end: str) -> pd.DataFrame:
        """FZ 走 factor_reader SDK, 按日拉取后拼接为 wide DataFrame。"""
        reader = self.connect()
        trade_dates = self._get_trade_dates(start, end)
        logger.info("Fetching fz.%s [%s ~ %s] (%d dates)", factor_code, start, end, len(trade_dates))

        frames = []
        for dt in trade_dates:
            try:
                data = reader.read_factor(factor_code, trade_date=dt)
                if data is not None and len(data) > 0:
                    row = data.T.squeeze()
                    row.name = dt
                    frames.append(row)
            except Exception as e:
                logger.warning("fz.%s %s 失败: %s", factor_code, dt, e)

        if not frames:
            return pd.DataFrame()

        wide = pd.DataFrame(frames)
        wide.index.name = "trade_dt"
        logger.info("Fetched fz.%s: %d dates × %d stocks", factor_code, *wide.shape)
        return wide

    def _get_trade_dates(self, start: str, end: str) -> list[str]:
        """生成交易日列表 (简化版: 用 pandas 工作日近似)。"""
        dates = pd.bdate_range(start, end)
        return [d.strftime("%Y%m%d") for d in dates]

    # ── Internal helpers ────────────────────────────────────────────

    def _probe_gf_table(self, factor_code: str) -> str | None:
        """元表外的广发因子表探测 — 返回实际表名, 探不到返回 None。"""
        conn = self.connect()
        candidates = [factor_code, f"gf_factor_{factor_code}"]
        sql = (
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_name IN (%s)"
            % ("%s", ", ".join(["%s"] * len(candidates)))
        )
        with conn.cursor() as cur:
            cur.execute(sql, [self.cfg["db"], *candidates])
            hits = [r[0] for r in cur.fetchall()]
        for c in candidates:
            if c in hits:
                return c
        return None

    def _resolve_factor(self, factor_code: str) -> tuple[str, str | None, dict]:
        """解析因子代码 → (table_name, db_name, data_schema)。"""
        schema = self.cfg["data_schema"]

        if self.broker == "gf":
            factors = self.list_factors()
            match = factors[factors["factor_code"].str.upper() == factor_code.upper()]
            if match.empty:
                # 元表 gf_factor_info 不全 (实测 130 张因子表里 6 张缺说明, 含 4 张撤单表),
                # 元表 miss 时按 gf_factor_<code> 探测实表, 探到即可拉值 (只是没有 instruction)。
                table = self._probe_gf_table(factor_code)
                if table is None:
                    raise ValueError(f"GF 因子 {factor_code} 不存在 (元表与实表均未命中)")
                logger.warning(
                    "GF 因子 %s 不在元表 gf_factor_info 中, 按实表 %s 拉取 —— 无公式/方向说明",
                    factor_code, table,
                )
                return table, self.cfg["db"], schema
            row = match.iloc[0]
            return row["table_name"], row["db_name"], schema

        elif self.broker == "zxjt":
            factors = self.list_factors()
            match = factors[factors["factor_code"].str.lower() == factor_code.lower()]
            if match.empty:
                raise ValueError(f"ZXJT 因子 {factor_code} 不存在")
            row = match.iloc[0]
            return row["table_name"], row["db_name"], schema

        elif self.broker == "hy":
            table_name = factor_code.lower()
            return table_name, self.cfg["db"], schema

        elif self.broker == "df":
            fc_lower = factor_code.lower()
            field_map = self.cfg.get("field_map", {})
            if fc_lower not in field_map:
                raise ValueError(f"DF 因子 {factor_code} 不在 field_map 中")
            if fc_lower in ("scores_day", "scores_ms", "scores_l2"):
                table = "scores"
            else:
                table = fc_lower
            db = self.cfg.get("extra_db") if fc_lower == "scores_v3" else self.cfg["db"]
            return table, db, schema

        raise ValueError(f"不支持的 broker: {self.broker}")

    def _get_df_value_col(self, factor_code: str) -> str:
        field_map = self.cfg.get("field_map", {})
        return field_map.get(factor_code.lower(), "score")
