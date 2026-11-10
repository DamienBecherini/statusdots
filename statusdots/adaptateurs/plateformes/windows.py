"""Windows : PowerShell, taskkill, tâches planifiées, Corbeille."""
import ctypes
import os
import subprocess
from ctypes import wintypes

from ...systeme import _SANS_FENETRE, powershell_json


def _quote(nom):
    """Chaîne PowerShell entre apostrophes (les noms viennent de la configuration, pas de la page)."""
    return "'" + str(nom).replace("'", "''") + "'"


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


class Windows:
    def ecouteurs(self, port):
        # exit 0 : un port libre laisse sinon un code d'erreur à Get-NetTCPConnection
        r = powershell_json(f"@(Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue) | ForEach-Object {{\n"
                            "  $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue\n"
                            "  @{pid = [int]$_.OwningProcess; adresse = [string]$_.LocalAddress; nom = [string]$p.ProcessName}\n"
                            "} | ConvertTo-Json\nexit 0", timeout=30)
        liste = r if isinstance(r, list) else [r] if r else []
        return [e for e in liste if int(e["pid"]) > 4]         # 0 et 4 : processus du système

    def terminer_arbre(self, pid):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30,
                       creationflags=_SANS_FENETRE)

    def choisir_dossier(self, depart=""):
        script = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
            "$d.Description = 'Choisir le dossier';"
            "$d.ShowNewFolderButton = $true;"
            f"$d.SelectedPath = {_quote(depart)};"
            "$p = New-Object System.Windows.Forms.Form -Property @{TopMost = $true};"
            "if ($d.ShowDialog($p) -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; $d.SelectedPath }"
        )
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True, timeout=600)
        return r.stdout.decode("utf-8", "replace").strip() or None

    def ouvrir_dossier(self, chemin):
        os.startfile(chemin)

    def corbeille(self, chemins):
        FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
        op = _SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom="\0".join(chemins) + "\0\0",
                              fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI)
        erreur = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if erreur or op.fAnyOperationsAborted:
            raise OSError(f"mise à la Corbeille impossible (code {erreur})")

    def lancer_tache(self, nom):
        powershell_json(f"Start-ScheduledTask -TaskName {_quote(nom)} -ErrorAction Stop", timeout=30)

    def etat_tache(self, nom):
        r = powershell_json(f"$t = Get-ScheduledTask -TaskName {_quote(nom)} -ErrorAction Stop; "
                            "$i = $t | Get-ScheduledTaskInfo; "
                            "@{etat = [string]$t.State; resultat = $i.LastTaskResult} | ConvertTo-Json", timeout=30)
        return r or {}
