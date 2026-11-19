#!/bin/bash
# Script per avviare il server PriceHunter
cd "$(dirname "$0")"

if [ -d ".venv" ]; then
    source .venv/bin/activate
else
    echo "Ambiente virtuale .venv non trovato! Esegui prima l'installazione."
    exit 1
fi

if [ -x "/opt/homebrew/bin/node" ]; then
    export PLAYWRIGHT_NODEJS_PATH="/opt/homebrew/bin/node"
fi

echo "Avvio del server PriceHunter su http://127.0.0.1:5001..."
python app.py
