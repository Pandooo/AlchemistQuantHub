"""matrix .md 4 节自动派生

模板:
## 1. 来源信息 (matrix 来源 / 数据变形 / 时间 / 用户 / 版本)
## 2. raw 使用描述 (raw 路径 / 字段 / 提取片段)
## 3. 使用限制 + 数据局限 (适用范围 / 复权 / 频率 / 已知局限)
## 4. 数据替代方向 (4.1 同类型不同源 / 4.2 同源其他可替代)

强制校验: 4 节齐才允许写 .parquet 文件。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _raw_path_wikilink(raw_path: str) -> str:
    """Render .data/raw path as an Obsidian wiki-link when possible."""
    text = (raw_path or "").strip()
    m = re.match(r"\.data/raw/([^/]+)/(.+?)/?$", text)
    if not m:
        return text
    src_name, ds_path = m.group(1), m.group(2).strip("/")
    label = ds_path.split("/")[-1] if ds_path else src_name
    return f"[[raw/{src_name}/{ds_path}/README|{label}]]"


def _matrix_path_wikilink(matrix_path: str) -> str:
    """Render .data/matrix parquet paths as Obsidian wiki-links when possible."""
    text = (matrix_path or "").strip()
    m = re.search(r"(?:^|/)\.data/matrix/([^/]+?)(?:\.parquet|\.md)?$", text)
    if not m:
        return text
    stem = m.group(1)
    return f"[[matrix/{stem}|{stem}]]"


@dataclass
class SourceInfo:
    matrix_source: str  # 数据源 + 接口/表名
    transform_desc: str  # O × T → matrix 的转换规则
    matrix_class: str = "raw_direct"  # raw_direct / raw_state / source_normalized / factor / temp_matrix
    derivation: str = ""  # source_normalized / factor 的可审计公式/规则
    owner_code: str = ""  # factor: 维护者因子/管线代码
    rebuild_hint: str = ""  # factor: 重建命令
    initialized_at: str = field(default_factory=lambda: datetime.now(UTC).date().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).date().isoformat())
    initialized_by: str = "agent"
    version: str = "v1"
    update_reason: str = "初始化"


@dataclass
class RawUsage:
    raw_path: str  # .data/raw/... 路径 (factor 类型使用上游 matrix 路径)
    raw_fields: list[str] = field(default_factory=list)  # factor 类型为上游 matrix 名
    extract_snippet: str = ""  # SQL/查询逻辑 / factor 构建脚本


@dataclass
class Limits:
    scope: str = "A 股"  # 适用范围 (A 股 / 美股 / ...)
    time_range: str = "2010-01-01 - present"
    adjusted: str = "不复权"
    frequency: str = "1d"
    known_limitations: list[str] = field(default_factory=list)


@dataclass
class AlternativeRefs:
    same_type_diff_source: list[dict[str, str]] = field(default_factory=list)  # [{path, diff_desc}]
    same_source_other: list[dict[str, str]] = field(default_factory=list)


@dataclass
class MatrixMd:
    matrix_name: str
    source_info: SourceInfo
    raw_usage: RawUsage
    limits: Limits
    alternatives: AlternativeRefs

    def validate_complete(self) -> None:
        """4 节齐校验, 任一缺失 → raise。"""
        errors: list[str] = []
        if not self.matrix_name:
            errors.append("matrix_name 不能空")
        if not self.source_info.matrix_source:
            errors.append("source_info.matrix_source 不能空")
        if not self.source_info.transform_desc:
            errors.append("source_info.transform_desc 不能空")
        is_factor = self.source_info.matrix_class == "factor"
        requires_raw = self.source_info.matrix_class not in {"temp_matrix", "factor"}
        if requires_raw and not self.raw_usage.raw_path:
            errors.append("raw_usage.raw_path 不能空")
        if requires_raw and not self.raw_usage.raw_fields:
            errors.append("raw_usage.raw_fields 不能空 (至少 1 个字段)")
        if is_factor:
            if not self.source_info.owner_code:
                errors.append("factor matrix 必须指定 source_info.owner_code")
            if not self.raw_usage.raw_fields:
                errors.append("factor matrix 必须在 raw_usage.raw_fields 列出上游 matrix 名")
        if not self.limits.scope:
            errors.append("limits.scope 不能空")
        if not self.limits.frequency:
            errors.append("limits.frequency 不能空")
        # alternatives 允许为空 list (但 4.1 / 4.2 字段必须存在)
        if errors:
            raise ValueError(f"MatrixMd 4 节不完整: {errors}")

    def render(self) -> str:
        si = self.source_info
        ru = self.raw_usage
        lm = self.limits
        alt = self.alternatives
        is_factor = si.matrix_class == "factor"

        s = f"# {self.matrix_name}\n\n"

        # ── > 上游: wiki-link header (web group 锚 / Obsidian graph 链接)
        upstream_links: list[str] = []
        if is_factor:
            # factor matrix: 上游是其他 matrix, 不是 raw
            for upstream_name in ru.raw_fields:
                upstream_links.append(f"[[matrix/{upstream_name}|{upstream_name}]]")
        else:
            raw_path = (ru.raw_path or "").strip()
            m = re.match(r"\.data/raw/([^/]+)/([^/]+)/?", raw_path)
            if m:
                src_name, ds_name = m.group(1), m.group(2)
                upstream_links.append(f"[[raw/{src_name}/{ds_name}/README|{ds_name}]]")
        if upstream_links:
            s += f"> 上游: {' · '.join(upstream_links)}\n\n"

        s += "## 1. 来源信息\n"
        s += f"- matrix 来源: {si.matrix_source}\n"
        s += f"- matrix 类型: {si.matrix_class}"
        if is_factor:
            s += " (因子衍生 matrix，由 factor owner 维护，非 raw 直转)"
        s += "\n"
        if is_factor and si.owner_code:
            s += f"- owner_code: {si.owner_code}\n"
        s += f"- 数据变形描述: {si.transform_desc}\n"
        if si.derivation:
            s += f"- 派生公式: {si.derivation}\n"
        if is_factor and si.rebuild_hint:
            s += f"- rebuild_hint: `{si.rebuild_hint}`\n"
        s += f"- 初始化时间: {si.initialized_at}\n"
        s += f"- 更新时间: {si.updated_at}\n"
        s += f"- 初始化用户: {si.initialized_by}\n"
        s += f"- 当前版本: {si.version} (更新原因: {si.update_reason})\n\n"

        if is_factor:
            s += "## 2. 上游 matrix 描述\n"
            s += f"- 上游 matrix: {', '.join(ru.raw_fields)}\n"
            s += f"- 构建脚本: {ru.extract_snippet or '(无)'}\n\n"
        else:
            s += "## 2. raw 使用描述\n"
            s += f"- 来源 raw: {_raw_path_wikilink(ru.raw_path)}\n"
            s += f"- raw 字段: {', '.join(ru.raw_fields)}\n"
            s += f"- 提取片段: {ru.extract_snippet or '(无)'}\n\n"

        s += "## 3. 使用限制 + 数据局限\n"
        s += f"- 适用范围: {lm.scope}\n"
        s += f"- 时间范围: {lm.time_range}\n"
        s += f"- 复权方式: {lm.adjusted}\n"
        s += f"- 频率: {lm.frequency}\n"
        s += f"- 已知局限: {'; '.join(lm.known_limitations) if lm.known_limitations else '(暂无)'}\n\n"

        s += "## 4. 数据替代方向\n"
        s += "### 4.1 同类型 (不同源)\n"
        if alt.same_type_diff_source:
            for item in alt.same_type_diff_source:
                s += f"- {_matrix_path_wikilink(item.get('path', ''))}: {item.get('diff_desc', '')}\n"
        else:
            s += "- (待 agent 补充)\n"
        s += "\n### 4.2 同源其他可替代\n"
        if alt.same_source_other:
            for item in alt.same_source_other:
                s += f"- {_matrix_path_wikilink(item.get('path', ''))}: {item.get('diff_desc', '')}\n"
        else:
            s += "- (待 agent 补充)\n"
        return s

    def write(self, root: str | Path = ".data/matrix") -> Path:
        self.validate_complete()
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{self.matrix_name}.md"
        path.write_text(self.render(), encoding="utf-8")
        return path


def auto_alternatives_4_2(matrix_name: str, root: str | Path = ".data/matrix") -> list[dict[str, str]]:
    """4.2 同源其他可替代: 扫描 catalog, 同 (源, 大类, 子类) 不同指标 cross-link。

    matrix_name 命名: <source>_<region>_<asset>_<category>_<datatype>_<indicator>
    匹配前 5 段相同 (source 到 datatype) 的其他文件。
    """
    parts = matrix_name.split("_")
    if len(parts) < 6:
        return []
    prefix = "_".join(parts[:5])  # source_region_asset_category_datatype
    root = Path(root)
    if not root.exists():
        return []
    candidates = []
    for p in root.glob(f"{prefix}_*.parquet"):
        if p.stem == matrix_name:
            continue
        candidates.append({"path": str(p), "diff_desc": f"同 (源/大类/子类/类型) 不同 indicator: {p.stem}"})
    return candidates


def auto_alternatives_4_1(matrix_name: str, root: str | Path = ".data/matrix") -> list[dict[str, str]]:
    """4.1 同类型不同源: 后 N 段一致 (region 起到 indicator 全相同, 仅 source 不同)。"""
    parts = matrix_name.split("_")
    if len(parts) < 6:
        return []
    suffix = "_".join(parts[1:])  # region_..._indicator
    root = Path(root)
    if not root.exists():
        return []
    candidates = []
    for p in root.glob(f"*_{suffix}.parquet"):
        if p.stem == matrix_name:
            continue
        candidates.append({"path": str(p), "diff_desc": f"不同源 (同 region/category/indicator): {p.stem}"})
    return candidates
