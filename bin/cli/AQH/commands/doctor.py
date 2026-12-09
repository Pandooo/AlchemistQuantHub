"""doctor — 工作区环境自检 (python / venv / quant_core / settings / git / 状态库 / matrix 镜像
+ I2 追加: .data 本体 / 一级 symlink / auto_compute / init 状态)。"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from AQH.workspace import ROOT, VENV_PY, _bad, _ok, _run, _settings


def cmd_doctor(args: argparse.Namespace) -> int:
    print("🩺 aqh doctor — 工作区自检")
    failures = 0

    v = sys.version_info
    if (v.major, v.minor) >= (3, 13):
        _ok(f"python {v.major}.{v.minor}.{v.micro}")
    else:
        _bad(f"python {v.major}.{v.minor} < 3.13")
        failures += 1

    if VENV_PY.exists():
        _ok(".venv 就位")
    else:
        _bad(".venv 缺失 — 先跑 uv sync")
        failures += 1

    try:
        r = _run([str(VENV_PY), "-c", "import quant_core, pandas, rqalpha; print(quant_core.__version__)"],
                 capture_output=True, text=True)
        if r.returncode == 0:
            _ok(f"quant_core import OK (v{r.stdout.strip()})")
        else:
            _bad(f"quant_core import 失败: {r.stderr.strip()[:120]}")
            failures += 1
    except FileNotFoundError:
        _bad("venv python 不可执行")
        failures += 1

    if (ROOT / "config" / "settings.yaml").exists():
        cfg = _settings()
        user = (cfg.get("project") or {}).get("user", "")
        _ok(f"settings.yaml (user={user})")
        pool = ((cfg.get("data_pool") or {}).get("remote") or "").strip()
        if pool and Path(pool).exists():
            _ok(f"数据池可达: {pool}")
        elif pool:
            _bad(f"数据池不可达: {pool}")
            failures += 1
        else:
            _bad("data_pool.remote 未配置 (aqh init --pool 或编辑 settings.yaml)")
            failures += 1
    else:
        _bad("config/settings.yaml 缺失 — 先跑 aqh init")
        failures += 1

    r = _run(["git", "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    if r.returncode == 0:
        _ok("git 仓库")
    else:
        _bad("不在 git 仓库内")
        failures += 1

    # 统一状态库后端 (PG: 池侧/主仓库; sqlite: 工作区 fallback)
    r = _run([str(VENV_PY), "-c",
              "from quant_core.state_index.db import backend; print(backend())"],
             capture_output=True, text=True)
    if r.returncode == 0:
        _ok(f"状态库后端: {r.stdout.strip()}")
    else:
        _bad(f"状态库不可达: {r.stderr.strip()[:100]}")
        failures += 1

    matrix_root = ROOT / ".data" / "matrix"
    if matrix_root.exists():
        dir_matrices = {
            p.name for p in matrix_root.iterdir()
            if p.is_dir() and not p.name.startswith((".", "_")) and any(p.glob("*.parquet"))
        }
        file_matrices = {p.stem for p in matrix_root.glob("*.parquet")}
        n_matrix = len(dir_matrices | file_matrices)
    else:
        n_matrix = 0
    if n_matrix:
        _ok(f"本地 matrix 镜像: {n_matrix} 个 (目录式 {len(dir_matrices)} / 单文件 {len(file_matrices)})")
    else:
        print("  → 本地 matrix 镜像为空 — 跑 aqh data pull --core (首次初始化属正常)")

    # --- I2 追加 4 项 (原 7 项与退出码语义不变; 仅 ① 计失败) ---
    # ① .data 本体必须是实体目录 (挂载只允许 .data/<sub> 一级 symlink) — 违规 FAIL
    data_root = ROOT / ".data"
    if data_root.is_symlink():
        _bad(".data 本体是 symlink — 违反挂载纪律 (只允许 .data/<sub> 一级 symlink)")
        failures += 1
    elif data_root.is_dir():
        _ok(".data 本体为实体目录")
        # ② .data/* 一级 symlink dangling 检查 (warn, 不计失败)
        dangling = sorted(p.name for p in data_root.iterdir() if p.is_symlink() and not p.exists())
        if dangling:
            print(f"  ⚠ .data 一级 dangling symlink: {', '.join(dangling)} (数据池未挂载?)")
        else:
            _ok(".data 一级 symlink 无 dangling")
    else:
        print("  → .data 不存在 (首次初始化属正常)")

    # ③ config/auto_compute.yaml 存在性 (info)
    if (ROOT / "config" / "auto_compute.yaml").exists():
        _ok("config/auto_compute.yaml 已配置 (云计算)")
    else:
        print("  → config/auto_compute.yaml 未配置 (跑云计算前由 init machines 步或手工生成)")

    # ④ .aqh/init_state.json 可解析 + cloud_root 可达 (warn, 不计失败)
    state_file = ROOT / ".aqh" / "init_state.json"
    if state_file.exists():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8"))
            cloud_root = str(((st.get("answers") or {}).get("cloud_root") or "")).strip()
            if cloud_root and not cloud_root.startswith("oss://") and not Path(cloud_root).expanduser().exists():
                print(f"  ⚠ init cloud_root 不可达: {cloud_root} (云盘未挂载?)")
            else:
                _ok("init 状态可解析 (.aqh/init_state.json)")
        except (json.JSONDecodeError, OSError, AttributeError):
            print("  ⚠ .aqh/init_state.json 损坏 — `python -m AQH init --fresh` 重建")
    else:
        print("  → 无 init 状态 (python -m AQH init 生成)")

    # ⑤ artifacts 路由微服务检查 (info)
    router_js = ROOT / "artifacts" / "server.mjs"
    node_bin = shutil.which("node")
    if router_js.exists() and node_bin:
        r = _run([node_bin, str(router_js), "--check"], capture_output=True, text=True)
        if r.returncode == 0:
            first_line = (r.stdout.strip().splitlines() or ["OK"])[0].lstrip("✓ ").strip()
            _ok(f"artifacts 路由微服务就绪 ({first_line})")
        else:
            print(f"  ⚠ artifacts 扫描异常: {r.stderr.strip()[:120]}")
    elif router_js.exists():
        print("  ⚠ 未检测到 node，无法启动 artifacts 路由微服务")

    print(f"\n{'✅ 全部通过' if failures == 0 else f'❌ {failures} 项未过'}")
    return 0 if failures == 0 else 1
