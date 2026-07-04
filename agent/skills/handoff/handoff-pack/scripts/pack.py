"""handoff-pack — 把一个研究项目 (因子/策略) 连同 matrix 依赖打成自描述交付包。

设计: agent/skills/handoff/DESIGN.md (§5)。deterministic 流程 (P1), LLM 只路由门控。

用法:
    .venv/bin/python3 agent/skills/handoff/handoff-pack/scripts/pack.py factor/panyue/my_factor
    .venv/bin/python3 agent/skills/handoff/handoff-pack/scripts/pack.py my_factor --data-mode bundle
    # strategy 需先人审依赖候选 (退出码 3), 确认后:
    .venv/bin/python3 agent/skills/handoff/handoff-pack/scripts/pack.py strategy/panyue/active/my_strat \
        --extra-matrix ricequant_cn_eq_stock_quote_1d_close --deps-confirmed

退出码: 0=成功; 1=参数/目标错误; 3=strategy 依赖候选待人审 (AskUserQuestion 后重跑)。
"""

from __future__ import annotations

import argparse
import json
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.skills.handoff.handoff import bundle_format as bf  # noqa: E402
from agent.skills.handoff.handoff import contract_subset as cs  # noqa: E402
from quant_core.factor import dep_scan  # noqa: E402

DEFAULT_OUT = "tmp/handoff_out"


def find_research(root: Path, target: str) -> tuple[str, str, Path] | None:
    """定位 research 目录, 返回 (target_type, author, target_dir)。

    target 形式: 相对路径 (factor/<author>/<name> 或 strategy/<author>/<cat>/<name>)
    或裸名 (在 factor/*/ 与 strategy/*/*/ 下搜索)。
    """
    p = (root / target).resolve()
    if p.is_dir() and p.is_relative_to(root):
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0] in ("factor", "strategy") and len(rel.parts) >= 3:
            return rel.parts[0], rel.parts[1], p
    for prefix in ("factor", "strategy"):
        for pattern in (f"*/{target}", f"*/*/{target}"):
            for cand in sorted((root / prefix).glob(pattern)):
                if cand.is_dir():
                    return prefix, cand.relative_to(root / prefix).parts[0], cand
    return None


