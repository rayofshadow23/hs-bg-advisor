"""Finestra dei consigli per la modalita' PC (tkinter, nessuna dipendenza oltre a Pillow).

Due stili:
- finestra normale (--gui): sfondo scuro, si sbiadisce quando il mouse non c'e' sopra;
- overlay (--overlay): pannello scuro semitrasparente senza bordi, sopra il gioco. Si sposta trascinando la riga
  del titolo; tasto destro sul titolo per il menu (compatto, sezioni, opacita', chiudi).
Posizione e preferenze restano in ~/.hs_bg_advisor.json.

Passando con il mouse sul nome di una carta compare la sua illustrazione (data/card_art/<id>.jpg).
"""
import json
from pathlib import Path

import advisor

ROOT = Path(__file__).resolve().parent
SETTINGS = Path.home() / ".hs_bg_advisor.json"
ART_DIR = ROOT / "data" / "card_art"

WIDTH = 400
PANEL_BG = "#1b1d23"
FG, DIM, TITLE = "#F2F2F2", "#9AA0AA", "#FFD166"
ACTION_COLORS = {"BUY": "#7CFC9A", "UPGRADE": "#FFD166", "ROLL": "#8EC5FF", "FREEZE": "#9AE6FF",
                 "HOLD": "#C9B6FF", "SELL": "#FF9F80", "INFO": "#E0E0E0"}
TIER_COLORS = {"S": "#FF7B7B", "A": "#FFB86B", "B": "#FFE08A"}
CHIP_BG = "#262a33"          # riquadro dietro i nomi delle carte (zona per l'anteprima al passaggio del mouse)
CORE_FILL, ADDON_FILL = "#7CFC9A", "#FFE08A"          # carte della comp attiva evidenziate su shop/board/mano
CORE_CHIP, ADDON_CHIP = "#1f3a28", "#3a341f"
WIN_COLOR, TIE_COLOR, LOSS_COLOR = "#4CAF50", "#6b7280", "#E05555"
DEFAULTS = {"x": 40, "y": 120, "alpha": 0.88, "idle_alpha": 0.6, "compact": False,
            "show_comps": True, "show_cards": False, "max_comps": 8}


def load_settings():
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(SETTINGS.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s):
    try:
        SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
    except OSError:
        pass


class CardArt:
    """Illustrazioni per id e per nome (le carte delle comp hanno solo il nome)."""

    def __init__(self, card_db, size=170):
        self.size, self._cache, self.error = size, {}, None
        self.by_name = {}
        for c in card_db:      # a parita' di nome vince la carta del pool (che ha l'illustrazione)
            key = c["name"].lower()
            if c.get("type", "minion") == "minion" and (c.get("pool") or key not in self.by_name):
                self.by_name[key] = c["id"]

    def path(self, card_id=None, name=None):
        cid = card_id or self.by_name.get((name or "").lower())
        if not cid:
            return None
        cid = cid[:-2] if cid.endswith("_G") else cid
        p = ART_DIR / f"{cid}.jpg"
        return p if p.exists() else None

    def photo(self, card_id=None, name=None):
        p = self.path(card_id, name)
        if p is None:
            return None
        if p not in self._cache:
            try:
                from PIL import Image, ImageTk
                img = Image.open(p).convert("RGB").resize((self.size, self.size))
                self._cache[p] = ImageTk.PhotoImage(img)
            except Exception as e:  # noqa: BLE001 (Pillow assente o file rovinato: niente immagine)
                self.error = f"{type(e).__name__}: {e}"
                print(f"Anteprima carta non disponibile ({p.name}): {self.error}")
                self._cache[p] = None
        return self._cache[p]


