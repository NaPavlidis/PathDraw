"""Regras puras (sem COM) das duas funções de acabamento:

1. Organizar adesivo/gravação: agrupa os objetos em PILHAS (um em cima/dentro do outro); cada pilha vira
   UM bitmap em PowerClip dentro de uma cópia do objeto de baixo (a base).
2. Pronto para o SVG do PathToMesh: PowerClip = contorno magenta; os demais ganham contorno branco se não
   tiverem e preenchimento preto se não tiverem (cores existentes ficam). As regras antigas (fundo por
   tamanho, gradiente) ficam como opção desligada (`regra_fundo`).

O PathToMesh decide o material pela cor do CONTORNO (stroke), exata (sem diferença de maiúsculas):
os valores abaixo são os da tabela MAPA_MATERIAIS dele (nucleo.py do PathToMesh; só leitura).
Coordenadas do Corel: y para cima. Caixa = (esquerda, topo, direita, base).
"""
from __future__ import annotations

import colorsys
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

from nesting.geometria import ponto_dentro, _ponto_interno
from vendor.pathtomesh import infos_svg as ptm

Cor = Tuple[int, int, int]

# ------------------------------------------------------------------ cores do PathToMesh
HEX_ADESIVO = "#ec268f"       # magenta: ADESIVO / Adesivo_Padrao (contorno do adesivo/gravação)
HEX_ACRILICO = "#ed3237"      # vermelho: ACRILICO / acrilico_padrão
HEX_MDF_3 = "#fefefe"         # branco: MDF_3mm
HEX_MDF_6 = "#e6e7e8"         # 10% preto: MDF_6mm
HEX_ACRILICO_DOURADO = "#d2ae6d"   # ACRILICO / Acrilico_Dourado
HEX_ACRILICO_TRANSPARENTE = "#fff212"   # ACRILICO / Acrilico_transparente: peça com transparência
HEX_PRETO_COREL = "#373435"     # o contorno preto padrão do Corel
TEXTO_TRANSPARENTE ="transparente: contorno de acrílico transparente %s" % HEX_ACRILICO_TRANSPARENTE
TEXTO_SEM_TRANSPARENCIA = "não consegui ler a transparência: tratada como opaca"

LIMITE_MDF_6_PADRAO = 320.0   # mm: maior lado acima disso = MDF 6 mm
DPI_PADRAO = 300
DPI_MIN, DPI_MAX = 72, 1200
MODOS_COR = ("auto", "cmyk", "rgb")
LARGURA_CONTORNO_MM = 0.1     # espessura do contorno colorido (o PathToMesh só precisa que exista)
TOLERANCIA_POSICAO_MM = 0.3   # quanto o resultado pode diferir da posição original (conferência)
TOLERANCIA_SOBREPOSICAO_MM = 0.01    # invadir menos que isso (ou só encostar) não junta duas pilhas
MARCA_ADESIVO = "PathDraw adesivo"   # nome do objeto criado pela função 1 (a função 2 o reconhece)


class ErroAcabamento(ValueError):
    pass


def hex_para_rgb(texto: str) -> Cor:
    t = texto.strip().lstrip("#").lower()
    if len(t) == 3:
        t = "".join(c * 2 for c in t)
    if len(t) != 6:
        raise ErroAcabamento("cor inválida: %r" % texto)
    return int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)


def rgb_para_hex(rgb: Sequence[int]) -> str:
    return "#%02x%02x%02x" % tuple(int(round(max(0, min(255, c)))) for c in rgb)


# ------------------------------------------------------------------ opções
def ler_dpi(valor: Any) -> int:
    try:
        n = float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise ErroAcabamento("Resolução: use um número (dpi), ex.: 300.")
    if n != int(n) or not DPI_MIN <= n <= DPI_MAX:
        raise ErroAcabamento("Resolução: use um número inteiro de %d a %d dpi." % (DPI_MIN, DPI_MAX))
    return int(n)


