"""Ponte COM fina das duas funções de acabamento (a lógica pura está em nesting/acabamento.py):

1. organizar_adesivo: agrupa os objetos em PILHAS (um em cima/dentro do outro; objetos separados formam
   pilhas separadas). Em cada pilha: copia a peça de BAIXO (a base, só a forma, no mesmo lugar), converte
   TODOS os objetos da pilha num só bitmap (fundo transparente) e põe esse bitmap em PowerClip dentro da
   cópia da base, sem deslocar nada. Resultado: um objeto por pilha. Os originais só são apagados depois
   de o resultado ser conferido; se algo falhar, o original fica intacto e o que foi criado é apagado.
2. preparar_svg: cores do PathToMesh. PowerClip: só o contorno vira MAGENTA. Os demais: sem contorno ->
   contorno branco; sem preenchimento -> preenchimento preto; cores que já existem não mudam. As regras
   antigas (fundo por tamanho, gradiente) ficam disponíveis como opção desligada (`regras_antigas`).

Tudo dentro de um BeginCommandGroup/EndCommandGroup (um Ctrl+Z desfaz). Chamar dentro de
PonteCorel.em_milimetros(). Os números das enumerações do Corel são lidos de win32com.client.constants
quando existem; os padrões abaixo são a reserva (a confirmar no Windows).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from corel import CDR_GRUPO, _filhos_do_grupo, _itens, _tentar, ler_contorno_forma, nome_forma
from nesting import acabamento as ac

NOME_DESFAZER_ADESIVO = "PathDraw: organizar adesivo"
NOME_DESFAZER_SVG = "PathDraw: pronto para SVG"

# reserva das enumerações do Corel (a confirmar no Windows; as constantes do win32com têm prioridade)
PADROES_ENUM = {
    "cdrCMYKColorImage": 5, "cdrRGBColorImage": 4, "cdrNormalAntiAliasing": 1,
    "cdrBitmapShape": 5, "cdrNoFill": 0, "cdrUniformFill": 1, "cdrFountainFill": 2,
    "cdrOutline": 1, "cdrNoOutline": 0, "cdrTriggerNone": 0,
}

# Na coleção Shapes da página, o item 1 é o objeto de CIMA (a confirmar no Windows; se for o contrário,
# troque para False: só isso muda a escolha da base).
PRIMEIRO_ITEM_E_O_TOPO = True

NOMES_TIPO = {1: "Retângulo", 2: "Elipse", 3: "Curva", 4: "Polígono", 5: "Bitmap", 6: "Texto", 7: "Grupo"}

Log = Callable[[str], None]


class ErroPeca(RuntimeError):
    """Falha numa peça/pilha: o original fica intacto."""


def _enum(nome: str) -> int:
    try:
        from win32com.client import constants
        return int(getattr(constants, nome))
    except Exception:
        return PADROES_ENUM[nome]


def _caixa(forma: Any) -> ac.Caixa:
    """(esquerda, topo, direita, base) em mm, y para cima (o documento deve estar em mm)."""
    esq, topo = float(forma.LeftX), float(forma.TopY)
    return esq, topo, esq + float(forma.SizeWidth), topo - float(forma.SizeHeight)


def _apagar(formas: List[Any]) -> None:
    for s in formas:
        _tentar(lambda s=s: s.Delete())


def _sid(forma: Any) -> Any:
    return _tentar(lambda: int(forma.StaticID), id(forma))


def _e_powerclip(forma: Any) -> bool:
    return _tentar(lambda: forma.PowerClip) is not None


# ------------------------------------------------------------------ função 1: adesivo
def modo_cor_documento(doc: Any, modo: str, log: Log) -> str:
    """'cmyk' ou 'rgb': o pedido, ou (auto) o do documento; se não der para ler, CMYK (com aviso)."""
    if modo in ("cmyk", "rgb"):
        return modo
    for nome in ("ColorMode", "PrimaryColorMode", "ColorSpace"):
        v = _tentar(lambda nome=nome: str(getattr(doc, nome)).lower())
        if v and "rgb" in v:
            return "rgb"
        if v and "cmyk" in v:
            return "cmyk"
    log("Aviso: o modo de cor do documento não pôde ser lido; o bitmap sai em CMYK "
        "(use o modo de cor 'rgb' se o documento for RGB).")
    return "cmyk"


def _aneis_externos_forma(forma: Any) -> Optional[List[Any]]:
    """Os anéis externos (forma) do objeto, para o teste de sobreposição; None se não deu para ler."""
    try:
        poligonos, _, _, achou = ler_contorno_forma(forma)
    except Exception:
        return None
    if not achou or not poligonos:
        return None
    return [p[0] for p in poligonos]


def _ordem_de_baixo_para_cima(ponte: Any, formas: List[Any], reg: Log) -> List[Any]:
    """As formas na ordem de empilhamento, da de BAIXO para a de CIMA (lida da coleção Shapes da página).
    Quem não for achado lá mantém a ordem da seleção, depois dos achados."""
    pos: Dict[Any, int] = {}
    colecao = _tentar(lambda: _itens(ponte.pagina.Shapes), []) or []
    n = len(colecao)
    for k, s in enumerate(colecao):
        pos[_sid(s)] = (n - k) if PRIMEIRO_ITEM_E_O_TOPO else (k + 1)    # 1 = a de baixo
    achadas = [f for f in formas if _sid(f) in pos]
    if len(achadas) < len(formas):
        reg("Aviso: a ordem de empilhamento de %d objeto(s) não pôde ser lida; vale a ordem da seleção." % (
            len(formas) - len(achadas)))
    return sorted(achadas, key=lambda f: pos[_sid(f)]) + [f for f in formas if _sid(f) not in pos]


def _forma_unica(copia: Any, criados: List[Any], log: Log, rotulo: str) -> Any:
    """A cópia da base como UM objeto (o recipiente do PowerClip). Grupo: as partes são soldadas."""
    if _tentar(lambda: int(copia.Type)) != CDR_GRUPO:
        return copia
    folhas = _itens(copia.UngroupAll())
    criados.extend(folhas)
    res = folhas[0]
    for outra in folhas[1:]:
        novo = outra.Weld(res, False, False)
        if novo is None:
            raise ErroPeca("não consegui unir (soldar) as partes da base")
        criados.append(novo)
        res = novo
    log("Aviso: %s: a base é um grupo; a cópia dela virou uma forma só (partes soldadas)." % rotulo)
    return res


def _agrupar(ponte: Any, copias: List[Any], originais: List[Any]) -> Any:
    """Agrupa as cópias num objeto só. CreateShapeRange é do objeto Application (NÃO do Document/Page).
    Se ele não existir/falhar, usa a seleção: seleciona só as cópias e agrupa ActiveSelectionRange;
    no fim restaura a seleção de antes."""
    app, doc = ponte.app, ponte.doc
    try:
        faixa = app.CreateShapeRange()
        for c in copias:
            faixa.Add(c)
        return faixa.Group()
    except Exception:
        pass
    antes = _tentar(lambda: _itens(app.ActiveSelectionRange), None)
    if antes is None:
        antes = _tentar(lambda: _itens(doc.SelectionRange), []) or []
    try:
        _tentar(lambda: doc.ClearSelection())
        for c in copias:
            c.AddToSelection()
        return app.ActiveSelectionRange.Group()
    finally:
        _tentar(lambda: doc.ClearSelection())
        for s in antes:
            _tentar(lambda s=s: s.AddToSelection())


def descrever_forma(forma: Any) -> str:
    """'Nome' (ou o tipo, se não tiver nome) + posição e tamanho em mm: 'Curva @ 10.0,50.0 20.0x30.0'."""
    nome = nome_forma(forma)
    if not nome:
        tipo = _tentar(lambda: int(forma.Type))
        nome = NOMES_TIPO.get(tipo, "objeto")
    try:
        x, y = float(forma.LeftX), float(forma.TopY)
    except Exception:
        try:
            x, y = float(forma.PositionX), float(forma.PositionY)
        except Exception:
            return nome
    tam = _tentar(lambda: " %.1fx%.1f" % (float(forma.SizeWidth), float(forma.SizeHeight)), "") or ""
    return "%s @ %.1f,%.1f%s" % (nome, x, y, tam)


def _uma_pilha(ponte: Any, pilha: List[Any], dpi: int, modo: str, log: Log, rotulo: str) -> str:
    """`pilha` vem da de BAIXO (a base) para a de CIMA."""
    doc = ponte.doc
    base = pilha[0]
    caixa_pilha = ac.uniao_caixas([_caixa(f) for f in pilha])
    caixa_base = _caixa(base)
    criados: List[Any] = []
    try:
        # (a) a cópia da base: só a forma, no mesmo lugar (recipiente do PowerClip)
        copia_base = base.Duplicate(0, 0)
        criados.append(copia_base)
        recipiente = _forma_unica(copia_base, criados, log, rotulo)
        # (b) cópias de TODOS os objetos da pilha (da base ao topo, para manter a ordem) viram UM bitmap
        copias = []
        for f in pilha:
            c = f.Duplicate(0, 0)
            criados.append(c)
            copias.append(c)
            # a cópia vai para a frente, uma a uma, da base ao topo: a ordem do grupo fica igual à da pilha
            # (não dependemos de onde o Duplicate põe a cópia)
            _tentar(lambda c=c: c.OrderToFront())
        if len(copias) > 1:
            alvo = _agrupar(ponte, copias, pilha)
            criados.append(alvo)
        else:
            alvo = copias[0]
        tipo = _enum("cdrCMYKColorImage" if modo == "cmyk" else "cdrRGBColorImage")
        bmp = alvo.ConvertToBitmapEx(tipo, False, True, dpi, _enum("cdrNormalAntiAliasing"), False, False, 100)
        bmp = bmp if bmp is not None else alvo
        criados.append(bmp)
        dx, dy = ac.delta_centralizar(caixa_pilha, _caixa(bmp))
        if abs(dx) > 1e-4 or abs(dy) > 1e-4:
            bmp.Move(dx, dy)
        # (c) o bitmap em PowerClip dentro da cópia da base
        bmp.AddToPowerClip(recipiente, _enum("cdrTriggerNone"))
        final = _caixa(recipiente)
        if not ac.posicao_igual(caixa_base, final):
            raise ErroPeca("o resultado ficou fora da posição original (%s -> %s)" % (
                tuple(round(v, 2) for v in caixa_base), tuple(round(v, 2) for v in final)))
        recipiente.Name = ac.MARCA_ADESIVO
    except Exception:
        _apagar(list(reversed(criados)))
        raise
    # resultado conferido: agora sim os originais saem e o que sobrou das cópias também
    manter = {_sid(recipiente), _sid(bmp)}      # o bitmap está dentro do PowerClip: não apagar
    _apagar([s for s in criados if _sid(s) not in manter])
    for f in pilha:
        _tentar(lambda f=f: f.Delete())
    _tentar(lambda: recipiente.AddToSelection())
    return "pilha %s: %d objeto(s) viraram 1 bitmap %d dpi %s em PowerClip dentro da cópia da base" % (
        rotulo, len(pilha), dpi, modo.upper())


def organizar_adesivo(ponte: Any, formas: List[Any], dpi: int = ac.DPI_PADRAO, modo_cor: str = "auto",
                      log: Optional[Log] = None) -> Dict[str, Any]:
    """Função 1. Devolve {'feitas' (pilhas), 'falhas' (pilhas), 'linhas'}. Um passo de desfazer."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    doc = ponte.doc
    modo = modo_cor_documento(doc, ac.ler_modo_cor(modo_cor), reg)
    formas = list(formas)
    caixas = [_caixa(f) for f in formas]
    aneis = [_aneis_externos_forma(f) for f in formas]
    pilhas = ac.agrupar_pilhas(caixas, aneis)
    ordem = _ordem_de_baixo_para_cima(ponte, formas, reg) if any(len(p) > 1 for p in pilhas) else formas
    ranque = {_sid(f): k for k, f in enumerate(ordem)}
    reg("%d objeto(s) em %d pilha(s)." % (len(formas), len(pilhas)))
    feitas = falhas = 0
    app = ponte.app
    otimizacao = _tentar(lambda: app.Optimization)
    doc.BeginCommandGroup(NOME_DESFAZER_ADESIVO)
    try:
        for n, indices in enumerate(pilhas):
            membros = sorted((formas[i] for i in indices), key=lambda f: ranque.get(_sid(f), 0))
            nomes = "; ".join(descrever_forma(f) for f in membros)
            rotulo = "%d (%s)" % (n + 1, nomes)
            try:
                reg(_uma_pilha(ponte, membros, dpi, modo, reg, rotulo))
                feitas += 1
            except Exception as e:
                falhas += 1
                reg("pilha %s: ERRO, o original foi mantido (%s: %s)" % (rotulo, type(e).__name__, e))
    finally:
        _tentar(lambda: setattr(app, "Optimization", otimizacao if otimizacao is not None else False))
        doc.EndCommandGroup()
        _tentar(lambda: app.Refresh())
    return {"feitas": feitas, "falhas": falhas, "linhas": linhas}


