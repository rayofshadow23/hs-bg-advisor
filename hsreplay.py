"""Client leggero per le API di HSReplay, gli stessi endpoint usati da Hearthstone Deck Tracker.

Endpoint pubblici (nessuna autenticazione):
- ``/api/v1/battlegrounds/comp_guides/``       -> :func:`fetch_comp_guides`

Endpoint premium (richiedono un account HSReplay: OAuth o prova). Le statistiche
sono POST e richiedono ``minion_types`` = le 5 tribu' della lobby nel formato Race
dell'API HSReplay; quest e trinket richiedono anche ``hero_dbf_id``, ``turn`` e le
ricompense/ciondoli offerti:
- ``/api/v1/battlegrounds/comp_guides/tier7/`` -> :func:`fetch_comp_guides_tier7`  (GET)
- ``/api/v1/battlegrounds/first_place_comps/`` -> :func:`fetch_first_place_comps`   (POST)
- ``/api/v1/battlegrounds/hero_pick/``         -> :func:`fetch_hero_pick_stats`     (POST)
- ``/api/v1/battlegrounds/quest_pick/``        -> :func:`fetch_quest_pick_stats`    (POST)
- ``/api/v1/battlegrounds/trinket_pick/``      -> :func:`fetch_trinket_pick_stats`  (POST)
- ``/api/v1/battlegrounds/duos/hero_pick/``    -> :func:`fetch_duos_hero_pick_stats` (POST)

Il token si fornisce SOLO tu, mai in chat: variabile d'ambiente ``HSREPLAY_TOKEN``
oppure parametro ``token=``. Su Windows, se non e' impostato, il client lo legge da solo
dal file ``hsreplay_oauth`` di Hearthstone Deck Tracker (DPAPI, stesso utente Windows),
vedi :func:`token_from_hdt`. Senza token le funzioni premium sollevano
:class:`HsReplayAuthError` invece di fallire con un 401 poco chiaro.

Nota sul formato auth: HDT usa l'OAuth (header ``Authorization: Bearer ...``) per
gli abbonati e, per le prove, l'header ``X-Trial-Token``. Questo client usa
``Authorization: Bearer`` con ``HSREPLAY_TOKEN``; per la prova basta passare il
token della prova come ``token=`` (il server distingue dal contesto).

Esempio:
    import hsreplay
    comps = hsreplay.fetch_comp_guides()              # gratuito, funziona subito
    try:
        tier7 = hsreplay.fetch_comp_guides_tier7()    # serve HSREPLAY_TOKEN
    except hsreplay.HsReplayAuthError as e:
        print(e)
"""
import json
import os
import sys
from pathlib import Path

import requests

API_BASE = "https://hsreplay.net/api/v1"
USER_AGENT = "hs-bg-advisor (uso personale; https://github.com/rayofshadow23/hs-bg-advisor)"

COMP_GUIDES_URL = f"{API_BASE}/battlegrounds/comp_guides/"
COMP_GUIDES_TIER7_URL = f"{API_BASE}/battlegrounds/comp_guides/tier7/"
FIRST_PLACE_COMPS_URL = f"{API_BASE}/battlegrounds/first_place_comps/"
HERO_PICK_URL = f"{API_BASE}/battlegrounds/hero_pick/"
QUEST_PICK_URL = f"{API_BASE}/battlegrounds/quest_pick/"
TRINKET_PICK_URL = f"{API_BASE}/battlegrounds/trinket_pick/"
DUOS_HERO_PICK_URL = f"{API_BASE}/battlegrounds/duos/hero_pick/"


class HsReplayError(RuntimeError):
    """Errore generico del client HSReplay."""


class HsReplayAuthError(HsReplayError):
    """Serve un token (variabile HSREPLAY_TOKEN o parametro token=) per un endpoint premium."""