def ler_limite_mdf6(valor: Any) -> float:
    try:
        n = float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise ErroAcabamento("Limite do MDF 6 mm: use um número em mm, ex.: 320.")
    if not 1.0 <= n <= 20000.0:
        raise ErroAcabamento("Limite do MDF 6 mm: use um valor de 1 a 20000 mm.")
    return n


def ler_modo_cor(valor: Any) -> str:
    t = str(valor or "auto").strip().lower()
    if t not in MODOS_COR:
        raise ErroAcabamento("Modo de cor do bitmap: use auto, cmyk ou rgb.")
    return t


# ------------------------------------------------------------------ cor de um gradiente
def cor_media_gradiente(paradas: Sequence[Tuple[float, Cor]]) -> Cor:
    """Cor média (RGB) de um gradiente linear: as paradas (posição 0-100, cor RGB) ligadas em reta e
    integradas ao longo da posição (cada trecho vale pelo seu comprimento). Uma parada só = a cor dela.
    Aproximação para gradiente linear; radial/cônico usa a mesma média das paradas (avisado no relatório)."""
    if not paradas:
        raise ErroAcabamento("gradiente sem cores")
    ps = sorted(((float(p), tuple(c)) for p, c in paradas), key=lambda x: x[0])
    if ps[0][0] > 0:
        ps.insert(0, (0.0, ps[0][1]))
    if ps[-1][0] < 100:
        ps.append((100.0, ps[-1][1]))
    total = ps[-1][0] - ps[0][0]
    if total <= 0:
        return tuple(int(round(v)) for v in ps[0][1])        # type: ignore[return-value]
    acum = [0.0, 0.0, 0.0]
    for (p0, c0), (p1, c1) in zip(ps, ps[1:]):
        d = p1 - p0
        for k in range(3):
            acum[k] += d * (c0[k] + c1[k]) / 2.0
    return tuple(int(round(a / total)) for a in acum)        # type: ignore[return-value]


# ------------------------------------------------------------------ gradiente vira acrílico chapado
# "Dourada/amarelada" = a cor MÉDIA do gradiente em HSV: matiz de 35 a 65 graus (do ocre ao amarelo puro;
# laranja e verde-limão ficam de fora), saturação >= 0,25 (bege claro, cinza e branco não) e brilho >= 0,35
# (marrom-escuro e preto não).
MATIZ_DOURADO = (35.0, 65.0)
SATURACAO_MIN_DOURADO = 0.25
BRILHO_MIN_DOURADO = 0.35
# contorno que já é destes materiais (acrílicos, resina e bases) fica; o preenchimento é achatado mesmo assim
CONTORNOS_MANTIDOS_NO_GRADIENTE = (HEX_ACRILICO, "#fff212", HEX_ACRILICO_DOURADO, "#9d98ca", "#00a859",
                                   "#f58634", "#3e4095", "#f7adaf", "#84716b")


def media_dourada(rgb: Sequence[int]) -> bool:
    matiz, sat, brilho = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb))
    return (MATIZ_DOURADO[0] <= matiz * 360.0 <= MATIZ_DOURADO[1] and sat >= SATURACAO_MIN_DOURADO
            and brilho >= BRILHO_MIN_DOURADO)


def contorno_do_transparente(atual: str = "") -> Optional[str]:
    """Peça com transparência (os dois motores e a sugestão de materiais): devolve '#fff212' se ela não tem
    contorno, se o contorno não é de material conhecido, é o branco de MDF 3 mm (o que o PathDraw punha) ou o
    preto padrão do Corel (#373435, "PLOTTER" na tabela, que ninguém escolheu);
    None = fica como está (adesivo ou outro material escolhido)."""
    atual = (atual or "").lower()
    if atual != HEX_ADESIVO and (atual in (HEX_MDF_3, HEX_PRETO_COREL) or atual not in ptm.MAPA_MATERIAIS):
        return HEX_ACRILICO_TRANSPARENTE
    return None


def aviso_transparente(atual: str) -> str:
    """Aviso da peça transparente que fica com contorno de MDF (6, 9 mm...) ou de base ('' = nada a avisar)."""
    atual = (atual or "").lower()
    mat = ptm.MAPA_MATERIAIS.get(atual)
    if atual == HEX_MDF_3 or not mat or mat["tipo"] not in ("MDF", "BASE"):
        return ""
    return "ATENÇÃO: peça transparente com contorno de %s (%s): mantido, confira" % (mat["nome_material"], atual)


