"""US-1 | AC-5: the Fichero D11s label printer over Bluetooth LE.

The commands come from https://github.com/0xMH/fichero-printer (MIT).
"""
import asyncio
import contextlib

NAMES = ("FICHERO", "D11s_")
WRITE = "00002af1-0000-1000-8000-00805f9b34fb"
NOTIFY = "00002af0-0000-1000-8000-00805f9b34fb"

STATUS = b"\x10\xff\x40"
DARK = b"\x10\xff\x10\x00\x02"
GAP_PAPER = b"\x10\xff\x84\x00"
WAKE = bytes(12)
ENABLE = b"\x10\xff\xfe\x01"
NEXT_LABEL = b"\x1d\x0c"
STOP = b"\x10\xff\xfe\x45"
PRINTING = 0x01
CAUSES = ((0x02, "The printer's cover is open"), (0x04, "The printer has no paper"),
          (0x50, "The printer is too hot"))


class PrinterError(Exception):
    pass


class PrinterNotReady(PrinterError):
    """Nothing was drawn."""


class PrintFailed(PrinterError):
    """The label may be missing or incomplete."""


class _OwnError(Exception):
    """Carries an error of the image maker past the printer's error handling."""


class _BleLink:
    def __init__(self, client):
        self._client, self._answers = client, asyncio.Queue()

    async def start(self):
        await self._client.start_notify(NOTIFY, lambda _, data: self._answers.put_nowait(bytes(data)))

    async def write(self, data):
        await self._client.write_gatt_char(WRITE, data, response=False)

    async def ask(self, data, timeout=2.0):
        while not self._answers.empty():
            self._answers.get_nowait()
        await self.write(data)
        answer = await asyncio.wait_for(self._answers.get(), timeout)
        await asyncio.sleep(0.05)
        while not self._answers.empty():
            answer += self._answers.get_nowait()
        return answer


@contextlib.asynccontextmanager
async def ble_connect():
    """Stops searching as soon as the printer is seen."""
    from bleak import BleakClient, BleakScanner
    device = await BleakScanner.find_device_by_filter(
        lambda d, a: (d.name or a.local_name or "").startswith(NAMES), timeout=15)
    if device is None:
        raise PrinterNotReady("Printer not found. Is it switched on?")
    async with BleakClient(device) as client:
        link = _BleLink(client)
        await link.start()
        yield link


def pack(image) -> bytes:
    """One bit per dot, 1 is black, turned to the direction of the paper."""
    turned = image.convert("1").rotate(90, expand=True)
    return bytes(b ^ 0xFF for b in turned.tobytes())


class D11s:
    """Assumes one call at a time; Treasure takes care of that."""

    def __init__(self, connect=ble_connect, sleep=asyncio.sleep, limit=60):
        self._connect, self._sleep, self._limit = connect, sleep, limit

    def status(self) -> str:
        """Returns "ready" or raises PrinterNotReady with the cause."""
        async def job(_):
            async with self._connect() as link:
                await self._check(link)
        self._run(job)
        return "ready"

    def print(self, make_image):
        """Calls make_image only when the printer is ready to print."""
        async def job(progress):
            async with self._connect() as link:
                await self._check(link)
                progress["drawn"] = True
                try:
                    image = make_image()
                except Exception as e:
                    raise _OwnError from e
                await self._send(link, pack(image))
        self._run(job)

    def _run(self, job):
        progress = {"drawn": False}
        try:
            asyncio.run(asyncio.wait_for(job(progress), self._limit))
        except _OwnError as e:
            raise e.__cause__
        except PrinterError:
            raise
        except Exception as e:
            kind = PrintFailed if progress["drawn"] else PrinterNotReady
            if isinstance(e, TimeoutError):
                raise kind("The printer does not answer") from e
            raise kind(f"Bluetooth problem: {e or type(e).__name__}") from e

    async def _status(self, link) -> int:
        """A status is one byte; anything else is a late answer to something else."""
        for _ in range(3):
            answer = await link.ask(STATUS)
            if len(answer) == 1:
                return answer[0]
        raise TimeoutError

    async def _check(self, link):
        status = await self._status(link)
        for bits, cause in CAUSES:
            if status & bits:
                raise PrinterNotReady(cause)

    async def _send(self, link, raster):
        await link.ask(DARK)
        await self._sleep(0.1)
        await link.ask(GAP_PAPER)
        for command in (WAKE, ENABLE):
            await self._sleep(0.05)
            await link.write(command)
        await self._sleep(0.05)
        rows = len(raster) // 12
        data = b"\x1d\x76\x30\x00\x0c\x00" + rows.to_bytes(2, "little") + raster
        for i in range(0, len(data), 200):
            await link.write(data[i:i + 200])
            await self._sleep(0.02)
        await self._sleep(0.5)
        await link.write(NEXT_LABEL)
        await self._sleep(0.3)
        answer = await link.ask(STOP, 30)
        if not (answer[:1] == b"\xaa" or answer.startswith(b"OK")):
            raise PrintFailed("The printer did not confirm the label")
        for _ in range(30):
            status = await self._status(link)
            for bits, cause in CAUSES:
                if status & bits:
                    raise PrintFailed(cause)
            if not status & PRINTING:
                return
            await self._sleep(0.5)
        raise PrintFailed("The printer did not finish the label")
