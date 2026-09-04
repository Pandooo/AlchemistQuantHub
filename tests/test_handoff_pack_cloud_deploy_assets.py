"""handoff 交付包对 `cloud_deploy/` 的排除边界回归门。

背景 (2026-09-04): `bundle_format.EXCLUDE_DIRS` 曾整目录排除 `cloud_deploy`, 把它
当成纯构建产物目录。但它是**共享目录** —— 云打包工具产物与研究员手写、已入 git 的
部署资产同住一层 (所有权表见 agent/skills/compute/featurize/SKILL.md §5.3.1)。
以 `factor/panyue/us_abcm_research/cloud_deploy/` 为例, 25 个手写文件被整体排除,
其中 `us_execution.py` 被该项目 SPEC §7.3 `run_identity` 的 SHA 组成显式引用 ——
接收方缺它就无法复算 run identity。

修复口径: 只排除 `cloud_deploy/` 下的 6 个工具生成条目 (`CLOUD_DEPLOY_GENERATED`,
与两份云 `pack.py#GENERATED_ENTRIES` 同一份清单), 手写资产照收。本文件锁住四件事:

1. 手写资产 (真模块 / 校验脚本 / 运行脚本 / 站点钩子 / 配置 / runbook / 手写子目录) 进包;
2. 6 个生成条目仍被排除 —— 尤其 `data/` 是指向 `.data/matrix/` 的符号链接目录,
   matrix 依赖走 contract/bundle 独立通道, 不得从 research 镜像搭便车;
3. 排除锚定在 `cloud_deploy/<entry>` 直接子条目上, 不误伤 research 根的
   `manifest.json` (pipeline_method 事实源) 与其他目录的同名文件;
4. `CLOUD_DEPLOY_GENERATED` 与 featurize / autodl 两份 `GENERATED_ENTRIES` 不漂移。

    .venv/bin/pytest tests/test_handoff_pack_cloud_deploy_assets.py
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.skills.handoff.handoff import bundle_format as bf  # noqa: E402

PACK_SCRIPTS = {
    "featurize": ROOT / "agent/skills/compute/featurize/scripts/pack.py",
    "autodl": ROOT / "agent/skills/compute/autodl/scripts/pack.py",
}

# us_abcm_research/cloud_deploy/ 真实手写资产形态取样 (文件名照搬真实项目, 内容合成):
# 真模块 / 校验脚本 / 平台运行脚本 / 站点钩子 / 平台配置 / runbook。
HANDWRITTEN = (
    "us_execution.py",
    "validate_required_matrices.py",
    "validate_us_acs_info_freeze.py",
    "validate_us_fmp_refilter_audit.py",
    "run_r4_full_chain_v0335_h20.sh",
    "sitecustomize.py",
    "settings.aliyuncs.yaml",
    "DEPLOY_R2_ALIYUN.md",
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def research_dir(tmp_path: Path) -> Path:
    """合成一个 factor research 目录, 形态对齐 us_abcm_research。"""
    target = tmp_path / "factor" / "panyue" / "synth_research"

    # research 顶层 (同名文件锚定用例: manifest.json 必须进包)
    _write(target / "SPEC.md", "# SPEC\n")
    _write(target / "manifest.json", '{"pipeline_method": {}}\n')
    _write(target / "factor.py", "class F: ...\n")
    _write(target / "exploration" / "train_r2.py", "print('train')\n")

    # rounds: 默认只收 *.md
    _write(target / "rounds" / "r1" / "REPORT.md", "# round 报告\n")
    _write(target / "rounds" / "r1" / "run.sh", "echo rounds 手写脚本\n")
    (target / "rounds" / "r1" / "factors").mkdir(parents=True)
    (target / "rounds" / "r1" / "factors" / "score.parquet").write_bytes(b"PAR1")

    deploy = target / "cloud_deploy"
    deploy.mkdir()

    # ① 手写资产 (必须进包)
    for name in HANDWRITTEN:
        _write(deploy / name, f"handwritten: {name}\n")
    _write(deploy / "notes" / "runbook.md", "手写子目录内容\n")

    # ② 工具生成条目 (必须排除)
    _write(deploy / "manifest.json", '{"generated": true}\n')
    _write(deploy / "run.sh", "echo generated run\n")
    _write(deploy / "setup.sh", "echo generated setup\n")
    (deploy / "code.tar.gz").write_bytes(b"\x1f\x8b generated tarball")
    _write(deploy / "code" / "config" / "settings.yaml", "paths: {}\n")

    # ③ data/ 是指向 .data/matrix/ 的符号链接目录 (目录式单日存储 → 链接指向目录)
    real_matrix_dir = tmp_path / ".data" / "matrix" / "fmp_us_acs_eod_1d_close"
    _write(real_matrix_dir / "2026-09-03.parquet", "PAR1")
    real_matrix_md = tmp_path / ".data" / "matrix" / "fmp_us_acs_eod_1d_close.md"
    _write(real_matrix_md, "# matrix 元数据\n")
    (deploy / "data" / "matrix").mkdir(parents=True)
    (deploy / "data" / "matrix" / "fmp_us_acs_eod_1d_close.parquet").symlink_to(real_matrix_dir)
    (deploy / "data" / "matrix" / "fmp_us_acs_eod_1d_close.md").symlink_to(real_matrix_md)

    # ④ 通用排除项在 cloud_deploy/ 内同样生效
    _write(deploy / "__pycache__" / "us_execution.cpython-313.pyc", "cache\n")
    (deploy / "checkpoints").mkdir()
    (deploy / "checkpoints" / "ep10.pt").write_bytes(b"ckpt")

    return target


def _packed(target: Path, **kwargs) -> set[str]:
    return {
        p.relative_to(target).as_posix()
        for p in bf.iter_research_files(target, **kwargs)
    }


def test_handwritten_cloud_deploy_assets_are_packed(research_dir):
    """核心门: cloud_deploy/ 下研究员手写的部署资产必须随交付包分发。"""
    packed = _packed(research_dir)

    for name in HANDWRITTEN:
        assert f"cloud_deploy/{name}" in packed, f"手写资产被排除在交付包外: {name}"
    assert "cloud_deploy/notes/runbook.md" in packed, "手写子目录被排除"
    assert "cloud_deploy/us_execution.py" in packed, (
        "us_execution.py 被 SPEC §7.3 run_identity 的 SHA 组成引用, 缺它无法复算 run identity"
    )


def test_generated_entries_are_excluded(research_dir):
    """另一半语义: 6 个工具生成条目仍不进包 (可由接收侧重新 pack 重建)。"""
    packed = _packed(research_dir)

    for rel in (
        "cloud_deploy/manifest.json",
        "cloud_deploy/run.sh",
        "cloud_deploy/setup.sh",
        "cloud_deploy/code.tar.gz",
        "cloud_deploy/code/config/settings.yaml",
    ):
        assert rel not in packed, f"工具生成物不应进交付包: {rel}"

    leaked = {rel for rel in packed if rel.startswith("cloud_deploy/data/")}
    assert not leaked, (
        f"cloud_deploy/data/ 是指向 .data/matrix/ 的符号链接目录, matrix 依赖走 "
        f"contract/bundle 独立通道, 不得从 research 镜像搭便车: {sorted(leaked)}"
    )


def test_symlinks_are_never_followed(research_dir, tmp_path):
    """符号链接既不入包, 也不被下钻 (真实 matrix 内容不得经 research 镜像逃逸)。"""
    packed = _packed(research_dir)

    assert not any("fmp_us_acs_eod_1d_close" in rel for rel in packed)
    assert not any(rel.endswith(".parquet") for rel in packed)

    # 非生成条目下的符号链接同样不跟随 (排除规则不是唯一防线)
    outside = tmp_path / "outside" / "secret.md"
    _write(outside, "包外内容\n")
    (research_dir / "cloud_deploy" / "linked_docs").symlink_to(outside.parent)

    packed_again = _packed(research_dir)
    assert not any("secret.md" in rel for rel in packed_again), (
        "rglob 下钻了符号链接目录, 包外文件逃逸进交付包"
    )


def test_exclusion_is_anchored_under_cloud_deploy(research_dir):
    """锚定校验: 同名文件在 cloud_deploy/ 之外不受影响。"""
    packed = _packed(research_dir)

    assert "manifest.json" in packed, "research 根 manifest.json 是 pipeline_method 事实源, 不可误伤"
    assert "SPEC.md" in packed
    assert "factor.py" in packed
    assert "exploration/train_r2.py" in packed

    # rounds 规则未受影响: 默认只收 *.md
    assert "rounds/r1/REPORT.md" in packed
    assert "rounds/r1/run.sh" not in packed
    assert "rounds/r1/factors/score.parquet" not in packed
    assert "rounds/r1/run.sh" in _packed(research_dir, include_rounds=True)


def test_generic_exclude_dirs_still_apply_inside_cloud_deploy(research_dir):
    """cloud_deploy/ 解禁不等于放行其内部的缓存与 checkpoint。"""
    packed = _packed(research_dir)

    assert not any("__pycache__" in rel for rel in packed)
    assert not any(rel.endswith(".pt") for rel in packed)


@pytest.mark.parametrize("tag", sorted(PACK_SCRIPTS))
def test_generated_list_matches_compute_pack_scripts(tag):
    """防漂移: 云 pack 新增生成物却没同步到 handoff, 会把新产物打进交付包。"""
    spec = importlib.util.spec_from_file_location(f"_aqh_pack_{tag}", PACK_SCRIPTS[tag])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 装饰器需要模块已注册
    spec.loader.exec_module(module)

    assert set(module.GENERATED_ENTRIES) == set(bf.CLOUD_DEPLOY_GENERATED), (
        f"{tag}/pack.py#GENERATED_ENTRIES 与 bundle_format.CLOUD_DEPLOY_GENERATED 不一致: "
        f"{sorted(set(module.GENERATED_ENTRIES) ^ set(bf.CLOUD_DEPLOY_GENERATED))}"
    )
