#!/usr/bin/env python3
"""从 mapping.yaml + 原 field_types.yaml 派生 wind_field_types.yaml."""
from pathlib import Path
import yaml

BASE = Path(__file__).parent
mapping = yaml.safe_load((BASE / "mapping.yaml").read_text(encoding="utf-8"))
gild_ft = yaml.safe_load(
    (BASE.parent / "cn_eq_stock_fininfo_x" / "field_types.yaml").read_text(encoding="utf-8"))

# BS 默认 balance, IS/CF 默认 flow_ytd
DEFAULT_BY_STMT = {"bs": "balance", "is": "flow_ytd", "cf": "flow_ytd"}

out = {}
for stmt in ("bs", "is", "cf"):
    out[stmt] = {}
    stmt_rename = mapping["reports"][stmt]["rename"]
    stmt_gild_ft = gild_ft.get(stmt, {})
    for wind_en, info in stmt_rename.items():
        gild_en = info.get("gild_en")
        if not gild_en:
            continue
        # 查原 gild 字段的类型
        ftype = stmt_gild_ft.get(gild_en)
        if ftype is None:
            ftype = DEFAULT_BY_STMT[stmt]
        # wind 字段在 parquet 中是小写
        out[stmt][wind_en.lower()] = ftype
    # DERIVED 字段 (从 mapping.yaml 的 derived)
    for wind_en, info in mapping["reports"][stmt].get("derived", {}).items():
        out[stmt][wind_en.lower()] = DEFAULT_BY_STMT[stmt]

# 头部注释
header = """# 自动生成 — 由 gen_field_types.py 从 mapping.yaml + gild field_types.yaml 派生
# 字段累计类型说明见 gild_cn_eq_stock_fininfo_x/field_types.yaml 头部
# - bs 默认 balance (时点余额)
# - is/cf 默认 flow_ytd (年初累计流量)
# - DERIVED 字段也按上述默认分类

"""

target = BASE / "field_types.yaml"
target.write_text(header + yaml.safe_dump(out, allow_unicode=True, sort_keys=False),
                  encoding="utf-8")
print(f"生成 {target}")
for stmt in ("bs", "is", "cf"):
    from collections import Counter
    cnt = Counter(out[stmt].values())
    print(f"  {stmt}: {dict(cnt)}")
