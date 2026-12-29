# Rock Vein Portfolio Manager

La aplicación guarda la cartera real de una persona y se distribuirá a otras. Una fuga no se puede
deshacer, así que la privacidad pesa más que la comodidad. Lee `docs/seguridad.md` antes de añadir
una dependencia, un servicio externo o un dato personal nuevo.

- No pidas ni uses datos reales: ni informes de Interactive Brokers, ni claves, ni capturas de la
  cartera. Las pruebas usan `tests/fixtures`, que es ficticio, porque lo que entra en una
  conversación o en git sale del control del usuario.
- Un servicio externo nuevo lo aprueba el responsable, no tú. `tests/test_privacy.py` falla si aparece un
  dominio sin aprobar; no amplíes la lista por tu cuenta.
- No escribas en registros ni en mensajes de error importes, correos, cuentas ni claves. Para
  errores de base de datos usa `db.describe`, porque PostgreSQL cita los valores.
- Las claves se leen con `keys.get`, no con `os.environ`, y su campo va en `cartera/connections.py`: así se
  administran en «Ajustes» y no se enseñan. Cada petición a la IA se anota con `usage.note`.
- Toda consulta filtra por usuario, y cada ruta nueva con un identificador necesita su caso en
  `test_users_cannot_touch_each_other`.
- Los textos se escriben en español y se traducen en `cartera/data/idiomas/en.json`.
  `tests/test_i18n.py` dice cuáles faltan; las reglas están en `docs/idioma.md`.
- La ayuda es `cartera/data/ayuda.md` y su inglés, `ayuda.en.md`: se enseña en `/guia` y es lo único que sabe
  el asistente. Si cambias lo que hace una pantalla o una conexión, cambia su apartado en los dos.
- El README son dos: `README.md`, en inglés, y `README.es.md`, en español. Si cambias uno, cambia el otro. Un módulo, tabla,
  contenedor o fuente nuevos van en su sección de arquitectura.
- Las dependencias van fijadas con huella. Tras cambiar `pyproject.toml`, regenera los tres archivos
  con las órdenes del README.

La rama de trabajo es `main`: las ramas salen de ella y los PR van a ella. `Actualizar.cmd` instala lo
que haya en `main` en el ordenador del responsable, así que no subas nada directamente.

Comprobación completa (necesita PostgreSQL y una base terminada en `_test`):

```sh
export PYTHONPATH=.
ruff check . && mypy cartera && pytest -q && pip-audit
```

`.claude/settings.json` no se aplica en los hilos en la nube. Allí solo protegen las pruebas de
GitHub y la revisión, así que no fusiones una rama con pruebas en rojo.
