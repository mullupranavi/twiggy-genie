import pytest

from app.understand import allergens_to_avoid, is_clear_yes, money_limit, stated_diet


@pytest.mark.parametrize("text,want", [
    ("yes", True), ("Yes please!", True), ("ok place the order", True), ("haan kar do", True), ("avunu", True),
    ("yes but make it two", False), ("no", False), ("don't place the order", False), ("yes, no onions", False),
    ("order", False), ("", False), ("not ok", False), ("yes?? what is the total", False)])
def test_yes(text, want):
    assert is_clear_yes(text) is want


@pytest.mark.parametrize("text,want", [
    ("something spicy under 300 that arrives in 30 minutes", 300), ("under 30 minutes", None), ("below ₹1,250", 1250),
    ("300 lopu", 300), ("within Rs. 450 please", 450), ("max 200", 200), ("2 dosas", None), ("under 45 min", None)])
def test_money(text, want):
    assert money_limit(text) == want


@pytest.mark.parametrize("text,want", [
    ("no peanuts, I am vegetarian", ["peanut"]), ("I am allergic to soy and eggs", ["egg", "soy"]),
    ("dairy-free dinner", ["dairy"]), ("without tree nuts", ["tree_nut"]), ("I have a nut allergy", ["nut"]),
    ("no, egg fried rice is fine", []), ("egg biryani", []), ("I am not allergic to peanuts", []),
    ("no problem", []), ("gluten free", ["gluten"])])
def test_allergens(text, want):
    assert allergens_to_avoid(text) == want


@pytest.mark.parametrize("text,want", [
    ("I am vegetarian", "veg"), ("we are Jain", "jain"), ("veg biryani", None), ("I'm non-veg", None)])
def test_diet(text, want):
    assert stated_diet(text) == want
