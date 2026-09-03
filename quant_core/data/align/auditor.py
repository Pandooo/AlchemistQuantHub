"""align.audit — matrix 三方对齐 (class ↔ .md ↔ .parquet) + raw 质检对齐 (README ↔ parquet)。

matrix 层已改为独立 class-base 显式硬注册 (``matrix/<source>/<dataset>.py`` 的 BaseMatrix
子类为事实源, ``.data/matrix/<name>/`` 目录式单日存储)。审计不再依赖已退役的
``data/registry.yaml`` / ``CATALOG.md`` 五方模型, 改为三个事实层的一致性核验:

- **class** (``matrix/<source>/*.py``): 计算逻辑 + 注册属性 (matrix_name / matrix_source /
  frequency / ...); 经 ``meta_sync.extract_matrix_meta`` AST 抽取 (快, 不执行模块代码)。
- **.md** (``.data/matrix/<name>.md``): 继承部分类属性 (§1/§2/§3) + 提供数据状态 (时间范围)。
- **.parquet** (``.data/matrix/<name>/`` 日文件目录): 状态事实层。

raw 审计简化为 ``.data/raw/<source>/<dataset>/`` 下 README.md 与 parquet 的质检对齐。

接口 (保留函数名, 兼容 data-align skill + scaffold check_matrix):
- ``audit(matrix_root, raw_root, *, deep=False)`` → AlignReport
- ``audit_md_4_sections(matrix_root)`` → 校验所有 .md 4 节齐
- ``regenerate_md_alternatives(matrix_root)`` → 反向回填 4.1/4.2 cross-link
- ``write_report(report, root)`` → 落地 logs/dq_reports/align/align__<date>.json (不落 .data)
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

# Python 3.10 兼容: datetime.UTC 是 3.11+ 别名, 远端 GPU Pod 仍是 3.10。
UTC = timezone.utc
from pathlib import Path

from quant_core.matrix import store
from quant_core.matrix.matrix_class_registry import DEFAULT_MATRIX_ROOT
from quant_core.matrix.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
    auto_alternatives_4_1,
    auto_alternatives_4_2,
)
from quant_core.matrix.meta_sync import extract_matrix_meta

# matrix / raw 根目录下需跳过的文档 stem (非 matrix / 非 dataset)
_DOC_STEMS = {"README", "readme", "CATALOG", "catalog", "catalogue", "index"}
# matrix/ 源码扫描跳过的辅助脚本名
_SKIP_MATRIX_PY = {"__init__", "conftest"}
# .data/raw 下非 dataset 的顶层目录
_RAW_SKIP_TOP = {"dq_reports", "_orphan"}

# MatrixAuditor 严重度 → align 严重度
_MATRIX_SEV = {"P0": "error", "P1": "error", "P2": "warning"}


@dataclass
class AlignIssue:
    severity: str  # 'info' / 'warning' / 'error'
    code: str
    target: str  # 涉及的 matrix / dataset 名
    message: str


@dataclass
class AlignReport:
    matrix_root: str
    raw_root: str
    deep: bool = False
    n_matrix_classes: int = 0  # matrix/*.py 声明的 class (主名去重)
    n_matrix_data: int = 0  # .data/matrix 落地产物
    n_matrix_md: int = 0  # .data/matrix .md 文档
    n_raw_datasets: int = 0  # .data/raw README 锚定的 dataset
    n_raw_readme: int = 0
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


# ---------------------------------------------------------------------------
# matrix class 事实源 (AST 抽取, 不执行模块代码)
# ---------------------------------------------------------------------------


def _discover_matrix_classes(src_root: Path) -> tuple[set[str], set[str], dict[str, dict]]:
    """扫 ``matrix/**/*.py`` 抽所有 BaseMatrix 子类。

    Returns:
        (primary_names, all_names, attrs_by_primary)
        - primary_names: 类主名 matrix_name (计数用)
        - all_names: 主名 + 多产出 output_names (成员判定用)
        - attrs_by_primary: 主名 → 类字符串属性 dict (drift 用, 仅主名可靠)
    """
    primary: set[str] = set()
    all_names: set[str] = set()
    attrs_by_primary: dict[str, dict] = {}
    if not src_root.exists():
        return primary, all_names, attrs_by_primary
    for py in sorted(src_root.rglob("*.py")):
        if py.stem in _SKIP_MATRIX_PY:
            continue
        try:
            metas = extract_matrix_meta(py)
        except Exception:  # noqa: BLE001 — 单文件解析失败不阻塞全局审计
            continue
        for meta in metas:
            name = meta.get("matrix_name") or ""
            if not name:
                continue
            primary.add(name)
            all_names.add(name)
            attrs_by_primary[name] = meta
            for out in meta.get("output_names") or []:
                all_names.add(out)
    return primary, all_names, attrs_by_primary


def _matrix_data_names(matrix_root: Path) -> set[str]:
    """.data/matrix 落地 matrix 名 (目录式 + 迁移窗口 legacy 单文件), 跳过文档 stem。

    浅层 iterdir 只取子目录名 (一次 readdir, 不逐目录验证日文件 — 那是 deep 模式 MatrixAuditor
    布局扫描的职责; 逐目录 exists() 会对每个日文件 stat, 在千文件 × 千目录上退化为分钟级)。
    """
    names: set[str] = set()
    if not matrix_root.is_dir():
        return names
    for child in matrix_root.iterdir():
        nm = child.name
        if nm.startswith("_") or nm.startswith("."):
            continue
        if nm.endswith(store.BUILDING_SUFFIX) or nm.endswith(".__migrating__"):
            continue
        if child.is_dir():
            names.add(nm)
        elif nm.endswith(".parquet"):  # 迁移窗口 legacy 单文件
            names.add(child.stem)
    return {n for n in names if n not in _DOC_STEMS}


def _matrix_md_stems(matrix_root: Path) -> set[str]:
    if not matrix_root.is_dir():
        return set()
    return {p.stem for p in matrix_root.glob("*.md") if p.stem not in _DOC_STEMS}


# ---------------------------------------------------------------------------
# .md 内容解析 (drift / 数据状态)
# ---------------------------------------------------------------------------


def _md_field(text: str, label: str) -> str:
    """抽 ``- {label}: {value}`` 行的值 (§1/§2/§3 键值行)。"""
    m = re.search(rf"^-\s*{re.escape(label)}\s*[:：]\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else ""


def _md_class_drift(name: str, md_text: str, attrs: dict) -> list[str]:
    """class 关键属性 vs .md 实际值 (md 相对代码事实源过期)。仅比对 class 有非空声明的字段。

    多产出类 (``output_names`` 非空) 的 ``matrix_source`` 常被 per-output ``md_overrides``
    覆盖 (且 override 藏在 outputs 辅助函数里, AST 抽不到) → 跳过 matrix_source 漂移, 避免假阳性;
    ``frequency`` / ``scope`` 几乎不被 per-output 覆盖, 对所有类都比对。
    """
    drift: list[str] = []
    multi_output = bool(attrs.get("output_names"))
    checks: list[tuple[str, str, str]] = [
        ("frequency", "频率", "频率"),
        ("scope", "适用范围", "适用范围"),
    ]
    if not multi_output:
        checks.insert(0, ("matrix_source", "matrix 来源", "matrix 来源"))
    for attr_key, md_label, human in checks:
        cls_val = (attrs.get(attr_key) or "").strip()
        if not cls_val:
            continue
        md_val = _md_field(md_text, md_label)
        if md_val and md_val != cls_val:
            drift.append(f"{human}: class={cls_val!r} ≠ md={md_val!r}")
    return drift


_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _md_time_end(md_text: str) -> str:
    """§3 时间范围末端日期 (取 '时间范围:' 行最后一个 YYYY-MM-DD)。无则空。"""
    line = _md_field(md_text, "时间范围")
    if not line or "present" in line.lower():
        return ""
    dates = _DATE_RE.findall(line)
    return dates[-1] if dates else ""


# ---------------------------------------------------------------------------
# audit — 三方对齐 + raw 质检
# ---------------------------------------------------------------------------


def audit(
    matrix_root: str | Path = ".data/matrix",
    raw_root: str | Path = ".data/raw",
    *,
    deep: bool = False,
    matrix_src_root: str | Path | None = None,
) -> AlignReport:
    """matrix 三方对齐 (class↔md↔parquet) + raw README↔parquet 质检。

    Args:
        matrix_root: 数据池 matrix 目录 (``.data/matrix``)。
        raw_root: 数据池 raw 目录 (``.data/raw``)。
        deep: True 才读 parquet (布局逐日文件扫描 / 数据状态 / raw 字段漂移 / 空表);
            默认 False 只做名集 + 文档结构级校验 (秒级)。
        matrix_src_root: matrix/*.py 源码根 (默认 ``matrix/``)。
    """
    matrix_root_p = Path(matrix_root)
    raw_root_p = Path(raw_root)
    src_root = Path(matrix_src_root) if matrix_src_root else DEFAULT_MATRIX_ROOT
    report = AlignReport(matrix_root=str(matrix_root_p), raw_root=str(raw_root_p), deep=deep)

    _audit_matrix(report, matrix_root_p, src_root, deep)
    _audit_raw(report, raw_root_p, deep)
    return report


def _audit_matrix(report: AlignReport, matrix_root: Path, src_root: Path, deep: bool) -> None:
    primary, all_names, attrs_by_primary = _discover_matrix_classes(src_root)
    data_names = _matrix_data_names(matrix_root)
    md_stems = _matrix_md_stems(matrix_root)
    report.n_matrix_classes = len(primary)
    report.n_matrix_data = len(data_names)
    report.n_matrix_md = len(md_stems)

    # 1. class → data: 声明但未构建 (temp_* 由 MatrixAuditor 管, 此处跳过)
    for name in sorted(all_names - data_names):
        if name.startswith("temp_"):
            continue
        _add_issue(report, "warning", "matrix_not_built", name, f"class 声明 {name} 但 .data/matrix 无落地产物")

    # 2. data → class: 落地但无 class (孤儿 / 仅契约 legacy 残留)
    for name in sorted(data_names - all_names):
        _add_issue(report, "warning", "matrix_no_class", name, f".data/matrix/{name} 无 class 声明 (孤儿/legacy 残留)")

    # 3. data ↔ md 存在性 (名集, 无逐文件扫描)
    for name in sorted(data_names - md_stems):
        _add_issue(report, "error", "missing_md", name, f".data/matrix/{name} 有产物但缺同名 .md")
    for name in sorted(md_stems - data_names):
        _add_issue(report, "warning", "missing_parquet", name, f"{name}.md 存在但无落地 parquet")

    # 4. 每个 .md: 4 节齐 + class drift + 数据状态 (deep)
    for name in sorted(md_stems):
        md_path = matrix_root / f"{name}.md"
        try:
            text = md_path.read_text(encoding="utf-8")
        except OSError:
            continue
        for sec in ("## 1.", "## 2.", "## 3.", "## 4."):
            if sec not in text:
                _add_issue(report, "error", "md_section_missing", name, f"{name}.md 缺 {sec} 节")
                break
        attrs = attrs_by_primary.get(name)
        if attrs:
            for msg in _md_class_drift(name, text, attrs):
                _add_issue(report, "warning", "md_class_drift", name, f"{name}.md 与 class 不符 — {msg}")
        if deep:
            md_end = _md_time_end(text)
            wm = store.watermark(store.matrix_dir(matrix_root, name))
            if md_end and wm is not None:
                wm_day = wm.date().isoformat()
                if md_end != wm_day:
                    _add_issue(
                        report,
                        "info",
                        "md_time_stale",
                        name,
                        f"{name}.md 时间范围末端 {md_end} ≠ 实际水位 {wm_day}",
                    )

    # 5. deep: 复用 MatrixAuditor 做目录式布局 / 迁移残留检查
    if deep:
        from quant_core.matrix.auditor import MatrixAuditor

        for finding in MatrixAuditor(matrix_root).audit_roots().findings:
            # 存在性类 (missing_md/missing_parquet) 已在 3 覆盖, 只补布局/temp 类
            if finding.code in {"missing_md", "missing_parquet"}:
                continue
            sev = _MATRIX_SEV.get(finding.severity, "warning")
            _add_issue(report, sev, finding.code, finding.asset, finding.message)


# ---------------------------------------------------------------------------
# raw 质检对齐 (README ↔ parquet)
# ---------------------------------------------------------------------------


def _first_parquet(root: Path, max_depth: int = 3) -> Path | None:
    """有界深度找首个 parquet (root 直下 / 一级 / 二级分区)。

    避免无界 ``rglob`` 在无 parquet 的大子树上退化为全遍历。dataset parquet 落点为
    直下 (all.parquet) 或分区一级 (year/symbol), depth 3 足够。
    """
    pattern = "*.parquet"
    for _ in range(max_depth):
        for p in root.glob(pattern):
            return p
        pattern = "*/" + pattern
    return None


