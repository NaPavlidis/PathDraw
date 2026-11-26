"""Encaixar e simular a partir da janela do Trace-Draw (sem janela aqui).

Liga as opções da tela (já validadas por configuracao.ler_opcoes) ao núcleo
(nesting/) e à ponte com o CorelDRAW (corel.py), e devolve tudo em dicts
simples, prontos para virar JSON: o resumo do resultado e a pré-visualização
das chapas (as caixas e, no encaixe pelo contorno, os contornos reais).

Encaixe pelo contorno (v2) é o padrão; sem o shapely, cai para o encaixe por
retângulo (v1) com um aviso. O cálculo pode ser cancelado (cancelar()).

Usado pela janela web (app_web.py) e pela Tkinter (trace_draw_app.py), sempre
numa thread separada (por isso o corel.com_na_thread()).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

import corel
from nesting import ErroEncaixe, Resultado, encaixar, verificar
from nesting import contorno

Progresso = Callable[[float, str], None]

MSG_DESFAZER = "Para desfazer tudo, aperte Ctrl+Z uma vez no CorelDRAW."
MSG_SEM_PECAS_SELECAO = ("Nenhuma peça selecionada. Selecione as peças no CorelDRAW (ou marque "
                         "\"Página inteira\") e tente de novo.")
MSG_SEM_PECAS_PAGINA = "A página atual do CorelDRAW não tem peças para encaixar."
MSG_CANCELADO = "Cancelado: nada foi movido no CorelDRAW."
TEXTO_MOVENDO = "Movendo as peças no CorelDRAW"   # nesta fase não dá mais para cancelar

# Fatias da barra de progresso: ler as peças, calcular, mover no Corel
FATIA_LER = 0.10
FATIA_LER_CONTORNO = 0.20      # ler os contornos demora mais (cada nó é uma chamada ao Corel)
FATIA_CALCULO_ENCAIXAR = 0.55
CASAS_PREVIA = 1               # casas decimais dos contornos na pré-visualização (mm)


def _r(v: float) -> float:
    return round(float(v), 2)


def previa(res: Resultado, mesma_pagina: bool = False) -> Dict[str, Any]:
    """Dados da pré-visualização: uma entrada por chapa, com as peças.

    Coordenadas em mm, origem no canto superior esquerdo da chapa, y para
    baixo (as do núcleo): a tela só precisa escalar.
    """
    chapas: List[Dict[str, Any]] = []
    for i in range(res.n_chapas):
        lw, lh = res.envolvente(i)
        chapas.append({
            "numero": i + 1,
            "aproveitamento": round(res.aproveitamento(i) * 100, 1),
            "ocupa": [_r(lw), _r(lh)],
            "pecas": [_peca_previa(c) for c in res.da_chapa(i)],
        })
    return {
        "largura": _r(res.chapa_largura), "altura": _r(res.chapa_altura),
        "margem": _r(res.margem), "espaco": _r(res.espaco),
        "mesma_pagina": bool(mesma_pagina), "modo": res.modo, "chapas": chapas,
    }


def _peca_previa(c: Any) -> Dict[str, Any]:
    """Uma peça da prévia: a caixa (x, y, w, h) e, no encaixe pelo contorno, os
    anéis do contorno real ('contorno': [externo, furo, ...] por parte, em mm na
    chapa) e o caminho SVG pronto ('d', com a regra par-ímpar para os furos)."""
    p = {"id": c.peca_id, "x": _r(c.x), "y": _r(c.y), "w": _r(c.largura), "h": _r(c.altura),
         "girada": bool(c.girada), "angulo": round(float(getattr(c, "angulo", 0.0) or 0.0), 2)}
    aneis = getattr(c, "contorno", None)
    if aneis:
        p["contorno"] = [[[round(x, CASAS_PREVIA), round(y, CASAS_PREVIA)] for x, y in anel] for anel in aneis]
        p["d"] = caminho_svg(p["contorno"])
    return p


def caminho_svg(aneis: List[List[List[float]]]) -> str:
    """'M x y L x y ... Z' para cada anel (a tela usa fill-rule evenodd)."""
    partes = []
    for anel in aneis:
        if len(anel) < 3:
            continue
        pts = ["%g %g" % (x, y) for x, y in anel]
        partes.append("M" + " L".join(pts) + " Z")
    return " ".join(partes)


def resumo(res: Resultado) -> Dict[str, Any]:
    return {
        "modo": res.modo,
        # base do aproveitamento: no retângulo, a área das CAIXAS (parece maior do que é);
        # no contorno, a área real das peças (contorno menos furos)
        "base_aproveitamento": "contorno" if res.modo == "contorno" else "caixas",
        "segundos": round(float(res.segundos or 0.0), 1),
        "n_chapas": res.n_chapas,
        "n_pecas": len(res.colocacoes),
        "aproveitamento": round(res.aproveitamento() * 100, 1),
        "chapas": [
            {"numero": i + 1, "pecas": len(res.da_chapa(i)),
             "aproveitamento": round(res.aproveitamento(i) * 100, 1)}
            for i in range(res.n_chapas)
        ],
        "nao_couberam": len(res.nao_couberam),
        "texto": res.relatorio(),
    }


def layout_previa(dados: Dict[str, Any], largura_px: float, altura_max_px: float = 260.0,
                  folga_px: float = 12.0) -> List[Dict[str, Any]]:
    """Onde desenhar cada chapa numa área de 'largura_px' (janela Tkinter; a
    tela web faz a mesma conta no app.js). As chapas ficam em fila, da
    esquerda para a direita, quebrando a linha quando não cabem.

    Devolve, por chapa: {'numero', 'x', 'y', 'escala', 'w', 'h', 'pecas':
    [(x0, y0, x1, y1), ...]} em pixels.
    """
    W, H = float(dados["largura"]), float(dados["altura"])
    n = len(dados["chapas"])
    if n == 0 or W <= 0 or H <= 0 or largura_px <= 0:
        return []
    por_linha = 1 if n == 1 else min(n, 3)
    w_px = (largura_px - folga_px * (por_linha - 1)) / por_linha
    escala = min(w_px / W, altura_max_px / H)
    w_px, h_px = W * escala, H * escala
    saida = []
    for k, chapa in enumerate(dados["chapas"]):
        col, lin = k % por_linha, k // por_linha
        x0 = col * (w_px + folga_px)
        y0 = lin * (h_px + folga_px + 18)
        pecas = [(x0 + p["x"] * escala, y0 + p["y"] * escala,
                  x0 + (p["x"] + p["w"]) * escala, y0 + (p["y"] + p["h"]) * escala)
                 for p in chapa["pecas"]]
        # contornos reais (v2): por peça, a lista de anéis em pixels; None = desenhar a caixa
        contornos = [[[(x0 + x * escala, y0 + y * escala) for x, y in anel] for anel in p["contorno"]]
                     if p.get("contorno") else None for p in chapa["pecas"]]
        saida.append({"numero": chapa["numero"], "x": x0, "y": y0, "escala": escala,
                      "w": w_px, "h": h_px, "pecas": pecas, "contornos": contornos})
    return saida


def modo_efetivo(op: Dict[str, Any]) -> str:
    """'contorno' ou 'retangulo': o contorno só se o shapely estiver instalado."""
    modo = op.get("modo", "contorno")
    if modo == "contorno" and not contorno.DISPONIVEL:
        return "retangulo"
    return "retangulo" if modo == "retangulo" else "contorno"


def calcular(ponte: "corel.PonteCorel", formas: List[Any], op: Dict[str, Any], largura: float, altura: float,
             avisar: Progresso, inicio: float, fatia: float,
             cancelar: Optional[Callable[[], bool]] = None) -> Any:
    """Lê as peças (retângulo ou contorno) e calcula o encaixe. Devolve
    (resultado, problemas, avisos). A barra vai de `inicio` a `inicio + fatia`."""
    avisos: List[str] = []
    modo = modo_efetivo(op)
    if op.get("modo", "contorno") == "contorno" and modo != "contorno":
        avisos.append(contorno.AVISO_SEM_SHAPELY)
    if modo == "retangulo":
        pecas = ponte.pecas(formas, pode_girar=op["rotacao"])
        avisar(inicio, "Calculando o encaixe de %d peça(s)..." % len(pecas))

        def no_calculo(feitas: int, total: int) -> None:
            if cancelar is not None and cancelar():
                raise contorno.Cancelado()
            avisar(inicio + fatia * feitas / max(1, total),
                   "Calculando o encaixe de %d peça(s)... (%d/%d)" % (len(pecas), feitas, total))

        res = encaixar(pecas, largura, altura, espaco=op["espaco"], margem=op["margem"],
                       rotacao=op["rotacao"], progresso=no_calculo)
        return res, verificar(res), avisos

    cfg = contorno.precisao(op.get("precisao"))
    leitura = fatia * 0.3   # da fatia, a leitura dos contornos fica com 30%

    def na_leitura(lidas: int, total: int) -> None:
        avisar(inicio + leitura * lidas / max(1, total), "Lendo os contornos... (%d/%d)" % (lidas, total))

    avisar(inicio, "Lendo os contornos...")
    pecas_c = ponte.pecas_contorno(formas, pode_girar=op["rotacao"], tolerancia=cfg.tolerancia,
                                   progresso=na_leitura, cancelar=cancelar)
    n = len(pecas_c)
    texto = "Encaixando pelo contorno %d peça(s) (precisão %s)..." % (n, cfg.nome)
    avisar(inicio + leitura, texto)

    def no_calculo_c(feitas: int, total: int) -> None:
        avisar(inicio + leitura + (fatia - leitura) * feitas / max(1, total), "%s (%d%%)"
               % (texto, int(100 * feitas / max(1, total))))

    res = contorno.encaixar_contorno(
        pecas_c, largura, altura, espaco=op["espaco"], margem=op["margem"], rotacao=op["rotacao"],
        precisao_nome=op.get("precisao") or contorno.PRECISAO_PADRAO,
        limite_tempo=float(op.get("limite_tempo") or contorno.LIMITE_TEMPO_PADRAO),
        progresso=no_calculo_c, cancelar=cancelar)
    avisos += res.avisos
    return res, contorno.verificar_contorno(res, pecas_c), avisos


def rodar(op: Dict[str, Any], simular: bool, conectar: Optional[Callable[[], Any]] = None,
          progresso: Optional[Progresso] = None,
          cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Lê as peças do Corel, calcula o encaixe e (se não for simulação) move.

    op: as opções de configuracao.ler_opcoes. Devolve {'ok', 'simulado',
    'cancelado', 'mensagem', 'avisos', 'resumo', 'previa', 'n_pecas_lidas'}.
    Erros do Corel e do encaixe viram ok=False com a mensagem; erros
    inesperados sobem (quem chama grava o log). cancelar() devolvendo True
    interrompe a leitura e o cálculo (depois que as peças começam a ser
    movidas, não dá mais para cancelar: o Ctrl+Z desfaz).
    """
    avisar = progresso or (lambda fracao, texto: None)
    conectar = conectar or (lambda: corel.conectar(abrir=False))
    saida: Dict[str, Any] = {"ok": False, "simulado": bool(simular), "cancelado": False, "mensagem": "",
                             "avisos": [], "resumo": None, "previa": None, "n_pecas_lidas": 0}
    leitura = FATIA_LER_CONTORNO if modo_efetivo(op) == "contorno" else FATIA_LER
    fatia_calculo = (1.0 - leitura) if simular else FATIA_CALCULO_ENCAIXAR
    with corel.com_na_thread():
        try:
            avisar(0.0, "Conectando ao CorelDRAW...")
            ponte = corel.PonteCorel(conectar())
            with ponte.em_milimetros():
                avisar(0.02, "Lendo as peças...")
                formas = ponte.ler_formas(pagina_inteira=op["pagina_inteira"])
                if op.get("separar_grupos"):
                    formas = ponte.separar_grupos(formas)
                saida["n_pecas_lidas"] = len(formas)
                if not formas:
                    saida["avisos"] = list(ponte.avisos)
                    saida["mensagem"] = MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO
                    return saida
                largura, altura = corel.tamanho_chapa(ponte, op["chapa"])
                res, problemas, avisos = calcular(ponte, formas, op, largura, altura, avisar,
                                                  0.04, leitura - 0.04 + fatia_calculo, cancelar)
                saida["avisos"] = list(ponte.avisos) + avisos
                if problemas:  # não deveria acontecer; protege o desenho
                    saida["mensagem"] = ("Erro interno no encaixe; nada foi movido.\n"
                                         + "\n".join("- " + p for p in problemas[:10]))
                    return saida
                saida["resumo"] = resumo(res)
                saida["previa"] = previa(res, op["mesma_pagina"])
                if simular:
                    saida["ok"] = True
                    saida["mensagem"] = "Simulação: nada foi movido no CorelDRAW."
                    avisar(1.0, "Simulação pronta.")
                    return saida
                if not res.colocacoes:
                    saida["mensagem"] = "Nenhuma peça coube na chapa; nada foi movido."
                    return saida
                if cancelar is not None and cancelar():
                    raise contorno.Cancelado()
                inicio = leitura + fatia_calculo
                avisar(inicio, TEXTO_MOVENDO + "...")

                def no_mover(movidas: int, total: int) -> None:
                    avisar(inicio + (1.0 - inicio) * movidas / max(1, total),
                           TEXTO_MOVENDO + "... (%d/%d)" % (movidas, total))

                ponte.aplicar(res, formas,
                              ajustar_pagina=bool(op["chapa"]) and op["ajustar_pagina"],
                              mesma_pagina=op["mesma_pagina"], progresso=no_mover)
                saida["ok"] = True
                saida["mensagem"] = "Pronto. " + MSG_DESFAZER
                avisar(1.0, "Pronto.")
                return saida
        except contorno.Cancelado:
            saida["cancelado"] = True
            saida["resumo"] = saida["previa"] = None
            saida["mensagem"] = MSG_CANCELADO
            return saida
        except (corel.ErroCorel, ErroEncaixe) as erro:
            saida["mensagem"] = str(erro)
            return saida
