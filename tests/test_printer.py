"""US-1 | AC-5: what is sent to the printer, and how its answers are read."""
import asyncio
import contextlib

import pytest

from treasure import label
from treasure.printer import D11s, PrinterNotReady, PrintFailed

STATUS, STOP = b"\x10\xff\x40", b"\x10\xff\xfe\x45"


class Link:
    def __init__(self, statuses=(0,), stop=b"\xaa", hang_on=None):
        self.statuses, self.stop, self.hang_on, self.sent = list(statuses), stop, hang_on, []

    async def write(self, data):
        self.sent.append(data)

    async def ask(self, data, timeout=2.0):
        self.sent.append(data)
        if data == self.hang_on:
            await asyncio.sleep(3600)
        if data == STATUS:
            s = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            return s if isinstance(s, bytes) else bytes([s])
        return self.stop if data == STOP else b"OK"


def printer(link, limit=5):
    @contextlib.asynccontextmanager
    async def connect():
        yield link

    async def nap(_):
        await asyncio.sleep(0)
    return D11s(connect=connect, sleep=nap, limit=limit)


def image():
    return label.draw("Ring", "https://t.test/ABCDEFGHJK")


def test_sequence_and_dots():
    link = Link(); im = image(); printer(link).print(lambda: im)
    sent = b"".join(link.sent)
    head = b"\x1d\x76\x30\x00\x0c\x00\xe8\x00"
    order = [sent.index(x) for x in (STATUS, b"\x10\xff\x84\x00", b"\x10\xff\xfe\x01", head, b"\x1d\x0c", STOP)]
    assert order == sorted(order) and max(map(len, link.sent)) <= 200
    raster = sent[sent.index(head) + 8:][:12 * 232]
    turned = im.convert("L").rotate(90, expand=True)
    for y in range(232):
        for x in range(96):
            assert bool(raster[y * 12 + x // 8] >> (7 - x % 8) & 1) == (turned.getpixel((x, y)) == 0)


@pytest.mark.parametrize("byte,word", [(2, "cover"), (4, "paper"), (0x10, "hot"), (0x40, "hot")])
def test_not_ready_asks_for_no_image(byte, word):
    asked = []
    with pytest.raises(PrinterNotReady, match=word):
        printer(Link([byte])).print(lambda: asked.append(1))
    assert asked == []


def test_charging_and_low_battery_still_print():
    printer(Link([0x28])).print(image)


@pytest.mark.parametrize("link,word", [(Link([0, 1, 4]), "paper"), (Link(stop=b"\xff\x04"), "confirm"),
                                       (Link([0, 1]), "finish")])
def test_failure_after_the_draw(link, word):
    with pytest.raises(PrintFailed, match=word):
        printer(link).print(image)


def test_stray_answer_is_not_taken_for_a_status():
    assert printer(Link([b"OK", 0])).status() == "ready"


def test_printer_that_stops_answering():
    with pytest.raises(PrinterNotReady, match="answer"):
        printer(Link(hang_on=STATUS), limit=0.2).print(image)
    with pytest.raises(PrintFailed, match="answer"):
        printer(Link(hang_on=STOP), limit=0.2).print(image)


def test_error_in_our_own_code_is_not_a_printer_error():
    def broken():
        raise OSError("disk full")
    with pytest.raises(OSError):
        printer(Link()).print(broken)
