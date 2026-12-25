"""US-4: settings, password, change of address."""
import http.client
import json
import os
import pathlib
import sys
import threading

import keyring.backends.fail
import keyring.errors
import pytest

from test_publish import SECRET, TWO, certificate, host, note, start  # noqa: F401 (fixtures)
from treasure import notes, passwords, settings
from treasure.app import Busy, NothingLeft, NotPossible, Treasure
from treasure.publish import Ftps
from treasure.server import make_server
from treasure.settings import Settings, check, tidy_address
from treasure.store import Store


class Pretend:
    """A password store in memory."""

    def __init__(self):
        self.kept, self.broken = {}, False

    def save(self, user, password):
        if self.broken:
            raise passwords.PasswordError("no password store")
        self.kept[user] = password

    def load(self, user):
        return self.kept.get(user)


@pytest.fixture
def safe():
    return Pretend()


@pytest.fixture
def file(tmp_path):
    return tmp_path / "config" / "config.json"


@pytest.fixture
def opened(file, printer, host, safe):
    """Starts the app with whatever is in the settings file."""
    def ftps(server, *args, **more):
        real = host.ftps()
        return Ftps(server, *args, context=real._context, **more)

    def build():
        return Settings(file, lambda data: Treasure(None, Store(data), printer, None, fetch=host.fetch), safe, ftps)
    return build


@pytest.fixture
def full(notes_dir, host):
    return {"notes": str(notes_dir), "address": "t.test", "host": "localhost", "ftp_port": str(host.ftps()._port),
            "user": "someone", "folder": "site/t", "only_this_site": False, "password": SECRET}


# AC-1

def test_first_start_then_everything_works_at_once(opened, full, notes_dir, file, printer, safe):
    note(notes_dir, TWO); s = opened()
    assert s.show()["missing"] and s.app.state()["categories"] == [] and not file.exists()
    assert s.save(full) == {"wrong": {}}
    assert s.app.publish()["published"] == 2
    s.app.draw("Rings"); assert len(printer.images) == 1
    again = opened()
    assert not again.show()["missing"] and again.show()["values"]["address"] == "https://t.test/"
    again.app.draw("Rings"); assert len(printer.images) == 2
    assert (file.parent / "data/pages.json").exists()


def test_notes_alone_are_enough_to_look_around(opened, notes_dir):
    note(notes_dir, TWO); s = opened()
    assert s.save({"notes": str(notes_dir)}) == {"wrong": {}}
    state = s.app.state()
    assert state["categories"][0]["waiting"] == 2 and state["can_publish"] is False
    with pytest.raises(NothingLeft):
        s.app.draw("Rings")
    with pytest.raises(NotPossible, match="settings"):
        s.app.publish()


@pytest.mark.parametrize("field, value", [
    ("notes", ""), ("notes", "some/where"), ("notes", "/not/there"), ("notes", 5), ("address", ""),
    ("address", "https://a-very-long-name.example.org/treasure/"), ("address", "ftp://t.test/"), ("address", "t test"),
    ("host", ""), ("host", "ftp://x"), ("host", "x/y"), ("user", ""), ("user", "a\nb"), ("folder", ""), ("folder", "/"),
    ("folder", "a/../b"), ("ftp_port", "abc"), ("ftp_port", "0"), ("ftp_port", 70000), ("ftp_port", 2.5)])
def test_wrong_entry_is_named_and_nothing_is_saved(opened, full, file, safe, field, value):
    s = opened()
    assert list(s.save(full | {field: value})["wrong"]) == [field]
    assert not file.exists() and not safe.kept and s.show()["missing"]


def test_what_people_type(notes_dir):
    for text in ("t.test", " T.Test/ ", "https://t.test", "HTTPS://T.TEST/"):
        assert tidy_address(text) == "https://t.test/"
    assert tidy_address("Example.org/Finds") == "https://example.org/Finds/" and tidy_address(" ") == ""
    assert tidy_address("http://t.test/a/") == "http://t.test/a/"
    assert check({"notes": f'"{notes_dir}"'})[0]["notes"] == str(notes_dir)


