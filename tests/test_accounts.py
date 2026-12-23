import secrets

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Token, User


def new_account(client, **extra):
    body = {"email": f"{secrets.token_hex(5)}@example.com", "password": "correct horse", "name": "Asha",
            "city": "Pune", "address": "12 FC Road", "diet": "veg", "allergens": ["peanuts"], "budget": 400, **extra}
    return body, client.post("/api/auth/signup", json=body)


def test_signup_login_profile_logout(client):
    body, r = new_account(client)
    assert r.status_code == 201
    r = client.post("/api/auth/login", json={"email": body["email"].upper(), "password": body["password"]})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    me = client.get("/api/profile", headers=h).json()
    assert me["allergens"] == ["peanut"] and me["address"] == "12 FC Road" and "password_hash" not in me
    assert client.post("/api/auth/logout", headers=h).status_code == 204
    assert client.get("/api/profile", headers=h).status_code == 401


def test_secrets_are_stored_hashed(client):
    body, r = new_account(client)
    with SessionLocal() as s:
        user = s.scalar(select(User).where(User.email == body["email"]))
        assert body["password"] not in user.password_hash
        assert s.get(Token, r.json()["token"]) is None


def test_duplicate_wrong_password_and_lockout(client):
    body, _ = new_account(client)
    assert client.post("/api/auth/signup", json=body).status_code == 409
    codes = [client.post("/api/auth/login", json={"email": body["email"], "password": "wrong"}).status_code
             for _ in range(9)]
    assert codes == [401] * 8 + [429]


@pytest.mark.parametrize("bad", [{"diet": "keto"}, {"city": "Paris"}, {"password": "short"}, {"email": "x"}])
def test_bad_signup(client, bad):
    assert new_account(client, **bad)[1].status_code == 422


def test_diet_change_is_checked_again_before_ordering(client):
    _, r = new_account(client, diet="nonveg", allergens=[], city="Bengaluru", budget=None)
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.post("/api/cart", headers=h, json={"dish_id": "D0002"}).status_code == 200  # chicken
    client.put("/api/profile", headers=h, json={"diet": "veg", "city": "Bengaluru"})
    r = client.post("/api/orders/preview", headers=h)
    assert r.status_code == 400 and r.json()["code"] == "DIET_BLOCKED"
