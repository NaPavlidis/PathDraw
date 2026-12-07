"""Base automática do troféu: predefinições e geometria. Python puro, sem COM.

No PathToMesh a BASE fica deitada (é a pegada) e o corpo se ergue girando em torno da linha de baixo
do troféu (o "pé"). No desenho, a parte da base ABAIXO do pé vira a FRENTE, onde vai a placa.
Medidas em mm, y para cima; caixa = (esquerda, topo, direita, baixo)."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from vendor.pathtomesh import infos_svg as ptm

Caixa = Tuple[float, float, float, float]

MARCA = "PathDraw base automática: "          # nome dos retângulos criados (a conferência o reconhece)
CORES_BASE = tuple(c for c, i in ptm.MAPA_MATERIAIS.items() if i["tipo"] == "BASE")
PADRAO_NOME = "Dupla 3+6 mm"

# números em %, menos 'minimo' (mm). 'interna' vazia = base simples.
PADRAO: Dict[str, Any] = {"externa": "#f58634", "interna": "", "margem": 8.0, "profundidade": 50.0,
                          "minimo": 60.0, "pe": 40.0, "recuo_lado": 3.5, "recuo_vertical": 6.0}
LIMITES = {"margem": (0.0, 100.0), "profundidade": (5.0, 300.0), "minimo": (0.0, 2000.0), "pe": (1.0, 99.0),
           "recuo_lado": (0.0, 40.0), "recuo_vertical": (0.0, 40.0)}


def iniciais() -> List[Dict[str, Any]]:
    return [{"nome": nome, "valores": dict(PADRAO, externa=externa, interna=interna)}
            for nome, externa, interna in ((PADRAO_NOME, "#f58634", "#3e4095"),
                                           ("Simples 6 mm", "#3e4095", ""),
                                           ("Simples 3 mm", "#f58634", ""))]


def normalizar(valores: Any) -> Dict[str, Any]:
    """Valores de uma predefinição de base; o que faltar ou estiver errado volta para o padrão e o que
    passar do limite é trazido para dentro dele. Aceita vírgula decimal."""
    valores = valores if isinstance(valores, dict) else {}
    v = dict(PADRAO)
    for chave in ("externa", "interna"):
        cor = str(valores.get(chave, v[chave]) or "").strip().lower()
        if cor in CORES_BASE or (chave == "interna" and not cor):
            v[chave] = cor
    for chave, (menor, maior) in LIMITES.items():
        try:
            n = float(str(valores.get(chave, v[chave])).replace(",", "."))
        except ValueError:
            continue
        if n == n:      # NaN fica no padrão
            v[chave] = min(max(n, menor), maior)
    return v


def calcular(trofeu: Caixa, valores: Any) -> List[Dict[str, Any]]:
    """Os retângulos da base, do de TRÁS para o da frente: [{'cor', 'material', 'caixa'}].
    `trofeu`: a caixa de todas as peças do troféu (o 'pé' é o lado de baixo dela)."""
    v = normalizar(valores)
    esq, _, dir_, pe = trofeu
    largura = (dir_ - esq) * (1 + v["margem"] / 100.0)
    if largura <= 0:
        raise ValueError("o troféu não tem largura")
    centro = (esq + dir_) / 2.0
    profundidade = max(largura * v["profundidade"] / 100.0, v["minimo"])
    topo = pe + profundidade * v["pe"] / 100.0
    fora = (centro - largura / 2, topo, centro + largura / 2, topo - profundidade)
    saida = [{"cor": v["externa"], "caixa": fora}]
    if v["interna"]:
        lado = largura * v["recuo_lado"] / 100.0
        # o recuo de cima/baixo nunca passa da linha do pé: as peças ficam apoiadas na interna também
        cima = profundidade * min(v["recuo_vertical"], v["pe"] / 2) / 100.0
        baixo = profundidade * min(v["recuo_vertical"], (100 - v["pe"]) / 2) / 100.0
        saida.append({"cor": v["interna"],
                      "caixa": (fora[0] + lado, fora[1] - cima, fora[2] - lado, fora[3] + baixo)})
    for r in saida:
        r["material"] = ptm.MAPA_MATERIAIS[r["cor"]]["nome_material"]
    return saida
