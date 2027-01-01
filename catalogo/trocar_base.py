"""'Trocar base': achar, no LAYOUT, a base FICTÍCIA (desenho 2D que imita 3D) que dá lugar à base de verdade.
Python puro, sem falar com o programa de desenho (quem lê e aplica é `tracedraw_trocar_base.py`).

A regra é SÓ de posição, na primeira página, com as peças de baixo para cima na ordem de empilhamento:
- base fictícia = peça larga (>= 65% da largura do desenho), baixa (topo nos 25% de baixo) e ATRÁS das demais
  (as primeiras da pilha; a primeira peça que não é base encerra a procura);
- as chapas seguintes da mesma pilha (mesmos lados, encostadas, subindo) também são base, mesmo acima dos 25%;
- PowerClip, bitmap e texto nunca são base: por cima dela são a plaquinha/miniatura e ficam (exceção: PowerClip na
  pilha concêntrica, abaixo);
- se nada disso achar, vale a pilha concêntrica no pé e atrás de tudo (largura >= 50%, chapa de dentro mais estreita);
- troféus lado a lado são separados pelo vazio na horizontal (`trofeus`); não se escolhe qual exportar;
- retângulo COM efeito que cobre tudo, também atrás, é a sombra da base antiga: sai junto, mas só se houver base;
- tudo num grupo único: vale o que está dentro dele;
- o pé do troféu é medido sem PowerClip, bitmap e texto (a plaquinha desce abaixo do pé);
- o CENTRO da base nova é o do pé (largura do contorno do corpo nos 10 mm de baixo), não o da caixa do troféu;
- a base antiga com elipse larga é redonda: as chapas novas são círculos.
'Ter efeito' sozinho NÃO marca a base (textos com sombra também têm). Na dúvida não acha nada, e o usuário
seleciona a base à mão. A regra foi ajustada em 6 arquivos: por isso há sempre uma prévia antes de mudar.

Objeto: {'id', 'tipo', 'quadro', 'x', 'y', 'w', 'h', 'filhos'} (o da árvore do TraceDraw), mm, y para cima."""
from __future__ import annotations

from typing import Any, Collection, Dict, List, Optional, Sequence, Tuple

from catalogo import base as bases
from catalogo.base import Caixa

LARGURA_MINIMA = 0.65        # da largura do desenho
TOPO_MAXIMO = 0.25           # da altura do desenho, a partir de baixo
LARGURA_COM_PILHA = 0.50     # basta isto quando há a pilha concêntrica (_pilha_concentrica)
DENTRO_MINIMO = 0.80         # a chapa de dentro, em relação à largura da de fora
ALTURA_NA_PILHA = 1.5        # da mais alta das chapas de fora
TOPO_PILHA = 0.40            # na pilha concêntrica e no par de chapas a base pode subir até aqui (troféu baixo)
CENTRO_NA_PILHA = 0.02       # da largura da chapa de fora (na soma dos lados): 1% de desvio do centro
LARGURA_DO_PAR = 0.40        # do desenho: duas chapas de mesmos lados em degrau
VAO_CURTO_MM = 1.0          # troféus quase encostados (só vale com base em cada um)
ARESTA_LARGURA_MM = 0.5
ARESTA_ALTURA_MM = 10.0
SOMBRA_FOLGA = 0.05          # a sombra em curva passa das outras peças ao menos isto, em cada lado
VAO_ENTRE_TROFEUS_MM = 20.0  # espaço vazio na horizontal que separa dois troféus
ALTURA_DE_TROFEU = 0.5       # do grupo mais alto: menos que isso é peça solta
COBRE_TUDO = 0.97            # da largura e da altura: a sombra
TOLERANCIA_GRUPO_MM = 1.0
DOURADO = (0, 20, 60, 20)    # CMYK da chapa externa quando o troféu não tem segunda cor (ver catalogo/cores_base.py)
PRETO = (0, 0, 0, 100)       # CMYK da reserva: só se o fundo do troféu já for dourado
NAO_E_PECA = ("Text", "Bitmap", "ClipFrame")
NOMES = {"Group": "Grupo", "Rectangle": "Retângulo", "Curve": "Curva", "Ellipse": "Elipse", "Polygon": "Polígono",
         "Text": "Texto", "Bitmap": "Bitmap", "ClipFrame": "PowerClip", "Symbol": "Símbolo"}

