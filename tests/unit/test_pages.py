from email.message import Message
from unittest.mock import Mock

import pytest

from wiki_agent.wiki import pages


def test_sources(monkeypatch):
    fetch = Mock(return_value="Материал")
    monkeypatch.setattr(pages, "read", fetch)
    url = "https://example.org/post"
    result = pages.sources({"question": "Разбери", "material": "см. " + url,
                            "links": [url], "source": "https://t.me/channel/1"})
    assert result == {url: "Материал"}
    fetch.assert_called_once_with(url)


def test_source_scope(monkeypatch):
    fetch = Mock(return_value="Материал")
    monkeypatch.setattr(pages, "read", fetch)
    links = [f"https://example.org/{i}" for i in range(5)]
    result = pages.sources({"question": "Разбери", "links": links})
    assert list(result) == links[:4]
    assert fetch.call_count == 4


def test_linked_source(monkeypatch):
    url = "https://example.org/post"
    paper = "https://example.org/paper"
    text = f"[Исследование]({paper}) [Реклама](https://example.org/ads)"
    fetch = Mock(side_effect=[text, "Данные"])
    monkeypatch.setattr(pages, "read", fetch)
    assert pages.sources({"question": url}) == {url: text, paper: "Данные"}
    assert fetch.call_count == 2


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.1.1", "169.254.169.254", "::1", "fc00::1"])
def test_block_redirect(monkeypatch, ip):
    redirect = Mock(status=302)
    redirect.getheader.return_value = "https://internal.example/"
    conn = Mock()
    conn.getresponse.return_value = redirect
    monkeypatch.setattr(pages.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 443))])
    connect = pages.connect
    monkeypatch.setattr(pages, "connect", lambda url: (conn, pages.urlsplit(url))
                        if url == "https://example.org/" else connect(url))
    with pytest.raises(ValueError):
        pages.read("https://example.org/")
    conn.request.assert_called_once()


@pytest.mark.parametrize("kind", ["text/markdown", "text/html", "application/pdf"])
def test_content(monkeypatch,kind):
    page = Mock(status=200, headers=Message())
    page.headers["Content-Type"] = kind
    page.read.return_value = b"<article>text</article>" if kind=="text/html" else b"text"
    conn = Mock()
    conn.getresponse.return_value = page
    monkeypatch.setattr(pages, "connect", lambda url: (conn, pages.urlsplit(url)))
    assert pages.read("https://example.org/") == (None if kind=="application/pdf" else "text")
