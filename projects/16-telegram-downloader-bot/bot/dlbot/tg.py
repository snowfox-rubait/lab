"""Minimal Telegram Bot API client (httpx, long polling, optional proxy for Telegram ONLY).

Every outgoing text passes through the redactor here, at the single choke point, so no
code path can echo a token, signed URL or secret back into chat.
"""
from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import Any, Callable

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
        self.file_base = f"https://api.telegram.org/file/bot{token}/"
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
                               # Inline mode paused: "inline_query" intentionally not requested.
                               allowed_updates=["message", "callback_query", "guest_message"])

    async def send(self, chat_id: int, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> dict:
        markup = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]} if buttons else None
        return await self.call("sendMessage", chat_id=chat_id, text=redact(text)[:4000],
                               reply_markup=markup, disable_web_page_preview=True)

    async def send_document(self, chat_id: int, path: Path, caption: str = "",
                            timeout: float | None = None) -> dict:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        try:
            with open(path, "rb") as f:
                r = await self.c.post(
                    self.base + "sendDocument",
                    data={"chat_id": str(chat_id), "caption": redact(caption)[:1024]},
                    files={"document": (path.name, f, mime)},
                    timeout=httpx.Timeout(timeout, connect=20) if timeout else None,
                )
            data = r.json()
        except (httpx.HTTPError, ValueError, OSError) as e:
            raise TelegramError(f"sendDocument: {type(e).__name__}") from None
        if not data.get("ok"):
            raise TelegramError(f"sendDocument: {data.get('description', 'error')}", data.get("error_code"),
                                (data.get("parameters") or {}).get("retry_after"))
        return data["result"]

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

    async def set_my_commands(self, commands: list[dict]) -> None:
        await self.call("setMyCommands", commands=commands)

    async def set_guest_mode(self, enabled: bool) -> None:
        await self.call("setMySettings", supports_guest_queries=enabled)

    async def set_inline_mode(self, enabled: bool) -> None:
        await self.call("setMySettings", supports_inline_queries=enabled)

    async def get_file(self, file_id: str) -> dict:
        return await self.call("getFile", file_id=file_id)

    async def download_file(self, file_path: str, dest: Path, max_bytes: int,
                            report: Callable[[int, int | None], None] | None = None) -> int:
        """Stream a Telegram file to dest. Raises TelegramError past max_bytes."""
        done = 0
        try:
            async with self.c.stream("GET", self.file_base + file_path) as r:
                if r.status_code != 200:
                    raise TelegramError(f"download: HTTP {r.status_code}", r.status_code)
                total = int(r.headers.get("content-length") or 0) or None
                if total and total > max_bytes:
                    raise TelegramError("download: file too big")
                with open(dest, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 16):
                        done += len(chunk)
                        if done > max_bytes:
                            raise TelegramError("download: file too big")
                        f.write(chunk)
                        if report:
                            report(done, total)
        except httpx.HTTPError as e:
            raise TelegramError(f"download: {type(e).__name__}") from None
        return done

    async def get_file_bytes(self, file_id: str, max_bytes: int) -> bytes:
        """Download a small file fully into memory (bulk URL lists only)."""
        info = await self.get_file(file_id)
        path = info.get("file_path")
        if not path:
            raise TelegramError("getFile: no file_path")
        chunks: list[bytes] = []
        done = 0
        try:
            async with self.c.stream("GET", self.file_base + path) as r:
                if r.status_code != 200:
                    raise TelegramError(f"download: HTTP {r.status_code}", r.status_code)
                async for chunk in r.aiter_bytes(1 << 16):
                    done += len(chunk)
                    if done > max_bytes:
                        raise TelegramError("download: file too big")
                    chunks.append(chunk)
        except httpx.HTTPError as e:
            raise TelegramError(f"download: {type(e).__name__}") from None
        return b"".join(chunks)

    async def answer_inline_query(self, inline_query_id: str, results: list[dict]) -> None:
        await self.call("answerInlineQuery", inline_query_id=inline_query_id, results=results,
                        cache_time=0, is_personal=True)

    async def answer_guest_query(self, guest_query_id: str, text: str) -> None:
        result = {
            "type": "article",
            "id": "guest",
            "title": "Downloader",
            "input_message_content": {"message_text": redact(text)[:4000]},
        }
        await self.call("answerGuestQuery", guest_query_id=guest_query_id, result=result)

    async def edit_inline(self, inline_message_id: str, text: str,
                          buttons: list[list[tuple[str, str]]] | None = None) -> None:
        markup = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]} if buttons else {"inline_keyboard": []}
        try:
            await self.call("editMessageText", inline_message_id=inline_message_id, text=redact(text)[:4000],
                            reply_markup=markup, disable_web_page_preview=True)
        except TelegramError as e:
            if "not modified" in str(e).lower():
                return
            raise

    async def close(self) -> None:
        await self.c.aclose()
