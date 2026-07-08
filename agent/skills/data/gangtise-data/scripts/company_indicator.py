import json
import math
import os
import re
import sys
from datetime import date, timedelta
from io import TextIOWrapper
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests

script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.append(script_dir)

from security import batch_security_search

from utils import (
    GTS_AUTHORIZATION,
    HEADERS_EXTRA,
    INDICATOR_CROSS_SECTION_URL,
    INDICATOR_SEARCH_URL,
    INDICATOR_TIME_SERIES_URL,
    check_version,
    format_response,
)

SEARCH_LIMIT = 5
SEARCH_MAX_LIMIT = 100
POINTS_PER_100_CELLS = 0.05
ROOT_PARAM_ALIASES: Dict[str, str] = {
    "量纲": "scale",
    "日期类型": "calendarType",
}
ROOT_PARAM_KEYS = frozenset({"scale", "calendarType"})
CALENDAR_TYPE_VALUES: Dict[str, str] = {
    "ND": "ND",
    "nd": "ND",
    "自然日": "ND",
    "TD": "TD",
    "td": "TD",
    "交易日": "TD",
    "WD": "WD",
    "wd": "WD",
    "工作日": "WD",
}
SCALE_VALUES: Dict[str, str] = {
    "0": "0",
    "个": "0",
    "3": "3",
    "千": "3",
    "4": "4",
    "万": "4",
    "6": "6",
    "百万": "6",
    "8": "8",
    "亿": "8",
    "9": "9",
    "十亿": "9",
}


def _parse_str_list(raw: str) -> List[str]:
    if not raw or not str(raw).strip():
        return []
    return [x.strip() for x in str(raw).replace("，", ",").split(",") if x.strip()]


def _api_error_message(body: dict, fallback: str = "") -> str:
    if isinstance(body, dict):
        return str(body.get("msg") or body.get("message") or fallback)
    return fallback


def _load_indicator_codes_from_file(path: str) -> List[str]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"指标文件不存在: {path}")
    df = pd.read_csv(path)
    for col in ("indicator_code", "indicatorCode", "indicator_code_list"):
        if col in df.columns:
            return [str(x).strip() for x in df[col].dropna().tolist() if str(x).strip()]
    raise ValueError("指标文件须包含 indicator_code 或 indicatorCode 列")


def _load_security_codes_from_file(path: str) -> List[str]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"证券文件不存在: {path}")
    df = pd.read_csv(path)
    if "security_code" not in df.columns:
        raise ValueError("证券文件须包含 security_code 列（完整代码或证券名称等关键词）")
    return [str(x) for x in df["security_code"].dropna().tolist()]


def _default_dates(
    start_date: Optional[str],
    end_date: Optional[str],
) -> Tuple[str, str]:
    if not end_date:
        end_date = date.today().strftime("%Y-%m-%d")
    if not start_date:
        start_date = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")
    return start_date, end_date


def _date_span_days(start_date: str, end_date: str) -> int:
    s = date.fromisoformat(start_date[:10])
    e = date.fromisoformat(end_date[:10])
    return max(0, (e - s).days) + 1


def _parse_params_arg(raw: Optional[str]) -> Dict[str, Any]:
    if not raw or not str(raw).strip():
        return {}
    text = str(raw).strip()
    try:
        from json_repair import repair_json
        obj = repair_json(text, return_objects=True)
    except:
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"--params 须为合法 JSON 字典: {e}") from e
    if not isinstance(obj, dict):
        raise ValueError("--params 须为 JSON 对象（字典）")
    return obj