def contorno_do_gradiente(media: Sequence[int], atual: str = "", transparente: bool = False) -> Optional[str]:
    """O contorno de uma peça com gradiente. `atual`: o contorno '#rrggbb' que ela tem ('' = nenhum).
    None = é adesivo (contorno magenta): o gradiente é arte, não se mexe em nada. Qualquer outro contorno
    que não esteja em CONTORNOS_MANTIDOS_NO_GRADIENTE (MDF, plotter, o preto padrão do Corel #373435, o
    branco que o botão SVG põe) é trocado por acrílico dourado ou padrão, conforme a cor média.
    Peça `transparente`: vale `contorno_do_transparente` (acrílico transparente, ou o material que ela já tem)."""
    atual = (atual or "").lower()
    if atual == HEX_ADESIVO:
        return None
    if transparente:
        return contorno_do_transparente(atual) or atual
    if atual in CONTORNOS_MANTIDOS_NO_GRADIENTE:
        return atual
    return HEX_ACRILICO_DOURADO if media_dourada(media) else HEX_ACRILICO


# ------------------------------------------------------------------ cor da peça de fundo
@dataclass
class Acabamento:
    material: str           # 'MDF 3 mm' | 'MDF 6 mm' | 'acrílico'
    preenchimento: Cor      # RGB do preenchimento
    contorno: Cor           # RGB do contorno (é ele que o PathToMesh lê)
    texto: str              # descrição para o relatório


def maior_lado(largura: float, altura: float) -> float:
    return max(float(largura), float(altura))


def regra_fundo(largura: float, altura: float, tipo_fill: str, limite: float = LIMITE_MDF_6_PADRAO,
                cor_gradiente: Optional[Cor] = None) -> Optional[Acabamento]:
    """A regra do usuário para a peça de fundo. tipo_fill: 'uniforme' | 'gradiente' | outro.
    - gradiente: preenchimento sólido (cor média) + contorno VERMELHO (acrílico);
    - cor uniforme: maior lado > limite = 10% preto (MDF 6 mm), senão branco (MDF 3 mm); como o
      PathToMesh lê o contorno, o contorno recebe a mesma cor do material;
    - qualquer outro caso: None (não tratado, o usuário ajusta à mão)."""
    lado = maior_lado(largura, altura)
    if tipo_fill == "gradiente":
        if cor_gradiente is None:
            return None
        return Acabamento("acrílico", cor_gradiente, hex_para_rgb(HEX_ACRILICO),
                          "gradiente virou cor chapada %s (média) com contorno vermelho %s (acrílico)"
                          % (rgb_para_hex(cor_gradiente), HEX_ACRILICO))
    if tipo_fill == "uniforme":
        if lado > limite:
            c = hex_para_rgb(HEX_MDF_6)
            return Acabamento("MDF 6 mm", c, c, "maior lado %.1f mm > %g mm: 10%% preto %s (MDF 6 mm)"
                              % (lado, limite, HEX_MDF_6))
        c = hex_para_rgb(HEX_MDF_3)
        return Acabamento("MDF 3 mm", c, c, "maior lado %.1f mm <= %g mm: branco %s (MDF 3 mm)"
                          % (lado, limite, HEX_MDF_3))
    return None


# ------------------------------------------------------------------ contorno externo
def aneis_externos(aneis: Sequence[Sequence[Tuple[float, float]]]) -> List[int]:
    """Índices dos anéis que NÃO estão dentro de outro anel: a silhueta externa (furos, e o que está
    dentro de furos, ficam de fora). Um anel dentro de outro conta como interno."""
    n = len(aneis)
    pontos = [_ponto_interno(a) if len(a) >= 3 else None for a in aneis]
    saida = []
    for i in range(n):
        if pontos[i] is None:
            continue
        dentro = any(j != i and len(aneis[j]) >= 3 and ponto_dentro(pontos[i], aneis[j]) for j in range(n))
        if not dentro:
            saida.append(i)
    return saida


