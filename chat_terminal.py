"""Discuter avec le chatbot dans le terminal.

    python chat_terminal.py                  (restaurant 101 = Loop)
    python chat_terminal.py --restaurant 102 (Dar Yasmine)
    python chat_terminal.py --details        (affiche les garde-fous et les temps)

Commandes pendant la discussion : /nouveau  /restaurant 102  /details  /quitter
"""
import argparse
import sys

from src.chatbot import Chatbot
from src.llm import ErreurModele, verifier_ollama


def afficher_details(r):
    print(f"   [temps {r['duree_s']} s | lecture {r['duree_lecture_s']} s | écriture {r['duree_ecriture_s']} s | "
          f"tokens lus {r['tokens_prompt']} | écrits {r['tokens_reponse']} | relance : {'oui' if r['relance'] else 'non'}]")
    for a in r["alertes_essai_1"] if r["relance"] else []:
        print(f"   [1er essai corrigé] {a['type']} : {a['detail']}")
    for a in r["alertes"]:
        print(f"   [{a['gravite']}] {a['type']} : {a['detail']}")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--restaurant", type=int, default=101)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()

    bot = Chatbot()
    erreur = verifier_ollama(bot.config)
    if erreur:
        sys.exit("⚠️  " + erreur)
    restaurants = bot.restaurants()
    rid, details, historique = args.restaurant, args.details, []
    if rid not in restaurants:
        sys.exit(f"Restaurant inconnu. Choix : {restaurants}")

    print(f"\nChatbot The Tag — {restaurants[rid]} (id {rid}) — modèle {bot.config['modele']}")
    print(f"Prompt ≈ {bot.taille_prompt(rid)} tokens sur {bot.config['num_ctx']} disponibles.")
    print("Commandes : /nouveau  /restaurant <id>  /details  /quitter")
    print("Le premier message est plus lent : le modèle se charge et lit la carte.\n")

    while True:
        try:
            message = input("Vous : ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not message:
            continue
        if message == "/quitter":
            break
        if message == "/nouveau":
            historique = []
            print("(nouvelle conversation)\n")
            continue
        if message == "/details":
            details = not details
            print(f"(détails {'affichés' if details else 'masqués'})\n")
            continue
        if message.startswith("/restaurant"):
            try:
                nouveau = int(message.split()[1])
                assert nouveau in restaurants
            except (IndexError, ValueError, AssertionError):
                print(f"Usage : /restaurant <id>, parmi {restaurants}\n")
                continue
            rid, historique = nouveau, []
            print(f"(restaurant : {restaurants[rid]} — nouvelle conversation)\n")
            continue
        try:
            r = bot.repondre(rid, message, historique)
        except ErreurModele as e:
            print(f"⚠️  {e}\n")
            continue
        print(f"\n{restaurants[rid]} : {r['reponse']}\n")
        if r["reflexion"]:
            print("   ⚠️ Ce modèle « réfléchit » avant de répondre (très lent). Utilise qwen3:4b-instruct-2507-q4_K_M.\n")
        if details:
            afficher_details(r)
            print()
        historique += [{"role": "user", "content": message}, {"role": "assistant", "content": r["reponse"]}]


if __name__ == "__main__":
    main()
