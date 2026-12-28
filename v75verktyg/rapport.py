"""Rapporter: text för terminalen och en interaktiv, mobilvänlig HTML-sida.

HTML-sidan bäddar in analysen och räknar om systemet i webbläsaren när man byter
insats (rullista) eller nivå (Säker / Standard / Hög risk). Algoritmen är densamma
som i system.py.
"""
import datetime as dt
import html
import json

from . import config
from .resultat import HISTORIK_INSATSER
from .system import NIVAER, SAKERT_FAVORIT, STORFAVORIT, systemrad

INSATSER = [10, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000]
MAX_INSATS = 10000


def _pct(x, dec=0):
    return "-" if x is None else f"{x * 100:.{dec}f} %".replace(".", ",")


def _e(t):
    return html.escape(str(t if t is not None else ""))


def text_rapport(omg, system, analys, sammanfattningar, meta=None):
    meta = meta or {}
    signaler = meta.get("signaler") or [None] * len(analys)
    ej_oppnat = bool(analys) and all(h.get("_marknad_kalla") == "ingen" for a in analys for h in a)
    rader = [
        f"{omg['spelform']} {omg['datum']} – {omg['bana']}",
    ] + (["OBS: spelet har inte öppnat – inga odds eller spelprocent. Systemet nedan är inte ett riktigt förslag."] if ej_oppnat else []) + [
        f"Nivå: {system.get('niva_namn', system['strategi'])}   Rader: {system['rader']}   "
        f"Kostnad: {system['kostnad']:.2f} kr (insats max {system.get('budget', config.BUDGET):.0f} kr)",
        f"System: {systemrad(system)}",
        f"Chans 7 rätt (modell): {_pct(system['p_alla_ratt'], 2)}   minst 6: {_pct(system['p_minst'].get(6), 1)}"
        f"   minst 5: {_pct(system['p_minst'].get(5), 1)}",
    ]
    if system.get("vardekvot"):
        rader.append(f"Värdekvot mot folket: {system['vardekvot']:.2f} (över 1 = bättre än spelprocenten)")
    if meta.get("rekommendation"):
        rader.append(f"Rekommendation: {meta['rekommendation']}")
    for nyckel in ("vader_text", "historik_text"):
        if meta.get(nyckel):
            rader.append(meta[nyckel])
    rader.append("")
    for i, (hastar, valda) in enumerate(zip(analys, system["valda"])):
        sig = signaler[i] or {}
        tagg = f"  [{sig['typ']}]" if sig.get("typ") else ""
        rader.append(f"Avd {i + 1}: {'-'.join(map(str, sorted(valda)))}{tagg}"
                     f"   (reserver: {', '.join(map(str, system['reserver'][i])) or '-'})")
        if sig.get("text"):
            rader.append(f"   {sig['text']}")
        for s in sammanfattningar[i]:
            rader.append(f"   {s}")
        for h in hastar[:6]:
            mark = "*" if h["nr"] in valda else " "
            rader.append(f"  {mark}{h['nr']:>2} {h['namn'][:22]:<22} chans {_pct(h['p']):>5}"
                         f"  folket {_pct(h['v_andel']):>5}  {'; '.join(h['motivering']['plus'][:2])}")
    return "\n".join(rader)


def _klocka(iso):
    """UTC-tid från oddsbilden -> svensk klocktid, t.ex. '08.07'."""
    from .schema import SVERIGE, tolka_tid
    t = tolka_tid(iso)
    return t.astimezone(SVERIGE).strftime("%H.%M") if t else ""


def _dag_klocka(iso):
    """'2026-12-28T13:00:00+00:00' -> '28/12 14.00' i svensk tid."""
    from .schema import SVERIGE, tolka_tid
    t = tolka_tid(iso)
    return f"{t.astimezone(SVERIGE):%d/%m %H.%M}" if t else ""


def _nyheter(lista):
    return [{**n, "nar": _dag_klocka(n["tid"])} for n in lista or []]


def _data(omg, analys, sammanfattningar, meta):
    signaler = meta.get("signaler") or [None] * len(analys)
    avd = []
    for i, hastar in enumerate(analys):
        lopp = omg["lopp"][i]
        avd.append({
            "nr": i + 1,
            "bana": lopp.get("bana") or "",
            "distans": int(lopp["distans"]) if lopp.get("distans") else None,
            "startmetod": "autostart" if lopp.get("startmetod") == "auto" else ("voltstart" if lopp.get("startmetod") else ""),
            "info": sammanfattningar[i],
            "signal": signaler[i] or {},
            "hastar": [{
                "nr": h["nr"], "namn": h["namn"], "kusk": h.get("kusk") or "",
                "spar": int(h["spar"]) if h.get("spar") else None,
                "distans": int(h["distans"]) if h.get("distans") else None,
                "p": round(h["p"], 5),
                "a": round(h["v_andel"], 5) if h.get("v_andel") is not None else None,
                "odds": h.get("odds"),
                "oddsForr": (h.get("dagsform") or {}).get("odds_forr"),
                "oddsForrTid": _klocka((h.get("dagsform") or {}).get("odds_forr_tid")),
                "plus": h["motivering"]["plus"], "minus": h["motivering"]["minus"],
                "nyheter": _nyheter(h.get("nyheter")),
            } for h in hastar],
        })
    return {
        "spelform": omg["spelform"], "datum": omg["datum"], "bana": omg["bana"],
        "radpris": config.RADPRIS, "insats": config.BUDGET, "insatser": INSATSER, "maxInsats": MAX_INSATS,
        "nivaer": {k: list(v) for k, v in NIVAER.items()},
        "rekommenderad": meta.get("rek_niva", "standard"), "rekText": meta.get("rekommendation", ""),
        "vader": meta.get("vader_text", ""), "historik": meta.get("historik_text", ""),
        "sakertFavorit": SAKERT_FAVORIT, "storfavorit": STORFAVORIT,
        "skapad": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "spelstopp": meta.get("spelstopp", ""),
        "spelstoppIso": meta.get("spelstopp_iso", ""),
        "marknadSaknas": bool(analys) and all(h.get("_marknad_kalla") == "ingen" for a in analys for h in a),
        "nyheter": _nyheter(omg.get("nyheter")),
        "omgangar": meta.get("historik") or [],
        "historikInsatser": HISTORIK_INSATSER,
        "avd": avd,
    }


