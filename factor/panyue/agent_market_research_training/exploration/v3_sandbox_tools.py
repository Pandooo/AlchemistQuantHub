"""可复制到 PIT workspace 的纯标准库研究工具束（兼容系统 Python 3.9）。"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


class SandboxToolError(ValueError):
    """工具参数、路径、数值或审计合同非法。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _safe_path(
    config: Mapping[str, Any],
    raw_path: str,
    allowed_roots: Sequence[str],
) -> Path:
    root = Path(str(config["workspace_root"])).resolve()
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    roots = [Path(str(config[name])).resolve() for name in allowed_roots]
    if not any(resolved == item or item in resolved.parents for item in roots):
        raise SandboxToolError(f"路径越界: {raw_path}")
    return resolved


def _load_records(
    config: Mapping[str, Any],
    raw_path: str,
) -> Tuple[List[Mapping[str, Any]], Path, str]:
    path = _safe_path(config, raw_path, ("input_root",))
    content = path.read_bytes()
    if path.suffix == ".jsonl":
        value = [
            json.loads(line)
            for line in content.decode("utf-8").splitlines()
            if line.strip()
        ]
    else:
        value = json.loads(content.decode("utf-8"))
    if isinstance(value, dict):
        value = value.get("records", value.get("rows"))
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise SandboxToolError("输入必须为 JSON/JSONL record 数组")
    return value, path, hashlib.sha256(content).hexdigest()


