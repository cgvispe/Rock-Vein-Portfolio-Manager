// Mapa de proyectos con zoom. El fondo y las posiciones vienen con la aplicación: no se pide nada a
// otro servidor. Usa las ayudas de panel.js, que se carga después.
"use strict";

const WORLD = { x: -10, y: -20, w: 1460, h: 700 };
const CLOSEST = 14; // ancho mínimo a la vista, en unidades del mapa: unos 300 km
const TOUCH = 32; // px: por debajo de esta distancia dos marcas se juntan en una
let backdrop = null; // el fondo se descarga una vez, al abrir el primer mapa

// La misma proyección que mapa.svg.
const spot = ([lat, lon]) => [4 * (lon + 170), 4.8 * (80 - lat)];

function projectMap(el) {
  backdrop ??= fetch("/static/mapa_detalle.json").then((r) => {
    if (!r.ok) throw new Error("mapa");
    return r.json();
  });
  put(el, `<div class="sea" tabindex="0" role="group" aria-label="${T("Mapa de proyectos. Flechas para moverlo, más y menos para acercarlo.")}">
    <svg preserveAspectRatio="none" aria-hidden="true"><path class="land"/><path class="lakes"/><path class="states"/></svg>
    <div class="towns" aria-hidden="true"></div><div class="marks"></div><div class="bubble" hidden></div>
    <span class="km" aria-hidden="true"></span></div>
    <div class="zoom"><button type="button" data-z="in" aria-label="${T("Acercar")}">+</button><button type="button" data-z="out" aria-label="${T("Alejar")}">−</button><button type="button" data-z="all">${T("Ver todos")}</button></div>
    <div class="legend"></div>
    <p class="hint">${T("Pulsa el mapa para acercarlo con la rueda. Las posiciones pueden desviarse unos kilómetros. Salen de USGS, Wikidata, MINEDEX del Gobierno de Australia Occidental (CC BY 4.0), Recursos Naturales de Canadá (Licencia de Gobierno Abierto de Canadá) e ICMM Global Mining Dataset, versión 2 (© ICMM, CC BY 4.0), con una selección nuestra. Geología: USGS y mapa geológico del Gobierno de Australia Occidental (CC BY 4.0). Recursos: lo que publica cada compañía. Fondo: Natural Earth.")}</p>`);
  const sea = el.querySelector(".sea"), svg = el.querySelector("svg"), marks = el.querySelector(".marks");
  const towns = el.querySelector(".towns"), bubble = el.querySelector(".bubble"), km = el.querySelector(".km");
  let view = { ...WORLD }, items = [], cities = [], pinned = null, closing = 0, frame = 0, signature = "";

  const size = () => ({ W: sea.clientWidth || 1, H: sea.clientHeight || 1 });
  const place = (x, y, { W, H }) => [((x - view.x) / view.w) * W, ((y - view.y) / view.h) * H];

  function look(x, y, w) {
    const { W, H } = size(), wide = Math.min(WORLD.w, Math.max(CLOSEST, w)), h = (wide * H) / W;
    view = { w: wide, h, x: Math.min(WORLD.x + WORLD.w - wide, Math.max(WORLD.x, x - wide / 2)),
      y: h >= WORLD.h ? WORLD.y + (WORLD.h - h) / 2 : Math.min(WORLD.y + WORLD.h - h, Math.max(WORLD.y, y - h / 2)) };
    frame ||= requestAnimationFrame(draw);
  }

  // Acerca o aleja dejando quieto el punto (px, py) de la pantalla.
  function zoom(factor, px, py) {
    const { W, H } = size(), u = (px ?? W / 2) / W, v = (py ?? H / 2) / H;
    const x = view.x + u * view.w, y = view.y + v * view.h, w = Math.min(WORLD.w, Math.max(CLOSEST, view.w * factor));
    look(x + (0.5 - u) * w, y + (0.5 - v) * ((w * H) / W), w);
  }

  function fit(list) {
    if (!list.length) return look(WORLD.x + WORLD.w / 2, WORLD.y + WORLD.h / 2, WORLD.w);
    const { W, H } = size(), xs = list.map((i) => i.x), ys = list.map((i) => i.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    look((x0 + x1) / 2, (y0 + y1) / 2, Math.max((x1 - x0) * 1.25, ((y1 - y0) * 1.4 * W) / H, 60));
  }

  function groups(box) {
    const out = [];
    for (const i of items) {
      const [px, py] = place(i.x, i.y, box);
      if (px < -20 || py < -20 || px > box.W + 20 || py > box.H + 20) continue;
      const near = out.find((g) => Math.hypot(g.px - px, g.py - py) < TOUCH);
      if (near) near.items.push(i); else out.push({ px, py, items: [i] });
    }
    return out;
  }

  const apart = (list) => Math.max(...list.map((i) => Math.hypot(i.x - list[0].x, i.y - list[0].y))) > 0.4;

  function detail(i) {
    const about = [T(i.country), T(i.stage), i.metals.map((m) => T(m)).join(", ")].filter(Boolean).join(" · ");
    return `<section><strong>${esc(i.name)}</strong>${i.company ? `<small>${esc(i.company)} · ${esc(i.ticker)}</small>` : ""}<small>${esc(about)}</small>
      <dl>${i.facts.map(([k, v]) => (k ? `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>` : `<div class="from">${esc(v)}</div>`)).join("")}</dl>
      ${i.source ? `<a href="${esc(i.source)}" target="_blank" rel="noopener noreferrer">${T("Ver los recursos en su web")}</a>` : ""}
      ${/^https:\/\//.test(i.where) ? `<a href="${esc(i.where)}" target="_blank" rel="noopener noreferrer">${T("Ver de dónde sale la ubicación")}</a>` : ""}
      ${i.review ? `<a href="${esc(i.review)}">${T("Ver las frases y los documentos")}</a>` : ""}
      ${i.fill ? `<a href="${esc(i.fill)}">${T("Buscar los datos que faltan")}</a>` : ""}
      ${i.url ? `<a href="${esc(i.url)}">${T("Abrir la ficha de la compañía")}</a>` : ""}</section>`;
  }

  function open(group) {
    clearTimeout(closing);
    const many = group.items.length > 1 && apart(group.items);
    put(bubble, many
      ? `<strong>${T("{1} proyectos", group.items.length)}</strong><small>${esc(some(group.items.map((i) => i.name), 6))}</small><small>${T("Pulsa para acercarte.")}</small>`
      : group.items.map(detail).join(""));
    bubble.hidden = false;
    const { W, H } = size(), w = bubble.offsetWidth, h = bubble.offsetHeight;
    const right = group.px + 14 + w < W;
    bubble.style.left = `${Math.max(4, right ? group.px + 14 : group.px - 14 - w)}px`;
    bubble.style.top = `${Math.max(4, Math.min(H - h - 4, group.py - 24))}px`;
  }

  function close() { clearTimeout(closing); bubble.hidden = true; pinned = null; }
  // Deja tiempo para llevar el ratón hasta el cuadro.
  function leave() { clearTimeout(closing); if (!pinned) closing = setTimeout(close, 250); }

  function names(box) {
    const deep = view.w < 90 ? 6 : view.w < 200 ? 5 : 3, used = [], out = [];
    for (const [x, y, rank, es, en] of cities) {
      if (rank > deep || out.length > 40) break;
      const [px, py] = place(x, y, box), name = (LANGUAGE !== "es" && en) || es, w = name.length * 7 + 10;
      if (px < 0 || py < 8 || px + w > box.W || py > box.H - 8) continue;
      if (used.some((u) => Math.abs(u.py - py) < 18 && px < u.px + u.w && u.px < px + w)) continue;
      used.push({ px, py, w });
      out.push(`<span data-s="left:${px.toFixed(1)}px;top:${py.toFixed(1)}px">${esc(name)}</span>`);
    }
    return out.join("");
  }

  function scale({ W }) {
    const lat = 80 - (view.y + view.h / 2) / 4.8, unit = (111.32 * Math.cos((lat * Math.PI) / 180)) / 4;
    const room = (view.w * unit * 130) / W, base = 10 ** Math.floor(Math.log10(room));
    const step = [5, 2, 1].find((k) => k * base <= room) * base;
    km.textContent = `${num(step)} km`;
    km.style.width = `${(step / unit / view.w) * W}px`;
  }

  function draw() {
    frame = 0;
    const box = size();
    svg.setAttribute("viewBox", `${view.x} ${view.y} ${view.w} ${view.h}`);
    put(towns, view.w < 450 ? names(box) : "");
    scale(box);
    const held = document.activeElement?.closest?.(".marks") === marks ? document.activeElement.dataset.id : null;
    const all = groups(box);
    put(marks, all.map((g, n) => {
      const one = g.items[0], many = g.items.length > 1;
      const text = many ? `${T("{1} proyectos", g.items.length)}: ${some(g.items.map((i) => i.name), 6)}` : `${one.name}. ${T(one.stage)}. ${one.company || ""}`;
      return `<button type="button" data-n="${n}" data-id="${one.id}" ${many ? 'class="many"' : `data-metal="${esc(one.metals[0] || "")}" class="${one.stage === "Producción" ? "made" : ""}"`} aria-label="${esc(text)}" data-s="left:${g.px.toFixed(1)}px;top:${g.py.toFixed(1)}px">${many ? g.items.length : ""}</button>`;
    }).join(""));
    for (const b of marks.children) {
      const g = all[b.dataset.n];
      b.onpointerenter = (e) => { if (e.pointerType === "mouse" && !pinned) open(g); };
      b.onpointerleave = leave;
      b.onfocus = () => { if (!pinned && b.matches(":focus-visible")) open(g); };
      b.onblur = leave;
      b.onclick = () => {
        if (g.items.length > 1 && apart(g.items)) { close(); fit(g.items); } else { pinned = g.items[0].id; open(g); }
      };
      if (b.dataset.id === held) b.focus({ preventScroll: true });
    }
    if (pinned === null) { if (!bubble.hidden) close(); return; }
    const own = all.find((g) => g.items.some((i) => i.id === pinned));
    if (own) open(own.items.length > 1 && apart(own.items) ? { ...own, items: own.items.filter((i) => i.id === pinned) } : own); else close();
  }

  // --- Ratón, dedos y teclado ---
  const fingers = new Map();
  let moved = false;
  const at = (e) => { const r = sea.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  sea.onpointerdown = (e) => {
    if (e.target.closest(".marks button, .bubble") || (e.pointerType === "mouse" && e.button)) return;
    fingers.set(e.pointerId, at(e));
    moved = false;
    sea.setPointerCapture(e.pointerId);
  };
  sea.onpointermove = (e) => {
    const before = fingers.get(e.pointerId);
    if (!before) return;
    const now = at(e), { W, H } = size(), other = [...fingers].find(([id]) => id !== e.pointerId)?.[1];
    if (Math.hypot(now[0] - before[0], now[1] - before[1]) > 2) moved = true;
    fingers.set(e.pointerId, now);
    if (other) {
      const gap = (p) => Math.max(10, Math.hypot(p[0] - other[0], p[1] - other[1]));
      zoom(gap(before) / gap(now), (now[0] + other[0]) / 2, (now[1] + other[1]) / 2);
    } else {
      look(view.x + view.w / 2 - ((now[0] - before[0]) / W) * view.w, view.y + view.h / 2 - ((now[1] - before[1]) / H) * view.h, view.w);
    }
  };
  sea.onpointerup = sea.onpointercancel = (e) => { if (fingers.delete(e.pointerId) && !moved) close(); };
  sea.ondblclick = (e) => { if (!e.target.closest(".marks button, .bubble")) zoom(0.5, ...at(e)); };
  // Sin pulsar antes el mapa, la rueda sigue moviendo la página.
  sea.addEventListener("wheel", (e) => {
    if (e.target.closest(".bubble") || !(sea.matches(":focus-within") || e.ctrlKey)) return;
    e.preventDefault();
    zoom(Math.exp(Math.max(-1, Math.min(1, e.deltaY / 240))), ...at(e));
  }, { passive: false });
  sea.onkeydown = (e) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (e.key === "Escape") close();
    else if (e.key === "+" || e.key === "-") zoom(e.key === "+" ? 0.6 : 1.7);
    else if (step && !e.target.closest(".bubble")) look(view.x + view.w * (0.5 + step[0] * 0.2), view.y + view.h * (0.5 + step[1] * 0.2), view.w);
    else return;
    e.preventDefault();
  };
  bubble.onpointerenter = () => clearTimeout(closing);
  bubble.onpointerleave = leave;
  for (const b of el.querySelectorAll(".zoom button")) b.onclick = () => (b.dataset.z === "all" ? (close(), fit(items)) : zoom(b.dataset.z === "in" ? 0.5 : 2));
  new ResizeObserver(() => { if (sea.clientWidth) look(view.x + view.w / 2, view.y + view.h / 2, view.w); }).observe(sea);

  backdrop.then((b) => {
    for (const [name, d] of [["land", b.tierra], ["lakes", b.lagos], ["states", b.provincias]]) svg.querySelector(`.${name}`).setAttribute("d", d);
    cities = b.ciudades;
    frame ||= requestAnimationFrame(draw);
  }).catch(() => { el.textContent = T("No se ha podido cargar el mapa."); });

  return {
    // Solo vuelve a encuadrar si cambian los proyectos.
    show(list) {
      items = list.filter((i) => i.at).map((i, id) => ({ ...i, id: String(id), x: spot(i.at)[0], y: spot(i.at)[1] }));
      const metals = [...new Set(items.map((i) => i.metals[0]).filter(Boolean))];
      put(el.querySelector(".legend"), metals.map((m) => `<span><i data-metal="${esc(m)}"></i>${esc(T(m))}</span>`).join("") +
        `<span><i class="made"></i>${T("En producción")}</span><span><i class="ring"></i>${T("Otra fase")}</span>`);
      const now = JSON.stringify(items.map((i) => [i.name, i.x, i.y]));
      if (now !== signature) { signature = now; close(); fit(items); }
      return items;
    },
    find(name, company) {
      const i = items.find((x) => x.name === name && x.company === company);
      if (i) { pinned = i.id; look(i.x, i.y, Math.min(view.w, 60)); }
    },
  };
}
