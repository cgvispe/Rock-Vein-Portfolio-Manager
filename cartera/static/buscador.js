// Buscador de compañías de «Análisis». Filtra la lista que ya viene en la página: lo que se
// escribe no sale del navegador. Sin JavaScript, el formulario busca en la propia aplicación.
"use strict";

(() => {
  const data = document.getElementById("companias"), input = document.getElementById("buscar");
  if (!data || !input) return;
  const list = document.getElementById("sugerencias"), state = document.getElementById("encontradas");
  const plain = (v) => v.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const split = (v) => plain(v).replace(/'/g, "").split(/[^a-z0-9]+/).filter(Boolean);
  const join = (v) => plain(v).replace(/[^a-z0-9]/g, "");
  const ticker = (v) => plain(v).replace(/[ ./-]+/g, ".").replace(/^\.|\.$/g, "");
  const { items: raw, generic } = JSON.parse(data.textContent);
  const ready = (x) => ({
    ...x, words: split(x.n), tickers: x.t.map(plain), joined: join(x.n),
  });
  const items = raw.map(ready);
  // La lista de símbolos es larga: se pide a la propia aplicación al empezar a buscar.
  const mine = new Set(raw.flatMap((x) => x.x || []));
  let asked = false;
  function more() {
    if (asked) return;
    asked = true;
    fetch("/analisis/simbolos").then((r) => (r.ok ? r.json() : [])).then((rows) => {
      items.push(...rows.filter(([, , , k]) => !mine.has(k))
        .map(([n, t, b, k]) => ready({ n, t: [t], b, k, o: false, far: true })));
      if (document.activeElement === input) search();
    }).catch(() => { asked = false; });
  }
  const common = new Set(generic);
  let shown = [], active = -1;

  // Bolsa delante («TSXV: ABC») o detrás («ABC.V»). Las mismas reglas que `studies.find`.
  const BEFORE = /^(tsx|tsxv|tsx-v|cse|neo|cboe|nyse|nasdaq|amex|otc[a-z]*|asx|lse|aim)\s*:\s*/;
  const AFTER = /\.(v|to|cn|ne|ax|l|n|o)$/;

  const LEGAL = new Set(["inc", "corp", "corporation", "ltd", "limited", "plc"]);

  // Primero el símbolo exacto; luego las del usuario; luego el comienzo del nombre; luego un trozo.
  function rank(x, text, words) {
    const symbol = text.replace(BEFORE, "");
    const symbols = [ticker(symbol), ticker(symbol.replace(AFTER, ""))];
    if (symbols.some((t) => x.tickers.includes(t))) return x.far ? 1 : 0;
    const all = [...x.words, ...x.tickers], joined = join(text);
    const own = words.filter((w) => !LEGAL.has(w));
    if (own.length && own.every((w) => all.some((h) => h.startsWith(w)))) {
      return (x.o ? 2 : x.far ? 6 : 4) + (plain(x.n).startsWith(text) ? 0 : 1);
    }
    return joined.length > 2 && x.joined.includes(joined) ? 8 : -1;
  }

  // Una errata en palabras de cuatro letras o más, y dos a partir de ocho. Como `studies._alike`.
  function alike(a, b) {
    if (b.startsWith(a)) return true;
    const allowed = a.length < 4 ? 0 : a.length < 8 ? 1 : 2;
    if (a[0] !== b[0] || Math.abs(a.length - b.length) > allowed) return false;
    let row = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const next = [i];
      for (let j = 1; j <= b.length; j++) {
        next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      }
      row = next;
    }
    return row[b.length] <= allowed;
  }

  function close(words) {
    const own = words.filter((w) => !common.has(w));
    return own.length ? items.filter((x) => own.every((w) => x.words.some((h) => alike(w, h)))) : [];
  }

  function search() {
    const text = plain(input.value.trim()), words = split(input.value);
    shown = words.length
      ? items.map((x) => [rank(x, text, words), x]).filter(([r]) => r >= 0)
          .sort((a, b) => a[0] - b[0] || a[1].n.localeCompare(b[1].n)).slice(0, 8).map(([, x]) => x)
      : [];
    const exact = shown.length;
    if (words.length && !exact) shown = close(words).slice(0, 5);
    const count = shown.length;
    active = shown.length ? 0 : -1;
    list.replaceChildren(...shown.map((x, i) => {
      const option = document.createElement("li");
      option.id = `opcion-${i}`;
      option.setAttribute("role", "option");
      const name = document.createElement("strong"), about = document.createElement("small");
      name.textContent = x.n;
      about.textContent = [
        (x.b ? `${x.b}: ` : "") + x.t.join(", "), x.o ? (x.k ? T("tuya o en seguimiento") : T("ya analizada")) : "",
        exact ? "" : T("¿querías decir esta?"),
      ].filter(Boolean).join(" · ");
      option.append(name, about);
      option.addEventListener("mousedown", (e) => { e.preventDefault(); choose(x); });
      return option;
    }));
    mark();
    state.textContent = !words.length ? "" : exact
      ? count === 1 ? T("1 compañía") : T("{1} compañías", count)
      : count ? T("No la encuentro. Hay nombres parecidos.")
      : T("No la encuentro. Ábrelo en «No está en la lista», más abajo.");
    state.classList.toggle("sr", exact > 0 || !words.length);
  }

  function mark() {
    list.hidden = !shown.length;
    input.setAttribute("aria-expanded", String(shown.length > 0));
    [...list.children].forEach((o, i) => o.setAttribute("aria-selected", String(i === active)));
    if (active >= 0) input.setAttribute("aria-activedescendant", `opcion-${active}`);
    else input.removeAttribute("aria-activedescendant");
  }

  const choose = (x) => {
    location.href = `/analisis?${x.k ? "clave" : "compania"}=${encodeURIComponent(x.k || x.n)}`;
  };
  input.addEventListener("input", search);
  input.addEventListener("focus", () => { more(); search(); });
  input.addEventListener("blur", () => { shown = []; active = -1; mark(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { shown = []; active = -1; mark(); }
    if (!shown.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
      mark();
    }
    if (e.key === "Enter") { e.preventDefault(); choose(shown[active]); }
  });
})();
