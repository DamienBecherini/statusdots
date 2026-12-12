"""Takes the README screenshots of the demo (docs/demo/launch.py must be running) into docs/images/.

    python docs/demo/screenshots.py [--url http://127.0.0.1:8399] [--browser path/to/chrome-or-edge]

Drives a headless Chrome or Edge through the DevTools protocol (standard library only): fixed window size,
light or dark color scheme, phone emulation, and a delay so that the background photo and the live stream
have arrived before the capture.
"""
import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent.parent / "images"

# New tab page: unlock the modules and open the settings of one of them, as when arranging the page.
SETTINGS_OPENED_ITEMS = """
document.querySelector("#verrou").click();
setTimeout(() => {
  const r = document.querySelector('#scene .module[data-id="service-veille"]').getBoundingClientRect();
  const d = b => { const q = b.getBoundingClientRect(); return Math.abs(q.left - r.right) + Math.abs(q.top - r.top); };
  [...document.querySelectorAll("#roues .roue-module")].sort((x, y) => d(x) - d(y))[0].click();
}, 800);
setTimeout(() => {   // the panel to the right of the services, as one places it to keep them visible
  const p = document.querySelector("#popup-module");
  Object.assign(p.style, { left: `${innerWidth - p.offsetWidth - 16}px`, top: "250px", right: "auto", bottom: "auto" });
}, 1400);
"""

# name, path, width, height (CSS pixels), scheme, phone, wait in seconds, options: script run before the
# capture, zoom (as the browser zoom: 0.9 = a 2133 px wide page in a 1920 px image)
SCREENSHOTS = [
    ("dashboard-light", "/?view=list", 1440, 1180, "light", False, 3),
    ("dashboard-dark", "/?view=list", 1440, 1180, "dark", False, 3),
    ("schema-dark", "/?view=schema", 1440, 1640, "dark", False, 3),
    ("backups-light", "/?view=backups", 1440, 1420, "light", False, 3),
    ("new-tab", "/tab", 2133, 1111, "dark", False, 10, {"zoom": 0.9}),
    ("new-tab-settings", "/tab", 2133, 1111, "dark", False, 10, {"script": SETTINGS_OPENED_ITEMS, "zoom": 0.9}),
    ("phone-dark", "/?view=list", 390, 844, "dark", True, 3),
]

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser", "microsoft-edge",
]


class WebSocket:
    """Just enough of RFC 6455 for the DevTools protocol: masked text frames out, whole frames in."""

    def __init__(self, url):
        host, path = url.removeprefix("ws://").split("/", 1)
        name, port = host.split(":")
        self.s = socket.create_connection((name, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        response = b""
        while b"\r\n\r\n" not in response:
            response += self.s.recv(1)
        if b" 101 " not in response.split(b"\r\n")[0]:
            raise RuntimeError(response.decode(errors="replace"))
        self.n = 0

    def _read(self, n):
        b = b""
        while len(b) < n:
            chunk = self.s.recv(n - len(b))
            if not chunk:
                raise ConnectionError("connection closed")
            b += chunk
        return b

    def send(self, text):
        data, hidden = text.encode(), os.urandom(4)
        n = len(data)
        header = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else
                                  bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else
                                  bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.s.sendall(header + hidden + bytes(b ^ hidden[i % 4] for i, b in enumerate(data)))

    def receive(self):
        message = b""
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            message += self._read(n)
            if b0 & 0x80:
                return message.decode()

    def call(self, method, **params):
        self.n += 1
        self.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            r = json.loads(self.receive())
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(f"{method}: {r['error']}")
                return r.get("result", {})


def browser(choice):
    for n in ([choice] if choice else BROWSERS):
        if n and (Path(n).exists() or shutil.which(n)):
            return n
    raise SystemExit("Chrome or Edge not found: give its path with --browser")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--url", default="http://127.0.0.1:8399")
    a.add_argument("--browser")
    a.add_argument("only", nargs="*", help="names of the captures to take (default: all)")
    a = a.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="statusdots-captures-")
    port = 9339
    proc = subprocess.Popen([browser(a.browser), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                             f"--remote-debugging-port={port}", f"--user-data-dir={profile}", "--no-first-run",
                             "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2))
                break
            except OSError:
                time.sleep(0.2)
        ws = WebSocket(next(p for p in pages if p["type"] == "page")["webSocketDebuggerUrl"])
        ws.call("Page.enable")
        for name, path, width, height, theme, phone, waiting, *options in SCREENSHOTS:
            if a.only and name not in a.only:
                continue
            options = options[0] if options else {}
            ws.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                       deviceScaleFactor=2 if phone else options.get("zoom", 1), mobile=phone)
            ws.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
            ws.call("Page.navigate", url=a.url + path)
            time.sleep(waiting)
            if options.get("script"):
                ws.call("Runtime.evaluate", expression=options["script"])
                time.sleep(2)
            png = ws.call("Page.captureScreenshot", format="png")["data"]
            (OUTPUT / f"{name}.png").write_bytes(base64.b64decode(png))
            print(f"{name}.png")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
