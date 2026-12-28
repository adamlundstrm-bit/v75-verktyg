"""Travnyheter från svenska, norska och danska medier, kopplade till hästarna i omgången.

Läser bara tidningarnas öppna RSS-flöden: rubrik, ingress, tid och länk. Artiklar bakom
betalvägg öppnas aldrig. Nyheterna visas i rapporten och sparas med förslaget, men ändrar
inte hästarnas chanser: det finns ännu inget facit som visar hur mycket en nyhet är värd.
"""
import datetime as dt
import html
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime


KALLOR = [
    # (namn, land, adresser)
    ("Sulkysport", "SE", ["https://sulkysport.se/feed/", "https://sulkysport.se/feed/?paged=2",
                          "https://sulkysport.se/feed/?paged=3"]),
    ("Trav og Galopp-Nytt", "NO", ["https://tgn.no/rss"]),
    ("Trav365", "NO", ["https://trav365.no/rss"]),
    ("Travservice", "DK", ["https://travservice.dk/feed/", "https://travservice.dk/feed/?paged=2"]),
]
MAX_ALDER = dt.timedelta(days=10)
MAX_ALDER_OMGANG = dt.timedelta(days=3)
MAX_PER_HAST = 3
MAX_OMGANG = 4
MAX_BYTE = 5_000_000
TIMEOUT_SEK = 10
PAUS_SEK = 2.0      # norska tidningarnas robots.txt ber om 2 s mellan anropen

_LIKA = str.maketrans({"ø": "ö", "Ø": "Ö", "æ": "ä", "Æ": "Ä", "’": "'", "´": "'", "`": "'"})


def _ren(txt):
    txt = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(txt or "")))
    return re.sub(r"\s+", " ", txt).strip()


def _tid(txt):
    txt = (txt or "").strip()
    if not txt:
        return None
    try:
        t = parsedate_to_datetime(txt)
    except (TypeError, ValueError):
        try:
            t = dt.datetime.fromisoformat(txt.replace("Z", "+00:00"))
        except ValueError:
            return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def tolka_flode(xml_data, kalla, land):
    """RSS 2.0 -> [{'rubrik','text','lank','tid','kalla','land'}] där text = allt i posten
    (rubrik, ingress, bildtext). Poster utan tid eller https-länk hoppas över."""
    ut = []
    for post in ET.fromstring(xml_data).iter("item"):
        rubrik, lank, tid = _ren(post.findtext("title")), (post.findtext("link") or "").strip(), _tid(post.findtext("pubDate"))
        if rubrik and tid and lank.startswith("https://"):
            ut.append({"rubrik": rubrik, "text": _ren(" . ".join(post.itertext())), "lank": lank,
                       "tid": tid, "kalla": kalla, "land": land})
    return ut


def _hamta(url):
    req = urllib.request.Request(url, headers={"User-Agent": "V75-analys (privat RSS-lasare)", "Accept": "*/*"})
    for forsok in (1, 2):   # Sulkysport svarar ibland 415 på ett helt vanligt anrop
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEK) as svar:
                return svar.read(MAX_BYTE)
        except OSError:
            if forsok == 2:
                raise
            time.sleep(PAUS_SEK)


def hamta_nyheter(logg=lambda *_: None, hamtare=None):
    """Alla poster från alla källor, nyast först. En källa som inte svarar stoppar aldrig analysen."""
    poster, sedda = [], set()
    for namn, land, adresser in KALLOR:
        antal = 0
        for i, url in enumerate(adresser):
            if i and not hamtare:
                time.sleep(PAUS_SEK)
            try:
                nya = tolka_flode((hamtare or _hamta)(url), namn, land)
            except Exception as e:
                logg(f"  nyheter: {namn} svarade inte ({e})")
                break
            for p in nya:
                nyckel = p["rubrik"].lower()
                if nyckel not in sedda:
                    sedda.add(nyckel)
                    poster.append(p)
                    antal += 1
        logg(f"  nyheter: {antal} från {namn}")
    return sorted(poster, key=lambda p: p["tid"], reverse=True)


def _monster(namn):
    """Sökmönster för ett namn. Ett ensamt ord måste stå med stor bokstav i texten,
    annars blir vanliga ord (t.ex. hästen Monrad mot 'monrad') träffar av misstag."""
    namn = re.sub(r"\([A-Za-z]{2,3}\)|\*", " ", namn or "")
    ord_ = namn.translate(_LIKA).split()
    if not ord_ or len("".join(ord_)) < 4:
        return None
    if len(ord_) == 1:
        o = ord_[0]
        karna = f"(?:{re.escape(o[0].upper() + o[1:].lower())}|{re.escape(o.upper())}|{re.escape(o)})"
        flaggor = 0
    else:
        karna, flaggor = r"\s+".join(re.escape(o) for o in ord_), re.IGNORECASE
    return re.compile(rf"(?<!\w){karna}(?:'?s)?(?!\w)", flaggor)


def _visning(p, om):
    return {"om": om, "rubrik": p["rubrik"], "lank": p["lank"], "kalla": p["kalla"], "land": p["land"],
            "tid": p["tid"].isoformat()}


def _bana(txt):
    return txt.translate(_LIKA).lower().replace("aa", "å")


def koppla(omg, poster, nu):
    """Lägger h['nyheter'] på varje häst (om hästen först, sedan om tränaren) och omg['nyheter'] med
    artiklar om själva omgången. Tränaren måste stå i rubriken och kuskar är inte med: de nämns i var och
    varannan artikel om andra hästar.
    Tar bara med det som var publicerat före nu, så en nyhet aldrig kan vara facit. Returnerar antal hästar med nyhet."""
    farska = [(p, p["text"].translate(_LIKA)) for p in poster if nu - MAX_ALDER <= p["tid"] <= nu]
    banor = {_bana(l["bana"]) for l in omg["lopp"] if l.get("bana")}
    omg["nyheter"] = [_visning(p, "omgången") for p, _ in farska
                      if nu - p["tid"] <= MAX_ALDER_OMGANG and omg["spelform"].lower() in p["text"].lower()
                      and any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", _bana(p["text"])) for b in banor)][:MAX_OMGANG]
    traffade = 0
    for lopp in omg["lopp"]:
        for h in lopp["hastar"]:
            valda, lankar = [], set()
            for om, namn in (("häst", h["namn"]), ("tränare", h.get("tranare"))):
                if om != "häst" and len((namn or "").split()) < 2:
                    continue    # bara efternamn är för osäkert
                m = _monster(namn)
                for p, text in farska if m else []:
                    if p["lank"] not in lankar and m.search(text if om == "häst" else p["rubrik"].translate(_LIKA)):
                        lankar.add(p["lank"])
                        valda.append(_visning(p, om))
            h["nyheter"] = valda[:MAX_PER_HAST]
            traffade += any(n["om"] == "häst" for n in valda)
    return traffade
