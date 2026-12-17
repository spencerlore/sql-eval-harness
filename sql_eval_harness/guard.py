# Decides whether a piece of SQL is one read-only statement, before anything runs it.
# The database is opened read-only as well; this is the check that gives a clear reason.
import re

WRITES = {"INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "CREATE", "ALTER", "TRUNCATE", "ATTACH", "DETACH",
          "PRAGMA", "VACUUM", "REINDEX", "COPY", "GRANT", "REVOKE", "INSTALL", "EXPORT"}
CLOSERS = {"'": "'", '"': '"', "`": "`", "[": "]"}
FENCE = re.compile(r"```[A-Za-z]*[ \t]*\r?\n(.*?)```", re.S)


def unfence(text):
    """Models like to wrap SQL in a code block. Take what is inside the first one."""
    m = FENCE.search(text)
    return (m.group(1) if m else text).strip()


def tokens(sql):
    """Words and punctuation outside strings, quoted names and comments, as (kind, text).
    A string or a quoted name comes back as one token, so nothing inside it is read as SQL."""
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch.isspace():
            i += 1
        elif sql.startswith("--", i):
            end = sql.find("\n", i)
            i = n if end < 0 else end + 1
        elif sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            i = n if end < 0 else end + 2
        elif ch in CLOSERS:
            close, j = CLOSERS[ch], i + 1
            while j < n:
                if sql[j] == close:
                    if close != "]" and sql.startswith(close, j + 1):  # a doubled quote is the quote itself
                        j += 2
                        continue
                    break
                j += 1
            yield ("string" if ch == "'" else "name"), sql[i:j + 1]
            i = j + 1
        elif ch.isalpha() or ch == "_":
            j = i + 1
            while j < n and (sql[j].isalnum() or sql[j] in "_$"):
                j += 1
            yield "word", sql[i:j]
            i = j
        else:
            yield "punct", ch
            i += 1


def check(sql):
    """Returns (sql without a trailing semicolon, None) or (None, why it was refused)."""
    toks = list(tokens(sql))
    while toks and toks[-1] == ("punct", ";"):
        toks.pop()
    if not toks:
        return None, "no SQL in the answer"
    if ("punct", ";") in toks:
        return None, "more than one statement"
    first = toks[0][1].upper() if toks[0][0] == "word" else toks[0][1]
    if first not in ("SELECT", "WITH"):
        return None, f"starts with {first}, not SELECT or WITH"
    for n, (kind, text) in enumerate(toks):
        if kind != "word":
            continue
        word = text.upper()
        # replace() is a function. REPLACE INTO is a write.
        if word in WRITES or (word == "REPLACE" and toks[n + 1:n + 2] != [("punct", "(")]):
            return None, f"contains {word}"
    return sql.strip().rstrip(";").rstrip(), None
