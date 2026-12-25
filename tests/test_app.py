"""US-1 | AC-3, AC-5 and AC-6: drawing, printing, record."""
import collections
import json
import threading

import pytest

from treasure import app as app_module
from treasure.app import Busy, NothingLeft, NotPossible, Treasure
from treasure.printer import PrinterNotReady, PrintFailed
from treasure.store import Store, StoreDamaged


def note(folder, text, name="Rings"):
    (folder / f"{name}.md").write_text(text, encoding="utf-8")


FOUR = "".join(f"# Ring {i}\nText {i}\n" for i in range(4))


def test_every_entry_is_equally_likely(notes_dir, make):
    note(notes_dir, FOUR)
    a = make()
    picks = collections.Counter(a.pick(a.drawable("Rings"))["short"] for _ in range(4000))
    assert len(picks) == 4 and all(880 < n < 1120 for n in picks.values())


def test_repeats_happen(notes_dir, make, store):
    note(notes_dir, "# Ring\nGold\n")
    a = make(); a.draw("Rings"); a.draw("Rings")
    assert [r["short"] for r in store.record()] == ["Ring", "Ring"]


def test_unique_comes_once_also_after_restart(notes_dir, make, store, printer):
    note(notes_dir, "# Ring #unique\nGold\n")
    make().draw("Rings")
    for a in (make(publish=False), Treasure(notes_dir, Store(store.folder), printer, "https://t.test/")):
        with pytest.raises(NothingLeft):
            a.draw("Rings")
    assert len(printer.images) == 1


def test_making_an_entry_unique_later_keeps_its_page(notes_dir, make, store):
    note(notes_dir, "# Ring\nGold\n"); make().draw("Rings")
    note(notes_dir, "# Ring #unique\nGold\n")
    with pytest.raises(NothingLeft):
        make(publish=False).draw("Rings")


def test_unpublished_and_edited_entries_are_not_drawn(notes_dir, make, printer):
    note(notes_dir, "# Ring\nGold\n")
    with pytest.raises(NothingLeft):
        make(publish=False).draw("Rings")
    a = make()
    note(notes_dir, "# Ring\nTin\n")
    with pytest.raises(NothingLeft):
        a.draw("Rings")
    assert printer.images == []


def test_page_waiting_for_upload_is_not_drawn(notes_dir, make, store):
    note(notes_dir, "# Ring\nGold\n"); a = make(publish=False)
    page = store.add_page(a.library().categories["Rings"][0])
    assert a.drawable("Rings") == []
    store.mark_published(page["code"], address="https://t.test/")
    assert len(a.drawable("Rings")) == 1


def test_too_long_text_is_not_drawn_and_reported(notes_dir, make):
    note(notes_dir, "# " + "word " * 60 + "\nGold\n"); a = make()
    assert a.drawable("Rings") == []
    assert any("too long" in p["text"] for p in a.state()["problems"])


def test_unknown_category(make):
    with pytest.raises(NotPossible):
        make().draw("Nope")


@pytest.mark.parametrize("why", ["not found", "cover open", "no paper", "too hot"])
def test_printer_not_ready_draws_nothing(notes_dir, make, store, printer, why):
    note(notes_dir, "# Ring #unique\nGold\n"); a = make(); printer.not_ready = why
    with pytest.raises(PrinterNotReady, match=why):
        a.draw("Rings")
    assert store.record() == []
    printer.not_ready = None; a.draw("Rings")


def test_failure_keeps_draw_unseen_then_print_again(notes_dir, make, store, printer, monkeypatch):
    note(notes_dir, "# Ring #unique\nGold\n"); a = make(); printer.fails = "no paper"
    urls = []
    real = app_module.label.draw
    monkeypatch.setattr(app_module.label, "draw", lambda t, u: urls.append((t, u)) or real(t, u))
    with pytest.raises(PrintFailed):
        a.draw("Rings")
    assert a.record()[0]["short"] is None and a.state()["failed"][0]["category"] == "Rings"
    assert "Ring\"" not in json.dumps(a.state()["failed"])
    with pytest.raises(NothingLeft):
        a.draw("Rings")
    printer.fails = None
    a.again(a.record()[0]["id"])
    assert urls[0] == urls[1] and len(store.record()) == 1
    assert a.record()[0]["short"] == "Ring" and a.state()["failed"] == []


