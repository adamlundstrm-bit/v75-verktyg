"""Grundinställningar. Ändra här om ATG ändrar radpris eller du vill ha annan budget."""
import math
import os

RADPRIS = 0.60          # kr per rad (V75 sedan 28 nov 2026)
BUDGET = 100.0          # kr, får aldrig överskridas
MAX_RADER = int(math.floor(BUDGET / RADPRIS + 1e-9))   # 166 rader = 99,60 kr

SPELFORM = "V75"
ANTAL_LOPP = 7

ATG_BAS = "https://www.atg.se/services/racinginfo/v1/api"
ANROP_PAUS_SEK = 1.0    # ATG:s data är öppen men ska inte hamras: max ~1 anrop/s
TIMEOUT_SEK = 20
CACHE_MAPP = os.environ.get("V75_CACHE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache"))
DATA_MAPP = os.environ.get("V75_DATA", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
UT_MAPP = os.environ.get("V75_UT", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ut"))

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_NYCKEL = os.environ.get("SUPABASE_SERVICE_KEY", "")

# Spelformer vars historik är jämförbar (samma typ av lopp, olika antal avdelningar)
HISTORIK_SPELFORMER = ["V75", "V85", "V86", "V64", "V65", "GS75"]

# Modellvikter (z-poäng inom loppet). Justeras automatiskt av underlaget (se modell.py).
VIKTER = {
    "form": 0.55,
    "tid": 0.45,
    "vinstandel": 0.35,
    "kusk": 0.30,
    "tranare": 0.15,
    "spar": 0.35,
    "tillagg": 0.30,
    "skor": 0.20,
    "klass": 0.25,
    # dagsform (dagsform.py)
    "vila": 0.20,
    "trend": 0.25,
    "tranarform": 0.20,
    "kuskform": 0.10,
    "kuskbyte": 0.15,
    "bana_distans": 0.20,
    "oddsrorelse": 0.30,
}
NYA_FAKTORER = ["vila", "trend", "tranarform", "kuskform", "kuskbyte", "bana_distans", "oddsrorelse"]
# Hur mycket egen analys får flytta marknadens sannolikhet.
# 0.0 = följ marknaden. Kalibrering på 40 omgångar (315 lopp, dec 2026) visade att ingen faktor
# slog slutoddsen; formfaktorerna visas därför bara som motivering. Kör `kalibrera` igen med mer data.
MODELL_STYRKA = 0.0
# Hur mycket en positiv/negativ nyhet flyttar chansen (nyheter.py): 0.20 = ca 20 % upp eller ner,
# t.ex. 10 % -> ca 12 %. Försiktig gissning tills effekten kan mätas. 0.0 = av.
NYHET_STYRKA = 0.20
HISTORIK_STYRKA = 0.60  # hur mycket liknande historiska lopp får kalibrera marknaden


# Vikter framtagna med "python v75.py kalibrera --spara" ersätter standardvikterna ovan
VIKTER_FIL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vikter.json")
if os.path.exists(VIKTER_FIL):
    try:
        import json as _json
        with open(VIKTER_FIL, encoding="utf-8") as _f:
            _sparat = _json.load(_f)
        VIKTER.update({k: float(v) for k, v in _sparat.get("vikter", {}).items() if k in VIKTER})
        MODELL_STYRKA = float(_sparat.get("styrka", MODELL_STYRKA))
    except (OSError, ValueError, TypeError):
        pass