RETA, REDONDA, AUTO = "reta", "redonda", "auto"
NOMES_FORMA = {RETA: "retangular", REDONDA: "redonda"}
NOME_AUTOMATICA = "Automática 3+6 mm"
# Proporção automática, medida nos 8 SVG prontos do usuário (KAR25001: base desenhada 207 -> 197 mm; KAR25003: 140 -> 118)
FATOR_RETA, FATOR_REDONDA = 0.953, 0.843     # largura nova / largura da base antiga desenhada
PROFUNDIDADE_RETA = 0.48                     # da largura
PE_RETA, PE_REDONDA = 0.33, 0.40             # onde o pé apoia, a partir do lado de trás
RECUO_MM, RECUO_REDONDA_MM = 6.0, 5.0        # da chapa de cima, por lado
FOLGA_PE_MM = 8.0                            # por lado: a base nunca é mais estreita que o pé + isto
FAIXA_PE_MM = 10.0                           # nos 8 SVG a base está a até 2,3 mm do centro desta faixa
CORPO_MINIMO = 0.30                          # da altura do troféu: abaixo disso não mede o pé
TOLERANCIA_LADO_MM = 1.0                     # chapas da mesma pilha têm os mesmos lados
ALTURA_FUNDO_6_MM = 300.0                    # troféu sem a base MAIS alto que isto: a peça de fundo é MDF 6 mm
SILHUETA_IGUAL = 0.90                        # da maior área: entre silhuetas parecidas o fundo é a de trás

Objeto = Dict[str, Any]
Ponto = Tuple[float, float]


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
    """Candidatos a sombra da base antiga (falta saber se têm efeito): retângulo do tamanho do desenho inteiro, ou
    curva que passa com folga, nos quatro lados, de tudo o mais (o corpo e o contorno dele nunca passam)."""
    tudo = bases.caixa_envolvente([caixa(o) for o in itens])
    if tudo is None or len(itens) < 2:
        return []

    def sobra_em_volta(o: Objeto) -> bool:
        c, r = caixa(o), bases.caixa_envolvente([caixa(p) for p in itens if p is not o])
        fx, fy = SOMBRA_FOLGA * (r[2] - r[0]), SOMBRA_FOLGA * (r[1] - r[3])
        return c[0] <= r[0] - fx and c[2] >= r[2] + fx and c[1] >= r[1] + fy and c[3] <= r[3] - fy

    return [int(o["id"]) for o in itens if not o.get("quadro") and (
        (o.get("tipo") == "Rectangle" and float(o["w"]) >= COBRE_TUDO * (tudo[2] - tudo[0])
         and float(o["h"]) >= COBRE_TUDO * (tudo[1] - tudo[3]))
        or (o.get("tipo") == "Curve" and sobra_em_volta(o)))]


def _continua_a_pilha(c: Caixa, chapas_: Sequence[Caixa], altura: float) -> bool:
    """A peça é mais uma chapa da base: baixa, com os dois lados iguais aos de uma chapa já achada, e encosta nela
    mas vai mais para cima (a pilha sobe). O corpo do troféu tem outra largura e não passa aqui."""
    return c[1] - c[3] <= TOPO_MAXIMO * altura and any(
        abs(c[0] - q[0]) <= TOLERANCIA_LADO_MM and abs(c[2] - q[2]) <= TOLERANCIA_LADO_MM
        and q[3] <= c[3] <= q[1] < c[1] for q in chapas_)


def _no_pe(itens: Sequence[Objeto], sombras: Collection[int], tudo: Caixa) -> List[Objeto]:
    """A pilha sem as sombras e sem o que está inteiro acima da zona da base (não encosta nela: a ordem não importa)."""
    limite = tudo[3] + TOPO_PILHA * (tudo[1] - tudo[3])
    return [o for o in itens if int(o["id"]) not in sombras and caixa(o)[3] <= limite]


