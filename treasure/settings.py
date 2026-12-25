"""US-4 | AC-1: the settings file and the page that fills it."""
import json
import os
import pathlib
import re
import sys

from treasure import label, passwords
from treasure.app import NotPossible
from treasure.publish import Ftps, PublishError, check_folder
from treasure.store import replace_file

PORT = 47812
WEB = ("host", "user", "folder")
FIELDS = ("notes", "address", *WEB, "ftp_port", "only_this_site")


def default_file() -> pathlib.Path:
    home = pathlib.Path.home()
    if sys.platform == "darwin":
        return home / "Library/Application Support/Treasure Tool/config.json"
    if os.name == "nt":
        return pathlib.Path(os.environ.get("APPDATA") or home / "AppData/Roaming") / "Treasure Tool/config.json"
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "treasure-tool/config.json"


def tidy_address(text: str) -> str:
    """What people type: no https://, no slash at the end, a capital first letter."""
    text = text.strip()
    if not text:
        return ""
    scheme, mark, rest = text.partition("://")
    if not mark:
        scheme, rest = "https", text
    host, _, path = rest.partition("/")
    return f"{scheme.lower()}://{host.lower()}/{path}".rstrip("/") + "/"


def check(raw: dict):
    """Returns (tidy settings, {field: what is wrong})."""
    out, wrong = {}, {}
    for key in ("notes", "address", *WEB):
        value = raw.get(key) or ""
        if not isinstance(value, str) or any(ord(c) < 32 for c in value):
            wrong[key], value = "This is not usable text", ""
        out[key] = value.strip()
    out["notes"] = out["notes"].strip("\"'")
    folder = pathlib.Path(out["notes"]).expanduser()
    if not out["notes"]:
        wrong.setdefault("notes", "Which folder holds your treasure notes?")
    elif not folder.is_absolute():
        wrong["notes"] = "Please give the full path of the folder"
    elif not folder.is_dir():
        wrong["notes"] = "This folder was not found"
    out["address"] = tidy_address(out["address"])
    if out["address"]:
        try:
            label.check_address(out["address"])
        except ValueError as e:
            wrong["address"] = str(e)
    port = raw.get("ftp_port") or 21
    try:
        out["ftp_port"] = int(port)
        if isinstance(port, float) or not 0 < out["ftp_port"] < 65536:
            raise ValueError
    except (TypeError, ValueError):
        out["ftp_port"] = 21
        wrong["ftp_port"] = "The port is a number, usually 21"
    out["only_this_site"] = raw.get("only_this_site") is True
    if any(out[k] for k in WEB):
        for key, text in (("host", "Which server takes the uploads?"), ("user", "Which user name?"),
                          ("folder", "Which folder on the server belongs to the web address?"),
                          ("address", "The web address of that folder is needed too")):
            if not out[key]:
                wrong.setdefault(key, text)
        if out["host"] and not re.fullmatch(r"[A-Za-z0-9.-]+", out["host"]):
            wrong["host"] = "Only the name of the server, without ftp:// or folders"
        if out["folder"]:
            try:
                check_folder(out["folder"], out["only_this_site"])
            except ValueError as e:
                wrong["folder"] = str(e)
    return out, wrong


class Settings:
    """Keeps the file, and the app in step with it."""

    def __init__(self, file, make_app, passwords=passwords, ftps=Ftps):
        """make_app gets the data folder."""
        self.file, self._passwords, self._ftps = pathlib.Path(file), passwords, ftps
        self._raw, self.damaged = {}, None
        try:
            self._raw = json.loads(self.file.read_bytes().decode())
            if not isinstance(self._raw, dict) or not isinstance(self._raw.get("port", PORT), int):
                raise ValueError("this is not a settings file")
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            self._raw, self.damaged = {}, f"The settings file {self.file} cannot be read ({e}). Nothing was changed."
        self._now, wrong = check(self._raw)
        # Pages and record live beside the settings unless the file says otherwise.
        data = self._raw.get("data")
        self.app = make_app(pathlib.Path(data).expanduser() if data else self.file.parent / "data")
        self.app.configure(*self._parts(self._now, wrong))

    @property
    def port(self):
        return self._raw.get("port", PORT)

    def _parts(self, new, wrong):
        """What can be used, even if something else is wrong."""
        address = new["address"] if new["address"] and "address" not in wrong else None
        web = new["host"] and address and not wrong.keys() & {*WEB, "ftp_port"}
        return (pathlib.Path(new["notes"]).expanduser() if new["notes"] else None, address,
                self._publisher(new, self._passwords.load) if web else None)

    def _publisher(self, new, password):
        return self._ftps(new["host"], new["user"], new["folder"], new["only_this_site"],
                          port=new["ftp_port"], password=password)

    def show(self):
        return {"values": {k: self._now[k] for k in FIELDS}, "wrong": check(self._raw)[1] if self._raw else {},
                "file": str(self.file), "missing": not self._now["notes"], "damaged": self.damaged}

    @staticmethod
    def _password(raw):
        typed = raw.get("password") or ""
        return typed if isinstance(typed, str) else ""

    def save(self, raw):
        """Returns {"wrong": {field: text}}; saves only if nothing is wrong."""
        if self.damaged:
            raise NotPossible(self.damaged)
        new, wrong = check(raw)
        typed = self._password(raw)
        if typed and not new["user"]:
            wrong.setdefault("user", "Which user name does the password belong to?")
        if wrong:
            return {"wrong": wrong}
        whole = self._raw | new

        def write():
            if typed:
                self._passwords.save(new["user"], typed)
            replace_file(self.file, json.dumps(whole, ensure_ascii=False, indent=1).encode())
        try:
            self.app.configure(*self._parts(new, {}), first=write)
        except passwords.PasswordError as e:
            return {"wrong": {"password": str(e)}}
        self._raw, self._now = whole, new
        return {"wrong": {}}

    def test(self, raw):
        """US-4 | AC-1: signs in and looks, without uploading or saving."""
        new, wrong = check(raw)
        wrong.pop("notes", None)
        if not new["host"]:
            wrong.setdefault("host", "Which server takes the uploads?")
        if wrong:
            return {"wrong": wrong}
        typed = self._password(raw)
        try:
            self._publisher(new, (lambda user: typed) if typed else self._passwords.load).test()
        except PublishError as e:
            return {"wrong": {}, "problem": str(e)}
        return {"wrong": {}}
