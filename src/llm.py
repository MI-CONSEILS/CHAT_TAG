"""Dialogue avec le modèle via l'API locale d'Ollama (http://localhost:11434)."""
import re
import time

import requests


class ErreurModele(Exception):
    pass


def verifier_ollama(config):
    """Vérifie qu'Ollama tourne et que le modèle est installé. Renvoie un message d'erreur ou None."""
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
