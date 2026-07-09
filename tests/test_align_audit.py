"""align.audit 三方对齐 (class↔md↔parquet) + raw 质检对齐 契约测试。

matrix class-base 硬注册后, align 审计的事实源是三层:
  class (matrix/*.py, AST 抽) — .md (.data/matrix/<name>.md) — .parquet (目录式日文件)。

合成一个隔离 matrix 源码根 + 数据池 + raw 池, 逐 issue 码验证判定; 并验 deep 模式
(布局/水位/raw 字段) 与多产出类不误报 matrix_source 漂移。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from quant_core.data.align import audit, audit_md_4_sections, write_report

MATRIX_SRC = """\
class BuiltMatrix:
    matrix_name = "gild_test_built"
    matrix_source = "gild.test — built"
    frequency = "1d"
    scope = "A 股"

class NotBuiltMatrix:
    matrix_name = "gild_test_not_built"
    matrix_source = "gild.test — not built"
    frequency = "1d"

class DriftMatrix:
    matrix_name = "gild_test_drift"
    matrix_source = "gild.test — NEW source"
    frequency = "1d"

class MultiOutputMatrix:
    matrix_name = "gild_test_multi"
    matrix_source = "gild.test — 多字段基描述"
    frequency = "1d"
    outputs = (_make_output("gild_test_multi", "field_a"),)
