"""Historisk databas (SQLite lokalt, speglas till Supabase) och statistik för
"liknande förutsättningar": samma bana, startmetod, distans, underlag och temperatur."""
import datetime as dt
import math
import os
import sqlite3

from . import atg, config, tolkning, vader

SCHEMA = """
CREATE TABLE IF NOT EXISTS hist_lopp (
  lopp_id TEXT PRIMARY KEY, spel_id TEXT, spelform TEXT, datum TEXT, bana TEXT, avd INTEGER,
  distans REAL, startmetod TEXT, underlag TEXT, temp REAL, nederbord REAL, sport TEXT,
  antal_startande INTEGER, vinnare_nr INTEGER
);
CREATE TABLE IF NOT EXISTS hist_starter (
  lopp_id TEXT, nr INTEGER, namn TEXT, spar REAL, tillagg REAL, odds REAL, slutodds REAL,
  v_andel REAL, plac INTEGER, kusk TEXT, tranare TEXT, struken INTEGER,
  PRIMARY KEY (lopp_id, nr)
);
CREATE TABLE IF NOT EXISTS odds_snapshot (
  spel_id TEXT, lopp_id TEXT, nr INTEGER, tid TEXT, odds REAL, v_andel REAL,
  PRIMARY KEY (spel_id, lopp_id, nr, tid)
);
CREATE INDEX IF NOT EXISTS ix_lopp_bana ON hist_lopp(bana, startmetod);
CREATE INDEX IF NOT EXISTS ix_lopp_datum ON hist_lopp(datum);
"""

BUCKETS = [0.0, 0.03, 0.07, 0.12, 0.20, 0.30, 0.45, 1.01]   # marknadssannolikhet


def db(sokvag=None):
    sokvag = sokvag or os.path.join(config.DATA_MAPP, "historik.sqlite")
    os.makedirs(os.path.dirname(sokvag), exist_ok=True)
    con = sqlite3.connect(sokvag)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def spara_omgang(con, omg, vader_per_bana=None):
    """Sparar avgjorda lopp. Returnerar antal sparade lopp."""
    antal = 0
    for lopp in omg["lopp"]:
        vin = tolkning.vinnare(lopp)
        if vin is None or not lopp.get("id"):
            continue
        aktiva = [h for h in lopp["hastar"] if not h["struken"]]
        v = (vader_per_bana or {}).get(lopp["bana"]) or {}
        con.execute("""INSERT OR REPLACE INTO hist_lopp VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            lopp["id"], omg["id"], omg["spelform"], omg["datum"], lopp["bana"], lopp["avd"],
            lopp["distans"], lopp["startmetod"], lopp["underlag"], v.get("temp"),
            v.get("nederbord_24h"), lopp["sport"], len(aktiva), vin))
        for h in lopp["hastar"]:
            con.execute("""INSERT OR REPLACE INTO hist_starter VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (
                lopp["id"], h["nr"], h["namn"], h["spar"], h["tillagg"], h["odds"], h["slutodds"],
                h["v_andel"], h["resultat_plac"], h["kusk"], h["tranare"], int(h["struken"])))
        antal += 1
    con.commit()
    return antal


def bygg_historik(veckor=52, spelformer=None, med_vader=True, fran=None, logg=print):
    """Hämtar avgjorda omgångar bakåt i tiden och sparar dem lokalt."""
    spelformer = spelformer or config.HISTORIK_SPELFORMER
    con = db()
    slut = fran or (dt.date.today() - dt.timedelta(days=1))
    sedda_spel = set()
    totalt = 0
    for i in range(veckor * 7):
        dag = (slut - dt.timedelta(days=i)).isoformat()
        for form, sid in atg.spel_id_for_dag(dag, spelformer):
            if sid in sedda_spel:
                continue
            sedda_spel.add(sid)
            try:
                omg = tolkning.tolka_omgang(atg.spelomgang(sid, max_alder_sek=None), form)
            except atg.HamtningsFel as e:
                logg(f"  hoppar över {sid}: {e}")
                continue
            vpb = {}
            if med_vader:
                for bana in {l["bana"] for l in omg["lopp"]}:
                    start = next((l["starttid"] for l in omg["lopp"] if l["bana"] == bana), omg["datum"])
                    vpb[bana] = vader.vader_for_lopp(bana, start) or {}
            n = spara_omgang(con, omg, vpb)
            totalt += n
            logg(f"  {dag} {sid}: {n} lopp")
    logg(f"Klart: {totalt} lopp sparade.")
    return totalt


# ---------- statistik för liknande förutsättningar ----------