# ------------------------------------------------------------------ função 2: cores do PathToMesh
def _rgb_de(app: Any, cor: Any) -> ac.Cor:
    c = cor
    novo = _tentar(lambda: app.CreateColor())
    if novo is not None and _tentar(lambda: novo.CopyAssign(cor)) is not False:
        _tentar(lambda: novo.ConvertToRGB())
        c = novo
    return int(c.RGBRed), int(c.RGBGreen), int(c.RGBBlue)


def _paradas(app: Any, fill: Any) -> List[Tuple[float, ac.Cor]]:
    fonte = fill.Fountain
    cores = _tentar(lambda: _itens(fonte.Colors), []) or []
    if cores:
        return [(float(c.Position), _rgb_de(app, c.Color)) for c in cores]
    return [(0.0, _rgb_de(app, fonte.StartColor)), (100.0, _rgb_de(app, fonte.EndColor))]


def _pintar(app: Any, forma: Any, ab: ac.Acabamento, tem_gradiente: bool) -> None:
    """Regra ANTIGA (fundo por tamanho / gradiente): pinta preenchimento e contorno."""
    if tem_gradiente:
        forma.Fill.ApplyUniformFill(app.CreateRGBColor(*ab.preenchimento))
    else:
        forma.Fill.UniformColor.RGBAssign(*ab.preenchimento)
    _contorno(forma, ab.contorno)


