"use strict";

const TOKEN = document.querySelector('meta[name="golem-token"]').content;
const $ = (id) => document.getElementById(id);
const SCREENS = ["s-nacitani", "s-disk", "s-ucet", "s-potvrzeni", "s-prubeh", "s-hotovo", "s-chyba"];
const STEPS = { "s-disk": 1, "s-ucet": 2, "s-potvrzeni": 3 };

const state = { status: null, disks: [], disk: null, account: null, poll: null };

async function api(path, body) {
  const opts = { headers: { "X-Golem-Token": TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.chyba || `Chyba ${r.status}`);
  return data;
}

function show(id) {
  for (const s of SCREENS) $(s).hidden = s !== id;
  $("krok").textContent = STEPS[id] ? `Krok ${STEPS[id]} / 3` : "";
  const h = $(id).querySelector("h1");
  if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
  window.scrollTo(0, 0);
}

const gb = (n) => (n >= 1e12 ? (n / 1e12).toFixed(1).replace(".", ",") + " TB"
  : n >= 1e10 ? Math.round(n / 1e9) + " GB" : (n / 1e9).toFixed(1).replace(".", ",") + " GB");
const gbExact = (n) => (n / 1e9).toFixed(1).replace(".", ",") + " GB";

// --- načtení ---------------------------------------------------------------
// Patička: verze a číslo sestavení s datem, ať je vidět, jakou verzi aplikace uživatel opravdu spustil.
function showBuild(st) {
  const b = st.sestaveni || {};
  const parts = ["Golem Tvůrce " + st.verze_aplikace];
  if (b.commit) parts.push("sestavení " + b.commit);
  const d = b.cas ? new Date(b.cas) : null;
  if (d && !isNaN(d) && d.getFullYear() >= 2020) {
    parts.push(d.toLocaleString("cs-CZ", { day: "numeric", month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit" }));
  }
  $("patka").textContent = parts.join(" · ");
}

async function load() {
  show("s-nacitani");
  $("nacitani-akce").hidden = true;
  for (let i = 0; i < 40; i++) {
    try {
      const st = await api("/api/stav");
      state.status = st;
      showBuild(st);
      if (st.pracuji) { show("s-prubeh"); startPolling(); return; }
      if (st.manifest) { await toDisks(); return; }
      if (st.chyba_manifestu) {
        $("nacitani-text").textContent = st.chyba_manifestu;
        $("nacitani-akce").hidden = false;
        return;
      }
    } catch (e) {
      $("nacitani-text").textContent = "Golem Tvůrce neodpovídá. Je aplikace pořád spuštěná?";
      $("nacitani-akce").hidden = false;
      return;
    }
    await new Promise((r) => setTimeout(r, 500));
  }
}

$("znovu-nacist").onclick = async () => {
  $("nacitani-text").textContent = "Zkouším to znovu…";
  try { await api("/api/znovu-nacist"); } catch (e) {}
  load();
};

// --- disky -----------------------------------------------------------------
async function toDisks() {
  const m = state.status.manifest;
  $("info-verze").textContent =
    `Golem OS ${m.verze}${m.datum ? " z " + new Date(m.datum).toLocaleDateString("cs-CZ") : ""}. ` +
    `Disk musí mít aspoň ${gb(m.minimalni_velikost_disku)}, doporučuji 256 GB a víc.` +
    (m.zprava ? " " + m.zprava : "");
  show("s-disk");
  await refreshDisks();
}

async function refreshDisks() {
  const list = $("disky");
  list.innerHTML = "";
  try {
    state.disks = await api("/api/disky");
  } catch (e) {
    list.innerHTML = "";
    $("zadne-disky").textContent = e.message;
    $("zadne-disky").hidden = false;
    return;
  }
  const all = $("vse").checked;
  const min = state.status.manifest.minimalni_velikost_disku;
  const shown = state.disks.filter((d) => all || d.externi);
  $("zadne-disky").hidden = shown.length > 0;
  $("zadne-disky").textContent = "Nevidím žádný externí disk. Připoj SSD a klikni na Obnovit seznam.";
  for (const d of shown) {
    const li = document.createElement("li");
    let reason = "";
    if (d.systemovy) reason = "Systémový disk tohoto počítače – nelze použít.";
    else if (d.velikost < min) reason = `Příliš malý – potřeba aspoň ${gb(min)}.`;
    if (reason) li.className = "zakazany";
    const desc = [d.sbernice || "", d.externi ? "externí" : "vnitřní disk", reason].filter(Boolean).join(", ");
    li.innerHTML = `<label><input type="radio" name="disk"><span class="nazev"></span><span class="velikost"></span><span class="popis"></span></label>`;
    li.querySelector(".nazev").textContent = d.nazev || d.id;
    li.querySelector(".velikost").textContent = gb(d.velikost);
    li.querySelector(".popis").textContent = desc;
    const input = li.querySelector("input");
    input.disabled = !!reason;
    input.checked = state.disk && state.disk.id === d.id && !reason;
    li.classList.toggle("vybrany", input.checked);
    input.onchange = () => {
      state.disk = d;
      $("disk-dal").disabled = false;
      for (const x of list.children) x.classList.toggle("vybrany", x === li);
    };
    list.appendChild(li);
  }
  if (!shown.some((d) => state.disk && d.id === state.disk.id)) {
    state.disk = null;
  }
  $("disk-dal").disabled = !state.disk;
}

$("obnovit").onclick = refreshDisks;
$("vse").onchange = refreshDisks;
$("disk-dal").onclick = () => {
  $("firmware-volba").hidden = !state.status.mac_firmware;
  show("s-ucet");
};

// --- účet ------------------------------------------------------------------
function toUsername(name) {
  const first = name.trim().split(/\s+/)[0] || "";
  return first.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9_-]/g, "").replace(/^[^a-z_]+/, "").slice(0, 31);
}
let usernameTouched = false;
$("jmeno").oninput = () => { if (!usernameTouched) $("uzivatel").value = toUsername($("jmeno").value); };
$("uzivatel").oninput = () => { usernameTouched = true; };

$("ucet-form").onsubmit = (ev) => {
  ev.preventDefault();
  const err = $("ucet-chyba");
  const user = $("uzivatel").value.trim();
  const p1 = $("heslo").value, p2 = $("heslo2").value;
  if (!/^[a-z_][a-z0-9_-]{0,30}$/.test(user) || user === "root") {
    err.textContent = "Uživatelské jméno: jen malá písmena bez diakritiky, číslice, - a _, na začátku písmeno.";
    $("uzivatel").focus(); return;
  }
  if (p1.length < 4) { err.textContent = "Heslo musí mít aspoň 4 znaky."; $("heslo").focus(); return; }
  if (p1 !== p2) { err.textContent = "Hesla se neshodují."; $("heslo2").focus(); return; }
  err.textContent = "";
  state.account = { jmeno: $("jmeno").value.trim() || user, uzivatel: user, heslo: p1,
                    firmware: !$("firmware-volba").hidden && $("firmware").checked,
                    autologin: $("autologin").checked };
  const m = state.status.manifest;
  const d = state.disk;
  $("p-disk").textContent = `${d.nazev || d.id}, ${gb(d.velikost)}${d.sbernice ? " (" + d.sbernice + ")" : ""}`;
  $("p-disk2").textContent = d.nazev || d.id;
  $("p-uzivatel").textContent = `${state.account.jmeno} (${user})`;
  $("p-prihlaseni").textContent = state.account.autologin ? "automatické, bez hesla" : "heslem";
  $("p-verze").textContent = `verze ${m.verze}`;
  $("p-stahne").textContent = m.stazeno ? "nic, obraz už je stažený" : gbExact(m.velikost);
  $("rozumim").checked = false;
  $("spustit").disabled = true;
  show("s-potvrzeni");
};

for (const b of document.querySelectorAll("[data-zpet]")) b.onclick = () => show(b.dataset.zpet);

// --- spuštění a průběh -----------------------------------------------------
$("rozumim").onchange = () => { $("spustit").disabled = !$("rozumim").checked; };
$("spustit").onclick = async () => {
  $("spustit").disabled = true;
  $("potvrzeni-chyba").textContent = "";
  try {
    await api("/api/vytvorit", { disk: state.disk.id, velikost: state.disk.velikost, ...state.account });
  } catch (e) {
    $("potvrzeni-chyba").textContent = e.message;
    $("spustit").disabled = false;
    return;
  }
  $("heslo").value = $("heslo2").value = "";
  state.account.heslo = "";
  show("s-prubeh");
  startPolling();
};

const PHASES = [
  ["stahovani", "Stahuji Golem OS"],
  ["overovani", "Ověřuji stažená data"],
  ["priprava", "Připravuji disk"],
  ["zapis", "Zapisuji na disk"],
  ["kontrola", "Kontroluji zápis"],
];

function renderProgress(p, speed) {
  const phases = PHASES.slice();
  if (state.account && state.account.firmware) phases.push(["firmware", "Kopíruji ovladače Wi-Fi z macOS"]);
  const idx = phases.findIndex(([k]) => k === p.faze);
  const ol = $("faze");
  ol.innerHTML = "";
  phases.forEach(([key, label], i) => {
    const li = document.createElement("li");
    li.textContent = label;
    if (p.faze === "hotovo" || (idx >= 0 && i < idx)) li.className = "hotova";
    if (i === idx) {
      li.className = "aktivni";
      let detail = "";
      if (p.celkem > 0) {
        const pct = Math.min(100, (100 * p.hotovo) / p.celkem);
        detail = `${gbExact(p.hotovo)} z ${gbExact(p.celkem)}`;
        if (key === "stahovani" && speed > 0) {
          const left = (p.celkem - p.hotovo) / speed;
          detail += `, ${(speed / 1e6).toFixed(1).replace(".", ",")} MB/s, zbývá ${left > 90 ? Math.round(left / 60) + " min" : Math.round(left) + " s"}`;
        }
        const bar = document.createElement("div");
        bar.className = "lista";
        bar.setAttribute("role", "progressbar");
        bar.setAttribute("aria-valuenow", Math.round(pct));
        bar.innerHTML = "<div></div>";
        bar.firstChild.style.width = pct + "%";
        li.appendChild(document.createElement("br"));
        const d = document.createElement("span");
        d.className = "detail";
        d.textContent = detail;
        li.appendChild(d);
        li.appendChild(bar);
      } else if (key === "priprava") {
        const d = document.createElement("span");
        d.className = "detail";
        d.textContent = p.zprava || "";
        li.appendChild(d);
      }
    }
    ol.appendChild(li);
  });
  $("zrusit").hidden = !(p.faze === "stahovani" || p.faze === "overovani");
}

function startPolling() {
  clearInterval(state.poll);
  state.poll = setInterval(async () => {
    let r;
    try { r = await api("/api/prubeh"); } catch (e) { return; }
    const p = r.prubeh || {};
    if (p.faze === "hotovo" && p.konec) {
      clearInterval(state.poll);
      $("hotovo-upozorneni").textContent = p.upozorneni || "";
      $("hotovo-upozorneni").hidden = !p.upozorneni;
      $("t2-tenhle").hidden = !(state.status && state.status.mac_t2);
      show("s-hotovo");
      return;
    }
    if (p.faze === "chyba") {
      clearInterval(state.poll);
      $("chyba-zprava").textContent = p.chyba || "Neznámá chyba.";
      show("s-chyba");
      return;
    }
    renderProgress(p, r.rychlost || 0);
  }, 700);
}

$("zrusit").onclick = async () => { try { await api("/api/zrusit", {}); } catch (e) { alertInline(e.message); } };
function alertInline(msg) { $("prubeh-nadpis").textContent = msg; }

$("dalsi").onclick = () => { state.disk = null; load(); };
$("chyba-znovu").onclick = () => load();
async function zavritTvurce() {
  try { await api("/api/konec", {}); } catch (e) {}
  clearInterval(state.heartbeat);
  clearInterval(state.poll);
  document.body.innerHTML = '<main class="ramec"><h1>Golem Tvůrce je zavřený.</h1><p>Toto okno můžeš zavřít.</p></main>';
}
$("konec").onclick = zavritTvurce;
$("chyba-konec").onclick = zavritTvurce;

// Dokud je okno otevřené, hlásíme se aplikaci. Když se hlášení na pár minut ztratí (okno jsme
// zavřeli), aplikace se sama ukončí. Při zápisu na disk se neukončí nikdy.
state.heartbeat = setInterval(() => { api("/api/ping").catch(() => {}); }, 15000);

load();
