// Dibuja el panel con los datos que ya vienen en la página. No hace ninguna petición salvo el
// mapa, que está en esta misma carpeta. El de proyectos lo dibuja mapa.js.
"use strict";

const $ = (id) => document.getElementById(id);
const read = (id) => ($(id) ? JSON.parse($(id).textContent) : null);
const esc = (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const num = (v, d = 0) =>
  v.toLocaleString(LOCALE, { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" }).replace("-", "−");
const signed = (v, d = 0) => (v > 0 ? "+" : "") + num(v, d);
const pct = (v, d = 1) => `${signed(v * 100, d)}${PERCENT}`;
const tone = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
const day = (iso) => (LANGUAGE === "es" ? iso.split("-").reverse().join("/")
  : new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }));
const time = (iso) => Date.parse(iso);

// La política de seguridad prohíbe estilos en línea, así que se aplican desde aquí.
function put(el, html) {
  el.innerHTML = html;
  for (const e of el.querySelectorAll("[data-s]")) {
    e.style.cssText = e.dataset.s;
    e.removeAttribute("data-s");
  }
}

function ticks(lo, hi) {
  const raw = (hi - lo || Math.abs(hi) || 1) / 4;
  const unit = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].find((k) => k * unit >= raw * 0.999) * unit;
  const out = [];
  for (let v = Math.floor(lo / step) * step; ; v += step) {
    out.push(v);
    if (v >= hi) return out;
  }
}

// Un dato separado de sus vecinos se marca: entre medias la línea solo los une.
const alone = (points, i) =>
  [i - 1, i + 1].some((j) => points[j] && Math.abs(time(points[j][0]) - time(points[i][0])) > 20 * 864e5);

function traded(t) {
  const price = num(t.price, 3), buy = t.kind === "buy";
  if (t.quantity === null) return buy ? T("Compra a {1}", price) : T("Venta a {1}", price);
  const size = num(t.quantity, t.quantity % 1 ? 2 : 0);
  return buy ? T("Compra de {1} a {2}", size, price) : T("Venta de {1} a {2}", size, price);
}

function lineChart(el, points, { label, axis, value, trades = [], mean = null, lines = [], bare = false }) {
  const t0 = time(points[0][0]), t1 = time(points[points.length - 1][0]);
  const all = points.map((p) => p[1]).concat(trades.map((t) => t.price), mean === null ? [] : [mean], ...lines.map((l) => points.map((p) => p[l.at]).filter((v) => v !== null)));
  const scale = ticks(Math.min(...all), Math.max(...all));
  const lo = scale[0], hi = scale[scale.length - 1];
  const x = (iso) => ((time(iso) - t0) / (t1 - t0)) * 100, y = (v) => (1 - (v - lo) / (hi - lo)) * 100;
  const path = "M" + points.map((p) => `${x(p[0]).toFixed(2)} ${y(p[1]).toFixed(2)}`).join("L");
  // Donde falta la media se levanta el trazo: no se une lo que no se conoce.
  const trace = (at) => points.map((p, i) => (p[at] === null ? "" : `${i && points[i - 1][at] !== null ? "L" : "M"}${x(p[0]).toFixed(2)} ${y(p[at]).toFixed(2)}`)).join("");
  const days = [0, 0.5, 1].map((k) => new Date(t0 + (t1 - t0) * k).toISOString().slice(0, 10));
  put(el,
    scale.map((v) => `<div class="tick" data-s="top:${y(v)}%"><span>${axis(v, scale[1] - scale[0])}</span></div>`).join("") +
    `<svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="${esc(label)}">
      <path class="area" d="${path}L100 100L0 100Z"/>${mean === null ? "" : `<path class="mean" d="M0 ${y(mean)}H100"/>`}${lines.map((l) => `<path class="${l.style}" d="${trace(l.at)}"/>`).join("")}<path class="line" d="${path}"/></svg>` +
    (points.filter((p, i) => !bare && (points.length <= 40 || alone(points, i))).map((p) => `<i class="dot" data-s="left:${x(p[0])}%;top:${y(p[1])}%"></i>`).join("")) +
    trades.map((t) => `<i class="dot ${t.kind}" data-s="left:${x(t.day)}%;top:${y(t.price)}%"></i>`).join("") +
    days.map((d, i) => `<span class="day ${["first", "", "last"][i]}" data-s="left:${i * 50}%">${day(d)}</span>`).join("") +
    '<div class="cross" hidden><div class="tip"></div></div>');
  const cross = el.querySelector(".cross"), tip = el.querySelector(".tip");
  el.onpointermove = (event) => {
    const box = el.getBoundingClientRect(), at = ((event.clientX - box.left) / box.width) * 100;
    const p = points.reduce((a, b) => (Math.abs(x(b[0]) - at) < Math.abs(x(a[0]) - at) ? b : a));
    const own = trades.filter((t) => t.day === p[0]);
    cross.hidden = false;
    cross.style.left = `${x(p[0])}%`;
    tip.className = x(p[0]) > 55 ? "tip left" : "tip";
    put(tip, `${day(p[0])}<strong>${value(p[1])}</strong>` +
      lines.filter((l) => p[l.at] !== null).map((l) => `<div>${l.name}: ${value(p[l.at])}</div>`).join("") +
      own.map((t) => `<div>${traded(t)}</div>`).join(""));
  };
  el.onpointerleave = () => { cross.hidden = true; };
}

