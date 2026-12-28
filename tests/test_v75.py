"""Tester utan nätverk. Kör: python -m unittest discover tests"""
import copy
import datetime as dt
import io
import math
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp()
os.environ["V75_DATA"] = os.path.join(TMP, "data")
os.environ["V75_UT"] = os.path.join(TMP, "ut")
os.environ["V75_CACHE"] = os.path.join(TMP, "cache")

from v75verktyg import atg, config, historik, huvud, modell, rapport, system, testdata, tolkning  # noqa: E402


# Testerna ska aldrig hämta riktiga nyheter
mock.patch("v75verktyg.nyheter._hamta", side_effect=OSError("inget nätverk i testerna")).start()


def _hist_db(veckor=30):
    con = historik.db(os.path.join(tempfile.mkdtemp(), "h.sqlite"))
    for v in range(1, veckor + 1):
        d = (dt.date(2026, 12, 12) - dt.timedelta(days=7 * v)).isoformat()
        historik.spara_omgang(con, tolkning.tolka_omgang(testdata.skapa_omgang(d, seed=200 + v, avgjord=True), "V75"),
                              {"Solvalla": {"temp": 1.0, "nederbord_24h": 0.5}})
    return con


class TestHjalpare(unittest.TestCase):
    def test_kmtid(self):
        self.assertAlmostEqual(atg.kmtid_sek({"minutes": 1, "seconds": 12, "tenths": 4}), 72.4)
        self.assertAlmostEqual(atg.kmtid_sek("1.12,4"), 72.4)
        self.assertAlmostEqual(atg.kmtid_sek("12,4a"), 72.4)
        self.assertIsNone(atg.kmtid_sek({"minutes": 0, "seconds": 0, "tenths": 0, "code": "u"}))
        self.assertIsNone(atg.kmtid_sek("dist"))
        self.assertIsNone(atg.kmtid_sek(None))

    def test_odds_skala(self):
        self.assertEqual(atg.odds_tal([345, 1200, None]), [3.45, 12.0, None])
        self.assertEqual(atg.odds_tal([3450, 12000]), [3.45, 12.0])
        self.assertEqual(atg.odds_tal([None, None]), [None, None])

    def test_saker_lasning(self):
        self.assertIsNone(atg.g({"a": None}, "a", "b"))
        self.assertEqual(atg.g({"a": [{"b": 5}]}, "a", 0, "b"), 5)
        self.assertEqual(atg.g("text", "a", standard=1), 1)


class TestBudget(unittest.TestCase):
    def test_max_rader(self):
        self.assertEqual(config.MAX_RADER, 166)
        self.assertLessEqual(config.MAX_RADER * config.RADPRIS, config.BUDGET)

    def test_aldrig_over_budget(self):
        con = _hist_db(5)
        for seed in range(25):
            omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=seed), "V75")
            analys, _, _ = huvud.analysera_omgang(omg, con, hamta_hastdata=False, hamta_vader=False)
            for strategi in system.STRATEGIER:
                s = system.bygg_system(analys, strategi)
                self.assertLessEqual(s["kostnad"], 100.0)
                self.assertLessEqual(s["rader"], 166)
                self.assertEqual(s["rader"], eval("*".join(str(len(v)) for v in s["valda"])))
                self.assertTrue(all(len(v) >= 1 for v in s["valda"]))

    def test_optimal_mot_bruteforce(self):
        import itertools
        import math
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=3), "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        s = system.bygg_system(analys, "saker", max_rader_=30)
        basta = -1
        kum = [[sum(h["p"] for h in a[:n]) for n in range(1, len(a) + 1)] for a in analys]
        for val in itertools.product(*[range(1, 7)] * 7):
            if math.prod(val) <= 30:
                v = math.prod(kum[i][n - 1] for i, n in enumerate(val))
                basta = max(basta, v)
        self.assertAlmostEqual(s["p_alla_ratt"], basta, places=9)


