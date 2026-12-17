# sql-eval-harness

Scores AI-written SQL against a warehouse. Each case is a question and a query I trust. The
harness runs the trusted query and the AI's query on the same database and compares the two
results the way I would if I were checking the answer by hand.

Comparing the SQL text tells you nothing, because there are a hundred right ways to write a
query. Comparing the results naively tells you too little, because a right answer can come back
with the columns renamed and the rows in another order. So most of this repo is the comparison,
and the reasons it gives when the answer is wrong.

## Use it

Needs Python 3.11 or newer and nothing else. From a copy of this repo:

```
pip install .
```

Or skip the install and run it from the repo folder as `python -m sql_eval_harness`.

There is a small made-up shop to try it on, with a stand-in for a model that gets five of
twelve questions right:

```
$ python examples/make_shop.py
$ sql-eval examples/cases.toml --cmd "python examples/standin.py"
pass  q01  filter     match                 same rows, with the columns in another order
pass  q02  filter     match                 same rows
FAIL  q03  join       fan_out               every row appears 2 times: a join is multiplying the rows
pass  q04  join       match                 same rows
FAIL  q05  join       missing_rows          2 rows missing, for example (Kirra, 0), (Lev, 0)
pass  q06  aggregate  match                 same rows
FAIL  q07  aggregate  wrong_values          the value should be 10, not 74
FAIL  q08  aggregate  collapsed_duplicates  repeated rows have been collapsed: 10 rows where there should be 65 (a DISTINCT or GROUP BY that should not be there)
FAIL  q09  date       wrong_order           same rows, but not in the order the question asks for (row 1 is the first out of place)
FAIL  q10  date       refused               not run: more than one statement
pass  q11  window     match                 same rows
FAIL  q12  window     error                 no such column: s.ammount

category   passed  cases  rate
aggregate       1      3   33%
date            0      2    0%
filter          2      2  100%
join            1      3   33%
window          1      2   50%
overall         5     12   42%
```

### The cases

One TOML file. The database can be named in it, or passed with `--db`.

```toml
database = "shop.db"

[[case]]
id = "q09"
category = "date"
question = "Revenue per month, latest month first."
ordered = true
sql = """
select d.month, sum(s.amount) as revenue
from fact_sales s join dim_date d on d.date_key = s.date_key
group by d.month
order by d.month desc
"""
```

- `ordered = true` when the question asks for an order. Otherwise row order is ignored.
  `ordered = ["revenue"]` judges the order on those columns only, so rows that tie may swap.
- `tolerance = 0.001` loosens how close two numbers must be. The default is one part in a million.
- `allow_extra_columns = true` lets the answer carry columns the trusted query does not.
- `loose_text = true` ignores case and surrounding space when comparing text.

### The answers

Two ways to hand them over.

`--answers answers.jsonl` reads a file with one answer per line:

```
{"id": "q01", "sql": "select name, unit_price from dim_product where unit_price > 10"}
```

`--cmd "python my_model.py"` runs a command once per case. It gets one JSON object on stdin
with `id`, `question` and `schema` (the database's CREATE statements), and prints SQL on
stdout. If the SQL comes wrapped in a code block, the block is unwrapped. The harness knows
nothing about any model: the command is where you call yours.

### Options

- `--min-pass 0.8` the pass rate needed for exit code 0. The default is 1.0, every case.
- `--only text` run only the cases with this in their id or category.
- `--show q05` print both queries and both results for one case.
- `--json` print the full report as JSON, with the reason and the detail for every case.
- `--timeout 10` seconds allowed per query. `--cmd-timeout 60` seconds allowed per call of the command.

Exit code 0 means the pass rate was met, 1 means it was not, and 2 means something is wrong
with the cases file, the answers file, the database, or a trusted query.

## How it compares

A result is its column names and its rows. Two results match when the rows are the same, where:

- Row order does not count, unless the case is ordered.
- Column names do not count, and neither does column order. The harness looks for a way of
  lining the columns up by what is in them that makes the rows equal.
- Repeated rows count. A result is a bag of rows, not a set.
- Numbers match within the tolerance, and 1 is the same as 1.0.
- Null only matches null. It is not zero and not an empty string.
- Text is compared exactly. A number never matches the same digits as text.
- An extra column is a failure unless the case allows it.

When the rows are not the same it tries to say why:

| Verdict | What it means |
| --- | --- |
| `match` | The same rows. The only verdict that passes. |
| `wrong_order` | The same rows, but the question asks for an order and this is not it. |
| `wrong_shape` | Too few columns, or too many when extra ones are not allowed. If the rows would match without the extra columns it says so. |
| `empty_result` | No rows came back and the trusted query returns some. |
| `fan_out` | Every row appears a whole number of times too many. A join is multiplying the rows. |
| `collapsed_duplicates` | Repeated rows have been collapsed to one each. A DISTINCT or GROUP BY that should not be there. |
| `wrong_values` | The rows line up except for one or two columns, which are named. |
| `missing_rows` | Rows the trusted query returns are not there. |
| `extra_rows` | Rows are there that should not be. |
| `wrong_rows` | Both of those at once. |
| `error` | The query failed. The reason is the database's own message. |
| `timeout` | The query did not finish in time. |
| `refused` | The answer was not a single read-only statement, so it was never run. |
| `no_answer` | No SQL came back for the case. |
| `bad_case` | The trusted query itself fails. Not counted in the pass rate, and the run exits with 2. |

The comparison is in `sql_eval_harness/compare.py` and has no database in it, so it can be
used on any two tables of values.

## What keeps a bad answer from doing damage

Two things. The answer has to be a single statement that starts with SELECT or WITH and
contains no write keyword. That check reads the SQL token by token, so a semicolon or the word
DELETE inside a string, a quoted name or a comment does not confuse it. And the database is
opened read-only, so a write that got past the check would still fail.

Each query has a time limit. On SQLite the query is stopped from its progress callback. On
DuckDB it is interrupted from a timer thread.

Files ending in `.duckdb` are opened with DuckDB, which you install yourself
(`pip install duckdb`). Everything else is treated as SQLite.

## Limits

- It checks results, not intent. A wrong query that happens to return the right rows on this
  data passes. The cases need data that tells right from wrong.
- An ordered case with ties in its sort column can fail an answer that broke the ties another
  way. Name the columns in `ordered` to avoid that.
- Columns are lined up by content. Two columns holding exactly the same values cannot be told
  apart, which is harmless, since either way round gives the same rows.
- It is built for answers of up to a few thousand rows. A query that returns more than
  100,000 rows is reported as an error.
- SQLite and DuckDB files only. No servers. I have not run it against a Fabric warehouse.
- The time limit on `--cmd` stops waiting for the command. On Windows a child process the
  command started may be left running.
- There are no results for any real model in this repo. The stand-in is a lookup table.

## Tests

```
python -m unittest discover -s tests
```

The DuckDB tests are skipped if DuckDB is not installed.

## License

MIT
