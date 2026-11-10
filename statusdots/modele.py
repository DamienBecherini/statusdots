"""Types partagés : états, résultat d'un contrôle, exceptions."""
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Du meilleur au pire. « inconnu » est pire que « ok » : silence ≠ succès.
ETATS = ("ok", "inconnu", "attention", "critique")


def pire(etats):
    etats = list(etats)
    if not etats:
        return "inconnu"
    return max(etats, key=ETATS.index)


@dataclass
class Resultat:
    cle: str            # identifiant stable, ex. "duplicati/Keepass_2fast"
    titre: str          # libellé court affiché sur la pastille
    etat: str           # une valeur de ETATS
    valeur: str         # résumé d'une ligne, ex. « réussie il y a 6 h »
    detail: str = ""    # texte long (message d'erreur, liste…)
    donnees: dict = field(default_factory=dict)  # valeurs brutes, pour l'API
    groupe: str = ""    # groupe d'affichage, s'il diffère de celui du contrôle (résultats relayés d'un autre service)
    fiche: str = ""     # lien vers la fiche de procédure, s'il diffère de celui du contrôle
    ligne: str = ""     # tableau : résultats de même « ligne » d'un groupe affichés sur une seule rangée,
    colonne: str = ""   # chacun dans sa colonne (ex. invité « 100 fichiers » : « État », « Sauvegarde »)
    bloc: str = ""      # sous-titre dans le groupe (ex. « Dossiers partagés »)
    icone: str = ""     # icône devant le nom (dossier, appareil, corbeille, disque, stockage, ct, vm…)
    lien: str = ""      # adresse ouverte dans un nouvel onglet par l'icône « lien externe » (ex. le site testé)


def age_max(controle):
    """Âge en secondes au-delà duquel le résultat d'un contrôle est périmé : `age_max`, sinon trois intervalles et 2 min."""
    return controle.get("age_max", 3 * controle.get("intervalle", 600) + 120)


def effectif(resultat, age_limite, instant):
    """Résultat tel qu'affiché : une donnée trop vieille passe en « inconnu »."""
    e = dict(resultat)
    e["perime"] = instant - resultat["mesure"] > age_limite
    if e["perime"]:
        e["etat"] = "inconnu"
        e["valeur"] = f"{resultat['valeur']} — donnée périmée"
    return e


def transitions(effectifs, derniers_etats):
    """[(cle, ancien état, résultat effectif)] pour les résultats dont l'état diffère du dernier connu."""
    return [(cle, derniers_etats.get(cle), e) for cle, e in effectifs.items() if derniers_etats.get(cle) != e["etat"]]


def jauge(nom, pct, total=None, seuils=None, texte=None, neutre=False):
    """Barre de remplissage affichée par le tableau de bord, à mettre dans donnees["jauges"] (liste).
    pct : 0-100 ; total : octets (affiché « 18 % de 2 Go ») ; seuils [orange, rouge] en % pour la
    couleur ; texte : remplace le libellé ; neutre : barre grise (ex. place attribuée, sans alerte)."""
    return {"nom": nom, "pct": round(pct, 1), "total": total, "seuils": seuils, "texte": texte, "neutre": neutre}


class Indisponible(Exception):
    """La source n'est pas consultable maintenant (ex. WSL arrêté).

    Le moteur garde alors les résultats précédents, qui deviendront gris
    s'ils dépassent leur âge maximal.
    """


def maintenant():
    return datetime.now(timezone.utc)


def depuis(dt, ref=None):
    """« il y a 3 h », « il y a 2 j » : âge lisible d'une date UTC."""
    s = ((ref or maintenant()) - dt).total_seconds()
    if s < 90:
        return "à l'instant"
    if s < 5400:
        return f"il y a {round(s / 60)} min"
    if s < 172800:
        return f"il y a {round(s / 3600)} h"
    return f"il y a {round(s / 86400)} j"


def heure_locale(dt):
    return dt.astimezone().strftime("%d/%m %H:%M")


def selon_seuils(valeur, orange, rouge):
    """État d'une valeur croissante (âge, taux de remplissage…)."""
    if rouge is not None and valeur >= rouge:
        return "critique"
    if orange is not None and valeur >= orange:
        return "attention"
    return "ok"
