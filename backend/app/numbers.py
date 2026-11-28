"""Hinglish number normalisation.

"dedh sau" -> 150, "dhai sau" -> 250, "pachas" -> 50, "do sau pachas" -> 250,
"saade teen sau" -> 350, "ek hazaar do sau" -> 1200, "₹1,200" -> 1200,
"2k" -> 2000, "5 sau" -> 500. Devanagari input is transliterated first.
"""
import re

from .translit import transliterate

UNITS = {
    "ek": 1, "ik": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "chār": 4,
    "paanch": 5, "panch": 5, "paach": 5, "panj": 5, "chhe": 6, "chhah": 6, "chah": 6, "che": 6, "chheh": 6,
    "saat": 7, "sat": 7, "aath": 8, "ath": 8, "aat": 8, "nau": 9, "das": 10, "dus": 10,
    "gyarah": 11, "gyara": 11, "barah": 12, "bara": 12, "baarah": 12, "terah": 13, "tera": 13,
    "chaudah": 14, "chauda": 14, "pandrah": 15, "pandra": 15, "solah": 16, "sola": 16,
    "satrah": 17, "satra": 17, "atharah": 18, "athara": 18, "unnis": 19, "unees": 19, "unis": 19,
    "bees": 20, "bis": 20, "ikkis": 21, "bais": 22, "teis": 23, "tes": 23, "chaubis": 24, "chobis": 24,
    "pachis": 25, "pachchis": 25, "pachees": 25, "chhabbis": 26, "sattais": 27, "satais": 27,
    "athais": 28, "atthais": 28, "untis": 29, "tees": 30, "pachpan": 55,
    "paintis": 35, "paitis": 35, "chalis": 40, "chalees": 40, "paintalis": 45, "paitalis": 45,
    "pachas": 50, "pachaas": 50, "pachaas": 50, "saath": 60, "sath": 60, "pachhattar": 75, "pachattar": 75,
    "sattar": 70, "assi": 80, "asi": 80, "nabbe": 90, "nabbey": 90,
}
# words that also mean something else in Hindi/English ("de do", "saath mein", "so")
AMBIGUOUS = {"do", "ek", "ik", "saath", "sath", "sat", "tin", "bis", "che", "chah", "aat", "tes", "tera", "bara", "sola", "asi"}
MULTIPLIERS = {
    "sau": 100, "so": 100, "sao": 100, "hundred": 100,
    "hazaar": 1000, "hazar": 1000, "hajar": 1000, "hajaar": 1000, "hazzar": 1000, "thousand": 1000,
    "lakh": 100000, "lac": 100000, "lakhs": 100000,
}
# prefix fractions:  dedh/dhai take a multiplier directly; saade/sava/paune modify the next unit
DIRECT_FRACTIONS = {"dedh": 1.5, "derh": 1.5, "dedd": 1.5, "dhai": 2.5, "dhaai": 2.5, "dhaee": 2.5, "adhai": 2.5}
MODIFIERS = {"saade": 0.5, "sade": 0.5, "sarhe": 0.5, "sadhe": 0.5, "saadhe": 0.5,
             "sava": 0.25, "sawa": 0.25, "paune": -0.25, "pone": -0.25}
RUPEE_WORDS = {
    "rupaye", "rupaiye", "rupay", "rupees", "rupee", "rs", "rupe", "rupya", "rupiya", "rupaya",
    "rupae", "ruppe", "rupye", "rupaiya", "rupiye", "rupiyaa", "inr", "rupaye.",
}


def _is_num(tok: str) -> bool:
    return bool(re.fullmatch(r"\d+(?:\.\d+)?", tok))


