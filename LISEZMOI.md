# Chatbot The Tag — version 2 (contexte complet)

## Le principe

**Le modèle comprend et rédige. Le code fournit les faits et vérifie les erreurs graves.**

À chaque message, le système suit trois étapes :

1. Le code relit les données du restaurant scanné : la carte du jour, la fiche pratique et la FAQ. Il les place dans le prompt avec une dizaine de principes généraux (`src/prompt_systeme.md`).
2. qwen3:4b lit tout et rédige la réponse. Il n'y a ni règle de compréhension, ni fiche à remplir, ni réponse à gabarit.
3. Les garde-fous (`src/garde_fous.py`) contrôlent la réponse :
   - aucune fuite vers un autre restaurant ;
   - aucun plat indisponible ;
   - aucun plat qui contredit une allergie, l'alcool ou un régime végétarien ;
   - aucun prix inventé.

   En cas d'erreur grave, le modèle est relancé une fois avec la liste des erreurs.

## Installation (une seule fois)

Dans un terminal, depuis ce dossier :

```
pip install -r requirements.txt
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

Ollama doit être lancé (l'application, ou `ollama serve`).

**Le modèle doit être la version *instruct*.** C'est toujours Qwen3 4B, mais sans « réflexion ». Chez toi, `qwen3:4b` s'est comporté comme la version *thinking* : il écrivait environ 1 500 mots de raisonnement en anglais avant chaque réponse, d'où les 15 à 30 minutes par question. Le code détecte maintenant ce cas et te prévient.

**Avant une longue évaluation**, mesure la vitesse sur 3 questions :

```
python tests/vitesse.py
```

## Discuter avec le chatbot

```
python chat_terminal.py                     Loop (101)
python chat_terminal.py --restaurant 102    Dar Yasmine
python chat_terminal.py --details           affiche les temps et les garde-fous
python interface.py                         interface web : http://127.0.0.1:7860
```

Dans le terminal, ces commandes sont disponibles : `/nouveau`, `/restaurant 102`, `/details`, `/quitter`.

Le premier message est lent : le modèle se charge et lit toute la carte (environ 6 000 tokens pour Loop). Les suivants sont plus rapides, car Ollama garde la carte en mémoire.

## Évaluer

Le jeu de questions est `tests/questions_test.xlsx` : 220 questions, 12 catégories, 2 restaurants. Elles sont réparties en trois jeux :

| Jeu | Questions | Usage |
|---|---|---|
| `dev` | 67 | Tu regardes les réponses et tu améliores le système |
| `validation` | 109 | Tu mesures. On ne corrige jamais une question précise de ce jeu |
| `test` | 44 | Une seule fois, à la toute fin |

### 1. Vérifier que tout marche (5 questions)

```
python tests/evaluer.py --limite 5
```

### 2. Lancer le jeu de développement

```
python tests/evaluer.py
```

Ça prend du temps sur ton PC : lance-le et laisse tourner. Le résultat est sauvegardé après chaque question. Si c'est interrompu, reprends avec la commande que le script affiche (`--reprendre resultats/en_cours_….csv`).

### 3. Noter les réponses

Ouvre `resultats/resultats_….xlsx`. Les colonnes en bleu sont à remplir, avec des listes déroulantes. L'onglet `guide_notation` explique chaque note.

La colonne `verdict_auto` vient des contrôles automatiques. Ils sont utiles, mais approximatifs : **ton `verdict_humain` fait foi.**

### 4. Analyser

```
python tests/analyser.py resultats/resultats_XXXX.xlsx
```

L'analyse donne le taux de réussite par catégorie, avec un intervalle de confiance à 95 %. Elle liste aussi les désaccords entre ta note et le contrôle automatique, ainsi que les alertes des garde-fous.

### 5. Comparer avec l'ancien système

```
python tests/evaluer_ancien.py --projet "C:\chemin\vers\recommandation_the_tag" --restaurant <valeur> --jeu dev
python tests/analyser.py resultats/resultats_..._ancien_dev.xlsx resultats/resultats_..._qwen3-4b_dev.xlsx
```

Pour `--restaurant`, donne la valeur que tu passais à `recommander(restaurant, message)` dans l'ancien projet.

Seules les questions sur Loop sans historique sont comparées, soit 37 questions dans le jeu `dev`. L'ancien système ne gère pas les autres. La comparaison utilise le test de McNemar sur les questions communes.

## Quand une réponse est mauvaise

Cherche **quel levier général** a lâché, dans cet ordre :

1. **Les données** : une information manquante ou ambiguë dans `donnees/`.
2. **Le prompt** : un principe absent ou mal formulé dans `src/prompt_systeme.md`. Ajoute un principe général, jamais un cas particulier.
3. **Un garde-fou** : uniquement pour une erreur grave et vérifiable par le code.
4. **Le modèle** : si les trois premiers sont bons et que les erreurs persistent, un modèle plus gros sera nécessaire.

Interdit : une correction qui reprend les mots exacts de la question ratée. Une amélioration n'est gardée que si le score monte sur le jeu `validation`.

## Réglages (`config.yaml`)

| Réglage | Quand le changer |
|---|---|
| `num_ctx` (8192) | Si le terminal signale que le prompt approche de la limite. Passer à 10240 demande plus de RAM. |
| `descriptions: courtes` | Garde seulement la 1re phrase de chaque description : prompt plus court, plus rapide, mais conseils moins riches. |
| `temperature` (0.2) | Plus bas = réponses plus stables d'une fois sur l'autre. |
| `moment_evaluation` | Moment simulé pendant les tests (vendredi 13:00 par défaut). |
| `relance_si_alerte_grave` | `false` pour voir les réponses brutes du modèle, sans correction. |

## Les fichiers

```
config.yaml               réglages
chat_terminal.py          discussion dans le terminal
interface.py              interface web Gradio
donnees/                  menus, fiches restaurants, FAQ (données de test)
src/donnees.py            seule porte d'accès aux données : CSV (Donnees) ou JSON du backend (DonneesPayload)
src/contexte.py           construit le bloc « informations du restaurant »
src/prompt_systeme.md     les principes donnés au modèle
src/llm.py                appel au modèle : Ollama (PC) ou Amazon Bedrock (Lambda)
handler.py                point d'entrée de la Lambda AWS
lambda/test-event.json    événement d'exemple (Loop) pour tester la Lambda
scripts/construire_lambda.sh   construit dist/thetag-chatbot-lambda.zip
scripts/csv_vers_evenement.py  restaurant des CSV → événement Lambda
tests/test_lambda.py      tests automatiques de la Lambda (Bedrock simulé)
src/garde_fous.py         vérifications après la réponse
src/chatbot.py            assemble le tout
tests/questions_test.xlsx les 220 questions (onglet « legende » : explication des colonnes)
tests/evaluer.py          évaluation du chatbot v2
tests/evaluer_ancien.py   mêmes questions pour l'ancien système
tests/analyser.py         résumé et comparaison
```

## Limites connues

- **Les garde-fous reconnaissent les plats par leur nom de carte.** Un plat que le modèle traduit (« salade grecque » au lieu de TRADITIONAL GREEK SALAD) leur échappe. C'est une raison de plus pour la notation humaine.
- **Les contrôles automatiques cherchent des mots-clés.** Une bonne réponse formulée autrement peut être notée KO, et l'inverse. L'analyse liste ces désaccords : s'il y en a beaucoup dans une catégorie, ajuste les colonnes `doit_contenir` du fichier de questions.
- **Les contrôles automatiques ne voient pas tout.** Par exemple, si le modèle dit qu'un plat de saumon est végétarien, il n'y a aucun mot interdit dans la réponse : seule ta relecture le repère.
- **192 questions sur 220 sont en français.** Ajoute des questions en anglais, en darija et en arabe, idéalement écrites par d'autres personnes, sans avoir lu la FAQ.
- **Toutes les données de Loop autres que le menu sont inventées pour le test.**

## Production : la Lambda AWS (Amazon Bedrock)

En production, le chatbot tourne dans une **Lambda AWS** qui appelle **Amazon Bedrock** (modèle Amazon Nova Micro pour le POC). Le backend The Tag l'appelle avec `Lambda::invoke`.

- La Lambda ne stocke rien et ne lit aucune base : le backend lui envoie à chaque message les données du restaurant scanné.
- Le code est le même que sur PC : seuls `src/donnees.py` (`DonneesPayload`) et `src/llm.py` (Bedrock) changent de source.
- **Une carte modifiée est prise en compte dès le message suivant** : aucun entraînement, aucun index à reconstruire. Le prompt est reconstruit à chaque appel ; le seul cache est celui du backend, vidé à chaque modification de la carte.

### Construire et tester

```
python -m unittest tests.test_lambda -v      tests (Bedrock simulé, il faut boto3 : pip install boto3)
bash scripts/construire_lambda.sh            → dist/thetag-chatbot-lambda.zip (aucune dépendance à embarquer)
python scripts/csv_vers_evenement.py 102 "Vous avez du couscous ?" > lambda/autre-event.json
```

Réglages de la Lambda : runtime Python 3.12, handler `handler.lambda_handler`, variables `BEDROCK_MODEL_ID`, `BEDROCK_REGION`, `LOG_LEVEL`. L'infrastructure est décrite dans l'issue backend #624.

Pour **évaluer Nova Micro depuis le PC** (les 220 questions), mets `fournisseur: bedrock` dans `config.yaml` (identifiants AWS avec le droit `bedrock:Converse`), puis lance `python tests/evaluer.py` comme d'habitude.

### Contrat de la Lambda (v1)

Événement envoyé par le backend :

```json
{
  "restaurant": {
    "id": 101, "name": "Loop", "city": "Dubaï", "currency": "AED", "serves_alcohol": true,
    "practical_info": [{"section": "Horaires", "label": "Vendredi", "value": "12:00 – 01:00"}],
    "faq": [{"theme": "Animaux", "question": "Les animaux sont-ils acceptés ?", "answer": "…"}],
    "menu": [{
      "id": 1102, "category": "Starters", "category_order": 2, "name": "BURRATA & HEIRLOOM TOMATOES",
      "description": "…", "price": 80.0,
      "allergens": ["Lait", "Fruits à coque"], "allergens_status": "declared",
      "available": true, "vegetarian": true, "spicy": false, "contains_alcohol": false,
      "variants": [{"name": "Grande", "price": 95.0}]
    }],
    "unavailable": []
  },
  "history": [{"role": "user", "content": "…"}, {"role": "assistant", "content": "…"}],
  "message": "Que me conseillez-vous ?",
  "moment": "2026-11-20T13:00:00+04:00",
  "context_version": "sha1-du-contexte"
}
```

| Champ | Règle |
|---|---|
| `allergens_status` | `declared` : la liste `allergens` fait foi (vide = « aucun allergène déclaré »). Absent ou `unknown` : allergènes **inconnus**, le chatbot ne garantit jamais rien. |
| `available` | `false` (ou plat placé dans `unavailable`) : le plat est listé comme indisponible, jamais proposé. |
| `vegetarian`, `spicy` | `true` / `false` / `null` (non renseigné). `spicy` accepte aussi un niveau (0 = non). |
| `contains_alcohol` | `true` / `false` / `null`, ou un texte (« Sauce au vin blanc »). `null` = **non renseigné** : le chatbot dit qu'il ne peut pas garantir l'absence d'alcool (comme pour les allergènes). N'envoyez pas de texte comme « unknown » : tout texte signifie « contient de l'alcool ». |
| `serves_alcohol` | `true` / `false` / `null`. `null` = non renseigné : le chatbot n'affirme ni ne nie que le restaurant sert de l'alcool. |
| `practical_info` | Horaires, paiement, accès… déjà mis en forme par le backend (une ligne = une information). |
| `moment` | Heure locale du restaurant, ISO 8601 avec fuseau. |
| `message` | 1 000 caractères au maximum. `history` : 20 messages au maximum (le chatbot garde les 6 derniers). |

Réponse :

```json
{"ok": true, "reply": "…", "alerts": [{"type": "…", "gravite": "…", "detail": "…"}], "retried": false,
 "model": "amazon.nova-micro-v1:0", "tokens_in": 6100, "tokens_out": 90, "duration_ms": 1400,
 "context_version": "sha1-du-contexte"}
```

En cas d'erreur, la Lambda répond toujours un JSON : `{"ok": false, "error": "invalid_request" | "model_error" | "internal_error", "message": "…"}`. Les journaux CloudWatch ne contiennent jamais le texte des messages des clients.

