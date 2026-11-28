"""Very small Devanagari -> Roman (Hinglish-style) transliterator.

Web Speech API with lang=hi-IN often returns Devanagari ("शर्मा जी के 180 रुपए").
Customer and product names are stored in Roman script, so we transliterate
before fuzzy matching and before the rule-based fallback parser.
It is intentionally lossy (आ -> a, ई -> i) because the output is only used for
matching, where pg_trgm and similarity scoring absorb small spelling gaps.
"""

VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh",
    "स": "s", "ह": "h",
    # precomposed nukta forms
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f", "य़": "y",
}
NUKTA_MAP = {"ज": "z", "फ": "f", "ड": "r", "ढ": "rh", "क": "q", "ख": "kh", "ग": "g"}
HALANT = "्"
NUKTA = "़"
ANUSVARA = {"ं": "n", "ँ": "n"}
VISARGA = "ः"
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def has_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def _is_letter(ch: str) -> bool:
    return ch in CONSONANTS or ch in VOWELS or ch in MATRAS or ch in ANUSVARA or ch in (HALANT, NUKTA, VISARGA)


def transliterate(text: str) -> str:
    if not text or not has_devanagari(text):
        return text
    text = text.translate(DIGITS)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in CONSONANTS:
            roman = CONSONANTS[ch]
            j = i + 1
            if j < n and text[j] == NUKTA:
                roman = NUKTA_MAP.get(ch, roman)
                j += 1
            out.append(roman)
            nxt = text[j] if j < n else ""
            if nxt in MATRAS:
                out.append(MATRAS[nxt])
                j += 1
            elif nxt == HALANT:
                j += 1
            elif nxt and _is_letter(nxt) and nxt not in (VISARGA,):
                # inherent 'a' inside a word (simple schwa handling: keep it
                # unless the word ends right here)
                if nxt in ANUSVARA:
                    out.append("a")
                else:
                    out.append("a")
            # word-final consonant -> drop schwa (राम -> ram)
            i = j
            continue
        if ch in VOWELS:
            out.append(VOWELS[ch])
        elif ch in ANUSVARA:
            out.append("n")
        elif ch == VISARGA:
            out.append("h")
        elif ch in (HALANT, NUKTA):
            pass
        elif ch == "।":
            out.append(".")
        else:
            out.append(ch)
        i += 1
    return "".join(out)
