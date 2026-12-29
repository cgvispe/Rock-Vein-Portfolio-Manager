// Idioma de la página. Las frases se escriben en español y `T` las cambia si hay traducción:
// T("Desde el {1}", dia). Las traducciones vienen en la propia página y salen de data/idiomas.
"use strict";

const LANGUAGE = document.documentElement.lang || "es";
const LOCALE = LANGUAGE === "es" ? "es-ES" : "en-US";
const TEXTS = JSON.parse(document.getElementById("textos")?.textContent || "{}");
const T = (text, ...values) =>
  (TEXTS[text] ?? text).replace(/\{(\d+)\}/g, (_, n) => values[n - 1]);
// «12,5 %» en español y «12.5%» en inglés.
const PERCENT = LANGUAGE === "es" ? " %" : "%";
