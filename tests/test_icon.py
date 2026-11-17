"""Menu of the taskbar icon (skipped when pystray is not installed)."""
import threading
import unittest
from unittest import mock

try:
    import pystray
except Exception:  # pystray missing, or without graphical interface (server)
    pystray = None


class IconFake:
    def __init__(self, *_):
        self.menu, self.icon, self.title = None, None, None

    def run(self):
        pass

    def stop(self):
        pass


@unittest.skipUnless(pystray, "pystray absent")
class Menu(unittest.TestCase):
    def labels_and_menu(self, **options):
        from statusdots import icon
        halt = threading.Event()
        self.addCleanup(halt.set)
        engine = mock.MagicMock()
        engine.state.return_value = {"global": "ok", "groups": []}
        created = []

        def make(*a):
            created.append(IconFake(*a))
            return created[-1]

        with mock.patch.object(icon.pystray, "Icon", make):
            icon.launch(engine, "http://x/", halt, **options)
        return {str(i.text): i for i in created[0].menu.items}, created[0]

    def test_restart_request_runs_again(self):
        restart = mock.MagicMock()
        items, ic = self.labels_and_menu(restart=restart)
        items["Redémarrer la supervision"](ic)
        restart.assert_called_once()

    def test_missing_restart_function(self):
        items, _ = self.labels_and_menu()
        self.assertFalse(items["Redémarrer la supervision"].visible)
