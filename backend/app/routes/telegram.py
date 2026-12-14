import logging

from fastapi import APIRouter, Depends, Request

from app.auth import get_current_user
from app.config import TELEGRAM_WEBHOOK_SECRET
from app.models.telegram import LinkCodeOut
from app.services import telegram_ingest_service

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/api/telegram", tags=["telegram"])


@router.post("/webhook")
async def webhook(request: Request):
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if not TELEGRAM_WEBHOOK_SECRET or secret != TELEGRAM_WEBHOOK_SECRET:
        return {"ok": True}
    try:
        update = await request.json()
        telegram_ingest_service.handle_update(update)
    except Exception:
        logger.exception("[telegram] webhook processing failed")
    return {"ok": True}


@router.post("/link-code", response_model=LinkCodeOut)
def link_code(user_id: str = Depends(get_current_user)):
    return telegram_ingest_service.create_link_code(user_id)
