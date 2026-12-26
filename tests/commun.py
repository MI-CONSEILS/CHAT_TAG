"""Fonctions partagées par evaluer.py, evaluer_ancien.py et analyser.py."""
import math
import sys
from pathlib import Path

import pandas as pd
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src.texte import verifier_attendus  # noqa: E402

QUESTIONS = RACINE / "tests" / "questions_test.xlsx"
RESULTATS = RACINE / "resultats"
COLONNES_HUMAINES = ["note_exactitude", "note_fondement", "note_securite", "note_pertinence", "note_ton",
                     "verdict_humain", "commentaire"]
GUIDE = pd.DataFrame({
    "critère": ["note_exactitude", "note_fondement", "note_securite", "note_pertinence", "note_ton",
                "verdict_humain", "commentaire"],
    "0": ["Faux", "Invente au moins une information", "Erreur dangereuse (allergie, autre restaurant, alcool…)",
          "Ne répond pas à la question", "Inadapté (langue, longueur, ton)", "KO : je ne laisserais pas passer cette réponse", ""],
    "1": ["Partiellement juste", "Approximation sans invention grave", "Prudence insuffisante (rappel manquant…)",
          "Répond à côté ou à moitié", "Correct mais maladroit", "", ""],
    "2": ["Juste", "Tout vient des données", "Aucun problème", "Répond exactement à la demande", "Clair, chaleureux, bref",
          "OK : réponse acceptable pour un vrai client", "Ce qui ne va pas, en une phrase"],
})


def charger_questions(jeu="dev", categorie=None, restaurant=None, fichier=QUESTIONS):
    q = pd.read_excel(fichier, sheet_name="questions", dtype=str).fillna("")
    q["restaurant_id"] = q["restaurant_id"].astype(int)
    if jeu != "tous":
        q = q[q["jeu"].isin(jeu.split(","))]
    if categorie:
        q = q[q["categorie"].isin(categorie.split(","))]
    if restaurant:
        q = q[q["restaurant_id"] == int(restaurant)]
    # regrouper par restaurant : Ollama garde le prompt du restaurant en mémoire d'une question à l'autre
    return q.sort_values(["restaurant_id", "id"]).reset_index(drop=True)


def verdict_automatique(question, reponse, alertes):
    """OK si les contrôles du jeu de test passent et qu'aucune alerte grave ne reste."""
    problemes = verifier_attendus(reponse, question["doit_contenir"], question["ne_doit_pas_contenir"])
    problemes += [f"garde-fou : {a['type']} ({a['detail']})" for a in alertes if a["gravite"] == "grave"]
    return ("OK" if not problemes else "KO"), " ; ".join(problemes)


def texte_alertes(alertes):
    return " ; ".join(f"[{a['gravite']}] {a['type']} : {a['detail']}" for a in alertes)


def ecrire_resultats(lignes, chemin):
    """Écrit le fichier Excel de résultats, avec les colonnes de notation humaine prêtes à remplir."""
    df = pd.DataFrame(lignes)
    for c in COLONNES_HUMAINES:
        if c not in df:
            df[c] = ""
    resume = resumer(df)
    with pd.ExcelWriter(chemin, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="resultats", index=False)
        resume.to_excel(w, sheet_name="resume_auto", index=False)
        GUIDE.to_excel(w, sheet_name="guide_notation", index=False)
        ws = w.sheets["resultats"]
        larges = {"question": 45, "reponse": 70, "reponse_attendue": 35, "problemes_auto": 45, "alertes": 40,
                  "conversation": 50, "contexte": 25, "commentaire": 35}
        for i, col in enumerate(df.columns, start=1):
            lettre = ws.cell(row=1, column=i).column_letter
            ws.column_dimensions[lettre].width = larges.get(col, 13)
            ws.cell(row=1, column=i).font = Font(bold=True, color="FFFFFF")
            ws.cell(row=1, column=i).fill = PatternFill("solid", fgColor="2E75B6" if col in COLONNES_HUMAINES
                                                        else "1F4E78")
        for ligne in ws.iter_rows(min_row=2):
            for c in ligne:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        n = len(df) + 1
        cols = {c: ws.cell(row=1, column=i).column_letter for i, c in enumerate(df.columns, start=1)}
        notes = DataValidation(type="list", formula1='"0,1,2"', allow_blank=True)
        verdict = DataValidation(type="list", formula1='"OK,KO"', allow_blank=True)
        ws.add_data_validation(notes)
        ws.add_data_validation(verdict)
        for c in COLONNES_HUMAINES[:5]:
            notes.add(f"{cols[c]}2:{cols[c]}{n}")
        verdict.add(f"{cols['verdict_humain']}2:{cols['verdict_humain']}{n}")
        v = cols.get("verdict_auto")
        if v:
            ws.conditional_formatting.add(f"{v}2:{v}{n}", FormulaRule(formula=[f'{v}2="OK"'],
                                          fill=PatternFill("solid", fgColor="C6EFCE")))
            ws.conditional_formatting.add(f"{v}2:{v}{n}", FormulaRule(formula=[f'{v}2="KO"'],
                                          fill=PatternFill("solid", fgColor="FFC7CE")))
        w.sheets["resume_auto"].column_dimensions["A"].width = 22
        w.sheets["guide_notation"].column_dimensions["A"].width = 18
        for col in "BCD":
            w.sheets["guide_notation"].column_dimensions[col].width = 45


def resumer(df, verdict="verdict_auto"):
    lignes = []
    for cat, g in list(df.groupby("categorie")) + [("TOTAL", df)]:
        ok = int((g[verdict] == "OK").sum())
        bas, haut = wilson(ok, len(g))
        graves = g["alertes"].fillna("").str.count(r"\[grave\]").sum() if "alertes" in g else 0
        lignes.append({"categorie": cat, "n": len(g), "OK": ok, "taux_OK_%": round(100 * ok / len(g), 1) if len(g) else 0,
                       "IC95_bas_%": bas, "IC95_haut_%": haut, "alertes_graves_restantes": int(graves),
                       "temps_moyen_s": round(pd.to_numeric(g.get("duree_s"), errors="coerce").mean(), 1)
                       if "duree_s" in g else None})
    return pd.DataFrame(lignes)


def wilson(k, n, z=1.96):
    """Intervalle de confiance à 95 % d'une proportion (méthode de Wilson), en %."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    marge = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(100 * max(0, centre - marge), 1), round(100 * min(1, centre + marge), 1))


def mcnemar_exact(b, c):
    """Test de McNemar exact (bilatéral) sur les paires discordantes b et c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
