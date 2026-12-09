import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from build_index import ROOT, parse_sheet
from dictionary import connect, describe, manifest, read_source, relations, search, search_fields, variants
from xlsx_reader import read_workbook


class DictionaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(Path(os.environ.get("JY_DICTIONARY_DB", str(ROOT / "assets/dictionary.sqlite"))))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_all_exported_fields_and_slaves_accounted_for(self):
        sheets = list(read_workbook(ROOT / "assets/sources/DataDictionary.xlsx"))
        field_count = slave_count = 0
        for sheet in sheets:
            card = parse_sheet("DataDictionary.xlsx", sheet)
            physical = []
            virtual = []
            mode = None
            for row in sheet["rows"]:
                cells = row["cells"]
                if cells.get("B") == "列名":
                    mode = "slave" if cells.get("D") == "类别" else "physical"
                elif mode and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cells.get("B", "")) and cells.get("D"):
                    (virtual if mode == "slave" else physical).append(cells["B"])
            self.assertEqual([f["name"] for f in card["fields"]], physical, sheet["name"])
            self.assertEqual([f["name"] for f in card.get("slave_fields", [])], virtual, sheet["name"])
            field_count += len(physical)
            slave_count += any(r["cells"].get("B") == "列名" and r["cells"].get("D") == "类别" for r in sheet["rows"])
        m = manifest(self.db)
        self.assertEqual(len(sheets), 1246)
        self.assertEqual(m["exported_table_count"], len(sheets))
        self.assertEqual(m["derived_table_count"], slave_count)
        self.assertEqual(m["physical_field_count"], field_count)

    def test_twenty_business_queries(self):
        cases = [
            ("证券主表", {"secumain"}),
            ("日行情 收盘价格", {"qt_dailyquote"}),
            ("公司概况", {"lc_stockarchives", "dz_stockarchives"}),
            ("公募基金净值", {"mf_netvalue"}),
            ("货币型基金净值", {"mf_mfnetvalue"}),
            ("公募基金投资组合明细总表", {"mf_portfoliodetailsall"}),
            ("公募基金经理基本资料", {"mf_personalinfo"}),
            ("公募基金经理任职", {"mf_fundmanagernew"}),
            ("指数成份股权重", {"lc_indexcomponentsweight"}),
            ("公司行业分类 中证", {"lc_csiindustry"}),
            ("公司报告期主要会计数据", {"lc_maindatanew", "dz_maindatanew"}),
            ("利润分配表 新会计准则", {"lc_incomestatementall", "dz_incomestatementall"}),
            ("业绩预告", {"lc_performanceforecast", "dz_performanceforecast"}),
            ("业绩快报", {"lc_fsperformedletters", "dz_fsperformedletters"}),
            ("公司分红", {"lc_dividend", "dz_dividend"}),
            ("系统常量表", {"ct_systemconst"}),
            ("港股行情指标", {"qt_hkdailyquoteindex"}),
            ("三板证券主表", {"nq_secumain"}),
            ("研究报告 盈利预测", {"c_rr_profitforecast"}),
            ("公司季度主要会计数据及财务指标", {"lc_mainquarterdata"}),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                found = search(self.db, query, 5, 0)["results"]
                self.assertTrue({r["table"] for r in found} & expected, [(r["table"], r["score"]) for r in found])

    def test_paraphrase_recall_and_ranking(self):
        cases = [
            ("沪深股票每日收盘价及成交金额", {"qt_dailyquote"}),
            ("公募基金每日单位净值", {"mf_netvalue"}),
            ("指数成分证券及权重", {"lc_indexcomponentsweight"}),
            ("基金经理历史任职记录", {"mf_fundmanagernew"}),
            ("上市公司分红方案", {"lc_dividend", "dz_dividend"}),
            ("上市公司季度财务指标", {"lc_mainquarterdata"}),
            ("沪深股票收盘价", {"qt_dailyquote"}),
            ("基金单位净值", {"mf_netvalue"}),
            ("指数成分股的权重", {"lc_indexcomponentsweight"}),
            ("公募基金经理历任任职", {"mf_fundmanagernew"}),
            ("公司分红预案", {"lc_dividend", "dz_dividend"}),
            ("货币型基金净值", {"mf_mfnetvalue"}),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                found = search(self.db, query, 5, 0)["results"]
                self.assertIn(found[0]["table"], expected, [(r["table"], r["score"]) for r in found])

    def test_routes_preserve_specialized_intent(self):
        cases = [
            ("港股日行情 收盘价", "qt_dailyquote"),
            ("港股指数成分证券权重", "lc_indexcomponentsweight"),
            ("公募基金复权净值", "mf_netvalue"),
            ("公募基金经理基本资料", "mf_fundmanagernew"),
            ("基金经理任职业绩", "mf_fundmanagernew"),
            ("上市公司分红进度", "lc_dividend"),
            ("上市公司分红进度", "dz_dividend"),
        ]
        for query, excluded in cases:
            with self.subTest(query=query, excluded=excluded):
                found = search(self.db, query, 5, 0)["results"]
                self.assertFalse(any(r["table"] == excluded and r["business_route"] for r in found))

    def test_search_page_fields_and_alias_boundaries(self):
        statements = []
        self.db.set_trace_callback(statements.append)
        try:
            result = search(self.db, "基金", 3, 3)
        finally:
            self.db.set_trace_callback(None)
        self.assertEqual(sum(sql.startswith("SELECT fields FROM docs WHERE id=") for sql in statements), len(result["results"]))
        self.assertLessEqual(sum("FROM docs WHERE id IN" in sql for sql in statements), 2)
        self.assertEqual(sum(sql.startswith("SELECT name,label,category") for sql in statements), 0)
        self.assertTrue(all("_doc_id" not in r and "fields" in r for r in result["results"]))
        self.assertNotIn("市盈率", search(self.db, "pearl", 1, 0)["aliases"])
        self.assertIn("市盈率", search(self.db, "PE", 1, 0)["aliases"])

    def test_market_scope_fields_match_inline_notes_and_relation_recall(self):
        cases = [
            ("A股复权因子", {"dz_adjustingfactor", "qt_adjustingfactor"}),
            ("资产负债表", {"dz_balancesheetall", "lc_balancesheetall"}),
            ("现金流量表", {"dz_cashflowstatementall", "lc_cashflowstatementall"}),
            ("申万行业分类", {"dz_exgindustry", "lc_exgindustry"}),
            ("十大股东", {"dz_mainshlistnew", "lc_mainshlistnew"}),
            ("北向资金", {"lc_shszhsctradeflow", "lc_shszhscholdings"}),
            ("可转债", {"bond_conbdbasicinfo"}),
            ("InnerCode", {"secumain"}),
            ("港股日行情 收盘价", {"qt_hkdailyquote"}),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                found = search(self.db, query, 3, 0)["results"]
                self.assertIn(found[0]["table"], expected, [(r["table"], r["score"]) for r in found])
        fhits = search_fields(self.db, "归母净利润", 5, 0)["results"]
        self.assertTrue(fhits)
        matched = describe(self.db, "LC_IncomeStatementAll", "", 0, 5, match="净利润")["fields"]
        self.assertIn("NetProfit", [f["name"] for f in matched])
        with_notes = describe(self.db, "LC_StockArchives", "CompanyCode", 0, 1, with_notes=True)["notes"]
        self.assertTrue(with_notes and "SecuMain" in with_notes[0]["text"])
        dep = describe(self.db, "C_GED_MacroIndicatorData", "DataProcCategory", 0, 1)
        self.assertIn("deprecated_warning", dep)
        self.assertTrue(dep["fields"][0].get("deprecated"))
        m = manifest(self.db)
        self.assertGreater(m["relation_count"], 4500)
        # Verify Chinese "系统常量表" relation extraction and no bogus AUX/AUY missing targets
        const_path = relations(self.db, "CT_IndustryType", "CT_SystemConst", False, 5, 0, 1)
        self.assertTrue(any(any(c.get("value") == 1081 for c in p["edges"][0]["conditions"]) for p in const_path["paths"]))
        missing_targets = {i.get("target_table", "").lower() for i in m["issues"] if i["kind"] == "missing_relation_target"}
        self.assertFalse(missing_targets & {"aux", "auy", "companynature", "fundtypecode"})

    def test_exact_identifiers_unknown_and_pagination(self):
        self.assertEqual(search(self.db, "QT_DailyQuote", 1, 0)["results"][0]["table"], "qt_dailyquote")
        self.assertEqual(variants(self.db, "SecuMain")[0]["raw_name"], "SecuMain")
        self.assertEqual(search(self.db, "zz_missing_93939", 5, 0)["results"], [])
        self.assertEqual(search(self.db, "", 5, 0)["results"], [])
        with self.assertRaises(ValueError):
            variants(self.db, "QT_DailyQoute")
        a = search(self.db, "基金", 3, 0)
        b = search(self.db, "基金", 3, 3)
        self.assertEqual(a["next_offset"], 3)
        self.assertFalse({r["table"] for r in a["results"]} & {r["table"] for r in b["results"]})
        self.assertTrue(all("MF" in r["category"] for r in search(self.db, "基金", 5, 0, "MF")["results"]))

    def test_notes_units_and_source_cursors(self):
        card = describe(self.db, "QT_DailyQuote", "ClosePrice,TradingDay", 0, 5)
        self.assertTrue(card["ok"])
        self.assertTrue(any(f["name"] == "TradingDay" for f in card["fields"]))
        holder = describe(self.db, "MF_TopTenHolder", "HoldingVolume", 0, 3)
        self.assertIn("份", holder["fields"][0]["label"])
        company = describe(self.db, "LC_StockArchives", "CompanyCode", 0, 1)
        self.assertIn("SecuMain", company["fields"][0]["comment"])
        self.assertTrue(company["notes"])
        ref = company["fields"][0]["source"]
        a = read_source(self.db, ref["file"], ref["sheet"], ref["row_start"], 1, "G", 0, 10)
        b = read_source(self.db, ref["file"], ref["sheet"], ref["row_start"], 1, "G", 10, 10)
        self.assertEqual(a["rows"][0]["cells"]["G"]["text"] + b["rows"][0]["cells"]["G"]["text"], company["fields"][0]["comment"][:20])
        self.assertFalse(describe(self.db, "QT_DailyQuote", "WrongField", 0, 1)["ok"])

    def test_every_relation_has_exact_evidence_and_keys(self):
        count = 0
        for row in self.db.execute("SELECT payload FROM relations"):
            edge = json.loads(row[0]); count += 1
            self.assertIn(edge["status"], ("documented", "candidate"))
            self.assertFalse(edge["database_verified"])
            self.assertEqual(len(edge["left"]["fields"]), len(edge["right"]["fields"]))
            for side in (edge["left"], edge["right"]):
                names = {f["name"].lower() for f in variants(self.db, side["table"])[0]["fields"]}
                self.assertTrue({f.lower() for f in side["fields"]} <= names, edge["id"])
            for ev in edge["evidence"]:
                cells = self.db.execute("SELECT cells FROM raw WHERE file=? AND sheet=? AND row=?", (ev["file"], ev["sheet"], ev["row"])).fetchone()
                self.assertIsNotNone(cells)
                self.assertIn(ev["quote"], " ".join(json.loads(cells[0]).values()))
            if "systemconst" in edge["right"]["table"] and edge["status"] == "documented":
                self.assertTrue(any(c.get("field") == "LB" and c.get("operator") == "=" for c in edge["conditions"]))
                self.assertTrue(edge["terminal_only"])
            if any(f.lower() == "id" for f in edge["left"]["fields"] + edge["right"]["fields"]):
                self.assertTrue(edge["right"]["table"].endswith("_se"))
        self.assertGreater(count, 500)

    def test_documented_paths_and_constant_terminal(self):
        daily = relations(self.db, "QT_DailyQuote", "LC_StockArchives", False, 3, 0, 2)
        self.assertTrue(daily["paths"])
        self.assertEqual(daily["paths"][0]["tables"], ["qt_dailyquote", "secumain", "lc_stockarchives"])
        constants = relations(self.db, "SecuMain", "CT_SystemConst", False, 8, 0, 1)
        self.assertTrue(constants["paths"])
        self.assertTrue(any(any(c.get("value") == 201 for c in p["edges"][0]["conditions"]) for p in constants["paths"]))
        self.assertTrue(all(not any("systemconst" in t for t in p["tables"][1:-1]) for p in daily["paths"]))

    def test_slave_mappings_are_not_main_columns_or_confirmed_targets(self):
        card = variants(self.db, "LC_IPODeclaration")[0]
        self.assertIn("SponsorCode", {f["name"] for f in card["fields"]})
        self.assertIn("SponsorCode", {f["name"] for f in card["slave_fields"]})
        self.assertTrue(any(i["kind"] == "slave_physical_name_conflict" and i["field"] == "SponsorCode" for i in card["issues"]))
        slave = variants(self.db, "LC_IPODeclaration_SE")[0]
        self.assertTrue(slave["derived"])
        self.assertEqual({f["name"] for f in slave["fields"]}, {"ID", "TypeCode", "Code"})
        self.assertFalse(relations(self.db, "LC_IPODeclaration_SE", "LC_InstiArchive", False, 3, 0, 1)["paths"])
        candidate = relations(self.db, "LC_IPODeclaration", "LC_InstiArchive", True, 5, 0, 2)
        self.assertTrue(candidate["paths"])
        for path in candidate["paths"]:
            constraints = {}
            for edge in path["edges"]:
                for c in edge["conditions"]:
                    if c.get("operator") == "=":
                        key = (c["table"], c["field"].lower())
                        self.assertTrue(key not in constraints or constraints[key] == c["value"])
                        constraints[key] = c["value"]
        self.assertTrue(any(i["kind"] == "missing_slave_category" for i in manifest(self.db)["issues"]))

    def test_same_table_and_bounded_paths(self):
        from unittest.mock import patch
        same = relations(self.db, "SecuMain", "SecuMain", False, 1, 0, 2)
        self.assertEqual(same["paths"][0]["tables"], ["secumain"])
        self.assertEqual(same["paths"][0]["edges"], [])
        with patch("dictionary.MAX_EXPLORED_STATES", 1):
            limited = relations(self.db, "QT_DailyQuote", "LC_StockArchives", False, 3, 0, 3)
        self.assertTrue(limited["search_limited"])
        self.assertIn("上限", limited["warning"])

    def test_complex_conditions_are_not_simplified(self):
        from relation_rules import build_relations, compatible_conditions
        ref = {"file": "test.xlsx", "sheet": "A", "row_start": 9, "row_end": 9}
        def cards_for(text):
            return {
                "a": [{"fields": [{"name": "Market", "type": "int", "comment": text, "source": ref}], "metadata": {}, "slave_fields": []}],
                "ct_systemconst": [{"fields": [{"name": "DM", "type": "int"}, {"name": "LB", "type": "int"}], "metadata": {"业务唯一性": {"text": "LB,DM"}}}],
            }
        simple = "市场(Market)与(CT_SystemConst)表中的DM字段关联，令LB=201，得到市场描述。"
        edge = build_relations(cards_for(simple), [], {"sections": []})[0]
        self.assertEqual(edge["status"], "documented")
        self.assertTrue(any(c.get("field") == "LB" and c.get("value") == 201 for c in edge["conditions"]))
        complex_text = "市场(Market)与(CT_SystemConst)表中的DM字段关联，令LB=201 AND DM IN(1,2) OR LB=207 AND DM IN(3,4)，得到市场描述。"
        edge = build_relations(cards_for(complex_text), [], {"sections": []})[0]
        self.assertEqual(edge["status"], "candidate")
        self.assertFalse(any(c.get("operator") in ("=", "IN") for c in edge["conditions"]))
        self.assertTrue(any("expression_source" in c for c in edge["conditions"]))
        conflicts = [{"conditions": [{"table": "a_se", "field": "TypeCode", "operator": "=", "value": v}]} for v in (1, 2)]
        self.assertFalse(compatible_conditions(conflicts))

    def test_cli_budget_errors_sql_injection_and_read_only(self):
        cli = str(ROOT / "scripts/dictionary.py")
        db_arg = ["--db", os.environ["JY_DICTIONARY_DB"]] if "JY_DICTIONARY_DB" in os.environ else []
        for args in (["--budget", "1000", "describe", "SecuMain", "--limit", "30"], ["search", "x", "--limit", "0"], ["joins", "x' OR 1=1 --"], ["source", "--file", "x", "--sheet", "x", "--row", "-1"]):
            result = subprocess.run([sys.executable, cli] + db_arg + args, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(json.loads(result.stdout)["ok"])
            self.assertNotIn("Traceback", result.stdout + result.stderr)
        with self.assertRaises(sqlite3.OperationalError):
            self.db.execute("DELETE FROM meta")

    def test_atomic_rebuild_and_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "rebuilt.sqlite"
            cmd = [sys.executable, str(ROOT / "scripts/build_index.py"), "--output", str(target)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with connect(target) as rebuilt:
                for table in ("cards", "raw", "postings", "docs", "relations"):
                    self.assertEqual(rebuilt.execute("SELECT * FROM " + table + " ORDER BY 1,2").fetchall(), self.db.execute("SELECT * FROM " + table + " ORDER BY 1,2").fetchall())
            before = target.read_bytes()
            again = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(target.read_bytes(), before)

    def test_skill_structure_and_low_context_cost(self):
        text = (ROOT / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\n"))
        head, body = text[4:].split("\n---\n", 1)
        self.assertIn("name: " + ROOT.name, head)
        self.assertLess(len(body.splitlines()), 500)
        description = next(l for l in head.splitlines() if l.startswith("description: "))
        self.assertLessEqual(len(description.split(": ", 1)[1]), 1024)
        self.assertNotIn("TODO:", text)
        raw_size = self.db.execute("SELECT SUM(length(cells)) FROM raw").fetchone()[0]
        result = json.dumps(search(self.db, "日行情 收盘价格", 3, 0), ensure_ascii=False)
        self.assertLess(len(result), raw_size / 100)
        self.assertFalse(manifest(self.db)["database_verified"])
        self.assertIn("SQL Server", manifest(self.db)["dialect"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
