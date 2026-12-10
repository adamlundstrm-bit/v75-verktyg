"""Väder för banan via Open-Meteo (gratis, ingen nyckel). Prognos för kommande lopp,
arkivdata för historiska lopp. Misslyckas hämtningen returneras None och analysen
körs vidare utan väder."""
import datetime as dt
import urllib.parse

from . import atg

# Ungefärliga koordinater för svenska travbanor (väder behöver bara ortsnivå)
BANOR = {
    "solvalla": (59.360, 17.940), "åby": (57.630, 12.020), "jägersro": (55.580, 13.070),
    "bergsåker": (62.430, 17.300), "romme": (60.480, 15.500), "färjestad": (59.390, 13.440),
    "halmstad": (56.670, 12.860), "eskilstuna": (59.430, 16.620), "mantorp": (58.350, 15.290),
    "örebro": (59.270, 15.200), "axevalla": (58.390, 13.620), "kalmar": (56.680, 16.330),
    "gävle": (60.670, 17.090), "umåker": (63.820, 20.260), "bollnäs": (61.350, 16.400),
    "rättvik": (60.890, 15.120), "östersund": (63.180, 14.650), "boden": (65.820, 21.690),
    "solänget": (63.290, 18.700), "dannero": (62.930, 17.850), "visby": (57.620, 18.300),
    "skellefteå": (64.750, 20.950), "hagmyren": (61.740, 17.070), "lindesberg": (59.590, 15.230),
    "årjäng": (59.390, 12.130), "tingsryd": (56.520, 14.980), "vaggeryd": (57.500, 14.120),
    "åmål": (59.050, 12.700), "lycksele": (64.600, 18.670), "oviken": (63.000, 14.400),
    "hoting": (64.110, 16.200), "arvika": (59.650, 12.590), "karlshamn": (56.170, 14.860),
    "bjerke": (59.950, 10.810), "vincennes": (48.830, 2.450), "klosterskogen": (59.200, 9.600),
}


def _koordinat(bana):
    nyckel = (bana or "").strip().lower()
    for k, v in BANOR.items():
        if k in nyckel:
            return v
    if not nyckel:
        return None
    try:
        q = urllib.parse.urlencode({"name": bana, "count": 1, "language": "sv"})
        data = atg.hamta_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}", max_alder_sek=None)
        r = (data.get("results") or [None])[0]
        if r:
            return (r["latitude"], r["longitude"])
    except Exception:
        pass
    return None


def _sammanfatta(data, starttid):
    tider = atg.g(data, "hourly", "time", standard=[]) or []
    temp = atg.g(data, "hourly", "temperature_2m", standard=[]) or []
    nedb = atg.g(data, "hourly", "precipitation", standard=[]) or []
    snoo = atg.g(data, "hourly", "snowfall", standard=[]) or []
    vind = atg.g(data, "hourly", "wind_speed_10m", standard=[]) or []
    if not tider:
        return None
    mal = starttid[:13] if starttid else tider[len(tider) // 2][:13]
    idx = next((i for i, t in enumerate(tider) if t[:13] >= mal), len(tider) - 1)

    def v(lst, i):
        return atg.tal(lst[i]) if i < len(lst) else None

    nedb_24 = sum(atg.tal(x, 0) or 0 for x in nedb[max(0, idx - 24):idx + 1])
    snoo_24 = sum(atg.tal(x, 0) or 0 for x in snoo[max(0, idx - 24):idx + 1])
    temp_nu = v(temp, idx)
    vind_nu = v(vind, idx)
    return {
        "temp": round(temp_nu, 1) if temp_nu is not None else None,
        "nederbord_24h": round(nedb_24, 1),
        "sno_24h": round(snoo_24, 1),
        "vind_ms": round(vind_nu / 3.6, 1) if vind_nu is not None else None,
        "tung_bana_risk": bool(nedb_24 >= 8 or snoo_24 >= 3 or (temp_nu is not None and temp_nu <= -8)),
    }


def vader_for_lopp(bana, starttid):
    """starttid: ISO-sträng, t.ex. '2026-12-12T15:00:00'."""
    koord = _koordinat(bana)
    if not koord:
        return None
    datum = (starttid or dt.date.today().isoformat())[:10]
    try:
        dag = dt.date.fromisoformat(datum)
    except ValueError:
        dag = dt.date.today()
    fran, till = (dag - dt.timedelta(days=2)).isoformat(), dag.isoformat()
    params = {
        "latitude": koord[0], "longitude": koord[1],
        "hourly": "temperature_2m,precipitation,snowfall,wind_speed_10m",
        "timezone": "Europe/Stockholm", "start_date": fran, "end_date": till,
    }
    if dag < dt.date.today() - dt.timedelta(days=5):
        bas = "https://archive-api.open-meteo.com/v1/archive"
        alder = None
    else:
        bas = "https://api.open-meteo.com/v1/forecast"
        alder = 3600
    try:
        data = atg.hamta_json(f"{bas}?{urllib.parse.urlencode(params)}", max_alder_sek=alder)
        return _sammanfatta(data, (starttid or "")[:13].replace(" ", "T"))
    except Exception:
        return None


def temp_klass(temp):
    if temp is None:
        return "okänd"
    if temp <= -5:
        return "kallt"
    if temp <= 5:
        return "svalt"
    if temp <= 18:
        return "milt"
    return "varmt"
