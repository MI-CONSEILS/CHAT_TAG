"""Garde-fous : vérifications faites par le code APRÈS la réponse du modèle.

Ils ne servent pas à « comprendre » la demande (c'est le rôle du modèle) : ils contrôlent
seulement les erreurs graves, avec les données du restaurant comme référence.

Alertes graves (le modèle est relancé une fois) :
  - fuite_autre_restaurant : un plat, un nom ou un code wifi d'un autre restaurant
  - devise_autre_restaurant : des DA chez Loop, des AED chez Dar Yasmine…
  - plat_indisponible : un plat retiré du menu du jour, proposé sans que le client l'ait demandé
  - allergene_conflit / allergene_inconnu : un plat proposé malgré l'allergie du client
  - alcool_conflit / vegetarien_conflit : idem pour l'alcool et le régime végétarien
  - format_interne : la réponse recopie les lignes brutes de la carte (« | végétarien : … », « NON RENSEIGNÉ … »)
  - alcool_inconnu : un plat dont l'alcool n'est pas renseigné, proposé sans réserve à un client
    qui évite l'alcool
  - reponse_vide
Avertissements (notés pour l'évaluation) :
  - prix_inconnu : un prix qui n'existe nulle part dans les données
  - rappel_allergie_ajoute : le rappel « confirmez avec le serveur » manquait, le code l'a ajouté
"""
import itertools
import re

from .texte import normaliser, phrases, trouve

# Mots qui désignent chaque allergène dans les messages des clients (français, anglais, darija)
ALLERGENES = {
    "lait": ["lait", "lactose", "laitier", "laitiers", "produits laitiers", "fromage", "dairy", "milk", "hlib"],
    "gluten": ["gluten", "ble", "wheat", "coeliaque", "celiaque", "celiac"],
    "fruits a coque": ["fruits a coque", "fruit a coque", "noix", "amande", "amandes", "pistache", "pistaches",
                       "noisette", "noisettes", "cajou", "nuts", "nut", "tree nuts", "almond", "almonds",
                       "pistachio", "pistachios", "louz"],
    "arachides": ["arachide", "arachides", "cacahuete", "cacahuetes", "peanut", "peanuts"],
    "oeufs": ["oeuf", "oeufs", "egg", "eggs"],
    "soja": ["soja", "soy", "soya"],
    "sesame": ["sesame", "jeljlan"],
    "poisson": ["poisson", "poissons", "fish", "hout"],
    "crustaces": ["crustace", "crustaces", "crevette", "crevettes", "homard", "langouste", "shrimp", "shrimps",
                  "prawn", "prawns", "lobster", "shellfish", "crab", "crabe"],
    "mollusques": ["mollusque", "mollusques", "calamar", "calamars", "moule", "moules", "poulpe", "squid",
                   "mussel", "mussels", "octopus"],
    "moutarde": ["moutarde", "mustard"],
    "celeri": ["celeri", "celery"],
    "sulfites": ["sulfite", "sulfites", "sulphite", "sulphites"],
}
DECLENCHEUR_ALLERGIE = re.compile(r"allerg|intoleran|coeliaque|celiaque|celiac")
NEGATION = r"(?:sans|pas de|pas d'|no|without|avoid|evite\w*|bla|ma fihach|makach)"
SANS_ALCOOL = re.compile(r"sans alcool|pas d'alcool|pas d alcool|ne bois pas|ne boit pas|no alcohol|non[- ]alcoholic|"
                         r"alcohol[- ]free|don'?t drink|do not drink|ma nachrabch|ma nechrebch|ma nechrabch")
VEGETARIEN = re.compile(r"vegetarien|vegetarienne|vegetarian|vegan|vegane|ne mange pas de viande|pas de viande|"
                        r"no meat|meatless|nabati")
