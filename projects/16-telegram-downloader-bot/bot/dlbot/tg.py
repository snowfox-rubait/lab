"""Minimal Telegram Bot API client (httpx, long polling, optional proxy for Telegram ONLY).

Every outgoing text passes through the redactor here, at the single choke point, so no
code path can echo a token, signed URL or secret back into chat.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .redact import redact

log = logging.getLogger("dlbot.tg")


class TelegramError(Exception):
    def __init__(self, msg: str, code: int | None = None, retry_after: int | None = None):
        super().__init__(msg)
        self.code, self.retry_after = code, retry_after


class Telegram:
    def __init__(self, token: str, *, proxy: str = "", poll_timeout: int = 50):
        if not token:
            raise ValueError("DLBOT_TOKEN is not set")
        self.base = f"https://api.telegram.org/bot{token}/"
        self.poll_timeout = poll_timeout
        self.c = httpx.AsyncClient(proxy=proxy or None, trust_env=False,
                                   timeout=httpx.Timeout(poll_timeout + 15, connect=20))

    async def call(self, method: str, **params: Any) -> Any:
        params = {k: v for k, v in params.items() if v is not None}
        try:
            r = await self.c.post(self.base + method, json=params)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise TelegramError(f"{method}: {type(e).__name__}") from None
        if not data.get("ok"):
            raise TelegramError(f"{method}: {data.get('description', 'error')}", data.get("error_code"),
                                (data.get("parameters") or {}).get("retry_after"))
        return data["result"]

    async def get_updates(self, offset: int | None) -> list[dict]:
        return await self.call("getUpdates", offset=offset, timeout=self.poll_timeout,
                               allowed_updates=["message", "callback_query"])

    async def send(self, chat_id: int, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> dict:
        markup = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]} if buttons else None
        return await self.call("sendMessage", chat_id=chat_id, text=redact(text)[:4000],
                               reply_markup=markup, disable_web_page_preview=True)

    async def edit(self, chat_id: int, msg_id: int, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> None:
        markup = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]} if buttons else {"inline_keyboard": []}
        try:
            await self.call("editMessageText", chat_id=chat_id, message_id=msg_id, text=redact(text)[:4000],
                            reply_markup=markup, disable_web_page_preview=True)
        except TelegramError as e:
            if "not modified" in str(e).lower():
                return
            raise

    async def delete(self, chat_id: int, msg_id: int) -> None:
        try:
            await self.call("deleteMessage", chat_id=chat_id, message_id=msg_id)
        except TelegramError:
            pass

    async def answer(self, cb_id: str, text: str = "") -> None:
        try:
            await self.call("answerCallbackQuery", callback_query_id=cb_id, text=redact(text)[:180] or None)
        except TelegramError:
            pass

    async def me(self) -> dict:
        return await self.call("getMe")

    async def close(self) -> None:
        await self.c.aclose()
