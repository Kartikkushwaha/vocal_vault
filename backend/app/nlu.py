"""Intent parsing: LLM first (Groq / any OpenAI-compatible API), rule-based fallback.

Output shape (both paths):
{
  "intents": [
     {"type": "add_credit",  "customer": "Sharma ji", "amount": 180},
     {"type": "add_payment", "customer": "Gupta ji",  "amount": 500},
     {"type": "add_restock", "items": ["Amul Butter", "Tata Namak"]},
     {"type": "balance_query", "customer": "Sharma ji"},
     {"type": "send_reminder", "customer": "Sharma ji"},
     {"type": "undo"}, {"type": "correct_amount", "new_amount": 280},
     {"type": "summary"}, {"type": "restock_list"},
     {"type": "confirm_yes"}, {"type": "confirm_no"}, {"type": "unknown"}
  ],
  "confidence": 0.0-1.0,
  "source": "llm" | "rules"
}
"""
import json
import logging
import re

from .config import settings
from .numbers import extract_numbers, normalize_text

log = logging.getLogger("vocalvault.nlu")

INTENT_TYPES = {
    "add_credit", "add_payment", "add_restock", "balance_query", "send_reminder",
    "undo", "correct_amount", "summary", "restock_list", "confirm_yes", "confirm_no", "unknown",
}

WAKE_RE = re.compile(r"^\s*(?:hey\s+|ok\s+)?(?:vocal|vokal|local|focal)\s*(?:vault|volt|wall|walt|bolt|vaalt|valt)\b[\s,.:]*", re.I)

# ---------------------------------------------------------------- keywords --
UNDO_KW = ["galat", "galti", "undo", "cancel", "hata do", "hatao", "hata de", "mita do", "mitao", "mita de", "wapas le", "wapas lo"]
SUMMARY_KW = ["hisaab", "hisab", "hesab", "hishab", "summary", "aaj ka total", "aj ka total", "din ka total", "aaj kitna", "aj kitna"]
RESTOCK_LIST_KW = ["restock list", "list sunao", "list batao", "list suna", "list bata", "saman list", "samaan list", "saaman list",
                   "kya kya khatam", "order list", "restock sunao", "restock batao"]
REMINDER_KW = ["reminder", "yaad dila", "yad dila", "message bhej", "msg bhej", "whatsapp kar", "tagada", "takaza"]
RESTOCK_KW = ["khatam", "khatm", "khtm", "khattam", "khatama", "khatma", "nahi hai", "nahin hai", "nhi hai", "khali", "out of stock", "stock out",
              "mangwa", "mangva", "mangana", "manga lo", "mangao", "order kar", "order karna", "restock", "lana hai", "laana hai", "chahiye", "finish"]
STRONG_PAYMENT_KW = ["jama", "jma", "wapas", "vapas", "lauta", "chuka", "paid", "payment", "received", "mil gaye", "mil gaya", "aa gaye",
                     "bhar diye", "bhar diya", "pay kiya", "pay kar diya", "pay kiye", "online kiya", "gpay", "phonepe", "paytm"]
WEAK_PAYMENT_KW = ["de diye", "de diya", "de die", "de gaye", "de gaya", "de gye", "diye", "diya", "die", "dediye", "dediya"]
CREDIT_KW = ["udhaar", "udhar", "udaar", "udhari", "udhaari", "udhara", "likh", "baaki", "baki", "bakaya", "credit", "khate", "khata",
             "chadha", "chadhao", "charha", "jod do", "jod de", "add kar"]
BALANCE_Q_KW = ["kitna", "kitne", "kitni", "balance", "kya hai", "batao", "bataiye", "bata do"]
YES_WORDS = {"haan", "han", "ha", "haa", "haanji", "hanji", "yes", "yeah", "bhejo", "bhej", "ok", "okay", "theek", "thik", "zaroor", "jarur", "bilkul", "kardo", "send"}
NO_WORDS = {"nahi", "nahin", "nhi", "na", "no", "mat", "rehne", "rahne", "abhi", "baad"}

