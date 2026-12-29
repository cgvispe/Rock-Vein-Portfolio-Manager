// Campana de alertas: pregunta cada minuto a la propia aplicación si hay avisos nuevos.
"use strict";

(() => {
  const count = document.getElementById("bell-count"), toast = document.getElementById("toast");
  if (!count) return;
  const title = document.title;
  let last;

  function show(n) {
    count.textContent = n;
    count.hidden = !n;
    document.title = n ? `(${n}) ${title}` : title;
  }

  async function ask() {
    try {
      const answer = await fetch("/alertas/nuevas", { headers: { Accept: "application/json" } });
      if (!answer.ok || answer.redirected) return;
      const news = await answer.json(), id = news.last ? news.last.id : 0;
      show(news.count);
      if (last !== undefined && id > last) {
        toast.textContent = T("Alerta nueva. {1}", news.last.title);
        toast.hidden = false;
        setTimeout(() => { toast.hidden = true; }, 15000);
      }
      last = Math.max(id, last || 0);
    } catch { /* la aplicación está apagada: se vuelve a probar en un minuto */ }
  }

  show(Number(count.textContent));
  ask();
  setInterval(ask, 60000);
})();
