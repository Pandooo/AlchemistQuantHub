"""云上直连只读数据源适配器（供 aliyun-data-build 构建标准数据，跳过已废弃的云上 private/raw）。

两个只读适配器：
1. ``PolarDBSource`` — 直连阿里云内网 PolarDB-PG（gild / gogoal / mkt 只读账号），
   内置写语句/DDL 拦截、default_transaction_read_only=on、statement_timeout 与按日期分块查询。
2. ``LakebaseFileSource`` — 直读 /lakebase/public/data/（如 minData/YYYYMMDD/*.parquet）
   与 /lakebase/public/raw/，支持命名发现、水位扫描与按日期批量加载。

遵循 P3：仅用于标准数据（matrix / pool / feature）构建与增量更新，严禁在 factor.py / strategy.py 中直接消费。
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from quant_core.runtime.paths import REPO_ROOT, lakebase_layout

_READONLY_SQL_HEAD = re.compile(r"^\s*(?:select|with|show|explain|table|values)\b", re.IGNORECASE)
_FORBIDDEN_SQL_TOKENS = re.compile(
    r"\b(?:insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|vacuum|merge|call|do)\b",
    re.IGNORECASE,
)
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
_DATE_DIR_RE = re.compile(r"^\d{8}$|^\d{4}-\d{2}-\d{2}$")

DB_ALIASES: dict[str, str] = {
    "gild": "gild_normal_quant",
    "gogoal": "gogoal_normal_quant",
    "mkt": "mkt_normal_quant",
}


def validate_readonly_sql(sql: str) -> None:
    """拒绝任何非只读/写/DDL 语句（最小客户端安全护栏，服务端只读角色为主防线）。"""
    stripped = sql.strip().rstrip(";")
    if not stripped:
        raise ValueError("SQL 不能为空")
    if ";" in stripped:
        raise ValueError("禁止多语句 SQL 拼接")
    if not _READONLY_SQL_HEAD.match(stripped):
        raise ValueError("仅允许只读查询语句 (SELECT/WITH/SHOW/EXPLAIN/TABLE/VALUES)")
    if _FORBIDDEN_SQL_TOKENS.search(stripped):
        raise ValueError("SQL 包含禁止的写入/DDL 关键词")


def _validate_ident(name: str, label: str = "identifier") -> str:
    if not _SAFE_IDENT_RE.match(name):
        raise ValueError(f"非法 {label}: {name!r}")
    return name


def _load_settings_pg(alias: str) -> dict[str, Any]:
    """从 config/settings.yaml#data_sources.<alias>.aliyun_pg 读取非硬编码连接配置。"""
    settings_path = REPO_ROOT / "config" / "settings.yaml"
    if not settings_path.is_file():
        return {}
    cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
    return dict((((cfg.get("data_sources") or {}).get(alias) or {}).get("aliyun_pg") or {}))


@dataclass(frozen=True)
class PolarDBConfig:
    alias: str
    host: str
    port: int
    dbname: str
    user: str
    password: str = ""
    sslmode: str = "disable"
    statement_timeout_ms: int = 300_000
    connect_timeout_s: int = 10

    def conninfo_kwargs(self) -> dict[str, Any]:
        """构造 psycopg 连接参数（强制只读会话 + 超时）。"""
        opts = (
            f"-c default_transaction_read_only=on "
            f"-c statement_timeout={int(self.statement_timeout_ms)} "
            f"-c lock_timeout=5000"
        )
        kw: dict[str, Any] = {
            "host": self.host,
            "port": int(self.port),
            "dbname": self.dbname,
            "user": self.user,
            "sslmode": self.sslmode,
            "connect_timeout": int(self.connect_timeout_s),
            "options": opts,
        }
        if self.password:
            kw["password"] = self.password
        return kw