STOP_WORDS = {
    "ke", "ka", "ki", "ko", "ne", "se", "kaa", "kee", "mein", "me", "main", "par", "pe", "wala", "wale", "wali",
    "likh", "likho", "likhna", "likhiye", "likhdo", "likhde", "de", "do", "dena", "dijiye", "diye", "diya", "die", "dediye", "dediya",
    "kar", "karo", "kardo", "karde", "kariye", "karna", "ho", "hua", "hue", "gaya", "gaye", "gayi", "gye", "gya", "hai", "hain", "tha", "the",
    "khate", "khata", "account", "udhaar", "udhar", "udaar", "udhari", "udhaari", "baaki", "baki", "bakaya", "jama", "jma", "credit",
    "payment", "paid", "wapas", "vapas", "lauta", "lautaye", "lautaya", "chukaye", "chukaya", "total", "aaj", "aj", "abhi", "please", "plz", "zara",
    "add", "jod", "chadha", "chadhao", "rupaye", "rupaiye", "rupay", "rupees", "rupee", "rs", "rupe", "rupya", "rupiya", "rupaya", "rupae",
    "ruppe", "rupye", "rupaiya", "rupiye", "inr", "aur", "and", "or", "bhi", "toh", "to", "ji_", "mil", "aa", "bhar", "online", "kiya", "kiye",
    "kitna", "kitne", "kitni", "balance", "kya", "batao", "bataiye", "bata", "reminder", "message", "msg", "bhejo", "bhej", "whatsapp",
    "yaad", "dila", "dilao", "tagada", "vocal", "vault", "rupaye.", "sau", "hazaar",
}
ITEM_FILLERS = {"ho", "gaya", "gayi", "gaye", "gya", "gyi", "hai", "hain", "bhi", "sab", "saara", "sara", "stock", "ka", "ki", "ke",
                "wala", "wali", "wale", "pura", "poora", "abhi", "toh", "to", "mera", "hamara", "list", "mein", "me", "add", "karo", "kar", "do"}


def strip_wake(text: str) -> tuple[str, bool]:
    m = WAKE_RE.match(text or "")
    if m:
        return text[m.end():].strip(), True
    return text, False


