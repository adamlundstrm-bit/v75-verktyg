"""Minimal Supabase-klient via REST (inga extra paket behövs)."""
import json
import urllib.error
import urllib.parse
import urllib.request

from . import config


class SupabaseFel(Exception):
    pass


def aktiv():
    return bool(config.SUPABASE_URL and config.SUPABASE_NYCKEL)


def _anrop(metod, sokvag, data=None, extra_headers=None, params=None):
    if not aktiv():
        raise SupabaseFel("SUPABASE_URL och SUPABASE_SERVICE_KEY saknas (se GUIDE.md).")
    url = f"{config.SUPABASE_URL}/rest/v1/{sokvag}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "apikey": config.SUPABASE_NYCKEL,
        "Authorization": f"Bearer {config.SUPABASE_NYCKEL}",
        "Content-Type": "application/json",
    }
    headers.update(extra_headers or {})
    body = json.dumps(data, default=str).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=metod, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as svar:
            txt = svar.read().decode() or "null"
            return json.loads(txt)
    except urllib.error.HTTPError as e:
        detalj = e.read().decode(errors="replace")[:400]
        raise SupabaseFel(f"Supabase {e.code} på {sokvag}: {detalj}") from e
    except urllib.error.URLError as e:
        raise SupabaseFel(f"Når inte Supabase: {e}") from e


def upsert(tabell, rader, konflikt, batch=500):
    rader = list(rader)
    for i in range(0, len(rader), batch):
        _anrop("POST", tabell, rader[i:i + batch],
               {"Prefer": "resolution=merge-duplicates,return=minimal"},
               {"on_conflict": konflikt})
    return len(rader)


def hamta_alla(tabell, kolumner="*", sida=1000, filter_=None):
    ut, start = [], 0
    while True:
        ordning = {"hist_lopp": "lopp_id", "hist_starter": "lopp_id,nr"}.get(tabell, "spel_id")
        params = {"select": kolumner, "order": ordning}
        params.update(filter_ or {})
        del_ = _anrop("GET", tabell, None, {"Range-Unit": "items", "Range": f"{start}-{start + sida - 1}"}, params)
        ut += del_ or []
        if not del_ or len(del_) < sida:
            return ut
        start += sida


def uppdatera(tabell, nyckel, varde, data):
    return _anrop("PATCH", tabell, data, {"Prefer": "return=minimal"}, {nyckel: f"eq.{varde}"})
