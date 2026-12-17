import argparse
import json
import sys

from . import report
from .cases import ConfigError, load
from .run import read_answers, run


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sql-eval", description="Score AI-written SQL against trusted queries.")
    ap.add_argument("cases", help="the cases file (TOML)")
    ap.add_argument("--db", help="the database, if not named in the cases file")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--answers", help="a JSONL file of answers: one object with id and sql per line")
    src.add_argument("--cmd", help="a command run once per case: JSON on stdin, SQL on stdout")
    ap.add_argument("--only", help="run only the cases with this in their id or category")
    ap.add_argument("--show", metavar="ID", help="print both queries and both results for one case")
    ap.add_argument("--json", action="store_true", help="print the full report as JSON")
    ap.add_argument("--min-pass", type=float, default=1.0, help="pass rate needed for exit code 0 (default 1.0)")
    ap.add_argument("--timeout", type=float, default=10.0, help="seconds allowed per query (default 10)")
    ap.add_argument("--cmd-timeout", type=float, default=60.0, help="seconds allowed per call of --cmd (default 60)")
    args = ap.parse_args(argv)

    try:
        db, cases = load(args.cases)
        db = args.db or db
        if not db:
            raise ConfigError("no database: name one in the cases file or pass --db")
        wanted = args.show or args.only
        if wanted:
            cases = [c for c in cases if (c.id == wanted if args.show else wanted in c.id or wanted in c.category)]
            if not cases:
                raise ConfigError(f"no case matches {wanted!r}")
        answers = read_answers(args.answers) if args.answers else None
        outcomes = run(db, cases, answers, args.cmd, args.timeout, args.cmd_timeout)
    except ConfigError as e:
        print(f"sql-eval: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report.as_json(outcomes), indent=2, default=str))
    elif args.show:
        print(report.detail(outcomes[0]))
    else:
        print(report.text(outcomes))
    if any(o.verdict.code == "bad_case" for o in outcomes):
        return 2
    _, passed, total = report.rates(outcomes)
    return 0 if total and passed / total >= args.min_pass else 1


if __name__ == "__main__":
    sys.exit(main())
