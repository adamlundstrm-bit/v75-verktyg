"""Jämför sätt att välja spikar per risknivå mot facit (backtest --nivatest). Ändrar inget i förslagen.

Storfavorit = lopp där folkets mest spelade häst har minst STORFAVORIT av spelet.
Varje variant är en nivå i system.py plus ett lägsta antal hästar i vissa lopp.
"""
import math
import random

from . import atg, historik, modell, resultat, system as sysmod, tolkning

STORFAVORIT = 0.45
OPPET = 0.45            # favoritens chans måste vara lägre än så för att loppet ska räknas som öppet


def _folkfavorit(avd):
    return max(avd, key=lambda h: h.get("v_andel") or 0.0)


def _krav_ingen(analys):
    return [1] * len(analys)


def _krav_storfavorit(minst):
    """Adams idé: minst så här många hästar i storfavoriternas lopp, så spikarna hamnar i spridda lopp."""
    def krav(analys):
        return [minst if _folkfavorit(a)["v_andel"] >= STORFAVORIT else 1 for a in analys]
    return krav


def _krav_overspelad(analys):
    """Gardera bara storfavoriter som folket spelar mer än oddsen motiverar."""
    ut = []
    for a in analys:
        f = _folkfavorit(a)
        ut.append(2 if f["v_andel"] >= STORFAVORIT and f["p"] < f["v_andel"] else 1)
    return ut


def _krav_varde_oppet(analys):
    """Spik bara i öppna lopp där den främst rankade hästen har större chans än folket tror."""
    ut = []
    for a in analys:
        topp = max(a, key=lambda h: h["p"] * (h["p"] / max(h["v_andel"], 0.005)) ** sysmod.NIVAER["hog"][0])
        ut.append(1 if topp["p"] < OPPET and topp["p"] > topp["v_andel"] else 2)
    return ut


def _krav_mixat(analys):
    """Högst en storfavorit som spik (den med störst chans), övriga storfavoriter garderas."""
    stora = [i for i, a in enumerate(analys) if _folkfavorit(a)["v_andel"] >= STORFAVORIT]
    behall = max(stora, key=lambda i: _folkfavorit(analys[i])["p"], default=None)
    return [2 if i in stora and i != behall else 1 for i in range(len(analys))]


VARIANTER = [
    # namn, nivå, krav
    ("saker idag", "saker", _krav_ingen),
    ("standard idag", "standard", _krav_ingen),
    ("standard mixat", "standard", _krav_mixat),
    ("hog idag", "hog", _krav_ingen),
    ("hog storfav 2+", "hog", _krav_storfavorit(2)),
    ("hog storfav 3+", "hog", _krav_storfavorit(3)),
    ("hog overspelad", "hog", _krav_overspelad),
    ("hog varde oppet", "hog", _krav_varde_oppet),
]


def radpris(spel_id):
    form, datum = spel_id.split("_")[:2]
    if form == "V75":
        return 0.60 if datum >= "2026-11-28" else 0.50
    return {"V85": 0.50, "V86": 0.25, "V64": 1.0, "V65": 1.0}.get(form, 1.0)


def forbered(con, spel, lopp_fran_db, logg):
    """[{spel_id, analys, signaler, vinnare, utdelning}] med bara data från före varje omgång."""
    data, hoppade = [], 0
    for sid in spel:
        lopp = lopp_fran_db(con, sid)
        analys, signaler = [], []
        for l in lopp:
            hist = historik.liknande_stat(con, l, l["_temp"], l["_datum"])
            hastar = modell.analysera_lopp(l, None, hist, None, datum=l["_datum"])
            analys.append(hastar)
            signaler.append(sysmod.lopp_signal(hastar, hist))
        # alla avdelningar krävs, annars stämmer inte antal rätt mot utdelningen
        form = sid.split("_")[0]
        vantat = {"V75": 7, "GS75": 7, "V85": 8, "V86": 8, "V64": 6, "V65": 6}.get(form)
        if len(lopp) != vantat or any(not a or any(h["v_andel"] is None for h in a)
                                      or sum(h["v_andel"] for h in a) <= 0 for a in analys):
            hoppade += 1
            continue
        try:
            utd = tolkning.tolka_utdelning(atg.spelomgang(sid, max_alder_sek=None), form)
        except atg.HamtningsFel as e:
            logg(f"  ingen utdelning för {sid}: {e}")
            utd = None
        data.append({"spel_id": sid, "analys": analys, "signaler": signaler,
                     "vinnare": [l["_vinnare"] for l in lopp], "utdelning": utd})
    logg(f"{len(data)} omgångar förberedda, {hoppade} hoppades över (saknar avdelning eller spelprocent), "
         f"{sum(1 for d in data if d['utdelning'])} har utdelning.")
    return data


