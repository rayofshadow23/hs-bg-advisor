"""Client leggero per le API di HSReplay, gli stessi endpoint usati da Hearthstone Deck Tracker.

Endpoint pubblici (nessuna autenticazione):
- ``/api/v1/battlegrounds/comp_guides/``       -> :func:`fetch_comp_guides`

Endpoint premium (richiedono un account HSReplay: OAuth o prova):
- ``/api/v1/battlegrounds/comp_guides/tier7/`` -> :func:`fetch_comp_guides_tier7`
- ``/api/v1/battlegrounds/first_place_comps/`` -> :func:`fetch_first_place_comps`
- ``/api/v1/battlegrounds/hero_pick/``         -> :func:`fetch_hero_pick_stats`
- ``/api/v1/battlegrounds/quest_pick/``        -> :func:`fetch_quest_pick_stats`
- ``/api/v1/battlegrounds/trinket_pick/``      -> :func:`fetch_trinket_pick_stats`
- ``/api/v1/battlegrounds/duos/hero_pick/``    -> :func:`fetch_duos_hero_pick_stats`

Il token si fornisce SOLO tu, mai in chat: variabile d'ambiente ``HSREPLAY_TOKEN``
oppure parametro ``token=``. Senza token le funzioni premium sollevano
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
import os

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


def _token(token):
    """Token OAuth/trial da usare: parametro esplicito oppure variabile d'ambiente."""
    if token is None:
        token = os.environ.get("HSREPLAY_TOKEN")
    if not token:
        raise HsReplayAuthError(
            "Endpoint premium: serve un token HSReplay. Imposta la variabile d'ambiente "
            "HSREPLAY_TOKEN (PowerShell: $env:HSREPLAY_TOKEN='...') oppure passa token=..."
        )
    return token


def _get_json(url, params=None, token=None, timeout=15):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.get(url, params=params, timeout=timeout, headers=headers)
    resp.raise_for_status()
    return resp.json()


def fetch_comp_guides(game_language="enUS", timeout=15):
    """Guide comp gratuite (nessuna autenticazione). Ritorna la lista JSON grezza di HSReplay."""
    return _get_json(COMP_GUIDES_URL, params={"game_language": game_language}, timeout=timeout)


def fetch_comp_guides_tier7(game_language="enUS", token=None, timeout=15):
    """Guide comp premium Tier7 (stesso schema della lista gratuita)."""
    return _get_json(COMP_GUIDES_TIER7_URL, params={"game_language": game_language},
                     token=_token(token), timeout=timeout)


def fetch_first_place_comps(token=None, timeout=15):
    """Le comp che vincono di piu' per combinazione di tribu' della lobby."""
    return _get_json(FIRST_PLACE_COMPS_URL, token=_token(token), timeout=timeout)


def fetch_hero_pick_stats(token=None, timeout=15):
    """Statistiche degli eroi nella lobby (piazzamento medio, livello, winrate/pickrate)."""
    return _get_json(HERO_PICK_URL, token=_token(token), timeout=timeout)


def fetch_quest_pick_stats(token=None, timeout=15):
    """Statistiche delle missioni (quest) nella lobby."""
    return _get_json(QUEST_PICK_URL, token=_token(token), timeout=timeout)


def fetch_trinket_pick_stats(token=None, timeout=15):
    """Statistiche dei ciondoli (trinket) nella lobby."""
    return _get_json(TRINKET_PICK_URL, token=_token(token), timeout=timeout)


def fetch_duos_hero_pick_stats(token=None, timeout=15):
    """Statistiche degli eroi per il doppio (duos) nella lobby."""
    return _get_json(DUOS_HERO_PICK_URL, token=_token(token), timeout=timeout)
