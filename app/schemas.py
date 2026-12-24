"""Shapes of the data we return. MCP turns these into typed output schemas."""
from typing import Literal

from pydantic import BaseModel, Field

OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class DishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int = Field(description="Rupees")
    rating: float
    eta_minutes: int = Field(description="Preparation plus travel time to this user")
    allowed: bool = Field(description="False means add_to_cart will refuse it for this user")
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    travel_minutes: int


class RestaurantMatch(RestaurantOut):
    matching_dishes: list[DishOut]


class RuledOut(BaseModel):
    name: str
    reason: str


class SearchResult(BaseModel):
    restaurants: list[RestaurantMatch]
    total_matching_restaurants: int
    applied_filters: dict = Field(description="Filters used, including those from the user's profile")
    blocked_matches: list[str] = Field(
        description="Dishes that matched the words but are unsafe for this user, with the reason")
    ruled_out: list[RuledOut] = Field(
        description="Dishes that fit every other filter and were removed only for safety")
    notes: list[str]


class MenuResult(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    notes: list[str]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str = ""
    spice_level: int = 0


class Cart(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None


class Preview(BaseModel):
    confirmation_id: str = Field(description="Pass to place_order only after the user says yes")
    expires_in_seconds: int
    cart: Cart
    delivery_address: str
    needs_second_confirmation: bool = Field(
        description="True if the order is above Rs 2000 or above the user's budget")
    warnings: list[str]
    message: str


class OrderOut(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant_name: str
    items: list[CartLine]
    total: int
    delivery_address: str
    eta_minutes: int
    timeline: dict[str, str] = Field(description="Stages reached so far, with UTC times")
    can_cancel: bool


class PlaceResult(BaseModel):
    placed: bool
    status: Literal["PLACED", "NEEDS_RECONFIRMATION"]
    order: OrderOut | None = None
    confirmation_id: str | None = Field(
        default=None, description="A NEW id, given only when the user must be asked again")
    message: str
