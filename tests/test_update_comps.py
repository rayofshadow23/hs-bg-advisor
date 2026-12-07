"""Conversione della risposta dell'API comp_guides di HSReplay in data/comps.json (senza rete)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import update_comps  # noqa: E402

# estratto della risposta reale (Season 15), testi accorciati
GUIDES = [
    {"id": 98, "name": "Menagerie", "tier": 2, "tier_rank": 3, "difficulty": 2, "primary_tribe": 0,
     "core_cards": [96786, 130298, 133329], "addon_cards": [120299, 999999],
     "how_to_play": "Play spells onto [[Gatekeeper Amalgam||133329]]. Use [[Carta Nuova||999999]].",
     "when_to_commit": "[[Gatekeeper Amalgam||133329]] + [[Balinda Stonehearth||130298]]",
     "common_enablers": "Spell power ([[Felfire Conjurer||120299]])\r\n[[Gatekeeper Amalgam||133329]]",
     "summary": "Cast targetted spells to scale all tribes", "previous_tier": 1, "hidden": False},
    {"id": 110, "name": "Murlocs - APM", "tier": 1, "tier_rank": 2, "difficulty": 1, "primary_tribe": 14,
     "core_cards": [122281, 134555, 96786], "addon_cards": [116178],
     "how_to_play": "Use [[Brann Bronzebeard||96786]] + [[Gorloc Gardener||134555]].",
     "when_to_commit": "[[Brann Bronzebeard||96786]] + [[Primitive Painter||122281]]",
     "common_enablers": "[[Brann Bronzebeard||96786]]", "summary": "Cast tavern 3 spells to scale Murlocs",
     "previous_tier": None, "hidden": False},
    {"id": 1, "name": "Nascosta - Bozza", "tier": 1, "tier_rank": 0, "core_cards": [96786], "hidden": True},
]


def cards():
    return json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def test_convert_resolves_cards_and_orders_by_tier():
    data = update_comps.convert(GUIDES, cards(), scraped="2026-12-07T09:00:00Z")
    assert [c["name"] for c in data["comps"]] == ["Murlocs - APM", "Menagerie"]      # tier 1 prima, nascoste escluse
    murlocs = data["comps"][0]
    assert murlocs["tribe"] == "Murlocs" and murlocs["tier"] == 1 and murlocs["rank"] == 2
    assert murlocs["core"] == [{"name": "Primitive Painter", "tavern_tier": 6},
                               {"name": "Gorloc Gardener", "tavern_tier": 5},
                               {"name": "Brann Bronzebeard", "tavern_tier": 5}]
    assert murlocs["commit"] == "Brann Bronzebeard + Primitive Painter"


def test_unknown_card_uses_name_from_guide_text():
    menagerie = update_comps.convert(GUIDES, cards())["comps"][1]
    assert menagerie["addons"][-1] == {"name": "Carta Nuova", "tavern_tier": 0}
    assert menagerie["enablers"] == "Spell power (Felfire Conjurer), Gatekeeper Amalgam"


def test_update_writes_file_and_respects_max_age(tmp_path):
    out = tmp_path / "comps.json"
    assert "2 comp" in update_comps.update(out, guides=GUIDES)
    import advisor
    comps = advisor.load_comps(out)
    assert comps[0]["core"][0]["name"] == "Primitive Painter"
    assert update_comps.update(out, guides=GUIDES, force=False) is None     # appena aggiornato: niente rete
