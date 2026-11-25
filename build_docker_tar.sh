#!/bin/bash
# Script per generare il tarball di PriceHunter pronto per l'upload su Portainer.io
# Crea pricehunter.tar.gz sia nella root del progetto sia nella cartella Downloads dell'utente.

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUTPUT_TAR="pricehunter.tar.gz"
DOWNLOADS_DIR="$HOME/Downloads"
DOWNLOADS_TAR="$DOWNLOADS_DIR/$OUTPUT_TAR"

echo "📦 Impacchettamento PriceHunter per Docker / Portainer.io..."
cd "$PROJECT_DIR"

# Rimuovi eventuali archivi precedenti
rm -f "$OUTPUT_TAR"

# Crea il tarball comprimendo il contesto di build Docker ed escludendo file non necessari
tar --exclude='.venv' \
    --exclude='.git' \
    --exclude='crawler.db' \
    --exclude='*.db' \
    --exclude='*.sqlite3' \
    --exclude='.env' \
    --exclude='.env.local' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='*.pyo' \
    --exclude='.DS_Store' \
    --exclude='scratch' \
    --exclude="$OUTPUT_TAR" \
    -czvf "$OUTPUT_TAR" \
    Dockerfile requirements.txt app.py database.py notifier.py scheduler.py scrapers templates docker-compose.yml .dockerignore

# Copia nella cartella Downloads per facilitare l'upload dal browser
if [ -d "$DOWNLOADS_DIR" ]; then
    cp "$OUTPUT_TAR" "$DOWNLOADS_TAR"
    echo "✅ Tarball copiato con successo in: $DOWNLOADS_TAR"
else
    echo "✅ Tarball generato in: $PROJECT_DIR/$OUTPUT_TAR"
fi

echo ""
echo "🚀 Istruzioni per Portainer.io:"
echo "1. Apri Portainer -> Images -> Build an image"
echo "2. Nome/Tag: pricehunter:latest"
echo "3. Seleziona 'Upload' e scegli il file da Downloads: $OUTPUT_TAR"
echo "4. Clicca 'Build the image'"
echo "5. Vai su Containers -> PriceHunter -> Recreate"
