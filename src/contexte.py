"""Construit le texte « INFORMATIONS DU RESTAURANT » donné au modèle à chaque question.

C'est l'approche A : tout ce que le restaurant a renseigné (carte du jour, fiche pratique, FAQ)
est relu dans les données et placé dans le prompt. Le modèle fait lui-même le lien entre
la question du client et la bonne information.
"""
import re

DEVISES = {"DZD": "DA", "AED": "AED", "EUR": "€"}


def devise_affichee(code):
    return DEVISES.get(code, code)


def _prix(valeur):
    try:
        return f"{float(valeur):g}"
    except ValueError:
        return str(valeur)


def _premiere_phrase(texte):
    return re.split(r"(?<=[.!?])\s", texte.strip(), maxsplit=1)[0]


def _allergenes(plat):
    if plat["statut_allergenes"] == "inconnu" or not plat["allergenes_fr"].strip():
        return "NON RENSEIGNÉS (inconnus : ne rien garantir)"
    if plat["allergenes_fr"].strip().lower() == "aucun":
        return "aucun allergène déclaré"
    return plat["allergenes_fr"]


def _alcool(valeur):
    # « » = non renseigné (backend : contains_alcohol null). Comme pour les allergènes,
    # le modèle ne doit alors jamais affirmer que le plat est sans alcool.
    if valeur == "":
        return "NON RENSEIGNÉ (inconnu : ne rien garantir)"
    if valeur == "non":
        return "non"
    return "oui" if valeur == "oui" else f"oui ({valeur})"


def _ligne_plat(plat, devise, descriptions):
    # Chaque attribut est écrit pour CHAQUE plat (oui / non) : avec des étiquettes seulement
    # quand c'est « oui », le modèle 4B les attribuait parfois au mauvais plat.
    alcool = plat["contient_alcool"]
    attributs = [f"végétarien : {plat['vegetarien'] or 'non renseigné'}",
                 f"épicé : {plat['epice'] or 'non renseigné'}",
                 "alcool : " + _alcool(alcool)]
    description = plat["description"] if descriptions == "completes" else _premiere_phrase(plat["description"])
    ligne = (f"- {plat['nom']} — {_prix(plat['prix'])} {devise} | {' | '.join(attributs)}"
             f"\n  Allergènes : {_allergenes(plat)}\n  {description}")
    variantes = plat.get("variantes") or []
    if variantes:
        ligne += "\n  Variantes : " + ", ".join(f"{v['nom']} {_prix(v['prix'])} {devise}" for v in variantes)
    return ligne


def _grouper(lignes, cle):
    """Regroupe en gardant l'ordre de première apparition (comme pandas groupby(sort=False))."""
    groupes = {}
    for l in lignes:
        groupes.setdefault(l[cle], []).append(l)
    return groupes.items()


def construire_contexte(donnees, restaurant_id, descriptions="completes"):
    menu = donnees.menu(restaurant_id)
    fiche = donnees.fiche(restaurant_id)
    faq = donnees.faq(restaurant_id)
    devise = devise_affichee(donnees.devise(restaurant_id))
    blocs = []

    blocs.append("## INFORMATIONS PRATIQUES")
    for rubrique, groupe in _grouper(fiche, "rubrique"):
        blocs.append(f"### {rubrique}")
        blocs += [f"- {l['information']} : {l['valeur']}" for l in groupe]

    blocs.append("\n## QUESTIONS FRÉQUENTES (réponses du restaurant)")
    blocs += [f"- Q : {l['question']}\n  R : {l['reponse']}" for l in faq]

    disponibles = [p for p in menu if p["disponible"].lower() != "non"]
    indisponibles = [p for p in menu if p["disponible"].lower() == "non"]
    blocs.append(f"\n## CARTE DISPONIBLE AUJOURD'HUI (prix en {devise})")
    for categorie, groupe in _grouper(sorted(disponibles, key=lambda p: int(p["ordre_categorie"])), "categorie"):
        blocs.append(f"### {categorie}")
        blocs += [_ligne_plat(p, devise, descriptions) for p in groupe]

    if indisponibles:
        blocs.append("\n## PLATS INDISPONIBLES AUJOURD'HUI (ne jamais les proposer ; "
                     "si le client les demande, dire qu'ils ne sont pas disponibles aujourd'hui)")
        blocs += [f"- {p['nom']}" for p in indisponibles]
    return "\n".join(blocs)
