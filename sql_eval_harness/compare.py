# Compares two query results the way a person checking an answer would.
# There is no database in here: a result is column names plus rows.
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from itertools import combinations, permutations
from typing import NamedTuple

TRIES = 500      # column assignments tried when columns hold the same values
SMALL = 5040     # up to this many assignments, score every one; beyond it, pick greedily
EXAMPLES = 3


class Result(NamedTuple):
    columns: list
    rows: list


@dataclass
class Options:
    ordered: bool = False            # the question asks for an order
    order_by: tuple | None = None    # trusted column positions the order is judged on; None is all of them
    rel_tol: float = 1e-6
    abs_tol: float = 1e-9
    allow_extra_columns: bool = False
    loose_text: bool = False         # ignore case and surrounding space in text


@dataclass
class Verdict:
    code: str
    reason: str
    detail: dict = field(default_factory=dict)

    @property
    def ok(self):
        return self.code == "match"


def norm(v, opt):
    if v is None or isinstance(v, str):
        return v.strip().casefold() if opt.loose_text and v is not None else v
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date, time)):
        return v.isoformat(sep=" ") if isinstance(v, datetime) else v.isoformat()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return "x" + bytes(v).hex()
    return str(v)


def is_num(v):
    return isinstance(v, (int, float))


def same(a, b, opt):
    if a is None or b is None:
        return a is None and b is None
    if is_num(a) and is_num(b):
        return a == b or math.isclose(a, b, rel_tol=opt.rel_tol, abs_tol=opt.abs_tol)
    return type(a) is type(b) and a == b


def same_row(a, b, opt):
    return all(same(x, y, opt) for x, y in zip(a, b))


# 1 and 1.0 hash alike, so exact matches pair off by key and only the leftovers
# need the slower look within the tolerance.
def key(v):
    if is_num(v):
        return ("n", "nan") if v != v else ("n", v)
    return ("s", v) if isinstance(v, str) else ("0",)


def rowkey(row):
    return tuple(key(v) for v in row)


def match_rows(T, C, opt):
    """Pair each row of T with a row of C. Returns the row numbers left over on
    each side, and whether any pair was only equal within the tolerance."""
    waiting = defaultdict(list)
    for j in range(len(C) - 1, -1, -1):
        waiting[rowkey(C[j])].append(j)
    left_t = []
    for i, row in enumerate(T):
        q = waiting.get(rowkey(row))
        if q:
            q.pop()
        else:
            left_t.append(i)
    left_c = sorted(j for q in waiting.values() for j in q)
    missing, close = [], False
    for i in left_t:
        for n, j in enumerate(left_c):
            if same_row(T[i], C[j], opt):
                del left_c[n]
                close = True
                break
        else:
            missing.append(i)
    return missing, left_c, close


def alike(a, b, opt):
    """How many values two columns share, counting repeats."""
    count, waiting = 0, defaultdict(int)
    loose = lambda v: not is_num(v) or v != v
    for v in b:
        if loose(v):
            waiting[key(v)] += 1
    for v in a:
        if loose(v) and waiting[key(v)] > 0:
            waiting[key(v)] -= 1
            count += 1
    x = sorted(v for v in a if is_num(v) and v == v)
    y = sorted(v for v in b if is_num(v) and v == v)
    i = j = 0
    while i < len(x) and j < len(y):
        if same(x[i], y[j], opt):
            count, i, j = count + 1, i + 1, j + 1
        elif x[i] < y[j]:
            i += 1
        else:
            j += 1
    return count


def project(rows, cols):
    return [tuple(r[c] for c in cols) for r in rows]


def exact_assignments(sim, n, m, size):
    """Every way to give each trusted column a candidate column holding the same values."""
    fits = [[j for j in range(m) if sim[i][j] == size] for i in range(n)]
    picked, out = [], []

    def walk(i):
        if len(out) >= TRIES:
            return
        if i == n:
            out.append(tuple(picked))
            return
        for j in fits[i]:
            if j not in picked:
                picked.append(j)
                walk(i + 1)
                picked.pop()

    walk(0)
    return out


def best_assignment(sim, n, m):
    """The assignment whose columns share the most values, for explaining a mismatch."""
    if math.perm(m, n) <= SMALL:
        best, top = None, -1
        for p in permutations(range(m), n):
            score = sum(sim[i][p[i]] for i in range(n))
            if score > top:
                best, top = p, score
        return best
    pairs = sorted(((-sim[i][j], i, j) for i in range(n) for j in range(m)))
    got = {}
    for _, i, j in pairs:
        if i not in got and j not in got.values():
            got[i] = j
    return tuple(got[i] for i in range(n))


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def show(v):
    if v is None:
        return "null"
    if is_num(v):
        if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
            return str(int(v))
        s = repr(v)
        if "e" in s:  # 1e-07 here is 1e-7 everywhere else
            mant, exp = s.split("e")
            s = f"{mant}e{exp[0]}{exp[1:].lstrip('0')}"
        return s
    return str(v)


def show_row(row):
    return "(" + ", ".join(show(v) for v in row) + ")"


def first_out_of_order(T, P, cols, opt):
    for i, (a, b) in enumerate(zip(T, P)):
        if not all(same(a[c], b[c], opt) for c in cols):
            return i
    return -1


