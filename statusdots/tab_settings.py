"""Settings of the new tab page, changed from its panel (gear wheel).

Saved by the service in tab.json (data folder), so shared by all browsers and independent of the cleaning of
Firefox. On the first start, they are built from the [tab] section of config.toml (initial values).

Shape:
  {"modules": [{"id", "type", "active", "position", "alignment", "size", "background", "settings": {...}}, ...],
   "background": {"source" (unsplash | bing | local | none), "mode" (remote | local: switch of the page),
                  "collection", "darken", "blur", "change_minutes"},
   "css": "..."}
Positions (zone, a third of the window) and alignments (anchor point in the zone): top|middle|bottom
+ -left|-center|-right. Order of the "modules" list: stacking order of the modules of the same zone and alignment
(the first one against the anchoring edge), and placement priority (when space is missing, the lowest in the list
gives way: it shrinks and scrolls).
"""
import copy
import json
import threading

POSITIONS = tuple(f"{v}-{h}" for v in ("top", "middle", "bottom") for h in ("left", "center", "right"))
SIZE_MAX = 200_000  # bytes; the custom CSS and the links fit easily


def defaults(tab):
    """Initial settings, taken from [tab] in config.toml."""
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
    """Light check: the page is the only one writing here, but an imported JSON can be wrong."""
    if not isinstance(r, dict) or not isinstance(r.get("modules"), list) or not isinstance(r.get("background"), dict):
        raise ValueError("réglages invalides : objet avec « modules » (liste) et « background » attendus")
    for m in r["modules"]:
        # Type not checked: the one of a missing module keeps its place and its settings, it is simply not shown.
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