# ------------------------------------------------------------------ pilhas (objetos um em cima do outro)
Caixa = Tuple[float, float, float, float]
Anel = Sequence[Tuple[float, float]]


def caixas_se_cruzam(a: Caixa, b: Caixa, tol: float = 1e-6) -> bool:
    """As duas caixas (esq, topo, dir, base) têm área em comum? Só encostar na borda não conta."""
    return (min(a[2], b[2]) - max(a[0], b[0]) > tol) and (min(a[1], b[1]) - max(a[3], b[3]) > tol)


def agrupar_pilhas(caixas: Sequence[Caixa], tol: float = TOLERANCIA_SOBREPOSICAO_MM) -> List[List[int]]:
    """Agrupa os objetos em pilhas SÓ pelas caixas (retângulos): quem se sobrepõe (direta ou por um
    terceiro) fica na mesma pilha. A forma/contorno dos objetos nunca é lida.
    Devolve listas de índices (pilhas na ordem do primeiro objeto de cada uma; índices em ordem crescente).
    Sobrepor = área em comum maior que `tol` mm nos dois eixos (só encostar, ou invadir menos que `tol`,
    não funde as pilhas).
    Varredura pela borda esquerda: só compara caixas vizinhas em x (rápido para centenas de objetos)."""
    n = len(caixas)
    pai = list(range(n))

    def raiz(i: int) -> int:
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    ordem = sorted(range(n), key=lambda i: caixas[i][0])
    for a, i in enumerate(ordem):
        limite = caixas[i][2] - tol            # quem começa além disso não invade mais que tol
        for b in range(a + 1, n):
            j = ordem[b]
            if caixas[j][0] >= limite:
                break
            if raiz(i) == raiz(j) or not caixas_se_cruzam(caixas[i], caixas[j], tol):
                continue
            ri, rj = raiz(i), raiz(j)
            pai[max(ri, rj)] = min(ri, rj)
    grupos: dict = {}
    for i in range(n):
        grupos.setdefault(raiz(i), []).append(i)
    return sorted(grupos.values(), key=lambda g: g[0])


def montar_lista_apos_separar(selecao: Sequence, antes: Sequence, depois: Sequence,
                              gerados: Sequence = ()) -> list:
    """Identificadores a processar depois de separar os efeitos Contorno: os da seleção que continuam na
    página, mais TODOS os que não existiam antes e os `gerados` informados pelo efeito (mesmo que não
    estivessem selecionados). `antes`/`depois`: os identificadores de nível mais alto da página."""
    existentes, velhos, do_efeito = set(depois), set(antes), set(gerados)
    saida = [s for s in selecao if s in existentes]
    ja = set(saida)
    return saida + [s for s in depois if (s not in velhos or s in do_efeito) and s not in ja]


def uniao_caixas(caixas: Sequence[Caixa]) -> Caixa:
    return (min(c[0] for c in caixas), max(c[1] for c in caixas), max(c[2] for c in caixas), min(c[3] for c in caixas))


# ------------------------------------------------------------------ regras do SVG (padrão)
HEX_CONTORNO_PADRAO = HEX_MDF_3     # contorno que faltava: branco que o PathToMesh entende (MDF 3 mm)
HEX_PREENCHIMENTO_PADRAO = "#000000"  # preenchimento que faltava: preto


def decidir_svg(powerclip: bool, tem_contorno: bool, tem_preenchimento: bool) -> dict:
    """Regra nova do SVG. Devolve {'contorno': rgb|None, 'preenchimento': rgb|None} = o que PÔR (None = não mexer).
    - PowerClip: só o contorno vira MAGENTA (preenchimento e conteúdo ficam como estão);
    - os demais: sem contorno -> branco; sem preenchimento -> preto; o que já existe não muda."""
    if powerclip:
        return {"contorno": hex_para_rgb(HEX_ADESIVO), "preenchimento": None}
    return {"contorno": None if tem_contorno else hex_para_rgb(HEX_CONTORNO_PADRAO),
            "preenchimento": None if tem_preenchimento else hex_para_rgb(HEX_PREENCHIMENTO_PADRAO)}


