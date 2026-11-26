"""Sobra retangular: o conjunto encaixado o mais retangular possível (Python puro).

Com a sobra "retangular" (o padrão), o encaixe vira um "strip packing": as peças
ocupam o menor comprimento possível ao longo de um eixo da chapa, com a frente
do encaixe o mais reta possível, e a SOBRA fica um retângulo contínuo com a
largura (ou a altura) inteira da chapa, do lado escolhido. Fácil de reaproveitar
e de medir para um próximo encaixe.

Lados: 'direita', 'embaixo', 'esquerda', 'cima'. O cálculo é sempre feito num
REFERENCIAL em que a sobra fica à direita (as peças crescem da esquerda para a
direita); a classe Quadro leva as peças para esse referencial e traz o
resultado de volta. É só um giro da chapa inteira (0, 90, 180 ou 270 graus),
nunca um espelhamento: a peça não muda de forma, e o giro de cada peça
(Colocacao.angulo) é o mesmo nos dois referenciais.

A sobra de uma chapa (retangulo_sobra) começa a `espaco` mm da peça que mais
avança para aquele lado (a linha do corte fica a um espaçamento das peças) e
vai até a borda da chapa, com a largura (ou a altura) inteira da chapa.

Pontuação das posições candidatas no modo retangular (do mais importante para o
menos): 1) o avanço máximo no eixo de crescimento; 2) a área do retângulo que
envolve o conjunto; 3) a irregularidade da frente (a variância do perfil: em
cada faixa da chapa, até onde as peças chegam); 4) o critério de antes.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

SOBRA_RETANGULAR = "retangular"
SOBRA_MAXIMO = "maximo"
SOBRAS = (SOBRA_RETANGULAR, SOBRA_MAXIMO)
SOBRA_PADRAO = SOBRA_RETANGULAR

LADOS = ("direita", "embaixo", "esquerda", "cima")
LADO_PADRAO = "direita"
NOMES_LADOS = {"direita": "à direita", "embaixo": "embaixo", "esquerda": "à esquerda", "cima": "em cima"}
_SINONIMOS_LADO = {"baixo": "embaixo", "em baixo": "embaixo", "abaixo": "embaixo", "em cima": "cima",
                   "acima": "cima", "topo": "cima", "direito": "direita", "esquerdo": "esquerda",
                   "d": "direita", "e": "esquerda", "b": "embaixo", "c": "cima"}
_SINONIMOS_SOBRA = {"retangulo": SOBRA_RETANGULAR, "reta": SOBRA_RETANGULAR, "max": SOBRA_MAXIMO,
                    "aproveitamento": SOBRA_MAXIMO, "maximo aproveitamento": SOBRA_MAXIMO}

BINS_PERFIL = 64     # faixas ao longo da largura da tira, para medir a irregularidade da frente
# mm: uma posição cuja frente tem desvio padrão até isto acima do da melhor empata com ela (vale o
# critério seguinte): décimos de mm não são uma frente mais reta
PASSO_IRREGULAR = 1.0
MIN_SOBRA = 1.0      # mm: uma tira mais fina que isto não é sobra


def _limpar(texto: Any) -> str:
    t = str(texto if texto is not None else "").strip().lower()
    for a, b in (("á", "a"), ("â", "a"), ("ã", "a"), ("é", "e"), ("ê", "e"), ("í", "i"), ("ó", "o"), ("ú", "u")):
        t = t.replace(a, b)
    return " ".join(t.split())


def ler_sobra(valor: Any) -> str:
    """'retangular' ou 'maximo' (vazio/None = o padrão). ValueError se for outra coisa."""
    t = _limpar(valor)
    if not t:
        return SOBRA_PADRAO
    t = _SINONIMOS_SOBRA.get(t, t)
    if t not in SOBRAS:
        raise ValueError("Sobra desconhecida: %r (use retangular ou maximo)." % (valor,))
    return t


def ler_lado(valor: Any) -> str:
    """'direita', 'embaixo', 'esquerda' ou 'cima' (vazio/None = o padrão)."""
    t = _limpar(valor)
    if not t:
        return LADO_PADRAO
    t = _SINONIMOS_LADO.get(t, t)
    if t not in LADOS:
        raise ValueError("Lado da sobra desconhecido: %r (use direita, embaixo, esquerda ou cima)." % (valor,))
    return t


# ---------------------------------------------------------------- referencial

class Quadro:
    """Leva pontos da chapa (W x H, y para baixo) para o referencial em que a sobra
    fica à direita, e de volta. Sempre um giro (determinante +1), nunca espelho."""

    def __init__(self, lado: str, largura: float, altura: float):
        self.lado = ler_lado(lado)
        self.W, self.H = float(largura), float(altura)
        deitado = self.lado in ("embaixo", "cima")
        # o tamanho da chapa no referencial do cálculo
        self.largura = self.H if deitado else self.W
        self.altura = self.W if deitado else self.H

    @property
    def identidade(self) -> bool:
        return self.lado == "direita"

    @property
    def troca_eixos(self) -> bool:
        return self.lado in ("embaixo", "cima")

    def para(self, x: float, y: float) -> Tuple[float, float]:
        """Chapa -> referencial do cálculo."""
        lado = self.lado
        if lado == "direita":
            return x, y
        if lado == "esquerda":
            return self.W - x, self.H - y
        if lado == "embaixo":
            return y, self.W - x
        return self.H - y, x          # cima

    def de(self, u: float, v: float) -> Tuple[float, float]:
        """Referencial do cálculo -> chapa."""
        lado = self.lado
        if lado == "direita":
            return u, v
        if lado == "esquerda":
            return self.W - u, self.H - v
        if lado == "embaixo":
            return self.W - v, u
        return v, self.H - u          # cima

    def pontos_para(self, pontos: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
        return [self.para(float(x), float(y)) for x, y in pontos]

    def pontos_de(self, pontos: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
        return [self.de(float(x), float(y)) for x, y in pontos]

    def caixa_de(self, u0: float, v0: float, u1: float, v1: float) -> Tuple[float, float, float, float]:
        """Uma caixa do referencial do cálculo -> (x0, y0, x1, y1) na chapa (os giros de 90°
        levam caixa em caixa)."""
        a = self.de(u0, v0)
        b = self.de(u1, v1)
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def resultado_de(res: Any, quadro: Quadro) -> Any:
    """O resultado calculado no referencial do quadro, trazido de volta para a chapa."""
    if quadro.identidade:
        res.chapa_largura, res.chapa_altura = quadro.W, quadro.H
        return res
    novas = []
    for c in res.colocacoes:
        x0, y0, x1, y1 = quadro.caixa_de(c.x, c.y, c.x + c.largura, c.y + c.altura)
        mudar: Dict[str, Any] = {"x": x0, "y": y0, "largura": x1 - x0, "altura": y1 - y0}
        if c.ref_x is not None and c.ref_y is not None:
            mudar["ref_x"], mudar["ref_y"] = quadro.de(c.ref_x, c.ref_y)
        if c.contorno:
            mudar["contorno"] = tuple(tuple((round(x, 2), round(y, 2)) for x, y in quadro.pontos_de(anel))
                                      for anel in c.contorno)
        novas.append(replace(c, **mudar))
    res.colocacoes = novas
    res.chapa_largura, res.chapa_altura = quadro.W, quadro.H
    return res


# ---------------------------------------------------------------- a sobra de uma chapa

def frente(res: Any, indice: int, lado: str) -> Optional[float]:
    """Até onde as peças da chapa chegam na direção do lado (None = chapa vazia)."""
    cs = res.da_chapa(indice)
    if not cs:
        return None
    if lado == "direita":
        return max(c.x + c.largura for c in cs)
    if lado == "esquerda":
        return min(c.x for c in cs)
    if lado == "embaixo":
        return max(c.y + c.altura for c in cs)
    return min(c.y for c in cs)


def retangulo_sobra(res: Any, indice: int, lado: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """A sobra retangular da chapa encostada no lado: {'lado', 'x', 'y', 'largura', 'altura',
    'area'} (mm, origem no canto superior esquerdo da chapa) ou None (sem sobra).

    Começa a `espaco` mm da peça que mais avança para o lado e vai até a borda,
    com a largura (ou a altura) inteira da chapa. lado=None: o maior dos 4."""
    if lado is None:
        melhores = [s for s in (retangulo_sobra(res, indice, l) for l in LADOS) if s]
        return max(melhores, key=lambda s: s["area"]) if melhores else None
    W, H, e = float(res.chapa_largura), float(res.chapa_altura), float(res.espaco or 0.0)
    f = frente(res, indice, lado)
    if lado == "direita":
        corte = 0.0 if f is None else min(W, f + e)
        x, y, w, h = corte, 0.0, W - corte, H
    elif lado == "esquerda":
        corte = W if f is None else max(0.0, f - e)
        x, y, w, h = 0.0, 0.0, corte, H
    elif lado == "embaixo":
        corte = 0.0 if f is None else min(H, f + e)
        x, y, w, h = 0.0, corte, W, H - corte
    else:
        corte = H if f is None else max(0.0, f - e)
        x, y, w, h = 0.0, 0.0, W, corte
    if w < MIN_SOBRA or h < MIN_SOBRA:
        return None
    return {"lado": lado, "x": x, "y": y, "largura": w, "altura": h, "area": w * h}


def irregularidade(res: Any, indice: int, lado: str, bins: int = BINS_PERFIL) -> float:
    """O desvio padrão (mm) da frente: em cada faixa ao longo da borda do lado, quanto falta
    para as peças chegarem até a frente (pelas caixas das peças). 0 = frente reta."""
    cs = res.da_chapa(indice)
    if not cs:
        return 0.0
    W, H, m = float(res.chapa_largura), float(res.chapa_altura), float(res.margem or 0.0)
    horizontal = lado in ("direita", "esquerda")
    ini, fim = m, (H - m if horizontal else W - m)
    if fim <= ini:
        return 0.0
    passo = (fim - ini) / bins
    perfil = [None] * bins       # quanto cada faixa avança no sentido do lado
    for c in cs:
        if horizontal:
            a, b = c.y, c.y + c.altura
            avanco = c.x + c.largura if lado == "direita" else W - c.x
        else:
            a, b = c.x, c.x + c.largura
            avanco = c.y + c.altura if lado == "embaixo" else H - c.y
        j0 = max(0, int(math.floor((a - ini) / passo)))
        j1 = min(bins - 1, int(math.ceil((b - ini) / passo)) - 1)
        for j in range(j0, j1 + 1):
            if perfil[j] is None or avanco > perfil[j]:
                perfil[j] = avanco
    valores = [(p if p is not None else m) for p in perfil]     # faixa vazia: a frente na margem
    media = sum(valores) / bins
    return math.sqrt(max(0.0, sum((v - media) ** 2 for v in valores) / bins))


# ---------------------------------------------------------------- perfil da frente (retângulos)

class Perfil:
    """A "linha do horizonte" da frente numa chapa do cálculo (a sobra à direita): em cada
    uma das `bins` faixas horizontais, quanto da faixa já está ocupado (a soma das larguras
    das peças nela). Com as peças encostadas à esquerda, isso é até onde a faixa chega; e um
    buraco deixado para trás conta como frente mais baixa (não é escondido pela peça da
    frente). A irregularidade de uma posição candidata é a variância do perfil depois de
    pôr a peça."""

    def __init__(self, altura: float, bins: int = BINS_PERFIL):
        self.bins = max(1, int(bins))
        self.altura = max(float(altura), 1e-9)
        self.passo = self.altura / self.bins
        self.valores = [0.0] * self.bins
        self.s1 = 0.0
        self.s2 = 0.0

    def _faixas(self, y: float, h: float):
        """(faixa, quanto dela a peça cobre: 0 a 1). Uma faixa só em parte coberta sobe na mesma
        proporção: o perfil muda aos poucos quando a peça anda em y."""
        p = self.passo
        j0 = max(0, int(math.floor(y / p + 1e-9)))
        j1 = min(self.bins, int(math.ceil((y + h) / p - 1e-9)))
        for j in range(j0, max(j0, j1)):
            cobre = (min((j + 1) * p, y + h) - max(j * p, y)) / p
            if cobre > 0:
                yield j, min(1.0, cobre)

    def _novos(self, y: float, h: float, largura: float):
        vals = self.valores
        for j, cobre in self._faixas(y, h):
            v = vals[j]
            yield j, v, v + cobre * largura

    def variancia_com(self, y: float, h: float, largura: float) -> float:
        """A variância do perfil se uma peça de y a y+h, com essa largura, for posta."""
        s1, s2 = self.s1, self.s2
        for _j, v, novo in self._novos(y, h, largura):
            s1 += novo - v
            s2 += novo * novo - v * v
        n = self.bins
        return max(0.0, s2 / n - (s1 / n) ** 2)

    def colocar(self, y: float, h: float, largura: float) -> None:
        for j, v, novo in list(self._novos(y, h, largura)):
            self.s1 += novo - v
            self.s2 += novo * novo - v * v
            self.valores[j] = novo

    @property
    def variancia(self) -> float:
        n = self.bins
        return max(0.0, self.s2 / n - (self.s1 / n) ** 2)


def nota_faixa(res: Any) -> Tuple[float, ...]:
    """Nota de um resultado inteiro no modo retangular, no referencial do cálculo (a sobra à
    direita): menos peças de fora, menos chapas, mais cópias no "encher", a frente da última
    chapa mais para trás, as frentes das outras chapas, a frente mais reta e por fim a área
    ocupada. Quanto menor, melhor."""
    if res.n_chapas:
        frentes = [res.envolvente(i)[0] for i in range(res.n_chapas)]
        ultima = frentes[-1]
        outras = sum(frentes[:-1])
        irreg = irregularidade(res, res.n_chapas - 1, "direita")
        lw, lh = res.envolvente(res.n_chapas - 1)
        compacto = lw * lh
    else:
        ultima = outras = irreg = compacto = 0.0
    return (len(res.nao_couberam), res.n_chapas, -len(res.colocacoes), round(ultima, 2), round(outras, 1),
            round(irreg, 1), round(compacto, 1))


__all__ = ["SOBRA_RETANGULAR", "SOBRA_MAXIMO", "SOBRAS", "SOBRA_PADRAO", "LADOS", "LADO_PADRAO", "NOMES_LADOS",
           "ler_sobra", "ler_lado", "Quadro", "resultado_de", "frente", "retangulo_sobra", "irregularidade",
           "Perfil", "nota_faixa"]
