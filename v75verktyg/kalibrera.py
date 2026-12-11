"""Testar varje faktor för sig och tar fram vikter från facit.

Metod (för att inte lura sig själv):
- Omgångarna delas i två halvor (varannan omgång): TRÄNING och TEST.
- Vikterna justeras bara på träningshalvan och bedöms sedan på testhalvan, som modellen aldrig sett.
- Måttet är log-loss på vinnaren: hur stor chans modellen gav hästen som faktiskt vann (lägre = bättre).
- En liten straffterm håller vikterna nere så att slumpmönster inte får stort genomslag.
- Osäkerheten anges som ± ett standardfel, räknat lopp för lopp.
"""
import math
import statistics

from . import config, historik, modell, tolkning, atg

RUTNAT = [0.0, 0.05, 0.10, 0.20, 0.30, 0.45, 0.60, 0.80]
STYRKOR = [0.0, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60]
STRAFF = 0.002

NAMN = {
    "form": "Form (senaste starter)", "tid": "Km-tider", "vinstandel": "Vinstprocent i år/i fjol",
    "kusk": "Kusk", "tranare": "Tränare", "spar": "Spår", "tillagg": "Tillägg", "skor": "Skor/barfota",
    "klass": "Prispengar (klass)", "vila": "Vila och belastning", "trend": "Formkurva",
    "tranarform": "Tränarform 30 dagar", "kuskform": "Kuskform 30 dagar", "kuskbyte": "Kuskbyte",
    "bana_distans": "Bana och distans", "oddsrorelse": "Oddsrörelser",
}


def forbered(con, spel_ids, lopp_fran_db, bygg_kontext, med_hastdata=False, logg=print):
    """Räknar fram marknad, kalibrering och z-värden per lopp en gång. Returnerar lista av omgångar,
    varje omgång en lista av lopp: {'qk': [...], 'z': [{faktor: z}], 'tung': bool, 'vinnare': index}."""
    data = []
    for nr, sid in enumerate(spel_ids, 1):
        lopp = lopp_fran_db(con, sid)
        if not lopp:
            continue
        datum = lopp[0]["_datum"]
        if med_hastdata:
            logg(f"  [{nr}/{len(spel_ids)}] {sid}")
            for l in lopp:
                for h in l["hastar"]:
                    if h["struken"]:
                        continue
                    try:
                        h["historik"] = tolkning.tolka_historik(atg.start_detaljer(l["id"], h["nr"], max_alder_sek=None), datum)
                    except Exception:
                        pass
        kontext = bygg_kontext(con, datum)
        omg = []
        for l in lopp:
            hist = historik.liknande_stat(con, l, l["_temp"], datum)
            res = modell.analysera_lopp(l, {"temp": l["_temp"]} if l["_temp"] is not None else None, hist,
                                        kontext, datum=datum)
            vi = next((i for i, h in enumerate(res) if h["nr"] == l["_vinnare"]), None)
            if not res or vi is None:
                continue
            omg.append({"qk": [h["p_kalibrerad"] for h in res], "q": [h["p_marknad"] for h in res],
                        "z": [h["_z"] for h in res], "tung": res[0]["_tung"], "vinnare": vi})
        if omg:
            data.append(omg)
    return data


def _lopp_ll(lopp, vikter, styrka):
    p, _ = modell.slutlig_sannolikhet(lopp["qk"], lopp["z"], vikter, styrka, lopp["tung"])
    return -math.log(max(p[lopp["vinnare"]], 1e-4))


def lista_ll(omgangar, vikter, styrka):
    return [_lopp_ll(l, vikter, styrka) for omg in omgangar for l in omg]


def marknad_ll(omgangar):
    return [-math.log(max(l["q"][l["vinnare"]], 1e-4)) for omg in omgangar for l in omg]


def medel(x):
    return sum(x) / len(x) if x else float("nan")


def skillnad(a, b):
    """Medelskillnad a-b per lopp och dess standardfel."""
    d = [x - y for x, y in zip(a, b)]
    if len(d) < 2:
        return medel(d), float("nan")
    return medel(d), statistics.stdev(d) / math.sqrt(len(d))


def anpassa(traning, start_vikter, start_styrka, logg=print):
    vikter = dict(start_vikter)
    styrka = start_styrka or 0.30   # med styrka 0 syns inga vikter, så sökningen börjar på 0.30

    def mal(v, s):
        return medel(lista_ll(traning, v, s)) + STRAFF * sum(x * x for x in v.values())

    basta = mal(vikter, styrka)
    for varv in range(3):
        forbattrad = False
        for s in STYRKOR:
            m = mal(vikter, s)
            if m < basta - 1e-6:
                basta, styrka, forbattrad = m, s, True
        for k in list(vikter):
            for w in RUTNAT:
                if w == vikter[k]:
                    continue
                prov = {**vikter, k: w}
                m = mal(prov, styrka)
                if m < basta - 1e-6:
                    basta, vikter, forbattrad = m, prov, True
        logg(f"  varv {varv + 1}: träningsmål {basta:.4f}")
        if not forbattrad:
            break
    return vikter, styrka


