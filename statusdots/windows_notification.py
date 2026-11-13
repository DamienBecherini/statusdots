"""Persistent Windows notifications, with buttons, for a dot that has actions (run a backup again…).

pystray (icon.notify) only shows simple notifications, which disappear by themselves. These stay on screen until a
click ("reminder" scenario) and carry one button per declared action: it opens the link
"<protocol>:action/<task>", which the handler installed by the configuration of the machine forwards to
POST /api/action (for example supervision/action-link.ps1, declared by supervision/install-action-link.ps1).
"Open": the dashboard; "Close": nothing. When the dot turns green again, the notification is removed.
Shown through PowerShell (WinRT API, application identifier of Windows PowerShell: nothing to install), in a
thread, so as never to block the engine.

`show(key, xml, group)` shows a notification whose complete XML is provided by a module (for example the agenda
module: « Reporter » button handled by Windows); `remove(key, group)` removes it.
"""
import base64
import hashlib
import logging
import subprocess
import threading
from xml.sax.saxutils import escape, quoteattr

from .system import _NO_WIN

log = logging.getLogger(__name__)
APP_ID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
GROUP = "supervision"
MAX_BUTTONS = 3  # Windows accepts 5: 3 actions + "Open" + "Close"

_HEADER = (
    "$ErrorActionPreference = 'Stop'\n"
    "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]\n"
    "[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]\n"
    f"$appId = '{APP_ID}'\n"
)


def tag(key):
    """Short and stable identifier of a dot (Windows limits the tag to 64 characters)."""
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def xml(title, text, attribution, buttons, open):
    """XML of the notification. buttons: [(label, link)]; open: address of the dashboard."""
    actions = "".join(f"<action activationType=\"protocol\" arguments={quoteattr(link)} content={quoteattr(label)}/>"
                      for label, link in buttons[:MAX_BUTTONS])
    actions += (f"<action activationType=\"protocol\" arguments={quoteattr(open)} content=\"Ouvrir\"/>"
                "<action activationType=\"system\" arguments=\"dismiss\" content=\"Fermer\"/>")
    return (f"<toast scenario=\"reminder\" activationType=\"protocol\" launch={quoteattr(open)}>"
            "<visual><binding template=\"ToastGeneric\">"
            f"<text>{escape(title)}</text><text>{escape(text)}</text>"
            f"<text placement=\"attribution\">{escape(attribution)}</text>"
            f"</binding></visual><actions>{actions}</actions></toast>")


def _powershell(script):
    """Runs a PowerShell script in a thread (encoded: no quote to escape)."""
    def execute():
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                                base64.b64encode(script.encode("utf-16-le")).decode()],
                               capture_output=True, timeout=30, creationflags=_NO_WIN)
            if r.returncode != 0:
                log.warning("Notification Windows : %s", r.stderr.decode("utf-8", "replace").strip()[:300])
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("Notification Windows : %s", e)
    threading.Thread(target=execute, daemon=True, name="notification").start()


def show(key, content_xml, group=GROUP):
    """Shows (or replaces, same key and same group) a notification from its complete XML."""
    if not group.replace("-", "").isalnum():
        raise ValueError(f"groupe de notification invalide : {group!r}")
    content = base64.b64encode(content_xml.encode("utf-8")).decode()
    _powershell(_HEADER +
                f"$xml = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{content}'))\n"
                "$doc = New-Object Windows.Data.Xml.Dom.XmlDocument\n$doc.LoadXml($xml)\n"
                "$n = [Windows.UI.Notifications.ToastNotification]::new($doc)\n"
                f"$n.Group = '{group}'\n$n.Tag = '{tag(key)}'\n"
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($n)\n")


def display(key, title, text, attribution, buttons, open):
    """Shows (or replaces, same dot) a persistent notification with buttons."""
    show(key, xml(title, text, attribution, buttons, open))


def remove(key, group=GROUP):
    """Removes from the notification center the notification of a dot (green again) or of a module."""
    if not group.replace("-", "").isalnum():
        raise ValueError(f"groupe de notification invalide : {group!r}")
    _powershell(_HEADER + "[Windows.UI.Notifications.ToastNotificationManager]::History.Remove("
                f"'{tag(key)}', '{group}', $appId)\n")
