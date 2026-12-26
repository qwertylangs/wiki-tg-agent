import asyncio
from unittest.mock import AsyncMock, Mock

from aiogram.types import Message
import pytest

from wiki_agent import bot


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


def photo_message(**fields):
    return message(text=None, photo=[
        dict(file_id="small", file_unique_id="s", width=90, height=90),
        dict(file_id="large", file_unique_id="l", width=800, height=800),
    ], **fields)


@pytest.mark.parametrize("fields", [
    {"from": None}, {"chat": {"type": "group", "id": -1}},
    {"from": {"id": 17, "is_bot": False, "first_name": "B"}},
    {"text": "/start"}, {"text": "/id abc"}, {"text": None},
    {"from": {"id": 42, "is_bot": True, "first_name":"bot"}, "forward_origin":origin}, {"text": "   "},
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


def test_forward_links():
    forward = {"type":"channel", "date":12345678, "message_id":77,
               "chat":{"id":-100, "type":"channel", "username":"testfeed"}}
    msg = message(forward_origin=forward, text=None, caption="🙂 https://a.ru X",
                  caption_entities=[dict(type="url", offset=3, length=12),
                                    dict(type="text_link", offset=16, length=1, url="https://b.ru")])
    assert bot.request(msg,42)==dict(question=bot.IMPORT,forwarded=True,
        material=msg.caption,links=["https://a.ru","https://b.ru"], source="https://t.me/testfeed/77")
    assert bot.request(msg,999) is None
    assert bot.request(message(text="/ignore",forward_origin=origin),42)==dict(
        question=bot.IMPORT,forwarded=True,material="/ignore")


def test_empty_forward(monkeypatch):
    send = AsyncMock()
    monkeypatch.setattr(Message, "answer", send)
    monkeypatch.setattr(bot,"post",Mock())
    asyncio.run(bot.handle(message(forward_origin=origin,text=None),42))
    send.assert_called_once()
    bot.post.assert_not_called()


@pytest.mark.parametrize("caption", [None, "Что показано на фото?", "https://example.com/"])
def test_direct_photo_is_ignored(monkeypatch, caption):
    send = AsyncMock()
    post = Mock()
    monkeypatch.setattr(Message, "answer", send)
    monkeypatch.setattr(bot, "post", post)
    asyncio.run(bot.handle(photo_message(caption=caption), 42))
    send.assert_not_awaited()
    post.assert_not_called()


@pytest.mark.parametrize("caption", [None, "   "])
def test_single_forwarded_photo_without_caption(monkeypatch, caption):
    send = AsyncMock()
    post = Mock()
    monkeypatch.setattr(Message, "answer", send)
    monkeypatch.setattr(bot, "post", post)
    asyncio.run(bot.handle(photo_message(forward_origin=origin, caption=caption), 42))
    send.assert_awaited_once_with("Пришли текст или публичную ссылку.", parse_mode=None)
    post.assert_not_called()


def test_forwarded_photo_post_with_link(monkeypatch):
    url = "https://example.com/article"
    channel = {"type": "channel", "date": 12345678, "message_id": 77,
               "chat": {"id": -100, "type": "channel", "username": "testfeed"}}
    item = photo_message(
        forward_origin=channel, caption="Читайте статью",
        caption_entities=[dict(type="text_link", offset=8, length=6, url=url)],
    )
    post = Mock(return_value={"text": "Сохранено"})
    monkeypatch.setattr(bot, "post", post)
    monkeypatch.setattr(Message, "answer", AsyncMock(return_value=Mock(edit_text=AsyncMock())))
    asyncio.run(bot.handle(item, 42))
    post.assert_called_once_with("telegram-entry", "/ask", {
        "question": bot.IMPORT, "forwarded": True, "material": "Читайте статью",
        "links": [url], "source": "https://t.me/testfeed/77",
    })


def test_reply_to_photo_uses_only_caption():
    photo = photo_message(caption="Схема поиска")
    reply = message(text="Объясни подпись", reply_to_message=photo)
    assert bot.request(reply, 42) == {"question": "Объясни подпись", "material": "Схема поиска"}


@pytest.mark.parametrize("caption_index", [0, 3, 6, None])
def test_forwarded_album(monkeypatch, caption_index):
    status = Mock(edit_text=AsyncMock())
    send = AsyncMock(return_value=status)
    monkeypatch.setattr(Message, "answer", send)
    post = Mock(return_value={"text": "Сохранено"})
    monkeypatch.setattr(bot, "post", post)
    url = "https://example.com/article"

    async def forward():
        for i in range(7):
            fields = {}
            if i == caption_index:
                fields["caption"] = "Статья"
                fields["caption_entities"] = [dict(type="text_link", offset=0, length=6, url=url)]
            item = photo_message(message_id=i + 1, forward_origin=origin,
                                 media_group_id="album", **fields)
            await bot.handle(item, 42)

    asyncio.run(forward())
    if caption_index is None:
        post.assert_not_called()
        send.assert_not_awaited()
        return
    post.assert_called_once_with("telegram-entry", "/ask", {
        "question": bot.IMPORT, "forwarded": True, "material": "Статья", "links": [url],
    })
    send.assert_awaited_once_with("Обрабатываю…", parse_mode=None)
    status.edit_text.assert_awaited_once_with("Сохранено", parse_mode=None)
