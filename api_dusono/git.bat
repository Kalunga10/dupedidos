@echo off
cd /d C:\api_dusono
echo === Status ===
git status -s
echo.
set /p MSG="Mensagem do commit: "
if "%MSG%"=="" set MSG=atualizacao
git add .
git commit -m "%MSG%"
git push -u origin main
pause