# Reads the cases file: one question and one trusted query per case.
import tomllib
from dataclasses import dataclass
from pathlib import Path

KEYS = {"id", "question", "sql", "category", "ordered", "tolerance", "allow_extra_columns", "loose_text"}


class ConfigError(Exception):
    pass


@dataclass
class Case:
    id: str
    question: str
    sql: str
    category: str = "other"
    ordered: object = False          # true, or a list of trusted column names the order is judged on
    tolerance: float = 1e-6
    allow_extra_columns: bool = False
    loose_text: bool = False


def load(path):
    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: {e}")
    cases, seen = [], set()
    for n, entry in enumerate(doc.get("case", []), 1):
        name = entry.get("id")
        if not isinstance(name, str) or not name:
            raise ConfigError(f"case {n} has no id")
        if name in seen:
            raise ConfigError(f"two cases are called {name!r}")
        seen.add(name)
        extra = set(entry) - KEYS
        if extra:
            raise ConfigError(f"{name}: unknown key {', '.join(sorted(extra))}")
        for must in ("question", "sql"):
            if not isinstance(entry.get(must), str) or not entry[must].strip():
                raise ConfigError(f"{name}: needs {must}")
        ordered = entry.get("ordered", False)
        if not isinstance(ordered, bool) and not (isinstance(ordered, list) and ordered and all(isinstance(c, str) for c in ordered)):
            raise ConfigError(f"{name}: ordered is true, false or a list of column names")
        tol = entry.get("tolerance", 1e-6)
        if isinstance(tol, bool) or not isinstance(tol, (int, float)) or tol < 0:
            raise ConfigError(f"{name}: tolerance should be a number, zero or more")
        cases.append(Case(name, entry["question"].strip(), entry["sql"].strip(), str(entry.get("category", "other")),
                          ordered, float(tol), bool(entry.get("allow_extra_columns", False)), bool(entry.get("loose_text", False))))
    if not cases:
        raise ConfigError(f"{path}: no [[case]] entries")
    db = doc.get("database")
    return (Path(path).parent / db if db else None), cases