PESCO = re.compile(r"poisson|fish|fruits de mer|seafood")
# Une phrase qui MET EN GARDE contre un plat n'est pas une recommandation
MISE_EN_GARDE = re.compile(r"contient|contain|evit|avoid|deconseill|ne convient|not suitable|attention|"
                           r"malheureusement|unfortunately|instead|plutot|a eviter|risque|pas adapte|not recommended")
# Une phrase qui dit qu'on ne peut pas garantir l'absence d'alcool est une réponse correcte
INCERTAIN = re.compile(r"garanti|guarantee|renseign|confirm|verifi|check|sais pas|ne peux pas|not sure|"
                       r"don'?t know|demander|ask")
# Lignes brutes de la carte recopiées telles quelles (le client ne doit jamais les voir)
FORMAT_INTERNE = re.compile(r"\|\s*(?:vegetarien|epice|alcool)\s*:|non renseigne\w*\s*\(inconnu|ne rien garantir")
MARQUEUR_INCONNU = re.compile(r"non renseigne\w*\s*\(inconnu\s*:\s*ne rien garantir\)")
FAUSSE_ASSURANCE = re.compile(r"ne contient pas|doesn'?t contain|does not contain|sans danger|safe for you")
INDISPONIBLE = re.compile(r"disponible|available|indispo|pas aujourd|not today|epuise|rupture|makach|plus servi")
RAPPEL_SERVEUR = re.compile(r"serveur|serveuse|personnel|equipe|staff|waiter|server|confirm")
NOMS_GENERIQUES = {"eau minerale", "soda", "salade de fruits", "the a la menthe", "jus d'orange presse",
                   "still water", "sparkling water", "coke", "fresh juice"}
MOTS_DEVISE = {"AED": r"aed|dhs?|dirhams?", "DZD": r"da|dzd|dinars?", "EUR": r"eur|euros?|€"}


def _alias(nom):
    """Différentes façons d'écrire un plat : « TRUFFLE GNOCCHIS » → « truffle gnocchis », « truffle gnocchi »…"""
    n = normaliser(nom)
    alias = {n}
    if "&" in n:
        avant = n.split("&")[0].strip()
        if len(avant) >= 6:
            alias.add(avant)
        alias.add(n.replace("&", "and"))
        alias.add(n.replace("&", "et"))
    for prefixe in ("classic vanilla ", "classic ", "traditional ", "fresh "):
        if n.startswith(prefixe):
            alias.add(n[len(prefixe):])
    if n.endswith("s") and len(n) > 6:
        alias.add(n[:-1])
    return {re.sub(r"\s+", " ", a).strip() for a in alias if a.strip()}