def _build_request_options(
    params: Dict[str, Any],
    indicator_codes: List[str],
) -> Tuple[Dict[str, Any], Optional[List[dict]]]:
    """将 -p 字典拆为根级参数与 indicatorParamList。

    根级仅 scale、calendarType 进入请求体顶层；其余标量键（如 adjustmentType）
    作为共享指标参数应用到本次全部指标；也可按指标编码嵌套覆盖，如
    {"adjustmentType":"3","qte_close":{"adjustmentType":"1"}}。
    """
    root_keys = {"scale", "calendarType"}
    root: Dict[str, Any] = {}
    nested_by_code: Dict[str, Dict[str, Any]] = {}
    shared_params: Dict[str, Any] = {}

    for key, val in params.items():
        if key in root_keys:
            root[key] = str(val)
        elif key in indicator_codes and isinstance(val, dict):
            nested_by_code[key] = val
        elif not isinstance(val, (dict, list)):
            shared_params[key] = val

    per_indicator: List[dict] = []
    for code in indicator_codes:
        merged: Dict[str, Any] = dict(shared_params)
        merged.update(nested_by_code.get(code, {}))
        parameters = [
            {"paramKey": str(pk), "paramValue": str(pv)}
            for pk, pv in merged.items()
            if pk not in root_keys
        ]
        if parameters:
            per_indicator.append({"indicatorCode": code, "parameters": parameters})
    return root, per_indicator or None


def _register_indicator_aliases(
    alias_map: Dict[str, str],
    matches: List[Tuple[str, str, str]],
    token: str,
    code: str,
    name: str,
) -> None:
    alias_map[token] = code
    if name:
        alias_map[name] = code
    alias_map[code] = code
    alias_map[code.lower()] = code
    matches.append((token, code, name or code))


def _format_indicator_match_comment(matches: List[Tuple[str, str, str]]) -> str:
    if not matches:
        return ""
    parts: List[str] = []
    for token, code, name in matches:
        if token == code or token.lower() == code.lower():
            parts.append(code)
        else:
            label = name if name and name != code else token
            parts.append(f"{label}({code})")
    return f"<!-- 匹配到的指标：{', '.join(parts)} -->\n"


def _register_param_aliases(param_alias_map: Dict[str, str], param_key: str, param_name: str) -> None:
    pk = (param_key or "").strip()
    pn = (param_name or "").strip()
    if pk:
        param_alias_map[pk] = pk
        param_alias_map[pk.lower()] = pk
    if pn:
        param_alias_map[pn] = pk


def _register_param_aliases_from_item(param_alias_map: Dict[str, str], item: dict) -> None:
    for p in item.get("parameterList") or []:
        if not isinstance(p, dict):
            continue
        _register_param_aliases(
            param_alias_map,
            str(p.get("paramKey", "")),
            str(p.get("paramName", "")),
        )


def _resolve_param_key(key: str, param_alias_map: Dict[str, str]) -> str:
    if key in ROOT_PARAM_ALIASES:
        return ROOT_PARAM_ALIASES[key]
    if key in ROOT_PARAM_KEYS:
        return key
    mapped = param_alias_map.get(key)
    if mapped is None and isinstance(key, str):
        mapped = param_alias_map.get(key.lower())
    return mapped if mapped else key


def _normalize_root_param_value(param_key: str, value: Any) -> str:
    text = str(value).strip()
    if param_key == "calendarType":
        return CALENDAR_TYPE_VALUES.get(text, CALENDAR_TYPE_VALUES.get(text.lower(), text))
    if param_key == "scale":
        return SCALE_VALUES.get(text, text)
    return text


def _normalize_param_value_dict(val: Dict[str, Any], param_alias_map: Dict[str, str]) -> Dict[str, Any]:
    normalized: Dict[str, Any] = {}
    for key, inner in val.items():
        nk = _resolve_param_key(key, param_alias_map)
        if nk in normalized and isinstance(normalized[nk], dict) and isinstance(inner, dict):
            normalized[nk] = {**normalized[nk], **_normalize_param_value_dict(inner, param_alias_map)}
        else:
            normalized[nk] = (
                _normalize_param_value_dict(inner, param_alias_map) if isinstance(inner, dict) else inner
            )
    return normalized


