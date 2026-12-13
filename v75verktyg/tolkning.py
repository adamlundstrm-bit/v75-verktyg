"""Gör om ATG:s rå-JSON till enkla, förutsägbara dicts som resten av verktyget använder."""
import datetime as dt

from .atg import g, tal, kmtid_sek, odds_tal, andel, namn

UNDERLAG = {
    "light": "lätt", "good": "god", "normal": "normal", "heavy": "tung", "slow": "tung",
    "winter": "vinterbana", "soft": "mjuk", "wet": "blöt",
}


def _ar_stat(stat_block, ar):
    """Läser {'years': {'2026': {'starts':..,'placement':{'1':..}}}} -> (starter, segrar, topp3, vinst%)"""
    years = g(stat_block, "years", standard={}) or {}
    rad = years.get(str(ar)) or {}
    starter = tal(rad.get("starts"), 0) or 0
    plac = rad.get("placement") or rad.get("placements") or {}
    segrar = tal(plac.get("1") if isinstance(plac, dict) else None)
    if segrar is None:
        segrar = tal(rad.get("wins"))
    andra = tal(plac.get("2"), 0) if isinstance(plac, dict) else 0
    tredje = tal(plac.get("3"), 0) if isinstance(plac, dict) else 0
    vinstp = tal(rad.get("winPercentage"))
    if vinstp is not None and vinstp > 100:     # lagras ibland i hundradelar
        vinstp /= 100.0
    if segrar is None and vinstp is not None and starter:
        segrar = round(vinstp / 100.0 * starter)
    return {
        "starter": int(starter),
        "segrar": int(segrar or 0),
        "topp3": int((segrar or 0) + (andra or 0) + (tredje or 0)),
        "pengar": tal(rad.get("earnings"), 0) or 0,
    }


def _person_vinst(person, ar):
    """Vinstandel för kusk/tränare, utjämnad mot ~10 % så få starter inte ger extremvärden."""
    stat = g(person, "statistics", standard={}) or {}
    nu, fg = _ar_stat(stat, ar), _ar_stat(stat, ar - 1)
    starter = nu["starter"] + 0.5 * fg["starter"]
    segrar = nu["segrar"] + 0.5 * fg["segrar"]
    if starter <= 0:
        return None
    return (segrar + 3.0) / (starter + 30.0)


def _historik_poster(detalj):
    """Hittar listan med tidigare starter i svaret från races/{id}/start/{n}."""
    for vag in (("horse", "results", "records"), ("results", "records"), ("horse", "records"),
                ("records",), ("horse", "results")):
        lst = g(detalj, *vag)
        if isinstance(lst, list):
            return lst
    return []


def _kusk_namn(r):
    for kandidat in (r.get("driver"), g(r, "start", "driver"), g(r, "start", "driverName"), r.get("driverName")):
        if isinstance(kandidat, dict):
            n = namn(kandidat)
            if n:
                return n
        elif isinstance(kandidat, str) and kandidat.strip():
            return kandidat.strip()
    return ""


def tolka_historik(detalj, fore_datum=None):
    ut = []
    for r in _historik_poster(detalj):
        if not isinstance(r, dict):
            continue
        datum = str(r.get("date") or g(r, "race", "date") or g(r, "race", "startTime") or "")[:10]
        if fore_datum and datum and datum >= fore_datum:
            continue    # aldrig "facit" från loppet självt eller senare (viktigt i backtest)
        plac_raw = r.get("place") if r.get("place") is not None else g(r, "result", "place")
        placering = None
        try:
            placering = int(str(plac_raw).strip()) if plac_raw not in (None, "") else None
        except ValueError:
            placering = None
        galopp = bool(r.get("galloped") or g(r, "result", "galloped"))
        diskad = bool(r.get("disqualified") or g(r, "result", "disqualified"))
        ut.append({
            "datum": datum,
            "placering": placering,      # 0/None = oplacerad
            "kmtid": kmtid_sek(r.get("kmTime") or g(r, "result", "kmTime")),
            "galopp": galopp,
            "diskad": diskad,
            "startmetod": g(r, "race", "startMethod") or r.get("startMethod"),
            "distans": tal(g(r, "start", "distance") or r.get("distance")),
            "spar": tal(g(r, "start", "postPosition") or r.get("postPosition")),
            "bana": g(r, "track", "name") or "",
            "odds": tal(r.get("odds")),
            "kusk": _kusk_namn(r),
        })
    ut.sort(key=lambda x: x["datum"], reverse=True)
    return ut


