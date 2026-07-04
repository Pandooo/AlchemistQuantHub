"""context — InitContext 状态机贯穿对象 + InitError。仅标准库。

root 默认 workspace.ROOT (由 run_init 注入), 测试可注入 tmp_path;
各步骤取路径一律经 ctx.root, 不直接用 workspace.ROOT。
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from AQH.init.state import InitState


class InitError(Exception):
    """init 流程可预期失败 — 报错停, 修复后重跑 `python -m AQH init` 续跑。"""


@dataclass
class InitContext:
    root: Path
    args: argparse.Namespace
    state: InitState
    answers: dict = field(default_factory=dict)
    init_config: Optional[dict] = None
    project_config: Optional[dict] = None
    profile: str = "workstation"
    warnings: list = field(default_factory=list)
    data_pulled: bool = False  # data 步本次是否实际拉取成功 (verify 步据此决定跑 smoke)

    @property
    def venv_py(self) -> Path:
        return self.root / ".venv" / "bin" / "python"

    def flag(self, name: str, default: Any = None) -> Any:
        """args 取值 (测试可传最小 Namespace, 缺属性回退 default)。"""
        return getattr(self.args, name, default)

    def pool_remote(self) -> str:
        """数据池路径解析: --pool flag > answers.pool > init_config.data_pool.remote。"""
        val = self.flag("pool") or self.answers.get("pool") or ""
        if not str(val).strip() and self.init_config:
            val = (self.init_config.get("data_pool") or {}).get("remote") or ""
        return str(val).strip()

    def cloud_root(self) -> str:
        return str(self.answers.get("cloud_root") or self.state.answers.get("cloud_root") or "").strip()

    def warn(self, msg: str) -> None:
        """记入 summary 警告 (done 步统一打印)。"""
        self.warnings.append(msg)
