"""Safety rules (M5). Plain functions: no AI and no database, so they are easy to test.

The AI never decides whether a dish is safe. This file does.
"""
import re

from .errors import RuleError

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

_DIET_WORDS = {
    "vegetarian": "veg", "pure_veg": "veg", "non_veg": "nonveg", "non_vegetarian": "nonveg",
    "egg": "eggetarian", "eggitarian": "eggetarian",
}

# What people type -> what the dataset calls it. "nuts" is unclear, so we block both kinds.
_ALLERGEN_WORDS = {
    "peanut": ["peanut"], "groundnut": ["peanut"], "nut": ["peanut", "tree_nut"],
    "tree_nut": ["tree_nut"], "treenut": ["tree_nut"], "cashew": ["tree_nut"],
    "almond": ["tree_nut"], "pistachio": ["tree_nut"], "walnut": ["tree_nut"],
    "milk": ["dairy"], "lactose": ["dairy"], "dairy": ["dairy"],
    "wheat": ["gluten"], "gluten": ["gluten"],
    "soy": ["soy"], "soya": ["soy"], "soybean": ["soy"],
    "egg": ["egg"], "shellfish": ["shellfish"], "prawn": ["shellfish"],
    "shrimp": ["shellfish"], "crab": ["shellfish"],
}


def _key(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(text).strip().lower())


def normalise_diet(value: str) -> str:
    key = _key(value)
    diet = _DIET_WORDS.get(key, key)
    if diet not in DIETS:
        raise RuleError("BAD_DIET", f"Diet must be one of: {', '.join(DIETS)}.", 422)
    return diet


def normalise_allergens(values: list[str]) -> list[str]:
    """Turn user words into dataset words. Unknown ones are kept, so we can warn about them."""
    result: set[str] = set()
    for value in values:
        key = _key(value)
        if not key:
            continue
        singular = key[:-1] if key.endswith("s") else key
        result.update(_ALLERGEN_WORDS.get(key) or _ALLERGEN_WORDS.get(singular) or [key])
    return sorted(result)


def unverifiable_allergens(allergens: list[str]) -> list[str]:
    """Allergens the restaurants give us no data about (for example mustard)."""
    return [a for a in allergens if a not in ALLERGENS]


def why_blocked(dish, diet: str, allergens: list[str]) -> tuple[str, str] | None:
    """Return (code, reason) if this person must not get this dish, or None if it is fine."""
    clash = sorted(set(dish.allergens) & set(allergens))
    if clash:
        return "ALLERGEN_BLOCKED", f"{dish.name} contains {', '.join(clash)}, which is on the user's allergen list."
    if diet == "nonveg":
        return None
    allowed = {"veg", "egg"} if diet == "eggetarian" else {"veg"}
    if dish.veg_type not in allowed:
        return "DIET_BLOCKED", f"{dish.name} is {dish.veg_type}, but the user's diet is {diet}."
    if diet == "jain" and not dish.jain_friendly:
        return "DIET_BLOCKED", f"{dish.name} is not Jain-friendly."
    return None


def short_reason(dish, diet: str, allergens: list[str]) -> str:
    """The same decision in two or three words, for the screen."""
    clash = sorted(set(dish.allergens) & set(allergens))
    if clash:
        return "Contains " + ", ".join(clash).replace("_", " ")
    if diet == "jain" and dish.veg_type == "veg":
        return "Not Jain-friendly"
    return "Not vegetarian"


def check_dish(dish, diet: str, allergens: list[str]) -> None:
    blocked = why_blocked(dish, diet, allergens)
    if blocked:
        raise RuleError(*blocked)
