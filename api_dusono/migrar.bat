@echo off
chcp 65001 >nul
title Du'sono - Rodar Migrate

cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else if exist "..\.venv\Scripts\python.exe" (
    set "PY=..\.venv\Scripts\python.exe"
) else (
    echo [ERRO] Nao foi possivel encontrar o .venv!
    pause
    exit /b 1
)

echo Usando Python: %PY%
echo.

echo [1/2] Executando makemigrations...
"%PY%" manage.py makemigrations
if errorlevel 1 (
    echo.
    echo [ERRO] Falha no makemigrations.
    pause
    exit /b 1
)

echo.
echo [2/2] Executando migrate...
"%PY%" manage.py migrate
if errorlevel 1 (
    echo.
    echo [ERRO] Falha no migrate.
    pause
    exit /b 1
)

echo.
echo [OK] Migracoes aplicadas com sucesso!
pause