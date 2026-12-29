# Ayuda

El signo de interrogación de la cabecera abre `/guia` por el apartado de la pantalla en la que se está. Tiene índice y un
buscador que trabaja en el propio navegador. Se ve en español o en inglés según el idioma elegido en «Ajustes». No lee datos de
la persona ni envía nada.

El texto está en `cartera/data/ayuda.md` y `cartera/data/ayuda.en.md`, y lo dibuja `cartera/handbook.py`. Es el mismo que
recibe el [asistente](asistente.md), así que alargarlo encarece un poco cada pregunta.

## Cambiarla

- Cambia siempre los dos idiomas, en el mismo apartado y con los mismos elementos.
- El título de un apartado lleva su pantalla, `## Valores (/valores)`, o un nombre, `## Primeros pasos [inicio]`. El nombre no
  se traduce: es la dirección del apartado.
- Se puede usar `###`, listas, `**negrita**` y enlaces a pantallas, `[Ajustes](/ajustes)`. Nada más.
- Entre «comillas» solo va lo que se lee en la pantalla, tal cual; en inglés, entre “comillas”. Los nombres de otras webs van en
  negrita.

`tests/test_handbook.py` falla si falta una pantalla o una conexión, si los dos idiomas no tienen la misma forma o si se cita un
botón que ya no existe o no se llama así en inglés. No detecta una explicación anticuada: al cambiar una pantalla hay que leer
su apartado.
