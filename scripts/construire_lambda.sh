#!/usr/bin/env bash
# Construit le zip à déployer sur la Lambda « thetag-chatbot-* » (handler : handler.lambda_handler).
# Aucune dépendance à embarquer : boto3 est fourni par le runtime Python 3.12 d'AWS.
#
# Usage : bash scripts/construire_lambda.sh   →   dist/thetag-chatbot-lambda.zip
set -euo pipefail
cd "$(dirname "$0")/.."

FICHIERS=(handler.py src/__init__.py src/chatbot.py src/contexte.py src/donnees.py src/garde_fous.py
          src/llm.py src/texte.py src/prompt_systeme.md)

mkdir -p dist
rm -f dist/thetag-chatbot-lambda.zip
python3 - "${FICHIERS[@]}" <<'PY'
import sys, zipfile
with zipfile.ZipFile("dist/thetag-chatbot-lambda.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in sys.argv[1:]:
        z.write(f, f)
PY
echo "dist/thetag-chatbot-lambda.zip ($(du -h dist/thetag-chatbot-lambda.zip | cut -f1))"
python3 -c "import zipfile; print('\n'.join(zipfile.ZipFile('dist/thetag-chatbot-lambda.zip').namelist()))"
