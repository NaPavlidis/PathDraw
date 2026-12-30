"""'Trocar base': achar, no LAYOUT, a base FICTÍCIA (desenho 2D que imita 3D) que dá lugar à base de verdade.
Python puro, sem falar com o programa de desenho (quem lê e aplica é `tracedraw_trocar_base.py`).

A regra é SÓ de posição, na primeira página, com as peças de baixo para cima na ordem de empilhamento:
- base fictícia = peça larga (>= 65% da largura do desenho), baixa (topo nos 25% de baixo) e ATRÁS das demais
  (as primeiras da pilha; a primeira peça que não é base encerra a procura);
- PowerClip, bitmap e texto nunca são base: por cima dela são a plaquinha/miniatura e ficam;
- retângulo COM efeito que cobre tudo, também atrás, é a sombra da base antiga: sai junto, mas só se houver base;
- tudo num grupo único: vale o que está dentro dele;
- o pé do troféu é medido sem PowerClip, bitmap e texto (a plaquinha desce abaixo do pé).
'Ter efeito' sozinho NÃO marca a base (textos com sombra também têm). Na dúvida não acha nada, e o usuário
seleciona a base à mão. A regra foi ajustada em 6 arquivos: por isso há sempre uma prévia antes de mudar.

Objeto: {'id', 'tipo', 'quadro', 'x', 'y', 'w', 'h', 'filhos'} (o da árvore do TraceDraw), mm, y para cima."""
from __future__ import annotations

from typing import Any, Collection, Dict, List, Optional, Sequence, Tuple

from catalogo import base as bases
from catalogo.base import Caixa

LARGURA_MINIMA = 0.65        # da largura do desenho
TOPO_MAXIMO = 0.25           # da altura do desenho, a partir de baixo
COBRE_TUDO = 0.97            # da largura e da altura: a sombra
TOLERANCIA_GRUPO_MM = 1.0
DOURADO = (0, 20, 60, 20)    # CMYK da chapa de trás
PRETO = (0, 0, 0, 100)       # CMYK da chapa da frente (interna)
NAO_E_PECA = ("Text", "Bitmap", "ClipFrame")
NOMES = {"Group": "Grupo", "Rectangle": "Retângulo", "Curve": "Curva", "Ellipse": "Elipse", "Polygon": "Polígono",
         "Text": "Texto", "Bitmap": "Bitmap", "ClipFrame": "PowerClip", "Symbol": "Símbolo"}

Objeto = Dict[str, Any]


class ErroTroca(ValueError):
    """Não dá para trocar com segurança; a mensagem diz o que fazer."""


def caixa(o: Objeto) -> Caixa:
    x, y, w, h = (float(o.get(n) or 0.0) for n in ("x", "y", "w", "h"))
    return x, y + h, x + w, y


def e_peca(o: Objeto) -> bool:
    """Curva, forma ou grupo (e não plaquinha, miniatura ou texto)."""
    return not o.get("quadro") and o.get("tipo") not in NAO_E_PECA


def descrever(o: Objeto) -> str:
    tipo = "ClipFrame" if o.get("quadro") else str(o.get("tipo") or "")
    nome = str(o.get("nome") or "").strip()
    return "%s%s, %.0f x %.0f mm" % (NOMES.get(tipo, "Objeto"), " '%s'" % nome[:40] if nome else "",
                                     float(o.get("w") or 0.0), float(o.get("h") or 0.0))


def nivel(topo: Sequence[int], objetos: Dict[int, Objeto]) -> List[Objeto]:
    """As peças a examinar, de baixo para cima; com tudo num grupo único, as de dentro dele."""
    itens = [objetos[int(i)] for i in topo if int(i) in objetos]
    while len(itens) == 1 and itens[0].get("tipo") == "Group" and itens[0].get("filhos"):
        grupo = itens[0]
        itens = [objetos[int(i)] for i in grupo["filhos"] if int(i) in objetos]
        dentro = bases.caixa_envolvente([caixa(o) for o in itens])
        # grupo girado/escalado: o programa dá as caixas de dentro sem a transformação e a posição sairia errada
        if dentro is None or max(abs(a - b) for a, b in zip(dentro, caixa(grupo))) > TOLERANCIA_GRUPO_MM:
            raise ErroTroca("o desenho está todo num grupo transformado e não consigo ler as posições de dentro: "
                            "desagrupe uma vez e tente de novo")
    return itens


def cobrem_tudo(itens: Sequence[Objeto]) -> List[int]:
    """Retângulos do tamanho do desenho inteiro (candidatos a sombra: falta saber se têm efeito)."""
    tudo = bases.caixa_envolvente([caixa(o) for o in itens])
    if tudo is None or len(itens) < 2:
        return []
    return [int(o["id"]) for o in itens if o.get("tipo") == "Rectangle" and not o.get("quadro")
            and float(o["w"]) >= COBRE_TUDO * (tudo[2] - tudo[0])
            and float(o["h"]) >= COBRE_TUDO * (tudo[1] - tudo[3])]


