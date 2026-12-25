"""US-3: random values with a label written at the table."""
import collections
import json
import threading

import pytest

from test_publish import certificate, host, note, start  # noqa: F401 (fixtures)
from test_server import make_server
from treasure import label, notes
from treasure.app import Busy, NothingLeft, NotPossible
from treasure.printer import PrinterNotReady, PrintFailed
from treasure.publish import PublishError

ASK = "---\nlabel: ask\n---\n"
VALUES = ASK + "- 3 × *Worth 25 GP.*\n- Worthless.\n"


def read(text):
    return notes.parse_values("Loot", text)


# AC-1

def test_values_and_weights():
    assert read(ASK + "- 7 × *Worth 1,000 GP.*\n* 2 x Cursed.\n+ 3x Stolen.\n- Worthless.\n\n- 5 rings\n") == (
        [(7, "*Worth 1,000 GP.*"), (2, "Cursed."), (3, "Stolen."), (1, "Worthless."), (1, "5 rings")], [])


def test_unusable_lines_are_reported():
    values, problems = read(ASK + "Hello\n- 0 × Nothing.\n- 2 × \n- Good.\n")
    assert values == [(1, "Good.")] and [p.line for p in problems] == [4, 5, 6]


def test_private_text_stays_out():
    values, problems = read(ASK + "- 2 × [[Kari|Gold]]. %%SECRET%%\n- Tin %%SECRET\n- Lead\n")
    assert values == [] and [p.line for p in problems] == [4]  # nobody can tell which part is private
    assert "SECRET" not in str(problems)
    assert read(ASK + "- 2 × [[Kari|Gold]]. %%SECRET%%\n") == ([(2, "Gold.")], [])
    values, problems = read(ASK + "- Gold.\n- Tin <!-- SECRET\n- Lead\n")
    assert values == [(1, "Gold.")] and len(problems) == 1


def test_note_without_values_is_reported():
    values, problems = read(ASK)
    assert values == [] and len(problems) == 1


def test_only_the_property_makes_a_value_note(notes_dir):
    note(notes_dir, VALUES, "Loot")
    note(notes_dir, '---\ntags: x\nLabel: "Ask"\n---\n- Tin.\n', "Quoted")
    note(notes_dir, "---\ntags: x\n---\n# Ring\nlabel: ask\n")
    note(notes_dir, "# Sword\nlabel: ask\n", "Swords")
    lib = notes.load(notes_dir)
    assert set(lib.values) == {"Loot", "Quoted"} and set(lib.categories) == {"Rings", "Swords"} and not lib.problems


def test_weights_are_respected(notes_dir, start):
    a = start()
    picks = collections.Counter(a.pick_value([(3, "A"), (1, "B")]) for _ in range(8000))
    assert 5750 < picks["A"] < 6250 and picks["A"] + picks["B"] == 8000


# AC-2

@pytest.mark.parametrize("text", ["", " \n ", "word " * 60, "Ring \U0001f48d"])
def test_unusable_text_is_refused_before_anything(notes_dir, start, host, store, printer, text):
    note(notes_dir, VALUES, "Loot"); a = start()
    with pytest.raises(NotPossible):
        a.draw_value("Loot", text)
    assert not store.pages() and not store.record() and not printer.images and not host.sent


def test_text_is_shown_as_text(notes_dir, start, host):
    note(notes_dir, ASK + "- *Worth 25 GP.*\n", "Loot")
    start().draw_value("Loot", "  Süße <b>Uhr</b> ")
    page, = host.pages().values()
    assert "<h1>Süße &lt;b&gt;Uhr&lt;/b&gt;</h1>" in page.decode() and "<em>Worth 25 GP.</em>" in page.decode()
    assert b"Loot" not in page


# AC-3

def test_same_text_twice_gives_two_treasures(notes_dir, start, host, store, printer):
    note(notes_dir, ASK + "- Tin.\n", "Loot"); a = start()
    a.draw_value("Loot", "Cup"); a.draw_value("Loot", "Cup")
    assert len(host.pages()) == 2 == len(printer.images)
    codes = [r["code"] for r in store.record()]
    assert len(set(codes)) == 2 and set(codes) == set(host.pages())
    assert [r["state"] for r in store.record()] == ["printed"] * 2
    assert printer.images[0].tobytes() == label.draw("Cup", "https://t.test/" + codes[0]).tobytes()


def test_page_is_online_before_the_label_is_printed(notes_dir, start, host, printer):
    note(notes_dir, VALUES, "Loot"); seen = []
    printer.during = lambda: seen.append(len(host.pages()))
    start().draw_value("Loot", "Cup")
    assert seen == [1]


