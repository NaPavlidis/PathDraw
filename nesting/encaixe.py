"""Encaixe de várias peças em uma ou mais chapas (v1: retângulos envolventes).

Espaçamento: cada peça é "inflada" pelo espaço na largura e na altura, e a
área útil da chapa ganha o mesmo espaço a mais. Assim, entre duas peças
vizinhas sobra sempre pelo menos `espaco` mm, e a última peça pode encostar
na margem (o espaço não é cobrado na borda).

Para chegar perto do "menor espaço possível", o encaixe é tentado com várias
ordens de peças e várias heurísticas do MaxRects, e fica o melhor resultado:
menos chapas e, empatando, a última chapa mais compacta.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Hashable, Iterable, List, Optional, Sequence, Tuple

from .maxrects import EPS, HEURISTICAS, ChapaMaxRects
from .modelos import Colocacao, Peca, Resultado

TAMANHO_MINIMO = 0.01  # mm; linhas retas (altura 0) viram uma tira fininha

ORDENS: Dict[str, Callable[[Peca], Tuple[float, ...]]] = {
    "area": lambda p: (p.largura * p.altura, max(p.largura, p.altura)),
    "lado_maior": lambda p: (max(p.largura, p.altura), min(p.largura, p.altura)),
    "altura": lambda p: (p.altura, p.largura),
    "largura": lambda p: (p.largura, p.altura),
    "perimetro": lambda p: (p.largura + p.altura, p.largura * p.altura),
}


class ErroEncaixe(ValueError):
    pass


def encaixar(
    pecas: Iterable[Peca],
    chapa_largura: float,
    chapa_altura: float,
    espaco: float = 0.0,
    margem: float = 0.0,
    rotacao: bool = True,
    max_chapas: Optional[int] = None,
    heuristicas: Sequence[str] = HEURISTICAS,
    ordens: Optional[Sequence[str]] = None,
    progresso: Optional[Callable[[int, int], None]] = None,
    quantidades: Optional[Dict[Hashable, Any]] = None,
    cancelar: Optional[Callable[[], bool]] = None,
) -> Resultado:
    """Encaixa as peças e devolve um Resultado.

    rotacao=False proíbe girar qualquer peça; com True, cada peça ainda
    respeita o próprio `pode_girar`.
    max_chapas: limite de chapas (None = quantas forem precisas). Peças que
    não couberem ficam em `nao_couberam`.
    progresso: chamado como progresso(feitas, total) depois de cada
    tentativa (ordem x heurística), para a barra de progresso da janela.
    quantidades: id -> quantas vezes a peça entra (contando a original; padrão 1)
    ou quantidades.ENCHER (o máximo que couber nas sobras das chapas). As cópias
    saem com o mesmo peca_id e Colocacao.copia = 1, 2...
    """
    from .quantidades import ENCHER, normalizar, numerar_copias
    pecas = list(pecas)
    if chapa_largura <= 0 or chapa_altura <= 0:
        raise ErroEncaixe("O tamanho da chapa precisa ser maior que zero.")
    if espaco < 0 or margem < 0:
        raise ErroEncaixe("Espaço e margem não podem ser negativos.")
    util_w = chapa_largura - 2 * margem + espaco
    util_h = chapa_altura - 2 * margem + espaco
    if chapa_largura - 2 * margem <= 0 or chapa_altura - 2 * margem <= 0:
        raise ErroEncaixe("A margem é grande demais para essa chapa.")
    ids = [p.id for p in pecas]
    if len(set(ids)) != len(ids):
        raise ErroEncaixe("Há peças com o mesmo id.")
    for p in pecas:
        if p.largura < 0 or p.altura < 0:
            raise ErroEncaixe("Peça %r com tamanho negativo." % (p.id,))

    qtd = normalizar(ids, quantidades)
    # as cópias são a mesma Peca repetida (o mesmo peca_id); as de "encher" vão por último
    fixas = [p for p in pecas if qtd[p.id] != ENCHER for _k in range(int(qtd[p.id]))]
    encher = [p for p in pecas if qtd[p.id] == ENCHER]

    melhor: Optional[Resultado] = None
    melhor_nota = None
    lista_ordens = list(ordens or ORDENS)
    total = len(lista_ordens) * len(heuristicas)
    feitas = 0
    vistas = set()
    for nome_ordem in lista_ordens:
        chave = ORDENS[nome_ordem]
        ordenadas = sorted(fixas, key=chave, reverse=True)
        sequencia = tuple(id(p) for p in ordenadas)
        for heur in heuristicas:
            if cancelar is not None and cancelar():
                from .contorno import Cancelado
                raise Cancelado()
            feitas += 1
            if (sequencia, heur) in vistas:   # mesma ordem de peças (ex.: todas iguais): mesmo resultado
                if progresso is not None:
                    progresso(feitas, total)
                continue
            vistas.add((sequencia, heur))
            res = _encaixar_uma_vez(
                ordenadas, chapa_largura, chapa_altura, util_w, util_h,
                espaco, margem, rotacao, max_chapas, heur, encher,
            )
            res.heuristica = "%s/%s" % (nome_ordem, heur)
            nota = _nota_resultado(res)
            if melhor_nota is None or nota < melhor_nota:
                melhor, melhor_nota = res, nota
            if progresso is not None:
                progresso(feitas, total)
    assert melhor is not None
    numerar_copias(melhor)
    melhor.pedidas = {pid: int(q) for pid, q in qtd.items() if q != ENCHER}
    melhor.encher = [p.id for p in encher]
    return melhor


def _nota_resultado(res: Resultado) -> Tuple[float, ...]:
    # 1) mais peças colocadas; 2) menos chapas; 3) mais cópias no "encher"; 4) última chapa mais compacta
    if res.n_chapas:
        lw, lh = res.envolvente(res.n_chapas - 1)
        compacto = lw * lh
        lado = max(lw, lh)
    else:
        compacto = lado = 0.0
    return (len(res.nao_couberam), res.n_chapas, -len(res.colocacoes), round(compacto, 6), round(lado, 6))


def _encaixar_uma_vez(
    pecas: List[Peca],
    chapa_largura: float,
    chapa_altura: float,
    util_w: float,
    util_h: float,
    espaco: float,
    margem: float,
    rotacao: bool,
    max_chapas: Optional[int],
    heuristica: str,
    encher: Sequence[Peca] = (),
) -> Resultado:
    res = Resultado(chapa_largura, chapa_altura, margem, espaco)
    chapas: List[ChapaMaxRects] = []
    nao_cabe = set()   # peças que não cabem nem numa chapa vazia (as cópias também não)
    for p in pecas:
        if p.id in nao_cabe:
            res.nao_couberam.append(p.id)
            continue
        w = max(p.largura, TAMANHO_MINIMO) + espaco
        h = max(p.altura, TAMANHO_MINIMO) + espaco
        girar = rotacao and p.pode_girar
        vazia = ChapaMaxRects(util_w, util_h)
        if not vazia.cabe(w, h, girar):
            res.nao_couberam.append(p.id)
            nao_cabe.add(p.id)
            continue
        posto = False
        for indice, chapa in enumerate(chapas):
            pos = chapa.melhor_posicao(w, h, girar, heuristica)
            if pos is not None:
                _registrar(res, chapa, indice, p, pos, margem)
                posto = True
                break
        if not posto:
            if max_chapas is not None and len(chapas) >= max_chapas:
                res.nao_couberam.append(p.id)
                continue
            chapas.append(vazia)
            pos = vazia.melhor_posicao(w, h, girar, heuristica)
            assert pos is not None
            _registrar(res, vazia, len(chapas) - 1, p, pos, margem)
    # "encher a chapa": cópias nas sobras das chapas abertas (sem nenhuma, abre uma)
    from .quantidades import teto_encher
    for p in encher:
        w = max(p.largura, TAMANHO_MINIMO) + espaco
        h = max(p.altura, TAMANHO_MINIMO) + espaco
        girar = rotacao and p.pode_girar
        if not ChapaMaxRects(util_w, util_h).cabe(w, h, girar):
            res.nao_couberam.append(p.id)
            continue
        if not chapas:
            if max_chapas is not None and max_chapas <= 0:
                continue
            chapas.append(ChapaMaxRects(util_w, util_h))
        teto = teto_encher(util_w * util_h * len(chapas), w * h)
        postas = 0
        while postas < teto:
            for indice, chapa in enumerate(chapas):
                pos = chapa.melhor_posicao(w, h, girar, heuristica)
                if pos is not None:
                    _registrar(res, chapa, indice, p, pos, margem)
                    postas += 1
                    break
            else:
                break
    res.n_chapas = len(chapas)
    return res


def _registrar(res: Resultado, chapa: ChapaMaxRects, indice: int, p: Peca, pos, margem: float) -> None:
    _nota, x, y, w, h, girada = pos
    chapa.colocar(x, y, w, h)
    larg, alt = (p.altura, p.largura) if girada else (p.largura, p.altura)
    res.colocacoes.append(
        Colocacao(
            peca_id=p.id,
            chapa=indice,
            x=margem + x,
            y=margem + y,
            largura=larg,
            altura=alt,
            girada=girada,
        )
    )


def verificar(res: Resultado, tolerancia: float = 1e-6) -> List[str]:
    """Confere o resultado e devolve a lista de problemas (vazia = tudo certo).

    Usado nos testes e também pelo trace_draw.py antes de mexer no Corel.
    """
    problemas: List[str] = []
    m, e = res.margem, res.espaco
    for c in res.colocacoes:
        if c.chapa < 0 or c.chapa >= res.n_chapas:
            problemas.append("peça %r numa chapa inexistente" % (c.peca_id,))
        if (
            c.x < m - tolerancia
            or c.y < m - tolerancia
            or c.x + c.largura > res.chapa_largura - m + tolerancia
            or c.y + c.altura > res.chapa_altura - m + tolerancia
        ):
            problemas.append("peça %r fora da área útil da chapa" % (c.peca_id,))
    for i in range(res.n_chapas):
        cs = res.da_chapa(i)
        for a_i in range(len(cs)):
            a = cs[a_i]
            aw = max(a.largura, TAMANHO_MINIMO)
            ah = max(a.altura, TAMANHO_MINIMO)
            for b in cs[a_i + 1:]:
                bw = max(b.largura, TAMANHO_MINIMO)
                bh = max(b.altura, TAMANHO_MINIMO)
                separadas = (
                    a.x + aw + e <= b.x + tolerancia
                    or b.x + bw + e <= a.x + tolerancia
                    or a.y + ah + e <= b.y + tolerancia
                    or b.y + bh + e <= a.y + tolerancia
                )
                if not separadas:
                    problemas.append(
                        "peças %r e %r se sobrepõem ou estão a menos de %s mm"
                        % (a.peca_id, b.peca_id, e)
                    )
    return problemas


__all__ = ["encaixar", "verificar", "ErroEncaixe", "ORDENS", "EPS"]