def detectar(itens: Sequence[Objeto], com_efeito: Collection[int] = ()) -> Dict[str, List[int]]:
    """{'base', 'sombra', 'mantidos'}: ids. 'mantidos' = plaquinha/miniatura/texto largos e baixos, que ficam.
    Sem base, 'sombra' também é vazia (nada a remover)."""
    sombras = {i for i in cobrem_tudo(itens) if i in com_efeito}
    resto = [o for o in itens if int(o["id"]) not in sombras]
    tudo = bases.caixa_envolvente([caixa(o) for o in resto])
    saida: Dict[str, List[int]] = {"base": [], "sombra": [], "mantidos": []}
    if tudo is None:
        return saida
    largura, altura = tudo[2] - tudo[0], tudo[1] - tudo[3]

    def larga_e_baixa(o: Objeto) -> bool:
        c = caixa(o)
        return c[2] - c[0] >= LARGURA_MINIMA * largura and c[1] <= tudo[3] + TOPO_MAXIMO * altura

    base, sombra = [], []
    for o in itens:
        if int(o["id"]) in sombras:
            sombra.append(int(o["id"]))
        elif e_peca(o) and larga_e_baixa(o):
            base.append(int(o["id"]))
        else:
            break
    if not base:
        return saida
    saida["base"], saida["sombra"] = base, sombra
    saida["mantidos"] = [int(o["id"]) for o in resto if int(o["id"]) not in base and larga_e_baixa(o)]
    return saida


def da_selecao(selecao: Sequence[int], itens: Sequence[Objeto]) -> List[int]:
    """A seleção do usuário É a base a remover. ErroTroca se ela não puder ser usada."""
    ids = {int(o["id"]) for o in itens}
    escolhidos = {int(i) for i in selecao}
    if not escolhidos <= ids:
        raise ErroTroca("a seleção precisa ser a base inteira, na primeira página e fora de outros grupos (ou "
                        "limpe a seleção para o PathDraw procurar a base sozinho)")
    if escolhidos == ids:
        raise ErroTroca("a seleção é o desenho inteiro: selecione só a base antiga, ou limpe a seleção")
    return [int(o["id"]) for o in itens if int(o["id"]) in escolhidos]


def trofeu(itens: Sequence[Objeto], fora: Collection[int]) -> Caixa:
    """A caixa do troféu (o lado de baixo é o pé) sem o que sai, sem PowerClip, bitmap e texto."""
    c = bases.caixa_envolvente([caixa(o) for o in itens if int(o["id"]) not in fora and e_peca(o)])
    if c is None:
        raise ErroTroca("não achei as peças do troféu para medir o pé (só sobraram PowerClip, bitmap ou texto)")
    return c


def medir_pagina_3d(itens: Sequence[Objeto]) -> Optional[Dict[str, Any]]:
    """As proporções da base desenhada numa página '3d' (1 ou 2 chapas, uma dentro da outra, atrás de tudo e na
    parte de baixo). None se não der para reconhecer. A chave 'dupla' diz se havia a chapa interna."""
    tudo = bases.caixa_envolvente([caixa(o) for o in itens])
    if tudo is None or len(itens) < 2 or not e_peca(itens[0]):
        return None
    fora = caixa(itens[0])
    if (fora[2] - fora[0] < LARGURA_MINIMA * (tudo[2] - tudo[0]) or fora[1] - fora[3] > 0.5 * (tudo[1] - tudo[3])
            or fora[3] > tudo[3] + 1.0):
        return None
    chapas = [{"cor": "#f58634", "caixa": fora}]         # as cores aqui só satisfazem o `medir`
    d = caixa(itens[1])
    if (e_peca(itens[1]) and d[0] >= fora[0] - 0.5 and d[2] <= fora[2] + 0.5 and d[1] <= fora[1] + 0.5
            and d[3] >= fora[3] - 0.5 and d[2] - d[0] >= 0.7 * (fora[2] - fora[0])
            and d[1] - d[3] >= 0.5 * (fora[1] - fora[3])):
        chapas.append({"cor": "#3e4095", "caixa": d})
    try:
        medida = bases.medir(trofeu(itens, {int(o["id"]) for o in itens[:len(chapas)]}), chapas)
    except ValueError:
        return None
    return dict(medida, dupla=len(chapas) == 2)


def com_medida(valores: Any, medida: Dict[str, Any]) -> Dict[str, Any]:
    """A predefinição (materiais) com as proporções medidas; o recuo só muda se a medida tinha as duas chapas."""
    chaves = ["margem", "profundidade", "minimo", "pe"]
    if medida.get("dupla"):
        chaves += ["recuo_lado", "recuo_vertical"]
    return dict(bases.normalizar(valores), **{c: medida[c] for c in chaves})


def chapas(caixa_trofeu: Caixa, valores: Any) -> List[Dict[str, Any]]:
    """`bases.calcular` + o preenchimento de cada chapa: a de trás dourada, a interna preta."""
    return [dict(r, fundo=DOURADO if k == 0 else PRETO) for k, r in enumerate(bases.calcular(caixa_trofeu, valores))]


def separar(itens: Sequence[Objeto], ids: Collection[int]) -> Tuple[List[Objeto], List[Objeto]]:
    """(os que saem, os que ficam), na ordem."""
    return [o for o in itens if int(o["id"]) in ids], [o for o in itens if int(o["id"]) not in ids]
