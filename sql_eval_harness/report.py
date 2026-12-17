# Turns the outcomes into something to read, or into JSON.
from .compare import show


def table(columns, rows, limit=20):
    shown = [[show(v) for v in r] for r in rows[:limit]]
    widths = [max(len(str(c)), *(len(r[i]) for r in shown)) if shown else len(str(c)) for i, c in enumerate(columns)]
    lines = ["  ".join(str(c).ljust(w) for c, w in zip(columns, widths)).rstrip()]
    lines += ["  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip() for r in shown]
    if len(rows) > limit:
        lines.append(f"... {len(rows) - limit} more")
    return lines


def rates(outcomes):
    """Pass counts by category. A case whose trusted query is broken is left out."""
    counted = [o for o in outcomes if o.verdict.code != "bad_case"]
    by = {}
    for o in counted:
        got = by.setdefault(o.case.category, [0, 0])
        got[0] += o.passed
        got[1] += 1
    passed = sum(o.passed for o in counted)
    return by, passed, len(counted)


def text(outcomes):
    wid = max(len(o.case.id) for o in outcomes)
    wcat = max(len(o.case.category) for o in outcomes)
    wcode = max(len(o.verdict.code) for o in outcomes)
    lines = []
    for o in outcomes:
        mark = "pass" if o.passed else "FAIL"
        lines.append(f"{mark}  {o.case.id.ljust(wid)}  {o.case.category.ljust(wcat)}  {o.verdict.code.ljust(wcode)}  {o.verdict.reason}")
    by, passed, total = rates(outcomes)
    rows = [(cat, p, n) for cat, (p, n) in sorted(by.items())] + [("overall", passed, total)]
    w = max(len("category"), *(len(r[0]) for r in rows))
    lines += ["", f"{'category'.ljust(w)}  passed  cases  rate"]
    for cat, p, n in rows:
        lines.append(f"{cat.ljust(w)}  {str(p).rjust(6)}  {str(n).rjust(5)}  {round(100 * p / n) if n else 0:3d}%")
    broken = [o.case.id for o in outcomes if o.verdict.code == "bad_case"]
    if broken:
        lines += ["", f"not counted, the trusted query is broken: {', '.join(broken)}"]
    return "\n".join(lines)


def as_json(outcomes):
    by, passed, total = rates(outcomes)
    return {
        "passed": passed, "cases": total, "rate": passed / total if total else 0.0,
        "categories": {cat: {"passed": p, "cases": n} for cat, (p, n) in sorted(by.items())},
        "results": [{
            "id": o.case.id, "category": o.case.category, "question": o.case.question,
            "verdict": o.verdict.code, "passed": o.passed, "reason": o.verdict.reason,
            "detail": o.verdict.detail, "candidate": o.candidate, "seconds": round(o.seconds, 4),
        } for o in outcomes],
    }


def detail(o):
    """Both queries and both results for one case."""
    lines = [f"{o.case.id} ({o.case.category}): {o.case.question}", "", "trusted query:", o.case.sql, ""]
    lines += table(*o.trusted_result) if o.trusted_result else ["(no result)"]
    lines += ["", "candidate query:", o.candidate or "(none)", ""]
    lines += table(*o.candidate_result) if o.candidate_result else ["(no result)"]
    lines += ["", f"{'pass' if o.passed else 'FAIL'}  {o.verdict.code}: {o.verdict.reason}"]
    return "\n".join(lines)
