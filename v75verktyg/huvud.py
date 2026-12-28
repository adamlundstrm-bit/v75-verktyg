"""Kommandon: analys, historik, utvardera, backtest, synk, demo."""
import argparse
import datetime as dt
import json
import math
import os
import sys
import time
import urllib.request

from . import atg, config, historik, modell, nyheter, rapport, schema, supa, system as sysmod, tolkning, vader as vadermod


def logg(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------- gemensamt ----------

def _synka_historik_fran_supabase(con):
    if not supa.aktiv():
        return
    try:
        lokalt = historik.antal_lopp(con)
        if lokalt > 0:
            return
        logg("Hämtar historik från Supabase …")
        lopp = supa.hamta_alla("hist_lopp")
        starter = supa.hamta_alla("hist_starter")
        for r in lopp:
            con.execute("INSERT OR REPLACE INTO hist_lopp VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", tuple(
                r.get(k) for k in ["lopp_id", "spel_id", "spelform", "datum", "bana", "avd", "distans", "startmetod",
                                   "underlag", "temp", "nederbord", "sport", "antal_startande", "vinnare_nr"]))
        for r in starter:
            con.execute("INSERT OR REPLACE INTO hist_starter VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", tuple(
                (int(r.get(k)) if k == "struken" and r.get(k) is not None else r.get(k)) for k in
                ["lopp_id", "nr", "namn", "spar", "tillagg", "odds", "slutodds", "v_andel", "plac", "kusk", "tranare", "struken"]))
        con.commit()
        logg(f"  {len(lopp)} lopp hämtade.")
    except supa.SupabaseFel as e:
        logg(f"Varning: kunde inte läsa historik från Supabase: {e}")


def _pusha_historik(con, bara_spel=None):
    if not supa.aktiv():
        return
    q_l, q_s, arg = "SELECT * FROM hist_lopp", "SELECT s.* FROM hist_starter s", []
    if bara_spel:
        q_l += " WHERE spel_id = ?"
        q_s += " JOIN hist_lopp l USING(lopp_id) WHERE l.spel_id = ?"
        arg = [bara_spel]
    lopp = [dict(r) for r in con.execute(q_l, arg)]
    starter = [dict(r) for r in con.execute(q_s, arg)]
    for s in starter:
        s["struken"] = bool(s["struken"])
    supa.upsert("hist_lopp", lopp, "lopp_id")
    supa.upsert("hist_starter", starter, "lopp_id,nr")
    logg(f"Supabase: {len(lopp)} lopp / {len(starter)} starter synkade.")


def bygg_kontext(con, datum, spel_id=None, fore_tid=None):
    """Samlar det dagsform-faktorerna behöver: tränar-/kuskform, kuskandelar och tidigare oddsbild."""
    andelar = historik.kusk_andelar(con, datum)
    return {
        "tranarform": historik.person_form(con, "tranare", datum, 30),
        "kuskform": historik.person_form(con, "kusk", datum, 30),
        "kusk_andel": lambda efternamn: andelar.get(efternamn),
        "snapshot": historik.tidigaste_snapshot(con, spel_id, fore_tid) if (spel_id and fore_tid) else {},
    }


def _hamta_snapshots_fran_supabase(con, spel_id):
    if not supa.aktiv():
        return
    try:
        rader = supa._anrop("GET", "odds_snapshot", None, None,
                            {"spel_id": f"eq.{spel_id}", "select": "spel_id,lopp_id,nr,tid,odds,v_andel"})
        if rader:
            historik.lagg_in_snapshots(con, rader)
    except supa.SupabaseFel as e:
        logg(f"Varning: kunde inte läsa oddsbilder från Supabase ({e}). Har du kört nya SQL-raderna i schema.sql?")


def _spara_snapshot(con, omg, tid, till_supabase):
    rader = historik.spara_snapshot(con, omg, tid)
    if till_supabase and rader:
        try:
            supa.upsert("odds_snapshot", rader, "spel_id,lopp_id,nr,tid")
        except supa.SupabaseFel as e:
            logg(f"Varning: kunde inte spara oddsbild i Supabase ({e}). Kör nya SQL-raderna i schema.sql.")


def analysera_omgang(omg, con, hamta_hastdata=True, hamta_vader=True, detalj_hamtare=None, vader_hamtare=None,
                     fore_datum=None, kontext=None):
    detalj_hamtare = detalj_hamtare or atg.start_detaljer
    vader_hamtare = vader_hamtare or vadermod.vader_for_lopp
    vader_cache, analys, summor, stats = {}, [], [], []
    flera_banor = len({l["bana"] for l in omg["lopp"]}) > 1
    for lopp in omg["lopp"]:
        v = None
        if hamta_vader:
            if lopp["bana"] not in vader_cache:
                try:
                    vader_cache[lopp["bana"]] = vader_hamtare(lopp["bana"], lopp["starttid"] or omg["datum"])
                except Exception as e:
                    logg(f"  väder misslyckades ({lopp['bana']}): {e}")
                    vader_cache[lopp["bana"]] = None
            v = vader_cache[lopp["bana"]]
        if hamta_hastdata and lopp.get("id"):
            for h in lopp["hastar"]:
                if h["struken"] or not h["nr"]:
                    continue
                try:
                    h["historik"] = tolkning.tolka_historik(detalj_hamtare(lopp["id"], h["nr"]), fore_datum or omg["datum"])
                except Exception as e:
                    logg(f"  ingen historik för {h['namn']}: {e}")
        hist = historik.liknande_stat(con, lopp, (v or {}).get("temp"), fore_datum or omg["datum"])
        hastar = modell.analysera_lopp(lopp, v, hist, kontext, datum=fore_datum or omg["datum"])
        analys.append(hastar)
        summor.append(modell.lopp_sammanfattning(lopp, hastar, v, hist, visa_vader=flera_banor))
        stats.append({"vader": v, "historik_lopp": (hist or {}).get("antal_lopp", 0),
                      "historik_niva": (hist or {}).get("beskrivning"),
                      "signal": sysmod.lopp_signal(hastar, hist)})
    return analys, summor, stats


def _meta(con, omg, stats, extra=""):
    vtxt = ""
    if len({l["bana"] for l in omg["lopp"]}) == 1 and stats:
        vtxt = modell.vader_text(stats[0].get("vader"))
    signaler = [s.get("signal") for s in stats]
    rek_niva, rek_text = sysmod.rekommenderad_niva(signaler)
    return {"vader_text": vtxt, "signaler": signaler, "rek_niva": rek_niva, "rekommendation": rek_text,
            "historik_text": extra or f"Historiskt underlag: {historik.antal_lopp(con)} avgjorda lopp i databasen."}


def _spara_forslag(omg, sys_, analys, summor, stats, html_txt):
    os.makedirs(os.path.join(config.DATA_MAPP, "forslag"), exist_ok=True)
    os.makedirs(config.UT_MAPP, exist_ok=True)
    kort_analys = [[{k: h.get(k) for k in ("nr", "namn", "kusk", "spar", "odds", "v_andel", "p", "p_marknad",
                                          "varde", "motivering", "nyheter", "nyhet_signal")} for h in avd] for avd in analys]
    post = {
        "spel_id": omg["id"], "spelform": omg["spelform"], "datum": omg["datum"], "bana": omg["bana"],
        "strategi": sys_["strategi"], "rader": sys_["rader"], "kostnad": sys_["kostnad"],
        "system": sys_["valda"], "reserver": sys_["reserver"], "systemrad": sysmod.systemrad(sys_),
        "p_alla_ratt": sys_["p_alla_ratt"], "vardekvot": sys_["vardekvot"],
        "analys": kort_analys, "sammanfattning": summor, "forutsattningar": stats,
        "skapad": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    sokvag = os.path.join(config.DATA_MAPP, "forslag", f"{omg['id']}.json")
    with open(sokvag, "w", encoding="utf-8") as f:
        json.dump(post, f, ensure_ascii=False, indent=1, default=str)
    for namn in (f"{omg['id']}.html", "senaste.html"):
        with open(os.path.join(config.UT_MAPP, namn), "w", encoding="utf-8") as f:
            f.write(html_txt)
    return post


# ---------- kommandon ----------

def cmd_analys(a):
    spel_id = a.spel_id or atg.nasta_omgang(config.SPELFORM, dt.date.fromisoformat(a.datum) if a.datum else None)
    logg(f"Analyserar {spel_id} …")
    omg = tolkning.tolka_omgang(atg.spelomgang(spel_id, max_alder_sek=120), config.SPELFORM)
    if len(omg["lopp"]) != config.ANTAL_LOPP:
        logg(f"Varning: omgången har {len(omg['lopp'])} avdelningar (väntat {config.ANTAL_LOPP}).")
    con = historik.db()
    _synka_historik_fran_supabase(con)
    if historik.antal_lopp(con) == 0:
        logg("Tips: kör 'python v75.py historik' en gång så får analysen historiskt underlag.")
    nu = dt.datetime.now(dt.timezone.utc)
    _hamta_snapshots_fran_supabase(con, omg["id"])
    kontext = bygg_kontext(con, omg["datum"], omg["id"],
                           (nu - dt.timedelta(minutes=90)).isoformat(timespec="seconds"))
    if kontext["snapshot"]:
        logg(f"Jämför odds mot bilden från {next(iter(kontext['snapshot'].values()))['tid'][:16]} (UTC).")
    try:
        antal, paverkade = nyheter.koppla(omg, nyheter.hamta_nyheter(logg), nu)
        logg(f"Nyheter hittade om {antal} hästar, {paverkade} får ändrad chans.")
    except Exception as e:   # nyheter är extra information och får aldrig stoppa analysen
        logg(f"Varning: nyheterna kunde inte läsas: {e}")
    analys, summor, stats = analysera_omgang(omg, con, not a.snabb, not a.utan_vader, kontext=kontext)
    _spara_snapshot(con, omg, nu.isoformat(timespec="seconds"), a.supabase)
    signaler = [s["signal"] for s in stats]
    strategi = a.strategi or sysmod.rekommenderad_niva(signaler)[0]
    sys_ = sysmod.bygg_system(analys, strategi, budget=a.budget, signaler=signaler)
    meta = _meta(con, omg, stats)
    meta["historik"] = historik_for_rapport(_rattade_forslag())
    stopp = schema.spelstopp(omg)
    meta["spelstopp"] = stopp.astimezone(schema.SVERIGE).strftime("%H.%M") if stopp else ""
    meta["spelstopp_iso"] = stopp.isoformat() if stopp else ""
    html_txt = rapport.html_rapport(omg, sys_, analys, summor, meta)
    post = _spara_forslag(omg, sys_, analys, summor, stats, html_txt)
    print(rapport.text_rapport(omg, sys_, analys, summor, meta))
    if a.andelar and a.andelar > 1:
        per = math.ceil(sys_["kostnad"] / a.andelar * 100) / 100
        print(f"Andelsspel: {a.andelar} andelar à {per:.2f} kr (vid vinst får varje andel 1/{a.andelar})")
    logg(f"\nRapport: {os.path.join(config.UT_MAPP, 'senaste.html')}")
    if a.supabase:
        try:
            supa.upsert("v75_forslag", [{**post, "html": html_txt}], "spel_id")
            logg("Sparat i Supabase (v75_forslag).")
        except supa.SupabaseFel as e:
            logg(f"FEL Supabase: {e}")
            return 2
    return 0


def cmd_historik(a):
    former = [s.strip().upper() for s in a.spelformer.split(",")] if a.spelformer else None
    historik.bygg_historik(a.veckor, former, not a.utan_vader, logg=logg)
    if a.supabase:
        _pusha_historik(historik.db())
    return 0


def _lasa_forslag(spel_id):
    sokvag = os.path.join(config.DATA_MAPP, "forslag", f"{spel_id}.json")
    if os.path.exists(sokvag):
        with open(sokvag, encoding="utf-8") as f:
            return json.load(f)
    if supa.aktiv():
        try:
            r = supa._anrop("GET", "v75_forslag", None, None, {"spel_id": f"eq.{spel_id}", "select": "*"})
            if r:
                return r[0]
        except supa.SupabaseFel as e:
            logg(f"Supabase: {e}")
    return None


def _senaste_forslag_id():
    mapp = os.path.join(config.DATA_MAPP, "forslag")
    if os.path.isdir(mapp):
        filer = sorted(f for f in os.listdir(mapp) if f.endswith(".json"))
        if filer:
            return filer[-1][:-5]
    if supa.aktiv():
        try:
            r = supa._anrop("GET", "v75_forslag", None, None,
                            {"select": "spel_id", "order": "datum.desc", "limit": "1", "utfall": "is.null"})
            if r:
                return r[0]["spel_id"]
        except supa.SupabaseFel:
            pass
    return None


def _utvardera_ett(spel_id, till_supabase):
    """Rättar ett förslag. Returnerar 0 = klart, 1 = inte avgjord än, 2 = fel."""
    forslag = _lasa_forslag(spel_id)
    omg = tolkning.tolka_omgang(atg.spelomgang(spel_id, max_alder_sek=60), spel_id.split("_")[0])
    vinnare = [tolkning.vinnare(l) for l in omg["lopp"]]
    if not vinnare or any(v is None for v in vinnare):
        logg(f"{spel_id}: inte avgjord än.")
        return 1
    con = historik.db()
    historik.spara_omgang(con, omg)
    print(f"Rätt rad {spel_id}: {' - '.join(map(str, vinnare))}")
    utfall = {"ratt_rad": vinnare, "utdelning": omg.get("utdelning")}
    if omg.get("utdelning"):
        u = omg["utdelning"]
        print("Utdelning per rad: " + ", ".join(f"{k} rätt {u[k]:.0f} kr" for k in sorted(u, reverse=True)))
    if forslag:
        ratt = sum(1 for v, valda in zip(vinnare, forslag["system"]) if v in valda)
        print(f"Ditt system ({forslag['systemrad']}): {ratt} av {len(vinnare)} rätt")
        for i, (v, valda) in enumerate(zip(vinnare, forslag["system"])):
            if v not in valda:
                print(f"  Miss avd {i + 1}: vinnare {v}, du hade {'-'.join(map(str, valda))}")
        utfall["ratt"] = ratt
    lokal = os.path.join(config.DATA_MAPP, "forslag", f"{spel_id}.json")
    if os.path.exists(lokal):
        try:
            with open(lokal, encoding="utf-8") as f:
                d = json.load(f)
            d["utfall"], d["ratt"] = utfall, utfall.get("ratt")
            with open(lokal, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1, default=str)
        except (OSError, ValueError):
            pass
    if till_supabase:
        try:
            _pusha_historik(con, spel_id)
            if forslag:
                supa.uppdatera("v75_forslag", "spel_id", spel_id, {"utfall": utfall, "ratt": utfall.get("ratt")})
        except supa.SupabaseFel as e:
            logg(f"FEL Supabase: {e}")
            return 2
    return 0


def _orattade(idag):
    """Förslag vars omgång har varit men som inte rättats."""
    if supa.aktiv():
        try:
            r = supa._anrop("GET", "v75_forslag", None, None,
                            {"select": "spel_id", "utfall": "is.null", "datum": f"lte.{idag}", "order": "datum.asc"})
            return [x["spel_id"] for x in r or []]
        except supa.SupabaseFel as e:
            logg(f"Varning: kunde inte läsa förslag från Supabase: {e}")
    mapp = os.path.join(config.DATA_MAPP, "forslag")
    ut = []
    if os.path.isdir(mapp):
        for f in sorted(os.listdir(mapp)):
            if not f.endswith(".json"):
                continue
            try:
                with open(os.path.join(mapp, f), encoding="utf-8") as fh:
                    d = json.load(fh)
                if str(d.get("datum", "")) <= idag and not d.get("utfall") and not d["spel_id"].startswith("DEMO"):
                    ut.append(d["spel_id"])
            except (OSError, ValueError, KeyError):
                pass
    return ut


def cmd_utvardera(a):
    if a.spel_id:
        return _utvardera_ett(a.spel_id, a.supabase)
    idag = dt.date.today().isoformat()
    lista = _orattade(idag)
    if not lista:
        sid = _senaste_forslag_id()
        if not sid:
            logg("Hittar inget sparat förslag att utvärdera.")
            return 1
        lista = [sid]
    kod = 0
    for sid in lista:
        try:
            kod = max(kod, _utvardera_ett(sid, a.supabase))
        except atg.HamtningsFel as e:
            logg(f"{sid}: {e}")
            kod = max(kod, 2)
    return kod


def _komplettera_utdelning():
    """Lägger till ATG:s utdelning på rättade omgångar som saknar den (t.ex. rättade före denna funktion)."""
    if not supa.aktiv():
        return
    try:
        rader = supa._anrop("GET", "v75_forslag", None, None,
                            {"select": "spel_id,utfall", "utfall": "not.is.null", "order": "datum.desc", "limit": "20"})
    except supa.SupabaseFel:
        return
    for r in rader or []:
        utf = r.get("utfall") or {}
        if utf.get("utdelning") or not utf.get("ratt_rad"):
            continue
        try:
            sid = r["spel_id"]
            omg = tolkning.tolka_omgang(atg.spelomgang(sid, max_alder_sek=None), sid.split("_")[0])
            if omg.get("utdelning"):
                supa.uppdatera("v75_forslag", "spel_id", sid, {"utfall": {**utf, "utdelning": omg["utdelning"]}})
                logg(f"Utdelning tillagd för {sid}.")
        except (atg.HamtningsFel, supa.SupabaseFel) as e:
            logg(f"{r.get('spel_id')}: {e}")


def _rattade_forslag(antal=12):
    """De senast rättade förslagen (Supabase, annars lokala filer)."""
    if supa.aktiv():
        try:
            return supa._anrop("GET", "v75_forslag", None, None, {
                "select": "spel_id,datum,bana,analys,forutsattningar,utfall",
                "utfall": "not.is.null", "order": "datum.desc", "limit": str(antal)}) or []
        except supa.SupabaseFel as e:
            logg(f"Varning: kunde inte läsa historik från Supabase: {e}")
    ut = []
    mapp = os.path.join(config.DATA_MAPP, "forslag")
    if os.path.isdir(mapp):
        for f in os.listdir(mapp):
            if f.endswith(".json") and not f.startswith("DEMO"):
                try:
                    with open(os.path.join(mapp, f), encoding="utf-8") as fh:
                        d = json.load(fh)
                    if d.get("utfall"):
                        ut.append(d)
                except (OSError, ValueError):
                    pass
    ut.sort(key=lambda d: str(d.get("datum")), reverse=True)
    return ut[:antal]


def historik_for_rapport(forslag_lista):
    from . import resultat
    ut = []
    for f in forslag_lista:
        try:
            r = resultat.forslag_resultat(f, f.get("utfall"))
        except Exception as e:  # en trasig gammal post ska aldrig stoppa rapporten
            logg(f"Hoppar över historik för {f.get('spel_id')}: {e}")
            continue
        if r:
            ut.append({"spel_id": f["spel_id"], "datum": str(f.get("datum") or ""), "bana": f.get("bana") or "", **r})
    return ut


def _har_marknad(analys_lista):
    """Fanns odds eller spelprocent i en sparad analys? None om okänt."""
    if not analys_lista:
        return None
    return any((h.get("odds") or h.get("v_andel")) for avd in analys_lista for h in (avd or []))


def _senaste_status(spel_id):
    """(tid för senaste analys, fanns odds/spelprocent då) – (None, None) om ingen analys finns."""
    post = None
    if supa.aktiv():
        try:
            r = supa._anrop("GET", "v75_forslag", None, None, {"select": "skapad,analys", "spel_id": f"eq.{spel_id}"})
            post = r[0] if r else None
        except supa.SupabaseFel:
            pass
    if post is None:
        try:
            with open(os.path.join(config.DATA_MAPP, "forslag", f"{spel_id}.json"), encoding="utf-8") as f:
                post = json.load(f)
        except (OSError, ValueError):
            return None, None
    return schema.tolka_tid(post.get("skapad")), _har_marknad(post.get("analys"))


def _kommande_omgangar(nu, dagar=7):
    """[(spelstopp, spel_id, bana, öppet)] för V75 som inte startat än, närmast först."""
    kommande = []
    for i in range(0, dagar + 1):
        d = (nu.date() + dt.timedelta(days=i)).isoformat()
        for _form, sid in atg.spel_id_for_dag(d, [config.SPELFORM]):
            try:
                omg = tolkning.tolka_omgang(atg.spelomgang(sid, max_alder_sek=600), config.SPELFORM)
            except atg.HamtningsFel as e:
                logg(f"{sid}: {e}")
                continue
            stopp = schema.spelstopp(omg)
            if stopp and stopp > nu:
                oppet = any((h.get("odds") or h.get("v_andel")) for l in omg["lopp"] for h in l["hastar"] if not h["struken"])
                kommande.append((stopp, sid, omg["bana"], oppet))
    return sorted(kommande)


def cmd_auto(a):
    """Körs två gånger i timmen av GitHub. Rättar avgjorda omgångar och analyserar
    nästa V75 när det är dags – oavsett veckodag (även jul- och extraomgångar)."""
    nu = dt.datetime.now(schema.SVERIGE)
    idag = nu.date().isoformat()

    # 1. rätta det som är avgjort (och komplettera utdelning på äldre rättningar)
    _komplettera_utdelning()
    for sid in _orattade(idag):
        try:
            _utvardera_ett(sid, a.supabase)
        except atg.HamtningsFel as e:
            logg(f"{sid}: {e}")

    # 2. hitta nästa V75 (idag + 7 dagar framåt)
    kommande = _kommande_omgangar(nu)
    if not kommande:
        logg("Ingen V75 de närmaste dagarna.")
        return 0
    stopp, sid, bana, oppet_nu = kommande[0]
    logg(f"Nästa V75: {sid} ({bana}), spelstopp {stopp.astimezone(schema.SVERIGE):%a %d %b %H:%M}.")
    if len(kommande) > 1:
        logg("Därefter: " + ", ".join(f"{s.astimezone(schema.SVERIGE):%d/%m %H:%M} {b}" for s, _, b, _o in kommande[1:]))
    logg("Spelet är öppet." if oppet_nu else "Spelet har inte öppnat än (inga odds/spelprocent).")

    # 3. analysera om det är dags
    senast, var_oppet = _senaste_status(sid)
    kor, orsak = schema.beslut(nu, stopp, senast, oppet_nu, var_oppet)
    logg(("Analyserar: " if kor else "Väntar: ") + orsak)
    if not kor:
        return 0
    return cmd_analys(argparse.Namespace(spel_id=sid, datum=None, strategi=None, budget=config.BUDGET,
                                         andelar=1, snabb=False, utan_vader=False, supabase=a.supabase))


STEG_SISTA = "Sista synken"   # stegets namn i .github/workflows/v75.yml


def _nagon_annan_vantar():
    """True om en tidigare startad GitHub-körning redan väntar in sista synken.
    Vid minsta osäkerhet False: två synkar är ofarligt, ingen alls är sämre."""
    repo, token, eget = (os.environ.get(k) for k in ("GITHUB_REPOSITORY", "GITHUB_TOKEN", "GITHUB_RUN_ID"))
    if not (repo and token and eget):
        return False

    def hamta(sokvag):
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/actions/{sokvag}", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=20) as svar:
            return json.loads(svar.read().decode())

    try:
        for k in hamta("runs?status=in_progress&per_page=50")["workflow_runs"]:
            if k["id"] >= int(eget):
                continue
            for jobb in hamta(f"runs/{k['id']}/jobs")["jobs"]:
                if any(s["name"] == STEG_SISTA and s["status"] == "in_progress" for s in jobb.get("steps") or []):
                    return True
    except (OSError, ValueError, KeyError, TypeError) as e:
        logg(f"Varning: kunde inte se andra körningar: {e}")
    return False


def cmd_sista(a):
    """Väntar in 15 min före spelstopp och gör då sista synken. Läser om spelstopp
    var femte minut, eftersom ATG kan flytta det under dagen."""
    nu = dt.datetime.now(schema.SVERIGE)
    kommande = _kommande_omgangar(nu, dagar=1)
    if not kommande:
        logg("Sista synken: ingen V75 på gång.")
        return 0
    stopp, sid, bana, _oppet = kommande[0]
    lage, sek = schema.sista_synk(nu, stopp)
    if lage == "nej":
        logg("Sista synken: inte dags än, eller för sent.")
        return 0
    if _nagon_annan_vantar():
        logg("Sista synken: en annan körning väntar redan.")
        return 0
    if lage == "kör":   # kom hit sent: hoppa över om synken redan är gjord
        senast, _ = _senaste_status(sid)
        if senast and senast >= stopp - schema.SISTA_SYNK:
            logg("Sista synken är redan gjord.")
            return 0
    while lage == "vänta":
        logg(f"Sista synken för {bana} startar {(stopp - schema.SISTA_SYNK).astimezone(schema.SVERIGE):%H:%M} "
             f"(spelstopp {stopp.astimezone(schema.SVERIGE):%H:%M}).")
        time.sleep(min(sek, 300))
        try:
            omg = tolkning.tolka_omgang(atg.spelomgang(sid, max_alder_sek=60), config.SPELFORM)
            stopp = schema.spelstopp(omg) or stopp
        except atg.HamtningsFel as e:
            logg(f"{sid}: {e}")   # behåll senast kända spelstopp
        lage, sek = schema.sista_synk(dt.datetime.now(schema.SVERIGE), stopp)
    if lage == "nej":
        logg("Sista synken: spelstopp har flyttats, avslutar.")
        return 0
    logg("Gör sista synken.")
    return cmd_analys(argparse.Namespace(spel_id=sid, datum=None, strategi=None, budget=config.BUDGET,
                                         andelar=1, snabb=False, utan_vader=False, supabase=a.supabase))


def _lopp_fran_db(con, spel_id):
    lopp = []
    for l in con.execute("SELECT * FROM hist_lopp WHERE spel_id = ? ORDER BY avd", [spel_id]):
        hastar = []
        for s in con.execute("SELECT * FROM hist_starter WHERE lopp_id = ? ORDER BY nr", [l["lopp_id"]]):
            hastar.append({
                "nr": s["nr"], "namn": s["namn"], "struken": bool(s["struken"]),
                "odds": s["slutodds"] or s["odds"], "v_andel": s["v_andel"], "spar": s["spar"],
                "tillagg": s["tillagg"] or 0, "distans": l["distans"], "kusk": s["kusk"] or "",
                "tranare": s["tranare"] or "", "barfota_fram": False, "barfota_bak": False,
                "skor_andrad": False, "vagn": "", "vagn_andrad": False, "pengar": 0, "alder": None,
                "stat_nu": {"starter": 0, "segrar": 0, "topp3": 0, "pengar": 0},
                "stat_fg": {"starter": 0, "segrar": 0, "topp3": 0, "pengar": 0},
                "rekord": None, "kusk_vinst": None, "tranare_vinst": None, "historik": [],
                "resultat_plac": s["plac"], "slutodds": s["slutodds"],
            })
        lopp.append({"avd": l["avd"], "id": l["lopp_id"], "distans": l["distans"], "startmetod": l["startmetod"],
                     "bana": l["bana"], "underlag": l["underlag"], "starttid": "", "sport": l["sport"],
                     "hastar": hastar, "_vinnare": l["vinnare_nr"], "_temp": l["temp"], "_datum": l["datum"]})
    return lopp


def _logloss(analys, vinnare):
    tot = n = 0
    for hastar, v in zip(analys, vinnare):
        p = next((h["p"] for h in hastar if h["nr"] == v), None)
        if p is not None:
            tot += -math.log(max(p, 1e-4))
            n += 1
    return tot, n


def cmd_backtest(a):
    """Testar modellen mot facit så som den hade sett ut före varje omgång (ingen framtida data).
    Jämför tre varianter: bara marknaden, modellen utan dagsform och hela modellen,
    samt ett system som bara följer folkets spel."""
    con = historik.db()
    _synka_historik_fran_supabase(con)
    former = [s.strip().upper() for s in (a.spelformer or "V75,V85").split(",")]
    spel = [r[0] for r in con.execute(
        f"SELECT spel_id FROM hist_lopp WHERE spelform IN ({','.join('?' * len(former))}) "
        f"GROUP BY spel_id HAVING COUNT(*) >= 5 ORDER BY MIN(datum)", former)]
    if a.senaste:
        spel = spel[-a.senaste:]
    if not spel:
        logg("Ingen historik att testa på. Kör 'python v75.py historik --veckor 52' först.")
        return 1
    if a.nivatest:
        from . import nivatest
        data = nivatest.forbered(con, spel, _lopp_fran_db, logg)
        if not data:
            logg("Inga kompletta omgångar att testa på.")
            return 1
        print(nivatest.kor(data, [float(x) for x in a.insatser.split(",")], config.RADPRIS))
        return 0
    utan_nya = {k: (0.0 if k in config.NYA_FAKTORER else v) for k, v in config.VIKTER.items()}
    bara_marknad = {k: 0.0 for k in config.VIKTER}
    varianter = {"marknad": bara_marknad, "utan dagsform": utan_nya, "hela modellen": config.VIKTER}
    res = {k: [] for k in list(varianter) + ["folket"]}
    p7 = []
    ll = {k: [0.0, 0] for k in varianter}
    for nr_spel, sid in enumerate(spel, 1):
        lopp = _lopp_fran_db(con, sid)
        datum = lopp[0]["_datum"]
        if a.med_hastdata:
            logg(f"  [{nr_spel}/{len(spel)}] hämtar hästdata för {sid} …")
            for l in lopp:
                for h in l["hastar"]:
                    if h["struken"]:
                        continue
                    try:
                        h["historik"] = tolkning.tolka_historik(atg.start_detaljer(l["id"], h["nr"], max_alder_sek=None), datum)
                    except Exception:
                        pass
        kontext = bygg_kontext(con, datum)
        vinnare = [l["_vinnare"] for l in lopp]
        hist_per = [historik.liknande_stat(con, l, l["_temp"], datum) for l in lopp]
        for namn_, vikter in varianter.items():
            analys = [modell.analysera_lopp(l, {"temp": l["_temp"]} if l["_temp"] is not None else None, hi,
                                            kontext, datum=datum, vikter_in=vikter) for l, hi in zip(lopp, hist_per)]
            if any(not x for x in analys):
                break
            tot, n = _logloss(analys, vinnare)
            ll[namn_][0] += tot
            ll[namn_][1] += n
            sig = [sysmod.lopp_signal(h) for h in analys]
            s = sysmod.bygg_system(analys, a.strategi, budget=a.budget, signaler=sig)
            res[namn_].append((len(vinnare), sum(1 for v, valda in zip(vinnare, s["valda"]) if v in valda)))
            if namn_ == "hela modellen":
                p7.append(s["p_alla_ratt"])
            if namn_ == "marknad":
                folk = [[{**h, "p": (h["v_andel"] or 0.001)} for h in avd] for avd in analys]
                sf = sysmod.bygg_system(folk, "saker", budget=a.budget)
                res["folket"].append((len(vinnare), sum(1 for v, valda in zip(vinnare, sf["valda"]) if v in valda)))
    print(f"Backtest på {len(res['folket'])} omgångar ({', '.join(former)}), insats {a.budget:.0f} kr, nivå {a.strategi}:")
    for namn_, lst in res.items():
        if not lst:
            continue
        alla = sum(1 for n, r in lst if r == n)
        m1 = sum(1 for n, r in lst if r >= n - 1)
        m2 = sum(1 for n, r in lst if r >= n - 2)
        snitt = sum(r for _, r in lst) / len(lst)
        extra = ""
        if namn_ in ll and ll[namn_][1]:
            extra = f" | träffsäkerhet (log-loss, lägre = bättre) {ll[namn_][0] / ll[namn_][1]:.4f}"
        print(f"  {namn_:<14} alla rätt {alla:>3} | -1: {m1:>3} | -2: {m2:>3} | snitt rätt {snitt:.2f}{extra}")
    if p7:
        fakt = sum(1 for n, r in res["hela modellen"] if r == n)
        print(f"7 rätt: förväntat {sum(p7):.2f} st enligt modellen (snitt {sum(p7) / len(p7) * 100:.2f} % per omgång),"
              f" utfall {fakt} st")
    if not a.med_hastdata:
        print("Obs: utan --med-hastdata saknas hästarnas tidigare starter, så vila, formkurva, bana/distans och\n"
              "kuskbyte kan inte testas. Tränar-/kuskform testas ändå. Kör t.ex.:\n"
              "  python v75.py backtest --med-hastdata --senaste 12")
    return 0


def cmd_kalibrera(a):
    from . import kalibrera as kal
    con = historik.db()
    _synka_historik_fran_supabase(con)
    former = [s.strip().upper() for s in (a.spelformer or "V75,V85").split(",")]
    spel = [r[0] for r in con.execute(
        f"SELECT spel_id FROM hist_lopp WHERE spelform IN ({','.join('?' * len(former))}) "
        f"GROUP BY spel_id HAVING COUNT(*) >= 5 ORDER BY MIN(datum)", former)]
    if a.senaste:
        spel = spel[-a.senaste:]
    if len(spel) < 6:
        logg("För få omgångar i historiken (minst 6 behövs, gärna 30+). Kör 'python v75.py historik --veckor 52'.")
        return 1
    logg(f"Förbereder {len(spel)} omgångar …")
    data = kal.forbered(con, spel, _lopp_fran_db, bygg_kontext, a.med_hastdata, logg)
    rapp = kal.kor(data, logg)
    print(kal.skriv_rapport(rapp))
    if a.spara:
        if not rapp["rekommendera"] and not a.tvinga:
            logg("Sparar inte: ingen säker förbättring. Lägg till --tvinga om du ändå vill spara.")
            return 0
        with open(config.VIKTER_FIL, "w", encoding="utf-8") as f:
            json.dump({"vikter": rapp["nya_vikter"], "styrka": rapp["ny_styrka"],
                       "skapad": dt.datetime.now().isoformat(timespec="seconds"),
                       "underlag": {"omgangar": rapp["omgangar"], "lopp": rapp["lopp"], "test": rapp["test"]}},
                      f, ensure_ascii=False, indent=1)
        logg(f"Sparat: {config.VIKTER_FIL}. Ladda upp filen till GitHub så används vikterna även på lördagarna.")
    return 0


def cmd_radata(a):
    """Felsökning: visar en del av ATG:s rådata för en omgång (t.ex. --nyckel pools)."""
    data = atg.spelomgang(a.spel_id, max_alder_sek=60)
    for n in (a.nyckel or "").split("."):
        if n:
            data = data.get(n) if isinstance(data, dict) else (data[int(n)] if isinstance(data, list) and n.isdigit() else None)
    print(json.dumps(data, ensure_ascii=False, indent=1)[:a.max_tecken])
    return 0


def cmd_nyheter(a):
    """Visar vilka nyheter som hittas om hästarna i en omgång. Sparar ingenting.
    För en omgång som redan gått visas bara det som var publicerat före spelstopp."""
    spel_id = a.spel_id or atg.nasta_omgang(config.SPELFORM, dt.date.fromisoformat(a.datum) if a.datum else None)
    omg = tolkning.tolka_omgang(atg.spelomgang(spel_id, max_alder_sek=120), config.SPELFORM)
    nu, stopp = dt.datetime.now(dt.timezone.utc), schema.spelstopp(omg)
    nu = min(nu, stopp) if stopp else nu
    antal, paverkade = nyheter.koppla(omg, nyheter.hamta_nyheter(logg), nu)
    print(f"{spel_id} ({omg['bana']}), nyheter om {antal} hästar, {paverkade} får ändrad chans:")
    for l in omg["lopp"]:
        for h in l["hastar"]:
            for n in h["nyheter"]:
                print(f"  Avd {l['avd']} nr {h['nr']} {h['namn']} [{n['signal']:+d}] "
                      f"{schema.tolka_tid(n['tid']).astimezone(schema.SVERIGE):%d/%m %H:%M} {n['kalla']}: {n['rubrik']}")
        v = tolkning.vinnare(l)
        if v:
            print(f"  Avd {l['avd']} vinnare: {v}")
    return 0


def cmd_synk(a):
    con = historik.db()
    if a.riktning == "upp":
        _pusha_historik(con)
    else:
        con.execute("DELETE FROM hist_starter")
        con.execute("DELETE FROM hist_lopp")
        con.commit()
        _synka_historik_fran_supabase(con)
    return 0


def cmd_demo(a):
    """Kör hela kedjan på påhittad data – visar hur det ser ut utan nätverk."""
    from . import testdata
    import tempfile
    con = historik.db(os.path.join(tempfile.mkdtemp(), "demo.sqlite"))
    for vecka in range(1, 41):
        d = (dt.date(2026, 12, 12) - dt.timedelta(days=7 * vecka)).isoformat()
        omg_h = tolkning.tolka_omgang(testdata.skapa_omgang(d, seed=vecka + 100, avgjord=True), "V75")
        historik.spara_omgang(con, omg_h, {"Solvalla": {"temp": 2.0 - vecka % 9, "nederbord_24h": 1.0}})
    omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=7), "V75")
    omg["id"] = "DEMO_" + omg["id"]

    def detalj(lopp_id, nr):
        h = next(h for l in omg["lopp"] if l["id"] == lopp_id for h in l["hastar"] if h["nr"] == nr)
        return testdata.skapa_start_detalj(hash((lopp_id, nr)) % 10_000, styrka=1 / (h["odds"] or 10))

    # Påhittad tidigare oddsbild (kl. 08.07) så att oddsrörelser syns i demon
    import random as _r
    _rng = _r.Random(3)
    tidig = {"tid": "2026-12-12T07:07:00+00:00", "omg": json.loads(json.dumps(omg))}
    for l in tidig["omg"]["lopp"]:
        for h in l["hastar"]:
            if h.get("odds"):
                h["odds"] = round(h["odds"] * _rng.choice([0.7, 0.95, 1.0, 1.0, 1.05, 1.5]), 2)
    historik.spara_snapshot(con, tidig["omg"], tidig["tid"])
    demo_kontext = bygg_kontext(con, omg["datum"], omg["id"], "2026-12-12T09:00:00+00:00")
    analys, summor, stats = analysera_omgang(
        omg, con, detalj_hamtare=detalj, kontext=demo_kontext,
        vader_hamtare=lambda b, t: {"temp": -2.5, "nederbord_24h": 3.1, "sno_24h": 0, "vind_ms": 4.0, "tung_bana_risk": False})
    signaler = [s["signal"] for s in stats]
    sys_ = sysmod.bygg_system(analys, a.strategi or sysmod.rekommenderad_niva(signaler)[0],
                              budget=a.budget, signaler=signaler)
    meta = _meta(con, omg, stats, "DEMO – påhittad data, inga riktiga hästar.")
    # Exempelhistorik: tre påhittade, avgjorda omgångar
    demo_hist = []
    for vecka, utd in ((1, {"7": 10764.0, "6": 154.0, "5": 22.0}), (2, {"7": 0.0, "6": 412.0, "5": 41.0}),
                       (3, {"7": 2350.0, "6": 61.0, "5": 9.0})):
        d = (dt.date(2026, 12, 12) - dt.timedelta(days=7 * vecka)).isoformat()
        ho = tolkning.tolka_omgang(testdata.skapa_omgang(d, seed=vecka + 100, avgjord=True), "V75")
        ha = [modell.analysera_lopp(l) for l in ho["lopp"]]
        demo_hist.append({"spel_id": f"DEMO_{d}", "datum": d, "bana": "Solvalla (demo)",
                          "analys": [[{k: h.get(k) for k in ("nr", "namn", "p", "v_andel", "p_marknad")} for h in avd] for avd in ha],
                          "forutsattningar": [{"signal": sysmod.lopp_signal(h)} for h in ha],
                          "utfall": {"ratt_rad": [tolkning.vinnare(l) for l in ho["lopp"]], "utdelning": utd}})
    meta["historik"] = historik_for_rapport(demo_hist)
    meta["spelstopp"] = "15.00"
    meta["spelstopp_iso"] = (dt.datetime.now(schema.SVERIGE) + dt.timedelta(hours=2, minutes=14)).isoformat()
    html_txt = rapport.html_rapport(omg, sys_, analys, summor, meta)
    _spara_forslag(omg, sys_, analys, summor, stats, html_txt)
    print(rapport.text_rapport(omg, sys_, analys, summor, meta))
    logg(f"\nDemo-rapport: {os.path.join(config.UT_MAPP, omg['id'] + '.html')}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="v75", description="V75-analys: hämtar ATG-data, väder och historik och föreslår ett system på max 100 kr.")
    sub = p.add_subparsers(dest="kommando", required=True)

    an = sub.add_parser("analys", help="Analysera kommande omgång och bygg system")
    an.add_argument("--spel-id", help="t.ex. V75_2026-12-12_15_5 (annars nästa omgång)")
    an.add_argument("--datum", help="Leta omgång från detta datum (ÅÅÅÅ-MM-DD)")
    an.add_argument("--strategi", "--niva", dest="strategi", choices=sysmod.STRATEGIER, default=None,
                    help="saker / standard / hog (standard: den nivå analysen rekommenderar)")
    an.add_argument("--budget", "--insats", dest="budget", type=float, default=config.BUDGET,
                    help="Insats i kr för förslaget i terminalen (rapporten har rullista)")
    an.add_argument("--andelar", type=int, default=1, help="Dela systemet på N andelar (visar pris per andel)")
    an.add_argument("--snabb", action="store_true", help="Hoppa över hästarnas tidigare starter (snabbare)")
    an.add_argument("--utan-vader", action="store_true")
    an.add_argument("--supabase", action="store_true", help="Spara resultatet i Supabase")
    an.set_defaults(fn=cmd_analys)

    hi = sub.add_parser("historik", help="Bygg historisk databas av avgjorda omgångar")
    hi.add_argument("--veckor", type=int, default=52)
    hi.add_argument("--spelformer", help="t.ex. V75,V85,V64 (standard: alla jämförbara)")
    hi.add_argument("--utan-vader", action="store_true")
    hi.add_argument("--supabase", action="store_true")
    hi.set_defaults(fn=cmd_historik)

    ut = sub.add_parser("utvardera", help="Rätta förslaget mot facit och spara i historiken")
    ut.add_argument("--spel-id")
    ut.add_argument("--supabase", action="store_true")
    ut.set_defaults(fn=cmd_utvardera)

    bt = sub.add_parser("backtest", help="Testa modellen mot historiska omgångar")
    bt.add_argument("--strategi", "--niva", dest="strategi", choices=sysmod.STRATEGIER, default="standard")
    bt.add_argument("--budget", "--insats", dest="budget", type=float, default=config.BUDGET)
    bt.add_argument("--med-hastdata", action="store_true",
                    help="Hämta hästarnas tidigare starter så att alla dagsformsfaktorer testas (långsamt, ~1 min/omgång)")
    bt.add_argument("--senaste", type=int, default=0, help="Testa bara de N senaste omgångarna")
    bt.add_argument("--spelformer", default="V75,V85")
    bt.add_argument("--nivatest", action="store_true", help="Jämför sätt att välja spikar på varje risknivå")
    bt.add_argument("--insatser", default="100,300,1200", help="Insatser i kr för --nivatest, t.ex. 100,300")
    bt.set_defaults(fn=cmd_backtest)

    ka = sub.add_parser("kalibrera", help="Testa varje faktor och ta fram vikter från facit (träning/test)")
    ka.add_argument("--med-hastdata", action="store_true", help="Ta med hästarnas tidigare starter (krävs för dagsform)")
    ka.add_argument("--senaste", type=int, default=0)
    ka.add_argument("--spelformer", default="V75,V85")
    ka.add_argument("--spara", action="store_true", help="Spara föreslagna vikter i v75verktyg/vikter.json")
    ka.add_argument("--tvinga", action="store_true", help="Spara även om förbättringen är osäker")
    ka.set_defaults(fn=cmd_kalibrera)

    au = sub.add_parser("auto", help="Smart schema: rättar avgjorda omgångar och analyserar nästa V75 när det är dags")
    au.add_argument("--supabase", action="store_true")
    au.set_defaults(fn=cmd_auto)

    si = sub.add_parser("sista", help="Vänta in 15 min före spelstopp och gör sista synken (körs efter auto)")
    si.add_argument("--supabase", action="store_true")
    si.set_defaults(fn=cmd_sista)

    rd = sub.add_parser("radata", help="Felsökning: visa ATG:s rådata för en omgång")
    rd.add_argument("--spel-id", required=True)
    rd.add_argument("--nyckel", default="", help="t.ex. pools eller races.0.starts.0")
    rd.add_argument("--max-tecken", type=int, default=4000)
    rd.set_defaults(fn=cmd_radata)

    ny = sub.add_parser("nyheter", help="Visa nyheter om hästarna i en omgång (sparar ingenting)")
    ny.add_argument("--spel-id", help="annars nästa omgång")
    ny.add_argument("--datum", help="Leta omgång från detta datum (ÅÅÅÅ-MM-DD)")
    ny.set_defaults(fn=cmd_nyheter)

    sy = sub.add_parser("synk", help="Synka historik med Supabase")
    sy.add_argument("riktning", choices=["upp", "ner"])
    sy.set_defaults(fn=cmd_synk)

    de = sub.add_parser("demo", help="Kör med påhittad data (ingen nätverkstrafik)")
    de.add_argument("--strategi", "--niva", dest="strategi", choices=sysmod.STRATEGIER, default=None)
    de.add_argument("--budget", "--insats", dest="budget", type=float, default=config.BUDGET)
    de.set_defaults(fn=cmd_demo)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except atg.HamtningsFel as e:
        logg(f"FEL: {e}")
        return 2
    except supa.SupabaseFel as e:
        logg(f"FEL Supabase: {e}")
        if "42501" in str(e) or "permission denied" in str(e):
            logg("Lösning: kör behörighetsraderna (GRANT) längst ner i supabase/schema.sql i Supabase SQL Editor.")
        elif " 401 " in str(e) or "Invalid API key" in str(e):
            logg("Lösning: kontrollera att SUPABASE_SERVICE_KEY är secret/service_role-nyckeln.")
        return 2
    except KeyboardInterrupt:
        logg("Avbrutet.")
        return 130
