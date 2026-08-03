#!/usr/bin/env python3
"""为 `.data/raw/mac` 分区 source 生成可重建的 Obsidian 数据字典。

本脚本不改变 parquet，只读取各分区文件的 footer，投影 source README、
FIELD_INDEX 和最多 14 张源表的 README。MAC 后续导入完成前，会先在 incoming
目录生成这些文档，再与数据一起原子切换。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq

TABLE_CONTRACTS: dict[str, dict[str, Any]] = {
    "article": {
        "source_table": "MAC.T_MAC_APP_ARTICLE",
        "primary_key": ["v_id"],
        "description": "完整 Word Article 表（正式根与历史/内容支持行）",
    },
    "article_body": {
        "source_table": "MAC.T_MAC_APP_ARTICLE_BODY",
        "primary_key": ["v_article_id", "v_component_id"],
        "description": "任意 Article 到有序 Component 的完整连接表",
    },
    "report": {
        "source_table": "MAC.T_MAC_APP_REPORT",
        "primary_key": ["v_id"],
        "description": "PPT 类正式发布报告根表",
    },
    "structure": {
        "source_table": "MAC.T_MAC_APP_ITEM_STRUCTURE",
        "primary_key": ["v_id"],
        "required_columns": ["v_parent_id", "v_item_id", "v_app_id"],
        "description": "完整 ItemStructure 表（按 V_ITEM_ID/V_APP_ID 显式连接内容实体）",
    },
    "component": {
        "source_table": "MAC.T_MAC_APP_COMPONENT",
        "primary_key": ["v_id"],
        "description": "Structure/ArticleBody 到内容实体的关节表",
    },
    "text": {
        "source_table": "MAC.T_MAC_APP_TEXT",
        "primary_key": ["v_id"],
        "description": "base64 HTML 正文与文本内容表",
    },
    "chart": {
        "source_table": "MAC.T_MAC_APP_CHART",
        "primary_key": ["v_id"],
        "description": "原始 Chart 配置、查询与可视化定义",
    },
    "chart_custom": {
        "source_table": "MAC.T_MAC_APP_CHART_CUSTOM",
        "primary_key": ["v_id"],
        "description": "报告内 CustomChart 镜像与定制配置",
    },
    "filter": {
        "source_table": "MAC.T_MAC_APP_FILTER",
        "primary_key": ["v_id"],
        "description": "Chart 筛选器定义",
    },
    "filter_control": {
        "source_table": "MAC.T_MAC_APP_FILTER_CONTROL",
        "primary_key": ["v_filter_id", "v_control_id"],
        "description": "Filter 到 Control 的有序连接表",
    },
    "control": {
        "source_table": "MAC.T_MAC_APP_CONTROL",
        "primary_key": ["v_id"],
        "description": "筛选控件与资源代码定义",
    },
    "topic": {
        "source_table": "MAC.T_MAC_APP_TOPIC",
        "primary_key": ["v_id"],
        "description": "Article/Report 分类实例与标题元数据",
    },
    "topic_item": {
        "source_table": "MAC.T_MAC_APP_TOPIC_ITEM",
        "primary_key": ["v_topic_id", "v_item_id", "v_app_id"],
        "deduplicate_latest": "v_update_time",
        "description": "Topic 到 Article/Report 的反向成员关系",
    },
    "image": {
        "source_table": "MAC.T_MAC_APP_IMAGE",
        "primary_key": ["v_id"],
        "required_columns": ["v_path"],
        "forbidden_columns": [
            "export_resolved_url",
            "export_image_content_type",
            "export_image_base64",
            "export_image_sha256",
            "export_image_bytes",
            "export_image_fetch_status",
            "export_image_fetch_error",
        ],
        "description": "Image Oracle 原始元数据；二进制独立存放于 .data/static",
    },
}
OPTIONAL_MIGRATION_TABLES = frozenset({"topic", "topic_item", "image"})
REQUIRED_CORE_TABLES = frozenset(TABLE_CONTRACTS) - OPTIONAL_MIGRATION_TABLES


def profile_table(directory: Path) -> dict[str, Any]:
    files = sorted(directory.rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"MAC raw 表没有 parquet: {directory}")
    rows = 0
    size = 0
    column_types: dict[str, set[str]] = {}
    partition_rows = {"history": 0, "recent": 0, "undated": 0}
    for path in files:
        parquet = pq.ParquetFile(path)
        rows += parquet.metadata.num_rows
        size += path.stat().st_size
        relative = path.relative_to(directory)
        bucket = relative.parts[0] if relative.parts else "undated"
        if bucket in partition_rows:
            partition_rows[bucket] += parquet.metadata.num_rows
        for field in parquet.schema_arrow:
            column_types.setdefault(field.name, set()).add(str(field.type))
    return {
        "files": len(files),
        "rows": rows,
        "bytes": size,
        "partition_rows": partition_rows,
        "columns": {
            column: sorted(types) for column, types in column_types.items()
        },
    }


def profile_raw(raw_root: Path) -> dict[str, dict[str, Any]]:
    missing = [
        table
        for table in REQUIRED_CORE_TABLES
        if not (raw_root / table).is_dir()
    ]
    if missing:
        raise FileNotFoundError(f"MAC raw 快照缺少表目录: {missing}")
    return {
        table: profile_table(raw_root / table)
        for table in TABLE_CONTRACTS
        if (raw_root / table).is_dir()
    }


def validate_snapshot(
    raw_root: Path, profiles: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """校验表结构、主键与根/支持行分层，失败时拒绝 source 切换。"""
    errors: list[str] = []
    warnings: list[str] = []
    table_audit: dict[str, dict[str, Any]] = {}
    for table, profile in profiles.items():
        contract = TABLE_CONTRACTS[table]
        primary_key = list(contract["primary_key"])
        columns = set(profile["columns"])
        required_columns = set(contract.get("required_columns") or [])
        missing = sorted((set(primary_key) | required_columns) - columns)
        if missing:
            errors.append(f"{table}: missing required columns {missing}")
            continue
        forbidden = sorted(
            set(contract.get("forbidden_columns") or []) & columns
        )
        if forbidden:
            errors.append(
                f"{table}: raw contains forbidden transport columns {forbidden}"
            )
            continue
        frames = [
            pd.read_parquet(path, columns=primary_key)
            for path in sorted((raw_root / table).rglob("*.parquet"))
        ]
        keys = pd.concat(frames, ignore_index=True)
        empty_key = pd.Series(False, index=keys.index)
        for column in primary_key:
            values = keys[column].astype("string").str.strip()
            empty_key |= values.isna() | values.eq("")
        duplicate_rows = int(keys.duplicated(primary_key, keep=False).sum())
        empty_rows = int(empty_key.sum())
        if len(keys) != profile["rows"]:
            errors.append(
                f"{table}: footer rows={profile['rows']} "
                f"but key rows={len(keys)}"
            )
        if empty_rows:
            errors.append(f"{table}: empty primary key rows={empty_rows}")
        if duplicate_rows:
            errors.append(
                f"{table}: duplicate primary key rows={duplicate_rows}"
            )
        variant_columns = sorted(
            column
            for column, types in profile["columns"].items()
            if len(types) > 1
        )
        if variant_columns:
            warnings.append(
                f"{table}: shard physical type variants={variant_columns}"
            )
        table_audit[table] = {
            "rows": len(keys),
            "empty_primary_key_rows": empty_rows,
            "duplicate_primary_key_rows": duplicate_rows,
            "physical_type_variant_columns": variant_columns,
        }

    root_filter: dict[str, int] = {}
    formal_root_counts: dict[str, int] = {}
    support_row_counts: dict[str, int] = {}
    for table in ("article", "report"):
        paths = sorted((raw_root / table).rglob("*.parquet"))
        roots = pd.concat(
            [
                pd.read_parquet(
                    path,
                    columns=["v_visible", "v_valid_id", "v_level_id"],
                )
                for path in paths
            ],
            ignore_index=True,
        )
        valid = (
            roots["v_visible"].astype("string").str.strip().eq("1")
            & pd.to_numeric(roots["v_valid_id"], errors="coerce").ge(7)
            & pd.to_numeric(roots["v_level_id"], errors="coerce").le(4)
        )
        violations = int((~valid).sum())
        formal_root_counts[table] = int(valid.sum())
        support_row_counts[table] = violations
        root_filter[table] = violations
        if table == "report" and violations:
            errors.append(
                f"{table}: formal publication filter violations={violations}"
            )

    audit = {
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "root_filter_violations": root_filter,
        "formal_root_counts": formal_root_counts,
        "support_row_counts": support_row_counts,
        "tables": table_audit,
    }
    if errors:
        raise ValueError(
            "MAC raw snapshot contract failed: " + "; ".join(errors)
        )
    return audit


def _yaml_header() -> str:
    return """---
