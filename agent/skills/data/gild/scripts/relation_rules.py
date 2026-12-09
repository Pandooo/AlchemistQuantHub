import hashlib
import re


IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
QUOTES = r"[\s\"'“”‘’]*"
# Matches "(Table)表中的...中文(Field)字段关联" (no 与/和 between table and 中的; supports quotes & "(Code 中文)" style)
PAREN_TARGET = re.compile(
    r"\(\s*(" + IDENT + r")\s*\)" + QUOTES + r"(?:[^\s()，,。；;与和]{0,14}表)?(?:中的|的|中)" + QUOTES +
    r"(?:[^();。；]{0,60}(?:\([^()]{0,30}\)[^();。；]{0,30})?)?\(\s*(" + IDENT + r")(?:\s+[\u3400-\u9fff]{1,12})?\s*\)" + QUOTES + r"(?:字段)?\s*(?:相关联|关联)"
)
# Matches "(Table)表中的Field字段关联" or "(Table)中文表中的Field字段关联"
BARE_TARGET = re.compile(
    r"\(\s*(" + IDENT + r")\s*\)" + QUOTES + r"(?:[^\s()，,。；;与和]{0,14}表)?(?:中的|的|中)" + QUOTES + r"(" + IDENT + r")" + QUOTES + r"(?:字段)?\s*(?:相关联|关联)"
)
# Matches bare table name without parens: "关联LC_InstiArchive表中的CompanyCode字段" or "与EP_CompanyMain表CompanyCode关联"
UNPAREN_TARGET = re.compile(
    r"(?:与|和|关联)\s*(" + IDENT + r")\s*表(?:中的|的|中)?" + QUOTES + r"(" + IDENT + r")" + QUOTES + r"(?:字段)?\s*(?:相关联|关联)?"
)
# Matches "用(Field)关联(Table)的(TargetField)"
USE_TARGET = re.compile(
    r"用\s*\(?\s*" + IDENT + r"\s*\)?\s*关联\s*\(\s*(" + IDENT + r")\s*\)\s*(?:表)?(?:中的|的|中)\s*\(\s*(" + IDENT + r")\s*\)"
)
# Matches Chinese "系统常量表" -> CT_SystemConst
SYSCONST_TARGET = re.compile(
    r"(?:与|和)[\s\"'“”‘’\(]*系统常量表[\s\"'“”‘’\)]*(?:表)?(?:中的|的|中)?" + QUOTES + r"(?:[^();。；]{0,20}?\(\s*(" + IDENT + r")\s*\)|(" + IDENT + r"))" + QUOTES + r"(?:字段)?\s*(?:相关联|关联)"
)
DOT_TARGET = re.compile(r"\b(" + IDENT + r")\.(" + IDENT + r")\b")

# Detects genuine table/field join phrasing so non-join prose ("关联类型", "关联方") is not misflagged
JOIN_PROSE = re.compile(r"(?:与|和|通过|使用|利用|按|将)[^。；;\n]{0,60}(?:相关联|关联)|(?:相关联|关联)[^。；;\n]{0,30}(?:表|字段|\([A-Za-z_])")


def normalized(text):
    return text.translate(str.maketrans({"（": "(", "）": ")", "＝": "=", "，": ",", "：": ":"}))


def field_type(field):
    text = field.get("type", "").lower()
    if any(x in text for x in ("char", "text", "clob")):
        return "text"
    if any(x in text for x in ("int", "number", "decimal", "numeric", "float")):
        return "number"
    return text


def compatible_conditions(edges):
    allowed = {}
    for edge in edges:
        for condition in edge.get("conditions", []):
            operator = condition.get("operator")
            if operator not in ("=", "IN"):
                continue
            key = (condition["table"].lower(), condition["field"].lower())
            values = {condition["value"]} if operator == "=" else set(condition["values"])
            allowed[key] = allowed[key] & values if key in allowed else values
            if not allowed[key]:
                return False
    return True