def _numberish(tok: str) -> bool:
    return _is_num(tok) or tok in UNITS or tok in MULTIPLIERS or tok in DIRECT_FRACTIONS or tok in MODIFIERS


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def _parse_span(toks: list[str], i: int):
    """Try to read a number starting at toks[i]. Returns (value, next_index) or None."""
    n = len(toks)
    first = toks[i]
    nxt = toks[i + 1] if i + 1 < n else ""
    # ambiguous starters only count when followed by a multiplier / rupee word / number word
    if first in AMBIGUOUS and not (nxt in MULTIPLIERS or nxt in RUPEE_WORDS or nxt in UNITS):
        return None
    if first in ("so", "sao") :  # "so" alone is English; only valid after a number
        return None
    if first in MULTIPLIERS and first not in ("sau", "hazaar", "hazar", "hajar", "lakh"):
        return None

    total = 0.0
    current: float | None = None
    last = None  # "unit" | "mult"
    j = i
    while j < n:
        t = toks[j]
        nt = toks[j + 1] if j + 1 < n else ""
        if t in DIRECT_FRACTIONS:
            if last == "unit":
                break
            frac = DIRECT_FRACTIONS[t]
            if nt in MULTIPLIERS:
                m = MULTIPLIERS[nt]
                if m >= 1000:
                    total += frac * m
                    current = 0
                else:
                    current = (current or 0) + frac * m
                last = "mult"
                j += 2
                continue
            current = (current or 0) + frac
            last = "unit"
            j += 1
            continue
        if t in MODIFIERS and (nt in UNITS or _is_num(nt)):
            if last == "unit":
                break
            base = UNITS.get(nt) if nt in UNITS else float(nt)
            val = base + MODIFIERS[t]
            nnt = toks[j + 2] if j + 2 < n else ""
            if nnt in MULTIPLIERS:
                m = MULTIPLIERS[nnt]
                if m >= 1000:
                    total += val * m
                    current = 0
                else:
                    current = (current or 0) + val * m
                last = "mult"
                j += 3
            else:
                current = (current or 0) + val
                last = "unit"
                j += 2
            continue
        if t in UNITS or _is_num(t):
            if last == "unit":
                break
            if t in AMBIGUOUS and last is None and not (nt in MULTIPLIERS or nt in RUPEE_WORDS or nt in UNITS):
                break
            val = UNITS[t] if t in UNITS else float(t)
            current = (current or 0) + val
            last = "unit"
            j += 1
            continue
        if t in MULTIPLIERS:
            if t in ("so", "sao") and last != "unit":
                break
            m = MULTIPLIERS[t]
            if m >= 1000:
                total += (current if current else 1) * m
                current = 0
            else:
                current = (current if current else 1) * m
            last = "mult"
            j += 1
            continue
        break
    if j == i:
        return None
    value = total + (current or 0)
    if value <= 0:
        return None
    return value, j


def normalize_text(text: str) -> str:
    """Lower-case, transliterate Devanagari, and turn spoken numbers into digits."""
    if not text:
        return ""
    t = transliterate(text).lower()
    t = t.replace("₹", " rs ")
    t = re.sub(r"(\d),(\d)", r"\1\2", t)            # 1,200 -> 1200
    t = re.sub(r"(\d)\s*k\b", r"\g<1>000", t)         # 2k -> 2000
    t = re.sub(r"(\d+)\s*(rs|rupaye|rupees|rupay)\b", r"\1 \2", t)
    t = re.sub(r"\b(rs)\.?(\d)", r"\1 \2", t)         # rs.180 -> rs 180
    toks = re.findall(r"\d+(?:\.\d+)?|[a-zऀ-ॿ]+|[^\sa-z\d]", t)
    out: list[str] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if _numberish(tok):
            res = _parse_span(toks, i)
            if res:
                val, i = res
                out.append(_fmt(val))
                continue
        out.append(tok)
        i += 1
    s = " ".join(out)
    s = re.sub(r"\s+([,.?!])", r"\1", s)
    return s


def extract_numbers(norm_text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", norm_text)]


def first_number(text: str) -> float | None:
    nums = extract_numbers(normalize_text(text))
    return nums[0] if nums else None
