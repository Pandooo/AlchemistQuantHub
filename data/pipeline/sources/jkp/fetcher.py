"""JKP Global Factor Library 主题因子收益 raw 落地管线。

数据源: Jensen, Kelly & Pedersen (2023) Global Factor Data, https://jkpfactors.com
公开下载地址由官网 Data Download 页按 ``[country]_[theme]_[frequency]_[weight]`` 拼出
(见 ``DOWNLOAD_URL``), 单个 zip 内含一个同名 CSV 长表:
``location, name, freq, weighting, n_factors, date, ret``。

本管线只做源内确定性变换:
1. 下载 zip (或读取已下载的本地 zip), 记录 SHA-256 与官网 Last-Modified;
2. 校验 location / freq / weighting 与请求一致, (date, name) 唯一;
3. ``name`` 主题转列 → 每个交易日一行的宽表 (date + 主题列), 数值原样保留;
4. 按年分区原子写入 ``.data/raw/jkp/<dataset>/{year}.parquet`` + ``_manifest.json``;
5. 向统一状态库 raw_registry 注册数据集声明。

不做任何缩放、累计或缺失填充 (那是 matrix / 消费端的事)。
数据许可: CC BY-NC 4.0 (官网页脚), 使用需引用 JKP (2023, Journal of Finance 78(5))。

用法::

    .venv/bin/python3 -m data.pipeline.sources.jkp.fetcher \
        --country chn --theme all_themes --frequency daily --weight vw_cap
    # 已手工下载时
    .venv/bin/python3 -m data.pipeline.sources.jkp.fetcher --zip /path/to/file.zip
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from quant_core.runtime.paths import data_root

DOWNLOAD_URL = "https://data.jkpfactors.com/public/%5B{country}%5D_%5B{theme}%5D_%5B{frequency}%5D_%5B{weight}%5D.zip"
USER_AGENT = "Mozilla/5.0 (research client)"
EXPECTED_COLUMNS = ("location", "name", "freq", "weighting", "n_factors", "date", "ret")
THEMES_13 = (
    "accruals", "debt_issuance", "investment", "low_leverage", "low_risk", "momentum",
    "profit_growth", "profitability", "quality", "seasonality", "short_term_reversal",
    "size", "value",
)


def dataset_name(country: str, theme: str, frequency: str, weight: str) -> str:
    freq_tag = {"daily": "1d", "monthly": "1m"}[frequency]
    theme_tag = "theme" if theme == "all_themes" else theme
    return f"{country}_{theme_tag}_return_{freq_tag}_{weight}"


def _download(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310 — 固定 https 公开地址
        return resp.read(), resp.headers.get("Last-Modified", "")


def _read_zip(payload: bytes) -> tuple[pd.DataFrame, str]:
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(names) != 1:
            raise RuntimeError(f"zip 内应恰好 1 个 CSV, 实得 {names}")
        with zf.open(names[0]) as fh:
            return pd.read_csv(fh), names[0]


def to_wide(df: pd.DataFrame, *, country: str, frequency: str, weight: str,
            theme: str) -> pd.DataFrame:
    missing = set(EXPECTED_COLUMNS) - set(df.columns)
    if missing:
        raise RuntimeError(f"CSV 缺列 {sorted(missing)}")
    for col, want in (("location", country), ("freq", frequency), ("weighting", weight)):
        got = sorted(df[col].astype(str).unique())
        if got != [want]:
            raise RuntimeError(f"{col} 应全为 {want!r}, 实得 {got}")
    if theme == "all_themes":
        got_names = tuple(sorted(df["name"].astype(str).unique()))
        if got_names != THEMES_13:
            raise RuntimeError(f"all_themes 应恰为 13 个主题, 实得 {got_names}")
    df = df.assign(date=pd.to_datetime(df["date"]))
    if df.duplicated(["date", "name"]).any():
        raise RuntimeError("(date, name) 存在重复")
    wide = df.pivot(index="date", columns="name", values="ret").sort_index()
    wide.columns.name = None
    wide = wide.reset_index()
    wide["date"] = wide["date"].astype("datetime64[ns]")
    return wide


def _atomic_parquet(frame: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    frame.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def land(wide: pd.DataFrame, out_dir: Path, manifest: dict) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for year, part in wide.groupby(wide["date"].dt.year):
        path = out_dir / f"{int(year)}.parquet"
        _atomic_parquet(part.reset_index(drop=True), path)
        written.append(path)
    keep = {p.name for p in written}
    stale = sorted(p.name for p in out_dir.glob("*.parquet") if p.name not in keep)
    if stale:
        raise RuntimeError(f"目录内有本次未覆盖的分区, 拒绝静默保留: {stale}")
    tmp = out_dir / "_manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out_dir / "_manifest.json")
    return written


def register(name: str, columns: list[str]) -> str:
    from quant_core.state_index.registry_sync import upsert_raw_dataset

    spec = {
        "source": "jkp",
        "backend": "parquet",
        "cache_dir": f"jkp/{name}",
        "date_col": "date",
        "asset_col": "",
        "unique_key": ["date"],
        "table": f"jkp_{name}",
        "partition_pattern": "{year}.parquet",
        "fields": columns,
        "description": "JKP Global Factor Data 主题因子日收益 (多空, capped value weight) 宽表",
        "tags": ["factor_return", "jkp", "theme"],
    }
    return upsert_raw_dataset(f"jkp_{name}", spec)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--country", default="chn")
    ap.add_argument("--theme", default="all_themes")
    ap.add_argument("--frequency", default="daily", choices=("daily", "monthly"))
    ap.add_argument("--weight", default="vw_cap", choices=("vw_cap", "vw", "ew"))
    ap.add_argument("--zip", type=Path, default=None, help="已下载的本地 zip (不再联网)")
    ap.add_argument("--no-register", action="store_true")
    args = ap.parse_args(argv)

    url = DOWNLOAD_URL.format(country=args.country, theme=args.theme,
                              frequency=args.frequency, weight=args.weight)
    if args.zip is not None:
        payload, last_modified = args.zip.read_bytes(), ""
    else:
        payload, last_modified = _download(url)
    raw, csv_name = _read_zip(payload)
    wide = to_wide(raw, country=args.country, frequency=args.frequency,
                   weight=args.weight, theme=args.theme)
    name = dataset_name(args.country, args.theme, args.frequency, args.weight)
    out_dir = data_root() / "raw" / "jkp" / name
    manifest = {
        "dataset": f"jkp_{name}",
        "source_url": url,
        "csv_member": csv_name,
        "zip_sha256": hashlib.sha256(payload).hexdigest(),
        "zip_bytes": len(payload),
        "server_last_modified": last_modified,
        "landed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows_long": int(len(raw)),
        "rows_wide": int(len(wide)),
        "date_min": str(wide["date"].min().date()),
        "date_max": str(wide["date"].max().date()),
        "columns": [c for c in wide.columns if c != "date"],
        "license": "CC BY-NC 4.0 (jkpfactors.com)",
    }
    written = land(wide, out_dir, manifest)
    print(f"[jkp] {name}: {len(written)} 个年分区, {manifest['date_min']} ~ {manifest['date_max']}, "
          f"{manifest['rows_wide']} 行 → {out_dir}")
    if not args.no_register:
        print(f"[jkp] raw_registry: {register(name, manifest['columns'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
