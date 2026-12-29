document.getElementById("imprimir").addEventListener("click", () => window.print());
// En papel no se puede desplegar nada: el informe completo sale abierto.
document.querySelectorAll(".whole details").forEach((x) => { x.open = true; });
