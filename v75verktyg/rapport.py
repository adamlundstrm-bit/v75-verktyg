"""Rapporter: text för terminalen och en interaktiv, mobilvänlig HTML-sida.

HTML-sidan bäddar in analysen och räknar om systemet i webbläsaren när man byter
insats (rullista) eller nivå (Säker / Standard / Hög risk). Algoritmen är densamma
som i system.py.
"""
import datetime as dt
import html
import json

from . import config
from .system import NIVAER, SAKERT_FAVORIT, systemrad

INSATSER = [10, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000]
MAX_INSATS = 10000


def _pct(x, dec=0):
    return "-" if x is None else f"{x * 100:.{dec}f} %".replace(".", ",")


def _e(t):
    return html.escape(str(t if t is not None else ""))


def text_rapport(omg, system, analys, sammanfattningar, meta=None):
    meta = meta or {}
    signaler = meta.get("signaler") or [None] * len(analys)
    rader = [
        f"{omg['spelform']} {omg['datum']} – {omg['bana']}",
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
                "plus": h["motivering"]["plus"], "minus": h["motivering"]["minus"],
            } for h in hastar],
        })
    return {
        "spelform": omg["spelform"], "datum": omg["datum"], "bana": omg["bana"],
        "radpris": config.RADPRIS, "insats": config.BUDGET, "insatser": INSATSER, "maxInsats": MAX_INSATS,
        "nivaer": {k: list(v) for k, v in NIVAER.items()},
        "rekommenderad": meta.get("rek_niva", "standard"), "rekText": meta.get("rekommendation", ""),
        "vader": meta.get("vader_text", ""), "historik": meta.get("historik_text", ""),
        "sakertFavorit": SAKERT_FAVORIT,
        "skapad": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "avd": avd,
    }


CSS = """
:root{--bg:#f6f5f2;--kort:#fff;--text:#1d1d1f;--svag:#6b6b70;--linje:#e4e2dc;--acc:#1f6f4a;--acc2:#e8f3ec;--varn:#b4541a;--varn2:#fbeee4}
@media (prefers-color-scheme:dark){:root{--bg:#121214;--kort:#1c1c1f;--text:#ececef;--svag:#9a9aa2;--linje:#2c2c31;--acc:#5cc28f;--acc2:#1d2e25;--varn:#f0a070;--varn2:#3a2519}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:720px;margin:0 auto;padding:16px 14px 40px}
h1{font-size:22px;margin:4px 0 2px}h2{font-size:17px;margin:0}.svag{color:var(--svag);font-size:13px}
.kort{background:var(--kort);border:1px solid var(--linje);border-radius:14px;padding:14px;margin:12px 0}
.kontroller{display:grid;gap:10px}
label.rubrik{font-size:12px;color:var(--svag);font-weight:600;display:block;margin-bottom:4px}
select,input[type=number]{width:100%;font:600 16px inherit;padding:10px;border-radius:10px;border:1px solid var(--linje);background:var(--bg);color:var(--text)}
.nivaer{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.nivaer button{font:600 14px inherit;padding:10px 4px;border-radius:10px;border:1px solid var(--linje);background:var(--bg);color:var(--text);cursor:pointer;position:relative}
.nivaer button.aktiv{background:var(--acc);border-color:var(--acc);color:var(--kort)}
.nivaer button .rek{display:block;font-size:10px;font-weight:500;opacity:.85}
.sys{font:600 18px/1.5 ui-monospace,Menlo,monospace;word-break:break-word;margin-top:12px}
.siffror{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}
.siffror div{background:var(--acc2);border-radius:10px;padding:8px;text-align:center}.siffror b{display:block;font-size:17px}
.rektext{margin-top:10px;font-size:13px;padding:8px 10px;border-radius:10px;background:var(--acc2)}
.avdhuvud{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.val{font:700 16px ui-monospace,Menlo,monospace;color:var(--acc)}
.signal{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.03em;padding:2px 8px;border-radius:999px;margin-left:6px;vertical-align:middle}
.signal.skrall{background:var(--varn2);color:var(--varn);border:1px solid var(--varn)}
.signal.sakert{background:var(--acc2);color:var(--acc);border:1px solid var(--acc)}
.sigtext{font-size:13px;margin-top:6px}.sigtext.skrall{color:var(--varn)}.sigtext.sakert{color:var(--acc)}
ul.info{margin:8px 0 4px;padding-left:18px;color:var(--svag);font-size:13px}
table{width:100%;border-collapse:collapse;margin-top:8px;font-size:14px}
td,th{padding:6px 4px;border-top:1px solid var(--linje);text-align:left;vertical-align:top}th{font-size:12px;color:var(--svag);font-weight:600}
td.n,th.n{text-align:right;white-space:nowrap}tr.vald td{background:var(--acc2)}
.nr{font-weight:700;width:26px}.mot{font-size:12px;color:var(--svag)}.minus{color:var(--varn)}
.tagg{display:inline-block;font-size:10px;font-weight:700;padding:1px 6px;border-radius:6px;background:var(--acc);color:var(--kort);margin-left:4px}
.tagg.skrall{background:var(--varn)}
details summary{cursor:pointer;color:var(--svag);font-size:13px;margin-top:6px}
footer{font-size:12px;color:var(--svag);margin-top:20px}
"""

