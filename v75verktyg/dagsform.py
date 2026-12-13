"""Dagsform och andra "färska" faktorer per häst.

1. Vila och belastning   – dagar sedan senaste start, antal starter senaste 60 dagarna
2. Formkurva             – blir km-tiderna bättre eller sämre
3. Tränar-/kuskform      – segrar senaste 30 dagarna (ur historikdatabasen)
4. Kuskbyte              – byte till en bättre (eller sämre) kusk jämfört med senaste start
5. Bana och distans      – hästens resultat på just den här banan och distansen
6. Oddsrörelse           – har hästen spelats ner eller upp under dagen

Varje funktion returnerar ett råvärde (None = okänt = neutralt) och ev. motiveringstext.
Råvärdena z-poängsätts sedan inom loppet i modell.py.
"""
import datetime as dt
import math


def _dag(txt):
    try:
        return dt.date.fromisoformat(str(txt)[:10])
    except (TypeError, ValueError):
        return None


def _efternamn(namn):
    delar = str(namn or "").replace(".", " ").split()
    return delar[-1].lower() if delar else ""


def _kmtid_txt(sek):
    m = int(sek // 60)
    s = sek - 60 * m
    return f"{m}.{int(s):02d},{int(round((s - int(s)) * 10)) % 10}"


def distansklass(meter):
    if not meter:
        return None
    return "kort" if meter <= 1800 else ("medel" if meter <= 2300 else "lång")


# ---------- 1. vila och belastning ----------

def vila(h, datum):
    dag = _dag(datum)
    datumlista = [d for d in (_dag(r["datum"]) for r in h["historik"]) if d and dag and d < dag]
    if not dag or not datumlista:
        return None, None, None
    senast = max(datumlista)
    dagar = (dag - senast).days
    starter60 = sum(1 for d in datumlista if (dag - d).days <= 60)
    # Erfarenhetsmässig kurva: 2–6 veckor mellan starterna är bäst
    if dagar < 8:
        v = -0.5
    elif dagar < 14:
        v = 0.0
    elif dagar <= 45:
        v = 0.3
    elif dagar <= 90:
        v = -0.2
    else:
        v = -0.6
    if starter60 >= 5:
        v -= 0.3
    return v, dagar, starter60


def vila_text(dagar, starter60):
    if dagar is None:
        return None, None
    if dagar > 90:
        return None, f"Första start efter {dagar} dagars paus"
    if dagar < 8:
        return None, f"Startade för bara {dagar} dagar sedan"
    if starter60 is not None and starter60 >= 5:
        return None, f"Tät belastning: {starter60} starter senaste 60 dagarna"
    if 14 <= dagar <= 45:
        return f"Lagom vila ({dagar} dagar sedan senaste start)", None
    return None, None


# ---------- 2. formkurva ----------

def formkurva(h):
    """Positivt = snabbare tider i de två senaste starterna än i de två innan (sek/km)."""
    tider = [r["kmtid"] for r in h["historik"][:6] if r.get("kmtid")]
    if len(tider) < 3:
        return None
    nyast = sum(tider[:2]) / 2
    aldre = sum(tider[2:4]) / len(tider[2:4])
    return round(aldre - nyast, 2)


# ---------- 3. tränar- och kuskform ----------

def form30(starter_segrar):
    """(starter, segrar) senaste 30 dagarna -> utjämnad vinstandel. None om okänt."""
    if not starter_segrar:
        return None
    st, se = starter_segrar
    if st <= 0:
        return None
    return (se + 1.0) / (st + 10.0)


# ---------- 4. kuskbyte ----------

def kuskbyte(h, kusk_andel):
    """kusk_andel(efternamn) -> vinstandel eller None. Returnerar (värde, föregående kusk)."""
    if not h["historik"]:
        return None, None
    forra = h["historik"][0].get("kusk") or ""
    if not forra or not h.get("kusk"):
        return None, None
    if _efternamn(forra) == _efternamn(h["kusk"]):
        return 0.0, forra
    nu = h.get("kusk_vinst")
    if nu is None:
        nu = kusk_andel(_efternamn(h["kusk"]))
    fore = kusk_andel(_efternamn(forra))
    if nu is None:
        return None, forra
    if fore is None:
        return (0.5 if nu >= 0.15 else 0.0), forra
    return max(-1.0, min(1.0, (nu - fore) * 8)), forra


# ---------- 5. bana och distans ----------

def bana_distans(h, lopp):
    bana = (lopp.get("bana") or "").lower()
    klass = distansklass(h.get("distans") or lopp.get("distans"))
    pa_bana = [r for r in h["historik"] if bana and r.get("bana") and r["bana"].lower() == bana]
    pa_dist = [r for r in h["historik"] if klass and distansklass(r.get("distans")) == klass]

    def betyg(rader):
        if not rader:
            return None
        se = sum(1 for r in rader if r["placering"] == 1)
        t3 = sum(1 for r in rader if r["placering"] in (1, 2, 3))
        return (se + 0.5 * t3 + 0.3) / (len(rader) + 2.0)

    vals = [v for v in (betyg(pa_bana), betyg(pa_dist)) if v is not None]
    varde = sum(vals) / len(vals) if vals else None
    return varde, pa_bana, pa_dist, klass


def bana_distans_text(lopp, pa_bana, pa_dist, klass):
    plus, minus = [], []

    def rad(rader, etikett):
        se = sum(1 for r in rader if r["placering"] == 1)
        return f"{etikett}: {se} segrar på {len(rader)} starter", se

    if len(pa_bana) >= 2:
        txt, se = rad(pa_bana, lopp.get("bana") or "Banan")
        if se / len(pa_bana) >= 0.3:
            plus.append(txt)
        elif se == 0 and len(pa_bana) >= 4:
            minus.append(txt)
    if len(pa_dist) >= 3:
        txt, se = rad(pa_dist, f"{klass.capitalize()} distans")
        if se / len(pa_dist) >= 0.3:
            plus.append(txt)
        elif se == 0 and len(pa_dist) >= 5:
            minus.append(txt)
    return plus, minus


# ---------- 6. oddsrörelse ----------

def oddsrorelse(p_nu, p_forr):
    if not p_nu or not p_forr or p_forr <= 0:
        return None
    return math.log(p_nu / p_forr)


def oddsrorelse_text(kvot_log, odds_forr, odds_nu, tid):
    if kvot_log is None or not odds_forr or not odds_nu:
        return None, None
    klock = (tid or "")[11:16]
    if kvot_log >= math.log(1.35):
        return f"Spelas ner{(' sedan ' + klock) if klock else ''}: odds {odds_forr:.2f} → {odds_nu:.2f}".replace(".", ","), None
    if kvot_log <= math.log(0.70):
        return None, f"Spelas upp{(' sedan ' + klock) if klock else ''}: odds {odds_forr:.2f} → {odds_nu:.2f}".replace(".", ",")
    return None, None


def berakna(h, lopp, datum, kontext=None):
    """Alla dagsformsfaktorer för en häst. kontext: se huvud.bygg_kontext()."""
    kontext = kontext or {}
    plus, minus = [], []

    v, dagar, st60 = vila(h, datum)
    p, m = vila_text(dagar, st60)
    plus += [p] if p else []
    minus += [m] if m else []

    trend = formkurva(h)
    if trend is not None and trend >= 0.8:
        plus.append(f"Formkurva uppåt: {trend:.1f} s/km snabbare senaste starterna".replace(".", ","))
    elif trend is not None and trend <= -1.0:
        minus.append(f"Tiderna har blivit sämre ({abs(trend):.1f} s/km)".replace(".", ","))

    tf = kontext.get("tranarform", {}).get(h.get("tranare") or "")
    tform = form30(tf)
    if tf and tf[0] >= 5 and tf[1] / tf[0] >= 0.25:
        plus.append(f"Stallet i form: {tf[1]} segrar på {tf[0]} starter senaste 30 dagarna")
    kf = kontext.get("kuskform", {}).get(h.get("kusk") or "")
    kform = form30(kf)

    kb, forra = kuskbyte(h, kontext.get("kusk_andel") or (lambda _e: None))
    if kb is not None and kb >= 0.4 and forra:
        plus.append(f"Kuskbyte uppåt: {h['kusk']} tar över efter {forra}")
    elif kb is not None and kb <= -0.4 and forra:
        minus.append(f"Kuskbyte nedåt (körde förra gången: {forra})")

    bd, pa_bana, pa_dist, klass = bana_distans(h, lopp)
    bp, bm = bana_distans_text(lopp, pa_bana, pa_dist, klass)
    plus += bp
    minus += bm

    snap = kontext.get("snapshot", {}).get((lopp.get("id"), h["nr"]))
    rorelse = None
    if snap and h.get("_p_marknad"):
        rorelse = oddsrorelse(h["_p_marknad"], snap.get("p"))
        p, m = oddsrorelse_text(rorelse, snap.get("odds"), h.get("odds"), snap.get("tid"))
        plus += [p] if p else []
        minus += [m] if m else []

    return {
        "varden": {"vila": v, "trend": trend, "tranarform": tform, "kuskform": kform,
                   "kuskbyte": kb, "bana_distans": bd, "oddsrorelse": rorelse},
        "plus": plus, "minus": minus,
        "fakta": {"dagar_sedan_start": dagar, "starter_60d": st60,
                  "odds_forr": (snap or {}).get("odds"), "odds_forr_tid": (snap or {}).get("tid")},
    }