def _contorno(forma: Any, rgb: ac.Cor) -> None:
    largura = _tentar(lambda: float(forma.Outline.Width), 0.0) or 0.0
    forma.Outline.Type = _enum("cdrOutline")
    forma.Outline.Width = max(largura, ac.LARGURA_CONTORNO_MM)
    forma.Outline.Color.RGBAssign(*rgb)


def _tem_contorno(forma: Any) -> bool:
    tipo = _tentar(lambda: int(forma.Outline.Type))
    if tipo is None or tipo == _enum("cdrNoOutline"):
        return False
    return (_tentar(lambda: float(forma.Outline.Width), 0.0) or 0.0) > 0


def _tem_preenchimento(forma: Any) -> bool:
    tipo = _tentar(lambda: int(forma.Fill.Type))
    return tipo is not None and tipo != _enum("cdrNoFill")


def _tratar_svg(app: Any, forma: Any, rotulo: str, regras_antigas: bool, limite: float, reg: Log) -> Tuple[int, int]:
    """Devolve (tratadas, não tratadas) contando as formas de verdade (grupo = as partes dele)."""
    if _e_powerclip(forma):
        _contorno(forma, ac.hex_para_rgb(ac.HEX_ADESIVO))
        reg("peça %s: PowerClip, contorno MAGENTA %s (preenchimento e conteúdo intactos)" % (rotulo, ac.HEX_ADESIVO))
        return 1, 0
    if _tentar(lambda: int(forma.Type)) == CDR_GRUPO:
        t = n = 0
        for k, f in enumerate(_filhos_do_grupo(forma)):
            a, b = _tratar_svg(app, f, "%s > %d" % (rotulo, k + 1), regras_antigas, limite, reg)
            t, n = t + a, n + b
        return t, n
    notas: List[str] = []
    if regras_antigas:
        tipo = _tentar(lambda: int(forma.Fill.Type))
        ab = None
        if tipo == _enum("cdrUniformFill"):
            ab = ac.regra_fundo(float(forma.SizeWidth), float(forma.SizeHeight), "uniforme", limite)
            gradiente = False
        elif tipo == _enum("cdrFountainFill"):
            ab = ac.regra_fundo(float(forma.SizeWidth), float(forma.SizeHeight), "gradiente", limite,
                                ac.cor_media_gradiente(_paradas(app, forma.Fill)))
            gradiente = True
        if ab is not None:
            _pintar(app, forma, ab, gradiente)
            reg("peça %s: [regra antiga] %s" % (rotulo, ab.texto))
            return 1, 0
    decisao = ac.decidir_svg(False, _tem_contorno(forma), _tem_preenchimento(forma))
    if decisao["contorno"] is not None:
        _contorno(forma, decisao["contorno"])
        notas.append("sem contorno: contorno BRANCO %s" % ac.HEX_CONTORNO_PADRAO)
    if decisao["preenchimento"] is not None:
        forma.Fill.ApplyUniformFill(app.CreateRGBColor(*decisao["preenchimento"]))
        notas.append("sem preenchimento: preenchimento PRETO %s" % ac.HEX_PREENCHIMENTO_PADRAO)
    reg("peça %s: %s" % (rotulo, "; ".join(notas) if notas else "já tem contorno e preenchimento, cores mantidas"))
    return 1, 0


def preparar_svg(ponte: Any, formas: List[Any], limite: float = ac.LIMITE_MDF_6_PADRAO,
                 log: Optional[Log] = None, regras_antigas: bool = False) -> Dict[str, Any]:
    """Função 2. Devolve {'tratadas', 'nao_tratadas', 'linhas'}. Um passo de desfazer.
    `regras_antigas` (desligada por padrão) liga o fundo por tamanho (`limite`) e o gradiente."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    app = ponte.app
    tratadas = nao = 0
    ponte.doc.BeginCommandGroup(NOME_DESFAZER_SVG)
    try:
        for i, forma in enumerate(list(formas)):
            rotulo = ac.nome_peca(nome_forma(forma), i)
            try:
                a, b = _tratar_svg(app, forma, rotulo, regras_antigas, limite, reg)
                tratadas += a
                nao += b
            except Exception as e:
                nao += 1
                reg("peça %s: caso não tratado (%s)" % (rotulo, e))
    finally:
        ponte.doc.EndCommandGroup()
        _tentar(lambda: app.Refresh())
    return {"tratadas": tratadas, "nao_tratadas": nao, "linhas": linhas}