class AdvisorWindow:
    def __init__(self, card_db, overlay=False, on_close=None):
        import tkinter as tk
        self.tk, self.overlay, self.on_close = tk, overlay, on_close
        self.cfg = load_settings()
        self.art = CardArt(card_db)
        self.state, self.tips, self.status = None, [], ""
        self.open_comp = None          # nome della comp aperta nel pannello
        self._drag = None
        self.hover_targets = {}        # tag dell'elemento -> (card_id, nome) per l'anteprima
        self._hovered = None

        self.root = root = tk.Tk()
        root.title("Hearthstone BG Advisor")
        root.attributes("-topmost", True)
        bg = PANEL_BG
        root.configure(bg=bg)
        if overlay:
            root.overrideredirect(True)          # niente barra del titolo: si sposta dalla riga "≡ HS BG Advisor"
        if not SETTINGS.exists():                # primo avvio: posizionati da solo in alto a destra
            self.auto_position(save=False)
        root.geometry(f"{WIDTH}x300+{self.cfg['x']}+{self.cfg['y']}")
        root.attributes("-alpha", self.cfg["alpha"])
        self.canvas = tk.Canvas(root, bg=bg, highlightthickness=0, width=WIDTH, height=300)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self.hide_art)

        self.tip_win = tk.Toplevel(root)
        self.tip_win.overrideredirect(True)
        self.tip_win.attributes("-topmost", True)
        self.tip_win.withdraw()
        self.tip_label = tk.Label(self.tip_win, bg="#000000", fg=FG, font=("Segoe UI", 9), compound="top")
        self.tip_label.pack()

        self.menu = tk.Menu(root, tearoff=0)
        self.menu.add_command(label="Compatto (solo consigli)", command=lambda: self._toggle("compact"))
        self.menu.add_command(label="Mostra/nascondi comp", command=lambda: self._toggle("show_comps"))
        self.menu.add_command(label="Mostra/nascondi shop, board e mano", command=lambda: self._toggle("show_cards"))
        self.menu.add_separator()
        self.menu.add_command(label="Piu' opaco", command=lambda: self._alpha(+0.1))
        self.menu.add_command(label="Piu' trasparente", command=lambda: self._alpha(-0.1))
        self.menu.add_separator()
        self.menu.add_command(label="Riposiziona (in alto a destra)", command=lambda: self.auto_position(save=True))
        self.menu.add_command(label="Chiudi", command=self.close)

        root.bind("<Enter>", lambda e: root.attributes("-alpha", self.cfg["alpha"]))
        root.bind("<Leave>", lambda e: self._fade(e))
        for key, fn in (("<plus>", lambda e: self._alpha(+0.1)), ("<minus>", lambda e: self._alpha(-0.1)),
                        ("<KP_Add>", lambda e: self._alpha(+0.1)), ("<KP_Subtract>", lambda e: self._alpha(-0.1)),
                        ("c", lambda e: self._toggle("compact")), ("<Escape>", lambda e: self.close())):
            root.bind(key, fn)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(400, lambda: root.attributes("-alpha", self.cfg["idle_alpha"]))

    # --- impostazioni -------------------------------------------------------------------------------
    def auto_position(self, save=True):
        """Mette l'overlay in alto a destra dello schermo (fuori dal centro del tavolo e dalla fascia tribu')."""
        try:
            sw = self.root.winfo_screenwidth()
        except Exception:  # noqa: BLE001 (schermo non disponibile nei test)
            sw = 1920
        self.cfg["x"] = max(0, sw - WIDTH - 24)
        self.cfg["y"] = 90
        if save:
            self.root.geometry(f"+{self.cfg['x']}+{self.cfg['y']}")
            save_settings(self.cfg)

    def _toggle(self, key):
        self.cfg[key] = not self.cfg[key]
        save_settings(self.cfg)
        self.redraw()

    def _alpha(self, delta):
        self.cfg["alpha"] = round(min(1.0, max(0.3, self.cfg["alpha"] + delta)), 2)
        self.cfg["idle_alpha"] = round(min(self.cfg["alpha"], max(0.2, self.cfg["idle_alpha"] + delta)), 2)
        self.root.attributes("-alpha", self.cfg["alpha"])
        save_settings(self.cfg)

    def _fade(self, event):
        # <Leave> arriva anche passando a un widget figlio: sbiadisci solo se il mouse e' davvero fuori
        x, y = self.root.winfo_pointerxy()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        if not (rx <= x < rx + self.root.winfo_width() and ry <= y < ry + self.root.winfo_height()):
            self.root.attributes("-alpha", self.cfg["idle_alpha"])
            self.hide_art()

    def close(self):
        self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        save_settings(self.cfg)
        if self.on_close:
            self.on_close()
        self.root.destroy()

    # --- trascinamento e menu ---------------------------------------------------------------------
    def _drag_start(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _drag_move(self, e):
        if self._drag:
            self.root.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _drag_end(self, e):
        self._drag = None
        self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        save_settings(self.cfg)

    # --- illustrazioni al passaggio del mouse -----------------------------------------------------------
    def _on_motion(self, e):
        """Cerca sotto il mouse un elemento con anteprima. Si guarda un quadratino attorno al puntatore invece
        di aspettare <Enter> sul singolo testo: in overlay il mouse "vede" solo i pixel disegnati."""
        target = None
        for item in reversed(self.canvas.find_overlapping(e.x - 2, e.y - 2, e.x + 2, e.y + 2)):
            target = next((t for t in self.canvas.gettags(item) if t in self.hover_targets), None)
            if target:
                break
        if target == self._hovered:
            if target:
                self.tip_win.geometry(f"+{e.x_root + 18}+{e.y_root + 12}")
            return
        self._hovered = target
        if target:
            self.show_art(e, *self.hover_targets[target])
        else:
            self.hide_art()

    def show_art(self, e, card_id=None, name=None):
        photo = self.art.photo(card_id, name)
        if photo is not None:
            self.tip_label.config(image=photo, text="")
        else:
            why = self.art.error if self.art.path(card_id, name) else "nessuna illustrazione per questa carta"
            self.tip_label.config(image="", text=f"{name}\n({why})")
        self.tip_label.image = photo
        self.tip_win.geometry(f"+{e.x_root + 18}+{e.y_root + 12}")
        self.tip_win.deiconify()
        self.tip_win.lift()

    def hide_art(self, e=None):
        self._hovered = None
        self.tip_win.withdraw()

    # --- disegno ----------------------------------------------------------------------------------
    def _text(self, x, y, text, fill=FG, size=10, bold=False, tag=None, width=None):
        """Testo a capo sulla larghezza del pannello; ritorna la y della riga dopo."""
        font = ("Segoe UI", size, "bold" if bold else "normal")
        width = width or (WIDTH - x - 8)
        tags = (tag,) if tag else ()
        item = self.canvas.create_text(x, y, text=text, anchor="nw", fill=fill, font=font, width=width, tags=tags)
        box = self.canvas.bbox(item)
        return (box[3] if box else y + size * 2) + 2

    def _card_row(self, x, y, label, tag, card_id=None, name=None, fill=FG, size=10, chip=CHIP_BG):
        """Riga con il nome di una carta: riquadro dietro (bersaglio per il mouse) e anteprima al passaggio."""
        top = y
        y = self._text(x + 4, y + 1, label, fill=fill, size=size, tag=tag)
        rect = self.canvas.create_rectangle(x, top, WIDTH - 8, y, fill=chip, outline="", tags=(tag,))
        self.canvas.tag_lower(rect)
        self.hover_targets[tag] = (card_id, name)
        return y + 1

    def _role_of(self, name):
        """'core', 'add-on' o None: ruolo di una carta nella comp attiva (quella aperta o quella rilevata)."""
        if not self._active_core and not self._active_addons:
            return None
        n = (name or "").lower()
        if n in self._active_core:
            return "core"
        if n in self._active_addons:
            return "add-on"
        return None

    def update(self, state, tips, status=""):
        self.state, self.tips, self.status = state, tips, status
        self.redraw()

    def _resolve_active_comp(self):
        """Comp su cui evidenziare le carte: quella aperta col clic, altrimenti quella rilevata dal board.
        Imposta self._active_name/_active_core/_active_addons, usati da _role_of e _comps."""
        self._active_core, self._active_addons, self._active_name = set(), set(), None
        st = self.state
        if st is None or st.phase not in ("recruit", "combat"):
            return
        name = self.open_comp
        if name is None:
            commit = advisor.commitment(st)
            if commit["comp"]:
                name = commit["comp"]["name"]       # la comp che l'advisor ha capito dal board
        if not name:
            return
        comp = next((c for c in advisor.COMPS if c["name"] == name), None)
        if comp is None:
            return
        self._active_name = name
        self._active_core = {x["name"].lower() for x in comp["core"]}
        self._active_addons = {x["name"].lower() for x in comp["addons"]} - self._active_core

    def redraw(self):
        from pc_app import describe
        c, st = self.canvas, self.state
        c.delete("all")
        self.hover_targets = {}
        self._resolve_active_comp()
        self.hide_art()
        y = 6
        # riga del titolo: si trascina per spostare, tasto destro per il menu
        y = self._text(8, y, "≡ HS BG Advisor", fill=DIM, size=8, tag="handle")
        c.tag_bind("handle", "<ButtonPress-1>", self._drag_start)
        c.tag_bind("handle", "<B1-Motion>", self._drag_move)
        c.tag_bind("handle", "<ButtonRelease-1>", self._drag_end)
        c.tag_bind("handle", "<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        y = self._text(8, y, describe(st), fill=TITLE, size=11, bold=True)
        if st is not None and st.phase == "combat":
            y = self._combat_bar(y + 2)
        for t in self.tips:
            y = self._text(8, y + 1, "• " + t.text, fill=ACTION_COLORS.get(t.action, FG))

        in_game = st is not None and st.phase in ("recruit", "combat")
        if in_game and self.cfg["show_comps"] and not self.cfg["compact"]:
            y = self._comps(y + 8)
        if st is not None and st.phase == "combat" and st.enemy_board and not self.cfg["compact"]:
            y = self._cards(y + 8, "Board avversario", st.enemy_board)
        if in_game and self.cfg["show_cards"] and not self.cfg["compact"]:
            if st.phase == "recruit":
                y = self._cards(y + 8, "Shop", st.shop)
            y = self._cards(y + 6, "Board", st.board)
            y = self._cards(y + 6, "Mano", st.hand)
        if self.status and not self.overlay:
            y = self._text(8, y + 8, self.status, fill=DIM, size=7)
        h = max(60, int(y) + 8)
        c.config(height=h)
        self.root.geometry(f"{WIDTH}x{h}")

    def _combat_bar(self, y):
        """Barra vittoria/pari/sconfitta della stima di combattimento. Ritorna la y dopo la barra."""
        from pc_app import combat_estimate
        est = combat_estimate(self.state)
        if est is None:
            return y
        x0, x1, h = 8, WIDTH - 8, 18
        w = x1 - x0
        segs = [(est.win_pct, WIN_COLOR), (est.tie_pct, TIE_COLOR), (est.loss_pct, LOSS_COLOR)]
        cx = x0
        for pct, color in segs:
            seg_w = w * pct / 100.0
            if seg_w > 0:
                self.canvas.create_rectangle(cx, y, cx + seg_w, y + h, fill=color, outline="")
                if seg_w > 26:
                    self.canvas.create_text(cx + seg_w / 2, y + h / 2, text=f"{pct:.0f}%",
                                            fill="#0b0b0b", font=("Segoe UI", 9, "bold"))
            cx += seg_w
        y += h + 2
        verdict = ("Vinci" if est.win_pct >= 55 else "Perdi" if est.loss_pct >= 55 else "Incerto")
        dmg = ""
        if est.loss_pct >= 20 and est.avg_damage_taken >= 1:
            dmg = f" · se perdi ~{est.avg_damage_taken:.0f} danni"
        return self._text(8, y, f"{verdict} (stima approssimata){dmg}", fill=DIM, size=8)

    def _cards(self, y, title, cards):
        y = self._text(8, y, title, fill=DIM, size=9, bold=True)
        if not cards:
            return self._text(14, y, "-", fill=DIM)
        for i, m in enumerate(cards):
            tag = f"card_{title}_{i}"
            label = m.name if m.is_spell else f"{m.name}  {m.attack}/{m.health}"
            role = self._role_of(m.name)
            fill = CORE_FILL if role == "core" else ADDON_FILL if role == "add-on" else FG
            chip = CORE_CHIP if role == "core" else ADDON_CHIP if role == "add-on" else CHIP_BG
            y = self._card_row(14, y, label, tag, m.card_id, m.name, fill=fill, chip=chip)
        return y

    def _comps(self, y):
        rows = [r for r in advisor.comp_overview(self.state) if r["available"] is not False]
        lobby = ", ".join(self.state.lobby_tribes) if self.state.lobby_tribes else "in arrivo"
        y = self._text(8, y, f"Comp HSReplay  (tribu': {lobby})", fill=DIM, size=9, bold=True)
        # la comp da espandere: quella aperta col clic, altrimenti quella rilevata dal board
        expanded = self.open_comp or self._active_name
        for i, r in enumerate(rows[: self.cfg["max_comps"]]):
            comp = r["comp"]
            tag = f"comp_{i}"
            have = f"  {r['core_have']}/{r['core_total']} core" if r["core_have"] else ""
            detected = comp["name"] == self._active_name and self.open_comp is None
            arrow = "▾" if expanded == comp["name"] else "▸"
            label = f"{arrow} {r['tier_label']}  {comp['name']}{have}"
            if detected:
                label += "  ← la tua comp"
            y = self._text(14, y, label, fill=TIER_COLORS.get(r["tier_label"], FG),
                           bold=bool(r["core_have"]) or detected, tag=tag)
            self.canvas.tag_bind(tag, "<Button-1>", lambda e, n=comp["name"]: self._open(n))
            if expanded == comp["name"]:
                y = self._comp_detail(y, comp)
        return y

    def _open(self, name):
        self.open_comp = None if self.open_comp == name else name
        self.redraw()

    def _comp_detail(self, y, comp):
        mine = {m.name.lower() for m in self.state.board} | {m.name.lower() for m in self.state.hand}
        for title, cards in (("Core", comp["core"]), ("Add-on", comp["addons"])):
            if not cards:
                continue
            y = self._text(26, y, title, fill=DIM, size=8, bold=True)
            for j, card in enumerate(cards):
                tag = f"cc_{title}_{j}"
                ok = card["name"].lower() in mine
                y = self._card_row(32, y, f"{'✓ ' if ok else ''}{card['name']}  (T{card['tavern_tier']})", tag,
                                   name=card["name"], fill="#7CFC9A" if ok else FG, size=9)
        for title, key in (("Quando", "commit"), ("Strategia", "strategy")):
            if comp.get(key):
                y = self._text(26, y, f"{title}: {comp[key]}", fill=DIM, size=8)
        return y + 4