const axisNumber = (v, step) => num(v, step < 0.01 ? 4 : step < 0.1 ? 3 : step < 1 ? 2 : step % 1 ? 1 : 0);

function trendChart(el, legend, points, s) {
  el.classList.remove("empty");
  put(legend, "");
  if (points.length < 2) return empty(el, T("Todavía no hay datos suficientes para dibujar este periodo."));
  const lines = [2, 3].filter((at) => points.some((p) => p[at] !== null))
    .map((at) => ({ at, style: at === 2 ? "short" : "long", name: T("Media de {1}", T(s.means[at - 2])) }));
  lineChart(el, points, {
    label: T("{1} del {2} al {3}", T(s.name), day(points[0][0]), day(points[points.length - 1][0])),
    axis: axisNumber, value: (v) => `${num(v, s.decimals)} ${s.unit}`.trim(), lines, bare: true,
  });
  put(legend, `<span><i></i>${esc(T(s.name))}</span>` + lines.map((l) => `<span><i class="${l.style}"></i>${l.name}</span>`).join(""));
}

// Los primeros de una lista y cuántos más hay.
const some = (list, n) => (list.length > n ? T("{1} y {2} más", list.slice(0, n).join(", "), list.length - n) : list.join(", "));

function empty(el, text) {
  el.classList.add("empty");
  el.textContent = text;
}

// Reparte rectángulos lo más cuadrados posible, con área proporcional a `v`.
function treemap(items, W, H) {
  const out = [], sum = items.reduce((a, i) => a + i.v, 0);
  const queue = items.map((i) => ({ ...i, a: (i.v / sum) * W * H }));
  let x = 0, y = 0, w = W, h = H;
  const worst = (row, side) => {
    const s = row.reduce((a, b) => a + b.a, 0);
    return Math.max(...row.map((b) => Math.max((side * side * b.a) / (s * s), (s * s) / (side * side * b.a))));
  };
  while (queue.length) {
    const side = Math.min(w, h), row = [queue.shift()];
    while (queue.length && worst([...row, queue[0]], side) <= worst(row, side)) row.push(queue.shift());
    const thick = row.reduce((a, b) => a + b.a, 0) / side;
    let at = 0;
    for (const b of row) {
      const long = b.a / thick;
      out.push(w >= h ? { ...b, x, y: y + at, w: thick, h: long } : { ...b, x: x + at, y, w: long, h: thick });
      at += long;
    }
    if (w >= h) { x += thick; w -= thick; } else { y += thick; h -= thick; }
  }
  return out;
}

function heat(change, full) {
  if (change === undefined) return "var(--tile)";
  const k = Math.min(1, Math.abs(change) / full) * 100;
  return `color-mix(in srgb, var(${change >= 0 ? "--tile-up" : "--tile-down"}) ${k.toFixed(0)}%, var(--tile))`;
}