def test_connection_is_tested_without_traces(opened, full, host, file, safe):
    s = opened()
    assert s.test(full) == {"wrong": {}}
    assert not {c for c, _ in host.sent} & {"STOR", "MKD", "RNFR", "DELE"}
    assert "accepted" in s.test(full | {"password": "wrong"})["problem"]
    assert "password" in s.test(full | {"password": ""})["problem"]
    assert "folder" in s.test(full | {"folder": "site/typo"})["problem"]
    assert "reached" in s.test(full | {"ftp_port": 1})["problem"]
    assert "host" in s.test({})["wrong"]
    assert not file.exists() and not safe.kept and s.show()["missing"]


@pytest.mark.parametrize("content", ["{", "[]", '{"port": "x"}', "\xff"])
def test_damaged_file_is_never_overwritten(opened, full, file, content):
    file.parent.mkdir(); file.write_bytes(content.encode("latin-1"))
    s = opened()
    assert str(file) in s.show()["damaged"]
    with pytest.raises(NotPossible):
        s.save(full)
    assert file.read_bytes() == content.encode("latin-1")


def test_old_settings_file_works_as_before(opened, notes_dir, file, tmp_path, full, safe, printer):
    note(notes_dir, TWO); file.parent.mkdir(); safe.kept["someone"] = SECRET
    old = {"notes": str(notes_dir), "data": str(tmp_path / "elsewhere"), "address": "https://t.test/", "port": 5000,
           "host": "localhost", "user": "someone", "folder": "site/t", "ftp_port": int(full["ftp_port"]), "extra": 1}
    file.write_text(json.dumps(old)); s = opened()
    assert s.port == 5000 and s.app.publish()["published"] == 2 and (tmp_path / "elsewhere/pages.json").exists()
    assert json.loads(file.read_text()) == old
    s.save(full | {"password": ""})
    new = json.loads(file.read_text())
    assert new["extra"] == 1 and new["port"] == 5000 and new["data"] == old["data"] and safe.kept == {"someone": SECRET}


def test_missing_notes_folder_does_not_stop_the_rest(opened, notes_dir, file, full, safe):
    file.parent.mkdir(); file.write_text(json.dumps({"notes": "/not/there", "address": "https://t.test/"}))
    s = opened()
    assert "not found" in s.app.state()["problems"][0]["text"] and "notes" in s.show()["wrong"]


def test_no_change_while_printing(opened, full, notes_dir, printer, file):
    note(notes_dir, TWO); s = opened(); s.save(full); s.app.publish(); before = file.read_bytes(); seen = []

    def change():
        with pytest.raises(Busy):
            s.save(full | {"address": "u.test"})
        seen.append(1)
    printer.during = change
    s.app.draw("Rings")
    assert seen and file.read_bytes() == before


def test_page_and_replies(opened, full, notes_dir):
    note(notes_dir, TWO); s = opened(); server = make_server(s.app, 0, s)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def call(method, path, body=None, token=server.token):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, {"X-Treasure-Token": token})
        r = c.getresponse()
        return r.status, r.read().decode()
    try:
        assert call("GET", "/api/settings", token="x")[0] == 403 == call("POST", "/api/settings", full, token="x")[0]
        assert call("POST", "/api/settings", [])[0] == 400
        replies = [call("POST", "/api/settings/test", full), call("POST", "/api/settings", full), call("GET", "/api/settings")]
        assert all(status == 200 and SECRET not in text and json.dumps(SECRET)[1:-1] not in text for status, text in replies)
        assert json.loads(call("GET", "/api/state")[1])["can_publish"] is True
    finally:
        server.shutdown(); server.server_close()


@pytest.mark.parametrize("platform, name, env, want", [
    ("darwin", "posix", {}, "Library/Application Support/Treasure Tool/config.json"),
    ("linux", "posix", {}, ".config/treasure-tool/config.json"),
    ("linux", "posix", {"XDG_CONFIG_HOME": "/x"}, "/x/treasure-tool/config.json")])
