"use strict";

// --- mobilní nabídka -------------------------------------------------------------------
(function () {
  const nav = document.querySelector(".navtoggle");
  const links = document.querySelector("#navlinks");
  if (!nav || !links) return;
  nav.addEventListener("click", () => {
    const open = nav.getAttribute("aria-expanded") !== "true";
    nav.setAttribute("aria-expanded", String(open));
    links.classList.toggle("open", open);
  });
  links.querySelectorAll("a").forEach((a) =>
    a.addEventListener("click", () => {
      nav.setAttribute("aria-expanded", "false");
      links.classList.remove("open");
    })
  );
})();

// --- ukázky rozhraní: skutečné obrazovky a návrhy --------------------------------------
(function () {
  const tabs = [...document.querySelectorAll("[role=tab]")];
  const panel = document.querySelector("#product-preview");
  const image = document.querySelector("#product-image");
  if (!tabs.length || !panel || !image) return;
  const druh = {
    skutecne: ["SKUTEČNÉ ROZHRANÍ", "kind skutecne"],
    navrh: ["NÁVRH · SIMULACE", "kind navrh"],
  };
  function choose(tab) {
    tabs.forEach((t) => {
      const yes = t === tab;
      t.setAttribute("aria-selected", String(yes));
      t.tabIndex = yes ? 0 : -1;
    });
    panel.setAttribute("aria-labelledby", tab.id);
    panel.classList.toggle("uzky", tab.dataset.uzky === "1");
    image.width = Number(tab.dataset.w) || 1440;
    image.height = Number(tab.dataset.h) || 900;
    image.src = "obr/" + tab.dataset.img + ".webp";
    document.querySelector("#product-link").href = image.src;
    image.alt = tab.dataset.alt;
    document.querySelector("#screen-label").textContent = tab.dataset.label;
    document.querySelector("#screen-copy").textContent = tab.dataset.copy;
    const [text, trida] = druh[tab.dataset.kind] || druh.navrh;
    const kind = document.querySelector("#screen-kind");
    kind.textContent = text;
    kind.className = trida;
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => choose(t));
    t.addEventListener("keydown", (e) => {
      let j;
      if (e.key === "ArrowRight") j = (i + 1) % tabs.length;
      else if (e.key === "ArrowLeft") j = (i + tabs.length - 1) % tabs.length;
      else if (e.key === "Home") j = 0;
      else if (e.key === "End") j = tabs.length - 1;
      else return;
      e.preventDefault();
      choose(tabs[j]);
      tabs[j].focus();
    });
  });
})();

// --- stažení pro systém návštěvníka ----------------------------------------------------
(function () {
  const ua = navigator.userAgent;
  const mobil = /Android|iPhone|iPad|iPod/i.test(ua) || (navigator.maxTouchPoints > 1 && /Macintosh/.test(ua));
  let platforma = "windows";
  if (/Macintosh|Mac OS X/.test(ua)) platforma = "macos";
  else if (/Linux|X11/.test(ua) && !/Android/.test(ua)) platforma = "linux";

  const APPS = {
    windows: {
      soubor: "GolemTvurce-Windows.exe", jmeno: "Windows", nazev: "Windows · Intel / AMD",
      pozn: "Windows 10 a novější, 64bitový počítač.",
      prikaz: (s) => `certutil -hashfile ${s} SHA256`,
    },
    macos: {
      soubor: "GolemTvurce-macOS.zip", jmeno: "macOS", nazev: "macOS · Intel i Apple Silicon",
      pozn: "macOS 10.15 Catalina a novější. Golem OS ze disku spustíš jen na Macu s procesorem Intel.",
      prikaz: (s) => `shasum -a 256 ${s}`,
    },
    linux: {
      soubor: "golem-tvurce-linux", jmeno: "Linux", nazev: "Linux · Intel / AMD",
      pozn: "64bitový Linux. Otevře se v prohlížeči.",
      prikaz: (s) => `sha256sum ${s}`,
    },
  };

  const el = (id) => document.getElementById(id);
  const hlavni = el("hlavni-stahnout");
  const hlavniText = el("hlavni-stahnout-text");
  const tlacitko = el("download-button");
  const stav = { sestaveni: "", soubory: {}, verze: "" };

  // Odkazy dostanou číslo sestavení, ať se po vydání nové verze nestáhne starý soubor z mezipaměti
  // (server posílá soubory s platností několik hodin).
  const odkaz = (soubor) => "stahnout/" + soubor + (stav.sestaveni ? "?v=" + encodeURIComponent(stav.sestaveni) : "");
  const mb = (n) => (n / 1e6).toFixed(1).replace(".", ",") + " MB";
  const gb = (n) => (n / 1e9).toFixed(1).replace(".", ",") + " GB";

  function vykreslit() {
    const a = APPS[platforma];
    const info = stav.soubory[a.soubor] || {};
    el("release-name").textContent = a.nazev;
    const meta = [a.pozn];
    if (info.velikost) meta.push(mb(info.velikost));
    // Stejné číslo sestavení je vidět dole v okně aplikace, takže jde poznat, že se nestáhla stará verze.
    if (stav.sestaveni) meta.push("sestavení " + stav.sestaveni);
    el("release-meta").textContent = meta.join(" · ");
    const hash = el("release-hash");
    const overit = el("overit");
    hash.hidden = overit.hidden = !info.sha256;
    if (info.sha256) {
      hash.textContent = "SHA-256: " + info.sha256;
      el("overit-prikaz").textContent = a.prikaz(a.soubor);
    }
    tlacitko.href = odkaz(a.soubor);
    tlacitko.textContent = "Stáhnout Golem Tvůrce pro " + a.jmeno;
    document.querySelectorAll(".platform").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.platform === platforma)));
    if (mobil) {
      hlavni.href = "#jak";
      hlavniText.textContent = "Jak začít";
    } else {
      hlavni.href = odkaz(a.soubor);
      hlavniText.textContent = "Stáhnout Golem Tvůrce pro " + a.jmeno;
    }
  }

  document.querySelectorAll(".platform").forEach((b) =>
    b.addEventListener("click", () => {
      platforma = b.dataset.platform;
      vykreslit();
    })
  );
  el("mobil-info").hidden = !mobil;
  vykreslit();

  // Aktuální verze, velikosti a kontrolní součty z manifestu
  fetch("manifest.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((m) => {
      const ap = m.aplikace || {};
      stav.sestaveni = ap.sestaveni || "";
      stav.soubory = ap.soubory || {};
      stav.verze = m.verze || "";
      if (m.obraz && m.obraz.velikost) el("velikost-obrazu").textContent = "asi " + gb(m.obraz.velikost);
      const datum = m.datum ? new Date(m.datum).toLocaleDateString("cs-CZ", { day: "numeric", month: "long", year: "numeric" }) : "";
      el("verze-info").textContent = `Golem OS ${m.verze}${datum ? ", vydáno " + datum : ""}. Pro počítače s procesorem Intel a AMD.`;
      vykreslit();
    })
    .catch(() => {});
})();
