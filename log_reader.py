"""Stato di gioco letto dal Power.log di Hearthstone (modalita' PC, senza telefono ne' visione).

Hearthstone scrive nel Power.log ogni cambiamento della partita: ogni oggetto (eroe, minion, carta in mano,
pulsanti di Bob) e' un'entita' con dei tag (ZONE, CONTROLLER, ATK, HEALTH, ...). Qui si ricostruiscono le
entita' riga per riga e se ne ricava lo stesso GameState prodotto dalla visione, cosi' advisor.py resta uguale.

Si leggono solo le righe "GameState.DebugPrintPower()" (lo stato inviato dal server); le righe
"PowerTaskList" sono le stesse informazioni rielaborate dal client per le animazioni.

Il log va abilitato in %LOCALAPPDATA%\\Blizzard\\Hearthstone\\log.config con la sezione [Power]
(LogLevel=1, FilePrinting=True, Verbose=True). I file sono in <installazione>\\Logs\\Hearthstone_<data>\\.

Uso come modulo:
    p = PowerLogParser(card_db)       # card_db: lista di cards.json (per i nomi inglesi)
    for line in open("Power.log", encoding="utf-8", errors="replace"):
        p.feed(line)
    st = p.state()                    # GameState oppure None fuori da una partita Battlegrounds
"""
import os
import re
import time
from pathlib import Path

from state import GameState, Minion

DEFAULT_LOGS_DIR = Path(os.environ.get("HS_LOGS_DIR", r"C:\Program Files (x86)\Hearthstone\Logs"))

_RE_GS = re.compile(r"^D [\d:.]+ GameState\.DebugPrintPower\(\) - (.*)$")
_RE_GAME = re.compile(r"GameState\.DebugPrintGame\(\) - (\w+)=(.*)$")
_RE_REF = re.compile(r"^\[entityName=(.*) id=(\d+) zone=\S* zonePos=-?\d+ cardId=(\S*) player=(\d+)\]$")
_RE_TAG = re.compile(r"^tag=(\S+) value=(.*)$")
_RE_PLAYER = re.compile(r"^Player EntityID=(\d+) PlayerID=(\d+) GameAccountId=\[hi=(\d+) lo=(\d+)\]")
_RE_FULL = re.compile(r"^FULL_ENTITY - Creating ID=(\d+) CardID=(\S*)")
_RE_UPDATE = re.compile(r"^(?:SHOW_ENTITY|CHANGE_ENTITY) - Updating Entity=(.*) CardID=(\S*)$")
_RE_HIDE = re.compile(r"^HIDE_ENTITY - Entity=(.*) tag=(\S+) value=(\S*)")
_RE_CHANGE = re.compile(r"^TAG_CHANGE Entity=(.*) tag=(\S+) value=(\S*)")

CARD_TYPES = ("MINION", "BATTLEGROUND_SPELL")
KEYWORDS = ("DIVINE_SHIELD", "TAUNT", "POISONOUS", "VENOMOUS", "REBORN", "WINDFURY", "MEGA_WINDFURY", "STEALTH")
# valori di CARDRACE nel log -> nome della tribu' come in cards.json/comp
RACE_NAMES = {"MECHANICAL": "Mech", "PET": "Beast", "QUILBOAR": "Quilboar"}
NOT_TRIBES = {"", "INVALID", "BLANK", "ALL", "NONE"}
LOBBY_TRIBES = 5          # tribu' in una partita di Battlegrounds


class Entity:
    __slots__ = ("id", "card_id", "name", "tags")

    def __init__(self, eid):
        self.id, self.card_id, self.name, self.tags = eid, "", "", {}

    def tag(self, key, default=None):
        return self.tags.get(key, default)

    def num(self, key, default=0):
        v = self.tags.get(key)
        try:
            return int(v)
        except (TypeError, ValueError):
            return default


def _tribe_name(race):
    race = (race or "").upper()
    if race in NOT_TRIBES:
        return ""
    return RACE_NAMES.get(race, race.title())


