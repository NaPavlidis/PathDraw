"""Encaixe pelo CONTORNO REAL das peças (v2), com o shapely.

Ideia (heurística "bottom-left" com gravidade para o canto superior esquerdo):

1. Cada peça vira um polígono (com furos) do shapely. Para o espaçamento,
   cada peça ganha em volta METADE do espaço (buffer): duas peças infladas
   que só se encostam ficam a `espaco` mm uma da outra.
2. As peças são encaixadas uma a uma, da maior área para a menor. Para cada
   peça e cada giro permitido, as posições candidatas encostam um ponto da
   peça (os cantos do contorno convexo e da caixa) em cada vértice do espaço
   livre da chapa. O espaço livre é a chapa menos as peças já postas, então
   os FUROS das peças postas e os vãos entre elas também são espaço livre:
   uma peça pequena pode entrar no furo de um anel.
3. As candidatas são ordenadas pela nota (mais para cima e depois mais para
   a esquerda) e testadas em lotes: primeiro um teste rápido (um ponto de
   dentro da peça tem que cair no espaço livre e a caixa tem que caber na
   chapa) e depois o teste exato de colisão dos polígonos (preparados).
4. A primeira candidata que serve é "deslizada" para cima e para a esquerda
   enquanto couber, para encostar nas vizinhas.
5. Quando a peça não cabe em nenhuma chapa aberta, abre-se outra.

Várias ordens de peças são tentadas dentro do limite de tempo, e fica o
melhor resultado (menos peças de fora, menos chapas, última chapa mais
compacta).

Coordenadas: mm, origem no canto superior esquerdo da chapa, y para BAIXO
(as do núcleo). O ângulo de cada Colocacao está no sentido do CorelDRAW
(anti-horário na tela); a peça gira em torno do seu ponto de referência
(`PecaContorno.referencia`) e `ref_x/ref_y` dizem onde esse ponto vai parar.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Hashable, Iterable, List, Optional, Sequence, Tuple

from .encaixe import ErroEncaixe
from .geometria import PoligonoFuros, Ponto, area_poligonos, caixa
from .modelos import Colocacao, Resultado

try:  # o shapely (e o numpy, que vem com ele) é opcional: sem ele, a v1 por retângulos
    import numpy as np
    import shapely
    from shapely import affinity
    from shapely.geometry import LineString, Polygon, box
    from shapely.ops import unary_union
    DISPONIVEL = True
    MOTIVO_INDISPONIVEL = ""
except ImportError as _erro:  # pragma: no cover - depende da máquina
    DISPONIVEL = False
    MOTIVO_INDISPONIVEL = str(_erro)

AVISO_SEM_SHAPELY = ("O encaixe pelo contorno precisa do shapely, que não está instalado. Usei o encaixe "
                     "por retângulo. Para instalar: py -m pip install shapely")

EPS = 0.005          # mm: folga do teste de colisão (encostar não é colidir)
LARGURA_LINHA = 0.1  # mm: espessura dada a linhas abertas (peças sem área)
LOTE = 384           # candidatas no teste exato de cada vez
BLOCO = 1 << 16      # candidatas no filtro rápido de cada vez (das de melhor nota)
PRIMEIRO_BLOCO = 4096  # as melhores candidatas, testadas antes de ordenar todas
CELULAS_GRADE = 800  # células no lado maior da chapa (grade de ocupação do filtro rápido)
MAX_CANDIDATAS = 250_000


class Cancelado(Exception):
    """O usuário cancelou o cálculo."""


@dataclass
class Precisao:
    nome: str
    tolerancia: float        # mm: achatamento das curvas (leitura no Corel)
    simplificar: float       # mm: simplificação dos polígonos usados no cálculo
    passo_giro: float        # graus entre os giros tentados (90 = 0/90/180/270)
    ancoras: int             # quantos pontos de cada peça encostam nos vértices livres
    ordens: Tuple[str, ...]  # ordens de peças tentadas
    deslizar: int            # rodadas de "deslizar" para cima/esquerda
    embaralhar: int = 0      # ordens aleatórias extras (dentro do limite de tempo)
    segmentos_arco: int = 4  # pontos por quarto de círculo no buffer
    gravidades: Tuple[str, ...] = ("auto",)  # direções para onde as peças são puxadas


PRECISOES: Dict[str, Precisao] = {
    "rapido": Precisao("rápido", tolerancia=0.5, simplificar=0.4, passo_giro=90, ancoras=8,
                       ordens=("area",), deslizar=1, segmentos_arco=2),
    "equilibrado": Precisao("equilibrado", tolerancia=0.2, simplificar=0.2, passo_giro=90, ancoras=12,
                            ordens=("area", "lado_maior"), deslizar=2, segmentos_arco=3,
                            gravidades=("auto", "outra")),
    "maximo": Precisao("máximo", tolerancia=0.1, simplificar=0.1, passo_giro=45, ancoras=24,
                       ordens=("area", "lado_maior", "largura", "altura", "perimetro"), deslizar=3,
                       embaralhar=12, segmentos_arco=4, gravidades=("auto", "outra")),
}
PRECISAO_PADRAO = "equilibrado"
LIMITE_TEMPO_PADRAO = 60.0  # segundos


def precisao(nome: Optional[str]) -> Precisao:
    """A configuração de uma precisão pelo nome ('rapido', 'equilibrado', 'maximo')."""
    chave = (nome or PRECISAO_PADRAO).strip().lower().replace("á", "a")
    if chave not in PRECISOES:
        raise ValueError("Precisão desconhecida: %r (use rapido, equilibrado ou maximo)." % nome)
    return PRECISOES[chave]


@dataclass
class PecaContorno:
    """Uma peça pelo contorno: polígonos com furos (mm, y para baixo).

    poligonos: [(externo, [furo, ...]), ...] (um grupo pode ter vários).
    linhas: polilinhas abertas (viram uma tira de LARGURA_LINHA).
    folga: mm a mais em volta (ex.: metade da espessura do contorno no Corel).
    referencia: o ponto em torno do qual a peça gira; None = centro da caixa.
    """

    id: Hashable
    poligonos: List[PoligonoFuros]
    pode_girar: bool = True
    folga: float = 0.0
    referencia: Optional[Ponto] = None
    linhas: List[List[Ponto]] = field(default_factory=list)

    def caixa(self) -> Tuple[float, float, float, float]:
        aneis = [e for e, _f in self.poligonos] + list(self.linhas)
        return caixa(aneis)

    @property
    def largura(self) -> float:
        x0, _y0, x1, _y1 = self.caixa()
        return x1 - x0

    @property
    def altura(self) -> float:
        _x0, y0, _x1, y1 = self.caixa()
        return y1 - y0

    @property
    def area(self) -> float:
        return area_poligonos(self.poligonos)

    def ponto_referencia(self) -> Ponto:
        if self.referencia is not None:
            return (float(self.referencia[0]), float(self.referencia[1]))
        x0, y0, x1, y1 = self.caixa()
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


# ---------------------------------------------------------------- geometria (shapely)

def _exigir_shapely() -> None:
    if not DISPONIVEL:
        raise ImportError("shapely indisponível: " + MOTIVO_INDISPONIVEL)


def geometria_real(peca: PecaContorno, com_folga: bool = True):
    """O desenho da peça no shapely (MultiPolygon/Polygon), sem espaçamento."""
    _exigir_shapely()
    partes = []
    for externo, furos in peca.poligonos:
        if len(externo) < 3:
            continue
        p = Polygon(externo, [f for f in furos if len(f) >= 3])
        if not p.is_valid:
            p = shapely.make_valid(p)
        partes.append(p)
    for linha in peca.linhas:
        if len(linha) >= 2:
            partes.append(LineString(linha).buffer(LARGURA_LINHA / 2.0, quad_segs=2))
        elif len(linha) == 1:
            partes.append(shapely.Point(linha[0]).buffer(LARGURA_LINHA / 2.0, quad_segs=2))
    geom = unary_union(partes) if partes else None
    if geom is not None:
        geom = _so_poligonos(geom)
    if geom is None or geom.is_empty or geom.area <= 1e-9:
        # sem área (linha reta sozinha, peça vazia): uma tira fininha na caixa
        x0, y0, x1, y1 = peca.caixa()
        if x1 - x0 < LARGURA_LINHA:
            x0, x1 = (x0 + x1) / 2 - LARGURA_LINHA / 2, (x0 + x1) / 2 + LARGURA_LINHA / 2
        if y1 - y0 < LARGURA_LINHA:
            y0, y1 = (y0 + y1) / 2 - LARGURA_LINHA / 2, (y0 + y1) / 2 + LARGURA_LINHA / 2
        geom = box(x0, y0, x1, y1)
    if com_folga and peca.folga > 0:
        geom = geom.buffer(peca.folga, quad_segs=3)
    return geom


def _so_poligonos(geom):
    """Só as partes com área (o make_valid/union pode devolver linhas soltas)."""
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    if hasattr(geom, "geoms"):
        polis = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty]
        if polis:
            return unary_union(polis)
    return None


def girar(geom, angulo: float, ref: Ponto):
    """Gira `angulo` graus no sentido do Corel (anti-horário na tela). Como o
    núcleo usa y para baixo, na conta do shapely o ângulo troca de sinal."""
    if not angulo:
        return geom
    return affinity.rotate(geom, -angulo, origin=ref, use_radians=False)


def colocar_geometria(geom, angulo: float, ref: Ponto, ref_final: Ponto):
    """A peça girada em torno de `ref` e levada para que `ref` caia em `ref_final`."""
    g = girar(geom, angulo, ref)
    return affinity.translate(g, ref_final[0] - ref[0], ref_final[1] - ref[1])


def angulos(passo: float, pode_girar: bool) -> List[float]:
    if not pode_girar or passo <= 0:
        return [0.0]
    n = max(1, int(round(360.0 / passo)))
    return [round(i * 360.0 / n, 6) for i in range(n)]


class _Giro:
    """Uma peça num giro: os polígonos do cálculo, já prontos."""

    __slots__ = ("angulo", "g_cheia", "g_teste", "caixa", "ancoras", "ancoras_rapidas", "pontos_dentro",
                 "n_coords", "area", "_copias")

    def copias(self, n: int):
        """Um array com n vezes o polígono de teste (para o teste vetorizado); os tamanhos
        mais usados ficam guardados (o shapely.transform não muda o array)."""
        if n > 4096:
            return np.full(n, self.g_teste, dtype=object)
        arr = self._copias.get(n)
        if arr is None:
            arr = self._copias[n] = np.full(n, self.g_teste, dtype=object)
        return arr

    def __init__(self, angulo, g_cheia, g_teste, ancoras):
        self.angulo = angulo
        self.g_cheia = g_cheia            # com metade do espaço em volta: o que ocupa a chapa
        self.g_teste = g_teste            # um tiquinho menor: encostar não conta como colisão
        self.caixa = g_cheia.bounds
        self.ancoras = ancoras            # array (k, 2)
        self.ancoras_rapidas = ancoras[:8]
        # pontos da peça usados no filtro rápido: um ponto de dentro de cada parte e vértices
        # do contorno (de teste) espalhados; nenhum deles pode cair dentro de uma peça já posta
        rp = [g_teste.representative_point()]
        if hasattr(g_teste, "geoms"):
            rp += [g.representative_point() for g in list(g_teste.geoms)[:4]]
        pontos = [[p.x, p.y] for p in rp]
        bordas = shapely.get_coordinates(g_teste)
        if len(bordas):
            passo = max(1, len(bordas) // 32)
            pontos += bordas[::passo].tolist()
        x0, y0, x1, y1 = g_teste.bounds
        gx, gy = np.meshgrid(np.linspace(x0, x1, 8)[1:-1], np.linspace(y0, y1, 8)[1:-1])
        gx, gy = gx.ravel(), gy.ravel()
        dentro = shapely.contains_xy(g_teste, gx, gy)
        pontos += np.column_stack([gx[dentro], gy[dentro]]).tolist()
        self.pontos_dentro = np.array(pontos, dtype=float)
        self.n_coords = len(shapely.get_coordinates(g_teste))
        self.area = g_cheia.area
        self._copias: Dict[int, Any] = {}


class _Preparada:
    """Uma peça pronta para o cálculo: o desenho real e os giros possíveis."""

    def __init__(self, peca: PecaContorno, cfg: Precisao, espaco: float, giros: Sequence[float]):
        self.peca = peca
        self.ref = peca.ponto_referencia()
        self.real = geometria_real(peca, com_folga=True)
        sem_folga = geometria_real(peca, com_folga=False)
        self.area_real = float(sem_folga.area)
        self.contorno_previa = shapely.simplify(sem_folga, max(cfg.simplificar, 0.15), preserve_topology=True)
        s = cfg.simplificar
        inflada = self.real.buffer(espaco / 2.0 + s, quad_segs=cfg.segmentos_arco)
        self.giros: List[_Giro] = []
        vistos: List[Any] = []
        for ang in giros:
            # peça simétrica (quadrado, círculo, retângulo a 180°...): o giro que repete o
            # desenho de outro é pulado (compara o desenho real, sem o espaço em volta)
            real_girada = girar(self.real, ang, self.ref)
            if self._repetido(real_girada, vistos):
                continue
            vistos.append(real_girada)
            g = girar(inflada, ang, self.ref)
            g = shapely.simplify(g, s, preserve_topology=True)
            if not g.is_valid:
                g = shapely.make_valid(g)
            g = _so_poligonos(g) or girar(inflada, ang, self.ref)
            teste = g.buffer(-EPS, join_style="mitre")
            teste = _so_poligonos(teste) if not teste.is_empty else None
            if teste is None or teste.is_empty:
                teste = g
            self.giros.append(_Giro(ang, g, teste, _ancoras(g, cfg.ancoras)))
        # peças iguais têm a mesma assinatura: se uma não coube numa chapa, a outra também não
        x0, y0, x1, y1 = self.real.bounds
        self.assinatura = (round(self.real.area, 2), round(x1 - x0, 2), round(y1 - y0, 2),
                           round(self.real.length, 1), tuple(g.angulo for g in self.giros))

    @staticmethod
    def _repetido(g, vistos) -> bool:
        x0, y0, x1, y1 = g.bounds
        for v in vistos:
            a0, b0, a1, b1 = v.bounds
            if abs((x1 - x0) - (a1 - a0)) > 1e-3 or abs((y1 - y0) - (b1 - b0)) > 1e-3:
                continue
            outro = affinity.translate(v, x0 - a0, y0 - b0)
            try:
                if g.symmetric_difference(outro).area <= max(1e-3, g.area * 1e-4):
                    return True
            except Exception:  # noqa: BLE001 - geometria estranha: considera diferente
                pass
        return False


def _ancoras(g, quantos: int):
    """Os pontos da peça que vão encostar nos vértices do espaço livre: os
    cantos da caixa, os pontos extremos e os vértices do contorno convexo (os 8
    primeiros, cantos e extremos, são as âncoras do modo de emergência)."""
    x0, y0, x1, y1 = g.bounds
    casco = shapely.get_coordinates(g.convex_hull)[:-1]
    pontos = [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]
    if len(casco):
        for idx in (casco[:, 0].argmin(), casco[:, 0].argmax(), casco[:, 1].argmin(), casco[:, 1].argmax()):
            pontos.append(tuple(casco[idx]))
        passo = max(1, int(math.ceil(len(casco) / max(1, quantos))))
        pontos += [tuple(p) for p in casco[::passo]]
    saida, vistos = [], set()
    for p in pontos:
        chave = (round(p[0], 6), round(p[1], 6))
        if chave not in vistos:
            vistos.add(chave)
            saida.append(chave)
    return np.array(saida, dtype=float)


def _unicos(tx, ty):
    """Tira posições repetidas (arredondadas a 0,0001 mm), mais rápido que np.unique(axis=0)."""
    chave = np.round(tx * 1e4).astype(np.int64) * 4_000_000_007 + np.round(ty * 1e4).astype(np.int64)
    _k, idx = np.unique(chave, return_index=True)
    return tx[idx], ty[idx]


class _Chapa:
    """Uma chapa: as peças já postas e o espaço livre."""

    def __init__(self, recipiente):
        self.recipiente = recipiente
        shapely.prepare(self.recipiente)
        self.rc = recipiente.bounds
        self.ocupado = None        # a união das peças postas (preparada)
        self.postas: List[Any] = []
        self.livre = recipiente
        self.area_livre = recipiente.area
        self._medir_partes()
        self.falhas: set = set()   # "assinaturas" de peças que já não couberam aqui
        # grade de ocupação: True = célula INTEIRA dentro de uma peça já posta. Um ponto da
        # peça nova numa célula dessas é colisão certa (filtro rápido, sem falso "não cabe")
        r0, s0, r1, s1 = self.rc
        self.celula = max(0.25, max(r1 - r0, s1 - s0) / CELULAS_GRADE)
        self.nx = int(math.ceil((r1 - r0) / self.celula)) + 1
        self.ny = int(math.ceil((s1 - s0) / self.celula)) + 1
        self.grade = np.zeros((self.ny, self.nx), dtype=bool)

    def colocar(self, g_cheia) -> None:
        # a colisão é testada contra a união preparada das peças postas; o espaço livre perde só
        # a peça nova (sem refazer a diferença com a união inteira)
        self.postas.append(g_cheia)
        self.ocupado = g_cheia if self.ocupado is None else self.ocupado.union(g_cheia)
        self.ocupado = _so_poligonos(self.ocupado) or self.ocupado
        shapely.prepare(self.ocupado)
        livre = self.livre.difference(g_cheia)
        self.livre = _so_poligonos(livre) if not livre.is_empty else livre
        if self.livre is None:
            self.livre = Polygon()
        self.area_livre = self.livre.area
        self._medir_partes()
        self._marcar_grade(g_cheia)

    def _medir_partes(self) -> None:
        """Os pedaços do espaço livre, com a caixa e a área de cada um (vetorizado). Um pedaço
        pequeno demais para a peça (um vão fechado entre peças, um furo menor que ela) não gera
        candidatas: com muitas peças (ou cópias) na chapa, isso corta a maior parte delas."""
        partes = shapely.get_parts(self.livre)
        partes = partes[~shapely.is_empty(partes)] if len(partes) else partes
        self.partes = partes
        caixas = shapely.bounds(partes) if len(partes) else np.zeros((0, 4))
        self.partes_w = caixas[:, 2] - caixas[:, 0]
        self.partes_h = caixas[:, 3] - caixas[:, 1]
        self.partes_area = shapely.area(partes) if len(partes) else np.zeros(0)
        self._vertices_para: Dict[bytes, Any] = {}

    @property
    def vertices(self):
        """Todos os vértices do espaço livre (sem repetir)."""
        return self._vertices(np.ones(len(self.partes), dtype=bool))

    def _vertices(self, mascara):
        chave = np.packbits(mascara).tobytes() + bytes([len(mascara) % 8])
        if chave not in self._vertices_para:
            if not mascara.any():
                self._vertices_para[chave] = np.zeros((0, 2))
            else:
                coords = shapely.get_coordinates(self.partes[mascara])
                vx, vy = _unicos(coords[:, 0], coords[:, 1])
                self._vertices_para[chave] = np.column_stack([vx, vy])
        return self._vertices_para[chave]

    def vertices_para(self, giro: "_Giro"):
        """Os vértices do espaço livre nos pedaços onde o giro da peça pode caber (a caixa e a
        área do pedaço são pelo menos as da peça)."""
        x0, y0, x1, y1 = giro.caixa
        folga = 2 * EPS + 1e-6     # o teste de colisão usa a peça um tiquinho menor
        mascara = ((self.partes_w >= (x1 - x0) - folga) & (self.partes_h >= (y1 - y0) - folga)
                   & (self.partes_area >= giro.g_teste.area * 0.999))
        return self._vertices(mascara)

    def _marcar_grade(self, g) -> None:
        """Marca as células cujo centro fica a mais de 0,75 célula da borda, por dentro
        da peça (a meia diagonal é 0,707 célula: a célula toda está dentro)."""
        dentro = g.buffer(-0.75 * self.celula, quad_segs=2)
        if dentro.is_empty:
            return
        r0, s0 = self.rc[0], self.rc[1]
        x0, y0, x1, y1 = dentro.bounds
        i0 = max(0, int(math.floor((x0 - r0) / self.celula)))
        i1 = min(self.nx - 1, int(math.ceil((x1 - r0) / self.celula)))
        j0 = max(0, int(math.floor((y0 - s0) / self.celula)))
        j1 = min(self.ny - 1, int(math.ceil((y1 - s0) / self.celula)))
        if i1 < i0 or j1 < j0:
            return
        ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
        cx = r0 + (ii + 0.5) * self.celula
        cy = s0 + (jj + 0.5) * self.celula
        marca = shapely.contains_xy(dentro, cx.ravel(), cy.ravel()).reshape(ii.shape)
        self.grade[j0:j1 + 1, i0:i1 + 1] |= marca

    def cabe(self, giro: _Giro, tx, ty):
        """Teste exato (vetorizado) das posições (tx[i], ty[i]) para um giro."""
        n = len(tx)
        if n == 0:
            return np.zeros(0, dtype=bool)
        k = giro.n_coords
        desloc = np.repeat(np.column_stack([tx, ty]), k, axis=0)
        geoms = shapely.transform(giro.copias(n), lambda c: c + desloc)
        ok = shapely.contains(self.recipiente, geoms)
        if self.ocupado is not None and ok.any():
            idx = np.nonzero(ok)[0]
            colide = shapely.intersects(self.ocupado, geoms[idx])
            ok[idx[colide]] = False
        return ok

    def filtro_rapido(self, giro: _Giro, tx, ty):
        """Descarta depressa: a caixa precisa caber na chapa e nenhum dos pontos
        de teste da peça pode cair numa célula toda ocupada da grade."""
        x0, y0, x1, y1 = giro.caixa
        r0, s0, r1, s1 = self.rc
        ok = (tx + x0 >= r0 - 1e-6) & (ty + y0 >= s0 - 1e-6) & (tx + x1 <= r1 + 1e-6) & (ty + y1 <= s1 + 1e-6)
        if self.ocupado is None or not ok.any():
            return ok
        idx = np.nonzero(ok)[0]
        pts = giro.pontos_dentro
        for inicio in range(0, len(pts), 8):      # de 8 em 8 pontos: as candidatas vão diminuindo
            if not len(idx):
                break
            p = pts[inicio:inicio + 8]
            xs = tx[idx][:, None] + p[:, 0][None, :]
            ys = ty[idx][:, None] + p[:, 1][None, :]
            ii = np.clip(((xs - r0) / self.celula).astype(np.int64), 0, self.nx - 1)
            jj = np.clip(((ys - s0) / self.celula).astype(np.int64), 0, self.ny - 1)
            idx = idx[~self.grade[jj, ii].any(axis=1)]
        ok = np.zeros(len(tx), dtype=bool)
        ok[idx] = True
        return ok


GRAVIDADES = {
    # "esquerda": enche a chapa em colunas, da esquerda para a direita (a sobra fica à direita)
    "esquerda": (1.0, 0.5),
    # "cima": enche em faixas, de cima para baixo (a sobra fica embaixo)
    "cima": (0.5, 1.0),
}


def _gravidade(nome: str, largura: float, altura: float) -> Tuple[float, float]:
    """(peso do x, peso do y) da nota. 'auto' = puxa ao longo do lado comprido
    da chapa (a sobra vira uma tira inteira, fácil de reaproveitar); 'outra' = a
    outra direção."""
    deitada = largura >= altura
    if nome == "auto":
        nome = "esquerda" if deitada else "cima"
    elif nome == "outra":
        nome = "cima" if deitada else "esquerda"
    return GRAVIDADES[nome]


def _nota(giro: _Giro, tx, ty, pesos: Tuple[float, float]):
    """Quanto menor, melhor: a borda direita e a de baixo da peça, com os pesos
    da gravidade (e um tiquinho da borda de cima, para desempatar)."""
    x0, y0, x1, y1 = giro.caixa
    return (tx + x1) * pesos[0] + (ty + y1) * pesos[1] + (ty + y0) * 0.01


def _melhor_posicao(chapa: _Chapa, prep: _Preparada, cfg: Precisao, pesos: Tuple[float, float],
                    cancelar: Optional[Callable[[], bool]],
                    emergencia: bool = False) -> Optional[Tuple[_Giro, float, float]]:
    """A melhor posição da peça nesta chapa, ou None. emergencia=True (o tempo
    acabou): só giros de 90° e menos âncoras, para terminar logo."""
    # a peça inteira precisa caber no espaço livre: com menos área livre, nem tenta
    if not prep.giros or chapa.area_livre + 1e-6 < min(g.g_teste.area for g in prep.giros) * 0.999:
        return None
    if prep.assinatura in chapa.falhas:
        return None
    blocos_tx, blocos_ty, blocos_g, blocos_nota = [], [], [], []
    for gi, giro in enumerate(prep.giros):
        if emergencia and abs(giro.angulo % 90.0) > 1e-6:
            continue
        pv = chapa.vertices_para(giro)
        if not len(pv):
            continue
        a = giro.ancoras_rapidas if emergencia else giro.ancoras
        tx = (pv[:, 0][:, None] - a[:, 0][None, :]).ravel()
        ty = (pv[:, 1][:, None] - a[:, 1][None, :]).ravel()
        if len(tx) > MAX_CANDIDATAS:
            sel = np.random.default_rng(len(tx)).choice(len(tx), MAX_CANDIDATAS, replace=False)
            tx, ty = tx[sel], ty[sel]
        x0, y0, x1, y1 = giro.caixa
        r0, s0, r1, s1 = chapa.rc
        ok = (tx + x0 >= r0 - 1e-6) & (ty + y0 >= s0 - 1e-6) & (tx + x1 <= r1 + 1e-6) & (ty + y1 <= s1 + 1e-6)
        tx, ty = _unicos(tx[ok], ty[ok])
        if not len(tx):
            continue
        blocos_tx.append(tx)
        blocos_ty.append(ty)
        blocos_g.append(np.full(len(tx), gi))
        blocos_nota.append(_nota(giro, tx, ty, pesos))
    if not blocos_tx:
        if not emergencia:
            chapa.falhas.add(prep.assinatura)
        return None
    tx = np.concatenate(blocos_tx)
    ty = np.concatenate(blocos_ty)
    gs = np.concatenate(blocos_g)
    notas = np.concatenate(blocos_nota)
    # em blocos, da melhor nota para a pior: primeiro o filtro rápido (pontos da peça no
    # espaço livre), depois o teste exato; a primeira que passa (na ordem) é a escolhida
    for bloco in _blocos_por_nota(notas):
        if cancelar is not None and cancelar():
            raise Cancelado()
        passou = np.zeros(len(bloco), dtype=bool)
        for gi in np.unique(gs[bloco]):
            m = np.nonzero(gs[bloco] == gi)[0]
            ok = chapa.filtro_rapido(prep.giros[gi], tx[bloco[m]], ty[bloco[m]])
            passou[m[ok]] = True
        candidatos = bloco[passou]          # ainda na ordem da nota
        j = _primeiro_que_cabe(chapa, prep, candidatos, tx, ty, gs)
        if j is not None:
            giro = prep.giros[int(gs[j])]
            x, y = float(tx[j]), float(ty[j])
            for _ in range(1 if emergencia else cfg.deslizar):
                x2, y2 = _deslizar(chapa, giro, x, y)
                if abs(x2 - x) < 1e-4 and abs(y2 - y) < 1e-4:
                    break
                x, y = x2, y2
            return giro, x, y
    if not emergencia:
        chapa.falhas.add(prep.assinatura)
    return None


def _blocos_por_nota(notas):
    """Os índices das candidatas da melhor nota para a pior, em blocos que crescem: as
    PRIMEIRO_BLOCO melhores (separadas com argpartition, sem ordenar todas) e depois o resto.
    Quase sempre a posição sai do primeiro bloco: com muitas peças (ou muitas cópias) na
    chapa, não vale ordenar e filtrar as centenas de milhares de candidatas."""
    n = len(notas)
    if n <= PRIMEIRO_BLOCO:
        ordem = np.argsort(notas, kind="stable")
        for inicio in range(0, n, BLOCO):
            yield ordem[inicio:inicio + BLOCO]
        return
    parte = np.argpartition(notas, PRIMEIRO_BLOCO - 1)
    primeiros = parte[:PRIMEIRO_BLOCO]
    corte = notas[primeiros].max()
    # empates com o corte ficam todos no primeiro bloco (a ordem não depende do argpartition)
    primeiros = np.nonzero(notas <= corte)[0]
    yield primeiros[np.argsort(notas[primeiros], kind="stable")]
    resto = np.nonzero(notas > corte)[0]
    resto = resto[np.argsort(notas[resto], kind="stable")]
    tamanho = PRIMEIRO_BLOCO * 4
    inicio = 0
    while inicio < len(resto):
        yield resto[inicio:inicio + tamanho]
        inicio += tamanho
        tamanho = min(BLOCO, tamanho * 4)


def _primeiro_que_cabe(chapa: _Chapa, prep: _Preparada, candidatos, tx, ty, gs) -> Optional[int]:
    """O índice da primeira candidata (na ordem dada) que passa no teste exato."""
    for inicio in range(0, len(candidatos), LOTE):
        lote = candidatos[inicio:inicio + LOTE]
        aprovado = np.zeros(len(lote), dtype=bool)
        for gi in np.unique(gs[lote]):
            m = gs[lote] == gi
            aprovado[m] = chapa.cabe(prep.giros[gi], tx[lote][m], ty[lote][m])
        if aprovado.any():
            return int(lote[np.nonzero(aprovado)[0][0]])
    return None


def _deslizar(chapa: _Chapa, giro: _Giro, x: float, y: float) -> Tuple[float, float]:
    """Empurra a peça para cima e depois para a esquerda enquanto couber."""
    x0, y0, _x1, _y1 = giro.caixa
    r0, s0, _r1, _s1 = chapa.rc
    y = _empurrar(chapa, giro, x, y, (y + y0) - s0, eixo=1)
    x = _empurrar(chapa, giro, x, y, (x + x0) - r0, eixo=0)
    return x, y


def _empurrar(chapa: _Chapa, giro: _Giro, x: float, y: float, distancia: float, eixo: int) -> float:
    base = y if eixo == 1 else x
    if distancia <= 1e-4:
        return base
    n = 48
    passos = np.linspace(distancia / n, distancia, n)
    tx = np.full(n, x) if eixo == 1 else x - passos
    ty = y - passos if eixo == 1 else np.full(n, y)
    ok = chapa.cabe(giro, tx, ty)
    # só o trecho contínuo a partir da posição atual (não pula por cima das vizinhas)
    k = 0
    while k < n and ok[k]:
        k += 1
    feito = 0.0 if k == 0 else float(passos[k - 1])
    if k < n:  # refina entre o último que coube e o primeiro que não coube (2 lotes de 32)
        lo, hi = feito, float(passos[k])
        for _ in range(2):
            meios = np.linspace(lo, hi, 34)[1:-1]
            tx = np.full(len(meios), x) if eixo == 1 else x - meios
            ty = y - meios if eixo == 1 else np.full(len(meios), y)
            ok = chapa.cabe(giro, tx, ty)
            j = 0
            while j < len(meios) and ok[j]:
                j += 1
            if j:
                lo = float(meios[j - 1])
            if j < len(meios):
                hi = float(meios[j])
        feito = lo
    return base - feito


# ---------------------------------------------------------------- encaixe

ORDENS_CONTORNO: Dict[str, Callable[[_Preparada], Tuple[float, ...]]] = {
    "area": lambda p: (p.area_real, max(p.peca.largura, p.peca.altura)),
    "lado_maior": lambda p: (max(p.peca.largura, p.peca.altura), p.area_real),
    "largura": lambda p: (p.peca.largura, p.peca.altura),
    "altura": lambda p: (p.peca.altura, p.peca.largura),
    "perimetro": lambda p: (p.peca.largura + p.peca.altura, p.area_real),
}


def encaixar_contorno(
    pecas: Iterable[PecaContorno],
    chapa_largura: float,
    chapa_altura: float,
    espaco: float = 0.0,
    margem: float = 0.0,
    rotacao: bool = True,
    precisao_nome: str = PRECISAO_PADRAO,
    limite_tempo: float = LIMITE_TEMPO_PADRAO,
    max_chapas: Optional[int] = None,
    passo_giro: Optional[float] = None,
    progresso: Optional[Callable[[int, int], None]] = None,
    cancelar: Optional[Callable[[], bool]] = None,
    semente: int = 7,
    quantidades: Optional[Dict[Hashable, Any]] = None,
) -> Resultado:
    """Encaixa as peças pelo contorno e devolve um Resultado (modo 'contorno').

    rotacao=False: nenhuma peça gira. passo_giro: graus entre os giros
    tentados (padrão: o da precisão; 90 = 0/90/180/270).
    limite_tempo: segundos para tentar outras ordens de peças (a primeira
    tentativa sempre vai até o fim). progresso(feitas, total) é chamado a
    cada peça; cancelar() devolvendo True interrompe com Cancelado.
    quantidades: id -> quantas vezes a peça entra (contando a original; padrão
    1; 0 = fica de fora) ou quantidades.ENCHER (o máximo que couber nas sobras
    das chapas abertas). As cópias usam a MESMA preparação da peça (contorno,
    espaço em volta e giros calculados uma vez só) e saem com o mesmo peca_id
    e Colocacao.copia = 1, 2...
    """
    from .quantidades import ENCHER, normalizar, numerar_copias
    _exigir_shapely()
    inicio = time.monotonic()
    pecas = list(pecas)
    cfg = precisao(precisao_nome)
    if chapa_largura <= 0 or chapa_altura <= 0:
        raise ErroEncaixe("O tamanho da chapa precisa ser maior que zero.")
    if espaco < 0 or margem < 0:
        raise ErroEncaixe("Espaço e margem não podem ser negativos.")
    if chapa_largura - 2 * margem <= 0 or chapa_altura - 2 * margem <= 0:
        raise ErroEncaixe("A margem é grande demais para essa chapa.")
    ids = [p.id for p in pecas]
    if len(set(ids)) != len(ids):
        raise ErroEncaixe("Há peças com o mesmo id.")
    qtd = normalizar(ids, quantidades)

    passo = cfg.passo_giro if passo_giro is None else float(passo_giro)
    meio = espaco / 2.0
    recipiente = box(margem - meio, margem - meio, chapa_largura - margem + meio, chapa_altura - margem + meio)
    pesos_auto = _gravidade("auto", chapa_largura, chapa_altura)

    # uma preparação por peça DISTINTA (as cópias usam a mesma: nada é recalculado por cópia)
    preparadas = []
    for p in pecas:
        if qtd[p.id] == 0:
            continue
        if cancelar is not None and cancelar():
            raise Cancelado()
        preparadas.append(_Preparada(p, cfg, espaco, angulos(passo, rotacao and p.pode_girar)))

    # quem não cabe nem numa chapa vazia fica de fora logo (com todas as cópias)
    cabem, encher, de_fora = [], [], []
    vazia = _Chapa(recipiente)
    for prep in preparadas:
        q = qtd[prep.peca.id]
        if _melhor_posicao(vazia, prep, cfg, pesos_auto, cancelar) is None:
            de_fora += [prep.peca.id] * (1 if q == ENCHER else int(q))
        elif q == ENCHER:
            encher.append((prep, _teto_encher(prep, recipiente)))
        else:
            cabem += [prep] * int(q)

    # as tentativas: cada ordem de peças com cada gravidade (a primeira é área + auto); a mesma
    # sequência de peças (ex.: só cópias de uma peça) com a mesma gravidade não é repetida
    tentativas: List[Tuple[str, str, List[_Preparada]]] = []
    vistas = set()

    def tentar(nome, grav, ordenadas):
        chave = (tuple(id(p) for p in ordenadas), grav)
        if chave not in vistas:
            vistas.add(chave)
            tentativas.append((nome, grav, ordenadas))

    for nome in cfg.ordens:
        ordenadas = sorted(cabem, key=ORDENS_CONTORNO[nome], reverse=True)
        for grav in cfg.gravidades:
            tentar(nome, grav, ordenadas)
    rnd = random.Random(semente)
    distintas = len({id(p) for p in cabem})
    for k in range(cfg.embaralhar if distintas > 1 else 0):
        # área decrescente com uma perturbação (troca a ordem de peças de tamanho parecido)
        ordenadas = sorted(cabem, key=lambda p: p.area_real * rnd.uniform(0.7, 1.3), reverse=True)
        tentar("variação %d" % (k + 1), cfg.gravidades[k % len(cfg.gravidades)], ordenadas)

    por_tentativa = max(1, len(cabem) + sum(teto for _p, teto in encher))
    total = max(1, len(tentativas) * por_tentativa)
    feitas = [0]
    melhor: Optional[Resultado] = None
    melhor_nota = None
    tempo_esgotado = False
    for n, (nome, grav, ordem) in enumerate(tentativas):
        if n > 0 and time.monotonic() - inicio > limite_tempo:
            tempo_esgotado = True
            break
        feitas[0] = n * por_tentativa
        res = _encaixar_uma_vez(ordem, recipiente, chapa_largura, chapa_altura, espaco, margem, cfg,
                                _gravidade(grav, chapa_largura, chapa_altura), max_chapas, progresso,
                                cancelar, feitas, total, inicio + limite_tempo, primeira=(n == 0),
                                encher=encher)
        if res is None:          # passou do tempo no meio: fica o que já tinha
            tempo_esgotado = True
            break
        res.nao_couberam = list(de_fora) + res.nao_couberam
        res.heuristica = "contorno/%s/%s/%s" % (cfg.nome, nome, grav)
        nota = _nota_resultado(res)
        if melhor_nota is None or nota < melhor_nota:
            melhor, melhor_nota = res, nota
    if melhor is None:  # nenhuma peça coube
        melhor = Resultado(chapa_largura, chapa_altura, margem, espaco, modo="contorno")
        melhor.nao_couberam = list(de_fora)
    if tempo_esgotado and not melhor.avisos:
        melhor.avisos.append("O limite de tempo acabou antes de todas as tentativas: usei o melhor "
                             "encaixe achado (com mais tempo, pode sair um pouco melhor).")
    numerar_copias(melhor)
    melhor.pedidas = {pid: int(q) for pid, q in qtd.items() if q != ENCHER}
    melhor.encher = [pid for pid, q in qtd.items() if q == ENCHER]
    if progresso is not None:
        progresso(total, total)
    melhor.segundos = time.monotonic() - inicio
    return melhor


def _teto_encher(prep: "_Preparada", recipiente) -> int:
    """No máximo quantas cópias cabem numa chapa (as peças com o espaço em volta não se sobrepõem)."""
    from .quantidades import teto_encher
    return teto_encher(recipiente.area, min(g.area for g in prep.giros) if prep.giros else 0.0)


def _nota_resultado(res: Resultado) -> Tuple[float, ...]:
    if res.n_chapas:
        lw, lh = res.envolvente(res.n_chapas - 1)
        compacto, lado = lw * lh, max(lw, lh)
    else:
        compacto = lado = 0.0
    # menos peças de fora, menos chapas, mais cópias no "encher a chapa", última chapa compacta
    return (len(res.nao_couberam), res.n_chapas, -len(res.colocacoes), round(compacto, 3), round(lado, 3))


def _encaixar_uma_vez(ordem, recipiente, chapa_largura, chapa_altura, espaco, margem, cfg, pesos,
                      max_chapas, progresso, cancelar, feitas, total, prazo,
                      primeira: bool = False, encher: Sequence[Tuple["_Preparada", int]] = ()) -> Optional[Resultado]:
    """Uma tentativa completa numa ordem de peças. Passando do prazo: a
    primeira tentativa termina no modo de emergência (giros de 90° e menos
    âncoras); as outras desistem (None). Depois das peças com quantidade, as de
    "encher a chapa" ocupam as sobras das chapas abertas (sem nenhuma, abrem uma)."""
    res = Resultado(chapa_largura, chapa_altura, margem, espaco, modo="contorno")
    chapas: List[_Chapa] = []
    estado = {"emergencia": False}

    def checar_prazo() -> bool:
        """True = desistir (passou do prazo numa tentativa que não é a primeira)."""
        if cancelar is not None and cancelar():
            raise Cancelado()
        if not estado["emergencia"] and time.monotonic() > prazo:
            if not primeira:
                return True
            estado["emergencia"] = True
            res.avisos.append("O limite de tempo acabou no meio do cálculo: as últimas peças foram "
                              "encaixadas no modo rápido (aumente o limite para um encaixe melhor).")
        return False

    for prep in ordem:
        if checar_prazo():
            return None
        emergencia = estado["emergencia"]
        achou = None
        for indice, chapa in enumerate(chapas):
            pos = _melhor_posicao(chapa, prep, cfg, pesos, cancelar, emergencia)
            if pos is not None:
                achou = (indice, pos)
                break
        if achou is None:
            if max_chapas is not None and len(chapas) >= max_chapas:
                res.nao_couberam.append(prep.peca.id)
                _avancar(progresso, feitas, total)
                continue
            chapas.append(_Chapa(recipiente))
            pos = _melhor_posicao(chapas[-1], prep, cfg, pesos, cancelar, emergencia)
            if pos is None:  # não deveria acontecer (já foi testada na chapa vazia)
                chapas.pop()
                res.nao_couberam.append(prep.peca.id)
                _avancar(progresso, feitas, total)
                continue
            achou = (len(chapas) - 1, pos)
        indice, (giro, tx, ty) = achou
        chapas[indice].colocar(affinity.translate(giro.g_cheia, tx, ty))
        res.colocacoes.append(_colocacao(prep, indice, giro.angulo, tx, ty))
        _avancar(progresso, feitas, total)

    # "encher a chapa": cópias nas sobras das chapas abertas; sem nenhuma chapa, abre uma
    for prep, teto in encher:
        if not chapas:
            if max_chapas is not None and max_chapas <= 0:
                continue
            chapas.append(_Chapa(recipiente))
        postas = 0
        while postas < teto:
            if checar_prazo():
                return None
            achou = None
            for indice, chapa in enumerate(chapas):
                pos = _melhor_posicao(chapa, prep, cfg, pesos, cancelar, estado["emergencia"])
                if pos is not None:
                    achou = (indice, pos)
                    break
            if achou is None:      # não cabe mais nenhuma: o resto da barra desta peça anda de uma vez
                feitas[0] += teto - postas - 1
                _avancar(progresso, feitas, total)
                break
            indice, (giro, tx, ty) = achou
            chapas[indice].colocar(affinity.translate(giro.g_cheia, tx, ty))
            res.colocacoes.append(_colocacao(prep, indice, giro.angulo, tx, ty))
            postas += 1
            _avancar(progresso, feitas, total)
    res.n_chapas = len(chapas)
    return res


def _avancar(progresso, feitas, total) -> None:
    feitas[0] += 1
    if progresso is not None:
        progresso(min(feitas[0], total - 1), total)


def _aneis(geom, casas: int = 2) -> Tuple[Tuple[Tuple[float, float], ...], ...]:
    """Anéis para a prévia: por parte, o externo (área positiva pela fórmula do
    laço) seguido dos furos (área negativa)."""
    from shapely.geometry.polygon import orient

    aneis = []
    polis = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    for p in polis:
        if p.geom_type != "Polygon" or p.is_empty:
            continue
        p = orient(p, sign=1.0)
        for anel in [p.exterior] + list(p.interiors):
            aneis.append(tuple((round(x, casas), round(y, casas)) for x, y in anel.coords[:-1]))
    return tuple(aneis)


def _colocacao(prep: _Preparada, chapa: int, angulo: float, tx: float, ty: float) -> Colocacao:
    ref = prep.ref
    # o giro já foi feito em torno de ref; a translação (tx, ty) leva ref para ref + t
    real = affinity.translate(girar(prep.real, angulo, ref), tx, ty)
    x0, y0, x1, y1 = real.bounds
    previa = affinity.translate(girar(prep.contorno_previa, angulo, ref), tx, ty)
    ang = angulo % 360.0
    return Colocacao(
        peca_id=prep.peca.id, chapa=chapa, x=x0, y=y0, largura=x1 - x0, altura=y1 - y0,
        girada=abs((ang % 180.0) - 90.0) < 1e-6, angulo=ang,
        ref_x=ref[0] + tx, ref_y=ref[1] + ty, area_peca=prep.area_real, contorno=_aneis(previa),
    )


# ---------------------------------------------------------------- conferência

def verificar_contorno(res: Resultado, pecas: Sequence[PecaContorno], tolerancia: float = 0.02) -> List[str]:
    """Confere o resultado com o desenho REAL das peças (sem simplificar).

    Problemas: peça fora da área útil da chapa, peças que se sobrepõem ou
    que ficaram a menos de `espaco` mm (com a tolerância). Lista vazia =
    tudo certo. Usado nos testes e antes de mexer no Corel.
    """
    _exigir_shapely()
    por_id = {p.id: p for p in pecas}
    problemas: List[str] = []
    m, e = res.margem, res.espaco
    util = box(m - tolerancia, m - tolerancia, res.chapa_largura - m + tolerancia,
               res.chapa_altura - m + tolerancia)
    por_chapa: Dict[int, List[Tuple[Any, Any]]] = {}
    for c in res.colocacoes:
        p = por_id.get(c.peca_id)
        if p is None:
            problemas.append("peça %r não existe" % (c.peca_id,))
            continue
        if c.chapa < 0 or c.chapa >= res.n_chapas:
            problemas.append("peça %r numa chapa inexistente" % (c.peca_id,))
        if c.ref_x is None or c.ref_y is None:
            problemas.append("peça %r sem posição de referência" % (c.peca_id,))
            continue
        g = colocar_geometria(geometria_real(p), c.angulo, p.ponto_referencia(), (c.ref_x, c.ref_y))
        if not util.contains(g):
            problemas.append("peça %r fora da área útil da chapa" % (c.peca_id,))
        por_chapa.setdefault(c.chapa, []).append((c.peca_id, g))
    for lista in por_chapa.values():
        geoms = [g for _i, g in lista]
        arvore = shapely.STRtree(geoms)
        for i, (pid, g) in enumerate(lista):
            perto = arvore.query(g.buffer(max(e - tolerancia, 0.0) + 1e-6, quad_segs=2))
            for j in perto:
                j = int(j)
                if j <= i:
                    continue
                outro_id, h = lista[j]
                inter = g.intersection(h).area
                if inter > 1e-3:
                    problemas.append("peças %r e %r se sobrepõem (%.3f mm²)" % (pid, outro_id, inter))
                elif e > 0 and g.distance(h) < e - tolerancia:
                    problemas.append("peças %r e %r estão a %.3f mm (menos que %s mm)"
                                     % (pid, outro_id, g.distance(h), e))
    return problemas


__all__ = ["DISPONIVEL", "MOTIVO_INDISPONIVEL", "AVISO_SEM_SHAPELY", "PecaContorno", "Precisao", "PRECISOES",
           "PRECISAO_PADRAO", "LIMITE_TEMPO_PADRAO", "Cancelado", "precisao", "encaixar_contorno",
           "verificar_contorno", "geometria_real", "colocar_geometria", "girar", "angulos"]
