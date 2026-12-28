"""Travnyheter från svenska, norska och danska medier, inräknade i hästarnas chanser.

Läser bara tidningarnas öppna RSS-flöden (rubrik, ingress, bildtext). Artiklar bakom betalvägg
öppnas aldrig. Meningar som nämner en häst bedöms som positiva, negativa eller neutrala med
ordlistorna nedan, och modell.py flyttar chansen med högst config.NYHET_STYRKA.
Styrkan är en försiktig gissning, inte framräknad ur facit. Nyheterna sparas med förslaget
så att effekten kan mätas när fler omgångar är rättade.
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
MAX_BYTE = 5_000_000
TIMEOUT_SEK = 10
# Ordstammar på svenska, norska och danska (efter _LIKA: ø -> ö, æ -> ä)
POSITIVA = re.compile(r"\b(?:(?:stor|topp?|kanon|kjempe|super|vinnar|vinner)form|i form\b|bra form|god form|fin form|fint slag|"
                      r"(?:stor|god|bra|fin) (?:vinst|vinner|seiers)?(?:chans|sjans|chance)|vinstchans|vinnersjans|"
                      r"seierssjans|vinderchance|optimist|tror på|tippar|tipser|spelvärd|spillverd|skrällbud|outsider|"
                      r"vass\b|imponer|övertyg|overbevis|storartad|bankeren|ukens banker|veckans spik)", re.I)
NEGATIVA = re.compile(r"\b(?:skada[dt]?\b|skadet|skade\b|struken|stryks|ströket|afmeldt|utgår\b|halt\b|halter|"
                      r"sjuk|syk\b|syg\b|feber|hosta|formsvag|ur form|ute av form|besvik|skuff|tveksam|usikker|osäker|"
                      r"avstår|dropper\b|pessimist|problem)", re.I)
NEKANDE = re.compile(r"\b(?:inte|ikke|ej|ingen|aldrig|aldri|utan|uten|uden)\b", re.I)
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
    for forsok in (1, 2):   # Sulkysport svarar ibland 415 eller med en webbsida
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEK) as svar:
                data = svar.read(MAX_BYTE)
            if b"<rss" not in data[:2000]:
                raise OSError("svarade med något annat än ett RSS-flöde")
            return data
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


def bedom_mening(mening):
    if NEKANDE.search(mening):
        return 0
    return bool(POSITIVA.search(mening)) - bool(NEGATIVA.search(mening))


def bedom(text, monster):
    """+1, -1 eller 0 för hur texten talar om hästen. Bara meningar som nämner hästen räknas.
    Är meningen motsägelsefull eller nekande ("ikke i form") blir den neutral hellre än gissad."""
    summa = 0
    for mening in re.split(r"(?<=[.!?])\s+", text):
        if monster.search(mening):
            summa += bedom_mening(mening)
    return max(-1, min(1, summa))


def koppla(omg, poster, nu):
    """Lägger h['nyheter'] och h['nyhet_signal'] (-1, 0 eller 1) på varje häst.
    Tar bara med det som var publicerat före nu, så en nyhet aldrig kan vara facit.
    Returnerar (antal hästar med nyhet, antal hästar vars chans påverkas)."""
    farska = [(p, p["text"].translate(_LIKA)) for p in poster if nu - MAX_ALDER <= p["tid"] <= nu]
    namn = [m for m in (_monster(h["namn"]) for l in omg["lopp"] for h in l["hastar"]) if m]
    antal_hastar = [sum(1 for m in namn if m.search(text)) for _, text in farska]
    med_nyhet = paverkade = 0
    for lopp in omg["lopp"]:
        for h in lopp["hastar"]:
            m = _monster(h["namn"])
            # Handlar artikeln bara om den här hästen gäller även rubriken, fast namnet inte står där
            h["nyheter"] = [{"rubrik": p["rubrik"], "lank": p["lank"], "kalla": p["kalla"], "land": p["land"],
                             "tid": p["tid"].isoformat(), "signal": bedom(text, m) or (bedom_mening(p["rubrik"].translate(_LIKA)) if antal == 1 else 0)}
                            for (p, text), antal in zip(farska, antal_hastar) if m and m.search(text)]
            h["nyhet_signal"] = max(-1, min(1, sum(n["signal"] for n in h["nyheter"])))
            med_nyhet += bool(h["nyheter"])
            paverkade += bool(h["nyhet_signal"])
    return med_nyhet, paverkade
