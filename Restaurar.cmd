@echo off
chcp 65001 >nul
rem Vuelve a una copia de la carpeta «copias». Antes guarda otra de lo que hay ahora.
setlocal
cd /d "%~dp0"
docker info >nul 2>&1 || (echo Abre Docker Desktop, espera a que arranque y repite. & pause & exit /b 1)
echo Copias guardadas:
dir /b /o:n copias\*.dump 2>nul || (echo No hay ninguna copia en la carpeta «copias». & pause & exit /b 1)
echo.
set "archivo="
set /p "archivo=Escribe el nombre de una, o pulsa Intro para la diaria más reciente: "
echo.
echo Lo que hayas cambiado después de esa copia dejará de verse en la aplicación.
set "seguro="
set /p "seguro=Escribe SI para restaurarla: "
if /i not "%seguro%"=="SI" (echo No se ha cambiado nada. & pause & exit /b 0)
docker compose stop app || (echo No se ha podido parar la aplicación. No se ha cambiado nada. & pause & exit /b 1)
set "resultado=0"
docker compose run --rm copias restaurar "%archivo%" || set "resultado=1"
docker compose up -d
if "%resultado%"=="1" (echo No se ha restaurado. Lee el mensaje de arriba. & pause & exit /b 1)
echo Listo. Tus datos son los de esa copia.
start "" http://localhost:8000
pause
