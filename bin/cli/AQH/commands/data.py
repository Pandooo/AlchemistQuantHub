"""data — 数据池同步 (pull 只读镜像 / push-registry 上收 draft contracts)。"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from AQH.workspace import ROOT, VENV_PY, _bad, _ok, _run, _settings


def _rsync(src: Path, dst: Path, *patterns: str) -> int:
    """rsync 数据池 → 本地镜像 (只读拉取)。patterns 为 --include 文件名模式。"""
    dst.mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-a", "--prune-empty-dirs"]
    if patterns:
        cmd += ["--include=*/"]
        cmd += [f"--include={p}" for p in patterns]
        cmd += ["--exclude=*"]
    cmd += [str(src) + "/", str(dst) + "/"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr.strip()[:300], file=sys.stderr)
    return r.returncode


def cmd_data(args: argparse.Namespace) -> int:
    cfg = _settings()
    pool = Path(((cfg.get("data_pool") or {}).get("remote") or "").strip() or "/nonexistent")
    if not pool.exists():
        print(f"✗ 数据池不可达: {pool} (settings.yaml data_pool.remote)")
        return 1

    if args.action == "push-registry":
        return _push_registry(cfg, pool)
    if args.action != "pull":
        print("当前支持: aqh data {pull|push-registry}")
        return 1

    print(f"📥 aqh data pull ← {pool}")
    failures = 0

    # 注册声明 (raw + matrix 回放契约) — 池侧 registry-export 快照 → 本地库 import
    if args.registry or args.core:
        src = pool / "_registry" / "export"
        if src.exists():
            dst = ROOT / ".data" / "_registry" / "export"
            rc = _rsync(src, dst)
            (_ok if rc == 0 else _bad)("注册快照同步 (.data/registry_export/)")
            failures += rc != 0
            if rc == 0:
                for kind, path in (("raw", dst / "raw_registry.yaml"), ("matrix", dst / "matrix_contracts")):
                    if Path(path).exists():
                        r = _run([str(VENV_PY), "-m", "quant_core.state_index", "registry-import", kind, str(path)],
                                 capture_output=True, text=True)
                        (_ok if r.returncode == 0 else _bad)(f"registry-import {kind} → 本地状态库")
                        failures += r.returncode != 0
        else:
            _bad("池中无 _registry/export/ (管理员侧跑 bin/backup_state_db.sh 生成快照)")
            failures += 1

    # raw 只读镜像 (研究员自建 matrix 的输入; 接入/更新仍归管理员)
    for ds in args.raw or []:
        src = pool / "raw" / ds
        if not src.exists():
            _bad(f"raw 池中不存在: {ds} — 提数据需求单 (inbox)")
            failures += 1
            continue
        rc = _rsync(src, ROOT / ".data" / "raw" / ds)
        (_ok if rc == 0 else _bad)(f"raw 只读镜像: {ds}")
        failures += rc != 0

    names: list[str] = []
    if args.matrix:
        names = args.matrix
    elif args.core:
        names = ((cfg.get("data_pool") or {}).get("pull") or {}).get("core_matrix") or []
        if not names:
            print("✗ settings data_pool.pull.core_matrix 为空")
            return 1
    elif not (args.standard or args.registry or args.raw):
        names = ((cfg.get("data_pool") or {}).get("pull") or {}).get("core_matrix") or []

    for name in names:
        src_dir = pool / "matrix" / name
        src_pq = pool / "matrix" / f"{name}.parquet"
        dst = ROOT / ".data" / "matrix"
        dst.mkdir(parents=True, exist_ok=True)
        if src_dir.is_dir() and any(src_dir.glob("*.parquet")):
            rc = _rsync(src_dir, dst / name)
            if rc != 0:
                _bad(f"matrix 目录同步失败: {name}")
                failures += 1
                continue
        elif src_pq.is_file():
            shutil.copy2(src_pq, dst / src_pq.name)
        else:
            _bad(f"matrix 池中不存在: {name}")
            failures += 1
            continue
        src_md = pool / "matrix" / f"{name}.md"
        if src_md.exists():
            shutil.copy2(src_md, dst / src_md.name)
        _ok(name)

    if args.standard:
        for mod in ("factor", "strategy"):
            src = pool / mod
            if src.exists():
                rc = _rsync(src, ROOT / ".data" / mod)
                (_ok if rc == 0 else _bad)(f"standard 两域镜像: {mod} (code+result)")
                failures += rc != 0

    # state_index 重建 (镜像变化后)
    r = _run([str(VENV_PY), "-m", "quant_core.state_index", "rebuild"], capture_output=True, text=True)
    (_ok if r.returncode == 0 else _bad)("StateIndex rebuild")
    failures += r.returncode != 0

    print(f"\n{'✅ pull 完成' if failures == 0 else f'⚠️ {failures} 项异常'}")
    return 0 if failures == 0 else 1


def _push_registry(cfg: dict, pool: Path) -> int:
    """上收本地库 draft contracts 到数据池 inbox (文件仅作瞬时投稿介质)。

    草稿统一走库标记 (stage=draft, 2026-06-10 文件草稿机制退役):
    本地 `registry-import matrix <yaml> --stage draft` 即写即用 → 本命令导出上收
    → 管理员 `registry-import matrix <inbox文件>` 转正 (published)。
    matrix parquet 不上收 — 池侧凭 contract 回放重建。
    """
    user = ((cfg.get("project") or {}).get("user") or "").strip()
    if not user:
        print("✗ settings project.user 未配置")
        return 1
    from datetime import datetime
    out = pool / "inbox" / user / f"matrix_contracts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.yaml"
    r = _run([str(VENV_PY), "-c",
              f"from pathlib import Path; from quant_core.state_index.registry_sync import export_draft_contracts; "
              f"print(export_draft_contracts(Path({str(out)!r})))"],
             capture_output=True, text=True)
    if r.returncode != 0:
        print(f"✗ 草稿导出失败: {r.stderr.strip()[:200]}")
        return 1
    n = int(r.stdout.strip() or 0)
    if n == 0:
        print("(本地库无 draft contracts — registry-import matrix <yaml> --stage draft 起草)")
        return 0
    print(f"📤 aqh data push-registry: {n} 个 draft contract → {out}")
    print("→ 管理员 `python -m quant_core.state_index registry-import matrix <该文件>` 转正后即可池侧回放")
    return 0
