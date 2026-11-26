"""Encaixe de várias peças em uma ou mais chapas (v1: retângulos envolventes).

Espaçamento: cada peça é "inflada" pelo espaço na largura e na altura, e a
área útil da chapa ganha o mesmo espaço a mais. Assim, entre duas peças
vizinhas sobra sempre pelo menos `espaco` mm, e a última peça pode encostar
na margem (o espaço não é cobrado na borda).

Para chegar perto do "menor espaço possível", o encaixe é tentado com várias
ordens de peças e várias heurísticas do MaxRects, e fica o melhor resultado:
menos chapas e, empatando, a última chapa mais compacta.

Sobra "retangular" (o padrão; veja sobra.py): as peças crescem ao longo de um
eixo, com a frente o mais reta possível, e a sobra fica um retângulo com a
largura (ou a altura) inteira da chapa, do lado escolhido. Sobra "maximo": o
encaixe de antes (só o aproveitamento conta).
"""

from __future__ import annotations

import math
import random
import time
from typing import Any, Callable, Dict, Hashable, Iterable, List, Optional, Sequence, Tuple

from .maxrects import EPS, HEURISTICAS, ChapaMaxRects, _nota as _nota_heuristica
from .modelos import Colocacao, Peca, Resultado
from .sobra import (LADO_PADRAO, PASSO_IRREGULAR, SOBRA_MAXIMO, SOBRA_PADRAO, SOBRA_RETANGULAR, Perfil, Quadro,
                    ler_lado, ler_sobra, nota_faixa, resultado_de)

