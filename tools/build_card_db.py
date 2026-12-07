"""Costruisce cards.json con gli hash delle carte Battlegrounds.

Da eseguire sulla tua macchina (serve la rete). Scarica il JSON delle carte da HearthstoneJSON e tiene
minion e incantesimi di Battlegrounds (quelli con techLevel), anche quelli fuori dal pool di questa stagione
e i token: al lettore del Power.log (log_reader.py) servono i nomi inglesi di tutte le carte che possono
comparire in partita. Il campo "pool" dice se la carta esce dalla taverna nella stagione corrente.

Solo per le carte del pool calcola l'hash e salva l'illustrazione 256x256 in data/card_art/<id>.jpg:
servono al riconoscimento dallo schermo (vision/minions.py), che usa solo i minion del pool.

Uso: python tools/build_card_db.py [--out cards.json] [--art-dir data/card_art]
"""
import argparse
import io
import json
import sys
from pathlib import Path

import imagehash
import requests
from PIL import Image

CARDS_URL = "https://api.hearthstonejson.com/v1/latest/enUS/cards.json"
ART_URL = "https://art.hearthstonejson.com/v1/256x/{id}.jpg"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "cards.json"))
    ap.add_argument("--art-dir", default=str(Path(__file__).resolve().parent.parent / "data" / "card_art"))
    ap.add_argument("--limit", type=int, default=0, help="solo per prove")
    args = ap.parse_args()

    cards = requests.get(CARDS_URL, timeout=60).json()
    bg = [c for c in cards if c.get("type") in ("MINION", "BATTLEGROUND_SPELL") and c.get("techLevel")]
    if args.limit:
        bg = bg[: args.limit]
    out = []
    art_dir = Path(args.art_dir)
    art_dir.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(bg, 1):
        spell = c["type"] == "BATTLEGROUND_SPELL"
        pool = bool(c.get("isBattlegroundsPoolSpell") if spell else c.get("isBattlegroundsPoolMinion"))
        entry = {
            "id": c["id"],
            "dbfId": c.get("dbfId"),       # l'API delle comp di HSReplay usa questi id (tools/update_comps.py)
            "name": c["name"],
            "tier": c["techLevel"],
            "tribe": (c.get("race") or "").title(),
            "type": "spell" if spell else "minion",
            "pool": pool,
        }
        if pool and not spell:
            try:
                r = requests.get(ART_URL.format(id=c["id"]), timeout=30)
                r.raise_for_status()
                img = Image.open(io.BytesIO(r.content)).convert("RGB")
                (art_dir / f"{c['id']}.jpg").write_bytes(r.content)
                entry["hash"] = str(imagehash.phash(img, hash_size=16))
            except Exception as e:  # noqa: BLE001
                print(f"illustrazione mancante per {c['id']}: {e}", file=sys.stderr)
        out.append(entry)
        print(f"[{i}/{len(bg)}] {c['name']}{'' if pool else ' (fuori pool)'}")
    with open(args.out, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    n_pool = sum(1 for c in out if c["pool"] and c["type"] == "minion")
    print(f"Scritto {args.out} ({len(out)} carte, {n_pool} minion nel pool)")


if __name__ == "__main__":
    main()
