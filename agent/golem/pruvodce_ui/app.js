"use strict";

const TOKEN = document.querySelector('meta[name="golem-token"]').content;
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

const KROKY = [
  { id: "k0", nazev: "Úvod" },
  { id: "k1", nazev: "Stav AI" },
  { id: "k2", nazev: "AI nástroje" },
  { id: "k3", nazev: "Ovládání" },
  { id: "k4", nazev: "Bezpečnost" },
  { id: "k5", nazev: "Hotovo" },
];
const state = { krok: 0, stav: null, videno: new Set([0]), poll: null };

async function api(path, body) {
  const opts = { headers: { "X-Golem-Token": TOKEN } };
  if (body !== undefined) { opts.method = "POST"; opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error("Chyba " + r.status);
  return r.json();
}

// --- navigace -------------------------------------------------------------------------------------
function vykresliKroky() {
  const ol = $("kroky");
  ol.textContent = "";
  KROKY.forEach((k, i) => {
    const li = el("li");
    const b = el("button");
    b.type = "button";
    if (i === state.krok) b.setAttribute("aria-current", "step");
    if (state.videno.has(i) && i < state.krok) b.classList.add("hotovo");
    b.append(el("span", "cislo", String(i + 1).padStart(2, "0")), el("span", "nazev", k.nazev));
    b.onclick = () => jit(i);
    li.append(b);
    ol.append(li);
  });
}

function jit(i) {
  state.krok = Math.max(0, Math.min(KROKY.length - 1, i));
  state.videno.add(state.krok);
  KROKY.forEach((k, n) => { $(k.id).hidden = n !== state.krok; });
  vykresliKroky();
  $("obsah").scrollTop = 0;
  $("obsah").focus({ preventScroll: true });
  if (state.stav) vykresli();
}

document.querySelectorAll("[data-dal]").forEach((b) => (b.onclick = () => jit(state.krok + 1)));
document.querySelectorAll("[data-zpet]").forEach((b) => (b.onclick = () => jit(state.krok - 1)));
document.querySelectorAll("[data-kam]").forEach((b) => (b.onclick = () => api("/api/nastaveni", { kam: b.dataset.kam }).catch(() => {})));
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return;
  if (e.key === "ArrowRight") jit(state.krok + 1);
  if (e.key === "ArrowLeft") jit(state.krok - 1);
});

async function ukoncit(dokonceno) {
  try { await api("/api/hotovo", { dokonceno }); } catch (e) { /* server už skončil */ }
  document.body.textContent = "Průvodce je zavřený. Můžeš zavřít i toto okno.";
  setTimeout(() => window.close(), 300);
}
$("preskocit").onclick = () => ukoncit(false);
$("zavrit").onclick = () => ukoncit(true);
const spustitGolema = () => api("/api/spustit-golema", {}).catch(() => {});
$("spustit").onclick = spustitGolema;
$("spustit2").onclick = async () => { await spustitGolema(); ukoncit(true); };

// --- krok 1: stav AI ------------------------------------------------------------------------------
function vykresliStav() {
  const s = state.stav;
  const b = $("banner");
  b.className = "banner " + (s.pripraven ? "ready" : "varovani");
  b.textContent = "";
  b.append(el("b", null, s.pripraven ? "Golem je připraven" : "Golem zatím běží v omezeném režimu"),
    el("span", null, s.pripraven
      ? `Jazykový model ${s.model_aktivni} běží lokálně. Můžeš ho hned vyzkoušet.`
      : "Jazykový model teď není dostupný. Počítač funguje normálně, jen AI zatím odpovídat nemůže. Víc je u položek níže."));
  const ul = $("kontroly");
  ul.textContent = "";
  s.kontroly.forEach((k) => {
    const li = el("li");
    const z = el("span", "znak " + (k.ok ? "ok" : "ne"), k.ok ? "✓" : "!");
    z.setAttribute("aria-label", k.ok ? "v pořádku" : "problém");
    li.append(z, el("span", null, k.nazev), el("span", "stav", k.text));
    ul.append(li);
  });
  const h = s.hardware;
  const lv = s.urovne.find((x) => x.id === h.doporucena_uroven);
  const cs = (x) => String(x).replace(".", ",");
  $("hw").textContent = `Tento počítač: ${cs(h.ram_gb)} GB paměti` + (h.vram_gb ? `, grafika ${h.gpu || ""} (${cs(h.vram_gb)} GB)` : ", bez výkonné grafiky") +
    `. Doporučená velikost modelu: ${lv ? lv.nazev : h.doporucena_uroven}.`;
}