"""


def _md(
    name: str,
    *,
    matrix_source: str = "gild.test — built",
    frequency: str = "1d",
    scope: str = "A 股",
    time_range: str = "2010-01-01 - 2024-01-02",
    drop_section_4: bool = False,
) -> str:
    body = (
        f"# {name}\n\n"
        "## 1. 来源信息\n"
        f"- matrix 来源: {matrix_source}\n\n"
        "## 2. raw 使用描述\n"
        "- 来源 raw: .data/raw/gild/test\n\n"
        "## 3. 使用限制 + 数据局限\n"
        f"- 适用范围: {scope}\n"
        f"- 时间范围: {time_range}\n"
        f"- 频率: {frequency}\n\n"
    )
    if not drop_section_4:
        body += "## 4. 数据替代方向\n### 4.1 同类型 (不同源)\n- (无)\n### 4.2 同源其他可替代\n- (无)\n"
    return body


def _write_day(matrix_dir: Path, day: str = "2024-01-02") -> None:
    matrix_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"symbol": ["000001.SZ"], "val": [1.0]}).to_parquet(matrix_dir / f"{day}.parquet")


@pytest.fixture
def pools(tmp_path: Path) -> dict[str, Path]:
    src = tmp_path / "src"
    (src / "gild").mkdir(parents=True)
    (src / "gild" / "ds.py").write_text(MATRIX_SRC, encoding="utf-8")

    mroot = tmp_path / "matrix"
    mroot.mkdir()
    # 正常: class + md + parquet 三方齐
    _write_day(mroot / "gild_test_built")
    (mroot / "gild_test_built.md").write_text(_md("gild_test_built"), encoding="utf-8")
    # 漂移: class matrix_source NEW, md OLD (单产出 → 应报 md_class_drift)
    _write_day(mroot / "gild_test_drift")
    (mroot / "gild_test_drift.md").write_text(
        _md("gild_test_drift", matrix_source="gild.test — OLD source"), encoding="utf-8"
    )
    # 多产出: class 基描述 vs md override — 不应报 matrix_source 漂移
    _write_day(mroot / "gild_test_multi")
    (mroot / "gild_test_multi.md").write_text(
        _md("gild_test_multi", matrix_source="gild.test — field_a"), encoding="utf-8"
    )
    # 孤儿: 有数据+md 但无 class
    _write_day(mroot / "gild_test_orphan")
    (mroot / "gild_test_orphan.md").write_text(_md("gild_test_orphan"), encoding="utf-8")
    # 缺 md: 有数据无 md
    _write_day(mroot / "gild_test_nomd")
    # 缺 parquet: 有 md 无数据
    (mroot / "gild_test_onlymd.md").write_text(_md("gild_test_onlymd"), encoding="utf-8")
    # 缺节: md 少 §4
    _write_day(mroot / "gild_test_badmd")
    (mroot / "gild_test_badmd.md").write_text(_md("gild_test_badmd", drop_section_4=True), encoding="utf-8")
    # 文档 stem 不应被当 matrix
    (mroot / "README.md").write_text("# 目录说明", encoding="utf-8")
    (mroot / "catalog.md").write_text("# CATALOG", encoding="utf-8")

    rroot = tmp_path / "raw"
    (rroot / "gild" / "ds_ok").mkdir(parents=True)
    (rroot / "gild" / "ds_ok" / "README.md").write_text("# ds_ok\n| 列名(本地) | 是否导出 |\n|---|---|\n| symbol | ✅ |\n", encoding="utf-8")
    pd.DataFrame({"symbol": ["000001.SZ"]}).to_parquet(rroot / "gild" / "ds_ok" / "all.parquet")
    # raw 缺 README
    (rroot / "gild" / "ds_noreadme").mkdir(parents=True)
    pd.DataFrame({"x": [1]}).to_parquet(rroot / "gild" / "ds_noreadme" / "2024.parquet")
    # raw 有 README 无 parquet
    (rroot / "gild" / "ds_nopq").mkdir(parents=True)
    (rroot / "gild" / "ds_nopq" / "README.md").write_text("# ds_nopq", encoding="utf-8")

    return {"src": src, "matrix": mroot, "raw": rroot}


def _codes(report) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for i in report.issues:
        out.setdefault(i.code, []).append(i.target)
    return out


def test_matrix_three_way_codes(pools):
    r = audit(pools["matrix"], pools["raw"], matrix_src_root=pools["src"])
    codes = _codes(r)
    assert "gild_test_not_built" in codes.get("matrix_not_built", [])
    assert "gild_test_orphan" in codes.get("matrix_no_class", [])
    assert "gild_test_nomd" in codes.get("missing_md", [])
    assert "gild_test_onlymd" in codes.get("missing_parquet", [])
    assert "gild_test_badmd" in codes.get("md_section_missing", [])
    # 单产出漂移命中, 多产出/正常不误报
    assert "gild_test_drift" in codes.get("md_class_drift", [])
    assert "gild_test_multi" not in codes.get("md_class_drift", [])
    assert "gild_test_built" not in codes.get("md_class_drift", [])
    # missing_md 是 error → passed False
    assert r.passed is False
    # 计数: 文档 stem (README/catalog) 不计入 matrix
    assert "README" not in codes.get("matrix_no_class", [])


def test_raw_readme_alignment(pools):
    r = audit(pools["matrix"], pools["raw"], matrix_src_root=pools["src"])
    codes = _codes(r)
    assert "gild/ds_noreadme" in codes.get("raw_readme_missing", [])
    assert "gild/ds_nopq" in codes.get("raw_parquet_missing", [])
    # ds_ok 三方齐, 不报
    assert not any("ds_ok" in t for t in codes.get("raw_readme_missing", []))


def test_deep_mode_layout_and_watermark(pools):
    # md 时间范围末端 2020-01-01, 实际水位 2024-01-02 → md_time_stale
    (pools["matrix"] / "gild_test_built.md").write_text(
        _md("gild_test_built", time_range="2010-01-01 - 2020-01-01"), encoding="utf-8"
    )
    r = audit(pools["matrix"], pools["raw"], matrix_src_root=pools["src"], deep=True)
    codes = _codes(r)
    assert "gild_test_built" in codes.get("md_time_stale", [])


def test_deep_raw_field_drift(pools):
    # README 声明导出 missing_col, parquet 无 → raw_field_drift
    (pools["raw"] / "gild" / "ds_ok" / "README.md").write_text(
        "# ds_ok\n| 列名(本地) | 是否导出 |\n|---|---|\n| symbol | ✅ |\n| ghost_col | ✅ |\n",
        encoding="utf-8",
    )
    r = audit(pools["matrix"], pools["raw"], matrix_src_root=pools["src"], deep=True)
    codes = _codes(r)
    assert "gild/ds_ok" in codes.get("raw_field_drift", [])


def test_audit_md_4_sections_skips_docs(pools):
    issues = audit_md_4_sections(pools["matrix"])
    targets = {i.target for i in issues}
    assert "gild_test_badmd" in targets
    assert "README" not in targets and "catalog" not in targets
    assert "gild_test_built" not in targets  # 4 节齐


def test_write_report_roundtrip(pools, tmp_path):
    r = audit(pools["matrix"], pools["raw"], matrix_src_root=pools["src"])
    out = write_report(r, root=tmp_path / "dq_reports")
    assert out.exists()
    import json

    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["n_matrix_classes"] >= 1
    assert "issues" in data and isinstance(data["issues"], list)
