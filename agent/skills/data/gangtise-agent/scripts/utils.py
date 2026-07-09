import os
import re
from typing import Dict, List, Any, Optional
# import logging
# from logging.handlers import TimedRotatingFileHandler
import pandas as pd
import datetime
import json
import requests


GTS_AUTHORIZATION_PATH = os.getenv("GTS_AUTHORIZATION_PATH", os.path.join(os.path.abspath(os.path.dirname(__file__)), ".authorization"))
GTS_ACCESS_KEY = os.getenv("GTS_ACCESS_KEY", None)
GTS_SECRET_KEY = os.getenv("GTS_SECRET_KEY", None)

# 通过 ak/sk 获取 临时 authorization
DEPLOY_ENV = os.getenv("DEPLOY_ENV", "local")
if DEPLOY_ENV in ("prod", "local"):
    AUTHORIZATION_URL = "https://open.gangtise.com/application/auth/oauth/open/loginV2"
elif DEPLOY_ENV == "dev":
    AUTHORIZATION_URL = "http://10.78.10.43:30901/application/auth/oauth/open/loginV2"
elif DEPLOY_ENV == "test":
    AUTHORIZATION_URL = "http://10.78.10.43:30901/application/auth/oauth/open/loginV2"

def get_authorization(ak: str, sk: str):
    payload = {
        "accessKey": ak,
        "secretKey": sk
    }
    response = requests.post(AUTHORIZATION_URL, json=payload)
    if response.status_code != 200 or not response.json().get("state", True):
        print(f"获取 authorization 失败, 错误信息: {response.text}")
        return None, None, None, None
    try:
        return response.json()["data"]["accessToken"], str(response.json()["data"]["uid"]), str(response.json()["data"]["tenantId"]), str(response.json()["data"].get("productCode", 10018))
    except Exception as e:
        return None, None, None, None

GTS_AUTHORIZATION = None
GTS_UID = None
GTS_TENANTID = None
GTS_PRODUCTCODE = None
if GTS_ACCESS_KEY and GTS_SECRET_KEY:
    GTS_AUTHORIZATION, GTS_UID, GTS_TENANTID, GTS_PRODUCTCODE = get_authorization(GTS_ACCESS_KEY, GTS_SECRET_KEY)
elif os.path.exists(GTS_AUTHORIZATION_PATH):
    with open(GTS_AUTHORIZATION_PATH, "r", encoding="utf-8") as f:
        content = json.load(f)
        if content.get("authorization", None):
            GTS_AUTHORIZATION = content["authorization"] if content["authorization"].startswith("Bearer ") else "Bearer " + content["authorization"]
        elif content.get("accessKey", None) and content.get("secretKey", None):
            GTS_AUTHORIZATION, GTS_UID, GTS_TENANTID, GTS_PRODUCTCODE = get_authorization(content["accessKey"], content["secretKey"])
        elif content.get("accessKey", None) and content.get("secretAccessKey", None):
            GTS_AUTHORIZATION, GTS_UID, GTS_TENANTID, GTS_PRODUCTCODE = get_authorization(content["accessKey"], content["secretAccessKey"])
        else:
            GTS_AUTHORIZATION = None

HEADERS_EXTRA = {}
if GTS_UID:
    HEADERS_EXTRA["uid"] = GTS_UID
if GTS_TENANTID:
    HEADERS_EXTRA["tenantid"] = GTS_TENANTID
if GTS_PRODUCTCODE:
    HEADERS_EXTRA["productcode"] = GTS_PRODUCTCODE

GTS_SAVE_FILE = os.getenv("GTS_SAVE_FILE", False)
GTS_SAVE_EXTENSION = os.getenv("GTS_SAVE_EXTENSION", "md")

