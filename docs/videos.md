# Vídeos de YouTube

La ficha de cada compañía en cartera o en seguimiento puede listar vídeos de YouTube sobre ella: análisis, entrevistas y
pódcast, no solo los de la compañía. Lo aprobó el responsable el 31/12/2026. Está apagado hasta poner una clave propia en
«Ajustes» (`YOUTUBE_KEY`).

## Cómo se consigue la clave

1. En Google Cloud, con una cuenta de Google, crea un proyecto.
2. En la biblioteca de API, busca «YouTube Data API v3» y actívala.
3. En «Credenciales», crea una clave de API. Edítala y limítala a esa API: así, si se pierde, no sirve para otra cosa.
4. Pégala en «Ajustes», en «YouTube».

## Qué recibe Google y cuándo

Solo al pulsar «Buscar vídeos» (`cartera/videos.py`):

- El texto de la casilla. La aplicación propone el nombre de la compañía y su símbolo junto a la bolsa, como «TSX CCO», y se
  puede cambiar. El símbolo sin su bolsa traía vídeos ajenos (31/12/2026): si no se sabe la bolsa, se busca solo el nombre.
- Los identificadores de los vídeos que acaba de dar y de los favoritos de esa compañía, para saber su duración y refrescarlos.
- La clave, en una cabecera y no en la dirección, y la dirección de Internet.

En esa misma pulsación se descargan las miniaturas de `i.ytimg.com`, también de Google y sin la clave. Se guardan en la base de
datos (`video_images`) y las sirve la aplicación, tal cual.

Abrir la ficha, cambiar el orden, filtrar o marcar favoritos no envía nada. Por eso el navegador no pide las miniaturas a YouTube
ni hay vídeos incrustados. Al pulsar un vídeo se abre YouTube, que sí ve la visita.

Con muchas búsquedas, Google puede deducir qué compañías interesan, asociadas a la cuenta de la clave. No recibe importes,
posiciones ni si se tienen o solo se siguen.

## Límites y normas

Consultado el 31/12/2026 en una copia de la documentación, no en la página en directo:

- [Consultas](https://developers.google.com/youtube/v3/determine_quota_cost): 100 búsquedas al día. Cada pulsación gasta dos, una por
  orden. La duración y los favoritos van en otro cupo, de 10.000. Repetir la misma búsqueda antes de diez minutos no gasta.
- [Normas](https://developers.google.com/youtube/terms/developer-policies): un dato no se guarda más de 30 días sin refrescarlo. La
  aplicación borra los resultados a los 30 días. De un favorito conserva solo el identificador del vídeo, y recupera el título en
  la siguiente búsqueda. Las normas no nombran los identificadores: que se puedan conservar es interpretación nuestra.
- No se modifican los resultados ni se mezclan con los de otras fuentes. Cada orden es la lista que da YouTube, de 25 vídeos como
  máximo. En «Solo favoritos», «Más recientes» ordena por fecha de publicación, y «Más relevantes», por el puesto en la última búsqueda.
- Hay que enlazar las condiciones de YouTube y la privacidad de Google. Están al pie de la lista.
- Una miniatura también dura 30 días como máximo y se renueva al buscar pasados quince. No entra en las copias de seguridad: al
  restaurar una, vuelven con la siguiente búsqueda.
- Una copia de seguridad antigua conserva los datos de su día. Al restaurarla, se borran en el primer minuto.

## Antes de distribuir la aplicación

- [ ] Confirmar con Google que cada persona puede poner su propia clave. Sus normas piden un único proyecto por aplicación, y
      no dicen nada de este caso. Tampoco dejan incluir una clave en código abierto.
- [ ] Una política de privacidad que diga que se usan los servicios de la API de YouTube.
