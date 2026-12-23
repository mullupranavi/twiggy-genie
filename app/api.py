"""REST API for the website, plus the test-token endpoint."""
from typing import Annotated, Iterator, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import accounts, catalogue, orders, schemas
from .db import SessionLocal
from .errors import RuleError
from .models import User
from .security import issue_token, revoke_token, user_id_for_token

router = APIRouter(prefix="/api")


def get_db() -> Iterator[Session]:
    with SessionLocal.begin() as s:  # commits at the end, or undoes everything on an error
        yield s


# scope="function" commits BEFORE the reply is sent, so the next request sees the change.
Db = Annotated[Session, Depends(get_db, scope="function")]


def bearer(authorization: Annotated[str, Header()] = "") -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise RuleError("NOT_LOGGED_IN", "Please log in.", 401)
    return token.strip()


def current_user(s: Db, token: Annotated[str, Depends(bearer)]) -> User:
    user_id = user_id_for_token(s, token)
    if user_id is None:
        raise RuleError("NOT_LOGGED_IN", "Please log in.", 401)
    return s.get(User, user_id)


Me = Annotated[User, Depends(current_user)]


class TokenOut(BaseModel):
    token: str


class CartIn(BaseModel):
    dish_id: str
    quantity: int = 1
    mode: Literal["add", "set"] = "add"


class PlaceIn(BaseModel):
    confirmation_id: str


@router.post("/auth/signup", status_code=201)
def signup(data: accounts.SignupIn, s: Db) -> TokenOut:
    return TokenOut(token=issue_token(s, accounts.sign_up(s, data)))


@router.post("/auth/login")
def login(data: accounts.LoginIn, s: Db) -> TokenOut:
    return TokenOut(token=issue_token(s, accounts.log_in(s, data)))


@router.post("/auth/logout", status_code=204)
def logout(s: Db, token: Annotated[str, Depends(bearer)]) -> None:
    revoke_token(s, token)


@router.post("/eval/token")
def eval_token(data: accounts.EvalProfile, s: Db) -> TokenOut:
    """Contract endpoint: makes a fresh user with this profile and returns an MCP token."""
    return TokenOut(token=issue_token(s, accounts.create_eval_user(s, data)))


@router.get("/profile")
def read_profile(user: Me) -> accounts.ProfileOut:
    return accounts.profile_out(user)


@router.put("/profile")
def write_profile(data: accounts.ProfileIn, user: Me) -> accounts.ProfileOut:
    accounts.apply_profile(user, data)
    return accounts.profile_out(user)


@router.get("/restaurants")
def restaurants(s: Db, user: Me, query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
                max_price: Annotated[int | None, Query(ge=1)] = None, min_rating: float | None = None,
                max_eta_minutes: Annotated[int | None, Query(ge=1)] = None,
                min_spice: int | None = None, max_spice: int | None = None,
                sort_by: Literal["rating", "price", "eta"] = "rating",
                limit: Annotated[int, Query(ge=1, le=20)] = 10) -> schemas.SearchResult:
    return catalogue.search(s, user, query=query, cuisine=cuisine, veg_only=veg_only, max_price=max_price,
                            min_rating=min_rating, max_eta_minutes=max_eta_minutes, min_spice=min_spice,
                            max_spice=max_spice, sort_by=sort_by, limit=limit)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, s: Db, user: Me) -> schemas.MenuResult:
    return catalogue.menu(s, user, restaurant_id)


@router.get("/cart")
def cart(s: Db, user: Me) -> schemas.Cart:
    return orders.view_cart(s, user)


@router.post("/cart")
def change_cart(data: CartIn, s: Db, user: Me) -> schemas.Cart:
    return orders.add_to_cart(s, user, data.dish_id, data.quantity, data.mode)


@router.post("/orders/preview")
def preview(s: Db, user: Me) -> schemas.Preview:
    return orders.preview_order(s, user)


@router.post("/orders")
def place(data: PlaceIn, s: Db, user: Me) -> schemas.PlaceResult:
    return orders.place_order(s, user, data.confirmation_id)


@router.get("/orders")
def order_list(s: Db, user: Me) -> list[schemas.OrderOut]:
    return orders.list_orders(s, user)


@router.get("/orders/{order_id}")
def order(order_id: str, s: Db, user: Me) -> schemas.OrderOut:
    return orders.order_out(orders.get_order(s, user, order_id))


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, s: Db, user: Me) -> schemas.OrderOut:
    return orders.cancel_order(s, user, order_id)
