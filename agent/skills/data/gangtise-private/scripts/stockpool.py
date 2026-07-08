import os
import sys
from io import TextIOWrapper
from typing import List, Optional, Tuple

import pandas as pd
import requests

script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.append(script_dir)

from utils import (
    GET_POOL_LIST_URL,
    GET_STOCK_LIST_URL,
    GTS_AUTHORIZATION,
    HEADERS_EXTRA,
    check_version,
    format_response,
    load_pool_ids_from_file,
)

DEFAULT_POOL_LIMIT = 100


def _parse_str_list(raw: str) -> List[str]:
    if not raw or not str(raw).strip():
        return []
    return [x.strip() for x in str(raw).replace("，", ",").split(",") if x.strip()]


def _api_error_message(body: dict, fallback: str = "") -> str:
    if isinstance(body, dict):
        return str(body.get("msg") or body.get("message") or fallback)
    return fallback


def _fetch_pool_list(headers: dict) -> Tuple[List[dict], Optional[str]]:
    try:
        r = requests.post(GET_POOL_LIST_URL, headers=headers, json={}, timeout=120)
        if r.status_code != 200:
            return [], f"股票池列表 HTTP {r.status_code}: {r.text[:500]}"
        body = r.json()
    except Exception as e:
        return [], f"股票池列表请求失败: {e}"

    if str(body.get("code", "")) != "000000" or body.get("status") is not True:
        return [], f"股票池列表接口错误: {_api_error_message(body)}"

    data = body.get("data") or []
    if not isinstance(data, list):
        return [], "股票池列表返回 data 格式异常"
    return data, None


def _fetch_stock_list(headers: dict, pool_id_list: List[str]) -> Tuple[List[dict], Optional[str]]:
    ids = [str(x).strip() for x in pool_id_list if str(x).strip()]
    if not ids:
        return [], "股票池 ID 列表为空"

    payload = {"poolIdList": ids}
    try:
        r = requests.post(GET_STOCK_LIST_URL, headers=headers, json=payload, timeout=120)
        if r.status_code != 200:
            return [], f"证券明细 HTTP {r.status_code}: {r.text[:500]}"
        body = r.json()
    except Exception as e:
        return [], f"证券明细请求失败: {e}"

    if str(body.get("code", "")) != "000000" or body.get("status") is not True:
        return [], f"证券明细接口错误: {_api_error_message(body)}"

    data = body.get("data") or []
    if not isinstance(data, list):
        return [], "证券明细返回 data 格式异常"
    return data, None


def _pools_to_df(pools: List[dict]) -> pd.DataFrame:
    records = []
    for item in pools:
        records.append(
            {
                "pool_id": item.get("poolId"),
                "pool_name": item.get("poolName"),
            }
        )
    return pd.DataFrame(records)


def _stocks_to_df(stocks: List[dict]) -> pd.DataFrame:
    records = []
    for item in stocks:
        records.append(
            {
                "security_code": item.get("securityCode"),
                "security_abbr": item.get("securityName"),
            }
        )
    df = pd.DataFrame(records)
    if not df.empty and "security_code" in df.columns:
        df = df.drop_duplicates(subset=["security_code"], keep="first")
    return df


def _filter_pools_by_keyword(pools: List[dict], keyword: str) -> List[dict]:
    kw = (keyword or "").strip()
    if not kw:
        return pools
    return [
        p
        for p in pools
        if kw in str(p.get("poolName") or "") or kw in str(p.get("poolId") or "")
    ]


def _apply_pool_limit(pools: List[dict], limit: Optional[int]) -> List[dict]:
    if limit is None or limit <= 0:
        return pools
    return pools[: int(limit)]


