"""worktree → main 仓库非 git 重要产物迁移工具.

git worktree (.claude/worktrees/<name>/) 是隔离工作副本, 但 .gitignore 排除的
重要产物 (`.data/` / `factor/research/` / `strategy/research/` / `model/research/` / `logs/`) 不会随
git merge 进 main. 本工具按默认 scope 把它们从 worktree 拷贝/移动到 main,
按 mtime 决定覆盖, 永不删除 main 多余文件 (merge-into 语义).

CLI:
    .venv/bin/python3 -m quant_core.runtime.worktree_sync \\
        --worktree .claude/worktrees/my-branch \\
        [--main /path/to/main]      # 默认从 git common-dir 推断
        [--scope .data factor/research ...]   # 默认 4 类全部
        [--apply]                              # 实际执行 (默认 dry-run)
        [--prune]                              # 同步后从 worktree 删除 (慎用)
        [--report-json out.json]               # 可选 JSON 报告
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

DEFAULT_SCOPES: tuple[str, ...] = (
    ".data",
    "factor/research",
    "strategy/research",
    "model/research",
    "logs",
)
MTIME_TOL_SEC = 1.0
_SKIP_NAMES = {"__pycache__", ".DS_Store"}


@dataclass(frozen=True)
class FileDiff:
    rel_path: str
    action: str
    src_mtime: float | None
    dst_mtime: float | None
    src_size: int | None
    dst_size: int | None


def _resolve_main(worktree: Path, explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.resolve()
    result = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True, check=True,
    )
    git_common_dir = Path(result.stdout.strip())
    if git_common_dir.name == ".git":
        return git_common_dir.parent
    return git_common_dir.parent.parent if git_common_dir.parent.name == "worktrees" else git_common_dir.parent


def _iter_files(root: Path) -> Iterable[Path]:
    if not root.exists():
        return
    for p in root.rglob("*"):
        if any(part in _SKIP_NAMES for part in p.parts):
            continue
        if p.is_file():
            yield p


def _filter_gitignored(repo_root: Path, rel_paths: list[str]) -> set[str]:
    """返回 rel_paths 中被 .gitignore 排除的子集. 已被 git tracked 的文件不算 ignored."""
    if not rel_paths:
        return set()
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "check-ignore", "--stdin"],
        input="\n".join(rel_paths), text=True, capture_output=True,
    )
    return {line.strip() for line in proc.stdout.splitlines() if line.strip()}


def _is_shared_with_dst(src_scope: Path, dst_root: Path, scope: str) -> bool:
    if not src_scope.is_symlink():
        return False
    try:
        return src_scope.resolve() == (dst_root / scope).resolve()
    except OSError:
        return False


def scan_scope(src_root: Path, dst_root: Path, scope: str) -> list[FileDiff]:
    diffs: list[FileDiff] = []
    src_scope = src_root / scope
    if _is_shared_with_dst(src_scope, dst_root, scope):
        return diffs
    candidates = [str(p.relative_to(src_root)) for p in _iter_files(src_scope)]
    ignored = _filter_gitignored(dst_root, candidates)
    for rel_str in candidates:
        if rel_str not in ignored:
            continue
        src_p = src_root / rel_str
        rel = Path(rel_str)
        dst_p = dst_root / rel
        src_st = src_p.stat()
        if not dst_p.exists():
            diffs.append(FileDiff(str(rel), "copy-new", src_st.st_mtime, None, src_st.st_size, None))
            continue
        dst_st = dst_p.stat()
        if src_st.st_mtime > dst_st.st_mtime + MTIME_TOL_SEC:
            diffs.append(FileDiff(str(rel), "copy-newer", src_st.st_mtime, dst_st.st_mtime, src_st.st_size, dst_st.st_size))
        elif src_st.st_mtime < dst_st.st_mtime - MTIME_TOL_SEC:
            diffs.append(FileDiff(str(rel), "skip-dst-newer", src_st.st_mtime, dst_st.st_mtime, src_st.st_size, dst_st.st_size))
        elif src_st.st_size != dst_st.st_size:
            diffs.append(FileDiff(str(rel), "copy-size-mismatch", src_st.st_mtime, dst_st.st_mtime, src_st.st_size, dst_st.st_size))
    return diffs


def apply_diffs(
    src_root: Path,
    dst_root: Path,
    diffs: list[FileDiff],
    *,
    dry_run: bool = True,
    prune: bool = False,
) -> tuple[int, int, int]:
    import shutil
    copied = skipped = pruned = 0
    for d in diffs:
        src_p = src_root / d.rel_path
        dst_p = dst_root / d.rel_path
        if d.action.startswith("copy"):
            if not dry_run:
                dst_p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_p, dst_p)
            copied += 1
            if prune and not dry_run:
                src_p.unlink(missing_ok=True)
                pruned += 1
        else:
            skipped += 1
    return copied, skipped, pruned


def sync_worktree(
    worktree: Path,
    main: Path | None = None,
    scopes: Iterable[str] = DEFAULT_SCOPES,
    *,
    apply: bool = False,
    prune: bool = False,
) -> dict:
    src_root = Path(worktree).resolve()
    dst_root = _resolve_main(src_root, Path(main).resolve() if main else None)
    if src_root == dst_root:
        raise ValueError(f"src == dst ({src_root}), 拒绝同步自身")
    if not src_root.exists():
        raise FileNotFoundError(f"worktree 不存在: {src_root}")
    if not dst_root.exists():
        raise FileNotFoundError(f"main 不存在: {dst_root}")
    report: dict = {
        "src": str(src_root), "dst": str(dst_root),
        "mode": "apply" if apply else "dry-run",
        "prune": prune,
        "scopes": {},
        "totals": {"copy": 0, "skip-dst-newer": 0, "prune": 0},
    }
    for scope in scopes:
        src_scope = src_root / scope
        shared = _is_shared_with_dst(src_scope, dst_root, scope)
        diffs = scan_scope(src_root, dst_root, scope)
        copied, skipped, pruned = apply_diffs(src_root, dst_root, diffs, dry_run=not apply, prune=prune)
        report["scopes"][scope] = {
            "shared_symlink": shared,
            "diff_count": len(diffs),
            "copy": copied,
            "skip-dst-newer": skipped,
            "prune": pruned,
            "files": [asdict(d) for d in diffs],
        }
        report["totals"]["copy"] += copied
        report["totals"]["skip-dst-newer"] += skipped
        report["totals"]["prune"] += pruned
    return report


def _print_report(report: dict, *, verbose: bool = False) -> None:
    print(f"src (worktree): {report['src']}")
    print(f"dst (main)    : {report['dst']}")
    print(f"mode          : {report['mode'].upper()}{' + PRUNE' if report['prune'] else ''}")
    print()
    for scope, info in report["scopes"].items():
        if info.get("shared_symlink"):
            print(f"[{scope}] shared-symlink (跳过, 与 main 同源)")
            continue
        head = f"[{scope}] diffs={info['diff_count']} copy={info['copy']} skip-dst-newer={info['skip-dst-newer']}"
        if report["prune"]:
            head += f" pruned={info['prune']}"
        print(head)
        if verbose:
            for f in info["files"][:20]:
                print(f"    {f['action']:20s} {f['rel_path']}")
            if len(info["files"]) > 20:
                print(f"    ... 还有 {len(info['files']) - 20} 个文件")
    print()
    print(f"总计: copy={report['totals']['copy']} skip-dst-newer={report['totals']['skip-dst-newer']} prune={report['totals']['prune']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="git worktree → main 非 git 产物同步")
    ap.add_argument("--worktree", required=True, help="worktree 根目录")
    ap.add_argument("--main", default=None, help="main 仓库根 (默认从 git common-dir 推断)")
    ap.add_argument("--scope", nargs="*", default=list(DEFAULT_SCOPES), help=f"同步范围 (默认 {DEFAULT_SCOPES})")
    ap.add_argument("--apply", action="store_true", help="实际执行 (默认 dry-run)")
    ap.add_argument("--prune", action="store_true", help="同步后从 worktree 删除已迁移文件 (仅 --apply 生效)")
    ap.add_argument("--verbose", action="store_true", help="逐文件列出 diff (头部 20 个)")
    ap.add_argument("--report-json", default="", help="导出 JSON 报告路径")
    args = ap.parse_args(argv)

    if args.prune and not args.apply:
        print("WARN: --prune 仅在 --apply 模式生效, dry-run 不会删除任何文件", file=sys.stderr)

    try:
        report = sync_worktree(
            worktree=Path(args.worktree),
            main=Path(args.main) if args.main else None,
            scopes=args.scope,
            apply=args.apply,
            prune=args.prune,
        )
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    _print_report(report, verbose=args.verbose)
    if args.report_json:
        Path(args.report_json).write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"报告已写入 {args.report_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
