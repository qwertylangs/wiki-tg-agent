"""Чтение переданных источников в wiki. Без cookies, прокси и доступа к локальной сети."""
from html.parser import HTMLParser
import http.client
from ipaddress import ip_address
import re
import socket
import ssl
from urllib.parse import urljoin, urlsplit

LIMIT = 1024 * 1024
MAX_PAGES = 4
REFERENCE = re.compile(
    r"\[(?:источник|первоисточник|исследование|документация|source|paper|study|documentation)"
    r"[^\]]*\]\((https?://[^\s)]+)\)", re.IGNORECASE
)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False
        self.link = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "nav", "footer", "svg"}:
            self.skip = True
        if tag == "a" and not self.skip:
            self.link = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "nav", "footer", "svg"}:
            self.skip = False
        if tag == "a":
            self.link = None

    def handle_data(self, data):
        if not self.skip and data.strip():
            text = data.strip()
            if self.link and self.link.startswith(("http://", "https://")):
                text = f"[{text}]({self.link})"
            self.parts.append(text)


def connect(url):
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None:
        raise ValueError("Недопустимый URL")
    port = 443 if parts.scheme == "https" else 80
    if parts.port not in (port, None):
        raise ValueError("Недопустимый порт")
    addresses = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    for _, _, _, _, addr in addresses:
        ip = ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Внутренний адрес")
    # Подключаемся к проверенному IP и проверяем сертификат по имени хоста.
    connection = http.client.HTTPConnection(parts.hostname, port, timeout=8)
    connection.sock = socket.create_connection(addresses[0][4], timeout=8)
    if port == 443:
        connection.sock = ssl.create_default_context().wrap_socket(
            connection.sock, server_hostname=parts.hostname)
    return connection, parts


def read(url):
    for _ in range(4):
        conn, parts = connect(url)
        try:
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            conn.request("GET", path, headers={"Accept": "text/html,text/plain"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader("Location"))
                continue
            kind = response.headers.get_content_type()
            if response.status != 200 or kind not in ("text/html", "text/plain", "text/markdown"):
                return None
            raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                return None
            text = raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
            if kind == "text/html":
                page = Page()
                page.feed(text)
                text = "\n".join(page.parts)
            return text[:20000].strip() or None
        finally:
            conn.close()
    return None


def fetch(url):
    try:
        return read(url)
    except (OSError, ValueError, LookupError, http.client.HTTPException):
        return None


def sources(data):
    urls = list(data.get("links", []))
    for value in (data["question"], data.get("material", "")):
        urls.extend(url.rstrip(".,;:»)") for url in re.findall(r'https?://[^\s<>"\]]+', value))
    result = {}
    # Обходим только явно помеченные ссылки на источники первого уровня.
    for url in list(dict.fromkeys(urls))[:MAX_PAGES]:
        result[url] = fetch(url)
    references = [url for text in result.values() if text for url in REFERENCE.findall(text)]
    for url in dict.fromkeys(references):
        if len(result) >= MAX_PAGES:
            break
        if url not in result:
            result[url] = fetch(url)
    return result