def _raw_dataset_roots(raw_root: Path) -> list[Path]:
    """README.md 锚定的 dataset 根 (depth 2-3, 排除数据源级 README)。

    深度受限遍历 (不用全树 rglob): dataset README 在 depth 2 (``<source>/<dataset>``);
    depth-2 无 README 时才下探 depth 3 (如 ``fininfo/notes_bs`` 分组下的子 dataset)。
    不下探分区目录 (year/symbol), 避免在超大分区树上退化。
    """
    roots: list[Path] = []
    if not raw_root.exists():
        return roots
    for src in raw_root.iterdir():  # depth 1: 数据源
        if not src.is_dir() or src.name in _RAW_SKIP_TOP or src.name.startswith("_"):
            continue
        for d in src.iterdir():  # depth 2: dataset 或分组
            if not d.is_dir() or d.name.startswith("_"):
                continue
            if (d / "README.md").exists():
                roots.append(d)
                continue
            for sub in d.iterdir():  # depth 3: 分组下的子 dataset
                if sub.is_dir() and not sub.name.startswith("_") and (sub / "README.md").exists():
                    roots.append(sub)
    return roots


def _audit_raw(report: AlignReport, raw_root: Path, deep: bool) -> None:
    if not raw_root.exists():
        return
    dataset_roots = _raw_dataset_roots(raw_root)
    report.n_raw_datasets = len(dataset_roots)
    report.n_raw_readme = len(dataset_roots)  # 皆由 README 锚定

    documented: set[Path] = set(dataset_roots)
    for root in dataset_roots:
        first_pq = _first_parquet(root)
        if first_pq is None:
            _add_issue(report, "info", "raw_parquet_missing", _raw_key(root, raw_root), f"{root} 有 README 但无 parquet (未拉取?)")
            continue
        if deep:
            _audit_raw_parquet(report, root, raw_root, first_pq)

    # 反向: 有 parquet 但无 README 覆盖 (按 depth-2 dataset group 去重)
    for group in _raw_depth2_dirs(raw_root):
        if group in documented or any(group in dr.parents for dr in documented):
            continue  # group 自身或其子孙有 README
        example = _first_parquet(group)
        if example is not None:
            _add_issue(
                report,
                "error",
                "raw_readme_missing",
                _raw_key(group, raw_root),
                f"{group} 有 parquet 但无 README.md (示例 {example.name})",
            )


