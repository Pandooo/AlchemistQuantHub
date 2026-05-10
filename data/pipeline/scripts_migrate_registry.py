"""一次性脚本: AAQ data_pipeline/registry.yaml (367 条) → AQH data/registry.yaml 格式。

AAQ 平铺 vs AQH datasets.<name> 嵌套; AAQ 缺 source / fields / description / tags; AQH 自动补。

运行: cd ~/Projects/AlchemistQuantHub && .venv/bin/python data/pipeline/scripts_migrate_registry.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def infer_source(name: str, entry: dict[str, Any]) -> str:
    """从 dataset 名 + cache_dir 推断 source。"""
    cache_dir = str(entry.get("cache_dir", ""))
    # 第一段名字优先 (ifind_xxx / gild_xxx / wind_xxx / mysteel_xxx / ricequant_xxx / mkt_xxx / internal_xxx)
    prefix = name.split("_")[0]
    KNOWN_SOURCES = {"ifind", "gild", "wind", "mysteel", "ricequant", "mkt", "internal", "gogoal", "tushare"}
    if prefix in KNOWN_SOURCES:
        return prefix
    # 走 cache_dir 推
    for src in KNOWN_SOURCES:
        if f"/{src}/" in cache_dir or cache_dir.startswith(f"{src}/") or f"/{src}" in cache_dir:
            return src
    # gangtise / shennan 等通过 cache_dir 路径推
    if "gangtise" in cache_dir:
        return "gangtise"
    if "shennan" in cache_dir:
        return "shennan"
    return "unknown"


def infer_tags(name: str) -> list[str]:
    """从 name 推断业务 tag。"""
    tags = []
    name_lower = name.lower()
    if "_quote_" in name_lower or "_eod_" in name_lower:
        tags.append("行情")
    if "_basicinfo" in name_lower or "_static_" in name_lower or "_meta_" in name_lower:
        tags.append("基本信息")
        tags.append("snapshot")
    if "_fininfo" in name_lower or "_financials" in name_lower or "_balance" in name_lower:
        tags.append("财报")
    if "_capflow" in name_lower or "_moneyflow" in name_lower:
        tags.append("资金流")
    if "_member_weight" in name_lower or "_index_member" in name_lower:
        tags.append("指数成分")
    if "_event_" in name_lower or "_anomaly" in name_lower or "_intraday_" in name_lower:
        tags.append("事件")
    if "report" in name_lower or "_research_" in name_lower:
        tags.append("研报")
    if "_macro" in name_lower or "_edb" in name_lower:
        tags.append("宏观")
    if "_consensus" in name_lower or "_forecast_" in name_lower:
        tags.append("一致预测")
    if "barra" in name_lower:
        tags.append("barra")
        tags.append("风格")
    return tags


def infer_partition_pattern(entry: dict[str, Any]) -> str:
    """从 nested 标志推 partition pattern。"""
    if entry.get("nested"):
        return "**/*.parquet"
    return "{year}.parquet"


def main() -> None:
    src = Path("data/pipeline/registry.yaml")
    dst = Path("data/registry.yaml")

    aaq_payload = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
    print(f"AAQ registry 加载 {len(aaq_payload)} 条 dataset")

    converted: dict[str, dict[str, Any]] = {}
    source_counts: dict[str, int] = {}
    for name, entry in aaq_payload.items():
        if not isinstance(entry, dict):
            continue
        source = infer_source(name, entry)
        source_counts[source] = source_counts.get(source, 0) + 1
        tags = infer_tags(name)

        new_entry = {
            "source": source,
            "table": name,
            "cache_dir": str(entry.get("cache_dir", "")),
            "backend": str(entry.get("backend", "parquet")),
            "date_col": entry.get("date_col"),
            "asset_col": entry.get("asset_col"),
            "unique_key": list(entry.get("unique_key") or []),
            "exchange": entry.get("exchange"),
            "fields": None,  # AAQ 未声明, 留 null
            "description": "",  # 待 agent 补
            "tags": tags,
            "partition_pattern": infer_partition_pattern(entry),
        }
        converted[name] = new_entry

    # 合并: 保留 AQH 已有的 7 条示范 (M1.5a) + 加 367 条 AAQ
    if dst.exists():
        existing = yaml.safe_load(dst.read_text(encoding="utf-8")) or {"datasets": {}}
        existing_datasets = existing.get("datasets", {})
        # AAQ 367 条覆盖 (priority); 但保留 AQH 示范的 description / tags (如果有)
        merged = dict(converted)
        for name, entry in existing_datasets.items():
            if name in merged:
                # AQH 示范的 description / tags 优先 (人工标注的)
                if entry.get("description"):
                    merged[name]["description"] = entry["description"]
                if entry.get("tags"):
                    # 合并 tags
                    merged[name]["tags"] = sorted(set(entry["tags"] + merged[name]["tags"]))
            else:
                merged[name] = entry
    else:
        merged = converted

    # 排除 strat / mkt forecast 等用户排除项
    EXCLUDED_NAME_PATTERNS = ["strat_", "_forecast"]
    EXCLUDED_NAMES_BY_SOURCE = {"strat"}
    filtered = {}
    for name, entry in merged.items():
        if entry.get("source") in EXCLUDED_NAMES_BY_SOURCE:
            continue
        if any(p in name for p in EXCLUDED_NAME_PATTERNS):
            continue
        filtered[name] = entry

    out_payload = {
        "version": "1.0.0a2",
        "datasets": filtered,
    }
    dst.write_text(
        yaml.safe_dump(out_payload, allow_unicode=True, sort_keys=True),
        encoding="utf-8",
    )
    print(f"AQH registry 写入 {len(filtered)} 条 (filter 后)")
    print(f"按 source 分布:")
    for src, count in sorted(source_counts.items(), key=lambda x: -x[1]):
        print(f"  {src}: {count}")


if __name__ == "__main__":
    main()
