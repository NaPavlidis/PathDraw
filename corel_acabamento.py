"""Ponte COM fina das duas funções de acabamento (a lógica pura está em nesting/acabamento.py):

1. organizar_adesivo: para cada peça selecionada, cria o CONTORNO EXTERNO (silhueta, sem furos),
   converte o conteúdo em bitmap (fundo transparente) e põe o bitmap em PowerClip no contorno, no
   mesmo lugar. O original só é apagado depois de o resultado ser conferido; se algo falhar, o
   original fica intacto e o que foi criado é apagado.
2. preparar_svg: cores do PathToMesh (contorno magenta no adesivo; a peça de fundo por tamanho e
   gradiente). Casos fora da regra não são tocados: 'peça X: caso não tratado'.

Tudo dentro de um BeginCommandGroup/EndCommandGroup (um Ctrl+Z desfaz). Chamar dentro de
PonteCorel.em_milimetros(). Os números das enumerações do Corel são lidos de win32com.client.constants
quando existem; os padrões abaixo são a reserva (a confirmar no Windows).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from corel import CDR_GRUPO, _itens, _tentar, ler_curva, nome_forma
from nesting import acabamento as ac

NOME_DESFAZER_ADESIVO = "PathDraw: organizar adesivo"
NOME_DESFAZER_SVG = "PathDraw: pronto para SVG"

# reserva das enumerações do Corel (a confirmar no Windows; as constantes do win32com têm prioridade)
PADROES_ENUM = {
    "cdrCMYKColorImage": 6, "cdrRGBColorImage": 5, "cdrNormalAntiAliasing": 1,
    "cdrBitmapShape": 5, "cdrNoFill": 0, "cdrUniformFill": 1, "cdrFountainFill": 2,
    "cdrOutline": 1, "cdrNoOutline": 0, "cdrTriggerNone": 0,
}

Log = Callable[[str], None]


class ErroPeca(RuntimeError):
    """Falha numa peça: o original fica intacto."""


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


class _Um:
    """Faz um único SubPath parecer a coleção que ler_curva espera (curva.SubPaths)."""

    def __init__(self, sp: Any):
        self.SubPaths = self
        self._sp = sp
        self.Count = 1

    def Item(self, i: int) -> Any:
        return self._sp


def _apagar(formas: List[Any]) -> None:
    for s in formas:
        _tentar(lambda s=s: s.Delete())


def _sid(forma: Any) -> Any:
    return _tentar(lambda: int(forma.StaticID), id(forma))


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


def _folhas(forma: Any, criados: List[Any]) -> List[Any]:
    if _tentar(lambda: int(forma.Type)) == CDR_GRUPO:
        folhas = _itens(forma.UngroupAll())
    else:
        folhas = [forma]
    criados.extend(folhas)
    return folhas


def contorno_externo(ponte: Any, forma: Any, criados: List[Any], log: Log, rotulo: str) -> Any:
    """Cria (numa cópia) a silhueta externa da peça: formas soldadas e sem furos. Devolve a forma
    do contorno. Tudo o que for criado entra em `criados` (para apagar em caso de erro)."""
    dup = forma.Duplicate(0, 0)
    criados.append(dup)
    folhas = _folhas(dup, criados)
    util: List[Any] = []
    for f in folhas:
        if _tentar(lambda f=f: int(f.Type)) == _enum("cdrBitmapShape"):
            esq, topo, dir_, base = _caixa(f)
            r = f.Layer.CreateRectangle(esq, topo, dir_, base)
            criados.append(r)
            util.append(r)
            continue
        _tentar(lambda f=f: f.ConvertToCurves())
        try:
            aneis, _ = ler_curva(f.Curve)
        except Exception:
            aneis = []
        if not aneis:
            log("Aviso: %s: uma parte aberta/sem área não entra no contorno." % rotulo)
            continue
        util.append(f)
    if not util:
        raise ErroPeca("nenhuma parte fechada para formar o contorno")
    res = util[0]
    for outra in util[1:]:
        novo = outra.Weld(res, False, False)
        if novo is None:
            raise ErroPeca("não consegui unir (soldar) as formas do contorno")
        criados.append(novo)
        res = novo
    # só a silhueta externa: apaga os subcaminhos que estão dentro de outro (furos)
    sps = _itens(res.Curve.SubPaths)
    aneis_sp: List[Optional[List[Tuple[float, float]]]] = []
    for sp in sps:
        try:
            a, _ = ler_curva(_Um(sp))
        except Exception:
            a = []
        aneis_sp.append(a[0] if a else None)
    com_anel = [i for i, a in enumerate(aneis_sp) if a]
    externos = {com_anel[k] for k in ac.aneis_externos([aneis_sp[i] for i in com_anel])}
    if not externos:
        raise ErroPeca("o contorno externo ficou vazio")
    for i in range(len(sps) - 1, -1, -1):
        if i not in externos:
            sps[i].Delete()
    return res


def _um_adesivo(ponte: Any, forma: Any, dpi: int, modo: str, log: Log, rotulo: str) -> str:
    doc, app = ponte.doc, ponte.app
    original = _caixa(forma)
    criados: List[Any] = []
    try:
        # (a) conteúdo em bitmap, numa cópia, fundo transparente, com anti-aliasing
        copia = forma.Duplicate(0, 0)
        criados.append(copia)
        tipo = _enum("cdrCMYKColorImage" if modo == "cmyk" else "cdrRGBColorImage")
        bmp = copia.ConvertToBitmapEx(tipo, False, True, dpi, _enum("cdrNormalAntiAliasing"), False, False, 100)
        bmp = bmp if bmp is not None else copia
        criados.append(bmp)
        dx, dy = ac.delta_centralizar(original, _caixa(bmp))
        if abs(dx) > 1e-4 or abs(dy) > 1e-4:
            bmp.Move(dx, dy)
        # (b) contorno externo
        cont = contorno_externo(ponte, forma, criados, log, rotulo)
        _tentar(lambda: cont.Fill.ApplyNoFill())
        # (c) bitmap em PowerClip dentro do contorno
        bmp.AddToPowerClip(cont, _enum("cdrTriggerNone"))
        final = _caixa(cont)
        if not ac.posicao_igual(original, final):
            raise ErroPeca("o resultado ficou fora da posição original (%s -> %s)" % (
                tuple(round(v, 2) for v in original), tuple(round(v, 2) for v in final)))
        cont.Outline.Type = _enum("cdrOutline")
        cont.Outline.Width = ac.LARGURA_CONTORNO_MM
        cont.Outline.Color.RGBAssign(*ac.hex_para_rgb(ac.HEX_ADESIVO))
        cont.Name = ac.MARCA_ADESIVO
    except Exception:
        _apagar(list(reversed(criados)))
        raise
    # resultado conferido: agora sim o original sai e o que sobrou das cópias também
    manter = {_sid(cont), _sid(bmp), _sid(copia)}      # o bitmap está dentro do PowerClip: não apagar
    _apagar([s for s in criados if _sid(s) not in manter])
    forma.Delete()
    _tentar(lambda: cont.AddToSelection())
    return "peça %s: adesivo criado (contorno magenta %s, bitmap %d dpi %s em PowerClip)" % (
        rotulo, ac.HEX_ADESIVO, dpi, modo.upper())


def organizar_adesivo(ponte: Any, formas: List[Any], dpi: int = ac.DPI_PADRAO, modo_cor: str = "auto",
                      log: Optional[Log] = None) -> Dict[str, Any]:
    """Função 1. Devolve {'feitas', 'falhas', 'linhas'}. Um passo de desfazer."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    doc = ponte.doc
    modo = modo_cor_documento(doc, ac.ler_modo_cor(modo_cor), reg)
    feitas = falhas = 0
    app = ponte.app
    otimizacao = _tentar(lambda: app.Optimization)
    doc.BeginCommandGroup(NOME_DESFAZER_ADESIVO)
    try:
        for i, forma in enumerate(list(formas)):
            rotulo = ac.nome_peca(nome_forma(forma), i)
            try:
                reg(_um_adesivo(ponte, forma, dpi, modo, reg, rotulo))
                feitas += 1
            except Exception as e:
                falhas += 1
                reg("peça %s: ERRO, o original foi mantido (%s: %s)" % (rotulo, type(e).__name__, e))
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


