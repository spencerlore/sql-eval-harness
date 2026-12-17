# Runs the trusted query and the candidate on the same read-only database and weighs them.
import json
import sqlite3
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .cases import ConfigError
from .compare import Options, Result, Verdict, compare
from .guard import check, unfence

MAX_ROWS = 100_000


class Timeout(Exception):
    pass


@dataclass
class Outcome:
    case: object
    verdict: Verdict
    candidate: str | None = None
    seconds: float = 0.0
    trusted_result: Result | None = None
    candidate_result: Result | None = None

    @property
    def passed(self):
        return self.verdict.ok


def is_duckdb(path):
    return Path(path).suffix.lower() in (".duckdb", ".ddb")


def connect(path):
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"no database at {path}")
    if is_duckdb(path):
        try:
            import duckdb
        except ImportError:
            raise ConfigError(f"{path.name} is a DuckDB file: pip install duckdb to use it") from None
        return duckdb.connect(str(path), read_only=True)
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def schema(con):
    """The CREATE statements, which is what a model is given to write its query from."""
    if isinstance(con, sqlite3.Connection):
        rows = con.execute("select sql from sqlite_master where sql is not null and name not like 'sqlite_%' order by rowid").fetchall()
    else:
        rows = con.execute("select sql from duckdb_tables() where not internal union all select sql from duckdb_views() where not internal").fetchall()
    return "\n".join(r[0].strip().rstrip(";") + ";" for r in rows)


def query(con, sql, seconds):
    """Runs one query with a time limit. sqlite is stopped from its progress callback.
    DuckDB is interrupted from a timer thread, and it is the cursor that has to be told:
    a DuckDB cursor is a connection of its own."""
    deadline = time.monotonic() + seconds
    cur, late, timer = con.cursor(), [], None
    if isinstance(con, sqlite3.Connection):
        con.set_progress_handler(lambda: time.monotonic() > deadline, 2000)
    else:
        timer = threading.Timer(seconds, lambda: (late.append(1), cur.interrupt()))
        timer.start()
    try:
        cur.execute(sql)
        columns = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            raise ValueError(f"more than {MAX_ROWS} rows")
        return Result(columns, [tuple(r) for r in rows])
    except Exception:
        if late or time.monotonic() > deadline:
            raise Timeout() from None
        raise
    finally:
        if timer:
            timer.cancel()
        else:
            con.set_progress_handler(None, 0)


def read_answers(path):
    answers, n = {}, 0
    try:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if line.strip():
                    item = json.loads(line)
                    answers[str(item["id"])] = str(item["sql"])
    except OSError as e:
        raise ConfigError(f"{path}: {e}")
    except (ValueError, KeyError, TypeError):
        raise ConfigError(f"{path}: line {n} should be an object with id and sql") from None
    return answers


def ask(cmd, case, ddl, seconds):
    """Runs the model's command once for a case. It reads JSON on stdin and prints SQL."""
    asked = json.dumps({"id": case.id, "question": case.question, "schema": ddl})
    try:
        done = subprocess.run(cmd, shell=True, input=asked, capture_output=True, text=True, timeout=seconds, encoding="utf-8")
    except subprocess.TimeoutExpired:
        return None, f"the command gave no answer in {seconds:g} s"
    if done.returncode != 0:
        tail = (done.stderr or "").strip().splitlines()[-1:] or ["no message"]
        return None, f"the command failed with exit code {done.returncode}: {tail[0]}"
    return done.stdout, None


def options(case, trusted):
    order_by = None
    if isinstance(case.ordered, list):
        try:
            order_by = tuple(trusted.columns.index(c) for c in case.ordered)
        except ValueError:
            raise ConfigError(f"{case.id}: ordered names a column the trusted query does not return") from None
    return Options(ordered=bool(case.ordered), order_by=order_by, rel_tol=case.tolerance,
                   allow_extra_columns=case.allow_extra_columns, loose_text=case.loose_text)


def one_line(e):
    return " ".join(str(e).split())


def run_case(con, case, answer, why_none, seconds):
    start = time.perf_counter()
    out = Outcome(case, Verdict("no_answer", why_none or "no answer for this case"))
    try:
        out.trusted_result = query(con, case.sql, seconds)
    except Timeout:
        out.verdict = Verdict("bad_case", f"the trusted query did not finish in {seconds:g} s")
        return out
    except Exception as e:
        out.verdict = Verdict("bad_case", f"the trusted query fails: {one_line(e)}")
        return out
    if answer is None:
        return out
    out.candidate = unfence(answer)
    sql, refused = check(out.candidate)
    if refused:
        out.verdict = Verdict("refused", f"not run: {refused}")
    else:
        try:
            out.candidate_result = query(con, sql, seconds)
            out.verdict = compare(out.trusted_result, out.candidate_result, options(case, out.trusted_result))
        except Timeout:
            out.verdict = Verdict("timeout", f"did not finish in {seconds:g} s")
        except ConfigError:
            raise
        except Exception as e:
            out.verdict = Verdict("error", one_line(e))
    out.seconds = time.perf_counter() - start
    return out


def run(db, cases, answers=None, cmd=None, seconds=10.0, cmd_seconds=60.0):
    con = connect(db)
    try:
        ddl = schema(con) if cmd else ""
        outcomes = []
        for case in cases:
            if cmd:
                answer, why = ask(cmd, case, ddl, cmd_seconds)
            else:
                answer, why = (answers or {}).get(case.id), None
            outcomes.append(run_case(con, case, answer, why, seconds))
        return outcomes
    finally:
        con.close()