class PowerLogParser:
    """Ricostruisce le entita' della partita in corso. Una nuova partita (CREATE_GAME) azzera tutto."""

    def __init__(self, card_db=None):
        self.names = {}
        for c in card_db or []:
            self.names[c["id"]] = c
        self.reset()

    def reset(self):
        self.entities = {}
        self.game_type = None
        self.game_entity = None
        self.local_player = None     # entity id del giocatore locale
        self.local_pid = None        # PlayerID (valore del tag CONTROLLER) del giocatore locale
        self.combat_snapshot = None  # (mio board, board avversario) congelati a inizio combattimento
        self._in_combat = False      # fra l'inizio e la fine della fase di combattimento
        self._combat_locked = False  # True dopo il primo attacco: lo snapshot e' definitivo
        self.other_player = None     # entity id dell'altro giocatore: Bob in reclutamento, l'avversario in combattimento
        self.other_pid = None
        self._players = {}           # nome (BattleTag) -> entity id
        self._cur = None             # entita' a cui appartengono le righe "tag=... value=..." che seguono
        self.game_over = False

    # --- parsing ---------------------------------------------------------------------------------------
    def feed(self, line):
        m = _RE_GS.match(line)
        if not m:
            g = _RE_GAME.search(line)
            if g:
                self._game_info(g.group(1), g.group(2).strip())
            return
        body = m.group(1).strip()

        t = _RE_TAG.match(body)
        if t:
            if self._cur is not None:
                self._set(self._cur, t.group(1), t.group(2).strip())
            return
        self._cur = None

        if body == "CREATE_GAME":
            self.reset()
            return
        if body.startswith("GameEntity EntityID="):
            self.game_entity = self._cur = int(body.split("=", 1)[1])
            self._ent(self._cur)
            return
        p = _RE_PLAYER.match(body)
        if p:
            eid, pid, hi = int(p.group(1)), int(p.group(2)), int(p.group(3))
            self._ent(eid)
            self._cur = eid
            if hi != 0:     # Bob (e i giocatori controllati dal server) ha GameAccountId=[hi=0 lo=0]
                self.local_player, self.local_pid = eid, pid
            else:
                self.other_player, self.other_pid = eid, pid
            return
        f = _RE_FULL.match(body)
        if f:
            self._cur = int(f.group(1))
            self._ent(self._cur).card_id = f.group(2)
            return
        u = _RE_UPDATE.match(body)
        if u:
            eid = self._resolve(u.group(1))
            if eid is not None:
                self._cur = eid
                self._ent(eid).card_id = u.group(2)
            return
        h = _RE_HIDE.match(body)
        if h:
            eid = self._resolve(h.group(1))
            if eid is not None:
                self._set(eid, h.group(2), h.group(3))
            return
        c = _RE_CHANGE.match(body)
        if c:
            eid = self._resolve(c.group(1))
            if eid is not None:
                self._set(eid, c.group(2), c.group(3))
                if self._in_combat and not self._combat_locked:
                    if c.group(2) == "ATTACKING" and c.group(3) == "1":
                        self._combat_locked = True      # il combattimento e' iniziato: fissa la formazione
                    elif c.group(2) in ("ZONE", "ZONE_POSITION"):
                        self._refresh_combat_boards()
                if eid == self.game_entity:
                    if c.group(2) == "STEP" and c.group(3) == "FINAL_GAMEOVER":
                        self.game_over = True
                    elif c.group(2) == "BACON_IN_COMBAT_PHASE":
                        self._on_combat_phase(c.group(3) == "1")

    def _game_info(self, key, value):
        if key == "GameType":
            self.game_type = value
        elif key == "PlayerID":
            # "PlayerID=7, PlayerName=rayofshadow#2231": il nome serve a risolvere TAG_CHANGE Entity=<nome>
            pid, _, name = value.partition(", PlayerName=")
            self._players[name.strip()] = int(pid)

    def _on_combat_phase(self, in_combat):
        # mio board: congelato a inizio combattimento (prima degli attacchi). Board avversario: catturato appena
        # compare, perche' il gioco lo trasmette subito DOPO il segnale di combattimento, non insieme.
        self._in_combat = in_combat
        if in_combat:
            self._combat_locked = False
            self._refresh_combat_boards()
        else:
            self.combat_snapshot = None

    def _board(self, controller):
        return [self._minion(e) for e in self._cards(controller, "PLAY") if e.tag("CARDTYPE") == "MINION"]

    def _refresh_combat_boards(self):
        # i due board si trasmettono riga per riga dopo il segnale di combattimento: li si riaggiorna finche'
        # non parte il primo attacco (_combat_locked), cosi' si cattura la formazione iniziale completa.
        if self._in_combat and not self._combat_locked and self.local_pid is not None:
            enemy = self._board(self.other_pid) if self.other_pid is not None else []
            self.combat_snapshot = (self._board(self.local_pid), enemy)

    def _ent(self, eid):
        e = self.entities.get(eid)
        if e is None:
            e = self.entities[eid] = Entity(eid)
        return e

    def _set(self, eid, key, value):
        self._ent(eid).tags[key] = value

    def _resolve(self, ref):
        """Entity=... puo' essere un id, [entityName=... id=N ...], GameEntity o il nome di un giocatore."""
        ref = ref.strip()
        if ref.isdigit():
            return int(ref)
        r = _RE_REF.match(ref)
        if r:
            e = self._ent(int(r.group(2)))
            e.name = r.group(1)
            if not e.card_id:
                e.card_id = r.group(3)
            return e.id
        if ref == "GameEntity":
            return self.game_entity
        pid = self._players.get(ref)
        if pid is not None and pid == self.local_pid:
            return self.local_player
        # Bob e gli avversari compaiono con nomi diversi nel corso della partita ("Barista Bob", BattleTag...)
        return self.other_player

    # --- stato ---------------------------------------------------------------------------------------
    def lobby_tribes(self):
        """Tribu' della partita, ricavate dai minion del pool visti (shop di Bob e board degli avversari):
        il pool contiene solo le 5 tribu' della lobby. Con pochi minion visti l'elenco e' parziale."""
        count = {}
        for e in self.entities.values():
            if e.tag("IS_BACON_POOL_MINION") == "1" and e.tag("CARDTYPE") == "MINION":
                t = _tribe_name(e.tag("CARDRACE"))
                if t:
                    count[t] = count.get(t, 0) + 1
        ranked = sorted(count, key=lambda t: -count[t])
        return sorted(ranked[:LOBBY_TRIBES])

    @property
    def is_battlegrounds(self):
        return bool(self.game_type) and "BATTLEGROUNDS" in self.game_type

    @property
    def raw_turn(self):
        g = self.entities.get(self.game_entity)
        return g.num("TURN") if g else 0

    def _cards(self, controller, zone):
        out = [e for e in self.entities.values()
               if e.tag("CONTROLLER") == str(controller) and e.tag("ZONE") == zone
               and e.tag("CARDTYPE") in CARD_TYPES]
        return sorted(out, key=lambda e: (e.num("ZONE_POSITION"), e.id))

    def _minion(self, e):
        base = e.card_id[:-2] if e.card_id.endswith("_G") else e.card_id
        card = self.names.get(e.card_id) or self.names.get(base) or {}
        name = card.get("name") or e.name or e.card_id or "?"
        if e.tag("CARDTYPE") == "BATTLEGROUND_SPELL":
            return Minion(name, e.num("TECH_LEVEL"), "", is_spell=True, card_id=base)
        tribe = _tribe_name(e.tag("CARDRACE")) or card.get("tribe", "")
        kw = {k for k in KEYWORDS if e.tag(k) == "1"}
        return Minion(name, e.num("TECH_LEVEL") or card.get("tier", 0), tribe,
                      e.num("ATK"), e.num("HEALTH") - e.num("DAMAGE"), card_id=base, keywords=kw)

    def state(self):
        """GameState della partita Battlegrounds in corso, None se non c'e'."""
        if not self.is_battlegrounds or self.local_player is None or self.game_over:
            return None
        player = self.entities[self.local_player]
        turn = self.raw_turn
        st = GameState()
        if turn <= 0:
            st.phase = "menu"           # scelta dell'eroe
            return st
        # TURN conta reclutamento e combattimento separatamente: 1=acquisto, 2=combattimento, 3=acquisto...
        st.phase = "recruit" if turn % 2 == 1 else "combat"
        st.turn = (turn + 1) // 2

        resources = player.num("RESOURCES")
        st.max_gold = resources
        st.gold = max(0, resources - player.num("RESOURCES_USED") + player.num("TEMP_RESOURCES"))

        hero = max((e for e in self.entities.values()
                    if e.tag("CARDTYPE") == "HERO" and e.tag("ZONE") == "PLAY"
                    and e.tag("CONTROLLER") == str(self.local_pid)), key=lambda e: e.id, default=None)
        if hero is not None:
            st.hero_health = hero.num("HEALTH") - hero.num("DAMAGE")
            st.hero_armor = hero.num("ARMOR")
        st.tavern_tier = player.num("PLAYER_TECH_LEVEL") or (hero.num("PLAYER_TECH_LEVEL") if hero else 0) or None

        button = max((e for e in self.entities.values()
                      if e.card_id.startswith("TB_BaconShopTechUp") and e.tag("ZONE") == "PLAY"
                      and e.tag("CONTROLLER") == str(self.local_pid)), key=lambda e: e.id, default=None)
        st.upgrade_cost = button.num("COST") if button is not None else None

        st.board = [self._minion(e) for e in self._cards(self.local_pid, "PLAY") if e.tag("CARDTYPE") == "MINION"]
        st.hand = [self._minion(e) for e in self._cards(self.local_pid, "HAND")]
        st.lobby_tribes = self.lobby_tribes()
        g = self.entities.get(self.game_entity)
        # Timewarped Tavern: attiva nei turni (round) in cui il gioco segnala l'alt tavern in corso
        st.timewarped = bool(g and g.tag("BACON_ALT_TAVERN_IN_PROGRESS") == "1")
        if st.phase == "combat" and self.combat_snapshot:
            st.board, st.enemy_board = self.combat_snapshot
            return st
        if st.phase == "recruit" and self.other_pid is not None:
            shop = self._cards(self.other_pid, "PLAY")
            st.shop = [self._minion(e) for e in shop]
            st.frozen = any(e.num("FROZEN") for e in shop) if shop else None
        return st