HEURISTICAS_FAIXA = ("bl", "bssf", "baf")   # o 4º critério da pontuação no modo retangular
MELHORIAS_RETANGULO = 40                    # passadas de melhoria no modo retangular (no máximo)
TEMPO_MELHORIAS_RETANGULO = 1.5             # segundos para as passadas de melhoria (no máximo)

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
    sobra: str = SOBRA_PADRAO,
    lado: str = LADO_PADRAO,
    limite_tempo: Optional[float] = None,
) -> Resultado:
    """Encaixa as peças e devolve um Resultado.

    sobra: 'retangular' (padrão: o conjunto o mais retangular possível, com a
    sobra um retângulo inteiro do `lado` escolhido: direita, embaixo, esquerda
    ou cima) ou 'maximo' (só o aproveitamento conta, como antes).
    limite_tempo: no retangular, o máximo de segundos das passadas de melhoria.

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
    try:
        sobra = ler_sobra(sobra)
        lado = ler_lado(lado)
    except ValueError as erro:
        raise ErroEncaixe(str(erro))
    if sobra == SOBRA_RETANGULAR:
        return _encaixar_retangular(pecas, qtd, chapa_largura, chapa_altura, espaco, margem, rotacao, max_chapas,
                                    ordens, progresso, cancelar, lado, limite_tempo)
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
    melhor.sobra, melhor.lado_sobra = SOBRA_MAXIMO, ""
    return melhor


# ---------------------------------------------------------------- sobra retangular (strip packing)

def _encaixar_retangular(pecas, qtd, chapa_largura, chapa_altura, espaco, margem, rotacao, max_chapas,
                         ordens, progresso, cancelar, lado, limite_tempo) -> Resultado:
    """O modo 'retangular': o cálculo é feito com a sobra à direita (Quadro) e trazido de
    volta. Várias ordens x heurísticas e depois as passadas de melhoria (mudar de lugar na
    ordem ou girar as peças que mais avançam a frente)."""
    from .contorno import Cancelado
    from .quantidades import ENCHER, numerar_copias
    inicio = time.monotonic()
    quadro = Quadro(lado, chapa_largura, chapa_altura)
    W, H = quadro.largura, quadro.altura
    util_w = W - 2 * margem + espaco
    util_h = H - 2 * margem + espaco

    def canonica(p: Peca) -> Peca:
        return Peca(p.id, p.altura, p.largura, p.pode_girar) if quadro.troca_eixos else p

    fixas = [canonica(p) for p in pecas if qtd[p.id] != ENCHER for _k in range(int(qtd[p.id]))]
    encher = [canonica(p) for p in pecas if qtd[p.id] == ENCHER]
    lista_ordens = list(ordens or ORDENS)
    passadas = MELHORIAS_RETANGULO
    prazo = inicio + min(TEMPO_MELHORIAS_RETANGULO, float(limite_tempo)) if limite_tempo else \
        inicio + TEMPO_MELHORIAS_RETANGULO
    total = len(lista_ordens) * len(HEURISTICAS_FAIXA) + passadas
    feitas = 0

    def checar() -> None:
        if cancelar is not None and cancelar():
            raise Cancelado()

    def rodar(seq, heur):
        return _faixa_uma_vez(seq, W, H, util_w, util_h, espaco, margem, rotacao, max_chapas, heur, encher)

    melhor = None   # (nota, resultado, índices, sequência, heurística)
    vistas = set()
    for nome_ordem in lista_ordens:
        seq = [(p, None) for p in sorted(fixas, key=ORDENS[nome_ordem], reverse=True)]
        chave_seq = tuple(id(p) for p, _f in seq)
        for heur in HEURISTICAS_FAIXA:
            checar()
            feitas += 1
            if (chave_seq, heur) not in vistas:
                vistas.add((chave_seq, heur))
                res, indices = rodar(seq, heur)
                res.heuristica = "retangular/%s/%s" % (nome_ordem, heur)
                nota = nota_faixa(res)
                if melhor is None or nota < melhor[0]:
                    melhor = (nota, res, indices, seq, heur)
            if progresso is not None:
                progresso(feitas, total)

    # passadas de melhoria: as peças que mais avançam a frente da última chapa vão mais para o
    # começo da ordem, trocam de lugar com outra ou giram
    rnd = random.Random(11)

    def chave(seq, heur):
        return heur, tuple((id(p), f) for p, f in seq)

    tentadas = {chave(m[3], m[4]) for m in [melhor] if m is not None}
    for k in range(passadas):
        if time.monotonic() > prazo or melhor is None or len(melhor[3]) < 1:
            break
        checar()
        nota0, res0, indices0, seq0, heur = melhor
        nova = None
        for _vez in range(8):       # uma variação que ainda não foi tentada (cópias iguais trocadas não contam)
            nova = _variar_faixa(res0, indices0, seq0, rotacao, rnd)
            if nova is not None and chave(nova, heur) not in tentadas:
                break
            nova = None
        feitas += 1
        if nova is not None:
            tentadas.add(chave(nova, heur))
            res, indices = rodar(nova, heur)
            res.heuristica = "retangular/melhoria %d/%s" % (k + 1, heur)
            nota = nota_faixa(res)
            if nota < nota0:
                melhor = (nota, res, indices, nova, heur)
        if progresso is not None:
            progresso(min(feitas, total), total)
    if progresso is not None:
        progresso(total, total)

    res = melhor[1]
    resultado_de(res, quadro)
    numerar_copias(res)
    res.pedidas = {pid: int(q) for pid, q in qtd.items() if q != ENCHER}
    res.encher = [p.id for p in encher]
    res.sobra, res.lado_sobra = SOBRA_RETANGULAR, quadro.lado
    res.segundos = time.monotonic() - inicio
    return res


def _variar_faixa(res: Resultado, indices: List[int], seq, rotacao: bool, rnd: random.Random):
    """Uma variação da sequência (ou None): uma das peças que mais avançam a frente da última
    chapa vai para mais cedo na ordem, troca de lugar com outra ou é girada."""
    if not res.n_chapas:
        return None
    ultima = res.n_chapas - 1
    frente = [(c.x + c.largura, k, c) for c, k in zip(res.colocacoes, indices) if c.chapa == ultima and k >= 0]
    if not frente:
        return None
    frente.sort(key=lambda t: -t[0])
    _borda, k, c = frente[rnd.randrange(min(3, len(frente)))]
    nova = list(seq)
    peca, _forcar = nova[k]
    movimentos = ["antecipar", "trocar"]
    if rotacao and peca.pode_girar and abs(peca.largura - peca.altura) > EPS:
        movimentos.append("girar")
    mov = rnd.choice(movimentos)
    if mov == "girar":
        nova[k] = (peca, not c.girada)            # força o outro giro
    elif mov == "antecipar":
        if k == 0:
            return None
        item = nova.pop(k)
        nova.insert(rnd.randrange(0, k), item)
    else:
        j = rnd.randrange(len(nova))
        if j == k:
            return None
        nova[k], nova[j] = nova[j], nova[k]
    return nova


class _EstadoFaixa:
    """Uma chapa no modo retangular: os retângulos livres, a frente e o perfil."""

    def __init__(self, util_w: float, util_h: float):
        self.mr = ChapaMaxRects(util_w, util_h)
        self.frente = 0.0
        self.topo = float("inf")
        self.base = 0.0
        self.perfil = Perfil(util_h)

    def melhor_posicao(self, opcoes, heuristica: str):
        """(x, y, w, h, girada) pela pontuação do modo retangular, ou None."""
        cands = []
        for livre in self.mr.livres:
            fx, fy, fw, fh = livre
            for ww, hh, girada in opcoes:
                if ww > fw + EPS or hh > fh + EPS:
                    continue
                ys = (fy,) if fh - hh <= EPS else (fy, fy + fh - hh)
                for y in ys:
                    avanco = max(self.frente, fx + ww)
                    vao = max(self.base, y + hh) - min(self.topo, y)
                    cands.append((avanco, avanco * vao, fx, y, ww, hh, girada, livre))
        if not cands:
            return None
        # 1) o menor avanço da frente; 2) a menor área envolvente
        a_min = min(c[0] for c in cands)
        cands = [c for c in cands if c[0] <= a_min + 1e-6]
        b_min = min(c[1] for c in cands)
        cands = [c for c in cands if c[1] <= b_min + 1e-6 * max(1.0, b_min)]
        # 3) a frente mais reta (o desvio do perfil; até PASSO_IRREGULAR mm do melhor é empate);
        # 4) a heurística de antes, à esquerda e no alto
        desvios = [math.sqrt(self.perfil.variancia_com(c[3], c[5], c[4])) for c in cands]
        limite = min(desvios) + PASSO_IRREGULAR
        melhor, melhor_nota = None, None
        for c, desvio in zip(cands, desvios):
            _a, _b, x, y, ww, hh, girada, livre = c
            nota = (0.0 if desvio <= limite else desvio, _nota_heuristica(heuristica, livre, ww, hh), x, y)
            if melhor_nota is None or nota < melhor_nota:
                melhor, melhor_nota = (x, y, ww, hh, girada), nota
        return melhor

    def colocar(self, x: float, y: float, w: float, h: float) -> None:
        self.mr.colocar(x, y, w, h)
        self.frente = max(self.frente, x + w)
        self.topo = min(self.topo, y)
        self.base = max(self.base, y + h)
        self.perfil.colocar(y, h, w)


def _opcoes_faixa(p: Peca, w: float, h: float, rotacao: bool, forcar: Optional[bool]):
    girar = rotacao and p.pode_girar
    opcoes = [(w, h, False)]
    if girar and abs(w - h) > EPS:
        opcoes.append((h, w, True))
    if forcar is not None and len(opcoes) == 2:
        opcoes = [o for o in opcoes if o[2] == forcar]
    return opcoes


def _faixa_uma_vez(seq, chapa_largura, chapa_altura, util_w, util_h, espaco, margem, rotacao, max_chapas,
                   heuristica, encher: Sequence[Peca] = ()) -> Tuple[Resultado, List[int]]:
    """Uma tentativa do modo retangular (no referencial com a sobra à direita). seq: lista de
    (peça, forçar_giro: None/False/True). Devolve (resultado, índice na seq de cada colocação;
    -1 para as de "encher")."""
    from .quantidades import teto_encher
    res = Resultado(chapa_largura, chapa_altura, margem, espaco)
    chapas: List[_EstadoFaixa] = []
    indices: List[int] = []
    nao_cabe = set()

    def registrar(indice_chapa: int, p: Peca, pos, k: int) -> None:
        x, y, ww, hh, girada = pos
        chapas[indice_chapa].colocar(x, y, ww, hh)
        larg, alt = (p.altura, p.largura) if girada else (p.largura, p.altura)
        res.colocacoes.append(Colocacao(peca_id=p.id, chapa=indice_chapa, x=margem + x, y=margem + y,
                                        largura=larg, altura=alt, girada=girada))
        indices.append(k)

    def por(p: Peca, opcoes, k: int) -> bool:
        for i, ch in enumerate(chapas):
            pos = ch.melhor_posicao(opcoes, heuristica)
            if pos is not None:
                registrar(i, p, pos, k)
                return True
        if max_chapas is not None and len(chapas) >= max_chapas:
            return False
        chapas.append(_EstadoFaixa(util_w, util_h))
        pos = chapas[-1].melhor_posicao(opcoes, heuristica)
        if pos is None:
            chapas.pop()
            return False
        registrar(len(chapas) - 1, p, pos, k)
        return True

    for k, (p, forcar) in enumerate(seq):
        w = max(p.largura, TAMANHO_MINIMO) + espaco
        h = max(p.altura, TAMANHO_MINIMO) + espaco
        if (p.id, forcar) in nao_cabe:
            res.nao_couberam.append(p.id)
            continue
        opcoes = _opcoes_faixa(p, w, h, rotacao, forcar)
        if not any(ww <= util_w + EPS and hh <= util_h + EPS for ww, hh, _g in opcoes):
            res.nao_couberam.append(p.id)
            nao_cabe.add((p.id, forcar))
            continue
        if not por(p, opcoes, k):
            res.nao_couberam.append(p.id)
    for p in encher:
        w = max(p.largura, TAMANHO_MINIMO) + espaco
        h = max(p.altura, TAMANHO_MINIMO) + espaco
        opcoes = _opcoes_faixa(p, w, h, rotacao, None)
        if not any(ww <= util_w + EPS and hh <= util_h + EPS for ww, hh, _g in opcoes):
            res.nao_couberam.append(p.id)
            continue
        if not chapas:
            if max_chapas is not None and max_chapas <= 0:
                continue
            chapas.append(_EstadoFaixa(util_w, util_h))
        teto = teto_encher(util_w * util_h * len(chapas), w * h)
        postas = 0
        while postas < teto:
            achou = False
            for i, ch in enumerate(chapas):
                pos = ch.melhor_posicao(opcoes, heuristica)
                if pos is not None:
                    registrar(i, p, pos, -1)
                    postas += 1
                    achou = True
                    break
            if not achou:
                break
    res.n_chapas = len(chapas)
    return res, indices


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

    Usado nos testes e também pelo pathdraw.py antes de mexer no Corel.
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
