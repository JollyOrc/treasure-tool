"""US-1 | AC-6: pages and print record, two JSON files in one folder."""
import json
import os
import pathlib
import tempfile
import threading
import uuid

from treasure import label, webpage

PAGE_KEYS = {"code", "fingerprint", "short", "long", "published"}
RECORD_KEYS = {"id", "time", "code", "category", "short", "long", "state"}


class StoreDamaged(Exception):
    """A file cannot be read. It is never overwritten."""


def replace_file(path, data):
    """The old file stays complete until the new one is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    except BaseException:
        pathlib.Path(temporary).unlink(missing_ok=True)
        raise


class Store:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        self._lock = threading.RLock()

    def _read(self, name, keys):
        path = self.folder / name
        try:
            rows = json.loads(path.read_bytes().decode())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            raise StoreDamaged(f"{path} cannot be read ({e}). Nothing was changed.") from e
        if not isinstance(rows, list) or not all(isinstance(r, dict) and keys <= r.keys() for r in rows):
            raise StoreDamaged(f"{path} is damaged. Nothing was changed.")
        return rows

    def _write(self, name, rows):
        replace_file(self.folder / name, json.dumps(rows, ensure_ascii=False, indent=1).encode())

    def pages(self):
        return self._read("pages.json", PAGE_KEYS)

    def record(self):
        return self._read("record.json", RECORD_KEYS)

    def add_page(self, entry, published=False, treasure=None, always_new=False):
        """Gives an entry its address, once. Existing pages are never changed.

        treasure is the code of the first version, if this is an edited one-off.
        always_new: a treasure of its own, even if the same words are there already.
        """
        with self._lock:
            pages = self.pages()
            fingerprint = uuid.uuid4().hex if always_new else entry.fingerprint
            for page in pages:
                if page["fingerprint"] == fingerprint:
                    return page
            taken = {p["code"] for p in pages}
            while (code := label.new_code()) in taken:
                pass
            page = {"code": code, "fingerprint": fingerprint, "short": entry.short,
                    "long": entry.long, "published": published,
                    "treasure": treasure or code}
            self._write("pages.json", pages + [page])
            return page

    def page_bytes(self, page):
        """US-2 | AC-7: the page as it was first made, kept as a copy."""
        path = self.folder / "pages" / f"{page['code']}.html"
        with self._lock:
            if not path.exists():
                replace_file(path, webpage.render(page["short"], page["long"]).encode())
            return path.read_bytes()

    def mark_published(self, *codes, address):
        with self._lock:
            pages = self.pages()
            for page in pages:
                if page["code"] in codes:
                    page["published"], page["address"] = True, address
            self._write("pages.json", pages)

    def note_address(self, address):
        """US-4 | AC-4: pages from before addresses were noted belong to the present one."""
        with self._lock:
            old = [p["code"] for p in self.pages() if p["published"] and "address" not in p]
            if old:
                self.mark_published(*old, address=address)

    def add_record(self, row):
        with self._lock:
            self._write("record.json", self.record() + [row])

    def set_state(self, record_id, state):
        with self._lock:
            rows = self.record()
            for row in rows:
                if row["id"] == record_id:
                    row["state"] = state
            self._write("record.json", rows)
