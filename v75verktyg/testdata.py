"""Påhittad men ATG-formad testdata, för demo och tester utan nätverk. Inga riktiga hästar."""
import datetime as dt
import random

FORNAMN = ["Örjan", "Björn", "Magnus", "Erik", "Ulf", "Carl", "Daniel", "Per", "Jorma", "Kevin", "Robert", "Oskar"]
EFTERNAMN = ["Lindqvist", "Ek", "Berg", "Nordin", "Holm", "Svanberg", "Kihlström", "Åkesson", "Sjöberg", "Lund"]
DEL1 = ["Storm", "Golden", "Silver", "Nordic", "Viking", "Rapid", "Midnight", "Royal", "Lucky", "Thunder", "Brave", "Polar"]
DEL2 = ["Dancer", "Express", "Arrow", "Queen", "Boy", "Comet", "Hero", "Sky", "Spirit", "Flash", "Legend", "Wind"]


def _person(rng):
    starter = rng.randint(40, 600)
    vinst = rng.uniform(0.04, 0.25)
    return {
        "firstName": rng.choice(FORNAMN), "lastName": rng.choice(EFTERNAMN),
        "statistics": {"years": {
            "2026": {"starts": starter, "placement": {"1": int(starter * vinst), "2": int(starter * 0.12), "3": int(starter * 0.11)}},
            "2025": {"starts": starter, "winPercentage": int(vinst * 10000)},
        }},
    }


def _kmtid(rng, bas):
    t = bas + rng.uniform(-1.5, 2.5)
    m = int(t // 60)
    s = t - 60 * m
    return {"minutes": m, "seconds": int(s), "tenths": int((s - int(s)) * 10)}


def skapa_omgang(datum="2026-12-12", bana="Solvalla", bana_id=5, avd=7, seed=1, avgjord=False, spelform="V75"):
    rng = random.Random(seed)
    races = []
    for i in range(avd):
        metod = rng.choice(["auto", "auto", "volte"])
        distans = rng.choice([1640, 2140, 2640]) if metod == "auto" else rng.choice([2140, 2640])
        n = rng.randint(9, 15)
        styrka = [rng.gammavariate(1.3, 1.0) for _ in range(n)]
        tot = sum(styrka)
        sann = [s / tot for s in styrka]
        starts = []
        for nr in range(1, n + 1):
            p = sann[nr - 1]
            odds = max(1.1, (1 / p) * 0.8 * rng.uniform(0.8, 1.25))
            andel = p * rng.uniform(0.7, 1.35)
            tillagg = 0 if metod == "auto" else rng.choice([0, 0, 0, 20, 20, 40])
            barfota = rng.random() < 0.3
            starts.append({
                "number": nr,
                "postPosition": nr if metod == "auto" else ((nr - 1) % 8) + 1,
                "distance": distans + tillagg,
                "scratched": rng.random() < 0.04,
                "horse": {
                    "id": 100000 + seed * 1000 + i * 20 + nr,
                    "name": f"{rng.choice(DEL1)} {rng.choice(DEL2)}",
                    "age": rng.randint(3, 10),
                    "money": int(p * 3_000_000 * rng.uniform(0.5, 1.5)),
                    "shoes": {"front": {"hasShoe": not barfota, "changed": rng.random() < 0.15},
                              "back": {"hasShoe": not barfota, "changed": False}},
                    "sulky": {"type": {"text": rng.choice(["Vanlig", "Amerikansk"]), "changed": rng.random() < 0.1}},
                    "trainer": _person(rng),
                    "record": {"time": _kmtid(rng, 72.5 - p * 6)},
                    "statistics": {"years": {
                        "2026": {"starts": rng.randint(3, 14), "placement": {"1": int(p * 15), "2": rng.randint(0, 3), "3": rng.randint(0, 3)}, "earnings": int(p * 900000)},
                        "2025": {"starts": rng.randint(5, 14), "placement": {"1": int(p * 12), "2": rng.randint(0, 3), "3": rng.randint(0, 3)}},
                    }},
                },
                "driver": _person(rng),
                "pools": {"vinnare": {"odds": int(odds * 100)}, spelform: {"betDistribution": int(andel * 10000)}},
            })
        # normalisera spelprocent till 100 %
        aktiva = [s for s in starts if not s["scratched"]]
        tot_a = sum(s["pools"][spelform]["betDistribution"] for s in aktiva) or 1
        for s in starts:
            s["pools"][spelform]["betDistribution"] = 0 if s["scratched"] else int(s["pools"][spelform]["betDistribution"] / tot_a * 10000)
        if avgjord:
            vin = rng.choices(aktiva, weights=[sann[s["number"] - 1] for s in aktiva])[0]
            for plac, s in enumerate([vin] + [x for x in aktiva if x is not vin], start=1):
                s["result"] = {"place": plac if plac <= 5 else 0, "finalOdds": s["pools"]["vinnare"]["odds"]}
            races_status = "results"
        else:
            races_status = "bettable"
        races.append({
            "id": f"{datum}_{bana_id}_{4 + i}",
            "number": 4 + i,
            "date": datum,
            "name": f"Testlopp {i + 1}",
            "distance": distans,
            "startMethod": metod,
            "startTime": f"{datum}T{15 + i // 2:02d}:{(i % 2) * 30:02d}:00",
            "status": races_status,
            "sport": "trot",
            "track": {"id": bana_id, "name": bana, "condition": rng.choice(["light", "light", "heavy", "winter"])},
            "starts": starts,
        })
    return {"id": f"{spelform}_{datum}_{bana_id}_4", "status": "results" if avgjord else "bettable",
            "races": races, "pools": {spelform: {"turnover": 98_000_000}}}


def skapa_start_detalj(rng_seed, styrka=0.1, fore=None):
    """Svar som från races/{id}/start/{n}: tidigare starter."""
    rng = random.Random(rng_seed)
    fore = fore or dt.date(2026, 12, 12)
    rec = []
    for k in range(8):
        d = fore - dt.timedelta(days=14 * (k + 1) + rng.randint(0, 5))
        vinn = rng.random() < styrka * 2.2
        plac = 1 if vinn else rng.choice([2, 3, 4, 5, 0, 0, 0])
        rec.append({
            "date": d.isoformat(), "place": str(plac),
            "kmTime": _kmtid(rng, 73.5 - styrka * 8),
            "galloped": (plac == 0 and rng.random() < 0.4),
            "start": {"postPosition": rng.randint(1, 12), "distance": 2140},
            "race": {"startMethod": rng.choice(["auto", "volte"])},
            "track": {"name": rng.choice(["Solvalla", "Åby", "Romme"])},
            "driver": {"firstName": rng.choice(FORNAMN), "lastName": rng.choice(EFTERNAMN)},
            "odds": int(rng.uniform(150, 4000)),
        })
    return {"horse": {"results": {"records": rec}}}