class TestFelfall(unittest.TestCase):
    def test_strukna_halls_utanfor(self):
        raw = testdata.skapa_omgang(seed=11)
        raw["races"][0]["starts"][0]["scratched"] = True
        omg = tolkning.tolka_omgang(raw, "V75")
        res = modell.analysera_lopp(omg["lopp"][0])
        self.assertNotIn(1, [h["nr"] for h in res])
        self.assertAlmostEqual(sum(h["p"] for h in res), 1.0, places=6)

    def test_utan_odds_anvands_spelprocent(self):
        raw = testdata.skapa_omgang(seed=12)
        for r in raw["races"]:
            for s in r["starts"]:
                s["pools"].pop("vinnare")
        omg = tolkning.tolka_omgang(raw, "V75")
        res = modell.analysera_lopp(omg["lopp"][0])
        self.assertEqual(res[0]["_marknad_kalla"], "spelprocent")

    def test_helt_tom_data(self):
        """Lopp med nästan inga fält får inte krascha."""
        raw = {"id": "V75_2026-12-12_5_4", "races": [
            {"id": f"r{i}", "starts": [{"number": n, "horse": {}} for n in range(1, 6)]} for i in range(7)]}
        omg = tolkning.tolka_omgang(raw, "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        s = system.bygg_system(analys)
        self.assertLessEqual(s["kostnad"], 100)
        rapport.html_rapport(omg, s, analys, [[] for _ in analys])

    def test_konstiga_typer(self):
        raw = testdata.skapa_omgang(seed=13)
        st = raw["races"][1]["starts"][2]
        st["horse"]["money"] = "okänt"
        st["horse"]["statistics"] = None
        st["driver"] = None
        st["pools"]["vinnare"]["odds"] = "abc"
        st["horse"]["shoes"] = None
        st["postPosition"] = None
        omg = tolkning.tolka_omgang(raw, "V75")
        res = modell.analysera_lopp(omg["lopp"][1])
        self.assertTrue(res)

    def test_avdelning_utan_hastar_ger_tydligt_fel(self):
        raw = testdata.skapa_omgang(seed=14)
        for s in raw["races"][2]["starts"]:
            s["scratched"] = True
        omg = tolkning.tolka_omgang(raw, "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        with self.assertRaises(ValueError):
            system.bygg_system(analys)

    def test_html_escapar(self):
        raw = testdata.skapa_omgang(seed=15)
        raw["races"][0]["starts"][0]["horse"]["name"] = "<script>alert(1)</script>"
        raw["races"][0]["starts"][0]["scratched"] = False
        omg = tolkning.tolka_omgang(raw, "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        s = system.bygg_system(analys)
        h = rapport.html_rapport(omg, s, analys, [[] for _ in analys])
        self.assertNotIn("<script>alert", h)

    def test_historik_inget_framtida(self):
        d = testdata.skapa_start_detalj(1, fore=dt.date(2026, 12, 30))
        poster = tolkning.tolka_historik(d, fore_datum="2026-12-01")
        self.assertTrue(all(p["datum"] < "2026-12-01" for p in poster))

    def test_modell_far_inte_avvika_extremt(self):
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=16), "V75")
        for l in omg["lopp"]:
            for h in modell.analysera_lopp(l):
                self.assertLess(h["p"] / h["p_kalibrerad"], 2.5 * 1.6)


class TestHistorik(unittest.TestCase):
    def test_liknande_och_kalibrering(self):
        con = _hist_db(30)
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=99), "V75")
        stat = historik.liknande_stat(con, omg["lopp"][0], 1.0, "2026-12-12")
        self.assertIsNotNone(stat)
        self.assertGreater(stat["antal_lopp"], 0)
        self.assertTrue(0 <= stat["fav_vinst"] <= 1)
        for k in stat["kalibrering"]:
            self.assertGreater(k["kvot"], 0)

    def test_tom_databas(self):
        con = historik.db(os.path.join(tempfile.mkdtemp(), "tom.sqlite"))
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=98), "V75")
        self.assertIsNone(historik.liknande_stat(con, omg["lopp"][0]))

    def test_ingen_lacka_fran_framtiden(self):
        con = _hist_db(10)
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=97), "V75")
        stat = historik.liknande_stat(con, omg["lopp"][0], None, "2026-11-01")
        tidiga = con.execute("SELECT COUNT(*) FROM hist_lopp WHERE datum < '2026-11-01'").fetchone()[0]
        self.assertLessEqual((stat or {}).get("antal_lopp", 0), tidiga)


class TestKommandon(unittest.TestCase):
    def test_demo(self):
        with mock.patch("sys.stdout", new=io.StringIO()) as ut:
            self.assertEqual(huvud.main(["demo"]), 0)
        self.assertIn("Kostnad", ut.getvalue())
        self.assertTrue(os.path.exists(os.path.join(os.environ["V75_UT"], "senaste.html")))

    def test_analys_och_utvardera_med_mockad_atg(self):
        raw = testdata.skapa_omgang(seed=21)
        avgjord = testdata.skapa_omgang(seed=21, avgjord=True)

        def falsk_spelomgang(sid, max_alder_sek=None):
            return avgjord if falsk_spelomgang.avgjord else raw
        falsk_spelomgang.avgjord = False
        with mock.patch.object(atg, "spelomgang", falsk_spelomgang), \
                mock.patch.object(atg, "start_detaljer", lambda lid, n, **k: testdata.skapa_start_detalj(n)), \
                mock.patch("v75verktyg.vader.vader_for_lopp", lambda b, t: {"temp": 0.0, "nederbord_24h": 0}), \
                mock.patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(huvud.main(["analys", "--spel-id", raw["id"]]), 0)
            falsk_spelomgang.avgjord = True
            with mock.patch("sys.stdout", new=io.StringIO()) as ut:
                self.assertEqual(huvud.main(["utvardera", "--spel-id", raw["id"]]), 0)
            self.assertIn("rätt", ut.getvalue())

    def test_backtest(self):
        con = historik.db()
        for v in range(1, 16):
            d = (dt.date(2026, 12, 12) - dt.timedelta(days=7 * v)).isoformat()
            historik.spara_omgang(con, tolkning.tolka_omgang(testdata.skapa_omgang(d, seed=300 + v, avgjord=True), "V75"))
        with mock.patch("sys.stdout", new=io.StringIO()) as ut:
            self.assertEqual(huvud.main(["backtest"]), 0)
        self.assertIn("Backtest", ut.getvalue())

    def test_hamtfel_ger_snallt_fel(self):
        def kasta(*a, **k):
            raise atg.HamtningsFel("ATG nere")
        with mock.patch.object(atg, "spelomgang", kasta), mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(huvud.main(["analys", "--spel-id", "V75_x"]), 2)


if __name__ == "__main__":
    unittest.main()


