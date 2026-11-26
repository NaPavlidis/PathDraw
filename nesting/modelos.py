"""Tipos de dados do núcleo de encaixe (Python puro, sem COM).

Convenção de coordenadas do núcleo: origem no canto SUPERIOR ESQUERDO da
chapa, x cresce para a direita e y cresce para BAIXO, tudo em milímetros.
A ponte com o CorelDRAW (corel.py) converte para as coordenadas do Corel.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Hashable, List, Optional, Tuple


@dataclass(frozen=True)
class Peca:
    """Uma peça a encaixar, representada pelo retângulo envolvente."""

    id: Hashable
    largura: float
    altura: float
    pode_girar: bool = True

    @property
    def area(self) -> float:
        return self.largura * self.altura


@dataclass(frozen=True)
class Colocacao:
    """Onde uma peça foi posta.

    x, y: canto superior esquerdo da peça (já girada, se for o caso), em mm,
    medidos a partir do canto superior esquerdo da chapa (a margem já está
    incluída). largura/altura: tamanho final, depois do giro.
    """

    peca_id: Hashable
    chapa: int  # índice 0, 1, 2...
    x: float
    y: float
    largura: float
    altura: float
    girada: bool  # True = girada 90 graus (ou 270, no encaixe pelo contorno)
    # --- só no encaixe pelo contorno (v2) ---
    angulo: float = 0.0          # giro em graus, no sentido do CorelDRAW (anti-horário)
    ref_x: Optional[float] = None  # onde o ponto de referência da peça vai parar (mm, na chapa)
    ref_y: Optional[float] = None
    area_peca: Optional[float] = None  # área real (contorno menos furos); None = o retângulo
    contorno: Optional[Tuple[Tuple[Tuple[float, float], ...], ...]] = None  # anéis já no lugar

    @property
    def area(self) -> float:
        if self.area_peca is not None:
            return self.area_peca
        return self.largura * self.altura


@dataclass
class Resultado:
    chapa_largura: float
    chapa_altura: float
    margem: float
    espaco: float
    colocacoes: List[Colocacao] = field(default_factory=list)
    nao_couberam: List[Hashable] = field(default_factory=list)
    n_chapas: int = 0
    heuristica: str = ""
    modo: str = "retangulo"      # "retangulo" (v1) ou "contorno" (v2)
    avisos: List[str] = field(default_factory=list)
    segundos: float = 0.0        # tempo do cálculo

    @property
    def area_chapa(self) -> float:
        return self.chapa_largura * self.chapa_altura

    def da_chapa(self, indice: int) -> List[Colocacao]:
        return [c for c in self.colocacoes if c.chapa == indice]

    def aproveitamento(self, indice: Optional[int] = None) -> float:
        """Fração (0 a 1) da área da chapa ocupada pelas peças.

        Sem índice: média ponderada de todas as chapas usadas
        (área total das peças / área total das chapas).
        """
        if self.n_chapas == 0 or self.area_chapa <= 0:
            return 0.0
        if indice is None:
            usada = sum(c.area for c in self.colocacoes)
            return usada / (self.area_chapa * self.n_chapas)
        usada = sum(c.area for c in self.da_chapa(indice))
        return usada / self.area_chapa

    def envolvente(self, indice: int):
        """(largura, altura) do retângulo que contém as peças da chapa,
        medido do canto superior esquerdo da chapa."""
        cs = self.da_chapa(indice)
        if not cs:
            return (0.0, 0.0)
        return (max(c.x + c.largura for c in cs), max(c.y + c.altura for c in cs))

    def relatorio(self) -> str:
        linhas = [
            "Chapa: %s x %s mm | margem %s mm | espaço %s mm"
            % (_n(self.chapa_largura), _n(self.chapa_altura), _n(self.margem), _n(self.espaco)),
            "Encaixe: " + ("pelo contorno real das peças (aproveitamento = área real das peças)"
                           if self.modo == "contorno"
                           else "pelo retângulo envolvente das peças (aproveitamento = área das caixas)"),
        ]
        for i in range(self.n_chapas):
            lw, lh = self.envolvente(i)
            linhas.append(
                "  Chapa %d: %d peça(s), aproveitamento %.1f%% (ocupa %s x %s mm)"
                % (i + 1, len(self.da_chapa(i)), self.aproveitamento(i) * 100, _n(lw), _n(lh))
            )
        linhas.append(
            "Total: %d peça(s) em %d chapa(s), aproveitamento médio %.1f%%"
            % (len(self.colocacoes), self.n_chapas, self.aproveitamento() * 100)
        )
        if self.nao_couberam:
            linhas.append(
                "ATENÇÃO: %d peça(s) maiores que a chapa ficaram onde estavam."
                % len(self.nao_couberam)
            )
        return "\n".join(linhas)


def _n(v: float) -> str:
    """Número curto: 600.0 -> '600', 2.5 -> '2.5'."""
    return ("%.2f" % v).rstrip("0").rstrip(".")