class PolarDBSource:
    """阿里云内网 PolarDB 只读数据源适配器（供标准数据构建直接取数）。"""

    def __init__(self, config: PolarDBConfig) -> None:
        self.config = config

    @classmethod
    def from_settings(
        cls,
        alias: str,
        *,
        user: str | None = None,
        password: str | None = None,
        statement_timeout_ms: int = 300_000,
    ) -> "PolarDBSource":
        layout_pg = (lakebase_layout().get("polardb") or {})
        cfg_pg = _load_settings_pg(alias)
        env_prefix = f"AQH_POLARDB_{alias.upper()}"

        dbname = str(
            cfg_pg.get("database")
            or cfg_pg.get("dbname")
            or (layout_pg.get("databases") or {}).get(alias)
            or DB_ALIASES.get(alias)
            or alias
        )
        host = str(
            os.environ.get(f"{env_prefix}_HOST")
            or cfg_pg.get("host")
            or layout_pg.get("host")
            or "pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com"
        )
        port = int(
            os.environ.get(f"{env_prefix}_PORT")
            or cfg_pg.get("port")
            or layout_pg.get("port")
            or 1521
        )
        resolved_user = str(
            user
            or os.environ.get(f"{env_prefix}_USER")
            or cfg_pg.get("user")
            or f"{alias}_readuser"
        )
        resolved_password = str(
            password
            if password is not None
            else (
                os.environ.get(f"{env_prefix}_PASSWORD")
                or os.environ.get("AQH_DB_PASSWORD")
                or cfg_pg.get("password")
                or ""
            )
        )
        sslmode = str(cfg_pg.get("sslmode") or layout_pg.get("sslmode") or "disable")
        return cls(
            PolarDBConfig(
                alias=alias,
                host=host,
                port=port,
                dbname=dbname,
                user=resolved_user,
                password=resolved_password,
                sslmode=sslmode,
                statement_timeout_ms=statement_timeout_ms,
            )
        )

    def _connect(self):
        try:
            import psycopg  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("需要安装 psycopg (v3) 才能直连 PolarDB") from exc
        conn = psycopg.connect(**self.config.conninfo_kwargs())
        conn.read_only = True
        return conn

    def query_df(self, sql: str, params: Sequence[Any] | dict[str, Any] | None = None) -> pd.DataFrame:
        """执行单条只读 SQL 并立即释放连接。"""
        validate_readonly_sql(sql)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                cols = [desc.name for desc in (cur.description or ())]
                rows = cur.fetchall()
        return pd.DataFrame(rows, columns=cols)

    def table_watermark(self, table: str, date_col: str) -> pd.Timestamp | None:
        """查询目标表指定日期列的最新业务水位（用于增量构建判断）。"""
        t = _validate_ident(table, "table")
        c = _validate_ident(date_col, "date_col")
        df = self.query_df(f"SELECT MAX({c}) AS max_dt FROM {t}")
        if df.empty or pd.isna(df.iloc[0, 0]):
            return None
        return pd.Timestamp(df.iloc[0, 0])

    def iter_date_chunks(
        self,
        table: str,
        *,
        columns: Sequence[str],
        date_col: str,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        freq: str = "YS",
        extra_where: str = "",
    ) -> Iterator[pd.DataFrame]:
        """按日期窗口（默认按年）分块拉取只读数据，避免单次大表扫爆内存或超时。"""
        t = _validate_ident(table, "table")
        c = _validate_ident(date_col, "date_col")
        col_sql = ", ".join(_validate_ident(col, "column") for col in columns)
        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)
        boundaries = list(pd.date_range(start_ts, end_ts, freq=freq))
        if not boundaries or boundaries[0] > start_ts:
            boundaries.insert(0, start_ts)
        for idx, lo in enumerate(boundaries):
            hi = (boundaries[idx + 1] - pd.Timedelta(days=1)) if idx + 1 < len(boundaries) else end_ts
            hi = min(hi, end_ts)
            where = f"{c} >= %s AND {c} <= %s"
            if extra_where.strip():
                where = f"({where}) AND ({extra_where.strip()})"
            sql = f"SELECT {col_sql} FROM {t} WHERE {where}"
            df = self.query_df(sql, (lo.strftime("%Y-%m-%d"), hi.strftime("%Y-%m-%d")))
            if not df.empty:
                yield df


