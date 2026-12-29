#!/bin/sh
# Copias de la base de datos en la carpeta «copias». Lo ejecuta el servicio «copias» de compose.yaml.
#   copias.sh cada-dia        una copia al día mientras la aplicación está encendida
#   copias.sh ahora MOTIVO    una copia en este momento
#   copias.sh restaurar [ARCHIVO]   vuelve a esa copia, o a la diaria más reciente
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
  if pg_dump --format=custom --no-owner --file="$part" && pg_restore --list "$part" >/dev/null
  then mv "$part" "$DIR/$1"; echo "Copia hecha: $1"
  else rm -f "$part"; echo "No se ha podido hacer la copia." >&2; return 1
  fi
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
}

now() {
  case "$1" in actualizar | restaurar) ;; *) echo "Motivo desconocido." >&2; return 1 ;; esac
  file="antes-de-$1-$(date +%F-%H%M%S).dump"
  while [ -e "$DIR/$file" ]; do # dos en el mismo segundo: nunca se pisa una copia
    sleep 1
    file="antes-de-$1-$(date +%F-%H%M%S).dump"
  done
  save "$file"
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
