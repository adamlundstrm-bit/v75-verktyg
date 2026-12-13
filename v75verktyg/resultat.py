"""Hur hade förslaget gått? Räknar antal rätt och vinst för valfri nivå och insats,
utifrån den sparade analysen, rätt rad och ATG:s utdelning."""
import math

from . import config, system as sysmod

HISTORIK_INSATSER = [50, 100, 200, 300, 500, 1000, 1500, 2000, 3000, 5000]
NIVAER = ["saker", "standard", "hog"]


def rader_per_antal_ratt(valda, vinnare):
    """Antal rader i ett fullständigt system med exakt r rätt, för r = 0..antal avdelningar."""
    ford = [1]
    for avd, v in zip(valda, vinnare):
        traff = 1 if v in avd else 0
        miss = len(avd) - traff
        ny = [0] * (len(ford) + 1)
        for r, antal in enumerate(ford):
            ny[r] += antal * miss
            ny[r + 1] += antal * traff
        ford = ny
    return {r: n for r, n in enumerate(ford) if n}


def vinst(valda, vinnare, utdelning):
    if not utdelning:
        return None
    per = rader_per_antal_ratt(valda, vinnare)
    return round(sum(n * float(utdelning.get(str(r), 0) or 0) for r, n in per.items()), 2)


def _analys_fran_forslag(forslag):
    analys = []
    for avd in forslag.get("analys") or []:
        hastar = [{"nr": h["nr"], "namn": h.get("namn") or "", "p": float(h.get("p") or 0.0),
                   "v_andel": h.get("v_andel"), "p_marknad": h.get("p_marknad")} for h in avd if h.get("nr")]
        tot = sum(h["p"] for h in hastar)
        if tot > 0:
            for h in hastar:
                h["p"] /= tot
        analys.append(hastar)
    return analys


def forslag_resultat(forslag, utfall, insatser=None):
    """{'ratt_rad','utdelning','grid': {niva: {insats: {'ratt','vinst','kostnad','rader'}}}} eller None."""
    rad = (utfall or {}).get("ratt_rad")
    analys = _analys_fran_forslag(forslag)
    if not rad or not analys or len(rad) != len(analys) or any(not a for a in analys):
        return None
    signaler = [(f or {}).get("signal") for f in (forslag.get("forutsattningar") or [None] * len(analys))]
    if len(signaler) != len(analys):
        signaler = [None] * len(analys)
    utd = (utfall or {}).get("utdelning")
    grid = {}
    for niva in NIVAER:
        grid[niva] = {}
        for insats in (insatser or HISTORIK_INSATSER):
            s = sysmod.bygg_system(analys, niva, budget=insats, signaler=signaler)
            ratt = sum(1 for v, valda in zip(rad, s["valda"]) if v in valda)
            grid[niva][str(insats)] = {"ratt": ratt, "vinst": vinst(s["valda"], rad, utd),
                                       "kostnad": s["kostnad"], "rader": s["rader"]}
    return {"ratt_rad": rad, "utdelning": utd, "grid": grid}