def test_put_back(notes_dir, make, printer):
    note(notes_dir, "# Ring #unique\nGold\n"); a = make(); a.draw("Rings")
    i = a.record()[0]["id"]; a.put_back(i); a.draw("Rings")
    with pytest.raises(NotPossible):
        a.again(i)
    with pytest.raises(NotPossible):
        a.put_back(i)
    assert len(printer.images) == 2


def test_failed_reprint_leaves_label_printed(notes_dir, make, printer):
    note(notes_dir, "# Ring\nGold\n"); a = make(); a.draw("Rings"); printer.fails = "x"
    with pytest.raises(PrintFailed):
        a.again(a.record()[0]["id"])
    assert a.record()[0]["state"] == "printed"


def test_reprint_after_note_was_edited(notes_dir, make, store):
    note(notes_dir, "# Ring\nGold\n"); a = make(); a.draw("Rings"); note(notes_dir, "# Other\nTin\n")
    i = a.record()[0]["id"]; a.again(i)
    assert a.long_text(i) == "Gold"


def test_two_quick_clicks_print_one_label(notes_dir, make, printer):
    note(notes_dir, FOUR); a = make()
    inside, go = threading.Event(), threading.Event()
    printer.during = lambda: (inside.set(), go.wait(5))
    t = threading.Thread(target=a.draw, args=("Rings",)); t.start()
    assert inside.wait(5)
    with pytest.raises(Busy):
        a.draw("Rings")
    with pytest.raises(Busy):
        a.put_back(a.record()[0]["id"])
    go.set(); t.join(5)
    assert len(printer.images) == 1


def test_app_killed_while_printing_shows_as_failed(notes_dir, make, store, printer):
    note(notes_dir, "# Ring #unique\nGold\n"); a = make()

    def die():
        raise KeyboardInterrupt
    printer.during = die
    with pytest.raises(KeyboardInterrupt):
        a.draw("Rings")
    printer.during = None
    b = make(publish=False)
    assert len(b.state()["failed"]) == 1
    with pytest.raises(NothingLeft):
        b.draw("Rings")


def test_record_has_time_category_and_hides_long_text(notes_dir, make):
    note(notes_dir, "# Ring\nHIDDEN\n"); a = make(); a.draw("Rings"); r = a.record()[0]
    assert r["category"] == "Rings" and r["time"][:2] == "20" and "HIDDEN" not in json.dumps([r, a.state()])
    assert a.long_text(r["id"]) == "HIDDEN"


def test_crash_while_saving_keeps_old_record(notes_dir, make, store, printer, monkeypatch):
    note(notes_dir, FOUR); a = make(); a.draw("Rings"); before = store.record()

    def crash(*_):
        raise OSError("disk full")
    monkeypatch.setattr("treasure.store.os.replace", crash)
    with pytest.raises(OSError):
        a.draw("Rings")
    assert store.record() == before and len(printer.images) == 1
    assert [p.name for p in store.folder.iterdir() if p.suffix == ".tmp"] == []


@pytest.mark.parametrize("junk", [b"{broken", b"", b"{}", b'[{"id": 1}]', b"\xff"])
def test_damaged_record_is_reported_never_overwritten(notes_dir, make, store, printer, junk):
    note(notes_dir, FOUR); a = make(); a.draw("Rings")
    f = store.folder / "record.json"; f.write_bytes(junk)
    for b in (a, make(publish=False)):
        with pytest.raises(StoreDamaged):
            b.draw("Rings")
        assert "record.json" in b.state()["damaged"]
    assert f.read_bytes() == junk and len(printer.images) == 1
