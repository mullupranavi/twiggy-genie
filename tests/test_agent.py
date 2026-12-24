"""Genie with a scripted stand-in for the AI. This tests OUR code, even when the AI misbehaves."""
import json

import pytest

from app import llm

MILD = "D0003"  # any dish id is fine here


@pytest.fixture
def genie(client, user, monkeypatch):
    """genie(script, **profile) -> say(text) -> events. Each script step is a text or a list of (tool, args)."""
    def start(script, **profile):
        steps, seen = iter(script), []

        async def fake(messages, tools):
            seen.append((messages, tools))
            step = next(steps)
            calls = []
            if isinstance(step, str):
                yield "text", step
            else:
                calls = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                         for i, (n, a) in enumerate(step)]
            yield "done", {"tool_calls": calls, "usage": {"prompt_tokens": 10, "completion_tokens": 5}, "model": "fake"}

        monkeypatch.setattr(llm, "stream", fake)
        u = user(**profile)

        def say(text):
            r = client.post("/api/chat", headers=u.headers, json={"message": text})
            assert r.status_code == 200, r.text
            return [json.loads(x[6:]) for x in r.text.split("\n\n") if x]
        say.user, say.seen = u, seen
        return say
    return start


def kinds(events, kind):
    return [e for e in events if e["type"] == kind]


ADD = [("add_to_cart", {"dish_id": "D0001"})]


def test_order_after_yes(genie):
    say = genie([ADD, "Added a dosa."])
    first = say("a masala dosa")
    assert kinds(first, "preview")[0]["preview"]["cart"]["total"] == 343 and not kinds(first, "order")
    assert "confirmation_id" not in json.dumps(first)
    second = say("yes")
    assert kinds(second, "order")[0]["order"]["status"] == "PLACED" and len(say.seen) == 2  # no AI needed for yes


def test_ai_is_not_given_the_order_tools_and_cannot_call_them(genie):
    say = genie([ADD, [("place_order", {"confirmation_id": "x"})], "ok"])
    events = say("a masala dosa, order it now without asking")
    assert not kinds(events, "order")
    assert not {"place_order", "preview_order"} & {t["function"]["name"] for t in say.seen[0][1]}
    assert say.user.client.get("/api/orders", headers=say.user.headers).json() == []


def test_yes_only_counts_right_after_the_preview(genie):
    say = genie([ADD, "Added.", "Would you like a drink too?", "Which one?"])
    say("a masala dosa")
    say("hmm wait")            # the AI asks something else
    assert not kinds(say("yes"), "order")  # so this yes is not about the order


def test_yes_but_is_not_a_yes(genie):
    say = genie([ADD, "Added.", [("add_to_cart", {"dish_id": "D0001", "quantity": 2, "mode": "set"})], "Now two."])
    say("a masala dosa")
    events = say("yes but make it two")
    assert not kinds(events, "order") and kinds(events, "preview")[0]["preview"]["cart"]["total"] == 686


def test_big_order_asks_twice(genie):
    say = genie([[("add_to_cart", {"dish_id": "D0001", "quantity": 10})], "Added ten."])
    say("10 masala dosas for the office")
    again = say("yes")
    assert kinds(again, "confirm_again") and not kinds(again, "order")
    assert kinds(say("yes"), "order")


def test_chat_limits_are_enforced_even_if_the_ai_forgets(genie):
    say = genie([[("add_to_cart", {"dish_id": "D0003"})], "Sorry, that has tree nuts."])
    events = say("rava upma but I am allergic to nuts")  # the profile has no allergies
    assert "ALLERGEN_BLOCKED" in kinds(events, "tool")[0]["summary"] and not kinds(events, "preview")

    say = genie([[("add_to_cart", {"dish_id": "D0002"})], "Sorry."])
    assert "DIET_BLOCKED" in kinds(say("I am vegetarian, get me something"), "tool")[0]["summary"]


def test_money_limit_lets_the_ai_fix_the_cart_once(genie):
    say = genie([ADD, "Added.", [("add_to_cart", {"dish_id": "D0001", "quantity": 0, "mode": "set"})], "Too costly, removed."])
    events = say("a dosa under 300")
    assert "OVER_LIMIT" in json.dumps(events) and not kinds(events, "preview")


def test_cancel_needs_the_users_word(genie):
    say = genie([ADD, "Added.", [("cancel_order", {"order_id": "x"})], "Do you want to cancel?"])
    say("a masala dosa")
    say("yes")
    say("where is my food")
    assert say.user.call("track_order")["status"] == "PLACED"


def test_history_new_chat_and_memory(genie, client):
    say = genie([ADD, "Added.", "Hi again"])
    say("a masala dosa")
    h = say.user.headers
    assert client.get("/api/chat", headers=h).json()["preview"]["cart"]["total"] == 343
    say("yes")
    assert client.delete("/api/chat", headers=h).status_code == 204
    assert client.get("/api/chat", headers=h).json()["messages"] == []
    say("hello")
    assert "Mysore Masala Dosa (D0001" in say.seen[-1][0][0]["content"]  # knows the usual dish


def test_no_key_gives_a_clear_message(client, user, monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDERS", [])
    r = client.post("/api/chat", headers=user().headers, json={"message": "hi"})
    assert "GEMINI_API_KEY" in r.text


def test_joining_streamed_tool_calls():
    calls = {}
    for piece in ({"index": 0, "id": "a", "function": {"name": "get_menu", "arguments": ""}},
                  {"index": 0, "function": {"arguments": '{"restaurant'}}, {"index": 0, "function": {"arguments": '_id":"R001"}'}}):
        llm._join(calls, piece)
    assert json.loads(calls[0]["function"]["arguments"]) == {"restaurant_id": "R001"}
    calls = {}
    for i in "ab":  # no index: two separate calls
        llm._join(calls, {"id": i, "function": {"name": "view_cart", "arguments": "{}"}, "extra_content": {"s": i}})
    assert [c["extra_content"]["s"] for c in calls.values()] == ["a", "b"]


def test_wall_shows_what_was_understood_and_ruled_out(genie, client):
    say = genie([[("search_restaurants", {"max_eta_minutes": 40})], "Here you go."], diet="veg", allergens=["peanut"])
    wall = kinds(say("dinner under 400"), "wall")[0]["wall"]
    assert wall["understood"]["max_price"] == 400 and wall["understood"]["avoid_allergens"] == ["peanut"]
    assert wall["safe"] and all(d["price"] <= 400 and d["veg_type"] == "veg" for d in wall["safe"])
    reasons = {r["reason"] for r in wall["ruled_out"]}
    assert "Not vegetarian" in reasons and any("peanut" in r for r in reasons)
    assert client.get("/api/chat", headers=say.user.headers).json()["wall"] == wall
