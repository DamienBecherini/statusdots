"""Windows: PowerShell, taskkill, scheduled tasks, Recycle Bin."""
import ctypes
import os
import subprocess
from ctypes import wintypes

from ...system import _NO_WIN, powershell_json


def _quote(name):
    """PowerShell string between single quotes (the names come from the configuration, not from the page)."""
    return "'" + str(name).replace("'", "''") + "'"


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


class Windows:
    def listeners(self, port):
        # exit 0: otherwise a free port leaves an error code from Get-NetTCPConnection
        r = powershell_json(f"@(Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue) | ForEach-Object {{\n"
                            "  $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue\n"
                            "  @{pid = [int]$_.OwningProcess; address = [string]$_.LocalAddress; name = [string]$p.ProcessName}\n"
                            "} | ConvertTo-Json\nexit 0", timeout=30)
        items = r if isinstance(r, list) else [r] if r else []
        return [e for e in items if int(e["pid"]) > 4]         # 0 and 4: system processes

    def finish_tree(self, pid):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30,
                       creationflags=_NO_WIN)

    def choose_folder(self, initial=""):
        script = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
            "$d.Description = 'Choisir le dossier';"
            "$d.ShowNewFolderButton = $true;"
            f"$d.SelectedPath = {_quote(initial)};"
            "$p = New-Object System.Windows.Forms.Form -Property @{TopMost = $true};"
            "if ($d.ShowDialog($p) -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; $d.SelectedPath }"
        )
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True, timeout=600)
        return r.stdout.decode("utf-8", "replace").strip() or None

    def open_folder(self, path):
        os.startfile(path)

    def trash(self, paths):
        FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
        op = _SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom="\0".join(paths) + "\0\0",
                              fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI)
        error = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if error or op.fAnyOperationsAborted:
            raise OSError(f"mise à la Corbeille impossible (code {error})")

    def launch_task(self, name):
        powershell_json(f"Start-ScheduledTask -TaskName {_quote(name)} -ErrorAction Stop", timeout=30)

    def state_task(self, name):
        r = powershell_json(f"$t = Get-ScheduledTask -TaskName {_quote(name)} -ErrorAction Stop; "
                            "$i = $t | Get-ScheduledTaskInfo; "
                            "@{state = [string]$t.State; result = $i.LastTaskResult} | ConvertTo-Json", timeout=30)
        return r or {}
