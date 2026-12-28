"""Bygger det bästa systemet inom vald insats. Tre nivåer: säker, standard, hög risk.

Målfunktion per avdelning:  log(täckning) + beta * log(täckning / folkets täckning)
- täckning = modellens chans att vinnaren finns bland valda hästar
- andra termen belönar hästar som folket underspelar (= högre utdelning när det sitter)
Spikarna skiljer nivåerna åt, se spikkrav().
Lopp märkta SKRÄLLCHANS drar extra mot underspelade hästar; SPELA SÄKERT följer favoriterna.
Samma algoritm finns i JavaScript i rapporten (rapport.py) så att mobilsidan kan räkna om.
"""
import math

from . import config

NIVAER = {
    #           lutning  beta   namn
    "saker":    (0.00,   0.00, "Säker"),
    "standard": (0.10,   0.10, "Standard"),
    "hog":      (0.30,   0.35, "Hög risk"),
}
ALIAS = {"balans": "standard", "varde": "hog", "säker": "saker", "hög": "hog"}
STRATEGIER = list(NIVAER) + list(ALIAS)

SKRALL_GRANS = 0.35      # modellens chans att en häst med <10 % av spelet vinner
SAKERT_GRANS = 0.18
SAKERT_FAVORIT = 0.40
STORFAVORIT = 0.45       # folkets andel som gör en häst till storfavorit


def max_rader(budget=None):
    budget = config.BUDGET if budget is None else float(budget)
    return max(1, int(math.floor(budget / config.RADPRIS + 1e-9)))


def lopp_signal(hastar, hist=None):
    """Bedömer om loppet är skrällvänligt eller bör spelas säkert."""
    if not hastar:
        return {"typ": "", "skrall_chans": None, "text": ""}
    har_andel = any(h.get("v_andel") for h in hastar)

    def folkets(h):
        return (h.get("v_andel") or 0.0) if har_andel else (h.get("p_marknad") or 0.0)

    smal = [h for h in hastar if folkets(h) < 0.10]
    chans = sum(h["p"] for h in smal)
    hist_chans = (hist or {}).get("skrall_vinst")
    if hist_chans is not None and (hist or {}).get("antal_lopp", 0) >= 20:
        chans = 0.6 * chans + 0.4 * hist_chans
    fav = max(h["p"] for h in hastar)
    basta = max(smal, key=lambda h: h["p"] / max(folkets(h), 0.005), default=None)
    if basta and basta["p"] < 0.04:
        basta = None    # för liten chans för att lyftas fram
    if chans >= SKRALL_GRANS:
        typ = "SKRÄLLCHANS"
        text = f"{chans * 100:.0f} % chans att en lågt spelad häst vinner"
        if basta:
            text += f" – bäst värde: nr {basta['nr']} {basta['namn']}"
    elif (chans <= SAKERT_GRANS and fav >= SAKERT_FAVORIT) or (fav >= 0.50 and chans <= 0.32):
        typ = "SPELA SÄKERT"
        text = f"Låg skrällchans ({chans * 100:.0f} %), favoriten bär"
    else:
        typ = ""
        text = f"Skrällchans {chans * 100:.0f} %"
    return {"typ": typ, "skrall_chans": chans, "text": text, "skrall_nr": basta["nr"] if basta else None}


def _niva(strategi):
    s = ALIAS.get(strategi, strategi)
    if s not in NIVAER:
        raise ValueError(f"Okänd nivå '{strategi}'. Välj: saker, standard, hog")
    return s


def _rangordna(hastar, lutning):
    def nyckel(h):
        a = h.get("v_andel")
        if lutning and a and a > 0.005:
            return h["p"] * (h["p"] / a) ** lutning
        return h["p"]
    return sorted(hastar, key=nyckel, reverse=True)


def spikkrav(analys, niva):
    """Lägsta antal hästar per avdelning, så att nivåerna spikar olika lopp:
    säker = fritt (spikar favoriterna), standard = högst en storfavorit som spik,
    hög risk = minst två hästar i alla storfavoriters lopp."""
    krav = [1] * len(analys)
    if niva == "saker":
        return krav
    stora = {}
    for i, hastar in enumerate(analys):
        fav = max(hastar, key=lambda h: h.get("v_andel") or 0.0, default=None)
        if fav and (fav.get("v_andel") or 0.0) >= STORFAVORIT:
            stora[i] = fav["p"]
    behall = max(stora, key=stora.get, default=None) if niva == "standard" else None
    for i in stora:
        if i != behall:
            krav[i] = 2
    return krav