def _lopp_urval(con, lopp, temp, fore_datum, niva):
    villkor, arg = ["sport = ?"], [lopp.get("sport") or "trot"]
    if fore_datum:
        villkor.append("datum < ?")
        arg.append(fore_datum)
    if niva <= 3:
        villkor.append("startmetod = ?")
        arg.append(lopp["startmetod"])
    if niva <= 2:
        villkor.append("bana = ?")
        arg.append(lopp["bana"])
    if niva <= 1 and lopp.get("distans"):
        villkor.append("distans BETWEEN ? AND ?")
        arg += [lopp["distans"] - 150, lopp["distans"] + 150]
    if niva <= 0:
        if temp is not None:
            villkor.append("temp IS NOT NULL AND temp BETWEEN ? AND ?")
            arg += [temp - 6, temp + 6]
        elif lopp.get("underlag"):
            villkor.append("underlag = ?")
            arg.append(lopp["underlag"])
    sql = "SELECT * FROM hist_lopp WHERE " + " AND ".join(villkor)
    return con.execute(sql, arg).fetchall()


NIVA_TEXT = {
    0: "samma bana, startmetod, distans och liknande väder",
    1: "samma bana, startmetod och distans",
    2: "samma bana och startmetod",
    3: "samma startmetod, alla banor",
    4: "alla lopp",
}


def liknande_stat(con, lopp, temp=None, fore_datum=None, min_lopp=25):
    """Returnerar statistik från historiskt liknande lopp, eller None om databasen är tom."""
    rader, niva = [], 4
    for n in range(0, 5):
        rader = _lopp_urval(con, lopp, temp, fore_datum, n)
        if len(rader) >= min_lopp:
            niva = n
            break
    if not rader:
        return None
    ids = [r["lopp_id"] for r in rader]
    starter = []
    for i in range(0, len(ids), 500):
        del_ids = ids[i:i + 500]
        starter += con.execute(
            f"SELECT s.*, l.vinnare_nr FROM hist_starter s JOIN hist_lopp l USING(lopp_id) "
            f"WHERE s.struken = 0 AND s.lopp_id IN ({','.join('?' * len(del_ids))})", del_ids).fetchall()

    per_lopp = {}
    for s in starter:
        per_lopp.setdefault(s["lopp_id"], []).append(s)

    # Kalibrering: vinner hästar med X % marknadschans oftare/mer sällan än väntat?
    kal_n = [0.0] * (len(BUCKETS) - 1)
    kal_vant = [0.0] * (len(BUCKETS) - 1)
    kal_vann = [0.0] * (len(BUCKETS) - 1)
    fav_vann = fav_n = skrall_vann = 0
    spar_n, spar_vann = {}, {}
    till_n = {True: 0, False: 0}
    till_vann = {True: 0, False: 0}
    for lid, hs in per_lopp.items():
        q = _marknad([h["slutodds"] or h["odds"] for h in hs], [h["v_andel"] for h in hs])
        if q:
            fav = max(range(len(hs)), key=lambda i: q[i])
            fav_n += 1
            fav_vann += int(hs[fav]["nr"] == hs[fav]["vinnare_nr"])
            for h, p in zip(hs, q):
                b = _bucket(p)
                kal_n[b] += 1
                kal_vant[b] += p
                kal_vann[b] += int(h["nr"] == h["vinnare_nr"])
            vin = next((p for h, p in zip(hs, q) if h["nr"] == h["vinnare_nr"]), None)
            if vin is not None and vin < 0.10:
                skrall_vann += 1
        for h in hs:
            if h["spar"] is not None and not (h["tillagg"] or 0) > 0:
                k = int(h["spar"])
                spar_n[k] = spar_n.get(k, 0) + 1
                spar_vann[k] = spar_vann.get(k, 0) + int(h["nr"] == h["vinnare_nr"])
            har = (h["tillagg"] or 0) > 0
            till_n[har] += 1
            till_vann[har] += int(h["nr"] == h["vinnare_nr"])

    medel_falt = (sum(len(v) for v in per_lopp.values()) / len(per_lopp)) if per_lopp else 12
    bas = 1.0 / max(medel_falt, 2)
    kalib = []
    for i in range(len(kal_n)):
        # utjämnad kvot faktisk/väntad, med 40 "förväntade" lopp som prior mot 1.0
        prior = 4.0
        kvot = (kal_vann[i] + prior) / (kal_vant[i] + prior) if kal_n[i] else 1.0
        kalib.append({"fran": BUCKETS[i], "till": BUCKETS[i + 1], "n": int(kal_n[i]),
                      "vant": kal_vant[i], "vann": kal_vann[i], "kvot": kvot})
    spar = {k: {"n": spar_n[k], "vinst": (spar_vann[k] + 10 * bas) / (spar_n[k] + 10)} for k in spar_n}
    return {
        "niva": niva,
        "beskrivning": NIVA_TEXT[niva],
        "antal_lopp": len(per_lopp),
        "fav_vinst": (fav_vann / fav_n) if fav_n else None,
        "skrall_vinst": (skrall_vann / fav_n) if fav_n else None,
        "kalibrering": kalib,
        "spar": spar,
        "bas_vinst": bas,
        "tillagg_vinst": (till_vann[True] / till_n[True]) if till_n[True] >= 20 else None,
        "utan_tillagg_vinst": (till_vann[False] / till_n[False]) if till_n[False] >= 20 else None,
    }


def _bucket(p):
    for i in range(len(BUCKETS) - 1):
        if BUCKETS[i] <= p < BUCKETS[i + 1]:
            return i
    return len(BUCKETS) - 2


