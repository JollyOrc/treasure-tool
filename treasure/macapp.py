"""US-4 | AC-5: makes a double-click app for the Mac.

It starts this installation of Treasure Tool, so that has to stay in place.
"""
import pathlib
import plistlib
import re
import shlex
import subprocess
import sys

from PIL import Image, ImageDraw

NAME = "Treasure Tool"


def _icon():
    icon = Image.new("RGBA", (1024, 1024))
    pen = ImageDraw.Draw(icon)
    pen.rounded_rectangle([80, 80, 944, 944], 190, fill="#3a2a1c")
    pen.polygon([(320, 330), (704, 330), (840, 490), (512, 800), (184, 490)], fill="#e2b04a")
    for line in ([(184, 490), (840, 490)], [(320, 330), (400, 490), (512, 800)], [(704, 330), (624, 490), (512, 800)],
                 [(400, 490), (512, 330), (624, 490)]):
        pen.line(line, fill="#3a2a1c", width=14)
    return icon


def make(folder, config, name=NAME):
    app = pathlib.Path(folder).expanduser() / f"{name}.app"
    if app.exists():
        sys.exit(f"{app} exists already; remove it first")
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/Resources").mkdir()
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": name, "CFBundleIdentifier": f"local.{slug}", "CFBundleExecutable": "start",
        "CFBundlePackageType": "APPL", "CFBundleVersion": "1", "CFBundleIconFile": "icon", "LSUIElement": True,
        "NSBluetoothAlwaysUsageDescription": "Treasure Tool prints its labels over Bluetooth."}))
    start = app / "Contents/MacOS/start"
    start.write_text(f"""#!/bin/sh
cd {shlex.quote(str(pathlib.Path(__file__).resolve().parent.parent))} || exit 1
log="$HOME/Library/Logs/{slug}.log"
{shlex.quote(sys.executable)} -m treasure --config {shlex.quote(str(pathlib.Path(config).resolve()))} "$@" 2>"$log" && exit 0
/usr/bin/osascript -e 'on run a' -e 'display alert "Treasure Tool could not start" message (item 1 of a)' -e 'end run' "$(tail -n 3 "$log")"
""", encoding="utf-8")
    start.chmod(0o755)
    _icon().save(app / "Contents/Resources/icon.icns")
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    return app