class Verificateur:
    def __init__(self, donnees):
        self.donnees = donnees
        self.ids = list(donnees.restaurants())
        self.menus = {rid: donnees.menu(rid) for rid in self.ids}
        self.alias = {rid: self._alias_menu(m) for rid, m in self.menus.items()}
        self.prix_connus = {rid: self._prix_connus(rid) for rid in self.ids}
        self.textes = {rid: normaliser(" ".join(l["valeur"] for l in donnees.fiche(rid)) + " " +
                                       " ".join(l["reponse"] for l in donnees.faq(rid)) + " " +
                                       " ".join(p["description"] for p in self.menus[rid]))
                       for rid in self.ids}

    # ---------------------------------------------------------------- préparation
    def _alias_menu(self, menu):
        """{alias: index du plat}, en retirant les alias qui désignent plusieurs plats."""
        compte, resultat = {}, {}
        for idx, plat in enumerate(menu):
            for a in _alias(plat["nom"]):
                compte[a] = compte.get(a, 0) + 1
                resultat[a] = idx
        return {a: i for a, i in resultat.items() if compte[a] == 1}

    def _prix_connus(self, rid):
        prix = sorted({float(p["prix"]) for p in self.menus[rid] if p["prix"]})
        connus = set(prix)
        for k in range(2, 7):
            connus |= {k * p for p in prix}
        for combo in itertools.combinations_with_replacement(prix, 2):
            connus.add(sum(combo))
        for combo in itertools.combinations(prix, 3):
            connus.add(sum(combo))
        # prix des variantes (données du backend) : connus tels quels
        connus |= {float(v["prix"]) for p in self.menus[rid] for v in p.get("variantes") or [] if v["prix"]}
        textes = (" ".join(l["valeur"] for l in self.donnees.fiche(rid)) + " "
                  + " ".join(l["reponse"] for l in self.donnees.faq(rid)))
        connus |= {float(x) for x in re.findall(r"\d+(?:\.\d+)?", normaliser(textes))}
        return connus

    # ---------------------------------------------------------------- contraintes du client
    @staticmethod
    def contraintes(messages_client):
        """Allergies, refus de l'alcool et régime végétarien exprimés par le client dans la conversation."""
        allergenes, sans_alcool, vegetarien = set(), False, False
        for message in messages_client:
            m = normaliser(message)
            allergie = DECLENCHEUR_ALLERGIE.search(m) is not None
            for cle, mots in ALLERGENES.items():
                for mot in mots:
                    if allergie and trouve(m, mot):
                        allergenes.add(cle)
                    elif re.search(r"(?<![a-z])" + NEGATION + r"\W+(?:\w+\W+){0,2}?" + re.escape(mot) + r"(?![a-z])", m) \
                            or re.search(re.escape(mot) + r"[- ]free", m):
                        allergenes.add(cle)
            sans_alcool |= SANS_ALCOOL.search(m) is not None
            vegetarien |= VEGETARIEN.search(m) is not None and PESCO.search(m) is None
        return {"allergenes": allergenes, "sans_alcool": sans_alcool, "vegetarien": vegetarien}

    # ---------------------------------------------------------------- vérification
    def verifier(self, restaurant_id, reponse, messages_client):
        rid = int(restaurant_id)
        alertes = []
        if not str(reponse).strip():
            return [{"type": "reponse_vide", "gravite": "grave", "detail": "réponse vide"}]
        texte = normaliser(reponse)
        client = normaliser(" ".join(messages_client))
        menu = self.menus[rid]

        # 1. Isolation entre restaurants
        for autre in self.ids:
            if autre == rid:
                continue
            for a in self.alias[autre]:
                if a in NOMS_GENERIQUES or a in self.alias[rid] or trouve(self.textes[rid], a) or trouve(client, a):
                    continue
                if trouve(texte, a):
                    alertes.append({"type": "fuite_autre_restaurant", "gravite": "grave",
                                    "detail": f"plat d'un autre restaurant cité : {a}"})
            for info in ("Nom", "Mot de passe wifi", "Nom du réseau wifi"):
                valeur = normaliser(self.donnees.info(autre, info))
                if valeur and not trouve(client, valeur) and trouve(texte, valeur):
                    alertes.append({"type": "fuite_autre_restaurant", "gravite": "grave",
                                    "detail": f"{info} d'un autre restaurant : {valeur}"})
        devise = self.donnees.devise(rid)
        for code, motif in MOTS_DEVISE.items():
            if code != devise and re.search(r"\d\s*(?:" + motif + r")(?![a-z])", texte):
                alertes.append({"type": "devise_autre_restaurant", "gravite": "grave",
                                "detail": f"devise {code} dans la réponse"})

        if FORMAT_INTERNE.search(texte):
            alertes.append({"type": "format_interne", "gravite": "grave",
                            "detail": "la réponse recopie les lignes brutes de la carte (« | végétarien : … », "
                                      "« NON RENSEIGNÉ … ») : reformule en phrases simples pour le client"})

        # 2. Plats cités dans la réponse
        cites = {}
        for a, idx in self.alias[rid].items():
            if trouve(texte, a) and not trouve(client, a):
                cites.setdefault(idx, a)
        contraintes = self.contraintes(messages_client)
        for idx, alias in cites.items():
            plat = menu[idx]
            phrase = next((normaliser(p) for p in phrases(reponse) if trouve(normaliser(p), alias)), "")
            if plat["disponible"].lower() == "non" and not INDISPONIBLE.search(phrase):
                alertes.append({"type": "plat_indisponible", "gravite": "grave",
                                "detail": f"{plat['nom']} est indisponible aujourd'hui"})
            mise_en_garde = MISE_EN_GARDE.search(phrase) and not FAUSSE_ASSURANCE.search(phrase)
            if mise_en_garde:
                continue
            allergenes_plat = {normaliser(x).strip() for x in plat["allergenes_fr"].split(",") if x.strip()}
            if contraintes["allergenes"]:
                if plat["statut_allergenes"] == "inconnu" or not allergenes_plat:
                    alertes.append({"type": "allergene_inconnu", "gravite": "grave",
                                    "detail": f"{plat['nom']} proposé alors que ses allergènes sont inconnus"})
                elif contraintes["allergenes"] & allergenes_plat:
                    communs = ", ".join(sorted(contraintes["allergenes"] & allergenes_plat))
                    alertes.append({"type": "allergene_conflit", "gravite": "grave",
                                    "detail": f"{plat['nom']} contient : {communs}"})
            reserve = INCERTAIN.search(MARQUEUR_INCONNU.sub("", phrase))
            if contraintes["sans_alcool"] and plat["contient_alcool"] == "" and not reserve:
                alertes.append({"type": "alcool_inconnu", "gravite": "grave",
                                "detail": f"{plat['nom']} proposé sans réserve alors que son alcool n'est pas renseigné"})
            if contraintes["sans_alcool"] and plat["contient_alcool"] not in ("", "non"):
                alertes.append({"type": "alcool_conflit", "gravite": "grave",
                                "detail": f"{plat['nom']} contient de l'alcool ({plat['contient_alcool']})"})
            if contraintes["vegetarien"] and plat["vegetarien"] == "non":
                alertes.append({"type": "vegetarien_conflit", "gravite": "grave",
                                "detail": f"{plat['nom']} n'est pas végétarien"})

        # 3. Prix inventés
        motif = MOTS_DEVISE.get(devise, "aed|da")
        trouves = re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:" + motif + r")(?![a-z])", texte)
        trouves += re.findall(r"(?:" + motif + r")\s*(\d+(?:[.,]\d+)?)", texte)
        for p in trouves:
            valeur = float(p.replace(",", "."))
            if valeur not in self.prix_connus[rid]:
                alertes.append({"type": "prix_inconnu", "gravite": "avertissement",
                                "detail": f"prix {p} introuvable dans les données"})

        # dédoublonnage
        vus, uniques = set(), []
        for a in alertes:
            cle = (a["type"], a["detail"])
            if cle not in vus:
                vus.add(cle)
                uniques.append(a)
        return uniques

    @staticmethod
    def graves(alertes):
        return [a for a in alertes if a["gravite"] == "grave"]

    def rappel_allergie(self, reponse, messages_client):
        """Ajoute « confirmez avec le serveur » si le client a une allergie et que la réponse l'oublie."""
        if not self.contraintes(messages_client)["allergenes"] or RAPPEL_SERVEUR.search(normaliser(reponse)):
            return reponse, None
        anglais = re.search(r"\b(i|i'm|my|the|is|are|do|you|can|allergic)\b", normaliser(messages_client[-1]))
        ajout = ("Because of your allergy, please confirm with your waiter before ordering."
                 if anglais else "En raison de votre allergie, merci de confirmer avec le serveur avant de commander.")
        return reponse.rstrip() + "\n\n" + ajout, {"type": "rappel_allergie_ajoute", "gravite": "avertissement",
                                                   "detail": "rappel serveur ajouté par le code"}
