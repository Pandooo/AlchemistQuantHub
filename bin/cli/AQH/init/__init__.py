"""AQH.init — `python -m AQH init` 10 步状态机编排器。

目标体验 (类 create-next-app): git clone → python3 -m AQH init 一条命令引导到研究环境就绪;
幂等可重跑 / 断点续跑 (.aqh/init_state.json) / -y 非交互模式供公共运维环境部署。

应答合并优先级 (低 → 高): state.answers (续跑记忆) < --answers FILE.yaml < CLI flags < 交互补问。
模块级仅标准库 — venv 前 (preflight/venv 步) 不依赖任何三方包。
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from AQH import __version__, workspace
from AQH.init import ui
from AQH.init.context import InitContext, InitError
from AQH.init.state import InitState
from AQH.init.steps import STEPS, Step

__all__ = ["run_init", "InitContext", "InitError", "InitState", "STEPS", "Step"]


def _parse_flat_yaml(text: str) -> dict:
    """扁平 `key: value` 解析兜底 (引导解释器无 yaml 时用; answers 文件约定为扁平键值)。"""
    out: dict = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, _, val = stripped.partition(":")
        val = val.split(" #")[0].strip().strip("'\"")
        if key.strip():
            out[key.strip()] = val
    return out


def _load_answers_file(path: str) -> dict:
    """--answers FILE.yaml → dict; venv 前无 yaml 时退化为扁平键值解析。"""
    p = Path(path).expanduser()
    if not p.exists():
        raise InitError(f"answers 文件不存在: {p}")
    text = p.read_text(encoding="utf-8")
    try:
        import yaml

        data = yaml.safe_load(text) or {}
        if not isinstance(data, dict):
            raise InitError(f"answers 文件顶层必须是 mapping: {p}")
        return {str(k): ("" if v is None else str(v)) for k, v in data.items()}
    except ImportError:
        return _parse_flat_yaml(text)


def _selected(args: argparse.Namespace) -> set:
    """--from-step / --only-steps → 本轮参与的步骤名集合 (未知名报错)。"""
    names = [s.name for s in STEPS]
    selected = set(names)
    from_step = getattr(args, "from_step", None)
    if from_step:
        if from_step not in names:
            raise InitError(f"--from-step 未知步骤: {from_step} (可选: {', '.join(names)})")
        selected = set(names[names.index(from_step):])
    only = getattr(args, "only_steps", None)
    if only:
        wanted = {s.strip() for s in str(only).split(",") if s.strip()}
        unknown = wanted - set(names)
        if unknown:
            raise InitError(f"--only-steps 未知步骤: {', '.join(sorted(unknown))} (可选: {', '.join(names)})")
        selected &= wanted
    return selected


def _resume_hint(ctx: InitContext) -> None:
    done = [s.name for s in STEPS if ctx.state.done(s.name)]
    last = done[-1] if done else "(无)"
    print(f"\n→ 已完成到 {last}; 修复后重跑 `python -m AQH init` 断点续跑 (--fresh 从头, --from-step 指定起点)")


def _execute(ctx: InitContext, steps: list, selected: set) -> int:
    """逐步执行: profile 过滤 → skip 判定 → needs_cloud → done+check 跳过 → run + mark_done。"""
    # cloud 步不在本轮但历史已 done → best-effort 恢复 ctx.init_config (供 mounts/settings/machines)
    if "cloud" not in selected and ctx.state.done("cloud") and not ctx.flag("no_cloud"):
        try:
            from AQH.init.steps import _check_cloud

            _check_cloud(ctx)
        except Exception:
            pass

    total = len(steps)
    for idx, step in enumerate(steps, 1):
        if step.name not in selected:
            continue  # --from-step / --only-steps 之外, 静默略过 (不标 done)
        ui.step_header(idx, total, step.name, step.title)
        if ctx.profile not in step.profiles:
            ui.skip(f"profile={ctx.profile} 不适用 (仅 {'/'.join(step.profiles)})")
            ctx.state.mark_done(step.name)
            ctx.state.save()
            continue
        reason = step.skip(ctx) if step.skip else None
        if reason:
            ui.skip(reason)
            ctx.state.mark_done(step.name)
            ctx.state.save()
            continue
        if step.needs_cloud and ctx.init_config is None:
            ui.skip("无云端配置 (cloud 步未执行 / --no-cloud)")
            ctx.state.mark_done(step.name)
            ctx.state.save()
            continue
        if ctx.state.done(step.name) and step.check is not None:
            try:
                passed = bool(step.check(ctx))
            except Exception:
                passed = False
            if passed:
                ui.done_mark()
                continue
        step.run(ctx)
        ctx.state.mark_done(step.name)
        ctx.state.save()
    return 0


def run_init(args: argparse.Namespace, root=None) -> int:
    """init 子命令入口 (cli dispatch); root 仅供测试注入, 默认 workspace.ROOT。"""
    root = Path(root) if root else workspace.ROOT
    state = InitState.load(root / ".aqh" / "init_state.json")
    if getattr(args, "fresh", False):
        state.reset()
        print("→ --fresh: 已清空 init 状态, 从头执行")

    ctx = InitContext(root=root, args=args, state=state)
    try:
        # 应答合并: state.answers < --answers 文件 < CLI flags
        answers: dict = dict(state.answers)
        if getattr(args, "answers", None):
            file_answers = _load_answers_file(args.answers)
            answers.update({k: v for k, v in file_answers.items() if str(v).strip()})
        for key in ("user", "pool", "cloud_root", "profile"):
            val = getattr(args, key, None)
            if val:
                answers[key] = str(val)
        ctx.answers = answers
        ctx.profile = str(answers.get("profile") or "workstation")

        ui.banner(__version__, root)
        selected = _selected(args)

        # 必填项前置校验 (-y 缺失 → 明确报错; 交互模式补问)
        if not str(answers.get("user") or "").strip():
            answers["user"] = ui.ask(
                "研究员标识 (author, 用于 factor/<author>/ 隔离)",
                yes=bool(getattr(args, "yes", False)), required=True, name="user (--user)",
            )
        if (getattr(args, "yes", False) and not getattr(args, "no_cloud", False)
                and "cloud" in selected and not str(answers.get("cloud_root") or "").strip()):
            raise InitError("非交互模式缺少 cloud_root (--cloud-root / --answers 文件), 或改用 --no-cloud 离线模式")

        # 无 secret 应答落状态 (断点续跑不再重问)
        for key in ("user", "pool", "cloud_root", "profile"):
            if str(answers.get(key) or "").strip():
                state.answers[key] = str(answers[key])
        state.save()

        return _execute(ctx, STEPS, selected)
    except KeyboardInterrupt:
        state.save()
        print("\n⏸ 已中断")
        _resume_hint(ctx)
        return 1
    except InitError as exc:
        state.save()
        ui.bad(str(exc))
        _resume_hint(ctx)
        return 1
    except Exception:
        state.save()
        traceback.print_exc()
        _resume_hint(ctx)
        return 1
