"""Customer name matching with PostgreSQL pg_trgm (+ ILIKE)."""
import difflib
import re

from .numbers import normalize_text

HONORIFICS = {"ji", "jee", "bhai", "bhaiya", "bhaisahab", "sahab", "saab", "sahib", "uncle", "aunty", "anty", "didi", "bhabhi",
              "mr", "mrs", "shri", "shrimati", "seth", "babu", "madam", "mam", "sir", "chacha", "chachi", "mausi", "dada", "dadi", "wale", "wala"}


def core_name(name: str) -> str:
    toks = re.findall(r"[a-z0-9]+", normalize_text(name or ""))
    core = [t for t in toks if t not in HONORIFICS]
    return " ".join(core or toks)


def match_customer(cur, spoken: str) -> dict:
    """Returns {"kind": "one"|"many"|"none", "customer": row?, "options": [rows]}"""
    q = core_name(spoken)
    if not q:
        return {"kind": "none", "options": []}
    cur.execute(
        """
        SELECT id, name, phone, balance,
               GREATEST(similarity(lower(name), %(q)s), word_similarity(%(q)s, lower(name))) AS score
        FROM customers
        WHERE lower(name) %% %(q)s
           OR %(q)s <%% lower(name)
           OR lower(name) ILIKE %(like)s
        ORDER BY score DESC, updated_at DESC
        LIMIT 8
        """,
        {"q": q, "like": f"%{q}%"},
    )
    rows = cur.fetchall()
    if not rows:
        return {"kind": "none", "options": []}

    # 1) exact match once honorifics are stripped ("Sharma" == "Sharma ji")
    exact = [r for r in rows if core_name(r["name"]) == q]
    if len(exact) == 1:
        return {"kind": "one", "customer": exact[0], "options": []}
    if len(exact) > 1:
        return {"kind": "many", "options": exact[:3]}

    # 2) every spoken word appears in the name -> could be several ("Ramesh")
    q_tokens = set(q.split())
    contains = [r for r in rows if q_tokens <= set(core_name(r["name"]).split())]
    if len(contains) == 1:
        return {"kind": "one", "customer": contains[0], "options": []}
    if len(contains) > 1:
        return {"kind": "many", "options": contains[:3]}

    # 3) fuzzy: accept the top hit only if it is clearly ahead
    top = rows[0]
    second = rows[1]["score"] if len(rows) > 1 else 0
    if float(top["score"]) >= 0.45 and float(top["score"]) - float(second) >= 0.12:
        return {"kind": "one", "customer": top, "options": []}
    close = [r for r in rows if float(r["score"]) >= 0.35]
    if len(close) >= 2:
        return {"kind": "many", "options": close[:3]}
    if float(top["score"]) >= 0.35:
        return {"kind": "one", "customer": top, "options": []}
    return {"kind": "none", "options": []}


def distinguishing_labels(options: list[dict], spoken: str) -> list[str]:
    """For "Ramesh Sharma"/"Ramesh Verma" asked as "Ramesh" -> ["Sharma", "Verma"]."""
    q = set(core_name(spoken).split())
    labels = []
    for o in options:
        rest = [w for w in o["name"].split() if w.lower() not in q and w.lower() not in HONORIFICS]
        labels.append(" ".join(rest) if rest else o["name"])
    return labels


def _phon(s: str) -> str:
    s = s.replace("w", "v").replace("ee", "i").replace("oo", "u").replace("aa", "a").replace("e", "a").replace("z", "j")
    return re.sub(r"(.)\1+", r"\1", s)


def _sim(a: str, b: str) -> float:
    return max(difflib.SequenceMatcher(None, a, b).ratio(), difflib.SequenceMatcher(None, _phon(a), _phon(b)).ratio())


def pick_option(answer: str, options: list[dict]) -> dict | None:
    """Pick one of the offered customers from a short spoken reply ("Sharma wale")."""
    a = normalize_text(answer)
    a_tokens = set(re.findall(r"[a-z0-9]+", a))
    if re.search(r"\b(pehla|pehle|pahla|first|ek|1)\b", a) and options:
        return options[0]
    if re.search(r"\b(dusra|doosra|dusre|second|2)\b", a) and len(options) > 1:
        return options[1]
    best, best_score = None, 0.0
    for o in options:
        name_tokens = [t for t in core_name(o["name"]).split()]
        for t in name_tokens:
            for at in a_tokens:
                s = _sim(t, at)
                if s > best_score:
                    best, best_score = o, s
    # tie-break: ignore tokens shared by all options (e.g. "ramesh")
    shared = set.intersection(*[set(core_name(o["name"]).split()) for o in options]) if options else set()
    scores = []
    for o in options:
        uniq = [t for t in core_name(o["name"]).split() if t not in shared] or core_name(o["name"]).split()
        s = max((_sim(t, at) for t in uniq for at in a_tokens), default=0)
        scores.append((s, o))
    scores.sort(key=lambda x: x[0], reverse=True)
    if scores and scores[0][0] >= 0.6 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= 0.1):
        return scores[0][1]
    return best if best_score >= 0.85 and len(options) == 1 else None
