"""Diagnostic de vitesse : 3 questions courtes, avec le détail lecture / écriture.

    python tests/vitesse.py

À lancer avant une longue évaluation, et après chaque changement de réglage (modèle, num_ctx, descriptions).
"""
import sys
from datetime import datetime

import requests

import commun  # noqa: F401  (ajoute la racine du projet au chemin)
from src.chatbot import Chatbot
from src.llm import verifier_ollama

QUESTIONS = ["Combien coûte la Caesar salad ?", "Vous avez une terrasse ?", "Un dessert au chocolat ?"]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    bot = Chatbot()
    erreur = verifier_ollama(bot.config)
    if erreur:
        sys.exit("⚠️  " + erreur)
    print(f"Modèle {bot.config['modele']} | num_ctx {bot.config['num_ctx']} | descriptions {bot.config['descriptions']}"
          f" | prompt Loop ≈ {bot.taille_prompt(101)} tokens\n")
    print(f"{'question':35} {'total':>7} {'lecture':>8} {'lus':>6} {'écriture':>9} {'écrits':>7} {'tok/s':>6}  réflexion")
    mesures = []
    for q in QUESTIONS:
        r = bot.repondre(101, q, [], datetime(2026, 11, 20, 13, 0))
        vitesse = r["tokens_reponse"] / r["duree_ecriture_s"] if r["duree_ecriture_s"] else 0
        mesures.append(r)
        print(f"{q[:35]:35} {r['duree_s']:>6}s {r['duree_lecture_s']:>7}s {r['tokens_prompt']:>6} "
              f"{r['duree_ecriture_s']:>8}s {r['tokens_reponse']:>7} {vitesse:>6.1f}  {'OUI ⚠️' if r['reflexion'] else 'non'}")
        print(f"   → {r['reponse'][:150]}")

    try:
        ps = requests.get(bot.config["ollama_url"].rstrip("/") + "/api/ps", timeout=10).json().get("models", [])
        for m in ps:
            taille, vram = m.get("size", 0), m.get("size_vram", 0)
            print(f"\nOllama : {m.get('name')} occupe {taille / 1e9:.1f} Go "
                  f"({'100 % processeur' if not vram else f'{100 * vram / taille:.0f} % carte graphique'})")
    except requests.RequestException:
        pass

    print("\nLecture :")
    if any(r["reflexion"] for r in mesures):
        print("- ⚠️ Le modèle réfléchit avant de répondre. Passe à qwen3:4b-instruct-2507-q4_K_M (voir LISEZMOI).")
    if len(mesures) > 1 and mesures[1]["duree_lecture_s"] > 0.5 * mesures[0]["duree_lecture_s"] > 5:
        print("- La carte est relue en entier à chaque question (pas de mémoire entre deux questions).")
        print("  Pistes : fermer les autres logiciels (Chrome…), puis essayer descriptions: courtes dans config.yaml.")
    else:
        print("- Après la 1re question, Ollama ne relit plus la carte : bien.")
    ecriture = [r["tokens_reponse"] / r["duree_ecriture_s"] for r in mesures if r["duree_ecriture_s"]]
    if ecriture and min(ecriture) < 2:
        print("- Écriture très lente (< 2 mots/s) : la mémoire vive est probablement saturée.")
        print("  Ferme les autres logiciels ; si ça ne suffit pas, essaie descriptions: courtes dans config.yaml.")
    print("- Pour l'évaluation : temps total ≈ (temps moyen ci-dessus) × nombre de questions.")


if __name__ == "__main__":
    main()