CSS = """
:root{--bg:#0B1320;--panel:#0F1A2B;--kort:#13213A;--kant:#22314B;--linje:#1B2840;--text:#E9EEF5;--svag:#9AA8BC;--mellan:#C9D3E1;
--acc:#3DDC97;--acc-text:#0B1320;--acc-svag:#7FE3B4;--skrall:#FF9F43;--skrall-text:#FFC58A;--skrall-bg:#2A1E14;--minus:#F0A070}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
button,select,input{font-family:inherit}
.rubrikfont{font-family:"Space Grotesk",Inter,sans-serif}
main{max-width:640px;margin:0 auto;padding-bottom:32px}
.topp{padding:16px 16px 12px;background:var(--panel);border-bottom:1px solid var(--kant)}
.topp h1{margin:2px 0 2px;font:700 22px "Space Grotesk",sans-serif;letter-spacing:-.01em}
.svag{color:var(--svag);font-size:12px}
.kontroller{display:grid;grid-template-columns:1fr;gap:8px;margin-top:12px}
.kontroller label{display:flex;flex-direction:column;gap:4px;font-size:11px;font-weight:600;color:var(--svag);letter-spacing:.04em}
select,input[type=number]{height:44px;border-radius:12px;border:1px solid #2A3A55;background:var(--kort);color:var(--text);font-weight:600;font-size:15px;padding:0 10px;width:100%}
#egenrad{grid-column:1/-1}
.segment{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;background:var(--kort);padding:4px;border-radius:14px;margin-top:10px}
.segment button{min-height:44px;border:0;border-radius:10px;background:transparent;color:var(--mellan);font-weight:600;font-size:14px;cursor:pointer;line-height:1.15}
.segment button.aktiv{background:var(--acc);color:var(--acc-text);font-weight:700}
.segment .rek{display:block;font-size:10px;font-weight:600;opacity:.8}
.flikar{position:sticky;top:0;z-index:5;background:rgba(11,19,32,.96);backdrop-filter:blur(8px);border-bottom:1px solid var(--kant);padding:8px 16px;display:flex;align-items:center;gap:10px}
.flikar .segment{margin:0;flex:1}
.flikar .segment button{min-height:38px;font-size:13px}
.flikar .pris{font:700 15px "Space Grotesk",sans-serif;white-space:nowrap;text-align:right}
.flikar .pris span{display:block;font:500 11px Inter,sans-serif;color:var(--svag)}
.inneh{padding:14px 16px;display:flex;flex-direction:column;gap:12px}
.kort{background:var(--kort);border:1px solid var(--kant);border-radius:18px;padding:14px}
.kort h2{margin:0;font:700 16px "Space Grotesk",sans-serif}
.radhuvud{display:flex;justify-content:space-between;align-items:center;gap:8px}
.kupong{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin-top:12px;align-items:start}
.kupong .kol{display:flex;flex-direction:column;align-items:center;gap:0}
.kupong .avdnr{font-size:11px;font-weight:700;color:var(--svag)}
.bricka{width:38px;height:38px;border-radius:50%;display:flex;align-items:center;justify-content:center;font:700 15px "Space Grotesk",sans-serif;background:var(--text);color:var(--acc-text)}
.bricka.spik{background:var(--acc)}
.bricka.skrall{background:var(--skrall-bg);color:var(--skrall-text);border:2px solid var(--skrall)}
.bricka.liten{width:28px;height:28px;font-size:13px;flex:none}
.bricka.av{background:transparent;color:var(--svag);border:1px solid #3A4B68;font-weight:600}
.forklaring{display:flex;gap:14px;flex-wrap:wrap;margin-top:12px;font-size:12px;color:var(--mellan)}
.forklaring i{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.kupongfot{display:flex;justify-content:space-between;align-items:flex-end;gap:8px;margin-top:12px;padding-top:12px;border-top:1px solid var(--kant)}
.kupongfot b{font:700 20px "Space Grotesk",sans-serif}
.ruta{margin-top:10px;font-size:13px;padding:9px 11px;border-radius:12px;background:#10291F;color:#CFF5E2}
.siffror{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.siffror div{background:var(--kort);border-radius:14px;padding:10px;text-align:center}
.siffror b{display:block;font:700 18px "Space Grotesk",sans-serif}
.avd{background:var(--kort);border:1px solid var(--kant);border-radius:14px;overflow:hidden}
.avd>button{width:100%;min-height:58px;display:flex;align-items:center;gap:10px;padding:10px 12px;background:transparent;border:0;color:var(--text);text-align:left;cursor:pointer}
.avd .nr{font:700 14px "Space Grotesk",sans-serif;width:46px;flex:none}
.avd .mitt{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.avd .rad{font-weight:700;font-size:15px;letter-spacing:.02em}
.avd .pil{color:var(--svag);width:14px;flex:none}
.tagg{font-size:10px;font-weight:700;border-radius:999px;padding:3px 8px;white-space:nowrap}
.tagg.spik{background:var(--acc);color:var(--acc-text)}
.tagg.skrall{color:var(--skrall-text);border:1px solid var(--skrall)}
.tagg.sakert{color:var(--acc-svag);border:1px solid var(--acc)}
.tagg.varde{color:var(--acc-svag);border:1px solid #2C5C48}
.oppen{border-top:1px solid var(--kant);padding:8px 12px 12px}
.sigtext{font-size:13px;margin:2px 0 6px}.sigtext.skrall{color:var(--skrall-text)}.sigtext.sakert{color:var(--acc-svag)}
ul.info{margin:4px 0 6px;padding-left:18px;color:var(--svag);font-size:12px}
.hast{display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid var(--linje)}
.hast:last-child{border-bottom:0}
.hast .namn{flex:1;min-width:0;display:flex;flex-direction:column;gap:4px}
.hast .namn b{font-size:14px;font-weight:600}
.stapel{height:6px;background:#1F2C42;border-radius:3px;overflow:hidden}
.stapel span{display:block;height:6px;background:var(--acc);border-radius:3px}
.mot{font-size:11px;color:var(--svag)}.mot .minus{color:var(--minus)}
.nyhet{display:block;font-size:12px;line-height:1.35;color:var(--mellan);text-decoration:none;padding:6px 8px;border-radius:8px;background:var(--panel);border:1px solid var(--kant)}
.nyhet span{display:block;font-size:11px;color:var(--svag)}
.hoger{text-align:right;white-space:nowrap;display:flex;flex-direction:column;gap:1px}
.hoger b{font:700 16px "Space Grotesk",sans-serif}
.hoger span{font-size:11px;color:var(--svag)}
.hastavd h3{margin:4px 0 2px;font:700 15px "Space Grotesk",sans-serif}
.tabell{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}
.tabell th,.tabell td{padding:7px 0;border-top:1px solid var(--linje);text-align:right}
.tabell th:first-child,.tabell td:first-child{text-align:left}
.tabell thead th{font-size:11px;color:var(--svag);font-weight:600;border-top:0}
.tabell .vinst{color:var(--acc);font-weight:700}.tabell small{display:block;font-size:11px;color:var(--svag)}.tabell .vinst small{color:var(--acc-svag)}
.totalt{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}
.totalt div{background:var(--panel);border-radius:12px;padding:10px;display:flex;flex-direction:column;gap:2px}
.totalt b{font:700 17px "Space Grotesk",sans-serif}.totalt .plus{color:var(--acc)}
.oppnar{border-color:var(--skrall);background:var(--skrall-bg)}.oppnar h2{color:var(--skrall-text)}
.nedrakning{display:inline-flex;align-items:center;gap:6px;margin-top:8px;font-size:13px;font-weight:600;padding:5px 10px;border-radius:999px;background:#10291F;color:#CFF5E2}
.nedrakning.snart{background:var(--skrall-bg);color:var(--skrall-text);border:1px solid var(--skrall)}
.nedrakning.stangt{background:var(--kort);color:var(--svag)}
.nedrakning i{width:8px;height:8px;border-radius:50%;background:currentColor;display:inline-block}
.oddsrad{display:inline-flex;align-items:baseline;gap:4px}
.hoger .pil-ner{color:var(--acc);font-size:13px}.hoger .pil-upp{color:var(--minus);font-size:13px}
.brickknapp{padding:0;border:0;background:none;border-radius:50%;cursor:pointer;min-width:44px;min-height:44px;display:flex;align-items:center;justify-content:center}
.brickknapp:active .bricka{transform:scale(.92)}
.brickknapp:focus-visible{outline:2px solid var(--acc);outline-offset:1px}
@keyframes blink{0%{background:rgba(61,220,151,.28)}100%{background:transparent}}
.hast.blink{animation:blink 1.6s ease-out;border-radius:10px}
.tom{color:var(--svag);font-size:14px;text-align:center;padding:24px 8px}
footer{font-size:11px;color:var(--svag);padding:6px 16px 0;line-height:1.5}
[hidden]{display:none!important}
"""

