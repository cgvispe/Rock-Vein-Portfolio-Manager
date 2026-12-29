# Idiomas

La aplicación se escribe en español y se enseña en el idioma de cada persona. Las traducciones están en
un archivo por idioma, `cartera/data/idiomas/en.json`, y no se pide nada a ningún servicio.

En «Ajustes» hay dos elecciones: el idioma de las pantallas y el de lo que escribe la IA, que de inicio es el
mismo. Antes de entrar se usa el idioma del navegador; al salir se conserva el último usado, en la cookie de
sesión.

Se quedan como están:

- El informe fiscal para el gestor, siempre en español, y los nombres de tributos sin equivalente.
- Los análisis ya hechos y las notas de la IA, en el idioma en que se escribieron. La portada se enseña en el
  idioma de la pantalla si ya está traducida.
- Lo que escribe la persona y los archivos: un CSV usa siempre la coma decimal.
- Lo que se guarda en la base de datos, que es el texto español. Se traduce al enseñarlo, así que cambiar de
  idioma también cambia los avisos y las ideas antiguas.

La ayuda es un texto largo y no va en ese archivo: tiene uno por idioma, `cartera/data/ayuda.md` y `ayuda.en.md`
([ayuda.md](ayuda.md)).

## Escribir un texto nuevo

Escríbelo en español donde toque y ejecuta `pytest tests/test_i18n.py`: dice qué falta traducir y en qué
sección del archivo va.

| Sección | Qué contiene |
| --- | --- |
| `plantillas` | Texto fijo de cada plantilla |
| `comunes` | Texto fijo que se repite en varias |
| `navegador` | Frases de los archivos de `static` |
| `mensajes` | Frases del código en Python |
| `trozos` | Frases que el código junta una detrás de otra |
| `terminos` | Nombres sueltos: metales, países, fases, etiquetas |

- Un mensaje de Python es una frase entera en una sola cadena. `f"Falta {x}." if a else f"Sobra {x}."` se puede
  traducir; `"Falta" + resto`, no.
- Las variables van numeradas: `{1}`. Con `{1:n}` se cambia el formato de un número que ya iba en el texto y con
  `{1:raw}` no se traduce lo que hay dentro, que es lo que toca con algo escrito por una persona.
- Los números y las fechas pasan por los filtros `num`, `qty`, `pct`, `money`, `day` y `moment`.
- Cada `<option>` lleva `value`: sin él, el formulario enviaría el texto traducido.
- En JavaScript, `T("Hay {1} compañías", n)`.

## Añadir un idioma

1. Añádelo a `LANGUAGES` en `cartera/i18n.py`, con el formato de sus números y fechas en ese mismo archivo y en
   `static/idioma.js`.
2. Copia `en.json` y `data/ayuda.en.md` con el código del idioma y tradúcelos.
3. Las pruebas de `tests/test_i18n.py` y `tests/test_languages.py` miran el inglés: haz que recorran también el
   nuevo.

Los análisis tienen su propia lista, `LANGUAGES` en `cartera/brief.py`, y sus textos en `report.TEXTS`.
