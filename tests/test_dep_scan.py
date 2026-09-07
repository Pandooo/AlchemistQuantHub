"""dep_scan 依赖发现单测 — 花括号展开 / 目录形态解析 / 载荷与 SPEC 咨询分离。

覆盖三处历史缺口:

1. ``scan_spec_dep_candidates`` 的正则字符类不含 ``{ , }``, 导致 SPEC §5 的
   ``a_b_{x,y,z}`` 集合写法**整行提不出任何候选** (不是漏一个)。
2. matrix 自 2026-07-07 改目录形态后, 解析只认扁平 ``<name>.parquet``。
3. SPEC 是跨历史文档 (含退役 matrix 与"中间层, 不直接消费"的溯源层),
   并入部署载荷会让每次上传翻倍 —— SPEC 只作咨询, 载荷由
   ``factor_class.dependencies`` + AST 实际读取驱动。
"""

from __future__ import annotations

import textwrap
import time
from pathlib import Path

import pytest

from quant_core.factor import dep_scan

# ── fixture helpers ───────────────────────────────────────────────────


def _make_matrix(root: Path, name: str, *, form: str = "dir", md: bool = True) -> Path:
    """在合成 root 下造一个 matrix (目录形态 / 扁平 parquet 形态)。"""
    matrix_dir = root / ".data" / "matrix"
    matrix_dir.mkdir(parents=True, exist_ok=True)
    # 体积须大到 round(size_mb, 1) 不为 0, 否则测不出"目录体积按 rglob 累加"
    block = b"x" * (256 * 1024)
    if form == "dir":
        target = matrix_dir / name
        target.mkdir()
        (target / "2020.parquet").write_bytes(block)
        (target / "2021.parquet").write_bytes(block)
    else:
        target = matrix_dir / f"{name}.parquet"
        target.write_bytes(block)
    if md:
        (matrix_dir / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    return target


FACTOR_PY_TEMPLATE = '''\
from quant_core.factor import BaseFactor, Dependency

MX_CLOSE = "{close}"
{extra_consts}

class Factor(BaseFactor):
    factor_code = "SYNTH"
    factor_name = "synthetic"
    author = "tester"
    version = "0.1.0"
    dependencies = (Dependency(field=MX_CLOSE, window={window}),)

    def calc(self, data, *, data_meta=None):
        return data[MX_CLOSE].iloc[-1]
'''


def _make_research(
    root: Path,
    *,
    close: str,
    window: int = 3000,
    extra_consts: str = "",
    spec_text: str | None = None,
) -> Path:
    """造一个最小 research 目录 (exploration/factor.py + SPEC.md)。"""
    target_dir = root / "factor" / "tester" / "synth_research"
    (target_dir / "exploration").mkdir(parents=True)
    (target_dir / "exploration" / "factor.py").write_text(
        FACTOR_PY_TEMPLATE.format(close=close, window=window, extra_consts=extra_consts),
        encoding="utf-8",
    )
    if spec_text is not None:
        (target_dir / "SPEC.md").write_text(textwrap.dedent(spec_text), encoding="utf-8")
    return target_dir


# ── 1. 花括号展开 ─────────────────────────────────────────────────────


def test_expand_brace_single_group():
    assert dep_scan.expand_brace_names(
        "fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}"
    ) == [
        "fmp_us_acs_eod_mdl_1d_open",
        "fmp_us_acs_eod_mdl_1d_high",
        "fmp_us_acs_eod_mdl_1d_low",
        "fmp_us_acs_eod_mdl_1d_close",
        "fmp_us_acs_eod_mdl_1d_volume",
    ]


def test_expand_brace_group_in_middle():
    """SPEC 里有 `a_{x,y}_suffix` 这种花括号非结尾的写法。"""
    assert dep_scan.expand_brace_names(
        "fmp_us_acs_eod_clean_1d_{open,close}_total_return_adj"
    ) == [
        "fmp_us_acs_eod_clean_1d_open_total_return_adj",
        "fmp_us_acs_eod_clean_1d_close_total_return_adj",
    ]


def test_expand_brace_multiple_groups_cartesian():
    assert dep_scan.expand_brace_names("fmp_a_{x,y}_b_{1,2}") == [
        "fmp_a_x_b_1",
        "fmp_a_x_b_2",
        "fmp_a_y_b_1",
        "fmp_a_y_b_2",
    ]


def test_expand_brace_strips_whitespace_and_newlines():
    """SPEC 有跨行写法, 组内含空格与换行。"""
    token = "gild_us_eq_stock_{1d_is_active, 1d_ipo_days,\n  static_secu_category}"
    assert dep_scan.expand_brace_names(token) == [
        "gild_us_eq_stock_1d_is_active",
        "gild_us_eq_stock_1d_ipo_days",
        "gild_us_eq_stock_static_secu_category",
    ]


def test_expand_brace_passthrough_without_braces():
    assert dep_scan.expand_brace_names("fmp_us_acs_eod_nominal_1d_close") == [
        "fmp_us_acs_eod_nominal_1d_close"
    ]


def test_expand_brace_rejects_empty_alternative():
    assert dep_scan.expand_brace_names("fmp_a_{x,,y}") == []


def test_expand_brace_respects_limit():
    token = "fmp_{a,b,c}_{d,e,f}_{g,h,i}"  # 27 种
    assert len(dep_scan.expand_brace_names(token)) == 27
    assert dep_scan.expand_brace_names(token, limit=10) == []


def test_expand_brace_filters_non_matrix_shapes():
    """展开后不像 matrix 名 (单段) 的一律丢弃。"""
    assert dep_scan.expand_brace_names("a{b,c}") == []


# ── 2. SPEC 扫描: 花括号写法必须提得出候选 ──────────────────────────────


def test_scan_spec_extracts_brace_group(tmp_path: Path):
    spec = tmp_path / "SPEC.md"
    spec.write_text(
        textwrap.dedent(
            """\
            ## §5 数据合约

            | 池层行情 | `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}` | 全量 |
            | 上市退市 | `fmp_us_security_static_{listed_date,delisted_date}` | 快照 |
            | 类型状态 | `fmp_us_security_static_{is_etf,is_fund,is_primary_common_non_adr}` |
            | 身份字段 | `fmp_us_security_profile_static_{cik,cusip,isin,as_of}` |
            | 单名 | `fmp_us_acs_eod_nominal_1d_close` |
            """
        ),
        encoding="utf-8",
    )
    names = set(dep_scan.scan_spec_dep_candidates(spec))
    # 花括号写法整行不再静默丢失
    assert "fmp_us_acs_eod_mdl_1d_open" in names
    assert "fmp_us_acs_eod_mdl_1d_volume" in names
    assert "fmp_us_security_static_listed_date" in names
    assert "fmp_us_security_static_delisted_date" in names
    assert "fmp_us_security_static_is_primary_common_non_adr" in names
    assert "fmp_us_security_profile_static_as_of" in names
    # 无花括号的老写法不回归
    assert "fmp_us_acs_eod_nominal_1d_close" in names
    assert len(names) == 5 + 2 + 3 + 4 + 1


def test_scan_spec_sources_are_spec_only(tmp_path: Path):
    spec = tmp_path / "SPEC.md"
    spec.write_text("`fmp_a_1d_{x,y}`\n", encoding="utf-8")
    candidates = dep_scan.scan_spec_dep_candidates(spec)
    assert all(c["sources"] == {dep_scan.SPEC_SOURCE} for c in candidates.values())


def test_scan_spec_is_linear_on_large_document(tmp_path: Path):
    """★ 回归守卫: 提取正则必须线性回溯。

    早期版本把整套语法塞进正则 (``(?:[a-z0-9_]+|<group>)*``), 嵌套量词在
    219 KB 的真实 SPEC.md 上灾难性回溯 —— 单次 finditer 跑 5 分钟不返回。
    这里造一份同量级、含大量未闭合反引号与花括号噪音的文档做上限守卫。
    """
    noise = (
        "| 池层 | `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}` | 全量 |\n"
        "> 说明 `未闭合的反引号与 {花括号} 噪音 abcdefghijklmnopqrstuvwxyz_0123456789\n"
        "~~`fmp_retired_1d_{a,b}`~~ 与 `不合法 名字` 混排\n"
    )
    spec = tmp_path / "SPEC.md"
    spec.write_text(noise * 900, encoding="utf-8")  # ≈ 200 KB
    assert spec.stat().st_size > 150_000

    start = time.perf_counter()
    names = set(dep_scan.scan_spec_dep_candidates(spec))
    elapsed = time.perf_counter() - start

    assert elapsed < 5.0, f"SPEC 扫描退化为非线性: {elapsed:.1f}s"
    assert "fmp_us_acs_eod_mdl_1d_close" in names


def test_scan_spec_skips_manual_accept(tmp_path: Path):
    spec = tmp_path / "SPEC.md"
    spec.write_text("`manual_accept_{a,b}` `fmp_a_1d_x`\n", encoding="utf-8")
    assert set(dep_scan.scan_spec_dep_candidates(spec)) == {"fmp_a_1d_x"}


# ── 3. 目录形态 matrix 解析 ───────────────────────────────────────────


def test_resolve_directory_form_matrix(tmp_path: Path):
    _make_matrix(tmp_path, "fmp_us_acs_eod_mdl_1d_close", form="dir")
    candidates: dict[str, dict] = {}
    dep_scan.add_dep_candidate(
        candidates, "fmp_us_acs_eod_mdl_1d_close", window=3000, source="ast"
    )
    deps, warnings = dep_scan.resolve_data_deps(candidates, root=tmp_path)
    assert warnings == []
    assert len(deps) == 1
    dep = deps[0]
    assert dep["name"] == "fmp_us_acs_eod_mdl_1d_close"
    assert dep["layer"] == "matrix"
    assert dep["path"] == ".data/matrix/fmp_us_acs_eod_mdl_1d_close"
    assert dep["exists"] is True
    assert dep["metadata_exists"] is True
    assert dep["metadata_path"] == ".data/matrix/fmp_us_acs_eod_mdl_1d_close.md"
    assert dep["size_mb"] > 0  # 目录体积按 rglob 累加, 不是 0
    assert dep["window"] == 3000


def test_resolve_flat_parquet_form_still_works(tmp_path: Path):
    """历史扁平产物兼容 (2026-07-07 前的形态)。"""
    _make_matrix(tmp_path, "wind_legacy_1d_close", form="flat")
    candidates: dict[str, dict] = {}
    dep_scan.add_dep_candidate(candidates, "wind_legacy_1d_close", source="ast")
    deps, warnings = dep_scan.resolve_data_deps(candidates, root=tmp_path)
    assert warnings == []
    assert deps[0]["path"] == ".data/matrix/wind_legacy_1d_close.parquet"
    assert deps[0]["size_mb"] > 0


def test_ast_string_constant_resolves_directory_form(tmp_path: Path):
    """模块级字符串常量分支对目录形态 matrix 必须判 True (曾是死代码)。"""
    _make_matrix(tmp_path, "fmp_us_security_static_listed_date", form="dir")
    target_dir = _make_research(
        tmp_path,
        close="fmp_us_security_static_listed_date",
        spec_text="`fmp_us_security_static_listed_date`\n",
    )
    candidates = dep_scan.scan_ast_matrix_dep_candidates(target_dir, root=tmp_path)
    assert "fmp_us_security_static_listed_date" in candidates
    assert "ast.string_constant" in candidates["fmp_us_security_static_listed_date"]["sources"]


# ── 4. 载荷集 / SPEC 咨询集分离 ────────────────────────────────────────


def test_spec_only_candidate_stays_out_of_payload(tmp_path: Path):
    for suffix in ("open", "high", "low", "close"):
        _make_matrix(tmp_path, f"fmp_x_1d_{suffix}", form="dir")
    target_dir = _make_research(
        tmp_path,
        close="fmp_x_1d_close",
        window=3000,
        spec_text="| 四价 | `fmp_x_1d_{open,high,low,close}` | 全量 |\n",
    )

    scan = dep_scan.scan_research_deps_detailed(target_dir, root=tmp_path)

    payload_names = {d["name"] for d in scan.payload}
    assert payload_names == {"fmp_x_1d_close"}, "SPEC-only 候选不得进入部署载荷"
    assert {d["name"] for d in scan.advisory} == {
        "fmp_x_1d_open", "fmp_x_1d_high", "fmp_x_1d_low", "fmp_x_1d_close",
    }
    assert scan.spec_only == ["fmp_x_1d_high", "fmp_x_1d_low", "fmp_x_1d_open"]
    assert scan.code_only == []
    # 载荷体积严格小于 SPEC 咨询集 —— 这正是不打包 SPEC 的理由
    assert scan.payload_mb < scan.advisory_mb
    assert any("SPEC 声明但代码未读取" in w for w in scan.warnings)


def test_factor_class_dependency_drives_payload_window(tmp_path: Path):
    _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    target_dir = _make_research(tmp_path, close="fmp_x_1d_close", window=3000)
    scan = dep_scan.scan_research_deps_detailed(target_dir, root=tmp_path)
    dep = next(d for d in scan.payload if d["name"] == "fmp_x_1d_close")
    assert "factor_class.dependencies" in dep["sources"]
    assert dep["window"] == 3000


def test_code_only_drift_is_reported(tmp_path: Path):
    """代码读取但 SPEC 未声明 —— 真正该拦的一向。"""
    _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    _make_matrix(tmp_path, "fmp_x_1d_volume", form="dir")
    target_dir = _make_research(
        tmp_path,
        close="fmp_x_1d_close",
        extra_consts='MX_VOLUME = "fmp_x_1d_volume"',
        spec_text="`fmp_x_1d_close`\n",
    )

    scan = dep_scan.scan_research_deps_detailed(target_dir, root=tmp_path)

    assert {d["name"] for d in scan.payload} == {"fmp_x_1d_close", "fmp_x_1d_volume"}
    assert scan.code_only == ["fmp_x_1d_volume"]
    assert any(
        "合约漂移: 代码读取但 SPEC 未声明: fmp_x_1d_volume" == w for w in scan.warnings
    )


def test_spec_declared_missing_file_does_not_warn(tmp_path: Path):
    """SPEC 提到的已退役 matrix 本地无文件 — 咨询性, 不产生缺失告警。"""
    _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    target_dir = _make_research(
        tmp_path,
        close="fmp_x_1d_close",
        spec_text="`fmp_x_1d_close` ~~`fmp_retired_1d_{open,close}`~~ (0.3.37 退役)\n",
    )

    scan = dep_scan.scan_research_deps_detailed(target_dir, root=tmp_path)

    assert not any("未找到数据依赖文件" in w for w in scan.warnings)
    assert scan.spec_unresolved == ["fmp_retired_1d_close", "fmp_retired_1d_open"]
    assert {d["name"] for d in scan.payload} == {"fmp_x_1d_close"}


def test_spec_unresolved_drops_prose_identifiers(tmp_path: Path):
    """SPEC 正文的散字段名/超参不是 matrix, 不该计进"已退役"计数。"""
    _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    target_dir = _make_research(
        tmp_path,
        close="fmp_x_1d_close",
        spec_text=(
            "`fmp_x_1d_close` 的索引是 `ann_date` / `biz_date`, "
            "超参 `batch_size_dates` 与 `alpha_pred` 见 §3; "
            "已退役 `fmp_retired_1d_open`。\n"
        ),
    )
    scan = dep_scan.scan_research_deps_detailed(target_dir, root=tmp_path)
    assert scan.spec_unresolved == ["fmp_retired_1d_open"]


def test_payload_missing_file_still_warns(tmp_path: Path):
    """载荷侧缺文件必须告警 (与 SPEC 咨询集相反)。"""
    _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    target_dir = _make_research(tmp_path, close="fmp_x_1d_close")
    scan = dep_scan.scan_research_deps_detailed(
        target_dir, root=tmp_path, extra_names=["fmp_absent_1d_close"]
    )
    assert any("未找到数据依赖文件: fmp_absent_1d_close" in w for w in scan.warnings)


def test_manual_extra_names_enter_payload_without_drift(tmp_path: Path):
    _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    _make_matrix(tmp_path, "fmp_manual_1d_extra", form="dir")
    target_dir = _make_research(
        tmp_path, close="fmp_x_1d_close", spec_text="`fmp_x_1d_close`\n"
    )
    scan = dep_scan.scan_research_deps_detailed(
        target_dir, root=tmp_path, extra_names=["fmp_manual_1d_extra"]
    )
    assert {d["name"] for d in scan.payload} == {"fmp_x_1d_close", "fmp_manual_1d_extra"}
    # 手工补充不是代码读取, 不算合约漂移
    assert scan.code_only == []


def test_extra_data_paths_enter_payload(tmp_path: Path):
    target = _make_matrix(tmp_path, "fmp_x_1d_close", form="dir")
    _make_matrix(tmp_path, "fmp_x_1d_open", form="dir")
    target_dir = _make_research(tmp_path, close="fmp_x_1d_close")
    scan = dep_scan.scan_research_deps_detailed(
        target_dir,
        root=tmp_path,
        extra_paths=[str(target.parent / "fmp_x_1d_open")],
    )
    assert {d["name"] for d in scan.payload} == {"fmp_x_1d_close", "fmp_x_1d_open"}


# ── 5. 兼容签名 ───────────────────────────────────────────────────────


def test_scan_research_deps_tuple_returns_payload(tmp_path: Path):
    for suffix in ("open", "close"):
        _make_matrix(tmp_path, f"fmp_x_1d_{suffix}", form="dir")
    target_dir = _make_research(
        tmp_path, close="fmp_x_1d_close", spec_text="`fmp_x_1d_{open,close}`\n"
    )
    deps, warnings = dep_scan.scan_research_deps(target_dir, root=tmp_path)
    scan = dep_scan.scan_research_deps_detailed(target_dir, root=tmp_path)
    assert [d["name"] for d in deps] == [d["name"] for d in scan.payload]
    assert {d["name"] for d in deps} == {"fmp_x_1d_close"}
    assert warnings == scan.warnings


def test_resolve_data_deps_warn_missing_toggle(tmp_path: Path):
    candidates: dict[str, dict] = {}
    dep_scan.add_dep_candidate(candidates, "fmp_absent_1d_close", source="spec")
    _, warned = dep_scan.resolve_data_deps(candidates, root=tmp_path)
    _, silent = dep_scan.resolve_data_deps(candidates, root=tmp_path, warn_missing=False)
    assert warned and not silent


@pytest.mark.parametrize("attr", ["payload", "advisory", "spec_only", "code_only",
                                  "spec_unresolved", "warnings"])
def test_research_dep_scan_defaults(attr: str):
    assert getattr(dep_scan.ResearchDepScan(), attr) == []
