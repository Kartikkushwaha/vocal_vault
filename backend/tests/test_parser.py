"""Offline tests for the Hinglish number normaliser and rule-based parser (no DB / API keys needed).

Run from backend/:   python -m tests.test_parser
"""
from app.nlu import rule_parse, strip_wake
from app.numbers import normalize_text

CASES = [
    ("Sharma ji ke 180 rupaye udhaar likh de, aur Amul butter aur Tata Namak khatam ho gaya",
     [("add_credit", "Sharma ji", 180), ("add_restock", ["Amul Butter", "Tata Namak"])]),
    ("Sharma ji ne 500 rupaye de diye", [("add_payment", "Sharma ji", 500)]),
    ("Gupta ji ke dedh sau likh do", [("add_credit", "Gupta ji", 150)]),
    ("Verma ji ke dhai sau udhaar", [("add_credit", "Verma ji", 250)]),
    ("Ramesh ko pachas rupaye udhaar diye", [("add_credit", "Ramesh", 50)]),
    ("गुप्ता जी ने ढाई सौ रुपये दे दिए", [("add_payment", "Gupta ji", 250)]),
    ("Aaj ka hisaab batao", [("summary",)]),
    ("Restock list sunao", [("restock_list",)]),
    ("Galat hai", [("undo",)]),
    ("180 nahi 280", [("correct_amount", 280)]),
    ("Verma ji ka kitna baaki hai", [("balance_query", "Verma ji")]),
    ("Gupta ji ko reminder bhejo", [("send_reminder", "Gupta ji")]),
    ("Vocal Vault, Sharma ji ke 50 likh do", [("add_credit", "Sharma ji", 50)]),
    ("Sharma ji ka udhaar likh do", [("add_credit", "Sharma ji", None)]),
]


def check(intent, exp):
    if intent["type"] != exp[0]:
        return False
    t = exp[0]
    if t in ("add_credit", "add_payment"):
        return intent["customer"] == exp[1] and intent["amount"] == exp[2]
    if t in ("balance_query", "send_reminder"):
        return intent["customer"] == exp[1]
    if t == "add_restock":
        return intent["items"] == exp[1]
    if t == "correct_amount":
        return intent["new_amount"] == exp[1]
    return True


def main():
    ok = 0
    for text, expected in CASES:
        t, _ = strip_wake(text)
        got = rule_parse(normalize_text(t))["intents"]
        passed = len(got) == len(expected) and all(check(g, e) for g, e in zip(got, expected))
        ok += passed
        print(("PASS " if passed else "FAIL ") + text + ("" if passed else f"\n     got: {got}"))
    print(f"\n{ok}/{len(CASES)} passed")
    raise SystemExit(0 if ok == len(CASES) else 1)


if __name__ == "__main__":
    main()
