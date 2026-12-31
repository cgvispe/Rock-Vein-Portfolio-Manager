// Precios en directo de esta pantalla. Pregunta a la propia aplicación y guarda solo precios recibidos:
// si no llega ninguno nuevo, nada se mueve. La respuesta es igual para todos: no dice ni pregunta qué
// tiene la persona. Lo usan directo.js y sesion.js, y necesita panel.js.
"use strict";

const Live = (() => {
  const FAST = 2000, CALM = 5000, IDLE = 30000; // con canal continuo, por vueltas y todo cerrado
  const GAP = 15 * 60e3; // más tiempo sin precios se dibuja como un hueco
  const METAL = "metal:", calm = matchMedia("(prefers-reduced-motion: reduce)");
  const values = new Map(), trails = new Map();
  let state = read("feed"), ahead = 0, last = state.ahora;
  let timer, busy = false, paused = false, failed = false, show = () => {}, whole = new Set();

  const now = () => Date.now() + ahead; // la hora de la aplicación, por si el reloj del equipo va mal
  const session = (key) => state.sesiones[key.startsWith(METAL) ? METAL : "bolsa"];
  const change = (v) => (v.previo ? v.precio / v.previo - 1 : null);
  const fresh = (key, v) => v.hora >= session(key)[0]; // de la última sesión, no de otro día
  const price = (v) => num(v.precio, v.precio >= 10 ? 2 : 3);
  const move = (v) => (change(v) === null ? "" : pct(change(v), 2));
  const clock = (ms, seconds) => new Date(ms).toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit", ...(seconds && { second: "2-digit" }) });

  function age(ms) {
    const s = Math.max(0, Math.round((now() - ms) / 1000));
    if (s < 60) return T("hace {1} s", s);
    if (s < 3600) return T("hace {1} min", Math.floor(s / 60));
    if (s < 86400) return T("hace {1} h", Math.floor(s / 3600));
    return day(new Date(ms).toISOString().slice(0, 10));
  }

  function lasts(s) {
    return s < 60 ? T("{1} s de retraso", s) : T("{1} min de retraso", Math.round(s / 60));
  }

  // Se ilumina un instante cuando el precio cambia, y solo entonces.
  function flash(el, up) {
    if (!el || calm.matches) return;
    const color = getComputedStyle(el).getPropertyValue(up ? "--tile-up" : "--tile-down");
    el.animate([{ backgroundColor: color }, { backgroundColor: "transparent" }], { duration: 1200, easing: "ease-out" });
  }

  function take(data, quiet) {
    state = { ...state, ...data };
    ahead = data.ahora - Date.now();
    last = data.ahora;
    if (data.recorridos) for (const [key, points] of Object.entries(data.recorridos)) if (!whole.has(key)) trails.set(key, points);
    const moved = [];
    for (const [key, v] of Object.entries(data.valores)) {
      const old = values.get(key);
      values.set(key, v);
      if (old && old.hora > v.hora) values.set(key, old);
      const trail = trails.get(key) || trails.set(key, []).get(key);
      const end = trail[trail.length - 1];
      if (v.hora && v.hora >= session(key)[0] && (!end || v.hora > end[0])) trail.push([v.hora, v.precio]);
      while (trail.length && trail[0][0] < session(key)[0]) trail.shift();
      if (old && !quiet && v.hora > old.hora && v.precio !== old.precio) moved.push([key, v, v.precio - old.precio]);
    }
    return moved.sort((a, b) => a[1].hora - b[1].hora);
  }

  // Levanta el trazo donde falta más de un cuarto de hora.
  const trace = (points, x, y, gap = GAP) => points.map((p, i) =>
    `${i && p[0] - points[i - 1][0] <= gap ? "L" : "M"}${x(p[0]).toFixed(2)} ${y(p[1]).toFixed(2)}`).join("");

  // La línea del día de un valor, sin ejes.
  function spark(key, v) {
    const points = trails.get(key) || [];
    if (points.length < 2) return "";
    const [t0, t1] = session(key), all = points.map((p) => p[1]).concat(v.previo ? [v.previo] : []);
    const lo = Math.min(...all), hi = Math.max(...all);
    const x = (t) => ((t - t0) / (t1 - t0)) * 100, y = (p) => (hi === lo ? 14 : 26 - ((p - lo) / (hi - lo)) * 24);
    return `<svg viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true">${v.previo ? `<path class="mean" d="M0 ${y(v.previo)}H100"/>` : ""}<path class="${tone(change(v))}" d="${trace(points, x, y, Math.max(GAP, (t1 - t0) / 20))}"/></svg>`;
  }

  // Una gráfica con ejes. `base` es el nivel de partida, `tag` lo que se escribe junto al último punto y
  // `pointer` dónde está el ratón, en tanto por ciento, para no perderlo al volver a dibujar.
  function plot(el, points, { t0, t1, live, base, stretch, tag, tone, pointer, label, value, more = () => "", axis = axisNumber }) {
    const seen = points.map((p) => p[1]).concat(stretch && base !== null ? [base] : []);
    const scale = ticks(Math.min(...seen), Math.max(...seen)), lo = scale[0], hi = scale[scale.length - 1];
    const x = (t) => ((t - t0) / (t1 - t0)) * 100, y = (p) => (1 - (p - lo) / (hi - lo)) * 100;
    const end = points[points.length - 1], before = base !== null && base >= lo && base <= hi;
    put(el, scale.filter((p) => Math.abs(y(p) - y(end[1])) * el.clientHeight > 1900).map((p) => `<div class="tick" data-s="top:${y(p)}%"><span>${axis(p, scale[1] - scale[0])}</span></div>`).join("") +
      `<svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="${esc(label)}">${before ? `<path class="mean" d="M0 ${y(base)}H100"/>` : ""}<path class="line" d="${trace(points, x, y)}"/></svg>` +
      `<i class="dot${live ? " beat" : ""}" data-s="left:${x(end[0])}%;top:${y(end[1])}%"></i><b class="tag ${tone}" data-s="top:${y(end[1])}%">${tag}</b>` +
      [0, 0.25, 0.5, 0.75, 1].map((k) => `<span class="day ${k === 0 ? "first" : k === 1 ? "last" : k !== 0.5 ? "between" : ""}" data-s="left:${k * 100}%">${clock(t0 + (t1 - t0) * k)}</span>`).join("") +
      '<div class="cross" hidden><div class="tip"></div></div>');
    if (pointer === null) return;
    const p = points.reduce((a, b) => (Math.abs(x(b[0]) - pointer) < Math.abs(x(a[0]) - pointer) ? b : a));
    const cross = el.querySelector(".cross"), tip = el.querySelector(".tip");
    cross.hidden = false;
    cross.style.left = `${x(p[0])}%`;
    tip.className = x(p[0]) > 55 ? "tip left" : "tip";
    put(tip, `${clock(p[0])}<strong>${value(p[1])}</strong>${more(p[1]) ? `<div>${more(p[1])}</div>` : ""}`);
  }

  function follow(el, tell) {
    el.onpointermove = (event) => {
      const box = el.getBoundingClientRect();
      tell(((event.clientX - box.left) / box.width) * 100);
    };
    el.onpointerleave = () => tell(null);
  }

  function strip() {
    const b = state.bolsa, m = state.metales, name = (text, on) => `<strong${on ? ' class="live"' : ""}>${esc(text)}</strong> `;
    put($("metales"), name(m.abierto ? T("Metales abiertos") : T("Metales cerrados por el fin de semana"), m.abierto && !m.aviso) +
      `<small>${m.aviso ? `${esc(m.aviso)} ${T("Se vuelve a intentar solo.")}` : m.abierto ? T("Un precio cada 30 segundos") : ""}</small>`);
    $("bolsa").hidden = !b;
    if (!b) return;
    const how = b.seguidos ? T("Han llegado en continuo {1} de {2} valores en los dos últimos minutos", b.seguidos, b.pedidos) + (b.rechazados ? `. ${T("Finnhub no admite la lista entera")}` : "") : b.vivo ? T("Por vueltas, cada uno o dos minutos") : "";
    put($("bolsa"), name(b.vivo ? T("Bolsa de EE. UU. en directo") : b.abre ? T("Bolsa de EE. UU. cerrada") : T("Sin operaciones recientes en EE. UU."), b.vivo) +
      `<small>${[how, b.retraso !== null ? lasts(b.retraso) : "", b.abre && !b.vivo ? T("Próxima apertura prevista: {1}, hora local", new Date(b.abre).toLocaleString(LOCALE, { weekday: "long", hour: "2-digit", minute: "2-digit" })) : ""].filter(Boolean).join(". ")}</small>` +
      (b.aviso ? `<small class="warn">${esc(b.aviso)} ${T("Se vuelve a intentar solo.")}</small>` : ""));
  }

  async function get(url) {
    const response = await fetch(url);
    // Si la sesión ha caducado, la respuesta es la pantalla de entrada.
    if (!response.ok || response.redirected) throw new Error("sin respuesta");
    return response.json();
  }

  // El recorrido de un valor minuto a minuto, en vez del resumen que trae la página.
  async function path(key) {
    const points = await get(`/mercado/recorrido?valor=${encodeURIComponent(key)}`);
    const end = points.length ? points[points.length - 1][0] : 0;
    // El recorrido guardado llega hasta el minuto; lo de después ya está aquí.
    trails.set(key, points.concat((trails.get(key) || []).filter((p) => p[0] >= end + 60e3)));
    whole.add(key);
  }

  async function update() {
    clearTimeout(timer);
    if (document.hidden || paused || busy) return;
    busy = true;
    try {
      const away = now() - last > 60e3; // al volver a la pestaña hace falta el recorrido entero
      if (away) whole = new Set();
      const moved = take(await get(`/mercado/directo${away ? "" : `?desde=${last - 1000}`}`), away);
      strip();
      show(moved, away);
      failed = false;
    } catch { failed = true; }
    busy = false;
    $("parado").hidden = !failed;
    timer = setTimeout(update, state.bolsa?.seguidos ? FAST : state.bolsa?.vivo || state.metales.abierto || state.bolsa?.bajando ? CALM : IDLE);
  }

  // `onPrices` recibe los cambios de cada vuelta; `onSecond` hace envejecer las horas a la vista.
  function start(onPrices, onSecond) {
    show = onPrices;
    $("pausa").onclick = () => {
      paused = !paused;
      $("pausa").setAttribute("aria-pressed", paused);
      $("pausa").textContent = paused ? T("Reanudar") : T("Pausar");
      update();
    };
    document.addEventListener("visibilitychange", update);
    setInterval(() => { if (!document.hidden && !paused) onSecond(); }, 1000);
    strip();
    update();
  }

  take(state, true);
  return {
    GAP, calm, values, trails, now, session, change, fresh, price, move, clock, age, flash, trace, spark, plot, follow, path, start,
    again: () => { last = 0; }, // la próxima petición trae también los recorridos
  };
})();
