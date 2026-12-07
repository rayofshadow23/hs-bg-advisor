"""Simulatore di combattimento di Battlegrounds: stima vittoria/pari/sconfitta e il danno.

ATTENZIONE: e' una stima APPROSSIMATA. Gestisce statistiche e keyword base (Scudo Divino, Provocazione,
Veleno/Velenoso, Rinato, Raffica/Mega Raffica), ma NON gli effetti delle singole carte: rantoli, grida di
battaglia, evocazioni, aure, buff a inizio combattimento. Su board pieni di effetti sbaglia. Non e' Bob's Buddy:
quello riprogramma ogni carta. Qui serve solo per un'idea veloce di come potrebbe andare lo scontro.

    sim = simulate(my_board, enemy_board, runs=1000)
    # -> SimResult(win_pct, tie_pct, loss_pct, avg_damage_dealt, avg_damage_taken, lethal_pct, death_pct)

Un board e' una lista di Combatant (vedi from_minions per costruirli da state.Minion del log).
"""
import random
from dataclasses import dataclass, field, replace
from typing import List, Optional


@dataclass
class Combatant:
    attack: int
    health: int
    taunt: bool = False
    divine_shield: bool = False
    poisonous: bool = False          # include "Velenoso" (Venomous): uccide e poi perde l'effetto
    venomous: bool = False
    reborn: bool = False
    windfury: bool = False
    mega_windfury: bool = False
    tier: int = 0
    name: str = ""

    def attacks_count(self):
        return 4 if self.mega_windfury else (2 if self.windfury else 1)


def from_minions(minions):
    """Converte una lista di state.Minion (dal log) in Combatant. Le keyword, se non lette, restano False."""
    out = []
    for m in minions:
        if getattr(m, "is_spell", False) or m.attack is None or m.health is None:
            continue
        kw = getattr(m, "keywords", None) or set()
        out.append(Combatant(
            attack=max(0, m.attack), health=max(1, m.health), tier=getattr(m, "tier", 0) or 0, name=m.name,
            taunt="TAUNT" in kw, divine_shield="DIVINE_SHIELD" in kw,
            poisonous="POISONOUS" in kw, venomous="VENOMOUS" in kw, reborn="REBORN" in kw,
            windfury="WINDFURY" in kw, mega_windfury="MEGA_WINDFURY" in kw))
    return out


@dataclass
class SimResult:
    win_pct: float
    tie_pct: float
    loss_pct: float
    avg_damage_dealt: float      # danno medio che infliggi quando vinci (tier dei minion sopravvissuti + livello)
    avg_damage_taken: float
    lethal_pct: float = 0.0      # % di combattimenti in cui uccidi l'eroe avversario
    death_pct: float = 0.0       # % in cui muori tu
    runs: int = 0

    def headline(self):
        return f"Vittoria {self.win_pct:.0f}% · Pari {self.tie_pct:.0f}% · Sconfitta {self.loss_pct:.0f}%"


def _target(board, rng):
    """Bersaglio di un attacco: un minion con Provocazione se c'e', altrimenti uno a caso."""
    taunts = [c for c in board if c.taunt]
    pool = taunts or board
    return rng.choice(pool) if pool else None


def _resolve_hit(attacker, defender):
    """Applica il danno reciproco di un attacco; gestisce Scudo Divino e Veleno. Modifica i due Combatant."""
    atk_dmg, def_dmg = attacker.attack, defender.attack
    # il difensore subisce
    if defender.divine_shield and atk_dmg > 0:
        defender.divine_shield = False
    else:
        defender.health -= atk_dmg
        if atk_dmg > 0 and (attacker.poisonous or attacker.venomous):
            defender.health = min(defender.health, 0)
            attacker.venomous = False     # il Velenoso si consuma dopo aver ucciso una volta
    # l'attaccante subisce il colpo di rimando
    if attacker.divine_shield and def_dmg > 0:
        attacker.divine_shield = False
    else:
        attacker.health -= def_dmg
        if def_dmg > 0 and (defender.poisonous or defender.venomous):
            attacker.health = min(attacker.health, 0)
            defender.venomous = False


def _cleanup(board):
    """Rimuove i morti; i Rinato tornano con 1 vita e perdono il Rinato. Ritorna (sopravvissuti, nati_da_rinato)."""
    alive, reborn = [], []
    for c in board:
        if c.health > 0:
            alive.append(c)
        elif c.reborn:
            reborn.append(replace(c, health=1, reborn=False, divine_shield=False))
    return alive, reborn


def _one_fight(board_a, board_b, rng):
    """Simula un combattimento. Ritorna (danno_a_meno_danno_b): >0 vince A, <0 vince B, 0 pari.
    A attacca per primo se ha piu' minion, come nel gioco (a parita', a caso)."""
    a = [replace(c) for c in board_a]
    b = [replace(c) for c in board_b]
    turn = 0 if (len(a) > len(b) or (len(a) == len(b) and rng.random() < 0.5)) else 1
    idx = [0, 0]
    guard = 0
    while a and b and guard < 500:
        guard += 1
        atk_board, def_board = (a, b) if turn == 0 else (b, a)
        attackers = [c for c in atk_board if c.attack > 0]
        if not attackers:
            if not any(c.attack > 0 for c in (b if turn == 0 else a)):
                break          # nessuno dei due puo' fare danno: stallo
            turn ^= 1
            continue
        attacker = attackers[idx[turn] % len(attackers)]
        idx[turn] += 1
        for _ in range(attacker.attacks_count()):
            if attacker.health <= 0 or not def_board:
                break
            defender = _target(def_board, rng)
            if defender is None:
                break
            _resolve_hit(attacker, defender)
            for board in (atk_board, def_board):
                alive, reborn = _cleanup(board)
                board[:] = alive + reborn
        turn ^= 1
    # danno a chi perde = somma dei (tier) dei minion sopravvissuti del vincitore + livello della taverna del round
    dmg_a = sum(max(1, c.tier) for c in a)
    dmg_b = sum(max(1, c.tier) for c in b)
    if a and not b:
        return dmg_a
    if b and not a:
        return -dmg_b
    return 0


def simulate(my_board, enemy_board, runs=1000, tavern_tier=0, seed=None):
    """Stima l'esito ripetendo il combattimento `runs` volte. my_board/enemy_board: liste di Combatant."""
    rng = random.Random(seed)
    wins = ties = losses = 0
    dmg_dealt = dmg_taken = 0
    lethal = death = 0
    base = max(0, tavern_tier)
    for _ in range(max(1, runs)):
        d = _one_fight(my_board, enemy_board, rng)
        if d > 0:
            wins += 1
            dmg_dealt += d + base
        elif d < 0:
            losses += 1
            dmg_taken += -d + base
        else:
            ties += 1
    n = max(1, runs)
    return SimResult(
        win_pct=100 * wins / n, tie_pct=100 * ties / n, loss_pct=100 * losses / n,
        avg_damage_dealt=dmg_dealt / wins if wins else 0.0,
        avg_damage_taken=dmg_taken / losses if losses else 0.0,
        runs=n)
