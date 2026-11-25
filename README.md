# 🎯 PriceHunter • Multi-Store Price Crawler & Telegram Alert Server

Server web sviluppato in **Python (Flask)** con interfaccia grafica moderna, progettato per monitorare e confrontare in tempo reale il miglior prezzo di uno o più articoli su:
* 🇮🇹 **Amazon Italia** (`amazon.it`)
* 🇫🇷 **Amazon Francia** (`amazon.fr`)
* 🇪🇸 **Amazon Spagna** (`amazon.es`)
* 🇩🇪 **Amazon Germania** (`amazon.de`)
* 🥐 **Boulanger** (`boulanger.com`)
* 🏷️ **Dealabs** (`dealabs.com`)

Per ogni articolo inserito, puoi definire un **prezzo minimo desiderato (prezzo soglia)**: quando il crawler rileva un'offerta pari o inferiore alla tua soglia su uno qualsiasi di questi negozi, invia istantaneamente una notifica dettagliata su **Telegram** con il link diretto all'acquisto e l'indicazione del risparmio.

---

## 🚀 Caratteristiche Principali

- **Dashboard Web Reattiva:** Interfaccia scura e moderna con Tailwind CSS, icone e aggiornamenti dinamici in AJAX.
- **Confronto Multi-Store:** Visualizzazione tabellare e a schede con il dettaglio prezzi di tutti gli store per ciascun articolo.
- **Filtro Ricondizionato / Usato (Multi-Lingua):** Checkbox dedicata per ogni articolo per scegliere se accettare o escludere offerte ricondizionate (`ricondizionato`, `reconditionné`, `refurbished`, `renewed`, `generalüberholt`, `reacondicionado`, `d'occasion`). Se deselezionata, il crawler garantisce solo prodotti nuovi.
- **Rilevamento Miglior Prezzo:** Evidenziazione automatica dello store più economico con indicazione della differenza rispetto alla tua soglia.
- **Avvisi Telegram Istantanei:** Notifiche formattate in HTML con nome prodotto, miglior prezzo, store vincitore, percentuale di risparmio e link cliccabile.
- **Sistema Anti-Spam:** Evita notifiche duplicate se il prezzo rimane invariato o è già stato notificato.
- **Scansione Automatica Periodica:** Motore in background con **APScheduler** configurabile (es. ogni 15 min, 1 ora, 3 ore, ecc.).
- **Scansione su Richiesta:** Pulsanti "Scansiona Subito" per il singolo articolo o "Scansiona Tutti".
- **Gestione WAF/Bot:** Integrazione con **Playwright Headless + Stealth** per gestire protezioni dinamiche e banner cookie.

---

## 📋 Requisiti & Installazione

L'ambiente virtuale (`.venv`) è già stato predisposto in locale con tutte le dipendenze installate.

Se desideri rieseguire l'installazione manuale:

```bash
# 1. Crea e attiva l'ambiente virtuale
python3 -m venv .venv
source .venv/bin/activate

# 2. Installa le dipendenze
pip install -r requirements.txt

# 3. Installa i binari dei browser Playwright
playwright install chromium
```

---

## 🐳 Distribuzione con Docker su VM Remota

Puoi trasferire facilmente il progetto sulla tua Virtual Machine ed eseguirlo in un container isolato.

### 1. Trasferimento file via SCP sulla VM

Dalla tua macchina locale, esegui il comando `scp` (oppure `rsync`) per copiare i file di progetto sulla VM escludendo l'ambiente locale `.venv`:

```bash
# Esempio usando rsync (consigliato: esclude automaticamente cache e venv)
rsync -avz --exclude='.venv' --exclude='__pycache__' --exclude='*.db' \
  /Volumes/Development/Crawler/ utente@IP_DELLA_VM:~/PriceHunter/

# Oppure creando un archivio tar leggero e inviandolo via scp:
tar --exclude='.venv' --exclude='__pycache__' -czvf pricehunter.tar.gz .
scp pricehunter.tar.gz utente@IP_DELLA_VM:~/
# Sulla VM: tar -xzvf pricehunter.tar.gz -C ~/PriceHunter/
```