def _float(value: Any, *, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise SandboxToolError(f"{label} 不是数值: {value!r}") from exc
    if not math.isfinite(result):
        raise SandboxToolError(f"{label} 非有限")
    return result


def _quantile(values: Sequence[float], q: float) -> float:
    if not values:
        raise SandboxToolError("空样本无法计算分位数")
    rows = sorted(values)
    position = (len(rows) - 1) * q
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return rows[lower]
    weight = position - lower
    return rows[lower] * (1.0 - weight) + rows[upper] * weight


def text_stats(
    config: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    *,
    field: str,
) -> Dict[str, Any]:
    """确定性文本覆盖统计。config 必须是第一参数。"""

    texts = [str(row.get(field) or "") for row in records]
    nonempty = [text for text in texts if text.strip()]
    lengths = [len(text) for text in nonempty]
    numeric_mentions = sum(
        sum(char.isdigit() for char in text) for text in nonempty
    )
    return {
        "tool": "text_stats",
        "row_count": len(records),
        "nonempty_count": len(nonempty),
        "empty_count": len(records) - len(nonempty),
        "character_count": sum(lengths),
        "mean_characters": statistics.fmean(lengths) if lengths else 0.0,
        "median_characters": statistics.median(lengths) if lengths else 0.0,
        "numeric_character_count": numeric_mentions,
        "unique_text_hash_count": len(
            {hashlib.sha256(text.encode("utf-8")).hexdigest() for text in nonempty}
        ),
    }


def cross_section_stats(
    config: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    *,
    field: str,
) -> Dict[str, Any]:
    """单字段截面描述统计。config 必须是第一参数。"""

    _ = config
    values = [_float(row.get(field), label=field) for row in records]
    if not values:
        raise SandboxToolError("空截面")
    mean = statistics.fmean(values)
    variance = statistics.fmean([(value - mean) ** 2 for value in values])
    return {
        "tool": "cross_section_stats",
        "field": field,
        "count": len(values),
        "mean": mean,
        "std_population": math.sqrt(variance),
        "min": min(values),
        "q25": _quantile(values, 0.25),
        "median": _quantile(values, 0.50),
        "q75": _quantile(values, 0.75),
        "max": max(values),
    }


def time_series_stats(
    config: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    *,
    time_field: str,
    value_field: str,
) -> Dict[str, Any]:
    """按显式时间字段排序的趋势统计。config 必须是第一参数。"""

    _ = config
    ordered = sorted(records, key=lambda row: str(row.get(time_field) or ""))
    values = [_float(row.get(value_field), label=value_field) for row in ordered]
    if not values:
        raise SandboxToolError("空时间序列")
    x = [float(index) for index in range(len(values))]
    slope = _simple_slope(x, values)
    changes = [values[index] - values[index - 1] for index in range(1, len(values))]
    return {
        "tool": "time_series_stats",
        "time_field": time_field,
        "value_field": value_field,
        "count": len(values),
        "first_time": str(ordered[0].get(time_field) or ""),
        "last_time": str(ordered[-1].get(time_field) or ""),
        "first_value": values[0],
        "last_value": values[-1],
        "absolute_change": values[-1] - values[0],
        "mean_step_change": statistics.fmean(changes) if changes else 0.0,
        "linear_slope_per_observation": slope,
        "min": min(values),
        "max": max(values),
    }


def correlation(
    config: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    *,
    x_field: str,
    y_field: str,
) -> Dict[str, Any]:
    """Pearson 相关。config 必须是第一参数。"""

    _ = config
    x = [_float(row.get(x_field), label=x_field) for row in records]
    y = [_float(row.get(y_field), label=y_field) for row in records]
    if len(x) < 2:
        raise SandboxToolError("相关至少需要两个样本")
    mean_x = statistics.fmean(x)
    mean_y = statistics.fmean(y)
    centered_x = [value - mean_x for value in x]
    centered_y = [value - mean_y for value in y]
    numerator = sum(a * b for a, b in zip(centered_x, centered_y))
    denominator = math.sqrt(
        sum(value * value for value in centered_x)
        * sum(value * value for value in centered_y)
    )
    value = 0.0 if denominator == 0.0 else numerator / denominator
    return {
        "tool": "correlation",
        "x_field": x_field,
        "y_field": y_field,
        "count": len(x),
        "pearson": value,
        "degenerate": denominator == 0.0,
    }


def regression(
    config: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    *,
    x_fields: Sequence[str],
    y_field: str,
) -> Dict[str, Any]:
    """带截距、微小 ridge 的确定性 OLS。config 必须是第一参数。"""

    _ = config
    fields = tuple(map(str, x_fields))
    if not fields or len(set(fields)) != len(fields):
        raise SandboxToolError("regression x_fields 必须非空且唯一")
    matrix = [
        [1.0, *[_float(row.get(field), label=field) for field in fields]]
        for row in records
    ]
    y = [_float(row.get(y_field), label=y_field) for row in records]
    if len(matrix) < len(fields) + 1:
        raise SandboxToolError("回归样本少于参数数")
    width = len(fields) + 1
    xtx = [[0.0 for _ in range(width)] for _ in range(width)]
    xty = [0.0 for _ in range(width)]
    for row, target in zip(matrix, y):
        for i in range(width):
            xty[i] += row[i] * target
            for j in range(width):
                xtx[i][j] += row[i] * row[j]
    ridge = 1.0e-10
    for index in range(1, width):
        xtx[index][index] += ridge
    coefficients = _solve_linear(xtx, xty)
    fitted = [sum(a * b for a, b in zip(row, coefficients)) for row in matrix]
    residuals = [actual - predicted for actual, predicted in zip(y, fitted)]
    mean_y = statistics.fmean(y)
    sse = sum(value * value for value in residuals)
    sst = sum((value - mean_y) ** 2 for value in y)
    return {
        "tool": "regression",
        "y_field": y_field,
        "x_fields": list(fields),
        "count": len(y),
        "intercept": coefficients[0],
        "coefficients": {
            field: coefficients[index + 1] for index, field in enumerate(fields)
        },
        "r_squared": 0.0 if sst == 0.0 else 1.0 - sse / sst,
        "rmse": math.sqrt(sse / len(y)),
        "ridge": ridge,
    }


def _simple_slope(x: Sequence[float], y: Sequence[float]) -> float:
    if len(x) < 2:
        return 0.0
    mean_x = statistics.fmean(x)
    mean_y = statistics.fmean(y)
    numerator = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y))
    denominator = sum((a - mean_x) ** 2 for a in x)
    return 0.0 if denominator == 0.0 else numerator / denominator


def _solve_linear(matrix: Sequence[Sequence[float]], vector: Sequence[float]) -> List[float]:
    width = len(vector)
    augmented = [list(matrix[index]) + [float(vector[index])] for index in range(width)]
    for column in range(width):
        pivot = max(range(column, width), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1.0e-14:
            raise SandboxToolError("回归矩阵奇异")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(width):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * pivot_value
                for value, pivot_value in zip(augmented[row], augmented[column])
            ]
    return [augmented[index][-1] for index in range(width)]


