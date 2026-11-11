"""Notifications Windows persistantes, avec boutons, pour une pastille qui a des actions (relancer une sauvegarde…).

pystray (icone.notify) n'affiche que des notifications simples, qui disparaissent seules. Celles-ci restent à
l'écran jusqu'à un clic (scénario « reminder ») et portent un bouton par action déclarée : il ouvre le lien
« <protocole>:action/<tâche> », que le gestionnaire installé par la configuration du poste transmet à
POST /api/action (ex. supervision/lien-action.ps1, déclaré par supervision/installer-lien-actions.ps1).
« Ouvrir » : le tableau de bord ; « Fermer » : rien. Au retour au vert, la notification est retirée.
Affichées par PowerShell (API WinRT, identifiant d'application de Windows PowerShell : rien à installer),
dans un fil, pour ne jamais bloquer le moteur.

`montrer(cle, xml, groupe)` affiche une notification dont un module fournit le XML complet (ex. module agenda :
bouton « Reporter » géré par Windows) ; `retirer(cle, groupe)` la retire.
"""
import base64
import hashlib
import logging
import subprocess
import threading
from xml.sax.saxutils import escape, quoteattr

from .systeme import _SANS_FENETRE

log = logging.getLogger(__name__)
APP_ID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
GROUPE = "supervision"
MAX_BOUTONS = 3  # Windows en accepte 5 : 3 actions + « Ouvrir » + « Fermer »

_ENTETE = (
    "$ErrorActionPreference = 'Stop'\n"
    "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]\n"
    "[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]\n"
    f"$appId = '{APP_ID}'\n"
)


def etiquette(cle):
    """Identifiant court et stable d'une pastille (Windows limite l'étiquette à 64 caractères)."""
    return hashlib.sha1(cle.encode("utf-8")).hexdigest()[:16]


def xml(titre, texte, attribution, boutons, ouvrir):
    """XML de la notification. boutons : [(libellé, lien)] ; ouvrir : adresse du tableau de bord."""
    actions = "".join(f"<action activationType=\"protocol\" arguments={quoteattr(lien)} content={quoteattr(libelle)}/>"
                      for libelle, lien in boutons[:MAX_BOUTONS])
    actions += (f"<action activationType=\"protocol\" arguments={quoteattr(ouvrir)} content=\"Ouvrir\"/>"
                "<action activationType=\"system\" arguments=\"dismiss\" content=\"Fermer\"/>")
    return (f"<toast scenario=\"reminder\" activationType=\"protocol\" launch={quoteattr(ouvrir)}>"
            "<visual><binding template=\"ToastGeneric\">"
            f"<text>{escape(titre)}</text><text>{escape(texte)}</text>"
            f"<text placement=\"attribution\">{escape(attribution)}</text>"
            f"</binding></visual><actions>{actions}</actions></toast>")


def _powershell(script):
    """Lance un script PowerShell dans un fil (encodé : aucun guillemet à protéger)."""
    def executer():
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                                base64.b64encode(script.encode("utf-16-le")).decode()],
                               capture_output=True, timeout=30, creationflags=_SANS_FENETRE)
            if r.returncode != 0:
                log.warning("Notification Windows : %s", r.stderr.decode("utf-8", "replace").strip()[:300])
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("Notification Windows : %s", e)
    threading.Thread(target=executer, daemon=True, name="notification").start()


def montrer(cle, contenu_xml, groupe=GROUPE):
    """Affiche (ou remplace, même clé et même groupe) une notification à partir de son XML complet."""
    if not groupe.replace("-", "").isalnum():
        raise ValueError(f"groupe de notification invalide : {groupe!r}")
    contenu = base64.b64encode(contenu_xml.encode("utf-8")).decode()
    _powershell(_ENTETE +
                f"$xml = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{contenu}'))\n"
                "$doc = New-Object Windows.Data.Xml.Dom.XmlDocument\n$doc.LoadXml($xml)\n"
                "$n = [Windows.UI.Notifications.ToastNotification]::new($doc)\n"
                f"$n.Group = '{groupe}'\n$n.Tag = '{etiquette(cle)}'\n"
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($n)\n")


def afficher(cle, titre, texte, attribution, boutons, ouvrir):
    """Affiche (ou remplace, même pastille) une notification persistante avec boutons."""
    montrer(cle, xml(titre, texte, attribution, boutons, ouvrir))


def retirer(cle, groupe=GROUPE):
    """Retire du centre de notifications la notification d'une pastille (revenue au vert) ou d'un module."""
    if not groupe.replace("-", "").isalnum():
        raise ValueError(f"groupe de notification invalide : {groupe!r}")
    _powershell(_ENTETE + "[Windows.UI.Notifications.ToastNotificationManager]::History.Remove("
                f"'{etiquette(cle)}', '{groupe}', $appId)\n")