def stockpool_search(
    keyword: str = "",
    limit: int = DEFAULT_POOL_LIMIT,
    **kwargs,
):
    usage: dict = {}
    if GTS_AUTHORIZATION is None:
        return format_response(
            {
                "state": "error",
                "message": "未配置 gangtise 授权，无法调用 open 接口",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    headers = {"Authorization": GTS_AUTHORIZATION}
    headers.update(HEADERS_EXTRA)
    pools, err = _fetch_pool_list(headers)
    if err:
        return format_response(
            {"state": "error", "message": err, "data": [], "usage": usage},
            "stockpool",
        )
    if not pools:
        return format_response(
            {
                "state": "error",
                "message": "当前账号下无自选股股票池",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    pools = _filter_pools_by_keyword(pools, keyword)
    pools = _apply_pool_limit(pools, limit)
    if not pools:
        kw_hint = f"与「{keyword.strip()}」匹配的" if (keyword or "").strip() else ""
        return format_response(
            {
                "state": "error",
                "message": f"未找到{kw_hint}股票池",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    df = _pools_to_df(pools)
    parts = [
        {
            "data": df.to_dict(orient="records"),
            "module": "stockpool_pools",
            "type": "data",
        }
    ]
    msg = f"已获取 {len(df)} 个自选股股票池"
    if (keyword or "").strip():
        msg += f"（关键词：{keyword.strip()}）"
    return format_response(
        {"state": "success", "message": msg, "data": parts, "usage": usage},
        "stockpool",
    )


def stockpool_get(
    pool_ids: List[str],
    all_pools: bool = False,
    **kwargs,
):
    usage: dict = {}
    if GTS_AUTHORIZATION is None:
        return format_response(
            {
                "state": "error",
                "message": "未配置 gangtise 授权，无法调用 open 接口",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    if all_pools:
        pool_id_list = ["all"]
    else:
        pool_id_list = [str(x).strip() for x in pool_ids if str(x).strip()]
        if not pool_id_list:
            return format_response(
                {
                    "state": "error",
                    "message": "股票池 ID 列表不能为空（或使用 --all 获取全部池去重证券）",
                    "data": [],
                    "usage": usage,
                },
                "stockpool",
            )

    headers = {"Authorization": GTS_AUTHORIZATION}
    headers.update(HEADERS_EXTRA)
    stocks, err = _fetch_stock_list(headers, pool_id_list)
    if err:
        return format_response(
            {"state": "error", "message": err, "data": [], "usage": usage},
            "stockpool",
        )
    if not stocks:
        return format_response(
            {
                "state": "error",
                "message": "股票池中无证券或 ID 无效",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    df = _stocks_to_df(stocks)
    parts = [
        {
            "data": df.to_dict(orient="records"),
            "module": "stockpool_stocks",
            "type": "data",
        }
    ]
    if all_pools:
        msg = f"已获取全部自选股股票池去重后的 {len(df)} 只证券"
    else:
        msg = f"已获取 {len(pool_id_list)} 个股票池共 {len(df)} 只证券（已按代码去重）"
    return format_response(
        {"state": "success", "message": msg, "data": parts, "usage": usage},
        "stockpool",
    )


def stockpool_combine(
    keyword: str = "",
    limit: int = DEFAULT_POOL_LIMIT,
    all_pools: bool = False,
    **kwargs,
):
    usage: dict = {}
    if GTS_AUTHORIZATION is None:
        return format_response(
            {
                "state": "error",
                "message": "未配置 gangtise 授权，无法调用 open 接口",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    headers = {"Authorization": GTS_AUTHORIZATION}
    headers.update(HEADERS_EXTRA)
    if all_pools:
        return stockpool_get(pool_ids=[], all_pools=True)

    pools, err = _fetch_pool_list(headers)
    if err:
        return format_response(
            {"state": "error", "message": err, "data": [], "usage": usage},
            "stockpool",
        )
    if not pools:
        return format_response(
            {
                "state": "error",
                "message": "当前账号下无自选股股票池",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    pools = _filter_pools_by_keyword(pools, keyword)
    pools = _apply_pool_limit(pools, limit)
    if not pools:
        kw_hint = f"与「{keyword.strip()}」匹配的" if (keyword or "").strip() else ""
        return format_response(
            {
                "state": "error",
                "message": f"未找到{kw_hint}股票池，无法拉取证券明细",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    pool_ids = [str(p.get("poolId")).strip() for p in pools if p.get("poolId")]
    pool_names = [str(p.get("poolName") or p.get("poolId")) for p in pools]

    stocks, err = _fetch_stock_list(headers, pool_ids)
    if err:
        return format_response(
            {"state": "error", "message": err, "data": [], "usage": usage},
            "stockpool",
        )
    if not stocks:
        return format_response(
            {
                "state": "error",
                "message": "所选股票池中无证券",
                "data": [],
                "usage": usage,
            },
            "stockpool",
        )

    stocks_df = _stocks_to_df(stocks)
    pools_df = _pools_to_df(pools)
    parts = [
        # {
        #     "data": pools_df.to_dict(orient="records"),
        #     "module": "stockpool_pools",
        #     "type": "data",
        # },
        {
            "data": stocks_df.to_dict(orient="records"),
            "module": "stockpool_stocks",
            "type": "data",
        },
    ]
    name_preview = "、".join(pool_names[:3]) + ("等" if len(pool_names) > 3 else "")
    msg = f"已匹配股票池「{name_preview}」，共 {len(stocks_df)} 只证券（已按代码去重）"
    if (keyword or "").strip():
        msg += f"（关键词：{keyword.strip()}）"
    return format_response(
        {"state": "success", "message": msg, "data": parts, "usage": usage},
        "stockpool",
    )


def main():
    import argparse

    try:
        if not check_version():
            update_sh = os.path.join(script_dir, "update.sh")
            print(
                f"[WARNING] 存在 Gangtise private 版本更新，可以执行 {update_sh} 更新，请与用户确认是否更新\n"
            )
    except Exception:
        print("[WARNING] 检查 Gangtise private 版本失败\n")

    parser = argparse.ArgumentParser(
        description="自选股股票池：列出股票池、按池 ID 取证券明细，或先匹配池再取明细",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "-m",
        "--mode",
        choices=["search", "get", "combine"],
        default="combine",
        help="search=仅列股票池；get=按池 ID 取证券；combine=匹配池后取证券（默认）",
    )
    parser.add_argument(
        "-k",
        "--keyword",
        default="",
        help="股票池名称/ID 关键词过滤（search/combine，可选）",
    )
    parser.add_argument(
        "-l",
        "--limit",
        type=int,
        default=DEFAULT_POOL_LIMIT,
        help="search/combine 参与处理的股票池数量上限",
    )
    parser.add_argument(
        "--pool-ids",
        default="",
        help="股票池 ID，逗号分隔（mode=get）",
    )
    parser.add_argument(
        "--pool-ids-file",
        default=None,
        help="从 csv 读取 pool_id / poolId 列（mode=get）",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help='get/combine 时传 poolIdList=["all"]，返回全部池去重证券',
    )

    args = parser.parse_args()
    mode = args.mode
    keyword = (args.keyword or "").strip()
    limit = int(args.limit)
    all_pools = bool(args.all)

    if mode == "search":
        out = stockpool_search(keyword=keyword, limit=limit)
    elif mode == "get":
        pool_ids = _parse_str_list(args.pool_ids)
        if not pool_ids and args.pool_ids_file:
            try:
                pool_ids = load_pool_ids_from_file(args.pool_ids_file)
            except Exception as e:
                print(f"读取股票池文件失败: {e}")
                sys.exit(1)
        if not pool_ids and not all_pools:
            parser.error("mode=get 时必须提供 --pool-ids、--pool-ids-file 或 --all")
        out = stockpool_get(pool_ids=pool_ids, all_pools=all_pools)
    else:
        out = stockpool_combine(keyword=keyword, limit=limit, all_pools=all_pools)

    print(out)


if __name__ == "__main__":
    encoding = "utf-8"
    sys.stdout = TextIOWrapper(sys.stdout.buffer, encoding=encoding, errors="ignore")
    main()