class TestNivaerOchInsats(unittest.TestCase):
    def _analys(self, seed):
        con = _hist_db(5)
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=seed), "V75")
        analys, _, stats = huvud.analysera_omgang(omg, con, hamta_hastdata=False, hamta_vader=False)
        return omg, analys, [s["signal"] for s in stats]

    def test_alla_insatser_och_nivaer_haller_budget(self):
        for seed in (1, 2, 3):
            _, analys, sig = self._analys(seed)
            for insats in rapport.INSATSER:
                for niva in ("saker", "standard", "hog"):
                    s = system.bygg_system(analys, niva, budget=insats, signaler=sig)
                    self.assertLessEqual(s["kostnad"], insats + 1e-9, (insats, niva))
                    self.assertLessEqual(s["rader"], system.max_rader(insats))

    def test_saker_har_hogst_traffchans(self):
        _, analys, sig = self._analys(4)
        p = {n: system.bygg_system(analys, n, signaler=sig)["p_alla_ratt"] for n in ("saker", "standard", "hog")}
        self.assertGreaterEqual(p["saker"] + 1e-12, p["standard"])
        self.assertGreaterEqual(p["saker"] + 1e-12, p["hog"])

    def test_hog_risk_ger_hogre_vardekvot(self):
        _, analys, sig = self._analys(5)
        s, h = (system.bygg_system(analys, n, signaler=sig) for n in ("saker", "hog"))
        self.assertGreaterEqual(h["vardekvot"] + 1e-9, s["vardekvot"])

    def test_skrall_signal(self):
        hastar = [{"nr": i, "namn": f"H{i}", "p": p, "v_andel": a} for i, (p, a) in
                  enumerate([(0.2, 0.4), (0.15, 0.3), (0.2, 0.06), (0.2, 0.05), (0.25, 0.19)], 1)]
        self.assertEqual(system.lopp_signal(hastar)["typ"], "SKRÄLLCHANS")
        sakert = [{"nr": 1, "namn": "F", "p": 0.7, "v_andel": 0.6}] + \
                 [{"nr": i, "namn": "x", "p": 0.3 / 6, "v_andel": 0.4 / 6} for i in range(2, 8)]
        self.assertEqual(system.lopp_signal(sakert)["typ"], "SPELA SÄKERT")

    def test_skrallhast_alltid_med(self):
        for seed in range(1, 12):
            _, analys, sig = self._analys(seed)
            for niva in ("standard", "hog"):
                s = system.bygg_system(analys, niva, signaler=sig)
                skrall = [i for i, sg in enumerate(sig) if sg.get("typ") == "SKRÄLLCHANS" and sg.get("skrall_nr") is not None]
                for i in s["skrall_garderade"]:
                    self.assertIn(sig[i]["skrall_nr"], s["valda"][i])
                    self.assertGreaterEqual(len(s["valda"][i]), 2)
                # släppta krav ska vara de med lägst skrällchans
                slappta = [i for i in skrall if i not in s["skrall_garderade"]]
                if slappta and s["skrall_garderade"]:
                    self.assertLessEqual(max(sig[i]["skrall_chans"] for i in slappta),
                                         min(sig[i]["skrall_chans"] for i in s["skrall_garderade"]) + 1e-12)
                if skrall:
                    self.assertTrue(s["skrall_garderade"], "minst en skräll ska garderas när det finns skrällopp")

    def test_mer_pengar_aldrig_samre_chans(self):
        _, analys, sig = self._analys(6)
        forra = 0
        for insats in rapport.INSATSER:
            p = system.bygg_system(analys, "saker", budget=insats, signaler=sig)["p_alla_ratt"]
            self.assertGreaterEqual(p + 1e-12, forra)
            forra = p

    def test_javascript_samma_som_python(self):
        import shutil
        node = shutil.which("node")
        if not node:
            self.skipTest("node saknas")
        omg, analys, sig = self._analys(7)
        self._jamfor_js(node, omg, analys, sig)
        # samma omgång med storfavoriter i fyra lopp, så att spikkraven slår till
        for i, a in ((0, .70), (2, .62), (3, .50), (5, .45)):
            hast = max(analys[i], key=lambda h: h["p"])
            rest = sum(h["v_andel"] for h in analys[i] if h is not hast)
            for h in analys[i]:
                h["v_andel"] = a if h is hast else h["v_andel"] / rest * (1 - a)
        self.assertEqual(sum(system.spikkrav(analys, "hog")), 11)
        self._jamfor_js(node, omg, analys, sig)

    def _jamfor_js(self, node, omg, analys, sig):
        import subprocess
        meta = {"signaler": sig}
        s0 = system.bygg_system(analys, "standard", signaler=sig)
        sida = rapport.html_rapport(omg, s0, analys, [[] for _ in analys], meta)
        data = sida.split('<script type="application/json" id="data">')[1].split("</script>")[0]
        js = rapport.JS.split("function hojd()")[0]
        fall = [(i, n) for i in (3, 20, 100, 300, 1500, 5000) for n in ("saker", "standard", "hog")]
        kod = ("const document={getElementById:()=>({textContent:" + json.dumps(data) + "})};"
               "const localStorage={getItem:()=>null,setItem:()=>{}};" + js +
               f"console.log(JSON.stringify({json.dumps(fall)}.map(([i,n])=>bygg(i,n).valda.map(v=>[...v].sort((a,b)=>a-b)))));")
        ut = json.loads(subprocess.run([node, "-e", kod], capture_output=True, text=True, check=True).stdout)
        # Python räknar med oavrundade sannolikheter; jämför med samma avrundning som rapporten
        avrundad = [[{**h, "p": round(h["p"], 5), "v_andel": round(h["v_andel"], 5) if h.get("v_andel") is not None else None}
                     for h in avd] for avd in analys]
        for (insats, niva), js_val in zip(fall, ut):
            py = system.bygg_system(avrundad, niva, budget=insats, signaler=sig)
            self.assertEqual([sorted(v) for v in py["valda"]], js_val, (insats, niva))