def kor(omgangar, logg=print):
    """Returnerar en rapport (dict) med faktortest och föreslagna vikter."""
    alla = omgangar
    traning = alla[0::2]
    test = alla[1::2]
    nu_v, nu_s = dict(config.VIKTER), config.MODELL_STYRKA

    # Faktortest på all data: vad händer om faktorn tas bort?
    bas = lista_ll(alla, nu_v, nu_s)
    faktorer = []
    for k in nu_v:
        if nu_v[k] == 0:
            utan = bas
        else:
            utan = lista_ll(alla, {**nu_v, k: 0.0}, nu_s)
        d, se = skillnad(utan, bas)   # positivt = sämre utan faktorn = faktorn hjälper
        faktorer.append({"faktor": k, "namn": NAMN.get(k, k), "hjalp": d, "se": se, "vikt_nu": nu_v[k]})

    logg("Anpassar vikter på träningshalvan …")
    ny_v, ny_s = anpassa(traning, nu_v, nu_s, logg)

    m_test = marknad_ll(test)
    nu_test = lista_ll(test, nu_v, nu_s)
    ny_test = lista_ll(test, ny_v, ny_s)
    d_ny_nu, se_ny_nu = skillnad(ny_test, nu_test)
    d_ny_m, se_ny_m = skillnad(ny_test, m_test)
    for f in faktorer:
        f["vikt_ny"] = ny_v[f["faktor"]]
    return {
        "omgangar": len(alla), "lopp": sum(len(o) for o in alla),
        "lopp_test": sum(len(o) for o in test),
        "faktorer": sorted(faktorer, key=lambda f: -f["hjalp"]),
        "test": {"marknad": medel(m_test), "nuvarande": medel(nu_test), "ny": medel(ny_test)},
        "ny_mot_nu": (d_ny_nu, se_ny_nu), "ny_mot_marknad": (d_ny_m, se_ny_m),
        "nya_vikter": ny_v, "ny_styrka": ny_s, "styrka_nu": nu_s,
        "rekommendera": bool(d_ny_nu < 0 and d_ny_m < 0 and abs(d_ny_nu) > se_ny_nu),
    }


def skriv_rapport(r):
    rad = []
    rad.append(f"Kalibrering på {r['omgangar']} omgångar ({r['lopp']} lopp). Test på {r['lopp_test']} lopp som modellen inte tränats på.\n")
    rad.append("Faktortest (all data): hur mycket sämre blir modellen utan faktorn?")
    rad.append("  + = faktorn hjälper, − = faktorn stjälper. ± = osäkerhet (ett standardfel).")
    rad.append(f"  {'Faktor':<26}{'effekt':>10}{'±':>9}   {'vikt nu':>7} → {'ny':<5} bedömning")
    for f in r["faktorer"]:
        if f["se"] == 0 and f["hjalp"] == 0:
            bed = "ingen data i testet"
        elif f["vikt_nu"] == 0 and f["vikt_ny"] == 0:
            bed = "används inte"
        elif abs(f["hjalp"]) < f["se"]:
            bed = "osäkert (inom slumpen)"
        elif f["hjalp"] > 0:
            bed = "hjälper"
        else:
            bed = "stjälper"
        rad.append(f"  {f['namn']:<26}{f['hjalp'] * 1000:>+9.1f}‰{f['se'] * 1000:>8.1f}‰   {f['vikt_nu']:>7.2f} → {f['vikt_ny']:<5.2f} {bed}")
    t = r["test"]
    rad.append("\nTesthalvan (log-loss, lägre = bättre):")
    rad.append(f"  bara marknaden      {t['marknad']:.4f}")
    rad.append(f"  nuvarande vikter    {t['nuvarande']:.4f}")
    rad.append(f"  föreslagna vikter   {t['ny']:.4f}   (styrka {r['styrka_nu']:.2f} → {r['ny_styrka']:.2f})")
    d, se = r["ny_mot_nu"]
    rad.append(f"  föreslagna mot nuvarande: {d * 1000:+.1f}‰ ± {se * 1000:.1f}‰")
    d, se = r["ny_mot_marknad"]
    rad.append(f"  föreslagna mot marknaden: {d * 1000:+.1f}‰ ± {se * 1000:.1f}‰")
    if r["rekommendera"]:
        rad.append("\nSLUTSATS: de föreslagna vikterna är bättre på testdata. Spara med: python v75.py kalibrera --spara")
    else:
        rad.append("\nSLUTSATS: ingen säker förbättring på testdata. Behåll nuvarande vikter och testa igen med fler omgångar.")
    return "\n".join(rad)