matrix_schema:
  form: DOCUMENT_TABLE
  raw_structure: multi_table_rolling_update_partition
  matrix_conversion: class_base_multi_table
  matrix_name: mac_cn_doc_article_pit_text
  ann_date_col: article.v_publish_time
  biz_date_col: article.v_publish_time
  document_id_col: article.v_id
  loader_recursive: true
  conversion_note: MAC Article 按三代显式文本关系图组装为一行一文档的 PIT matrix；图片、OCR 与视觉转录不进入该 matrix。
---
"""


def _field_rows(columns: dict[str, list[str]]) -> str:
    rows = ["| 本地字段 | parquet 类型 | 说明 |", "|---|---|---|"]
    for column, types in columns.items():
        dtype = " / ".join(types)
        description = f"Oracle 原字段 `{column.upper()}`，未做语义改写"
        rows.append(
            f"| `{column}` | `{dtype}` | {description} |"
        )
    return "\n".join(rows)


def _render_source_readme(
    profiles: dict[str, dict[str, Any]], manifest: dict[str, Any] | None
) -> str:
    export_time = (manifest or {}).get("export_time", "unknown")
    total_rows = sum(profile["rows"] for profile in profiles.values())
    total_files = sum(profile["files"] for profile in profiles.values())
    table_rows = []
    for table, contract in TABLE_CONTRACTS.items():
        if table not in profiles:
            continue
        profile = profiles[table]
        table_rows.append(
            "| "
            f"[[raw/mac/{table}/README|{table}]] | "
            f"`{contract['source_table']}` | "
            f"{profile['rows']:,} | {profile['files']} | "
            f"{contract['description']} |"
        )
    missing_optional = sorted(
        OPTIONAL_MIGRATION_TABLES - set(profiles)
    )
    missing_optional_text = (
        ", ".join(missing_optional) if missing_optional else "无"
    )
    return (
        _yaml_header()
        + f"""# MAC 深南研究平台原始数据

