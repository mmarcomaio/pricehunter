# Immagine ufficiale Microsoft Playwright perfettamente allineata a Playwright 1.65.2
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

# Prevent Python from writing .pyc files and buffer outputs
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FLASK_PORT=5001 \
    DB_PATH=/app/data/crawler.db

WORKDIR /app

# Installa le dipendenze Python con versione allineata
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Verifica e assicura i binari esatti di Chromium per Playwright 1.65.2
RUN python -m playwright install chromium

# Directory per il database persistente SQLite
RUN mkdir -p /app/data

# Copia il codice sorgente
COPY . /app/

# Porta del server web
EXPOSE 5001

# Avvio del server Flask
CMD ["python", "app.py"]
