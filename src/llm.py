"""Dialogue avec le modèle.

Deux fournisseurs, choisis par « fournisseur » dans la configuration :
  - ollama : modèle local (http://localhost:11434), pour les tests et l'évaluation sur PC ;
  - bedrock : Amazon Bedrock (API Converse), utilisé par la Lambda en production.
Les deux renvoient exactement le même dictionnaire.
"""
import re
import time


class ErreurModele(Exception):
    pass


def verifier_ollama(config):
    """Vérifie qu'Ollama tourne et que le modèle est installé. Renvoie un message d'erreur ou None."""
    if config.get("fournisseur", "ollama") != "ollama":
        return None
    import requests

    url = config["ollama_url"].rstrip("/")
    try:
        r = requests.get(f"{url}/api/tags", timeout=10)
        r.raise_for_status()
    except requests.RequestException:
        return f"Ollama ne répond pas sur {url}. Lance l'application Ollama (ou « ollama serve ») puis réessaie."
    installes = {m.get("name", "") for m in r.json().get("models", [])}
    modele = config["modele"]
    if modele not in installes and f"{modele}:latest" not in installes:
        return f"Le modèle {modele} n'est pas installé. Tape : ollama pull {modele}"
    return None


def discuter(messages, config):
    """Envoie la conversation au modèle. Renvoie le texte et les mesures de temps."""
    if config.get("fournisseur", "ollama") == "bedrock":
        return _discuter_bedrock(messages, config)
    return _discuter_ollama(messages, config)


def _discuter_ollama(messages, config):
    import requests

    url = config["ollama_url"].rstrip("/") + "/api/chat"
    corps = {
        "model": config["modele"],
        "messages": messages,
        "stream": False,
        "think": False,  # qwen3 : pas de « réflexion » écrite avant la réponse (beaucoup plus rapide)
        "keep_alive": config.get("garder_modele_charge", "30m"),
        "options": {
            "num_ctx": int(config["num_ctx"]),
            "temperature": float(config["temperature"]),
            "seed": int(config["seed"]),
        },
    }
    debut = time.perf_counter()
    try:
        r = requests.post(url, json=corps, timeout=int(config.get("delai_max_s", 900)))
    except requests.ConnectionError as e:
        raise ErreurModele("Ollama ne répond pas : vérifie qu'il est lancé.") from e
    except requests.Timeout as e:
        raise ErreurModele("Le modèle a mis trop longtemps à répondre (delai_max_s dans config.yaml).") from e
    if r.status_code == 404:
        raise ErreurModele(f"Modèle introuvable. Tape : ollama pull {config['modele']}")
    if r.status_code >= 400:
        raise ErreurModele(f"Erreur Ollama {r.status_code} : {r.text[:300]}")
    data = r.json()
    texte = data.get("message", {}).get("content", "")
    # Un modèle « thinking » (ex. qwen3:4b-thinking-2507) écrit sa réflexion avant « </think> »,
    # même avec think=False. On ne garde que la réponse, et on le signale.
    reflexion = "</think>" in texte or bool(data.get("message", {}).get("thinking"))
    if "</think>" in texte:
        texte = texte.split("</think>")[-1]
    texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()
    return {
        "texte": texte,
        "reflexion": reflexion,
        "duree_s": round(time.perf_counter() - debut, 1),
        "tokens_prompt": data.get("prompt_eval_count", 0),
        "tokens_reponse": data.get("eval_count", 0),
        "duree_lecture_s": round(data.get("prompt_eval_duration", 0) / 1e9, 1),
        "duree_ecriture_s": round(data.get("eval_duration", 0) / 1e9, 1),
    }


# ---------------------------------------------------------------- Amazon Bedrock
_clients_bedrock = {}


def _client_bedrock(region):
    """Un client par région, gardé entre deux appels (la Lambda réutilise son conteneur)."""
    if region not in _clients_bedrock:
        import boto3
        from botocore.config import Config

        _clients_bedrock[region] = boto3.client(
            "bedrock-runtime", region_name=region,
            config=Config(read_timeout=20, connect_timeout=5, retries={"max_attempts": 2, "mode": "standard"}))
    return _clients_bedrock[region]


def _messages_converse(messages):
    """Format Ollama → format Converse : le message « system » à part, des tours user/assistant
    qui alternent et commencent par user (sinon Bedrock refuse la requête)."""
    systeme, tours = [], []
    for m in messages:
        texte = str(m.get("content") or "").strip()
        if not texte:
            continue
        if m["role"] == "system":
            systeme.append({"text": texte})
        elif tours and tours[-1]["role"] == m["role"]:
            tours[-1]["content"][0]["text"] += "\n\n" + texte
        else:
            tours.append({"role": m["role"], "content": [{"text": texte}]})
    while tours and tours[0]["role"] != "user":
        tours.pop(0)
    return systeme, tours


def _discuter_bedrock(messages, config):
    from botocore.exceptions import BotoCoreError, ClientError

    systeme, tours = _messages_converse(messages)
    if not tours:
        raise ErreurModele("Aucun message client à envoyer au modèle.")
    debut = time.perf_counter()
    try:
        r = _client_bedrock(config["bedrock_region"]).converse(
            modelId=config["bedrock_model_id"], system=systeme, messages=tours,
            inferenceConfig={"temperature": float(config["temperature"]),
                             "maxTokens": int(config.get("max_tokens", 800))})
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        raise ErreurModele(f"Erreur Bedrock {code} : {e}") from e
    except BotoCoreError as e:
        raise ErreurModele(f"Bedrock ne répond pas : {e}") from e
    texte = "".join(b.get("text", "") for b in r.get("output", {}).get("message", {}).get("content", []))
    texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()
    usage = r.get("usage", {})
    duree = round(time.perf_counter() - debut, 1)
    return {
        "texte": texte,
        "reflexion": False,
        "duree_s": duree,
        "tokens_prompt": usage.get("inputTokens", 0),
        "tokens_reponse": usage.get("outputTokens", 0),
        # Bedrock ne sépare pas la lecture et l'écriture : tout est compté en écriture.
        "duree_lecture_s": 0.0,
        "duree_ecriture_s": duree,
    }