> 导航: [[raw/README|← raw 总览]] · [[raw/mac/FIELD_INDEX|字段索引]] · [[raw/mac/SNAPSHOT_AUDIT|快照审计]]

MAC 是独立 Oracle 数据源。raw 层逐表保留最多 14 张源表，并按更新时间
压实为历史年度分区、最近滚动一年日分区和 undated 分区。不在此层做正文摘要
或语义清洗。Oracle 大写字段在导出时统一转为小写，时间字段转为 datetime。
Image 表也只保留原始 `V_PATH` 等 Oracle 字段；canonical 静态清单驱动的
独立内网导出器把图片安装到 `.data/static`，不得写入 raw parquet。

## 当前状态

- export_time: `{export_time}`
- tables: {len(profiles)}
- migration optional missing: `{missing_optional_text}`
- parquet files: {total_files}
- rows: {total_rows:,}
- manifest: `manifest_latest.json`
- partition manifest: `partition_manifest_latest.json`

## 表目录

| 数据集 | Oracle 表 | 行数 | 分片 | 说明 |
|---|---|---:|---:|---|
{chr(10).join(table_rows)}

## 更新协议

1. `mac_export.py` 支持 full 和声明 `[since, until)` 的 incremental 包。
2. importer 先重组分片并校验 manifest 与全部 MD5。
3. full 替换包内目标表的源端事实；已有 raw base 时单表/部分表 full 保持其余
   表不变。incremental 按各表主键 upsert，不把 delta 文件直接追加到 raw。