def _raw_depth2_dirs(raw_root: Path) -> list[Path]:
    """.data/raw/<source>/<dataset> 二级目录 (孤儿检测锚点, 排除非 dataset 顶层)。"""
    out: list[Path] = []
    for src in raw_root.iterdir():
        if not src.is_dir() or src.name in _RAW_SKIP_TOP or src.name.startswith("_"):
            continue
        for d in src.iterdir():
            if d.is_dir() and not d.name.startswith("_"):
                out.append(d)
    return out


def _raw_key(path: Path, raw_root: Path) -> str:
    try:
        return str(path.relative_to(raw_root))
    except ValueError:
        return str(path)


def _audit_raw_parquet(report: AlignReport, root: Path, raw_root: Path, sample_pq: Path) -> None:
    """deep: parquet 空表 + README 字段漂移 (best-effort)。"""
    try:
        import pyarrow.parquet as pq

        pf = pq.ParquetFile(sample_pq)
        n_rows = pf.metadata.num_rows
        cols = set(pf.schema_arrow.names)
    except Exception as exc:  # noqa: BLE001
        _add_issue(report, "error", "raw_parquet_unreadable", _raw_key(root, raw_root), f"{sample_pq.name} 读取失败: {exc}")
        return
    if n_rows == 0:
        _add_issue(report, "error", "raw_parquet_empty", _raw_key(root, raw_root), f"{sample_pq.name} 行数为 0")
    try:
        readme_text = (root / "README.md").read_text(encoding="utf-8")
    except OSError:
        return
    documented_cols = _readme_exported_cols(readme_text)
    missing = sorted(documented_cols - cols)
    if missing:
        shown = ", ".join(missing[:8]) + (" ..." if len(missing) > 8 else "")
        _add_issue(
            report,
            "warning",
            "raw_field_drift",
            _raw_key(root, raw_root),
            f"README 声明导出但 parquet 缺失字段: {shown}",
        )