def _dpapi_unprotect(blob):
    """Decifra un blob DPAPI (utente corrente) via CryptUnprotectData. None se non riesce."""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    try:
        crypt32 = ctypes.WinDLL("crypt32")
        kernel32 = ctypes.WinDLL("kernel32")
        buf = ctypes.create_string_buffer(blob, len(blob))
        in_blob = DATA_BLOB(len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = DATA_BLOB()
        if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
            return None
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except (OSError, ValueError, AttributeError):
        return None


def token_from_hdt():
    """Legge l'access token OAuth che Hearthstone Deck Tracker salva in ``hsreplay_oauth``.

    Funziona solo su Windows e solo con lo stesso utente Windows che ha eseguito HDT
    (il file e' cifrato DPAPI per utente). Ritorna ``None`` se non disponibile, senza
    mai stampare il valore.
    """
    if sys.platform != "win32":
        return None
    path = Path(os.environ.get("APPDATA", "")) / "HearthstoneDeckTracker" / "hsreplay_oauth"
    try:
        blob = path.read_bytes()
    except OSError:
        return None
    data = _dpapi_unprotect(blob)
    if not data:
        return None
    try:
        doc = json.loads(data.decode("utf-8", "replace"))
        return doc.get("TokenData", {}).get("access_token") or None
    except (ValueError, UnicodeDecodeError):
        return None


def _token(token):
    """Token OAuth/trial da usare: parametro esplicito, variabile HSREPLAY_TOKEN oppure HDT locale."""
    if token is None:
        token = os.environ.get("HSREPLAY_TOKEN")
    if not token:
        token = token_from_hdt()
    if not token:
        raise HsReplayAuthError(
            "Endpoint premium: serve un token HSReplay. Nessun token trovato: imposta la variabile "
            "d'ambiente HSREPLAY_TOKEN, oppure avvia Hearthstone Deck Tracker (con il login HSReplay) "
            "una volta su questo utente Windows, oppure passa token=..."
        )
    return token


def _get_json(url, params=None, token=None, timeout=15):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.get(url, params=params, timeout=timeout, headers=headers)
    resp.raise_for_status()
    return resp.json()


def _post_json(url, json_body, token=None, timeout=15):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.post(url, json=json_body, timeout=timeout, headers=headers)
    resp.raise_for_status()
    return resp.json()


def fetch_comp_guides(game_language="enUS", timeout=15):
    """Guide comp gratuite (nessuna autenticazione). Ritorna la lista JSON grezza di HSReplay."""
    return _get_json(COMP_GUIDES_URL, params={"game_language": game_language}, timeout=timeout)


def fetch_comp_guides_tier7(game_language="enUS", token=None, timeout=15):
    """Guide comp premium Tier7 (stesso schema della lista gratuita)."""
    return _get_json(COMP_GUIDES_TIER7_URL, params={"game_language": game_language},
                     token=_token(token), timeout=timeout)


def fetch_first_place_comps(minion_types, token=None, timeout=15):
    """Le comp che vincono di piu' per combinazione di tribu' della lobby (POST).

    ``minion_types``: le 5 tribu' della lobby, nel formato Race dell'API HSReplay.
    """
    return _post_json(FIRST_PLACE_COMPS_URL, {"minion_types": minion_types},
                      token=_token(token), timeout=timeout)


def fetch_hero_pick_stats(minion_types, token=None, timeout=15):
    """Statistiche degli eroi nella lobby (piazzamento medio, livello, winrate/pickrate)."""
    return _post_json(HERO_PICK_URL, {"minion_types": minion_types},
                      token=_token(token), timeout=timeout)


def fetch_quest_pick_stats(hero_dbf_id, minion_types, turn, offered_rewards, token=None, timeout=15):
    """Statistiche delle missioni (quest) per l'eroe e la mano di missioni offerte."""
    return _post_json(QUEST_PICK_URL, {"hero_dbf_id": hero_dbf_id, "minion_types": minion_types,
                                       "turn": turn, "offered_rewards": offered_rewards},
                      token=_token(token), timeout=timeout)


def fetch_trinket_pick_stats(hero_dbf_id, minion_types, turn, offered_trinkets, token=None, timeout=15):
    """Statistiche dei ciondoli (trinket) per l'eroe e i ciondoli offerti."""
    return _post_json(TRINKET_PICK_URL, {"hero_dbf_id": hero_dbf_id, "minion_types": minion_types,
                                         "turn": turn, "offered_trinkets": offered_trinkets},
                      token=_token(token), timeout=timeout)


def fetch_duos_hero_pick_stats(minion_types, token=None, timeout=15):
    """Statistiche degli eroi per il doppio (duos) nella lobby."""
    return _post_json(DUOS_HERO_PICK_URL, {"minion_types": minion_types},
                      token=_token(token), timeout=timeout)