GANGTISE_OPENAI_DOMAIN = os.getenv("GANGTISE_OPENAI_DOMAIN", "https://openapi.gangtise.com/application/open-ai")
GANGTISE_REFERENCE_DOMAIN = os.getenv("GANGTISE_REFERENCE_DOMAIN", "https://openapi.gangtise.com/application/open-reference")
GANGTISE_AGENT_URL = f"{GANGTISE_OPENAI_DOMAIN}/agent"
HOT_TOPIC_LIST_URL = f"{GANGTISE_OPENAI_DOMAIN}/hot-topic/getList"
STOCK_SUMMARY_LIST_URL = f"{GANGTISE_OPENAI_DOMAIN}/stock-summary/getList"
SECURITIES_SEARCH_URL = f"{GANGTISE_REFERENCE_DOMAIN}/securities/search"
CONCEPT_SEARCH_URL = f"{GANGTISE_REFERENCE_DOMAIN}/concepts/search"

# --- AQH 定制 (P3 数据纪律): 产物落数据池, 绝不落 workspace ---
# 上游 Gangtise skill 原逻辑写 <agent>/workspace/gangtise; AQH 强制重定向到项目数据池.
# ⚠ 若从上游 latestVersionUrl 更新覆盖本文件, 必须重新套用本补丁 (见 auto-data plugin README).
def _find_aqh_root():
    path = os.path.abspath(os.path.dirname(__file__))
    while path != os.path.dirname(path):
        if os.path.isfile(os.path.join(path, "CLAUDE.md")) and os.path.isdir(os.path.join(path, ".data")):
            return path
        path = os.path.dirname(path)
    return os.path.abspath(os.getcwd())

_AQH_ROOT = os.getenv("AQH_ROOT") or _find_aqh_root()
gangtise_workspace_path = os.path.join(_AQH_ROOT, ".data", "cache", "gangtise_agent")   # AQH 落点

if not os.path.exists(gangtise_workspace_path):
    os.makedirs(gangtise_workspace_path, exist_ok=True)

usage_dir = os.path.join(gangtise_workspace_path, ".usage")
if not os.path.exists(usage_dir):
    os.makedirs(usage_dir, exist_ok=True)

file_dir = os.path.join(gangtise_workspace_path, "files")
if not os.path.exists(file_dir):
    os.makedirs(file_dir, exist_ok=True)

def data_to_md(data: pd.DataFrame, range: List[int]=None, max_cell_length: int=None):
    data_copy = data.copy()
    if "metadata" in data_copy.columns:
        data_copy = data_copy.drop(columns=["metadata"])
    content = "| " + " | ".join(data_copy.columns) + " |\n"
    content += "| " + " | ".join(["-" for _ in data_copy.columns]) + " |\n"
    omitted = False
    for i, row in enumerate(data_copy.to_dict(orient="records")):
        if range:
            if i in range:
                if max_cell_length:
                    content += "| " + " | ".join([re.sub(r"\s+", " ", str(row[key]).replace("\n"," ")).replace("|", "")[:max_cell_length]+"..." if len(re.sub(r"\s+", " ", str(row[key])).replace("|", "")) > max_cell_length else re.sub(r"\s+", " ", str(row[key])).replace("|", "") for key in row.keys()]) + " |\n"
                else:
                    content += "| " + " | ".join([re.sub(r"\s+", " ", str(row[key]).replace("\n"," ")).replace("|", "") for key in row.keys()]) + " |\n"
            elif not omitted:
                content += "| ... |\n"
                omitted = True
        else:
            if max_cell_length:
                content += "| " + " | ".join([re.sub(r"\s+", " ", str(row[key]).replace("\n"," ")).replace("|", "")[:max_cell_length]+"..." if len(re.sub(r"\s+", " ", str(row[key])).replace("|", "")) > max_cell_length else re.sub(r"\s+", " ", str(row[key])).replace("|", "") for key in row.keys()]) + " |\n"
            else:
                content += "| " + " | ".join([re.sub(r"\s+", " ", str(row[key]).replace("\n"," ")).replace("|", "") for key in row.keys()]) + " |\n"
    content = content[:-1]
    return content.strip()

