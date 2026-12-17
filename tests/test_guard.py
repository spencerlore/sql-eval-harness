import unittest

from sql_eval_harness.guard import check, unfence


class Guard(unittest.TestCase):
    def ok(self, sql):
        cleaned, why = check(sql)
        self.assertIsNone(why, sql)
        return cleaned

    def refused(self, sql, word):
        cleaned, why = check(sql)
        self.assertIsNone(cleaned, sql)
        self.assertIn(word, why)

    def test_select_and_with(self):
        self.assertEqual(self.ok("select 1;"), "select 1")
        self.ok("  WITH a AS (SELECT 1) SELECT * FROM a")
        self.ok("-- a comment first\nselect 1")

    def test_writes(self):
        self.refused("delete from fact_sales", "DELETE")
        self.refused("update t set a = 1", "UPDATE")
        self.refused("drop table t", "DROP")
        self.refused("with a as (select 1) delete from t", "DELETE")
        self.refused("with a as (select 1) insert into t select * from a", "INSERT")
        self.refused("pragma writable_schema = 1", "PRAGMA")
        self.refused("select * from t; attach 'x.db' as x", "more than one")

    def test_more_than_one_statement(self):
        self.refused("select 1; select 2", "more than one")
        self.refused("select 1;; select 2;", "more than one")

    def test_nothing_there(self):
        self.refused("", "no SQL")
        self.refused("-- just a comment", "no SQL")

    def test_strings_names_and_comments_are_not_sql(self):
        self.ok("select 'a; DELETE FROM t' from t")
        self.ok("select 'it''s; drop table t' as s")
        self.ok('select "delete", [update], `drop` from t')
        self.ok("select 1 /* ; delete from t */ from t -- ; drop table t")
        self.ok("select a -- trailing; comment\nfrom t")

    def test_replace_the_function_is_fine(self):
        self.ok("select replace(name, 'a', 'b') from t")
        self.refused("replace into t values (1)", "REPLACE")
        self.refused("with a as (select 1) replace into t select * from a", "REPLACE")

    def test_an_unclosed_string_cannot_hide_a_statement(self):
        # everything after the quote is one string, so there is nothing to run twice
        self.ok("select 'oops; delete from t")

    def test_unfence(self):
        self.assertEqual(unfence("select 1"), "select 1")
        self.assertEqual(unfence("Here:\n```sql\nselect 1\n```\nthat is all"), "select 1")
        self.assertEqual(unfence("```\nselect 2\n```"), "select 2")


if __name__ == "__main__":
    unittest.main()
