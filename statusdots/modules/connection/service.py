"""Test of the Internet connection for the indicator of the new tab page.

A single small HTTP request to the connectivity test page of Windows (the one used by the network icon of the
taskbar), with the response time. Result kept 5 s: several open tabs do not multiply the requests.
"""
import threading
import time
import urllib.request

URL, EXPECTED = "http://www.msftconnecttest.com/connecttest.txt", b"Microsoft Connect Test"
SLOW_MS = 600


class Connection:
    def __init__(self):
        self.lock = threading.Lock()
        self.result, self.date = None, 0.0

    def state(self):
        with self.lock:
            if time.time() - self.date > 5:
                self.result, self.date = self._test(), time.time()
            return self.result

    @staticmethod
    def _test():
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(URL, timeout=4) as r:
                ok = r.read(64).startswith(EXPECTED)
        except OSError:
            ok = False
        ms = round((time.perf_counter() - start) * 1000)
        if not ok:
            # Unexpected answer: captive portal (hotel Wi-Fi…) or no network.
            return {"state": "offline", "ms": None}
        return {"state": "slow" if ms > SLOW_MS else "ok", "ms": ms}
