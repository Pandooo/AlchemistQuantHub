"""test_aqh_cli_parity — I1 AQH 包化纯迁移 parity 测试。

校验:
1. `python -m AQH --help` 与 `bin/aqh --help` 输出一致 (两入口同一实现)
2. 两入口子命令清单一致 (init/doctor/data/smoke/plugin/submit/upgrade)
3. `from AQH.cli import main` 可 import; AQH.workspace.ROOT 指向仓库根
4. render_settings.py 渲染产物: 含 data_pool/team 段、不含 oss/data_sources 段、state_db url 置空

全部走 subprocess/合成路径, 不碰真实数据池。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VENV_PY = REPO / ".venv" / "bin" / "python"
PY = str(VENV_PY) if VENV_PY.exists() else sys.executable

# AQH 顶层包直接从仓库根 import (editable 装载缺位时兜底)
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

EXPECTED_SUBCOMMANDS = {"init", "doctor", "data", "smoke", "plugin", "submit", "upgrade"}


def _help_output(cmd: list[str]) -> str:
    r = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
    assert r.returncode == 0, f"{cmd} 退出码 {r.returncode}: {r.stderr[:300]}"
    return r.stdout


def _subcommands(help_text: str) -> set[str]:
    m = re.search(r"\{([a-z,-]+)\}", help_text)
    assert m, f"help 输出未见子命令清单: {help_text[:200]}"
    return set(m.group(1).split(","))


def test_help_parity():
    """python -m AQH --help 与 bin/aqh --help 输出逐字一致。"""
    h_pkg = _help_output([PY, "-m", "AQH", "--help"])
    h_bin = _help_output([PY, str(REPO / "bin" / "aqh"), "--help"])
    assert h_pkg == h_bin


def test_subcommand_surface():
    """两入口子命令清单一致且等于预期集合。"""
    h_pkg = _help_output([PY, "-m", "AQH", "--help"])
    h_bin = _help_output([PY, str(REPO / "bin" / "aqh"), "--help"])
    assert _subcommands(h_pkg) == EXPECTED_SUBCOMMANDS
    assert _subcommands(h_bin) == EXPECTED_SUBCOMMANDS


def test_import_and_root():
    """AQH.cli.main 可 import; workspace.ROOT 指向仓库根。"""
    from AQH import workspace
    from AQH.cli import main

    assert callable(main)
    assert workspace.ROOT == REPO
    assert (workspace.ROOT / "pyproject.toml").exists()


def test_render_settings(tmp_path):
    """dist 渲染产物: 含 data_pool/team, 无 oss/data_sources 顶层节, state_db url 置空。"""
    out = tmp_path / "settings.example.yaml"
    r = subprocess.run(
        [PY, str(REPO / "scripts" / "dist" / "render_settings.py"), str(out)],
        cwd=str(REPO), capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr[:300]
    text = out.read_text(encoding="utf-8")
    assert re.search(r"^data_pool:", text, re.M), "渲染产物缺 data_pool 段"
    assert re.search(r"^team:", text, re.M), "渲染产物缺 team 段"
    assert "ricequant_cn_eq_stock_quote_1d_close" in text, "core_matrix 清单缺失"
    assert not re.search(r"^oss:", text, re.M), "oss 段未裁剪"
    assert not re.search(r"^data_sources:", text, re.M), "data_sources 段未裁剪"
    assert re.search(r'^state_db:\n  url: ""', text, re.M), "state_db url 未置空"
