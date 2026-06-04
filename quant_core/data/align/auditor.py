"""align.audit — 五方一致性审计。"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from quant_core.data.adapter.matrix_catalog import MatrixCatalog
from quant_core.data.adapter.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
    auto_alternatives_4_1,
    auto_alternatives_4_2,
)
from quant_core.data.raw_layer import RawCatalog


@dataclass
class AlignIssue:
    severity: str  # 'info' / 'warning' / 'error'
    code: str
    target: str  # 涉及的 dataset / matrix 名
    message: str


@dataclass
class AlignReport:
    matrix_root: str
    raw_root: str
    registry_path: str
    n_registry_datasets: int = 0
    n_raw_dirs: int = 0
    n_matrix_files: int = 0
    n_md_files: int = 0
    issues: list[AlignIssue] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat() + "Z")
    passed: bool = True

    def to_dict(self) -> dict:
        d = asdict(self)
        d["issues"] = [asdict(i) for i in self.issues]
        return d


def _add_issue(report: AlignReport, severity: str, code: str, target: str, message: str) -> None:
    report.issues.append(AlignIssue(severity=severity, code=code, target=target, message=message))
    if severity == "error":
        report.passed = False


def audit(
    matrix_root: str | Path = ".data/matrix",
    raw_root: str | Path = ".data/raw",
    registry_path: str | Path = "data/registry.yaml",
) -> AlignReport:
    """五方一致性审计。"""
    matrix_root_p = Path(matrix_root)
    raw_root_p = Path(raw_root)
    registry_p = Path(registry_path)
    report = AlignReport(
        matrix_root=str(matrix_root_p),
        raw_root=str(raw_root_p),
        registry_path=str(registry_p),
    )

    # 1. registry 加载
    raw_catalog = RawCatalog(registry_path=registry_p, raw_root=raw_root_p)
    raw_specs = raw_catalog.list()
    report.n_registry_datasets = len(raw_specs)

    # 2. registry 声明 vs raw 落地
    for spec in raw_specs:
        cache_dir = spec.absolute_cache_dir(raw_root_p)
        if not cache_dir.exists():
            _add_issue(
                report,
                "warning",
                "raw_dir_missing",
                spec.dataset,
                f"registry 声明 {spec.dataset}, 但 {cache_dir} 不存在 (尚未拉取数据?)",
            )
        elif not any(cache_dir.glob(f"*.{spec.backend if spec.backend in ['parquet','pkl'] else 'parquet'}")):
            _add_issue(
                report,
                "info",
                "raw_dir_empty",
                spec.dataset,
                f"{cache_dir} 存在但无 {spec.backend} 文件",
            )

    # 3. raw 落地 vs registry (反向: 有目录但 registry 未注册)
    if raw_root_p.exists():
        raw_dirs = [p for p in raw_root_p.rglob("*") if p.is_dir() and any(p.glob("*.parquet"))]
        report.n_raw_dirs = len(raw_dirs)
        registered_dirs = {str(s.absolute_cache_dir(raw_root_p).resolve()) for s in raw_specs}
        for d in raw_dirs:
            if str(d.resolve()) not in registered_dirs:
                rel = d.relative_to(raw_root_p) if d.is_relative_to(raw_root_p) else d
                _add_issue(
                    report,
                    "info",
                    "raw_dir_unregistered",
                    str(rel),
                    f"raw 目录 {rel} 未在 registry.yaml 注册",
                )

    # 4. matrix 落地: parquet vs .md 一一对应
    matrix_catalog = MatrixCatalog(matrix_root=matrix_root_p)
    matrix_names = matrix_catalog.list()
    report.n_matrix_files = len(matrix_names)
    md_files = [
        p for p in matrix_root_p.glob("*.md") if p.stem.lower() not in {"catalog", "catalogue", "index"}
    ] if matrix_root_p.exists() else []
    report.n_md_files = len(md_files)

    md_stems = {p.stem for p in md_files}
    parquet_stems = set(matrix_names)
    only_parquet = parquet_stems - md_stems
    only_md = md_stems - parquet_stems
    for name in sorted(only_parquet):
        _add_issue(report, "error", "missing_md", name, f"matrix {name}.parquet 无 .md 文档")
    for name in sorted(only_md):
        _add_issue(report, "warning", "orphan_md", name, f"{name}.md 无对应 parquet")

    # 5. matrix .md 4 节齐校验
    for name in matrix_names:
        md_path = matrix_root_p / f"{name}.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8")
        for sec in ("## 1.", "## 2.", "## 3.", "## 4."):
            if sec not in text:
                _add_issue(report, "error", "md_section_missing", name, f"{name}.md 缺 {sec} 节")
                break

    # 6. matrix 命名 vs source (matrix_name 第 1 段应为 source)
    registered_sources = {s.source for s in raw_specs}
    for name in matrix_names:
        first_seg = name.split("_")[0] if "_" in name else name
        if registered_sources and first_seg not in registered_sources:
            _add_issue(
                report,
                "info",
                "matrix_unknown_source",
                name,
                f"matrix {name} 的 source 段 {first_seg!r} 不在 registry.yaml sources",
            )

    # 7. CATALOG.md 派生与现实一致
    catalog_md = matrix_root_p / "CATALOG.md"
    if catalog_md.exists():
        text = catalog_md.read_text(encoding="utf-8")
        for name in matrix_names:
            if name not in text:
                _add_issue(
                    report,
                    "warning",
                    "catalog_outdated",
                    name,
                    f"CATALOG.md 不含 {name}; 调 catalog_builder.rebuild() 重建",
                )
                break  # 只报一次提示

    return report


def audit_md_4_sections(matrix_root: str | Path = ".data/matrix") -> list[AlignIssue]:
    """单独校验所有 .md 4 节齐 (供 data-align skill 调用)。"""
    matrix_root_p = Path(matrix_root)
    issues: list[AlignIssue] = []
    if not matrix_root_p.exists():
        return issues
    for md in matrix_root_p.glob("*.md"):
        if md.stem == "CATALOG":
            continue
        text = md.read_text(encoding="utf-8")
        for sec in ("## 1.", "## 2.", "## 3.", "## 4."):
            if sec not in text:
                issues.append(
                    AlignIssue(
                        severity="error",
                        code="md_section_missing",
                        target=md.stem,
                        message=f"{md.stem}.md 缺 {sec} 节",
                    )
                )
                break
    return issues


def regenerate_md_alternatives(matrix_root: str | Path = ".data/matrix") -> int:
    """反向回填所有 .md 第 4 节 cross-link (4.1 同类型不同源, 4.2 同源不同 indicator)。

    处理: 解析旧 .md 保留 1/2/3 节内容, 重新计算 4.1/4.2, 重写 .md。
    返回: 更新的 .md 文件数。
    """
    matrix_root_p = Path(matrix_root)
    if not matrix_root_p.exists():
        return 0
    updated = 0
    for md in matrix_root_p.glob("*.md"):
        if md.stem == "CATALOG":
            continue
        text = md.read_text(encoding="utf-8")
        # 解析 1/2/3 节内容 (粗解析: 拿 ## 1, ## 2, ## 3 之间的文本)
        section_1 = _extract_section(text, "## 1.", ["## 2.", "## 3.", "## 4."])
        section_2 = _extract_section(text, "## 2.", ["## 3.", "## 4."])
        section_3 = _extract_section(text, "## 3.", ["## 4."])
        if not (section_1 and section_2 and section_3):
            continue
        # 解析关键字段
        si = _parse_source_info(section_1, md.stem)
        ru = _parse_raw_usage(section_2)
        lm = _parse_limits(section_3)
        # 重新计算 alternatives
        alt = AlternativeRefs(
            same_type_diff_source=auto_alternatives_4_1(md.stem, matrix_root_p),
            same_source_other=auto_alternatives_4_2(md.stem, matrix_root_p),
        )
        new_md = MatrixMd(
            matrix_name=md.stem,
            source_info=si,
            raw_usage=ru,
            limits=lm,
            alternatives=alt,
        )
        md.write_text(new_md.render(), encoding="utf-8")
        updated += 1
    return updated


def _extract_section(text: str, start: str, ends: list[str]) -> str:
    start_idx = text.find(start)
    if start_idx < 0:
        return ""
    end_idx = len(text)
    for e in ends:
        idx = text.find(e, start_idx + len(start))
        if idx > 0 and idx < end_idx:
            end_idx = idx
    return text[start_idx:end_idx]


def _parse_source_info(section: str, matrix_name: str) -> SourceInfo:
    def _grep(label: str) -> str:
        m = re.search(rf"-\s*{re.escape(label)}\s*[:：]\s*(.+)", section)
        return m.group(1).strip() if m else ""

    return SourceInfo(
        matrix_source=_grep("matrix 来源") or "(未知)",
        transform_desc=_grep("数据变形描述") or "(未知)",
        matrix_class=_grep("matrix 类型") or "raw_direct",
        derivation=_grep("派生公式"),
        initialized_at=_grep("初始化时间") or datetime.now(UTC).date().isoformat(),
        updated_at=datetime.now(UTC).date().isoformat(),
        initialized_by=_grep("初始化用户") or "agent",
        version=_grep("当前版本") or "v1",
        update_reason="regenerate by align.regenerate_md_alternatives",
    )


def _parse_raw_usage(section: str) -> RawUsage:
    def _grep(label: str) -> str:
        m = re.search(rf"-\s*{re.escape(label)}\s*[:：]\s*(.+)", section)
        return m.group(1).strip() if m else ""

    fields_str = _grep("raw 字段") or ""
    fields = [f.strip() for f in fields_str.split(",") if f.strip()]
    return RawUsage(
        raw_path=_grep("来源 raw") or "(未知)",
        raw_fields=fields or ["(未知)"],
        extract_snippet=_grep("提取片段"),
    )


def _parse_limits(section: str) -> Limits:
    def _grep(label: str) -> str:
        m = re.search(rf"-\s*{re.escape(label)}\s*[:：]\s*(.+)", section)
        return m.group(1).strip() if m else ""

    return Limits(
        scope=_grep("适用范围") or "A 股",
        time_range=_grep("时间范围") or "2010-01-01 - present",
        adjusted=_grep("复权方式") or "不复权",
        frequency=_grep("频率") or "1d",
    )


def write_report(report: AlignReport, root: str | Path = ".data/dq_reports") -> Path:
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    date_part = report.timestamp[:10]
    out = root_path / f"align__{date_part}.json"
    out.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return out
