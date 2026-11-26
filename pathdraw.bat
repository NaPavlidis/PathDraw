@echo off
rem PathDraw: encaixa as pecas selecionadas no CorelDRAW.
rem Duplo clique = pergunta as opcoes. Tambem aceita opcoes, ex.:
rem   pathdraw.bat --chapa 600x400 --espaco 3 --margem 5
setlocal
where py >nul 2>nul
if %errorlevel%==0 (
    py "%~dp0pathdraw.py" %*
) else (
    python "%~dp0pathdraw.py" %*
)
echo.
pause
