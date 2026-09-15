#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ruff: noqa: UP009
"""MAC 研究平台报告库一键导出脚本（自包含、独立连接配置）。

此脚本只访问 MAC 数据库，不复用 MKT Oracle 的连接串或数据集注册。
Oracle → 独立 parquet 分片（zstd）→ tar.gz → ≤48MB 邮件分片。

连接配置优先级：
1. `--config /path/to/mac_export_config.json`
2. `MAC_EXPORT_CONFIG=/path/to/config.json`
3. `MAC_ORACLE_CONN_STR`
4. `MAC_ORACLE_USER/PASSWORD/HOST/PORT/SERVICE_NAME`（或 `SID`）

配置文件参考同目录 `mac_export_config.example.json`。实际密码不得提交仓库。

依赖：
    pip install oracledb sqlalchemy pandas pyarrow

用法：
    python3 mac_export.py --list
    python3 mac_export.py --dry-run
    python3 mac_export.py --config ./mac_export_config.json
    python3 mac_export.py --config ./mac_export_config.json \
        --mode incremental --since 2026-07-25T00:00:00 \
        --until 2026-07-26T00:00:00
    python3 mac_export.py --only mac_article mac_article_body
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tarfile
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_OUTPUT_DIR = Path("./mac_packages")
DEFAULT_STAGING_DIR = Path("./mac_staging")
DEFAULT_MAX_MB = 48
TIMESTAMP_COL_NAMES = {"V_CREATE_TIME", "V_PUBLISH_TIME", "V_UPDATE_TIME"}


def _mac_published_predicate(alias: str) -> str:
    """正式发布根节点过滤；脏数值保守不命中。"""
    prefix = f"{alias}." if alias else ""
    return f"""
{prefix}V_VISIBLE = '1'
AND CASE
      WHEN REGEXP_LIKE(TRIM({prefix}V_VALID_ID), '^[0-9]+$')
      THEN TO_NUMBER(TRIM({prefix}V_VALID_ID))
    END >= 7
AND CASE
      WHEN REGEXP_LIKE(TRIM({prefix}V_LEVEL_ID), '^[0-9]+$')
      THEN TO_NUMBER(TRIM({prefix}V_LEVEL_ID))
    END <= 4""".strip()


def _normalize_boundary(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def _update_window_predicate(
    expression: str, since: str | None, until: str | None
) -> str:
    if not since or not until:
        return "1 = 1"
    since_text = _normalize_boundary(since)
    until_text = _normalize_boundary(until)
    if since_text >= until_text:
        raise ValueError("MAC incremental 要求 --since < --until")
    compact = (
        f"REGEXP_REPLACE(TRIM({expression}), '[^0-9]', '')"
    )
    parsed = f"""CASE
      WHEN LENGTH({compact}) = 14
      THEN TO_TIMESTAMP({compact}, 'YYYYMMDDHH24MISS')
      WHEN LENGTH({compact}) = 8
      THEN TO_TIMESTAMP({compact}, 'YYYYMMDD')
    END"""
    return f"""({parsed}) >= TO_TIMESTAMP(
  '{since_text}', 'YYYY-MM-DD HH24:MI:SS'
)
AND ({parsed}) < TO_TIMESTAMP(
  '{until_text}', 'YYYY-MM-DD HH24:MI:SS'
)"""


def _sql_mac_article(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT A.*
FROM MAC.T_MAC_APP_ARTICLE A
WHERE {_update_window_predicate("A.V_UPDATE_TIME", since, until)}
ORDER BY A.V_ID"""


def _sql_mac_article_body(
    since: str | None = None, until: str | None = None
) -> str:
    window = "1 = 1"
    if since and until:
        article_window = _update_window_predicate(
            "A.V_UPDATE_TIME", since, until
        )
        window = f"""EXISTS (
    SELECT 1
    FROM MAC.T_MAC_APP_ARTICLE A
    WHERE A.V_ID = B.V_ARTICLE_ID
      AND {article_window}
)"""
    return f"""
SELECT B.*
FROM MAC.T_MAC_APP_ARTICLE_BODY B
WHERE {window}
ORDER BY B.V_ARTICLE_ID, NVL(B.V_ORDER, '0'), B.V_COMPONENT_ID"""


