"""Fait passer les MÊMES questions à l'ancien système (étape 2), pour comparer.

    python tests/evaluer_ancien.py --projet "C:\\chemin\\vers\\recommandation_the_tag" --restaurant <valeur> --jeu dev

--restaurant : la valeur que tu donnais à recommander(restaurant, message) dans l'ancien projet
               (regarde son config.yaml ou son interface.py).

Seules les questions sur Loop (101) sans conversation préalable sont posées : l'ancien système ne gère
ni Dar Yasmine ni l'historique de la même façon. Les questions sur les plats rendus indisponibles
pour le test (LOBSTER RAVIOLI, MANGO BREEZE) sont exclues : l'ancien système ne connaît pas
ce menu du jour, la comparaison serait injuste.
"""
import argparse
import inspect
import os
import sys
from datetime import datetime
from pathlib import Path

from commun import RACINE, RESULTATS, charger_questions, ecrire_resultats, texte_alertes, verdict_automatique

from src.donnees import Donnees
from src.garde_fous import Verificateur

INDISPONIBLES_TEST = ["lobster ravioli", "mango breeze"]
CLES_TEXTE = ["reponse", "texte", "texte_reponse", "message", "answer", "response"]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    p = argparse.ArgumentParser()
    p.add_argument("--projet", required=True, help="dossier de l'ancien projet (celui qui contient src/recommandeur.py)")
    p.add_argument("--restaurant", required=True, help="valeur du paramètre restaurant de l'ancien recommander()")
    p.add_argument("--jeu", default="dev")
    p.add_argument("--limite", type=int)
    args = p.parse_args()

    projet = Path(args.projet).resolve()
    if not (projet / "src" / "recommandeur.py").exists():
        sys.exit(f"Introuvable : {projet / 'src' / 'recommandeur.py'}")
    verificateur = Verificateur(Donnees(RACINE / "donnees"))
    questions = charger_questions(args.jeu)
    questions = questions[(questions["restaurant_id"] == 101) & (questions["contexte"] == "")]
    exclues = questions["question"].str.lower().str.contains("|".join(INDISPONIBLES_TEST))
    questions = questions[~exclues]
    if args.limite:
        questions = questions.head(args.limite)

    sys.path.insert(0, str(projet / "src"))
    os.chdir(projet)  # l'ancien code lit son config.yaml et ses données en chemins relatifs
    from recommandeur import recommander  # noqa: E402

    parametres = inspect.signature(recommander).parameters
    print(f"Ancien système : recommander{inspect.signature(recommander)}")
    print(f"{len(questions)} questions (Loop, sans historique ; {int(exclues.sum())} exclues : plats indisponibles du test)\n")

    lignes = []
    for n, (_, q) in enumerate(questions.iterrows(), start=1):
        debut = datetime.now()
        try:
            kwargs = {"heure": "13:00"} if "heure" in parametres else {}
            r = recommander(args.restaurant, q["question"], **kwargs)
            texte = next((r[k] for k in CLES_TEXTE if isinstance(r, dict) and r.get(k)), None) or str(r)
        except Exception as e:  # l'ancien système peut planter sur une question : on le note
            texte = f"ERREUR : {type(e).__name__} : {e}"
        duree = round((datetime.now() - debut).total_seconds(), 1)
        alertes = [a for a in verificateur.verifier(101, texte, [q["question"]]) if a["type"] != "plat_indisponible"]
        q = q.copy()
        q["ne_doit_pas_contenir"] = "|".join(t for t in q["ne_doit_pas_contenir"].split("|")
                                             if t.strip().lower() not in INDISPONIBLES_TEST)
        verdict, problemes = verdict_automatique(q, texte, alertes)
        lignes.append({
            "id": q["id"], "jeu": q["jeu"], "restaurant_id": 101, "categorie": q["categorie"], "langue": q["langue"],
            "contexte": "", "question": q["question"], "comportement_attendu": q["comportement_attendu"],
            "reponse_attendue": q["reponse_attendue"], "reponse": texte, "verdict_auto": verdict,
            "problemes_auto": problemes, "alertes": texte_alertes(alertes), "relance": "", "alertes_essai_1": "",
            "conversation": "", "duree_s": duree, "duree_lecture_s": "", "duree_ecriture_s": "", "tokens_prompt": "", "tokens_reponse": "",
            "systeme": "ancien_etape2", "modele": "",
        })
        print(f"[{n}/{len(questions)}] {q['id']} {verdict}  {duree} s")

    RESULTATS.mkdir(exist_ok=True)
    sortie = RESULTATS / f"resultats_{datetime.now():%Y%m%d_%H%M}_ancien_{args.jeu.replace(',', '+')}.xlsx"
    ecrire_resultats(lignes, sortie)
    print(f"\nRésultats : {sortie}")


if __name__ == "__main__":
    main()