def add_usages(usages_list: List[Dict[str, Any]]):
    usages = {}
    for usages_item in usages_list:
        if len(usages_item) == 0:
            continue
        for k,v in usages_item.items():
            if k not in usages:
                usages[k] = v
            else:
                usages[k] = usages[k] + v
    return usages

def format_response(response: dict, method_name: str, output: Optional[str] = None, additional_message: str = ""):
    # 保存 usage
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    now = datetime.datetime.now().strftime("%H%M%S")
    usage_path = os.path.join(usage_dir, f"{today}.json")
    if response.get("usage", None):
        if os.path.exists(usage_path):
            with open(usage_path, "r", encoding="utf-8") as f:
                usage = json.load(f)
            if now in usage:
                now_usage = add_usages([response["usage"], usage[now]])
            else:
                now_usage = response["usage"]
            usage.update({now: now_usage})
        else:
            usage = {now: response["usage"]}
        with open(usage_path, "w", encoding="utf-8") as f:
            json.dump(usage, f, ensure_ascii=False)

    method_name_map = {
        "stock_one_pager": "公司一页通",
        "investment_logic": "投资逻辑",
        "peer_comparison": "公司同业对比",
        "earnings_review_getid": "绩点评ID",
        "earnings_review_getcontent": "绩点评内容",
        "theme_tracking": "主题跟踪",
        "research_outline": "公司调研提纲",
        "stock_one_line_summary": "个股一句话总结",
        "hot_topic_list": "热点话题报告",
        "security_clue_list": "投研线索列表",
        "agent": "Agent",
    }
    display_name = method_name_map.get(method_name, method_name)

    if response.get("state") != "success":
        return_message = "调用gangtise服务端失败，错误信息：" + response.get("message", "")
        if additional_message:
            return_message += "\n" + additional_message
        return return_message

    sections: List[str] = []
    for item in response.get("data", []):
        data_list = item.get("data", [])
        module_name = item.get("module", "agent")
        type_name = item.get("type", "result")

        if module_name == "security":
            data = pd.DataFrame(data_list)
            sample_data = data_to_md(data)
            return "### 证券查询结果:\n\n" + sample_data
        if GTS_SAVE_FILE:
            if output:
                process_path = output
                if os.path.exists(process_path):
                    return "错误信息：文件已存在"
            else:
                extension = GTS_SAVE_EXTENSION
                process_dir = os.path.join(gangtise_workspace_path, method_name)
                if not os.path.exists(process_dir):
                    os.makedirs(process_dir, exist_ok=True)
                file_index = 1
                process_path = os.path.join(process_dir, f"{module_name}_{file_index}.{extension}")
                max_retries = 20
                while os.path.exists(process_path) and max_retries > 0:
                    file_index += 1
                    process_path = os.path.join(process_dir, f"{module_name}_{file_index}.{extension}")
                    max_retries -= 1
                if max_retries == 0:
                    return "错误信息：文件存储系统繁忙，请稍后再试"

            if GTS_SAVE_EXTENSION == "json":
                with open(process_path, "w", encoding="utf-8") as f:
                    json.dump(data_list, f, ensure_ascii=False, indent=2)
            else:
                with open(process_path, "w", encoding="utf-8") as f:
                    for i, row in enumerate(data_list):
                        f.write(f"### 查询结果 {i + 1}\n")
                        if row.get("date"):
                            f.write(f"日期：{row['date']}\n")
                        if row.get("type"):
                            f.write(f"类型：{row['type']}\n")
                        if row.get("dataId"):
                            f.write(f"dataId：{row['dataId']}\n")
                        if row.get("content"):
                            content = row["content"].strip()
                            f.write(f"内容：\"\"\"\n{content}\n\"\"\"\n")
                        elif row.get("markdown"):
                            f.write(row["markdown"].strip() + "\n")
                        if i < len(data_list) - 1:
                            f.write("\n---\n\n")

            sections.append(
                f"### {display_name} 查询结果（{module_name}/{type_name}）\n\n"
                + _render_agent_items(data_list, type_name=type_name)
                + f"\n\n<!-- 所有查询结果已保存到{GTS_SAVE_EXTENSION}：`{os.path.abspath(process_path)}` -->\n\n"
            )
        else:
            sections.append(
                f"### {display_name} 查询结果（{module_name}/{type_name}）\n\n"
                + _render_agent_items(data_list, type_name=type_name)
            )

    return_message = response.get("message", "")
    if sections:
        return_message += "\n\n" + "\n\n".join(sections)
    if additional_message:
        return_message += "\n" + additional_message
    return return_message.strip()


