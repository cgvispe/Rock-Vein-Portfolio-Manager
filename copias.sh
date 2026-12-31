#!/bin/sh
# Copias de la base de datos en la carpeta «copias». Lo ejecuta el servicio «copias» de compose.yaml.
#   copias.sh cada-dia        una copia al día mientras la aplicación está encendida
#   copias.sh ahora MOTIVO    una copia en este momento
#   copias.sh restaurar [ARCHIVO]   vuelve a esa copia, o a la diaria más reciente
# Los documentos de los análisis ocupan mucho y no cambian: van una sola vez, en «copias/documentos».
# Nunca lleva claves: están en otro volumen. Los mensajes no citan datos de la cartera.
set -eu
umask 077
DIR=${COPIES_DIR:-/copias}
DAYS=14   # copias diarias que se guardan
MONTHS=12 # y, además, la primera de cada uno de estos meses
OTHERS=5  # de las de antes de actualizar, y de las de antes de restaurar

# Se escribe con otro nombre y se comprueba antes de darla por buena.
save() {
  find "$DIR" -maxdepth 1 -name '.a-medias-*' -mmin +60 -delete
  part=$(mktemp "$DIR/.a-medias-XXXXXX")
  if pg_dump --format=custom --no-owner --exclude-table-data=source_copies --exclude-table-data=video_images --file="$part" && pg_restore --list "$part" >/dev/null
  then mv "$part" "$DIR/$1"; echo "Copia hecha: $1"
  else rm -f "$part"; echo "No se ha podido hacer la copia." >&2; return 1
  fi
}

ask() { psql --no-align --tuples-only --quiet --set=ON_ERROR_STOP=1 "$@"; }

# Guarda los documentos que falten. Los borrados de la aplicación duran un año, como las copias.
documents() {
  # Una base de una versión anterior no los tiene.
  [ -n "$(ask --command="select to_regclass('source_copies')")" ] || return 0
  mkdir -p "$DIR/documentos"
  list=$(ask --field-separator=' ' --command="select id, kind, octet_length(body) from source_copies
    where id ~ '^[0-9a-f]{32}$' and kind in ('pdf', 'txt')") || return 1
  echo "$list" | while read -r id kind size; do
    file="$DIR/documentos/$id.$kind"
    [ -n "$id" ] && [ ! -e "$file" ] || continue
    part="$DIR/documentos/.a-medias"
    ask --command="select encode(body, 'base64') from source_copies where id = '$id'" |
      base64 -d >"$part" || true
    if [ "$(wc -c <"$part")" -eq "$size" ]; then mv "$part" "$file"
    else rm -f "$part"; echo "No se ha podido copiar un documento." >&2; fi
  done
  find "$DIR/documentos" -type f -mtime +366 | while read -r file; do
    name=${file##*/}
    echo "$list" | grep -q "^${name%%.*} " || rm -f "$file"
  done
}

# Devuelve a la base recién montada los documentos que citan sus análisis.
recover() {
  [ -d "$DIR/documentos" ] || return 0
  [ -n "$(ask --dbname="$1" --command="select to_regclass('source_copies')")" ] || return 0
  ask --dbname="$1" --command="select copy_id from analysis_sources
    where copy_id ~ '^[0-9a-f]{32}$' except select id from source_copies" | while read -r id; do
    for file in "$DIR/documentos/$id.pdf" "$DIR/documentos/$id.txt"; do
      [ -f "$file" ] || continue
      { printf "insert into source_copies (id, kind, body) values ('%s', '%s', decode('" \
          "$id" "${file##*.}"
        base64 "$file"
        printf "', 'base64'));\n"; } | ask --dbname="$1" ||
        echo "No se ha podido recuperar un documento." >&2
    done
  done
}

# Los nombres llevan la fecha, así que el orden alfabético es el del tiempo.
prune() {
  daily=$(ls "$DIR" | grep -E '^diaria-[0-9]{4}-[0-9]{2}-[0-9]{2}\.dump$' | sort -r || true)
  keep=$(echo "$daily" | head -n "$DAYS"
    echo "$daily" | sort | awk '!seen[substr($0, 1, 14)]++' | sort -r | head -n "$MONTHS")
  for name in $daily; do
    echo "$keep" | grep -qxF "$name" || rm -f "$DIR/$name"
  done
  for reason in actualizar restaurar; do
    ls "$DIR" | grep -E "^antes-de-$reason-[0-9-]+\.dump$" | sort -r | tail -n +$((OTHERS + 1)) |
      while read -r name; do rm -f "$DIR/$name"; done
  done
}

today() {
  name="diaria-$(date +%F).dump"
  [ -e "$DIR/$name" ] || { save "$name" && prune; }
  documents
}

now() {
  case "$1" in actualizar | restaurar) ;; *) echo "Motivo desconocido." >&2; return 1 ;; esac
  file="antes-de-$1-$(date +%F-%H%M%S).dump"
  while [ -e "$DIR/$file" ]; do # dos en el mismo segundo: nunca se pisa una copia
    sleep 1
    file="antes-de-$1-$(date +%F-%H%M%S).dump"
  done
  save "$file"
  documents || echo "No se han podido copiar los documentos de los análisis." >&2
}

# Se monta entera en una base nueva. Solo si sale bien ocupa el sitio de la actual.
restore() {
  name=${1:-$(ls "$DIR" | grep -E '^diaria-.*\.dump$' | sort | tail -n 1 || true)}
  case "$name" in
    "" | */* | .*) echo "No hay ninguna copia con ese nombre." >&2; return 1 ;;
  esac
  [ -f "$DIR/$name" ] || { echo "No hay ninguna copia con ese nombre." >&2; return 1; }
  now restaurar # se limpia al final: ahora podría borrar la copia pedida
  base=$PGDATABASE
  sql() { psql --dbname=postgres --quiet --set=ON_ERROR_STOP=1 "$@"; }
  sql --command="drop database if exists ${base}_nueva" 2>/dev/null
  sql --command="create database ${base}_nueva"
  if ! pg_restore --exit-on-error --no-owner --dbname="${base}_nueva" "$DIR/$name"; then
    sql --command="drop database ${base}_nueva"
    echo "La copia no se puede leer. Tus datos siguen como estaban." >&2
    return 1
  fi
  recover "${base}_nueva" || echo "No se han podido recuperar los documentos." >&2
  # Las dos órdenes van en una transacción: o cambian los dos nombres o ninguno.
  sql --command="drop database if exists ${base}_vieja" 2>/dev/null
  sql --single-transaction --command="alter database $base rename to ${base}_vieja" \
    --command="alter database ${base}_nueva rename to $base"
  sql --command="drop database ${base}_vieja"
  echo "Restaurada: $name"
  prune
}

case "${1:-}" in
  cada-dia)
    trap 'exit 0' TERM INT
    while :; do
      today || true # se vuelve a intentar en la próxima vuelta
      sleep 900 & wait $!
    done ;;
  ahora) now "${2:-}" && prune ;;
  restaurar) restore "${2:-}" ;;
  *) echo "Uso: copias.sh cada-dia | ahora MOTIVO | restaurar [ARCHIVO]" >&2; exit 1 ;;
esac