@pytest.mark.skipif(os.name == "nt", reason="paths of the other systems")
def test_usual_place(monkeypatch, platform, name, env, want):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(sys, "platform", platform)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert settings.default_file() == pathlib.Path.home() / want


# AC-2

def test_password_is_in_no_file(opened, full, tmp_path, notes_dir):
    note(notes_dir, TWO); s = opened(); s.save(full); s.app.publish()
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert SECRET.encode() not in f.read_bytes() and json.dumps(SECRET)[1:-1].encode() not in f.read_bytes(), f


def test_no_password_store(opened, full, file, safe):
    safe.broken = True; s = opened()
    assert "password store" in s.save(full)["wrong"]["password"]
    assert not file.exists() and s.show()["missing"]


class Backend(keyring.backends.fail.Keyring):
    priority = 5

    def __init__(self):
        self.kept = {}

    def get_password(self, service, user):
        return self.kept.get((service, user))

    def set_password(self, service, user, password):
        self.kept[service, user] = password


def test_system_store_is_used(monkeypatch):
    backend = Backend(); monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    passwords.save("me", SECRET)
    assert passwords.load("me") == SECRET and passwords.load("you") is None and backend.kept == {("treasure-tool", "me"): SECRET}


def test_plain_file_stores_are_refused(monkeypatch):
    backend = Backend(); backend.priority = 0.5
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    for action in (lambda: passwords.save("me", SECRET), lambda: passwords.load("me")):
        with pytest.raises(passwords.PasswordError):
            action()
    assert not backend.kept


def test_refusal_by_the_store_is_told_without_the_password(monkeypatch):
    class Locked(Backend):
        def get_password(self, *_):
            raise keyring.errors.KeyringLocked("no")

        def set_password(self, *_):
            raise keyring.errors.PasswordSetError(SECRET)
    monkeypatch.setattr(keyring, "get_keyring", Locked)
    with pytest.raises(passwords.PasswordError):
        passwords.load("me")
    with pytest.raises(passwords.PasswordError) as e:
        passwords.save("me", SECRET)
    assert SECRET not in str(e.value)


# AC-4

def test_change_of_address(opened, full, notes_dir, host, printer):
    note(notes_dir, "# Ring\nGold.\n"); s = opened(); s.save(full); s.app.publish(); s.app.draw("Rings")
    note(notes_dir, "# Sword\nSharp.\n"); s.app.publish()  # the ring left the notes, a player still has it
    before = host.pages(); row = s.app.record()[0]
    new = host.folder.parent / "new"; new.mkdir()
    s.save(full | {"address": "u.test", "folder": "site/new"})
    assert s.app.state()["categories"][0] == {"name": "Rings", "left": 0, "waiting": 1}
    with pytest.raises(NotPossible, match="Publish"):
        s.app.again(row["id"])
    s.app._fetch = lambda url: (new / url[-10:] / "index.html").read_bytes()
    assert s.app.publish()["published"] == 2
    assert {p.parent.name: p.read_bytes() for p in new.glob("*/index.html")} == before == host.pages()
    s.app.again(row["id"]); s.app.draw("Rings")
    assert s.app.publish()["published"] == 0


def test_pages_from_before_addresses_were_noted(opened, full, notes_dir, file):
    note(notes_dir, "# Ring\nGold.\n"); s = opened(); s.save(full)
    entry = s.app.library().categories["Rings"][0]
    store = Store(file.parent / "data"); store.add_page(entry, published=True)
    s = opened(); assert len(s.app.drawable("Rings")) == 1
    s.save(full | {"address": "u.test"}); assert s.app.drawable("Rings") == []
    s.save(full); assert len(s.app.drawable("Rings")) == 1


# AC-6

def test_example_notes_have_no_problems():
    lib = notes.load(pathlib.Path(__file__).parent.parent / "examples")
    assert lib.categories and lib.values and not lib.problems