$("zeptat").onclick = async () => {
  const btn = $("zeptat"), out = $("odpoved");
  btn.disabled = true;
  out.hidden = false;
  out.textContent = "Golem přemýšlí…";
  try {
    const r = await api("/api/vyzkouset", { otazka: $("otazka").value });
    out.textContent = "";
    if (r.ok) {
      out.append(document.createTextNode(r.odpoved || "(prázdná odpověď)"), el("span", "meta", `${r.model} · odpověď za ${String(r.sekund).replace(".", ",")} s`));
    } else {
      out.textContent = "Nepodařilo se: " + (r.chyba || "neznámá chyba");
    }
  } catch (e) {
    out.textContent = "Nepodařilo se spojit s průvodcem: " + e.message;
  }
  btn.disabled = false;
};
$("otazka").addEventListener("keydown", (e) => { if (e.key === "Enter") $("zeptat").click(); });

// --- krok 2: nástroje a modely ---------------------------------------------------------------------
function vykresliNastroje() {
  const m = $("nastroje");
  m.textContent = "";
  state.stav.nastroje.forEach((n) => {
    const p = el("div", "panel");
    p.append(el("h3", null, n.nazev), el("p", null, n.umi), el("p", "drobne", n.pravidlo));
    m.append(p);
  });
}

function gb(x) { return String(x).replace(".", ",") + " GB"; }

function pruh(job) {
  const w = el("div", "stahovani");
  const bar = el("div", "pruh" + (job.stav === "chyba" ? " chyba" : ""));
  const i = el("i"); i.style.width = (job.procent || 0) + "%";
  bar.append(i);
  w.append(bar, el("p", "drobne", job.text || ""));
  return w;
}

function vykresliModely() {
  const s = state.stav;
  const sit = $("sit");
  sit.hidden = s.online;
  sit.className = "banner mala varovani";
  sit.textContent = "Nejsi připojený k internetu, stahování teď nepůjde. Vestavěný model funguje i bez něj.";
  const box = $("modely");
  box.textContent = "";
  s.urovne.forEach((u) => {
    const id = "model:" + u.id, job = s.stahovani[id];
    const c = el("div", "model" + (u.aktivni ? " aktivni" : ""));
    const h = el("h4", null, `${u.nazev} · ${u.model}`);
    if (u.vestaveny) h.append(el("span", "stitek pozitivni", "vestavěný"));
    if (u.doporuceny) h.append(el("span", "stitek doporuceny", "doporučený pro tento počítač"));
    if (u.aktivni) h.append(el("span", "stitek pozitivni", "používá se"));
    c.append(h, el("p", null, `${u.popis} Velikost ${gb(u.velikost_gb)}, doporučená paměť ${u.ram_gb} GB.`));
    const strana = el("div", "strana");
    if (job && job.stav === "bezi") {
      strana.append(el("span", "stitek", "stahuji…"));
    } else if (u.nainstalovan) {
      if (!u.aktivni) {
        const b = el("button", "btn sec", "Používat tento model");
        b.onclick = async () => { b.disabled = true; await api("/api/pouzit", { id }); obnovit(); };
        strana.append(b);
      }
    } else {
      const b = el("button", "btn", `Stáhnout (${gb(u.velikost_gb)})`);
      b.disabled = !s.online;
      b.onclick = async () => {
        b.disabled = true;
        const r = await api("/api/stahnout", { id });
        if (!r.ok) alert(r.chyba);
        obnovit();
      };
      strana.append(b);
    }
    c.append(strana);
    if (job && (job.stav === "bezi" || job.stav === "chyba")) c.append(pruh(job));
    if (job && job.stav === "hotovo" && !u.aktivni) c.append(el("p", "drobne", "Hotovo. Teď ho můžeš začít používat."));
    box.append(c);
  });
  const hl = $("hlas");
  hl.textContent = "";
  s.hlas.forEach((v) => {
    const id = "hlas:" + v.id, job = s.stahovani[id];
    const c = el("div", "model" + (v.aktivni ? " aktivni" : ""));
    const h = el("h4", null, v.nazev);
    if (v.aktivni) h.append(el("span", "stitek pozitivni", "používá se"));
    c.append(h, el("p", null, `${v.popis} Velikost ${v.velikost_mb} MB.`));
    const strana = el("div", "strana");
    if (job && job.stav === "bezi") strana.append(el("span", "stitek", "stahuji…"));
    else if (!v.nainstalovan) {
      const b = el("button", "btn", `Stáhnout (${v.velikost_mb} MB)`);
      b.disabled = !s.online;
      b.onclick = async () => { b.disabled = true; const r = await api("/api/stahnout", { id }); if (!r.ok) alert(r.chyba); obnovit(); };
      strana.append(b);
    } else strana.append(el("span", "stitek pozitivni", "nainstalováno"));
    c.append(strana);
    if (job && (job.stav === "bezi" || job.stav === "chyba")) c.append(pruh(job));
    hl.append(c);
  });
}