def _clause_names_other_field(before_text, field_name, table_fields):
    """Return True if the text before the target explicitly names a DIFFERENT field of the same table as join subject."""
    target_lower = field_name.lower()
    paren_ids = [m.lower() for m in re.findall(r"\(\s*(" + IDENT + r")\s*\)", before_text)]
    explicit_ids = [m.lower() for m in re.findall(r"(?:本表|通过|由|将|用)\s*(?:[\u3400-\u9fff]{0,12}\s*)?\(?\s*(" + IDENT + r")\s*\)?", before_text)]
    mentioned_own = [ident for ident in (paren_ids + explicit_ids) if ident in table_fields]
    if not mentioned_own:
        return False
    return mentioned_own[-1] != target_lower


def build_relations(cards, issues, help_doc):
    entries = {}
    field_maps = {name: {f["name"].lower(): f for f in vs[0]["fields"]} for name, vs in cards.items()}
    help_rows = help_doc.get("sections", [])
    has_sysconst = "ct_systemconst" in cards and "系统常量表" in cards["ct_systemconst"][0].get("label", "")

    def evidence(ref, quote):
        return {"file": ref["file"], "sheet": ref["sheet"], "row": ref["row_start"], "quote": quote}

    def help_evidence(fragment):
        row = next(r for r in help_rows if fragment in r["text"])
        return {"file": "juyuan-help.json", "sheet": "公共表和字段约定", "row": row["row"], "quote": row["text"]}

    def add(left_table, left_field, right_table, right_field, status, conditions, ev, caveats, terminal=False, inferred=False, path_eligible=True):
        left_table, right_table = left_table.lower(), right_table.lower()
        if left_table == right_table:
            return
        if right_table not in field_maps or right_field.lower() not in field_maps[right_table]:
            issues.append({"kind": "missing_relation_target", "table": left_table, "field": left_field, "target_table": right_table, "target_field": right_field, "source": ev[0]})
            return
        lf = field_maps[left_table][left_field.lower()]
        rf = field_maps[right_table][right_field.lower()]
        if field_type(lf) != field_type(rf):
            status = "candidate"
            caveats = caveats + ["源/目标字段类型族不同；先核对值域和安全类型转换，不自动强转。"]
        key = (left_table, lf["name"], right_table, rf["name"], repr(conditions))
        rid = "rel-" + hashlib.sha256(repr(key).encode()).hexdigest()[:18]
        unique = cards[right_table][0]["metadata"].get("业务唯一性", {}).get("text", "")
        keys = [k.strip().lower() for k in re.sub(r"[（(][^）)]*[）)]", "", unique).split(",") if k.strip()]
        constrained_fields = {c["field"].lower() for c in conditions if c.get("table", "").lower() == right_table and c.get("operator") == "="}
        unique_covered = bool(keys) and set(keys) <= (constrained_fields | {rf["name"].lower()})
        cardinality = "目标键及等值条件覆盖字典业务唯一性，应唯一但实库未验证" if unique_covered else "目标键及条件未覆盖字典业务唯一性，可能一对多"
        if right_table in ("secumain", "hk_secumain", "nq_secumain") and rf["name"].lower() == "companycode":
            caveats = caveats + ["公司代码对应发行人，证券主表可含同公司多证券；限定市场/证券类别并检查扩行。"]
        item = {
            "id": rid, "status": status, "database_verified": False,
            "left": {"table": left_table, "fields": [lf["name"]]},
            "right": {"table": right_table, "fields": [rf["name"]]},
            "conditions": conditions, "cardinality": cardinality,
            "caveats": caveats, "evidence": ev,
            "path_eligible": path_eligible and not terminal,
            "terminal_only": terminal, "inferred_schema": inferred,
        }
        if rid not in entries:
            entries[rid] = item

    for table, variants in sorted(cards.items()):
        card = variants[0]
        if card.get("derived"):
            continue
        table_fields = field_maps[table]
        for field in card["fields"]:
            text = field.get("comment", "")
            if "关联" not in text:
                continue
            added_before = len(entries)
            skipped_id_join = False
            skipped_self_join = False
            skipped_missing_target = False
            for original in re.split(r"[；;。\n]", text):
                clause = normalized(original)
                if "关联" not in clause:
                    continue
                relation_clause = clause.split("得到", 1)[0]
                if "关联" not in relation_clause:
                    continue
                candidates = []
                seen_spans = set()

                def collect(match, t_table, t_field, is_dot=False, is_chinese_const=False):
                    # Never mistake the current table's own field name for a target table name
                    if t_table.lower() in table_fields and t_table.lower() not in cards:
                        return
                    span = (t_table.lower(), t_field.lower())
                    if span in seen_spans:
                        return
                    seen_spans.add(span)
                    candidates.append((match.start(), t_table, t_field, is_dot, is_chinese_const))

                for pat in (PAREN_TARGET, BARE_TARGET, USE_TARGET, UNPAREN_TARGET):
                    for m in pat.finditer(relation_clause):
                        t_table, t_field = m.groups()
                        collect(m, t_table, t_field)
                if has_sysconst:
                    for m in SYSCONST_TARGET.finditer(relation_clause):
                        t_field = m.group(1) or m.group(2)
                        collect(m, "CT_SystemConst", t_field, is_chinese_const=True)
                for m in DOT_TARGET.finditer(relation_clause):
                    t_table, t_field = m.groups()
                    collect(m, t_table, t_field, is_dot=True)

                non_dot_count = sum(1 for c in candidates if not c[3])
                for start_pos, target_table, target_field, is_dot, is_chinese_const in candidates:
                    if target_table.lower() == table:
                        skipped_self_join = True
                        continue
                    if target_table.lower() not in cards:
                        if not is_dot:
                            issues.append({"kind": "missing_relation_target", "table": table, "field": field["name"], "target_table": target_table, "source": field["source"]})
                            skipped_missing_target = True
                        continue
                    before = relation_clause[:start_pos]
                    if _clause_names_other_field(before, field["name"], table_fields):
                        continue
                    if field["name"].lower() == "id" or target_field.lower() == "id":
                        skipped_id_join = True
                        continue
                    conditional = bool(re.search(r"当|如果|(?:\)|\d)时|或者|也可|分别|限定|且|同时|\bOR\b|\bNOT\s+IN\b|(?:及|和|、).*关联", relation_clause, re.I))
                    equal_fields = re.findall(r"\b(" + IDENT + r")\s*=", relation_clause)
                    if any(f.lower() not in ("lb", "dm") for f in equal_fields):
                        conditional = True
                    if len(re.findall(r"(?<![A-Za-z0-9_])LB\s*=", relation_clause, re.I)) > 1:
                        conditional = True
                    lead_paren = re.search(r"^[^:(]{0,20}\(\s*(" + IDENT + r")\s*\)", relation_clause.strip())
                    label_mismatch = bool(lead_paren and lead_paren.group(1).lower() != field["name"].lower() and lead_paren.group(1).lower() not in table_fields)
                    status = "candidate" if conditional or is_dot or non_dot_count > 1 or label_mismatch else "documented"
                    conditions = []
                    terminal = "systemconst" in target_table.lower()
                    caveats = ["关系仅由字典字段备注支持；时间、复合粒度和实际重复率须另核对。"]
                    if is_chinese_const:
                        caveats.append("原文写“系统常量表”，按当前字典映射至 CT_SystemConst。")
                    if label_mismatch:
                        caveats.append("原文备注括号内字段名与表头列名不一致，列为候选待核对。")
                    if terminal:
                        complex_constants = len(re.findall(r"(?<![A-Za-z0-9_])LB\s*=", relation_clause, re.I)) > 1 or bool(re.search(r"\bOR\b|\bNOT\s+IN\b", relation_clause, re.I))
                        if complex_constants:
                            status = "candidate"
                            conditions.append({"required": "多分支常量条件必须按原文整体核对，不可采用简化后的单个LB/DM条件", "expression_source": original})
                        lb = None if complex_constants else re.search(r"(?<![A-Za-z0-9_])LB\s*=\s*(\d+)\b", relation_clause, re.I)
                        if not lb or target_field.lower() != "dm":
                            status = "candidate"
                            caveats.append("常量表类别条件缺失或不可可靠拆分，禁止生成仅按DM关联的SQL。")
                            if not complex_constants:
                                conditions.append({"required": "目标常量表LB分类编码待核对"})
                        else:
                            conditions.append({"table": target_table.lower(), "field": "LB", "operator": "=", "value": int(lb.group(1))})
                        dm = None if complex_constants else re.search(r"(?<![A-Za-z0-9_])DM\s+IN\s*\(([\d,\s]+)\)", relation_clause, re.I)
                        if dm:
                            conditions.append({"table": target_table.lower(), "field": "DM", "operator": "IN", "values": [int(x) for x in dm.group(1).split(",") if x.strip()]})
                        caveats.append("常量表仅解码终点，不作为跨业务表的中间桥梁。")
                    if conditional:
                        conditions.append({"required": "逐字核对该备注中的条件、有效期及多字段限制", "source": field["source"]})
                    quote = original.split("得到", 1)[0] if "得到" in original else original
                    if not quote.strip():
                        quote = original
                    add(table, field["name"], target_table, target_field, status, conditions, [evidence(field["source"], quote)], caveats, terminal=terminal, path_eligible=not conditional)
            if len(entries) == added_before and not skipped_id_join and not skipped_self_join and not skipped_missing_target:
                if JOIN_PROSE.search(normalized(text)):
                    issues.append({"kind": "unresolved_relation_reference", "table": table, "field": field["name"], "source": field["source"], "preview": text[:180], "status": "未可靠提取连接键；按source核对原文，不补猜关联"})

        slave_name = table + "_se"
        if slave_name not in cards or "id" not in field_maps[table]:
            continue
        for slot in card.get("slave_fields", []):
            type_code = slot.get("type_code")
            if type_code is None:
                continue
            ref = slot["source"]
            ev = [evidence(ref, slot["name"]), help_evidence("字典备注中注明“从表”的字段实际不存在于主表")]
            caveats = ["_SE名称及三列结构依据官方通用约定推导；该从表未独立导出，需核对实库。", "一条主表记录可对应多个Code，连接后不保证主表粒度不变。"]
            add(table, "ID", slave_name, "ID", "documented", [{"table": slave_name, "field": "TypeCode", "operator": "=", "value": type_code}], ev, caveats, inferred=True)

    examples = [
        ("lc_ipodeclaration", "SponsorCode", "lc_instiarchive", "CompanyCode", 1, None, "| 1 | SponsorCode"),
        ("mf_toptenholder", "HolderNature", "ct_systemconst", "DM", 1, 1026, "|  1 | HolderNature"),
    ]
    for table, virtual_field, target, target_field, type_code, lb, fragment in examples:
        slave = table + "_se"
        if table not in cards or slave not in cards or target not in cards:
            continue
        slot = next((f for f in cards[table][0].get("slave_fields", []) if f["name"] == virtual_field and f.get("type_code") == type_code), None)
        if not slot:
            continue
        conditions = [{"table": slave, "field": "TypeCode", "operator": "=", "value": type_code}]
        if lb is not None:
            conditions.append({"table": target, "field": "LB", "operator": "=", "value": lb})
        add(slave, "Code", target, target_field, "candidate", conditions, [evidence(slot["source"], virtual_field), help_evidence(fragment)], ["仅由官方帮助页示例支持；当前导出类别缺失，示例可能与当前表版本不同，需核对后使用。"], terminal=lb is not None, inferred=True)
    return sorted(entries.values(), key=lambda e: e["id"])
