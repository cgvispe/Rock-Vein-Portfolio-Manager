// Reloj de las bolsas de metales: franja del día y cuenta atrás. Los horarios vienen en la página y
// no pregunta nada a nadie. Necesita panel.js.
"use strict";

(() => {
  const data = read("horarios");
  if (!data) return;
  const ahead = data.ahora - Date.now(); // la hora de la aplicación, por si el reloj del equipo va mal
  const rows = [...document.querySelectorAll("[data-bolsa]")];

  function wait(ms) {
    const minutes = Math.max(1, Math.ceil(ms / 60e3)), hours = Math.floor(minutes / 60);
    if (hours >= 48) return T("{1} días", Math.floor(hours / 24));
    return hours ? T("{1} h y {2} min", hours, minutes % 60) : T("{1} min", minutes);
  }

  function draw() {
    const now = Date.now() + ahead;
    if (now >= data.dia[1]) data.dia = [data.dia[1], data.dia[1] + 864e5];
    const [start, end] = data.dia, at = (ms) => Math.min(1000, Math.max(0, (ms - start) / (end - start) * 1000));
    let open = 0;
    for (const row of rows) {
      const spans = data.bolsas[row.dataset.bolsa], current = spans.find(([a, b]) => a <= now && now < b);
      const next = spans.find(([a]) => a > now), change = current ? current[1] : next && next[0];
      open += Boolean(current);
      row.classList.toggle("on", Boolean(current));
      put(row.querySelector("svg"), '<rect class="day" width="1000" height="10"/>' + spans.filter(([a, b]) => b > start && a < end)
        .map(([a, b]) => `<rect class="span" x="${at(a)}" width="${at(b) - at(a)}" height="10"/>`).join("") + `<rect class="now" x="${at(now) - 1.5}" width="3" height="10"/>`);
      const text = !change ? "" : current ? T("Cierra en {1}", wait(change - now)) : T("Abre en {1}", wait(change - now));
      put(row.querySelector("p"), `<strong>${current ? T("Abierta") : T("Cerrada")}</strong> <small>${text}</small>`);
    }
    $("abiertas").textContent = T("Abiertas ahora: {1} de {2}", open, rows.length);
  }

  draw();
  setInterval(draw, 15e3);
})();
