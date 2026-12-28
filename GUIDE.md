# V75-verktyget – guide

Verktyget hämtar veckans V75 från ATG, väder för banan och historik från tidigare lopp. Det analyserar varje häst och bygger det system som ger bäst kombination av vinstchans och värde för den insats du väljer (standard **100 kr** = högst 166 rader à 60 öre). Resultatet sparas i Supabase och visas på en mobilsida.

Inga extra paket behövs, bara Python 3.10 eller nyare.

---

## Steg 1 – Prova på din dator (10 min)

```bash
cd v75
python v75.py demo                     # påhittad data, kollar att allt fungerar
python v75.py historik --veckor 52     # hämtar ett års avgjorda lopp (tar 10–20 min första gången)
python v75.py backtest                 # hur hade modellen gått historiskt?
python v75.py analys                   # veckans förslag
```

Öppna `ut/senaste.html` i webbläsaren för att se rapporten.

**Insats och nivå väljer du direkt i rapporten** med rullistan (10–500 kr) och knapparna Säker / Standard / Hög risk. Systemet räknas om direkt, även i mobilen. Nivån som analysen rekommenderar den här veckan är märkt med ★.

| Nivå | Vad den gör |
|---|---|
| Säker | Maximal chans till 7 rätt, spikar favoriterna |
| Standard | Blandar: högst en storfavorit som spik. Lite dragning mot underspelade hästar. Tar alltid med skrällhästen i lopp märkta SKRÄLLCHANS |
| Hög risk | Går emot storfavoriterna: minst två hästar i deras lopp, spikarna läggs i mer öppna lopp. Jagar värde: hästar som folket missar ger högre utdelning när det sitter |

Storfavorit = häst med minst 45 % av spelet. Vid mycket små insatser kan garderingarna inte alltid rymmas.

Märkningar per lopp:
- **SKRÄLLCHANS** – analysen och historiken från liknande lopp ser stor chans att en lågt spelad häst (under 10 % av spelet) vinner. Hästen med bäst värde märks SKRÄLL och tas med (på Standard och Hög risk).
- **SPELA SÄKERT** – låg skrällchans och en tydlig favorit. Bra spikläge.

I terminalen:

| Kommando | Vad det gör |
|---|---|
| `analys` | Veckans förslag på den nivå analysen rekommenderar, 100 kr |
| `analys --niva hog --insats 200` | Annan nivå/insats i terminalen (rapporten har ändå alla val) |
| `analys --snabb` | Hoppar över hästarnas tidigare starter (går på några sekunder) |
| `analys --spel-id V75_2026-12-12_X_Y` | En specifik omgång |
| `utvardera` | Rättar senaste förslaget mot facit och lägger loppen i historiken |
| `backtest --niva standard --insats 100` | Testar nivån mot historiska omgångar |

---

## Steg 2 – Skapa Supabase-databasen (5 min)

1. Gå till supabase.com → **New project**. Välj region **Stockholm (eu-north-1)** om den finns, annars Frankfurt.
2. Öppna **SQL Editor** → **New query**, klistra in hela `supabase/schema.sql` och tryck **Run**. Då skapas:
   - `v75_forslag` – veckans förslag, rapporten och utfallet
   - `hist_lopp` och `hist_starter` – historiska lopp och hästar
   - vyn `v75_traffsakerhet` – hur ofta systemen träffat
3. Gå till **Project Settings → API** (heter "API Keys" i nyare versioner) och kopiera:
   - **Project URL**, t.ex. `https://abcd1234.supabase.co`
   - **secret**-nyckeln (heter `service_role` i äldre projekt). Den används av skriptet och ska **aldrig** ligga i en webbsida.
   - **publishable**-nyckeln (heter `anon` i äldre projekt). Den används av mobilsidan och får bara läsa.

## Steg 3 – Fyll databasen med historik

Från din dator (Mac/Linux):

```bash
export SUPABASE_URL="https://abcd1234.supabase.co"
export SUPABASE_SERVICE_KEY="din-secret-nyckel"
python v75.py synk upp            # skickar historiken du hämtade i steg 1
python v75.py analys --supabase   # sparar veckans förslag
```

