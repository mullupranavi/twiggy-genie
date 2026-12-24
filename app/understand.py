"""Reads the few things in a chat message that are too important to leave to the AI:
a clear "yes", a money limit, allergies and diet. Plain code, no AI."""
import re

from .rules import _ALLERGEN_WORDS

_YES = {"yes", "y", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed", "proceed", "place",
        "haan", "haa", "ha", "ji", "avunu", "sare"}
_POLITE = {"please", "it", "the", "this", "that", "order", "go", "ahead", "now", "thanks", "thank", "you", "do",
           "kar", "karo", "do", "chey", "cheyi", "pettu", "pls", "looks", "good", "great", "perfect", "genie"}


def is_clear_yes(text: str) -> bool:
    """True only if the WHOLE message is a yes. 'yes but make it two' is not a yes."""
    words = re.findall(r"[^\W_]+", text.lower())
    return bool(words) and set(words) <= (_YES | _POLITE) and bool(set(words) & _YES)


_NUM = r"(?:rs\.?|₹|inr)?\s*(\d{2,6})(?!\d)(?!\s*(?:min|mins|minutes|km|kms|m)\b)"
_LIMIT = [rf"(?:under|below|within|less than|not more than|max(?:imum)?|up ?to|budget(?: is| of)?)\s*{_NUM}",
          rf"{_NUM}\s*(?:rs|rupees|rupaye|/-)?\s*(?:lopu|lope|max|or less|se kam|ke andar|budget)\b"]


def money_limit(text: str) -> int | None:
    """'under 300' -> 300. Ignores 'under 30 minutes'."""
    clean = text.lower().replace(",", "")
    for pattern in _LIMIT:
        found = re.search(pattern, clean)
        if found:
            return int(found.group(1))
    return None


def _allergen_at(words: list[str], i: int) -> tuple[str, int] | None:
    pair = "_".join(words[i:i + 2])
    for text, used in ((pair, 2), (words[i], 1)):
        for form in (text, text.removesuffix("s")):
            if form in _ALLERGEN_WORDS:
                return form, used
    return None


def allergens_to_avoid(text: str) -> list[str]:
    """'no peanuts', 'allergic to soy and eggs', 'dairy-free', 'nut allergy'"""
    words = re.findall(r"[a-z]+|,", text.lower())
    found: list[str] = []
    for i, word in enumerate(words):
        start = None
        if word in ("no", "without", "avoid"):
            start = i + 1
        elif word in ("allergic", "allergy") and words[i + 1:i + 2] == ["to"] and "not" not in words[max(0, i - 2):i]:
            start = i + 2
        if start is not None:
            j, hits = start, 0
            while j < len(words):
                match = _allergen_at(words, j)
                if match:
                    found.append(match[0])
                    hits += 1
                    j += match[1]
                elif words[j] in ("and", "or", "any", ",") and (hits or words[j] == "any"):
                    j += 1
                else:
                    break
        if word in ("free", "allergy", "allergies") and i:
            match = (_allergen_at(words, i - 2) if i > 1 else None) or _allergen_at(words, i - 1)
            if match:
                found.append(match[0])
    return sorted(set(found))


def stated_diet(text: str) -> str | None:
    """Only a statement about the person: 'I am vegetarian'. 'veg biryani' is just a dish."""
    found = re.search(r"\b(?:i am|i'm|i’m|im|we are|we're)\s+(?:a |an |pure |strictly )*(vegetarian|veg|jain|eggetarian)\b",
                      text.lower())
    return {"vegetarian": "veg"}.get(found.group(1), found.group(1)) if found else None
