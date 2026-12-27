@echo off
cd /d C:\api_dusono
echo === Status ===
git status -s
echo.
set /p MSG="Mensagem do commit: "
if "%MSG%"=="" set MSG=atualizacao

REM Gera migracao se houver alteracao em models.py (ajuste o caminho do venv se usar)
if exist "api_dusono\manage.py" (
  python api_dusono\manage.py makemigrations
)

git add .
git commit -m "%MSG%"
git push -u origin main
pause