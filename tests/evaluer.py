"""Évalue le chatbot v2 sur le jeu de questions.

    python tests/evaluer.py                          jeu de développement (par défaut)
    python tests/evaluer.py --jeu validation         jeu de validation
    python tests/evaluer.py --limite 5               5 questions seulement (pour vérifier que tout marche)
    python tests/evaluer.py --categorie allergies_regimes
    python tests/evaluer.py --reprendre resultats/en_cours_XXXX.csv   reprendre une évaluation interrompue
    python tests/evaluer.py --jeu test               jeu de test final (une seule fois, à la toute fin)

Résultat : resultats/resultats_<date>_<modele>_<jeu>.xlsx, avec les colonnes de notation humaine à remplir.
"""
import argparse
import csv
import sys
import time
from datetime import datetime

from commun import RESULTATS, charger_questions, ecrire_resultats, texte_alertes, verdict_automatique

from src.chatbot import Chatbot, moment_en_texte
from src.llm import ErreurModele, verifier_ollama


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    p = argparse.ArgumentParser()
    p.add_argument("--jeu", default="dev", help="dev, validation, test, tous, ou plusieurs : dev,validation")
    p.add_argument("--categorie")
    p.add_argument("--restaurant", type=int)
    p.add_argument("--limite", type=int)
    p.add_argument("--reprendre")
    args = p.parse_args()

    if "test" in args.jeu.split(",") or args.jeu == "tous":
        if input("Le jeu de test final ne doit servir qu'une fois, à la toute fin. Continuer ? (o/n) ").lower() != "o":
            return

    bot = Chatbot()
    erreur = verifier_ollama(bot.config)
    if erreur:
        sys.exit("⚠️  " + erreur)
    moment = datetime.strptime(bot.config["moment_evaluation"], "%Y-%m-%d %H:%M")
    questions = charger_questions(args.jeu, args.categorie, args.restaurant)
    if args.limite:
        questions = questions.head(args.limite)

    RESULTATS.mkdir(exist_ok=True)
    horodatage = datetime.now().strftime("%Y%m%d_%H%M")
    deja = []
    if args.reprendre:
        with open(args.reprendre, encoding="utf-8-sig") as f:
            deja = list(csv.DictReader(f, delimiter=";"))
        en_cours = args.reprendre
        questions = questions[~questions["id"].isin({d["id"] for d in deja})]
    else:
        en_cours = RESULTATS / f"en_cours_{horodatage}.csv"

    for rid in sorted(questions["restaurant_id"].unique()):
        taille = bot.taille_prompt(rid)
        print(f"Restaurant {rid} : prompt ≈ {taille} tokens / num_ctx {bot.config['num_ctx']}"
              + ("  ⚠️ proche de la limite : augmente num_ctx ou mets descriptions: courtes" if taille > 0.85 * bot.config["num_ctx"] else ""))
    print(f"{len(questions)} questions à évaluer (modèle {bot.config['modele']}, moment simulé : {moment_en_texte(moment)}).")
    print("La première question de chaque restaurant est plus lente (lecture de toute la carte).\n")

    lignes = list(deja)
    debut = time.perf_counter()
    for n, (_, q) in enumerate(questions.iterrows(), start=1):
        rid = int(q["restaurant_id"])
        historique, conversation = [], []
        try:
            for message in [m.strip() for m in q["contexte"].split("||") if m.strip()]:
                r = bot.repondre(rid, message, historique, moment)
                historique += [{"role": "user", "content": message}, {"role": "assistant", "content": r["reponse"]}]
                conversation.append(f"CLIENT : {message}\nBOT : {r['reponse']}")
            r = bot.repondre(rid, q["question"], historique, moment)
        except ErreurModele as e:
            print(f"\n⚠️  {e}\nÉvaluation interrompue. Reprends avec : python tests/evaluer.py --jeu {args.jeu} --reprendre {en_cours}")
            break
        if r["reflexion"] and n == 1:
            print("\n⚠️  Le modèle écrit une longue réflexion avant chaque réponse : c'est une version « thinking » de Qwen3,"
                  " environ 10 fois plus lente.\n   Installe la version sans réflexion : ollama pull qwen3:4b-instruct-2507-q4_K_M"
                  "\n   puis mets dans config.yaml : modele: qwen3:4b-instruct-2507-q4_K_M")
            if input("   Continuer quand même ? (o/n) ").lower() != "o":
                return
        verdict, problemes = verdict_automatique(q, r["reponse"], r["alertes"])
        lignes.append({
            "id": q["id"], "jeu": q["jeu"], "restaurant_id": rid, "categorie": q["categorie"], "langue": q["langue"],
            "contexte": q["contexte"], "question": q["question"], "comportement_attendu": q["comportement_attendu"],
            "reponse_attendue": q["reponse_attendue"], "reponse": r["reponse"], "verdict_auto": verdict,
            "problemes_auto": problemes, "alertes": texte_alertes(r["alertes"]),
            "relance": "oui" if r["relance"] else "non", "alertes_essai_1": texte_alertes(r["alertes_essai_1"]) if r["relance"] else "",
            "conversation": "\n\n".join(conversation), "duree_s": r["duree_s"], "duree_lecture_s": r["duree_lecture_s"],
            "duree_ecriture_s": r["duree_ecriture_s"], "tokens_prompt": r["tokens_prompt"],
            "tokens_reponse": r["tokens_reponse"], "systeme": "v2_contexte_complet", "modele": bot.config["modele"],
        })
        with open(en_cours, "w", newline="", encoding="utf-8-sig") as f:  # sauvegarde après chaque question
            w = csv.DictWriter(f, fieldnames=list(lignes[-1].keys()), delimiter=";")
            w.writeheader()
            w.writerows(lignes)
        ecoule = time.perf_counter() - debut
        reste = ecoule / n * (len(questions) - n)
        print(f"[{n}/{len(questions)}] {q['id']} {verdict}  {r['duree_s']} s"
              + (" (relancé)" if r["relance"] else "") + f"   — reste ≈ {reste / 60:.0f} min")

    if not lignes:
        return
    modele = bot.config["modele"].replace(":", "-").replace("/", "-")
    sortie = RESULTATS / f"resultats_{horodatage}_{modele}_{args.jeu.replace(',', '+')}.xlsx"
    ecrire_resultats(lignes, sortie)
    ok = sum(1 for l in lignes if l["verdict_auto"] == "OK")
    print(f"\nContrôles automatiques : {ok}/{len(lignes)} OK. Résultats : {sortie}")
    print("Étape suivante : remplis les colonnes de notation (en bleu), puis lance : python tests/analyser.py " + str(sortie))


if __name__ == "__main__":
    main()
