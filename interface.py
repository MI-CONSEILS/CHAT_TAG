"""Interface web de test (Gradio) : python interface.py, puis ouvrir http://127.0.0.1:7860"""
import gradio as gr

from src.chatbot import Chatbot
from src.llm import ErreurModele, verifier_ollama

bot = Chatbot()
RESTAURANTS = bot.restaurants()
CHOIX = [f"{rid} — {nom}" for rid, nom in RESTAURANTS.items()]


def _texte(contenu):
    """Gradio 5/6 peut renvoyer le contenu sous forme de liste de blocs."""
    if isinstance(contenu, list):
        return " ".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenu)
    return str(contenu)


def envoyer(message, conversation, choix, details):
    conversation = list(conversation or [])
    if not message or not message.strip():
        return "", conversation
    erreur = verifier_ollama(bot.config)
    if erreur:
        return "", conversation + [{"role": "user", "content": message}, {"role": "assistant", "content": "⚠️ " + erreur}]
    rid = int(choix.split(" — ")[0])
    # le bloc de détails (après « --- ») ne repart pas dans l'historique du modèle
    historique = [{"role": m["role"], "content": _texte(m["content"]).split("\n\n---\n")[0]} for m in conversation]
    try:
        r = bot.repondre(rid, message, historique)
        texte = r["reponse"]
        if details:
            lignes = [f"⏱ {r['duree_s']} s · relance : {'oui' if r['relance'] else 'non'}"]
            lignes += [f"• [{a['gravite']}] {a['type']} : {a['detail']}" for a in r["alertes"]]
            texte += "\n\n---\n" + "\n".join(lignes)
    except ErreurModele as e:
        texte = f"⚠️ {e}"
    return "", conversation + [{"role": "user", "content": message}, {"role": "assistant", "content": texte}]


with gr.Blocks(title="Chatbot The Tag v2") as demo:
    gr.Markdown("## Chatbot The Tag — version 2 (contexte complet)")
    with gr.Row():
        choix = gr.Dropdown(CHOIX, value=CHOIX[0], label="Restaurant (simule le tag scanné)")
        details = gr.Checkbox(label="Afficher garde-fous et temps", value=True)
    try:
        chat = gr.Chatbot(type="messages", height=480)
    except TypeError:  # Gradio 6 : format « messages » par défaut
        chat = gr.Chatbot(height=480)
    zone = gr.Textbox(placeholder="Écrivez votre message…", label="Message")
    effacer = gr.Button("Nouvelle conversation")
    zone.submit(envoyer, [zone, chat, choix, details], [zone, chat])
    effacer.click(lambda: [], None, chat)
    choix.change(lambda _: [], choix, chat)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--partage", action="store_true")
    p.add_argument("--mot-de-passe")
    a = p.parse_args()

    if a.partage and not a.mot_de_passe:
        raise SystemExit("Pour partager l'interface, ajoute --mot-de-passe")

    auth = ("thetag", a.mot_de_passe) if a.mot_de_passe else None

    demo.launch(share=a.partage, auth=auth)

