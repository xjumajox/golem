"use strict";

// --- jediný animovaný okamžik: Golem slyší větu a odpoví -----------------------
(function () {
  const veta = document.getElementById("veta");
  const odpoved = document.getElementById("odpoved");
  const kruh = document.querySelector(".kruh");
  if (!veta || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const text = veta.dataset.text;
  veta.setAttribute("aria-label", text);
  // Celá věta zůstane neviditelně na místě, takže se při psaní nic neposouvá.
  veta.textContent = "";
  const cil = document.createElement("span");
  cil.className = "cil";
  cil.setAttribute("aria-hidden", "true");
  cil.textContent = text;
  const psano = document.createElement("span");
  psano.className = "psano";
  psano.setAttribute("aria-hidden", "true");
  const span = document.createElement("span");
  const kurzor = document.createElement("span");
  kurzor.className = "kurzor";
  psano.append(span, kurzor);
  veta.append(cil, psano);
  odpoved.classList.add("skryta");
  kruh.classList.add("posloucha");
  let i = 0;
  const step = () => {
    i++;
    span.textContent = text.slice(0, i);
    if (i < text.length) {
      setTimeout(step, text[i - 1] === "," ? 260 : 46 + Math.random() * 40);
    } else {
      setTimeout(() => {
        kurzor.remove();
        kruh.classList.remove("posloucha");
        odpoved.classList.remove("skryta");
      }, 700);
    }
  };
  setTimeout(step, 600);
})();

// --- stažení pro systém návštěvníka --------------------------------------------
(function () {
  const ua = navigator.userAgent;
  const hlavni = document.getElementById("hlavni-stahnout");
  const pod = document.getElementById("pod-tlacitkem");
  const odkazy = {
    windows: ["stahnout/GolemTvurce-Windows.exe", "Stáhnout Golem Tvůrce pro Windows"],
    mac: ["stahnout/GolemTvurce-macOS.zip", "Stáhnout Golem Tvůrce pro macOS"],
    linux: ["stahnout/golem-tvurce-linux", "Stáhnout Golem Tvůrce pro Linux"],
  };
  const mobil = /Android|iPhone|iPad|iPod/i.test(ua) || (navigator.maxTouchPoints > 1 && /Macintosh/.test(ua));
  let os = "windows";
  if (/Macintosh|Mac OS X/.test(ua)) os = "mac";
  else if (/Linux|X11/.test(ua) && !/Android/.test(ua)) os = "linux";
  if (mobil) {
    hlavni.href = "#jak";
    hlavni.textContent = "Jak začít";
    pod.textContent = "Golem Tvůrce běží na počítači. Otevři tuhle stránku na Windows, Macu nebo Linuxu.";
  } else {
    hlavni.href = odkazy[os][0];
    hlavni.textContent = odkazy[os][1];
    const jine = document.querySelector(".jine-systemy");
    const zbyle = [...jine.querySelectorAll("a")].filter((a) => a.dataset.os !== os);
    jine.textContent = "Pro jiný systém: ";
    zbyle.forEach((a, i) => {
      if (i > 0) jine.append(" nebo ");
      jine.append(a);
    });
  }

  // Aktuální verze a velikost z manifestu
  fetch("manifest.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((m) => {
      // Odkazy na aplikace dostanou číslo sestavení, ať se po vydání nové verze nestáhne starý soubor z mezipaměti
      // (server posílá soubory s platností několik hodin).
      const v = m.aplikace && m.aplikace.sestaveni;
      if (v) {
        document.querySelectorAll('a[href^="stahnout/"]').forEach((a) => {
          a.href = a.getAttribute("href").split("?")[0] + "?v=" + encodeURIComponent(v);
        });
      }
      const gb = (n) => (n / 1e9).toFixed(1).replace(".", ",") + " GB";
      if (!mobil) {
        pod.textContent = `Aplikace má kolem 8 MB. Golem OS ${m.verze} (${gb(m.obraz.velikost)}) si stáhne sama při vytváření disku.`;
      }
      const datum = m.datum ? new Date(m.datum).toLocaleDateString("cs-CZ", { day: "numeric", month: "long", year: "numeric" }) : "";
      document.getElementById("verze-info").textContent =
        `Golem OS ${m.verze}${datum ? ", vydáno " + datum : ""}. Pro počítače s procesorem Intel a AMD.`;
    })
    .catch(() => {});
})();
