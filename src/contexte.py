"""Construit le texte « INFORMATIONS DU RESTAURANT » donné au modèle à chaque question.

C'est l'approche A : tout ce que le restaurant a renseigné (carte du jour, fiche pratique, FAQ)
est relu dans les données et placé dans le prompt. Le modèle fait lui-même le lien entre
la question du client et la bonne information.
"""
import re

DEVISES = {"DZD": "DA", "AED": "AED"}


def devise_affichee(menu):
    code = menu["devise"].iloc[0] if len(menu) else ""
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


def _ligne_plat(plat, devise, descriptions):
    # Chaque attribut est écrit pour CHAQUE plat (oui / non) : avec des étiquettes seulement
    # quand c'est « oui », le modèle 4B les attribuait parfois au mauvais plat.
    alcool = plat["contient_alcool"]
    attributs = [f"végétarien : {plat['vegetarien'] or 'non renseigné'}",
                 f"épicé : {plat['epice'] or 'non renseigné'}",
                 "alcool : " + ("non" if alcool in ("", "non") else f"oui ({alcool})")]
    description = plat["description"] if descriptions == "completes" else _premiere_phrase(plat["description"])
    return (f"- {plat['nom']} — {_prix(plat['prix'])} {devise} | {' | '.join(attributs)}"
            f"\n  Allergènes : {_allergenes(plat)}\n  {description}")


def construire_contexte(donnees, restaurant_id, descriptions="completes"):
    menu = donnees.menu(restaurant_id)
    fiche = donnees.fiche(restaurant_id)
    faq = donnees.faq(restaurant_id)
    devise = devise_affichee(menu)
    blocs = []

    blocs.append("## INFORMATIONS PRATIQUES")
    for rubrique, groupe in fiche.groupby("rubrique", sort=False):
        blocs.append(f"### {rubrique}")
        blocs += [f"- {l['information']} : {l['valeur']}" for _, l in groupe.iterrows()]

    blocs.append("\n## QUESTIONS FRÉQUENTES (réponses du restaurant)")
    blocs += [f"- Q : {l['question']}\n  R : {l['reponse']}" for _, l in faq.iterrows()]

    disponibles = menu[menu["disponible"].str.lower() != "non"]
    indisponibles = menu[menu["disponible"].str.lower() == "non"]
    blocs.append(f"\n## CARTE DISPONIBLE AUJOURD'HUI (prix en {devise})")
    for categorie, groupe in disponibles.sort_values("ordre_categorie", key=lambda s: s.astype(int),
                                                     kind="stable").groupby("categorie", sort=False):
        blocs.append(f"### {categorie}")
        blocs += [_ligne_plat(p, devise, descriptions) for _, p in groupe.iterrows()]

    if len(indisponibles):
        blocs.append("\n## PLATS INDISPONIBLES AUJOURD'HUI (ne jamais les proposer ; "
                     "si le client les demande, dire qu'ils ne sont pas disponibles aujourd'hui)")
        blocs += [f"- {n}" for n in indisponibles["nom"]]
    return "\n".join(blocs)
