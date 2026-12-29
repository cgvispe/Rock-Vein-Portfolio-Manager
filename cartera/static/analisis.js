// Pantalla de un análisis. Las cuentas las hace siempre el programa: aquí solo se piden otra vez
// al mover un mando, y se abre el apartado al que lleva un enlace.
"use strict";

(() => {
  const box = document.getElementById("mandos"), plot = document.getElementById("curva");

  const parts = [...document.querySelectorAll(".a-part")], prefix = "parte-";
  const first = parts.find((x) => !x.hidden)?.id;

  // Enseña un capítulo y oculta los demás. Todos están ya en la página.
  function show(part) {
    if (!part || !parts.includes(part)) return false;
    for (const x of parts) x.hidden = x !== part;
    for (const x of document.querySelectorAll("#capitulos [data-parte]")) {
      const here = prefix + x.dataset.parte === part.id;
      if (here) {
        x.setAttribute("aria-current", "page");
        // En el móvil la fila se desplaza de lado: el capítulo abierto queda a la vista.
        x.parentElement.scrollTo({ left: x.offsetLeft - x.parentElement.offsetLeft - 16 });
      } else x.removeAttribute("aria-current");
    }
    return true;
  }

  function reveal() {
    const target = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
    if (!target) return;
    show(target.closest(".a-part"));
    for (let x = target; x; x = x.parentElement) if (x.tagName === "DETAILS") x.open = true;
    target.scrollIntoView();
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-parte]");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    const part = document.getElementById(prefix + link.dataset.parte);
    if (!show(part)) return;
    e.preventDefault();
    link.closest("details.menu")?.removeAttribute("open");
    history.pushState(null, "", link.href);
    if (link.hash) return reveal();
    const top = document.getElementById("capitulos");
    if (!top.contains(link)) top.scrollIntoView();
    (part.querySelector("h2") ?? part).focus({ preventScroll: true });
  });
  show(document.getElementById(first));
  addEventListener("popstate", () => {
    const asked = new URLSearchParams(location.search).get("parte");
    show(document.getElementById(prefix + asked) ?? document.getElementById(first));
    reveal();
  });
  addEventListener("hashchange", reveal);
  // Con el mismo enlace dos veces no cambia la dirección, así que también se mira al pulsar.
  document.addEventListener("click", (e) => {
    const link = e.target.closest('a[href^="#"]');
    if (link && link.hash === location.hash) reveal();
  });
  reveal();

  // Los mandos de una prospección. Solo multiplican: no hace falta pedir nada al programa.
  for (const set of document.querySelectorAll(".p-try")) {
    const parts = Object.fromEntries([...set.querySelectorAll("input")].map((x) => [x.dataset.part, x]));
    const size = Number(set.dataset.size), share = Number(set.dataset.share);
    const plain = new Intl.NumberFormat(LOCALE, { maximumSignificantDigits: 3, useGrouping: "always" });
    const percent = new Intl.NumberFormat(LOCALE, { style: "percent", maximumFractionDigits: 0 });
    const write = (key, text) => {
      const out = set.querySelector(`[data-out="${key}"]`);
      if (out) out.textContent = text;
    };
    const work = () => {
      for (const x of Object.values(parts)) {
        x.closest("label").querySelector("output").textContent = percent.format(x.value / 100);
      }
      const end = parts.found.value * parts.built.value / 1e4, all = size * parts.against.value / 100 * end;
      write("all", `${plain.format(all)} ${set.dataset.unit}`);
      write("own", `${plain.format(all * share)} ${set.dataset.unit}`);
      write("end", percent.format(end));
    };
    for (const x of Object.values(parts)) x.addEventListener("input", work);
    for (const b of set.querySelectorAll("button")) {
      b.addEventListener("click", () => {
        for (const x of Object.values(parts)) x.value = x.defaultValue;
        parts.against.value = b.dataset.against;
        work();
      });
    }
    set.hidden = false;
    work();
  }
  if (!box || !plot) return;

  const inputs = [...box.querySelectorAll("input")];
  const number = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2, useGrouping: "always" });
  let timer, last = 0, width = 0;

  function label(input) {
    const value = Number(input.value), sign = input.name === "coste" && value > 0 ? "+" : "";
    input.closest("label").querySelector("output").textContent =
      `${sign}${number.format(value).replace("-", "−")} ${input.dataset.unit}`;
  }

  async function draw() {
    const turn = ++last;
    width = Math.max(300, Math.min(1600, Math.round(plot.clientWidth)));
    const query = new URLSearchParams(inputs.map((x) => [x.name, x.value]));
    query.set("ancho", width);
    try {
      const answer = await fetch(`${box.dataset.url}?${query}`);
      // Una respuesta que llega tarde no pisa a la última. Sin sesión, la respuesta es otra página.
      if (answer.ok && !answer.redirected && turn === last) plot.innerHTML = await answer.text();
    } catch { /* sin conexión con la aplicación se queda el dibujo anterior */ }
  }

  const later = () => { clearTimeout(timer); timer = setTimeout(draw, 60); };
  for (const input of inputs) input.addEventListener("input", () => { label(input); later(); });
  box.querySelector("button").addEventListener("click", () => {
    for (const input of inputs) { input.value = input.defaultValue; label(input); }
    draw();
  });
  box.hidden = false;
  inputs.forEach(label);
  new ResizeObserver(() => { if (plot.clientWidth && Math.abs(plot.clientWidth - width) > 8) later(); }).observe(plot);
})();
