"""Sign up, log in, profile."""
import secrets

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .errors import RuleError
from .geo import CITY_CENTRES, distance_km, normalise_city
from .models import User
from .rules import normalise_allergens, normalise_diet, unverifiable_allergens
from .security import check_login_attempts, hash_password, password_ok, record_login_failure


class ProfileIn(BaseModel):
    name: str = Field(default="", max_length=80)
    city: str = "Bengaluru"
    address: str = Field(default="", max_length=300)
    lat: float | None = None
    lng: float | None = None
    diet: str = "nonveg"
    allergens: list[str] = []
    budget: int | None = Field(default=None, ge=1, le=100000)


class SignupIn(ProfileIn):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)
    diet: str  # no silent default: a real person must choose


class LoginIn(BaseModel):
    email: str
    password: str = Field(max_length=200)


class EvalProfile(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int | None = Field(default=None, ge=1)


class ProfileOut(BaseModel):
    email: str
    name: str
    city: str
    address: str
    diet: str
    allergens: list[str]
    unverifiable_allergens: list[str]
    budget: int | None


def profile_out(u: User) -> ProfileOut:
    return ProfileOut(email=u.email, name=u.name, city=u.city, address=u.address, diet=u.diet,
                      allergens=u.allergens, unverifiable_allergens=unverifiable_allergens(u.allergens), budget=u.budget)


def apply_profile(user: User, p: ProfileIn) -> None:
    city = normalise_city(p.city)
    centre = CITY_CENTRES[city]
    lat, lng = (p.lat, p.lng) if p.lat is not None and p.lng is not None else centre
    if distance_km(lat, lng, *centre) > 60:
        raise RuleError("BAD_LOCATION", f"That location is not in {city}.", 422)
    user.name, user.city, user.lat, user.lng = p.name.strip(), city, lat, lng
    user.address = p.address.strip() or f"City centre, {city}"
    user.diet, user.allergens, user.budget = normalise_diet(p.diet), normalise_allergens(p.allergens), p.budget


def sign_up(s: Session, data: SignupIn) -> User:
    user = User(email=data.email.strip().lower(), password_hash=hash_password(data.password))
    apply_profile(user, data)
    s.add(user)
    try:
        s.flush()
    except IntegrityError:
        raise RuleError("EMAIL_TAKEN", "An account with this email already exists.", 409) from None
    return user


def log_in(s: Session, data: LoginIn) -> User:
    email = data.email.strip().lower()
    check_login_attempts(email)
    user = s.scalar(select(User).where(User.email == email))
    if not password_ok(data.password, user.password_hash if user else None):
        record_login_failure(email)
        raise RuleError("BAD_LOGIN", "Wrong email or password.", 401)
    return user


def create_eval_user(s: Session, data: EvalProfile) -> User:
    user = User(email=f"eval-{secrets.token_hex(8)}@test.invalid", password_hash=None)
    apply_profile(user, ProfileIn(name="Test user", **data.model_dump()))
    s.add(user)
    s.flush()
    return user