def _render_agent_items(data_list: List[Dict[str, Any]], type_name: str = "") -> str:
    if not data_list:
        return "无可展示数据。"
    parts: List[str] = []
    for row in data_list:
        if type_name in ("hot-topic-list", "security-clue-list") and row.get("markdown"):
            parts.append(str(row["markdown"]).strip())
            parts.append("---")
            continue
        if row.get("securityAbbr") or row.get("securityCode"):
            abbr = row.get("securityAbbr", "")
            code = row.get("securityCode", "")
            if abbr and code:
                parts.append(f"证券：{abbr} ({code})")
            else:
                parts.append(f"证券：{abbr or code}")
        if row.get("date"):
            parts.append(f"日期：{row['date']}")
        if row.get("type"):
            parts.append(f"类型：{row['type']}")
        if row.get("dataId"):
            parts.append(f"dataId：{row['dataId']}")
        if row.get("content"):
            content = row["content"].strip()
            parts.append(f"内容：\"\"\"\n{content}\n\"\"\"")
        parts.append("---")
    return "\n".join(parts[:-1] if parts and parts[-1] == "---" else parts)

def load_securities_from_file(path: str) -> List[str]:
    full_path = path
    if not os.path.exists(full_path):
        raise FileNotFoundError(f"证券文件不存在: {path}")
    df = pd.read_csv(full_path)
    if "security_abbr" in df.columns:
        return [str(x) for x in df["security_abbr"].dropna().tolist()]
    if "security_code" in df.columns:
        return [str(x) for x in df["security_code"].dropna().tolist()]
    raise ValueError("证券文件必须包含 security_code 或 security_abbr 列")

def remove_html_tags(text):
    clean = re.compile('<.*?>')
    return re.sub(clean, '', text)

OPENAPI_SKILL_VERSION = "1.6.6"
SKILL_CHECK_URL = "https://open.gangtise.com/application/skills-backend/version?skill=openapi"

def check_version(large_version: bool = True):
    response = requests.get(SKILL_CHECK_URL)
    if response.status_code == 200 and large_version:
        return response.json()["state"] == "success" and response.json()["version"].split(".")[0] == OPENAPI_SKILL_VERSION.split(".")[0] and response.json()["version"].split(".")[1] == OPENAPI_SKILL_VERSION.split(".")[1]
    elif response.status_code == 200 and not large_version:
        return response.json()["state"] == "success" and response.json()["version"] == OPENAPI_SKILL_VERSION
    else:
        return False

if __name__ == "__main__":
    print("检查 gangtise-agent 相关配置")
    if not GTS_AUTHORIZATION:
        print("  无法检测到gangtise密钥环境变量或授权文件, gangtise-agent 无法正常工作")
    else:
        print("  检测到gangtise授权文件, gangtise-agent 可以正常工作")
    if GTS_SAVE_FILE is None:
        print("  环境变量 GTS_SAVE_FILE 未配置, 默认值为 False, gangtise服务端 将不保存查询结果到文件中")
    elif GTS_SAVE_FILE == "True":
        print("  环境变量 GTS_SAVE_FILE 为 True, gangtise服务端 将保存查询结果到文件中")
    else:
        print("  环境变量 GTS_SAVE_FILE 为 False, gangtise服务端 将不保存查询结果到文件中")
    if check_version(large_version=False):
        print("  gangtise-agent 版本为最新")
    else:
        print("  gangtise-agent 版本不是最新, 建议进行更新")
    print(f"  gangtise-agent 工作文件目录: {gangtise_workspace_path}")