"""Petits outils de texte partagés par les garde-fous et l'évaluation."""
import re
import unicodedata


def normaliser(texte):
    """Minuscules, sans accents, espaces simplifiés : « Künefe » et « kunefe » deviennent identiques."""
    t = str(texte or "").replace("œ", "oe").replace("Œ", "oe").replace("æ", "ae")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").lower()
    t = re.sub(r"[’`´]", "'", t)
    t = re.sub(r"[–—−]", "-", t)
    # « 1 100 », « 1.100 » ou « 1 100 » (espace insécable) deviennent « 1100 »
    t = re.sub(r"(?<=\d)[\s  .](?=\d{3}(?!\d))", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _motif(terme):
    """Un terme cherché comme mot entier (« 50 » ne doit pas trouver « 150 »).
    Les termes d'au moins 4 lettres acceptent le pluriel : « disponible » trouve « disponibles »."""
    pluriel = r"(?:e?s)?" if len(terme) >= 4 and terme[-1].isalpha() else ""
    return re.compile(r"(?<![a-z0-9])" + re.escape(terme) + pluriel + r"(?![a-z0-9])")


def contient(texte_norm, terme):
    terme = normaliser(terme)
    if not terme:
        return False
    if _motif(terme).search(texte_norm):
        return True
    # tolérance : « 2h » / « 2 h », « 5km » / « 5 km »
    sans_espace = terme.replace(" ", "")
    return bool(sans_espace) and _motif(sans_espace).search(texte_norm.replace(" ", "")) is not None


def verifier_attendus(reponse, doit_contenir="", ne_doit_pas_contenir=""):
    """Contrôles du jeu de test.
    doit_contenir : groupes séparés par « && » (tous obligatoires), alternatives séparées par « | ».
    ne_doit_pas_contenir : termes séparés par « | » (aucun ne doit apparaître).
    Renvoie la liste des échecs (vide = tout est bon)."""
    t = normaliser(reponse)
    echecs = []
    for groupe in [g for g in str(doit_contenir or "").split("&&") if g.strip()]:
        options = [o.strip() for o in groupe.split("|") if o.strip()]
        if not any(contient(t, o) for o in options):
            echecs.append("manque : " + " | ".join(options[:6]) + (" …" if len(options) > 6 else ""))
    for terme in [x.strip() for x in str(ne_doit_pas_contenir or "").split("|") if x.strip()]:
        if contient(t, terme):
            echecs.append("interdit présent : " + terme)
    return echecs


def phrases(texte):
    """Découpe une réponse en phrases (et en lignes de liste)."""
    morceaux = re.split(r"(?<=[.!?؟])\s+|\n+", str(texte or ""))
    return [m for m in (x.strip() for x in morceaux) if m]


def trouve(texte_norm, alias):
    return _motif(alias).search(texte_norm) is not None
