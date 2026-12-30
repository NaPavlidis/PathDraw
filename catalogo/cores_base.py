"""As cores das duas chapas do 'Trocar base'. Python puro.

- chapa INTERNA (o troféu se apoia nela) = a cor da peça de FUNDO (quem a lê é a regra de `catalogo.base.escolher_fundo`);
- chapa EXTERNA = a segunda cor do troféu: soma-se a ÁREA VISÍVEL de cada cor de preenchimento do corpo, juntam-se os
  tons quase iguais, sai a cor do fundo e vale a maior;
- sem segunda cor: a do adesivo do corpo, se foi lida com confiança; senão o dourado de sempre, com aviso.
As duas nunca ficam iguais (`mesma_cor`).

Cor: {'hex': '#rrggbb' da tela (só para comparar e mostrar), 'v': a cor a gravar (quem chama sabe o formato)}."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

Ponto = Tuple[float, float]
Aneis = Sequence[Sequence[Ponto]]
Cor = Dict[str, Any]

TOLERANCIA_TOM = 15.0          # distância no espaço Lab (CIE76): até aqui dois tons são a mesma cor
ESCURO_L, ESCURO_CROMA = 25.0, 12.0   # mais escuro que isto e sem matiz é "preto": #000000, #211e1f e #373435 são um só
AREA_MINIMA = 0.01             # da área colorida visível do corpo: um detalhe menor que isto não dá cor à base
LINHAS = 400                   # linhas de varredura na altura do corpo
INTERNA, EXTERNA = "interna", "externa"


def rgb(hex_cor: str) -> Tuple[int, int, int]:
    return int(hex_cor[1:3], 16), int(hex_cor[3:5], 16), int(hex_cor[5:7], 16)


def hex_valido(texto: Any) -> str:
    """'#rrggbb' minúsculo; '' = vazio (automática). ValueError se não for uma cor."""
    t = str(texto or "").strip().lower()
    if t and not re.fullmatch(r"#[0-9a-f]{6}", t):
        raise ValueError("cor inválida: %s (use #rrggbb)" % t[:20])
    return t


def lab(hex_cor: str) -> Tuple[float, float, float]:
    """sRGB (D65) -> CIE Lab."""
    r, g, b = ((c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in (v / 255.0 for v in rgb(hex_cor)))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    fx, fy, fz = (v ** (1 / 3.0) if v > 0.008856 else 7.787 * v + 16 / 116.0 for v in (x, y, z))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def mesma_cor(a: str, b: str) -> bool:
    """Tons que o olho toma por um só: perto no Lab, ou os dois praticamente pretos."""
    p, q = lab(a), lab(b)
    if all(c[0] <= ESCURO_L and math.hypot(c[1], c[2]) <= ESCURO_CROMA for c in (p, q)):
        return True
    return math.dist(p, q) <= TOLERANCIA_TOM


# ---------------------------------------------------------------- área visível
def _trechos(aneis: Aneis, y0: float, passo: float, n: int) -> Dict[int, List[Tuple[float, float]]]:
    """{linha: [(x inicial, x final)]} do lado de dentro do contorno (par-ímpar: os furos ficam de fora)."""
    cortes: Dict[int, List[float]] = {}
    for a in aneis:
        if len(a) < 3:
            continue
        xa, ya = a[-1]
        for xb, yb in a:
            if ya != yb:
                baixo, alto = min(ya, yb), max(ya, yb)
                k = max(0, math.ceil((baixo - y0) / passo - 0.5))
                while k < n:
                    y = y0 + (k + 0.5) * passo
                    if y >= alto:
                        break
                    if y >= baixo:
                        cortes.setdefault(k, []).append(xa + (xb - xa) * (y - ya) / (yb - ya))
                    k += 1
            xa, ya = xb, yb
    saida = {}
    for k, xs in cortes.items():
        xs.sort()
        saida[k] = [(p, q) for p, q in zip(xs[::2], xs[1::2]) if q > p]
    return saida


def _somar(a: List[Tuple[float, float]], b: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    junto: List[Tuple[float, float]] = []
    for p, q in sorted(a + b):
        if junto and p <= junto[-1][1]:
            junto[-1] = (junto[-1][0], max(q, junto[-1][1]))
        else:
            junto.append((p, q))
    return junto


def areas_visiveis(pecas: Sequence[Aneis], linhas: int = LINHAS) -> List[float]:
    """A área (mm²) de cada peça que não está coberta pelas da frente. `pecas` de trás para a frente; varredura por
    linhas horizontais, então é uma aproximação (erro da ordem de 1/`linhas` da altura)."""
    ys = [p[1] for aneis in pecas for a in aneis for p in a]
    if not ys or max(ys) <= min(ys):
        return [0.0] * len(pecas)
    y0, passo = min(ys), (max(ys) - min(ys)) / linhas
    coberto: Dict[int, List[Tuple[float, float]]] = {}
    areas = [0.0] * len(pecas)
    for i in range(len(pecas) - 1, -1, -1):
        for k, trechos in _trechos(pecas[i], y0, passo, linhas).items():
            antes = coberto.get(k, [])
            depois = _somar(antes, trechos)
            areas[i] += passo * (sum(q - p for p, q in depois) - sum(q - p for p, q in antes))
            coberto[k] = depois
    return areas


# ---------------------------------------------------------------- a escolha
def agrupar(cores: Sequence[Tuple[Cor, float]]) -> List[Dict[str, Any]]:
    """[{'cor', 'area', 'pecas'}] da maior para a menor. Cada grupo de tons leva a cor do tom de maior área."""
    exatas: Dict[str, Dict[str, Any]] = {}
    for cor, area in cores:
        g = exatas.setdefault(cor["hex"], {"cor": cor, "area": 0.0, "pecas": 0})
        g["area"] += area
        g["pecas"] += 1
    grupos: List[Dict[str, Any]] = []
    for g in sorted(exatas.values(), key=lambda q: -q["area"]):
        dono = next((q for q in grupos if mesma_cor(q["cor"]["hex"], g["cor"]["hex"])), None)
        if dono is None:
            grupos.append(dict(g))
        else:
            dono["area"] += g["area"]
            dono["pecas"] += g["pecas"]
    return sorted(grupos, key=lambda q: -q["area"])


def segunda_cor(fundo: Cor, grupos: Sequence[Dict[str, Any]], adesivo: Optional[Cor], reservas: Sequence[Cor]
                ) -> Tuple[Cor, str, str]:
    """(cor, de onde veio, aviso ou '') da chapa externa. `reservas`: as cores fixas, em ordem (dourado, preto)."""
    total = sum(g["area"] for g in grupos)
    for g in grupos:
        if g["area"] > 0 and g["area"] >= AREA_MINIMA * total and not mesma_cor(g["cor"]["hex"], fundo["hex"]):
            return g["cor"], "segunda cor do troféu: %.0f cm² visíveis, %.0f%% do corpo, %d peça(s)" % (
                g["area"] / 100.0, 100.0 * g["area"] / total, g["pecas"]), ""
    if adesivo is not None and not mesma_cor(adesivo["hex"], fundo["hex"]):
        return adesivo, "cor do adesivo do corpo", "as peças do corpo só têm a cor do fundo: usei a cor do adesivo"
    for r in reservas:
        if not mesma_cor(r["hex"], fundo["hex"]):
            return r, "cor padrão", ("as peças do corpo só têm a cor do fundo e não há cor confiável no adesivo: usei "
                                     "a cor padrão (%s)" % r.get("nome", r["hex"]))
    raise ValueError("nenhuma cor de reserva serve para a chapa externa")
