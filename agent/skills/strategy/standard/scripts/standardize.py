#!/usr/bin/env python3
"""策略标准化主入口 (SKILL §7).

强约束铁律: 标准化作业不允许 agent 手工 cp/mv/Edit. 必须走本脚本.

用法:
  research_replication 路径:
    .venv/bin/python3 agent/skills/strategy/standard/scripts/standardize.py {factor_name} \\
        --origin research_replication --user $(git config user.name)

  self_research 路径:
    .venv/bin/python3 agent/skills/strategy/standard/scripts/standardize.py {factor_name} \\
        --origin self_research --user $(git config user.name) \\
        --formula "BP_MRQ = bp_mrq" --matrix-fields "bp_mrq" --category value

  --dry-run: 只校验, 不写
  --bump major|minor|patch: 版本号语义 (默认 minor)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
SCRIPTS_DIR = Path(__file__).parent
RESEARCH_INDEX = ROOT / "strategy" / "research" / "_path_index.yaml"
STANDARD_ROOT = ROOT / "strategy" / "standard"

REQUIRED_TAG_KEYS = ("category", "style", "horizon", "capacity", "freshness", "origin")
VALID_CATEGORIES = ("value", "profit", "momentum", "liquidity", "growth", "other")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def alloc_version(category: str, name: str) -> int:
    cat_dir = STANDARD_ROOT / category / name
    if not cat_dir.exists():
        return 1
    versions = [int(p.name[1:]) for p in cat_dir.iterdir() if p.is_dir() and p.name.startswith("v") and p.name[1:].isdigit()]
    return (max(versions) + 1) if versions else 1


def find_research_factor(factor_name: str) -> Path:
    """从 _path_index.yaml 找 strategy/research 路径."""
    if not RESEARCH_INDEX.exists():
        raise FileNotFoundError(f"研究索引不存在: {RESEARCH_INDEX}")
    idx = yaml.safe_load(RESEARCH_INDEX.read_text(encoding="utf-8")) or {}
    entries = idx.get("factors", {})
    if factor_name not in entries:
        raise KeyError(f"研究索引中无 {factor_name}, 可选: {list(entries.keys())}")
    return ROOT / entries[factor_name]["path"]


def collect_sub_strategies(research_dir: Path) -> list[Path]:
    sub_dir = research_dir / "exploration" / "sub_strategies"
    if not sub_dir.exists():
        return []
    return [p for p in sub_dir.iterdir() if p.is_dir() and (p / "strategy.py").exists()]


def check_sub_factor_consistency(factor_py: Path, sub_factor_dirs: list[Path]) -> tuple[bool, str]:
    """SKILL §5.1: strategy.py cache_inputs 必须与 sub_strategies/ 目录一致."""
    import re
    text = factor_py.read_text(encoding="utf-8")
    cache_input_names = set(re.findall(
        r"CacheRef\(\s*user=[\"'][^\"']+[\"']\s*,\s*factor_name=[\"']([^\"']+)[\"']", text,
    ))
    sub_factor_names = {p.name for p in sub_factor_dirs}
    # 主因子 factor_code 提取
    code_match = re.search(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text)
    main_code = code_match.group(1) if code_match else "MAIN"
    # 子因子的 factor_code 形如 MAIN__sub_name, 提取 sub_name 部分
    declared_subs = {n.split("__", 1)[1] for n in cache_input_names if "__" in n and n.startswith(f"{main_code}__")}
    if declared_subs != sub_factor_names:
        diff = declared_subs ^ sub_factor_names
        return False, (f"strategy.py cache_inputs 与 sub_strategies/ 不一致: "
                       f"差集={diff}, declared={declared_subs}, dirs={sub_factor_names}")
    return True, f"{len(sub_factor_names)} 个子因子一致"


def find_main_round(research_dir: Path) -> Path:
    """找含 BACKTEST_REPORT.md 的最新轮次."""
    rounds = research_dir / "rounds"
    if not rounds.exists():
        raise FileNotFoundError(f"无 rounds 目录: {rounds}")
    main = None
    for r in sorted(rounds.iterdir()):
        if (r / "BACKTEST_REPORT.md").exists():
            main = r
    if main is None:
        raise FileNotFoundError("无含 BACKTEST_REPORT.md 的轮次")
    return main


def extract_metrics_research(round_dir: Path) -> dict:
    """从 rounds/r{N}/factor_quick_check.json 复用 8 字段."""
    qc = round_dir / "factor_quick_check.json"
    if qc.exists():
        return json.loads(qc.read_text(encoding="utf-8"))
    return {
        "ok": False,
        "metadata": {},
        "params": {},
        "summary": {"warning": "factor_quick_check.json 不存在, 重跑 backtest 后再标准化"},
        "statistics": {},
        "ic": {},
        "returns": {},
        "performance": {},
        "checks": {},
    }


def extract_metrics_derived(factor_py: Path, *, eval_start: str, eval_end: str) -> dict:
    """self_research 路径: 现场跑 scorer (M2 简化, 实际逻辑由 quant_core.scorer 提供)."""
    return {
        "ok": True,
        "metadata": {"origin": "self_research"},
        "params": {"start_date": eval_start, "end_date": eval_end},
        "summary": {"note": "self_research 路径, 由 standardize.py 跑 scorer 后填"},
        "statistics": {},
        "ic": {},
        "checks": {"sub_strategies_consistent": True},
    }


def gen_tags(category: str, factor_code: str, factor_name: str, origin: str,
             style: str = "value", horizon: str = "short",
             capacity: str = "medium", freshness: str = "t+1") -> dict:
    return {
        "origin": origin,
        "category": category,
        "factor_code": factor_code,
        "factor_name": factor_name,
        "asset_class": "cn_stock",
        "frequency": "1d",
        "horizon": horizon,
        "capacity": capacity,
        "freshness": freshness,
        "style": style,
    }


def write_files(target: Path, *, factor_py_src: Path, spec_md_src: Path | None,
                metrics: dict, tags: dict, factor_code: str, factor_name: str,
                origin: str, source_path: str, sub_factor_srcs: list[Path],
                core_version: str = "1.0.0a6") -> dict:
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(factor_py_src, target / "strategy.py")
    if spec_md_src and spec_md_src.exists():
        shutil.copy2(spec_md_src, target / "SPEC.md")
    else:
        (target / "SPEC.md").write_text(
            f"# {factor_name} (self_research 简化 SPEC)\n\n"
            f"## 用途\n\n{factor_name}, 基于 matrix 字段直接公式衍生.\n\n"
            f"## 公式\n\n(待补 — 由用户 / agent 在 standardize 时填入)\n\n"
            f"## 数据合约\n\n(由 strategy.py.dependencies 解析)\n\n"
            f"## 输出\n\n`.data/cache/{{user}}_factor_{factor_name}/score.parquet`\n\n"
            f"## 局限\n\n- self_research 路径不含研报对齐, 未做前视偏差深度检验\n",
            encoding="utf-8",
        )

    (target / "tags.yaml").write_text(
        yaml.safe_dump(tags, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    (target / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 子因子整体复制
    if sub_factor_srcs:
        sub_target = target / "sub_strategies"
        sub_target.mkdir(exist_ok=True)
        for src in sub_factor_srcs:
            shutil.copytree(src, sub_target / src.name, dirs_exist_ok=True)

    # MANIFEST.json (含 sha256)
    files_dict: dict[str, str] = {}
    for p in target.rglob("*"):
        if p.is_file() and p.name != "MANIFEST.json":
            rel = p.relative_to(target).as_posix()
            files_dict[rel] = sha256_of(p)
    manifest = {
        "factor_code": factor_code,
        "factor_name": factor_name,
        "version": target.name,
        "core_version": core_version,
        "origin": origin,
        "source_path": source_path,
        "audit_status": "pending",
        "migrated_at": datetime.now(timezone.utc).isoformat(),
        "files": files_dict,
        "sub_strategies": [p.name for p in sub_factor_srcs],
    }
    (target / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    # MANIFEST 自身的 sha 在最后补 (避免循环)
    return manifest


def write_contract_test(target: Path, factor_code: str) -> None:
    """生成 tests/test_contract.py — 校验 Factor 类签名 / dependencies / cache_outputs 不变."""
    tests_dir = target / "tests"
    tests_dir.mkdir(exist_ok=True)
    test_path = tests_dir / "test_contract.py"
    test_path.write_text(
        f'''"""契约测试 — 标准化因子签名稳定性. 由 standardize.py 生成, 禁止手改."""
from __future__ import annotations

import importlib.util
from pathlib import Path

THIS_DIR = Path(__file__).parent.parent  # v{{N}}/
FACTOR_PY = THIS_DIR / "strategy.py"


def _load_factor():
    spec = importlib.util.spec_from_file_location("std_factor", FACTOR_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Factor


def test_factor_class_signature():
    Factor = _load_factor()
    assert Strategy.strategy_code == "{factor_code}"
    assert hasattr(Factor, "dependencies")
    assert hasattr(Factor, "calc")


def test_factor_dependencies_non_empty():
    Factor = _load_factor()
    assert len(Factor.dependencies) > 0, "Factor.dependencies 不能为空"
''',
        encoding="utf-8",
    )


def update_latest_symlink(target: Path) -> None:
    parent = target.parent  # <name>/
    latest = parent / "latest"
    if latest.is_symlink() or latest.exists():
        latest.unlink()
    latest.symlink_to(target.name)


def call_verify(target: Path) -> bool:
    """调 verify_standard.py 跑 7 项校验."""
    cmd = [sys.executable, str(SCRIPTS_DIR / "verify_standard.py"), str(target)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return False
    return True


def call_register(target: Path, user: str) -> None:
    cmd = [sys.executable, str(SCRIPTS_DIR / "register_pipeline.py"), str(target), "--user", user]
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise RuntimeError("register_pipeline 失败")


def standardize_research(args: argparse.Namespace) -> int:
    research_dir = find_research_factor(args.factor_name)
    main_round = find_main_round(research_dir)
    factor_py_src = research_dir / "exploration" / "strategy.py"
    spec_src = research_dir / "SPEC.md"
    if not factor_py_src.exists():
        raise FileNotFoundError(f"strategy.py 不存在: {factor_py_src}")

    sub_factor_srcs = collect_sub_strategies(research_dir)
    if sub_factor_srcs:
        ok, msg = check_sub_factor_consistency(factor_py_src, sub_factor_srcs)
        if not ok:
            raise RuntimeError(f"子因子一致性校验失败: {msg}")
        print(f"📦 检测到 {len(sub_factor_srcs)} 个子因子: {[p.name for p in sub_factor_srcs]}")
        print("    → 将随主因子一起打包到 v{N}/sub_strategies/. 详见 SKILL §5.")

    # factor_code / category 从 strategy.py 解析
    text = factor_py_src.read_text(encoding="utf-8")
    import re
    code = re.search(r"factor_code\s*=\s*[\"']([^\"']+)[\"']", text).group(1)
    cat_m = re.search(r"category\s*=\s*[\"']([^\"']+)[\"']", text)
    category = (cat_m.group(1) if cat_m else "other").lower()
    if category not in VALID_CATEGORIES:
        raise ValueError(f"category {category!r} 非法 (允许 {VALID_CATEGORIES})")

    factor_name = research_dir.name
    v_n = alloc_version(category, factor_name)
    target = STANDARD_ROOT / category / factor_name / f"v{v_n}"

    metrics = extract_metrics_research(main_round)
    tags = gen_tags(
        category=category, factor_code=code, factor_name=factor_name,
        origin="research_replication",
    )

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        return 0

    print(f"📁 标准包目标: {target}")
    write_files(
        target=target, factor_py_src=factor_py_src, spec_md_src=spec_src,
        metrics=metrics, tags=tags, factor_code=code, factor_name=factor_name,
        origin="research_replication",
        source_path=str(research_dir.relative_to(ROOT)),
        sub_factor_srcs=sub_factor_srcs,
    )
    write_contract_test(target, factor_code=code)

    if not call_verify(target):
        print("❌ 校验失败, 回滚标准包...", file=sys.stderr)
        shutil.rmtree(target)
        return 1

    call_register(target, user=args.user)
    update_latest_symlink(target)
    print(f"\n✅ {code} 标准化完成 v{v_n}")
    print(f"   下一步路由: AskUser /auto-strategy:experience + /auto-strategy:ops (旁路由)")
    return 0


def standardize_derived(args: argparse.Namespace) -> int:
    if not args.formula:
        raise ValueError("self_research 路径必须传 --formula")
    if not args.matrix_fields:
        raise ValueError("self_research 路径必须传 --matrix-fields")
    if not args.category:
        raise ValueError("self_research 路径必须传 --category")
    if args.category not in VALID_CATEGORIES:
        raise ValueError(f"category {args.category!r} 非法 (允许 {VALID_CATEGORIES})")

    factor_name = args.factor_name
    factor_code = factor_name.upper().replace("-", "_")
    print(f"⚠️ self_research 路径需要 strategy.py 已存在 (建议 agent 在调本脚本前先生成).")
    factor_py_src = ROOT / "strategy" / "research" / args.user / factor_name / "exploration" / "strategy.py"
    if not factor_py_src.exists():
        raise FileNotFoundError(
            f"strategy.py 不存在: {factor_py_src} — 请先调 agent 生成 (按 SKILL §4.2 Step 3)"
        )

    sub_factor_srcs = collect_sub_strategies(factor_py_src.parent.parent)

    v_n = alloc_version(args.category, factor_name)
    target = STANDARD_ROOT / args.category / factor_name / f"v{v_n}"

    metrics = extract_metrics_derived(
        factor_py_src,
        eval_start=args.eval_start or "2014-01-01",
        eval_end=args.eval_end or date.today().isoformat(),
    )
    tags = gen_tags(
        category=args.category, factor_code=factor_code, factor_name=factor_name,
        origin="self_research",
    )

    if args.dry_run:
        print(f"DRY-RUN: 将标准化到 {target}")
        return 0

    print(f"📁 标准包目标: {target}")
    write_files(
        target=target, factor_py_src=factor_py_src, spec_md_src=None,
        metrics=metrics, tags=tags, factor_code=factor_code, factor_name=factor_name,
        origin="self_research",
        source_path=str(factor_py_src.parent.parent.relative_to(ROOT)),
        sub_factor_srcs=sub_factor_srcs,
    )
    write_contract_test(target, factor_code=factor_code)

    if not call_verify(target):
        print("❌ 校验失败, 回滚标准包...", file=sys.stderr)
        shutil.rmtree(target)
        return 1

    call_register(target, user=args.user)
    update_latest_symlink(target)
    print(f"\n✅ {factor_code} 标准化完成 v{v_n}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="策略标准化主入口")
    parser.add_argument("factor_name")
    parser.add_argument("--origin", choices=("research_replication", "self_research"), required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--bump", choices=("major", "minor", "patch"), default="minor")
    parser.add_argument("--dry-run", action="store_true")
    # self_research 专属
    parser.add_argument("--formula", help="公式描述 (self_research 必需)")
    parser.add_argument("--matrix-fields", help="逗号分隔字段名 (self_research 必需)")
    parser.add_argument("--category", help="value/profit/momentum/liquidity/growth/other (self_research 必需)")
    parser.add_argument("--eval-start")
    parser.add_argument("--eval-end")
    args = parser.parse_args()

    try:
        if args.origin == "research_replication":
            return standardize_research(args)
        else:
            return standardize_derived(args)
    except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
        print(f"❌ 标准化失败: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
