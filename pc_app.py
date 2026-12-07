"""Modalita' PC: consigli dal Power.log di Hearthstone, senza telefono, adb ne' visione.

    python main.py --log               # terminale; segue il log della sessione di Hearthstone in corso
    python main.py --log --gui         # finestra sempre in primo piano da tenere accanto al gioco
    python main.py --log --overlay     # overlay trasparente sopra il gioco (trascina il titolo, tasto destro = menu)
    python main.py --log FILE --replay # rigioca un Power.log salvato (anche .gz), un reclutamento alla volta

Hearthstone deve avere il log [Power] attivo (vedi log_reader.py); i nomi delle carte vengono da cards.json.
"""
import gzip
import json
import time
from pathlib import Path

import advisor
from log_reader import DEFAULT_LOGS_DIR, LogFollower, PowerLogParser, latest_power_log

ROOT = Path(__file__).resolve().parent

def load_card_db():
    path = ROOT / "cards.json"
    if not path.exists():
        print("cards.json mancante: le carte avranno il nome del log (esegui tools/build_card_db.py)")
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _cards(ms):
    return ", ".join(m.name if m.is_spell else f"{m.name} {m.attack}/{m.health}" for m in ms) or "-"


def describe(st):
    """Riga di intestazione dello stato."""
    if st is None:
        return "In attesa di una partita di Battlegrounds..."
    if st.phase == "menu":
        return "Scelta dell'eroe"
    frozen = " | congelato" if st.frozen else ""
    up = f" (upgrade {st.upgrade_cost})" if st.upgrade_cost is not None else ""
    return (f"Turno {st.turn} | {'acquisto' if st.phase == 'recruit' else 'combattimento'} | "
            f"oro {st.gold}/{st.max_gold} | taverna {st.tavern_tier}{up} | vita {st.hero_health}+{st.hero_armor}{frozen}")


def print_state(st, tips):
    print("\n" + describe(st))
    if st is None or st.phase == "menu":
        return
    if st.phase == "recruit":
        print("  shop :", _cards(st.shop))
    print("  board:", _cards(st.board))
    print("  mano :", _cards(st.hand))
    for t in tips:
        print("  >", t.text)


_combat_cache = {}


def combat_estimate(st):
    """Stima approssimata vittoria/pari/sconfitta dal board avversario letto in combattimento. None se non disponibile."""
    if st is None or st.phase != "combat" or not st.enemy_board:
        return None
    from combat_sim import from_minions, simulate
    mine, enemy = from_minions(st.board), from_minions(st.enemy_board)
    if not mine and not enemy:
        return None
    key = (st.turn, tuple((m.name, m.attack, m.health, tuple(sorted(m.keywords))) for m in st.board + st.enemy_board))
    if key not in _combat_cache:
        _combat_cache.clear()
        _combat_cache[key] = simulate(mine, enemy, runs=800, tavern_tier=st.tavern_tier or 0, seed=st.turn)
    return _combat_cache[key]


def advise(st):
    if st is None:
        return []
    if st.phase == "recruit":
        return advisor.structured_advise(st)
    if st.phase == "combat":
        from advisor import Tip
        est = combat_estimate(st)
        if est is None:
            return [Tip(text="Combattimento: board avversario non ancora letto.", action="INFO")]
        act = "BUY" if est.win_pct >= 55 else ("SELL" if est.loss_pct >= 55 else "INFO")
        tips = [Tip(text="Stima (approssimata, solo statistiche e keyword base): " + est.headline(), action=act)]
        if est.avg_damage_taken >= 1 and est.loss_pct >= 20:
            tips.append(Tip(text=f"Se perdi, circa {est.avg_damage_taken:.0f} danni.", action="INFO"))
        return tips
    return []


def _key(st, tips):
    if st is None:
        return None
    return (describe(st), _cards(st.shop), _cards(st.board), _cards(st.hand), tuple(t.text for t in tips))


