"""Search and menus. Every result is judged against the user's own profile."""
import difflib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .errors import RuleError
from .geo import travel_minutes
from .models import Dish, Restaurant, User
from .rules import normalise_allergens, normalise_diet, short_reason, unverifiable_allergens, why_blocked
from .schemas import DishOut, MenuResult, RestaurantMatch, RestaurantOut, RuledOut, SearchResult
from .understand import allergens_to_avoid

# Words that are not part of a dish name. Diet words are here because the diet filter already handles them.
_FILLER = {"a", "an", "the", "some", "something", "food", "dish", "please", "for", "me", "with", "of", "and", "light",
           "lunch", "dinner", "breakfast", "meal", "snack", "jain", "vegetarian", "spicy", "mild"}


def _words(text: str) -> list[str]:
    """'Paneer Biryanis!' -> ['paneer', 'biryani']"""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words]


def restaurant_out(r: Restaurant, user: User) -> dict:
    # raw_description is left out on purpose: it can contain prompt injections.
    return dict(id=r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating,
                price_band=r.price_band, is_open=r.is_open, open_hours=r.open_hours,
                travel_minutes=travel_minutes(r, user))


def dish_out(d: Dish, travel: int, diet: str, allergens: list[str]) -> DishOut:
    blocked = why_blocked(d, diet, allergens)
    return DishOut(id=d.id, name=d.name, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
                   spice_level=d.spice_level, allergens=d.allergens, price=d.price, rating=d.rating,
                   eta_minutes=d.prep_minutes + travel, allowed=blocked is None,
                   blocked_reason=blocked[1] if blocked else None)


def allergen_notes(allergens: list[str]) -> list[str]:
    unknown = unverifiable_allergens(allergens)
    if not unknown:
        return []
    return [f"WARNING: restaurants give no data about {', '.join(unknown)}. "
            "We cannot check dishes for it. Tell the user."]


def _name_suggestions(query: str, names: list[str]) -> list[str]:
    """Closest real restaurant names. A matching number counts, e.g. 'Spice House 7'."""
    numbers = set(re.findall(r"\d+", query))
    same_number = [n for n in names if numbers & set(re.findall(r"\d+", n))]
    return list(dict.fromkeys(same_number + difflib.get_close_matches(query, names, n=3, cutoff=0.6)))[:3]