class TestSpikkrav(unittest.TestCase):
    """Fyra lopp med storfavorit, tre öppna."""
    def _analys(self):
        def avd(fav_p, fav_a, n=8):
            r, ra = (1 - fav_p) / (n - 1), (1 - fav_a) / (n - 1)
            return [{"nr": i + 1, "namn": f"H{i + 1}", "p": fav_p if i == 0 else r + (4 - i) * 0.004,
                     "v_andel": fav_a if i == 0 else ra, "motivering": {"plus": [], "minus": []}} for i in range(n)]
        return [avd(.60, .70), avd(.55, .66), avd(.50, .60), avd(.45, .45), avd(.25, .30), avd(.22, .28), avd(.30, .44)]

    def test_krav_per_niva(self):
        a = self._analys()
        self.assertEqual(system.spikkrav(a, "saker"), [1] * 7)
        self.assertEqual(system.spikkrav(a, "standard"), [1, 2, 2, 2, 1, 1, 1])
        self.assertEqual(system.spikkrav(a, "hog"), [2, 2, 2, 2, 1, 1, 1])

    def test_systemet_foljer_kraven(self):
        a = self._analys()
        for insats in (20, 100, 300, 1200):
            std = system.bygg_system(a, "standard", budget=insats)["antal_per_avd"]
            hog = system.bygg_system(a, "hog", budget=insats)["antal_per_avd"]
            self.assertTrue(all(n >= 2 for n in std[1:4]), (insats, std))
            self.assertTrue(all(n >= 2 for n in hog[:4]), (insats, hog))
        saker = system.bygg_system(a, "saker", budget=100)["antal_per_avd"]
        self.assertGreaterEqual(sum(n == 1 for n in saker[:4]), 2)

    def test_liten_insats_slapper_krav(self):
        for insats in (0.6, 1.2, 5):
            s = system.bygg_system(self._analys(), "hog", budget=insats)
            self.assertLessEqual(s["kostnad"], insats)

    def test_utan_spelprocent(self):
        a = [[{**h, "v_andel": None} for h in avd] for avd in self._analys()]
        self.assertEqual(system.spikkrav(a, "hog"), [1] * 7)


class TestDagsform(unittest.TestCase):
    from v75verktyg import dagsform as df

    def _hast(self, historik_poster, **extra):
        h = {"nr": 1, "namn": "Test", "kusk": "Björn Goop", "kusk_vinst": 0.2, "tranare": "T A",
             "distans": 2140, "odds": 4.0, "historik": historik_poster}
        h.update(extra)
        return h

    def _post(self, datum, plac=1, kmtid=72.0, bana="Solvalla", distans=2140, kusk="Björn Goop"):
        return {"datum": datum, "placering": plac, "kmtid": kmtid, "galopp": False, "diskad": False,
                "startmetod": "auto", "distans": distans, "spar": 1, "bana": bana, "odds": 3.0, "kusk": kusk}

    def test_vila(self):
        h = self._hast([self._post("2026-11-20")])
        v, dagar, st60 = self.df.vila(h, "2026-12-12")
        self.assertEqual(dagar, 22)
        self.assertGreater(v, 0)
        h = self._hast([self._post("2026-06-01")])
        v, dagar, _ = self.df.vila(h, "2026-12-12")
        self.assertLess(v, 0)
        self.assertIn("paus", self.df.vila_text(dagar, 1)[1])
        self.assertEqual(self.df.vila(self._hast([]), "2026-12-12"), (None, None, None))

    def test_framtida_starter_raknas_inte(self):
        h = self._hast([self._post("2026-12-20"), self._post("2026-11-01")])
        _, dagar, _ = self.df.vila(h, "2026-12-12")
        self.assertEqual(dagar, 41)

    def test_formkurva(self):
        h = self._hast([self._post("2026-12-01", kmtid=71.0), self._post("2026-11-15", kmtid=71.4),
                        self._post("2026-11-01", kmtid=72.6), self._post("2026-10-15", kmtid=72.8)])
        self.assertAlmostEqual(self.df.formkurva(h), 1.5, places=2)
        self.assertIsNone(self.df.formkurva(self._hast([self._post("2026-12-01")])))

    def test_kuskbyte(self):
        andelar = {"goop": 0.20, "svensson": 0.05}.get
        h = self._hast([self._post("2026-12-01", kusk="K. Svensson")])
        v, forra = self.df.kuskbyte(h, andelar)
        self.assertGreater(v, 0.4)
        h = self._hast([self._post("2026-12-01", kusk="B. Goop")])
        self.assertEqual(self.df.kuskbyte(h, andelar)[0], 0.0)

    def test_bana_distans(self):
        poster = [self._post(f"2026-1{m}-01", plac=1) for m in (0, 1)] + [self._post("2026-09-01", plac=0, bana="Åby", distans=1640)]
        h = self._hast(poster)
        v, pa_bana, pa_dist, klass = self.df.bana_distans(h, {"bana": "Solvalla", "distans": 2140})
        self.assertEqual(len(pa_bana), 2)
        self.assertEqual(klass, "medel")
        plus, _ = self.df.bana_distans_text({"bana": "Solvalla"}, pa_bana, pa_dist, klass)
        self.assertTrue(any("Solvalla" in t for t in plus))

    def test_oddsrorelse(self):
        import math as m
        self.assertAlmostEqual(self.df.oddsrorelse(0.3, 0.2), m.log(1.5))
        plus, minus = self.df.oddsrorelse_text(m.log(1.5), 8.0, 5.2, "2026-12-12T07:30:00+00:00")
        self.assertIn("Spelas ner", plus)
        self.assertIsNone(self.df.oddsrorelse(None, 0.2))

    def test_person_form_och_snapshot(self):
        con = _hist_db(6)
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=401), "V75")
        form = historik.person_form(con, "tranare", "2026-12-12", 60)
        self.assertTrue(form)
        for st, se in form.values():
            self.assertLessEqual(se, st)
        historik.spara_snapshot(con, omg, "2026-12-12T07:30:00+00:00")
        snap = historik.tidigaste_snapshot(con, omg["id"], "2026-12-12T12:00:00+00:00")
        self.assertTrue(snap)
        self.assertEqual(historik.tidigaste_snapshot(con, omg["id"], "2026-12-12T07:00:00+00:00"), {})
        # spelas ner: dubbla oddsen bakåt för en häst -> positiv rörelse och text
        lopp = omg["lopp"][0]
        nr = next(h["nr"] for h in lopp["hastar"] if not h["struken"])
        nyckel = (lopp["id"], nr)
        snap[nyckel] = {**snap[nyckel], "p": snap[nyckel]["p"] / 2, "odds": (snap[nyckel]["odds"] or 5) * 2}
        kont = huvud.bygg_kontext(con, "2026-12-12")
        kont["snapshot"] = snap
        res = modell.analysera_lopp(lopp, None, None, kont, datum="2026-12-12")
        hast = next(h for h in res if h["nr"] == nr)
        self.assertGreater(hast["dagsform"]["oddsrorelse"], 0.5)
        self.assertTrue(any("Spelas ner" in t for t in hast["motivering"]["plus"]))

    def test_backtest_varianter(self):
        con = historik.db()
        for v in range(1, 8):
            d = (dt.date(2026, 12, 12) - dt.timedelta(days=7 * v)).isoformat()
            historik.spara_omgang(con, tolkning.tolka_omgang(testdata.skapa_omgang(d, seed=600 + v, avgjord=True), "V75"))
        with mock.patch.object(atg, "start_detaljer", lambda lid, n, **k: testdata.skapa_start_detalj(n)), \
                mock.patch("sys.stdout", new=io.StringIO()) as ut, mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(huvud.main(["backtest", "--med-hastdata", "--senaste", "3"]), 0)
        txt = ut.getvalue()
        for namn in ("marknad", "utan dagsform", "hela modellen", "folket", "log-loss"):
            self.assertIn(namn, txt)


