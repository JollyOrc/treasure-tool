"""Starts the app: treasure-tool [--config FILE] [--no-browser] [--make-mac-app [FOLDER]]"""
import argparse
import http.client
import json
import pathlib
import sys
import webbrowser

from treasure import settings
from treasure.app import Treasure
from treasure.printer import D11s
from treasure.server import HELLO, make_server
from treasure.store import Store


def already_running(port) -> bool:
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        c.request("GET", "/api/hello")
        return json.loads(c.getresponse().read()).get("app") == HELLO
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return False


def main():
    parser = argparse.ArgumentParser(prog="treasure-tool", description="Prints labels for random treasures.")
    parser.add_argument("--config", type=pathlib.Path, help="settings file, if not the usual one")
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    if sys.platform == "darwin":
        parser.add_argument("--make-mac-app", nargs="?", const="~/Applications", metavar="FOLDER",
                            help="put a double-click app into FOLDER (~/Applications) and end")
    args = parser.parse_args()
    file = args.config or settings.default_file()
    if getattr(args, "make_mac_app", None):
        from treasure import macapp
        print(macapp.make(args.make_mac_app, file))
        return
    config = settings.Settings(file, lambda data: Treasure(None, Store(data), D11s(), None))
    port = config.port
    show = (lambda: None) if args.no_browser else (lambda: webbrowser.open(f"http://127.0.0.1:{port}/"))
    if already_running(port):
        show()
        return
    try:
        server = make_server(config.app, port, config)
    except OSError as e:
        sys.exit(f"Port {port} is taken by another program: {e}")
    show()
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
