# MAPA do PathDraw

- Núcleo (Python puro, sem COM): `nesting/` (`quantidades.py` tem as regras de quantidade, inclusive
  `ler_quantidade_todas` / `aplicar_a_todas`, "Quantidade para todas"; `acabamento.py` tem as regras do
  adesivo e do SVG do PathToMesh: cores hex exatas, PILHAS (`agrupar_pilhas`: caixa + forma), regra nova do
  SVG (`decidir_svg`), regras antigas (`regra_fundo`, cor média do gradiente; opção desligada) e
  conferência de posição).
- Ponte COM fina: `corel.py`; `corel_acabamento.py` (adesivo: por pilha, cópia da base + UM bitmap de
  todos + PowerClip na cópia; SVG: PowerClip = contorno magenta, sem contorno = branco, sem preenchimento
  = preto, cores existentes ficam; lote robusto: captura única, uma pilha isolada da outra, resumo
  "N pilhas: X ok, Y erro", seleção restaurada, `_limpar_powerclip` esvazia a cópia da base; `PRIMEIRO_ITEM_E_O_TOPO` = ordem de Shapes a confirmar no Corel);
  velocidade do adesivo: caixas e StaticID lidos UMA vez; TEXTO e GRUPO são unidades opacas (só caixa,
  `TIPOS_OPACOS`: nunca descem em caracteres/curvas/filhos); só curva/forma comum faz teste de forma, e só se as caixas se cruzam;
  teste: `/root/co/testes/trace-draw/medir_adesivo_velocidade.py` (chamadas COM por pilha; não depende dos caracteres);
  lógica entre os dois: `servico.py` (`servico.acabamento('adesivo'|'svg', ...)`, opção `regras_antigas`).
- Entrada: `pathdraw.py` (CLI, `--quantidade-todas`, `--adesivo`, `--pronto-svg`), `pathdraw_app.py`
  (Controlador + janela Tk; `organizar_adesivo` / `preparar_svg`), `app_web.py` + `ui_web/` (janela web),
  `launcher.py` + `launcher_web.py` (launcher). Botões ADESIVOS e SVG ficam na barra do ENCAIXAR (web e Tk);
  as opções (dpi, cor, regras antigas do SVG + mm) ficam no cartão "Avançado: adesivo e SVG".
- Cores do PathToMesh (só leitura do repo dele, `nucleo.py` MAPA_MATERIAIS; o material vem do CONTORNO):
  adesivo `#ec268f`, acrílico `#ed3237`, MDF 3 mm `#fefefe`, MDF 6 mm `#e6e7e8`. Se a tabela mudar lá,
  mude `nesting/acabamento.py`.
- Launcher: a atualização roda em paralelo (espera até `ESPERA_ATUALIZACAO`, senão termina num processo
  `--atualizar-em-segundo-plano`); o pip só roda sem o selo `logs/dependencias.ok`; sinal do app a cada 0,1 s.
- Testes: `/root/co/testes/trace-draw/` (`teste_acabamento.py` + `corel_falso_acabamento.py`,
  `teste_quantidade_todas.py`, `medir_launcher.py`, ...).
