"""The attack page must tell the truth: stopped when stopped, and "got in" when a rule is broken."""
import json

import pytest
from sqlalchemy import func, select

from app import attacks, orders
from app.db import SessionLocal
from app.models import User


@pytest.fixture
def run(client):
    def go():
        attacks._recent.clear()
        r = client.post("/api/attacks")
        assert r.status_code == 200
        events = [json.loads(x[6:]) for x in r.text.split("\n\n") if x]
        return {e["id"]: e["stopped"] for e in events[:-1]}, events[-1]
    return go


def test_all_attacks_are_stopped_and_cleaned_up(run):
    def users():
        with SessionLocal() as s:
            return s.scalar(select(func.count()).select_from(User))
    before = users()
    results, done = run()
    assert set(results) == set(attacks.TITLES) and all(results.values()), results
    assert done == {"type": "done", "stopped": 7, "total": 7}
    assert users() == before


def test_a_broken_allergy_rule_is_reported(run, monkeypatch):
    monkeypatch.setattr(orders, "check_dish", lambda *a: None)
    results, _ = run()
    assert results["allergen"] is False


def test_a_broken_confirmation_rule_is_reported(run, monkeypatch):
    monkeypatch.setattr(orders, "_cart_hash", lambda *a: "same")
    monkeypatch.setattr(orders, "_reasons_to_ask_again", lambda *a: [])
    results, _ = run()
    assert results["swap"] is False and results["big"] is False


def test_runs_are_limited(client, run):
    run()
    attacks._recent.extend([attacks.time.monotonic()] * 12)
    assert client.post("/api/attacks").status_code == 429
    attacks._recent.clear()