class TestKalibrera(unittest.TestCase):
    def test_samma_sannolikhet_som_analysen(self):
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=701), "V75")
        for l in omg["lopp"]:
            res = modell.analysera_lopp(l)
            p, _ = modell.slutlig_sannolikhet([h["p_kalibrerad"] for h in res], [h["_z"] for h in res],
                                              config.VIKTER, config.MODELL_STYRKA, res[0]["_tung"])
            for h, pp in zip(res, p):
                self.assertAlmostEqual(h["p"], pp, places=12)

    def test_kalibrera_kommando(self):
        con = historik.db()
        for v in range(1, 15):
            d = (dt.date(2026, 12, 12) - dt.timedelta(days=7 * v)).isoformat()
            historik.spara_omgang(con, tolkning.tolka_omgang(testdata.skapa_omgang(d, seed=800 + v, avgjord=True), "V75"))
        with mock.patch.object(atg, "start_detaljer", lambda lid, n, **k: testdata.skapa_start_detalj(n)), \
                mock.patch("sys.stdout", new=io.StringIO()) as ut, mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(huvud.main(["kalibrera", "--med-hastdata", "--senaste", "10"]), 0)
        txt = ut.getvalue()
        for ord_ in ("Faktortest", "Testhalvan", "SLUTSATS", "Spår", "Oddsrörelser"):
            self.assertIn(ord_, txt)

    def test_anpassning_hittar_verklig_signal(self):
        """Syntetisk data där en faktor faktiskt avgör: anpassningen ska ge den vikt och slå marknaden på test."""
        import random
        from v75verktyg import kalibrera as kal
        rng = random.Random(5)
        omgangar = []
        for _ in range(60):
            omg = []
            for _ in range(7):
                n = 10
                zs = [rng.gauss(0, 1) for _ in range(n)]
                sann = [math.exp(0.6 * z) for z in zs]
                tot = sum(sann)
                sann = [s / tot for s in sann]
                vin = rng.choices(range(n), weights=sann)[0]
                omg.append({"qk": [1 / n] * n, "q": [1 / n] * n, "tung": False, "vinnare": vin,
                            "z": [{**{k: 0.0 for k in config.VIKTER}, "trend": z} for z in zs]})
            omgangar.append(omg)
        with mock.patch.object(config, "VIKTER", {k: 0.0 for k in config.VIKTER}):
            r = kal.kor(omgangar, logg=lambda *a: None)
        self.assertGreater(r["nya_vikter"]["trend"], 0.2)
        self.assertLess(r["test"]["ny"], r["test"]["marknad"])


