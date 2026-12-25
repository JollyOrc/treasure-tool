"""US-1: draws treasures, prints them and keeps the record."""
import concurrent.futures
import contextlib
import datetime
import difflib
import random
import threading
import unicodedata
import uuid

from treasure import label, notes
from treasure.publish import PublishError, fetch as fetch_page
from treasure.store import StoreDamaged


class NotPossible(Exception):
    """The request makes no sense in the present state."""


class NothingLeft(NotPossible):
    pass


class Busy(NotPossible):
    pass


def _treasure(page):
    return page.get("treasure", page["code"])


def _closest(entry, pages):
    """The handed-out one-off this entry was probably made from, or None."""
    def likeness(page):
        if page["short"] == entry.short or page["long"] == entry.long:
            return 1
        return difflib.SequenceMatcher(None, f"{page['short']}\n{page['long']}", f"{entry.short}\n{entry.long}").ratio()
    best = max(pages, key=likeness, default=None)
    return best if best and likeness(best) > 0.4 else None


class Treasure:
    """Notes and store are read afresh on every call, so edits count at once."""

    def __init__(self, notes_folder, store, printer, base_url, rng=None, publisher=None, fetch=fetch_page):
        self._folder, self._store, self._printer = notes_folder, store, printer
        self._base, self._rng = base_url, rng or random.SystemRandom()
        self._publisher, self._fetch = publisher, fetch
        self._lock = threading.Lock()
        self._check_base()
        with contextlib.suppress(StoreDamaged):
            for row in store.record():
                if row["state"] == "printing":  # the app ended in the middle
                    store.set_state(row["id"], "failed")

    def _check_base(self):
        if self._base:
            label.check_address(self._base)
            with contextlib.suppress(StoreDamaged):
                self._store.note_address(self._base)

    def configure(self, notes_folder, base_url, publisher, first=lambda: None):
        """US-4 | AC-1: new settings count at once. first() runs before; if it fails, nothing changes."""
        with self._alone():
            first()
            self._folder, self._base, self._publisher = notes_folder, base_url, publisher
            self._check_base()

    def _online(self, page):
        """US-4 | AC-4: published, and at the present address."""
        return bool(self._base) and page["published"] and page.get("address", self._base) == self._base

    def _problem(self, short):
        return label.problem(short, self._base or "")

    @contextlib.contextmanager
    def _alone(self):
        """US-1 | AC-5: a second click while printing does nothing."""
        if not self._lock.acquire(blocking=False):
            raise Busy("One moment, the app is still busy")
        try:
            yield
        finally:
            self._lock.release()

    def library(self):
        return notes.load(self._folder) if self._folder else notes.Library({}, [])

    def _gone(self, pages):
        """Treasures that were handed out; an edited one-off may still be the same."""
        treasure = {p["code"]: _treasure(p) for p in pages}
        return {treasure.get(r["code"], r["code"]): r["category"]
                for r in self._store.record() if r["state"] != "put back"}

    def _sort(self, entries):
        """Returns (pages that can be drawn, number of entries not online)."""
        pages = {p["fingerprint"]: p for p in self._store.pages()}
        gone = self._gone(pages.values())
        ready, waiting = [], 0
        for entry in entries:
            page = pages.get(entry.fingerprint)
            if self._problem(entry.short):
                continue
            if not page or not self._online(page):
                waiting += 1
            elif not (entry.unique and _treasure(page) in gone):
                ready.append(page)
        return ready, waiting

    def drawable(self, category):
        """US-1 | AC-3: the pages this category can give now."""
        categories = self.library().categories
        if category not in categories:
            raise NotPossible("This category is no longer there")
        return self._sort(categories[category])[0]

    def pick(self, pages):
        return self._rng.choice(pages)

    def _image(self, row):
        return label.draw(row["short"], self._base + row["code"])

    def _handed_out(self, page, category):
        row = {"id": uuid.uuid4().hex, "code": page["code"], "category": category,
               "time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "short": page["short"], "long": page["long"], "state": "printing"}
        self._store.add_record(row)
        return row

    def draw(self, category):
        """US-1 | AC-3, AC-5: draws once the printer is ready, records, prints."""
        with self._alone():
            pages = self.drawable(category)
            if not pages:
                raise NothingLeft("Nothing left to draw in this category")
            row = {}

            def make_image():
                row.update(self._handed_out(self.pick(pages), category))
                return self._image(row)
            try:
                self._printer.print(make_image)
            except Exception:
                if row:
                    self._store.set_state(row["id"], "failed")
                raise
            self._store.set_state(row["id"], "printed")

    def pick_value(self, values):
        weights, texts = zip(*values)
        return self._rng.choices(texts, weights)[0]

    def draw_value(self, category, text):
        """US-3: a find named at the table gets a random value, a page and a label."""
        with self._alone():
            self._need_publisher()
            values = self.library().values.get(category)
            if values is None:
                raise NotPossible("This category is no longer there")
            if not values:
                raise NothingLeft("This category has no values")
            short = unicodedata.normalize("NFC", " ".join(text.split()))
            if not short:
                raise NotPossible("The label needs some words")
            if problem := self._problem(short):
                raise NotPossible(problem)
            self._printer.status()
            entry = notes.Entry(category, short, self.pick_value(values), False, 0)
            page = self._store.add_page(entry, always_new=True)
            result = self._bring_online([page])
            if not result["published"]:
                raise NotPossible("No label was printed. " + " ".join(result["messages"]))
            row = self._handed_out(page, category)  # from here on "Print again" works
            try:
                self._printer.print(lambda: self._image(row))
            except Exception:
                self._store.set_state(row["id"], "failed")
                raise
            self._store.set_state(row["id"], "printed")

    def _row(self, record_id):
        for row in self._store.record():
            if row["id"] == record_id:
                return row
        raise NotPossible("This label is not in the record")

    def again(self, record_id):
        with self._alone():
            row = self._row(record_id)
            if row["state"] == "put back":
                raise NotPossible("This treasure was put back")
            if not self._base:
                raise NotPossible("There is no web address in the settings")
            if any(p["code"] == row["code"] and not self._online(p) for p in self._store.pages()):
                raise NotPossible("This page is not at the new web address yet. Press “Publish” first")
            if problem := self._problem(row["short"]):
                raise NotPossible(problem)
            self._printer.print(lambda: self._image(row))
            self._store.set_state(record_id, "printed")

    def put_back(self, record_id):
        with self._alone():
            if self._row(record_id)["state"] == "put back":
                raise NotPossible("This treasure was already put back")
            self._store.set_state(record_id, "put back")

    def long_text(self, record_id):
        return self._row(record_id)["long"]

    def publish(self, answers=None):
        """US-2 | AC-2, AC-6: puts new and changed entries online.

        answers: question id -> "same" or "new", for edited one-offs.
        """
        with self._alone():
            self._need_publisher()
            library, pages = self.library(), {p["fingerprint"]: p for p in self._store.pages()}
            questions, wanted = [], []
            for category, entries in library.categories.items():
                here = {e.fingerprint for e in entries}
                gone = self._gone(pages.values())
                lost = [p for f, p in pages.items() if f not in here and gone.get(_treasure(p)) == category]
                for entry in entries:
                    page = pages.get(entry.fingerprint)
                    if self._problem(entry.short) or page and self._online(page):
                        continue
                    if not page:
                        old = _closest(entry, lost) if entry.unique else None
                        answer = (answers or {}).get(entry.fingerprint)
                        if old and not answer:
                            questions.append({"id": entry.fingerprint, "new": entry.short, "old": old["short"]})
                            continue
                        page = self._store.add_page(entry, treasure=_treasure(old) if old and answer == "same" else None)
                    wanted.append(page)
            # US-4 | AC-4: after a change of address the players' older finds move along too.
            chosen, out = {p["code"] for p in wanted}, {r["code"] for r in self._store.record() if r["state"] != "put back"}
            wanted += [p for p in pages.values() if p["code"] in out - chosen and not self._online(p)]
            return self._bring_online(wanted) | {"questions": questions}

    def publish_everything(self):
        """US-2 | AC-7: old pages too, at their old addresses."""
        with self._alone():
            self._need_publisher()
            return self._bring_online(self._store.pages()) | {"questions": []}

    def _need_publisher(self):
        if not self._publisher:
            raise NotPossible("Publishing is not set up. Fill in the web host in the settings")

    def _bring_online(self, pages):
        """A page counts as published once its public address shows it."""
        if not pages:
            return {"published": 0, "messages": []}
        data = {p["code"]: self._store.page_bytes(p) for p in pages}
        other, cause = self._publisher.upload(data)

        def look(page):
            if page["code"] in other:
                return "its address already has other content, which was left alone"
            try:
                seen = self._fetch(self._base + page["code"])
            except PublishError as e:
                return str(e)
            return None if seen == data[page["code"]] else "what the address shows differs from the page"
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            results = list(zip(pages, pool.map(look, pages)))
        good, bad = [p["code"] for p, why in results if not why], {}
        for page, why in results:
            if why:
                bad.setdefault(why, []).append(f"“{page['short']}”")
        if good:
            self._store.mark_published(*good, address=self._base)
        messages = [cause] if cause else []
        messages += [f"Not online: {', '.join(names)}: {why}" for why, names in bad.items()]
        return {"published": len(good), "messages": messages}

    def printer_status(self):
        with self._alone():
            return self._printer.status()

    def record(self):
        """US-1 | AC-6: newest first, without long texts; failed ones stay unseen."""
        return [{"id": r["id"], "time": r["time"], "category": r["category"], "state": r["state"],
                 "short": r["short"] if r["state"] in ("printed", "put back") else None}
                for r in reversed(self._store.record())]

    def state(self):
        lib = self.library()
        problems = [vars(p).copy() for p in lib.problems]
        for name, entries in lib.categories.items():
            for e in entries:
                if text := self._problem(e.short):
                    problems.append({"note": name, "line": e.line, "text": text})
        out = {"categories": [], "problems": problems, "failed": [], "damaged": None,
               "can_publish": self._publisher is not None}
        try:
            out["failed"] = [r for r in self.record() if r["state"] == "failed"]
            for name, entries in lib.categories.items():
                ready, waiting = self._sort(entries)
                out["categories"].append({"name": name, "left": len(ready), "waiting": waiting})
            out["categories"] += [{"name": name, "left": len(values), "waiting": 0, "ask": True}
                                  for name, values in lib.values.items()]
        except StoreDamaged as e:
            out["damaged"] = str(e)
        return out
