"""Smart schema: bestämmer när en analys ska köras utifrån omgångens spelstopp.

GitHub kör `python v75.py auto --supabase` två gånger i timmen. Varje körning:
1. rättar alla förslag vars omgång är avgjord men inte rättad än
2. letar upp nästa V75 (vilken veckodag som helst, även jul- och extraomgångar)
3. kör en analys om det är dags enligt reglerna nedan, annars avslutas den direkt

Regler (tid kvar till spelstopp):
- mer än 7 dygn          ingenting
- 8 h–7 dygn             förhandsanalys, högst var 6:e timme – men DIREKT när spelet
                         öppnar (förra analysen saknade odds/spelprocent, nu finns de)
- 15 min–8 h             analys ungefär varje timme (ger färska odds och oddsbilder)
- 15–50 min              alltid en sista analys med så färska odds som möjligt
- mindre än 15 min       ingenting (för sent att hinna lämna in)

Efter `auto` körs `python v75.py sista --supabase`. Är det högst 3 h kvar väntar den tills
exakt 15 min före spelstopp och gör då sista synken. GitHubs schema är för oregelbundet för
att träffa en exakt tid, därför väntar en redan startad körning in klockslaget.
"""
import datetime as dt
from zoneinfo import ZoneInfo

SVERIGE = ZoneInfo("Europe/Stockholm")
FOR_SENT = dt.timedelta(minutes=15)
SPELDAG = dt.timedelta(hours=8)
FORHAND = dt.timedelta(days=7)
INTERVALL_SPELDAG = dt.timedelta(minutes=50)
INTERVALL_FORHAND = dt.timedelta(hours=6)
SISTA_FONSTER = dt.timedelta(minutes=50)   # sista chansen: analysera alltid en gång här
SISTA_SYNK = dt.timedelta(minutes=15)      # sista synken startar så här långt före spelstopp
VANTA_FONSTER = dt.timedelta(hours=3)      # så tidigt får en körning börja vänta in sista synken
SENASTE_START = dt.timedelta(minutes=6)    # en analys tar ca 3 min; senare än så hjälper den inte


def tolka_tid(txt):
    """ATG:s starttid -> datetime med tidszon. Saknas zon antas svensk tid."""
    if not txt:
        return None
    try:
        t = dt.datetime.fromisoformat(str(txt).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=SVERIGE)


def spelstopp(omg):
    """Spelstopp = start för omgångens första lopp."""
    tider = [t for t in (tolka_tid(l.get("starttid")) for l in omg["lopp"]) if t]
    return min(tider) if tider else None


def beslut(nu, stopp, senast_analys, oppet_nu=None, var_oppet=None):
    """Returnerar (kör: bool, förklaring: str).
    oppet_nu: finns odds/spelprocent nu. var_oppet: fanns det vid förra analysen (None = okänt)."""
    if stopp is None:
        return False, "okänt spelstopp"
    kvar = stopp - nu
    if kvar <= FOR_SENT:
        return False, "för nära spelstopp"
    if kvar > FORHAND:
        return False, f"mer än {FORHAND.days} dygn kvar"
    if oppet_nu and var_oppet is False:
        return True, "spelet har öppnat sedan förra analysen"
    if kvar <= SISTA_FONSTER and (senast_analys is None or stopp - senast_analys > SISTA_FONSTER):
        return True, f"sista analysen, {int(kvar.total_seconds() // 60)} min kvar till spelstopp"
    intervall = INTERVALL_SPELDAG if kvar <= SPELDAG else INTERVALL_FORHAND
    if senast_analys is not None and nu - senast_analys < intervall:
        return False, f"analyserad för {int((nu - senast_analys).total_seconds() // 60)} min sedan"
    typ = "speldag" if kvar <= SPELDAG else "förhandsanalys"
    timmar = kvar.total_seconds() / 3600
    return True, f"{typ}, {timmar:.1f} h kvar till spelstopp"


def sista_synk(nu, stopp):
    """Returnerar ("vänta", sekunder kvar), ("kör", 0) eller ("nej", 0) för sista synken."""
    if stopp is None:
        return "nej", 0
    kvar = stopp - nu
    if kvar > VANTA_FONSTER or kvar < SENASTE_START:
        return "nej", 0
    if kvar > SISTA_SYNK:
        return "vänta", (kvar - SISTA_SYNK).total_seconds()
    return "kör", 0
