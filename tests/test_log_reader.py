"""Lettore del Power.log su una partita vera di Battlegrounds Season 15 (nomi dei giocatori anonimizzati)."""
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from log_reader import LogFollower, PowerLogParser, latest_power_log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "power_bg_season15.log.gz"


@pytest.fixture(scope="module")
def card_db():
    return json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def replay(card_db):
    """Stato all'inizio di ogni reclutamento (primo MAIN_ACTION del turno), per turno."""
    p = PowerLogParser(card_db)
    starts, combat_seen = {}, False
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        for line in f:
            p.feed(line)
            if "GameEntity tag=STEP value=MAIN_ACTION" in line:
                st = p.state()
                if st and st.phase == "recruit" and st.turn not in starts:
                    starts[st.turn] = st
                combat_seen |= bool(st and st.phase == "combat")
    return {"starts": starts, "final": p.state(), "parser": p, "combat_seen": combat_seen}


def names(cards):
    return [m.name for m in cards]


def test_first_turn(replay):
    st = replay["starts"][1]
    assert (st.phase, st.gold, st.max_gold, st.tavern_tier, st.upgrade_cost) == ("recruit", 3, 3, 1, 5)
    assert (st.hero_health, st.hero_armor) == (30, 15)
    assert names(st.shop) == ["Tusked Camper", "Flighty Scout", "Dune Dweller", "A New Sprout"]
    assert st.shop[-1].is_spell and not st.shop[0].is_spell
    assert (st.shop[1].tier, st.shop[1].tribe, st.shop[1].attack, st.shop[1].health) == (1, "Murloc", 3, 3)
    assert st.board == [] and st.hand == []
    assert st.frozen is False


def test_turns_are_rounds_not_raw_turns(replay):
    # nel log TURN conta acquisto e combattimento separatamente: qui si contano i round
    assert sorted(replay["starts"]) == list(range(1, 10))
    assert replay["combat_seen"]


def test_mid_game_state(replay):
    st = replay["starts"][5]
    assert (st.gold, st.max_gold, st.tavern_tier, st.upgrade_cost) == (7, 7, 2, 4)
    assert (st.hero_health, st.hero_armor) == (30, 11)
    assert names(st.board) == ["Dune Dweller", "Sellemental", "Shoalfin Mystic", "Patient Scout", "Patient Scout"]
    assert (st.board[1].attack, st.board[1].health) == (4, 7)   # buff permanente letto dal log


def test_hand_and_damage_are_read(replay):
    st = replay["starts"][9]
    assert st.hero_health == 4 and st.hero_armor == 0
    assert st.max_gold == 10 and st.tavern_tier == 4
    assert [m.name for m in st.hand] == ["Timewarped Chameleon"]
    assert st.board[0].name == "Monstrous Macaw" and st.board[0].attack == 32


def test_game_over_has_no_state(replay):
    assert replay["parser"].game_over
    assert replay["final"] is None


def test_non_battlegrounds_game_is_ignored(card_db):
    p = PowerLogParser(card_db)
    for line in [
        "D 10:00:00.0 GameState.DebugPrintPower() - CREATE_GAME",
        "D 10:00:00.0 GameState.DebugPrintPower() -     GameEntity EntityID=1",
        "D 10:00:00.0 GameState.DebugPrintPower() -     Player EntityID=2 PlayerID=1 GameAccountId=[hi=5 lo=6]",
        "D 10:00:00.0 GameState.DebugPrintGame() - GameType=GT_RANKED",
        "D 10:00:00.0 GameState.DebugPrintPower() - TAG_CHANGE Entity=GameEntity tag=TURN value=3",
    ]:
        p.feed(line + "\n")
    assert p.state() is None


