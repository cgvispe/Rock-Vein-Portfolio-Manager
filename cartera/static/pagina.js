// Lo que comparten todas las pantallas: confirmar lo que no se puede deshacer, no enviar dos veces, seguir
// donde se estaba al volver de un botón, cerrar los avisos y ordenar tablas.
"use strict";

(() => {
  const PLACE = "sitio";

  // --- Volver al mismo punto tras un formulario que regresa a esta pantalla ---
  try {
    const was = JSON.parse(sessionStorage.getItem(PLACE));
    sessionStorage.removeItem(PLACE);
    if (was && was.path === location.pathname && !location.hash) scrollTo({ top: was.y, behavior: "instant" });
  } catch { /* sin sitio guardado, la página empieza arriba */ }

  // --- Avisos ---
  for (const note of document.querySelectorAll(".flash")) {
    const close = document.createElement("button");
    close.type = "button";
    close.className = "quiet";
    close.textContent = T("Cerrar");
    close.onclick = () => note.remove();
    note.append(close);
  }

  // --- Confirmar ---
  function ask(form, button) {
    const box = document.createElement("dialog"), text = document.createElement("p"), row = document.createElement("div");
    const no = document.createElement("button"), yes = document.createElement("button");
    box.className = "sure";
    text.id = "seguro";
    text.textContent = form.dataset.confirma;
    box.setAttribute("aria-labelledby", text.id);
    row.className = "row";
    no.type = yes.type = "button";
    no.className = "quiet";
    no.textContent = T("Cancelar");
    yes.className = "danger";
    yes.textContent = button ? button.textContent.trim() : T("Continuar");
    no.onclick = () => box.close();
    yes.onclick = () => { form.dataset.seguro = "1"; box.close(); form.requestSubmit(button || undefined); };
    box.onclose = () => box.remove();
    row.append(no, yes);
    box.append(text, row);
    document.body.append(box);
    box.showModal();
    no.focus();
  }

  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (form.dataset.confirma && !form.dataset.seguro) {
      e.preventDefault();
      ask(form, e.submitter);
      return;
    }
    delete form.dataset.seguro;
    if (form.method !== "post") return;
    // Después de los demás avisos de envío: si otro archivo se encarga de él, no se toca.
    setTimeout(() => {
      if (e.defaultPrevented) return;
      sessionStorage.setItem(PLACE, JSON.stringify({ path: location.pathname, y: scrollY }));
      if (!e.submitter) return;
      e.submitter.disabled = true;
      e.submitter.dataset.busy = "1";
    });
  });
  addEventListener("pageshow", () => {
    for (const b of document.querySelectorAll("[data-busy]")) { b.disabled = false; delete b.dataset.busy; }
  });

  // --- Ordenar tablas por columnas. `data-v` manda sobre lo que se lee en la celda ---
  function value(cell) {
    const text = cell.dataset.v ?? cell.textContent.trim();
    if (cell.dataset.v !== undefined) return text === "" ? null : Number(text);
    if (!cell.classList.contains("n")) return text.toLocaleLowerCase(LOCALE);
    const found = text.replace(/−/g, "-").match(/-?\d[\d.,]*/);
    if (!found) return null;
    const [group, point] = LANGUAGE === "es" ? [".", ","] : [",", "."];
    return Number(found[0].replaceAll(group, "").replace(point, "."));
  }

  for (const table of document.querySelectorAll("table.sortable")) {
    const heads = [...table.tHead.rows[0].cells], body = table.tBodies[0];
    heads.forEach((head, at) => {
      const button = document.createElement("button");
      button.type = "button";
      button.append(...head.childNodes);
      if (head.id) { button.id = head.id; head.removeAttribute("id"); }
      head.append(button);
      button.onclick = () => {
        const number = head.classList.contains("n"), now = head.getAttribute("aria-sort");
        const down = now ? now === "ascending" : number;
        for (const other of heads) other.removeAttribute("aria-sort");
        head.setAttribute("aria-sort", down ? "descending" : "ascending");
        // Lo que no tiene dato va siempre al final.
        const rows = [...body.rows].map((row) => [value(row.cells[at]), row]);
        rows.sort(([a], [b]) => {
          if (a === null || b === null) return (a === null) - (b === null);
          return (typeof a === "string" ? a.localeCompare(b, LOCALE) : a - b) * (down ? -1 : 1);
        });
        body.append(...rows.map(([, row]) => row));
      };
    });
  }
})();