async function worldMap(el) {
  const response = await fetch("/static/mapa.svg");
  if (!response.ok) throw new Error("mapa");
  const svg = new DOMParser().parseFromString(await response.text(), "image/svg+xml").documentElement;
  svg.setAttribute("role", "group");
  svg.setAttribute("aria-label", T("Mapa del mundo"));
  el.replaceChildren(document.importNode(svg, true));
  return new Map([...el.querySelectorAll("path")].map((p) => [p.dataset.pais, p]));
}

function dashboard(data) {
  const cur = data.base === "EUR" ? "€" : data.base, stars = `*** ${cur}`;
  // Con los importes ocultos la página no los trae: solo el signo y la forma de la línea.
  const money = (v) => (data.hidden ? stars : `${num(v)} ${cur}`), gain = (v) => (data.hidden ? stars : `${signed(v)} ${cur}`);
  const names = { "1M": T("1 mes"), "3M": T("3 meses"), YTD: "YTD", "1A": T("1 año"), Todo: T("Todo") };
  const heads = { Todo: T("Desde tu compra"), YTD: T("En el año") };
  const full = { "1M": 0.2, "3M": 0.35, YTD: 0.6, "1A": 0.6, Todo: 1 };
  const dims = { Metal: T("Metal"), "País del proyecto": T("País"), Fase: T("Fase"), Divisa: T("Divisa") };
  const modes = { value: T("Importe"), yield: T("Rentabilidad") };
  // El periodo y el tipo de gráfico se conservan al ocultar importes o volver a esta pantalla.
  const saved = (k, valid, other) => { const v = sessionStorage.getItem(k); return valid(v) ? v : other; };
  const state = {
    period: saved("periodo", (v) => data.periods[v], "Todo"),
    mode: saved("grafico", (v) => modes[v], "value"), dim: "Metal", filter: null,
  };
  const total = $("hero").textContent;
  const views = { countries: T("Países"), projects: T("Proyectos") };
  let countries = null, spots = null, where = saved("mapa", (v) => views[v], "countries");

  const matches = (c) => !state.filter || c.labels[state.filter.dim].includes(state.filter.name);
  const inFilter = (p, c) => {
    const f = state.filter;
    if (!f) return true;
    if (f.dim === "Metal") return p.metals.includes(f.name);
    if (f.dim === "País del proyecto") return p.country === f.name;
    return f.dim === "Fase" ? p.stage === f.name : c.labels.Divisa.includes(f.name);
  };
  const choose = (dim, name) => {
    const same = state.filter && state.filter.dim === dim && state.filter.name === name;
    state.filter = same ? null : { dim, name };
    draw();
  };

  function performance(p) {
    const el = $("evolution"), first = p && (p.since || (data.points[0] || [])[0]);
    const points = data.index.filter((x) => x[0] >= first), start = points[0];
    const partial = points.length > 1 && start[0] > first;
    const line = points.map((x) => [x[0], x[1] / start[1] - 1]);
    el.classList.remove("empty");
    if (line.length < 2) empty(el, T("La línea de rentabilidad necesita informes seguidos: cuando pasan semanas entre dos informes y has movido dinero, no se sabe cuánto rindió cada tramo. Cada día que actualices se añade un punto."));
    else lineChart(el, line, {
      label: T("Rentabilidad del {1} al {2}", day(line[0][0]), day(line[line.length - 1][0])),
      axis: (v, step) => `${num(v * 100, step < 0.001 ? 2 : step < 0.01 ? 1 : 0)}${PERCENT}`, value: (v) => pct(v, 2),
    });
    const whole = p ? (p.time !== null ? p.time : p.own) : null;
    const shown = whole !== null ? whole : partial ? line[line.length - 1][1] : null;
    $("hero-label").textContent = state.period === "YTD" ? T("Rentabilidad en el año")
      : state.period === "Todo" ? T("Rentabilidad de la cartera") : T("Rentabilidad en {1}", names[state.period]);
    $("hero").textContent = shown === null ? T("Sin datos suficientes") : pct(shown);
    $("hero").className = `hero ${shown === null ? "small" : tone(shown)}`;
    let text = shown === null
      ? T("Faltan operaciones, precios o informes de este periodo para separar lo que ha rendido de lo que has aportado.")
      : p.time !== null ? T("Desde el {1}, ponderada por tiempo: descuenta lo que aportas y retiras.", day(first))
      : whole !== null ? T("Desde el {1}, según cuánto dinero aportaste o retiraste y cuándo (TIR del periodo, sin anualizar).", day(first)) +
        (partial ? ` ${T("La línea empieza el {1}, cuando ya hay informes seguidos, y es la rentabilidad ponderada por tiempo.", day(start[0]))}` : "")
      : T("Desde el {1}, ponderada por tiempo: descuenta lo que aportas y retiras. Antes de esa fecha faltan datos para calcularla.", day(start[0]));
    if (shown !== null) text += ` ${T("Incluye divisa, dividendos y comisiones.")}`;
    put($("summary"), text);
  }

  function evolution(p) {
    $("hero-label").textContent = T("Valor de la cartera");
    $("hero").textContent = total;
    $("hero").className = "hero";
    $("evolution").classList.remove("empty");
    const el = $("evolution"), points = data.points.filter((x) => !p || !p.since || x[0] >= p.since);
    if (points.length < 2) {
      empty(el, T("La evolución se dibuja cuando hay al menos dos informes completos de fechas distintas. Cada día que actualices se añade un punto."));
    } else {
      lineChart(el, points, {
        label: T("Valor de la cartera del {1} al {2}", day(points[0][0]), day(points[points.length - 1][0])),
        axis: (v, step) => (data.hidden ? "***" : step >= 1000 ? T("{1} mil", num(v / 1000, step % 1000 ? 1 : 0)) : num(v, step < 1 ? 2 : 0)), value: money,
      });
    }
    let text = "";
    if (p && p.change !== null && points.length > 1) {
      const from = day(points[0][0]), result = `<strong class="${tone(p.result)}">${gain(p.result)}</strong>`;
      text = p.result === null
        ? T("El valor ha cambiado {1} desde el {2}. Faltan operaciones para saber cuánto es dinero que has ingresado.", `<strong>${gain(p.change)}</strong>`, from)
        : Math.abs(p.flows) < 1 ? T("{1} de resultado desde el {2}.", result, from)
        : p.flows > 0 ? T("{1} de resultado desde el {2}, sin contar {3} que has aportado.", result, from, money(p.flows))
        : T("{1} de resultado desde el {2}, sin contar {3} que has retirado.", result, from, money(-p.flows));
      if (data.skipped) {
        text += ` ${data.skipped === 1 ? T("Falta 1 fecha por no tener todos los precios o cambios.")
          : T("Faltan {1} fechas por no tener todos los precios o cambios.", data.skipped)}`;
      }
    }
    put($("summary"), text);
  }

  function moves(p) {
    const list = p ? p.moves.filter((m) => !state.filter || data.companies.some((c) => c.id === m.id && matches(c))) : [];
    const shown = list.length > 9 ? [...list.slice(0, 5), ...list.slice(-4)] : list;
    const top = Math.max(data.hidden ? 0 : 1, ...list.map((m) => Math.abs(m.amount)));
    const notes = !p ? [] : [p.since ? T("Desde el {1}, con ventas, dividendos y divisa.", day(p.since))
      : T("Desde tu primera operación, con ventas, dividendos y divisa.")];
    if (list.length > shown.length) notes.push(T("Se muestran los {1} valores más extremos de {2}.", shown.length, list.length));
    if (p && p.unknown.length) notes.push(T("Sin calcular por falta de datos: {1}.", some(p.unknown, 6)));
    $("moves-note").textContent = notes.join(" ");
    put($("moves"), shown.map((m) => `<a href="/compania/${m.id}"><span>${esc(m.name)} <small class="ticker">${esc(m.ticker)}</small></span><strong>${gain(m.amount)}</strong><i><b class="${m.amount >= 0 ? "plus" : "minus"}" data-s="width:${Math.max(0.5, (Math.abs(m.amount) / top) * 50)}%"></b></i></a>`).join("") ||
      `<p>${T("Todavía no hay datos suficientes para este periodo.")}</p>`);
  }

  function exposure() {
    const el = $("exposure"), items = data.groups[state.dim] || [];
    put(el, items.map((e, i) => {
      const on = state.filter && state.filter.dim === state.dim && state.filter.name === e.name;
      const width = (v) => Math.max(0, Math.min(100, v * 100)), text = T("{1}: {2} % solo, {3} % combinado", T(e.name), num(e.only * 100, 1), num(e.shared * 100, 1));
      return `<button data-i="${i}" aria-pressed="${on}" aria-label="${esc(text)}" title="${esc(text)}"><span>${esc(T(e.name))}</span><i><b data-s="width:${width(e.only)}%"></b><b data-s="width:${width(e.shared)}%"></b></i><strong>${num((e.only + e.shared) * 100)}${PERCENT}</strong></button>`;
    }).join(""));
    for (const b of el.querySelectorAll("button")) {
      const name = items[b.dataset.i].name;
      if (data.companies.some((c) => c.labels[state.dim].includes(name))) b.onclick = () => choose(state.dim, name);
      else b.disabled = true;
    }
  }

  function tree(p) {
    const el = $("tree"), items = data.companies.filter((c) => c.value > 0 && matches(c)).sort((a, b) => b.value - a.value);
    const box = el.getBoundingClientRect(), W = box.width || 800, H = box.height || 430;
    const total = items.reduce((a, c) => a + c.value, 0), changes = p ? p.changes : {};
    $("tree-note").textContent = state.filter
      ? items.length === 1 ? T("1 valor con {1}, {2}", T(state.filter.name), money(total))
        : T("{1} valores con {2}, {3}", items.length, T(state.filter.name), money(total))
      : state.period === "Todo" ? T("Tamaño según tu inversión, color según tu precio medio")
      : T("Tamaño según tu inversión, color según el precio en el periodo");
    put(el, treemap(items.map((c) => ({ c, v: c.value })), W, H).map((b) => {
      const change = changes[b.c.id], small = b.w < 120 || b.h < 62, minute = b.w < 64 || b.h < 30;
      const text = change === undefined ? T("Sin dato") : pct(change);
      const weight = T("{1} % de la cartera", num(b.c.weight * 100, 1)), size = money(b.c.value);
      return `<a href="/compania/${b.c.id}" class="${small ? "tiny" : ""}" title="${esc(b.c.name)} (${esc(b.c.ticker)}): ${text}, ${size}" aria-label="${esc(b.c.name)} (${esc(b.c.ticker)}): ${text}, ${size}" data-s="left:${(b.x / W) * 100}%;top:${(b.y / H) * 100}%;width:${(b.w / W) * 100}%;height:${(b.h / H) * 100}%;background:${heat(change, full[state.period])}">` +
        (minute ? "" : `<span>${esc(b.c.name)}${b.w > 130 && b.h > 96 ? `<em>${esc(b.c.ticker)}</em>` : ""}</span><b>${text}</b>${b.w > 130 && b.h > 125 ? `<small>${size}<br>${weight}</small>` : ""}`) + "</a>";
    }).join(""));
  }

  function projects() {
    const list = data.companies.filter(matches).flatMap((c) => c.projects.filter((p) => inFilter(p, c)).map((p) => ({ ...p, c })));
    const lands = new Set(list.map((p) => p.country));
    const count = list.length === 1 ? T("1 proyecto") : T("{1} proyectos", list.length);
    const note = (lands.size === 1 ? T("{1} en 1 país.", count) : T("{1} en {2} países.", count, lands.size)) + ` ${T("Pulsa un país para filtrar.")}`;
    put($("map-views"), Object.keys(views).map((k) => `<button data-k="${k}" aria-pressed="${k === where}">${views[k]}</button>`).join(""));
    for (const b of $("map-views").children) b.onclick = () => { where = b.dataset.k; sessionStorage.setItem("mapa", where); projects(); };
    $("map").hidden = where === "projects";
    $("spot-map").hidden = where !== "projects";
    $("projects-note").textContent = state.filter ? T("Con el filtro «{1}».", T(state.filter.name)) : T("De todas tus compañías.");
    if (where === "projects") return located(list);
    $("map-note").textContent = note;
    put($("projects"), list.map((p) => `<a href="/compania/${p.c.id}"><strong>${esc(p.name)}</strong><small>${esc(T(p.country))} · ${esc(T(p.stage))} · ${esc(p.metals.map((m) => T(m)).join(", "))}</small><small>${esc(p.c.name)} · ${esc(p.c.ticker)}</small></a>`).join("") || `<p>${T("Ninguna de tus compañías tiene proyectos en el catálogo.")}</p>`);
    if (!countries) return;
    const values = new Map([...lands].map((n) => [n, data.companies.filter((c) => c.projects.some((p) => p.country === n)).reduce((a, c) => a + (c.value || 0), 0)]));
    const top = Math.max(...values.values());
    for (const [name, path] of countries) {
      const has = values.has(name);
      path.setAttribute("class", has ? (values.get(name) > top / 2 ? "has much" : "has") : "");
      for (const a of ["tabindex", "role", "aria-label"]) path.removeAttribute(a);
      path.onclick = path.onkeydown = path.onpointerenter = path.onfocus = path.onpointerleave = null;
      if (!has) continue;
      const own = list.filter((p) => p.country === name);
      const text = `${T(name)}: ${some(own.map((p) => p.name), 5)}`;
      path.setAttribute("tabindex", "0");
      path.setAttribute("role", "button");
      path.setAttribute("aria-label", text);
      path.onpointerenter = path.onfocus = () => { $("map-note").textContent = text; };
      path.onpointerleave = () => { $("map-note").textContent = note; };
      path.onclick = () => choose("País del proyecto", name);
      path.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); path.onclick(); } };
    }
  }

  function located(list) {
    spots ??= projectMap($("spot-map"));
    const shown = spots.show(list.map((p) => ({ ...p, company: p.c.name, ticker: p.c.ticker, url: `/compania/${p.c.id}` })));
    $("map-note").textContent = T("{1} de {2} proyectos con ubicación conocida. Pasa el ratón por uno para ver sus datos.", shown.length, list.length);
    const line = (p) => `<strong>${esc(p.name)}</strong><small>${esc(T(p.country))} · ${esc(T(p.stage))} · ${esc(p.metals.map((m) => T(m)).join(", "))}</small><small>${esc(p.c.name)} · ${esc(p.c.ticker)}</small>`;
    put($("projects"), list.map((p, n) => (p.at ? `<button type="button" data-n="${n}">${line(p)}</button>`
      : `<a href="/compania/${p.c.id}">${line(p)}<small>${T("Sin ubicación conocida")}</small></a>`)).join("") || `<p>${T("Ninguna de tus compañías tiene proyectos en el catálogo.")}</p>`);
    for (const b of $("projects").querySelectorAll("button")) b.onclick = () => spots.find(list[b.dataset.n].name, list[b.dataset.n].c.name);
  }

  function table(p) {
    $("period-head").textContent = heads[state.period] || T("En {1}", names[state.period]);
    for (const row of document.querySelectorAll("#companies tbody tr")) {
      const c = data.companies.find((x) => String(x.id) === row.dataset.id), v = p ? p.changes[c.id] : undefined;
      const cell = row.querySelector(".change");
      row.hidden = !matches(c);
      cell.textContent = v === undefined ? "—" : pct(v);
      cell.className = `n change ${tone(v || 0)}`;
    }
  }

  function draw() {
    const p = data.periods[state.period];
    put($("periods"), Object.keys(names).map((k) => `<button data-k="${k}" aria-pressed="${k === state.period}" ${data.periods[k] ? "" : `disabled title="${esc(k === "YTD" ? T("No hay un informe cercano al cierre del año anterior") : T("No hay un informe guardado de esa fecha"))}"`}>${names[k]}</button>`).join(""));
    for (const b of $("periods").children) b.onclick = () => { state.period = b.dataset.k; sessionStorage.setItem("periodo", state.period); draw(); };
    $("clear").hidden = !state.filter;
    $("clear").textContent = state.filter ? T("Filtro: {1}. Quitar", T(state.filter.name)) : "";
    put($("modes"), Object.keys(modes).map((k) => `<button data-k="${k}" aria-pressed="${k === state.mode}">${modes[k]}</button>`).join(""));
    for (const b of $("modes").children) b.onclick = () => { state.mode = b.dataset.k; sessionStorage.setItem("grafico", state.mode); draw(); };
    if (state.mode === "yield") performance(p); else evolution(p);
    moves(p);
    if ($("companies")) table(p);
    if (!$("tree")) return;
    put($("dims"), Object.keys(dims).map((k) => `<button data-k="${esc(k)}" aria-pressed="${k === state.dim}">${dims[k]}</button>`).join(""));
    for (const b of $("dims").children) b.onclick = () => { state.dim = b.dataset.k; draw(); };
    exposure();
    tree(p);
    if ($("map")) projects();
  }

  $("clear").onclick = () => { state.filter = null; draw(); };
  $("tools").hidden = false;
  draw();
  if ($("map")) {
    worldMap($("map")).then((m) => { countries = m; projects(); }).catch(() => { $("map").textContent = T("No se ha podido cargar el mapa."); });
  }
  if ($("tree")) {
    let width = window.innerWidth;
    window.addEventListener("resize", () => {
      if (window.innerWidth !== width) { width = window.innerWidth; tree(data.periods[state.period]); }
    });
  }
}