def compare(trusted, candidate, opt=None):
    opt = opt or Options()
    tcols, ccols = list(trusted[0]), list(candidate[0])
    T = [tuple(norm(v, opt) for v in r) for r in trusted[1]]
    C = [tuple(norm(v, opt) for v in r) for r in candidate[1]]
    n, m = len(tcols), len(ccols)
    order_cols = list(opt.order_by) if opt.order_by is not None else list(range(n))

    sim = [[alike([r[i] for r in T], [r[j] for r in C], opt) for j in range(m)] for i in range(n)]

    if m < n or (m > n and not opt.allow_extra_columns):
        reason = f"returned {plural(m, 'column')}, the trusted query returns {n}"
        detail = {}
        if m > n and len(T) == len(C):
            for p in exact_assignments(sim, n, m, len(T)):
                missing, extra, _ = match_rows(T, project(C, p), opt)
                if not missing and not extra:
                    spare = [j for j in range(m) if j not in p]
                    reason += "; the rows match once " + ", ".join(str(ccols[j]) for j in spare) + " is ignored"
                    detail = {"mapping": list(p), "spare": spare}
                    break
        return Verdict("wrong_shape", reason, detail)

    if T and not C:
        return Verdict("empty_result", f"returned no rows, the trusted query returns {len(T)}", {"missing": list(range(len(T)))})

    # Look for a way of lining the columns up that makes the rows equal.
    if len(T) == len(C):
        unordered = None
        for p in exact_assignments(sim, n, m, len(T)):
            P = project(C, p)
            missing, extra, close = match_rows(T, P, opt)
            if missing or extra:
                continue
            at = first_out_of_order(T, P, order_cols if opt.ordered else range(n), opt)
            if opt.ordered and at >= 0:
                unordered = unordered or (p, at)
                continue
            notes = []
            if at >= 0:
                notes.append("in another order")
            if list(p) != list(range(n)):
                notes.append("with the columns in another order")
            if close:
                notes.append("within rounding")
            return Verdict("match", ", ".join(["same rows"] + notes), {"mapping": list(p)})
        if unordered:
            p, at = unordered
            return Verdict("wrong_order", f"same rows, but not in the order the question asks for (row {at + 1} is the first out of place)",
                           {"mapping": list(p), "row": at})

    p = best_assignment(sim, n, m)
    P = project(C, p)
    missing, extra, _ = match_rows(T, P, opt)
    detail = {"mapping": list(p), "missing": missing, "extra": extra}

    # Rows that are equal form a class. A bad join repeats every class the same number of
    # times; a stray DISTINCT leaves one of each.
    reps, of_key, t_count = [], {}, []

    def class_of(row, add):
        k = rowkey(row)
        if k in of_key:
            return of_key[k]
        for c, rep in enumerate(reps):
            if same_row(rep, row, opt):
                of_key[k] = c
                return c
        if not add:
            return -1
        reps.append(row)
        t_count.append(0)
        of_key[k] = len(reps) - 1
        return of_key[k]

    for row in T:
        t_count[class_of(row, True)] += 1
    c_count, strangers = [0] * len(reps), False
    for row in P:
        c = class_of(row, False)
        if c < 0:
            strangers = True
            break
        c_count[c] += 1
    if T and not strangers:
        if len(P) > len(T) and len(P) % len(T) == 0:
            k = len(P) // len(T)
            if all(c == k * t for c, t in zip(c_count, t_count)):
                return Verdict("fan_out", f"every row appears {k} times: a join is multiplying the rows", {**detail, "factor": k})
        if len(P) < len(T) and all(c == 1 for c in c_count):
            return Verdict("collapsed_duplicates",
                           f"repeated rows have been collapsed: {plural(len(P), 'row')} where there should be {len(T)} "
                           "(a DISTINCT or GROUP BY that should not be there)", detail)

    # Same rows but for one or two columns: name the columns.
    if missing and len(missing) == len(extra):
        M, E = [T[i] for i in missing], [P[j] for j in extra]
        if n == 1 and len(T) == 1:
            return Verdict("wrong_values", f"the value should be {show(M[0][0])}, not {show(E[0][0])}",
                           {**detail, "columns": [0], "cells": [[extra[0], p[0]]]})
        for size in (1, 2):
            if n - size < 1:
                break
            for bad in combinations(range(n), size):
                keep = [c for c in range(n) if c not in bad]
                Mk, Ek = project(M, keep), project(E, keep)
                gone, spare, _ = match_rows(Mk, Ek, opt)
                if gone or spare:
                    continue
                used, cells, example = set(), [], ""
                for a, mk in enumerate(Mk):
                    b = next((b for b, ek in enumerate(Ek) if b not in used and same_row(mk, ek, opt)), None)
                    if b is None:
                        break
                    used.add(b)
                    off = [c for c in bad if not same(M[a][c], E[b][c], opt)]
                    cells += [[extra[b], p[c]] for c in off]
                    if off and not example:
                        example = f"{', '.join(show(v) for v in mk)} should be {show(M[a][off[0]])}, not {show(E[b][off[0]])}"
                if len(used) < len(Mk) or not example:
                    continue
                names = " and ".join(str(tcols[c]) for c in bad)
                return Verdict("wrong_values",
                               f"wrong values in {'column' if size == 1 else 'columns'} {names}: "
                               f"{len(M)} of {plural(len(T), 'row')} differ, for example {example}",
                               {**detail, "columns": list(bad), "cells": cells})

    some = lambda rows, idx: ", ".join(show_row(rows[i]) for i in idx[:EXAMPLES])
    if missing and extra:
        return Verdict("wrong_rows",
                       f"{plural(len(missing), 'row')} missing and {plural(len(extra), 'row')} that should not be there, "
                       f"for example missing {some(T, missing)} and extra {some(P, extra)}", detail)
    if missing:
        return Verdict("missing_rows", f"{plural(len(missing), 'row')} missing, for example {some(T, missing)}", detail)
    return Verdict("extra_rows", f"{plural(len(extra), 'row')} too many, for example {some(P, extra)}", detail)