def _sql_mac_report(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT R.*
FROM MAC.T_MAC_APP_REPORT R
WHERE {_mac_published_predicate("R")}
  AND {_update_window_predicate("R.V_UPDATE_TIME", since, until)}
ORDER BY R.V_PUBLISH_TIME, R.V_ID"""


def _sql_mac_structure(
    since: str | None = None, until: str | None = None
) -> str:
    """导出完整 ItemStructure，保留已发布报告的历史/孤立结构线索。"""
    return f"""
SELECT S.*
FROM MAC.T_MAC_APP_ITEM_STRUCTURE S
WHERE {_update_window_predicate("S.V_UPDATE_TIME", since, until)}
ORDER BY S.V_PARENT_ID, NVL(S.V_INDEX, '0'), S.V_ID"""


def _sql_mac_component(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT C.*
FROM MAC.T_MAC_APP_COMPONENT C
WHERE {_update_window_predicate("C.V_UPDATE_TIME", since, until)}
ORDER BY C.V_ID"""


def _sql_mac_text(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT T.*
FROM MAC.T_MAC_APP_TEXT T
WHERE {_update_window_predicate("T.V_UPDATE_TIME", since, until)}
ORDER BY T.V_ID"""


def _sql_mac_chart(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT C.*
FROM MAC.T_MAC_APP_CHART C
WHERE {_update_window_predicate("C.V_UPDATE_TIME", since, until)}
ORDER BY C.V_ID"""


def _sql_mac_chart_custom(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT C.*
FROM MAC.T_MAC_APP_CHART_CUSTOM C
WHERE {_update_window_predicate("C.V_UPDATE_TIME", since, until)}
ORDER BY C.V_ID"""


def _sql_mac_filter(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT F.*
FROM MAC.T_MAC_APP_FILTER F
WHERE {_update_window_predicate("F.V_UPDATE_TIME", since, until)}
ORDER BY F.V_ID"""


def _sql_mac_filter_control(
    since: str | None = None, until: str | None = None
) -> str:
    window = "1 = 1"
    if since and until:
        filter_window = _update_window_predicate(
            "F.V_UPDATE_TIME", since, until
        )
        control_window = _update_window_predicate(
            "C.V_UPDATE_TIME", since, until
        )
        window = f"""(
  EXISTS (
    SELECT 1 FROM MAC.T_MAC_APP_FILTER F
    WHERE F.V_ID = FC.V_FILTER_ID AND {filter_window}
  )
  OR EXISTS (
    SELECT 1 FROM MAC.T_MAC_APP_CONTROL C
    WHERE C.V_ID = FC.V_CONTROL_ID AND {control_window}
  )
)"""
    return f"""
SELECT FC.*
FROM MAC.T_MAC_APP_FILTER_CONTROL FC
WHERE {window}
ORDER BY FC.V_FILTER_ID, NVL(FC.V_ORDER, '0'), FC.V_CONTROL_ID"""


def _sql_mac_control(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT C.*
FROM MAC.T_MAC_APP_CONTROL C
WHERE {_update_window_predicate("C.V_UPDATE_TIME", since, until)}
ORDER BY C.V_ID"""


def _sql_mac_topic(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT T.*
FROM MAC.T_MAC_APP_TOPIC T
WHERE {_update_window_predicate("T.V_UPDATE_TIME", since, until)}
ORDER BY T.V_ID"""


def _sql_mac_topic_item(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT TI.*
FROM MAC.T_MAC_APP_TOPIC_ITEM TI
WHERE {_update_window_predicate("TI.V_UPDATE_TIME", since, until)}
ORDER BY TI.V_TOPIC_ID, NVL(TI.V_PRIORITY, '0'), TI.V_APP_ID, TI.V_ITEM_ID"""


def _sql_mac_image(
    since: str | None = None, until: str | None = None
) -> str:
    return f"""
SELECT I.*
FROM MAC.T_MAC_APP_IMAGE I
WHERE {_update_window_predicate("I.V_UPDATE_TIME", since, until)}
ORDER BY I.V_ID"""


DATASETS: dict[str, dict[str, Any]] = {
    "mac_article": {
        "desc": "完整 Word Article 表（正式根 + 历史/内容支持行）",
        "source_table": "MAC.T_MAC_APP_ARTICLE",
        "sql_fn": _sql_mac_article,
        "path": "mac/article",
        "merge_key": ["v_id"],
        "chunksize": 50_000,
        "min_rows": 1,
    },
    "mac_article_body": {
        "desc": "完整 Article Body→Component 连接件",
        "source_table": "MAC.T_MAC_APP_ARTICLE_BODY",
        "sql_fn": _sql_mac_article_body,
        "path": "mac/article_body",
        "merge_key": ["v_article_id", "v_component_id"],
        "chunksize": 100_000,
        "min_rows": 1,
    },
    "mac_report": {
        "desc": "正式发布 PPT Report 根节点",
        "source_table": "MAC.T_MAC_APP_REPORT",
        "sql_fn": _sql_mac_report,
        "path": "mac/report",
        "merge_key": ["v_id"],
        "chunksize": 50_000,
        "min_rows": 1,
    },
    "mac_structure": {
        "desc": "完整 ItemStructure 表（含历史/孤立结构线索）",
        "source_table": "MAC.T_MAC_APP_ITEM_STRUCTURE",
        "sql_fn": _sql_mac_structure,
        "path": "mac/structure",
        "merge_key": ["v_id"],
        "chunksize": 100_000,
        "min_rows": 1,
    },
    "mac_component": {
        "desc": "Component 关节表全量",
        "source_table": "MAC.T_MAC_APP_COMPONENT",
        "sql_fn": _sql_mac_component,
        "path": "mac/component",
        "merge_key": ["v_id"],
        "chunksize": 100_000,
        "min_rows": 1,
    },
    "mac_text": {
        "desc": "Text 全量（V_CONTENT base64 CLOB）",
        "source_table": "MAC.T_MAC_APP_TEXT",
        "sql_fn": _sql_mac_text,
        "path": "mac/text",
        "merge_key": ["v_id"],
        "chunksize": 5_000,
        "min_rows": 1,
    },
    "mac_chart": {
        "desc": "Chart 全量（source/visualization/filter CLOB）",
        "source_table": "MAC.T_MAC_APP_CHART",
        "sql_fn": _sql_mac_chart,
        "path": "mac/chart",
        "merge_key": ["v_id"],
        "chunksize": 5_000,
        "min_rows": 1,
    },
    "mac_chart_custom": {
        "desc": "CustomChart 镜像图表全量",
        "source_table": "MAC.T_MAC_APP_CHART_CUSTOM",
        "sql_fn": _sql_mac_chart_custom,
        "path": "mac/chart_custom",
        "merge_key": ["v_id"],
        "chunksize": 5_000,
        "min_rows": 1,
    },
    "mac_filter": {
        "desc": "Chart Filter 全量",
        "source_table": "MAC.T_MAC_APP_FILTER",
        "sql_fn": _sql_mac_filter,
        "path": "mac/filter",
        "merge_key": ["v_id"],
        "chunksize": 100_000,
        "min_rows": 1,
    },
    "mac_filter_control": {
        "desc": "Filter→Control 连接件全量",
        "source_table": "MAC.T_MAC_APP_FILTER_CONTROL",
        "sql_fn": _sql_mac_filter_control,
        "path": "mac/filter_control",
        "merge_key": ["v_filter_id", "v_control_id"],
        "chunksize": 100_000,
        "min_rows": 1,
    },
    "mac_control": {
        "desc": "Chart Control 全量",
        "source_table": "MAC.T_MAC_APP_CONTROL",
        "sql_fn": _sql_mac_control,
        "path": "mac/control",
        "merge_key": ["v_id"],
        "chunksize": 10_000,
        "min_rows": 1,
    },
    "mac_topic": {
        "desc": "Article/Report Topic 分类实例全量",
        "source_table": "MAC.T_MAC_APP_TOPIC",
        "sql_fn": _sql_mac_topic,
        "path": "mac/topic",
        "merge_key": ["v_id"],
        "chunksize": 10_000,
        "min_rows": 1,
    },
    "mac_topic_item": {
        "desc": "Topic→Article/Report 反向成员关系全量",
        "source_table": "MAC.T_MAC_APP_TOPIC_ITEM",
        "sql_fn": _sql_mac_topic_item,
        "path": "mac/topic_item",
        "merge_key": ["v_topic_id", "v_item_id", "v_app_id"],
        "chunksize": 100_000,
        "min_rows": 1,
    },
    "mac_image": {
        "desc": "Image Oracle 原始字段（静态文件由 mac_static_export 独立搬运）",
        "source_table": "MAC.T_MAC_APP_IMAGE",
        "sql_fn": _sql_mac_image,
        "path": "mac/image",
        "merge_key": ["v_id"],
        "chunksize": 2_000,
        "min_rows": 1,
    },
}


def _read_json_config(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    if not path.exists():
        raise FileNotFoundError(f"MAC 配置文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("MAC 配置文件顶层必须是 JSON object")
    return data


def resolve_connection_config(config_path: Path | None = None) -> dict[str, Any]:
    """合并 JSON 与环境变量，实际连接前再校验完整性。"""
    if config_path is None and os.environ.get("MAC_EXPORT_CONFIG"):
        config_path = Path(os.environ["MAC_EXPORT_CONFIG"]).expanduser()
    config = _read_json_config(config_path)
    env_map = {
        "conn_str": "MAC_ORACLE_CONN_STR",
        "user": "MAC_ORACLE_USER",
        "password": "MAC_ORACLE_PASSWORD",
        "host": "MAC_ORACLE_HOST",
        "port": "MAC_ORACLE_PORT",
        "service_name": "MAC_ORACLE_SERVICE_NAME",
        "sid": "MAC_ORACLE_SID",
        "oracle_client_dir": "MAC_ORACLE_CLIENT_DIR",
    }
    for key, env_name in env_map.items():
        if os.environ.get(env_name) and not config.get(key):
            config[key] = os.environ[env_name]
    config["port"] = int(config.get("port") or 1521)
    return config


def validate_connection_config(config: dict[str, Any]) -> None:
    if config.get("conn_str"):
        return
    missing = [
        key
        for key in ("user", "password", "host")
        if not str(config.get(key) or "").strip()
    ]
    if not config.get("service_name") and not config.get("sid"):
        missing.append("service_name_or_sid")
    if missing:
        raise ValueError(
            "MAC 连接配置不完整，缺少 "
            f"{missing}。使用 --config 或 MAC_ORACLE_* 环境变量。"
        )


def connection_descriptor(config: dict[str, Any]) -> str:
    if config.get("conn_str"):
        return "MAC Oracle (configured conn_str)"
    service = config.get("service_name") or config.get("sid")
    return f"MAC Oracle ({config.get('host')}:{config.get('port')}/{service})"


def create_mac_engine(config: dict[str, Any]) -> Any:
    """创建 MAC 专属 SQLAlchemy engine，不读取任何 MKT 连接常量。"""
    validate_connection_config(config)
    import oracledb
    from sqlalchemy import URL, create_engine, text

    if hasattr(oracledb, "defaults"):
        oracledb.defaults.fetch_lobs = False
    client_dir = config.get("oracle_client_dir")
    if client_dir:
        oracledb.init_oracle_client(lib_dir=str(client_dir))

    if config.get("conn_str"):
        engine = create_engine(str(config["conn_str"]), pool_size=1)
    else:
        service_name = config.get("service_name")
        sid = config.get("sid")
        url = URL.create(
            "oracle+oracledb",
            username=str(config["user"]),
            password=str(config["password"]),
            host=str(config["host"]),
            port=int(config["port"]),
            database=str(sid) if sid else None,
            query={"service_name": str(service_name)} if service_name else {},
        )
        engine = create_engine(url, pool_size=1)
    with engine.connect() as connection:
        connection.execute(text("SELECT 1 FROM DUAL"))
    return engine


def _convert_timestamps(frame: pd.DataFrame) -> pd.DataFrame:
    for column in frame.columns:
        if column.upper() not in TIMESTAMP_COL_NAMES or frame[column].dtype != object:
            continue
        raw = frame[column].astype("string").str.strip()
        compact = raw.str.replace(r"[^0-9]", "", regex=True)
        timestamp = pd.to_datetime(
            compact, format="%Y%m%d%H%M%S", errors="coerce"
        )
        date_only = pd.to_datetime(compact, format="%Y%m%d", errors="coerce")
        frame[column] = timestamp.fillna(date_only)
    return frame


def _post_process(frame: pd.DataFrame) -> pd.DataFrame:
    frame.columns = [str(column).lower() for column in frame.columns]
    frame = _convert_timestamps(frame)
    if frame.columns.duplicated().any():
        frame = frame.loc[:, ~frame.columns.duplicated()]
    return frame


def _save_parquet(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(
        path,
        engine="pyarrow",
        compression="zstd",
        index=False,
    )


def export_snapshot_sharded(
    engine: Any,
    key: str,
    dataset: dict[str, Any],
    staging: Path,
    dry_run: bool = False,
    *,
    since: str | None = None,
    until: str | None = None,
    allow_empty: bool = False,
) -> tuple[list[tuple[str, int]], list[tuple[str, str, str]]]:
    """按查询 chunk 写独立 parquet，容纳 CLOB 批次间 null/string schema 差异。"""
    sql = (
        dataset["sql_fn"](since, until)
        if since and until
        else dataset["sql_fn"]()
    )
    rel_dir = str(dataset["path"]).rstrip("/")
    out_dir = staging / rel_dir
    chunksize = int(dataset.get("chunksize", 50_000))
    min_rows = int(dataset.get("min_rows", 1))
    if dry_run:
        print(f"  [DRY-RUN] sharded snapshot (chunksize={chunksize}):")
        print(f"    {sql.strip()[:800]}...")
        return [(f"{rel_dir}/part_XXXXX.parquet", 0)], []

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    results: list[tuple[str, int]] = []
    total_rows = 0
    try:
        for part_no, chunk in enumerate(
            pd.read_sql(sql, engine, chunksize=chunksize)
        ):
            if chunk.empty:
                continue
            chunk = _post_process(chunk)
            filename = f"part_{part_no:05d}.parquet"
            out_path = out_dir / filename
            temporary = out_path.with_suffix(".parquet.tmp")
            _save_parquet(chunk, temporary)
            temporary.replace(out_path)
            rel_path = f"{rel_dir}/{filename}"
            results.append((rel_path, len(chunk)))
            total_rows += len(chunk)
            print(f"  part {part_no:05d}: {len(chunk):,}行", flush=True)
    except Exception:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    if total_rows < min_rows and not allow_empty:
        shutil.rmtree(out_dir, ignore_errors=True)
        return [], [("snapshot", rel_dir, f"rows={total_rows}<{min_rows}")]
    size_mb = (
        sum((staging / rel_path).stat().st_size for rel_path, _ in results)
        / 1024
        / 1024
    )
    print(
        f"  sharded snapshot {total_rows:,}行 {len(results)}片 "
        f"{size_mb:.1f}MB ({time.time() - started:.1f}s) ✓"
    )
    return results, []


def _file_digest(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def create_manifest(
    staging: Path,
    file_results: list[tuple[str, int]],
    targets: list[str],
    *,
    source: str,
    export_mode: str = "full",
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "schema_version": "raw_export_manifest.v5",
        "package_kind": "mac",
        "export_mode": export_mode,
        "incremental": export_mode == "incremental",
        "since": since,
        "until": until,
        "export_time": datetime.now(UTC).isoformat(),
        "source": source,
        "tables": {key: DATASETS[key]["source_table"] for key in targets},
        "datasets_exported": targets,
        "datasets": {
            key: {"files": 0, "rows": 0, "size": 0} for key in targets
        },
        "files": [],
        "total_rows": 0,
        "total_size": 0,
    }
    for rel_path, rows in file_results:
        full_path = staging / rel_path
        size = full_path.stat().st_size
        dataset_key = next(
            (
                key
                for key in targets
                if rel_path.startswith(f"{DATASETS[key]['path'].rstrip('/')}/")
            ),
            rel_path,
        )
        stats = manifest["datasets"][dataset_key]
        stats["files"] += 1
        stats["rows"] += rows
        stats["size"] += size
        manifest["files"].append(
            {
                "path": rel_path,
                "size": size,
                "rows": rows,
                "kind": "parquet",
                "md5": _file_digest(full_path, "md5"),
            }
        )
        manifest["total_rows"] += rows
        manifest["total_size"] += size
    (staging / "manifest.json").write_bytes(
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    )
    return manifest


def package_and_split(
    staging: Path, output: Path, max_bytes: int
) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    tar_path = output / "mac_export.tar.gz"
    print("\n[打包] 创建 mac_export.tar.gz...", end="", flush=True)
    started = time.time()
    with tarfile.open(tar_path, "w:gz", compresslevel=9) as archive:
        archive.add(str(staging), arcname="mac_export")
    total_size = tar_path.stat().st_size
    print(f" {total_size / 1024 / 1024:.1f} MB ({time.time()-started:.1f}s)")
    if total_size <= max_bytes:
        return [tar_path]
    parts: list[Path] = []
    with tar_path.open("rb") as source:
        part_no = 1
        while chunk := source.read(max_bytes):
            part = output / f"mac_export.part{part_no:03d}.bin"
            part.write_bytes(chunk)
            parts.append(part)
            part_no += 1
    tar_path.unlink()
    return parts


def _select_targets(
    only: list[str] | None, exclude: list[str] | None
) -> list[str]:
    if only:
        invalid = sorted(set(only) - set(DATASETS))
        if invalid:
            raise ValueError(f"未知 MAC 数据集: {invalid}")
        targets = list(dict.fromkeys(only))
    else:
        targets = list(DATASETS)
    if exclude:
        targets = [target for target in targets if target not in set(exclude)]
    if not targets:
        raise ValueError("没有需要导出的 MAC 数据集")
    return targets


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MAC 研究平台报告库独立导出")
    parser.add_argument("--list", action="store_true", help="列出可用数据集")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集")
    parser.add_argument("--exclude", nargs="+", help="排除指定数据集")
    parser.add_argument("--config", type=Path, help="MAC 独立 JSON 连接配置")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    parser.add_argument("--max-mb", type=int, default=DEFAULT_MAX_MB)
    parser.add_argument(
        "--mode",
        choices=("full", "incremental"),
        default="full",
        help="full 全量快照；incremental 按更新时间窗口导出",
    )
    parser.add_argument(
        "-i", "--incremental", type=int, nargs="?", const=10, metavar="N",
        help="增量模式的简写: 取最近 N 个**交易日** (默认 10) 作为窗口, 自动置 "
             "--mode incremental 并算出 --since/--until。"
             "★ MAC 是研究报告库, 库里没有交易日历 —— N 个交易日按 ceil(N*7/5)+5 个"
             "自然日向上折算, 宁可多覆盖 (窗口重叠只是重复搬运, 少覆盖是漏报告)。")
    parser.add_argument("--since", help="增量窗口起点（含），ISO 时间")
    parser.add_argument("--until", help="增量窗口终点（不含），ISO 时间")
    parser.add_argument("--dry-run", action="store_true", help="仅打印 SQL，不读取配置、不连库")
    parser.add_argument("--keep-staging", action="store_true", help="成功后保留 staging")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.list:
        print("\n可用 MAC 数据集:\n")
        for key, dataset in DATASETS.items():
            print(f"  {key:20s} {dataset['desc']}")
        return 0
    if args.max_mb <= 0:
        raise ValueError("--max-mb 必须 > 0")
    if args.incremental is not None:
        if args.incremental <= 0:
            raise ValueError("-i/--incremental 要求正整数个交易日")
        days = -(-args.incremental * 7 // 5) + 5
        now = datetime.now().replace(microsecond=0)
        args.mode = "incremental"
        args.until = args.until or now.isoformat(sep="T")
        args.since = args.since or (now - timedelta(days=days)).replace(
            hour=0, minute=0, second=0).isoformat(sep="T")
        print(f"[增量] {args.incremental} 个交易日 → {days} 个自然日 "
              f"(MAC 库无交易日历, 向上放宽) → 窗口 [{args.since}, {args.until})")
    if args.mode == "incremental":
        if not args.since or not args.until:
            raise ValueError("incremental 模式必须同时提供 --since 与 --until")
        _update_window_predicate("V_UPDATE_TIME", args.since, args.until)
    elif args.since or args.until:
        raise ValueError("--since/--until 只允许用于 incremental 模式")
    targets = _select_targets(args.only, args.exclude)
    staging = args.staging_dir.resolve()
    output = args.output_dir.resolve()
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    print("=" * 60)
    print("MAC 研究平台报告库导出")
    print(f"  数据集: {', '.join(targets)}")
    print(f"  模式: {args.mode}")
    if args.mode == "incremental":
        print(f"  窗口: [{args.since}, {args.until})")
    print(f"  staging: {staging}")
    print(f"  output: {output}")
    print(f"  分片: {args.max_mb} MB")
    print("=" * 60)

    if args.dry_run:
        for key in targets:
            print(f"\n[{key}] {DATASETS[key]['desc']}")
            export_snapshot_sharded(
                None,
                key,
                DATASETS[key],
                staging,
                dry_run=True,
                since=args.since,
                until=args.until,
                allow_empty=args.mode == "incremental",
            )
        shutil.rmtree(staging, ignore_errors=True)
        print("\n[DRY-RUN] 完成。")
        return 0

    config = resolve_connection_config(
        args.config.expanduser().resolve() if args.config else None
    )
    engine = create_mac_engine(config)
    print(f"[Oracle] 已连接 {connection_descriptor(config)}")
    all_results: list[tuple[str, int]] = []
    failures: list[str] = []
    try:
        for key in targets:
            print(f"\n{'─' * 50}\n[{key}] {DATASETS[key]['desc']}")
            try:
                results, coverage_failures = export_snapshot_sharded(
                    engine,
                    key,
                    DATASETS[key],
                    staging,
                    since=args.since,
                    until=args.until,
                    allow_empty=args.mode == "incremental",
                )
                if coverage_failures:
                    failures.append(f"{key}: {coverage_failures}")
                all_results.extend(results)
            except Exception as exc:
                failures.append(f"{key}: {exc}")
                traceback.print_exc()
    finally:
        engine.dispose()
    if failures:
        print("\nERROR: MAC 快照存在失败项，拒绝打包：")
        for failure in failures:
            print(f"  - {failure}")
        print(f"staging 保留用于排障: {staging}")
        return 1

    manifest = create_manifest(
        staging,
        all_results,
        targets,
        source=connection_descriptor(config),
        export_mode=args.mode,
        since=args.since,
        until=args.until,
    )
    parts = package_and_split(staging, output, args.max_mb * 1024 * 1024)
    print(
        f"\n导出完成: {manifest['total_rows']:,} 行，"
        f"{len(manifest['files'])} 个 parquet，{len(parts)} 个邮件包"
    )
    for part in parts:
        print(f"  {part.name} ({part.stat().st_size / 1024 / 1024:.1f} MB)")
    if not args.keep_staging:
        shutil.rmtree(staging)
    print(
        "\n本地使用 agent/skills/data/mkt/scripts/mkt_import.py "
        "校验并原子安装到 .data/raw/mac/。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