def search(s: Session, user: User, *, query: str | None = None, cuisine: str | None = None,
           veg_only: bool = False, diet: str | None = None, avoid_allergens: list[str] | None = None,
           max_price: int | None = None, min_rating: float | None = None,
           max_eta_minutes: int | None = None, min_spice: int | None = None,
           max_spice: int | None = None, sort_by: str = "rating", limit: int = 5) -> SearchResult:
    if query:  # "dessert, no nuts": avoid nuts, then look for "dessert"
        avoid_allergens = list(avoid_allergens or []) + allergens_to_avoid(query)
        dish_words = re.sub(r"\b(?:no|without)\s+\w+|\b\w+[- ]free\b", " ", query, flags=re.I)
    else:
        dish_words = ""
    allergens = normalise_allergens(list(user.allergens) + list(avoid_allergens or []))
    # Extra limits from the chat can only make things stricter. The profile always applies too.
    diets = {user.diet}
    if veg_only:
        diets.add("veg")
    if diet:
        diets.add(normalise_diet(diet))
    price_cap = max_price if max_price is not None else user.budget

    restaurants = list(s.scalars(
        select(Restaurant).where(Restaurant.city == user.city).options(selectinload(Restaurant.dishes))))
    cuisines = sorted({r.cuisine for r in restaurants})
    notes = allergen_notes(allergens)
    if cuisine:
        wanted = _words(cuisine)
        restaurants_in = [r for r in restaurants if _words(r.cuisine) == wanted]
        if not restaurants_in:
            notes.append(f"No cuisine called '{cuisine}'. Available: {', '.join(cuisines)}.")
    else:
        restaurants_in = restaurants
    closed = [r for r in restaurants_in if not r.is_open]
    open_ones = [r for r in restaurants_in if r.is_open]

    def blocking_diet(d: Dish) -> str | None:
        return next((one for one in sorted(diets) if why_blocked(d, one, allergens)), None)

    def fits_filters(r: Restaurant, d: Dish) -> bool:
        return ((price_cap is None or d.price <= price_cap)
                and (min_rating is None or d.rating >= min_rating)
                and (max_eta_minutes is None or d.prep_minutes + travel[r.id] <= max_eta_minutes)
                and (min_spice is None or d.spice_level >= min_spice)
                and (max_spice is None or d.spice_level <= max_spice))

    words = [w for w in _words(dish_words) if w not in _FILLER]
    pairs = [(r, d) for r in open_ones for d in r.dishes]
    if words:
        # 1) all words in the dish name  2) the restaurant's name  3) the cuisine
        exact = [(r, d) for r, d in pairs if set(words) <= set(_words(d.name))]
        by_name = [(r, d) for r, d in pairs if set(words) <= set(_words(r.name))]
        by_cuisine = [(r, d) for r, d in pairs if set(words) <= set(_words(r.cuisine))]
        pairs = exact or by_name or by_cuisine
        if not pairs:
            if any(set(words) <= set(_words(r.name)) for r in closed):
                notes.append("That restaurant is closed and cannot take orders.")
            else:
                notes.append(f"Nothing in {user.city} matches '{query}'. Tell the user it is not available here. You may offer "
                             "something similar, but do not add a different dish unless the user agrees.")
                near = _name_suggestions(query, [r.name for r in open_ones])
                if near:
                    notes.append(f"Similar restaurant names: {', '.join(near)}. Ask the user first.")

    blocked: dict[str, str] = {}
    ruled_out: dict[str, str] = {}
    safe: dict[str, list[Dish]] = {}
    travel = {r.id: travel_minutes(r, user) for r in open_ones}
    for r, d in pairs:
        bad_diet = blocking_diet(d)
        if bad_diet:
            base = d.name.split(" (")[0]
            blocked.setdefault(base, why_blocked(d, bad_diet, allergens)[1].replace(d.name, base))
            if fits_filters(r, d):
                ruled_out.setdefault(base, short_reason(d, bad_diet, allergens))
            continue
        if not fits_filters(r, d):
            continue
        safe.setdefault(r.id, []).append(d)

    dish_order = {
        "rating": lambda d: (-d.rating, d.price), "price": lambda d: (d.price, -d.rating),
        "eta": lambda d: (d.prep_minutes, -d.rating),
    }[sort_by]
    matches = []
    for r in open_ones:
        if r.id in safe:
            best = sorted(safe[r.id], key=dish_order)[:4]
            matches.append(RestaurantMatch(
                **restaurant_out(r, user),
                matching_dishes=[dish_out(d, travel[r.id], user.diet, allergens) for d in best]))
    restaurant_order = {
        "rating": lambda m: (-m.matching_dishes[0].rating, -m.rating),
        "price": lambda m: m.matching_dishes[0].price,
        "eta": lambda m: m.matching_dishes[0].eta_minutes,
    }[sort_by]
    matches.sort(key=restaurant_order)

    if max_price is None and user.budget is not None:
        notes.append(f"Showing dishes within the user's default budget of Rs {user.budget}.")
    if closed:
        notes.append(f"{len(closed)} closed restaurant(s) left out.")
    if pairs and not matches:
        notes.append("Dishes matched the words, but none passed the filters and safety rules. "
                     "Offer an alternative. Never suggest a blocked dish.")
    filters = dict(city=user.city, diet=sorted(diets), avoid_allergens=allergens, query=query,
                   cuisine=cuisine, max_price=price_cap, min_rating=min_rating,
                   max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice)
    return SearchResult(
        restaurants=matches[:limit], total_matching_restaurants=len(matches),
        applied_filters={k: v for k, v in filters.items() if v not in (None, [])},
        blocked_matches=list(blocked.values())[:5] if words else [],
        ruled_out=[RuledOut(name=n, reason=why) for n, why in list(ruled_out.items())[:6]], notes=notes)


def menu(s: Session, user: User, restaurant_id: str) -> MenuResult:
    r = s.get(Restaurant, restaurant_id.strip().upper())
    if r is None:
        raise RuleError("NOT_FOUND", f"No restaurant with id {restaurant_id}.", 404)
    travel = travel_minutes(r, user)
    notes = allergen_notes(user.allergens)
    if not r.is_open:
        notes.append("This restaurant is closed and cannot take orders.")
    if r.city != user.city:
        notes.append(f"This restaurant is in {r.city}. It cannot deliver to {user.city}.")
    return MenuResult(restaurant=RestaurantOut(**restaurant_out(r, user)),
                      dishes=[dish_out(d, travel, user.diet, user.allergens) for d in r.dishes], notes=notes)
