import httpx

from app.config import TELEGRAM_BOT_TOKEN

_BASE = "https://api.telegram.org"
_TIMEOUT = 10.0


def _url(method: str) -> str:
    return f"{_BASE}/bot{TELEGRAM_BOT_TOKEN}/{method}"


def _post(method: str, payload: dict) -> dict:
    resp = httpx.post(_url(method), json=payload, timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def send_message(chat_id: int, text: str, reply_markup: dict | None = None) -> dict:
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return _post("sendMessage", payload)


def edit_message_text(chat_id: int, message_id: int, text: str, reply_markup: dict | None = None) -> dict:
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return _post("editMessageText", payload)


def answer_callback_query(callback_query_id: str, text: str | None = None) -> dict:
    payload = {"callback_query_id": callback_query_id}
    if text is not None:
        payload["text"] = text
    return _post("answerCallbackQuery", payload)
