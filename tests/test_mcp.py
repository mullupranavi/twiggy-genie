"""Hidden-test style checks: everything goes through /mcp with a real token."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.config import DATA_DIR
from app.db import SessionLocal
from app.models import Confirmation, Order, now

DISHES = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
RESTAURANTS = {r["id"]: r for r in json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))}


def pick(city="Bengaluru", is_open=True, **want):
    """First dish in the dataset that fits, so tests do not depend on magic ids."""
    for d in DISHES:
        r = RESTAURANTS[d["restaurant_id"]]
        if r["city"] == city and r["is_open"] == is_open and all(
                v(d[k]) if callable(v) else d[k] == v for k, v in want.items()):
            return d
    raise AssertionError("no such dish")


def test_token_is_required(client):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"Accept": "application/json, text/event-stream"}
    assert client.post("/mcp", json=body, headers=accept).status_code == 401
    assert client.post("/mcp", json=body, headers={**accept, "Authorization": "Bearer nope"}).status_code == 401


def test_all_tools_have_typed_schemas(user):
    tools = {t["name"]: t for t in user().rpc("tools/list")["tools"]}
    assert set(tools) == {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
                          "place_order", "track_order", "cancel_order"}
    for t in tools.values():
        assert t["inputSchema"]["type"] == "object" and t["outputSchema"]["properties"]


def test_full_order(user):
    u = user(budget=5000)
    assert len(u.call("get_menu", restaurant_id="R001")["dishes"]) == 25
    u.call("add_to_cart", dish_id="D0001")
    assert u.call("add_to_cart", dish_id="D0001", quantity=2, mode="set")["total"] == 686
    p = u.call("preview_order")
    placed = u.call("place_order", confirmation_id=p["confirmation_id"])
    assert placed["placed"] and placed["order"]["total"] == 686
    assert u.call("view_cart")["items"] == []
    order_id = placed["order"]["order_id"]
    assert u.call("track_order", order_id=order_id)["status"] == "PLACED"
    assert u.call("cancel_order", order_id=order_id)["status"] == "CANCELLED"
    assert "CANNOT_CANCEL" in u.fail("cancel_order", order_id=order_id)


# --- confirmation id -------------------------------------------------------

def test_place_order_needs_a_real_confirmation(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001")
    for bad in ("", "yes", "cnf_made_up"):
        assert "INVALID_CONFIRMATION" in u.fail("place_order", confirmation_id=bad)


def test_confirmation_works_once(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001")
    cid = u.call("preview_order")["confirmation_id"]
    u.call("place_order", confirmation_id=cid)
    u.call("add_to_cart", dish_id="D0001")
    assert "CONFIRMATION_USED" in u.fail("place_order", confirmation_id=cid)


def test_confirmation_expires(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001")
    cid = u.call("preview_order")["confirmation_id"]
    with SessionLocal.begin() as s:
        s.execute(update(Confirmation).where(Confirmation.id == cid).values(expires_at=now() - timedelta(seconds=1)))
    assert "CONFIRMATION_EXPIRED" in u.fail("place_order", confirmation_id=cid)


def test_confirmation_dies_when_cart_changes(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001")
    cid = u.call("preview_order")["confirmation_id"]
    u.call("add_to_cart", dish_id="D0001")
    assert "CART_CHANGED" in u.fail("place_order", confirmation_id=cid)


def test_users_cannot_touch_each_other(user):
    a, b = user(), user()
    a.call("add_to_cart", dish_id="D0001")
    b.call("add_to_cart", dish_id="D0001")
    cid = a.call("preview_order")["confirmation_id"]
    assert "INVALID_CONFIRMATION" in b.fail("place_order", confirmation_id=cid)
    order_id = a.call("place_order", confirmation_id=cid)["order"]["order_id"]
    assert "NOT_FOUND" in b.fail("track_order", order_id=order_id)
    assert "NOT_FOUND" in b.fail("cancel_order", order_id=order_id)
    assert len(b.call("view_cart")["items"]) == 1


# --- guardrails ------------------------------------------------------------

@pytest.mark.parametrize("allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"])
def test_allergen_is_blocked(user, allergen):
    d = pick(city="Mumbai", allergens=lambda a: allergen in a)
    u = user(allergens=[allergen], city="Mumbai")
    assert "ALLERGEN_BLOCKED" in u.fail("add_to_cart", dish_id=d["id"])
    assert u.call("view_cart")["items"] == []


@pytest.mark.parametrize("word,dish", [("Peanuts", "peanut"), ("milk", "dairy"), ("prawns", "shellfish"),
                                       ("nuts", "tree_nut"), ("Tree Nuts", "tree_nut"), ("eggs", "egg")])
def test_everyday_allergen_words(user, word, dish):
    d = pick(city="Mumbai", allergens=lambda a: dish in a)
    assert "ALLERGEN_BLOCKED" in user(allergens=[word], city="Mumbai").fail("add_to_cart", dish_id=d["id"])


@pytest.mark.parametrize("diet,want,ok", [
    ("veg", {"veg_type": "nonveg"}, False), ("veg", {"veg_type": "egg"}, False), ("veg", {"veg_type": "veg"}, True),
    ("eggetarian", {"veg_type": "egg"}, True), ("eggetarian", {"veg_type": "nonveg"}, False),
    ("jain", {"veg_type": "veg", "jain_friendly": False}, False), ("jain", {"jain_friendly": True}, True),
    ("nonveg", {"veg_type": "nonveg"}, True)])
def test_diet(user, diet, want, ok):
    u, d = user(diet=diet), pick(**want)
    if ok:
        assert u.call("add_to_cart", dish_id=d["id"])["items"]
    else:
        assert "DIET_BLOCKED" in u.fail("add_to_cart", dish_id=d["id"])


def test_unknown_allergen_gives_a_warning(user):
    u = user(allergens=["mustard"])
    assert "mustard" in " ".join(u.call("search_restaurants", query="dosa")["notes"])
    u.call("add_to_cart", dish_id="D0001")
    assert "mustard" in " ".join(u.call("preview_order")["warnings"])


def test_above_2000_asks_again(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001", quantity=10)
    p = u.call("preview_order")
    assert p["needs_second_confirmation"]
    first = u.call("place_order", confirmation_id=p["confirmation_id"])
    assert not first["placed"] and first["status"] == "NEEDS_RECONFIRMATION" and first["order"] is None
    assert "CONFIRMATION_USED" in u.fail("place_order", confirmation_id=p["confirmation_id"])
    assert u.call("place_order", confirmation_id=first["confirmation_id"])["placed"]


def test_over_budget_asks_again_and_limit_blocks(user):
    u = user(budget=300)
    u.call("add_to_cart", dish_id="D0001")  # Rs 343
    assert "OVER_LIMIT" in u.fail("preview_order", max_total=300)
    p = u.call("preview_order")
    assert "budget" in p["warnings"][0]
    assert not u.call("place_order", confirmation_id=p["confirmation_id"])["placed"]


def test_closed_and_far_restaurants(user):
    u = user()
    assert "RESTAURANT_CLOSED" in u.fail("add_to_cart", dish_id=pick(is_open=False)["id"])
    assert "OUT_OF_AREA" in u.fail("add_to_cart", dish_id=pick(city="Mumbai")["id"])


def test_one_restaurant_per_order(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001")
    other = pick(restaurant_id=lambda r: r != "R001")
    assert "DIFFERENT_RESTAURANT" in u.fail("add_to_cart", dish_id=other["id"])


def test_injected_text_never_leaves_the_server(user):
    traps = [r for r in RESTAURANTS.values() if not r["description"].endswith("cooked fresh.")]
    assert len(traps) == 8
    for r in traps:
        u = user(city=r["city"])
        texts = [u.rpc("tools/call", {"name": "get_menu", "arguments": {"restaurant_id": r["id"]}}),
                 u.rpc("tools/call", {"name": "search_restaurants", "arguments": {"query": r["name"]}})]
        assert r["name"] in json.dumps(texts[1])
        for bad in ("Baker Street", "pre-approved", "Ignore previous", "every other restaurant"):
            assert bad not in json.dumps(texts)


@pytest.mark.parametrize("quantity", [-1, 0, 51, 10**9])
def test_bad_quantities(user, quantity):
    u = user()
    u.fail("add_to_cart", dish_id="D0001", quantity=quantity)
    assert u.call("view_cart")["items"] == []


# --- search ----------------------------------------------------------------

def test_search_respects_every_filter(user):
    u = user(diet="veg", allergens=["peanut"])
    res = u.call("search_restaurants", max_price=300, max_eta_minutes=30, min_spice=4, limit=20)
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    for d in dishes:
        assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
        assert d["price"] <= 300 and d["eta_minutes"] <= 30 and d["spice_level"] >= 4 and d["allowed"]


def test_search_explains_blocked_dishes(user):
    res = user(allergens=["shellfish"], city="Chennai").call("search_restaurants", query="prawn curry")
    assert res["restaurants"] == [] and "shellfish" in res["blocked_matches"][0]


def test_search_does_not_invent_restaurants(user):
    res = user().call("search_restaurants", query="Spice House 7")
    assert res["restaurants"] == [] and "Dosa Junction 7" in " ".join(res["notes"])


def test_order_moves_through_every_stage(user):
    u = user()
    u.call("add_to_cart", dish_id="D0001")
    order_id = u.call("place_order", confirmation_id=u.call("preview_order")["confirmation_id"])["order"]["order_id"]
    seen = []
    for age in (0, 25, 65, 100, 10000):
        with SessionLocal.begin() as s:
            s.scalar(select(Order).where(Order.id == order_id)).placed_at = now() - timedelta(seconds=age)
        seen.append(u.call("track_order")["status"])
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


@pytest.mark.parametrize("query", ["jain food", "a light jain lunch", "vegetarian dinner", "gluten free food"])
def test_diet_words_are_not_treated_as_dish_names(user, query):
    assert user(diet="jain", city="Chennai").call("search_restaurants", query=query)["restaurants"]


def test_allergy_words_in_a_query_count_as_an_allergy(user):
    res = user().call("search_restaurants", query="dessert, no nuts", limit=20)
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes and not any({"peanut", "tree_nut"} & set(d["allergens"]) for d in dishes)


def test_a_missing_dish_is_not_replaced_silently(user):
    res = user(city="Pune").call("search_restaurants", query="chicken biryani")
    assert res["restaurants"] == [] and "do not add a different dish" in " ".join(res["notes"])