function company(data) {
  const el = $("price"), lines = [2, 3].filter((at) => data.points.some((p) => p[at] !== null))
    .map((at) => ({ at, style: at === 2 ? "short" : "long", name: at === 2 ? T("Media de 50 sesiones") : T("Media de 200 sesiones") }));
  if (data.points.length < 2) {
    empty(el, T("El precio se dibuja cuando hay al menos dos fechas con precio. Cada día que actualices se añade un punto."));
  } else {
    const first = data.points[0][0], trades = data.trades.filter((t) => t.day >= first);
    lineChart(el, data.points, {
      label: T("Precio del {1} al {2}", day(first), day(data.points[data.points.length - 1][0])),
      axis: (v, step) => num(v, step < 0.1 ? 3 : step < 1 ? 2 : step % 1 ? 1 : 0), value: (v) => `${num(v, 3)} ${data.currency}`, trades, mean: data.average, lines,
    });
    const has = (kind) => trades.some((t) => t.kind === kind);
    el.insertAdjacentHTML("afterend", `<div class="legend"><span><i></i>${T("Precio")}</span>${has("buy") ? `<span><i class="buy"></i>${T("Compras")}</span>` : ""}${has("sell") ? `<span><i class="sell"></i>${T("Ventas")}</span>` : ""}${data.average === null ? "" : `<span><i class="mean"></i>${T("Tu precio medio, {1}", num(data.average, 3))}</span>`}${lines.map((l) => `<span><i class="${l.style}"></i>${l.name}</span>`).join("")}</div>`);
  }
}