JS = r"""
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
  // Ryms inte alla skrällar: släpp kravet för loppet med lägst skrällchans, ett i taget
  while (minsta.reduce((a, b) => a * b, 1) > tak) {
    let svagast = -1;
    minsta.forEach((m, i) => {
      if (m <= 1) return;
      const c = D.avd[i].signal.skrall_chans || 0, cs = svagast < 0 ? Infinity : (D.avd[svagast].signal.skrall_chans || 0);
      if (svagast < 0 || c < cs || (c === cs && m > minsta[svagast])) svagast = i;
    });
    minsta[svagast] = 1;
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

function hojd() {
  try { parent.postMessage({ v75hojd: document.documentElement.scrollHeight }, "*"); } catch (e) {}
}

function rita() {
  const s = bygg(insats, niva);
  document.getElementById("sys").textContent = s.valda.map(v => [...v].sort((a, b) => a - b).join("-")).join(" / ");
  const spar = insats - s.kostnad;
  document.getElementById("kostnad").innerHTML = `${s.rader} rader · <b>${kr(s.kostnad)}</b> av ${insats.toLocaleString("sv-SE")} kr` +
    (spar >= Math.max(5, insats * 0.12) && niva !== "saker" ? ` · ${kr(spar)} sparas (fler hästar hade sänkt värdet)` : "");
  const andelRuta = document.getElementById("andelinfo");
  if (andelar > 1) {
    const perAndel = Math.ceil(s.kostnad / andelar * 100) / 100;
    andelRuta.hidden = false;
    andelRuta.innerHTML = `<b>${andelar} andelar à ${kr(perAndel)}</b>` +
      ` (budget ${kr(insats / andelar)} per person)` +
      (perAndel * andelar > s.kostnad + 0.001 ? ` · ${kr(perAndel * andelar - s.kostnad)} över efter avrundning` : "") +
      `<br>Vid vinst delas utdelningen lika: varje andel får 1/${andelar}.`;
  } else {
    andelRuta.hidden = true;
  }
  document.getElementById("p7").textContent = pct(s.pAlla, 2);
  document.getElementById("p6").textContent = pct(s.p6, 1);
  document.getElementById("p5").textContent = pct(s.p5, 1);
  document.getElementById("vk").textContent = s.vardekvot
    ? `Värdekvot ${s.vardekvot.toFixed(2).replace(".", ",")} – över 1 betyder bättre chans än folkets spel antyder, dvs. högre utdelning när det sitter.` : "";
  for (const b of document.querySelectorAll(".nivaer button")) b.classList.toggle("aktiv", b.dataset.niva === niva);

  const ut = [];
  D.avd.forEach((avd, i) => {
    const valda = s.valda[i];
    const sig = avd.signal || {};
    const sigKlass = sig.typ === "SKRÄLLCHANS" ? "skrall" : sig.typ === "SPELA SÄKERT" ? "sakert" : "";
    const rader = avd.hastar.map(h => {
      const vald = valda.includes(h.nr);
      let tagg = "";
      if (vald && valda.length === 1) tagg = '<span class="tagg">SPIK</span>';
      else if (sig.skrall_nr === h.nr && sig.typ === "SKRÄLLCHANS") tagg = '<span class="tagg skrall">SKRÄLL</span>';
      else if (h.a && h.p / h.a >= 1.4 && h.p >= 0.06) tagg = '<span class="tagg">VÄRDE</span>';
      const plus = h.plus.map(t => `<div>+ ${esc(t)}</div>`).join("");
      const minus = h.minus.map(t => `<div class="minus">− ${esc(t)}</div>`).join("");
      const extra = [esc(h.kusk), h.spar ? "spår " + h.spar : "", h.distans ? h.distans + " m" : ""].filter(Boolean).join(" · ");
      return `<tr class="${vald ? "vald" : ""}"><td class="nr">${h.nr}</td>
        <td><b>${esc(h.namn)}</b>${tagg}<div class="mot">${extra}</div><div class="mot">${plus}${minus}</div></td>
        <td class="n">${pct(h.p)}</td><td class="n">${pct(h.a)}</td>
        <td class="n">${h.odds ? String(h.odds).replace(".", ",") : "-"}</td></tr>`;
    }).join("");
    ut.push(`<section class="kort">
      <div class="avdhuvud"><h2>Avd ${avd.nr}${sig.typ ? `<span class="signal ${sigKlass}">${esc(sig.typ)}</span>` : ""}</h2>
        <span class="val">${[...valda].sort((a, b) => a - b).join("-")}</span></div>
      <div class="svag">${esc(avd.bana)}${avd.distans ? " · " + avd.distans + " m" : ""}${avd.startmetod ? " · " + avd.startmetod : ""} · reserver ${s.reserver[i].join(", ") || "-"}</div>
      ${sig.text ? `<div class="sigtext ${sigKlass}">${esc(sig.text)}</div>` : ""}
      <ul class="info">${avd.info.map(t => `<li>${esc(t)}</li>`).join("")}</ul>
      <details ${i === 0 ? "open" : ""}><summary>Alla hästar och motivering</summary>
      <table><tr><th>#</th><th>Häst</th><th class="n">Chans</th><th class="n">Folket</th><th class="n">Odds</th></tr>${rader}</table></details>
    </section>`);
  });
  document.getElementById("avdelningar").innerHTML = ut.join("");
  for (const d of document.querySelectorAll("details")) d.addEventListener("toggle", hojd);
  hojd();
}

(function init() {
  document.getElementById("rubrik").textContent = `${D.bana} ${D.datum}`;
  document.getElementById("topp").textContent = `${D.spelform}-förslag · skapat ${D.skapad}`;
  const sel = document.getElementById("insats");
  const egen = document.getElementById("egen");
  const egenRad = document.getElementById("egenrad");
  for (const v of D.insatser) {
    const rader = Math.floor(v / D.radpris + 1e-9);
    sel.add(new Option(`${v.toLocaleString("sv-SE")} kr  (max ${rader.toLocaleString("sv-SE")} rader)`, v));
  }
  sel.add(new Option("Eget belopp …", "egen"));
  const arEgen = !D.insatser.includes(insats);
  sel.value = arEgen ? "egen" : String(insats);
  egenRad.hidden = !arEgen;
  egen.value = insats;
  egen.max = D.maxInsats;
  sel.addEventListener("change", () => {
    if (sel.value === "egen") { egenRad.hidden = false; egen.focus(); return; }
    egenRad.hidden = true; insats = Number(sel.value); egen.value = insats;
    lagra.skriv("insats", insats); rita();
  });
  egen.addEventListener("input", () => {
    const v = Number(egen.value);
    if (!Number.isFinite(v) || v < D.radpris) return;
    insats = Math.min(v, D.maxInsats); lagra.skriv("insats", insats); rita();
  });
  const and = document.getElementById("andelar");
  and.value = andelar;
  and.addEventListener("input", () => {
    const v = Math.round(Number(and.value));
    if (!Number.isFinite(v) || v < 1 || v > 100) return;
    andelar = v; lagra.skriv("andelar", v); rita();
  });
  const knappar = document.getElementById("nivaer");
  for (const [k, v] of Object.entries(D.nivaer)) {
    const b = document.createElement("button");
    b.type = "button"; b.dataset.niva = k;
    b.innerHTML = esc(v[2]) + (k === D.rekommenderad ? '<span class="rek">★ rekommenderas</span>' : '<span class="rek">&nbsp;</span>');
    b.addEventListener("click", () => { niva = k; lagra.skriv("niva", k); rita(); });
    knappar.appendChild(b);
  }
  document.getElementById("rektext").textContent = D.rekText;
  document.getElementById("rektext").hidden = !D.rekText;
  document.getElementById("meta").innerHTML = [D.vader, D.historik].filter(Boolean).map(esc).join("<br>");
  rita();
  window.addEventListener("resize", hojd);
})();
"""


