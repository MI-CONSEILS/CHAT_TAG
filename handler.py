"""Point d'entrée de la Lambda AWS « thetag-chatbot ».

Le backend The Tag (Laravel) appelle la Lambda avec Lambda::invoke. L'événement contient tout ce
qu'il faut : les données du restaurant scanné, l'historique et le message du client. La Lambda ne
stocke rien et ne lit aucune base : elle construit le prompt, appelle Bedrock, applique les
garde-fous et renvoie la réponse. Contrat complet : LISEZMOI.md, « Contrat de la Lambda ».

Variables d'environnement :
  BEDROCK_MODEL_ID   ex. amazon.nova-micro-v1:0 ou eu.amazon.nova-micro-v1:0 (obligatoire)
  BEDROCK_REGION     ex. eu-west-3 (par défaut : la région de la Lambda)
  LOG_LEVEL          INFO (par défaut) ou DEBUG
"""
import json
import os
import time
from datetime import datetime

from src.chatbot import Chatbot
from src.donnees import DonneesPayload
from src.llm import ErreurModele

MESSAGE_MAX = 1000          # caractères ; le backend valide aussi
HISTORIQUE_MAX = 20         # messages acceptés dans l'événement (le chatbot n'en garde que 6)
ROLES = {"user", "assistant"}


class RequeteInvalide(Exception):
    pass


def configuration():
    """Mêmes réglages que config.yaml pour le comportement, avec Bedrock comme fournisseur."""
    modele = os.environ.get("BEDROCK_MODEL_ID", "").strip()
    if not modele:
        raise RuntimeError("BEDROCK_MODEL_ID n'est pas défini")
    return {
        "fournisseur": "bedrock",
        "bedrock_model_id": modele,
        "bedrock_region": os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION", "eu-west-3"),
        "modele": modele,
        "temperature": 0.2,
        "max_tokens": 800,
        "descriptions": "completes",
        "messages_historique": 6,
        "relance_si_alerte_grave": True,
    }


def _lire_evenement(evenement):
    if isinstance(evenement, (str, bytes)):
        try:
            evenement = json.loads(evenement)
        except ValueError as e:
            raise RequeteInvalide("l'événement n'est pas un JSON valide") from e
    if not isinstance(evenement, dict):
        raise RequeteInvalide("l'événement doit être un objet JSON")

    message = evenement.get("message")
    if not isinstance(message, str) or not message.strip():
        raise RequeteInvalide("message manquant")
    if len(message) > MESSAGE_MAX:
        raise RequeteInvalide(f"message trop long (maximum {MESSAGE_MAX} caractères)")

    historique = evenement.get("history") or []
    if not isinstance(historique, list) or len(historique) > HISTORIQUE_MAX:
        raise RequeteInvalide(f"history doit être une liste d'au plus {HISTORIQUE_MAX} messages")
    for m in historique:
        if not isinstance(m, dict) or m.get("role") not in ROLES or not isinstance(m.get("content"), str):
            raise RequeteInvalide("chaque message de history doit avoir role (user|assistant) et content")

    moment = evenement.get("moment")
    if moment:
        try:
            moment = datetime.fromisoformat(str(moment))
        except ValueError as e:
            raise RequeteInvalide("moment doit être une date ISO 8601") from e
    else:
        moment = None

    try:
        donnees = DonneesPayload(evenement.get("restaurant"))
    except ValueError as e:
        raise RequeteInvalide(str(e)) from e
    return donnees, message.strip(), [{"role": m["role"], "content": m["content"]} for m in historique], moment


def _journal(niveau, **champs):
    """Une ligne JSON par appel dans CloudWatch. Jamais le texte des messages (données des clients)."""
    if niveau == "DEBUG" and os.environ.get("LOG_LEVEL", "INFO").upper() != "DEBUG":
        return
    print(json.dumps({"niveau": niveau, **champs}, ensure_ascii=False))


def lambda_handler(evenement, contexte=None):
    debut = time.perf_counter()
    version = evenement.get("context_version") if isinstance(evenement, dict) else None
    try:
        donnees, message, historique, moment = _lire_evenement(evenement)
        rid = next(iter(donnees.restaurants()))
        config = configuration()
        resultat = Chatbot(config=config, donnees=donnees).repondre(rid, message, historique, moment)
    except RequeteInvalide as e:
        _journal("WARNING", evenement="requete_invalide", detail=str(e), context_version=version)
        return {"ok": False, "error": "invalid_request", "message": str(e)}
    except ErreurModele as e:
        _journal("ERROR", evenement="erreur_modele", detail=str(e), context_version=version)
        return {"ok": False, "error": "model_error", "message": str(e)}
    except Exception as e:  # la Lambda répond toujours un JSON lisible par le backend
        _journal("ERROR", evenement="erreur_interne", detail=f"{type(e).__name__}: {e}", context_version=version)
        return {"ok": False, "error": "internal_error", "message": "erreur interne"}

    duree_ms = int((time.perf_counter() - debut) * 1000)
    _journal("INFO", evenement="reponse", restaurant_id=rid, context_version=version, modele=config["modele"],
             tokens_in=resultat["tokens_prompt"], tokens_out=resultat["tokens_reponse"], duree_ms=duree_ms,
             relance=resultat["relance"], alertes=[a["type"] for a in resultat["alertes"]])
    return {
        "ok": True,
        "reply": resultat["reponse"],
        "alerts": resultat["alertes"],
        "retried": resultat["relance"],
        "model": config["modele"],
        "tokens_in": resultat["tokens_prompt"],
        "tokens_out": resultat["tokens_reponse"],
        "duration_ms": duree_ms,
        "context_version": version,
    }
