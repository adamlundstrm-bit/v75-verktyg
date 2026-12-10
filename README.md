# V75-verktyget

Föreslår veckans V75-system på max 100 kr utifrån ATG-data, väder och historik från liknande lopp.

```bash
python v75.py demo        # testkörning med påhittad data
python v75.py historik    # bygg historik (en gång)
python v75.py analys      # veckans förslag -> ut/senaste.html
```

Läs **GUIDE.md** för Supabase, automatisk körning och mobilsidan.

```
v75.py                  startfil
v75verktyg/             koden (atg, tolkning, vader, historik, modell, system, rapport, supa, huvud)
supabase/schema.sql     databastabeller
viewer/index.html       mobilsida som läser från Supabase
.github/workflows/      automatisk körning varje lördag
tests/                  tester (python -m unittest discover tests)
```
