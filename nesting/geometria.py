"""Geometria básica dos contornos, em Python puro (sem shapely e sem COM).

- achatar_bezier: transforma uma curva de Bézier cúbica numa polilinha, com
  um erro máximo (tolerância, em mm) em relação à curva.
- area_assinada / orientacao / ponto_dentro: contas com polígonos simples
  (lista de pontos (x, y), sem repetir o primeiro no fim).
- montar_poligonos: recebe os subcaminhos fechados de uma curva (como o
  CorelDRAW guarda: um "O" tem dois, o de fora e o de dentro) e separa quem é
  contorno externo e quem é furo, pela CONTENÇÃO (regra par-ímpar: um
  subcaminho dentro de um número ímpar de outros é furo). Não depende do
  sentido em que cada subcaminho foi desenhado.

Coordenadas: as que vierem (o núcleo usa mm, y para baixo; a ponte com o
Corel converte antes).
"""

from __future__ import annotations

import math
from typing import List, Sequence, Tuple

Ponto = Tuple[float, float]
Anel = List[Ponto]
# Um polígono com furos: (contorno externo, [furo, furo, ...])
PoligonoFuros = Tuple[Anel, List[Anel]]

TOLERANCIA_PADRAO = 0.2   # mm
MAX_PEDACOS_BEZIER = 200  # limite por segmento (curvas enormes com tolerância minúscula)


def achatar_bezier(p0: Ponto, p1: Ponto, p2: Ponto, p3: Ponto,
                   tolerancia: float = TOLERANCIA_PADRAO) -> List[Ponto]:
    """Pontos da Bézier cúbica p0-p1-p2-p3 SEM o p0 (termina em p3).

    O número de pedaços n vem do limite do erro da polilinha com passos
    iguais: erro <= M / (8 n²), com M = 6 * max(|p0 - 2p1 + p2|, |p1 - 2p2 + p3|)
    (o maior valor da segunda derivada). Assim o erro fica <= tolerancia.
    """
    tol = max(float(tolerancia), 1e-4)
    d1 = math.hypot(p0[0] - 2 * p1[0] + p2[0], p0[1] - 2 * p1[1] + p2[1])
    d2 = math.hypot(p1[0] - 2 * p2[0] + p3[0], p1[1] - 2 * p2[1] + p3[1])
    m = max(d1, d2)
    n = 1 if m <= 0 else int(math.ceil(math.sqrt(0.75 * m / tol)))
    n = max(1, min(n, MAX_PEDACOS_BEZIER))
    pontos: List[Ponto] = []
    for i in range(1, n + 1):
        t = i / n
        u = 1.0 - t
        a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
        pontos.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                       a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return pontos


def limpar_anel(pontos: Sequence[Ponto], minimo: float = 1e-6) -> Anel:
    """Tira pontos repetidos (vizinhos iguais) e o último se for igual ao primeiro."""
    saida: Anel = []
    for p in pontos:
        p = (float(p[0]), float(p[1]))
        if saida and abs(p[0] - saida[-1][0]) <= minimo and abs(p[1] - saida[-1][1]) <= minimo:
            continue
        saida.append(p)
    while len(saida) > 1 and abs(saida[0][0] - saida[-1][0]) <= minimo and abs(saida[0][1] - saida[-1][1]) <= minimo:
        saida.pop()
    return saida


def area_assinada(anel: Sequence[Ponto]) -> float:
    """Área pela fórmula do laço (shoelace). Positiva = anti-horário num
    sistema com y para cima (horário com y para baixo)."""
    n = len(anel)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = anel[i]
        x2, y2 = anel[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def orientacao(anel: Sequence[Ponto]) -> int:
    """+1, -1 ou 0 (sinal da área assinada)."""
    a = area_assinada(anel)
    return 0 if a == 0 else (1 if a > 0 else -1)


def ponto_dentro(ponto: Ponto, anel: Sequence[Ponto]) -> bool:
    """Ponto dentro do anel (raio horizontal, par-ímpar). Borda: indefinido."""
    x, y = ponto
    dentro = False
    n = len(anel)
    j = n - 1
    for i in range(n):
        xi, yi = anel[i]
        xj, yj = anel[j]
        if (yi > y) != (yj > y):
            x_corte = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < x_corte:
                dentro = not dentro
        j = i
    return dentro


def caixa(aneis: Sequence[Sequence[Ponto]]) -> Tuple[float, float, float, float]:
    """(xmin, ymin, xmax, ymax) de vários anéis."""
    xs = [p[0] for a in aneis for p in a]
    ys = [p[1] for a in aneis for p in a]
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))


