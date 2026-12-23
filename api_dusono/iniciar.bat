@echo off
chcp 65001 >nul
setlocal

set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

set "VENV_PYTHON="
if exist "%PROJECT_DIR%.venv\Scripts\python.exe" (
    set "VENV_PYTHON=%PROJECT_DIR%.venv\Scripts\python.exe"
) else if exist "C:\api_dusono\.venv\Scripts\python.exe" (
    set "VENV_PYTHON=C:\api_dusono\.venv\Scripts\python.exe"
)

if not defined VENV_PYTHON (
    echo [ERRO] Ambiente virtual .venv nao encontrado.
    pause
    exit /b 1
)

if not exist "%PROJECT_DIR%manage.py" (
    echo [ERRO] manage.py nao encontrado em "%PROJECT_DIR%".
    pause
    exit /b 1
)

set "HOST=127.0.0.1"
set "PORT=8000"
if not "%~1"=="" set "HOST=%~1"
if not "%~2"=="" set "PORT=%~2"

title Django Du'sono - %HOST%:%PORT%
echo Iniciando servidor Django em http://%HOST%:%PORT%/
echo Pressione CTRL+C ou CTRL+BREAK para encerrar.
echo.

"%VENV_PYTHON%" manage.py runserver %HOST%:%PORT%
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERRO] O servidor encerrou com codigo %EXIT_CODE%.
    pause
)

endlocal