class TestSchema(unittest.TestCase):
    from v75verktyg import schema as sc

    def t(self, s):
        return self.sc.tolka_tid(s)

    def test_tolka_tid(self):
        self.assertEqual(self.t("2026-12-23T20:10:00").utcoffset(), dt.timedelta(hours=1))
        self.assertEqual(self.t("2026-12-23T19:10:00Z").astimezone(self.sc.SVERIGE).hour, 20)
        self.assertIsNone(self.t("skräp"))

    def test_beslut(self):
        stopp = self.t("2026-12-23T20:10:00")
        b = self.sc.beslut
        self.assertFalse(b(self.t("2026-12-15T10:00:00"), stopp, None)[0])            # > 7 dygn
        self.assertTrue(b(self.t("2026-12-19T10:00:00"), stopp, None)[0])             # 4 dygn: förhand
        # spelet öppnar: kör direkt även om förra analysen var nyss
        self.assertTrue(b(self.t("2026-12-19T10:00:00"), stopp, self.t("2026-12-19T09:30:00"), True, False)[0])
        self.assertFalse(b(self.t("2026-12-19T10:00:00"), stopp, self.t("2026-12-19T09:30:00"), True, True)[0])
        self.assertTrue(b(self.t("2026-12-21T10:00:00"), stopp, None)[0])             # förhand, ingen tidigare
        self.assertFalse(b(self.t("2026-12-21T10:00:00"), stopp, self.t("2026-12-21T07:00:00"))[0])  # < 6 h sedan
        self.assertTrue(b(self.t("2026-12-23T13:00:00"), stopp, self.t("2026-12-23T12:00:00"))[0])   # speldag, 60 min
        self.assertFalse(b(self.t("2026-12-23T13:00:00"), stopp, self.t("2026-12-23T12:30:00"))[0])  # 30 min sedan
        self.assertFalse(b(self.t("2026-12-23T20:00:00"), stopp, None)[0])            # för nära
        self.assertFalse(b(self.t("2026-12-23T21:00:00"), stopp, None)[0])            # efter

    def test_spelstopp(self):
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=5), "V75")
        self.assertEqual(self.sc.spelstopp(omg), self.t(omg["lopp"][0]["starttid"]))

    def test_auto_hittar_vardagsomgang_och_ratta(self):
        """Onsdag 23/12 kväll (Bollnäs-liknande): auto ska analysera på speldagen och sedan rätta."""
        raw = testdata.skapa_omgang(datum="2026-12-23", bana="Bollnäs", bana_id=15, seed=55)
        for i, r in enumerate(raw["races"]):
            r["startTime"] = f"2026-12-23T{20 + i // 3:02d}:{10 + (i % 3) * 15:02d}:00"
        avgjord = testdata.skapa_omgang(datum="2026-12-23", bana="Bollnäs", bana_id=15, seed=55, avgjord=True)
        lage = {"avgjord": False}

        def kal(d):
            return {"games": {"V75": [{"id": raw["id"]}]}} if d == "2026-12-23" else {"games": {}}

        def spel(sid, max_alder_sek=None):
            return avgjord if lage["avgjord"] else raw

        class Klocka(dt.datetime):
            nu = None

            @classmethod
            def now(cls, tz=None):
                return cls.nu.astimezone(tz) if tz else cls.nu

        with mock.patch.object(atg, "kalender", kal), mock.patch.object(atg, "spelomgang", spel), \
                mock.patch.object(atg, "start_detaljer", lambda lid, n, **k: testdata.skapa_start_detalj(n)), \
                mock.patch("v75verktyg.vader.vader_for_lopp", lambda b, t: None), \
                mock.patch.object(huvud.dt, "datetime", Klocka), \
                mock.patch("sys.stdout", new=io.StringIO()) as ut, mock.patch("sys.stderr", new=io.StringIO()) as fel:
            Klocka.nu = self.t("2026-12-23T14:17:00")
            self.assertEqual(huvud.main(["auto"]), 0)
            self.assertIn("Analyserar", fel.getvalue())
            self.assertIn("System:", ut.getvalue())
            Klocka.nu = self.t("2026-12-23T14:47:00")
            huvud.main(["auto"])
            self.assertIn("Väntar", fel.getvalue())
            lage["avgjord"] = True
            Klocka.nu = self.t("2026-12-24T07:17:00")
            huvud.main(["auto"])
            self.assertIn("rätt", ut.getvalue())

    def test_sista_synk_regler(self):
        stopp, s = self.t("2026-12-23T20:10:00"), self.sc.sista_synk
        self.assertEqual(s(self.t("2026-12-23T17:00:00"), stopp), ("nej", 0))        # > 3 h kvar
        self.assertEqual(s(self.t("2026-12-23T19:00:00"), stopp), ("vänta", 55 * 60))
        self.assertEqual(s(self.t("2026-12-23T19:55:00"), stopp), ("kör", 0))        # exakt 15 min före
        self.assertEqual(s(self.t("2026-12-23T20:06:00"), stopp), ("nej", 0))        # hinner inte
        self.assertEqual(s(stopp, None), ("nej", 0))

    def _kor_sista(self, start, stopp, flytta=None, senast=None, annan=False):
        """Kör `sista` med låtsasklocka. flytta = (från klockslag, nytt spelstopp). Returnerar analystiderna."""
        klocka, analyser = {"nu": self.t(start)}, []

        class Klocka(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return klocka["nu"].astimezone(tz)

        def spel(sid, max_alder_sek=None):
            flyttad = flytta and klocka["nu"] >= self.t(flytta[0])
            return {"stopp": flytta[1] if flyttad else stopp}

        def sov(sek):
            klocka["nu"] += dt.timedelta(seconds=sek)

        def analys(a):
            analyser.append(klocka["nu"].strftime("%H:%M"))
            return 0

        with mock.patch.object(atg, "spel_id_for_dag", lambda d, f: [("V75", "V75_X")] if d == "2026-12-23" else []), \
                mock.patch.object(atg, "spelomgang", spel), \
                mock.patch.object(tolkning, "tolka_omgang",
                                  lambda r, f: {"bana": "Test", "lopp": [{"starttid": r["stopp"], "hastar": []}]}), \
                mock.patch.object(huvud.dt, "datetime", Klocka), mock.patch.object(huvud.time, "sleep", sov), \
                mock.patch.object(huvud, "cmd_analys", analys), \
                mock.patch.object(huvud, "_senaste_status", lambda sid: (self.t(senast), True)), \
                mock.patch.object(huvud, "_nagon_annan_vantar", lambda: annan), \
                mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(huvud.main(["sista"]), 0)
        return analyser

    def test_sista_synken_15_min_fore(self):
        kor, stopp = self._kor_sista, "2026-12-23T20:10:00"
        self.assertEqual(kor("2026-12-23T18:22:00", stopp), ["19:55"])
        self.assertEqual(kor("2026-12-23T16:00:00", stopp), [])                       # för tidigt att vänta
        self.assertEqual(kor("2026-12-23T18:22:00", stopp, annan=True), [])           # en annan väntar
        # spelstopp flyttas medan den väntar: senare respektive tidigare
        self.assertEqual(kor("2026-12-23T18:22:00", stopp, ("2026-12-23T19:30:00", "2026-12-23T20:30:00")), ["20:15"])
        self.assertEqual(kor("2026-12-23T18:22:00", stopp, ("2026-12-23T19:00:00", "2026-12-23T20:00:00")), ["19:45"])
        # sen körning: tar synken om den saknas, annars inte
        self.assertEqual(kor("2026-12-23T19:58:00", stopp, senast="2026-12-23T19:20:00"), ["19:58"])
        self.assertEqual(kor("2026-12-23T19:59:00", stopp, senast="2026-12-23T19:57:00"), [])

    def test_bara_en_korning_vantar(self):
        def svar(req, timeout=None):
            d = ({"jobs": [{"steps": [{"name": huvud.STEG_SISTA, "status": "in_progress"}]}]}
                 if req.full_url.endswith("/jobs") else {"workflow_runs": [{"id": 5}]})
            return io.BytesIO(json.dumps(d).encode())

        miljo = {"GITHUB_REPOSITORY": "a/b", "GITHUB_TOKEN": "x", "GITHUB_RUN_ID": "7"}
        with mock.patch.object(huvud.urllib.request, "urlopen", svar):
            with mock.patch.dict("os.environ", miljo):
                self.assertTrue(huvud._nagon_annan_vantar())
            with mock.patch.dict("os.environ", {**miljo, "GITHUB_RUN_ID": "4"}):   # bara äldre körningar räknas
                self.assertFalse(huvud._nagon_annan_vantar())
        with open(".github/workflows/v75.yml", encoding="utf-8") as f:
            self.assertIn(f"- name: {huvud.STEG_SISTA}\n", f.read())


class TestResultat(unittest.TestCase):
    from v75verktyg import resultat as res

    def test_utdelning_fran_atg(self):
        """Riktig struktur från ATG (V75 12 dec 2026): utdelning i öre per rad."""
        spel = {"pools": {"V75": {"result": {"payouts": {
            "5": {"systems": 970373, "payout": 2200}, "6": {"systems": 69858, "payout": 15400},
            "7": {"systems": 2145, "payout": 1076400}}}}}}
        self.assertEqual(tolkning.tolka_utdelning(spel, "V75"), {"5": 22.0, "6": 154.0, "7": 10764.0})
        self.assertIsNone(tolkning.tolka_utdelning({"pools": {}}, "V75"))

    def test_rader_och_vinst(self):
        valda, rad = [[1], [2, 3], [4, 5, 6]], [1, 9, 4]
        self.assertEqual(self.res.rader_per_antal_ratt(valda, rad), {1: 4, 2: 2})
        self.assertEqual(self.res.vinst([[1], [2, 3], [4, 5, 6]], [1, 2, 4], {"3": 100, "2": 10}), 130.0)
        self.assertIsNone(self.res.vinst(valda, rad, None))
        # summan av rader = systemets storlek
        self.assertEqual(sum(self.res.rader_per_antal_ratt(valda, rad).values()), 6)

    def test_forslag_resultat(self):
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=31, avgjord=True), "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        forslag = {"analys": [[{k: h.get(k) for k in ("nr", "namn", "p", "v_andel")} for h in a] for a in analys],
                   "forutsattningar": [{"signal": system.lopp_signal(a)} for a in analys]}
        rad = [tolkning.vinnare(l) for l in omg["lopp"]]
        r = self.res.forslag_resultat(forslag, {"ratt_rad": rad, "utdelning": {"7": 5000, "6": 100, "5": 10}})
        for niva in ("saker", "standard", "hog"):
            for ins, c in r["grid"][niva].items():
                self.assertLessEqual(c["kostnad"], float(ins) + 1e-9)
                self.assertTrue(0 <= c["ratt"] <= 7)
                self.assertGreaterEqual(c["vinst"], 0)
                if c["ratt"] < 5:
                    self.assertEqual(c["vinst"], 0)
        self.assertIsNone(self.res.forslag_resultat(forslag, {}))
        self.assertIsNone(self.res.forslag_resultat({"analys": []}, {"ratt_rad": rad}))

    def test_rapport_har_historik(self):
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=32), "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        s = system.bygg_system(analys)
        hist = [{"spel_id": "X", "datum": "2026-12-05", "bana": "Åby", "ratt_rad": [1] * 7,
                 "utdelning": None, "grid": {"saker": {"100": {"ratt": 3, "vinst": None, "kostnad": 99.6, "rader": 166}}}}]
        sida = rapport.html_rapport(omg, s, analys, [[] for _ in analys], {"historik": hist, "spelstopp": "15.00"})
        data = json.loads(sida.split('<script type="application/json" id="data">')[1].split("</script>")[0])
        self.assertEqual(data["omgangar"][0]["bana"], "Åby")
        self.assertEqual(data["spelstopp"], "15.00")
        for id_ in ('id="flik-forslag"', 'id="flik-hastar"', 'id="flik-historik"', 'id="kupong"'):
            self.assertIn(id_, sida)