def classify_deliveries(
    deps: list[dict],
    *,
    data_mode: str,
    registry_loader,
) -> tuple[list[dict], list[dict], list[str]]:
    """依赖分流: 每条 dep 标 delivery=contract|bundle (raw 层不入包, 仅警告)。

    Returns:
        (标注后的 deps, 待导出的 contract payloads, warnings)
    """
    registry = None
    contracts: list[dict] = []
    warnings: list[str] = []
    out: list[dict] = []
    for dep in deps:
        dep = dict(dep)
        layer = dep.get("layer", "matrix")
        if layer == "raw":
            warnings.append(
                f"raw 依赖不入包 (走 OSS 共享): {dep['name']} — 请确保接收方已 bin/oss_sync.sh pull"
            )
            continue
        dep["downgraded_reason"] = None
        if layer == "temp_matrix":
            # temp matrix 重建依赖 owner 管线, 契约不可独立回放 → 一律 bundle
            dep["delivery"] = "bundle"
        elif data_mode == "bundle":
            dep["delivery"] = "bundle"
        else:  # hybrid / contract: base matrix 优先走契约, 预检失败自动降级
            if registry is None:
                try:
                    registry = registry_loader()
                except Exception as exc:
                    registry = False
                    warnings.append(f"契约库不可达, 全部降级 bundle: {exc}")
            contract, status = (None, "registry_unavailable") if registry in (None, False) \
                else cs.find_contract(registry, dep["name"])
            if contract is not None and cs.contract_auto_ready(status):
                dep["delivery"] = "contract"
                dep["contract_id"] = str(contract.get("id"))
                contracts.append(contract)
            else:
                dep["delivery"] = "bundle"
                dep["downgraded_reason"] = (
                    f"contract 预检未通过 (status={status}), 自动降级 bundle"
                )
                warnings.append(f"{dep['name']}: {dep['downgraded_reason']}")
        out.append(dep)
    return out, contracts, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="handoff 研究交付打包")
    parser.add_argument("target", help="research 路径或裸名")
    parser.add_argument("--data-mode", choices=["hybrid", "bundle", "contract"], default="hybrid")
    parser.add_argument("--include-rounds", action="store_true", help="rounds 全量 (默认只带 *.md 报告)")
    parser.add_argument("--include-result", action="store_true", help="打包 result 域 research 产物")
    parser.add_argument("--extra-matrix", action="append", default=[], help="依赖发现遗漏时手工补充 matrix 名")
    parser.add_argument("--extra-data-path", action="append", default=[], help="手工补充数据路径")
    parser.add_argument("--deps-confirmed", action="store_true", help="strategy 依赖候选已人审")
    parser.add_argument("--out", default=None, help=f"输出目录 (默认 {DEFAULT_OUT})")
    parser.add_argument("--root", default=None, help="项目根覆盖 (测试用)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else ROOT
    located = find_research(root, args.target)
    if not located:
        print(f"[ERROR] 找不到 research 目录: {args.target}")
        return 1
    target_type, author, target_dir = located
    research_relpath = target_dir.relative_to(root)
    name = target_dir.name
    print(f"[pack] {target_type} research: {research_relpath} (author={author})")

    # ── 依赖发现 (quant_core.factor.dep_scan 三层) ──
    deps, dep_warnings = dep_scan.scan_research_deps(
        target_dir,
        extra_names=args.extra_matrix,
        extra_paths=args.extra_data_path,
        root=root,
    )
    for w in dep_warnings:
        print(f"[WARN] {w}")

    # ── strategy 确认门: 无声明式 Dependency, 候选清单必须人审 (DESIGN §5-3) ──
    if target_type == "strategy" and not args.deps_confirmed:
        print("\n[GATE] strategy 依赖发现不完备 (AST+SPEC 启发), 请人工确认以下候选:")
        for dep in deps:
            print(f"  - {dep['layer']}/{dep['name']} (sources={','.join(dep['sources'])})")
        print("确认/补充 (--extra-matrix) 后加 --deps-confirmed 重跑。")
        return 3

    # ── 交付方式分流 ──
    deps, contracts, flow_warnings = classify_deliveries(
        deps,
        data_mode=args.data_mode,
        registry_loader=lambda: cs.load_registry(project_root=root),
    )
    for w in flow_warnings:
        print(f"[WARN] {w}")

    # ── 组装 manifest + tar ──
    out_dir = Path(args.out) if args.out else root / DEFAULT_OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d%H%M")
    pkg_path = out_dir / f"aqh_handoff_{target_type}_{author}_{name}_{stamp}.tar.gz"

    files_index: list[dict] = []  # manifest["files"]
    tar_items: list[tuple[Path, str]] = []  # (src, arcname)

    for f in bf.iter_research_files(target_dir, include_rounds=args.include_rounds):
        arc = f"{bf.RESEARCH_DIRNAME}/{f.relative_to(target_dir).as_posix()}"
        tar_items.append((f, arc))
        files_index.append({"path": arc, "sha256": bf.sha256_file(f)})

    # ── ops/<user> 个人算子携带 (research 代码 `from ops.*` 的被引模块闭包) ──
    from quant_core.factor.ops_inline import collect_ops_module_files

    ops_files, ops_warnings = collect_ops_module_files(target_dir, repo_root=root)
    for w in ops_warnings:
        print(f"[WARN] {w}")
    ops_modules_manifest: list[dict] = []
    for rel in ops_files:
        arc = rel.as_posix()  # repo 相对路径即 arcname (ops/<user>/...)
        sha = bf.sha256_file(root / rel)
        tar_items.append((root / rel, arc))
        files_index.append({"path": arc, "sha256": sha})
        ops_modules_manifest.append({"path": arc, "sha256": sha})
    if ops_modules_manifest:
        print(f"[pack] ops 个人算子携带 {len(ops_modules_manifest)} 个模块文件")

    matrix_deps_manifest: list[dict] = []
    for dep in deps:
        entry = {
            "name": dep["name"],
            "layer": dep["layer"],
            "delivery": dep["delivery"],
            "sources": dep.get("sources", []),
            "window": dep.get("window", 1),
            "contract_id": dep.get("contract_id"),
            "sha256": None,
            "size_mb": dep.get("size_mb", 0.0),
            "date_range": None,
            "downgraded_reason": dep.get("downgraded_reason"),
        }
        parquet = root / dep["path"]
        entry["date_range"] = bf.parquet_date_range(parquet)
        if dep["delivery"] == "bundle":
            arc = f"{bf.DATA_DIRNAME}/{dep['layer']}/{parquet.name}"
            sha = bf.sha256_file(parquet)
            entry["sha256"] = sha
            tar_items.append((parquet, arc))
            files_index.append({"path": arc, "sha256": sha})
            md = parquet.with_suffix(".md")
            if md.exists():
                md_arc = f"{bf.DATA_DIRNAME}/{dep['layer']}/{md.name}"
                tar_items.append((md, md_arc))
                files_index.append({"path": md_arc, "sha256": bf.sha256_file(md)})
            else:
                print(f"[WARN] {dep['name']} 缺 .md 元数据 (matrix 4 节强制), 接收侧落位将告警")
        matrix_deps_manifest.append(entry)

    result_src = bf.result_research_dir(root, target_type, author, name)
    if args.include_result and result_src.exists():
        for f in sorted(result_src.rglob("*")):
            if f.is_symlink() or not f.is_file():
                continue
            arc = f"{bf.DATA_DIRNAME}/{bf.RESULT_DIRNAME}/{f.relative_to(result_src).as_posix()}"
            tar_items.append((f, arc))
            files_index.append({"path": arc, "sha256": bf.sha256_file(f)})
    elif args.include_result:
        print(f"[WARN] --include-result 但 result 域目录不存在: {result_src}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if contracts:
            contracts_file = tmp_dir / bf.CONTRACTS_FILENAME
            n = cs.export_contracts_yaml(contracts, contracts_file)
            arc = f"{bf.CONTRACTS_DIRNAME}/{bf.CONTRACTS_FILENAME}"
            tar_items.append((contracts_file, arc))
            files_index.append({"path": arc, "sha256": bf.sha256_file(contracts_file)})
            print(f"[pack] contract 子集导出 {n} 条")

        manifest = {
            "bundle_version": bf.BUNDLE_VERSION,
            "target_type": target_type,
            "research_relpath": research_relpath.as_posix(),
            "author": author,
            "packed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "core_version": bf.core_version(root),
            "pack_options": {
                "data_mode": args.data_mode,
                "include_rounds": bool(args.include_rounds),
                "include_result": bool(args.include_result),
            },
            "matrix_deps": matrix_deps_manifest,
            "ops_modules": ops_modules_manifest,
            "files": files_index,
        }
        manifest_file = tmp_dir / bf.MANIFEST_NAME
        bf.dump_manifest(manifest, manifest_file)

        with tarfile.open(pkg_path, "w:gz") as tar:
            tar.add(manifest_file, arcname=bf.MANIFEST_NAME)
            for src, arc in tar_items:
                tar.add(src, arcname=arc)

    n_contract = sum(1 for d in matrix_deps_manifest if d["delivery"] == "contract")
    n_bundle = sum(1 for d in matrix_deps_manifest if d["delivery"] == "bundle")
    n_down = sum(1 for d in matrix_deps_manifest if d["downgraded_reason"])
    size_mb = pkg_path.stat().st_size / (1024 * 1024)
    print(f"\n[pack] 完成: {pkg_path}")
    print(f"  包大小: {size_mb:.1f} MB | 文件 {len(files_index)} 个")
    print(f"  matrix 依赖: {len(matrix_deps_manifest)} (contract={n_contract}, bundle={n_bundle}, 降级={n_down})")
    print(f"  接收侧: .venv/bin/python3 agent/skills/handoff/handoff-unpack/scripts/unpack.py {pkg_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
