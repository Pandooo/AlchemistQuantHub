"""无状态市场数据 MCP：暴露多源 PIT 新闻检索。"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
from mcp.server.fastmcp import FastMCP

from .config import ProjectConfig, load_project_config
from .market_news_search import MarketNewsSearch

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"


def create_market_data_mcp(
    cfg: ProjectConfig,
    *,
    host: str | None = None,
    port: int | None = None,
    max_as_of_exclusive: str | None = None,
    audit_path: str | Path | None = None,
    max_calls: int | None = None,
) -> FastMCP:
    """构建无会话状态 MCP；工具闭包只持有冻结 config 与只读 adapter。"""
    mcp_cfg = cfg.get("data.market_tools.smartag_news.mcp")
    resolved_host = str(mcp_cfg["http_host"] if host is None else host)
    resolved_port = int(mcp_cfg["http_port"] if port is None else port)
    searcher = MarketNewsSearch(cfg)
    call_count = 0
    audit_target = Path(audit_path).resolve() if audit_path else None
    cutoff = (
        pd.Timestamp(max_as_of_exclusive)
        if max_as_of_exclusive is not None
        else None
    )
    if cutoff is not None and cutoff.tzinfo is None:
        cutoff = cutoff.tz_localize(
            str(cfg.get("data.market_tools.smartag_news.search.timezone"))
        )
    server = FastMCP(
        "AQH Market Data",
        instructions=("按显式历史截面检索市场数据。禁止省略 as_of/lookback_days，不保存会话、偏好或上次查询结果。"),
        host=resolved_host,
        port=resolved_port,
        json_response=bool(mcp_cfg["json_response"]),
        stateless_http=bool(mcp_cfg["stateless_http"]),
    )

    @server.tool()
    def search_market_news(
        as_of: str,
        lookback_days: int,
        keywords: list[str] | None = None,
        match_mode: str = "all",
        limit: int = 20,
    ) -> dict[str, Any]:
        """检索 as_of 向前 N 日新闻；为空时返回重要新闻，越过冻结研究边界则拒绝。"""
        nonlocal call_count
        call_count += 1
        if max_calls is not None and int(max_calls) > 0 and call_count > int(max_calls):
            raise RuntimeError("本节点本样本的新闻查询预算已用完")
        result = searcher.search(
            cfg,
            as_of=as_of,
            lookback_days=lookback_days,
            keywords=keywords,
            match_mode=match_mode,
            limit=limit,
        )
        resolved = pd.Timestamp(
            result["resolved_window"]["right_inclusive"]
        )
        if cutoff is not None and not resolved < cutoff:
            raise RuntimeError(
                "PIT_VIOLATION: resolved_as_of 必须严格早于当前目标时点"
            )
        if audit_target is not None:
            returned_ids = sorted(
                str(item["document_id"])
                for item in result.get("items") or []
            )
            audit = {
                "schema_version": "workspace_tool_audit.v1",
                "tool": "search_market_news",
                "requested_as_of": str(as_of),
                "requested_lookback_days": int(lookback_days),
                "requested_keywords": [
                    str(value) for value in (keywords or [])
                ],
                "requested_match_mode": str(match_mode),
                "requested_limit": int(limit),
                "target_asof_exclusive": (
                    cutoff.isoformat() if cutoff is not None else None
                ),
                "resolved_as_of": resolved.isoformat(),
                "query_hash": result["query_hash"],
                "result_hash": result["result_hash"],
                "corpus_version": result["corpus_version"],
                "returned_document_ids": returned_ids,
                "returned_count": len(returned_ids),
            }
            audit_target.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(
                audit_target,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(
                    (
                        json.dumps(
                            audit,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                        + "\n"
                    ).encode("utf-8")
                )
        return result

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动 AQH 无状态市场数据 MCP")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG),
    )
    parser.add_argument(
        "--experiment",
        default="flash_baseline",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default=None,
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--max-as-of-exclusive", default=None)
    parser.add_argument("--audit-path", default=None)
    parser.add_argument(
        "--max-calls",
        type=int,
        default=0,
        help="兼容旧运行器的可选硬上限；0 表示不限制（v3.1 默认）",
    )
    parser.add_argument("--project-root", default=None)
    args = parser.parse_args(argv)
    if args.project_root is not None:
        project_root = Path(args.project_root).resolve()
        if not (project_root / "factor").is_dir() or not (
            project_root / "quant_core"
        ).is_dir():
            raise RuntimeError("--project-root 不是 AQH 项目根")
        os.chdir(project_root)
    cfg = load_project_config(
        args.config,
        experiment=args.experiment,
    )
    server = create_market_data_mcp(
        cfg,
        host=args.host,
        port=args.port,
        max_as_of_exclusive=args.max_as_of_exclusive,
        audit_path=args.audit_path,
        max_calls=None if args.max_calls <= 0 else args.max_calls,
    )
    transport = args.transport or str(cfg.get("data.market_tools.smartag_news.mcp.default_transport"))
    server.run(transport=transport)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
