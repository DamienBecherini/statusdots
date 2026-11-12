"""Takes the README screenshots of the demo (docs/demo/lancer.py must be running) into docs/images/.

    python docs/demo/captures.py [--url http://127.0.0.1:8399] [--browser path/to/chrome-or-edge]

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

SORTIE = Path(__file__).resolve().parent.parent / "images"

# New tab page: unlock the modules and open the settings of one of them, as when arranging the page.
REGLAGES_OUVERTS = """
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
CAPTURES = [
    ("dashboard-light", "/?vue=liste", 1440, 1180, "light", False, 3),
    ("dashboard-dark", "/?vue=liste", 1440, 1180, "dark", False, 3),
    ("schema-dark", "/?vue=schema", 1440, 1640, "dark", False, 3),
    ("backups-light", "/?vue=sauvegardes", 1440, 1420, "light", False, 3),
    ("new-tab", "/onglet", 2133, 1111, "dark", False, 10, {"zoom": 0.9}),
    ("new-tab-settings", "/onglet", 2133, 1111, "dark", False, 10, {"script": REGLAGES_OUVERTS, "zoom": 0.9}),
    ("phone-dark", "/?vue=liste", 390, 844, "dark", True, 3),
]

NAVIGATEURS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser", "microsoft-edge",
]


class WebSocket:
    """Just enough of RFC 6455 for the DevTools protocol: masked text frames out, whole frames in."""

    def __init__(self, url):
        hote, chemin = url.removeprefix("ws://").split("/", 1)
        nom, port = hote.split(":")
        self.s = socket.create_connection((nom, int(port)), timeout=60)
        cle = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{chemin} HTTP/1.1\r\nHost: {hote}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        reponse = b""
        while b"\r\n\r\n" not in reponse:
            reponse += self.s.recv(1)
        if b" 101 " not in reponse.split(b"\r\n")[0]:
            raise RuntimeError(reponse.decode(errors="replace"))
        self.n = 0

    def _lire(self, n):
        b = b""
        while len(b) < n:
            morceau = self.s.recv(n - len(b))
            if not morceau:
                raise ConnectionError("connection closed")
            b += morceau
        return b

    def envoyer(self, texte):
        donnees, masque = texte.encode(), os.urandom(4)
        n = len(donnees)
        entete = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else
                                  bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else
                                  bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.s.sendall(entete + masque + bytes(b ^ masque[i % 4] for i, b in enumerate(donnees)))

    def recevoir(self):
        message = b""
        while True:
            b0, b1 = self._lire(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._lire(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._lire(8))[0]
            message += self._lire(n)
            if b0 & 0x80:
                return message.decode()

    def appeler(self, methode, **params):
        self.n += 1
        self.envoyer(json.dumps({"id": self.n, "method": methode, "params": params}))
        while True:
            r = json.loads(self.recevoir())
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(f"{methode}: {r['error']}")
                return r.get("result", {})


def navigateur(choix):
    for n in ([choix] if choix else NAVIGATEURS):
        if n and (Path(n).exists() or shutil.which(n)):
            return n
    raise SystemExit("Chrome or Edge not found: give its path with --browser")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--url", default="http://127.0.0.1:8399")
    a.add_argument("--browser")
    a.add_argument("seulement", nargs="*", help="names of the captures to take (default: all)")
    a = a.parse_args()
    SORTIE.mkdir(parents=True, exist_ok=True)
    profil = tempfile.mkdtemp(prefix="statusdots-captures-")
    port = 9339
    proc = subprocess.Popen([navigateur(a.browser), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                             f"--remote-debugging-port={port}", f"--user-data-dir={profil}", "--no-first-run",
                             "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2))
                break
            except OSError:
                time.sleep(0.2)
        ws = WebSocket(next(p for p in pages if p["type"] == "page")["webSocketDebuggerUrl"])
        ws.appeler("Page.enable")
        for nom, chemin, largeur, hauteur, theme, telephone, attente, *options in CAPTURES:
            if a.seulement and nom not in a.seulement:
                continue
            options = options[0] if options else {}
            ws.appeler("Emulation.setDeviceMetricsOverride", width=largeur, height=hauteur,
                       deviceScaleFactor=2 if telephone else options.get("zoom", 1), mobile=telephone)
            ws.appeler("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
            ws.appeler("Page.navigate", url=a.url + chemin)
            time.sleep(attente)
            if options.get("script"):
                ws.appeler("Runtime.evaluate", expression=options["script"])
                time.sleep(2)
            png = ws.appeler("Page.captureScreenshot", format="png")["data"]
            (SORTIE / f"{nom}.png").write_bytes(base64.b64decode(png))
            print(f"{nom}.png")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(profil, ignore_errors=True)


if __name__ == "__main__":
    main()