def preparar_svg(ponte: Any, formas: List[Any], limite: float = ac.LIMITE_MDF_6_PADRAO,
                 log: Optional[Log] = None) -> Dict[str, Any]:
    """Função 2. Devolve {'tratadas', 'nao_tratadas', 'linhas'}. Um passo de desfazer."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    doc, app = ponte.doc, ponte.app
    tratadas = nao = 0
    doc.BeginCommandGroup(NOME_DESFAZER_SVG)
    try:
        for i, forma in enumerate(list(formas)):
            nome = nome_forma(forma)
            rotulo = ac.nome_peca(nome, i)
            try:
                if nome.startswith(ac.MARCA_ADESIVO):
                    _contorno(forma, ac.hex_para_rgb(ac.HEX_ADESIVO))
                    reg("peça %s: adesivo, contorno MAGENTA %s" % (rotulo, ac.HEX_ADESIVO))
                    tratadas += 1
                    continue
                if _tentar(lambda: int(forma.Type)) == CDR_GRUPO:
                    raise ErroPeca("grupo")
                tipo = _tentar(lambda: int(forma.Fill.Type))
                if tipo == _enum("cdrUniformFill"):
                    tipo_fill, cor = "uniforme", None
                elif tipo == _enum("cdrFountainFill"):
                    tipo_fill, cor = "gradiente", ac.cor_media_gradiente(_paradas(app, forma.Fill))
                else:
                    raise ErroPeca("preenchimento não suportado")
                ab = ac.regra_fundo(float(forma.SizeWidth), float(forma.SizeHeight), tipo_fill, limite, cor)
                if ab is None:
                    raise ErroPeca("sem regra")
                _pintar(app, forma, ab, tipo_fill == "gradiente")
                reg("peça %s: %s" % (rotulo, ab.texto))
                tratadas += 1
            except Exception as e:
                nao += 1
                reg("peça %s: caso não tratado (%s)" % (rotulo, e))
    finally:
        doc.EndCommandGroup()
        _tentar(lambda: app.Refresh())
    return {"tratadas": tratadas, "nao_tratadas": nao, "linhas": linhas}