# ------------------------------------------------------------------ posição


def centro(caixa: Caixa) -> Tuple[float, float]:
    esq, topo, dir_, base = caixa
    return (esq + dir_) / 2.0, (topo + base) / 2.0


def delta_centralizar(original: Caixa, nova: Caixa) -> Tuple[float, float]:
    """(dx, dy) para mover a caixa nova até o MESMO centro da original (coordenadas do Corel)."""
    (ox, oy), (nx, ny) = centro(original), centro(nova)
    return ox - nx, oy - ny


def posicao_igual(original: Caixa, final: Caixa, tol: float = TOLERANCIA_POSICAO_MM) -> bool:
    """O resultado está no mesmo lugar? Mesmo centro e tamanho parecido (dentro de tol mm)."""
    (ox, oy), (fx, fy) = centro(original), centro(final)
    if abs(ox - fx) > tol or abs(oy - fy) > tol:
        return False
    ow, oh = original[2] - original[0], original[1] - original[3]
    fw, fh = final[2] - final[0], final[1] - final[3]
    return abs(ow - fw) <= 2 * tol + 1e-9 and abs(oh - fh) <= 2 * tol + 1e-9


def nome_peca(forma_nome: str, indice: int) -> str:
    """Como a peça aparece nos relatórios: o nome do objeto ou 'N' (a posição na seleção, de 1)."""
    return "%d (%s)" % (indice + 1, forma_nome) if forma_nome else str(indice + 1)


# ------------------------------------------------------------------ SVG com "Transformar em adesivo"
TOLERANCIA_DENTRO_MM = 0.2     # folga para "está dentro do contorno": o mesmo erro com que as curvas são achatadas
PASSO_AMOSTRA_MM = 1.0         # as bordas do objeto são amostradas a cada tanto (mais os vértices)
MAX_AMOSTRAS = 4000            # teto de pontos testados por objeto (curvas enormes)


