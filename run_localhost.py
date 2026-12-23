"""Run ParkMind AI on localhost in the laptop's browser.

Usage (Windows, from inside the parkmind-ai folder):

    py run_localhost.py

or simply double-click RUN_ON_LOCALHOST.bat.  This starts a small local
web server (Python standard library only) and opens:

    http://localhost:8000

in the default browser.  Press Ctrl+C in the terminal to stop it.
The desktop Tkinter version is still available with:  py main.py
"""

from __future__ import annotations

import functools
import http.server
import os
import threading
import webbrowser

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://localhost:{PORT}"


def start_server(handler):
    """Bind the first free port from 8000 upward.

    If an older ParkMind terminal is still open, port 8000 is taken and
    the browser would keep showing that old version. Falling back to the
    next free port (and opening that address) avoids the crash and the
    stale page.
    """
    for port in range(PORT, PORT + 11):
        try:
            return http.server.ThreadingHTTPServer((HOST, port), handler), port
        except OSError:
            continue
    raise OSError(
        f"Ports {PORT}-{PORT + 10} are all in use. Close the other "
        "ParkMind terminal windows and try again.")


def main() -> None:
    folder = os.path.dirname(os.path.abspath(__file__))
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=folder)
    server, port = start_server(handler)
    url = f"http://localhost:{port}"
    print("ParkMind AI is running on localhost:")
    print(f"    {url}")
    if port != PORT:
        print(f"(Port {PORT} was busy - an older ParkMind window is "
              f"probably still open - so this copy is on port {port}. "
              "Use the address above, not the old tab.)")
    print("Opening it in your browser... (press Ctrl+C to stop)")
    threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nParkMind localhost server stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