def bygg_system(analys, strategi="standard", max_rader_=None, budget=None, signaler=None, krav=None):
    """analys: lista (per avdelning) av hästlistor från modell.analysera_lopp.
    krav: lägsta antal hästar per avdelning. None = nivåns egen spikregel (spikkrav)."""
    niva = _niva(strategi)
    lut0, beta0, namn = NIVAER[niva]
    tak = max_rader_ or max_rader(budget)
    signaler = signaler or [None] * len(analys)

    listor, mal, minsta = [], [], []
    for hastar, sig in zip(analys, signaler):
        if not hastar:
            raise ValueError("En avdelning saknar startande hästar – kan inte bygga system.")
        typ = (sig or {}).get("typ", "")
        lut, beta = lut0, beta0
        if niva != "saker" and typ == "SKRÄLLCHANS":
            lut, beta = lut0 + 0.25, beta0 + 0.15
        elif typ == "SPELA SÄKERT":
            lut, beta = 0.0, beta0 * 0.5
        lst = _rangordna(hastar, lut)
        har_andel = all(h.get("v_andel") is not None for h in lst) and sum(h["v_andel"] for h in lst) > 0
        varden, tack, folk = [], 0.0, 0.0
        for h in lst:
            tack += h["p"]
            folk += (h.get("v_andel") or 0)
            t = min(tack, 0.999999)
            v = math.log(t)
            if beta and har_andel and folk > 0:
                v += beta * math.log(min(t / min(folk, 1.0), 50))
            varden.append(v)
        listor.append(lst)
        mal.append(varden)
        # SKRÄLLCHANS: skrällhästen ska alltid med (ej på säker nivå)
        mn = 1
        snr = (sig or {}).get("skrall_nr")
        if niva != "saker" and typ == "SKRÄLLCHANS" and snr is not None:
            pos = next((j for j, h in enumerate(lst) if h["nr"] == snr), None)
            if pos is not None:
                mn = max(2, pos + 1)
        minsta.append(min(mn, len(lst)))
    krav = [min(m, len(lst)) for m, lst in zip(krav or spikkrav(analys, niva), listor)]
    while math.prod(krav) > tak:    # ryms inte kraven: släpp där favoriten är starkast
        i = max((i for i, m in enumerate(krav) if m > 1), key=lambda i: max(h["p"] for h in listor[i]))
        krav[i] -= 1
    skrall_krav = minsta
    minsta = [max(m, r) for m, r in zip(minsta, krav)]
    # Ryms inte alla skrällar: släpp kravet för loppet med lägst skrällchans, ett i taget
    while math.prod(minsta) > tak:
        kandidater = [i for i, m in enumerate(minsta) if m > krav[i]]
        svagast = min(kandidater, key=lambda i: ((signaler[i] or {}).get("skrall_chans") or 0, -minsta[i]))
        minsta[svagast] = krav[svagast]

    k = len(listor)
    basta = {"v": -1e18, "antal": None}
    max_rest = [0.0] * (k + 1)
    for i in range(k - 1, -1, -1):
        max_rest[i] = max_rest[i + 1] + max(mal[i][minsta[i] - 1:])

    def dfs(i, produkt, summa, val):
        if summa + max_rest[i] <= basta["v"]:
            return
        if i == k:
            basta["v"], basta["antal"] = summa, list(val)
            return
        for n in range(min(len(mal[i]), tak // produkt), minsta[i] - 1, -1):
            val.append(n)
            dfs(i + 1, produkt * n, summa + mal[i][n - 1], val)
            val.pop()

    dfs(0, 1, 0.0, [])
    antal = basta["antal"]
    rader = math.prod(antal)
    kostnad = round(rader * config.RADPRIS, 2)
    assert rader <= tak, "Budgetfel – ska aldrig hända"

    valda = [lst[:n] for lst, n in zip(listor, antal)]
    reserver = [[h["nr"] for h in lst[n:n + 2]] for lst, n in zip(listor, antal)]
    tackning = [sum(h["p"] for h in v) for v in valda]
    har_folk = all(any(h.get("v_andel") for h in lst) for lst in listor)
    folk = [sum(h.get("v_andel") or 0 for h in v) for v in valda]

    fordelning = [1.0]
    for p in tackning:
        ny = [0.0] * (len(fordelning) + 1)
        for j, v in enumerate(fordelning):
            ny[j] += v * (1 - p)
            ny[j + 1] += v * p
        fordelning = ny
    p_alla = math.prod(tackning)
    p_folk = math.prod(folk) if har_folk else None
    return {
        "strategi": niva,
        "niva_namn": namn,
        "budget": round(tak * config.RADPRIS, 2) if budget is None else float(budget),
        "antal_per_avd": antal,
        "valda": [[h["nr"] for h in v] for v in valda],
        "valda_hastar": valda,
        "reserver": reserver,
        "rader": rader,
        "kostnad": kostnad,
        "tackning": tackning,
        "folkets_tackning": folk if har_folk else None,
        "p_alla_ratt": p_alla,
        "p_minst": {r: sum(fordelning[r:]) for r in range(max(0, k - 2), k + 1)},
        "vardekvot": (p_alla / p_folk) if p_folk else None,
        "skrall_garderade": [i for i, m in enumerate(minsta) if 1 < skrall_krav[i] <= m],
    }


def rekommenderad_niva(signaler):
    skrall = sum(1 for s in signaler if (s or {}).get("typ") == "SKRÄLLCHANS")
    sakert = sum(1 for s in signaler if (s or {}).get("typ") == "SPELA SÄKERT")
    if skrall >= 3:
        return "hog", f"{skrall} lopp med skrällchans – hög risk kan ge bra utdelning den här veckan"
    if sakert >= 3 and skrall == 0:
        return "saker", f"{sakert} lopp med tydliga favoriter – säker nivå rekommenderas"
    return "standard", "Blandad omgång – standard rekommenderas"


def systemrad(system):
    return " / ".join("-".join(str(n) for n in sorted(avd)) for avd in system["valda"])
