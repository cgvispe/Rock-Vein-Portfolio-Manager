// El buscador de la ayuda. Busca en el texto que ya está en la página: no se envía nada.
"use strict";

(() => {
  const box = document.getElementById("guide-find"), input = box.querySelector("input");
  const count = document.getElementById("guide-count");
  const links = new Map([...document.querySelectorAll(".guide-side nav a")].map((a) => [a.hash.slice(1), a]));
  const sections = [...document.querySelectorAll(".guide-text section")];
  // Sin tildes ni mayúsculas, letra a letra, para que las posiciones valgan en el texto original.
  const plain = (text) => Array.from({ length: text.length }, (_, i) =>
    text[i].normalize("NFD")[0].toLowerCase()[0]).join("");
  const texts = sections.map((s) => plain(s.textContent));

  function mark(words) {
    if (!window.CSS?.highlights) return;
    CSS.highlights.delete("guia");
    const ranges = [];
    for (const section of words.length ? sections.filter((s) => !s.hidden) : []) {
      const walker = document.createTreeWalker(section, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const node = walker.currentNode, text = plain(node.data);
        for (const word of words) {
          for (let at = text.indexOf(word); at >= 0; at = text.indexOf(word, at + word.length)) {
            const range = new Range();
            range.setStart(node, at);
            range.setEnd(node, at + word.length);
            ranges.push(range);
          }
        }
      }
    }
    if (ranges.length) CSS.highlights.set("guia", new Highlight(...ranges));
  }

  function search() {
    const words = plain(input.value).split(/\s+/).filter((x) => x.length > 1);
    let found = 0;
    sections.forEach((section, i) => {
      const fits = words.every((w) => texts[i].includes(w));
      section.hidden = !fits;
      links.get(section.id).parentElement.hidden = !fits;
      found += fits;
    });
    for (const group of document.querySelectorAll(".guide-side nav > div")) {
      group.hidden = !group.querySelector("li:not([hidden])");
    }
    count.hidden = !words.length;
    count.textContent = !found ? T("Nada con esas palabras. Prueba con otras o pregunta al asistente.")
      : found === 1 ? T("1 apartado") : T("{1} apartados", found);
    mark(words);
  }

  input.addEventListener("input", search);
  // Un enlace a un apartado escondido por la búsqueda la quita.
  addEventListener("hashchange", () => {
    const target = document.getElementById(location.hash.slice(1));
    if (target?.hidden) { input.value = ""; search(); target.scrollIntoView(); }
  });

  // En el índice se señala el apartado que se está leyendo.
  const seen = new Set();
  const watcher = new IntersectionObserver((entries) => {
    for (const e of entries) seen[e.isIntersecting ? "add" : "delete"](e.target);
    const now = sections.find((s) => seen.has(s));
    if (!now) return;
    for (const [id, link] of links) {
      if (id === now.id) link.setAttribute("aria-current", "true"); else link.removeAttribute("aria-current");
    }
  }, { rootMargin: "0px 0px -70% 0px" });
  for (const section of sections) watcher.observe(section);
  box.hidden = false;
})();
