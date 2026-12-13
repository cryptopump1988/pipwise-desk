"""Start the Pipwise Trading Desk.

    python3 desk.py          -> live Binance prices, paper money
    python3 desk.py --demo   -> fake market (for testing the dashboard)
"""
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config as C
from engine import Desk

HERE = os.path.dirname(os.path.abspath(__file__))
desk = Desk(demo="--demo" in sys.argv)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            self.send(json.dumps(desk.state()).encode(), "application/json")
        else:
            with open(os.path.join(HERE, "dashboard.html"), "rb") as f:
                self.send(f.read(), "text/html; charset=utf-8")


if __name__ == "__main__":
    threading.Thread(target=desk.run, daemon=True).start()
    url = f"http://localhost:{C.PORT}"
    print(f"\n  {C.DESK_NAME} Trading Desk running ({'DEMO' if desk.demo else 'LIVE prices, paper money'})")
    print(f"  Dashboard: {url}   (Ctrl+C to stop)\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    ThreadingHTTPServer(("0.0.0.0", C.PORT), Handler).serve_forever()