class TestEjOppnat(unittest.TestCase):
    def test_rapport_utan_odds(self):
        raw = testdata.skapa_omgang(seed=41)
        for r in raw["races"]:
            for s in r["starts"]:
                s.pop("pools", None)
        omg = tolkning.tolka_omgang(raw, "V75")
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        s = system.bygg_system(analys)
        sida = rapport.html_rapport(omg, s, analys, [[] for _ in analys], {})
        data = json.loads(sida.split('<script type="application/json" id="data">')[1].split("</script>")[0])
        self.assertTrue(data["marknadSaknas"])
        self.assertIn("inte öppnat", rapport.text_rapport(omg, s, analys, [[] for _ in analys], {}))
        omg2 = tolkning.tolka_omgang(testdata.skapa_omgang(seed=41), "V75")
        a2 = [modell.analysera_lopp(l) for l in omg2["lopp"]]
        d2 = json.loads(rapport.html_rapport(omg2, system.bygg_system(a2), a2, [[] for _ in a2], {})
                        .split('<script type="application/json" id="data">')[1].split("</script>")[0])
        self.assertFalse(d2["marknadSaknas"])


class TestSistaAnalys(unittest.TestCase):
    def test_sista_fonstret_kor_aven_inom_intervallet(self):
        from v75verktyg import schema
        stopp = dt.datetime(2026, 12, 19, 15, 0, tzinfo=schema.SVERIGE)
        nu = stopp - dt.timedelta(minutes=43)
        kor, txt = schema.beslut(nu, stopp, stopp - dt.timedelta(minutes=64))
        self.assertTrue(kor)
        self.assertIn("sista", txt)
        kor2, _ = schema.beslut(nu, stopp, stopp - dt.timedelta(minutes=45))
        self.assertFalse(kor2)


