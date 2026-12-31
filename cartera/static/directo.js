// «Mercado» en directo: la gráfica grande, los últimos cambios, las tablas y el catálogo. Los precios
// los trae precios.js, que se carga antes, igual que panel.js.
"use strict";

(() => {
  const { GAP, calm, values, trails, now, session, change, fresh, price, move, clock, age, flash, spark } = Live;
  const mine = new Map(read("mias").map((m) => [m.key, m]));
  const WINDOWS = { "15 min": 15 * 60e3, "1 hora": 60 * 60e3, "Sesión": 0 };
  const cells = new Map(), tiles = new Map(), tape = [];
  let picked = "metal:XAU", span = "Sesión", pointer = null, sorted = 0;

  function chart() {
    const el = $("vivo"), v = values.get(picked), all = trails.get(picked) || [];
    el.classList.remove("empty");
    if (!v) return empty(el, T("Descargando los primeros precios. Esta parte se rellena sola."));
    const [open, close] = session(picked), live = now() < close && now() - v.hora < GAP;
    const t1 = span === "Sesión" ? close : live ? now() : v.hora;
    const t0 = span === "Sesión" ? open : t1 - WINDOWS[span];
    const points = all.filter((p) => p[0] >= t0 && p[0] <= t1);
    if (points.length < 2) return empty(el, T("Todavía no hay dos precios en este periodo. La gráfica empieza cuando lleguen."));
    Live.plot(el, points, {
      t0, t1, live, base: v.previo, stretch: span === "Sesión", tag: price(v), tone: tone(change(v)), pointer,
      label: T("{1}: recorrido de {2} a {3}", v.nombre, clock(points[0][0]), clock(points[points.length - 1][0])),
      value: (p) => `${num(p, p >= 10 ? 2 : 3)} ${esc(v.unidad)}`, more: (p) => (v.previo ? pct(p / v.previo - 1, 2) : ""),
    });
  }

  function head() {
    const v = values.get(picked);
    if (!v) return;
    const link = mine.get(picked)?.link || v.enlace;
    put($("nombre"), `${link ? `<a href="${esc(link)}">${esc(v.nombre)}</a>` : esc(v.nombre)} <small>${esc(v.simbolo)}</small>`);
    put($("precio"), `${price(v)} <small>${esc(v.unidad)}</small>`);
    $("cambio").textContent = move(v);
    $("cambio").className = tone(change(v));
    $("detalle").textContent = [
      v.previo ? T("Sesión anterior: {1}", num(v.previo, v.previo >= 10 ? 2 : 3)) : T("La variación saldrá cuando se conozca el cierre anterior"),
      v.alto && v.bajo ? T("Entre {1} y {2} hoy", num(v.bajo, v.bajo >= 10 ? 2 : 3), num(v.alto, v.alto >= 10 ? 2 : 3)) : "",
      v.nota, T("Precio de {1}", age(v.hora)),
    ].filter(Boolean).join(". ") + ".";
  }

  function boards() {
    const groups = new Map();
    const into = (name, key) => groups.set(name, [...(groups.get(name) || []), key]);
    for (const key of mine.keys()) if (values.has(key)) into(T("Tus compañías en EE. UU."), key);
    for (const [key, v] of [...values].filter(([, v]) => !v.enlace).sort((a, b) => a[1].orden - b[1].orden)) into(v.grupo, key);
    cells.clear();
    put($("tablas"), [...groups].map(([name, keys]) => `<article class="pane"><h2>${esc(name)}</h2>${keys.map((key) => `<button type="button" class="line" data-key="${esc(key)}"><span><strong></strong><small></small></span><i></i><b></b><em></em><small class="age"></small></button>`).join("")}</article>`).join(""));
    for (const b of $("tablas").querySelectorAll("button")) {
      cells.set(b.dataset.key, b);
      b.onclick = () => pick(b.dataset.key);
      line(b.dataset.key);
    }
  }

  function line(key) {
    const b = cells.get(key), v = values.get(key);
    if (!b) return;
    b.querySelector("strong").textContent = mine.get(key)?.name || v.nombre;
    b.querySelector("span small").textContent = v.simbolo;
    b.querySelector("span").title = b.querySelector("strong").textContent;
    b.querySelector("i").innerHTML = spark(key, v);
    b.querySelector("b").textContent = price(v);
    b.querySelector("em").textContent = move(v);
    b.querySelector("em").className = tone(change(v));
    b.querySelector(".age").textContent = age(v.hora);
    b.setAttribute("aria-pressed", key === picked);
  }

  function mosaic() {
    const all = [...values].filter(([, v]) => v.enlace);
    $("catalogo").hidden = !all.length;
    const rank = ([key, v]) => (fresh(key, v) && change(v) !== null ? change(v) : -Infinity);
    all.sort((a, b) => rank(b) - rank(a));
    tiles.clear();
    put($("mosaico"), all.map(([key]) => `<button type="button" data-key="${esc(key)}"${mine.has(key) ? ' class="own"' : ""}><strong></strong><b></b><small></small></button>`).join(""));
    for (const b of $("mosaico").children) {
      tiles.set(b.dataset.key, b);
      b.onclick = () => { pick(b.dataset.key); $("directo").scrollIntoView(); };
      tile(b.dataset.key);
    }
    sorted = Date.now();
  }

  function tile(key) {
    const b = tiles.get(key), v = values.get(key);
    if (!b) return;
    const today = fresh(key, v) && change(v) !== null;
    b.querySelector("strong").textContent = v.simbolo;
    b.querySelector("b").textContent = today ? move(v) : T("Sin operaciones hoy");
    b.querySelector("small").textContent = v.nombre;
    b.style.background = heat(today ? change(v) : undefined, 0.06);
    b.title = `${v.nombre}: ${price(v)} ${v.unidad}, ${age(v.hora)}`;
  }

  function paper() {
    $("quieto").hidden = tape.length > 0;
    put($("cinta"), tape.map(([, v, d]) => `<li><time>${clock(v.hora, true)}</time><strong>${esc(v.simbolo)}</strong><b>${price(v)}</b><em class="${tone(d)}">${signed(d, Math.abs(d) >= 0.01 ? 2 : 4)}</em></li>`).join(""));
  }

  function windows() {
    put($("ventana"), Object.keys(WINDOWS).map((k) => `<button type="button" data-k="${k}" aria-pressed="${k === span}">${T(k)}</button>`).join(""));
    for (const b of $("ventana").children) b.onclick = () => { span = b.dataset.k; windows(); chart(); };
  }

  // Lo que cambia con un precio nuevo.
  function show(moved, all = false) {
    if (all) { boards(); mosaic(); pick(picked); }
    for (const m of moved) tape.unshift(m);
    tape.length = Math.min(tape.length, 60);
    if ([...values].some(([key, v]) => !(v.enlace ? tiles : cells).has(key))) {
      boards(); mosaic();
      if (!all) Live.again(); // un valor recién llegado trae su recorrido en la próxima petición
    }
    for (const [key, , d] of moved) {
      line(key); tile(key);
      flash(cells.get(key)?.querySelector("b"), d > 0);
      const t = tiles.get(key);
      if (t && !calm.matches) t.animate([{ filter: "brightness(1.7)" }, { filter: "none" }], 900);
      if (key === picked) flash($("precio"), d > 0);
    }
    if (moved.length) paper();
    // Se recoloca de vez en cuando, y nunca mientras se está usando.
    if (Date.now() - sorted > 60e3 && !$("mosaico").matches(":hover, :focus-within")) mosaic();
    head(); chart();
  }

  async function pick(key) {
    picked = key;
    for (const k of cells.keys()) line(k);
    head(); chart();
    try {
      await Live.path(key);
      if (picked === key) chart();
    } catch { /* queda el resumen que ya había */ }
  }

  Live.follow($("vivo"), (at) => { pointer = at; chart(); });

  if (!values.has(picked) && values.size) picked = values.keys().next().value;
  windows();
  show([], true);
  // El tiempo también corre sin precios nuevos: la ventana avanza y cada dato envejece a la vista.
  Live.start(show, () => {
    for (const [key, b] of cells) b.querySelector(".age").textContent = age(values.get(key).hora);
    head();
    if (span !== "Sesión" && pointer === null) chart();
  });
})();
