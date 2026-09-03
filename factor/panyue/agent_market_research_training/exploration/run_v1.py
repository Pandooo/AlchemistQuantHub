"""Agent 市场研究 ContextNetwork v1.5 阶段 CLI。"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.runner import (
    ALL_STAGES,
    PreNewsRunner,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="运行 v1.5 可恢复研究阶段"
    )
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--experiment", default=None)
    parser.add_argument(
        "--stage",
        required=True,
        choices=ALL_STAGES,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_project_config(
        args.config,
        experiment=args.experiment,
    )
    outcome = PreNewsRunner(cfg).run(cfg, stage=args.stage)
    print(
        json.dumps(
            outcome.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return outcome.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
