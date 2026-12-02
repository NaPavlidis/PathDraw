"""Centralizar o conjunto encaixado na página (Python puro, sem COM).

O conjunto é movido como um bloco: o mesmo deslocamento vale para todas as peças, então
as distâncias entre elas não mudam. Coordenadas em mm, y para baixo, origem no canto
superior esquerdo da página.
"""

from __future__ import annotations

from typing import Iterable, Tuple

Caixa = Tuple[float, float, float, float]   # (x, y, largura, altura)


def deslocamento_centro(caixas: Iterable[Caixa], pagina_largura: float, pagina_altura: float,
                        horizontal: bool, vertical: bool) -> Tuple[float, float]:
    """(dx, dy) que leva o retângulo envolvente de todas as caixas para o centro da página,
    só no(s) eixo(s) pedido(s); o eixo não pedido (ou sem caixas) fica em 0."""
    caixas = list(caixas)
    if not caixas or not (horizontal or vertical):
        return (0.0, 0.0)
    x0 = min(c[0] for c in caixas)
    y0 = min(c[1] for c in caixas)
    x1 = max(c[0] + c[2] for c in caixas)
    y1 = max(c[1] + c[3] for c in caixas)
    dx = (pagina_largura - (x1 - x0)) / 2.0 - x0 if horizontal else 0.0
    dy = (pagina_altura - (y1 - y0)) / 2.0 - y0 if vertical else 0.0
    return (dx, dy)
