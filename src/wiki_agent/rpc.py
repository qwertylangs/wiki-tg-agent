"""Закрытые HTTP-входы. Ни тела запросов, ни адреса в журнал не пишем."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


def post(host, route, payload, port=8080):
    # Один вызов без прокси, перенаправлений и повторов. Сроком управляет wiki.
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        connection.connect()
        connection.sock.settimeout(None)
        connection.request("POST", route, json.dumps(payload).encode(),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise OSError("Ошибка внутреннего сервиса")
        return json.load(response)
    finally:
        connection.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, status=200):
        data = json.dumps(body, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass

    def do_GET(self):
        self.reply({}, 200 if self.path == "/health" else 404)

    def do_POST(self):
        route = self.server.routes.get(self.path)
        if not route:
            return self.reply({}, 404)
        try:
            self.connection.settimeout(10)
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 1024 * 1024:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, OSError, RecursionError):
            return self.reply({}, 400)
        self.reply(route(body))


def server(address, routes):
    service = ThreadingHTTPServer(address, Handler)
    service.routes = routes
    return service


IMPORT = "Разбери пересланный материал и сохрани новые знания."


def valid_request(data, channel):
    if not isinstance(data, dict) or channel not in ("telegram", "terminal"):
        return False
    if data.keys() - ({"question", "material", "links", "forwarded", "source"}
                      if channel == "telegram" else {"question"}):
        return False
    question = data.get("question")
    material = data.get("material", "")
    links = data.get("links", [])
    if not (isinstance(question, str) and question.strip() and isinstance(material, str)
            and isinstance(links, list) and all(isinstance(s, str) and
                s.startswith(("http://", "https://")) for s in links)):
        return False
    if "source" in data and not (isinstance(data["source"], str)
                                  and data["source"].startswith("https://t.me/")):
        return False
    return "forwarded" not in data or (data["forwarded"] is True and question == IMPORT
                                       and bool(material.strip()))
