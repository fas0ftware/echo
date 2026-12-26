"""Find the question somebody means, without any AI service: folded letters and word beginnings."""

from __future__ import annotations

import re
import unicodedata

SMALL = set("bir bu su o ve ile mi mu ne nasil icin da de ki var yok acaba the a an is are do does you your i we my to of in on at for "
            "can what how when and it me please lutfen merhaba selam hello hi".split())
ENOUGH = 0.6


def fold(text: str) -> str:
    """İSTANBUL, ıstanbul and Istanbul are one word."""
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def words(text: str) -> list[str]:
    found = re.findall(r"[^\W_]+", fold(text))
    return [w for w in found if w not in SMALL] or found


def near(a: str, b: str) -> bool:
    """Endings differ (fiyat, fiyatlar, fiyatı): the shared beginning decides."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    same = next((i for i, (x, y) in enumerate(zip(short, long)) if x != y), len(short))
    return same >= 4 and same >= len(short) - 1 and len(long) - same <= 8


def answer(text: str, faq: list) -> str | None:
    asked = words(text[:300])
    best, best_score = None, 0.0
    for questions, reply in faq:
        for q in questions:
            key = words(q)
            if not key or not asked:
                continue
            hit = sum(any(near(k, w) for w in asked) for k in key) / len(key)
            score = hit - 0.01 * abs(len(asked) - len(key))   # of two full matches, the closer one
            if hit >= ENOUGH and score > best_score:
                best, best_score = reply, score
    return best