def _append_data_ledger(
    config: Mapping[str, Any],
    *,
    tool: str,
    logical_table: str,
    input_path: Path,
    input_hash: str,
    row_count: int,
    output_hash: str,
) -> None:
    workspace_root = Path(str(config["workspace_root"])).resolve()
    audit_root = Path(str(config["audit_root"]))
    if not audit_root.is_absolute():
        audit_root = workspace_root / audit_root
    audit_root = audit_root.resolve()
    ledger = audit_root / "data_access_ledger.jsonl"
    event = {
        "schema_version": "v3_data_access_event.v1",
        "observed_at": _now(),
        "tool": tool,
        "logical_table": logical_table,
        "pit_upper_bound": str(config["pit_upper_bound"]),
        "input_path": str(input_path.relative_to(workspace_root)),
        "input_hash": input_hash,
        "row_count": row_count,
        "output_hash": output_hash,
    }
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(_canonical_json(event) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _write_output(
    config: Mapping[str, Any],
    output_path: Optional[str],
    value: Mapping[str, Any],
) -> None:
    rendered = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if len(rendered) > int(config["max_stdout_chars"]):
        raise SandboxToolError("工具输出超过 max_stdout_chars")
    if output_path:
        path = _safe_path(config, output_path, ("scratch_root",))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered)


def _parser(config: Mapping[str, Any]) -> argparse.ArgumentParser:
    _ = config
    parser = argparse.ArgumentParser(description="AQH v3 PIT research tools")
    parser.add_argument(
        "tool",
        choices=(
            "text_stats",
            "time_series_stats",
            "cross_section_stats",
            "regression",
            "correlation",
        ),
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output")
    parser.add_argument("--logical-table", required=True)
    parser.add_argument("--field")
    parser.add_argument("--time-field")
    parser.add_argument("--value-field")
    parser.add_argument("--x-field")
    parser.add_argument("--y-field")
    parser.add_argument("--x-fields", nargs="+")
    return parser


def main(config: Mapping[str, Any], argv: Sequence[str]) -> int:
    """CLI 入口。config 是第一参数，配置从工具旁冻结 JSON 读取。"""

    args = _parser(config).parse_args(list(argv))
    records, path, input_hash = _load_records(config, args.input)
    if args.tool == "text_stats":
        if not args.field:
            raise SandboxToolError("text_stats 缺 --field")
        value = text_stats(config, records, field=args.field)
    elif args.tool == "time_series_stats":
        if not args.time_field or not args.value_field:
            raise SandboxToolError("time_series_stats 缺时间或数值字段")
        value = time_series_stats(
            config,
            records,
            time_field=args.time_field,
            value_field=args.value_field,
        )
    elif args.tool == "cross_section_stats":
        if not args.field:
            raise SandboxToolError("cross_section_stats 缺 --field")
        value = cross_section_stats(config, records, field=args.field)
    elif args.tool == "correlation":
        if not args.x_field or not args.y_field:
            raise SandboxToolError("correlation 缺 x/y 字段")
        value = correlation(
            config,
            records,
            x_field=args.x_field,
            y_field=args.y_field,
        )
    else:
        if not args.x_fields or not args.y_field:
            raise SandboxToolError("regression 缺 x_fields/y_field")
        value = regression(
            config,
            records,
            x_fields=args.x_fields,
            y_field=args.y_field,
        )
    output_hash = _hash_json(value)
    value = {**value, "output_hash": output_hash}
    _append_data_ledger(
        config,
        tool=args.tool,
        logical_table=args.logical_table,
        input_path=path,
        input_hash=input_hash,
        row_count=len(records),
        output_hash=output_hash,
    )
    _write_output(config, args.output, value)
    return 0


def _load_cli_config() -> Mapping[str, Any]:
    path = Path(__file__).with_name("tool_config.json")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SandboxToolError("tool_config.json 顶层必须为 object")
    return value


if __name__ == "__main__":
    try:
        raise SystemExit(main(_load_cli_config(), sys.argv[1:]))
    except SandboxToolError as exc:
        sys.stderr.write(f"sandbox_tool_error: {exc}\n")
        raise SystemExit(2)