### 2. Avvio con Docker Compose sulla VM

Sulla VM remota (assicurati che Docker e Docker Compose siano installati):

```bash
cd ~/PriceHunter

# Avvia il container in background (compila l'immagine con Playwright e avvia il server)
docker compose up -d --build
```

Il database SQLite sarà salvato nella cartella montata `./data/crawler.db` sulla tua VM, persistendo anche riavviando o ricreando il container.

Accedi all'interfaccia web dal browser:
👉 **`http://IP_DELLA_VM:5001`**

Per controllare i log del container:
```bash
docker compose logs -f
```

Per arrestarlo:
```bash
docker compose down
```

### 3. Aggiornamento Immagine su Portainer.io tramite Tarball

Se gestisci il container tramite interfaccia web **Portainer.io**:
1. Esegui lo script dedicato dal tuo terminale:
   ```bash
   ./build_docker_tar.sh
   ```
   Lo script genera `pricehunter.tar.gz` e lo copia direttamente nella cartella `~/Downloads`.
2. Apri Portainer (`http://IP_SERVER:9000`), vai su **Images** -> **Build an image**.
3. Inserisci il nome tag `pricehunter:latest`, seleziona **Upload**, scegli `pricehunter.tar.gz` da Downloads e clicca **Build the image**.
4. Vai su **Containers** -> seleziona **PriceHunter** -> premi **Recreate** per applicare la nuova versione.

---

## ⚙️ Avvio in Locale (senza Docker)

Per avviare il server web localmente, puoi utilizzare lo script di avvio preconfigurato oppure avviare manualmente Python con l'ambiente virtuale:

### Metodo 1: Tramite script `run.sh` (consigliato)
```bash
./run.sh
```
Lo script si occupa di verificare e attivare l'ambiente virtuale `.venv`, configurare i percorsi necessari per Playwright e avviare il server.

### Metodo 2: Manuale via Python
```bash
# 1. Attiva l'ambiente virtuale
source .venv/bin/activate

# 2. Avvia l'applicazione Flask
python app.py
```