def tolka_omgang(spel, spelform):
    """games/{id} -> {'id','spelform','datum','lopp':[...]}."""
    datum = str(g(spel, "races", 0, "date") or g(spel, "races", 0, "startTime") or "")[:10]
    if not datum:
        sid = str(spel.get("id", ""))
        delar = sid.split("_")
        datum = delar[1] if len(delar) > 1 else dt.date.today().isoformat()
    try:
        ar = int(datum[:4])
    except ValueError:
        ar = dt.date.today().year

    lopp_lista = []
    for i, lopp in enumerate(g(spel, "races", standard=[]) or []):
        if not isinstance(lopp, dict):
            continue
        grunddistans = tal(lopp.get("distance"))
        starts = [s for s in (lopp.get("starts") or []) if isinstance(s, dict)]
        odds = odds_tal([g(s, "pools", "vinnare", "odds") for s in starts])
        slutodds = odds_tal([g(s, "result", "finalOdds") for s in starts])
        hastar = []
        for s, o, so in zip(starts, odds, slutodds):
            hast = s.get("horse") or {}
            fram, bak = g(hast, "shoes", "front") or {}, g(hast, "shoes", "back") or {}
            distans = tal(s.get("distance"), grunddistans)
            plac = g(s, "result", "place")
            if plac is None:
                plac = g(s, "result", "finishOrder")
            try:
                plac = int(plac) if plac not in (None, "") else None
            except (TypeError, ValueError):
                plac = None
            hstat = hast.get("statistics") or {}
            hastar.append({
                "nr": int(tal(s.get("number"), 0) or 0),
                "namn": hast.get("name") or "?",
                "hast_id": hast.get("id"),
                "spar": tal(s.get("postPosition")),
                "distans": distans,
                "tillagg": (distans - grunddistans) if (distans and grunddistans) else 0,
                "kusk": namn(s.get("driver")),
                "tranare": namn(hast.get("trainer")),
                "odds": o,
                "v_andel": andel(g(s, "pools", spelform, "betDistribution")),
                "struken": bool(s.get("scratched") or g(s, "result", "scratched")),
                "barfota_fram": fram.get("hasShoe") is False,
                "barfota_bak": bak.get("hasShoe") is False,
                "skor_andrad": bool(fram.get("changed") or bak.get("changed")),
                "vagn": g(hast, "sulky", "type", "text") or g(hast, "sulky", "type", "code") or "",
                "vagn_andrad": bool(g(hast, "sulky", "type", "changed") or g(hast, "sulky", "changed")),
                "pengar": tal(hast.get("money"), 0) or 0,
                "alder": tal(hast.get("age")),
                "stat_nu": _ar_stat(hstat, ar),
                "stat_fg": _ar_stat(hstat, ar - 1),
                "rekord": kmtid_sek(g(hast, "record", "time") or g(hast, "record")),
                "kusk_vinst": _person_vinst(s.get("driver"), ar),
                "tranare_vinst": _person_vinst(hast.get("trainer"), ar),
                "historik": [],
                "resultat_plac": plac,
                "slutodds": so,
            })
        # strukna enligt loppets resultatlista
        strukna = set(g(lopp, "result", "scratchings", standard=[]) or [])
        for h in hastar:
            if h["nr"] in strukna:
                h["struken"] = True
        underlag_raw = g(lopp, "track", "condition") or ""
        lopp_lista.append({
            "avd": i + 1,
            "id": lopp.get("id"),
            "nummer": lopp.get("number"),
            "namn": lopp.get("name") or "",
            "distans": grunddistans,
            "startmetod": (lopp.get("startMethod") or "").lower(),   # 'auto' / 'volte'
            "bana": g(lopp, "track", "name") or "",
            "bana_id": g(lopp, "track", "id"),
            "underlag": UNDERLAG.get(str(underlag_raw).lower(), str(underlag_raw)),
            "starttid": lopp.get("startTime") or "",
            "sport": lopp.get("sport") or "trot",
            "status": lopp.get("status") or "",
            "hastar": hastar,
        })
    banor = sorted({l["bana"] for l in lopp_lista if l["bana"]})
    return {
        "utdelning": tolka_utdelning(spel, spelform),
        "id": spel.get("id"),
        "spelform": spelform,
        "datum": datum,
        "bana": ", ".join(banor),
        "status": spel.get("status") or "",
        "omsattning": tal(g(spel, "pools", spelform, "turnover")),
        "lopp": lopp_lista,
    }


def tolka_utdelning(spel, spelform):
    """Utdelning per rad i kr för 7/6/5 rätt (ATG lagrar öre). None om omgången inte är klar.
    0 kr = ingen utdelning på den nivån (t.ex. jackpot)."""
    payouts = g(spel, "pools", spelform, "result", "payouts")
    if not isinstance(payouts, dict) or not payouts:
        return None
    ut = {}
    for k, v in payouts.items():
        belopp = tal(v.get("payout") if isinstance(v, dict) else v)
        try:
            ut[str(int(k))] = round(belopp / 100.0, 2) if belopp is not None else 0.0
        except (TypeError, ValueError):
            continue
    return ut or None


def vinnare(lopp):
    """Startnummer för vinnaren i ett avgjort lopp (None om ej klart)."""
    for h in lopp["hastar"]:
        if h.get("resultat_plac") == 1:
            return h["nr"]
    return None
