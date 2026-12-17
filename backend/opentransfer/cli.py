"""CLI launcher for OpenTransfer local web app."""

from __future__ import annotations

import argparse
import multiprocessing
import threading
import time
import webbrowser

import uvicorn

from opentransfer.server import app


def _open_browser_later(url: str, delay: float = 0.8) -> None:
    time.sleep(delay)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(
        prog="opentransfer",
        description="Start the OpenTransfer local web app for reliable iPhone photo & video backups.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port number (default: 8765)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the web UI in your browser",
    )
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    print(f"\n  OpenTransfer is running at {url}")
    print("  Plug in your iPhone via USB, unlock it, and tap 'Trust This Computer'.\n")

    if not args.no_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