def _dist_segmento(p: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return ((p[0] - a[0] - t * dx) ** 2 + (p[1] - a[1] - t * dy) ** 2) ** 0.5


def _dist_anel(p: Tuple[float, float], anel: Anel) -> float:
    n = len(anel)
    return min(_dist_segmento(p, anel[i], anel[(i + 1) % n]) for i in range(n)) if n else float("inf")


def ponto_no_adesivo(p: Tuple[float, float], poligonos: Sequence, tol: float = TOLERANCIA_DENTRO_MM) -> bool:
    """O ponto está dentro do contorno do adesivo (polígonos com furos: [(externo, [furos])])? Fora por
    até `tol` mm, ou sobre a borda, ainda conta como dentro; dentro de um furo (a parte vazada) não."""
    for externo, furos in poligonos:
        if ponto_dentro(p, externo) or _dist_anel(p, externo) <= tol:
            em_furo = any(ponto_dentro(p, f) and _dist_anel(p, f) > tol for f in furos)
            if not em_furo:
                return True
    return False


def amostras_do_contorno(aneis: Sequence[Anel], passo: float = PASSO_AMOSTRA_MM) -> List[Tuple[float, float]]:
    """Vértices e pontos a cada `passo` mm ao longo dos lados (no máximo MAX_AMOSTRAS, espaçados)."""
    total = sum(len(a) for a in aneis)
    comp = sum(((a[(i + 1) % len(a)][0] - a[i][0]) ** 2 + (a[(i + 1) % len(a)][1] - a[i][1]) ** 2) ** 0.5
               for a in aneis for i in range(len(a)))
    passo = max(passo, comp / max(1, MAX_AMOSTRAS - total))
    saida: List[Tuple[float, float]] = []
    for a in aneis:
        n = len(a)
        for i in range(n):
            (x1, y1), (x2, y2) = a[i], a[(i + 1) % n]
            saida.append((x1, y1))
            partes = int(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 // passo)
            for k in range(1, partes + 1):
                t = k / (partes + 1)
                saida.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    return saida


def caixa_se_retangulo(poligonos: Sequence, tol: float = 1e-3) -> Optional[Caixa]:
    """Se o contorno do recipiente é UM retângulo alinhado aos eixos (sem furos), devolve a caixa dele
    (esq, topo, dir, base); senão None. Serve de atalho: objeto com caixa dentro dela está dentro do adesivo
    sem precisar ler a curva do objeto."""
    if len(poligonos) != 1 or poligonos[0][1]:
        return None
    anel = list(poligonos[0][0])
    if len(anel) == 5 and anel[0] == anel[-1]:
        anel = anel[:-1]
    if len(anel) != 4:
        return None
    xs, ys = [p[0] for p in anel], [p[1] for p in anel]
    esq, dir_, base, topo = min(xs), max(xs), min(ys), max(ys)
    for x, y in anel:                                  # cada vértice num canto da caixa
        if min(abs(x - esq), abs(x - dir_)) > tol or min(abs(y - base), abs(y - topo)) > tol:
            return None
    if len({(round((x - esq) / max(dir_ - esq, tol)), round((y - base) / max(topo - base, tol))) for x, y in anel}) != 4:
        return None
    return esq, topo, dir_, base


def caixa_dentro(interna: Caixa, externa: Caixa) -> bool:
    """A caixa interna cabe inteira na externa (sem folga)."""
    return (interna[0] >= externa[0] and interna[2] <= externa[2]
            and interna[1] <= externa[1] and interna[3] >= externa[3])


def objeto_dentro_do_adesivo(caixa_obj: Caixa, caixa_rec: Caixa, aneis_obj: Sequence[Anel],
                             poligonos_rec: Sequence, tol: float = TOLERANCIA_DENTRO_MM) -> Tuple[bool, str]:
    """O objeto está TODO dentro do contorno do adesivo (o recipiente do PowerClip)? Devolve (sim, motivo).
    1) pela caixa: se ela passa do retângulo do recipiente (mais `tol`), já está parcialmente fora;
    2) sem geometria legível (aneis_obj ou poligonos_rec vazios), só vale a caixa (retângulo contra
       retângulo) e o motivo avisa disso;
    3) com geometria: todos os vértices e pontos a cada 1 mm das bordas do objeto têm de cair dentro do
       contorno do recipiente (com folga `tol`; furos do recipiente contam como fora). Coordenadas: todas no
       mesmo sistema (o da ponte: y para cima)."""
    if (caixa_obj[0] < caixa_rec[0] - tol or caixa_obj[2] > caixa_rec[2] + tol
            or caixa_obj[1] > caixa_rec[1] + tol or caixa_obj[3] < caixa_rec[3] - tol):
        return False, "passa do retângulo do adesivo"
    if not aneis_obj or not poligonos_rec:
        return True, "dentro (só pelo retângulo: a forma não pôde ser lida)"
    for p in amostras_do_contorno(aneis_obj):
        if not ponto_no_adesivo(p, poligonos_rec, tol):
            return False, "passa do contorno do adesivo"
    return True, "dentro do contorno"


__all__ = ["TOLERANCIA_DENTRO_MM", "ponto_no_adesivo", "amostras_do_contorno", "objeto_dentro_do_adesivo",
           "HEX_ADESIVO", "HEX_ACRILICO", "HEX_MDF_3", "HEX_MDF_6", "LIMITE_MDF_6_PADRAO", "DPI_PADRAO",
           "MODOS_COR", "LARGURA_CONTORNO_MM", "MARCA_ADESIVO", "ErroAcabamento", "Acabamento",
           "hex_para_rgb", "rgb_para_hex", "ler_dpi", "ler_limite_mdf6", "ler_modo_cor",
           "cor_media_gradiente", "regra_fundo", "maior_lado", "aneis_externos", "delta_centralizar",
           "posicao_igual", "centro", "nome_peca", "TOLERANCIA_POSICAO_MM", "agrupar_pilhas",
           "caixas_se_cruzam", "uniao_caixas", "decidir_svg", "HEX_CONTORNO_PADRAO",
           "HEX_PREENCHIMENTO_PADRAO", "TOLERANCIA_SOBREPOSICAO_MM"]