def _normalize_params_keys(
    params: Dict[str, Any],
    indicator_alias_map: Dict[str, str],
    param_alias_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """将 -p 中指标名/参数名的中文键替换为编码。"""
    merged_param_aliases: Dict[str, str] = dict(param_alias_map or {})
    normalized: Dict[str, Any] = {}

    def resolve_indicator_key(key: str) -> Optional[str]:
        code = indicator_alias_map.get(key)
        if code is None and isinstance(key, str):
            code = indicator_alias_map.get(key.lower())
        return code

    for key, val in params.items():
        param_key = _resolve_param_key(key, merged_param_aliases)
        if param_key in ROOT_PARAM_KEYS:
            normalized[param_key] = _normalize_root_param_value(param_key, val)
            continue

        indicator_code = resolve_indicator_key(key)
        if indicator_code and isinstance(val, dict):
            nested = _normalize_param_value_dict(val, merged_param_aliases)
            if indicator_code in normalized and isinstance(normalized[indicator_code], dict):
                normalized[indicator_code] = {**normalized[indicator_code], **nested}
            else:
                normalized[indicator_code] = nested
            continue

        if indicator_code:
            normalized[indicator_code] = val
            continue

        if param_key != key or key in merged_param_aliases or key in ROOT_PARAM_ALIASES:
            if isinstance(val, dict):
                nested = _normalize_param_value_dict(val, merged_param_aliases)
                if param_key in normalized and isinstance(normalized[param_key], dict):
                    normalized[param_key] = {**normalized[param_key], **nested}
                else:
                    normalized[param_key] = nested
            else:
                normalized[param_key] = val
            continue

        if isinstance(val, dict):
            normalized[key] = _normalize_param_value_dict(val, merged_param_aliases)
        else:
            normalized[key] = val
    return normalized


def _search_indicators(headers: dict, keyword: str, limit: int) -> Tuple[List[dict], Optional[str]]:
    req_limit = max(1, min(int(limit), SEARCH_MAX_LIMIT))
    payload = {"keyword": keyword.strip(), "limit": req_limit}
    try:
        r = requests.post(INDICATOR_SEARCH_URL, headers=headers, json=payload, timeout=120)
        if r.status_code != 200:
            return [], f"指标检索 HTTP {r.status_code}: {r.text[:500]}"
        body = r.json()
    except Exception as e:
        return [], f"指标检索请求失败: {e}"
    if str(body.get("code", "")) != "000000" or body.get("status") is not True:
        return [], f"指标检索接口错误: {_api_error_message(body)}"
    data = body.get("data") or []
    if not isinstance(data, list):
        return [], "指标检索返回 data 格式异常"
    return data, None


def _exact_match_items(keyword: str, items: List[dict]) -> List[dict]:
    kw = keyword.strip()
    kw_lower = kw.lower()
    return [
        x
        for x in items
        if str(x.get("indicatorName", "")).strip() == kw
        or str(x.get("indicatorCode", "")).strip().lower() == kw_lower
    ]


def _filter_search_results(keyword: str, items: List[dict]) -> List[dict]:
    exact = _exact_match_items(keyword, items)
    return exact if exact else items


def _is_indicators_arg_codes(raw: str) -> bool:
    s = (raw or "").strip()
    return bool(s) and re.fullmatch(r"[a-zA-Z,，]+", s) is not None


def _resolve_indicators_from_arg(
    headers: dict, raw: str
) -> Tuple[
    Optional[List[str]],
    Optional[str],
    Optional[str],
    Dict[str, str],
    List[Tuple[str, str, str]],
    Dict[str, str],
]:
    """将 --indicators 解析为指标编码。返回 (codes, search_markdown, error, alias_map, matches, param_alias_map)。"""
    alias_map: Dict[str, str] = {}
    matches: List[Tuple[str, str, str]] = []
    param_alias_map: Dict[str, str] = {}
    if _is_indicators_arg_codes(raw):
        codes = _parse_str_list(raw)
        for code in codes:
            _register_indicator_aliases(alias_map, matches, code, code, code)
        return codes, None, None, alias_map, matches, param_alias_map

    resolved: List[str] = []
    for token in _parse_str_list(raw):
        items, err = _search_indicators(headers, token, SEARCH_LIMIT)
        if err:
            return None, None, err, {}, [], {}
        if not items:
            return None, None, f"未找到与「{token}」相关的公司指标", {}, [], {}
        exact = _exact_match_items(token, items)
        if len(exact) == 1:
            item = exact[0]
            code = str(item["indicatorCode"])
            name = str(item.get("indicatorName", "")).strip()
            resolved.append(code)
            _register_indicator_aliases(alias_map, matches, token, code, name)
            _register_param_aliases_from_item(param_alias_map, item)
            continue
        display = exact if exact else items
        exact_only = bool(exact)
        if len(exact) > 1:
            prefix = f"「{token}」存在 {len(exact)} 条完全匹配，请指定更精确的指标：\n\n"
        else:
            prefix = f"未找到与「{token}」完全匹配的指标，以下为候选结果：\n\n"
        return None, prefix + _items_to_markdown(token, display, exact_only), None, {}, [], {}
    return resolved, None, None, alias_map, matches, param_alias_map


def _format_scope_list(scope_list: Optional[List[dict]]) -> str:
    if not scope_list:
        return "—"
    parts = []
    for s in scope_list:
        if not isinstance(s, dict):
            continue
        market = s.get("market") or ""
        st = s.get("securityType") or ""
        label = " / ".join(x for x in (market, st) if x)
        if label:
            parts.append(label)
    return "；".join(parts) if parts else "—"


def _format_parameter_list(param_list: Optional[List[dict]]) -> str:
    if not param_list:
        return "_无额外参数_"
    lines = [
        "| 参数编码 | 参数名称 | 类型 | 必填 | 默认值 | 说明 | 枚举 |",
        "| - | - | - | - | - | - | - |",
    ]
    for p in param_list:
        if not isinstance(p, dict):
            continue
        enums = p.get("enumList") or []
        enum_text = "；".join(
            f"{e.get('label', '')}={e.get('value', '')}"
            for e in enums
            if isinstance(e, dict)
        ) or "—"
        lines.append(
            "| {paramKey} | {paramName} | {paramType} | {required} | {defaultValue} | {paramDescription} | {enum} |".format(
                paramKey=p.get("paramKey", ""),
                paramName=p.get("paramName", ""),
                paramType=p.get("paramType", ""),
                required="是" if p.get("required") else "否",
                defaultValue=p.get("defaultValue", "") if p.get("defaultValue") is not None else "—",
                paramDescription=(p.get("paramDescription") or "—").replace("\n", " "),
                enum=enum_text,
            )
        )
    return "\n".join(lines)


def _indicator_item_to_markdown(item: dict, index: int) -> str:
    code = item.get("indicatorCode", "")
    name = item.get("indicatorName", "")
    score = item.get("score", "")
    desc = (item.get("description") or "—").strip()
    scope = _format_scope_list(item.get("scopeList"))
    params_md = _format_parameter_list(item.get("parameterList"))
    return (
        f"### {index}. {name} (`{code}`)\n\n"
        f"- **相关度得分**：{score}\n"
        f"- **适用范围**：{scope}\n"
        f"- **算法说明**：{desc}\n\n"
        f"**请求参数**\n\n{params_md}\n"
    )


def _items_to_markdown(keyword: str, items: List[dict], exact_only: bool) -> str:
    head = f"## 公司指标检索：「{keyword}」\n\n"
    if exact_only:
        head += f"共 {len(items)} 条**完全匹配**结果。\n\n"
    else:
        head += f"展示前 {len(items)} 条相关结果（无完全匹配时返回全部检索命中）。\n\n"
    body = "\n".join(_indicator_item_to_markdown(it, i + 1) for i, it in enumerate(items))
    return head + body


def _post_indicator_api(url: str, headers: dict, payload: dict) -> Tuple[Optional[dict], Optional[str]]:
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=300)
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}: {r.text[:500]}"
        body = r.json()
    except Exception as e:
        return None, f"请求失败: {e}"
    if str(body.get("code", "")) != "000000" or body.get("status") is not True:
        return None, _api_error_message(body, "接口返回失败")
    return body, None