// --- krok 3 a 4 -----------------------------------------------------------------------------------
function vykresliOvladani() {
  const s = state.stav;
  const v = s.vstup || {};
  const chybi = [!v.klavesnice && "klávesnici", !v.mys && "myš"].filter(Boolean);
  const upoz = $("vstup");
  upoz.hidden = chybi.length === 0;
  upoz.textContent = chybi.length ? `Nevidím žádnou ${chybi.join(" ani ")}. Bluetooth zařízení je nutné napřed spárovat, a k tomu potřebuješ ovládání. Připoj USB ${chybi.join(" a ")}, nebo použij Magic Keyboard s kabelem.` : "";
  const mik = s.kontroly.find((k) => k.id === "mikrofon");
  $("mik").textContent = mik ? "Mikrofon: " + mik.text + "." : "";
  $("bt").textContent = s.bluetooth ? "Bluetooth adaptér v tomto počítači je nalezen." : "V tomto počítači jsem Bluetooth adaptér nenašel. Použij USB klávesnici a myš, nebo USB Bluetooth adaptér.";
}

function vykresliBezpecnost() {
  const s = state.stav;
  const fakta = [
    [true, "AI běží jen na tomto počítači", "Jazykový model i hlas se spouštějí lokálně. Služba pro model poslouchá jen na adrese 127.0.0.1, ven z počítače nejde. Internet je potřeba jen ke stažení dalších modelů a programů, když to sám chceš."],
    [s.firewall === null ? null : s.firewall, s.firewall === false ? "Firewall je vypnutý" : "Firewall je zapnutý", "Počítač nepřijímá spojení zvenčí. Žádná služba není vystavená do sítě."],
    [true, "Změny v systému jen s tvým souhlasem", "Čtení a prohlížení si Golem dělá sám. Cokoli, co něco mění (instalace, mazání, restart služby), ti nejdřív ukáže a počká na potvrzení. Soubory s hesly a klíči nečte nikdy. Rozhoduje o tom pevný kód, ne model."],
    [true, "Každou změnu jde vrátit", "Systém je NixOS: každá změna vytvoří novou verzi a starší zůstanou. Při startu podrž mezerník a vyber předchozí verzi nebo záchranný režim bez AI."],
    [null, "Šifrování domovské složky zatím není", "Pokud někdo získá tvůj disk, mohl by přečíst tvoje soubory. Šifrování připravujeme. Do té doby disk chraň jako klíče od bytu."],
  ];
  const ul = $("fakta");
  ul.textContent = "";
  fakta.forEach(([ok, nadpis, text]) => {
    const li = el("li");
    const z = el("span", "znak " + (ok === true ? "ok" : ok === false ? "ne" : "cek"), ok === true ? "✓" : ok === false ? "!" : "i");
    z.setAttribute("aria-hidden", "true");
    const d = el("div");
    d.append(el("h3", null, nadpis), el("p", null, text));
    li.append(z, d);
    ul.append(li);
  });
}

// --- cyklus -----------------------------------------------------------------------------------------
function vykresli() {
  const s = state.stav;
  if (state.krok === 1) vykresliStav();
  if (state.krok === 2) { vykresliNastroje(); vykresliModely(); }
  if (state.krok === 3) vykresliOvladani();
  if (state.krok === 4) vykresliBezpecnost();
}

async function obnovit() {
  try {
    state.stav = await api("/api/stav");
    vykresli();
  } catch (e) { /* server může být právě ukončený */ }
}

function bezi() {
  const j = state.stav && state.stav.stahovani;
  return j && Object.values(j).some((x) => x.stav === "bezi");
}

vykresliKroky();
obnovit();
setInterval(() => { if (bezi() || state.krok === 1) obnovit(); }, 1500);
setInterval(() => api("/api/ping").catch(() => {}), 15000);
