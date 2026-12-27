"""Convertit un restaurant des CSV (donnees/) en événement Lambda, au format envoyé par le backend.

Usage :
    python scripts/csv_vers_evenement.py 101 "Que me conseillez-vous sans gluten ?" > lambda/test-event.json

Sert à tester la Lambda (console AWS, « Test ») et à vérifier le contrat sans le backend.
"""
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src.donnees import Donnees  # noqa: E402

FICHE_IDENTITE = {"Nom", "Ville", "Alcool servi"}
FUSEAUX = {"AED": "+04:00", "DZD": "+01:00", "EUR": "+01:00"}


def _booleen(valeur):
    v = (valeur or "").strip().lower()
    if v in ("oui", "léger"):
        return True
    if v == "non":
        return False
    return None  # « à vérifier », vide…


def _plat(p):
    allergenes = [a.strip() for a in p["allergenes_fr"].split(",") if a.strip() and a.strip().lower() != "aucun"]
    alcool = p["contient_alcool"].strip()
    return {
        "id": int(p["id_plat"]) if p["id_plat"].isdigit() else p["id_plat"],
        "category": p["categorie"],
        "category_order": int(p["ordre_categorie"] or 0),
        "name": p["nom"],
        "description": p["description"],
        "price": float(p["prix"]) if p["prix"] else None,
        "allergens": allergenes,
        "allergens_status": "unknown" if p["statut_allergenes"] == "inconnu" or not p["allergenes_fr"].strip()
        else "declared",
        "available": p["disponible"].lower() != "non",
        "vegetarian": _booleen(p["vegetarien"]),
        "spicy": _booleen(p["epice"]),
        "contains_alcohol": False if alcool in ("", "non") else alcool,
        "variants": [],
    }


def evenement(restaurant_id, message):
    d = Donnees(RACINE / "donnees")
    rid = int(restaurant_id)
    devise = d.devise(rid)
    return {
        "restaurant": {
            "id": rid,
            "name": d.info(rid, "Nom"),
            "city": d.info(rid, "Ville"),
            "currency": devise,
            "serves_alcohol": d.info(rid, "Alcool servi").lower().startswith("oui"),
            "practical_info": [{"section": l["rubrique"], "label": l["information"], "value": l["valeur"]}
                               for l in d.fiche(rid) if l["information"] not in FICHE_IDENTITE],
            "faq": [{"theme": l["theme"], "question": l["question"], "answer": l["reponse"]} for l in d.faq(rid)],
            "menu": [_plat(p) for p in d.menu(rid)],
        },
        "history": [],
        "message": message,
        "moment": f"2026-11-20T13:00:00{FUSEAUX.get(devise, '+00:00')}",
        "context_version": f"test-csv-{rid}",
    }


if __name__ == "__main__":
    rid = sys.argv[1] if len(sys.argv) > 1 else "101"
    question = sys.argv[2] if len(sys.argv) > 2 else "Bonjour ! Que me conseillez-vous comme entrée végétarienne ?"
    print(json.dumps(evenement(rid, question), ensure_ascii=False, indent=2))
