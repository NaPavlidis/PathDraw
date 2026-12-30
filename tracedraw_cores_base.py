"""As cores das chapas do 'Trocar base' no TraceDraw: lê as peças da primeira página (nada muda no desenho) e aplica a
regra pura de `catalogo/cores_base.py`. A cor do fundo vem da mesma função do botão SVG (`tda.cor_do_fundo`)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Sequence, Tuple

import motor_tracedraw as td
import tracedraw_acabamento as tda
import tracedraw_plaquinha
from catalogo import cores_base as cb
from catalogo import trocar_base as tb
from nesting import acabamento as ac

NOMES = {cb.INTERNA: "chapa interna", cb.EXTERNA: "chapa externa"}
MAX_CORES_NO_RELATORIO = 6


# as cores fixas, em ordem de preferência; o hex é o que o TraceDraw mostra para esses CMYK
RESERVAS = ({"hex": "#d1ad65", "v": tda.cor_cmyk(tb.DOURADO), "nome": "dourado"},
            {"hex": "#211e1f", "v": tda.cor_cmyk(tb.PRETO), "nome": "preto"})


def _gravavel(o: Optional[Dict[str, Any]], cor: Sequence[int]) -> Dict[str, Any]:
    """{'hex', 'v'} de uma cor lida (`cor` = CMYK ou RGB). Preenchimento sólido RGB/CMYK da peça `o`: a cor EXATA dela,
    e a média de um gradiente em RGB exato: no layout sai o que a prévia disse e, na página do SVG, a base é convertida
    como as peças. O resto (spot, cinza...) em CMYK."""
    if o is not None and o.get("ft") == "uniform" and o.get("fc"):
        lida = o["fc"]
        exata = tda._modelo(lida.get("v")) in ("rgb", "cmyk")
        return {"hex": str(lida.get("hex") or "#000000").lower(),
                "v": lida["v"] if exata else tda.cor_cmyk(tda.fundo_cmyk(cor))}
    return tda.cor_de_v(tda.cor_rgb(cor) if len(cor) == 3 else tda.cor_cmyk(cor))


def _folhas_do_corpo(arv: tda.Arvore, ids: Sequence[int]) -> Tuple[List[Dict[str, Any]], int]:
    """(peças de dentro dos grupos, de trás para a frente; quantos grupos ficaram de fora). Num grupo girado ou
    escalado as posições de dentro não são as da página: ele não entra na conta."""
    folhas: List[Dict[str, Any]] = []
    fora = 0
    for i in ids:
        o = arv.objetos.get(int(i))
        if o is None:
            continue
        if o.get("tipo") != tda.TIPO_GRUPO:
            folhas.append(o)
            continue
        filhos = [f for f in o.get("filhos") or [] if int(f) in arv.objetos]
        dentro = tb.bases.caixa_envolvente([tb.caixa(arv.obj(f)) for f in filhos])
        if dentro is None or max(abs(a - b) for a, b in zip(dentro, tb.caixa(o))) > tb.TOLERANCIA_GRUPO_MM:
            fora += 1
            continue
        f_, n = _folhas_do_corpo(arv, filhos)
        folhas += f_
        fora += n
    return folhas, fora


def _tem_bitmap(arv: tda.Arvore, o: Dict[str, Any]) -> bool:
    return o.get("tipo") == tda.TIPO_BITMAP or any(
        _tem_bitmap(arv, arv.obj(f)) for f in o.get("filhos") or [] if int(f) in arv.objetos)


def _cor_do_adesivo(arv: tda.Arvore, folhas: Sequence[Dict[str, Any]], paradas: Dict[int, Any]) -> Optional[Dict[str, Any]]:
    """A cor do MAIOR adesivo do corpo, só quando a leitura é confiável: todo em vetor. Com imagem dentro o programa não
    sabe a cor dominante, e None é melhor que um palpite."""
    adesivos = [o for o in folhas if o.get("quadro")]
    if not adesivos:
        return None
    maior = max(adesivos, key=tda._area)
    cor, _ = (None, "") if _tem_bitmap(arv, maior) else tda._cor_do_objeto(arv, maior, paradas)
    return None if cor is None else _gravavel(None, cor)


def _cor_do_fundo(arv: tda.Arvore, ids: Sequence[int], paradas: Dict[int, Any]) -> Tuple[Dict[str, Any], str]:
    fundo = tb.peca_de_fundo(ids, arv.objetos, ())
    if fundo is not None:
        o = arv.obj(fundo)
        if tda._cor_do_objeto(arv, o, paradas)[0] is not None:
            cor, texto = tda.cor_do_fundo(arv, [fundo], paradas)
            return _gravavel(o, cor), texto
    cor, texto = tda.cor_do_fundo(arv, ids, paradas)       # o fundo não tem cor legível: o próximo maior que tenha
    return _gravavel(None, cor), texto + (
        "; ATENÇÃO: não li a cor da peça de fundo, confira" if "não tem cor" not in texto else "; ATENÇÃO: confira")


def escolher(cliente: td.ClienteMcp, arv: tda.Arvore, ids: Sequence[int], quantas: int,
             manuais: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{'chapas': [{'chapa', 'nome', 'cor', 'manual'}] na ordem das chapas (a de trás primeiro), 'linhas', 'grupos'}.
    `ids`: o corpo, sem a base antiga e sem a plaquinha. Base simples (uma chapa): é nela que o troféu se apoia, então
    leva a cor do fundo. `manuais`: {'interna', 'externa'} '#rrggbb' ou ''. tb.ErroTroca se as duas ficarem iguais."""
    try:
        a_mao = {c: cb.hex_valido((manuais or {}).get(c)) for c in (cb.INTERNA, cb.EXTERNA)}
    except ValueError as e:
        raise tb.ErroTroca(str(e))
    linhas: List[str] = []
    paradas: Dict[int, Any] = {}
    if arv.tem_gradiente(ids):
        try:
            paradas = tda.ler_paradas(cliente, int(arv.pagina.get("indice") or 1) - 1)
        except (td.ErroTraceDraw, OSError, ET.ParseError) as e:
            linhas.append("ATENÇÃO: não li as cores dos gradientes (%s); eles ficaram fora da conta das cores" % e)

    def manual(chapa: str) -> Tuple[Dict[str, Any], str]:
        v = tda.cor_rgb(ac.hex_para_rgb(a_mao[chapa]))
        return {"hex": a_mao[chapa], "v": v}, "escolhida por você"

    interna, de_onde_i = manual(cb.INTERNA) if a_mao[cb.INTERNA] else _cor_do_fundo(arv, ids, paradas)
    escolhidas = {cb.INTERNA: (interna, de_onde_i)}
    grupos: List[Dict[str, Any]] = []
    aviso = ""
    if quantas > 1:
        folhas, fora = _folhas_do_corpo(arv, ids)
        grupos = _grupos_de_cor(cliente, arv, folhas, paradas)
        if a_mao[cb.EXTERNA]:
            escolhidas[cb.EXTERNA] = manual(cb.EXTERNA)
        else:
            cor, de_onde, aviso = cb.segunda_cor(interna, grupos, _cor_do_adesivo(arv, folhas, paradas), RESERVAS)
            escolhidas[cb.EXTERNA] = (cor, de_onde)
        if cb.mesma_cor(interna["hex"], escolhidas[cb.EXTERNA][0]["hex"]):
            raise tb.ErroTroca("as duas chapas ficariam com a mesma cor (%s e %s): escolha outra cor para uma delas" % (
                interna["hex"], escolhidas[cb.EXTERNA][0]["hex"]))
        if fora:
            linhas.append("Fora da conta das cores: %d grupo(s) girado(s) ou redimensionado(s)" % fora)
    ordem = [cb.EXTERNA, cb.INTERNA] if quantas > 1 else [cb.INTERNA]
    nomes = NOMES if quantas > 1 else {cb.INTERNA: "chapa da base"}
    texto = ["Cor da %s: %s (%s)" % (nomes[c], escolhidas[c][0]["hex"], escolhidas[c][1]) for c in ordem]
    if aviso:
        texto.append("ATENÇÃO: " + aviso)
    if grupos:
        total = sum(g["area"] for g in grupos) or 1.0
        texto.append("Cores do corpo, pela área visível: " + ", ".join(
            "%s %.0f cm² (%.0f%%)" % (g["cor"]["hex"], g["area"] / 100.0, 100.0 * g["area"] / total)
            for g in grupos[:MAX_CORES_NO_RELATORIO]))
    return {"chapas": [{"chapa": c, "nome": nomes[c], "cor": escolhidas[c][0], "manual": bool(a_mao[c])} for c in ordem],
            "linhas": texto + linhas, "grupos": grupos}


def _grupos_de_cor(cliente: td.ClienteMcp, arv: tda.Arvore, folhas: Sequence[Dict[str, Any]], paradas: Dict[int, Any]
                   ) -> List[Dict[str, Any]]:
    """Só curva e forma com preenchimento dão cor; o adesivo (PowerClip) só cobre o que está atrás; texto e bitmap solto
    não entram."""
    import tracedraw_trocar_base as ttb
    usadas = [o for o in folhas if o.get("quadro") or (tb.e_peca(o) and o.get("ft") in ("uniform", "fountain"))]
    if not usadas:
        return []
    lidos = ttb._caminhos(cliente, [int(o["id"]) for o in usadas])
    areas = cb.areas_visiveis([tracedraw_plaquinha._aneis(o, lidos) for o in usadas])
    cores = []
    for o, area in zip(usadas, areas):
        cor = None if o.get("quadro") else tda._cor_de_preenchimento(o, paradas)[0]
        if cor is not None:
            cores.append((_gravavel(o, cor), area))
    return cb.agrupar(cores)