def _ponto_interno(anel: Sequence[Ponto]) -> Ponto:
    """Um ponto que fica dentro do anel (para testar se ele está dentro de
    outro). Tenta o meio de cada lado deslocado um pouquinho para dentro."""
    sinal = orientacao(anel) or 1
    n = len(anel)
    escala = max(1e-9, max(abs(p[0]) for p in anel) + max(abs(p[1]) for p in anel))
    for i in range(n):
        (x1, y1), (x2, y2) = anel[i], anel[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        comp = math.hypot(dx, dy)
        if comp <= 1e-12:
            continue
        # normal para dentro: com área positiva (anti-horário em y para cima), é a da esquerda
        nx, ny = -dy / comp * sinal, dx / comp * sinal
        for passo in (1e-4, 1e-3, 1e-2, 1e-1):
            d = min(comp * 0.25, passo * max(1.0, escala * 1e-3))
            p = ((x1 + x2) / 2 + nx * d, (y1 + y2) / 2 + ny * d)
            if ponto_dentro(p, anel):
                return p
    xs = [p[0] for p in anel]
    ys = [p[1] for p in anel]
    return (sum(xs) / n, sum(ys) / n)


def montar_poligonos(aneis: Sequence[Sequence[Ponto]], area_minima: float = 1e-6) -> List[PoligonoFuros]:
    """Separa contornos externos e furos pela contenção (regra par-ímpar).

    Um anel dentro de um número PAR de outros é um contorno externo (uma
    "ilha"); dentro de um número ÍMPAR, é furo do externo que o contém mais
    de perto. Anéis com área quase zero são ignorados. Os externos saem no
    sentido de área positiva e os furos no negativo.
    """
    limpos = [limpar_anel(a) for a in aneis]
    limpos = [a for a in limpos if len(a) >= 3 and abs(area_assinada(a)) > area_minima]
    # do maior para o menor: quem contém vem antes
    limpos.sort(key=lambda a: abs(area_assinada(a)), reverse=True)
    caixas = [caixa([a]) for a in limpos]
    pais: List[int] = []          # índice do anel que contém este mais de perto (-1 = nenhum)
    profundidade: List[int] = []
    for i, anel in enumerate(limpos):
        p = _ponto_interno(anel)
        pai, prof = -1, 0
        for j in range(i):
            cx = caixas[j]
            if not (cx[0] <= p[0] <= cx[2] and cx[1] <= p[1] <= cx[3]):
                continue
            if ponto_dentro(p, limpos[j]):
                prof += 1
                # o menor que contém (os maiores vêm antes; o último achado é o mais justo)
                pai = j
        pais.append(pai)
        profundidade.append(prof)
    externos: dict = {}
    ordem: List[int] = []
    for i, anel in enumerate(limpos):
        if profundidade[i] % 2 == 0:
            externo = anel if area_assinada(anel) > 0 else list(reversed(anel))
            externos[i] = (externo, [])
            ordem.append(i)
    for i, anel in enumerate(limpos):
        if profundidade[i] % 2 == 1:
            j = pais[i]
            # o pai de um furo é sempre um externo (profundidade par)
            while j >= 0 and j not in externos:
                j = pais[j]
            if j < 0:
                continue
            furo = anel if area_assinada(anel) < 0 else list(reversed(anel))
            externos[j][1].append(furo)
    return [externos[i] for i in ordem]


def area_poligonos(poligonos: Sequence[PoligonoFuros]) -> float:
    """Área total (externos menos furos), sem contar sobreposição entre externos."""
    total = 0.0
    for externo, furos in poligonos:
        total += abs(area_assinada(externo)) - sum(abs(area_assinada(f)) for f in furos)
    return max(0.0, total)


def retangulo(x0: float, y0: float, x1: float, y1: float) -> Anel:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


__all__ = ["Ponto", "Anel", "PoligonoFuros", "TOLERANCIA_PADRAO", "achatar_bezier", "limpar_anel",
           "area_assinada", "orientacao", "ponto_dentro", "caixa", "montar_poligonos",
           "area_poligonos", "retangulo"]
