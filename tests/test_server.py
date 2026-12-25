"""US-1 | AC-7: the page in the browser."""
import http.client
import json
import re
import threading

import pytest

from treasure.server import make_server


@pytest.fixture
def web(notes_dir, make):
    (notes_dir / "Rings & 'Things'.md").write_text("# Moonring\nHIDDEN\n")
    s = make_server(make(), 0)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def call(method, path, body=None, token=True, **headers):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10)
        h = {k.replace("_", "-"): v for k, v in headers.items()}
        if token:
            h["X-Treasure-Token"] = s.token if token is True else token
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); text = r.read().decode(); c.close()
        return r.status, text, r.headers
    call.port = s.server_port
    call.address = s.server_address[0]
    yield call
    s.shutdown(); s.server_close()


NAME = "Rings & 'Things'"


def test_categories_and_printer_state(web):
    status, text, _ = web("GET", "/api/state")
    assert status == 200 and json.loads(text)["categories"] == [{"name": NAME, "left": 1, "waiting": 0}]
    assert json.loads(web("GET", "/api/printer")[1]) == {"ready": True, "text": "ready"}


def test_printer_state_names_the_cause(web, printer):
    printer.not_ready = "cover open"
    assert json.loads(web("GET", "/api/printer")[1]) == {"ready": False, "text": "cover open"}


def test_draw_does_not_tell(web, printer):
    status, text, _ = web("POST", "/api/draw", {"category": NAME})
    assert status == 200 and len(printer.images) == 1
    after = web("GET", "/api/state")[1]
    assert "Moonring" not in text + after and "HIDDEN" not in text + after
    rec = web("GET", "/api/record")[1]
    assert "Moonring" in rec and "HIDDEN" not in rec
    assert "HIDDEN" in web("POST", "/api/long", {"id": json.loads(rec)[0]["id"]})[1]


def test_failure_is_told_without_the_text(web, printer):
    printer.fails = "no paper"
    status, text, _ = web("POST", "/api/draw", {"category": NAME})
    assert status == 409 and "no paper" in text and "Moonring" not in text + web("GET", "/api/record")[1]


def test_only_this_mac_and_only_this_page(web, printer):
    assert web.address == "127.0.0.1"
    draw = ("POST", "/api/draw", {"category": NAME})
    assert web(*draw, token=False)[0] == 403
    assert web(*draw, token="wrong")[0] == 403
    assert web(*draw, Host="evil.example")[0] == 403
    assert web("GET", "/", token=False, Host="evil.example:80")[0] == 403
    assert web(*draw, Origin="https://evil.example")[0] == 403
    assert web("GET", "/api/draw")[0] == 404
    assert web("GET", "/api/record", token=False)[0] == 403
    assert printer.images == []
    assert web(*draw, Origin=f"http://127.0.0.1:{web.port}")[0] == 200


def test_page_loads_nothing_from_elsewhere(web):
    status, text, headers = web("GET", "/", token=False)
    assert status == 200 and not re.search(r"(src|href)=|https?://|@import|innerHTML", text)
    assert "default-src 'none'" in headers["Content-Security-Policy"]


@pytest.mark.parametrize("body", [None, [], {}, {"category": 5}, {"category": "Nope"}])
def test_bad_requests_get_an_answer(web, body):
    assert web("POST", "/api/draw", body)[0] in (400, 409)


def test_publish_is_offered_only_with_a_host(web):
    assert json.loads(web("GET", "/api/state")[1])["can_publish"] is False
    status, text, _ = web("POST", "/api/publish", {})
    assert status == 409 and "set up" in text
    assert web("POST", "/api/publish-everything", {})[0] == 409
    assert web("POST", "/api/publish", {"answers": {"x": 5}})[0] == 400