def _count_value_cells(block: dict) -> int:
    values = block.get("values") or []
    total = 0
    for row in values:
        if isinstance(row, list):
            total += len(row)
    return total


def _parse_timeseries_block(block: dict) -> pd.DataFrame:
    dates = block.get("dates") or []
    codes = block.get("securityCodeList") or []
    names = block.get("securityNameList") or []
    ind_codes = block.get("indicatorCodeList") or []
    ind_names = block.get("indicatorNameList") or []
    values = block.get("values") or []
    records: List[dict] = []

    if len(codes) == 1 and len(ind_codes) >= 1:
        sec = str(codes[0])
        sec_name = str(names[0]) if names else ""
        for i, ind_c in enumerate(ind_codes):
            ind_n = str(ind_names[i]) if i < len(ind_names) else str(ind_c)
            row_vals = values[i] if i < len(values) else []
            for j, d in enumerate(dates):
                records.append(
                    {
                        "security_code": sec,
                        "security_name": sec_name,
                        "indicator_code": str(ind_c),
                        "indicator_name": ind_n,
                        "date": str(d)[:10],
                        "value": row_vals[j] if j < len(row_vals) else None,
                    }
                )
    elif len(ind_codes) == 1 and len(codes) >= 1:
        ind_c = str(ind_codes[0])
        ind_n = str(ind_names[0]) if ind_names else ind_c
        for i, sec in enumerate(codes):
            sec_name = str(names[i]) if i < len(names) else ""
            row_vals = values[i] if i < len(values) else []
            for j, d in enumerate(dates):
                records.append(
                    {
                        "security_code": str(sec),
                        "security_name": sec_name,
                        "indicator_code": ind_c,
                        "indicator_name": ind_n,
                        "date": str(d)[:10],
                        "value": row_vals[j] if j < len(row_vals) else None,
                    }
                )
    return pd.DataFrame(records)


