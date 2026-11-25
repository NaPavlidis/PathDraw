@echo off
rem Trace-Draw: encaixa as pecas selecionadas no CorelDRAW.
rem Duplo clique = pergunta as opcoes. Tambem aceita opcoes, ex.:
rem   trace_draw.bat --chapa 600x400 --espaco 3 --margem 5
setlocal
where py >nul 2>nul
if %errorlevel%==0 (
    py "%~dp0trace_draw.py" %*
) else (
    python "%~dp0trace_draw.py" %*
)
echo.
pause