JS_UI = r"""function hojd() {
  try { parent.postMessage({ v75hojd: document.documentElement.scrollHeight }, "*"); } catch (e) {}
}

let flik = lagra.las("flik", "forslag");
if (!["forslag", "hastar", "historik"].includes(flik)) flik = "forslag";
let oppenAvd = 0;
const decimal = (x, d = 2) => x == null ? "–" : Number(x).toFixed(d).replace(".", ",");
const krHel = x => Math.round(x).toLocaleString("sv-SE") + " kr";
const sortera = v => [...v].sort((a, b) => a - b);

function bricka(nr, typ, liten) {
  return `<span class="bricka${typ ? " " + typ : ""}${liten ? " liten" : ""}">${nr}</span>`;
}

// Oddsrörelse sedan dagens första oddsbild: ↓ = oddset har sjunkit (hästen spelas ner), ↑ = stigit
function oddsKvot(h) {
  return (h.odds && h.oddsForr && h.oddsForr > 0) ? h.odds / h.oddsForr : null;
}
function oddsPil(h) {
  const k = oddsKvot(h);
  if (k == null) return "";
  if (k <= 0.87) return `<span class="pil-ner" title="Oddset har sjunkit" aria-label="Oddset har sjunkit">▼</span>`;
  if (k >= 1.15) return `<span class="pil-upp" title="Oddset har stigit" aria-label="Oddset har stigit">▲</span>`;
  return "";
}
function oddsFran(h) {
  const k = oddsKvot(h);
  if (k == null || (k > 0.87 && k < 1.15)) return "";
  return `<span>från ${decimal(h.oddsForr)}${h.oddsForrTid ? " (" + h.oddsForrTid + ")" : ""}</span>`;
}

function nedrakning() {
  const el = document.getElementById("nedrakning");
  if (!D.spelstoppIso) { el.hidden = true; return; }
  const kvar = (new Date(D.spelstoppIso) - new Date()) / 60000;
  if (!Number.isFinite(kvar)) { el.hidden = true; return; }
  el.hidden = false;
  el.className = "nedrakning" + (kvar <= 0 ? " stangt" : kvar <= 30 ? " snart" : "");
  let txt;
  if (kvar <= 0) txt = "Spelstopp har passerat";
  else if (kvar < 60) txt = `Spelstopp om ${Math.ceil(kvar)} min`;
  else if (kvar < 48 * 60) txt = `Spelstopp om ${Math.floor(kvar / 60)} h ${Math.floor(kvar % 60)} min`;
  else txt = `Spelstopp om ${Math.round(kvar / 1440)} dagar`;
  el.innerHTML = `<i aria-hidden="true"></i>${txt}`;
}

// Nyheter om hästen (i fliken Hästar även om tränaren). Påverkar inte chansen.
function nyhet(n) {
  return `<a class="nyhet" href="${esc(n.lank)}" target="_blank" rel="noopener noreferrer">📰 ${n.om === "tränare" ? "Om tränaren: " : ""}${esc(n.rubrik)}
    <span>${esc(n.kalla)} (${esc(n.land)}) · ${esc(n.nar)}</span></a>`;
}
function nyhetsRader(h, detalj) {
  return (h.nyheter || []).filter(n => detalj || n.om === "häst").slice(0, detalj ? 3 : 1).map(nyhet).join("");
}

function hastRad(h, vald, avd, detalj) {
  const sig = avd.signal || {};
  let tagg = "";
  if (vald && avd._antal === 1) tagg = '<span class="tagg spik">SPIK</span>';
  else if (sig.typ === "SKRÄLLCHANS" && sig.skrall_nr === h.nr) tagg = '<span class="tagg skrall">SKRÄLL</span>';
  else if (h.a && h.p / h.a >= 1.4 && h.p >= 0.06) tagg = '<span class="tagg varde">VÄRDE</span>';
  const plus = (detalj ? h.plus : h.plus.slice(0, 2)).map(t => `<div>+ ${esc(t)}</div>`).join("");
  const minus = (detalj ? h.minus : h.minus.slice(0, 1)).map(t => `<div class="minus">− ${esc(t)}</div>`).join("");
  const extra = detalj ? `<div class="mot">${[esc(h.kusk), h.spar ? "spår " + h.spar : "", h.distans ? h.distans + " m" : ""].filter(Boolean).join(" · ")}</div>` : "";
  const typ = vald ? (avd._antal === 1 ? "spik" : (sig.typ === "SKRÄLLCHANS" && sig.skrall_nr === h.nr ? "skrall" : "")) : "av";
  const brickTyp = D.marknadSaknas ? "av" : typ;
  return `<div class="hast"${detalj ? "" : ` id="hast-${avd.nr}-${h.nr}"`}>${bricka(h.nr, brickTyp, true)}
    <div class="namn"><b>${esc(h.namn)} ${tagg}</b>${extra}
      <div class="stapel"><span style="width:${Math.min(100, Math.round(h.p * 250))}%"></span></div>
      <div class="mot">${plus}${minus}</div>${nyhetsRader(h, detalj)}</div>
    <div class="hoger"><span class="oddsrad">${oddsPil(h)}<b>${h.odds ? decimal(h.odds) : "–"}</b></span>${oddsFran(h)}<span>chans ${pct(h.p)}</span><span>folket ${pct(h.a)}</span></div></div>`;
}

function ritaForslag(s) {
  const saknas = !!D.marknadSaknas;
  for (const id of ["kupongkort", "siffror", "vk"]) document.getElementById(id).hidden = saknas;
  document.getElementById("ejoppnat").hidden = !saknas;
  const kol = s.valda.map((v, i) => {
    const avd = D.avd[i], sig = avd.signal || {};
    const brickor = sortera(v).map(nr => `<button type="button" class="brickknapp" data-avd="${i + 1}" data-nr="${nr}" aria-label="Avdelning ${i + 1}, häst ${nr}">` +
      bricka(nr, v.length === 1 ? "spik" : (sig.typ === "SKRÄLLCHANS" && sig.skrall_nr === nr ? "skrall" : "")) + "</button>").join("");
    return `<div class="kol"><span class="avdnr">A${i + 1}</span>${brickor}</div>`;
  }).join("");
  document.getElementById("kupong").innerHTML = kol;
  for (const b of document.querySelectorAll("#kupong .brickknapp")) {
    b.addEventListener("click", () => visaHast(Number(b.dataset.avd), Number(b.dataset.nr)));
  }
  document.getElementById("kupongpris").innerHTML = `<b>${krHel(s.kostnad)}</b> <span class="svag">· ${s.rader.toLocaleString("sv-SE")} rader av max ${Math.floor(insats / D.radpris + 1e-9).toLocaleString("sv-SE")}</span>`;
  const spar = insats - s.kostnad;
  document.getElementById("sparat").textContent = (spar >= Math.max(5, insats * 0.12) && niva !== "saker")
    ? `${kr(spar)} av insatsen används inte – fler hästar hade sänkt värdet.` : "";
  document.getElementById("p7").textContent = pct(s.pAlla, 2);
  document.getElementById("p6").textContent = pct(s.p6, 1);
  document.getElementById("p5").textContent = pct(s.p5, 1);
  document.getElementById("vk").textContent = s.vardekvot
    ? `Värdekvot ${decimal(s.vardekvot)} – över 1 betyder bättre chans än folkets spel antyder, alltså högre utdelning när det sitter.` : "";

  const lista = D.avd.map((avd, i) => {
    const v = s.valda[i];
    avd._antal = v.length;
    const sig = avd.signal || {};
    const oppen = oppenAvd === i + 1;
    let tagg = "";
    if (D.marknadSaknas) tagg = "";
    else if (v.length === 1) tagg = '<span class="tagg spik">SPIK</span>';
    else if (sig.typ === "SKRÄLLCHANS") tagg = '<span class="tagg skrall">SKRÄLL</span>';
    else if (sig.typ === "SPELA SÄKERT") tagg = '<span class="tagg sakert">SÄKERT</span>';
    const info = [avd.bana, avd.distans ? avd.distans + " m" : "", avd.startmetod].filter(Boolean).join(" · ");
    let kropp = "";
    if (oppen) {
      const sigKlass = sig.typ === "SKRÄLLCHANS" ? "skrall" : sig.typ === "SPELA SÄKERT" ? "sakert" : "";
      kropp = `<div class="oppen">${sig.text ? `<div class="sigtext ${sigKlass}">${esc(sig.text)}</div>` : ""}
        <ul class="info">${avd.info.map(t => `<li>${esc(t)}</li>`).join("")}<li>Reserver: ${s.reserver[i].join(", ") || "–"}</li></ul>
        ${avd.hastar.map(h => hastRad(h, v.includes(h.nr), avd, false)).join("")}</div>`;
    }
    return `<div class="avd"><button type="button" data-avd="${i + 1}" aria-expanded="${oppen}">
      <span class="nr">Avd ${i + 1}</span>
      <span class="mitt"><span class="rad">${D.marknadSaknas ? avd.hastar.length + " startande" : sortera(v).join(" · ")}</span><span class="svag">${esc(info)}</span></span>
      ${tagg}<span class="pil" aria-hidden="true">${oppen ? "▴" : "▾"}</span></button>${kropp}</div>`;
  }).join("");
  document.getElementById("avdelningar").innerHTML = lista;
  for (const b of document.querySelectorAll("#avdelningar button[data-avd]")) {
    b.addEventListener("click", () => {
      const n = Number(b.dataset.avd);
      oppenAvd = oppenAvd === n ? 0 : n;
      ritaForslag(bygg(insats, niva));
      hojd();
    });
  }
}

// Tryck på en bricka i kupongen: fäll ut avdelningen och visa hästen
function visaHast(avdNr, nr) {
  oppenAvd = avdNr;
  ritaForslag(bygg(insats, niva));
  hojd();
  const el = document.getElementById(`hast-${avdNr}-${nr}`);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.remove("blink");
  void el.offsetWidth;
  el.classList.add("blink");
}

function ritaHastar(s) {
  document.getElementById("hastlista").innerHTML = D.avd.map((avd, i) => {
    avd._antal = s.valda[i].length;
    const info = [avd.bana, avd.distans ? avd.distans + " m" : "", avd.startmetod].filter(Boolean).join(" · ");
    return `<section class="kort hastavd"><h3>Avd ${i + 1}</h3><div class="svag">${esc(info)}</div>
      ${avd.hastar.map(h => hastRad(h, s.valda[i].includes(h.nr), avd, true)).join("")}</section>`;
  }).join("");
}

function narmasteInsats() {
  const val = D.historikInsatser.filter(x => x <= insats);
  return val.length ? val[val.length - 1] : D.historikInsatser[0];
}

function ritaHistorik() {
  const rot = document.getElementById("historiklista");
  if (!D.omgangar.length) {
    rot.innerHTML = '<div class="kort tom">Här visas hur förslagen hade gått, så snart den första omgången är rättad.</div>';
    return;
  }
  const ins = narmasteInsats();
  const namn = { saker: "Säker", standard: "Standard", hog: "Hög risk" };
  const tot = Object.keys(namn).map(n => {
    let insatt = 0, vunnet = 0, ratt = 0, antal = 0, saknas = false;
    for (const o of D.omgangar) {
      const c = o.grid[n] && o.grid[n][String(ins)];
      if (!c) continue;
      insatt += c.kostnad; ratt += c.ratt; antal += 1;
      if (c.vinst == null) saknas = true; else vunnet += c.vinst;
    }
    const netto = vunnet - insatt;
    return `<div><span class="svag">${namn[n]}</span><b class="${netto >= 0 ? "plus" : ""}">${saknas ? "–" : (netto >= 0 ? "+" : "−") + krHel(Math.abs(netto))}</b>
      <span class="svag">insatt ${krHel(insatt)} · vunnet ${saknas ? "–" : krHel(vunnet)}</span><span class="svag">snitt ${antal ? decimal(ratt / antal, 1) : "–"} rätt</span></div>`;
  }).join("");
  const kolumner = [100, 200, 500];
  const kort = D.omgangar.map(o => {
    const u = o.utdelning;
    const utd = u ? ["7", "6", "5"].filter(k => u[k] != null).map(k => `${k} rätt ${krHel(u[k])}`).join(" · ") : "";
    const rader = Object.keys(namn).map(n => `<tr><th scope="row">${namn[n]}</th>${kolumner.map(k => {
      const c = o.grid[n] && o.grid[n][String(k)];
      if (!c) return "<td>–</td>";
      return c.vinst ? `<td class="vinst">${c.ratt} rätt<small>+${krHel(c.vinst)}</small></td>` : `<td>${c.ratt} rätt<small>–</small></td>`;
    }).join("")}</tr>`).join("");
    return `<section class="kort"><div class="radhuvud"><h2>${esc(o.bana)}</h2><span class="svag">${esc(o.datum)}</span></div>
      <div class="svag" style="margin-top:4px">Rätt rad <b style="color:var(--text);letter-spacing:.03em">${o.ratt_rad.join(" · ")}</b></div>
      ${utd ? `<div class="svag">Utdelning per rad: ${utd}</div>` : ""}
      <table class="tabell"><thead><tr><th scope="col">Nivå</th>${kolumner.map(k => `<th scope="col">${k} kr</th>`).join("")}</tr></thead><tbody>${rader}</tbody></table></section>`;
  }).join("");
  rot.innerHTML = `<section class="kort"><h2>Totalt, ${krHel(ins)} per omgång</h2>
    <div class="svag" style="margin-top:2px">${D.omgangar.length} rättade omgångar${ins !== insats ? ` · närmaste beräknade insats under ${krHel(insats)}` : ""}</div>
    <div class="totalt">${tot}</div></section>${kort}`;
}

function rita() {
  const s = bygg(insats, niva);
  document.getElementById("pris").innerHTML = D.marknadSaknas ? `–<span>ej öppnat</span>`
    : `${krHel(s.kostnad)}<span>${s.rader.toLocaleString("sv-SE")} rader</span>`;
  for (const b of document.querySelectorAll("#nivaer button")) b.classList.toggle("aktiv", b.dataset.niva === niva);
  for (const b of document.querySelectorAll("#flikknappar button")) {
    b.classList.toggle("aktiv", b.dataset.flik === flik);
    b.setAttribute("aria-selected", b.dataset.flik === flik);
  }
  for (const id of ["forslag", "hastar", "historik"]) document.getElementById("flik-" + id).hidden = id !== flik;
  if (flik === "forslag") ritaForslag(s);
  else if (flik === "hastar") ritaHastar(s);
  else ritaHistorik();
  hojd();
}

(function init() {
  const sel = document.getElementById("insats");
  const egen = document.getElementById("egen");
  const egenRad = document.getElementById("egenrad");
  for (const v of D.insatser) sel.add(new Option(`${v.toLocaleString("sv-SE")} kr`, v));
  sel.add(new Option("Eget belopp …", "egen"));
  const arEgen = !D.insatser.includes(insats);
  sel.value = arEgen ? "egen" : String(insats);
  egenRad.hidden = !arEgen;
  egen.value = insats;
  egen.max = D.maxInsats;
  sel.addEventListener("change", () => {
    if (sel.value === "egen") { egenRad.hidden = false; egen.focus(); hojd(); return; }
    egenRad.hidden = true; insats = Number(sel.value); egen.value = insats;
    lagra.skriv("insats", insats); rita();
  });
  egen.addEventListener("input", () => {
    const v = Number(egen.value);
    if (!Number.isFinite(v) || v < D.radpris) return;
    insats = Math.min(v, D.maxInsats); lagra.skriv("insats", insats); rita();
  });
  const knappar = document.getElementById("nivaer");
  for (const [k, v] of Object.entries(D.nivaer)) {
    const b = document.createElement("button");
    b.type = "button"; b.dataset.niva = k;
    b.innerHTML = esc(v[2]) + (k === D.rekommenderad ? '<span class="rek">★ rekommenderas</span>' : "");
    b.addEventListener("click", () => { niva = k; lagra.skriv("niva", k); rita(); });
    knappar.appendChild(b);
  }
  for (const b of document.querySelectorAll("#flikknappar button")) {
    b.addEventListener("click", () => { flik = b.dataset.flik; lagra.skriv("flik", flik); rita(); window.scrollTo(0, 0); });
  }
  document.getElementById("rektext").textContent = D.rekText;
  document.getElementById("rektext").hidden = !D.rekText || D.marknadSaknas;
  document.getElementById("meta").innerHTML = [D.vader, D.historik].filter(Boolean).map(esc).join("<br>");
  document.getElementById("tidinfo").textContent =
    `Analys ${D.skapad.slice(11)}` + (D.spelstopp ? ` · lämna in före ${D.spelstopp}` : "");
  document.getElementById("omgnyheter").hidden = !(D.nyheter || []).length;
  document.getElementById("omgnyhetslista").innerHTML = (D.nyheter || []).map(nyhet).join("");
  rita();
  nedrakning();
  setInterval(nedrakning, 30000);
  window.addEventListener("resize", hojd);
})();
"""