def _parse_cross_section_block(block: dict) -> pd.DataFrame:
    dt = str(block.get("date", ""))[:10]
    codes = block.get("securityCodeList") or []
    names = block.get("securityNameList") or []
    ind_codes = block.get("indicatorCodeList") or []
    ind_names = block.get("indicatorNameList") or []
    values = block.get("values") or []
    records: List[dict] = []
    for i, ind_c in enumerate(ind_codes):
        ind_n = str(ind_names[i]) if i < len(ind_names) else str(ind_c)
        row = values[i] if i < len(values) else []
        for j, sec in enumerate(codes):
            records.append(
                {
                    "date": dt,
                    "security_code": str(sec),
                    "security_name": str(names[j]) if j < len(names) else "",
                    "indicator_code": str(ind_c),
                    "indicator_name": ind_n,
                    "value": row[j] if j < len(row) else None,
                }
            )
    return pd.DataFrame(records)


def _usage_from_cells(cell_count: int) -> float:
    if cell_count <= 0:
        return 0.0
    return math.ceil(cell_count / 100) * POINTS_PER_100_CELLS


def _resolve_a_share_codes(headers: dict, tokens: List[str]) -> Tuple[List[str], List[str], dict]:
    resolved = batch_security_search(
        tokens,
        category=["stock", "dr"],
        headers=headers,
        output_limit=1,
    )
    usage: dict = {}
    if resolved.get("state") != "success":
        return [], [], usage
    codes = resolved.get("codes") or []
    abbrs = resolved.get("abbrs") or []
    types = list(resolved.get("types") or [])
    for uk, uv in (resolved.get("usage") or {}).items():
        usage[uk] = usage.get(uk, 0) + (uv if isinstance(uv, (int, float)) else 0)
    a_codes: List[str] = []
    a_abbrs: List[str] = []
    skipped: List[str] = []
    for code, abbr, st in zip(codes, abbrs, types + [""] * max(0, len(codes) - len(types))):
        cu = str(code).strip().upper()
        if st == "A股" or cu.endswith((".SH", ".SZ", ".BJ")):
            a_codes.append(cu)
            a_abbrs.append(abbr)
        else:
            skipped.append(f"{cu}（{st or '非A股'}）")
    return a_codes, skipped, usage