def _ett(omg, niva, krav, rader):
    analys = omg["analys"]
    s = sysmod.bygg_system(analys, niva, max_rader_=rader, signaler=omg["signaler"], krav=krav(analys))
    k = len(analys)
    ratt = sum(v in avd for v, avd in zip(omg["vinnare"], s["valda"]))
    spikar = []
    for a, avd, v in zip(analys, s["valda_hastar"], omg["vinnare"]):
        if len(avd) == 1:
            fav = _folkfavorit(a)
            spikar.append({"p": avd[0]["p"], "holl": avd[0]["nr"] == v, "favorit": avd[0]["nr"] == fav["nr"],
                           "stor": fav["v_andel"] >= STORFAVORIT})
    # Förväntad andel av 7-rättspotten per satsad rad, om oddsen har rätt (1,0 = som folket i snitt)
    varde = math.prod(sum(h["p"] / max(h["v_andel"], 0.002) for h in avd) for avd in s["valda_hastar"]) / s["rader"]
    vinst = resultat.vinst(s["valda"], omg["vinnare"], omg["utdelning"])
    return {"k": k, "ratt": ratt, "p_alla": s["p_alla_ratt"], "varde": varde, "spikar": spikar,
            "utd_alla": varde * s["rader"] / s["p_alla_ratt"],
            "kostnad": s["rader"] * radpris(omg["spel_id"]), "vinst": vinst}


def _intervall(diff, n=2000):
    """95 %-intervall för en parad snittskillnad (bootstrap över omgångar)."""
    r = random.Random(1)
    m = sorted(sum(r.choices(diff, k=len(diff))) / len(diff) for _ in range(n))
    return m[int(n * 0.025)], m[int(n * 0.975)]


def favoritrapport(data):
    ut = ["Folkets favorit per lopp, efter andel av spelet (spelat | chans enligt odds | vann):"]
    for lag, hog in ((0, .25), (.25, .35), (.35, .45), (.45, .55), (.55, .65), (.65, 1.01)):
        f = [(_folkfavorit(a), v) for d in data for a, v in zip(d["analys"], d["vinnare"])]
        f = [(h, v) for h, v in f if lag <= h["v_andel"] < hog]
        if f:
            n = len(f)
            ut.append(f"  {lag * 100:3.0f}-{min(hog, 1) * 100:3.0f} %: {n:>4} lopp | {sum(h['v_andel'] for h, _ in f) / n * 100:4.1f} %"
                      f" | {sum(h['p'] for h, _ in f) / n * 100:4.1f} % | {sum(h['nr'] == v for h, v in f) / n * 100:4.1f} %")
    return "\n".join(ut)


def kor(data, insatser, radpris_nu):
    delar = [favoritrapport(data)]
    for insats in insatser:
        rader = max(1, int(insats / radpris_nu + 1e-9))
        res = {namn: [_ett(o, niva, krav, rader) for o in data] for namn, niva, krav in VARIANTER}
        delar.append(f"\nInsats {insats:.0f} kr (max {rader} rader), {len(data)} omgångar\n"
                     f"{'variant':<16}{'snitt':>6}{'alla':>5}{'-1':>4}{'-2':>4}{'vantat':>8}{'varde':>7}{'utd/tr':>8}"
                     f"{'spik/omg':>9}{'holl':>6}{'vantat':>7}{'favorit':>8}{'storfav':>8}{'ater':>6}{'utan max':>9}  skillnad i ratt mot idag")
        for namn, niva, _ in VARIANTER:
            r = res[namn]
            n = len(r)
            sp = [x for o in r for x in o["spikar"]]
            ns = max(len(sp), 1)
            med = [o for o in r if o["vinst"] is not None]
            kost = sum(o["kostnad"] for o in med) or 1
            vinster = [o["vinst"] for o in med] or [0]
            bas = res[f"{niva} idag"]
            diff = [a["ratt"] - b["ratt"] for a, b in zip(r, bas)]
            jmf = "" if namn.endswith("idag") else "{:+.2f} ({:+.2f} till {:+.2f})".format(sum(diff) / n, *_intervall(diff))
            p = sum(o["p_alla"] for o in r)
            delar.append(
                f"{namn:<16}{sum(o['ratt'] for o in r) / n:>6.2f}{sum(o['ratt'] == o['k'] for o in r):>5}"
                f"{sum(o['ratt'] == o['k'] - 1 for o in r):>4}{sum(o['ratt'] == o['k'] - 2 for o in r):>4}"
                f"{p:>8.2f}{sum(o['varde'] for o in r) / n:>7.2f}{sum(o['utd_alla'] * o['p_alla'] for o in r) / p:>8.0f}"
                f"{len(sp) / n:>9.2f}{sum(x['holl'] for x in sp) / ns * 100:>5.0f}%{sum(x['p'] for x in sp) / ns * 100:>6.0f}%"
                f"{sum(x['favorit'] for x in sp) / ns * 100:>7.0f}%{sum(x['stor'] for x in sp) / ns * 100:>7.0f}%"
                f"{sum(vinster) / kost * 100:>5.0f}%{(sum(vinster) - max(vinster)) / kost * 100:>8.0f}%  {jmf}")
    delar.append("""
snitt = antal rätt i snitt. alla/-1/-2 = omgångar med alla rätt, ett fel, två fel. första 'vantat' = förväntat antal med alla rätt.
varde = förväntad andel av potten för alla rätt per satsad rad om oddsen stämmer (före ATG:s avdrag, 1,0 = som folket).
utd/tr = förväntad utdelning när alla rätt sitter, i radinsatser före avdrag. holl/vantat = spikar som vann / borde vunnit.
favorit = andel spikar på folkets favorit. storfav = andel spikar i storfavoritlopp.
ater = verklig återbetalning med ATG:s utdelning, 'utan max' = samma men utan den största vinsten.""")
    return "\n".join(delar)