_LOCAL_COL_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _readme_exported_cols(text: str) -> set[str]:
    """best-effort 解析 README 字段表, 取'已导出(✅)的本地列名'。

    识别含 '列名(本地)' 的表头, 定位本地列 + 是否导出列; 无导出列时取全部本地列。
    跳过 '—' / 派生占位 / slash 合并 / 非法标识符, 只保留可与 parquet schema 直接比对的列。
    """
    lines = text.splitlines()
    local_idx: int | None = None
    export_idx: int | None = None
    out: set[str] = set()
    for line in lines:
        if not line.lstrip().startswith("|"):
            local_idx = None  # 表结束, 重置
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        # 表头行: 含 '列名(本地)' / '列名（本地）'
        if local_idx is None and any("列名" in c and "本地" in c for c in cells):
            for i, c in enumerate(cells):
                if "列名" in c and "本地" in c:
                    local_idx = i
                if "导出" in c:
                    export_idx = i
            continue
        # 分隔行 |---|---|
        if set("".join(cells)) <= {"-", ":", ""}:
            continue
        if local_idx is None or local_idx >= len(cells):
            continue
        if export_idx is not None and export_idx < len(cells) and "✅" not in cells[export_idx]:
            continue
        local = cells[local_idx].strip().strip("`").strip()
        if _LOCAL_COL_RE.match(local):
            out.add(local)
    return out