def company_indicator_search(keyword: str):
    usage: dict = {}
    if GTS_AUTHORIZATION is None:
        return format_response(
            {
                "state": "error",
                "message": "未配置 gangtise 授权，无法调用 open 接口",
                "data": [],
                "usage": usage,
            },
            "company_indicator",
        )
    kw = (keyword or "").strip()
    if not kw:
        return format_response(
            {"state": "error", "message": "keyword 不能为空", "data": [], "usage": usage},
            "company_indicator",
        )
    headers = {"Authorization": GTS_AUTHORIZATION}
    headers.update(HEADERS_EXTRA)
    items, err = _search_indicators(headers, kw, SEARCH_LIMIT)
    if err:
        return format_response(
            {"state": "error", "message": err, "data": [], "usage": usage},
            "company_indicator",
        )
    if not items:
        return format_response(
            {
                "state": "error",
                "message": f"未找到与「{kw}」相关的公司指标",
                "data": [],
                "usage": usage,
            },
            "company_indicator",
        )
    before_filter = items
    items = _filter_search_results(kw, items)
    exact_only = len(items) < len(before_filter)

    markdown = _items_to_markdown(kw, items, exact_only)
    return format_response(
        {
            "state": "success",
            "message": markdown,
            "data": [],
            "usage": usage,
        },
        "company_indicator",
    )


