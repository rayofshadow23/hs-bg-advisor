"""Aggiorna data/comps.json dall'API delle comp di HSReplay (la stessa che usa Hearthstone Deck Tracker).

    python tools/update_comps.py                   # scarica e scrive data/comps.json
    python tools/update_comps.py --from-file x.json  # converte una risposta salvata (test, niente rete)

L'API restituisce le carte come dbfId numerici: nomi e tier vengono da cards.json (campo dbfId, scritto da
tools/build_card_db.py); per le carte che mancano si usa il nome scritto nel testo della guida ([[Nome||dbfId]]).
E' un'API non documentata, pensata per HDT: la modalita' PC la chiama al massimo una volta al giorno.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPS_PATH = ROOT / "data" / "comps.json"
CARDS_PATH = ROOT / "cards.json"
API_URL = "https://hsreplay.net/api/v1/battlegrounds/comp_guides/?game_language=enUS"
PAGE_URL = "https://hsreplay.net/battlegrounds/comps/"
USER_AGENT = "hs-bg-advisor (uso personale; https://github.com/rayofshadow23/hs-bg-advisor)"
MAX_AGE = timedelta(hours=20)

_LINK = re.compile(r"\[\[(.*?)\|\|(\d+)\]\]")


def _clean(text):
    """'[[Brann Bronzebeard||96786]] + ...' -> 'Brann Bronzebeard + ...'; le righe diventano ', '."""
    text = _LINK.sub(lambda m: m.group(1), text or "")
    return ", ".join(p.strip() for p in re.split(r"\r?\n", text) if p.strip())


def convert(guides, cards, scraped=None):
    """Risposta dell'API -> struttura di data/comps.json (la stessa di tools/parse_hsreplay_comps.py)."""
    by_dbf = {c["dbfId"]: c for c in cards if c.get("dbfId")}
    named = {}       # dbfId -> nome, dai link nel testo delle guide (riserva per carte mancanti in cards.json)
    for g in guides:
        for key in ("how_to_play", "when_to_commit", "common_enablers"):
            for name, dbf in _LINK.findall(g.get(key) or ""):
                named.setdefault(int(dbf), name)

    def card_list(ids):
        out = []
        for dbf in ids or []:
            c = by_dbf.get(dbf)
            name = c["name"] if c else named.get(dbf)
            if name:
                out.append({"name": name, "tavern_tier": c["tier"] if c else 0})
        return out

    comps = []
    for g in sorted((g for g in guides if not g.get("hidden")), key=lambda g: (g["tier"], g.get("tier_rank") or 0)):
        comps.append({
            "tribe": g["name"].split(" - ", 1)[0].strip(),
            "name": g["name"],
            "tier": g["tier"],
            "core": card_list(g.get("core_cards")),
            "addons": card_list(g.get("addon_cards")),
            "difficulty": g.get("difficulty"),
            "rank": g.get("tier_rank"),
            "previous_tier": g.get("previous_tier"),
            "summary": _clean(g.get("summary")),
            "commit": _clean(g.get("when_to_commit")),
            "enablers": _clean(g.get("common_enablers")),
            "strategy": _clean(g.get("how_to_play")),
            "last_updated": g.get("last_updated"),
        })
    return {
        "_source": f"HSReplay.net Comps Tier List - {PAGE_URL} (API comp_guides)",
        "_scraped": scraped or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "comps": comps,
    }


def fetch(timeout=15):
    import requests
    r = requests.get(API_URL, timeout=timeout, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list) or not data:
        raise ValueError("risposta inattesa dall'API delle comp")
    return data


def age(path=COMPS_PATH):
    """Da quanto non si aggiornano le comp (None se il file manca o non ha la data)."""
    try:
        scraped = json.loads(Path(path).read_text(encoding="utf-8"))["_scraped"]
        return datetime.now(timezone.utc) - datetime.strptime(scraped, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (OSError, ValueError, KeyError):
        return None


def update(out=COMPS_PATH, guides=None, force=True):
    """Scarica (se guides e' None) e scrive le comp. Ritorna un messaggio; solleva eccezioni se fallisce."""
    if not force:
        a = age(out)
        if a is not None and a < MAX_AGE:
            return None
    cards = json.loads(CARDS_PATH.read_text(encoding="utf-8")) if CARDS_PATH.exists() else []
    data = convert(guides if guides is not None else fetch(), cards)
    if not data["comps"]:
        raise ValueError("nessuna comp nella risposta")
    Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return f"Comp HSReplay aggiornate: {len(data['comps'])} comp ({data['_scraped']})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(COMPS_PATH))
    ap.add_argument("--from-file", help="risposta dell'API gia' salvata (JSON)")
    args = ap.parse_args()
    guides = json.loads(Path(args.from_file).read_text(encoding="utf-8")) if args.from_file else None
    try:
        print(update(args.out, guides))
    except Exception as e:  # noqa: BLE001
        sys.exit(f"Aggiornamento non riuscito: {e}")


if __name__ == "__main__":
    main()
