"""Core command handling: resolve intents, ask follow-ups, write atomically, build Hinglish replies."""
import json
import re
from decimal import Decimal
from urllib.parse import quote

from .config import settings
from .db import tx
from .matching import distinguishing_labels, match_customer, pick_option
from .nlu import NO_WORDS, YES_WORDS, extract_name, parse, strip_wake
from .numbers import extract_numbers, normalize_text

WRITE_TYPES = {"add_credit", "add_payment", "add_restock"}
CONTROL_TYPES = {"undo", "correct_amount", "summary", "restock_list"}


# ------------------------------------------------------------------ helpers --
def inr(v) -> str:
    """Indian digit grouping: 120000 -> 1,20,000 (drops .00)."""
    v = Decimal(str(v or 0))
    neg = v < 0
    v = abs(v)
    whole = int(v)
    frac = v - whole
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = f"{head},{tail}"
    if frac:
        s += f"{frac:.2f}"[1:]
    return ("-" if neg else "") + s


def num(v) -> float:
    return float(v or 0)


def join_hi(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " aur " + items[-1]


def cust_out(row) -> dict:
    return {"id": row["id"], "name": row["name"], "balance": num(row["balance"]), "phone": row.get("phone")}


def wa_link(phone: str | None, text: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={quote(text)}" if digits else f"https://wa.me/?text={quote(text)}"


def reminder_text(name: str, balance) -> str:
    return (f"Namaste {name}, {settings.SHOP_NAME} mein aapka ₹{inr(balance)} baaki hai. "
            f"Kripya suvidha anusaar jama kar dijiye. Dhanyavaad!")


def distributor_text(items: list[str]) -> str:
    lines = "\n".join(f"{i + 1}. {it}" for i, it in enumerate(items))
    return f"Namaste, {settings.SHOP_NAME} ka order:\n{lines}\n\nKripya kal tak bhej dijiye. Dhanyavaad!"


def reply(status: str, speech: str, *, results=None, pending=None, action=None, command_id=None,
          listen_again=False, listen_timeout_ms=None, card=None, parsed=None) -> dict:
    return {
        "status": status,            # ok | ask | retry | error
        "speech": speech,            # Hinglish text for TTS
        "card": card,                # what the confirmation card shows
        "results": results or [],
        "pending": pending,          # send this back with the next utterance
        "action": action,            # e.g. {"type": "open_whatsapp", "url": ...}
        "command_id": command_id,    # for the card's Undo button
        "listen_again": listen_again,
        "listen_timeout_ms": listen_timeout_ms,
        "parsed": parsed,
    }


def retry_reply(noisy=True) -> dict:
    msg = "Shoor zyada hai, ek baar phir boliye." if noisy else "Samajh nahi aaya, ek baar phir boliye."
    return reply("retry", msg, card={"type": "retry", "title": msg}, listen_again=True, listen_timeout_ms=8000)


def known_customer_names() -> list[str]:
    try:
        with tx() as cur:
            cur.execute("SELECT name FROM customers ORDER BY updated_at DESC LIMIT 80")
            return [r["name"] for r in cur.fetchall()]
    except Exception:
        return []


# ------------------------------------------------------------- entrypoint --
def process_command(transcript: str, confidence: float | None, pending: dict | None) -> dict:
    raw = (transcript or "").strip()
    raw, _ = strip_wake(raw)
    if len(raw) < 2:
        return retry_reply(noisy=True)
    if confidence is not None and 0 < confidence < settings.CONFIDENCE_THRESHOLD:
        return retry_reply(noisy=True)

    norm = normalize_text(raw)

    if pending:
        handled = handle_pending(pending, raw, norm)
        if handled is not None:
            return handled

    parsed = parse(raw, norm, known_customer_names())
    if parsed.get("confidence", 1) < 0.5:
        return retry_reply(noisy=False)
    intents = [i for i in parsed["intents"] if i["type"] != "unknown"]
    if not intents:
        return retry_reply(noisy=False)

    first = intents[0]["type"]
    if first == "undo":
        return do_undo()
    if first == "correct_amount":
        return do_correct(intents[0]["new_amount"], raw)
    if first in ("summary", "restock_list"):
        return do_summary(speak_list=(first == "restock_list"))
    if first in ("confirm_yes", "confirm_no"):
        return reply("ok", "Theek hai.", card={"type": "info", "title": "Theek hai"})

    out = resolve_and_execute(intents, raw)
    out["parsed"] = parsed
    return out


# ------------------------------------------------------------ follow-ups --
def handle_pending(p: dict, raw: str, norm: str) -> dict | None:
    kind = p.get("kind")
    words = set(re.findall(r"[a-z]+", norm))
    attempts = int(p.get("attempts", 0))

    if kind == "confirm_whatsapp":
        if words & YES_WORDS and not (words & {"nahi", "nahin", "nhi", "mat"}):
            return do_send_distributor()
        if words & NO_WORDS:
            return reply("ok", "Theek hai, baad mein bhej denge.", card={"type": "info", "title": "Theek hai"})
        return None  # user moved on to a new command

    intents = p.get("intents") or []
    idx = int(p.get("index", 0))
    if not intents or idx >= len(intents):
        return None
    if words and words <= (NO_WORDS | {"cancel", "chhodo", "chodo", "rehne", "do", "de"}) or re.search(r"\b(cancel|chhod|chod)\b", norm):
        return reply("ok", "Theek hai, chhod diya.", card={"type": "info", "title": "Cancel"})

    it = intents[idx]
    if kind == "need_amount":
        nums = extract_numbers(norm)
        if not nums:
            if attempts >= 1:
                return None
            p["attempts"] = attempts + 1
            return reply("ask", "Kitne rupaye? Sirf amount boliye.", pending=p, listen_again=True, listen_timeout_ms=6000,
                         card={"type": "ask", "title": "Kitne rupaye?"})
        it["amount"] = nums[0]
    elif kind == "need_customer":
        name = extract_name(norm)
        if not name:
            if attempts >= 1:
                return None
            p["attempts"] = attempts + 1
            return reply("ask", "Naam boliye.", pending=p, listen_again=True, listen_timeout_ms=6000,
                         card={"type": "ask", "title": "Naam boliye"})
        it["customer"] = name
        nums = extract_numbers(norm)
        if nums and not it.get("amount") and it["type"] in ("add_credit", "add_payment"):
            it["amount"] = nums[0]
    elif kind == "choose_customer":
        options = p.get("options") or []
        chosen = pick_option(raw, options)
        if not chosen:
            if attempts >= 1:
                return reply("ok", "Theek hai, chhod diya. Pura naam bol ke dobara boliye.", card={"type": "info", "title": "Cancel"})
            p["attempts"] = attempts + 1
            labels = p.get("labels") or [o["name"] for o in options]
            return reply("ask", f"{' ya '.join(labels)}?", pending=p, listen_again=True, listen_timeout_ms=6000,
                         card={"type": "ask", "title": "Kaunse?", "options": options})
        it["customer_id"] = chosen["id"]
        it["customer"] = chosen["name"]
    else:
        return None

    return resolve_and_execute(intents, (p.get("raw") or "") + " | " + raw)


# ------------------------------------------------------ resolve + execute --
def _ask(kind, intents, idx, raw, speech, title, **extra) -> dict:
    pending = {"kind": kind, "intents": intents, "index": idx, "raw": raw, "attempts": 0, **extra}
    return reply("ask", speech, pending=pending, listen_again=True, listen_timeout_ms=6000,
                 card={"type": "ask", "title": title, "options": extra.get("options")})


def resolve_and_execute(intents: list[dict], raw: str) -> dict:
    with tx() as cur:
        # ---- pass 1: resolve every intent BEFORE writing anything ----------
        for idx, it in enumerate(intents):
            t = it["type"]
            if t not in ("add_credit", "add_payment", "balance_query", "send_reminder"):
                continue
            if not it.get("customer_id") and not it.get("create_name"):
                name = it.get("customer")
                if not name:
                    q = {"add_credit": "Kiske naam pe likhun?", "add_payment": "Kisne paise diye?",
                         "balance_query": "Kiska hisaab?", "send_reminder": "Kisko reminder bhejun?"}[t]
                    return _ask("need_customer", intents, idx, raw, q, q)
                m = match_customer(cur, name)
                if m["kind"] == "one":
                    it["customer_id"] = m["customer"]["id"]
                    it["customer"] = m["customer"]["name"]
                elif m["kind"] == "many":
                    opts = [{"id": o["id"], "name": o["name"]} for o in m["options"]]
                    labels = distinguishing_labels(m["options"], name)
                    first_word = name.split()[0] if name.split() else name
                    speech = f"Kaunse {first_word}? {' ya '.join(labels)}?"
                    return _ask("choose_customer", intents, idx, raw, speech, f"Kaunse {first_word}?", options=opts, labels=labels)
                else:
                    if t == "add_credit":
                        it["create_name"] = name  # open a new khata
                    else:
                        return reply("error", f"{name} naam ka khata nahi mila. Naam dobara boliye.",
                                     card={"type": "error", "title": f"{name}: khata nahi mila"},
                                     listen_again=True, listen_timeout_ms=8000)
            if t in ("add_credit", "add_payment") and not it.get("amount"):
                q = "Kitne rupaye likhun?" if t == "add_credit" else "Kitne rupaye jama karun?"
                return _ask("need_amount", intents, idx, raw, q, q)

        # ---- pass 2: write everything in this single transaction ----------
        command_id = None
        if any(i["type"] in WRITE_TYPES for i in intents):
            cur.execute(
                "INSERT INTO voice_commands (raw_transcript, intents) VALUES (%s, %s::jsonb) RETURNING id",
                (raw, json.dumps(intents)),
            )
            command_id = cur.fetchone()["id"]

        results, speech_parts, action = [], [], None
        for it in intents:
            t = it["type"]
            if t in ("add_credit", "add_payment"):
                amt = Decimal(str(it["amount"])).quantize(Decimal("0.01"))
                is_new = False
                if not it.get("customer_id"):
                    cur.execute("INSERT INTO customers (name) VALUES (%s) RETURNING id", (it["create_name"][:100],))
                    it["customer_id"] = cur.fetchone()["id"]
                    is_new = True
                sign = 1 if t == "add_credit" else -1
                cur.execute(
                    "UPDATE customers SET balance = COALESCE(balance,0) + %s, updated_at = NOW() WHERE id = %s "
                    "RETURNING id, name, phone, balance",
                    (sign * amt, it["customer_id"]),
                )
                c = cur.fetchone()
                cur.execute(
                    "INSERT INTO transactions (customer_id, amount, type, raw_transcript, command_id) "
                    "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (c["id"], amt, "credit" if t == "add_credit" else "payment", raw, command_id),
                )
                tx_id = cur.fetchone()["id"]
                bal = num(c["balance"])
                if t == "add_credit":
                    speech_parts.append(
                        f"Naya khata {c['name']}: {inr(amt)} rupaye udhaar likh diya." if is_new
                        else f"{c['name']} ka {inr(amt)} rupaye jud gaya, total {inr(bal)} baaki."
                    )
                else:
                    if bal > 0:
                        tail = f"{c['name']} ka {inr(bal)} rupaye baaki hai."
                    elif bal == 0:
                        tail = f"{c['name']} ka hisaab saaf ho gaya."
                    else:
                        tail = f"{c['name']} ka {inr(-bal)} rupaye advance hai."
                    speech_parts.append(f"{inr(amt)} rupaye jama ho gaye. {tail}")
                results.append({"kind": "credit" if t == "add_credit" else "payment", "transaction_id": tx_id,
                                "amount": num(amt), "customer": cust_out(c), "new_customer": is_new})

            elif t == "add_restock":
                added, dupes = [], []
                for item in it["items"]:
                    item = item.strip()[:100]
                    cur.execute("SELECT id FROM restock_items WHERE ordered = FALSE AND lower(item_name) = lower(%s)", (item,))
                    if cur.fetchone():
                        dupes.append(item)
                        continue
                    cur.execute("INSERT INTO restock_items (item_name, command_id) VALUES (%s, %s)", (item, command_id))
                    added.append(item)
                if added:
                    speech_parts.append(f"{join_hi(added)} restock list mein add {'ho gaya' if len(added) == 1 else 'ho gaye'}.")
                if dupes:
                    speech_parts.append(f"{join_hi(dupes)} pehle se list mein hai.")
                results.append({"kind": "restock", "items": added, "duplicates": dupes})

            elif t == "balance_query":
                cur.execute("SELECT id, name, phone, balance FROM customers WHERE id = %s", (it["customer_id"],))
                c = cur.fetchone()
                bal = num(c["balance"])
                speech_parts.append(
                    f"{c['name']} ka {inr(bal)} rupaye baaki hai." if bal > 0
                    else (f"{c['name']} ka koi udhaar baaki nahi." if bal == 0 else f"{c['name']} ka {inr(-bal)} rupaye advance hai.")
                )
                results.append({"kind": "balance", "customer": cust_out(c)})

            elif t == "send_reminder":
                cur.execute("SELECT id, name, phone, balance FROM customers WHERE id = %s", (it["customer_id"],))
                c = cur.fetchone()
                bal = num(c["balance"])
                if bal <= 0:
                    speech_parts.append(f"{c['name']} ka koi udhaar baaki nahi, reminder ki zaroorat nahi.")
                else:
                    action = {"type": "open_whatsapp", "url": wa_link(c.get("phone"), reminder_text(c["name"], bal))}
                    speech_parts.append(f"{c['name']} ko {inr(bal)} rupaye ka reminder WhatsApp pe khol raha hoon.")
                results.append({"kind": "reminder", "customer": cust_out(c)})

        if command_id and not any(r.get("kind") in ("credit", "payment") or r.get("items") for r in results):
            # nothing actually changed (e.g. only duplicate restock items)
            cur.execute("DELETE FROM voice_commands WHERE id = %s", (command_id,))
            command_id = None

    prefix = "Done. " if command_id else ""
    return reply("ok", prefix + " ".join(speech_parts), results=results, command_id=command_id,
                 action=action, card={"type": _card_type(results)})


def _card_type(results) -> str:
    kinds = {r["kind"] for r in results}
    if "credit" in kinds:
        return "credit"
    if "payment" in kinds:
        return "payment"
    if "restock" in kinds:
        return "restock"
    if "balance" in kinds:
        return "balance"
    return "info"


# ---------------------------------------------------------------- undo ------
def do_undo(command_id: int | None = None) -> dict:
    with tx() as cur:
        if command_id:
            cur.execute("SELECT id FROM voice_commands WHERE id = %s AND undone = FALSE FOR UPDATE", (command_id,))
        else:
            cur.execute(
                """SELECT vc.id FROM voice_commands vc
                   WHERE vc.undone = FALSE
                     AND (EXISTS (SELECT 1 FROM transactions t WHERE t.command_id = vc.id)
                          OR EXISTS (SELECT 1 FROM restock_items r WHERE r.command_id = vc.id AND r.ordered = FALSE))
                   ORDER BY vc.id DESC LIMIT 1 FOR UPDATE"""
            )
        row = cur.fetchone()
        if not row:
            return reply("error", "Hatane ke liye koi entry nahi mili.", card={"type": "error", "title": "Kuch undo karne ko nahi"})
        cid = row["id"]
        cur.execute(
            "SELECT t.id, t.amount, t.type, t.customer_id FROM transactions t WHERE t.command_id = %s ORDER BY t.id", (cid,)
        )
        txs = cur.fetchall()
        parts, results = [], []
        for t in txs:
            delta = -t["amount"] if t["type"] == "credit" else t["amount"]
            cur.execute(
                "UPDATE customers SET balance = balance + %s, updated_at = NOW() WHERE id = %s RETURNING id, name, phone, balance",
                (delta, t["customer_id"]),
            )
            c = cur.fetchone()
            label = "udhaar" if t["type"] == "credit" else "jama"
            parts.append(f"{c['name']} ka {inr(t['amount'])} rupaye {label} hata diya, ab {inr(c['balance'])} baaki.")
            results.append({"kind": "undo_tx", "amount": num(t["amount"]), "type": t["type"], "customer": cust_out(c)})
        cur.execute("DELETE FROM transactions WHERE command_id = %s", (cid,))
        cur.execute("DELETE FROM restock_items WHERE command_id = %s AND ordered = FALSE RETURNING item_name", (cid,))
        removed = [r["item_name"] for r in cur.fetchall()]
        if removed:
            parts.append(f"{join_hi(removed)} restock list se hata diya.")
            results.append({"kind": "undo_restock", "items": removed})
        cur.execute("UPDATE voice_commands SET undone = TRUE WHERE id = %s", (cid,))
    return reply("ok", "Theek hai, pichhli entry hata di. " + " ".join(parts), results=results,
                 card={"type": "undo", "title": "Undo ho gaya"})


# ------------------------------------------------------------- correction --
def do_correct(new_amount: float, raw: str) -> dict:
    new_amt = Decimal(str(new_amount)).quantize(Decimal("0.01"))
    with tx() as cur:
        cur.execute(
            """SELECT t.id, t.amount, t.type, t.customer_id FROM transactions t
               JOIN voice_commands vc ON vc.id = t.command_id
               WHERE vc.undone = FALSE
               ORDER BY t.id DESC LIMIT 1 FOR UPDATE OF t"""
        )
        t = cur.fetchone()
        if not t:
            return reply("error", "Badalne ke liye koi entry nahi mili.", card={"type": "error", "title": "Koi entry nahi"})
        diff = new_amt - t["amount"]
        sign = 1 if t["type"] == "credit" else -1
        cur.execute(
            "UPDATE customers SET balance = balance + %s, updated_at = NOW() WHERE id = %s RETURNING id, name, phone, balance",
            (sign * diff, t["customer_id"]),
        )
        c = cur.fetchone()
        cur.execute(
            "UPDATE transactions SET amount = %s, raw_transcript = COALESCE(raw_transcript,'') || %s WHERE id = %s",
            (new_amt, f" [corrected: {raw}]", t["id"]),
        )
    bal = num(c["balance"])
    return reply(
        "ok",
        f"Theek hai, {inr(new_amt)} rupaye kar diya. {c['name']} ka total {inr(bal)} baaki.",
        results=[{"kind": "credit" if t["type"] == "credit" else "payment", "transaction_id": t["id"],
                  "amount": num(new_amt), "previous_amount": num(t["amount"]), "customer": cust_out(c), "corrected": True}],
        card={"type": "correction", "title": "Amount badal diya"},
    )


# ---------------------------------------------------------------- summary ---
def get_summary() -> dict:
    with tx() as cur:
        cur.execute(
            """SELECT COALESCE(SUM(amount) FILTER (WHERE type = 'credit'), 0)  AS credit_total,
                      COALESCE(SUM(amount) FILTER (WHERE type = 'payment'), 0) AS payment_total,
                      COUNT(*) FILTER (WHERE type = 'credit')                  AS credit_count,
                      COUNT(*) FILTER (WHERE type = 'payment')                 AS payment_count
               FROM transactions WHERE created_at >= CURRENT_DATE"""
        )
        s = cur.fetchone()
        cur.execute("SELECT id, item_name, added_at FROM restock_items WHERE ordered = FALSE ORDER BY added_at, id")
        restock = cur.fetchall()
        cur.execute("SELECT COALESCE(SUM(balance), 0) AS total FROM customers WHERE balance > 0")
        outstanding = cur.fetchone()["total"]
        cur.execute("SELECT id, name, phone, balance FROM customers WHERE balance > 0 ORDER BY balance DESC LIMIT 50")
        dues = cur.fetchall()
    items = [r["item_name"] for r in restock]
    return {
        "credit_total": num(s["credit_total"]),
        "payment_total": num(s["payment_total"]),
        "credit_count": s["credit_count"],
        "payment_count": s["payment_count"],
        "outstanding_total": num(outstanding),
        "restock": [{"id": r["id"], "item_name": r["item_name"], "added_at": r["added_at"].isoformat()} for r in restock],
        "restock_count": len(items),
        "distributor_order_text": distributor_text(items) if items else "",
        "distributor_whatsapp_url": wa_link(settings.DISTRIBUTOR_PHONE, distributor_text(items)) if items else None,
        "reminders": [
            {**cust_out(d), "whatsapp_url": wa_link(d.get("phone"), reminder_text(d["name"], d["balance"])),
             "has_phone": bool(d.get("phone"))}
            for d in dues
        ],
    }


def do_summary(speak_list: bool = False) -> dict:
    s = get_summary()
    n = s["restock_count"]
    if speak_list:
        speech = (f"Restock list mein {n} {'item hai' if n == 1 else 'items hain'}: {join_hi([r['item_name'] for r in s['restock']])}."
                  if n else "Restock list khaali hai.")
    else:
        speech = (f"Aaj total {inr(s['credit_total'])} rupaye udhaar likha aur {inr(s['payment_total'])} rupaye jama hue. "
                  f"Restock list mein {n} {'item hai' if n == 1 else 'items hain'}.")
    pending = None
    if n:
        speech += " Kya distributor ko WhatsApp bheju?"
        pending = {"kind": "confirm_whatsapp"}
    return reply("ok", speech, results=[{"kind": "summary", "summary": s}], pending=pending,
                 listen_again=bool(pending), listen_timeout_ms=6000 if pending else None,
                 action={"type": "show_summary"}, card={"type": "summary"})


def do_send_distributor() -> dict:
    s = get_summary()
    if not s["restock_count"]:
        return reply("ok", "Restock list khaali hai.", card={"type": "info", "title": "List khaali hai"})
    return reply("ok", f"Theek hai, {s['restock_count']} items ka order WhatsApp pe khol raha hoon.",
                 action={"type": "open_whatsapp", "url": s["distributor_whatsapp_url"]},
                 results=[{"kind": "summary", "summary": s}], card={"type": "info", "title": "WhatsApp order"})


# ---------------------------------------------------------------- reads -----
def get_ledger() -> dict:
    with tx() as cur:
        cur.execute("SELECT id, name, phone, balance, updated_at FROM customers ORDER BY updated_at DESC, id")
        customers = cur.fetchall()
        cur.execute(
            """SELECT t.id, t.customer_id, c.name AS customer_name, t.amount, t.type, t.raw_transcript, t.created_at
               FROM transactions t JOIN customers c ON c.id = t.customer_id
               ORDER BY t.id DESC LIMIT 40"""
        )
        txs = cur.fetchall()
        cur.execute("SELECT id, item_name, ordered, added_at FROM restock_items ORDER BY ordered, added_at DESC, id DESC LIMIT 100")
        restock = cur.fetchall()
    return {
        "customers": [{**cust_out(c), "updated_at": c["updated_at"].isoformat()} for c in customers],
        "transactions": [
            {"id": t["id"], "customer_id": t["customer_id"], "customer_name": t["customer_name"], "amount": num(t["amount"]),
             "type": t["type"], "raw_transcript": t["raw_transcript"], "created_at": t["created_at"].isoformat()}
            for t in txs
        ],
        "restock": [{"id": r["id"], "item_name": r["item_name"], "ordered": r["ordered"], "added_at": r["added_at"].isoformat()}
                    for r in restock],
    }


def mark_ordered(ids: list[int] | None) -> int:
    with tx() as cur:
        if ids:
            cur.execute("UPDATE restock_items SET ordered = TRUE WHERE id = ANY(%s) AND ordered = FALSE", (ids,))
        else:
            cur.execute("UPDATE restock_items SET ordered = TRUE WHERE ordered = FALSE")
        return cur.rowcount


def update_customer_phone(customer_id: int, phone: str | None) -> dict | None:
    digits = re.sub(r"\D", "", phone or "")[:15] or None
    with tx() as cur:
        cur.execute("UPDATE customers SET phone = %s, updated_at = NOW() WHERE id = %s RETURNING id, name, phone, balance",
                    (digits, customer_id))
        row = cur.fetchone()
    return cust_out(row) if row else None
