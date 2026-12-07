"""Modalita' PC: consigli dal Power.log di Hearthstone, senza telefono, adb ne' visione.

    python main.py --log               # terminale; segue il log della sessione di Hearthstone in corso
    python main.py --log --gui         # finestra sempre in primo piano da tenere accanto al gioco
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

ACTION_COLORS = {"BUY": "#7CFC9A", "UPGRADE": "#FFD166", "ROLL": "#8EC5FF", "FREEZE": "#9AE6FF",
                 "HOLD": "#C9B6FF", "INFO": "#D0D0D0"}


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


def advise(st):
    return advisor.structured_advise(st) if st is not None and st.phase == "recruit" else []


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


# --- finestra ------------------------------------------------------------------------------------------
def run_gui(logs_dir, server=None, interval_ms=300):
    import tkinter as tk

    parser, follower = PowerLogParser(load_card_db()), LogFollower(logs_dir)
    bg, fg, dim = "#1b1d23", "#ECECEC", "#8A8F98"

    root = tk.Tk()
    root.title("Hearthstone BG Advisor")
    root.configure(bg=bg)
    root.geometry("420x560")
    root.attributes("-topmost", True)

    header = tk.Label(root, bg=bg, fg="#FFD166", font=("Segoe UI", 11, "bold"), anchor="w", justify="left",
                      wraplength=400)
    header.pack(fill="x", padx=10, pady=(10, 4))
    tips_box = tk.Frame(root, bg=bg)
    tips_box.pack(fill="x", padx=10)
    sections = {}
    for title in ("Shop", "Board", "Mano"):
        tk.Label(root, text=title, bg=bg, fg=dim, font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=10, pady=(10, 0))
        lbl = tk.Label(root, bg=bg, fg=fg, font=("Segoe UI", 10), anchor="w", justify="left", wraplength=400)
        lbl.pack(fill="x", padx=10)
        sections[title] = lbl
    status = tk.Label(root, bg=bg, fg=dim, font=("Segoe UI", 8), anchor="w")
    status.pack(side="bottom", fill="x", padx=10, pady=6)

    def lines_of(ms):
        return "\n".join(m.name if m.is_spell else f"{m.name}  {m.attack}/{m.health}" for m in ms) or "-"

    last, first = [object()], [True]

    def render(st, tips):
        header.config(text=describe(st))
        for w in tips_box.winfo_children():
            w.destroy()
        for t in tips:
            tk.Label(tips_box, text="• " + t.text, bg=bg, fg=ACTION_COLORS.get(t.action, fg), font=("Segoe UI", 10),
                     anchor="w", justify="left", wraplength=400).pack(fill="x", pady=1)
        in_game = st is not None and st.phase in ("recruit", "combat")
        sections["Shop"].config(text=lines_of(st.shop) if in_game and st.phase == "recruit" else "-")
        sections["Board"].config(text=lines_of(st.board) if in_game else "-")
        sections["Mano"].config(text=lines_of(st.hand) if in_game else "-")

    def tick():
        try:
            lines, new_file = follower.poll()
        except OSError as e:
            status.config(text=f"Errore di lettura: {e}")
            root.after(1000, tick)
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
                render(st, tips)
                last[0] = k
        status.config(text=f"Log: {follower.path}" if follower.path else f"Nessun Power.log in {logs_dir}")
        root.after(interval_ms, tick)

    render(None, [])
    root.after(50, tick)
    root.mainloop()


def run(log_arg, gui=False, do_replay=False, server=None):
    target = Path(log_arg) if log_arg else DEFAULT_LOGS_DIR
    if do_replay:
        if not target.is_file():
            raise SystemExit("--replay richiede il percorso di un file Power.log (anche .gz)")
        return replay(target)
    if not target.exists():
        raise SystemExit(f"Cartella dei log non trovata: {target}\n"
                         "Indica quella giusta con --log <cartella Logs di Hearthstone> "
                         "(oppure la variabile d'ambiente HS_LOGS_DIR).")
    if target.is_dir() and latest_power_log(target) is None:
        print(f"Nessun Power.log in {target}: avvia Hearthstone (con il log [Power] attivo), lo aspetto.")
    if gui:
        run_gui(target, server)
    else:
        run_terminal(target, server)
