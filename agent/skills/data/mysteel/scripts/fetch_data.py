#!/usr/bin/env python3
"""Mysteel L3 API 历史数据获取 (2026-04-18 攻克后的统一入口).

核心端点: POST /mysteelsearch/index/listValue
认证: header `token` = AES-GCM 加密的明文 token (需 refresh_encrypted_token.py 获取)
返回: [{"code","dateTime","value","publishTime"}]

用法:
  # 单指标, 拉全部历史
  .venv/bin/python3 skills/mysteel/scripts/fetch_data.py --codes ID00337161

  # 多指标, 输出 parquet
  .venv/bin/python3 skills/mysteel/scripts/fetch_data.py \\
      --codes ID00337161,ID00183781 \\
      --output .data/raw/mysteel/rebar_fob.parquet

  # 验证模式 (只取 50 个点)
  .venv/bin/python3 skills/mysteel/scripts/fetch_data.py --codes ID00337161 --verify

加密 token 获取:
  sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402


def parse_list_value_rows(rows: list[dict]) -> pd.DataFrame:
    """listValue 响应 → 标准 DataFrame.

    输入行格式: {"code","dateTime","value","publishTime"}
    输出列: index_code (str), date (datetime64[ns]), value (float), publish_time (datetime64[ns])
    """
    if not rows:
        return pd.DataFrame(columns=["index_code", "date", "value", "publish_time"])
    df = pd.DataFrame([
        {
            "index_code": r.get("code", ""),
            "date": r.get("dateTime", ""),
            "value": r.get("value"),
            "publish_time": r.get("publishTime", ""),
        }
        for r in rows
    ])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    df["publish_time"] = pd.to_datetime(df["publish_time"], errors="coerce")
    return df.dropna(subset=["date"]).sort_values(["index_code", "date"]).reset_index(drop=True)


def print_summary(df: pd.DataFrame) -> None:
    if df.empty:
        print("⚠️ 未获取到数据")
        return
    print("=" * 60)
    print("  Mysteel listValue 拉取摘要")
    print("=" * 60)
    print(f"  总行数: {len(df):,}")
    print(f"  指标数: {df['index_code'].nunique()}")
    print(f"  日期范围: {df['date'].min()} ~ {df['date'].max()}")
    print(f"  非空值率: {df['value'].notna().mean():.1%}")
    print("\n  指标明细:")
    for code, grp in df.groupby("index_code"):
        vals = grp["value"].dropna()
        if vals.empty:
            print(f"    {code}: {len(grp)} 行 (全空)")
        else:
            print(
                f"    {code}: {len(grp):,} 行, "
                f"{grp['date'].min()}~{grp['date'].max()}, "
                f"值域 [{vals.min():.2f}, {vals.max():.2f}]"
            )
    print("=" * 60)
    print("\n前 5 行:")
    print(df.head(5).to_string(index=False))
    print("\n后 5 行:")
    print(df.tail(5).to_string(index=False))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Mysteel L3 listValue 数据拉取",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("用法:")[1] if "用法:" in __doc__ else "",
    )
    parser.add_argument("--codes", type=str, required=True,
                        help="指标编码, 逗号分隔 (如 ID00337161,ID00183781)")
    parser.add_argument("--size", type=int, default=9999,
                        help="每个指标取多少数据点 (默认 9999 即全部)")
    parser.add_argument("--verify", action="store_true",
                        help="验证模式, size=50 快速冒烟")
    parser.add_argument("--output", type=str,
                        help="输出 parquet 路径 (默认仅 stdout 打印)")
    parser.add_argument("--sleep", type=float, default=0.5,
                        help="每个指标请求间隔秒数 (默认 0.5)")
    parser.add_argument("--auto-logout", action="store_true",
                        help="(危险, 默认关闭) 结束时自动 logout. ⚠️ logout 是 token 级别的, 会把"
                             "共用此 token 的 App session 也踢掉; 加了设备指纹后根本不会产生无头登录, "
                             "兜底 logout 弊大于利, 仅用于紧急排查场景")
    args = parser.parse_args()

    codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    if not codes:
        print("❌ --codes 为空", file=sys.stderr)
        sys.exit(1)

    size = 50 if args.verify else args.size

    from data.pipeline.clients.mysteel_client import (
        create_mysteel_client_api,
        MysteelTokenError,
    )

    try:
        client = create_mysteel_client_api()
    except MysteelTokenError as e:
        print(f"❌ {e}", file=sys.stderr)
        sys.exit(1)

    print(f"拉取 {len(codes)} 个指标, size={size}, 预估 {len(codes) * args.sleep:.0f}s")
    all_rows: list[dict] = []
    for i, code in enumerate(codes, 1):
        try:
            rows = client.list_value(code, size=size)
            print(f"  [{i}/{len(codes)}] {code}: {len(rows)} 行")
            all_rows.extend(rows)
        except MysteelTokenError as e:
            print(f"❌ token 过期: {e}", file=sys.stderr)
            print("   重刷: sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py",
                  file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"  [{i}/{len(codes)}] {code}: ❌ {e}")
        if i < len(codes):
            time.sleep(args.sleep)

    df = parse_list_value_rows(all_rows)
    print_summary(df)

    if args.output and not df.empty:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out, index=False, compression="snappy")
        print(f"\n💾 已保存: {out}")

    # --auto-logout 显式要求才执行 (默认关闭, 因为 logout 可能误杀 App session)
    if args.auto_logout:
        _explicit_logout_with_confirm(client)


def _explicit_logout_with_confirm(client) -> None:
    """显式 --auto-logout 时才跑 logout. 会检测 App 状态, App 在跑直接拒绝.

    设计原则: logout 是 token 级别的, 共用此 token 的所有 session 都会失效,
    包括 App 的本机登录。加了设备指纹后 Python 与 App 共用设备槽, 不会产生
    无头登录, 兜底 logout 弊大于利, 默认关闭。
    """
    try:
        pgrep = subprocess.run(
            ["pgrep", "-f", "钢联智能版终端LITE$"],
            capture_output=True, text=True,
        )
        app_running = pgrep.returncode == 0 and pgrep.stdout.strip()
    except Exception:
        app_running = True  # 查不到就保守当作在跑

    if app_running:
        print("\n⚠️  检测到 App 在跑, 拒绝 logout (会让 App 登录也失效)")
        print("   如果真的要 logout, 先关掉 App, 再跑 logout_all.py")
        return

    print("\nℹ️  --auto-logout 显式启用, 执行 logout ...")
    try:
        result = client.logout_both()
        if result["success"]:
            print(f"   ✅ token 已失效 (L1={result['l1']}, v2={result['v2']})")
            print("   下次使用前需重开 App 并跑 refresh_encrypted_token.py")
        else:
            print(f"   ⚠️  logout 两端都失败: {result}")
    except Exception as e:
        print(f"   ⚠️  logout 异常: {e}")


if __name__ == "__main__":
    main()
