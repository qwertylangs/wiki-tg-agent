"""Тестовый процесс внутри bot. Telegram заменён синтетическими сообщениями."""
import asyncio
from unittest.mock import AsyncMock, Mock
from pathlib import Path
from wiki_agent import bot

token, owner = bot.config(Path("/run/secrets/telegram"))


async def run():
    from aiogram.types import Message, Update
    msg = dict(message_id=5, date=12345678, chat={"id": 42, "type": "private"},
               **{"from": {"id": 42, "is_bot": False, "first_name": "A"}})
    forwarded = dict(
        msg, media_group_id="album", caption="Маяк в 16:00",
        photo=[dict(file_id="one", file_unique_id="one", width=100, height=100)],
        forward_origin={"type": "hidden_user", "date": 12345678, "sender_user_name": "author"},
    )
    reply = Message.model_validate(dict(msg, message_id=7, text="test-marker", reply_to_message=forwarded))
    edit = AsyncMock()
    Message.answer = AsyncMock(return_value=Mock(edit_text=edit))
    dp = bot.Dispatcher()
    dp.message.register(bot.handle)
    async with bot.Bot(token) as client:
        await dp.feed_update(client, Update(update_id=1, message=forwarded), owner=owner)
        extra = dict(forwarded, message_id=6, caption=None,
                     photo=[dict(file_id="two", file_unique_id="two", width=100, height=100)])
        await dp.feed_update(client, Update(update_id=2, message=extra), owner=owner)
        assert edit.await_count == 1
        assert edit.call_args.args[0] == "a"*4096
        assert Message.answer.call_args.args[0] == "b"*100
        assert Message.answer.await_count == 2
        await dp.feed_update(client, Update(update_id=3, message=reply), owner=owner)
    assert edit.await_count == 2 and edit.call_args.args[0] == "reply ok"
    Path("/tmp/complete").touch()
    await asyncio.Event().wait()


asyncio.run(run())
