"""handoff-unpack — 在接收方 AQH 工作区解包落位 + L0-L4 验收。

设计: agent/skills/handoff/DESIGN.md (§6)。deterministic 流程 (P1), LLM 只路由门控。

验收门:
    L0 包完整性   tar 安全解包 + 全文件 sha256
    L1 环境兼容   core_version warn + contract 依赖 raw 水位预检 (warn)
    L2 落位       research(保持原作者命名空间) / bundle matrix / contract import+重建 /
                  result 域 / StateIndex+CATALOG 同步
    L3 dry-load   manifest 内每个 matrix 依赖经 MatrixAdapter 实际加载
    L4 smoke      factor: construct run_checkpoints.py (CP0-2); strategy: 类可加载

用法:
    .venv/bin/python3 agent/skills/handoff/handoff-unpack/scripts/unpack.py tmp/handoff_out/xxx.tar.gz

退出码: 0=成功; 1=参数错误; 2=L0 校验失败; 4=research 冲突待人审 (--force 覆盖);
        5=matrix 冲突待人审 (--prefer 决断); 6=L2 落位/重建失败; 7=L3/L4 验证失败。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.skills.handoff.handoff import bundle_format as bf  # noqa: E402

CHECKPOINTS_SCRIPT = "agent/skills/factor/construct/scripts/run_checkpoints.py"


class GateFailure(Exception):
    def __init__(self, exit_code: int, message: str):
        super().__init__(message)
        self.exit_code = exit_code


class Report:
    """UNPACK_REPORT.md 收集器。"""

    def __init__(self) -> None:
        self.gates: list[tuple[str, str, list[str]]] = []  # (gate, verdict, lines)
        self.warnings: list[str] = []

    def gate(self, name: str, verdict: str, lines: list[str] | None = None) -> None:
        self.gates.append((name, verdict, lines or []))
        print(f"[{name}] {verdict}")
        for line in lines or []:
            print(f"  {line}")

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"[WARN] {message}")

    def render(self, manifest: dict, pkg: Path) -> str:
        out = [
            "# UNPACK_REPORT — handoff 交付验收单",
            "",
            f"- 包: `{pkg.name}`",
            f"- 落位: `{manifest['research_relpath']}` (author={manifest['author']})",
            f"- 打包时间: {manifest['packed_at']} | 解包时间: {datetime.now().astimezone().isoformat(timespec='seconds')}",
            f"- 发送侧 core_version: {manifest['core_version']}",
            "",
            "| 验收门 | 结果 |",
            "|---|---|",
        ]
        out += [f"| {name} | {verdict} |" for name, verdict, _ in self.gates]
        details = [(n, ls) for n, _, ls in self.gates if ls]
        if details:
            out.append("")
            for name, lines in details:
                out.append(f"## {name}")
                out += [f"- {line}" for line in lines]
        if self.warnings:
            out += ["", "## 警告"] + [f"- {w}" for w in self.warnings]
        return "\n".join(out) + "\n"


def _l0_extract_and_verify(pkg: Path, work_dir: Path, report: Report) -> dict:
    with tarfile.open(pkg) as tar:
        tar.extractall(work_dir, filter="data")  # 防路径穿越
    manifest = bf.load_manifest(work_dir / bf.MANIFEST_NAME)
    problems = bf.verify_checksums(work_dir, manifest)
    if problems:
        report.gate("L0 包完整性", "FAIL", problems)
        raise GateFailure(2, "L0 校验失败")
    report.gate("L0 包完整性", "PASS", [f"{len(manifest['files'])} 个文件校验和一致"])
    return manifest


def _l1_compat(manifest: dict, root: Path, report: Report) -> None:
    lines: list[str] = []
    local = bf.core_version(root)
    remote = manifest["core_version"]
    if remote.get("git_rev") and local.get("git_rev") and remote["git_rev"] != local["git_rev"]:
        report.warn(
            f"core_version 漂移: 发送侧 {remote['git_rev']} vs 本地 {local['git_rev']} — 靠 L3/L4 行为验证兜底"
        )
    # contract 依赖的 raw 水位轻预检 (不阻断, 重建失败时再硬停)
    raw_root = root / ".data" / "raw"
    for dep in manifest["matrix_deps"]:
        if dep["delivery"] != "contract":
            continue
        lines.append(f"contract 依赖: {dep['name']} (contract_id={dep['contract_id']})")
    if not raw_root.exists() and any(d["delivery"] == "contract" for d in manifest["matrix_deps"]):
        report.warn(".data/raw 不存在 — contract 重建前先同步 raw 镜像 (管理员: bin/oss_sync.sh pull; 研究员工作区: aqh data pull --raw <dataset>)")
    report.gate("L1 环境兼容", "PASS", lines)


def _research_dest(root: Path, manifest: dict) -> Path:
    # 严格保持发送方原作者命名空间 (DESIGN §6 L2-①)
    return root / manifest["research_relpath"]


def _l2_preflight(
    work_dir: Path, root: Path, manifest: dict, *, force: bool, prefer: str | None
) -> None:
    """L2 写入前的全量冲突预检 — 任一冲突未决断即停, 保证停下时工作区零写入。"""
    dest = _research_dest(root, manifest)
    if dest.exists() and not force:
        raise GateFailure(
            4,
            f"research 目录已存在: {dest.relative_to(root)} — 人审后用 --force 覆盖 (旧目录将移 .bak)",
        )
    if prefer is not None:
        return
    conflicts: list[str] = []
    for dep in manifest["matrix_deps"]:
        if dep["delivery"] != "bundle":
            continue
        local = root / ".data" / dep["layer"] / f"{dep['name']}.parquet"
        if local.exists() and bf.sha256_file(local) != dep["sha256"]:
            bundled = work_dir / bf.DATA_DIRNAME / dep["layer"] / local.name
            conflicts.append(f"matrix 同名不同内容: {dep['name']}")
            conflicts.extend(f"  {line}" for line in _matrix_diff_lines(local, bundled))
    if conflicts:
        raise GateFailure(5, "\n".join([
            *conflicts,
            "人审后用 --prefer local|bundle 决断重跑 (当前未做任何写入)",
        ]))


def _l2_place_research(work_dir: Path, root: Path, manifest: dict, report: Report) -> list[str]:
    lines: list[str] = []
    dest = _research_dest(root, manifest)
    src = work_dir / bf.RESEARCH_DIRNAME
    if dest.exists():
        # 冲突已在 _l2_preflight 决断 (--force), 这里只执行备份
        bak = dest.with_name(f"{dest.name}.bak_{datetime.now().strftime('%Y%m%d%H%M%S')}")
        dest.rename(bak)
        lines.append(f"已有目录备份为 {bak.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest)
    lines.append(f"research → {dest.relative_to(root)} (保持原作者命名空间)")
    return lines


def _l2_place_ops(work_dir: Path, root: Path, manifest: dict, report: Report) -> list[str]:
    """ops/<user> 个人算子落位 — 保持原作者命名空间; 冲突落 .incoming 不静默覆盖。"""
    lines: list[str] = []
    for item in manifest.get("ops_modules", []):
        rel = Path(item["path"])
        src = work_dir / rel
        if not src.exists():
            report.warn(f"包内缺 ops 模块 {rel} (manifest 声明但文件不存在)")
            continue
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            if bf.sha256_file(dest) == item["sha256"]:
                lines.append(f"ops → {rel} (已存在且内容一致, 跳过)")
                continue
            incoming = dest.with_name(dest.name + ".incoming")
            shutil.copy2(src, incoming)
            report.warn(
                f"ops 冲突: {rel} 本地已存在且内容不同 — 包内版本落 {incoming.name}, 请人工合并"
            )
            lines.append(f"ops → {rel}.incoming (冲突, 未覆盖)")
            continue
        shutil.copy2(src, dest)
        lines.append(f"ops → {rel} (保持原作者命名空间)")
    return lines


def _matrix_diff_lines(local: Path, bundled: Path) -> list[str]:
    l_range, b_range = bf.parquet_date_range(local), bf.parquet_date_range(bundled)
    return [
        f"本地: {local} 区间={l_range}",
        f"包内: 区间={b_range}",
    ]


def _l2_place_bundle_matrices(
    work_dir: Path, root: Path, manifest: dict, *, prefer: str | None, report: Report
) -> list[str]:
    lines: list[str] = []
    for dep in manifest["matrix_deps"]:
        if dep["delivery"] != "bundle":
            continue
        src = work_dir / bf.DATA_DIRNAME / dep["layer"] / f"{dep['name']}.parquet"
        dest_dir = root / ".data" / dep["layer"]
        dest = dest_dir / src.name
        if dest.exists():
            if bf.sha256_file(dest) == dep["sha256"]:
                lines.append(f"{dep['name']}: 本地同内容已存在, skip")
                continue
            if prefer is None:
                raise GateFailure(5, "\n".join([
                    f"matrix 同名不同内容: {dep['name']} — 人审后用 --prefer local|bundle 决断",
                    *_matrix_diff_lines(dest, src),
                ]))
            if prefer == "local":
                lines.append(f"{dep['name']}: 冲突, --prefer local, 保留本地")
                continue
            bak = dest.with_name(f"{dest.stem}.bak_{datetime.now().strftime('%Y%m%d%H%M%S')}.parquet")
            dest.rename(bak)
            lines.append(f"{dep['name']}: 冲突, --prefer bundle, 本地备份 {bak.name}")
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        md_src = src.with_suffix(".md")
        if md_src.exists():
            shutil.copy2(md_src, dest.with_suffix(".md"))
        else:
            report.warn(f"{dep['name']} 包内缺 .md 元数据 (matrix 4 节强制)")
        lines.append(f"{dep['name']} → .data/{dep['layer']}/ (bundle 落位)")
    return lines


def _l2_import_contracts_and_build(
    work_dir: Path, root: Path, manifest: dict, report: Report
) -> list[str]:
    lines: list[str] = []
    contract_deps = [d for d in manifest["matrix_deps"] if d["delivery"] == "contract"]
    if not contract_deps:
        return lines

    contracts_file = work_dir / bf.CONTRACTS_DIRNAME / bf.CONTRACTS_FILENAME
    if not contracts_file.exists():
        raise GateFailure(6, "manifest 声明 contract 依赖但包内缺 contracts/matrix_contracts.yaml")

    import yaml

    from quant_core.data.matrix.executor import MatrixBuildExecutor, MatrixBuildRegistry
    from quant_core.state_index.registry_sync import import_matrix_contracts

    payload = yaml.safe_load(contracts_file.read_text(encoding="utf-8")) or {}
    bundled_contracts = {str(c.get("id")): c for c in payload.get("contracts", []) or []}

    # 本地库已有同 id 契约 → 不 import (避免把 published 覆盖降级为 draft)
    registry = MatrixBuildRegistry(project_root=root)
    existing_ids = {str(c.get("id")) for c in registry.payload.get("contracts", []) or []}
    to_import = [c for cid, c in bundled_contracts.items() if cid not in existing_ids]
    if to_import:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as fh:
            yaml.safe_dump({"contracts": to_import}, fh, allow_unicode=True, sort_keys=False)
            tmp_yaml = Path(fh.name)
        try:
            n = import_matrix_contracts(
                tmp_yaml, shard_name=f"handoff__{manifest['author']}", stage="draft"
            )
            lines.append(f"contract 导入 {n} 条 (stage=draft); 已存在 skip {len(bundled_contracts) - len(to_import)} 条")
        finally:
            tmp_yaml.unlink(missing_ok=True)
        registry = MatrixBuildRegistry(project_root=root)  # 重载含新契约
    else:
        lines.append(f"contract 全部已在本地库, skip import ({len(bundled_contracts)} 条)")

    executor = MatrixBuildExecutor(
        matrix_root=root / ".data" / "matrix", project_root=root
    )
    for dep in contract_deps:
        dest = root / ".data" / dep["layer"] / f"{dep['name']}.parquet"
        if dest.exists():
            lines.append(f"{dep['name']}: 本地已存在, skip 重建")
            continue
        try:
            result = executor.build(dep["name"])
        except Exception as exc:
            raise GateFailure(6, (
                f"contract 重建失败: {dep['name']}: {exc}\n"
                "  多为 raw 缺失 — 先 bin/oss_sync.sh pull 再重跑 unpack"
            )) from exc
        if not dest.exists():
            # executor 对白名单外 custom 契约返回 skipped_unsupported_external 而非报错 — 不许静默过门
            raise GateFailure(6, (
                f"contract 重建未产出 {dest.name} (status={result.status}, "
                f"contract_id={result.contract_id}) — 契约不可自动回放, 请发送侧降级 bundle 重新打包"
            ))
        lines.append(f"{dep['name']}: 凭契约重建 ({result.status})")
        # 重建区间 vs 发送侧实测区间比对 (R2: 不静默)
        sent_range = dep.get("date_range")
        local_range = bf.parquet_date_range(dest)
        if sent_range and local_range and local_range[1] < sent_range[1]:
            report.warn(
                f"{dep['name']} 重建区间 {local_range} 短于发送侧 {sent_range} — raw 水位可能不足"
            )
    return lines


def _l2_place_result(work_dir: Path, root: Path, manifest: dict) -> list[str]:
    src = work_dir / bf.DATA_DIRNAME / bf.RESULT_DIRNAME
    if not src.exists():
        return []
    dest = bf.result_research_dir(
        root, manifest["target_type"], manifest["author"], Path(manifest["research_relpath"]).name
    )
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, dirs_exist_ok=True)
    return [f"result 域 → {dest.relative_to(root)}"]


def _l2_sync_state(root: Path, manifest: dict, report: Report) -> list[str]:
    lines: list[str] = []
    # 状态库与 scanner 锚定默认项目根; 测试/异根场景只重建 CATALOG, 不碰真实状态库
    is_default_root = root.resolve() == ROOT.resolve()
    try:
        from quant_core.data.matrix.sync import post_matrix_operation

        layers = {d["layer"] for d in manifest["matrix_deps"] if d["delivery"] == "bundle"}
        for layer in sorted(layers):
            post_matrix_operation(
                root / ".data" / layer, project_root=root, scan_state=is_default_root
            )
            lines.append(f"{layer} CATALOG 已同步")
        if is_default_root:
            from quant_core.state_index import scanner

            if manifest["target_type"] == "factor":
                scanner.scan_factor_research()
            else:
                scanner.scan_strategy_research()
            lines.append(f"StateIndex {manifest['target_type']}_research 已扫描")
        else:
            lines.append("非默认项目根, 跳过 StateIndex 扫描")
    except Exception as exc:
        report.warn(f"StateIndex/CATALOG 同步失败 (不阻断): {exc} — 可手动 python -m quant_core.state_index rebuild")
    return lines


def _l3_dry_load(root: Path, manifest: dict) -> list[str]:
    from quant_core.data.adapter.matrix_query import MatrixAdapter

    adapter = MatrixAdapter(root / ".data" / "matrix")
    lines: list[str] = []
    failures: list[str] = []
    for dep in manifest["matrix_deps"]:
        try:
            df = adapter.get_matrix(dep["name"])
            if df is None or len(df) == 0:
                failures.append(f"{dep['name']}: 空 matrix")
            else:
                lines.append(f"{dep['name']}: shape={df.shape}")
        except Exception as exc:
            failures.append(f"{dep['name']}: {type(exc).__name__}: {exc}")
    if failures:
        raise GateFailure(7, "L3 dry-load 失败:\n" + "\n".join(f"  {f}" for f in failures))
    return lines


def _l4_smoke(root: Path, manifest: dict, report: Report) -> list[str]:
    dest = _research_dest(root, manifest)
    if manifest["target_type"] == "factor":
        if root.resolve() != ROOT.resolve():
            # run_checkpoints.py 锚定默认项目根 (.data / quant_core), 异根无法复用
            report.warn("非默认项目根, 跳过 L4 construct smoke")
            return ["SKIPPED (非默认项目根)"]
        script = root / CHECKPOINTS_SCRIPT
        if not script.exists():
            report.warn(f"smoke 脚本不存在: {CHECKPOINTS_SCRIPT}, 跳过 L4")
            return ["SKIPPED (脚本缺失)"]
        proc = subprocess.run(
            [sys.executable, str(script), str(dest.relative_to(root))],
            capture_output=True, text=True, cwd=str(root),
        )
        if proc.returncode != 0:
            raise GateFailure(7, f"L4 smoke (construct CP0-2) 失败:\n{proc.stdout[-2000:]}\n{proc.stderr[-1000:]}")
        return ["construct CP0-2 PASS (validate + dry-load + 5-bar smoke)"]
    # strategy: 类可加载级 smoke (prepare 需要完整 SPEC 上下文, 归 backtest 阶段)
    strategy_py = next(iter(dest.rglob("strategy.py")), None)
    if strategy_py is None:
        report.warn("未找到 strategy.py, 跳过 L4")
        return ["SKIPPED (无 strategy.py)"]
    import importlib.util

    spec = importlib.util.spec_from_file_location("handoff_strategy_smoke", strategy_py)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["handoff_strategy_smoke"] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:
        raise GateFailure(7, f"L4 strategy 模块加载失败: {type(exc).__name__}: {exc}") from exc
    return [f"strategy.py 可加载: {strategy_py.relative_to(root)}"]


def main() -> int:
    parser = argparse.ArgumentParser(description="handoff 交付解包验收")
    parser.add_argument("package", help="aqh_handoff_*.tar.gz 路径")
    parser.add_argument("--prefer", choices=["local", "bundle"], default=None,
                        help="matrix 同名不同内容时的决断 (默认报告差异并停)")
    parser.add_argument("--force", action="store_true", help="research 同名目录备份后覆盖")
    parser.add_argument("--skip-smoke", action="store_true", help="跳过 L3/L4 (不推荐)")
    parser.add_argument("--root", default=None, help="项目根覆盖 (测试用)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else ROOT
    pkg = Path(args.package)
    if not pkg.is_absolute():
        pkg = (root / pkg) if (root / pkg).exists() else Path.cwd() / args.package
    if not pkg.exists():
        print(f"[ERROR] 包不存在: {args.package}")
        return 1

    report = Report()
    manifest: dict | None = None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp)
            manifest = _l0_extract_and_verify(pkg, work_dir, report)
            _l1_compat(manifest, root, report)

            _l2_preflight(work_dir, root, manifest, force=args.force, prefer=args.prefer)
            lines = _l2_place_research(work_dir, root, manifest, report)
            lines += _l2_place_ops(work_dir, root, manifest, report)
            lines += _l2_place_bundle_matrices(work_dir, root, manifest, prefer=args.prefer, report=report)
            lines += _l2_import_contracts_and_build(work_dir, root, manifest, report)
            lines += _l2_place_result(work_dir, root, manifest)
            lines += _l2_sync_state(root, manifest, report)
            report.gate("L2 落位", "PASS", lines)

        if args.skip_smoke:
            report.gate("L3 dry-load", "SKIPPED", ["--skip-smoke"])
            report.gate("L4 smoke", "SKIPPED", ["--skip-smoke"])
        else:
            report.gate("L3 dry-load", "PASS", _l3_dry_load(root, manifest))
            report.gate("L4 smoke", "PASS", _l4_smoke(root, manifest, report))
    except GateFailure as gf:
        print(f"\n[FAIL] {gf}")
        if manifest is not None:
            dest = _research_dest(root, manifest)
            if dest.exists():
                (dest / "UNPACK_REPORT.md").write_text(report.render(manifest, pkg), encoding="utf-8")
        return gf.exit_code

    dest = _research_dest(root, manifest)
    report_path = dest / "UNPACK_REPORT.md"
    report_path.write_text(report.render(manifest, pkg), encoding="utf-8")
    print(f"\n[unpack] 完成: {manifest['research_relpath']}")
    print(f"  验收单: {report_path.relative_to(root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
