// «Tus valores en la sesión»: una ficha por valor, con su recorrido del día, y el efecto en la cartera.
// Los precios los trae precios.js. Qué es de la persona viene en la página y no sale de ella.
"use strict";

(() => {
  const { GAP, values, trails, now, session, change, fresh, price, move, clock, age, flash, trace } = Live;
  const mine = read("sesion").valores, cards = new Map();
  const WHICH = { "Todas": () => true, "En cartera": (m) => m.tuya, "En seguimiento": (m) => m.listas.length > 0 };
  const today = (m) => { const v = values.get(m.clave); return v && fresh(m.clave, v) && change(v) !== null ? change(v) : null; };
  const last = (v) => (v === null ? -Infinity : v);
  const ORDER = {
    "Más se mueven": (a, b) => last(today(b) === null ? null : Math.abs(today(b))) - last(today(a) === null ? null : Math.abs(today(a))),
    "Más suben": (a, b) => last(today(b)) - last(today(a)),
    "Más pesan": (a, b) => last(b.peso) - last(a.peso),
    "Nombre": (a, b) => a.nombre.localeCompare(b.nombre),
  };
  let which = "Todas", order = mine.some((m) => m.tuya) ? "Más pesan" : "Más se mueven", pointer = null, sorted = 0;

  // --- El conjunto de la cartera ---------------------------------------------------------------

  // Solo lo que cuenta: en cartera, con cierre anterior y con operaciones en esta sesión.
  const counted = () => mine.filter((m) => m.cuenta && m.peso && today(m) !== null);

  // Variación del conjunto en cada minuto. Entre dos operaciones vale el último precio de cada una, y
  // empieza cuando se conoce el primero de todas: antes habría que inventar el de alguna.
  function curve(list) {
    const lines = list.map((m) => ({ m, base: values.get(m.clave).previo, points: trails.get(m.clave) || [], i: 0 })).filter((l) => l.points.length);
    if (!lines.length || lines.length < list.length) return [];
    const from = Math.max(...lines.map((l) => l.points[0][0]));
    const times = [...new Set(lines.flatMap((l) => l.points.map((p) => p[0])))].filter((t) => t >= from).sort((a, b) => a - b);
    const all = lines.reduce((a, l) => a + Math.abs(l.m.peso), 0);
    return times.map((t) => [t, lines.reduce((sum, l) => {
      while (l.i + 1 < l.points.length && l.points[l.i + 1][0] <= t) l.i++;
      return sum + l.m.peso * (l.points[l.i][1] / l.base - 1);
    }, 0) / all]);
  }

  function together() {
    const list = counted();
    $("conjunto").hidden = !list.length;
    if (!list.length) return;
    const all = list.reduce((a, m) => a + Math.abs(m.peso), 0);
    const total = list.reduce((a, m) => a + m.peso * today(m), 0) / all;
    $("total").textContent = pct(total, 2);
    $("total").className = tone(total);
    const known = list.every((m) => m.titulos !== null);
    const amount = known ? list.reduce((a, m) => { const v = values.get(m.clave); return a + m.titulos * (v.precio - v.previo); }, 0) : null;
    $("importe").textContent = known ? `${signed(amount)} ${$("conjunto").dataset.divisa}` : `*** ${$("conjunto").dataset.divisa}`;
    $("importe").className = known ? tone(amount) : "";
    const up = list.filter((m) => today(m) > 0).length, down = list.filter((m) => today(m) < 0).length;
    $("reparto").textContent = T("Suben {1} y bajan {2}, de {3}", up, down, list.length);
    const [open, close] = session(list[0].clave), points = curve(list), el = $("curva");
    el.classList.remove("empty");
    if (points.length < 2) return empty(el, T("La gráfica empieza cuando haya dos precios de cada valor en esta sesión."));
    Live.plot(el, points, {
      t0: open, t1: close, live: now() < close && now() - points[points.length - 1][0] < GAP, base: 0, stretch: true,
      tag: pct(total, 2), tone: tone(total), pointer, label: T("Variación de tu cartera en la sesión"),
      value: (p) => pct(p, 2), axis: (p, step) => (Math.abs(p) < 1e-9 ? `0${PERCENT}` : pct(p, step < 0.001 ? 2 : 1)),
    });
  }

  // --- Una ficha por valor ---------------------------------------------------------------------

  function build() {
    const list = mine.filter((m) => WHICH[which](m) && values.has(m.clave)).sort(ORDER[order]);
    cards.clear();
    put($("valores"), list.map((m) => `<article class="pane" data-key="${esc(m.clave)}">
      <div class="between top"><h3><a href="${esc(m.enlace)}">${esc(m.nombre)}</a> <small></small></h3><small class="age"></small></div>
      <p class="figure"><b></b> <strong></strong></p><div class="mini"></div><p class="hint"></p></article>`).join("") || `<p class="pane">${T("Ninguna con precio en directo.")}</p>`);
    for (const el of $("valores").querySelectorAll("[data-key]")) cards.set(el.dataset.key, el);
    for (const m of list) card(m);
    sorted = Date.now();
  }

  function mini(m, v) {
    const [t0, t1] = session(m.clave), points = trails.get(m.clave) || [];
    if (!fresh(m.clave, v)) return `<p class="hint">${T("Sin operaciones en esta sesión")}</p>`;
    if (points.length < 2) return `<p class="hint">${T("La línea empieza con el segundo precio")}</p>`;
    const all = points.map((p) => p[1]).concat(v.previo ? [v.previo] : []), lo = Math.min(...all), hi = Math.max(...all);
    const x = (t) => ((t - t0) / (t1 - t0)) * 100, y = (p) => (hi === lo ? 50 : 96 - ((p - lo) / (hi - lo)) * 92);
    return `<svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="${esc(T("{1}: recorrido de {2} a {3}", m.nombre, clock(points[0][0]), clock(points[points.length - 1][0])))}">${v.previo ? `<path class="mean" d="M0 ${y(v.previo)}H100"/>` : ""}<path class="${tone(change(v))}" d="${trace(points, x, y)}"/></svg><small>${clock(t0)}</small><small>${clock(t1)}</small>`;
  }

  function card(m) {
    const el = cards.get(m.clave), v = values.get(m.clave);
    if (!el) return;
    el.querySelector("h3 small").textContent = v.simbolo;
    el.querySelector(".age").textContent = age(v.hora);
    put(el.querySelector(".figure b"), `${price(v)} <small>${esc(v.unidad)}</small>`);
    el.querySelector(".figure strong").textContent = fresh(m.clave, v) ? move(v) : "";
    el.querySelector(".figure strong").className = tone(change(v));
    el.querySelector(".mini").innerHTML = mini(m, v);
    const day = m.cuenta && m.titulos !== null && today(m) !== null ? m.titulos * (v.precio - v.previo) : null;
    el.querySelector(":scope > .hint").textContent = [
      v.bajo && v.alto && fresh(m.clave, v) ? T("Entre {1} y {2}", num(v.bajo, v.bajo >= 10 ? 2 : 3), num(v.alto, v.alto >= 10 ? 2 : 3)) : "",
      m.peso ? T("{1} de tu cartera", pct(m.peso).replace("+", "")) : "",
      day !== null ? T("En la sesión, {1}", `${signed(day)} ${$("conjunto").dataset.divisa}`) : "",
      m.otra ? T("La tuya es {1}", m.otra) : "",
      m.tuya && !m.cuenta ? T("no se suma arriba, porque un título de EE. UU. puede equivaler a varias acciones") : "",
      v.continuo ? T("En continuo") : T("Por vueltas"),
    ].filter(Boolean).join(". ") + ".";
  }

  function choices(id, options, chosen, choose) {
    put($(id), options.map((k) => `<button type="button" data-k="${k}" aria-pressed="${k === chosen}">${T(k)}</button>`).join(""));
    for (const b of $(id).children) b.onclick = () => { choose(b.dataset.k); choices(id, options, b.dataset.k, choose); build(); };
  }

  function show(moved, all) {
    if (all) build();
    for (const [key, , d] of moved) {
      const m = mine.find((x) => x.clave === key);
      if (!m) continue;
      card(m);
      flash(cards.get(key)?.querySelector(".figure b"), d > 0);
    }
    // Se recoloca de vez en cuando, y nunca mientras se está usando.
    if (Date.now() - sorted > 60e3 && !$("valores").matches(":hover, :focus-within")) build();
    together();
  }

  choices("cuales", Object.keys(WHICH), which, (k) => { which = k; });
  choices("orden", Object.keys(ORDER).filter((k) => k !== "Más pesan" || mine.some((m) => m.peso)), order, (k) => { order = k; });
  Live.follow($("curva"), (at) => { pointer = at; together(); });
  show([], true);
  Live.start(show, () => {
    for (const [key, el] of cards) el.querySelector(".age").textContent = age(values.get(key).hora);
  });
})();