def _marknad(odds, andelar):
    """Marknadens vinstchans per häst ur odds (helst) eller spelprocent. None om inget finns."""
    o = [x for x in odds if x and x > 1.0]
    if len(o) >= max(2, len(odds) // 2):
        inv = [(1.0 / x) if (x and x > 1.0) else None for x in odds]
        saknas = min((v for v in inv if v), default=0.01) * 0.5
        inv = [v if v else saknas for v in inv]
    else:
        a = [x for x in andelar if x is not None]
        if len(a) < max(2, len(andelar) // 2) or sum(a) <= 0:
            return None
        inv = [(x if x is not None else 0.005) + 0.002 for x in andelar]
    tot = sum(inv)
    return [v / tot for v in inv] if tot > 0 else None


def kalibrera(p, stat):
    """Justerar marknadssannolikhet med historiskt utfall för samma prisnivå."""
    if not stat:
        return p
    k = stat["kalibrering"][_bucket(p)]
    return p * (k["kvot"] ** config.HISTORIK_STYRKA)


def antal_lopp(con):
    return con.execute("SELECT COUNT(*) FROM hist_lopp").fetchone()[0]


# ---------- tränar-/kuskform och kuskandelar ----------

def person_form(con, kolumn, datum, dagar=30):
    """{namn: (starter, segrar)} för kusk eller tränare de senaste `dagar` dagarna före datum."""
    if kolumn not in ("kusk", "tranare"):
        raise ValueError(kolumn)
    try:
        slut = dt.date.fromisoformat(str(datum)[:10])
    except (TypeError, ValueError):
        return {}
    start = (slut - dt.timedelta(days=dagar)).isoformat()
    rader = con.execute(
        f"SELECT s.{kolumn} AS namn, COUNT(*) AS st, SUM(CASE WHEN s.nr = l.vinnare_nr THEN 1 ELSE 0 END) AS se "
        f"FROM hist_starter s JOIN hist_lopp l USING(lopp_id) "
        f"WHERE s.struken = 0 AND l.datum >= ? AND l.datum < ? AND s.{kolumn} <> '' GROUP BY s.{kolumn}",
        [start, slut.isoformat()]).fetchall()
    return {r["namn"]: (int(r["st"]), int(r["se"] or 0)) for r in rader}


def kusk_andelar(con, datum, dagar=365):
    """{efternamn: vinstandel} för kuskar, utjämnad. Används för att bedöma kuskbyten."""
    form = person_form(con, "kusk", datum, dagar)
    per_efternamn = {}
    for namn_, (st, se) in form.items():
        e = str(namn_).replace(".", " ").split()[-1].lower() if str(namn_).split() else ""
        if not e:
            continue
        a, b = per_efternamn.get(e, (0, 0))
        per_efternamn[e] = (a + st, b + se)
    return {e: (se + 3.0) / (st + 30.0) for e, (st, se) in per_efternamn.items() if st >= 10}


# ---------- oddsbilder (för oddsrörelser under dagen) ----------

def spara_snapshot(con, omg, tid):
    rader = []
    for lopp in omg["lopp"]:
        for h in lopp["hastar"]:
            if h["struken"] or not lopp.get("id"):
                continue
            if h.get("odds") is None and h.get("v_andel") is None:
                continue
            rader.append((omg["id"], lopp["id"], h["nr"], tid, h.get("odds"), h.get("v_andel")))
    con.executemany("INSERT OR REPLACE INTO odds_snapshot VALUES (?,?,?,?,?,?)", rader)
    con.commit()
    return [dict(zip(("spel_id", "lopp_id", "nr", "tid", "odds", "v_andel"), r)) for r in rader]


def lagg_in_snapshots(con, rader):
    con.executemany("INSERT OR REPLACE INTO odds_snapshot VALUES (?,?,?,?,?,?)",
                    [(r["spel_id"], r["lopp_id"], r["nr"], r["tid"], r.get("odds"), r.get("v_andel")) for r in rader])
    con.commit()


def tidigaste_snapshot(con, spel_id, fore_tid):
    """{(lopp_id, nr): {'odds','v_andel','p','tid'}} från den tidigaste bilden före fore_tid.
    p = marknadens vinstchans då (normaliserad inom loppet)."""
    rad = con.execute("SELECT MIN(tid) FROM odds_snapshot WHERE spel_id = ? AND tid < ?", [spel_id, fore_tid]).fetchone()
    if not rad or not rad[0]:
        return {}
    tid = rad[0]
    per_lopp = {}
    for r in con.execute("SELECT * FROM odds_snapshot WHERE spel_id = ? AND tid = ?", [spel_id, tid]):
        per_lopp.setdefault(r["lopp_id"], []).append(r)
    ut = {}
    for lid, hs in per_lopp.items():
        q = _marknad([h["odds"] for h in hs], [h["v_andel"] for h in hs])
        for h, p in zip(hs, q or [None] * len(hs)):
            ut[(lid, h["nr"])] = {"odds": h["odds"], "v_andel": h["v_andel"], "p": p, "tid": tid}
    return ut
