"""Tipos de dados do núcleo de encaixe (Python puro, sem COM).

Convenção de coordenadas do núcleo: origem no canto SUPERIOR ESQUERDO da
chapa, x cresce para a direita e y cresce para BAIXO, tudo em milímetros.
A ponte com o CorelDRAW (corel.py) converte para as coordenadas do Corel.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Hashable, List, Optional, Tuple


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
    # --- quantidades ---
    copia: int = 0   # 0 = a peça original; 1, 2... = as cópias (criadas no Corel ao aplicar)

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
    # --- quantidades ---
    pedidas: Dict[Hashable, int] = field(default_factory=dict)   # quantas de cada peça foram pedidas
    encher: List[Hashable] = field(default_factory=list)         # peças em "encher a chapa"
    nomes_chapas: List[str] = field(default_factory=list)        # nome de cada chapa ([] = Chapa 1, 2...)
    separado: bool = False       # True = cada peça distinta nas suas próprias chapas
    nomes_pecas: Dict[Hashable, str] = field(default_factory=dict)  # para o relatório
    # --- sobra ---
    sobra: str = ""              # "retangular" (o conjunto o mais retangular possível) ou "maximo"
    lado_sobra: str = ""         # no retangular: o lado da sobra (direita/embaixo/esquerda/cima)

    def sobra_chapa(self, indice: int) -> Optional[Dict[str, float]]:
        """A sobra retangular da chapa: {'lado', 'x', 'y', 'largura', 'altura', 'area'} ou None.
        No modo retangular, a do lado escolhido; senão, a maior encostada numa borda."""
        from .sobra import retangulo_sobra
        return retangulo_sobra(self, indice, self.lado_sobra or None)

    @property
    def area_chapa(self) -> float:
        return self.chapa_largura * self.chapa_altura

    def colocadas_por_peca(self) -> Dict[Hashable, int]:
        """Quantas vezes cada peça foi posta (a original e as cópias)."""
        contagem: Dict[Hashable, int] = {}
        for c in self.colocacoes:
            contagem[c.peca_id] = contagem.get(c.peca_id, 0) + 1
        return contagem

    def faltaram(self) -> Dict[Hashable, int]:
        """Peça -> quantas das pedidas não couberam (só as que faltaram)."""
        postas = self.colocadas_por_peca()
        saida = {}
        for pid, pedida in self.pedidas.items():
            falta = int(pedida) - postas.get(pid, 0)
            if falta > 0:
                saida[pid] = falta
        return saida

    def nome_chapa(self, indice: int) -> str:
        if 0 <= indice < len(self.nomes_chapas) and self.nomes_chapas[indice]:
            return self.nomes_chapas[indice]
        return "Chapa %d" % (indice + 1)

    def nome_peca(self, pid: Hashable) -> str:
        nome = self.nomes_pecas.get(pid)
        if nome:
            return nome
        return "Peça %d" % (pid + 1) if isinstance(pid, int) else "Peça %s" % (pid,)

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
        if self.separado:
            linhas.append("Cada peça nas suas próprias chapas (páginas separadas).")
        if self.sobra == "retangular":
            from .sobra import NOMES_LADOS
            linhas.append("Sobra: retangular, %s (o conjunto encaixado o mais retangular possível)"
                          % NOMES_LADOS.get(self.lado_sobra, self.lado_sobra))
        elif self.sobra == "maximo":
            linhas.append("Sobra: máximo aproveitamento (a sobra mostrada é a maior encostada numa borda)")
        for i in range(self.n_chapas):
            lw, lh = self.envolvente(i)
            s = self.sobra_chapa(i) if self.sobra else None
            linhas.append(
                "  %s: %d peça(s), aproveitamento %.1f%% (ocupa %s x %s mm)%s"
                % (self.nome_chapa(i), len(self.da_chapa(i)), self.aproveitamento(i) * 100, _n(lw), _n(lh),
                   (", sobra %s x %s mm" % (_n(s["largura"]), _n(s["altura"]))) if s else
                   (", sem sobra" if self.sobra else ""))
            )
        linhas.append(
            "Total: %d peça(s) em %d chapa(s), aproveitamento médio %.1f%%"
            % (len(self.colocacoes), self.n_chapas, self.aproveitamento() * 100)
        )
        if self.tem_quantidades():
            postas = self.colocadas_por_peca()
            for pid in list(self.pedidas) + [p for p in self.encher if p not in self.pedidas]:
                if pid in self.encher:
                    linhas.append("  %s: encher a chapa -> %d colocada(s)" % (self.nome_peca(pid), postas.get(pid, 0)))
                elif self.pedidas[pid]:
                    linhas.append("  %s: %d de %d colocada(s)"
                                  % (self.nome_peca(pid), postas.get(pid, 0), self.pedidas[pid]))
        faltas = self.faltaram() if self.tem_quantidades() else {}
        if faltas:
            linhas.append(
                "ATENÇÃO: %d das peças pedidas não couberam (%s). As originais que não couberam ficaram "
                "onde estavam; as cópias que não couberam não foram criadas."
                % (sum(faltas.values()), ", ".join("%s: faltaram %d" % (self.nome_peca(p), n)
                                                    for p, n in faltas.items()))
            )
        elif self.nao_couberam:
            linhas.append(
                "ATENÇÃO: %d peça(s) maiores que a chapa ficaram onde estavam."
                % len(self.nao_couberam)
            )
        return "\n".join(linhas)

    def tem_quantidades(self) -> bool:
        """Alguma peça com quantidade diferente de 1 ou em 'encher a chapa'."""
        return bool(self.encher) or any(q != 1 for q in self.pedidas.values())


def _n(v: float) -> str:
    """Número curto: 600.0 -> '600', 2.5 -> '2.5'."""
    return ("%.2f" % v).rstrip("0").rstrip(".")