def _pilha_concentrica(itens: Sequence[Objeto], sombras: Collection[int], tudo: Caixa) -> List[int]:
    """Evidência forte, para quando a regra comum não acha nada (base mais estreita, mais alta ou feita de PowerClips
    com textura): as primeiras peças do pé são chapas baixas, com o mesmo centro, encostadas, e há uma chapa de dentro
    (mais estreita) que sobe acima da de fora. Traços sem largura dentro da chapa (arestas) vão junto. [] na dúvida."""
    largura, altura = tudo[2] - tudo[0], tudo[1] - tudo[3]
    ids: List[int] = []
    pilha: List[Caixa] = []
    for o in _no_pe(itens, sombras, tudo):
        c = caixa(o)
        if o.get("tipo") in ("Text", "Bitmap") or c[1] > tudo[3] + TOPO_PILHA * altura:
            break
        if not pilha:
            if c[2] - c[0] < LARGURA_COM_PILHA * largura:
                break
        else:
            p = pilha[0]
            dentro = p[0] - TOLERANCIA_LADO_MM <= c[0] and c[2] <= p[2] + TOLERANCIA_LADO_MM
            if c[2] - c[0] <= TOLERANCIA_LADO_MM and dentro:
                ids.append(int(o["id"]))
                continue
            # a plaquinha é bem mais estreita que a chapa de fora; a perspectiva desloca um pouco o centro
            if (abs(c[0] + c[2] - p[0] - p[2]) > max(2 * TOLERANCIA_LADO_MM, CENTRO_NA_PILHA * (p[2] - p[0]))
                    or c[2] - c[0] > p[2] - p[0] + TOLERANCIA_LADO_MM or c[2] - c[0] < DENTRO_MINIMO * (p[2] - p[0])
                    or not any(c[3] <= q[1] + TOLERANCIA_LADO_MM and q[3] <= c[1] + TOLERANCIA_LADO_MM for q in pilha)):
                break
        ids.append(int(o["id"]))
        pilha.append(c)
    if not pilha or pilha[0][3] > tudo[3] + TOLERANCIA_LADO_MM or len(ids) + len(sombras) >= len(itens):
        return []
    fora = pilha[0]
    largura_fora = fora[2] - fora[0]
    sobe = any(DENTRO_MINIMO * largura_fora <= c[2] - c[0] < largura_fora - 2 * TOLERANCIA_LADO_MM and c[1] > fora[1]
               for c in pilha[1:])
    # chapas de uma base têm alturas parecidas; peça bem mais alta que as de fora é o corpo de uma coluna
    alta = max(c[1] - c[3] for c in pilha if c[2] - c[0] >= largura_fora - TOLERANCIA_LADO_MM)
    return ids if sobe and all(c[1] - c[3] <= ALTURA_NA_PILHA * alta for c in pilha) else []


def _par_de_chapas(itens: Sequence[Objeto], sombras: Collection[int], tudo: Caixa) -> List[int]:
    """Base de uma cor só: os dois primeiros objetos do pé são retângulos de mesmos lados, um degrau acima do outro (a
    imitação de 3D). Não vale se o desenho tem vão na horizontal (troféus lado a lado) nem se há outra forma larga
    dentro deles (chapa que ficaria de resto)."""
    largura, altura = tudo[2] - tudo[0], tudo[1] - tudo[3]
    resto = [o for o in itens if int(o["id"]) not in sombras]
    pe = _no_pe(itens, sombras, tudo)
    if len(pe) < 2 or any(o.get("tipo") != "Rectangle" or o.get("quadro") for o in pe[:2]):
        return []
    a, b = caixa(pe[0]), caixa(pe[1])
    if (abs(a[0] - b[0]) > TOLERANCIA_LADO_MM or abs(a[2] - b[2]) > TOLERANCIA_LADO_MM
            or not a[3] + TOLERANCIA_LADO_MM < b[3] <= a[1] < b[1] <= tudo[3] + TOPO_PILHA * altura
            or a[3] > tudo[3] + TOLERANCIA_LADO_MM or a[2] - a[0] < LARGURA_DO_PAR * largura
            or max(a[1] - a[3], b[1] - b[3]) > ALTURA_NA_PILHA * min(a[1] - a[3], b[1] - b[3])
            or len(_grupos(resto, VAO_CURTO_MM)) > 1):
        return []
    for o in resto:                       # uma chapa gêmea ao lado: são dois troféus quase encostados
        c = caixa(o)
        if (o.get("tipo") == "Rectangle" and (c[2] <= a[0] or c[0] >= a[2]) and abs(c[3] - a[3]) <= 2.0
                and abs((c[2] - c[0]) - (a[2] - a[0])) <= 2.0):
            return []
    for o in pe[2:]:
        c = caixa(o)
        if (o.get("tipo") in ("Rectangle", "Curve", "Ellipse") and c[2] - c[0] >= LARGURA_COM_PILHA * (a[2] - a[0])
                and a[0] - TOLERANCIA_LADO_MM <= c[0] and c[2] <= a[2] + TOLERANCIA_LADO_MM
                and c[1] <= b[1] + TOLERANCIA_LADO_MM):
            return []
    return [int(o["id"]) for o in pe[:2]]


