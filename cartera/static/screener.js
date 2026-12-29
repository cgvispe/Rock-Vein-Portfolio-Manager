// Screener: al cambiar un filtro pide la misma página y cambia solo los resultados.
// Sin JavaScript, el formulario y los enlaces hacen lo mismo recargando.
"use strict";

(() => {
  const form = document.getElementById("filtros");
  let turn = 0, timer;

  async function load(url) {
    const mine = ++turn, old = document.getElementById("resultados");
    old.setAttribute("aria-busy", "true");
    const side = old.querySelector(".table")?.scrollLeft || 0;
    try {
      const response = await fetch(url);
      // Si la sesión ha caducado, la respuesta es la pantalla de entrada.
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const fresh = page.getElementById("resultados");
      if (mine !== turn) return;
      if (!fresh) { location.href = url; return; }
      for (const on of old.querySelectorAll("[form=comparar]:checked")) {
        const same = fresh.querySelector(`[form=comparar][value="${CSS.escape(on.value)}"]`);
        if (same) same.checked = true;
      }
      old.replaceWith(fresh);
      const table = fresh.querySelector(".table");
      if (table) table.scrollLeft = side;
      dress();
      const was = document.querySelector(".ready"), now = page.querySelector(".ready");
      if (was && now) was.replaceWith(now);
      history.replaceState(null, "", url);
    } catch { if (mine === turn) location.href = url; }
  }

  function address() {
    const query = new URLSearchParams();
    for (const [k, v] of new FormData(form)) if (v.trim()) query.append(k, v.trim());
    return `/screener?${query}`;
  }

  // Lo mismo que escribe el servidor en cada desplegable.
  function counts() {
    for (const pick of form.querySelectorAll(".pick")) {
      const on = [...pick.querySelectorAll("input:checked:not([name=principal])")];
      const alone = on.length === 1 && on[0].name !== "mercado";
      pick.querySelector("summary span").textContent =
        alone ? T(on[0].value) : on.length ? T("{1} elegidos", on.length) : T("Todos");
    }
  }

  // Cuántas hay marcadas para comparar, y en el móvil, las primeras y un botón para el resto.
  function dress() {
    const all = document.querySelectorAll("[form=comparar]"), on = [...all].filter((x) => x.checked).length;
    const note = document.getElementById("marcadas"), table = document.querySelector("#resultados .table");
    if (note) note.textContent = on ? T("Marcadas: {1}", on) : "";
    if (!table || all.length <= 40 || table.parentElement.querySelector(".rest")) return;
    table.classList.add("short");
    const rest = document.createElement("button");
    rest.type = "button";
    rest.className = "quiet rest";
    rest.textContent = T("Ver las {1}", all.length);
    rest.onclick = () => { table.classList.remove("short"); rest.hidden = true; };
    table.after(rest);
  }
  document.addEventListener("change", (e) => { if (e.target.matches("[form=comparar]")) dress(); });
  dress();

  form.addEventListener("input", (e) => {
    if (e.target.matches("[type=checkbox], select")) return;
    clearTimeout(timer);
    timer = setTimeout(() => load(address()), 350);
  });
  form.addEventListener("change", (e) => {
    if (!e.target.matches("[type=checkbox], select")) return;
    counts();
    load(address());
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(timer); load(address()); });

  document.addEventListener("click", (e) => {
    for (const pick of form.querySelectorAll(".pick[open]")) if (!pick.contains(e.target)) pick.open = false;
    const link = e.target.closest("a[data-swap]");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
    e.preventDefault();
    load(link.href);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const pick = form.querySelector(".pick[open]");
    if (pick) { pick.open = false; pick.querySelector("summary").focus(); }
  });
  document.addEventListener("submit", async (e) => {
    if (!e.target.matches("[data-follow]")) return;
    e.preventDefault();
    const button = e.target.querySelector("button");
    button.disabled = true;
    try {
      const body = new FormData(e.target), list = document.getElementById("cartera");
      if (list) body.set("cartera", list.value);
      const response = await fetch(e.target.action, { method: "POST", body });
      if (!response.ok) throw new Error();
      const done = document.createElement("span");
      done.className = "soft";
      done.textContent = T("La sigues");
      e.target.replaceWith(done);
    } catch { button.disabled = false; button.textContent = T("Reintentar"); }
  });
})();
