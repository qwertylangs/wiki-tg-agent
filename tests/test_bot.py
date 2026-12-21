import asyncio
from unittest.mock import AsyncMock, Mock

from aiogram.types import Message
import pytest

import bot


def message(**fields):
    data = dict(message_id=3, date=12345678, chat={"id": 42, "type": "private"},
                text="Вопрос", **{"from": {"id": 42, "is_bot": False, "first_name": "A"}})
    return Message.model_validate(data | fields)


@pytest.mark.parametrize("owner", ["", "0", "-1", "abc", "4.5"])
def test_config(tmp_path, owner):
    f = tmp_path / "telegram"
    f.write_text(f"TELEGRAM_OWNER_ID={owner}\nTELEGRAM_BOT_TOKEN=1234:SECRET")
    with pytest.raises(SystemExit) as exc:
        bot.config(f)
    assert "SECRET" not in str(exc.value)
    f.write_text("TELEGRAM_OWNER_ID=42")
    with pytest.raises(SystemExit):
        bot.config(f)
    f.write_text("TELEGRAM_OWNER_ID=42\nTELEGRAM_BOT_TOKEN=1234:SECRET")
    assert bot.config(f) == ("1234:SECRET", 42)


origin = {"type": "hidden_user", "date": 12345678, "sender_user_name": "author"}


@pytest.mark.parametrize("fields", [
    {"from": None}, {"chat": {"type": "group", "id": -1}},
    {"from": {"id": 17, "is_bot": False, "first_name": "B"}},
    {"text": "/start"}, {"text": "/id abc"}, {"text": None},
    {"forward_origin": origin}, {"text": "   "},
])
def test_rejected(monkeypatch, fields):
    post = Mock()
    monkeypatch.setattr(bot, "post", post)
    asyncio.run(bot.handle(message(**fields), 42))
    post.assert_not_called()


@pytest.mark.parametrize("fields", [
    {"forward_origin": origin},
    {"from": {"id": 99, "is_bot": True, "first_name": "Agent"}},
    {},
    {"text": None, "caption": "Маяк в 16:00"},
])
def test_reply(monkeypatch, fields):
    source = message(**({"text": "Маяк в 16:00", "reply_to_message": message(text="history")} | fields))
    msg = message(reply_to_message=source, text="Сравни с вики")
    status = Mock(edit_text=AsyncMock())
    send = AsyncMock(return_value=status)
    monkeypatch.setattr(Message, "answer", send)
    post = Mock(return_value={"text": "ok"})
    monkeypatch.setattr(bot, "post", post)
    asyncio.run(bot.handle(msg, 42))
    post.assert_called_once_with("telegram-entry", "/ask",
                                 {"question": "Сравни с вики", "material": "Маяк в 16:00"})
    link = "https://example.com/"
    asyncio.run(bot.handle(message(text=link), 42))
    assert post.call_args.args[-1] == {"question": link}


@pytest.mark.parametrize("text,count", [("a"*4096, 1), ("b"*4097, 2),
                                       ("[[abc]]\n\n"+"🙂"*4200, 3)])
def test_send(monkeypatch, text, count):
    calls = []

    async def send(value, parse_mode):
        calls.append(("send", value, parse_mode))
        return Mock(edit_text=edit)

    async def edit(value, parse_mode):
        calls.append(("edit", value, parse_mode))

    def post(*args):
        assert calls == [("send", "Обрабатываю…", None)]
        return {"text": text}

    monkeypatch.setattr(Message, "answer", staticmethod(send))
    monkeypatch.setattr(bot, "post", post)
    asyncio.run(bot.handle(message(), 42))
    assert [c[0] for c in calls] == ["send", "edit"] + ["send"] * (count-1)
    assert all(0 < len(s) <= 4096 and m is None for _, s, m in calls)
    assert "".join(c[1] for c in calls[1:]) == text


def test_error(monkeypatch):
    status = Mock(edit_text=AsyncMock())
    monkeypatch.setattr(Message, "answer", AsyncMock(return_value=status))
    post = Mock(side_effect=OSError("SECRET"))
    monkeypatch.setattr(bot, "post", post)
    asyncio.run(bot.handle(message(), 42))
    assert "SECRET" not in str(status.edit_text.call_args)
    assert post.call_count == 1
