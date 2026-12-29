@echo off
chcp 65001 >nul
rem Trae la ultima version y reinicia la aplicacion. No toca .env ni los datos.
rem Todo va en un bloque porque git puede reemplazar este archivo mientras se ejecuta.
rem Descarga siempre main, aunque la carpeta se clonara desde otra rama.
(
  cd /d "%~dp0"
  where git >nul 2>&1 || (echo Falta Git. Mira «Actualizar» en README.es.md. & pause & exit /b 1)
  docker info >nul 2>&1 || (echo Abre Docker Desktop, espera a que arranque y repite. & pause & exit /b 1)
  echo Descargando la última versión...
  git pull --ff-only origin main || (echo No se ha podido descargar. La versión actual sigue instalada. & pause & exit /b 1)
  echo Guardando una copia de tus datos...
  docker compose run --rm copias ahora actualizar || (echo No se ha podido hacer la copia, así que no se ha actualizado. & pause & exit /b 1)
  echo Preparando la aplicación. Puede tardar unos minutos...
  docker compose up -d --build || (echo No ha arrancado. Tus datos siguen guardados. & pause & exit /b 1)
  start "" http://localhost:8000
  exit /b 0
)