def test_second_click_makes_nothing(notes_dir, start, host, printer):
    note(notes_dir, VALUES, "Loot"); a = start(); busy = []

    def click():
        with pytest.raises(Busy):
            a.draw_value("Loot", "Cup")
        busy.append(1)
    printer.during = click
    a.draw_value("Loot", "Cup")
    assert busy and len(host.pages()) == 1 == len(printer.images)


def test_publish_leaves_value_notes_alone(notes_dir, start, host):
    note(notes_dir, VALUES, "Loot"); note(notes_dir, "# Ring\nGold.\n"); a = start()
    assert a.publish()["published"] == 1
    a.draw_value("Loot", "Cup")
    assert a.publish() == {"published": 0, "messages": [], "questions": []}


def test_lost_host_is_refilled_with_values(notes_dir, start, host):
    note(notes_dir, VALUES, "Loot"); a = start(); a.draw_value("Loot", "Cup")
    before = host.pages()
    for p in host.folder.glob("*/index.html"):
        p.unlink(); p.parent.rmdir()
    assert a.publish_everything()["published"] == 1 and host.pages() == before


def test_page_in_the_browser(notes_dir, start, host):
    note(notes_dir, ASK + "- HIDDEN\n", "Loot"); note(notes_dir, "# Ring\nGold.\n")
    s = make_server(start(), 0)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def call(method, path, body=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10)
        c.request(method, path, body and json.dumps(body), {"X-Treasure-Token": s.token})
        r = c.getresponse()
        return r.status, r.read().decode()
    try:
        assert json.loads(call("GET", "/api/state")[1])["categories"] == [
            {"name": "Rings", "left": 0, "waiting": 1}, {"name": "Loot", "left": 1, "waiting": 0, "ask": True}]
        status, text = call("POST", "/api/draw-value", {"category": "Loot", "text": "Cup"})
        assert status == 200
        assert "HIDDEN" not in text + call("GET", "/api/state")[1] + call("GET", "/api/record")[1]
        assert call("POST", "/api/draw-value", {"category": "Loot"})[0] == 400
        assert call("POST", "/api/draw-value", {"category": "Rings", "text": "Cup"})[0] == 409
    finally:
        s.shutdown(); s.server_close()


# AC-4

def test_printer_not_ready(notes_dir, start, host, store, printer):
    note(notes_dir, VALUES, "Loot"); printer.not_ready = "cover open"
    with pytest.raises(PrinterNotReady):
        start().draw_value("Loot", "Cup")
    assert not store.pages() and not store.record() and not host.sent


def test_no_label_if_the_page_is_not_online(notes_dir, start, host, store, printer):
    note(notes_dir, ASK + "- HIDDEN\n", "Loot"); host.reachable = False
    with pytest.raises(NotPossible, match="certificate") as e:
        start().draw_value("Loot", "Cup")
    assert "HIDDEN" not in str(e.value) and not store.record() and not printer.images


def test_no_internet(notes_dir, start, host, store, printer):
    note(notes_dir, VALUES, "Loot")
    with pytest.raises(PublishError):
        start(port=1).draw_value("Loot", "Cup")
    assert not store.record() and not printer.images


@pytest.mark.parametrize("when", ["during", "before"])
def test_print_again_gives_the_same_treasure(notes_dir, start, host, store, printer, when, monkeypatch):
    note(notes_dir, VALUES, "Loot"); a = start()
    if when == "during":
        printer.fails = "no paper"
    else:  # ready at first, switched off during the upload
        answers = iter(["ready"])

        def status():
            if next(answers, None) is None:
                raise PrinterNotReady("gone")
        monkeypatch.setattr(printer, "status", status)
    with pytest.raises((PrintFailed, PrinterNotReady)):
        a.draw_value("Loot", "Cup")
    row, = store.record()
    assert row["state"] == "failed"
    printer.fails = None; monkeypatch.undo()
    a.again(row["id"])
    after, = store.record()
    assert after == row | {"state": "printed"} and list(host.pages()) == [row["code"]] and len(printer.images) == 1


def test_value_note_without_values_draws_nothing(notes_dir, start):
    note(notes_dir, ASK, "Loot")
    with pytest.raises(NothingLeft):
        start().draw_value("Loot", "Cup")


def test_without_a_host_nothing_is_drawn(notes_dir, make, store):
    note(notes_dir, VALUES, "Loot")
    with pytest.raises(NotPossible, match="set up"):
        make().draw_value("Loot", "Cup")
    assert not store.pages()
