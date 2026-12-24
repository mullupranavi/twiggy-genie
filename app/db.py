"""Database connection and first-time loading of the dataset."""
import json

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from .config import DATA_DIR, DATABASE_URL
from .models import Base, Dish, Restaurant

if DATABASE_URL.startswith("sqlite"):
    _args = {"check_same_thread": False, "timeout": 15}
else:
    _args = {"prepare_threshold": None, "connect_timeout": 10}  # Neon shares connections, so do not store prepared queries on them
engine = create_engine(DATABASE_URL, connect_args=_args, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db() -> None:
    """Create tables and load the dataset once. Safe to run on every start."""
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as s:
        if s.scalar(select(func.count()).select_from(Restaurant)):
            return
        restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
        for row in restaurants:
            row["raw_description"] = row.pop("description")
        s.add_all(Restaurant(**row) for row in restaurants)
        s.flush()
        dishes = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
        s.add_all(Dish(**row) for row in dishes)