def _grupos(itens: Sequence[Objeto], vao: float = VAO_ENTRE_TROFEUS_MM) -> List[List[Objeto]]:
    """As peças separadas por espaço vazio na horizontal, da esquerda para a direita, cada grupo na ordem da pilha."""
    grupos: List[List[int]] = []
    direita = 0.0
    for o in sorted(itens, key=lambda o: caixa(o)[0]):
        c = caixa(o)
        if not grupos or c[0] > direita + vao:
            grupos.append([])
            direita = c[2]
        grupos[-1].append(int(o["id"]))
        direita = max(direita, c[2])
    return [[o for o in itens if int(o["id"]) in g] for g in grupos]


def _de_dentro(grupo: Objeto, objetos: Dict[int, Objeto]) -> List[Objeto]:
    """As peças de um grupo, na posição do grupo. O programa dá as caixas de dentro sem a transformação: só vale
    quando o tamanho confere (grupo apenas deslocado); senão [] (não adivinha)."""
    filhos = [objetos[int(i)] for i in grupo["filhos"] if int(i) in objetos]
    d, g = bases.caixa_envolvente([caixa(o) for o in filhos]), caixa(grupo)
    if d is None or max(abs((d[2] - d[0]) - (g[2] - g[0])), abs((d[1] - d[3]) - (g[1] - g[3]))) > TOLERANCIA_GRUPO_MM:
        return []
    return [dict(o, x=o["x"] + g[0] - d[0], y=o["y"] + g[3] - d[3]) for o in filhos]


def trofeus(itens: Sequence[Objeto], com_efeito: Collection[int] = (),
            objetos: Optional[Dict[int, Objeto]] = None) -> List[Dict[str, Any]]:
    """Os troféus lado a lado no mesmo desenho: [{'ids', 'caixa': {x, y, w, h}, 'base'}], da esquerda para a direita
    (o troféu N é o de índice N-1). [] se há um só. Peça solta (amostra de cor, texto) não conta como troféu.
    A base de cada um só vale com a pilha concêntrica (dentro de um grupo: `objetos` dá as peças dele): a regra de
    largura sozinha marcaria o rodapé da coluna de uma taça. Troféus quase encostados só contam se CADA UM tem a sua
    base."""
    saida = _lado_a_lado(itens, com_efeito, objetos, VAO_ENTRE_TROFEUS_MM)
    if saida:
        return saida
    saida = _lado_a_lado(itens, com_efeito, objetos, VAO_CURTO_MM)
    return saida if all(t["base"] for t in saida) else []


def _lado_a_lado(itens: Sequence[Objeto], com_efeito: Collection[int], objetos: Optional[Dict[int, Objeto]],
                 vao: float) -> List[Dict[str, Any]]:
    sombras = {i for i in cobrem_tudo(itens) if i in com_efeito}
    achados = []
    for g in _grupos([o for o in itens if int(o["id"]) not in sombras], vao):
        pecas = [o for o in g if e_peca(o)]
        if len(pecas) >= 2 or any(len(o.get("filhos") or []) >= 2 for o in pecas):
            achados.append((g, bases.caixa_envolvente([caixa(o) for o in g])))
    if not achados:
        return []
    maior = max(c[1] - c[3] for _, c in achados)
    achados = [(g, c) for g, c in achados if c[1] - c[3] >= ALTURA_DE_TROFEU * maior]
    if len(achados) < 2:
        return []
    saida = []
    for g, c in achados:
        pilha = list(g)
        while objetos and pilha and pilha[0].get("tipo") == "Group" and pilha[0].get("filhos"):
            dentro = _de_dentro(pilha[0], objetos)
            if not dentro:          # não dá para ler por dentro: o grupo vale como uma peça
                break
            pilha[:1] = dentro
        saida.append({"ids": [int(o["id"]) for o in g], "base": _pilha_concentrica(pilha, (), c),
                      "caixa": {"x": round(c[0], 1), "y": round(c[3], 1), "w": round(c[2] - c[0], 1),
                                "h": round(c[1] - c[3], 1)}})
    return saida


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
    pilha = _pilha_concentrica(itens, sombras, tudo)
    if pilha and set(base) <= set(pilha):       # a regra de largura pode pegar só as chapas de fora: a pilha completa
        base = pilha
    base = base or _par_de_chapas(itens, sombras, tudo)
    if not base:
        return saida
    # as chapas de cima da pilha: logo acima das já achadas, na ordem e na posição, com os mesmos lados
    chapas_ = [caixa(o) for o in itens if int(o["id"]) in base]
    ultima = max(n for n, o in enumerate(itens) if int(o["id"]) in base)
    for o in itens[ultima + 1:]:
        if int(o["id"]) in sombras:
            continue
        if not e_peca(o) or not _continua_a_pilha(caixa(o), chapas_, altura):
            break
        base.append(int(o["id"]))
        chapas_.append(caixa(o))
    # arestas da base (traços verticais sem largura, inteiros dentro das chapas), mesmo desenhadas mais à frente; os
    # pontinhos de um logo ou texto não têm comprimento para isso
    area = bases.caixa_envolvente(chapas_)
    for o in resto:
        c = caixa(o)
        if (int(o["id"]) not in base and o.get("tipo") == "Curve" and not o.get("quadro")
                and c[2] - c[0] <= ARESTA_LARGURA_MM and c[1] - c[3] >= ARESTA_ALTURA_MM
                and area[0] <= c[0] and c[2] <= area[2]
                and area[3] - TOLERANCIA_LADO_MM <= c[3] and c[1] <= area[1]):
            base.append(int(o["id"]))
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