Il server sarà accessibile dal tuo browser all'indirizzo:
👉 **[http://localhost:5001](http://localhost:5001)** (oppure `http://127.0.0.1:5001`)

---

## 🧪 Esecuzione dei Test (Unitari & Integrazione)

Il progetto include una suite completa di test automatizzati composta da **29 unit test** (per algoritmi, filtri, coupon e bot Telegram) e **7 test di integrazione/componente** (che eseguono Playwright con risposte HTML reali mockate offline).

Prima di eseguire i comandi, assicurati di avere l'ambiente virtuale attivo:
```bash
source .venv/bin/activate
```

*(Nota per macOS con Apple Silicon: se necessario, esporta prima `export PLAYWRIGHT_NODEJS_PATH=$(which node)`).*

### 1. Lanciare solo gli Unit Test
Esegue tutti i test unitari focalizzati su:
- Valutazione pertinenza candidati (`evaluate_candidate`), filtri ricondizionati/usati e gestione bundle/accessori;
- Selezione/deselezione store globali e per articolo (`get_global_enabled_stores`, `toggle_item_store`, override per item);
- Parsing prezzi in formato europeo/anglosassone ed estrazione sconti coupon/voucher;
- Parsing comandi interattivi del bot Telegram (`/a`, `/s`, `/list`, `/help`) e calcolo intervalli scheduler.

```bash
python -m unittest tests/test_candidate_evaluation.py tests/test_store_selection.py tests/test_price_parser.py tests/test_telegram_and_scheduler.py -v
```

### 2. Lanciare solo i Test di Integrazione / Componente (Playwright Mockati)
Esegue i test di integrazione end-to-end con un'istanza reale di Playwright headless:
- Intercetta le richieste di rete via `page.route` iniettando risposte HTML catturate direttamente dai DOM reali di Amazon (IT, FR) e Dealabs;
- Esercita il rendering del browser, i selettori CSS/XPath, l'attesa asincrona del DOM e la gestione di Captcha/Cloudflare in modo 100% deterministico e offline.

```bash
python -m unittest tests/test_scrapers_integration.py -v
```

### 3. Lanciare l'intera Suite di Test (Unitari + Integrazione)
Per eseguire tutti i test del progetto in un unico comando:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

---

## 🤖 Configurazione Notifiche Telegram (2 Minuti)

Puoi configurare Telegram direttamente dall'interfaccia web nella pagina **[Impostazioni](http://localhost:5001/settings)** oppure tramite il file `.env`:

1. **Crea il Bot Telegram:**
   - Apri Telegram e cerca `@BotFather`.
   - Invia il comando `/newbot` e scegli un nome e uno username per il bot.
   - BotFather ti rilascerà il **Token HTTP API** (es. `7123456789:AAHk123...`).
2. **Ottieni il tuo Chat ID:**
   - Avvia una conversazione con il tuo bot appena creato premendo **Start**.
   - Cerca su Telegram il bot `@userinfobot` e inviagli un messaggio: ti risponderà con il tuo `Id` numerico (es. `123456789`).
3. **Salva e Testa:**
   - Vai nella pagina **Impostazioni** dell'interfaccia web.
   - Inserisci il **Token** e il **Chat ID**, attiva la spunta **Abilita Notifiche**.
   - Clicca su **Invia Messaggio di Test**: riceverai subito la notifica di conferma sul tuo Telegram!

---

## 📂 Struttura del Progetto

```
/Volumes/Development/Crawler/
├── app.py                  # Server Flask, rotte web e API REST
├── database.py             # Layer database SQLite per articoli, prezzi e log
├── notifier.py             # Modulo notifiche Telegram (formattazione HTML)
├── scheduler.py            # Schedulatore periodico background (APScheduler)
├── scrapers/
│   ├── base.py             # Classe astratta e parser prezzi europei
│   ├── manager.py          # Orchestratore scansioni e browser Playwright
│   ├── amazon.py           # Scraper Amazon (IT, FR, ES, DE)
│   ├── boulanger.py        # Scraper Boulanger.com
│   └── dealabs.py          # Scraper Dealabs.com (offerte della community)
├── templates/
│   ├── base.html           # Layout base, navbar e sistema toast
│   ├── index.html          # Dashboard principale con lista articoli e modali
│   ├── item_detail.html    # Vista comparativa 6 store e storico prezzi
│   └── settings.html       # Configurazione Telegram, scheduler e registro alert
├── tests/
│   ├── test_candidate_evaluation.py   # Unit test pertinenza, filtri usati/accessori e bundle
│   ├── test_store_selection.py        # Unit test selezione/esclusione store globali e per articolo
│   ├── test_price_parser.py           # Unit test parsing prezzi e calcolo coupon/voucher
│   ├── test_telegram_and_scheduler.py # Unit test comandi bot Telegram e timing scheduler
│   └── test_scrapers_integration.py   # Test di integrazione Playwright mockati offline
├── run.sh                  # Script bash per avvio rapido ambiente e server
├── crawler.db              # Database SQLite (generato automaticamente all'avvio)
├── requirements.txt        # Dipendenze Python
└── .env                    # Variabili d'ambiente e credenziali
```

---

## 🛡️ Note Tecniche sugli Store e Fonti

- **Amazon (.it, .fr, .es, .de)** e **Boulanger.com** sono scansionati direttamente con emulazione stealth, gestione dei CAP domestici e rilevamento automatico di coupon/voucher.
- **Dealabs.com** aggrega le migliori offerte condivise dalla community (con rilevamento automatico dello stato attivo/scaduto e prezzi scontati).
