// El asistente de ayuda. No se envía nada hasta pulsar «Preguntar» dentro del panel. La conversación
// vive en esta pestaña (sessionStorage) y se borra al salir: la aplicación no la guarda.
"use strict";

(() => {
  const panel = document.getElementById("ask"), opener = document.getElementById("ask-open");
  const log = document.getElementById("ask-log"), form = document.getElementById("ask-form");
  const notice = document.getElementById("ask-notice"), clear = document.getElementById("ask-clear");
  const include = document.getElementById("ask-with"), box = include.querySelector("input");
  const who = document.getElementById("ask-who"), choice = who.querySelector("select");
  const text = form.querySelector("textarea"), send = form.querySelector("button");
  const KEY = `ayuda:${panel.dataset.user}`, CHOSEN = `ayuda-ia:${panel.dataset.user}`, TURNS = 4, LONGEST = 4000;
  let state = null, busy = false;

  function load() {
    try { return JSON.parse(sessionStorage.getItem(KEY)) || []; } catch { return []; }
  }
  function save(turns) {
    try { sessionStorage.setItem(KEY, JSON.stringify(turns.slice(-20))); } catch { /* sin sitio */ }
  }
  let turns = load();

  // La IA elegida se recuerda en este navegador. Si ya no está, se vuelve a la primera.
  function remembered() {
    try { return localStorage.getItem(CHOSEN); } catch { return null; }
  }
  const current = () => state.ias.find((x) => x.ia === choice.value) || state.ias[0];

  function make(tag, content, name) {
    const node = document.createElement(tag);
    if (content) node.textContent = content;  // nunca HTML: lo escribe una IA
    if (name) node.className = name;
    return node;
  }

  function prose(answer) {
    const out = [];
    for (const line of answer.split("\n").map((x) => x.trim()).filter(Boolean)) {
      if (/^[-•] /.test(line)) {
        if (out.at(-1)?.tagName !== "UL") out.push(make("ul"));
        out.at(-1).append(make("li", line.slice(2)));
      } else out.push(make("p", line));
    }
    return out;
  }

  function reply(turn) {
    const node = make("div", "", "ask-reply");
    node.append(...prose(turn.respuesta));
    if (turn.dudas.length) {
      node.append(make("p", T("Estas cifras no están en el análisis, compruébalas: {1}.", turn.dudas.join("; ")), "warn"));
    }
    if (turn.pantallas.length) {
      const go = make("div", "", "ask-go");
      for (const x of turn.pantallas) {
        const link = make("a", T("Ir a {1}", x.nombre), "button");
        link.href = x.ir;
        go.append(link);
      }
      node.append(go);
    }
    node.append(make("small", T("{1}. Costó {2} USD como mucho. Puede equivocarse.", turn.modelo, turn.coste)));
    return node;
  }

  function tips() {
    const node = make("div", "", "ask-tips");
    node.append(make("p", T("Pregunta cómo usar la aplicación o qué significa lo que ves.")));
    const about = state.compania
      ? [T("¿Por qué sale este valor por acción?"), T("¿Qué supuesto pesa más en el resultado?"), T("¿Qué debería comprobar antes de fiarme?")]
      : [T("¿Qué puedo hacer en esta pantalla?"), T("¿Cómo se calcula lo que veo aquí?"), T("¿Qué necesito para analizar una compañía?")];
    for (const tip of about) {
      const button = make("button", tip);
      button.type = "button";
      button.addEventListener("click", () => { text.value = tip; text.focus(); });
      node.append(button);
    }
    return node;
  }

  function draw(...last) {
    const past = turns.flatMap((t) => [make("p", t.pregunta, "ask-said"), reply(t)]);
    log.replaceChildren(...(past.length || last.length || !state?.activa ? past : [tips()]), ...last);
    clear.hidden = !turns.length;
    // Una respuesta larga se empieza a leer por la pregunta, no por el final.
    const said = [...log.querySelectorAll(".ask-said")].at(-1);
    log.scrollTop = said ? said.offsetTop - log.offsetTop - 12 : 0;
  }

  function tell() {
    const analysis = state.compania && box.checked;
    const what = analysis
      ? T("Se envía tu pregunta, esta conversación y el análisis de {1}, no tu cartera.", state.compania)
      : T("Se envía tu pregunta, esta conversación y el nombre de la pantalla, no tu cartera.");
    const ia = current();
    const where = ia.local ? T("A {1}, en este equipo.", ia.proveedor) : T("A {1}, en {2}.", ia.proveedor, ia.servidor);
    const cost = T("Unos {1} USD por pregunta.", analysis ? ia.coste_analisis : ia.coste);
    notice.textContent = [what, where, cost].join(" ");
  }

  function off() {
    const node = make("div", "", "ask-reply"), link = make("a", T("Conectar una IA en Ajustes"), "button");
    link.href = "/ajustes?abrir=ia#ia";
    node.append(make("p", state.problema || T("El asistente necesita una conexión con una IA, y está apagada. Cada pregunta tiene un coste pequeño, que cobra el proveedor.")), link);
    return node;
  }

  function fail(message) {
    return make("p", message || T("La aplicación no contesta. Vuelve a cargar la página."), "bad");
  }

  async function open() {
    panel.hidden = false;
    opener.hidden = true;
    opener.setAttribute("aria-expanded", "true");
    document.getElementById("ask-close").focus();
    try {
      const response = await fetch(`/ayuda?pantalla=${encodeURIComponent(location.pathname)}`);
      if (!response.ok || response.redirected) throw new Error();
      state = await response.json();
    } catch {
      state = null;
      draw(fail());
      return;
    }
    // Puede haberse conectado, o quitado, desde otra pestaña.
    for (const node of [opener, panel]) node.classList.toggle("off", !state.activa);
    document.getElementById("ask-off").hidden = state.activa;
    form.hidden = !state.activa;
    if (!state.activa) { draw(off()); return; }
    include.hidden = !state.compania;
    if (state.compania) include.querySelector("span").textContent = T("Incluir el análisis de {1}", state.compania);
    const before = remembered();
    choice.replaceChildren(...state.ias.map((x) => new Option(x.nombre, x.ia, false, x.ia === before)));
    who.hidden = state.ias.length < 2;
    tell();
    if (!busy) draw();
    text.focus();
  }

  function close() {
    panel.hidden = true;
    opener.hidden = false;
    opener.setAttribute("aria-expanded", "false");
    opener.focus();
  }

  async function ask() {
    const pregunta = text.value.trim();
    if (!pregunta || busy) return;
    busy = send.disabled = clear.disabled = choice.disabled = true;
    panel.classList.remove("answered");
    panel.classList.add("thinking");
    draw(make("p", pregunta, "ask-said"), make("p", T("Pensando…"), "hint"));
    let error = "";
    try {
      const response = await fetch("/ayuda", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({
          pregunta, ia: current().ia, pantalla: location.pathname, incluir: Boolean(state.compania) && box.checked,
          antes: turns.slice(-TURNS).map((t) => ({ pregunta: t.pregunta, respuesta: t.respuesta.slice(0, LONGEST) })),
        }),
      });
      const found = response.redirected ? {} : await response.json().catch(() => ({}));
      if (response.ok && found.respuesta) {
        turns.push({ pregunta, ...found });
        save(turns);
        text.value = "";
      } else error = found.error || T("La aplicación no contesta. Vuelve a cargar la página.");
    } catch { error = T("La aplicación no contesta. Vuelve a cargar la página."); }
    busy = send.disabled = clear.disabled = choice.disabled = false;
    panel.classList.remove("thinking");
    if (!error) panel.classList.add("answered");
    // La pregunta fallida sigue escrita, para corregirla o repetirla.
    draw(...(error ? [fail(error)] : []));
  }

  opener.addEventListener("click", open);
  document.getElementById("ask-close").addEventListener("click", close);
  clear.addEventListener("click", () => { turns = []; save(turns); draw(); text.focus(); });
  box.addEventListener("change", tell);
  choice.addEventListener("change", () => {
    try { localStorage.setItem(CHOSEN, choice.value); } catch { /* se elige otra vez */ }
    tell();
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); ask(); });
  text.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); }
  });
  panel.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.stopPropagation(); close(); }
  });
  document.querySelector('form[action="/salir"]')?.addEventListener("submit", () => {
    try { sessionStorage.removeItem(KEY); } catch { /* nada que borrar */ }
  });
  opener.hidden = false;
})();