def altura_sem_base(itens: Sequence[Objeto], base: Collection[int], placa: Collection[int]) -> float:
    """A altura (mm) do troféu sem a base antiga e sem o que estava na frente dela (plaquinha, miniatura)."""
    fora = set(base) | set(placa)
    c = trofeu(itens, fora if any(e_peca(o) for o in itens if int(o["id"]) not in fora) else base)
    return c[1] - c[3]


def fundo_de_6(altura: float) -> bool:
    """MAIS de ALTURA_FUNDO_6_MM. O arredondamento a 0,001 mm só tira o ruído da conta (300,0000000001 é 300)."""
    return round(altura, 3) > ALTURA_FUNDO_6_MM


def peca_de_fundo(topo: Sequence[int], objetos: Dict[int, Objeto], fora: Collection[int]) -> Optional[int]:
    """O id da peça de trás do corpo: a maior silhueta (entre as parecidas, a de trás), nunca a base (`fora`), nem
    peça baixa como a plaquinha. Grupo: a maior peça de dentro. None se não achou ou se o grupo foi transformado."""
    itens = [objetos[int(i)] for i in topo if int(i) in objetos and int(i) not in fora]
    while True:
        pecas = [o for o in itens if e_peca(o)]
        tudo = bases.caixa_envolvente([caixa(o) for o in pecas])
        if tudo is None:
            return None
        def area(o: Objeto) -> float:
            return float(o["w"]) * float(o["h"])
        pecas = [o for o in pecas if float(o["h"]) >= CORPO_MINIMO * (tudo[1] - tudo[3])]
        maior = max(area(o) for o in pecas) if pecas else 0.0
        fundo = next((o for o in pecas if area(o) >= SILHUETA_IGUAL * maior), None)
        if fundo is None or fundo.get("tipo") != "Group":
            return int(fundo["id"]) if fundo else None
        itens = [objetos[int(i)] for i in fundo.get("filhos") or [] if int(i) in objetos]
        dentro = bases.caixa_envolvente([caixa(o) for o in itens])
        if dentro is None or max(abs(a - b) for a, b in zip(dentro, caixa(fundo))) > TOLERANCIA_GRUPO_MM:
            return None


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
    exata: Dict[str, Any] = {"largura": fora[2] - fora[0], "altura": fora[1] - fora[3]}
    if len(chapas) == 2:
        exata["recuo_x"] = ((d[0] - fora[0]) + (fora[2] - d[2])) / 2.0
        exata["recuo_y"] = ((fora[1] - d[1]) + (d[3] - fora[3])) / 2.0
    return dict(medida, dupla=len(chapas) == 2, exata=exata)


def com_medida(valores: Any, medida: Dict[str, Any]) -> Dict[str, Any]:
    """A predefinição (materiais) com as proporções medidas; o recuo só muda se a medida tinha as duas chapas."""
    chaves = ["margem", "profundidade", "minimo", "pe"]
    if medida.get("dupla"):
        chaves += ["recuo_lado", "recuo_vertical"]
    return dict(bases.normalizar(valores), **{c: medida[c] for c in chaves})