def company_indicator_get(
    indicator_codes: List[str],
    securities: List[str],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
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
            "company_indicator",
        )

    indicators = [str(x).strip() for x in indicator_codes if str(x).strip()]
    if not indicators:
        return format_response(
            {"state": "error", "message": "indicatorCodeList 不能为空", "data": [], "usage": usage},
            "company_indicator",
        )
    tokens = [str(s).strip() for s in securities if str(s).strip()]
    if not tokens:
        return format_response(
            {
                "state": "error",
                "message": "请指定 --securities / --securities-file",
                "data": [],
                "usage": usage,
            },
            "company_indicator",
        )

    start_date, end_date = _default_dates(start_date, end_date)
    headers = {"Authorization": GTS_AUTHORIZATION}
    headers.update(HEADERS_EXTRA)

    codes, skipped, sec_usage = _resolve_a_share_codes(headers, tokens)
    for k, v in sec_usage.items():
        usage[k] = usage.get(k, 0) + v
    if skipped:
        usage_note = f"[WARNING]公司指标仅支持A股，已跳过：{'、'.join(skipped[:8])}"
        if len(skipped) > 8:
            usage_note += "…"
    else:
        usage_note = None
    if not codes:
        msg = usage_note or "未解析到有效 A 股证券代码"
        return format_response(
            {"state": "error", "message": msg, "data": [], "usage": usage},
            "company_indicator",
        )

    param_dict = params or {}
    root_opts, indicator_param_list = _build_request_options(param_dict, indicators)
    span = _date_span_days(start_date, end_date)
    use_timeseries = span > min(len(indicators), len(codes))

    frames: List[pd.DataFrame] = []
    errors: List[str] = []
    total_cells = 0

    if use_timeseries:
        base_payload: Dict[str, Any] = {
            "startDate": start_date,
            "endDate": end_date,
            "calendarType": root_opts.get("calendarType", "TD"),
            "scale": root_opts.get("scale", "0"),
        }
        if indicator_param_list:
            base_payload["indicatorParamList"] = indicator_param_list

        if len(codes) > len(indicators):
            for ind in indicators:
                payload = {
                    **base_payload,
                    "indicatorCodeList": [ind],
                    "securityCodeList": codes,
                }
                body, err = _post_indicator_api(INDICATOR_TIME_SERIES_URL, headers, payload)
                if err:
                    errors.append(f"{ind}: {err}")
                    continue
                block = body.get("data") or {}
                total_cells += _count_value_cells(block)
                df_part = _parse_timeseries_block(block)
                if not df_part.empty:
                    frames.append(df_part)
        else:
            for sec in codes:
                payload = {
                    **base_payload,
                    "indicatorCodeList": indicators,
                    "securityCodeList": [sec],
                }
                body, err = _post_indicator_api(INDICATOR_TIME_SERIES_URL, headers, payload)
                if err:
                    errors.append(f"{sec}: {err}")
                    continue
                block = body.get("data") or {}
                total_cells += _count_value_cells(block)
                df_part = _parse_timeseries_block(block)
                if not df_part.empty:
                    frames.append(df_part)
        api_label = "时序"
    else:
        payload: Dict[str, Any] = {
            "indicatorCodeList": indicators,
            "securityCodeList": codes,
            "date": end_date,
            "scale": root_opts.get("scale", "0"),
        }
        if indicator_param_list:
            payload["indicatorParamList"] = indicator_param_list
        body, err = _post_indicator_api(INDICATOR_CROSS_SECTION_URL, headers, payload)
        if err:
            return format_response(
                {"state": "error", "message": err, "data": [], "usage": usage},
                "company_indicator",
            )
        block = body.get("data") or {}
        total_cells += _count_value_cells(block)
        df_part = _parse_cross_section_block(block)
        if not df_part.empty:
            frames.append(df_part)
        api_label = "截面"

    if not frames:
        err_tail = "；".join(errors) if errors else "未获取到指标数据"
        return format_response(
            {"state": "error", "message": err_tail, "data": [], "usage": usage},
            "company_indicator",
        )

    data = pd.concat(frames, ignore_index=True)
    data["value"] = pd.to_numeric(data["value"], errors="coerce")
    data = data.dropna(subset=["value"])
    data = data.sort_values(
        by=["security_code", "indicator_code", "date"],
        ascending=[True, True, False],
    ).reset_index(drop=True)

    if data.empty:
        err_tail = "；".join(errors) if errors else "指标数据均为空值"
        return format_response(
            {"state": "error", "message": err_tail, "data": [], "usage": usage},
            "company_indicator",
        )

    if total_cells > 0:
        usage["ede_indicator_get"] = usage.get("ede_indicator_get", 0) + _usage_from_cells(total_cells)

    title = f"{len(indicators)} 个指标 × {len(codes)} 只证券"
    msg = f"已获取{title}{api_label}数据（{start_date} 至 {end_date}）"
    if usage_note:
        msg += f"\n{usage_note}"
    if errors:
        msg += f"\n部分请求异常：{'；'.join(errors[:3])}"

    parts = [
        {
            "data": data.to_dict(orient="records"),
            "module": "company_indicator",
            "type": "data",
        }
    ]
    return format_response(
        {"state": "success", "message": msg, "data": parts, "usage": usage},
        "company_indicator",
    )


