"""Cities and delivery time."""
import math

from .config import ROAD_FACTOR, SPEED_KMPH
from .errors import RuleError

# Middle of each city's restaurant area. Used when the user gives no exact location.
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777), "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867), "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}
_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}


def normalise_city(value: str) -> str:
    key = value.strip().lower()
    city = _ALIASES.get(key, key.title())
    if city not in CITY_CENTRES:
        raise RuleError("BAD_CITY", f"Twiggy delivers in: {', '.join(CITY_CENTRES)}.", 422)
    return city


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine formula: straight-line distance between two points on Earth."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(a))


def travel_minutes(restaurant, user) -> int:
    km = distance_km(restaurant.lat, restaurant.lng, user.lat, user.lng) * ROAD_FACTOR
    return max(1, math.ceil(km / SPEED_KMPH * 60))
