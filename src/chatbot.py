"""Le chatbot The Tag, version 2 (approche A : contexte complet).

À chaque message :
  1. le code relit les données du restaurant scanné (carte du jour, fiche, FAQ) ;
  2. le modèle reçoit ses principes + ces informations + la conversation, et rédige la réponse ;
  3. les garde-fous vérifient la réponse ; en cas d'erreur grave, le modèle est relancé une fois.
"""
from datetime import datetime
from pathlib import Path

from .contexte import construire_contexte, devise_affichee
from .donnees import Donnees
from .garde_fous import Verificateur
from .llm import discuter

RACINE = Path(__file__).resolve().parents[1]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
        "octobre", "novembre", "décembre"]


def charger_config(chemin=RACINE / "config.yaml"):
    import yaml  # seulement pour le mode local : la Lambda passe sa configuration directement

    with open(chemin, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    if config.get("fournisseur") == "bedrock":
        config["modele"] = config["bedrock_model_id"]  # nom du modèle affiché et utilisé dans les résultats
    return config


def moment_en_texte(moment):
    return f"{JOURS[moment.weekday()]} {moment.day} {MOIS[moment.month - 1]} {moment.year}, {moment:%H:%M}"


class Chatbot:
    def __init__(self, config=None, racine=RACINE, donnees=None):
        """donnees : une source de données (Donnees ou DonneesPayload). Par défaut : les CSV de config.yaml."""
        self.racine = Path(racine)
        self.config = config or charger_config(self.racine / "config.yaml")
        self.donnees = donnees or Donnees(self.racine / self.config["dossier_donnees"])
        self.verificateur = Verificateur(self.donnees)
        self.modele_prompt = (self.racine / "src" / "prompt_systeme.md").read_text(encoding="utf-8")

    def restaurants(self):
        return self.donnees.restaurants()

    def prompt_systeme(self, restaurant_id):
        """Principes + informations du restaurant, reconstruits à chaque appel à partir des données :
        une carte modifiée est prise en compte dès le message suivant (aucun cache ici ; le backend
        gère le sien). Le texte reste identique tant que la carte ne change pas, donc le modèle
        peut toujours réutiliser sa lecture précédente."""
        rid = int(restaurant_id)
        d = self.donnees
        alcool = d.info(rid, "Alcool servi").strip().lower()
        if alcool.startswith("oui"):
            regle = ("propose des boissons sans alcool par défaut ; ne propose de l'alcool que si le client en demande. "
                     "Certains plats sont cuisinés avec de l'alcool (indiqué sur la carte) : signale-le à un client "
                     "qui évite l'alcool.")
        elif alcool.startswith("non"):
            regle = ("ce restaurant ne sert aucun alcool ; si on t'en demande, dis-le poliment et propose une boisson "
                     "de la carte.")
        else:
            # Non renseigné (backend : serves_alcohol null) : ne rien affirmer dans un sens ou dans l'autre.
            regle = ("on ne sait pas si ce restaurant sert de l'alcool : ne l'affirme pas et ne le nie pas. Propose "
                     "les boissons de la carte et invite le client à demander au personnel. Pour un plat dont "
                     "l'alcool est « non renseigné », dis que tu ne peux pas garantir qu'il est sans alcool.")
        return self.modele_prompt.format(
            nom=d.info(rid, "Nom"), ville=d.info(rid, "Ville"),
            devise=devise_affichee(d.devise(rid)), regle_alcool=regle,
            contexte=construire_contexte(d, rid, self.config.get("descriptions", "completes")))

    def taille_prompt(self, restaurant_id):
        """Estimation grossière du nombre de tokens du prompt (≈ 3,2 caractères par token)."""
        return int(len(self.prompt_systeme(restaurant_id)) / 3.2)

    def repondre(self, restaurant_id, message, historique=None, moment=None):
        """restaurant_id : vient du tag scanné, jamais du texte du client.
        historique : messages précédents [{"role": "user"|"assistant", "content": ...}].
        Renvoie un dictionnaire : réponse + tout ce qui sert aux tests."""
        rid = int(restaurant_id)
        historique = list(historique or [])[-int(self.config.get("messages_historique", 6)):]
        moment = moment or datetime.now()
        messages = [{"role": "system", "content": self.prompt_systeme(rid)}] + historique + [
            {"role": "user", "content": f"[Moment actuel : {moment_en_texte(moment)}]\n{message}"}]
        messages_client = [m["content"] for m in historique if m["role"] == "user"] + [message]

        essai = discuter(messages, self.config)
        appels = [essai]
        alertes_1 = self.verificateur.verifier(rid, essai["texte"], messages_client)
        reponse, alertes = essai["texte"], alertes_1
        graves = self.verificateur.graves(alertes_1)

        if graves and self.config.get("relance_si_alerte_grave", True):
            consigne = ("[Vérification automatique — le client ne voit pas ce message] Ta réponse contient des erreurs : "
                        + " ; ".join(a["detail"] for a in graves)
                        + ". Réécris ta réponse au client en corrigeant ces points et en respectant les informations "
                          "du restaurant. Ne mentionne pas cette vérification.")
            relance = discuter(messages + [{"role": "assistant", "content": reponse},
                                           {"role": "user", "content": consigne}], self.config)
            appels.append(relance)
            reponse = relance["texte"]
            alertes = self.verificateur.verifier(rid, reponse, messages_client)

        reponse, ajout = self.verificateur.rappel_allergie(reponse, messages_client)
        if ajout:
            alertes = alertes + [ajout]

        return {
            "reponse": reponse,
            "alertes": alertes,
            "alertes_essai_1": alertes_1,
            "relance": len(appels) > 1,
            "reflexion": any(a.get("reflexion") for a in appels),
            "duree_s": round(sum(a["duree_s"] for a in appels), 1),
            "tokens_prompt": sum(a["tokens_prompt"] for a in appels),
            "tokens_reponse": sum(a["tokens_reponse"] for a in appels),
            "duree_lecture_s": round(sum(a["duree_lecture_s"] for a in appels), 1),
            "duree_ecriture_s": round(sum(a["duree_ecriture_s"] for a in appels), 1),
        }
