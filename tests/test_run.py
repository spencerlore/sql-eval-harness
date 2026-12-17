import contextlib
import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from sql_eval_harness.__main__ import main
from sql_eval_harness.cases import Case, ConfigError, load
from sql_eval_harness.run import connect, query, run, schema, Timeout

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "examples"))
from make_shop import build  # noqa: E402

STANDIN = f'"{sys.executable}" "{ROOT / "examples" / "standin.py"}"'
SLOW = "with recursive n(i) as (select 1 union all select i + 1 from n where i < 500000000) select count(*) from n"
HAS_DUCKDB = importlib.util.find_spec("duckdb") is not None


class Shop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.db = build(cls.dir / "shop.db")
        cls.cases = cls.dir / "cases.toml"
        cls.cases.write_text((ROOT / "examples" / "cases.toml").read_text(encoding="utf-8"), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def answers(self, lines, name="answers.jsonl"):
        path = self.dir / name
        path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        return path

    def trusted_answers(self):
        return self.answers([{"id": c.id, "sql": c.sql} for c in load(self.cases)[1]], "trusted.jsonl")


class Commands(Shop):
    def test_the_stand_in_through_cmd(self):
        code, out, _ = self.cli(self.cases, "--cmd", STANDIN, "--json")
        self.assertEqual(code, 1)
        report = json.loads(out)
        verdicts = {r["id"]: r["verdict"] for r in report["results"]}
        self.assertEqual(verdicts, {
            "q01": "match", "q02": "match", "q03": "fan_out", "q04": "match", "q05": "missing_rows",
            "q06": "match", "q07": "wrong_values", "q08": "collapsed_duplicates", "q09": "wrong_order",
            "q10": "refused", "q11": "match", "q12": "error"})
        self.assertEqual((report["passed"], report["cases"]), (5, 12))
        self.assertEqual(report["categories"]["join"], {"passed": 1, "cases": 3})
        self.assertNotIn("```", next(r["candidate"] for r in report["results"] if r["id"] == "q11"))

    def test_trusted_queries_score_full_marks(self):
        code, out, _ = self.cli(self.cases, "--answers", self.trusted_answers())
        self.assertEqual(code, 0)
        self.assertIn("overall", out)
        self.assertIn("100%", out.splitlines()[-1])
        self.assertNotIn("FAIL", out)

    def test_min_pass_sets_the_exit_code(self):
        self.assertEqual(self.cli(self.cases, "--cmd", STANDIN, "--min-pass", "0.4")[0], 0)
        self.assertEqual(self.cli(self.cases, "--cmd", STANDIN, "--min-pass", "0.5")[0], 1)

    def test_only_and_show(self):
        code, out, _ = self.cli(self.cases, "--cmd", STANDIN, "--only", "filter")
        self.assertEqual(code, 0)
        self.assertEqual(len([l for l in out.splitlines() if l.startswith(("pass", "FAIL"))]), 2)
        code, out, _ = self.cli(self.cases, "--cmd", STANDIN, "--show", "q07")
        self.assertIn("trusted query:", out)
        self.assertIn("the value should be 10, not 74", out)

    def test_a_missing_answer_fails_the_case(self):
        code, out, _ = self.cli(self.cases, "--answers", self.answers([{"id": "q01", "sql": "select name, unit_price from dim_product where unit_price > 10"}]), "--json")
        verdicts = {r["id"]: r["verdict"] for r in json.loads(out)["results"]}
        self.assertEqual((code, verdicts["q01"], verdicts["q02"]), (1, "match", "no_answer"))

    def test_a_command_that_fails_is_no_answer(self):
        code, out, _ = self.cli(self.cases, "--cmd", f'"{sys.executable}" -c "raise SystemExit(3)"', "--only", "q01", "--json")
        r = json.loads(out)["results"][0]
        self.assertEqual((code, r["verdict"]), (1, "no_answer"))
        self.assertIn("exit code 3", r["reason"])

    def test_bad_input_is_exit_code_2(self):
        self.assertEqual(self.cli(self.dir / "nope.toml", "--cmd", STANDIN)[0], 2)
        self.assertEqual(self.cli(self.cases, "--db", self.dir / "nope.db", "--cmd", STANDIN)[0], 2)
        bad = self.dir / "bad.toml"
        bad.write_text('[[case]]\nid = "a"\nquestion = "q"\nsql = "select 1"\nordred = true\n', encoding="utf-8")
        code, _, err = self.cli(bad, "--db", self.db, "--cmd", STANDIN)
        self.assertEqual(code, 2)
        self.assertIn("ordred", err)
        self.assertEqual(self.cli(self.cases, "--answers", self.answers(["not an object"], "bad.jsonl"))[0], 2)

    def test_a_broken_trusted_query_is_exit_code_2_and_not_counted(self):
        broken = self.dir / "broken.toml"
        broken.write_text('[[case]]\nid = "a"\nquestion = "q"\nsql = "select nope from dim_product"\n\n'
                          '[[case]]\nid = "b"\nquestion = "q"\nsql = "select 1"\n', encoding="utf-8")
        code, out, _ = self.cli(broken, "--db", self.db, "--answers", self.answers([{"id": "a", "sql": "select 1"}, {"id": "b", "sql": "select 1"}]))
        self.assertEqual(code, 2)
        self.assertIn("bad_case", out)
        self.assertEqual(out.splitlines()[-3].split(), ["overall", "1", "1", "100%"])


class Running(Shop):
    def test_the_model_is_given_the_schema(self):
        con = connect(self.db)
        ddl = schema(con)
        con.close()
        self.assertIn("CREATE TABLE fact_sales", ddl)
        self.assertIn("CREATE TABLE dim_customer", ddl)

    def test_a_slow_query_is_cut_off(self):
        con = connect(self.db)
        with self.assertRaises(Timeout):
            query(con, SLOW, 0.3)
        self.assertEqual(query(con, "select 1 as one", 5).rows, [(1,)])  # and the connection still works
        con.close()

    def test_a_slow_candidate_is_a_timeout_verdict(self):
        out = run(self.db, [Case("slow", "count forever", "select 500000000")], {"slow": SLOW}, seconds=0.3)[0]
        self.assertEqual((out.verdict.code, out.passed), ("timeout", False))

    def test_the_database_cannot_be_written(self):
        con = connect(self.db)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("delete from fact_sales")
        con.close()
        # and a write never gets that far
        out = run(self.db, [Case("w", "q", "select 1")], {"w": "delete from fact_sales"})[0]
        self.assertEqual(out.verdict.code, "refused")
        con = connect(self.db)
        self.assertEqual(con.execute("select count(*) from fact_sales").fetchone()[0], 240)
        con.close()

    def test_ordered_by_a_named_column(self):
        case = Case("o", "q", "select city, count(*) as n from dim_customer group by city order by n desc", ordered=["n"])
        # Corinth and Delos both have three customers, so either may come first
        other = "select city, count(*) as n from dim_customer group by city order by n desc, city desc"
        self.assertTrue(run(self.db, [case], {"o": other})[0].passed)
        self.assertEqual(run(self.db, [case], {"o": other.replace("n desc,", "n asc,")})[0].verdict.code, "wrong_order")
        with self.assertRaises(ConfigError):
            run(self.db, [Case("o", "q", case.sql, ordered=["nope"])], {"o": other})


@unittest.skipUnless(HAS_DUCKDB, "duckdb is not installed")
class DuckDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import duckdb
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "shop.duckdb"
        con = duckdb.connect(str(cls.db))
        con.execute("create table sales (id integer, city varchar, amount decimal(10, 2), day date)")
        con.execute("insert into sales values (1, 'Athens', 12.50, '2026-01-02'), (2, 'Athens', 7.25, '2026-01-03'), (3, 'Delos', 30.00, '2026-01-03')")
        con.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_verdicts(self):
        cases = [Case("a", "revenue by city", "select city, sum(amount) as revenue from sales group by city"),
                 Case("b", "sales by day", "select day, count(*) as n from sales group by day")]
        answers = {"a": "select sum(amount) / 1.0 as r, city from sales group by all",
                   "b": "select day, count(*) from sales where city = 'Athens' group by day"}
        a, b = run(self.db, cases, answers)
        self.assertTrue(a.passed, a.verdict)
        self.assertEqual(b.verdict.code, "wrong_values", b.verdict)

    def test_read_only_schema_and_timeout(self):
        import duckdb
        con = connect(self.db)
        self.assertIn("CREATE TABLE sales", schema(con))
        with self.assertRaises(duckdb.Error):
            con.execute("delete from sales")
        with self.assertRaises(Timeout):
            query(con, "select sum(a.range * b.range) from range(3000000) a, range(100000) b", 0.3)
        self.assertEqual(query(con, "select 1 as one", 5).rows, [(1,)])
        con.close()


if __name__ == "__main__":
    unittest.main()
