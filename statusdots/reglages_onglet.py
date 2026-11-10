"""Réglages de la page « Nouvel onglet », modifiés depuis son panneau (roue crantée).

Enregistrés par le service dans onglet.json (dossier de données), donc communs à tous les
navigateurs et indépendants du nettoyage de Firefox. Au premier lancement, ils sont construits
depuis la section [onglet] de config.toml (valeurs de départ).

Forme :
  {"modules": [{"id", "type", "actif", "position", "alignement", "taille", "fond", "reglages": {...}}, ...],
   "fond": {"source" (unsplash | bing | locales | aucun), "mode" (distant | local : bascule de la page),
            "collection", "assombrir", "flou", "changer_minutes"},
   "css": "..."}
Positions (zone, un tiers de la fenêtre) et alignements (point d'ancrage dans la zone) : haut|milieu|bas
+ -gauche|-centre|-droite. Ordre de la liste « modules » : ordre d'empilement des modules de même zone et
alignement (le premier contre le bord d'ancrage), et priorité de placement (en cas de manque de place,
le plus bas dans la liste cède : il rétrécit et défile).
"""
import copy
import json
import threading

POSITIONS = tuple(f"{v}-{h}" for v in ("haut", "milieu", "bas") for h in ("gauche", "centre", "droite"))
TAILLE_MAX = 200_000  # octets ; le CSS personnalisé et les liens tiennent largement


def defauts(onglet):
    """Réglages de départ, tirés de [onglet] dans config.toml."""
    o = onglet or {}
    meteo = o.get("meteo", {})
    return {
        "modules": [
            {"id": "photo-infos", "type": "photo-infos", "actif": True, "position": "bas-gauche", "taille": 12, "reglages": {}},
            {"id": "photo-commandes", "type": "photo-commandes", "actif": True, "position": "bas-centre", "taille": 14,
             "reglages": {}},
            {"id": "liens", "type": "liens", "actif": True, "position": "haut-gauche", "taille": 22,
             "reglages": {"colonnes": o.get("colonnes", 2), "nouvel_onglet": False, "liens": o.get("liens", [])}},
            {"id": "meteo", "type": "meteo", "actif": bool(meteo), "position": "haut-droite", "taille": 20,
             "reglages": {"nom": meteo.get("nom", ""), "latitude": meteo.get("latitude"),
                          "longitude": meteo.get("longitude"), "details": True}},
            {"id": "heure", "type": "heure", "actif": True, "position": "milieu-centre", "taille": 88,
             "reglages": {"secondes": False}},
            {"id": "taches", "type": "taches", "actif": True, "position": "milieu-centre", "taille": 20, "reglages": {}},
            {"id": "supervision", "type": "supervision", "actif": True, "position": "bas-centre", "taille": 14,
             "reglages": {}},
            {"id": "connexion", "type": "connexion", "actif": True, "position": "bas-droite", "taille": 12,
             "reglages": {}},
        ],
        "fond": {"source": o.get("fond", "unsplash"), "mode": "distant",
                 "collection": o.get("unsplash", {}).get("collection", "1053828"),
                 "assombrir": o.get("assombrir", 0.2), "flou": 0, "changer_minutes": o.get("changer_minutes", 15),
                 "confirmer_suppression": True},
        "css": "",
    }


def _valider(r):
    """Contrôle léger : la page est la seule à écrire ici, mais un import JSON peut être faux."""
    if not isinstance(r, dict) or not isinstance(r.get("modules"), list) or not isinstance(r.get("fond"), dict):
        raise ValueError("réglages invalides : objet avec « modules » (liste) et « fond » attendu")
    for m in r["modules"]:
        # Type non vérifié : celui d'un module absent garde sa place et ses réglages, il n'est simplement pas affiché.
        if not isinstance(m, dict) or not isinstance(m.get("type"), str) or m.get("position") not in POSITIONS:
            raise ValueError(f"module invalide : {m!r:.120}")
    if not isinstance(r.get("css", ""), str):
        raise ValueError("« css » doit être un texte")
    return r


class ReglagesOnglet:
    def __init__(self, fichier, onglet):
        self.fichier = fichier
        self.depart = defauts(onglet)
        self.verrou = threading.Lock()

    def lire(self):
        with self.verrou:
            try:
                return _valider(json.loads(self.fichier.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                return copy.deepcopy(self.depart)

    def ecrire(self, reglages):
        brut = json.dumps(_valider(reglages), ensure_ascii=False, indent=1)
        if len(brut.encode("utf-8")) > TAILLE_MAX:
            raise ValueError("réglages trop volumineux")
        with self.verrou:
            tmp = self.fichier.with_suffix(".tmp")
            tmp.write_text(brut, encoding="utf-8")
            tmp.replace(self.fichier)
        return reglages

    def reinitialiser(self):
        with self.verrou:
            self.fichier.unlink(missing_ok=True)
        return self.lire()

    def fond(self):
        return self.lire().get("fond", {})
