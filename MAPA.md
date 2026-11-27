# MAPA do PathDraw

- Núcleo (Python puro, sem COM): `nesting/` (`quantidades.py` tem as regras de quantidade, inclusive
  `ler_quantidade_todas` / `aplicar_a_todas`, "Quantidade para todas").
- Ponte COM fina: `corel.py`; lógica do encaixe entre os dois: `servico.py`.
- Entrada: `pathdraw.py` (CLI, `--quantidade-todas`), `pathdraw_app.py` (Controlador + janela Tk),
  `app_web.py` + `ui_web/` (janela web), `launcher.py` + `launcher_web.py` (launcher).
- Launcher: a atualização roda em paralelo (espera até `ESPERA_ATUALIZACAO`, senão termina num processo
  `--atualizar-em-segundo-plano`); o pip só roda sem o selo `logs/dependencias.ok`; sinal do app a cada 0,1 s.
- Testes: `/root/co/testes/trace-draw/` (`teste_quantidade_todas.py`, `medir_launcher.py`, ...).