# --- lettura continua del file ---------------------------------------------------------------------------
def latest_power_log(logs_dir=DEFAULT_LOGS_DIR):
    """Power.log della sessione di Hearthstone piu' recente (una cartella Hearthstone_<data> per avvio)."""
    logs_dir = Path(logs_dir)
    if logs_dir.is_file():
        return logs_dir
    sessions = sorted(logs_dir.glob("Hearthstone_*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for s in sessions:
        if (s / "Power.log").exists():
            return s / "Power.log"
    flat = logs_dir / "Power.log"       # installazioni vecchie: Logs\Power.log
    return flat if flat.exists() else None


class LogFollower:
    """Legge il Power.log come `tail -f`: prima tutto il file (per ricostruire la partita in corso), poi le
    righe nuove. Se Hearthstone viene riavviato passa alla nuova cartella di log."""

    def __init__(self, logs_dir=DEFAULT_LOGS_DIR):
        self.logs_dir = logs_dir
        self.path, self._f, self._buf = None, None, ""

    def _open(self):
        path = latest_power_log(self.logs_dir)
        if path is None or path == self.path:
            return False
        if self._f:
            self._f.close()
        self.path, self._f, self._buf = path, open(path, encoding="utf-8", errors="replace"), ""
        return True

    def poll(self):
        """Righe complete arrivate dall'ultima chiamata. new_file=True se si e' passati a un altro file."""
        new_file = self._open()
        if self._f is None:
            return [], new_file
        try:
            if os.path.getsize(self.path) < self._f.tell():     # file troncato o ricreato
                self._f.seek(0)
                self._buf = ""
                new_file = True
        except OSError:
            pass
        data = self._buf + self._f.read()
        lines = data.split("\n")
        self._buf = lines.pop()       # ultima riga forse incompleta
        return lines, new_file

    def follow(self, interval=0.3):
        while True:
            lines, new_file = self.poll()
            yield lines, new_file
            if not lines:
                time.sleep(interval)