JS_KARNA = r"""
const D = JSON.parse(document.getElementById("data").textContent);
const lagra = {
  las(k, s) { try { const v = localStorage.getItem("v75_" + k); return v === null ? s : v; } catch (e) { return s; } },
  skriv(k, v) { try { localStorage.setItem("v75_" + k, v); } catch (e) {} }
};
const rimlig = (x, lo, hi, std) => (Number.isFinite(x) && x >= lo && x <= hi) ? x : std;
let insats = rimlig(Number(lagra.las("insats", D.insats)), 1, D.maxInsats, D.insats);
let andelar = Math.round(rimlig(Number(lagra.las("andelar", 1)), 1, 100, 1));
let niva = lagra.las("niva", D.rekommenderad);
if (!D.nivaer[niva]) niva = D.rekommenderad;

const pct = (x, d = 0) => x == null ? "-" : (x * 100).toFixed(d).replace(".", ",") + " %";
const kr = x => x.toFixed(2).replace(".", ",") + " kr";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

function rangordna(hastar, lut) {
  const nyckel = h => (lut && h.a && h.a > 0.005) ? h.p * Math.pow(h.p / h.a, lut) : h.p;
  return [...hastar].sort((x, y) => nyckel(y) - nyckel(x));
}

// Samma regel som spikkrav() i system.py
function spikkrav(niva) {
  const krav = D.avd.map(() => 1);
  if (niva === "saker") return krav;
  const stora = []; let behall = -1, bastP = -1;
  D.avd.forEach((avd, i) => {
    let fav = null;
    for (const h of avd.hastar) if (!fav || (h.a || 0) > (fav.a || 0)) fav = h;
    if (!fav || (fav.a || 0) < D.storfavorit) return;
    stora.push(i);
    if (fav.p > bastP) { bastP = fav.p; behall = i; }
  });
  for (const i of stora) if (niva !== "standard" || i !== behall) krav[i] = 2;
  return krav;
}

function bygg(insats, niva) {
  const [lut0, beta0] = D.nivaer[niva];
  const tak = Math.max(1, Math.floor(insats / D.radpris + 1e-9));
  const listor = [], mal = [];
  let minsta = [];
  for (const avd of D.avd) {
    const typ = avd.signal.typ || "";
    let lut = lut0, beta = beta0;
    if (niva !== "saker" && typ === "SKRÄLLCHANS") { lut += 0.25; beta += 0.15; }
    else if (typ === "SPELA SÄKERT") { lut = 0; beta *= 0.5; }
    const lst = rangordna(avd.hastar, lut);
    const harAndel = lst.every(h => h.a != null) && lst.reduce((s, h) => s + h.a, 0) > 0;
    let tack = 0, folk = 0; const v = [];
    for (const h of lst) {
      tack += h.p; folk += (h.a || 0);
      const t = Math.min(tack, 0.999999);
      let x = Math.log(t);
      if (beta && harAndel && folk > 0) x += beta * Math.log(Math.min(t / Math.min(folk, 1), 50));
      v.push(x);
    }
    listor.push(lst); mal.push(v);
    let mn = 1;
    if (niva !== "saker" && typ === "SKRÄLLCHANS" && avd.signal.skrall_nr != null) {
      const pos = lst.findIndex(h => h.nr === avd.signal.skrall_nr);
      if (pos >= 0) mn = Math.max(2, pos + 1);
    }
    minsta.push(Math.min(mn, lst.length));
  }
  const krav = spikkrav(niva).map((m, i) => Math.min(m, listor[i].length));
  while (krav.reduce((a, b) => a * b, 1) > tak) {   // ryms inte kraven: släpp där favoriten är starkast
    let bort = -1, bastP = -1;
    krav.forEach((m, i) => {
      const p = Math.max(...listor[i].map(h => h.p));
      if (m > 1 && p > bastP) { bastP = p; bort = i; }
    });
    krav[bort]--;
  }
  minsta = minsta.map((m, i) => Math.max(m, krav[i]));
  // Ryms inte alla skrällar: släpp kravet för loppet med lägst skrällchans, ett i taget
  while (minsta.reduce((a, b) => a * b, 1) > tak) {
    let svagast = -1;
    minsta.forEach((m, i) => {
      if (m <= krav[i]) return;
      const c = D.avd[i].signal.skrall_chans || 0, cs = svagast < 0 ? Infinity : (D.avd[svagast].signal.skrall_chans || 0);
      if (svagast < 0 || c < cs || (c === cs && m > minsta[svagast])) svagast = i;
    });
    minsta[svagast] = krav[svagast];
  }
  const k = listor.length;
  const maxRest = new Array(k + 1).fill(0);
  for (let i = k - 1; i >= 0; i--) maxRest[i] = maxRest[i + 1] + Math.max(...mal[i].slice(minsta[i] - 1));
  let bastaV = -1e18, bastaAntal = null; const val = [];
  (function dfs(i, prod, summa) {
    if (summa + maxRest[i] <= bastaV) return;
    if (i === k) { bastaV = summa; bastaAntal = [...val]; return; }
    for (let n = Math.min(mal[i].length, Math.floor(tak / prod)); n >= minsta[i]; n--) {
      val.push(n); dfs(i + 1, prod * n, summa + mal[i][n - 1]); val.pop();
    }
  })(0, 1, 0);
  const valda = listor.map((l, i) => l.slice(0, bastaAntal[i]));
  const reserver = listor.map((l, i) => l.slice(bastaAntal[i], bastaAntal[i] + 2).map(h => h.nr));
  const tackning = valda.map(v => v.reduce((s, h) => s + h.p, 0));
  const harFolk = listor.every(l => l.some(h => h.a));
  const folk = valda.map(v => v.reduce((s, h) => s + (h.a || 0), 0));
  let ford = [1];
  for (const p of tackning) {
    const ny = new Array(ford.length + 1).fill(0);
    ford.forEach((v, j) => { ny[j] += v * (1 - p); ny[j + 1] += v * p; });
    ford = ny;
  }
  const minst = r => ford.slice(r).reduce((a, b) => a + b, 0);
  const rader = bastaAntal.reduce((a, b) => a * b, 1);
  const pAlla = tackning.reduce((a, b) => a * b, 1);
  const pFolk = harFolk ? folk.reduce((a, b) => a * b, 1) : null;
  return { valda: valda.map(v => v.map(h => h.nr)), reserver, rader, kostnad: Math.round(rader * D.radpris * 100) / 100,
           pAlla, p6: minst(k - 1), p5: minst(k - 2), vardekvot: pFolk ? pAlla / pFolk : null };
}

"""

