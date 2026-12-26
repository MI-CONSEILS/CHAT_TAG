"""Analyse un ou deux fichiers de résultats.

    python tests/analyser.py resultats/A.xlsx                     résumé d'une évaluation
    python tests/analyser.py resultats/ancien.xlsx resultats/v2.xlsx   comparaison sur les questions communes

Le verdict utilisé est ta notation humaine (verdict_humain) quand elle est remplie,
sinon le verdict automatique. Le nombre de verdicts humains est indiqué.
"""
import sys
from pathlib import Path

import pandas as pd

from commun import COLONNES_HUMAINES, mcnemar_exact, resumer, wilson


def charger(chemin):
    df = pd.read_excel(chemin, sheet_name="resultats", dtype=str).fillna("")
    df["verdict"] = df["verdict_humain"].str.upper().where(df["verdict_humain"].str.upper().isin(["OK", "KO"]),
                                                            df["verdict_auto"])
    df["source_verdict"] = df["verdict_humain"].str.upper().isin(["OK", "KO"]).map({True: "humain", False: "auto"})
    return df


def resume_un(df, nom):
    print(f"\n=== {nom} : {len(df)} questions — verdicts humains : {(df['source_verdict'] == 'humain').sum()} ===")
    r = resumer(df, "verdict")
    print(r.to_string(index=False))
    desaccords = df[(df["source_verdict"] == "humain") & (df["verdict_humain"].str.upper() != df["verdict_auto"])]
    if len(desaccords):
        print(f"\nDésaccords humain / automatique : {len(desaccords)} (à regarder : contrôle trop strict ou trop laxiste ?)")
        print(desaccords[["id", "verdict_auto", "verdict_humain", "question"]].to_string(index=False))
    notes = [c for c in COLONNES_HUMAINES[:5] if (pd.to_numeric(df[c], errors="coerce").notna()).any()]
    if notes:
        print("\nNotes moyennes (0 à 2) :")
        print(df[notes].apply(pd.to_numeric, errors="coerce").mean().round(2).to_string())
    types = df["alertes"].str.extractall(r"\[(?:grave|avertissement)\] (\w+)")[0].value_counts().rename_axis(None)
    if len(types):
        print("\nAlertes des garde-fous restantes :")
        print(types.to_string())
    if "relance" in df and (df["relance"] == "oui").any():
        print(f"\nRéponses corrigées par relance : {(df['relance'] == 'oui').sum()}")
    return r


def comparer(a, b, nom_a, nom_b):
    communs = a.merge(b, on="id", suffixes=("_a", "_b"))
    print(f"\n=== Comparaison sur {len(communs)} questions communes : {nom_a} (A) vs {nom_b} (B) ===")
    lignes = []
    for cat, g in list(communs.groupby("categorie_a")) + [("TOTAL", communs)]:
        ok_a, ok_b = (g["verdict_a"] == "OK").sum(), (g["verdict_b"] == "OK").sum()
        b_seul = ((g["verdict_a"] != "OK") & (g["verdict_b"] == "OK")).sum()
        a_seul = ((g["verdict_a"] == "OK") & (g["verdict_b"] != "OK")).sum()
        lignes.append({"categorie": cat, "n": len(g), "A_OK_%": round(100 * ok_a / len(g), 1),
                       "B_OK_%": round(100 * ok_b / len(g), 1), "mieux_avec_B": int(b_seul),
                       "moins_bien_avec_B": int(a_seul), "p_McNemar": round(mcnemar_exact(int(a_seul), int(b_seul)), 4)})
    t = pd.DataFrame(lignes)
    print(t.to_string(index=False))
    total = lignes[-1]
    print(f"\nLecture : B corrige {total['mieux_avec_B']} questions et en dégrade {total['moins_bien_avec_B']}. "
          + ("La différence est statistiquement significative (p < 0,05)." if total["p_McNemar"] < 0.05
             else "La différence n'est pas statistiquement significative (p ≥ 0,05) : il faut plus de questions ou un écart plus net."))
    for k, v in (("A", "a"), ("B", "b")):
        bas, haut = wilson(int((communs[f"verdict_{v}"] == "OK").sum()), len(communs))
        print(f"  {k} : IC 95 % du taux de réussite = [{bas} % ; {haut} %]")
    regressions = communs[(communs["verdict_a"] == "OK") & (communs["verdict_b"] != "OK")]
    if len(regressions):
        print("\nQuestions qui marchaient avec A et plus avec B (à examiner en priorité) :")
        print(regressions[["id", "categorie_a", "question_a"]].to_string(index=False))
    return t


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    fichiers = [Path(f) for f in sys.argv[1:]]
    if not 1 <= len(fichiers) <= 2:
        sys.exit(__doc__)
    tables = [charger(f) for f in fichiers]
    feuilles = {}
    for df, f in zip(tables, fichiers):
        feuilles[f"resume_{f.stem}"[:31]] = resume_un(df, f.name)
    if len(tables) == 2:
        feuilles["comparaison"] = comparer(tables[0], tables[1], fichiers[0].name, fichiers[1].name)
    sortie = fichiers[-1].with_name("analyse_" + "_vs_".join(f.stem.replace("resultats_", "") for f in fichiers)[:80] + ".xlsx")
    with pd.ExcelWriter(sortie, engine="openpyxl") as w:
        for nom, t in feuilles.items():
            t.to_excel(w, sheet_name=nom, index=False)
    print(f"\nAnalyse enregistrée : {sortie}")


if __name__ == "__main__":
    main()