def test_player_name_resolves_to_local_player(card_db):
    p = PowerLogParser(card_db)
    for line in [
        "D 10:00:00.0 GameState.DebugPrintPower() - CREATE_GAME",
        "D 10:00:00.0 GameState.DebugPrintPower() -     GameEntity EntityID=1",
        "D 10:00:00.0 GameState.DebugPrintPower() -     Player EntityID=2 PlayerID=7 GameAccountId=[hi=5 lo=6]",
        "D 10:00:00.0 GameState.DebugPrintPower() -         tag=RESOURCES value=3",
        "D 10:00:00.0 GameState.DebugPrintPower() -     Player EntityID=3 PlayerID=15 GameAccountId=[hi=0 lo=0]",
        "D 10:00:00.0 GameState.DebugPrintGame() - GameType=GT_BATTLEGROUNDS",
        "D 10:00:00.0 GameState.DebugPrintGame() - PlayerID=7, PlayerName=Io#1234",
        "D 10:00:00.0 GameState.DebugPrintPower() - TAG_CHANGE Entity=GameEntity tag=TURN value=1",
        "D 10:00:00.0 GameState.DebugPrintPower() - TAG_CHANGE Entity=Io#1234 tag=RESOURCES_USED value=2",
        "D 10:00:00.0 GameState.DebugPrintPower() - TAG_CHANGE Entity=Barista Bob tag=RESOURCES_USED value=9",
    ]:
        p.feed(line + "\n")
    st = p.state()
    assert (st.gold, st.max_gold, st.turn, st.phase) == (1, 3, 1, "recruit")


def test_follower_reads_incrementally_and_switches_session(tmp_path):
    old = tmp_path / "Hearthstone_2026_12_01_10_00_00"
    old.mkdir()
    (old / "Power.log").write_text("riga 1\nriga 2\nmez", encoding="utf-8")
    fol = LogFollower(tmp_path)
    lines, new = fol.poll()
    assert new and lines == ["riga 1", "riga 2"]          # l'ultima riga incompleta resta in attesa
    with open(old / "Power.log", "a", encoding="utf-8") as f:
        f.write("za\n")
    assert fol.poll() == (["mezza"], False)

    import os
    import time
    new_dir = tmp_path / "Hearthstone_2026_12_02_10_00_00"
    new_dir.mkdir()
    (new_dir / "Power.log").write_text("nuova sessione\n", encoding="utf-8")
    later = time.time() + 5
    os.utime(new_dir, (later, later))
    assert latest_power_log(tmp_path) == new_dir / "Power.log"
    assert fol.poll() == (["nuova sessione"], True)


def test_lobby_tribes_from_pool_minions(replay):
    assert replay["starts"][9].lobby_tribes == ["Beast", "Dragon", "Elemental", "Murloc", "Quilboar"]


def test_mechanical_race_matches_mech_comps():
    import advisor
    from log_reader import _tribe_name
    assert _tribe_name("MECHANICAL") == "Mech" and _tribe_name("ALL") == ""
    assert advisor._tribe_key("Mechanical") == advisor._tribe_key("Mech") == advisor._tribe_key("Mechs") == "mech"


def test_comp_overview_hides_tribes_not_in_lobby(replay):
    import advisor
    rows = advisor.comp_overview(replay["starts"][9], advisor.load_comps())
    by_name = {r["comp"]["name"]: r for r in rows}
    assert by_name["Undead - Overflow"]["available"] is False      # niente non morti in questa lobby
    assert by_name["Beasts - Goldrinn"]["available"] is True
    assert by_name["Menagerie"]["available"] is None               # comp senza tribu'
    assert rows[-1]["available"] is False                          # le non disponibili in fondo
    assert by_name["Beasts - Goldrinn"]["core_have"] >= 1          # Monstrous Macaw sul board


def test_no_gold_means_end_turn_not_roll():
    import advisor
    from state import GameState, Minion
    st = GameState(phase="recruit", gold=0, max_gold=7, tavern_tier=3, turn=5,
                   shop=[Minion("Sewer Rat", 2, "Beast")], board=[Minion("Cord Puller", 1, "Mech")])
    texts = [t.text for t in advisor.structured_advise(st)]
    assert any("Oro finito" in t for t in texts)
    assert not any("roll" in t.lower() for t in texts)