JS = JS_KARNA + JS_UI


def html_rapport(omg, system, analys, sammanfattningar, meta=None):
    meta = meta or {}
    data = json.dumps(_data(omg, analys, sammanfattningar, meta), ensure_ascii=False, default=str)
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    k = len(analys)
    return f"""<!DOCTYPE html>
<html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<title>{_e(omg['spelform'])} {_e(omg['datum'])} – förslag</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
<style>{CSS}</style></head>
<body><main>
<header class="topp">
  <div class="svag">{_e(omg['spelform'])}-förslag</div>
  <h1>{_e(omg['bana'])}</h1>
  <div class="svag">{_e(omg['datum'])}{(' · spelstopp ' + _e(meta.get('spelstopp'))) if meta.get('spelstopp') else ''}</div>
  <div class="nedrakning" id="nedrakning" hidden></div>
  <div class="kontroller">
    <label for="insats">INSATS<select id="insats"></select></label>
    <label id="egenrad" for="egen" hidden>EGET BELOPP (KR)<input id="egen" type="number" inputmode="decimal" min="1" step="1"></label>
  </div>
  <div class="segment" id="nivaer" role="group" aria-label="Nivå"></div>
  <div class="ruta" id="rektext" hidden></div>
</header>
<nav class="flikar" aria-label="Vy">
  <div class="segment" id="flikknappar" role="tablist">
    <button type="button" role="tab" data-flik="forslag">Förslag</button>
    <button type="button" role="tab" data-flik="hastar">Hästar</button>
    <button type="button" role="tab" data-flik="historik">Historik</button>
  </div>
  <div class="pris" id="pris">{system['kostnad']:.0f} kr<span>{system['rader']} rader</span></div>
</nav>

<section id="flik-forslag" class="inneh">
  <div class="kort oppnar" id="ejoppnat" hidden>
    <h2>Spelet har inte öppnat än</h2>
    <p class="svag" style="margin:6px 0 0;font-size:13px">Startlistan är klar, men det finns inga odds eller spelprocent ännu. Därför finns inget förslag – alla hästar skulle räknas som lika. Förslaget uppdateras automatiskt när spelet öppnar. Under ser du startlistan.</p>
  </div>
  <div class="kort" id="kupongkort">
    <div class="radhuvud"><h2>Din kupong</h2><span class="svag" id="tidinfo"></span></div>
    <div class="kupong" id="kupong">{''.join(f'<div class="kol"><span class="avdnr">A{i + 1}</span>' + ''.join(f'<span class="bricka">{n}</span>' for n in sorted(v)) + '</div>' for i, v in enumerate(system['valda']))}</div>
    <div class="forklaring"><span><i style="background:var(--acc)"></i>Spik</span><span><i style="border:2px solid var(--skrall)"></i>Skräll</span><span><i style="background:var(--text)"></i>Vald</span></div>
    <div class="kupongfot"><div id="kupongpris"><b>{system['kostnad']:.0f} kr</b></div></div>
    <div class="svag" id="sparat" style="margin-top:6px"></div>
  </div>
  <div class="siffror" id="siffror">
    <div><b id="p7">{_pct(system['p_alla_ratt'], 2)}</b><span class="svag">{k} rätt</span></div>
    <div><b id="p6">{_pct(system['p_minst'].get(k - 1), 1)}</b><span class="svag">minst {k - 1}</span></div>
    <div><b id="p5">{_pct(system['p_minst'].get(k - 2), 1)}</b><span class="svag">minst {k - 2}</span></div>
  </div>
  <div class="svag" id="vk"></div>
  <div class="svag" id="meta"></div>
  <div class="kort" id="omgnyheter" hidden><h2>Nyheter om omgången</h2><div id="omgnyhetslista" style="display:flex;flex-direction:column;gap:6px;margin-top:8px"></div></div>
  <div id="avdelningar" style="display:flex;flex-direction:column;gap:8px"></div>
</section>
<section id="flik-hastar" class="inneh" hidden><div id="hastlista" style="display:flex;flex-direction:column;gap:12px"></div></section>
<section id="flik-historik" class="inneh" hidden><div id="historiklista" style="display:flex;flex-direction:column;gap:12px"></div></section>

<footer>Odds = vinnaroddsen. Chans = vinstchans enligt oddsen, justerad med historiken från liknande lopp; form, tider, kusk m.m. och nyheter (📰) visas som information.
Folket = andel av {_e(omg['spelform'])}-spelet. SKRÄLL = stor chans att en lågt spelad häst vinner – systemet garderar med den som har bäst värde.
Historiken räknar om varje rättad omgång för alla nivåer och insatser med ATG:s utdelning. Statistik, inga garantier. Spela med pengar du har råd att förlora – stödlinjen.se.</footer>
</main>
<script type="application/json" id="data">{data}</script>
<script>{JS}</script>
</body></html>"""
