// Pantalla «Mercado»: cambia de indicador y de periodo con los datos que ya trae la página.
// Usa las funciones de panel.js, que se carga antes.
"use strict";

function market(data) {
  const spans = { "6 meses": 183, "1 año": 366, "3 años": 1100 };
  const state = { key: $("pick").value, span: "1 año" };

  function draw() {
    const s = data[state.key], last = time(s.points[s.points.length - 1][0]);
    const points = s.points.filter((p) => last - time(p[0]) <= spans[state.span] * 864e5);
    put($("spans"), Object.keys(spans).map((k) => `<button data-k="${k}" aria-pressed="${k === state.span}">${T(k)}</button>`).join(""));
    for (const b of $("spans").children) b.onclick = () => { state.span = b.dataset.k; draw(); };
    trendChart($("line"), $("legend"), points, s);
    for (const a of document.querySelectorAll("[data-series]")) a.hidden = a.dataset.series !== state.key;
    for (const a of document.querySelectorAll(".gauges a")) a.setAttribute("aria-current", a.dataset.key === state.key);
    $("pick").value = state.key;
  }

  $("pick").onchange = () => { state.key = $("pick").value; draw(); };
  for (const a of document.querySelectorAll(".gauges a")) a.addEventListener("click", () => { state.key = a.dataset.key; draw(); });
  draw();
}

const pulse = read("mercado");
if (pulse) market(pulse);
