"""'Trocar base' pronto para o PathToMesh: a plaquinha (adesivo deitado na base) fora do corpo do troféu no 3D.

Roda na página 'PathDraw SVG' já pintada (`tracedraw_acabamento.preparar_svg(placa=...)`), porque a espessura de cada
camada depende do material final. A conta é pura (`catalogo/pilha_3d.py`); aqui só se lê a página e, num run_script
(= um Ctrl+Z), se move e, se preciso, se reduz a plaquinha. Nada mais é tocado."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import motor_tracedraw as td
import registro_tempo as rt
import tracedraw_acabamento as tda
from catalogo import pilha_3d as p3
from catalogo.base import Caixa, caixa_envolvente

TOLERANCIA_MM = 0.05
FOLGA_CAIXA_MM = 1.0          # a plaquinha pronta (bitmap) dentro da caixa que a troca moveu
TOLERANCIA_CONTORNO_MM = 0.5

JS_COLOCAR = r"""
const P = %(p)s, T = %(tol)s;
P.forEach(o => {
  const s = new Shape(o.id);
  if (o.reduzir) s.SetSize(o.w, o.h);
  const b = s.Bounds;
  s.Move(o.x - b.left, o.y - b.bottom);
  const d = s.Bounds;
  if (Math.abs(d.left - o.x) > T || Math.abs(d.bottom - o.y) > T || Math.abs(d.width - o.w) > T || Math.abs(d.height - o.h) > T)
    throw new Error('a plaquinha não ficou no lugar');
});
print(JSON.stringify({n: P.length}));
"""


def _aneis(o: Dict[str, Any], lidos: Dict[int, Any]) -> List[List[Tuple[float, float]]]:
    """O contorno da peça; a caixa dela se o contorno não pôde ser lido ou veio em outras coordenadas."""
    c, aneis = tda.caixa(o), lidos.get(int(o["id"])) or []
    if aneis and max(abs(a - b) for a, b in zip(p3.caixa_dos_aneis(aneis), c)) <= TOLERANCIA_CONTORNO_MM:
        return aneis
    return [[(c[0], c[3]), (c[2], c[3]), (c[2], c[1]), (c[0], c[1])]]


def _dentro(c: Caixa, caixas: Sequence[Caixa]) -> bool:
    f = FOLGA_CAIXA_MM
    return any(q[0] - f <= c[0] and c[2] <= q[2] + f and q[3] - f <= c[3] and c[1] <= q[1] + f for q in caixas)


def colocar(cliente: td.ClienteMcp, movidas: Sequence[Caixa]) -> List[str]:
    """Põe a plaquinha na área livre da frente da base da página ativa. `movidas`: as caixas (esquerda, topo, direita,
    baixo) do que estava na frente da base antiga, já no lugar novo. Devolve as linhas do relatório ([] = não há adesivo
    deitado ali, nada muda)."""
    if not movidas:
        return []
    import tracedraw_trocar_base as ttb
    arv = tda.ler(cliente)
    topo = [i for i in arv.topo if arv.visivel(i)]
    folhas = [(i, f) for i in topo for f in arv.folhas([i])
              if f.get("quadro") or f.get("tipo") != tda.TIPO_BITMAP]
    folhas = [(i, f, tda.cor_contorno(f)) for i, f in folhas if tda.cor_contorno(f) in p3.ESPESSURA_MM]
    bases = [f for _, f, cor in folhas if tda.material(cor).get("tipo") == "BASE"]
    da_base = {int(f["id"]) for f in bases}
    placa = [i for i in topo if i not in da_base and _dentro(tda.caixa(arv.obj(i)), movidas)]
    if not bases or not any(i in placa and tda.material(cor).get("tipo") == "ADESIVO" for i, _, cor in folhas):
        return []
    lidos = ttb._caminhos(cliente, [int(f["id"]) for _, f, _ in folhas])
    pilha = p3.empilhar([{"cor": cor, "aneis": _aneis(f, lidos), "topo": i, "tipo_td": f.get("tipo")}
                         for i, f, cor in folhas])
    if any(p["topo"] in placa and p["de_pe"] for p in pilha):
        return ["ATENÇÃO: há peça na frente da base que o PathToMesh põe de pé, junto do corpo. Não mexi na posição da "
                "plaquinha: confira"]
    f = p3.frente(pilha)
    if f is None:
        return ["ATENÇÃO: não achei o corpo do troféu para posicionar a plaquinha: confira"]
    chapa = max((p for p in pilha if p["tipo"] == "BASE"), key=lambda p: p["z1"])
    antes = caixa_envolvente([tda.caixa(arv.obj(i)) for i in placa])
    r = p3.colocar(antes, chapa["caixa"], f["face"], chapa["tipo_td"] == "Ellipse")
    e, nova = r["escala"], r["caixa"]
    destino = []
    for i in placa:
        o = arv.obj(i)
        destino.append({"id": i, "x": nova[0] + (o["x"] - antes[0]) * e, "y": nova[3] + (o["y"] - antes[3]) * e,
                        "w": o["w"] * e, "h": o["h"] * e, "reduzir": e < 1.0})
    with rt.com("MCP colocar a plaquinha"):
        cliente.script_json(tda._js(JS_COLOCAR, p=destino, tol=TOLERANCIA_MM))
    linhas = ["Plaquinha na base: %.1f x %.1f mm, a %.1f mm da frente do troféu no 3D (espessura no pé: %.1f mm) e a "
              "%.1f mm da borda da chapa interna" % (nova[2] - nova[0], nova[1] - nova[3], r["vao_trofeu"],
                                                      f["espessura"], r["vao_frente"])]
    if not r["cabe"]:
        linhas.append("ATENÇÃO: a plaquinha não cabe na frente da base nem reduzida em %.0f%% (o máximo): confira a "
                      "posição e o tamanho" % (100 * p3.REDUCAO_MAXIMA))
    elif e < 1.0:
        linhas.append("ATENÇÃO: a plaquinha foi reduzida em %.1f%%, por igual, para caber na frente da base (era %.1f x "
                      "%.1f mm)" % (100 * (1 - e), antes[2] - antes[0], antes[1] - antes[3]))
    return linhas