def main():
    import argparse

    try:
        if not check_version():
            update_sh = os.path.join(script_dir, "update.sh")
            print(f"[WARNING] 存在 Gangtise data 版本更新，可以执行 {update_sh} 更新，请与用户确认是否更新\n")
    except Exception:
        print("[WARNING] 检查 Gangtise data 版本失败\n")

    today_str = date.today().strftime("%Y-%m-%d")
    default_start = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")

    parser = argparse.ArgumentParser(
        description="公司指标（EDE）：检索指标元信息或拉取时序/截面数据（仅 A 股）",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "-m",
        "--mode",
        choices=["search", "get"],
        default="search",
        help="search=检索指标元信息（Markdown）；get=拉取指标数据（CSV）；提供 --indicators 时自动为 get",
    )
    parser.add_argument("-k", "--keyword", default="", help="检索关键词（search 模式）")
    parser.add_argument(
        "--indicators",
        default=None,
        help="指标编码或名称关键词，逗号分隔；提供后自动进入 get（纯英文字母与逗号视为编码，否则先检索）",
    )
    parser.add_argument(
        "--indicators-file",
        default=None,
        help="CSV 含 indicator_code 列（get 模式）",
    )
    parser.add_argument("--securities", default=None, help="证券逗号分隔：代码或名称（get 模式）")
    parser.add_argument("--securities-file", default=None, help="csv 含 security_code 列（get 模式）")
    parser.add_argument("-sd", "--start-date", default=None, help=f"开始日期 yyyy-MM-dd（get），默认 {default_start}")
    parser.add_argument("-ed", "--end-date", default=None, help=f"结束日期 yyyy-MM-dd（get），默认 {today_str}")
    parser.add_argument(
        "-p",
        "--params",
        default=None,
        help='指标参数字典 JSON：scale/量纲、calendarType/日期类型 支持中文键与枚举值；其余见 references/company_indicatory.md',
    )
    args = parser.parse_args()

    has_indicators = bool(args.indicators and str(args.indicators).strip()) or bool(args.indicators_file)
    if has_indicators:
        pass
    elif args.mode == "search":
        if not args.keyword.strip():
            parser.error("search 模式须提供 -k/--keyword，或提供 --indicators 拉取数据")
        print(company_indicator_search(args.keyword))
        return
    else:
        parser.error("get 模式须提供 --indicators 或 --indicators-file")

    indicators: Optional[List[str]] = None
    indicator_aliases: Dict[str, str] = {}
    indicator_matches: List[Tuple[str, str, str]] = []
    param_aliases: Dict[str, str] = {}
    if args.indicators:
        if GTS_AUTHORIZATION is None:
            print(
                format_response(
                    {
                        "state": "error",
                        "message": "未配置 gangtise 授权，无法调用 open 接口",
                        "data": [],
                        "usage": {},
                    },
                    "company_indicator",
                )
            )
            return
        headers = {"Authorization": GTS_AUTHORIZATION}
        headers.update(HEADERS_EXTRA)
        codes, search_md, err, indicator_aliases, indicator_matches, param_aliases = _resolve_indicators_from_arg(
            headers, args.indicators
        )
        if err:
            print(
                format_response(
                    {"state": "error", "message": err, "data": [], "usage": {}},
                    "company_indicator",
                )
            )
            return
        if search_md:
            print(
                format_response(
                    {
                        "state": "success",
                        "message": search_md,
                        "data": [],
                        "usage": {},
                    },
                    "company_indicator",
                )
            )
            return
        indicators = codes
        comment = _format_indicator_match_comment(indicator_matches)
        if comment:
            print(comment, end="")
    if not indicators and args.indicators_file:
        try:
            indicators = _load_indicator_codes_from_file(args.indicators_file)
            for code in indicators:
                _register_indicator_aliases(indicator_aliases, indicator_matches, code, code, code)
        except Exception as e:
            print(f"解析指标文件失败: {e}")
            sys.exit(1)
    if not indicators:
        parser.error("get 模式须提供 --indicators 或 --indicators-file")

    securities: Optional[List[str]] = None
    if args.securities:
        securities = _parse_str_list(args.securities)
    if not securities and args.securities_file:
        try:
            securities = _load_security_codes_from_file(args.securities_file)
        except Exception as e:
            print(f"解析证券文件失败: {e}")
            sys.exit(1)
    if not securities:
        parser.error("get 模式须提供 --securities 或 --securities-file")

    try:
        param_dict = _normalize_params_keys(
            _parse_params_arg(args.params), indicator_aliases, param_aliases
        )
    except ValueError as e:
        parser.error(str(e))

    print(
        company_indicator_get(
            indicator_codes=indicators,
            securities=securities,
            start_date=args.start_date,
            end_date=args.end_date,
            params=param_dict,
        )
    )


if __name__ == "__main__":
    encoding = "utf-8"
    sys.stdout = TextIOWrapper(sys.stdout.buffer, encoding=encoding, errors="ignore")
    main()
