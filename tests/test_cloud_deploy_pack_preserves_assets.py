"""`cloud_deploy/` 目录所有权回归门 —— pack 不得删除研究员手写的部署资产。

背景 (2026-09-03): `pack.py pack <name>` 曾对目标的 `cloud_deploy/` 执行
`shutil.rmtree(deploy_dir)` 再 `mkdir`, 把整个目录当纯构建产物。但该目录同时
承载研究员手写、已入 git 的部署资产 —— `factor/panyue/us_abcm_research/cloud_deploy/`
下有 25 个此类文件 (`us_execution.py` 被 SPEC §7.3 `run_identity` 的 SHA 组成显式
引用, 另有 `validate_*.py` / 16 个 `run_*.sh` / `sitecustomize.py` /
`settings.aliyuncs.yaml` / `DEPLOY_R2_ALIYUN.md` 等) —— 一次打包即全部删除,
当时靠 `git checkout --` 恢复。

修复口径 (方案 b): pack 只重置自己生成的 6 个条目 (`GENERATED_ENTRIES`),
对清单之外的一切零触碰。本文件锁住三件事:

1. `reset_generated()` 清生成物、留手写文件 (含子目录与符号链接);
2. `pack()` 源码里不再出现整目录 `rmtree(deploy_dir)`;
3. `GENERATED_ENTRIES` 与 pack 实际写入的顶层条目保持同步 —— 新增生成物却忘了
   登记, 会留下陈旧产物, 在此处红灯。

两个云平台 skill (featurize / autodl) 是各自独立的 `pack.py` 副本, 且写入**同一个**
`cloud_deploy/` 目录, 故两份都要过门。

    .venv/bin/pytest tests/test_cloud_deploy_pack_preserves_assets.py
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PACK_SCRIPTS = {
    "featurize": ROOT / "agent/skills/compute/featurize/scripts/pack.py",
    "autodl": ROOT / "agent/skills/compute/autodl/scripts/pack.py",
}

# us_abcm_research/cloud_deploy/ 里真实存在的手写资产形态取样 (文件名照搬真实项目,
# 内容为合成占位): 真模块 / 校验脚本 / 运行脚本 / 站点钩子 / 配置 / 文档。
HANDWRITTEN = (
    "us_execution.py",
    "validate_required_matrices.py",
    "validate_us_acs_info_freeze.py",
    "sitecustomize.py",
    "settings.aliyuncs.yaml",
    "run_r4_full_chain_v0335_h20.sh",
    "DEPLOY_R2_ALIYUN.md",
)


def _load(tag: str):
    """按路径加载 skill 脚本 (两份同名 `pack.py`, 用不同模块名避免互相覆盖)。"""
    spec = importlib.util.spec_from_file_location(f"_aqh_pack_{tag}", PACK_SCRIPTS[tag])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 装饰器需要模块已注册
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=sorted(PACK_SCRIPTS))
def pack_mod(request):
    return _load(request.param)


def _make_deploy_dir(tmp_path: Path, generated: tuple[str, ...]) -> Path:
    """造一个 cloud_deploy/: 生成物 + 手写资产 + 手写子目录 + 手写符号链接。"""
    deploy_dir = tmp_path / "cloud_deploy"
    deploy_dir.mkdir()

    for entry in generated:
        target = deploy_dir / entry
        if entry == "code":  # _create_remote_settings 写的目录形态生成物
            (target / "config").mkdir(parents=True)
            (target / "config" / "settings.yaml").write_text("paths: {}\n")
        elif entry == "data":  # matrix 符号链接目录
            target.mkdir()
            real_matrix = tmp_path / "fake_matrix.parquet"
            real_matrix.write_bytes(b"PAR1")
            (target / "matrix").mkdir()
            (target / "matrix" / "mx.parquet").symlink_to(real_matrix)
        else:
            target.write_text(f"generated: {entry}\n")

    for name in HANDWRITTEN:
        (deploy_dir / name).write_text(f"handwritten: {name}\n")
    (deploy_dir / "notes").mkdir()
    (deploy_dir / "notes" / "runbook.md").write_text("手写子目录内容\n")
    real_note = tmp_path / "external_note.md"
    real_note.write_text("外部文件\n")
    (deploy_dir / "link_to_note.md").symlink_to(real_note)

    return deploy_dir


def test_reset_generated_preserves_handwritten_assets(pack_mod, tmp_path):
    """核心门: 清完生成物之后, 每一个手写文件仍在原地且内容未变。"""
    deploy_dir = _make_deploy_dir(tmp_path, pack_mod.GENERATED_ENTRIES)

    preserved = pack_mod.reset_generated(deploy_dir)

    for name in HANDWRITTEN:
        path = deploy_dir / name
        assert path.is_file(), f"手写资产被删除: {name}"
        assert path.read_text() == f"handwritten: {name}\n", f"手写资产被改写: {name}"
    assert (deploy_dir / "notes" / "runbook.md").read_text() == "手写子目录内容\n"
    assert (deploy_dir / "link_to_note.md").is_symlink()
    assert (tmp_path / "external_note.md").exists(), "符号链接的目标被跟随删除"

    assert set(preserved) == {*HANDWRITTEN, "notes", "link_to_note.md"}


def test_reset_generated_clears_generated_entries(pack_mod, tmp_path):
    """另一半语义: 生成物必须被整条目清干净 (保持"干净重建")。"""
    deploy_dir = _make_deploy_dir(tmp_path, pack_mod.GENERATED_ENTRIES)
    linked_matrix = tmp_path / "fake_matrix.parquet"

    pack_mod.reset_generated(deploy_dir)

    for entry in pack_mod.GENERATED_ENTRIES:
        path = deploy_dir / entry
        assert not path.exists() and not path.is_symlink(), f"生成物未清除: {entry}"
    assert linked_matrix.exists(), "data/ 下的符号链接被解引用删掉了真实 matrix"


def test_reset_generated_on_fresh_dir(pack_mod, tmp_path):
    """首次打包 (空目录 / 生成物不存在) 不应报错。"""
    deploy_dir = tmp_path / "cloud_deploy"
    deploy_dir.mkdir()
    assert pack_mod.reset_generated(deploy_dir) == []


def test_pack_does_not_rmtree_whole_deploy_dir(pack_mod):
    """回归锚: 禁止把整目录 rmtree 的写法重新长回来。"""
    source = PACK_SCRIPTS[pack_mod.__name__.removeprefix("_aqh_pack_")].read_text()
    assert "shutil.rmtree(deploy_dir)" not in source, (
        "cloud_deploy/ 同时存放手写部署资产, 不可整目录 rmtree; "
        "只允许 reset_generated() 按 GENERATED_ENTRIES 白名单清理"
    )


def test_generated_entries_covers_everything_pack_writes(pack_mod):
    """白名单与实际写入同步: 源码里 `deploy_dir / "x"` 的顶层 x 必须已登记。"""
    source = PACK_SCRIPTS[pack_mod.__name__.removeprefix("_aqh_pack_")].read_text()
    written = set(re.findall(r'deploy_dir\s*/\s*"([^"/]+)"', source))
    unregistered = written - set(pack_mod.GENERATED_ENTRIES)
    assert not unregistered, (
        f"这些条目由 pack 写入但不在 GENERATED_ENTRIES 中, 重新打包时会留下陈旧产物: "
        f"{sorted(unregistered)}"
    )