# --- terminale -----------------------------------------------------------------------------------------
def run_terminal(logs_dir, server=None):
    parser, follower = PowerLogParser(load_card_db()), LogFollower(logs_dir)
    print(f"Leggo i log di Hearthstone da {logs_dir} (Ctrl+C per uscire)")
    last = object()
    for lines, new_file in follower.follow():
        if new_file:
            print(f"File di log: {follower.path}")
            parser.reset()
        for line in lines:
            parser.feed(line)
        if not lines and not new_file:
            continue
        st = parser.state()
        tips = advise(st)
        if server and st is not None:
            server.publish(st, tips)
        k = _key(st, tips)
        if k != last:
            print_state(st, tips)
            last = k


def replay(path, delay=1.5):
    """Rigioca un Power.log salvato fermandosi all'inizio di ogni reclutamento."""
    parser = PowerLogParser(load_card_db())
    opener = gzip.open if str(path).endswith(".gz") else open
    seen = set()
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            parser.feed(line)
            if "CREATE_GAME" in line:
                seen.clear()
            if "GameEntity tag=STEP value=MAIN_ACTION" in line:
                st = parser.state()
                if st and st.phase == "recruit" and st.turn not in seen:
                    seen.add(st.turn)
                    print_state(st, advise(st))
                    time.sleep(delay)
    print("\nFine del log.")


# --- finestra / overlay ---------------------------------------------------------------------------------
def run_gui(logs_dir, server=None, overlay=False, interval_ms=300):
    from overlay_window import AdvisorWindow

    db = load_card_db()
    parser, follower = PowerLogParser(db), LogFollower(logs_dir)
    win = AdvisorWindow(db, overlay=overlay)
    last, first = [object()], [True]

    def tick():
        try:
            lines, new_file = follower.poll()
        except OSError as e:
            win.update(None, [], f"Errore di lettura: {e}")
            win.root.after(1000, tick)
            return
        if new_file:
            parser.reset()
        for line in lines:
            parser.feed(line)
        if lines or new_file or first[0]:
            first[0] = False
            st = parser.state()
            tips = advise(st)
            if server and st is not None:
                server.publish(st, tips)
            k = _key(st, tips)
            if k != last[0]:
                status = f"Log: {follower.path}" if follower.path else f"Nessun Power.log in {logs_dir}"
                win.update(st, tips, status)
                last[0] = k
        win.root.after(interval_ms, tick)

    win.update(None, [], "")
    win.root.after(50, tick)
    win.root.mainloop()


def refresh_comps():
    """Comp HSReplay aggiornate dall'API, al massimo una volta al giorno; se la rete non va si usano quelle salvate."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import update_comps
        msg = update_comps.update(force=False)
    except Exception as e:  # noqa: BLE001
        print(f"Comp HSReplay non aggiornate ({e}): uso quelle salvate in data/comps.json")
        return
    if msg:
        print(msg)
        advisor.COMPS = advisor.load_comps()


def run(log_arg, gui=False, do_replay=False, server=None, overlay=False, update=True):
    target = Path(log_arg) if log_arg else DEFAULT_LOGS_DIR
    if do_replay:
        if not target.is_file():
            raise SystemExit("--replay richiede il percorso di un file Power.log (anche .gz)")
        return replay(target)
    if not target.exists():
        raise SystemExit(f"Cartella dei log non trovata: {target}\n"
                         "Indica quella giusta con --log <cartella Logs di Hearthstone> "
                         "(oppure la variabile d'ambiente HS_LOGS_DIR).")
    if update:
        refresh_comps()
    if target.is_dir() and latest_power_log(target) is None:
        print(f"Nessun Power.log in {target}: avvia Hearthstone (con il log [Power] attivo), lo aspetto.")
    if gui or overlay:
        run_gui(target, server, overlay=overlay)
    else:
        run_terminal(target, server)