function companyMap(map) {
  worldMap(map).then((all) => {
    const own = JSON.parse(map.dataset.countries).map((n) => all.get(n)).filter(Boolean);
    for (const p of own) p.setAttribute("class", "much");
    if (!own.length) return;
    // Acerca el mapa a los países de la compañía.
    const boxes = own.map((p) => p.getBBox());
    const x0 = Math.min(...boxes.map((b) => b.x)), x1 = Math.max(...boxes.map((b) => b.x + b.width));
    const y0 = Math.min(...boxes.map((b) => b.y)), y1 = Math.max(...boxes.map((b) => b.y + b.height));
    const w = Math.min(1400, Math.max(420, (x1 - x0) * 1.25, (y1 - y0) * 2.3)), h = w * (650 / 1400) * (w < 1000 ? 1.35 : 1);
    const left = Math.max(0, Math.min(1400 - w, (x0 + x1 - w) / 2)), top = Math.max(0, Math.min(650 - Math.min(h, 650), (y0 + y1 - h) / 2));
    map.firstElementChild.setAttribute("viewBox", `${left} ${top} ${w} ${Math.min(h, 650)}`);
  }).catch(() => { map.textContent = T("No se ha podido cargar el mapa."); });
}

const panel = read("datos"), one = read("compania");
if (panel) dashboard(panel);
if (one) company(one);
if (!panel && $("map")) companyMap($("map"));
if (!panel && $("spot-map")) projectMap($("spot-map")).show(read("spots"));
