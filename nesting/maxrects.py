"""Algoritmo MaxRects (implementação própria) para UMA chapa retangular.

Ideia: a chapa guarda a lista de retângulos livres "máximos" (que podem se
sobrepor entre si). Para cada peça escolhe-se o retângulo livre que dá a
melhor nota segundo a heurística; depois de colocar, todo retângulo livre que
encosta na peça é dividido em até 4 pedaços e os pedaços contidos em outros
são descartados.

Coordenadas: origem no canto superior esquerdo, y para baixo.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

EPS = 1e-7

Ret = Tuple[float, float, float, float]  # x, y, largura, altura

HEURISTICAS = ("bssf", "blsf", "baf", "bl")


def _nota(heuristica: str, livre: Ret, w: float, h: float) -> Tuple[float, float]:
    fx, fy, fw, fh = livre
    sobra_w = fw - w
    sobra_h = fh - h
    curto = min(sobra_w, sobra_h)
    longo = max(sobra_w, sobra_h)
    if heuristica == "bssf":  # Best Short Side Fit
        return (curto, longo)
    if heuristica == "blsf":  # Best Long Side Fit
        return (longo, curto)
    if heuristica == "baf":  # Best Area Fit
        return (fw * fh - w * h, curto)
    if heuristica == "bl":  # Bottom-Left (aqui: junto ao canto de origem)
        return (fy + h, fx)
    raise ValueError("heurística desconhecida: %r" % heuristica)


class ChapaMaxRects:
    def __init__(self, largura: float, altura: float):
        if largura <= 0 or altura <= 0:
            raise ValueError("chapa com tamanho inválido")
        self.largura = float(largura)
        self.altura = float(altura)
        self.livres: List[Ret] = [(0.0, 0.0, self.largura, self.altura)]
        self.usados: List[Ret] = []

    def cabe(self, w: float, h: float, pode_girar: bool) -> bool:
        ok = w <= self.largura + EPS and h <= self.altura + EPS
        if pode_girar:
            ok = ok or (h <= self.largura + EPS and w <= self.altura + EPS)
        return ok

    def melhor_posicao(
        self, w: float, h: float, pode_girar: bool, heuristica: str
    ) -> Optional[Tuple[Tuple[float, float], float, float, float, float, bool]]:
        """Devolve (nota, x, y, w_final, h_final, girada) ou None."""
        melhor = None
        opcoes = [(w, h, False)]
        if pode_girar and abs(w - h) > EPS:
            opcoes.append((h, w, True))
        for livre in self.livres:
            fx, fy, fw, fh = livre
            for ww, hh, girada in opcoes:
                if ww <= fw + EPS and hh <= fh + EPS:
                    nota = _nota(heuristica, livre, ww, hh)
                    if melhor is None or nota < melhor[0]:
                        melhor = (nota, fx, fy, ww, hh, girada)
        return melhor

    def colocar(self, x: float, y: float, w: float, h: float) -> None:
        usado = (x, y, w, h)
        novos: List[Ret] = []
        for livre in self.livres:
            if _sobrepoe(livre, usado):
                novos.extend(_dividir(livre, usado))
            else:
                novos.append(livre)
        self.livres = _podar(novos)
        self.usados.append(usado)


def _sobrepoe(a: Ret, b: Ret) -> bool:
    return (
        a[0] < b[0] + b[2] - EPS
        and b[0] < a[0] + a[2] - EPS
        and a[1] < b[1] + b[3] - EPS
        and b[1] < a[1] + a[3] - EPS
    )


def _dividir(livre: Ret, usado: Ret) -> List[Ret]:
    fx, fy, fw, fh = livre
    ux, uy, uw, uh = usado
    partes: List[Ret] = []
    if ux > fx + EPS:  # sobra à esquerda
        partes.append((fx, fy, ux - fx, fh))
    if ux + uw < fx + fw - EPS:  # sobra à direita
        partes.append((ux + uw, fy, fx + fw - (ux + uw), fh))
    if uy > fy + EPS:  # sobra em cima
        partes.append((fx, fy, fw, uy - fy))
    if uy + uh < fy + fh - EPS:  # sobra embaixo
        partes.append((fx, uy + uh, fw, fy + fh - (uy + uh)))
    return partes


def _contido(a: Ret, b: Ret) -> bool:
    return (
        a[0] >= b[0] - EPS
        and a[1] >= b[1] - EPS
        and a[0] + a[2] <= b[0] + b[2] + EPS
        and a[1] + a[3] <= b[1] + b[3] + EPS
    )


def _podar(rets: List[Ret]) -> List[Ret]:
    rets = [r for r in rets if r[2] > EPS and r[3] > EPS]
    # maiores primeiro: um retângulo só pode estar contido em outro maior/igual
    rets.sort(key=lambda r: r[2] * r[3], reverse=True)
    mantidos: List[Ret] = []
    for r in rets:
        if not any(_contido(r, m) for m in mantidos):
            mantidos.append(r)
    return mantidos
