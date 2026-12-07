"""Simulatore di combattimento: casi deterministici con un seed fisso."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from combat_sim import Combatant, SimResult, from_minions, simulate  # noqa: E402
from state import Minion  # noqa: E402


def C(atk, hp, **kw):
    return Combatant(attack=atk, health=hp, tier=1, **kw)


def test_empty_boards_tie():
    r = simulate([], [], runs=50)
    assert r.tie_pct == 100.0


def test_overwhelming_board_always_wins():
    me = [C(10, 10), C(10, 10), C(10, 10)]
    enemy = [C(1, 1)]
    r = simulate(me, enemy, runs=300, seed=1)
    assert r.win_pct == 100.0 and r.loss_pct == 0.0
    assert r.avg_damage_dealt > 0


def test_single_vs_single_bigger_wins():
    r = simulate([C(5, 6)], [C(2, 3)], runs=200, seed=2)
    assert r.win_pct == 100.0


def test_divine_shield_absorbs_first_hit():
    # 2/1 con scudo contro 2/1 semplice: lo scudo para il primo colpo, poi vince chi ha lo scudo
    shielded = simulate([C(2, 1, divine_shield=True)], [C(2, 1)], runs=200, seed=3)
    assert shielded.win_pct == 100.0
    plain = simulate([C(2, 1)], [C(2, 1)], runs=400, seed=3)
    assert plain.tie_pct == 100.0      # si uccidono a vicenda


def test_poisonous_trades_up():
    # un 1/1 velenoso uccide un 10/10; poi muore lui (10 danni di rimando), quindi e' pari
    r = simulate([C(1, 1, poisonous=True)], [C(10, 10)], runs=200, seed=4)
    assert r.tie_pct == 100.0
    # 1/11 velenoso contro 10/10: uccide col veleno e sopravvive al colpo di rimando -> vince
    r2 = simulate([C(1, 11, poisonous=True)], [C(10, 10)], runs=200, seed=4)
    assert r2.win_pct == 100.0


def test_taunt_is_hit_first():
    # il mio 3/3 affronta un muro di provocazione 0/4: non puo' passare oltre, stallo o perdita, mai vittoria netta
    r = simulate([C(3, 3)], [C(0, 4, taunt=True), C(10, 10)], runs=200, seed=5)
    assert r.win_pct == 0.0


def test_reborn_comes_back_once():
    # 2/1 rinato contro 2/1: muore, rinasce 2/1 (dim. a 1), ripete -> vince il rinato nel tempo
    r = simulate([C(2, 1, reborn=True)], [C(2, 1)], runs=300, seed=6)
    assert r.win_pct > r.loss_pct


def test_windfury_hits_twice():
    r = simulate([C(2, 5, windfury=True)], [C(2, 3)], runs=200, seed=7)
    assert r.win_pct == 100.0


def test_from_minions_reads_keywords():
    m = Minion("Tizio", 3, "Mech", 4, 4)
    m.keywords = {"DIVINE_SHIELD", "TAUNT"}
    (c,) = from_minions([m])
    assert c.divine_shield and c.taunt and c.attack == 4 and c.health == 4
    # incantesimi e carte senza statistiche vengono ignorati
    spell = Minion("Incantesimo", 2, "", is_spell=True)
    assert from_minions([spell]) == []


def test_result_is_stable_with_seed():
    me, enemy = [C(3, 4), C(2, 2)], [C(3, 3), C(1, 5)]
    a = simulate(me, enemy, runs=300, seed=42)
    b = simulate(me, enemy, runs=300, seed=42)
    assert (a.win_pct, a.tie_pct, a.loss_pct) == (b.win_pct, b.tie_pct, b.loss_pct)
    assert abs(a.win_pct + a.tie_pct + a.loss_pct - 100.0) < 1e-9


def test_timewarped_note_in_advice():
    import advisor
    from state import GameState
    st = GameState(phase="recruit", gold=8, max_gold=8, tavern_tier=3, turn=6, timewarped=True)
    assert any(t.role == "timewarped" for t in advisor.structured_advise(st))
    st2 = GameState(phase="recruit", gold=8, max_gold=8, tavern_tier=3, turn=5, timewarped=False)
    assert not any(t.role == "timewarped" for t in advisor.structured_advise(st2))


def test_pc_app_combat_estimate():
    import pc_app
    from state import GameState, Minion
    st = GameState(phase="combat", turn=4, tavern_tier=3,
                   board=[Minion("A", 3, "Mech", 10, 10), Minion("B", 3, "Mech", 10, 10)],
                   enemy_board=[Minion("X", 2, "Beast", 1, 1)])
    est = pc_app.combat_estimate(st)
    assert est is not None and est.win_pct == 100.0
    tips = pc_app.advise(st)
    assert any("Stima" in t.text for t in tips)
    # senza board avversario non si stima nulla
    assert pc_app.combat_estimate(GameState(phase="combat", turn=4, board=[], enemy_board=[])) is None