class LakebaseFileSource:
    """云上 /lakebase/public/data/ 与 /lakebase/public/raw/ 只读文件数据源适配器。

    典型结构：
      /lakebase/public/data/minData/YYYYMMDD/<SH|SZxxxxxx>.parquet
      /lakebase/public/raw/gild/<dataset>/*.parquet
    """

    def __init__(self, dataset_root: str | Path) -> None:
        self.dataset_root = Path(dataset_root)

    @classmethod
    def from_public_data(cls, sub_path: str) -> "LakebaseFileSource":
        layout = lakebase_layout()
        return cls(Path(layout["public"]["data"]) / sub_path)

    @classmethod
    def from_public_raw(cls, sub_path: str) -> "LakebaseFileSource":
        layout = lakebase_layout()
        return cls(Path(layout["public"]["raw"]) / sub_path)

    def exists(self) -> bool:
        return self.dataset_root.exists()

    def list_dates(
        self,
        *,
        start: str | pd.Timestamp | None = None,
        end: str | pd.Timestamp | None = None,
    ) -> list[str]:
        """列出按日期分目录存储（YYYYMMDD 或 YYYY-MM-DD）的有序日期清单。"""
        if not self.dataset_root.is_dir():
            return []
        lo = pd.Timestamp(start) if start is not None else None
        hi = pd.Timestamp(end) if end is not None else None
        out: list[tuple[pd.Timestamp, str]] = []
        for entry in self.dataset_root.iterdir():
            if not entry.is_dir() or not _DATE_DIR_RE.match(entry.name):
                continue
            ts = pd.Timestamp(entry.name)
            if lo is not None and ts < lo:
                continue
            if hi is not None and ts > hi:
                continue
            out.append((ts, entry.name))
        out.sort(key=lambda x: x[0])
        return [name for _, name in out]

    def watermark(self) -> pd.Timestamp | None:
        """返回日期分目录或单层 parquet 文件的最新日期水位。"""
        dates = self.list_dates()
        if dates:
            return pd.Timestamp(dates[-1])
        if not self.dataset_root.is_dir():
            return None
        dated_files = [
            p.stem for p in self.dataset_root.glob("*.parquet") if _DATE_DIR_RE.match(p.stem)
        ]
        return pd.Timestamp(max(dated_files)) if dated_files else None

    def day_files(self, day: str, *, symbols: Sequence[str] | None = None) -> list[Path]:
        """返回指定日期目录下的 parquet 文件列表（可按 symbol stem 过滤）。"""
        day_dir = self.dataset_root / day
        if not day_dir.is_dir():
            return []
        if symbols is None:
            return sorted(day_dir.glob("*.parquet"))
        wanted = {str(s) for s in symbols}
        return sorted(p for p in day_dir.glob("*.parquet") if p.stem in wanted)

    def load_day(
        self,
        day: str,
        *,
        symbols: Sequence[str] | None = None,
        columns: Sequence[str] | None = None,
        add_symbol_col: bool = True,
    ) -> pd.DataFrame:
        """加载单个交易日目录的全部或指定标的 parquet 并合并返回。"""
        files = self.day_files(day, symbols=symbols)
        if not files:
            return pd.DataFrame()
        frames: list[pd.DataFrame] = []
        for fp in files:
            df = pd.read_parquet(fp, columns=list(columns) if columns else None)
            if add_symbol_col and "symbol" not in df.columns:
                df = df.copy()
                df["symbol"] = fp.stem
            frames.append(df)
        return pd.concat(frames, ignore_index=True)

    def iter_days(
        self,
        *,
        start: str | pd.Timestamp | None = None,
        end: str | pd.Timestamp | None = None,
        symbols: Sequence[str] | None = None,
        columns: Sequence[str] | None = None,
    ) -> Iterator[tuple[str, pd.DataFrame]]:
        """按日期顺序迭代读取，适配增量/分批标准数据构建。"""
        for day in self.list_dates(start=start, end=end):
            df = self.load_day(day, symbols=symbols, columns=columns)
            if not df.empty:
                yield day, df
