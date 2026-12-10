"""Hämtning från ATG:s öppna racinginfo-data, med cache, omförsök och tolerant tolkning.

ATG:s JSON är inte officiellt dokumenterad och fält kan saknas eller byta form.
Alla läsningar här går därför via säkra hjälpfunktioner som aldrig kastar fel på
saknade fält; saknas något blir värdet None och modellen behandlar det som neutralt.
"""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request

from . import config

_senaste_anrop = 0.0


class HamtningsFel(Exception):
    pass


def _cache_sokvag(url):
    os.makedirs(config.CACHE_MAPP, exist_ok=True)
    return os.path.join(config.CACHE_MAPP, hashlib.sha1(url.encode()).hexdigest() + ".json")


def hamta_json(url, max_alder_sek=600, forsok=3):
    """Hämtar JSON. Cache: färska anrop återanvänds i max_alder_sek (None = för alltid)."""
    global _senaste_anrop
    sokvag = _cache_sokvag(url)
    if os.path.exists(sokvag):
        alder = time.time() - os.path.getmtime(sokvag)
        if max_alder_sek is None or alder < max_alder_sek:
            try:
                with open(sokvag, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass  # trasig cache, hämta igen

    senaste_fel = None
    for i in range(forsok):
        vanta = config.ANROP_PAUS_SEK - (time.time() - _senaste_anrop)
        if vanta > 0:
            time.sleep(vanta)
        _senaste_anrop = time.time()
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (privat V75-analys)",
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
            })
            with urllib.request.urlopen(req, timeout=config.TIMEOUT_SEK) as svar:
                ra = svar.read()
                if svar.headers.get("Content-Encoding") == "gzip":
                    ra = gzip.decompress(ra)
                data = json.loads(ra.decode("utf-8"))
            try:
                with open(sokvag, "w", encoding="utf-8") as f:
                    json.dump(data, f)
            except OSError:
                pass
            return data
        except urllib.error.HTTPError as e:
            senaste_fel = e
            if e.code == 404:
                raise HamtningsFel(f"Finns inte (404): {url}") from e
            if e.code in (403, 451):
                raise HamtningsFel(
                    f"ATG nekade anropet ({e.code}). Kör från en svensk anslutning om du kör i molnet.") from e
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            senaste_fel = e
        time.sleep(2 * (i + 1))
    # Sista utväg: gammal cache är bättre än inget
    if os.path.exists(sokvag):
        try:
            with open(sokvag, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    raise HamtningsFel(f"Kunde inte hämta {url}: {senaste_fel}")


# ---------- säkra läsare ----------

def g(obj, *nycklar, standard=None):
    """Säker nästlad läsning: g(start, 'horse', 'shoes', 'front', 'hasShoe')."""
    for n in nycklar:
        if isinstance(obj, dict):
            obj = obj.get(n)
        elif isinstance(obj, list) and isinstance(n, int) and -len(obj) <= n < len(obj):
            obj = obj[n]
        else:
            return standard
        if obj is None:
            return standard
    return obj


def tal(v, standard=None):
    try:
        if v is None or isinstance(v, bool):
            return standard
        return float(v)
    except (TypeError, ValueError):
        try:
            return float(str(v).replace(",", ".").strip())
        except (TypeError, ValueError):
            return standard


def kmtid_sek(v):
    """{'minutes':1,'seconds':12,'tenths':4} -> 72.4 (sek/km). Koder som 'u', 'dist', 'kub' -> None."""
    if isinstance(v, dict):
        m, s, t = tal(v.get("minutes"), 0), tal(v.get("seconds")), tal(v.get("tenths"), 0)
        if s is None or v.get("code"):
            return None
        total = m * 60 + s + t / 10
        return total if 55 < total < 110 else None
    if isinstance(v, str):
        # Format: "1.12,4", "1:12.4", "12,4" (förkortat = 1.12,4), "12,4a" (a = autostart)
        m = re.search(r"(?:(\d)[.:])?(\d{1,2})[,.](\d)", v)
        if not m:
            return None
        minuter = int(m.group(1)) if m.group(1) else 1
        total = minuter * 60 + int(m.group(2)) + int(m.group(3)) / 10
        return total if 55 < total < 110 else None
    n = tal(v)
    return n if n is not None and 55 < n < 110 else None


def odds_tal(raw_lista):
    """ATG lagrar odds x100 (ibland x1000). Väljer skala per lopp. Returnerar lista av decimalodds/None."""
    giltiga = [tal(r) for r in raw_lista if tal(r) and tal(r) > 0]
    if not giltiga:
        return [None] * len(raw_lista)
    skala = 1000.0 if min(giltiga) >= 1000 else (100.0 if min(giltiga) >= 100 else 1.0)
    ut = []
    for r in raw_lista:
        x = tal(r)
        ut.append(round(x / skala, 2) if x and x > 0 else None)
    return ut


def andel(raw):
    """betDistribution lagras i hundradels procent: 2534 -> 0.2534."""
    x = tal(raw)
    if x is None or x < 0:
        return None
    return x / 10000.0


def namn(person):
    if not isinstance(person, dict):
        return ""
    fn, en = person.get("firstName") or "", person.get("lastName") or ""
    if fn or en:
        return f"{fn} {en}".strip()
    return person.get("name") or person.get("shortName") or ""


# ---------- ATG-anrop ----------

def kalender(datum):
    return hamta_json(f"{config.ATG_BAS}/calendar/day/{datum}", max_alder_sek=3600)


def spelomgang(spel_id, max_alder_sek=300):
    return hamta_json(f"{config.ATG_BAS}/games/{spel_id}", max_alder_sek=max_alder_sek)


def start_detaljer(lopp_id, startnummer, max_alder_sek=6 * 3600):
    return hamta_json(f"{config.ATG_BAS}/races/{lopp_id}/start/{startnummer}", max_alder_sek=max_alder_sek)


def spel_id_for_dag(datum, spelformer):
    """Returnerar [(spelform, spel_id)] för en dag."""
    try:
        kal = kalender(datum)
    except HamtningsFel:
        return []
    spel = g(kal, "games", standard={}) or {}
    ut = []
    for form in spelformer:
        for omg in spel.get(form, []) or []:
            if isinstance(omg, dict) and omg.get("id"):
                ut.append((form, omg["id"]))
    return ut


def nasta_omgang(spelform=config.SPELFORM, fran=None, dagar_fram=10):
    dag = fran or dt.date.today()
    for i in range(dagar_fram + 1):
        d = (dag + dt.timedelta(days=i)).isoformat()
        for form, sid in spel_id_for_dag(d, [spelform]):
            return sid
    raise HamtningsFel(f"Hittade ingen {spelform}-omgång de närmaste {dagar_fram} dagarna.")
