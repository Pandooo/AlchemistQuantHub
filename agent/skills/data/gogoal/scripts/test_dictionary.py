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
        cls.db = connect(Path(os.environ.get("GOAL_DICTIONARY_DB", str(ROOT / "assets/dictionary.sqlite"))))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_every_sheet_and_typed_field_is_accounted_for(self):
        count = 0
        for path in sorted((ROOT / "assets/sources").glob("*.xlsx")):
            for sheet in list(read_workbook(path))[1:]:
                card = parse_sheet(path.name, sheet)
                typed = [r for r in sheet["rows"] if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", re.sub(r"\s+", "", r["cells"].get("B", ""))) and re.fullmatch(r"(?:bigint|int|numeric|float|date|datetime|timestamp|nvarchar|varchar(?:\(max\))?)", r["cells"].get("D", ""), re.I)]
                self.assertEqual(len(card["fields"]), len(typed), (path.name, sheet["name"]))
                count += 1
        self.assertEqual(count, manifest(self.db)["table_variants"])

    def test_twenty_business_queries(self):
        cases = [
            ("个股一致预期净利润", "con_forecast_stk"),
            ("研报预测归母净利润", "rpt_forecast_stk"),
            ("卖方预测每股收益", "rpt_forecast_stk"),
            ("研报对应的研究员", "rpt_report_author"),
            ("分析师信息", "rpt_author_information"),
            ("券商机构名称", "rpt_organ_information"),
            ("申万行业一致预期EPS", "con_forecast_sw"),
            ("中信行业一致预期", "con_forecast_citic"),
            ("指数成分股", "qt_idx_constituents"),
            ("行业成分股", "qt_indus_constituents"),
            ("滚动一致预期PE", "con_forecast_roll_stk"),
            ("个股市场关注度", "der_focus_stk"),
            ("个股市场信心", "der_conf_stk"),
            ("业绩超预期", "der_excess_stock"),
            ("实际归母净利润", "fin_main_indicators"),
            ("业绩预告", "fin_performance_forecast"),
            ("业绩快报", "fin_performance_express"),
            ("盈利预测调整", "rpt_earnings_adjust"),
            ("评级调整", "rpt_rating_adjust"),
            ("股票基础信息", "bas_stk_information"),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                found = search(self.db, query, 3, 0)["results"]
                self.assertEqual(found[0]["table"], expected, [(f["table"], f["score"]) for f in found])

    def test_paraphrase_recall_and_ranking(self):
        cases = [
            ("A股上市公司一致预期净利润", "con_forecast_stk"),
            ("证券研究报告中的盈利预测EPS", "rpt_forecast_stk"),
            ("查询指数历史成分股名单", "qt_idx_constituents"),
            ("券商分析师基本资料", "rpt_author_information"),
            ("上市公司业绩预告数据", "fin_performance_forecast"),
            ("个股滚动市盈率一致预测", "con_forecast_roll_stk"),
            ("卖方报告预测每股收益", "rpt_forecast_stk"),
            ("分析师基本信息", "rpt_author_information"),
            ("研究员基本资料", "rpt_author_information"),
            ("卖方盈利预测调整", "rpt_earnings_adjust"),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                found = search(self.db, query, 5, 0)["results"]
                self.assertEqual(found[0]["table"], expected, [(r["table"], r["score"]) for r in found])
        result = search(self.db, "证券研究报告中的盈利预测EPS", 1, 0)
        self.assertTrue(any("每股收益" in f["label"] for f in result["results"][0]["fields"]))

    def test_search_page_fields_and_alias_boundaries(self):
        statements = []
        self.db.set_trace_callback(statements.append)
        try:
            result = search(self.db, "一致预期", 3, 3)
        finally:
            self.db.set_trace_callback(None)
        self.assertEqual(sum(sql.startswith("SELECT fields FROM docs WHERE id=") for sql in statements), len(result["results"]))
        self.assertLessEqual(sum("FROM docs WHERE id IN" in sql for sql in statements), 2)
        self.assertEqual(sum(sql.startswith("SELECT name,label,category") for sql in statements), 0)
        self.assertTrue(all("_doc_id" not in r and "fields" in r for r in result["results"]))
        self.assertNotIn("市盈率", search(self.db, "pearl", 1, 0)["aliases"])
        self.assertIn("市盈率", search(self.db, "PE", 1, 0)["aliases"])

    def test_entity_priors_fields_match_and_inline_notes(self):
        self.assertEqual(search(self.db, "con_np", 3, 0)["results"][0]["table"], "con_forecast_stk")
        self.assertEqual(search(self.db, "一致预期ROE", 3, 0)["results"][0]["table"], "con_forecast_stk")
        self.assertEqual(search(self.db, "港股净利润", 3, 0)["results"][0]["table"], "rpt_forecast_stk")
        self.assertEqual(search(self.db, "目标价调整", 3, 0)["results"][0]["table"], "rpt_target_price_adjust")
        self.assertEqual(search(self.db, "新财富研究员", 3, 0)["results"][0]["table"], "der_new_fortune_author")
        fhits = search_fields(self.db, "con_np", 5, 0)["results"]
        self.assertEqual(fhits[0]["table"], "con_forecast_stk")
        self.assertEqual(fhits[0]["field"], "con_np")
        matched = describe(self.db, "rpt_forecast_stk", "", 0, 10, match="净利润")["fields"]
        self.assertIn("forecast_np", [f["name"] for f in matched])
        with_notes = describe(self.db, "rpt_forecast_stk", "report_quarter", 0, 5, with_notes=True)["notes"]
        self.assertTrue(with_notes and "一季度" in with_notes[0]["text"])
        self.assertGreaterEqual(manifest(self.db)["relation_count"], 40)
        rating_path = relations(self.db, "rpt_rating_adjust", "rpt_gogoal_rating", False, 3, 0, 1)
        self.assertTrue(rating_path["paths"])
        same = relations(self.db, "rpt_forecast_stk", "rpt_forecast_stk", False, 1, 0, 2)
        self.assertEqual(same["paths"][0]["tables"], ["rpt_forecast_stk"])
        self.assertEqual(same["paths"][0]["edges"], [])

    def test_exact_identifier_and_unknown(self):
        self.assertEqual(search(self.db, "con_np", 5, 0)["results"][0]["fields"][0]["name"], "con_np")
        self.assertEqual(search(self.db, "con_forecast_stk", 5, 0)["results"][0]["table"], "con_forecast_stk")
        self.assertEqual(search(self.db, "zzzz_missing_939", 5, 0)["results"], [])
        self.assertEqual(search(self.db, "", 5, 0)["results"], [])
        with self.assertRaises(ValueError):
            variants(self.db, "rpt_organ_infomation")

    def test_pagination_and_scope_filter(self):
        first = search(self.db, "一致预期", 3, 0)
        second = search(self.db, "一致预期", 3, 3)
        self.assertEqual(first["next_offset"], 3)
        self.assertFalse({r["table"] for r in first["results"]} & {r["table"] for r in second["results"]})
        self.assertTrue(all("基础库-一致预期" in r["category"] for r in search(self.db, "一致预期", 5, 0, "基础库-一致预期")["results"]))

    def test_describe_note_unit_and_original_location(self):
        card = describe(self.db, "rpt_forecast_stk", "forecast_np,report_quarter", 0, 5)
        field = next(f for f in card["fields"] if f["name"] == "forecast_np")
        self.assertIn("港币万元", field["comment"])
        self.assertIn("人民币万元", field["comment"])
        note = next(n for n in card["notes"] if n["id"] == "3")
        ref = note["source"]
        raw = read_source(self.db, ref["file"], ref["sheet"], ref["row_start"], 5)
        self.assertIn("说明", raw["rows"][0]["cells"]["A"]["text"])
        self.assertFalse(describe(self.db, "rpt_forecast_stk", "nonexistent", 0, 5)["ok"])

    def test_source_keeps_leading_zeros_and_long_text_cursor(self):
        raw = read_source(self.db, "1、基础库-基础数据_字典表.xlsx", "股票基础信息表", 92, 1, "A")
        self.assertEqual(raw["rows"][0]["cells"]["A"]["text"], "020602")
        row = self.db.execute("SELECT file,sheet,row,cells FROM raw ORDER BY length(cells) DESC LIMIT 1").fetchone()
        cells = json.loads(row["cells"])
        col = max(cells, key=lambda k: len(cells[k]))
        a = read_source(self.db, row["file"], row["sheet"], row["row"], 1, col, 0, 10)
        b = read_source(self.db, row["file"], row["sheet"], row["row"], 1, col, 10, 10)
        self.assertEqual(a["rows"][0]["cells"][col]["text"] + b["rows"][0]["cells"][col]["text"], cells[col][:20])

    def test_source_name_and_duplicate_variants_are_not_silently_rewritten(self):
        card = describe(self.db, "qt_idx_constituents", "index_code", 0, 5)
        self.assertEqual(card["raw_name"], "qt _idx_constituents")
        self.assertTrue(any(i["kind"] == "table_name_normalized" for i in card["issues"]))
        self.assertEqual(len(variants(self.db, "der_crystalball_author")), 2)
        discrepancies = manifest(self.db)["issues"]
        self.assertTrue(any(i.get("raw_name") == "rpt_forecast_is_stk" for i in discrepancies))

    def test_all_relation_evidence_matches_source_and_valid_keys(self):
        count = 0
        for row in self.db.execute("SELECT payload FROM relations"):
            edge = json.loads(row[0]); count += 1
            self.assertIn(edge["status"], ("documented", "candidate"))
            self.assertFalse(edge["database_verified"])
            for side in (edge["left"], edge["right"]):
                names = {f["name"].lower() for f in variants(self.db, side["table"])[0]["fields"]}
                self.assertTrue(set(f.lower() for f in side["fields"]) <= names)
            for ev in edge["evidence"]:
                raw = read_source(self.db, ev["file"], ev["sheet"], ev["row"], 1, max_chars=4000)
                text = " ".join(c["text"] for c in raw["rows"][0]["cells"].values())
                self.assertIn(ev["quote"], text)
        self.assertGreater(count, 0)

    def test_documented_multihop_and_candidate_gate(self):
        path = relations(self.db, "rpt_report_author", "rpt_report_capital", False, 3, 0, 3)
        self.assertTrue(path["paths"])
        self.assertEqual(path["paths"][0]["tables"], ["rpt_report_author", "rpt_forecast_stk", "rpt_report_capital"])
        self.assertTrue(all(e["status"] == "documented" for p in path["paths"] for e in p["edges"]))
        author = relations(self.db, "rpt_forecast_stk", "rpt_author_information", True, 3, 0, 3)
        self.assertEqual(author["paths"][0]["tables"], ["rpt_forecast_stk", "rpt_report_author", "rpt_author_information"])
        self.assertEqual(author["paths"][0]["status"], "candidate")
        documented = relations(self.db, "con_forecast_stk", "bas_stk_information", False, 3, 0, 1)
        self.assertFalse(documented["paths"])
        candidate = relations(self.db, "con_forecast_stk", "bas_stk_information", True, 3, 0, 1)
        self.assertEqual(candidate["paths"][0]["status"], "candidate")
        self.assertFalse(relations(self.db, "qt_trade_date", "rpt_author_information", False, 3, 0, 3)["paths"])
        for row in self.db.execute("SELECT payload FROM relations"):
            edge = json.loads(row[0])
            self.assertNotEqual(edge["left"]["fields"], ["id"])
            if edge["right"]["fields"] == ["id"]:
                self.assertEqual(edge["id"], "author-organ-anomalous-id")
                self.assertEqual(edge["status"], "candidate")

    def test_cli_budget_errors_and_read_only(self):
        cli = str(ROOT / "scripts/dictionary.py")
        db_arg = ["--db", os.environ["GOAL_DICTIONARY_DB"]] if "GOAL_DICTIONARY_DB" in os.environ else []
        for args in (["--budget", "1000", "describe", "rpt_forecast_stk", "--limit", "30"], ["search", "x", "--limit", "0"], ["joins", "x' OR 1=1 --"], ["source", "--file", "x", "--sheet", "x", "--row", "-1"]):
            result = subprocess.run([sys.executable, cli] + db_arg + args, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            output = json.loads(result.stdout)
            self.assertFalse(output["ok"])
            self.assertNotIn("Traceback", result.stdout + result.stderr)
        with self.assertRaises(sqlite3.OperationalError):
            self.db.execute("DELETE FROM meta")

    def test_rebuild_is_reproducible_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "rebuilt.sqlite"
            command = [sys.executable, str(ROOT / "scripts/build_index.py"), "--output", str(target)]
            built = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            with connect(target) as other:
                self.assertEqual(manifest(other)["files"], manifest(self.db)["files"])
                for table in ("cards", "relations", "raw", "postings", "docs"):
                    self.assertEqual(other.execute("SELECT * FROM " + table + " ORDER BY 1,2").fetchall(), self.db.execute("SELECT * FROM " + table + " ORDER BY 1,2").fetchall())
            again = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)

    def test_skill_structure_and_output_size(self):
        text = (ROOT / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\n"))
        header, body = text[4:].split("\n---\n", 1)
        self.assertIn("name: " + ROOT.name, header)
        self.assertLess(len(body.splitlines()), 500)
        self.assertNotIn("TODO:", text)
        description = next(line for line in header.splitlines() if line.startswith("description: "))
        self.assertLessEqual(len(description.split(": ", 1)[1]), 1024)
        sample = json.dumps(search(self.db, "研报预测归母净利润", 5, 0), ensure_ascii=False, indent=2)
        self.assertLess(len(sample), 14000)
        source_size = self.db.execute("SELECT SUM(length(cells)) FROM raw").fetchone()[0]
        self.assertLess(len(sample), source_size / 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
