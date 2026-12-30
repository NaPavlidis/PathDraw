"""Onde fica a FACE DA FRENTE do troféu no 3D do PathToMesh, e o lugar da plaquinha deitada na base. Python puro.

Como o motor monta (blender_engine.py: aplicar_materiais_e_empilhar, erguer_corpo_principal_do_trofeu):
- as chapas da base vêm primeiro; cada peça, na ordem do SVG, pousa no ponto MAIS ALTO do que está embaixo dela e
  cresce a espessura do material;
- o corpo gira 90 graus em torno da linha do pé (o ponto mais baixo do corpo): as COSTAS ficam na linha do pé e as
  camadas crescem para a FRENTE, ou seja, no desenho, para baixo, por cima da base;
- acrílico, adesivo e resina apoiados na base (sem MDF no meio) ficam deitados: é o caso da plaquinha.
Por isso a plaquinha a poucos mm do pé, no desenho, entra no corpo no 3D.

Peça: {'cor': hex do contorno, 'aneis': [[(x, y), ...], ...]}, mm, y para cima, na ordem do SVG."""
from __future__ import annotations

from bisect import bisect_right
from typing import Any, Collection, Dict, List, Optional, Sequence, Tuple

from catalogo.base import Caixa
from vendor.pathtomesh import infos_svg as ptm

# mm, as 'extrusao' de REGRAS_MATERIAIS do motor (a chapa interna 'Base_6MM' tem 12 mm lá)
ESPESSURA_MM = {"#ed3237": 1.0, "#fff212": 1.0, "#d2ae6d": 1.0, "#fefefe": 3.0, "#e6e7e8": 6.0, "#d2d3d5": 9.0,
                "#373435": 0.1, "#00afef": 3.0, "#00a859": 0.0, "#f58634": 3.0, "#3e4095": 12.0, "#f7adaf": 20.0,
                "#84716b": 30.0, "#9d98ca": 0.1, "#ec268f": 0.5}
DEITAM = ("ACRILICO", "ADESIVO", "RESINA")    # deitados quando apoiados na base
FOLGA_TROFEU_MM = 2.0                               # entre a face da frente do troféu e a área da plaquinha
SOBRA_MM = 0.2                                      # só ao reduzir: o arredondamento nunca passa da borda da chapa
FAIXA_FRENTE_MM = 10.0                             # camada cujo lado de baixo está até aqui acima do pé "chega ao pé"
REDUCAO_MAXIMA = 0.25                               # a plaquinha nunca encolhe mais que isto
GRADE = 10                                          # a do motor: 11 x 11 pontos por peça
MAX_VERTICES = 240

Ponto = Tuple[float, float]


def caixa_dos_aneis(aneis: Sequence[Sequence[Ponto]]) -> Caixa:
    xs, ys = [p[0] for a in aneis for p in a], [p[1] for a in aneis for p in a]
    return min(xs), max(ys), max(xs), min(ys)


def _cortes(aneis: Sequence[Sequence[Ponto]], y: float) -> List[float]:
    """Os x em que a linha horizontal cruza o contorno, em ordem (dentro = número ímpar de cortes à esquerda)."""
    xs = []
    for a in aneis:
        xa, ya = a[-1]
        for xb, yb in a:
            if (ya > y) != (yb > y):
                xs.append(xa + (xb - xa) * (y - ya) / (yb - ya))
            xa, ya = xb, yb
    return sorted(xs)


