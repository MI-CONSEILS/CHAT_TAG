"""La seule porte d'accès aux données des restaurants.

Aujourd'hui : les fichiers CSV du dossier donnees/.
Plus tard : l'API The Tag. Il suffira de réécrire cette classe, le reste du code ne change pas.
Chaque lecture est filtrée par restaurant_id : un restaurant ne voit jamais les données d'un autre.
"""
from pathlib import Path

import pandas as pd


class Donnees:
    def __init__(self, dossier):
        dossier = Path(dossier)

        def lire(nom):
            table = pd.read_csv(dossier / nom, sep=";", encoding="utf-8-sig", dtype=str).fillna("")
            table["restaurant_id"] = table["restaurant_id"].astype(int)
            return table

        self._menus = lire("menus.csv")
        self._fiches = lire("fiches_restaurants.csv")
        self._faq = lire("faq.csv")

    def restaurants(self):
        """{restaurant_id: nom}"""
        noms = self._fiches[self._fiches["information"] == "Nom"]
        return dict(zip(noms["restaurant_id"], noms["valeur"]))

    def _verifier(self, restaurant_id):
        if int(restaurant_id) not in self.restaurants():
            raise ValueError(f"restaurant_id inconnu : {restaurant_id}")
        return int(restaurant_id)

    def menu(self, restaurant_id):
        rid = self._verifier(restaurant_id)
        return self._menus[self._menus["restaurant_id"] == rid].copy()

    def fiche(self, restaurant_id):
        rid = self._verifier(restaurant_id)
        return self._fiches[self._fiches["restaurant_id"] == rid].copy()

    def faq(self, restaurant_id):
        rid = self._verifier(restaurant_id)
        return self._faq[self._faq["restaurant_id"] == rid].copy()

    def info(self, restaurant_id, information, defaut=""):
        fiche = self.fiche(restaurant_id)
        ligne = fiche[fiche["information"] == information]
        return ligne["valeur"].iloc[0] if len(ligne) else defaut
