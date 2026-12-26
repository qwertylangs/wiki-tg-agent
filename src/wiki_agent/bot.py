"""Личный Telegram-чат. Все решения по содержанию принимает Codex."""
import asyncio
import http.client
import logging
from pathlib import Path
import sys

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import Message
from aiogram.utils.token import TokenValidationError, validate_token

from wiki_agent.rpc import IMPORT, post


def config(path):
    try:
        values = {}
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep:
                values[key.strip()] = value.strip().strip("'\"")
        token = values["TELEGRAM_BOT_TOKEN"]
        owner = values["TELEGRAM_OWNER_ID"]
        validate_token(token)
        if not owner.isascii() or not owner.isdecimal() or int(owner) < 1:
            raise ValueError
        return token, int(owner)
    except (OSError, KeyError, ValueError, TokenValidationError):
        sys.exit("Проверь TELEGRAM_OWNER_ID и TELEGRAM_BOT_TOKEN.")


def urls(message):
    entities = message.entities if message.text else message.caption_entities
    for entity in entities or []:
        if entity.type == "text_link" and entity.url:
            url = entity.url
        elif entity.type == "url":
            url = entity.extract_from(message.text or message.caption)
        else:
            continue
        if url.startswith(("https://", "http://")):
            yield url


def request(message, owner):
    if (message.chat.type != "private" or not message.from_user
            or message.from_user.id != owner or message.from_user.is_bot):
        return None
    if message.forward_origin:
        original = message
        data = {"question": IMPORT, "forwarded": True}
        if not (message.text or message.caption or "").strip():
            # Telegram присылает каждое вложение альбома отдельным сообщением.
            return None if message.media_group_id else {}
    elif message.text and message.text.strip() and not message.text.startswith("/"):
        data = {"question": message.text}
        original = message.reply_to_message
    else:
        return None
    links = list(urls(message))
    if original and (original.text or original.caption):
        data["material"] = original.text or original.caption
        if original is not message:
            links.extend(urls(original))
        source = original.forward_origin
        if source and source.type == "channel" and source.chat.username:
            data["source"] = f"https://t.me/{source.chat.username}/{source.message_id}"
    if links:
        data["links"] = list(dict.fromkeys(links))
    return data


def chunks(text, limit=4096):
    while len(text) > limit:
        end = limit
        for split in ("\n\n", "\n", " "):
            pos = text.rfind(split, 0, limit)
            if pos > 0 and text[:pos].strip():
                end = pos + len(split)
                break
        yield text[:end]
        text = text[end:]
    if text:
        yield text


async def deliver(method, text):
    try:
        return await method(text, parse_mode=None)
    except TelegramRetryAfter as error:
        await asyncio.sleep(error.retry_after)
        return await method(text, parse_mode=None)


async def handle(message: Message, owner: int):
    data = request(message, owner)
    if data is None:
        return
    if not data:
        await deliver(message.answer, "Пришли текст или публичную ссылку.")
        return
    status = await deliver(message.answer, "Обрабатываю…")
    try:
        result = await asyncio.to_thread(post, "telegram-entry", "/ask", data)
        answer = result["text"]
    except (OSError, http.client.HTTPException, ValueError, KeyError):
        answer = "Оркестратор недоступен. Повторно запрос не запускал."
    parts = chunks(answer)
    await deliver(status.edit_text, next(parts))
    for part in parts:
        await deliver(message.answer, part)


async def main():
    token, owner = config(Path("/run/secrets/telegram"))
    dp = Dispatcher()
    dp.message.register(handle)
    async with Bot(token) as bot:
        await dp.start_polling(bot, owner=owner, allowed_updates=["message"],
                               handle_as_tasks=False, close_bot_session=False)


if __name__ == "__main__":
    # Исключения транспорта и обновления могут содержать токен и текст владельца.
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(main())
    except Exception:
        sys.exit("Ошибка подключения к Telegram. Проверь токен и сеть.")