class TestNyheter(unittest.TestCase):
    NU = dt.datetime(2026, 12, 28, 18, 0, tzinfo=dt.timezone.utc)

    def _rss(self, *poster):
        return ("<rss><channel>" + "".join(
            f"<item><title>{t}</title><link>{l}</link><pubDate>{d}</pubDate><description>{b}</description></item>"
            for t, b, d, l in poster) + "</channel></rss>").encode()

    def _koppla(self, namn, *poster, **person):
        from v75verktyg import nyheter
        h = {"nr": 12, "namn": namn, **person}
        nyheter.koppla({"spelform": "V75", "lopp": [{"bana": "Aalborg", "hastar": [h]}]}, nyheter.tolka_flode(self._rss(*poster), "TGN", "NO"), self.NU)
        return h["nyheter"]

    def test_hittar_hast_i_rubrik_och_ingress(self):
        d = "Mon, 28 Dec 2026 14:00:00 +0100"
        n = self._koppla("Schufaks", ("Kan overraske", "&lt;p&gt;Treneren tror på Schufaks i kveld&lt;/p&gt;", d, "https://tgn.no/1"))
        self.assertEqual([x["rubrik"] for x in n], ["Kan overraske"])
        self.assertEqual(n[0]["om"], "häst")
        self.assertEqual(len(self._koppla("Sölv Borken", ("SØLV BORKENS revansj", "", d, "https://tgn.no/2"))), 1)

    def test_inga_falska_traffar(self):
        d = "Mon, 28 Dec 2026 14:00:00 +0100"
        self.assertEqual(self._koppla("Favorit", ("En favorit faller", "", d, "https://tgn.no/1")), [])
        self.assertEqual(self._koppla("Quick Bet", ("Quick Better vinner", "", d, "https://tgn.no/1")), [])
        self.assertEqual(self._koppla("X", ("Ole Hansen vant", "", d, "https://tgn.no/1"), tranare="Hansen"), [])
        self.assertEqual(self._koppla("X", ("Seier", "Ole Hansen vant", d, "https://tgn.no/1"), tranare="Ole Hansen"), [])
        self.assertEqual(len(self._koppla("X", ("Ole Hansen i form", "", d, "https://tgn.no/1"), tranare="Ole Hansen")), 1)

    def test_bara_farska_och_aldrig_framtida(self):
        n = self._koppla("Schufaks",
                         ("Schufaks vant", "", "Mon, 28 Dec 2026 19:46:00 +0100", "https://tgn.no/facit"),
                         ("Schufaks gammal", "", "Tue, 01 Dec 2026 10:00:00 +0100", "https://tgn.no/gammal"),
                         ("Schufaks farlig lank", "", "Mon, 28 Dec 2026 10:00:00 +0100", "javascript:alert(1)"))
        self.assertEqual(n, [])

    def test_artiklar_om_omgangen(self):
        from v75verktyg import nyheter
        omg = {"spelform": "V75", "lopp": [{"bana": "Ålborg", "hastar": []}]}
        d = "Mon, 28 Dec 2026 10:00:00 +0100"
        nyheter.koppla(omg, nyheter.tolka_flode(self._rss(
            ("V75-Winterburst: Startlister til Aalborg", "", d, "https://travservice.dk/1"),
            ("V75: Romme inleder 2027", "", d, "https://travservice.dk/2"),
            ("Aalborg bygger om", "", d, "https://travservice.dk/3")), "Travservice", "DK"), self.NU)
        self.assertEqual([n["lank"][-1] for n in omg["nyheter"]], ["1"])

    def test_trasig_kalla_stoppar_inte(self):
        from v75verktyg import nyheter

        def hamtare(url):
            if "tgn.no" in url:
                raise OSError("nere")
            return b"inte xml" if "sulkysport" in url else self._rss(
                ("Nyt", "", "Mon, 28 Dec 2026 10:00:00 +0100", "https://travservice.dk/1"))
        self.assertEqual(len(nyheter.hamta_nyheter(hamtare=hamtare)), 1)

    def test_visas_i_rapporten_utan_att_andra_chansen(self):
        from v75verktyg import nyheter
        omg = tolkning.tolka_omgang(testdata.skapa_omgang(seed=41), "V75")
        fore = [[h["p"] for h in modell.analysera_lopp(l)] for l in omg["lopp"]]
        namn = omg["lopp"][0]["hastar"][0]["namn"]
        poster = nyheter.tolka_flode(self._rss((f"{namn} i form", "", "Mon, 28 Dec 2026 10:00:00 +0100", "https://tgn.no/1")), "TGN", "NO")
        nyheter.koppla(omg, poster, self.NU)
        analys = [modell.analysera_lopp(l) for l in omg["lopp"]]
        self.assertEqual(fore, [[h["p"] for h in a] for a in analys])
        sida = rapport.html_rapport(omg, system.bygg_system(analys), analys, [[] for _ in analys], {})
        data = json.loads(sida.split('<script type="application/json" id="data">')[1].split("</script>")[0])
        hast = next(h for h in data["avd"][0]["hastar"] if h["namn"] == namn)
        self.assertEqual(hast["nyheter"][0]["nar"], "28/12 10.00")