def _has(text: str, kws) -> bool:
    return any(re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", text) for k in kws)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text)


def _title(s: str) -> str:
    return " ".join(w if (w.isupper() or w in ("ji", "jee")) else (w[:1].upper() + w[1:]) for w in s.split())


def extract_name(clause: str) -> str | None:
    toks = _words(clause)
    name: list[str] = []
    for tok in toks:
        if re.fullmatch(r"\d+(?:\.\d+)?", tok) or tok in STOP_WORDS:
            if name:
                break
            continue
        name.append(tok)
    if not name:
        return None
    if len(name) == 1 and name[0] in {"ji", "bhai", "sahab"}:
        return None
    return _title(" ".join(name))


def _extract_items(clause: str) -> list[str]:
    c = clause
    for kw in sorted(RESTOCK_KW, key=len, reverse=True):
        c = re.sub(r"(?<![a-z])" + re.escape(kw) + r"[a-z]*", " ", c)
    toks = [t for t in re.findall(r"[a-z0-9\-]+", c)]
    while toks and toks[-1] in ITEM_FILLERS:
        toks.pop()
    while toks and toks[0] in ITEM_FILLERS:
        toks.pop(0)
    return [_title(" ".join(toks))] if toks else []


def rule_parse(norm: str) -> dict:
    """Deterministic fallback parser. `norm` must come from normalize_text()."""
    text = " " + norm.strip(" .!?") + " "
    words = set(_words(text))
    nums = extract_numbers(text)

    # 1) corrections: "180 nahi 280", "galat hai 280 karo"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:nahi|nahin|nhi|not|na)\s*,?\s*(\d+(?:\.\d+)?)", text)
    if m:
        return {"intents": [{"type": "correct_amount", "new_amount": float(m.group(2))}], "confidence": 0.85}
    if _has(text, UNDO_KW):
        if nums:
            return {"intents": [{"type": "correct_amount", "new_amount": nums[-1]}], "confidence": 0.8}
        return {"intents": [{"type": "undo"}], "confidence": 0.9}

    # 2) whole-utterance queries
    if _has(text, RESTOCK_LIST_KW):
        return {"intents": [{"type": "restock_list"}], "confidence": 0.85}
    if _has(text, SUMMARY_KW) and not nums:
        return {"intents": [{"type": "summary"}], "confidence": 0.85}

    # 3) short yes / no
    if len(words) <= 4 and not nums:
        if words & NO_WORDS and not _has(text, RESTOCK_KW):
            return {"intents": [{"type": "confirm_no"}], "confidence": 0.8}
        if words & YES_WORDS:
            return {"intents": [{"type": "confirm_yes"}], "confidence": 0.8}

    # 4) multi-intent sentence: split into clauses
    clauses = [c.strip() for c in re.split(r"\s*(?:,|;|\baur\b|\band\b|\bphir\b|\btatha\b|\bor\b|\bevam\b)\s*", text) if c.strip()]
    intents: list[dict] = []
    orphans: list[str] = []
    last_customer = None
    for c in clauses:
        cnums = extract_numbers(c)
        if _has(c, REMINDER_KW):
            name = extract_name(c) or last_customer
            intents.append({"type": "send_reminder", "customer": name})
            continue
        if _has(c, RESTOCK_KW) and not (cnums and (_has(c, CREDIT_KW) or _has(c, STRONG_PAYMENT_KW))):
            items = [i for o in orphans for i in _extract_items(o)] + _extract_items(c)
            orphans = []
            if items:
                intents.append({"type": "add_restock", "items": items})
            continue
        is_payment = _has(c, STRONG_PAYMENT_KW) or (
            not _has(c, ["udhaar", "udhar", "udaar", "udhari", "likh"]) and _has(c, WEAK_PAYMENT_KW) and " ne " in f" {c} "
        )
        is_credit = not is_payment and (_has(c, CREDIT_KW) or bool(cnums))
        if not cnums and _has(c, BALANCE_Q_KW) and extract_name(c):
            intents.append({"type": "balance_query", "customer": extract_name(c)})
            continue
        if is_payment or is_credit:
            name = extract_name(c) or last_customer
            last_customer = name or last_customer
            intents.append({
                "type": "add_payment" if is_payment else "add_credit",
                "customer": name,
                "amount": cnums[0] if cnums else None,
            })
            continue
        orphans.append(c)

    if not intents:
        return {"intents": [{"type": "unknown"}], "confidence": 0.3}
    return {"intents": intents, "confidence": 0.8}


# -------------------------------------------------------------------- LLM --
SYSTEM_PROMPT = """You are the intent parser for "Vocal Vault", a voice ledger used by Indian kirana shopkeepers.
Input is speech-to-text of rapid, code-mixed Hinglish (Roman or Devanagari, possibly noisy). Regional accents from UP, Bihar,
Rajasthan, Punjab, Maharashtra. Shop words: udhaar/udhar/baaki/likh do = credit given to customer; jama/de diye/wapas/chuka diye =
payment received from customer; khatam/khatm/nahi hai/mangwana hai = item out of stock -> restock; pauva, dabba, packet are units.
Hindi numbers: sau=100, dedh sau=150, dhai sau=250, saade teen sau=350, pachas=50, hazaar=1000.

Return ONLY a JSON object:
{"intents":[...], "confidence": number 0-1 (how sure you are the transcript is a clear, complete shop command)}

Intent objects (one sentence may contain several, keep spoken order):
- {"type":"add_credit","customer":"<name as spoken, Roman script, keep honorific like ji>","amount":<number|null>}
- {"type":"add_payment","customer":"<name>","amount":<number|null>}
- {"type":"add_restock","items":["<Brand Item in Title Case, Roman script>", ...]}
- {"type":"balance_query","customer":"<name>"}            e.g. "Sharma ji ka kitna baaki hai"
- {"type":"send_reminder","customer":"<name>"}            e.g. "Gupta ji ko reminder bhejo"
- {"type":"undo"}                                         "galat hai", "undo", "cancel karo", "hata do"
- {"type":"correct_amount","new_amount":<number>}         "180 nahi 280", "galat, 280 likho"
- {"type":"summary"}                                      "aaj ka hisaab batao"
- {"type":"restock_list"}                                 "restock list sunao"
- {"type":"confirm_yes"} / {"type":"confirm_no"}          short replies: "haan bhejo" / "nahi abhi nahi"
- {"type":"unknown"}                                      chatter, not a command

Rules: amount must be a plain number (no commas) or null if not spoken. Never invent names or amounts.
"X ne 500 de diye" = add_payment. "X ko 500 diye" or "X ke 500 likh do" = add_credit.
If the customer name is missing, use null. Transliterate Devanagari names to Roman (शर्मा जी -> Sharma ji).
Prefer a name from KNOWN CUSTOMERS when it clearly refers to the same person, otherwise keep the spoken name.

Example: "Sharma ji ke 180 rupaye udhaar likh de, aur Amul butter aur Tata Namak khatam ho gaya"
-> {"intents":[{"type":"add_credit","customer":"Sharma ji","amount":180},{"type":"add_restock","items":["Amul Butter","Tata Namak"]}],"confidence":0.95}
Example: "Gupta ji ne dedh sau jama kiye" -> {"intents":[{"type":"add_payment","customer":"Gupta ji","amount":150}],"confidence":0.93}
Example: "bhaiya do kilo aata dena" -> {"intents":[{"type":"unknown"}],"confidence":0.4}
"""


def llm_parse(raw: str, norm: str, known_customers: list[str]) -> dict | None:
    if not settings.LLM_API_KEY:
        return None
    try:
        import httpx

        user = (
            f"KNOWN CUSTOMERS: {', '.join(known_customers[:80]) or '(none)'}\n"
            f"TRANSCRIPT: {raw}\n"
            f"NORMALISED (numbers converted): {norm}"
        )
        r = httpx.post(
            f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
            json={
                "model": settings.LLM_MODEL,
                "temperature": 0,
                "max_tokens": 400,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
            },
            timeout=8.0,
        )
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        return _clean(json.loads(content))
    except Exception as e:  # network, quota, bad JSON -> fall back to rules
        log.warning("LLM parse failed, using rules: %s", e)
        return None


def _to_amount(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v) if v > 0 else None
    nums = extract_numbers(normalize_text(str(v)))
    return nums[0] if nums else None


def _clean(data: dict) -> dict:
    intents = []
    for it in data.get("intents") or []:
        if not isinstance(it, dict):
            continue
        t = it.get("type")
        if t not in INTENT_TYPES:
            continue
        c = {"type": t}
        if t in ("add_credit", "add_payment", "balance_query", "send_reminder"):
            name = (it.get("customer") or "").strip()
            c["customer"] = name or None
        if t in ("add_credit", "add_payment"):
            c["amount"] = _to_amount(it.get("amount"))
        if t == "correct_amount":
            c["new_amount"] = _to_amount(it.get("new_amount"))
            if not c["new_amount"]:
                continue
        if t == "add_restock":
            items = [str(x).strip() for x in it.get("items") or [] if str(x).strip()]
            if not items:
                continue
            c["items"] = items
        intents.append(c)
    try:
        conf = float(data.get("confidence", 0.8))
    except (TypeError, ValueError):
        conf = 0.8
    return {"intents": intents or [{"type": "unknown"}], "confidence": conf}


def parse(raw: str, norm: str, known_customers: list[str] | None = None) -> dict:
    res = llm_parse(raw, norm, known_customers or [])
    if res is not None:
        res["source"] = "llm"
        return res
    res = rule_parse(norm)
    res["source"] = "rules"
    return res
