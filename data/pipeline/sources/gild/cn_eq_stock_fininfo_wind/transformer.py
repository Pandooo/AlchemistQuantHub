"""gild_cn_eq_stock_fininfo_wind Transformer

管道语义:
  gild MRQ (原始聚源字段)
    ──[RENAME_FROM_GILD_MRQ]──→ wind MRQ (wind schema 字段名 + DERIVED 计算字段)
    ──[Q/TTM/YOY from MRQ]───→ 各口径衍生

核心设计:
  - 元数据列保留 gild 原名 (secucode, enddate, infopubldate 等) — PIT 核心
  - 业务字段按 mapping.yaml v1.3-verified 做重命名
  - DERIVED 字段按 formula 在管道内计算 (如 -interestincomefin, coalesce(a,b))
  - 附加便利字段: wind_code (600519.SH 格式), report_period (YYYYMMDD 字符串)
  - 保留 bulletintype (20/10/70/30) 全部事件

复用原 gild_cn_eq_stock_fininfo_x transformer 的 PIT event-list 计算:
  - Q_from_MRQ / TTM_from_MRQ / YOY 逻辑不变
  - field_types 改用本管道的 wind schema 版本 (field_types.yaml)
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

# 复用原管道的 PIT 计算核心
from data.pipeline.sources.gild.cn_eq_stock_fininfo_x import transformer as base_mod
from data.pipeline.base.cache_path import GILD_CACHE

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[4]
CACHE_ROOT = GILD_CACHE / "cn_eq_stock_fininfo_wind"
GILD_MRQ_ROOT = GILD_CACHE / "cn_eq_stock_fininfo"   # 原始 gild MRQ 根目录


class GildFininfoWindTransformer(base_mod.GildFininfoXTransformer):
    """gild → wind schema 衍生管道"""

    def __init__(self, config: dict[str, Any]) -> None:
        # 不调用 super().__init__() 因为路径不同, 手动初始化
        self.config = config
        self.datasets_cfg: dict[str, Any] = config.get("datasets", {})
        self.start_year = int(config["data_range"]["start_year"])
        self.end_year = int(config["data_range"]["end_year"])

        # 加载本管道的 mapping + field_types
        base_dir = Path(__file__).parent
        self.mapping = yaml.safe_load((base_dir / "mapping.yaml").read_text(encoding="utf-8"))
        self.wind_field_types = yaml.safe_load(
            (base_dir / "field_types.yaml").read_text(encoding="utf-8"))

        # 覆盖 base module 的 field_types 全局缓存 (使 _compute_q_from_mrq 等函数用 wind 分类)
        base_mod._field_types_cache = self.wind_field_types
        logger.info(f"wind field_types 已注入 base_mod (bs/is/cf: "
                    f"{len(self.wind_field_types['bs'])}/"
                    f"{len(self.wind_field_types['is'])}/"
                    f"{len(self.wind_field_types['cf'])})")

    # ── 扩展变换类型映射 ─────────────────────────────────────────────
    _TRANSFORM_MAP = {
        "RENAME_FROM_GILD_MRQ": "_run_rename_mrq",
        "Q_from_MRQ": "_run_q",
        "TTM_from_MRQ": "_run_ttm",
        "YOY": "_run_yoy",
    }

    def transform(self, dataset: str, year: int) -> list[dict[str, Any]]:
        ds_cfg = self.datasets_cfg[dataset]
        transform_name = ds_cfg["transform"]
        method_name = self._TRANSFORM_MAP.get(transform_name)
        if method_name is None:
            raise ValueError(f"未知变换类型: {transform_name}")
        return getattr(self, method_name)(dataset, year)

    # ── RENAME_FROM_GILD_MRQ: gild MRQ → wind MRQ ─────────────────
    def _run_rename_mrq(self, dataset: str, year: int) -> list[dict[str, Any]]:
        """从原始 gild MRQ 读取, 按 mapping.yaml 转换为 wind schema."""
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        gild_path = GILD_MRQ_ROOT / stmt / "MRQ" / f"{year}.parquet"
        if not gild_path.exists():
            logger.warning(f"gild MRQ 文件不存在: {gild_path}")
            return []

        df = pd.read_parquet(gild_path)
        if df.empty:
            return []

        # 只取合并报表 (ifmerged=1) - 与对齐验证口径一致
        df = df[df["ifmerged"] == 1].copy()
        if df.empty:
            return []

        result = self._rename_gild_to_wind(df, stmt)
        return [_make_record(dataset, ds_cfg["output_frequency"], year, result)]

    def _rename_gild_to_wind(self, df: pd.DataFrame, stmt: str) -> pd.DataFrame:
        """应用 mapping.yaml: rename 字段 + DERIVED 公式计算."""
        rename_cfg = self.mapping["reports"][stmt]["rename"]
        derived_cfg = self.mapping["reports"][stmt].get("derived", {})

        # 元数据列 (保留 gild 原名)
        meta_cols = [
            "secucode", "secumarket", "id", "infopubldate", "infosource",
            "bulletintype", "companycode", "enddate", "ifadjusted", "ifmerged",
            "accountingstandards", "enterprisetype",
        ]
        meta_cols = [c for c in meta_cols if c in df.columns]

        out = df[meta_cols].copy()

        # 附加便利字段 (wind 风格查询键)
        exch_map = {83: "SH", 90: "SZ", 89: "BJ"}
        out["wind_code"] = (df["secucode"].astype(str).str.zfill(6) + "."
                            + df["secumarket"].map(exch_map).fillna("ZZ"))
        out["report_period"] = df["enddate"].dt.strftime("%Y%m%d")

        # 业务字段 rename (gild_en → wind_en.lower()) — 源字段缺失时填 NaN, 保持 schema 稳定
        for wind_en, info in rename_cfg.items():
            gild_en = info["gild_en"]
            col = wind_en.lower()
            if gild_en in df.columns:
                out[col] = df[gild_en]
            else:
                out[col] = pd.Series(np.nan, index=df.index)

        # DERIVED 字段 (按 formula 计算)
        # 关键: 即使公式失败也要创建 NaN 列, 避免下游 TTM/YOY 索引失败
        for wind_en, info in derived_cfg.items():
            formula = info["formula"]
            col = wind_en.lower()
            try:
                val = _eval_formula(df, formula)
                out[col] = val
            except Exception as e:
                logger.warning(f"DERIVED {wind_en} 公式 {formula} 失败, 填 NaN: {e}")
                out[col] = pd.Series(np.nan, index=df.index)

        return out

    # ── 路径覆盖: 输出到 wind 缓存目录 ──────────────────────────────
    def _upstream_path(self, dataset: str, year: int) -> Path:
        """对 Q/TTM/YOY, 上游是本管道的 wind MRQ 输出."""
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        freq = ds_cfg["input_frequency"]
        # 对 RENAME_FROM_GILD_MRQ, 这个方法不会被调用 (用 _run_rename_mrq 自己定位路径)
        return CACHE_ROOT / stmt / freq / f"{year}.parquet"

    def _output_path(self, dataset: str, year: int) -> Path:
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        out_freq = ds_cfg["output_frequency"]
        return CACHE_ROOT / stmt / out_freq / f"{year}.parquet"

    # ── 依赖检查: 验证 gild MRQ 存在 ────────────────────────────────
    def check_upstream(self, dataset: str, year: int) -> bool:
        ds_cfg = self.datasets_cfg[dataset]
        transform = ds_cfg["transform"]
        if transform == "RENAME_FROM_GILD_MRQ":
            gild_path = GILD_MRQ_ROOT / ds_cfg["statement"] / "MRQ" / f"{year}.parquet"
            return gild_path.exists() and gild_path.stat().st_size > 0
        # Q/TTM/YOY 依赖 wind MRQ 或自己的上级口径
        return super().check_upstream(dataset, year)

    def _upstream_is_newer(self, dataset: str, year: int, output_path: Path) -> bool:
        """考虑 RENAME_FROM_GILD_MRQ 的上游是 gild 目录."""
        ds_cfg = self.datasets_cfg[dataset]
        transform = ds_cfg["transform"]
        if transform == "RENAME_FROM_GILD_MRQ":
            gild_path = GILD_MRQ_ROOT / ds_cfg["statement"] / "MRQ" / f"{year}.parquet"
            if gild_path.exists() and gild_path.stat().st_mtime > output_path.stat().st_mtime:
                return True
            return False
        return super()._upstream_is_newer(dataset, year, output_path)


# ── 工具 ──────────────────────────────────────────────────────────

def _make_record(dataset, frequency, year, data):
    return {"dataset": dataset, "frequency": frequency, "year": year, "data": data}


_COALESCE_RE = re.compile(r"coalesce\(([^)]+)\)")


def _eval_formula(df: pd.DataFrame, formula: str) -> pd.Series:
    """解析并执行简单的 DERIVED 公式; 字段缺失返回 NaN Series (不 raise)。

    支持:
      - `-fieldname`            符号翻转
      - `coalesce(a, b, c)`     多字段 fillna 链
      - `a + b` / `a - b`       简单算术
    """
    f = formula.strip()
    nan_series = pd.Series(np.nan, index=df.index)

    # coalesce(...)
    m = _COALESCE_RE.fullmatch(f)
    if m:
        cols = [c.strip() for c in m.group(1).split(",")]
        result = None
        for c in cols:
            if c not in df.columns:
                continue
            result = df[c].copy() if result is None else result.fillna(df[c])
        return result if result is not None else nan_series

    # 符号翻转 -fieldname
    if f.startswith("-") and " " not in f:
        col = f[1:]
        if col in df.columns:
            return -df[col]
        return nan_series

    # 简单 a + b / a - b (缺字段视为 0)
    if " + " in f:
        parts = [p.strip() for p in f.split(" + ")]
        result = None
        for p in parts:
            col = df[p].fillna(0) if p in df.columns else pd.Series(0, index=df.index)
            result = col if result is None else result + col
        return result if result is not None else nan_series
    if " - " in f:
        parts = [p.strip() for p in f.split(" - ")]
        if len(parts) == 2:
            a = df[parts[0]].fillna(0) if parts[0] in df.columns else pd.Series(0, index=df.index)
            b = df[parts[1]].fillna(0) if parts[1] in df.columns else pd.Series(0, index=df.index)
            return a - b

    # 无法解析: 返回 NaN 而非抛异常
    logger.warning(f"公式无法解析, 返回 NaN: {formula}")
    return nan_series
