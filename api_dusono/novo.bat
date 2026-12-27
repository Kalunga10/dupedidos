@echo off
chcp 65001 >nul
cd /d "C:\api_dusono"

echo Instalando django-cors-headers na .venv...
"C:\api_dusono\.venv\Scripts\python.exe" -m pip install django-cors-headers

if %errorlevel% neq 0 (
    echo.
    echo [ERRO] Falha ao instalar o modulo.
    pause
    exit /b %errorlevel%
)

echo.
echo [OK] Instalacao concluida! Verificando importacao...
"C:\api_dusono\.venv\Scripts\python.exe" -c "import corsheaders; print('Encontrado em:', corsheaders.__file__)"

echo.
echo Pressione qualquer tecla para fechar...
pause >nul