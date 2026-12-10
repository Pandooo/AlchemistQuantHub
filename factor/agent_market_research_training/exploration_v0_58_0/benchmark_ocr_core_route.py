#!/usr/bin/env python3
"""Apple Vision 全量初筛后，仅把困难核心区域路由给 OCR-2。

本实验只读取既有 Apple OCR benchmark 和 static 图片，输出写入独立 cache。
它不读取 raw、不改写正文、不生成训练标签。OCR-2 的目标被严格裁剪为：
正文、页面/图表类型线索、图例和表格内容；不传入曲线主体与坐标轴。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from PIL import Image

DEFAULT_FUSION_ROOT = Path(".data/cache/panyue_agent_market_research_training_ocr_fusion_id_le_20")
DEFAULT_OUTPUT_ROOT = Path(".data/cache/panyue_agent_market_research_training_ocr_core_route")
DEFAULT_ADJUDICATION = Path("factor/panyue/agent_market_research_training/exploration/OCR_FUSION_ADJUDICATION.json")
SCHEMA_VERSION = "apple_bbox_core_crop.v1"

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])[+\-−]?"
    r"(?:\d{1,4}(?:[./:：\-]\d{1,4})+|\d+(?:[.,]\d+)?)"
    r"(?:%|％|bp|BP|倍|点|亿|万亿|万元|万|元)?"
)
_CHINESE_RE = re.compile(r"[\u3400-\u9fff]")
_CHART_TITLE_RE = re.compile(r"^\s*图[：:]")
_LEGEND_RE = re.compile(r"对数|平滑|右轴|折溢价率|成交额")
_FOOTER_RE = re.compile(r"资料来源|数据来源|Horizon Insights|弘则弥道")
_CORE_ANOMALIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("broken_ratio_character", re.compile(r"比例次(?=\d)")),
    ("broken_range_character", re.compile(r"区间力(?=\d)")),
    ("broken_value_character", re.compile(r"分别次(?=\d)")),
    ("reversed_index_phrase", re.compile(r"指数上证")),
    ("broken_net_reduction", re.compile(r"净咸持")),
    ("implausible_percentile", re.compile(r"历史分位的\d{3,}")),
    ("implausible_threshold", re.compile(r"超过\d{3,}的阈值")),
    ("broken_legend_bracket", re.compile(r"[》〉](?![）)])")),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _atomic_write_json(path: Path, value: Any) -> None:
    _atomic_write_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _project_relative(project_root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(project_root))


def _bbox(observation: dict[str, Any]) -> tuple[float, float, float, float]:
    box = observation["bounding_box"]
    x0 = max(0.0, float(box["x"]))
    y0 = max(0.0, float(box["y"]))
    x1 = min(1.0, x0 + float(box["width"]))
    y1 = min(1.0, y0 + float(box["height"]))
    return x0, y0, x1, y1


def _text(observation: dict[str, Any]) -> str:
    return str(observation.get("text") or "").strip()


def _number_count(observations: list[dict[str, Any]]) -> int:
    return sum(len(_NUMBER_RE.findall(_text(row))) for row in observations)


def _classify_page(observations: list[dict[str, Any]]) -> str:
    texts = [_text(row) for row in observations]
    joined = "\n".join(texts)
    if "关注指标类型" in joined and "主要变化及结论" in joined:
        return "dashboard_table"
    # 大型表格页也可能以“图：……”命名；固定样本中其数值单元格数量
    # 明显高于时序图页，因此先用数值密度识别表格。
    if _number_count(observations) >= 50:
        return "large_table"
    if any(_CHART_TITLE_RE.search(text) for text in texts):
        return "time_series"
    if any("柱状" in text for text in texts):
        return "bar"
    if any("散点" in text for text in texts):
        return "scatter"
    if len(joined) >= 40:
        return "text"
    return "unknown"


def _anomaly_matches(
    observations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for index, observation in enumerate(observations):
        text = _text(observation)
        rule_ids = [rule_id for rule_id, pattern in _CORE_ANOMALIES if pattern.search(text)]
        if rule_ids:
            matches.append(
                {
                    "observation_index": index,
                    "text": text,
                    "rule_ids": rule_ids,
                }
            )
    return matches


def _chart_counts(
    observations: list[dict[str, Any]],
) -> tuple[int, int, list[int]]:
    title_count = 0
    legend_count = 0
    low_confidence_title_indexes: list[int] = []
    for index, observation in enumerate(observations):
        text = _text(observation)
        confidence = float(observation.get("confidence") or 0.0)
        _, y0, _, _ = _bbox(observation)
        if _CHART_TITLE_RE.search(text):
            title_count += 1
        if _LEGEND_RE.search(text) and not _CHART_TITLE_RE.search(text) and 0.15 <= y0 <= 0.75 and len(text) <= 45:
            legend_count += 1
        if y0 >= 0.85 and len(_CHINESE_RE.findall(text)) >= 4 and confidence < 0.5:
            low_confidence_title_indexes.append(index)
    return title_count, legend_count, low_confidence_title_indexes


def _route_page(
    page_type: str,
    observations: list[dict[str, Any]],
) -> dict[str, Any]:
    reasons: list[str] = []
    anomalies = _anomaly_matches(observations)
    title_count, legend_count, low_title_indexes = _chart_counts(observations)

    if page_type == "large_table" and _number_count(observations) >= 20:
        reasons.append("large_numeric_table")
    if page_type == "time_series" and legend_count < title_count:
        reasons.append("legend_count_gap")
    if anomalies:
        reasons.append("deterministic_core_text_anomaly")
    if low_title_indexes:
        reasons.append("low_confidence_page_title")

    return {
        "routed": bool(reasons),
        "reasons": reasons,
        "anomalies": anomalies,
        "chart_title_count": title_count,
        "legend_count": legend_count,
        "low_confidence_title_indexes": low_title_indexes,
    }


def _pad_region(
    region: tuple[float, float, float, float],
    x_pad: float,
    y_pad: float,
) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = region
    return (
        max(0.0, x0 - x_pad),
        max(0.0, y0 - y_pad),
        min(1.0, x1 + x_pad),
        min(1.0, y1 + y_pad),
    )


def _merge_regions(
    regions: list[tuple[float, float, float, float]],
    vertical_gap: float = 0.018,
) -> list[tuple[float, float, float, float]]:
    """按页面从上到下合并相邻横条；坐标系原点位于左下。"""
    pending = sorted(regions, key=lambda row: row[3], reverse=True)
    merged: list[tuple[float, float, float, float]] = []
    for region in pending:
        if not merged:
            merged.append(region)
            continue
        previous = merged[-1]
        vertical_overlap = min(previous[3], region[3]) - max(previous[1], region[1])
        vertical_distance = max(
            0.0,
            previous[1] - region[3],
            region[1] - previous[3],
        )
        horizontal_overlap = min(previous[2], region[2]) - max(previous[0], region[0])
        if (vertical_overlap >= 0.0 or vertical_distance <= vertical_gap) and horizontal_overlap > 0.0:
            merged[-1] = (
                min(previous[0], region[0]),
                min(previous[1], region[1]),
                max(previous[2], region[2]),
                max(previous[3], region[3]),
            )
        else:
            merged.append(region)
    return merged


def _table_regions(
    observations: list[dict[str, Any]],
) -> list[tuple[float, float, float, float]]:
    core_boxes = []
    for observation in observations:
        text = _text(observation)
        x0, y0, x1, y1 = _bbox(observation)
        if y1 < 0.10 or _FOOTER_RE.search(text):
            continue
        if len(text) <= 2 and not _NUMBER_RE.search(text):
            continue
        core_boxes.append((x0, y0, x1, y1))
    if not core_boxes:
        return []
    return [
        (
            0.015,
            max(0.0, min(row[1] for row in core_boxes) - 0.012),
            0.985,
            min(1.0, max(row[3] for row in core_boxes) + 0.012),
        )
    ]


def _time_series_regions(
    observations: list[dict[str, Any]],
) -> list[tuple[float, float, float, float]]:
    regions: list[tuple[float, float, float, float]] = []
    for observation in observations:
        text = _text(observation)
        x0, y0, x1, y1 = _bbox(observation)
        if _FOOTER_RE.search(text):
            continue
        chinese_count = len(_CHINESE_RE.findall(text))
        is_main_title = y0 >= 0.85 and chinese_count >= 4
        is_long_prose = len(text) >= 18 and chinese_count >= 6
        is_chart_title = bool(_CHART_TITLE_RE.search(text))
        is_legend = bool(_LEGEND_RE.search(text)) and not is_chart_title

        if is_main_title or is_long_prose:
            regions.append(_pad_region((0.02, y0, 0.98, y1), 0.0, 0.012))
        elif is_chart_title:
            panel_left = 0.0 if x0 < 0.5 else 0.49
            panel_right = 0.51 if x0 < 0.5 else 1.0
            regions.append(
                (
                    panel_left,
                    max(0.0, y0 - 0.070),
                    panel_right,
                    min(1.0, y1 + 0.015),
                )
            )
        elif is_legend:
            regions.append(_pad_region((x0, y0, x1, y1), 0.035, 0.008))
    return _merge_regions(regions)


def _anomaly_regions(
    observations: list[dict[str, Any]],
    anomaly_indexes: set[int],
) -> list[tuple[float, float, float, float]]:
    regions = []
    for index in sorted(anomaly_indexes):
        _, y0, _, y1 = _bbox(observations[index])
        regions.append((0.02, max(0.0, y0 - 0.018), 0.98, min(1.0, y1 + 0.018)))
    return _merge_regions(regions)


def _crop_regions(
    page_type: str,
    observations: list[dict[str, Any]],
    route: dict[str, Any],
) -> list[tuple[float, float, float, float]]:
    if page_type == "large_table":
        return _table_regions(observations)
    if page_type == "time_series":
        return _time_series_regions(observations)
    anomaly_indexes = {int(row["observation_index"]) for row in route["anomalies"]}
    if route["low_confidence_title_indexes"]:
        anomaly_indexes.update(int(index) for index in route["low_confidence_title_indexes"])
    return _anomaly_regions(observations, anomaly_indexes)


def _pixel_region(
    region: tuple[float, float, float, float],
    width: int,
    height: int,
) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = region
    left = max(0, round(x0 * width))
    right = min(width, round(x1 * width))
    top = max(0, round((1.0 - y1) * height))
    bottom = min(height, round((1.0 - y0) * height))
    if right <= left or bottom <= top:
        raise ValueError(f"无效 crop region: {region}")
    return left, top, right, bottom


def _write_composite_crop(
    image_path: Path,
    output_path: Path,
    regions: list[tuple[float, float, float, float]],
) -> list[dict[str, Any]]:
    separator = 12
    with Image.open(image_path) as source:
        rgb = source.convert("RGB")
        pixel_regions = [_pixel_region(region, rgb.width, rgb.height) for region in regions]
        crops = [rgb.crop(region) for region in pixel_regions]
        target_width = max(crop.width for crop in crops)
        target_height = sum(crop.height for crop in crops) + separator * (len(crops) - 1)
        composite = Image.new("RGB", (target_width, target_height), "white")
        cursor_y = 0
        for crop in crops:
            composite.paste(crop, (0, cursor_y))
            cursor_y += crop.height + separator
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(".tmp.png")
        composite.save(temporary, format="PNG", optimize=True)
        os.replace(temporary, output_path)

    return [
        {
            "normalized_bottom_left": {
                "x0": region[0],
                "y0": region[1],
                "x1": region[2],
                "y1": region[3],
            },
            "pixel_top_left": {
                "left": pixel[0],
                "top": pixel[1],
                "right": pixel[2],
                "bottom": pixel[3],
            },
        }
        for region, pixel in zip(regions, pixel_regions, strict=True)
    ]


def prepare(args: argparse.Namespace) -> None:
    project_root = Path(args.project_root).resolve()
    fusion_root = (project_root / args.fusion_root).resolve()
    output_root = (project_root / args.output_root).resolve()
    adjudication_path = (project_root / args.adjudication).resolve()

    occurrences = {row["occurrence_id"]: row for row in _read_json(fusion_root / "occurrences.json")}
    adjudication = _read_json(adjudication_path)
    fixed_pages = [row["occurrence_id"] for row in adjudication["pages"]]
    gold_layouts = {row["occurrence_id"]: row["layout"] for row in adjudication["pages"]}

    pages: list[dict[str, Any]] = []
    samples: list[dict[str, Any]] = []
    for occurrence_id in fixed_pages:
        occurrence = occurrences[occurrence_id]
        apple_path = fusion_root / "records" / "apple" / f"{occurrence['inference_id']}.json"
        apple_record = _read_json(apple_path)
        observations = apple_record["observations"]
        page_type = _classify_page(observations)
        route = _route_page(page_type, observations)
        image_path = (project_root / occurrence["local_relative_path"]).resolve()
        if _sha256(image_path) != occurrence["sha256"]:
            raise RuntimeError(f"static hash 漂移: {occurrence_id}")

        regions: list[tuple[float, float, float, float]] = []
        crop_path = None
        crop_details: list[dict[str, Any]] = []
        if route["routed"]:
            regions = _crop_regions(page_type, observations, route)
            if not regions:
                raise RuntimeError(f"已路由页面没有 crop region: {occurrence_id}")
            crop_path = output_root / "crops" / "apple_bbox_core_crop_v1" / f"{occurrence_id}.png"
            crop_details = _write_composite_crop(image_path, crop_path, regions)
            samples.append(
                {
                    "sample_id": occurrence_id,
                    "relative_path": _project_relative(project_root, crop_path),
                }
            )

        expected_type = (
            "large_table"
            if gold_layouts[occurrence_id] == "large_table"
            else ("dashboard_table" if gold_layouts[occurrence_id] == "market_dashboard_table" else "time_series")
        )
        pages.append(
            {
                "occurrence_id": occurrence_id,
                "source_relative_path": occurrence["local_relative_path"],
                "source_sha256": occurrence["sha256"],
                "apple_record_path": _project_relative(project_root, apple_path),
                "apple_elapsed_seconds": apple_record["elapsed_seconds"],
                "apple_observation_count": len(observations),
                "apple_numeric_token_count": _number_count(observations),
                "page_type": page_type,
                "expected_page_type": expected_type,
                "page_type_correct": page_type == expected_type,
                "route": route,
                "crop_relative_path": (_project_relative(project_root, crop_path) if crop_path else None),
                "crop_sha256": _sha256(crop_path) if crop_path else None,
                "crop_regions": crop_details,
            }
        )

    sample_manifest = {
        "schema_version": "ocr_external_sample_manifest.v1",
        "crop_schema_version": SCHEMA_VERSION,
        "samples": samples,
    }
    routing_plan = {
        "schema_version": "ocr_core_routing_plan.v1",
        "crop_schema_version": SCHEMA_VERSION,
        "fixed_page_count": len(pages),
        "routed_page_count": len(samples),
        "page_type_correct_count": sum(int(row["page_type_correct"]) for row in pages),
        "core_fields": [
            "main_text",
            "page_type",
            "legends",
            "table_content",
        ],
        "excluded_fields": [
            "axis_ticks",
            "curve_values",
            "trend_description",
            "interpretation",
            "source_footer",
        ],
        "pages": pages,
    }
    _atomic_write_json(output_root / "crop_samples.json", sample_manifest)
    _atomic_write_json(output_root / "routing_plan.json", routing_plan)
    print(
        f"prepared fixed={len(pages)} routed={len(samples)} page_type_correct={routing_plan['page_type_correct_count']}"
    )
    for row in pages:
        print(
            f"{'ROUTE' if row['route']['routed'] else 'APPLE'} "
            f"{row['occurrence_id']} {row['page_type']} "
            f"{','.join(row['route']['reasons']) or '-'}"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", default=str(Path.cwd()))
    parser.add_argument("--fusion-root", default=str(DEFAULT_FUSION_ROOT))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--adjudication", default=str(DEFAULT_ADJUDICATION))
    parser.set_defaults(func=prepare)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    arguments.func(arguments)
