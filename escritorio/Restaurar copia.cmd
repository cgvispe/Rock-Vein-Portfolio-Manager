@echo off
chcp 65001 >nul
"%~dp0python\python.exe" "%~dp0escritorio\abrir.py" --restaurar "%~1"
pause
