"""Cart, preview, order, tracking. All money and safety decisions happen here, in code."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import config
from .catalogue import allergen_notes
from .errors import RuleError
from .geo import travel_minutes
from .models import CartItem, Confirmation, Dish, Order, Restaurant, User, now
from .rules import check_dish, normalise_allergens, normalise_diet
from .schemas import Cart, CartLine, OrderOut, PlaceResult, Preview


def _lock(s: Session, user: User) -> None:
    """Handle one cart change per user at a time (a row lock on Postgres)."""
    s.execute(select(User.id).where(User.id == user.id).with_for_update())


def _items(s: Session, user: User) -> list[CartItem]:
    return list(s.scalars(select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.id)))


def _check_restaurant(r: Restaurant, user: User) -> None:
    if not r.is_open:
        raise RuleError("RESTAURANT_CLOSED", f"{r.name} is closed and cannot take orders.")
    if r.city != user.city:
        raise RuleError("OUT_OF_AREA", f"{r.name} is in {r.city} and cannot deliver to {user.city}.")


def _check_safe(dish: Dish, user: User, avoid_allergens: list[str] | None, diet: str | None) -> None:
    """The profile always applies. Limits from the chat can only make it stricter."""
    allergens = normalise_allergens(list(user.allergens) + list(avoid_allergens or []))
    check_dish(dish, user.diet, allergens)
    if diet:
        check_dish(dish, normalise_diet(diet), allergens)


def view_cart(s: Session, user: User) -> Cart:
    items = _items(s, user)
    if not items:
        return Cart()
    r = items[0].dish.restaurant
    lines = [CartLine(dish_id=i.dish_id, name=i.dish.name, quantity=i.quantity, unit_price=i.dish.price,
                      line_total=i.dish.price * i.quantity, veg_type=i.dish.veg_type,
                      spice_level=i.dish.spice_level) for i in items]
    return Cart(restaurant_id=r.id, restaurant_name=r.name, items=lines, total=sum(x.line_total for x in lines),
                eta_minutes=max(i.dish.prep_minutes for i in items) + travel_minutes(r, user))


def add_to_cart(s: Session, user: User, dish_id: str, quantity: int = 1, mode: str = "add",
                avoid_allergens: list[str] | None = None, diet: str | None = None) -> Cart:
    _lock(s, user)
    dish = s.get(Dish, dish_id.strip().upper())
    if dish is None:
        raise RuleError("NOT_FOUND", f"No dish with id {dish_id}.", 404)
    items = _items(s, user)
    existing = next((i for i in items if i.dish_id == dish.id), None)

    if mode == "set" and quantity == 0:  # remove the dish
        if existing:
            s.delete(existing)
            s.flush()
        return view_cart(s, user)
    if quantity < 1:
        raise RuleError("BAD_QUANTITY", "Quantity must be at least 1. To remove a dish use mode='set' and quantity=0.")

    # Safety first, so an unsafe dish is always reported as unsafe.
    _check_safe(dish, user, avoid_allergens, diet)
    _check_restaurant(dish.restaurant, user)
    if items and items[0].dish.restaurant_id != dish.restaurant_id:
        raise RuleError("DIFFERENT_RESTAURANT",
                        f"The cart has food from {items[0].dish.restaurant.name}. One order can come from only one "
                        "restaurant. Ask the user, then remove the old items first.")

    new_quantity = quantity + (existing.quantity if existing and mode == "add" else 0)
    if new_quantity > config.MAX_QUANTITY:
        raise RuleError("BAD_QUANTITY", f"At most {config.MAX_QUANTITY} of one dish.")
    if existing:
        existing.quantity = new_quantity
    else:
        s.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=new_quantity))
    s.flush()
    return view_cart(s, user)


def _cart_hash(cart: Cart, user: User) -> str:
    """A fingerprint of what the user saw. Any change to items, prices or address changes it."""
    seen = [[(i.dish_id, i.quantity, i.unit_price) for i in cart.items], cart.total, user.address]
    return hashlib.sha256(json.dumps(seen).encode()).hexdigest()


def _new_confirmation(s: Session, user: User, cart: Cart, level: int) -> str:
    # Only the newest confirmation may work, so drop older unused ones.
    s.execute(delete(Confirmation).where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None)))
    row = Confirmation(id="cnf_" + secrets.token_urlsafe(18), user_id=user.id, cart_hash=_cart_hash(cart, user),
                       level=level, expires_at=now() + timedelta(seconds=config.CONFIRMATION_TTL_SECONDS))
    s.add(row)
    s.flush()
    return row.id


def _reasons_to_ask_again(cart: Cart, user: User) -> list[str]:
    reasons = []
    if cart.total > config.RECONFIRM_ABOVE:
        reasons.append(f"The total of Rs {cart.total} is above Rs {config.RECONFIRM_ABOVE}.")
    if user.budget is not None and cart.total > user.budget:
        reasons.append(f"The total of Rs {cart.total} is above the user's budget of Rs {user.budget}.")
    return reasons


def _recheck_cart(s: Session, user: User, avoid_allergens: list[str] | None = None, diet: str | None = None) -> Cart:
    """Run every rule again. The profile or the restaurant may have changed since adding."""
    items = _items(s, user)
    if not items:
        raise RuleError("EMPTY_CART", "The cart is empty.")
    for item in items:
        _check_restaurant(item.dish.restaurant, user)
        _check_safe(item.dish, user, avoid_allergens, diet)
    return view_cart(s, user)


def preview_order(s: Session, user: User, max_total: int | None = None,
                  avoid_allergens: list[str] | None = None, diet: str | None = None) -> Preview:
    _lock(s, user)
    cart = _recheck_cart(s, user, avoid_allergens, diet)
    if max_total is not None and cart.total > max_total:
        raise RuleError("OVER_LIMIT", f"The total is Rs {cart.total}, above the limit of Rs {max_total}. Change the cart.")
    reasons = _reasons_to_ask_again(cart, user)
    return Preview(
        confirmation_id=_new_confirmation(s, user, cart, level=1),
        expires_in_seconds=config.CONFIRMATION_TTL_SECONDS, cart=cart, delivery_address=user.address,
        needs_second_confirmation=bool(reasons), warnings=reasons + allergen_notes(user.allergens),
        message="Show this to the user and wait for a clear yes. Nothing has been ordered yet.")


def place_order(s: Session, user: User, confirmation_id: str) -> PlaceResult:
    _lock(s, user)
    row = s.scalar(select(Confirmation).where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id))
    if row is None:
        raise RuleError("INVALID_CONFIRMATION", "Unknown or replaced confirmation id. Call preview_order first.")
    if row.used_at is not None:
        raise RuleError("CONFIRMATION_USED", "This confirmation id was already used. Call preview_order again.")
    if row.expires_at <= now():
        raise RuleError("CONFIRMATION_EXPIRED", "This confirmation id has expired. Call preview_order again.")
    cart = _recheck_cart(s, user)
    if row.cart_hash != _cart_hash(cart, user):
        raise RuleError("CART_CHANGED", "The cart or address changed after the preview. Call preview_order again.")

    # Use the id up in one step, so two requests at the same moment cannot both win.
    used = s.execute(update(Confirmation).where(Confirmation.id == row.id, Confirmation.used_at.is_(None))
                     .values(used_at=now()))
    if used.rowcount != 1:
        raise RuleError("CONFIRMATION_USED", "This confirmation id was already used.")

    reasons = _reasons_to_ask_again(cart, user)
    if reasons and row.level == 1:
        return PlaceResult(
            placed=False, status="NEEDS_RECONFIRMATION", confirmation_id=_new_confirmation(s, user, cart, level=2),
            message="NOT ordered. " + " ".join(reasons) +
                    " Ask the user again. Only if they say yes, call place_order with this new confirmation id.")

    items = _items(s, user)
    restaurant = items[0].dish.restaurant
    order = Order(id="ORD" + secrets.token_hex(4).upper(), user_id=user.id, restaurant_id=restaurant.id,
                  items=[line.model_dump() for line in cart.items], total=cart.total, address=user.address,
                  prep_minutes=max(i.dish.prep_minutes for i in items),
                  travel_minutes=travel_minutes(restaurant, user), placed_at=now())
    s.add(order)
    s.execute(delete(CartItem).where(CartItem.user_id == user.id))
    s.flush()
    return PlaceResult(placed=True, status="PLACED", order=order_out(order), message="Order placed.")


# --- Order simulator -------------------------------------------------------
# The status is worked out from the clock, not changed by a background job.
# So it stays correct even if the server sleeps or restarts.

def _stage_times(o: Order) -> list[tuple[str, datetime]]:
    out = config.PREPARE_AFTER + o.prep_minutes * config.SECONDS_PER_MINUTE
    seconds = [("PLACED", 0), ("ACCEPTED", config.ACCEPT_AFTER), ("PREPARING", config.PREPARE_AFTER),
               ("OUT_FOR_DELIVERY", out), ("DELIVERED", out + o.travel_minutes * config.SECONDS_PER_MINUTE)]
    return [(name, o.placed_at + timedelta(seconds=sec)) for name, sec in seconds]


def order_out(o: Order) -> OrderOut:
    end = o.cancelled_at or now()
    reached = [(name, at) for name, at in _stage_times(o) if at <= end] or [("PLACED", o.placed_at)]
    status = "CANCELLED" if o.cancelled_at else reached[-1][0]
    timeline = {name: at.isoformat(timespec="seconds") for name, at in reached}
    if o.cancelled_at:
        timeline["CANCELLED"] = o.cancelled_at.isoformat(timespec="seconds")
    return OrderOut(order_id=o.id, status=status, restaurant_name=o.restaurant.name, items=o.items, total=o.total,
                    delivery_address=o.address, eta_minutes=o.prep_minutes + o.travel_minutes, timeline=timeline,
                    can_cancel=status in ("PLACED", "ACCEPTED"))


def get_order(s: Session, user: User, order_id: str | None = None) -> Order:
    q = select(Order).where(Order.user_id == user.id)  # always filtered by owner
    if order_id:
        q = q.where(Order.id == order_id.strip().upper())
    order = s.scalar(q.order_by(Order.placed_at.desc()).limit(1).with_for_update(of=Order))
    if order is None:
        raise RuleError("NOT_FOUND", "No such order for this user.", 404)
    return order


def list_orders(s: Session, user: User) -> list[OrderOut]:
    rows = s.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(20))
    return [order_out(o) for o in rows]


def cancel_order(s: Session, user: User, order_id: str) -> OrderOut:
    order = get_order(s, user, order_id)
    current = order_out(order)
    if not current.can_cancel:
        raise RuleError("CANNOT_CANCEL", f"The order is {current.status} and can no longer be cancelled.")
    order.cancelled_at = now()
    s.flush()
    return order_out(order)
