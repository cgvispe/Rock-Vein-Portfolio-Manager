// Cabecera: el buscador de compañías, que se abre también con «/», y los desplegables.
// Se busca en la propia aplicación. Sin JavaScript, el formulario lleva a la ficha o al screener.
"use strict";

(() => {
  const box = document.getElementById("buscador");
  const input = box.querySelector("input"), list = box.querySelector("ul");
  let timer, turn = 0, active = 0, asked = "";

  function mark() {
    const options = [...list.querySelectorAll("[role=option]")];
    options.forEach((o, i) => o.setAttribute("aria-selected", String(i === active)));
    if (options.length) input.setAttribute("aria-activedescendant", options[active].id);
    else input.removeAttribute("aria-activedescendant");
    input.setAttribute("aria-expanded", String(options.length > 0));
    list.hidden = !list.children.length;
  }

  function option(found, i) {
    const item = document.createElement("li"), link = document.createElement("a");
    const symbols = document.createElement("small");
    item.id = `hallada-${i}`;
    item.setAttribute("role", "option");
    link.href = found.ir;
    link.tabIndex = -1;
    symbols.textContent = found.simbolos;
    link.append(found.nombre, symbols);
    item.append(link);
    return item;
  }

  function none() {
    const item = document.createElement("li"), text = document.createElement("p");
    text.textContent = T("Ninguna compañía coincide.");
    item.append(text);
    return item;
  }

  async function search() {
    const mine = ++turn, text = input.value.trim();
    let found = [];
    if (text) {
      try {
        const response = await fetch(`/buscar/lista?q=${encodeURIComponent(text)}`);
        if (!response.ok || response.redirected) return;
        found = await response.json();
      } catch { return; }
    }
    if (mine !== turn) return;
    active = 0;
    asked = text;
    list.replaceChildren(...(text && !found.length ? [none()] : found.map(option)));
    mark();
  }

  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 150); });
  input.addEventListener("keydown", (e) => {
    const links = list.querySelectorAll("a");
    if (!links.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length;
      mark();
    }
    // Recién escrito, la lista aún es de lo anterior: entonces decide el servidor.
    if (e.key === "Enter" && asked === input.value.trim()) { e.preventDefault(); location.href = links[active].href; }
  });
  // En el móvil las pestañas van en una fila que se desplaza: que se vea en cuál se está.
  const tabs = document.querySelector("header nav"), here = tabs.querySelector("[aria-current]");
  if (here) tabs.scrollLeft = here.offsetLeft - (tabs.clientWidth - here.offsetWidth) / 2;

  box.addEventListener("toggle", () => { if (box.open) input.focus(); });

  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey
        && !e.target.closest("input, textarea, select, [contenteditable]")) {
      e.preventDefault();
      box.open = true;
      input.select();
    }
    if (e.key !== "Escape") return;
    const menu = document.querySelector("header .menu[open]");
    if (menu) { menu.open = false; menu.querySelector("summary").focus(); }
  });
  document.addEventListener("click", (e) => {
    for (const menu of document.querySelectorAll("header .menu[open]")) {
      if (!menu.contains(e.target)) menu.open = false;
    }
  });
})();