På Windows (PowerShell): `$env:SUPABASE_URL="..."` och `$env:SUPABASE_SERVICE_KEY="..."`.

Kontrollera i Supabase under **Table Editor** att `hist_lopp` och `v75_forslag` har fått rader.

## Steg 4 – Låt det köra automatiskt (GitHub Actions, gratis)

1. Skapa ett **privat** repo på GitHub och ladda upp hela mappen. `cache/`, `data/` och `ut/` ignoreras automatiskt.
2. Gå till repo → **Settings → Secrets and variables → Actions → New repository secret** och lägg in:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_KEY`
3. Gå till **Actions** → aktivera workflows → **V75 → Run workflow** med kommandot `analys` som test.

Schemat (i `.github/workflows/v75.yml`) är **smart**: kommandot `auto` körs två gånger i timmen och avgör själv om det är dags. Det fungerar för **alla V75-omgångar oavsett veckodag**, även jul och nyår (WinterBurst), helgdagar och extraomgångar på vardagskvällar.

| När | Vad |
|---|---|
| 7 dygn – 8 h före spelstopp | Förhandsanalys, högst var 6:e timme – och direkt när spelet öppnar |
| Sista 8 timmarna | Ny analys ungefär varje timme (färska odds + oddsbilder) |
| 15 min före spelstopp | **Sista synken**, klar ungefär 12 min före |
| Efter loppen | Alla avgjorda omgångar rättas automatiskt |
| Varje natt 03:37 | Historiken fylls på |

Lämna in efter sista synken. Tiden står överst i rapporten ("skapat …").

GitHub kan fördröja schemalagda körningar, ibland upp till en timme eller mer. Därför körs `auto` ofta. En försenad körning missar ingenting, den tas igen vid nästa.

Sista synken hänger inte på schemat: en `auto`-körning som startar inom 3 timmar före spelstopp ligger kvar och väntar till 15 min före. Den ser alltså ut att köra länge i Actions, och det är normalt. Flyttar ATG spelstopp följer den med.

> **Om ATG nekar GitHub (fel 403):** ATG kan blockera anrop från utländska servrar. Kör då samma kommandon från din egen dator i stället, med Schemaläggaren i Windows eller `cron` på Mac/Linux. Allt annat fungerar likadant, eftersom resultatet ändå hamnar i Supabase.

## Steg 5 – Mobilsidan

1. Öppna `viewer/index.html` och fyll i `SUPABASE_URL` och den **publishable/anon**-nyckeln högst upp.
2. Lägg ut filen gratis, till exempel på netlify.com/drop (dra in mappen `viewer`) eller Cloudflare Pages. Du får en länk som du kan spara på hemskärmen i mobilen.

Sidan visar senaste förslaget och en lista över tidigare veckor med antal rätt.

---

## Så räknar verktyget

1. **Marknaden:** vinnaroddsen (eller V75-procenten tidigt i veckan) ger en grundchans per häst.
2. **Historik i liknande lopp:** verktyget letar upp lopp med *samma bana, startmetod, distans och liknande temperatur* (och breddar urvalet om det finns för få). Där kollar det hur ofta favoriter respektive skrällar vunnit, och hur varje spår och tillägg har gått. Grundchansen justeras efter det.
3. **Egen analys:** form (senaste 5 starterna, galopper), bästa km-tid med samma startmetod, vinstprocent i år och i fjol, kusk, tränare, spår, tillägg, skor och vagn, samt prispengar. Vid tung bana eller kyla väger tider mindre och form/klass mer. Den egna analysen får som mest flytta chansen ungefär 2,5 gånger, så att dålig data inte ger galna val.
4. **System:** räknar igenom alla kombinationer av antal hästar per avdelning och väljer den bästa inom insatsen. På Säker är det störst chans till 7 rätt; på Standard och Hög risk vägs även värdet in (modellens chans jämfört med folkets spel), och skrällopp garderas med skrällhästen.
5. **Motivering:** varje häst får en kort förklaring i rapporten ("Senaste 5: 1-1-2-0-1", "Spår 1: 14 % segrar historiskt (n=210)", "Barfota runt om").

**Värdekvot** = systemets chans enligt modellen delat med chansen enligt folkets spel. Över 1 betyder att du har hästar som folket underskattar, vilket ger bättre utdelning när det sitter.

**Dagsform (nytt):** varje häst bedöms också på
- *vila och belastning* – 2–6 veckor sedan senaste start är bäst; lång paus eller tät belastning drar ner
- *formkurva* – blir km-tiderna bättre eller sämre de senaste starterna
- *tränar- och kuskform* – segrar senaste 30 dagarna
- *kuskbyte* – byte till en bättre eller sämre kusk än förra starten
- *bana och distans* – hästens egna resultat på banan och distansen
- *oddsrörelser* – varje körning sparar en bild av oddsen; spelas en häst ner kraftigt under dagen syns det som "Spelas ner: odds 8,50 → 5,20"

Oddsrörelser kräver tabellen `odds_snapshot`: kör tilläggsraderna längst ner i `supabase/schema.sql` i SQL Editor.

**Testa om dagsformen hjälper:** `python v75.py backtest --med-hastdata --senaste 12` jämför bara marknaden, modellen utan dagsform och hela modellen (log-loss: lägre = träffsäkrare). Tar ungefär en minut per omgång.

**Resultat hittills (dec 2026, 40 omgångar/315 lopp):** ingen av formfaktorerna slog slutoddsen. Modellen följer därför marknaden (`MODELL_STYRKA = 0.0` i `config.py`), och faktorerna visas som motivering. Verktygets fördel ligger i att jämföra vinnaroddsen med V75-folkets spelprocent och bygga systemet därefter. Kör `kalibrera` igen när mer data samlats, särskilt när några veckors oddsbilder finns för oddsrörelserna.

**Nyheter:** varje analys läser RSS-flödena från Sulkysport (SE), Trav og Galopp-Nytt och Trav365 (NO) och Travservice (DK) och visar nyheter från de senaste 10 dagarna vid rätt häst (📰, med länk), plus artiklar om själva omgången överst. Bara det som finns i flödet läses (rubrik, ingress, bildtext), inte artiklar bakom betalvägg. Nyheterna **ändrar inte chanserna**, men de sparas med förslaget så att effekten kan mätas senare. `python v75.py nyheter` visar vad som hittas utan att spara något.

**Låt facit bestämma vikterna:** `python v75.py kalibrera --med-hastdata --senaste 40` testar varje faktor för sig och tar fram nya vikter på halva omgångarna, och kontrollerar dem sedan på den andra halvan, som modellen inte sett. Visar testet en säker förbättring sparar du med `--spara`. Då skapas `v75verktyg/vikter.json`, som du laddar upp till GitHub så att lördagskörningarna använder vikterna.

Vikterna finns i `v75verktyg/config.py`. Kör `backtest` efter en ändring för att se om det blev bättre.

---

## Felsökning

| Problem | Lösning |
|---|---|
| `Hittade ingen V75-omgång` | Startlistan släpps oftast tisdag–onsdag. Prova `--datum` eller `--spel-id`. |
| `ATG nekade anropet (403)` | Kör från en svensk anslutning (se steg 4). |
| Konstiga eller tomma värden i rapporten | ATG kan ha ändrat sitt dataformat. Rådata sparas i `cache/`. Skicka filen till Claude så kan tolkningen justeras. |
| `Supabase 401/403` | Fel nyckel. Skriptet ska ha **secret/service_role**, mobilsidan **publishable/anon**. |
| `Supabase 404 på v75_forslag` | `schema.sql` har inte körts. |
| `Supabase 403 ... permission denied` (42501) | Kör GRANT-raderna längst ner i `schema.sql` i SQL Editor. |
| Testa att inget gått sönder | `python -m unittest discover tests` |

## Viktigt

- Verktyget **lägger aldrig spel**. Det tar bara fram ett förslag som du själv lämnar in på ATG. ATG förbjuder automatiskt spel ("robotspel").
- Det här är statistik, ingen garanti. På lång sikt behåller spelbolaget en del av insatserna. Sätt en gräns och håll dig till den. Stöd finns på stodlinjen.se.
