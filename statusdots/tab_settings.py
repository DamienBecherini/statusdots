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

POSITIONS = tuple(f"{v}-{h}" for v in ("top", "middle", "bottom") for h in ("left", "center", "right"))
SIZE_MAX = 200_000  # octets ; le CSS personnalisé et les liens tiennent largement


def defaults(tab):
    """Réglages de départ, tirés de [onglet] dans config.toml."""
    o = tab or {}
    weather = o.get("weather", {})
    return {
        "modules": [
            {"id": "photo-details", "type": "photo-details", "active": True, "position": "bottom-left", "size": 12, "settings": {}},
            {"id": "photo-commands", "type": "photo-commands", "active": True, "position": "bottom-center", "size": 14,
             "settings": {}},
            {"id": "links", "type": "links", "active": True, "position": "top-left", "size": 22,
             "settings": {"columns": o.get("columns", 2), "new_tab": False, "links": o.get("links", [])}},
            {"id": "weather", "type": "weather", "active": bool(weather), "position": "top-right", "size": 20,
             "settings": {"name": weather.get("name", ""), "latitude": weather.get("latitude"),
                          "longitude": weather.get("longitude"), "details": True}},
            {"id": "clock", "type": "clock", "active": True, "position": "middle-center", "size": 88,
             "settings": {"seconds": False}},
            {"id": "tasks", "type": "tasks", "active": True, "position": "middle-center", "size": 20, "settings": {}},
            {"id": "supervision", "type": "supervision", "active": True, "position": "bottom-center", "size": 14,
             "settings": {}},
            {"id": "connection", "type": "connection", "active": True, "position": "bottom-right", "size": 12,
             "settings": {}},
        ],
        "background": {"source": o.get("background", "unsplash"), "mode": "remote",
                 "collection": o.get("unsplash", {}).get("collection", "1053828"),
                 "darken": o.get("darken", 0.2), "blur": 0, "change_minutes": o.get("change_minutes", 15),
                 "confirm_deletion": True},
        "css": "",
    }


def _validate(r):
    """Contrôle léger : la page est la seule à écrire ici, mais un import JSON peut être faux."""
    if not isinstance(r, dict) or not isinstance(r.get("modules"), list) or not isinstance(r.get("background"), dict):
        raise ValueError("réglages invalides : objet avec « modules » (liste) et « fond » attendu")
    for m in r["modules"]:
        # Type non vérifié : celui d'un module absent garde sa place et ses réglages, il n'est simplement pas affiché.
        if not isinstance(m, dict) or not isinstance(m.get("type"), str) or m.get("position") not in POSITIONS:
            raise ValueError(f"module invalide : {m!r:.120}")
    if not isinstance(r.get("css", ""), str):
        raise ValueError("« css » doit être un texte")
    return r


class TabSettings:
    def __init__(self, file, tab):
        self.file = file
        self.initial = defaults(tab)
        self.lock = threading.Lock()

    def read(self):
        with self.lock:
            try:
                return _validate(json.loads(self.file.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                return copy.deepcopy(self.initial)

    def write(self, settings):
        raw = json.dumps(_validate(settings), ensure_ascii=False, indent=1)
        if len(raw.encode("utf-8")) > SIZE_MAX:
            raise ValueError("réglages trop volumineux")
        with self.lock:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(raw, encoding="utf-8")
            tmp.replace(self.file)
        return settings

    def reset(self):
        with self.lock:
            self.file.unlink(missing_ok=True)
        return self.read()

    def background(self):
        return self.read().get("background", {})
