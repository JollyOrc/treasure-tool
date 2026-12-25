"""US-1 | AC-7: serves the page to this Mac only."""
import http.server
import json
import os
import pathlib
import secrets
import threading

from treasure.app import NotPossible
from treasure.printer import PrinterError
from treasure.publish import PublishError
from treasure.store import StoreDamaged

PAGE = pathlib.Path(__file__).with_name("page.html")
HELLO = "treasure-tool"


def make_server(app, port, settings=None):
    token = secrets.token_urlsafe(24)

    def printer(_):
        try:
            return {"ready": True, "text": app.printer_status()}
        except (PrinterError, NotPossible) as e:
            return {"ready": False, "text": str(e)}

    def text(body, key):
        if not isinstance(body, dict) or not isinstance(body.get(key), str):
            raise ValueError(f"{key} is missing")
        return body[key]

    def answers(body):
        found = body.get("answers", {}) if isinstance(body, dict) else None
        if not isinstance(found, dict) or not set(map(str, found.values())) <= {"same", "new"}:
            raise ValueError("answers are missing")
        return found

    def quit_app(_):
        threading.Thread(target=server.shutdown).start()

    def fields(body):
        if not isinstance(body, dict):
            raise ValueError("the settings are missing")
        return body

    actions = {
        ("GET", "/api/state"): lambda _: app.state(),
        ("GET", "/api/printer"): printer,
        ("GET", "/api/record"): lambda _: app.record(),
        ("POST", "/api/draw"): lambda b: app.draw(text(b, "category")),
        ("POST", "/api/draw-value"): lambda b: app.draw_value(text(b, "category"), text(b, "text")),
        ("POST", "/api/again"): lambda b: app.again(text(b, "id")),
        ("POST", "/api/put-back"): lambda b: app.put_back(text(b, "id")),
        ("POST", "/api/long"): lambda b: {"text": app.long_text(text(b, "id"))},
        ("POST", "/api/publish"): lambda b: app.publish(answers(b)),
        ("POST", "/api/publish-everything"): lambda _: app.publish_everything(),
        ("POST", "/api/quit"): quit_app,
    }

    if settings:
        actions |= {
            ("GET", "/api/settings"): lambda _: settings.show(),
            ("POST", "/api/settings"): lambda b: settings.save(fields(b)),
            ("POST", "/api/settings/test"): lambda b: settings.test(fields(b)),
        }

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            """Quiet: a log would tell what was drawn."""

        def _reply(self, status, body, kind="application/json"):
            data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; "
                             "style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def _handle(self):
            """Other websites are kept out by host, origin and token."""
            own = f"127.0.0.1:{server.server_port}"
            if self.headers.get("Host") != own or self.headers.get("Origin", f"http://{own}") != f"http://{own}":
                return self._reply(403, {"error": "Not allowed"})
            if self.command == "GET" and self.path == "/":
                return self._reply(200, PAGE.read_text("utf-8").replace("{{token}}", token), "text/html")
            if self.command == "GET" and self.path == "/api/hello":
                return self._reply(200, {"app": HELLO})
            action = actions.get((self.command, self.path))
            if not action:
                return self._reply(404, {"error": "Not found"})
            if not secrets.compare_digest(self.headers.get("X-Treasure-Token", "").encode(), token.encode()):
                return self._reply(403, {"error": "The app was restarted. Reload this page."})
            try:
                size = min(int(self.headers.get("Content-Length") or 0), 10_000)
                body = json.loads(self.rfile.read(size)) if size > 0 else None
                result = action(body)
            except ValueError as e:
                return self._reply(400, {"error": str(e)})
            except (PrinterError, NotPossible, PublishError, StoreDamaged) as e:
                return self._reply(409, {"error": str(e)})
            except OSError as e:
                return self._reply(409, {"error": f"The file could not be saved: {e}"})
            except Exception as e:  # the page must get an answer, whatever happens
                return self._reply(500, {"error": f"Unexpected problem: {type(e).__name__}: {e}"})
            self._reply(200, {} if result is None else result)

        do_GET = do_POST = _handle

    class Server(http.server.ThreadingHTTPServer):
        allow_reuse_address = os.name != "nt"  # Windows would let two apps share the port

    server = Server(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.token = token
    return server
