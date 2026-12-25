"""US-2 | AC-2 to AC-7: publishing, against a real encrypted FTP and web server."""
import datetime
import functools
import http.server
import json
import os
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler, TLS_FTPHandler
from pyftpdlib.ioloop import IOLoop
from pyftpdlib.servers import FTPServer

from treasure.app import Busy, NothingLeft, Treasure
from treasure.publish import Ftps, PublishError, check_folder, fetch

SECRET = "pass word'\"$x§"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@pytest.fixture(scope="session")
def certificate(tmp_path_factory):
    d = tmp_path_factory.mktemp("cert")
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (d / "cert").write_bytes(cert.public_bytes(pem))
    (d / "both").write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                             + cert.public_bytes(pem))
    return d


@pytest.fixture
def host(tmp_path, certificate):
    """A web host: folder 'site/t' is served, next to somebody else's files."""
    root = tmp_path / "root"
    (root / "site/t").mkdir(parents=True)
    (root / "site/other.html").write_text("other website")
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=root / "site/t"))
    threading.Thread(target=web.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    accounts = DummyAuthorizer()
    accounts.add_user("someone", SECRET, str(root), perm="elradfmwMT")
    accounts.add_user("caged", SECRET, str(root / "site/t"), perm="elradfmwMT")
    stops, commands = [], []

    def serve(kind, **settings):
        def pre(self, line, cmd, arg):
            commands.append((cmd, arg))
            return kind.pre_process_command(self, line, cmd, arg)

        def received(self, file):
            Host.files += 1
            if Host.lose_after and Host.files >= Host.lose_after:
                self.close()
        handler = type("Handler", (kind,), {"authorizer": accounts, "pre_process_command": pre, "auth_failed_timeout": 0,
                                            "on_file_received": received, "log": lambda *a, **k: None, **settings})
        s = FTPServer(("localhost", 0), handler, ioloop=IOLoop())
        end = threading.Event()

        def run():
            while not end.is_set():
                s.ioloop.loop(0.01, blocking=False)
        t = threading.Thread(target=run, daemon=True); t.start()
        stops.append(lambda: (end.set(), t.join(5), s.close_all()))
        return s.address[1]
    port = serve(TLS_FTPHandler, certfile=str(certificate / "both"), tls_control_required=True, tls_data_required=True)

    class Host:
        folder = root / "site/t"
        tmp = tmp_path
        reachable = True
        lose_after = files = 0
        sent = commands
        passwords = {"someone": SECRET, "caged": SECRET}

        @staticmethod
        def pages():
            return {p.parent.name: p.read_bytes() for p in Host.folder.glob("*/index.html")}

        @staticmethod
        def fetch(url):
            if not Host.reachable:
                raise PublishError("the certificate is not valid")
            return fetch(url.replace("https://t.test/", f"http://127.0.0.1:{web.server_port}/"))

        @staticmethod
        def plain_port():
            return serve(FTPHandler)

        @staticmethod
        def ftps(folder="site/t", user="someone", port=port, trusted=True, **more):
            context = ssl.create_default_context(cafile=certificate / "cert") if trusted else None
            return Ftps("localhost", user, folder, port=port, context=context,
                        password=Host.passwords.get, **more)
    yield Host
    for stop in stops:
        stop()
    web.shutdown(); web.server_close()


@pytest.fixture
def start(notes_dir, store, printer, host):
    def build(*args, **more):
        return Treasure(notes_dir, store, printer, "https://t.test/", publisher=host.ftps(*args, **more), fetch=host.fetch)
    return build


def note(folder, text, name="Rings"):
    (folder / f"{name}.md").write_text(text, encoding="utf-8")


TWO = "# Ring\nGold.\n# Sword\nSharp. %%SECRETNOTE%%\n"


def test_first_publish_then_nothing_new(notes_dir, start, host, printer):
    note(notes_dir, TWO); a = start()
    with pytest.raises(NothingLeft):
        a.draw("Rings")
    assert a.publish()["published"] == 2
    pages = host.pages()
    assert len(pages) == 2
    for text in (b"Rings", b"SECRETNOTE"):
        assert not any(text in p for p in pages.values())
    a.draw("Rings"); assert len(printer.images) == 1
    before = {p: p.stat().st_mtime_ns for p in host.folder.rglob("*")}
    r = a.publish()
    assert r["published"] == 0 and r["messages"] == []
    assert {p: p.stat().st_mtime_ns for p in host.folder.rglob("*")} == before


def test_addresses_cannot_be_listed(notes_dir, start, host):
    note(notes_dir, TWO); start().publish()
    assert (host.folder / "index.html").exists()
    front = host.fetch("https://t.test/")
    assert not any(code.encode() in front for code in host.pages())


def test_existing_front_page_is_left_alone(notes_dir, start, host):
    (host.folder / "index.html").write_text("mine"); note(notes_dir, TWO); start().publish()
    assert (host.folder / "index.html").read_text() == "mine"


def test_edit_gives_new_address_and_old_page_stays(notes_dir, start, host):
    note(notes_dir, "# Ring\nGold.\n"); a = start(); a.publish(); old = host.pages()
    note(notes_dir, "# Ring\nTin.\n"); assert a.publish()["published"] == 1
    now = host.pages()
    assert len(now) == 2 and old.items() <= now.items()


def test_removed_entry_keeps_its_page(notes_dir, start, host):
    note(notes_dir, TWO); a = start(); a.publish(); old = host.pages()
    note(notes_dir, "# Ring\nGold.\n"); a.publish()
    assert host.pages() == old


def test_entry_with_problem_is_skipped(notes_dir, start, host):
    note(notes_dir, "# " + "word " * 60 + "\nx\n# Ring\nGold.\n"); a = start()
    assert a.publish()["published"] == 1 and len(host.pages()) == 1
    assert any("too long" in p["text"] for p in a.state()["problems"])


def test_nothing_else_while_publishing(notes_dir, store, printer, host):
    note(notes_dir, TWO)
    inside, go = threading.Event(), threading.Event()

    def slow(url):
        inside.set(); go.wait(5)
        return host.fetch(url)
    a = Treasure(notes_dir, store, printer, "https://t.test/", publisher=host.ftps(), fetch=slow)
    t = threading.Thread(target=a.publish); t.start(); assert inside.wait(10)
    for call in (a.publish, lambda: a.draw("Rings")):
        with pytest.raises(Busy):
            call()
    go.set(); t.join(10); assert len(host.pages()) == 2


def test_existing_file_with_same_and_other_content(notes_dir, start, host, store):
    note(notes_dir, TWO); host.reachable = False; a = start(); a.publish()
    codes = [p["code"] for p in store.pages()]; same = host.pages()[codes[0]]
    (host.folder / codes[1] / "index.html").write_text("something else")
    host.reachable = True; r = a.publish()
    assert r["published"] == 1 and any("Sword" in m and "other content" in m for m in r["messages"])
    assert host.pages() == {codes[0]: same, codes[1]: b"something else"}


@pytest.mark.parametrize("bad", ["", "/", ".", "..", "site/../x", "/..", "a//b", "a b", 'a"b', "a\nb", "-x", "~"])
def test_dangerous_folder_is_refused(bad):
    with pytest.raises(ValueError):
        check_folder(bad)


def test_normal_folders_are_accepted():
    for good in ("site/t", "/html/t.example.org", "treasure"):
        check_folder(good)


def test_missing_folder_is_not_created(notes_dir, start, host):
    note(notes_dir, TWO)
    with pytest.raises(PublishError, match="folder"):
        start("site/typo").publish()
    assert not (host.folder.parent / "typo").exists()


def test_other_websites_are_untouched(notes_dir, start, host):
    note(notes_dir, TWO); start().publish()
    assert sorted(p.name for p in host.folder.parent.iterdir()) == ["other.html", "t"]
    assert (host.folder.parent / "other.html").read_text() == "other website"


def test_whole_account_needs_an_explicit_setting(notes_dir, start, host):
    """The account sees only this site, so its top folder is the right one."""
    check_folder("/", only_this_site=True)
    for bad in ("", "..", "/.."):
        with pytest.raises(ValueError):
            check_folder(bad, only_this_site=True)
    with pytest.raises(ValueError):
        host.ftps("/", "caged")
    note(notes_dir, TWO)
    assert start("/", "caged", only_this_site=True).publish()["published"] == 2
    assert len(host.pages()) == 2


@pytest.mark.skipif(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, reason="cannot make a file unreadable")
def test_page_that_cannot_be_read_is_not_replaced(notes_dir, start, host, store):
    note(notes_dir, "# Ring\nGold.\n"); host.reachable = False; a = start(); a.publish()
    f = host.folder / store.pages()[0]["code"] / "index.html"
    f.write_text("something else"); f.chmod(0)
    r = a.publish(); f.chmod(0o644)
    assert f.read_text() == "something else" and r["published"] == 0


def test_nothing_is_ever_deleted_or_written_over(notes_dir, start, host):
    note(notes_dir, TWO); a = start(); a.publish(); note(notes_dir, "# Ring\nTin.\n"); a.publish(); a.publish_everything()
    assert not {"DELE", "RMD", "APPE", "SITE CHMOD"} & {c for c, _ in host.sent}
    targets = [arg for c, arg in host.sent if c == "RNTO"]
    assert len(targets) == len(set(targets)) == 4, "three pages and the front page, each once"


def test_host_not_there(notes_dir, start, host):
    note(notes_dir, TWO); a = start(port=1)
    with pytest.raises(PublishError, match="reached"):
        a.publish()
    assert host.pages() == {} and a.state()["categories"][0]["waiting"] == 2
    assert start().publish()["published"] == 2


def test_unknown_identity_stops_before_the_password(notes_dir, start, host):
    note(notes_dir, TWO)
    with pytest.raises(PublishError, match="identity"):
        start(trusted=False).publish()
    assert not any(c in ("USER", "PASS") for c, _ in host.sent) and host.pages() == {}


def test_without_encryption_the_password_is_not_sent(notes_dir, start, host):
    note(notes_dir, TWO)
    with pytest.raises(PublishError, match="encrypt"):
        start(port=host.plain_port()).publish()
    assert not any(c in ("USER", "PASS") for c, _ in host.sent)


def test_wrong_and_missing_password(notes_dir, start, host):
    note(notes_dir, TWO); a = start()
    host.passwords["someone"] = "wrong"
    with pytest.raises(PublishError, match="not accepted"):
        a.publish()
    host.passwords.clear()
    with pytest.raises(PublishError, match="settings"):
        a.publish()


def test_connection_lost_half_way(notes_dir, start, host, store):
    note(notes_dir, "".join(f"# Ring {i}\nText {i}\n" for i in range(8))); host.lose_after = 4
    a = start(); r = a.publish(); done = r["published"]
    assert 0 < done < 8 and r["messages"], r
    assert len(a.drawable("Rings")) == done
    host.lose_after = 0; kept = host.pages(); codes = {p["code"] for p in store.pages()}
    assert a.publish()["published"] == 8 - done
    assert len(host.pages()) == 8 and kept.items() <= host.pages().items()
    assert {p["code"] for p in store.pages()} == codes
    assert not list(host.folder.rglob("*.part"))


@pytest.mark.parametrize("cause, published", [("SHUTDOWN_WHILE_IN_INIT", 2), ("BAD_RECORD_MAC", 0)])
def test_goodbye_that_crosses_a_late_message(notes_dir, start, host, monkeypatch, cause, published):
    """TLS 1.3 on a slow day: the transfer is complete, only the goodbye complains."""
    note(notes_dir, TWO); real = ssl.SSLSocket.unwrap

    def unwrap(self):
        real(self)
        raise ssl.SSLError(1, f"[SSL: {cause}] pretend")
    monkeypatch.setattr(ssl.SSLSocket, "unwrap", unwrap)
    r = start().publish()
    assert r["published"] == published and bool(r["messages"]) == (published == 0)


def test_uploaded_but_not_reachable(notes_dir, start, host):
    note(notes_dir, TWO); host.reachable = False; a = start(); r = a.publish()
    assert r["published"] == 0 and any("certificate" in m for m in r["messages"])
    assert a.drawable("Rings") == []
    host.reachable = True; assert a.publish()["published"] == 2


def test_page_changed_on_the_way_does_not_count(notes_dir, store, printer, host):
    note(notes_dir, TWO)
    a = Treasure(notes_dir, store, printer, "https://t.test/", publisher=host.ftps(), fetch=lambda u: b"advert")
    r = a.publish()
    assert r["published"] == 0 and "differs" in r["messages"][0]


def test_password_appears_nowhere(notes_dir, start, host, tmp_path):
    note(notes_dir, TWO); a = start(); text = json.dumps(a.publish())
    host.passwords["someone"] = "wrong" + SECRET
    with pytest.raises(PublishError) as e:
        a.publish_everything()
    assert SECRET not in text + str(e.value)
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert SECRET.encode() not in f.read_bytes(), f


def test_edited_one_off_same_treasure(notes_dir, start, host):
    note(notes_dir, "# Boot #unique\nNorth.\n"); a = start(); a.publish(); a.draw("Rings")
    for text in ("South.", "West."):  # two edits in a row
        note(notes_dir, f"# Boot #unique\n{text}\n")
        q = a.publish()
        assert q["published"] == 0 and len(q["questions"]) == 1 and len(q["questions"][0]) == 3
        assert a.publish()["questions"] == q["questions"], "no answer: asked again"
        r = a.publish({q["questions"][0]["id"]: "same"})
        assert r["questions"] == [] and r["published"] == 1
        with pytest.raises(NothingLeft):
            a.draw("Rings")
    a.put_back(a.record()[0]["id"]); a.draw("Rings")


def test_edited_one_off_new_treasure(notes_dir, start):
    note(notes_dir, "# Boot #unique\nNorth.\n"); a = start(); a.publish(); a.draw("Rings")
    note(notes_dir, "# Boot #unique\nSouth.\n"); q = a.publish()["questions"][0]
    assert a.publish({q["id"]: "new"})["published"] == 1
    a.draw("Rings")


def test_unrelated_new_one_off_is_not_asked_about(notes_dir, start):
    note(notes_dir, "# Boot #unique\nNorth.\n"); a = start(); a.publish(); a.draw("Rings")
    note(notes_dir, "# Boot #unique\nNorth.\n# Crown #unique\nHeavy gold, with a dent.\n")
    assert a.publish() == {"published": 1, "messages": [], "questions": []}


def test_edited_one_off_that_was_never_printed(notes_dir, start):
    note(notes_dir, "# Boot #unique\nNorth.\n"); a = start(); a.publish()
    note(notes_dir, "# Boot #unique\nSouth.\n")
    assert a.publish()["published"] == 1


def test_lost_host_is_refilled(notes_dir, start, host):
    note(notes_dir, TWO); a = start(); a.publish(); note(notes_dir, "# Ring\nTin.\n"); a.publish()
    before = host.pages(); assert len(before) == 3
    for p in sorted(host.folder.rglob("*"), reverse=True):
        p.rmdir() if p.is_dir() else p.unlink()
    r = a.publish_everything()
    assert host.pages() == before and r["messages"] == []


def test_old_store_without_page_copies_still_works(notes_dir, start, store, host):
    note(notes_dir, TWO); a = start()
    for e in a.library().categories["Rings"]:
        store.add_page(e, published=True)
    a.publish_everything()
    assert len(host.pages()) == 2
