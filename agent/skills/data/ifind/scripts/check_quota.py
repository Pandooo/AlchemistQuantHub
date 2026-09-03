#!/usr/bin/env python3
"""查询同花顺 iFinD 账户数据额度使用情况。

调用 ThsClient.get_data_volume() 接口，输出各类数据的已用/剩余额度。
供 SKILL.md Step 2.5 额度检查流程使用。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# 确保项目根目录在 sys.path 中
PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    try:
        from data.pipeline.clients.ths_client import create_ths_client, ThsTokenError
    except ImportError as e:
        print(f"导入失败: {e}", file=sys.stderr)
        print("请确保在项目根目录下运行，且已安装依赖。", file=sys.stderr)
        sys.exit(1)

    try:
        client = create_ths_client()
    except ThsTokenError as e:
        print(f"认证错误: {e}", file=sys.stderr)
        print("\n请在 config/settings.yaml 中配置 ifind.refresh_token，", file=sys.stderr)
        print("或设置环境变量 AQH__IFIND__REFRESH_TOKEN。", file=sys.stderr)
        sys.exit(1)

    try:
        result = client.get_data_volume()
    except Exception as e:
        print(f"查询额度失败: {e}", file=sys.stderr)
        sys.exit(1)

    # 输出原始响应（供调试）
    if "--raw" in sys.argv:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    # 解析并格式化输出
    errorcode = result.get("errorcode", -1)
    if errorcode != 0:
        print(f"API 返回错误: errorcode={errorcode} errmsg={result.get('errmsg', '')}")
        sys.exit(1)

    tables = result.get("tables", {})
    if not tables:
        print("未返回额度数据。可能账号尚未激活或接口不可用。")
        return

    print("=" * 60)
    print("同花顺 iFinD 数据额度查询")
    print("=" * 60)

    # tables 是 dict: {类别名: {usage, limit, ratio}}
    if isinstance(tables, dict):
        for name, info in tables.items():
            if not isinstance(info, dict):
                continue
            usage = info.get("usage", "?")
            limit = info.get("limit", "?")
            ratio = info.get("ratio", "?")
            print(f"\n  {name:30s}  {usage:>12,} / {limit:>12,}  ({ratio})")
    else:
        # 兼容旧格式 (list)
        for table in tables:
            table_id = table.get("id", "未知")
            print(f"\n类别: {table_id}")
            for key, value in table.items():
                if key == "id":
                    continue
                print(f"  {key}: {value}")

    # 输出结构化 JSON（供程序化消费）
    if "--json" in sys.argv:
        print("\n--- JSON ---")
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
