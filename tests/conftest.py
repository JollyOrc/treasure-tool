import random

import pytest

from treasure.app import Treasure
from treasure.printer import PrinterNotReady, PrintFailed
from treasure.store import Store

BASE = "https://t.test/"


class PretendPrinter:
    """Behaves like the real one: checks first, asks for the image, prints."""

    def __init__(self):
        self.not_ready = None
        self.fails = None
        self.images = []
        self.during = None

    def status(self):
        if self.not_ready:
            raise PrinterNotReady(self.not_ready)
        return "ready"

    def print(self, make_image):
        self.status()
        image = make_image()
        if self.during:
            self.during()
        if self.fails:
            raise PrintFailed(self.fails)
        self.images.append(image)


@pytest.fixture
def notes_dir(tmp_path):
    d = tmp_path / "notes"
    d.mkdir()
    return d


@pytest.fixture
def printer():
    return PretendPrinter()


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data")


@pytest.fixture
def make(notes_dir, store, printer):
    """Builds the app; every entry present at that moment counts as published."""

    def build(publish=True, seed=1):
        app = Treasure(notes_dir, store, printer, BASE, rng=random.Random(seed))
        if publish:
            for entries in app.library().categories.values():
                for e in entries:
                    store.add_page(e, published=True)
        return app

    return build
