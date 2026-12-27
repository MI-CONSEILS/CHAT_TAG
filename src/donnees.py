"""La seule porte d'accès aux données des restaurants.

Deux sources, avec exactement la même interface (le reste du code ne voit pas la différence) :
  - Donnees : les fichiers CSV du dossier donnees/ (tests, évaluation, terminal) ;
  - DonneesPayload : le JSON envoyé par le backend The Tag à la Lambda (un seul restaurant).

Chaque ligne est un dictionnaire de textes, avec les mêmes colonnes que les CSV
(menus.csv, fiches_restaurants.csv, faq.csv). Chaque lecture est filtrée par restaurant_id :
un restaurant ne voit jamais les données d'un autre.

Pas de pandas ici : le code doit tourner dans une Lambda AWS sans dépendance lourde.
"""
import csv
from pathlib import Path


class _Source:
    """Méthodes communes aux deux sources. Les sous-classes remplissent _menus, _fiches et _faq."""

    def restaurants(self):
        """{restaurant_id: nom}"""
        return {l["restaurant_id"]: l["valeur"] for l in self._fiches if l["information"] == "Nom"}

    def _verifier(self, restaurant_id):
        if int(restaurant_id) not in self.restaurants():
            raise ValueError(f"restaurant_id inconnu : {restaurant_id}")
        return int(restaurant_id)

    def menu(self, restaurant_id):
        rid = self._verifier(restaurant_id)
        return [dict(l) for l in self._menus if l["restaurant_id"] == rid]

    def fiche(self, restaurant_id):
        rid = self._verifier(restaurant_id)
        return [dict(l) for l in self._fiches if l["restaurant_id"] == rid]

    def faq(self, restaurant_id):
        rid = self._verifier(restaurant_id)
        return [dict(l) for l in self._faq if l["restaurant_id"] == rid]

    def info(self, restaurant_id, information, defaut=""):
        for ligne in self.fiche(restaurant_id):
            if ligne["information"] == information:
                return ligne["valeur"]
        return defaut

    def devise(self, restaurant_id):
        """Code de la devise du restaurant (AED, DZD, EUR…)."""
        menu = self.menu(restaurant_id)
        return menu[0]["devise"] if menu else ""


class Donnees(_Source):
    """Les fichiers CSV du dossier donnees/ (séparateur « ; », UTF-8 avec BOM)."""

    def __init__(self, dossier):
        dossier = Path(dossier)

        def lire(nom):
            with open(dossier / nom, encoding="utf-8-sig", newline="") as f:
                lignes = [{k: (v or "") for k, v in l.items()} for l in csv.DictReader(f, delimiter=";")]
            for l in lignes:
                l["restaurant_id"] = int(l["restaurant_id"])
            return lignes

        self._menus = lire("menus.csv")
        self._fiches = lire("fiches_restaurants.csv")
        self._faq = lire("faq.csv")


def _oui_non(valeur):
    """true → « oui », false → « non », absent → « » (non renseigné), texte gardé tel quel."""
    if valeur is None or valeur == "":
        return ""
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, (int, float)):
        return "oui" if valeur > 0 else "non"
    return str(valeur)


def _prix(valeur):
    return "" if valeur is None or valeur == "" else str(valeur)


class DonneesPayload(_Source):
    """Le restaurant envoyé par le backend dans l'événement de la Lambda (champ « restaurant »).

    Format (voir LISEZMOI.md, « Contrat de la Lambda ») :
      id, name, city, currency, serves_alcohol,
      practical_info : [{section, label, value}],
      faq : [{theme, question, answer}],
      menu : [{id, category, category_order, name, description, price, allergens: [noms FR],
               allergens_status: declared|unknown, available, vegetarian, spicy, contains_alcohol,
               variants: [{name, price}]}],
      unavailable : (facultatif) mêmes objets que menu, toujours considérés comme indisponibles.
    """

    def __init__(self, restaurant):
        if not isinstance(restaurant, dict):
            raise ValueError("restaurant doit être un objet")
        try:
            rid = int(restaurant["id"])
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError("restaurant.id manquant ou invalide") from e
        if not str(restaurant.get("name") or "").strip():
            raise ValueError("restaurant.name manquant")
        self._devise = str(restaurant.get("currency") or "").upper()

        def fiche(rubrique, information, valeur):
            return {"restaurant_id": rid, "rubrique": rubrique, "information": information,
                    "valeur": str(valeur), "source": "backend"}

        alcool = restaurant.get("serves_alcohol")
        self._fiches = [fiche("Identité", "Nom", restaurant["name"])]
        if restaurant.get("city"):
            self._fiches.append(fiche("Identité", "Ville", restaurant["city"]))
        if alcool is not None:
            self._fiches.append(fiche("Identité", "Alcool servi", "Oui" if alcool else "Non"))
        for info in restaurant.get("practical_info") or []:
            if str(info.get("value") or "").strip() and info.get("label"):
                self._fiches.append(fiche(info.get("section") or "Informations", info["label"], info["value"]))

        self._faq = [{"restaurant_id": rid, "theme": q.get("theme") or "", "question": q["question"],
                      "reponse": q["answer"], "source": "backend"}
                     for q in restaurant.get("faq") or [] if q.get("question") and q.get("answer")]

        plats = [(p, True) for p in restaurant.get("menu") or []]
        plats += [(p, False) for p in restaurant.get("unavailable") or []]
        self._menus = [self._plat(rid, p, dans_menu) for p, dans_menu in plats if p.get("name")]

    def _plat(self, rid, p, dans_menu):
        allergenes = [str(a).strip() for a in p.get("allergens") or [] if str(a).strip()]
        if p.get("allergens_status") == "declared":
            statut, texte = "déclaré", ", ".join(allergenes) if allergenes else "Aucun"
        else:
            # Par défaut : inconnu. Le chatbot ne garantit alors jamais l'absence d'un allergène.
            statut, texte = "inconnu", ""
        disponible = dans_menu and p.get("available", True) is not False
        alcool = p.get("contains_alcohol")
        return {
            "restaurant_id": rid,
            "categorie": str(p.get("category") or "Autres"),
            "ordre_categorie": str(int(p.get("category_order") or 0)),
            "id_plat": str(p.get("id") or ""),
            "nom": str(p["name"]),
            "description": str(p.get("description") or ""),
            "prix": _prix(p.get("price")),
            "devise": self._devise,
            "allergenes_fr": texte,
            "allergenes_en": "",
            "statut_allergenes": statut,
            "disponible": "oui" if disponible else "non",
            "vegetarien": _oui_non(p.get("vegetarian")),
            "epice": _oui_non(p.get("spicy")),
            # true → « oui », false → « non », texte libre (« Sauce au vin blanc ») gardé tel quel,
            # absent → « » : traité comme « sans alcool », comme dans les CSV.
            "contient_alcool": _oui_non(alcool),
            "variantes": [{"nom": str(v["name"]), "prix": _prix(v.get("price"))}
                          for v in p.get("variants") or [] if v.get("name")],
        }

    def devise(self, restaurant_id):
        self._verifier(restaurant_id)
        return self._devise
