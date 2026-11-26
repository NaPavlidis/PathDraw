"""Encaixar e simular a partir da janela do Trace-Draw (sem janela aqui).

Liga as opções da tela (já validadas por configuracao.ler_opcoes) ao núcleo
(nesting/) e à ponte com o CorelDRAW (corel.py), e devolve tudo em dicts
simples, prontos para virar JSON: o resumo do resultado e a pré-visualização
das chapas (os retângulos que a tela desenha).

Usado pela janela web (launcher_web.py) e pela Tkinter (launcher.py), sempre
numa thread separada (por isso o corel.com_na_thread()).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

import corel
from nesting import ErroEncaixe, Resultado, encaixar, verificar

Progresso = Callable[[float, str], None]

MSG_DESFAZER = "Para desfazer tudo, aperte Ctrl+Z uma vez no CorelDRAW."
MSG_SEM_PECAS_SELECAO = ("Nenhuma peça selecionada. Selecione as peças no CorelDRAW (ou marque "
                         "\"Página inteira\") e tente de novo.")
MSG_SEM_PECAS_PAGINA = "A página atual do CorelDRAW não tem peças para encaixar."

# Fatias da barra de progresso: ler as peças, calcular, mover no Corel
FATIA_LER = 0.10
FATIA_CALCULO_ENCAIXAR = 0.55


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
            "pecas": [
                {"id": c.peca_id, "x": _r(c.x), "y": _r(c.y), "w": _r(c.largura), "h": _r(c.altura),
                 "girada": bool(c.girada)}
                for c in res.da_chapa(i)
            ],
        })
    return {
        "largura": _r(res.chapa_largura), "altura": _r(res.chapa_altura),
        "margem": _r(res.margem), "espaco": _r(res.espaco),
        "mesma_pagina": bool(mesma_pagina), "chapas": chapas,
    }


def resumo(res: Resultado) -> Dict[str, Any]:
    return {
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
    tela web faz a mesma conta no launcher.js). As chapas ficam em fila, da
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
        saida.append({"numero": chapa["numero"], "x": x0, "y": y0, "escala": escala,
                      "w": w_px, "h": h_px, "pecas": pecas})
    return saida


def rodar(op: Dict[str, Any], simular: bool, conectar: Optional[Callable[[], Any]] = None,
          progresso: Optional[Progresso] = None) -> Dict[str, Any]:
    """Lê as peças do Corel, calcula o encaixe e (se não for simulação) move.

    op: as opções de configuracao.ler_opcoes. Devolve {'ok', 'simulado',
    'mensagem', 'avisos', 'resumo', 'previa', 'n_pecas_lidas'}. Erros do
    Corel e do encaixe viram ok=False com a mensagem; erros inesperados
    sobem (quem chama grava o log).
    """
    avisar = progresso or (lambda fracao, texto: None)
    conectar = conectar or (lambda: corel.conectar(abrir=False))
    saida: Dict[str, Any] = {"ok": False, "simulado": bool(simular), "mensagem": "", "avisos": [],
                             "resumo": None, "previa": None, "n_pecas_lidas": 0}
    fatia_calculo = (1.0 - FATIA_LER) if simular else FATIA_CALCULO_ENCAIXAR
    with corel.com_na_thread():
        try:
            avisar(0.0, "Conectando ao CorelDRAW...")
            ponte = corel.PonteCorel(conectar())
            with ponte.em_milimetros():
                avisar(0.02, "Lendo as peças...")
                formas = ponte.ler_formas(pagina_inteira=op["pagina_inteira"])
                saida["avisos"] = list(ponte.avisos)
                saida["n_pecas_lidas"] = len(formas)
                if not formas:
                    saida["mensagem"] = MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO
                    return saida
                largura, altura = corel.tamanho_chapa(ponte, op["chapa"])
                pecas = ponte.pecas(formas, pode_girar=op["rotacao"])
                avisar(FATIA_LER, "Calculando o encaixe de %d peça(s)..." % len(pecas))

                def no_calculo(feitas: int, total: int) -> None:
                    avisar(FATIA_LER + fatia_calculo * feitas / max(1, total),
                           "Calculando o encaixe de %d peça(s)... (%d/%d)" % (len(pecas), feitas, total))

                res = encaixar(pecas, largura, altura, espaco=op["espaco"], margem=op["margem"],
                               rotacao=op["rotacao"], progresso=no_calculo)
                problemas = verificar(res)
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
                inicio = FATIA_LER + fatia_calculo
                avisar(inicio, "Movendo as peças no CorelDRAW...")

                def no_mover(movidas: int, total: int) -> None:
                    avisar(inicio + (1.0 - inicio) * movidas / max(1, total),
                           "Movendo as peças no CorelDRAW... (%d/%d)" % (movidas, total))

                ponte.aplicar(res, formas,
                              ajustar_pagina=bool(op["chapa"]) and op["ajustar_pagina"],
                              mesma_pagina=op["mesma_pagina"], progresso=no_mover)
                saida["ok"] = True
                saida["mensagem"] = "Pronto. " + MSG_DESFAZER
                avisar(1.0, "Pronto.")
                return saida
        except (corel.ErroCorel, ErroEncaixe) as erro:
            saida["mensagem"] = str(erro)
            return saida
