from datetime import date

from app.services.telegram_ingest_service import (
    match_category,
    normalize_amount,
    resolve_account,
    resolve_date,
)

TODAY = date(2026, 9, 1)

CATEGORIES = [
    {"id": "c1", "name": "Verdulería", "type": "expense"},
    {"id": "c2", "name": "Bar", "type": "expense"},
    {"id": "c3", "name": "Sueldo", "type": "income"},
]

ACCOUNTS = [
    {"id": "a1", "name": "Efectivo"},
    {"id": "a2", "name": "Banco Galicia"},
]


# --- normalize_amount ------------------------------------------------------- #
def test_normalize_amount_plain_integer():
    assert normalize_amount("5000") == 5000.0


def test_normalize_amount_k_suffix():
    assert normalize_amount("5k") == 5000.0
    assert normalize_amount("5.5k") == 5500.0


def test_normalize_amount_thousands_dot():
    assert normalize_amount("13.500") == 13500.0


def test_normalize_amount_ar_decimal_with_thousands():
    assert normalize_amount("1.234,50") == 1234.5


def test_normalize_amount_numeric_passthrough():
    assert normalize_amount(2500) == 2500.0
    assert normalize_amount(1234.5) == 1234.5


def test_normalize_amount_invalid_or_missing():
    assert normalize_amount(None) is None
    assert normalize_amount("") is None
    assert normalize_amount("sin monto") is None
    assert normalize_amount("0") is None
    assert normalize_amount(-10) is None


# --- resolve_date --------------------------------------------------------- #
def test_resolve_date_defaults_to_today():
    assert resolve_date(None, TODAY) == TODAY
    assert resolve_date("", TODAY) == TODAY


def test_resolve_date_future_clamped_to_today():
    assert resolve_date("2027-01-01", TODAY) == TODAY


def test_resolve_date_valid_past_kept():
    assert resolve_date("2026-08-30", TODAY) == date(2026, 8, 30)


def test_resolve_date_unparseable_falls_back():
    assert resolve_date("ayer", TODAY) == TODAY


# --- match_category ------------------------------------------------------- #
def test_match_category_exact_case_insensitive():
    assert match_category("verdulería", CATEGORIES)["id"] == "c1"
    assert match_category("BAR", CATEGORIES)["id"] == "c2"


def test_match_category_no_match_returns_none():
    assert match_category("Transporte", CATEGORIES) is None
    assert match_category(None, CATEGORIES) is None
    assert match_category("", CATEGORIES) is None


# --- resolve_account ---------------------------------------------------- #
def test_resolve_account_by_name():
    assert resolve_account("banco galicia", ACCOUNTS, None)["id"] == "a2"


def test_resolve_account_uses_default_when_no_name():
    assert resolve_account(None, ACCOUNTS, "a2")["id"] == "a2"


def test_resolve_account_first_active_when_no_default():
    assert resolve_account(None, ACCOUNTS, None)["id"] == "a1"


def test_resolve_account_none_when_no_accounts():
    assert resolve_account(None, [], None) is None
