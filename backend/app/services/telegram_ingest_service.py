import logging
import secrets
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import APP_TIMEZONE, supabase
from app.models.transaction import TransactionCreate
from app.services import nlp_service, telegram_service
from app.services.account_service import list_accounts
from app.services.category_service import list_categories
from app.services.transaction_service import create_transaction

logger = logging.getLogger("uvicorn.error")

_LINK_CODE_TTL = timedelta(minutes=15)
_PENDING_TTL = timedelta(hours=1)
# base32-like, no ambiguous characters (0/O, 1/I/L)
_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"


# --------------------------------------------------------------------------- #
# Pure helpers (unit-tested in tests/test_telegram_normalization.py)
# --------------------------------------------------------------------------- #
def normalize_amount(raw) -> float | None:
    """Parse a human-written amount into a positive float, or None."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else None

    s = str(raw).strip().lower()
    if not s:
        return None
    for junk in ("$", " ", "ars", "pesos", "peso"):
        s = s.replace(junk, "")

    mult = 1.0
    if s.endswith("k"):
        mult = 1000.0
        s = s[:-1]

    if "." in s and "," in s:  # 1.234,50 -> 1234.50
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:  # 1234,50 -> 1234.50
        s = s.replace(",", ".")
    elif s.count(".") > 1:  # 1.234.567 -> 1234567
        s = s.replace(".", "")
    elif s.count(".") == 1:
        int_part, dec_part = s.split(".")
        if len(dec_part) == 3:  # 13.500 -> thousands separator
            s = int_part + dec_part

    try:
        value = float(s) * mult
    except ValueError:
        return None
    return value if value > 0 else None


def resolve_date(raw, today: date) -> date:
    """Return an ISO date not in the future; fall back to today."""
    if not raw:
        return today
    try:
        parsed = date.fromisoformat(str(raw)[:10])
    except (ValueError, TypeError):
        return today
    return today if parsed > today else parsed


def match_category(name, categories: list) -> dict | None:
    """Exact case-insensitive match against the given categories."""
    if not name:
        return None
    target = str(name).strip().lower()
    for category in categories:
        if category["name"].strip().lower() == target:
            return category
    return None


def resolve_account(name, accounts: list, default_account_id) -> dict | None:
    """Match by name, else the configured default, else the first active account."""
    if not accounts:
        return None
    if name:
        target = str(name).strip().lower()
        for account in accounts:
            if account["name"].strip().lower() == target:
                return account
    if default_account_id:
        for account in accounts:
            if account["id"] == default_account_id:
                return account
    return accounts[0]


# --------------------------------------------------------------------------- #
# Linking
# --------------------------------------------------------------------------- #
def create_link_code(user_id: str) -> dict:
    code = _token(8)
    expires_at = datetime.now(timezone.utc) + _LINK_CODE_TTL
    supabase.table("telegram_link_codes").insert(
        {"code": code, "user_id": user_id, "expires_at": expires_at.isoformat()}
    ).execute()
    return {"code": code, "expires_at": expires_at}


# --------------------------------------------------------------------------- #
# Update dispatch
# --------------------------------------------------------------------------- #
def handle_update(update: dict) -> None:
    try:
        message = update.get("message")
        if message and message.get("text"):
            _handle_message(message)
        elif update.get("callback_query"):
            _handle_callback(update["callback_query"])
    except Exception:
        logger.exception("[telegram] unhandled error processing update")


def _handle_message(message: dict) -> None:
    chat_id = message["chat"]["id"]
    text = message["text"].strip()

    if text.startswith("/start"):
        _redeem_start(chat_id, text)
        return

    link = _get_link(chat_id)
    if not link:
        telegram_service.send_message(
            chat_id,
            "Este chat no está vinculado. Generá un código en la app "
            "(POST /api/telegram/link-code) y enviame:\n/start <código>",
        )
        return

    user_id = link["user_id"]
    categories = list_categories(user_id)
    accounts = list_accounts(user_id)

    try:
        parsed = nlp_service.parse_message(text, categories, accounts, _today())
    except Exception:
        logger.exception("[telegram] nlp parse failed")
        telegram_service.send_message(chat_id, "No pude procesar el mensaje, probá de nuevo")
        return

    tx_type = parsed.get("type") if parsed.get("type") in ("expense", "income") else "expense"

    amount = normalize_amount(parsed.get("amount"))
    if amount is None:
        telegram_service.send_message(chat_id, "No detecté el monto, indicá el importe")
        return

    account = resolve_account(parsed.get("account_name"), accounts, link.get("default_account_id"))
    if account is None:
        telegram_service.send_message(chat_id, "No tenés cuentas cargadas en la app.")
        return

    payload = {
        "type": tx_type,
        "amount": amount,
        "description": (parsed.get("description") or text)[:255],
        "date": resolve_date(parsed.get("date"), _today()).isoformat(),
        "account_id": account["id"],
        "account_name": account["name"],
    }

    typed_categories = [c for c in categories if c["type"] == tx_type]
    category = match_category(parsed.get("category_name"), typed_categories)

    if category is None:
        pending_id = _create_pending(user_id, chat_id, "awaiting_category", payload)
        telegram_service.send_message(
            chat_id,
            f"¿Qué categoría? ({_kind_label(tx_type)} de ${_fmt(amount)})",
            reply_markup=_category_keyboard(pending_id, typed_categories),
        )
        return

    payload["category_id"] = category["id"]
    payload["category_name"] = category["name"]
    pending_id = _create_pending(user_id, chat_id, "awaiting_confirm", payload)
    telegram_service.send_message(chat_id, _summary(payload), reply_markup=_confirm_keyboard(pending_id))


def _handle_callback(cq: dict) -> None:
    try:
        telegram_service.answer_callback_query(cq["id"])
    except Exception:
        logger.warning("[telegram] answerCallbackQuery failed", exc_info=True)

    msg = cq.get("message") or {}
    chat_id = msg.get("chat", {}).get("id")
    message_id = msg.get("message_id")
    if chat_id is None or message_id is None:
        return

    parts = (cq.get("data") or "").split(":")
    action = parts[0]

    if action == "cfm" and len(parts) == 2:
        _confirm_pending(chat_id, message_id, parts[1])
    elif action == "cxl" and len(parts) == 2:
        _cancel_pending(chat_id, message_id, parts[1])
    elif action == "cat" and len(parts) == 3:
        _choose_category(chat_id, message_id, parts[1], parts[2])


# --------------------------------------------------------------------------- #
# /start redemption
# --------------------------------------------------------------------------- #
def _redeem_start(chat_id: int, text: str) -> None:
    parts = text.split()
    if len(parts) < 2:
        telegram_service.send_message(
            chat_id,
            "Para vincular este chat enviá:\n/start <código>\n"
            "El código se genera en la app (POST /api/telegram/link-code).",
        )
        return

    code = parts[1].strip()
    res = supabase.table("telegram_link_codes").select("*").eq("code", code).limit(1).execute()
    row = res.data[0] if res.data else None
    if not row or _parse_ts(row["expires_at"]) < datetime.now(timezone.utc):
        telegram_service.send_message(chat_id, "Código inválido o vencido")
        return

    supabase.table("telegram_links").delete().eq("chat_id", chat_id).neq("user_id", row["user_id"]).execute()
    supabase.table("telegram_links").upsert(
        {"user_id": row["user_id"], "chat_id": chat_id}, on_conflict="user_id"
    ).execute()
    supabase.table("telegram_link_codes").delete().eq("code", code).execute()

    telegram_service.send_message(
        chat_id,
        '✅ Chat vinculado. Mandame tus gastos, por ejemplo:\n"gaste 5000 en verduleria"',
    )


# --------------------------------------------------------------------------- #
# Pending lifecycle
# --------------------------------------------------------------------------- #
def _confirm_pending(chat_id: int, message_id: int, pending_id: str) -> None:
    # Atomically claim the row: a second ✅ tap finds nothing and can't insert twice.
    claimed = (
        supabase.table("telegram_pending")
        .delete()
        .eq("id", pending_id)
        .eq("state", "awaiting_confirm")
        .execute()
    )
    if not claimed.data:
        telegram_service.edit_message_text(chat_id, message_id, "Expiró, reenviá el mensaje")
        return

    pending = claimed.data[0]
    if _expired(pending):
        telegram_service.edit_message_text(chat_id, message_id, "Expiró, reenviá el mensaje")
        return

    p = pending["payload"]
    try:
        tx = TransactionCreate(
            type=p["type"],
            amount=p["amount"],
            description=p["description"],
            date=date.fromisoformat(p["date"]),
            category_id=p["category_id"],
            account_id=p["account_id"],
        )
        create_transaction(tx, pending["user_id"])
    except Exception:
        logger.exception("[telegram] create_transaction failed on confirm")
        telegram_service.edit_message_text(
            chat_id, message_id, "No pude cargar la transacción, reenviá el mensaje"
        )
        return

    telegram_service.edit_message_text(chat_id, message_id, "✅ Cargado")


def _cancel_pending(chat_id: int, message_id: int, pending_id: str) -> None:
    _delete_pending(pending_id)
    telegram_service.edit_message_text(chat_id, message_id, "❌ Cancelado")


def _choose_category(chat_id: int, message_id: int, pending_id: str, category_id: str) -> None:
    pending = _get_pending(pending_id)
    if not pending or pending["state"] != "awaiting_category" or _expired(pending):
        if pending:
            _delete_pending(pending_id)
        telegram_service.edit_message_text(chat_id, message_id, "Expiró, reenviá el mensaje")
        return

    match = [c for c in list_categories(pending["user_id"]) if c["id"] == category_id]
    if not match:
        _delete_pending(pending_id)
        telegram_service.edit_message_text(chat_id, message_id, "Categoría inválida, reenviá el mensaje")
        return

    payload = dict(pending["payload"])
    payload["category_id"] = category_id
    payload["category_name"] = match[0]["name"]
    updated = (
        supabase.table("telegram_pending")
        .update({"state": "awaiting_confirm", "payload": payload})
        .eq("id", pending_id)
        .eq("state", "awaiting_category")
        .execute()
    )
    if not updated.data:
        return  # a concurrent tap already moved it forward
    telegram_service.edit_message_text(
        chat_id, message_id, _summary(payload), reply_markup=_confirm_keyboard(pending_id)
    )


# --------------------------------------------------------------------------- #
# DB helpers
# --------------------------------------------------------------------------- #
def _get_link(chat_id: int) -> dict | None:
    res = supabase.table("telegram_links").select("*").eq("chat_id", chat_id).limit(1).execute()
    return res.data[0] if res.data else None


def _get_pending(pending_id: str) -> dict | None:
    res = supabase.table("telegram_pending").select("*").eq("id", pending_id).limit(1).execute()
    return res.data[0] if res.data else None


def _create_pending(user_id: str, chat_id: int, state: str, payload: dict) -> str:
    pending_id = _token(10)
    supabase.table("telegram_pending").insert(
        {"id": pending_id, "user_id": user_id, "chat_id": chat_id, "state": state, "payload": payload}
    ).execute()
    return pending_id


def _delete_pending(pending_id: str) -> None:
    supabase.table("telegram_pending").delete().eq("id", pending_id).execute()


def _expired(pending: dict) -> bool:
    return _parse_ts(pending["created_at"]) < datetime.now(timezone.utc) - _PENDING_TTL


# --------------------------------------------------------------------------- #
# Formatting / misc
# --------------------------------------------------------------------------- #
def _token(n: int) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(n))


def _today() -> date:
    return datetime.now(ZoneInfo(APP_TIMEZONE)).date()


def _parse_ts(value) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _kind_label(tx_type: str) -> str:
    return "Ingreso" if tx_type == "income" else "Egreso"


def _fmt(amount: float) -> str:
    return f"{amount:,.2f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _summary(payload: dict) -> str:
    return (
        f"{_kind_label(payload['type'])} ${_fmt(payload['amount'])}\n"
        f"Categoría: {payload.get('category_name', '—')}\n"
        f"Cuenta: {payload.get('account_name', '—')}\n"
        f"Fecha: {payload['date']}\n\n"
        "¿Confirmás?"
    )


def _confirm_keyboard(pending_id: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Confirmar", "callback_data": f"cfm:{pending_id}"},
                {"text": "❌ Cancelar", "callback_data": f"cxl:{pending_id}"},
            ]
        ]
    }


def _category_keyboard(pending_id: str, categories: list) -> dict:
    return {
        "inline_keyboard": [
            [{"text": c["name"], "callback_data": f"cat:{pending_id}:{c['id']}"}] for c in categories
        ]
    }
