"""Ponte COM fina do material sugerido (as regras estão em catalogo/materiais.py). Só a página ATIVA.

A prévia NÃO mexe nas peças: cria uma cópia de cada uma por cima, sem preenchimento, com o contorno na cor
sugerida e o nome NOME_PREVIA. Descartar = apagar essas cópias. Aplicar = apagar as cópias e pintar o
contorno das peças. Como as cópias são reconhecidas pelo nome, isso vale mesmo depois de reabrir o app.

A CONFIRMAR no Windows:
- Shape.Duplicate(0, 0) deixa a cópia no mesmo lugar, por cima, e devolve a cópia (também dentro de grupo);
- Shape.Name aceita o nome da prévia; Fill.ApplyNoFill tira o preenchimento da cópia;
- Shape.Transparency.Type (0 = sem transparência) é lido nas peças com transparência;
- Fill.Type (1 uniforme, 2 gradiente), Fill.UniformColor e Fill.Fountain.Colors/StartColor/EndColor
  (corel_acabamento.ler_preenchimento; o log de diagnóstico mostra o que o Corel respondeu);
- a ordem de Shapes (primeiro = o da frente: corel_acabamento.PRIMEIRO_ITEM_E_O_TOPO), inclusive entre camadas.
Chamar dentro de PonteCorel.em_milimetros().
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import corel_acabamento
import corel_catalogo
from catalogo import conferencia as cf, materiais as mt
from corel import _tentar, nome_forma
from corel_catalogo import NOME_PREVIA, _livre
from nesting import acabamento as ac

NOME_DESFAZER_PREVIA = "PathDraw: prévia de materiais"
NOME_DESFAZER = "PathDraw: materiais"
LARGURA_PREVIA_MM = 0.7
CDR_SEM_PREENCHIMENTO, CDR_UNIFORME = 0, 1


def _ler_peca(ponte: Any, forma: Any, item: Any, profundidade: int, info: Any, transp: set) -> Any:
    esq = float(forma.LeftX)
    topo = float(forma.TopY)
    peca = mt.Peca(item.ident, item.rotulo, nome=nome_forma(forma) or "", cor=item.cor,
                   caixa=(esq, topo, esq + item.largura_mm, topo - item.altura_mm), profundidade=profundidade,
                   powerclip=_tentar(lambda: forma.PowerClip) is not None,
                   transparente=item.ident in transp, chave=item.chave)
    tipo = info.tipo
    if info.gradiente:
        peca.preenchimento = "gradiente"
        peca.paradas = tuple(ac.rgb_para_hex(rgb) for _, rgb in info.paradas)
        if info.paradas:
            peca.media = ac.rgb_para_hex(ac.cor_media_gradiente(info.paradas))
            peca.achatar = (item.ident,)
    elif tipo == CDR_UNIFORME:
        peca.preenchimento = "uniforme"
        peca.cor_fill = _tentar(lambda: corel_catalogo.hex_da_cor(forma.Fill.UniformColor)) or ""
    elif tipo not in (None, CDR_SEM_PREENCHIMENTO):
        peca.preenchimento = "outro"
    return peca


def ler_pecas(ponte: Any, diagnostico: Any = None) -> Tuple[List[Any], int]:
    """(peças, quantos objetos ficaram de fora: texto, linha solta, invisível, travado ou ilegível).
    `diagnostico`: lista que recebe, por objeto, o tipo de preenchimento lido e o número de paradas."""
    formas = corel_catalogo.formas_da_pagina(ponte)
    pecas, fora = [], 0
    transp, sem_leitura = corel_catalogo.transparentes(ponte)      # inclui a transparência do grupo
    if sem_leitura and diagnostico is not None:
        diagnostico.append("Aviso: em %d peça(s) %s" % (sem_leitura, ac.TEXTO_SEM_TRANSPARENCIA))
    for n, (forma, _) in enumerate(formas, start=1):
        item = corel_catalogo.ler_item(forma, n)
        if item is None:                         # bitmap não é peça
            continue
        profundidade = n if corel_acabamento.PRIMEIRO_ITEM_E_O_TOPO else len(formas) - n
        invisivel = not item.cor and not item.preenchido
        solta = item.linha and item.cor not in cf.ptm.MAPA_MATERIAIS
        peca = None
        info = corel_acabamento.ler_preenchimento(ponte.app, forma)
        de_fora = item.texto or invisivel or solta or item.cor == "?" or not _livre(forma)
        if diagnostico is not None:
            diagnostico.append("peça %s (Type %s)%s: %s" % (
                item.rotulo, _tentar(lambda: int(forma.Type), "?"), " [de fora]" if de_fora else "", info.texto()))
        if not de_fora:
            peca = _tentar(lambda: _ler_peca(ponte, forma, item, profundidade, info, transp))
        if peca is None:
            fora += 1
        else:
            pecas.append(peca)
    return pecas, fora


def previas(ponte: Any) -> List[Any]:
    return [s for s, _ in corel_catalogo.formas_da_pagina(ponte, previas=True) if nome_forma(s) == NOME_PREVIA]


def _por_id(ponte: Any) -> Dict[str, Any]:
    return {str(_tentar(lambda: int(s.StaticID))): s for s, _ in corel_catalogo.formas_da_pagina(ponte)}


def faltando(ponte: Any, ids: List[Any]) -> int:
    """Quantas dessas peças não estão mais na página ativa."""
    achadas = _por_id(ponte)
    return sum(str(i) not in achadas for i in ids)


def _apagar_previas(copias: List[Any], log: List[str]) -> None:
    for copia in copias:
        try:
            copia.Delete()
        except Exception as e:
            log.append("ERRO: não apaguei uma cópia de prévia (%s)" % e)


def _criar_previa(forma: Any, cor: str) -> None:
    copia = forma.Duplicate(0, 0)
    try:
        copia.Name = NOME_PREVIA
        if nome_forma(copia) != NOME_PREVIA:
            raise RuntimeError("não consegui dar nome à cópia")
        copia.Fill.ApplyNoFill()
        corel_acabamento._contorno(copia, ac.hex_para_rgb(cor))
        copia.Outline.Width = LARGURA_PREVIA_MM
    except Exception:
        _tentar(copia.Delete)     # nunca deixar uma cópia sem marca no documento
        raise


def _num_passo(ponte: Any, nome: str, acao) -> List[str]:
    log: List[str] = []
    ponte.doc.BeginCommandGroup(nome)
    try:
        acao(log)
    finally:
        ponte.doc.EndCommandGroup()
    _tentar(lambda: ponte.app.Refresh())
    return log


def mostrar_previa(ponte: Any, linhas: List[Dict[str, Any]]) -> List[str]:
    """Cópias coloridas das peças cuja sugestão muda o contorno. Um Ctrl+Z desfaz."""
    mudar = [x for x in linhas if x["sugerido"] and x["sugerido"] != x["atual"]]
    if not mudar:
        return []
    formas = _por_id(ponte)

    def acao(log: List[str]) -> None:
        for x in mudar:
            try:
                _criar_previa(formas[str(x["id"])], x["sugerido"])
            except Exception as e:
                log.append("ERRO: sem prévia em %s (%s)" % (x["rotulo"], e))
    return _num_passo(ponte, NOME_DESFAZER_PREVIA, acao)


def descartar(ponte: Any) -> Tuple[int, List[str]]:
    copias = previas(ponte)
    if not copias:
        return 0, []
    log = _num_passo(ponte, NOME_DESFAZER_PREVIA, lambda log: _apagar_previas(copias, log))
    return len(copias) - len(log), log


def aplicar(ponte: Any, linhas: List[Dict[str, Any]], escolhas: Dict[str, str]) -> Tuple[List[str], set]:
    """Apaga a prévia, achata os gradientes (cor média) e pinta o contorno escolhido ('' = não mexer;
    escolher adesivo mantém o gradiente). Um passo de desfazer. Devolve (log, ids com erro)."""
    copias = previas(ponte)
    formas = _por_id(ponte)
    erros: set = set()

    def acao(log: List[str]) -> None:
        _apagar_previas(copias, log)
        for x in linhas:
            cor = escolhas.get(str(x["id"]), "")
            if not cor:
                continue
            try:
                for ident in (x.get("achatar") or []) if cor != ac.HEX_ADESIVO else []:
                    forma = formas[str(ident)]
                    info = corel_acabamento.ler_preenchimento(ponte.app, forma)
                    if info.gradiente:
                        media = corel_acabamento.achatar_gradiente(ponte.app, forma, info.paradas)
                        log.append("%s: gradiente virou cor chapada %s (média)" % (x["rotulo"], media))
                if cor == x["atual"]:
                    continue
                corel_acabamento._contorno(formas[str(x["id"])], ac.hex_para_rgb(cor))
                log.append("%s: %s" % (x["rotulo"], mt.nome_material(cor)))
            except Exception as e:
                erros.add(str(x["id"]))
                log.append("ERRO: não apliquei em %s (%s)" % (x["rotulo"], e))
    return _num_passo(ponte, NOME_DESFAZER, acao), erros
