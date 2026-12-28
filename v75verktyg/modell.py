"""Analys av ett lopp: marknad + historisk kalibrering + egen formanalys -> vinstchans och motivering."""
import math
import statistics

from . import config, dagsform, historik, vader as vadermod

FORM_POANG = {1: 1.0, 2: 0.65, 3: 0.45, 4: 0.25, 5: 0.15}
FORM_VIKT = [1.0, 0.8, 0.6, 0.45, 0.35]


def _z(varden):
    """z-poäng; saknade värden (None) blir 0 = neutralt."""
    finns = [v for v in varden if v is not None]
    if len(finns) < 2:
        return [0.0] * len(varden)
    m = statistics.fmean(finns)
    sd = statistics.pstdev(finns)
    if sd < 1e-9:
        return [0.0] * len(varden)
    return [max(-3.0, min(3.0, (v - m) / sd)) if v is not None else 0.0 for v in varden]


def _kmtid_txt(sek):
    if sek is None:
        return "-"
    m = int(sek // 60)
    s = sek - m * 60
    return f"{m}.{int(s):02d},{int(round((s - int(s)) * 10)) % 10}"


def _form(h):
    hist = h["historik"][:5]
    if hist:
        tot = vikt = 0.0
        for i, r in enumerate(hist):
            w = FORM_VIKT[i]
            p = FORM_POANG.get(r["placering"] or 0, 0.0)
            if r["galopp"] or r["diskad"]:
                p -= 0.3
            tot += w * p
            vikt += w
        return tot / vikt
    st = h["stat_nu"]
    fg = h["stat_fg"]
    starter = st["starter"] + 0.5 * fg["starter"]
    if starter <= 0:
        return None
    return (st["topp3"] + 0.5 * fg["topp3"] + 1) / (starter + 4) * 0.6


def _basta_tid(h, startmetod):
    tider = [r["kmtid"] for r in h["historik"][:5]
             if r["kmtid"] and (not startmetod or not r["startmetod"] or r["startmetod"].lower() == startmetod)]
    if tider:
        return min(tider)
    return h.get("rekord")


def _vinstandel(h):
    st, fg = h["stat_nu"], h["stat_fg"]
    starter = st["starter"] + 0.5 * fg["starter"]
    if starter <= 0:
        return None
    return (st["segrar"] + 0.5 * fg["segrar"] + 1) / (starter + 8)


def slutlig_sannolikhet(qk, zrader, vikter, styrka, tung=False):
    """Slår ihop kalibrerad marknad med egen poäng:  log p = log(qk) + styrka * Σ vikt·z.
    Egen analys får högst ~2,5x upp eller ner (dålig data ska inte ge extremval).
    Används både av analysen och av kalibreringen, så de räknar exakt likadant."""
    v = dict(vikter)
    if tung:
        v["tid"] = v.get("tid", 0) * 0.5
        v["form"] = v.get("form", 0) * 1.15
        v["klass"] = v.get("klass", 0) * 1.2
    poang = [sum(v.get(k, 0.0) * zr.get(k, 0.0) for k in zr) for zr in zrader]
    logp = [math.log(max(q, 1e-6)) + max(-0.9, min(0.9, styrka * s)) for q, s in zip(qk, poang)]
    mx = max(logp)
    ex = [math.exp(x - mx) for x in logp]
    tot = sum(ex)
    return [e / tot for e in ex], poang


def analysera_lopp(lopp, vader=None, hist=None, kontext=None, datum=None, vikter_in=None, styrka=None):
    """Returnerar lista med aktiva hästar berikade med sannolikheter och motivering.
    kontext: tränar-/kuskform, kuskandelar och oddsbilder (se huvud.bygg_kontext)."""
    aktiva = [h for h in lopp["hastar"] if not h["struken"] and h["nr"] > 0]
    if not aktiva:
        return []
    n = len(aktiva)
    styrka = config.MODELL_STYRKA if styrka is None else styrka

    # 1. Marknaden (odds i första hand, annars spelprocent, annars lika chans)
    q = historik._marknad([h["odds"] for h in aktiva], [h["v_andel"] for h in aktiva])
    marknad_kalla = "odds" if any(h["odds"] for h in aktiva) else ("spelprocent" if q else "ingen")
    if not q:
        q = [1.0 / n] * n

    # 2. Kalibrering mot historiskt liknande lopp
    qk = [historik.kalibrera(p, hist) for p in q]
    tot = sum(qk)
    qk = [p / tot for p in qk]

    # 3. Egen analys
    tung = (lopp.get("underlag") in ("tung", "vinterbana", "mjuk", "blöt")) or bool(vader and vader.get("tung_bana_risk"))
    kallt = bool(vader and vader.get("temp") is not None and vader["temp"] <= -3)
    vikter = vikter_in or config.VIKTER

    spar_stat = (hist or {}).get("spar") or {}
    bas = (hist or {}).get("bas_vinst") or (1.0 / n)

    def spar_varde(h):
        if h["spar"] is None or (h["tillagg"] or 0) > 0:
            return None
        s = spar_stat.get(int(h["spar"]))
        if s and s["n"] >= 15:
            return s["vinst"]
        # generell tumregel om historik saknas
        k = int(h["spar"])
        if lopp["startmetod"] == "auto":
            return bas * (1.25 if k <= 3 else 1.05 if k <= 5 else 0.85 if k <= 8 else 0.6)
        return bas * (1.15 if k <= 2 else 1.0 if k <= 5 else 0.85)

    def skor_varde(h):
        v = 0.0
        if h["barfota_fram"] and h["barfota_bak"]:
            v = 1.0
        elif h["barfota_fram"] or h["barfota_bak"]:
            v = 0.5
        if h["skor_andrad"] and v > 0:
            v += 0.5
        if tung or kallt:
            v *= 0.5
        return v

    ra = {
        "form": [_form(h) for h in aktiva],
        "tid": [(-t if t else None) for t in (_basta_tid(h, lopp["startmetod"]) for h in aktiva)],
        "vinstandel": [_vinstandel(h) for h in aktiva],
        "kusk": [h["kusk_vinst"] for h in aktiva],
        "tranare": [h["tranare_vinst"] for h in aktiva],
        "spar": [spar_varde(h) for h in aktiva],
        "tillagg": [-(h["tillagg"] or 0) for h in aktiva],
        "skor": [skor_varde(h) for h in aktiva],
        "klass": [math.log1p(h["pengar"]) if h["pengar"] else None for h in aktiva],
    }
    # Dagsform: vila, formkurva, tränar-/kuskform, kuskbyte, bana/distans, oddsrörelse
    datum = datum or (lopp.get("starttid") or "")[:10] or None
    dform = [dagsform.berakna({**h, "_p_marknad": q[i]}, lopp, datum, kontext) for i, h in enumerate(aktiva)]
    for k in ("vila", "trend", "tranarform", "kuskform", "kuskbyte", "bana_distans", "oddsrorelse"):
        ra[k] = [d["varden"][k] for d in dform]
    z = {k: _z(v) for k, v in ra.items()}
    zrader = [{k: z[k][i] for k in z} for i in range(n)]
    pslut, poang = slutlig_sannolikhet(qk, zrader, vikter, styrka, tung)

    # 4. Nyheter: flyttar chansen lite, oberoende av MODELL_STYRKA
    signal = [h.get("nyhet_signal") or 0 for h in aktiva]
    if any(signal):
        pslut = [p * math.exp(config.NYHET_STYRKA * s) for p, s in zip(pslut, signal)]
        tot = sum(pslut)
        pslut = [p / tot for p in pslut]

    ut = []
    for i, h in enumerate(aktiva):
        mot = _motivering(h, i, z, ra, lopp, hist, spar_varde(h))
        mot = {"plus": (mot["plus"] + dform[i]["plus"])[:7], "minus": (mot["minus"] + dform[i]["minus"])[:4]}
        if signal[i]:
            mot["plus" if signal[i] > 0 else "minus"].insert(0, f"{'Positiva' if signal[i] > 0 else 'Negativa'} nyheter")
        andel = h["v_andel"]
        ut.append({
            **h,
            "p_marknad": q[i],
            "p_kalibrerad": qk[i],
            "p": pslut[i],
            "poang": poang[i],
            "varde": (pslut[i] / andel) if andel and andel > 0.002 else None,
            "motivering": mot,
            "basta_tid": _basta_tid(h, lopp["startmetod"]),
            "dagsform": {k: dform[i]["varden"][k] for k in dform[i]["varden"]} | dform[i]["fakta"],
            "_z": zrader[i],
            "_tung": tung,
        })
    ut.sort(key=lambda x: x["p"], reverse=True)
    for r in ut:
        r["_marknad_kalla"] = marknad_kalla
    return ut


def _motivering(h, i, z, ra, lopp, hist, spar_v):
    plus, minus = [], []
    hist5 = h["historik"][:5]
    if hist5:
        segrar = sum(1 for r in hist5 if r["placering"] == 1)
        topp3 = sum(1 for r in hist5 if r["placering"] in (1, 2, 3))
        galopp = sum(1 for r in hist5 if r["galopp"])
        rad = "-".join(str(r["placering"]) if r["placering"] else ("g" if r["galopp"] else "0") for r in hist5)
        txt = f"Senaste {len(hist5)}: {rad} ({segrar} segrar, {topp3} pallplatser)"
        (plus if z["form"][i] > 0.5 else minus if z["form"][i] < -0.5 else plus).append(txt)
        if galopp >= 2:
            minus.append(f"Galopp i {galopp} av {len(hist5)} senaste")
    elif h["stat_nu"]["starter"]:
        st = h["stat_nu"]
        plus.append(f"I år: {st['starter']} starter, {st['segrar']} segrar, {st['topp3']} pallplatser")
    bt = _basta_tid(h, lopp["startmetod"])
    if bt and z["tid"][i] > 0.7:
        plus.append(f"Snabbaste tiden i fältet nyligen: {_kmtid_txt(bt)}")
    elif bt and z["tid"][i] < -1.0:
        minus.append(f"Långsammare tider än fältet ({_kmtid_txt(bt)})")
    if h["kusk_vinst"] and z["kusk"][i] > 0.8:
        plus.append(f"Toppkusk {h['kusk']} (~{h['kusk_vinst'] * 100:.0f} % segrar)")
    if h["tranare_vinst"] and z["tranare"][i] > 1.0:
        plus.append(f"Tränare {h['tranare']} i form (~{h['tranare_vinst'] * 100:.0f} % segrar)")
    if spar_v is not None and h["spar"] is not None:
        s = (hist or {}).get("spar", {}).get(int(h["spar"]))
        if s and s["n"] >= 15:
            txt = f"Spår {int(h['spar'])}: {s['vinst'] * 100:.0f} % segrar historiskt (n={s['n']})"
            if z["spar"][i] > 0.5:
                plus.append(txt)
            elif z["spar"][i] < -0.5:
                minus.append(txt)
        elif z["spar"][i] < -1.0:
            minus.append(f"Tufft spår ({int(h['spar'])})")
    if (h["tillagg"] or 0) > 0:
        minus.append(f"Tillägg {int(h['tillagg'])} m")
    if h["barfota_fram"] and h["barfota_bak"]:
        plus.append("Barfota runt om" + (" (ändrat)" if h["skor_andrad"] else ""))
    elif h["skor_andrad"]:
        plus.append("Skobyte")
    if h["vagn_andrad"]:
        plus.append(f"Vagnbyte{': ' + str(h['vagn']) if h['vagn'] else ''}")
    return {"plus": plus[:5], "minus": minus[:3]}


def vader_text(vader):
    if not vader:
        return ""
    delar = []
    if vader.get("temp") is not None:
        delar.append(f"{vader['temp']:.0f} °C")
    if vader.get("nederbord_24h"):
        delar.append(f"{vader['nederbord_24h']:.1f} mm nederbörd senaste dygnet".replace(".", ","))
    if vader.get("sno_24h"):
        delar.append(f"{vader['sno_24h']:.1f} cm snö".replace(".", ","))
    if vader.get("vind_ms"):
        delar.append(f"vind {vader['vind_ms']:.0f} m/s")
    if vader.get("tung_bana_risk"):
        delar.append("risk för tung bana")
    return ("Väder: " + ", ".join(delar)) if delar else ""


def lopp_sammanfattning(lopp, hast_lista, vader, hist, visa_vader=False):
    rader = []
    if visa_vader and vader_text(vader):
        rader.append(vader_text(vader))
    if lopp.get("underlag"):
        rader.append(f"Banan: {lopp['underlag']}")
    if hist and hist.get("antal_lopp"):
        t = f"Historik ({hist['antal_lopp']} lopp, {hist['beskrivning']}):"
        if hist.get("fav_vinst") is not None:
            t += f" favoriten vann {hist['fav_vinst'] * 100:.0f} %"
        if hist.get("skrall_vinst") is not None:
            t += f", skräll (under 10 % chans) vann {hist['skrall_vinst'] * 100:.0f} %"
        rader.append(t)
    if hast_lista:
        topp = hast_lista[0]["p"]
        if topp >= 0.45:
            rader.append("Bedömning: tydlig favorit, kandidat till spik")
        elif topp < 0.22:
            rader.append("Bedömning: öppet lopp, bör garderas brett")
    return rader


def tempklass(v):
    return vadermod.temp_klass((v or {}).get("temp"))