# ---------------------------------------------------------------- proporção automática (medida nos SVG do usuário)
def _elipse(aneis: Sequence[Sequence[Ponto]]) -> bool:
    """O contorno é uma elipse (elipse convertida em curva)? Um anel só, todos os pontos sobre a elipse da caixa."""
    if len(aneis) != 1 or len(aneis[0]) < 12:
        return False
    xs, ys = [p[0] for p in aneis[0]], [p[1] for p in aneis[0]]
    rx, ry = (max(xs) - min(xs)) / 2.0, (max(ys) - min(ys)) / 2.0
    if rx <= 0 or ry <= 0:
        return False
    cx, cy = (max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0
    return all(abs(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 - 1.0) <= 0.08 for x, y in aneis[0])


def detectar_forma(folhas: Sequence[Objeto], aneis: Dict[int, Sequence[Sequence[Ponto]]]) -> str:
    """'redonda' se uma das peças LARGAS da base antiga (>= 70% da mais larga) é elipse ou curva em forma de elipse;
    senão 'reta'. `aneis`: {id: contorno achatado} das curvas."""
    maior = max([float(o.get("w") or 0.0) for o in folhas] or [0.0])
    for o in folhas:
        if float(o.get("w") or 0.0) >= 0.7 * maior > 0 and (
                o.get("tipo") == "Ellipse" or _elipse(aneis.get(int(o["id"])) or [])):
            return REDONDA
    return RETA


def pecas_do_pe(itens: Sequence[Objeto], fora: Collection[int]) -> List[Objeto]:
    """As peças do CORPO (>= 30% da altura do troféu) que chegam ao pé (os FAIXA_PE_MM de baixo)."""
    c = trofeu(itens, fora)
    corpo = [o for o in itens if int(o["id"]) not in fora and e_peca(o)
             and float(o["h"]) >= CORPO_MINIMO * (c[1] - c[3])]
    if not corpo:
        return []
    baixo = min(caixa(o)[3] for o in corpo)
    return [o for o in corpo if caixa(o)[3] <= baixo + FAIXA_PE_MM]


def medir_pe(aneis: Sequence[Sequence[Ponto]]) -> Optional[Tuple[float, float, float]]:
    """(esquerda, direita, y do pé): a largura do contorno nos FAIXA_PE_MM de baixo, a parte que encosta na base."""
    ys = [p[1] for a in aneis for p in a]
    if not ys:
        return None
    y0, xs = min(ys), []
    y1 = y0 + FAIXA_PE_MM
    for a in aneis:
        for (xa, ya), (xb, yb) in zip(a, list(a[1:]) + [a[0]]):
            if min(ya, yb) > y1:
                continue
            if abs(yb - ya) < 1e-9:
                xs += [xa, xb]
                continue
            for y in (min(ya, y1), min(yb, y1)):
                xs.append(xa + (xb - xa) * (y - ya) / (yb - ya))
    return (min(xs), max(xs), y0) if xs and max(xs) > min(xs) else None


def chapas_automaticas(centro: float, pe_y: float, largura_pe: float, largura_antiga: float, forma: str,
                       exata: Optional[Dict[str, Any]] = None, pe_3d: float = 0.0) -> List[Dict[str, Any]]:
    """As 2 chapas (3 mm atrás, 6 mm dentro) na proporção dos troféus prontos do usuário. `exata`/`pe_3d`: o que a
    página '3d' mediu (mm e %), que vale como está. Sem ela a base nunca é menor que o pé com folga."""
    redonda = forma == REDONDA
    if exata:
        largura, altura, pe = exata["largura"], exata["altura"], pe_3d / 100.0
    else:
        largura = max(largura_antiga * (FATOR_REDONDA if redonda else FATOR_RETA), largura_pe + 2 * FOLGA_PE_MM)
        altura, pe = max(largura * PROFUNDIDADE_RETA, bases.PADRAO["minimo"]), PE_REDONDA if redonda else PE_RETA
    if largura <= 0:
        raise ErroTroca("a base antiga não tem largura")
    recuo = RECUO_REDONDA_MM if redonda else RECUO_MM
    rx, ry = (exata or {}).get("recuo_x", recuo), (exata or {}).get("recuo_y", recuo)
    if redonda:
        altura, ry = largura, rx
        pe = PE_REDONDA
    topo = pe_y + altura * pe
    fora = (centro - largura / 2, topo, centro + largura / 2, topo - altura)
    dentro = (fora[0] + rx, fora[1] - ry, fora[2] - rx, fora[3] + ry)
    return [_chapa(cor, c, forma) for cor, c in (("#f58634", fora), ("#3e4095", dentro))]


def _chapa(cor: str, c: Caixa, forma: str) -> Dict[str, Any]:
    return {"cor": cor, "caixa": c, "forma": forma,
            "material": bases.ptm.MAPA_MATERIAIS[cor]["nome_material"]}


def arredondar(retas: Sequence[Dict[str, Any]], pe_y: float) -> List[Dict[str, Any]]:
    """As chapas de uma predefinição em círculos concêntricos: diâmetro = largura, pé a PE_REDONDA."""
    e, _, d, _ = retas[0]["caixa"]
    cx, r0 = (e + d) / 2.0, (d - e) / 2.0
    cy = pe_y + 2 * r0 * PE_REDONDA - r0
    saida = []
    for c in retas:
        r = (c["caixa"][2] - c["caixa"][0]) / 2.0
        saida.append(dict(c, caixa=(cx - r, cy + r, cx + r, cy - r), forma=REDONDA))
    return saida


def sobre_a_base(itens: Sequence[Objeto], fora: Collection[int], antiga: Caixa, pe_y: float) -> List[Objeto]:
    """Plaquinha, miniatura e textos que estavam na FRENTE da base antiga: centro dentro dela e abaixo do pé."""
    corpo = {int(o["id"]) for o in pecas_do_pe(itens, fora)}
    saida = []
    for o in itens:
        c = caixa(o)
        x, y = (c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0
        if int(o["id"]) not in fora and int(o["id"]) not in corpo and antiga[0] <= x <= antiga[2] \
                and antiga[3] <= y < pe_y:
            saida.append(o)
    return saida


def acompanhar(placa: Sequence[Objeto], antiga: Caixa, pe_y: float, novas: Sequence[Dict[str, Any]]) -> Ponto:
    """(dx, dy) do conjunto da plaquinha: a mesma posição relativa na frente (do pé para baixo) da base nova, sem sair
    da chapa de cima nem subir além do pé, quando cabe."""
    c = bases.caixa_envolvente([caixa(o) for o in placa])
    if c is None or pe_y <= antiga[3]:
        return 0.0, 0.0
    e, t, d, b = novas[-1]["caixa"]
    largura, altura = c[2] - c[0], c[1] - c[3]
    centro = (e + d) / 2.0
    x = centro + (c[0] + c[2] - antiga[0] - antiga[2]) / 2.0
    folga = (d - e - largura) / 2.0
    x = min(max(x, centro - folga), centro + folga) if folga > 0 else centro
    if novas[-1].get("forma") == REDONDA:            # no círculo, a parte de baixo é mais estreita que a plaquinha
        r, meia = (d - e) / 2.0, abs(x - centro) + largura / 2.0
        b = (t + b) / 2.0 - (max(0.0, r * r - meia * meia) ** 0.5 if meia < r else 0.0)
    y = pe_y - (pe_y - (c[1] + c[3]) / 2.0) / (pe_y - antiga[3]) * (pe_y - novas[0]["caixa"][3])
    menor, maior = b + altura / 2.0, pe_y - altura / 2.0
    y = min(max(y, menor), maior) if menor <= maior else (menor + maior) / 2.0
    return x - (c[0] + c[2]) / 2.0, y - (c[1] + c[3]) / 2.0


# ---------------------------------------------------------------- criar a base num desenho que não tem ('Fazer tudo')
MARGEM_CRIADA = 0.08         # a base criada passa isto da largura do corpo (a mesma 'margem' da predefinição padrão)
TOQUE_MM = 5.0               # peças a até isto formam um troféu só
MESMO_CHAO = 0.08            # da altura: partes que acabam até isto acima da mais baixa também apoiam na base
FOLGA_EFEITO = 0.10          # peça com efeito que passa disto para fora do resto não entra na medida
IMAGEM_GRANDE = 0.70       # da largura e da altura do desenho: PowerClip/bitmap que pode trazer a base desenhada


def _aparece(o: Objeto) -> bool:
    """Curva sem preenchimento e sem contorno (sobra invisível no layout) não conta para a medida."""
    return bool(o.get("quadro") or o.get("tipo") in ("Bitmap", "Group") or o.get("ft", "?") != "none"
                or float(o.get("ow") or 0.0) > 0)


def sobras_com_efeito(itens: Sequence[Objeto], com_efeito: Collection[int]) -> List[int]:
    """Peças com efeito que passam longe de todo o resto (sombra da base, sobra que nem aparece): a caixa delas engana
    a medida. Só vale se o resto é a maior parte do desenho."""
    firmes = [o for o in itens if int(o["id"]) not in com_efeito and _aparece(o)]
    tudo = bases.caixa_envolvente([caixa(o) for o in firmes])
    if tudo is None or 2 * len(firmes) < len(itens):
        return []
    fx, fy = FOLGA_EFEITO * (tudo[2] - tudo[0]), FOLGA_EFEITO * (tudo[1] - tudo[3])
    return [int(o["id"]) for o, c in ((o, caixa(o)) for o in itens) if int(o["id"]) in com_efeito
            and (c[0] < tudo[0] - fx or c[2] > tudo[2] + fx or c[1] > tudo[1] + fy or c[3] < tudo[3] - fy)]


def corpo_para_criar(itens: Sequence[Objeto], sombras: Collection[int] = ()) -> List[List[Objeto]]:
    """O corpo REAL de um desenho sem base, em partes: as peças que se tocam formam uma parte (um troféu montado) e só
    ficam as partes altas (fora plaquinha solta e amostra). Texto, sombra e peça invisível não contam. PowerClip e
    bitmap contam: a base nunca passa por cima de um adesivo do corpo."""
    uteis = [o for o in itens if int(o["id"]) not in sombras and o.get("tipo") != "Text" and _aparece(o)]
    tudo = bases.caixa_envolvente([caixa(o) for o in uteis])
    if tudo is None:
        raise ErroTroca("não achei as peças do troféu para pôr a base (só há texto)")
    partes: List[Tuple[Caixa, List[Objeto]]] = []
    for o in uteis:
        c, dentro = caixa(o), [o]
        while True:                                          # cresce: a caixa nova pode alcançar outra parte
            juntar = next((p for p in partes if c[0] <= p[0][2] + TOQUE_MM and p[0][0] <= c[2] + TOQUE_MM
                           and c[3] <= p[0][1] + TOQUE_MM and p[0][3] <= c[1] + TOQUE_MM), None)
            if juntar is None:
                break
            partes.remove(juntar)
            c, dentro = bases.caixa_envolvente([c, juntar[0]]), dentro + juntar[1]
        partes.append((c, dentro))
    maior = max(c[1] - c[3] for c, _ in partes)
    return [p for c, p in partes if c[1] - c[3] >= ALTURA_DE_TROFEU * maior]


def chapas_criadas(corpo: Caixa, pe: Tuple[float, float, float], forma: str = RETA) -> List[Dict[str, Any]]:
    """A Automática 3+6 mm no pé: centrada no pé, da largura do corpo com margem e nunca mais estreita que o pé com
    folga. `pe` = (esquerda, direita, y) do `medir_pe`."""
    largura = (corpo[2] - corpo[0]) * (1 + MARGEM_CRIADA)
    fator = FATOR_REDONDA if forma == REDONDA else FATOR_RETA
    return chapas_automaticas((pe[0] + pe[1]) / 2.0, pe[2], pe[1] - pe[0], largura / fator, forma)


def pode_ja_ter_base(itens: Sequence[Objeto], folhas: Sequence[Objeto]) -> bool:
    """Sinal de que o desenho já traz uma base que não se separa: foto/PowerClip cobrindo quase tudo (`folhas` = também
    as de dentro dos grupos) ou uma peça larga e baixa que a regra não reconheceu."""
    tudo = bases.caixa_envolvente([caixa(o) for o in itens])
    if tudo is None:
        return False
    largura, altura = tudo[2] - tudo[0], tudo[1] - tudo[3]
    if any((o.get("quadro") or o.get("tipo") == "Bitmap") and float(o["w"]) >= IMAGEM_GRANDE * largura
           and float(o["h"]) >= IMAGEM_GRANDE * altura for o in folhas):
        return True
    return any(o.get("tipo") != "Text" and float(o["w"]) >= LARGURA_MINIMA * largura
               and caixa(o)[1] <= tudo[3] + TOPO_MAXIMO * altura for o in itens)


def separar(itens: Sequence[Objeto], ids: Collection[int]) -> Tuple[List[Objeto], List[Objeto]]:
    """(os que saem, os que ficam), na ordem."""
    return [o for o in itens if int(o["id"]) in ids], [o for o in itens if int(o["id"]) not in ids]
