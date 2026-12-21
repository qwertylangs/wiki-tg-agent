import json

import pytest

from sync_worker import NOTE
from wiki_request import exchange, handle


@pytest.mark.b2
def test_b2(scope):
    print(scope, flush=True)

    def listing():
        return {entry["Path"]: entry for entry in json.loads(exchange(scope, "list"))}

    assert listing() == {}
    exchange(scope, "seed")
    initial = listing()
    assert set(initial) == {"Index.md"}
    code, message = handle(scope, f"Создай файл «{NOTE}». Запиши ровно одну строку "
                           "«Встреча в 15:00» без кавычек с переводом строки в конце. "
                           "Другие файлы не меняй.")
    assert code == 0, message
    created = listing()
    assert set(created) == {"Index.md", NOTE}
    assert exchange(scope, "read") == "Встреча в 15:00\n".encode()
    external = "Встреча в 15:00\nМесто встречи — парк.\n"
    exchange(scope, "write", external)
    code, message = handle(scope, f"В файле «{NOTE}» замени 15:00 на 16:00. "
                           "Сохрани все остальные строки и файлы без изменений.")
    assert code == 0, message
    expected = external.replace("15:00", "16:00").encode()
    assert exchange(scope, "read") == expected
    updated = listing()
    assert set(updated) == set(created)
    assert updated["Index.md"] == initial["Index.md"]
    code, message = handle(scope, "Во сколько встреча и где? Ничего не меняй.")
    assert code == 0 and "16:00" in message and "парк" in message.lower(), message
    assert listing() == updated
    assert exchange(scope, "read") == expected