def html_rapport(omg, system, analys, sammanfattningar, meta=None):
    meta = meta or {}
    data = json.dumps(_data(omg, analys, sammanfattningar, meta), ensure_ascii=False, default=str)
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    # Förvalt system skrivs också ut statiskt, så något syns även om JavaScript är avstängt
    return f"""<!DOCTYPE html>
<html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_e(omg['spelform'])} {_e(omg['datum'])} – förslag</title><style>{CSS}</style></head>
<body><main>
<div class="svag" id="topp">{_e(omg['spelform'])}-förslag</div>
<h1 id="rubrik">{_e(omg['bana'])} {_e(omg['datum'])}</h1>
<section class="kort">
  <div class="kontroller">
    <div><label class="rubrik" for="insats">Insats (hela systemet)</label><select id="insats"></select></div>
    <div id="egenrad" hidden><label class="rubrik" for="egen">Eget belopp (kr)</label><input id="egen" type="number" inputmode="decimal" min="1" step="1"></div>
    <div><label class="rubrik" for="andelar">Antal andelar (personer)</label><input id="andelar" type="number" inputmode="numeric" min="1" max="100" step="1" value="1"></div>
    <div><label class="rubrik">Nivå</label><div class="nivaer" id="nivaer"></div></div>
  </div>
  <div class="sys" id="sys">{_e(systemrad(system))}</div>
  <div class="rektext" id="andelinfo" hidden></div>
  <div class="svag" id="kostnad">{system['rader']} rader · <b>{system['kostnad']:.2f} kr</b></div>
  <div class="siffror">
    <div><b id="p7">{_pct(system['p_alla_ratt'], 2)}</b><span class="svag">{len(analys)} rätt</span></div>
    <div><b id="p6">{_pct(system['p_minst'].get(len(analys) - 1), 1)}</b><span class="svag">minst {len(analys) - 1} rätt</span></div>
    <div><b id="p5">{_pct(system['p_minst'].get(len(analys) - 2), 1)}</b><span class="svag">minst {len(analys) - 2} rätt</span></div>
  </div>
  <div class="svag" id="vk" style="margin-top:8px"></div>
  <div class="rektext" id="rektext" hidden></div>
  <div class="svag" id="meta" style="margin-top:8px"></div>
</section>
<div id="avdelningar"></div>
<footer>Chans = vinstchans enligt vinnaroddsen, justerad med historiken från liknande lopp. Form, tider, kusk m.m. visas som motivering.
Folket = andel av {_e(omg['spelform'])}-spelet. SKRÄLLCHANS = analysen ser stor chans att en lågt spelad häst vinner;
systemet tar då med den häst som har bäst värde. SPELA SÄKERT = låg skrällchans, favoriten bär.
Det här är statistik, inga garantier. Spela med pengar du har råd att förlora – stödlinjen.se.</footer>
</main>
<script type="application/json" id="data">{data}</script>
<script>{JS}</script>
</body></html>"""
