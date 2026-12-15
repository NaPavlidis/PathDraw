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
LIMITES = {"margem": (-90.0, 300.0), "profundidade": (5.0, 300.0), "minimo": (0.0, 2000.0), "pe": (1.0, 99.0),
           "recuo_lado": (0.0, 40.0), "recuo_vertical": (0.0, 40.0)}


def caixa_envolvente(caixas: List[Caixa]) -> Any:
    """Retângulo (esquerda, topo, direita, baixo) que envolve todas as caixas, ou None se não houver."""
    caixas = list(caixas)
    if not caixas:
        return None
    return (min(c[0] for c in caixas), max(c[1] for c in caixas),
            max(c[2] for c in caixas), min(c[3] for c in caixas))


def escolher_referencia(selecao: List[Caixa], pagina: List[Caixa]) -> Tuple[Any, str]:
    """A caixa em que a base se apoia: a dos objetos selecionados, se houver; senão a das peças da página.
    Devolve (caixa ou None, 'selecao' | 'pagina')."""
    if selecao:
        return caixa_envolvente(selecao), "selecao"
    return caixa_envolvente(pagina), "pagina"


def decidir_base_na_conversao(tem_contorno_de_base: bool, base: Any) -> Tuple[bool, str]:
    """Regra da opção 'criar a base ao converter para SVG': só cria se o desenho NÃO tem nenhum objeto com
    contorno de cor de base. Devolve (criar, aviso); o aviso é '' quando cria."""
    if base is None:
        return False, "Base não criada: escolha uma predefinição de base (está em 'Não criar base')."
    if tem_contorno_de_base:
        return False, "Base não criada: o desenho já tem objeto com contorno de base."
    return True, ""


COR_FUNDO_PADRAO = (0, 0, 0)                  # só quando nenhum objeto da seleção dá uma cor de fundo
EMPATE_POWERCLIP = 0.98                       # PowerClip com >= 98% da área do maior conta como empate


def escolher_fundo(candidatos: List[Dict[str, Any]]) -> Tuple[Tuple[int, int, int], str]:
    """Cor de preenchimento da base criada ao converter para SVG = a cor do FUNDO do troféu.

    Regra: o objeto de fundo é o de MAIOR área (caixa) da seleção; se um PowerClip tem pelo menos 98% dessa
    área, ele ganha o empate (é a base/fundo do adesivo). Cada candidato: {'area', 'powerclip' (bool), 'cor'
    (RGB ou None), 'fonte' (texto de onde a cor veio: cor sólida, média do gradiente, preenchimento do
    recipiente do PowerClip...)}. Se o escolhido não tem cor (sem preenchimento, bitmap sem cor legível),
    vale o próximo maior que tenha; se nenhum tem, preto (COR_FUNDO_PADRAO) e o texto avisa.
    Devolve (RGB, descrição para o relatório)."""
    ordem = sorted(candidatos, key=lambda c: float(c.get("area") or 0.0), reverse=True)
    if not ordem:
        return COR_FUNDO_PADRAO, "sem objeto de fundo na seleção: base preta"
    maior = float(ordem[0].get("area") or 0.0)
    pcs = [c for c in ordem if c.get("powerclip") and float(c.get("area") or 0.0) >= EMPATE_POWERCLIP * maior]
    if pcs:
        ordem = pcs[:1] + [c for c in ordem if c is not pcs[0]]
    for k, c in enumerate(ordem):
        if c.get("cor") is not None:
            cor = tuple(int(round(v)) for v in c["cor"])
            aviso = "" if k == 0 else " (o maior objeto não tinha cor legível; usado o seguinte)"
            fonte = c.get("fonte") or "objeto de fundo"
            if len(cor) == 4:                      # CMYK (c, m, y, k de 0 a 100)
                return cor, "cor do fundo CMYK %d,%d,%d,%d (%s)%s" % (cor + (fonte, aviso))  # type: ignore[operator]
            return cor, "cor do fundo #%02x%02x%02x (%s)%s" % (cor + (fonte, aviso))  # type: ignore[operator]
    return COR_FUNDO_PADRAO, "o fundo não tem cor sólida legível (bitmap ou sem preenchimento): base preta"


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


def medir(trofeu: Caixa, retangulos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """O caminho inverso de `calcular`: os valores de uma predefinição a partir de uma base desenhada.
    `retangulos`: 1 ou 2 de [{'cor', 'caixa'}] com cor de base; o maior é o de baixo. ValueError se não der."""
    if not 1 <= len(retangulos) <= 2:
        raise ValueError("selecione 1 ou 2 retângulos de base (achei %d)" % len(retangulos))
    if any(r["cor"] not in CORES_BASE for r in retangulos):
        raise ValueError("o contorno da base precisa ser de uma cor de base")
    ordem = sorted(retangulos, key=lambda r: -(r["caixa"][2] - r["caixa"][0]) * (r["caixa"][1] - r["caixa"][3]))
    esq, topo, dir_, baixo = ordem[0]["caixa"]
    largura, profundidade = dir_ - esq, topo - baixo
    largura_trofeu, pe_y = trofeu[2] - trofeu[0], trofeu[3]
    if largura <= 0 or profundidade <= 0 or largura_trofeu <= 0:
        raise ValueError("a base ou o troféu não tem tamanho")
    pe = (topo - pe_y) / profundidade * 100.0
    if not -0.5 <= pe <= 100.5:
        raise ValueError("o lado de baixo do troféu (o pé) precisa passar por dentro da base: ponha a base "
                         "no lugar, por trás do pé")
    valores: Dict[str, Any] = {
        "externa": ordem[0]["cor"], "interna": "", "margem": (largura / largura_trofeu - 1) * 100.0,
        "profundidade": profundidade / largura * 100.0, "minimo": min(PADRAO["minimo"], profundidade),
        "pe": pe, "recuo_lado": PADRAO["recuo_lado"], "recuo_vertical": PADRAO["recuo_vertical"]}
    if len(ordem) == 2:
        e, t, d, b = ordem[1]["caixa"]
        if e < esq - 0.5 or d > dir_ + 0.5 or t > topo + 0.5 or b < baixo - 0.5:
            raise ValueError("a segunda base precisa estar dentro da primeira")
        valores["interna"] = ordem[1]["cor"]
        valores["recuo_lado"] = ((e - esq) + (dir_ - d)) / 2.0 / largura * 100.0
        valores["recuo_vertical"] = ((topo - t) + (b - baixo)) / 2.0 / profundidade * 100.0
    for chave, (menor, maior) in LIMITES.items():
        if chave != "pe" and not menor - 0.5 <= valores[chave] <= maior + 0.5:
            raise ValueError("a base está fora das proporções aceitas (%s = %.0f)" % (chave, valores[chave]))
        valores[chave] = round(valores[chave], 2)
    return normalizar(valores)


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
