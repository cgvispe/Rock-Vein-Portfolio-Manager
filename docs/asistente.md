# Asistente de ayuda

La roca de abajo a la derecha, «Preguntar», está en todas las pantallas y abre un panel para preguntar cómo se usa la
aplicación o qué significa un análisis. Usa la conexión con la IA de «Ajustes»; sin ninguna, la roca está gris y quieta y el panel lleva allí. El código
está en `cartera/assistant.py` y `static/ayuda.js`.

## Qué se envía

Nada hasta pulsar «Preguntar» dentro del panel, que dice antes a quién va, qué lleva y cuánto suele costar.

| Se envía | No se envía |
|---|---|
| La pregunta y las cuatro anteriores con su respuesta | Posiciones, operaciones, importes, impuestos ni notas |
| La [ayuda](ayuda.md) en el idioma de las pantallas, igual para todos | El correo y el número de cuenta |
| El nombre de la pantalla, como «Cartera» | Qué compañía hay abierta en una ficha |
| El análisis abierto, solo si está terminado y la casilla sigue marcada: el trabajo de los agentes, la portada, los títulos de los documentos y los números que fijó la persona (rentabilidad y precios) | El texto completo de los documentos, sus instrucciones escritas y los demás análisis |

- Lo que escribe la persona sí sale. Si lleva su correo, su número de cuenta o una clave guardada, se para antes de
  enviarlo. No reconoce otros datos, como un importe o cuántos títulos se tienen.
- Con «Fiscalidad» o «Cartera» abiertas explica cómo se calcula lo que se ve, sin ver las cifras. Enviarlas sería otra
  decisión, que el responsable no ha tomado.
- La conversación se queda en la pestaña del navegador y se borra al salir.

## Cómo contesta

- Es una petición por pregunta, sin herramientas: no puede cambiar nada, navegar ni leer la base de datos.
- Con Claude usa el modelo que lee documentos (`AI_SEARCH_MODEL`, de inicio Sonnet), más barato que el de los agentes.
  Con otro proveedor, el modelo configurado.
- Con varias IA, «Contesta» deja elegir (`assistant.choices`): el modelo de lectura, el principal y las demás de la
  lista. Se recuerda en el navegador. Si la elegida ya no está, el panel vuelve a la primera y lo dice bajo la pregunta;
  una petición con una IA que no existe se rechaza, no se manda a otra. La IA nueva recibe las preguntas anteriores.
- La guía y el análisis van en la caché: con Claude, repreguntar en unos
  minutos cuesta menos.
- Cada pregunta respeta `AI_MAX_USD` y se anota en el consumo como «Preguntas al asistente».
- Si una cifra de la respuesta no está en lo enviado, el panel la señala. Comprueba que existe, no que la frase la
  interprete bien.
- Los enlaces de la respuesta salen de una lista fija de pantallas, y el texto se dibuja siempre como texto, no como HTML.

## Mantener la guía

El asistente solo sabe de la aplicación lo que dice la ayuda, que es la misma que se lee en `/guia`. Cómo se mantiene
está en [ayuda.md](ayuda.md).