4. 以导入日为锚，最近滚动一年写
   `recent/date=YYYY-MM-DD/data.parquet`，更早数据写
   `history/year=YYYY/data.parquet`，无法解析更新时间的行写
   `undated/data.parquet`。
5. 新 source 在 `.data/raw/.mac.incoming-*` 完成压实、主键和根/支持行分层
   校验后，
   再原子切换到 `.data/raw/mac/`。
6. ArticleBody 使用所属任意 Article（含历史/内容支持行）的更新时间；
   FilterControl 使用 Filter/Control 两端最大更新时间。两类派生时间都不写入
   源表字段。
7. Topic 与 TopicItem 均使用自身 `V_UPDATE_TIME`；TopicItem 的逻辑复合键为
   `V_TOPIC_ID,V_ITEM_ID,V_APP_ID`。
8. Image 使用自身 `V_UPDATE_TIME`；`mac_export.py` 只搬运 Oracle 字段。
   canonical Article/Report HTML、已引用 CustomChart cover 与已引用
   `Image.V_PATH` 由 `mac_static_export.py` 独立搬运，本地 importer 安装到
   `.data/static`。
   下载状态与 hash 只进入 static manifest/index，不进入 Image raw。
9. incremental 不推断删除；必须定期用 full 包对账。

## 下游

- [[matrix/mac_cn_doc_article_pit_text|Article 原生文本 PIT matrix]]
- [[cache/panyue_corpus_agent_market_research_training_mac/meta|article/report/chart/image 原始集合]]
- [[cache/panyue_corpus_agent_market_research_training_mac/CORPUS_AUDIT|关系组装审计]]

## 使用限制

- raw 不可由 factor/strategy/Web 直接消费。
- Article 保存完整源表，正式根由下游 canonical corpus 构建器筛选；
  Report 根表仍执行正式发布过滤，其余正文支持表保留完整 snapshot。
- Chart 保存配置、资源代码和筛选上下文，不等价于已渲染的完整数值序列。
- Image 二进制不在 raw 中；下游按 `V_PATH` 定位 `.data/static` 文件，并校验
  MIME、SHA256 与字节数后才可用于回放。
"""
    )


def _render_field_index(profiles: dict[str, dict[str, Any]]) -> str:
    sections = [
        "# MAC 字段索引",
        "",
        "> 导航: [[raw/mac/README|← MAC 数据源]] · "
        "[[matrix/mac_cn_doc_article_pit_text|Article 文本 matrix]] · "
        "[[cache/panyue_corpus_agent_market_research_training_mac/meta|回放语料]]",
        "",
        "字段名均为 Oracle 原字段的小写投影；Image 文件资产位于 "
        "`.data/static`，不作为 raw 字段。详细快照状态以各表 README 为准。",
    ]
    for table, contract in TABLE_CONTRACTS.items():
        if table not in profiles:
            continue
        profile = profiles[table]
        sections.extend(
            [
                "",
                f"## [[raw/mac/{table}/README|{table}]]",
                "",
                f"- 来源: `{contract['source_table']}`",
                f"- 主键: `{', '.join(contract['primary_key'])}`",
                f"- 当前行数/分片: {profile['rows']:,} / {profile['files']}",
                "",
                _field_rows(profile["columns"]),
            ]
        )
    return "\n".join(sections) + "\n"


def _render_snapshot_audit(audit: dict[str, Any]) -> str:
    table_rows = "\n".join(
        "| "
        f"[[raw/mac/{table}/README|{table}]] | "
        f"{stats['rows']:,} | "
        f"{stats['empty_primary_key_rows']} | "
        f"{stats['duplicate_primary_key_rows']} | "
        f"{len(stats['physical_type_variant_columns'])} |"
        for table, stats in audit["tables"].items()
    )
    warning_rows = "\n".join(
        f"- {warning}" for warning in audit["warnings"]
    ) or "- 无"
    return f"""# MAC raw 分区审计

> 导航: [[raw/mac/README|← MAC 数据源]] ·
> [[raw/mac/FIELD_INDEX|字段索引]] ·
> [[cache/panyue_corpus_agent_market_research_training_mac/meta|下游语料]]

