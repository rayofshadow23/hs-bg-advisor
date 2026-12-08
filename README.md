# hs-bg-advisor

Assistente per Hearthstone Battlegrounds: consiglia la mossa, a terminale, in una finestra sul PC o con un **overlay sopra il gioco**.

- **Su PC** legge il `Power.log` di Hearthstone, come fa Hearthstone Deck Tracker: dati esatti (anche mano, vita e freeze), niente telefono né visione.
- **Su Android** legge lo schermo del telefono con OpenCV (cattura via `adb` sul PC, oppure direttamente sul telefono con l'app in `android/`).

**Non invia mai tap o comandi di gioco**: osserva e consiglia.

![Overlay - Turno 5](docs/images/preview_turn5.jpg)

---

## Cosa fa

**Lettura dello schermo** (senza OCR esterno, solo OpenCV e template):
- fase (acquisto / combattimento), oro e oro massimo, livello taverna, costo upgrade, vita e armatura;
- carte dello shop (anche incantesimi) e minion del board: nome, tier, tribù, **attacco e vita** (anche a 3 cifre, cifre verdi potenziate);
- il turno si deduce dall'oro massimo (non è sullo schermo).

**Consigli** (`advisor.py`):
- **Curva dei turni 1-5** (guide di Jeefhs): economia/token al turno 1, upgrade a taverna 2 al turno 2 e a taverna 3 al turno 5, doppio acquisto ai turni 3-4.
- **Triple**: segnala la carta che chiude una tripla.
- **Carte chiave delle comp** HSReplay (`data/comps.json`): core e add-on pesati per tier della comp e per quanto hai già sul board.
- **Impegno su comp/tribù**: dal turno 5, con una comp avviata (o dal turno 6 con 3+ minion della stessa tribù), propone solo carte di quella comp e non più core di altre; se nello shop non c'è nulla di utile, suggerisce il roll.
- **Cerca**: in base al board, quali carte aspettare (disponibili ora, poi quelle che richiedono di salire di taverna).
- **Vendita**: a board pieno e con una comp scelta, quale minion fuori comp vendere per fare spazio (mai carte della comp, né minion con 2+ copie).
- **Freeze** quando c'è una tripla da chiudere o almeno 2 carte chiave; sinergie di tribù.
- `actions.py`: elenco delle azioni legali (compra, vendi, gioca, roll, sali, freeze) e loro effetto sullo stato, base per una futura scelta "matematica" della mossa.

---

## Modi di usarlo

| Modo | Da dove legge lo stato | Dove vedi i consigli |
|---|---|---|
| **Hearthstone su PC** (`--log`) | `Power.log` di Hearthstone | terminale, finestra (`--log --gui`) o pannello semitrasparente sopra il gioco (`--log --overlay`) |
| **PC, solo testo** (`python main.py`) | PC | terminale |
| **PC con finestra** (`--gui`) | PC | finestra con overlay e barra laterale |
| **PC + overlay sul telefono** (`--serve`) | PC | sopra il gioco, sul telefono |
| **Standalone sul telefono** | telefono (Python embedded con Chaquopy) | sopra il gioco, sul telefono |

Le istruzioni per le due modalità Android sono in [`android/README.md`](android/README.md).

---

## Hearthstone su PC (`--log`)

1. Il log `[Power]` di Hearthstone deve essere attivo: in `%LOCALAPPDATA%\Blizzard\Hearthstone\log.config`
   ```ini
   [Power]
   LogLevel=1
   FilePrinting=True
   ConsolePrinting=False
   ScreenPrinting=False
   Verbose=True
   ```
   (se usi già HDT o Firestone c'è già). Dopo averlo aggiunto, riavvia Hearthstone.
2. Avvia l'advisor prima o durante la partita:
   ```bash
   python main.py --log --overlay  # pannello semitrasparente senza bordi sopra il gioco
   python main.py --log --gui      # finestra accanto al gioco
   python main.py --log            # solo terminale
   ```
   Di default legge `C:\Program Files (x86)\Hearthstone\Logs` (la sessione più recente); se Hearthstone è altrove: `--log <cartella Logs>` oppure la variabile `HS_LOGS_DIR`.
3. Nella finestra/overlay: consigli, **comp HSReplay** dalla migliore (solo quelle con le tribù della lobby, ricavate dai minion visti; clic per aprire core, add-on e strategia) e, **passando sopra il nome di una carta, la sua illustrazione**. Overlay: trascina la riga "≡ HS BG Advisor" per spostarlo, tasto destro sulla stessa riga per il menu (compatto, comp, shop/board/mano, opacità, chiudi); la finestra si sbiadisce quando il mouse non è sopra. Posizione e preferenze in `~/.hs_bg_advisor.json`.
4. All'avvio le comp si aggiornano da sole (al massimo una volta al giorno) dall'API `comp_guides` di HSReplay, la stessa che usa HDT: `tools/update_comps.py`. Senza rete restano quelle salvate; `--no-update` per non scaricarle.
5. Demo senza giocare, su una partita registrata: `python main.py --log tests/fixtures/power_bg_season15.log.gz --replay`

Come funziona (`log_reader.py`): ogni oggetto della partita è un'entità con dei tag; dallo stato delle entità si ricava lo stesso `GameState` della visione, quindi `advisor.py` è lo stesso per PC e telefono. Shop = minion e incantesimi in gioco controllati da Bob durante l'acquisto; oro = `RESOURCES - RESOURCES_USED + TEMP_RESOURCES`; taverna = `PLAYER_TECH_LEVEL`; costo upgrade = `COST` del pulsante `TB_BaconShopTechUpNN_Button`; turno = (`TURN` + 1) / 2, perché nel log acquisto e combattimento sono turni separati. I nomi nel log sono nella lingua del client: quelli inglesi (usati dalle comp HSReplay) vengono da `cards.json` tramite il `CardID`.

## Setup del PC (telefono Android)

1. **Telefono**: *Opzioni sviluppatore > Debug USB*, collega il cavo. `adb devices` deve mostrarlo (serve `adb`: `sudo apt install adb`).
2. **Python** (3.10+) e dipendenze:
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Database carte**: `cards.json` contiene minion e incantesimi di Battlegrounds (anche token e carte fuori stagione, per i nomi del lettore del log); il campo `pool` indica le carte della stagione corrente, le sole che la visione confronta con le illustrazioni in `data/card_art/<id>.jpg` (o in `$HS_BG_CARD_ART`). Per rigenerarli a ogni stagione: `rm data/card_art/*.jpg && python tools/build_card_db.py` (richiede internet).

Il telefono deve essere in **orizzontale (20:9)**: `capture.py` porta ogni frame a 2000x900 e le regioni di `vision/regions.yaml` sono calibrate su quella risoluzione.

---

## Avvio

```bash
python main.py                  # consigli a terminale
python main.py --gui            # finestra con overlay e barra dei consigli (q per chiudere)
python main.py --serve          # pubblica lo stato su http://127.0.0.1:8765/state per l'app Android
./run_overlay.sh [--gui]        # tutto in uno per l'overlay sul telefono (adb reverse + app + server)
```

Opzioni: `--serial <ID>` con più telefoni, `--interval <s>` (default 0,7), `--serve-host 0.0.0.0` per il Wi-Fi.

**Demo senza telefono**, su uno screenshot:
```bash
python main.py --gui --image tests/fixtures/turn4_recruit.png
```

In VS Code ci sono dei task pronti (`Ctrl+Shift+P > Tasks: Run Task`): avvio overlay, avvio con finestra, test.

---

## Test

```bash
python -m pytest -q        # 98 test, ~10 secondi, non serve nessun programma esterno
```

## Strumenti (`tools/`)

- `calibrate.py shot.png`: sovrappone allo screenshot le regioni calibrate.
- `match_report.py shot.png [...] [--sheet tavola.png]`: carte riconosciute con punteggio e tavola di controllo.
- `debug_stats.py shot.png`: dove il codice vede le carte e quali attacco/vita legge (per diagnosticare errori sui numeri).
- `update_comps.py`: aggiorna `data/comps.json` dall'API delle comp di HSReplay (le carte arrivano come `dbfId`, tradotti con `cards.json`).
- `parse_hsreplay_comps.py export.md`: aggiorna `data/comps.json` da un export in markdown della tier list HSReplay (metodo vecchio, a mano).
- `build_card_db.py`: scarica carte e illustrazioni da HearthstoneJSON.

## Client HSReplay (`hsreplay.py`)

Client condiviso per gli stessi endpoint che usa Hearthstone Deck Tracker:

- `fetch_comp_guides()` — **gratuito**, usato da `tools/update_comps.py`.
- `fetch_comp_guides_tier7()`, `fetch_first_place_comps()`, `fetch_hero_pick_stats()`,
  `fetch_quest_pick_stats()`, `fetch_trinket_pick_stats()`, `fetch_duos_hero_pick_stats()` —
  **premium**, richiedono un token. Il token va messo **solo tu** nella variabile d'ambiente
  `HSREPLAY_TOKEN` (o passato come `token=`), mai nel codice; senza token sollevano
  `HsReplayAuthError` con le istruzioni.

## Limiti noti

- La **mano** e lo stato di **freeze** non sono ancora letti dallo schermo.
- Il passo della griglia del board è calibrato con 1-4 minion; con 6-7 minion le posizioni possono essere sfasate (le cifre di attacco e vita si leggono comunque, i nomi potrebbero no).
- I dati delle comp sono quelli dell'ultimo export HSReplay (`_scraped` in `data/comps.json`): vanno aggiornati a ogni patch. I test usano copie fisse della Season 14 (`tests/fixtures/comps_season14.json`, `cards_season14.json`), così aggiornare i dati non li rompe.
- La stima di combattimento (`combat_sim.py`) è APPROSSIMATA: gestisce statistiche e keyword base (Scudo Divino, Provocazione, Veleno/Velenoso, Rinato, Raffica), ma non gli effetti delle singole carte (rantoli, evocazioni, grida di battaglia). Non è Bob's Buddy. Il board avversario si legge dal log a inizio combattimento.
- Un'app di terze parti sopra il gioco non è garantita dalle regole di Blizzard: nessun tap automatico, e un'automazione dei tap renderebbe reale il rischio di ban.

Piano e stato del lavoro Android: [`docs/ANDROID_PLAN.md`](docs/ANDROID_PLAN.md).