# ---------------------------------------------------------------------------
# 单项工具 (供 skill 直接调用)
# ---------------------------------------------------------------------------


def audit_md_4_sections(matrix_root: str | Path = ".data/matrix") -> list[AlignIssue]:
    """单独校验所有 .md 4 节齐 (供 data-align skill 调用)。"""
    matrix_root_p = Path(matrix_root)
    issues: list[AlignIssue] = []
    if not matrix_root_p.exists():
        return issues
    for md in matrix_root_p.glob("*.md"):
        if md.stem in _DOC_STEMS:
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
        if md.stem in _DOC_STEMS:
            continue
        text = md.read_text(encoding="utf-8")
        section_1 = _extract_section(text, "## 1.", ["## 2.", "## 3.", "## 4."])
        section_2 = _extract_section(text, "## 2.", ["## 3.", "## 4."])
        section_3 = _extract_section(text, "## 3.", ["## 4."])
        if not (section_1 and section_2 and section_3):
            continue
        si = _parse_source_info(section_1, md.stem)
        ru = _parse_raw_usage(section_2)
        lm = _parse_limits(section_3)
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

    fields_str = _grep("raw 字段") or _grep("上游 matrix") or ""
    fields = [f.strip() for f in fields_str.split(",") if f.strip()]
    return RawUsage(
        raw_path=_grep("来源 raw") or "(未知)",
        raw_fields=fields or ["(未知)"],
        extract_snippet=_grep("提取片段") or _grep("构建脚本"),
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


def write_report(report: AlignReport, root: str | Path = "logs/dq_reports/align") -> Path:
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    date_part = report.timestamp[:10]
    out = root_path / f"align__{date_part}.json"
    out.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return out