## 结论

- passed: `{str(audit['passed']).lower()}`
- article 正式根/支持行:
  {audit['formal_root_counts']['article']} /
  {audit['support_row_counts']['article']}
- report 正式根/过滤违规:
  {audit['formal_root_counts']['report']} /
  {audit['root_filter_violations']['report']}
- report 正式发布过滤违规:
  {audit['root_filter_violations']['report']}

## 主键与分区

| 数据集 | 行数 | 空主键行 | 重复主键行 | 分片物理类型变体列数 |
|---|---:|---:|---:|---:|
{table_rows}

## 非阻塞警告

{warning_rows}

物理类型变体通常来自某个源分片整列为空；分区器会尽量统一表内物理类型。
canonical 读取器仍逐分区读取后再合并，不依赖目录级 schema 猜测。
"""


def _render_table_readme(
    table: str,
    contract: dict[str, Any],
    profile: dict[str, Any],
    export_time: str,
) -> str:
    return (
        _yaml_header()
        + f"""# {contract['source_table']}

> 导航: [[raw/mac/README|← MAC 数据源]] · [[raw/mac/FIELD_INDEX|字段索引]]

## 数据契约

- 数据集: `{table}`
- 来源表: `{contract['source_table']}`
- 说明: {contract['description']}
- 主键: `{", ".join(contract['primary_key'])}`
- snapshot export_time: `{export_time}`
- 行数: {profile['rows']:,}
- 分片数: {profile['files']}
- 压缩大小: {profile['bytes'] / 1024 / 1024:.2f} MiB
- 历史年度/最近日/undated 行数:
  {profile['partition_rows']['history']:,} /
  {profile['partition_rows']['recent']:,} /
  {profile['partition_rows']['undated']:,}

## 原始字段

{_field_rows(profile['columns'])}

## 更新与消费

- 更新时按主键合并后重新压实受影响分区，不直接追加增量文件。
- 历史使用 `history/year=YYYY`，最近滚动一年使用
  `recent/date=YYYY-MM-DD`，不可解析时间使用 `undated`。
- parquet 字段保留源表结构，仅统一小写列名并转换已知时间字段；Image
  二进制及下载元数据不得写入 raw。
- raw 不可直接消费；通过
  [[matrix/mac_cn_doc_article_pit_text|Article 原生文本 PIT matrix]] 或
  [[cache/panyue_corpus_agent_market_research_training_mac/meta|canonical MAC 关系组装结果]]
  进入下游。

## 已知限制

- 此表属于文档关系图的一部分，脱离 Article/Report/Component/Structure 等关系
  单独解释可能丢失上下文。
"""
    )


def write_catalog(
    raw_root: Path, manifest: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    profiles = profile_raw(raw_root)
    audit = validate_snapshot(raw_root, profiles)
    export_time = str((manifest or {}).get("export_time", "unknown"))
    (raw_root / "README.md").write_text(
        _render_source_readme(profiles, manifest), encoding="utf-8"
    )
    (raw_root / "FIELD_INDEX.md").write_text(
        _render_field_index(profiles), encoding="utf-8"
    )
    (raw_root / "SNAPSHOT_AUDIT.md").write_text(
        _render_snapshot_audit(audit), encoding="utf-8"
    )
    (raw_root / "snapshot_audit_latest.json").write_bytes(
        json.dumps(audit, ensure_ascii=False, indent=2).encode("utf-8")
    )
    for table, contract in TABLE_CONTRACTS.items():
        if table not in profiles:
            continue
        (raw_root / table / "README.md").write_text(
            _render_table_readme(
                table, contract, profiles[table], export_time
            ),
            encoding="utf-8",
        )
    return profiles


def main() -> int:
    parser = argparse.ArgumentParser(description="重建 .data/raw/mac 数据字典")
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    manifest = (
        json.loads(args.manifest.read_text(encoding="utf-8"))
        if args.manifest
        else None
    )
    profiles = write_catalog(args.raw_root.resolve(), manifest)
    print(
        json.dumps(
            {
                table: {
                    "rows": profile["rows"],
                    "files": profile["files"],
                }
                for table, profile in profiles.items()
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