def _pontos(aneis: Sequence[Sequence[Ponto]], c: Caixa) -> List[Ponto]:
    """Os pontos de teste do motor: vértices e a grade de 11 x 11 da caixa que cai dentro da peça."""
    vertices = [p for a in aneis for p in a]
    saida = vertices[::max(1, len(vertices) // MAX_VERTICES)]
    for j in range(GRADE + 1):
        y = c[3] + (c[1] - c[3]) * j / GRADE
        cortes = _cortes(aneis, y)
        saida += [(x, y) for x in (c[0] + (c[2] - c[0]) * i / GRADE for i in range(GRADE + 1))
                  if bisect_right(cortes, x) % 2]
    return saida


def _encosta(pontos: Sequence[Ponto], aneis: Sequence[Sequence[Ponto]], c: Caixa) -> bool:
    linhas: Dict[float, List[float]] = {}
    for x, y in pontos:
        if c[0] <= x <= c[2] and c[3] <= y <= c[1]:
            if y not in linhas:
                linhas[y] = _cortes(aneis, y)
            if bisect_right(linhas[y], x) % 2:
                return True
    return False


def empilhar(pecas: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cada peça com 'caixa', 'z0', 'z1' (mm) e 'de_pe' (gira com o corpo), na ordem dada. Peça sem material do
    PathToMesh fica fora (o motor também não a usa)."""
    saida = [dict(p, tipo=ptm.MAPA_MATERIAIS[p["cor"]]["tipo"], caixa=caixa_dos_aneis(p["aneis"]))
             for p in pecas if p["cor"] in ESPESSURA_MM and p["cor"] in ptm.MAPA_MATERIAIS and any(p["aneis"])]
    prontas: List[Dict[str, Any]] = []
    for p in sorted(saida, key=lambda q: q["tipo"] != "BASE"):          # a ordenação é estável
        pontos = _pontos(p["aneis"], p["caixa"])
        apoio: Optional[Dict[str, Any]] = None
        for q in prontas:
            if (apoio is None or q["z1"] >= apoio["z1"]) and _encosta(pontos, q["aneis"], q["caixa"]):
                apoio = q
        p["z0"] = 0.0 if apoio is None or p["tipo"] == "MDF_COSTAS" else apoio["z1"]
        p["z1"] = p["z0"] + ESPESSURA_MM[p["cor"]]
        p["de_pe"] = p["tipo"] not in ("BASE", "MDF_COSTAS") and not (
            p["tipo"] in DEITAM and apoio is not None and not apoio["de_pe"])
        prontas.append(p)
    return saida


def frente(pilha: Sequence[Dict[str, Any]], fora: Collection[int] = ()) -> Optional[Dict[str, float]]:
    """{'pe' (y da linha do pé), 'espessura' (das costas do corpo à face da frente, nas camadas que chegam ao pé),
    'face' (y da face da frente no plano da base)}. `fora`: índices que não contam (a plaquinha)."""
    corpo = [p for k, p in enumerate(pilha) if p["de_pe"] and k not in fora]
    if not corpo:
        return None
    pe, costas = min(p["caixa"][3] for p in corpo), min(p["z0"] for p in corpo)
    espessura = max(p["z1"] for p in corpo if p["caixa"][3] <= pe + FAIXA_FRENTE_MM) - costas
    return {"pe": pe, "espessura": espessura, "face": pe - espessura}


def _borda(chapa: Caixa, redonda: bool, largura: float) -> float:
    """O y da borda da frente da chapa interna para uma plaquinha desta largura, centralizada (no círculo, a parte da
    frente é mais estreita)."""
    if not redonda:
        return chapa[3]
    r = (chapa[2] - chapa[0]) / 2.0
    return (chapa[1] + chapa[3]) / 2.0 - max(0.0, r * r - largura * largura / 4.0) ** 0.5


def colocar(placa: Caixa, chapa: Caixa, face: float, redonda: bool = False) -> Dict[str, Any]:
    """O lugar da plaquinha: centralizada na largura da chapa interna e, na profundidade, na área livre entre o troféu
    (face + folga) e a borda da frente. {'escala' (1 = sem reduzir), 'caixa', 'cabe', 'vao_trofeu', 'vao_frente'}.
    Não cabe: reduz por igual, só o necessário e no máximo REDUCAO_MAXIMA ('cabe' False = nem assim: mantém a folga do
    troféu, sobra para a frente, e quem chama avisa)."""
    w, h = placa[2] - placa[0], placa[1] - placa[3]
    topo = face - FOLGA_TROFEU_MM

    def cabe(e: float) -> bool:
        return (e * w <= chapa[2] - chapa[0] - SOBRA_MM
                and e * h <= topo - _borda(chapa, redonda, e * w) - SOBRA_MM)

    escala, minimo = 1.0, 1.0 - REDUCAO_MAXIMA
    if not cabe(1.0):
        escala = minimo
        if cabe(minimo):
            nao = 1.0
            for _ in range(40):                      # a maior escala que cabe
                meio = (escala + nao) / 2.0
                escala, nao = (meio, nao) if cabe(meio) else (escala, meio)
    w, h = w * escala, h * escala
    borda, x = _borda(chapa, redonda, w), (chapa[0] + chapa[2]) / 2.0
    y = min((topo + borda) / 2.0, topo - h / 2.0)
    nova = (x - w / 2.0, y + h / 2.0, x + w / 2.0, y - h / 2.0)
    return {"escala": escala, "caixa": nova, "cabe": cabe(escala), "vao_trofeu": face - nova[1],
            "vao_frente": nova[3] - borda}
