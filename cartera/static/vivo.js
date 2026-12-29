// Precios que se actualizan solos mientras la pestaña está a la vista.
//   data-trozo="/ruta": se sustituye entero por lo que devuelva esa ruta.
//   data-vivo="clave" con hijos data-campo="precio|cambio|hora": se cambia solo el texto.
"use strict";

(() => {
  const EVERY = 30000;
  let timer, busy = false;

  async function get(url) {
    const response = await fetch(url);
    // Si la sesión ha caducado, la respuesta es la pantalla de entrada.
    if (!response.ok || response.redirected) throw new Error("sin respuesta");
    return response;
  }

  async function pieces() {
    for (const el of document.querySelectorAll("[data-trozo]")) {
      const html = await (await get(el.dataset.trozo)).text();
      if (el.innerHTML !== html) el.innerHTML = html;
    }
  }

  async function cells() {
    const all = document.querySelectorAll("[data-vivo]");
    if (!all.length) return;
    const quotes = await (await get("/cotizaciones")).json();
    for (const el of all) {
      const quote = quotes[el.dataset.vivo];
      if (!quote) continue;
      for (const field of el.querySelectorAll("[data-campo]")) {
        field.textContent = quote[field.dataset.campo];
        if (field.dataset.campo === "cambio") {
          field.classList.remove("up", "down");
          if (quote.tono) field.classList.add(quote.tono);
        }
      }
    }
  }

  async function update() {
    clearTimeout(timer);
    if (document.hidden || busy) return;
    busy = true;
    let failed = false;
    try {
      await Promise.all([pieces(), cells()]);
    } catch {
      failed = true;
    }
    busy = false;
    for (const el of document.querySelectorAll("[data-parado]")) el.hidden = !failed;
    timer = setTimeout(update, EVERY);
  }

  document.addEventListener("visibilitychange", update);
  update();
})();
