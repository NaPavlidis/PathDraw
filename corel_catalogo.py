"""Ponte COM fina de 'Enviar ao catálogo' (as regras estão em catalogo/). Só a página ATIVA.

A CONFIRMAR no Windows (valores/nomes da API que não dá para testar aqui):
- filtro cdrSVG = 1345 e cdrCurrentPage = 1 (as constantes do win32com têm prioridade);
- Document.ExportEx(arquivo, filtro, intervalo) usa as opções de SVG certas (o resultado é conferido:
  se não sair em mm/viewBox/atributos, nada é gravado no catálogo);
- Color.HexValue, Shape.DisplayCurve (Nodes/SubPaths/Length), Fill.CopyAssign, Shape.ConvertToCurves,
  Document.ClearSelection / Shape.AddToSelection, Application.OpenDocument;
- base automática: Layer.CreateRectangle(esq, topo, dir, baixo) em mm, Shape.OrderToBack, Page.Layers com a
  primeira sendo a de cima;
- adesivo em bitmap: PowerClip.Shapes, Shape.OrderFrontOf (mantém a ordem, também dentro de grupo);
- 'Ignorar seleção': Page.CreateLayer, Shape.MoveToLayer, Layer.Visible/Printable, e se a camada OCULTA
  fica mesmo fora do SVG exportado.
Chamar dentro de PonteCorel.em_milimetros().
"""
from __future__ import annotations

from typing import Any, List, Tuple

import corel_acabamento as ac_corel
import registro_tempo as rt
from catalogo import adesivos as cad, base as bases, conferencia as cf
from catalogo.base import MARCA as MARCA_BASE
from corel import CDR_GRUPO, _filhos_do_grupo, _itens, _tentar, nome_forma
from nesting import acabamento as ac

NOME_DESFAZER = "PathDraw: limpeza para o catálogo"
NOME_DESFAZER_IGNORAR = "PathDraw: fora do SVG"
NOME_CAMADA_FORA = "PathDraw (fora do SVG)"
NOME_PREVIA = "PathDraw prévia de material"   # cópias temporárias de corel_materiais.py
CDR_SVG = 1345           # cdrFilter.cdrSVG
CDR_PAGINA_ATUAL = 1     # cdrExportRange.cdrCurrentPage
CDR_BITMAP, CDR_TEXTO, CDR_GUIA = 5, 6, 9
TIPOS_VETOR = (1, 2, 3, 4)   # retângulo, elipse, curva, polígono: os únicos que a limpeza apaga
SEM_PREENCHIMENTO = SEM_CONTORNO = 0


def _constante(nome: str, reserva: int) -> int:
    try:
        from win32com.client import constants
        return int(getattr(constants, nome))
    except Exception:
        return reserva


def hex_da_cor(cor: Any) -> str:
    """'#rrggbb' de uma cor do Corel, sem mudar o documento ('?' se não der para ler)."""
    normal = ac_corel.hex_normalizado(cor)      # cor CMYK: já normalizada (magenta/materiais voltam ao hex da tabela)
    if normal:
        return normal

    def rgb() -> str:
        copia = cor.GetCopy()
        copia.ConvertToRGB()
        return "#%02x%02x%02x" % (int(copia.RGBRed), int(copia.RGBGreen), int(copia.RGBBlue))
    return _tentar(rgb) or "?"


def percorrer(formas: List[Any], pai: Any = None) -> List[Tuple[Any, Any]]:
    """[(forma, grupo pai)] das folhas. O conteúdo de PowerClip não é percorrido (é arte, não é peça)."""
    saida: List[Tuple[Any, Any]] = []
    for s in formas:
        if _tentar(lambda: int(s.Type)) == CDR_GRUPO:
            saida += percorrer(_filhos_do_grupo(s), s)
        else:
            saida.append((s, pai))
    return saida


def formas_da_pagina(ponte: Any, previas: bool = False) -> List[Tuple[Any, Any]]:
    """Folhas da página ativa, fora de camadas especiais, mestras, ocultas ou não imprimíveis (guias).
    As cópias de prévia de material só entram com previas=True."""
    return _folhas_visiveis(ponte.pagina, previas)


def _folhas_visiveis(pagina: Any, previas: bool = False) -> List[Tuple[Any, Any]]:
    topo = []
    for s in _itens(pagina.Shapes):
        camada = _tentar(lambda: s.Layer)
        if camada is not None and (_tentar(lambda: bool(camada.IsSpecialLayer), False)
                                   or _tentar(lambda: bool(camada.Master), False)
                                   or not _tentar(lambda: bool(camada.Visible), True)):
            continue
        if _tentar(lambda: int(s.Type)) != CDR_GUIA:
            topo.append(s)
    return [(s, pai) for s, pai in percorrer(topo) if previas or nome_forma(s) != NOME_PREVIA]


def ler_item(forma: Any, posicao: int, geometria_completa: bool = True) -> Any:
    """Item da conferência (None = bitmap, que no SVG não é peça). `geometria_completa=False` pula a leitura
    da curva (nós, sub-caminhos, comprimento: item.chave/item.linha), que é cara e que só a conferência usa."""
    tipo = _tentar(lambda: int(forma.Type))
    if tipo == CDR_BITMAP:
        return None
    ident = _tentar(lambda: int(forma.StaticID), posicao)
    rotulo = nome_forma(forma) or "objeto %d" % posicao
    cor = ""
    contorno = _tentar(lambda: int(forma.Outline.Type))
    if contorno is None:
        cor = "?"        # não deu para ler: não é o mesmo que "sem contorno" (a limpeza não apaga)
    elif contorno != SEM_CONTORNO and (_tentar(lambda: float(forma.Outline.Width), 1.0) or 0.0) > 0:
        cor = _tentar(lambda: hex_da_cor(forma.Outline.Color)) or "?"
    preenchido = _tentar(lambda: int(forma.Fill.Type), SEM_PREENCHIMENTO + 1) != SEM_PREENCHIMENTO
    if _tentar(lambda: forma.PowerClip) is not None:
        preenchido = True
    largura = _tentar(lambda: float(forma.SizeWidth), 0.0)
    altura = _tentar(lambda: float(forma.SizeHeight), 0.0)
    item = cf.Item(ident, rotulo, cor, preenchido, largura_mm=largura, altura_mm=altura,
                   texto=tipo == CDR_TEXTO)

    def geometria() -> None:
        curva = forma.DisplayCurve
        nos, partes, comprimento = int(curva.Nodes.Count), int(curva.SubPaths.Count), float(curva.Length)
        item.chave = (round(float(forma.LeftX), 2), round(float(forma.TopY), 2), round(largura, 2),
                      round(altura, 2), nos, partes, round(comprimento, 1))
        reta = (largura * largura + altura * altura) ** 0.5
        item.linha = (tipo == 3 and nos == 2 and partes == 1 and not item.preenchido
                      and abs(comprimento - reta) <= 0.005 * max(reta, 1.0))
    if geometria_completa and not item.texto:
        _tentar(geometria)
    return item


def ler_itens(ponte: Any, geometria_completa: bool = True) -> List[Any]:
    itens = [ler_item(s, n, geometria_completa) for n, (s, _) in enumerate(formas_da_pagina(ponte), start=1)]
    return [i for i in itens if i is not None]


def _tem_bitmap(s: Any, prof: int = 0) -> bool:
    if _tentar(lambda: int(s.Type)) == CDR_BITMAP:
        return True
    pc = _tentar(lambda: s.PowerClip)
    dentro = _tentar(lambda: _itens(pc.Shapes), []) if pc is not None else (
        _filhos_do_grupo(s) if _tentar(lambda: int(s.Type)) == CDR_GRUPO else [])
    return prof < 20 and any(_tem_bitmap(f, prof + 1) for f in dentro or [])


def _pagina_para_adesivos(pagina: Any, indice: int) -> dict:
    """A página no formato de catalogo.adesivos. Layers e Shapes do Corel começam por CIMA."""
    objetos = []
    for s, _ in reversed(_folhas_visiveis(pagina)):
        bitmap = _tentar(lambda: int(s.Type)) == CDR_BITMAP
        item = None if bitmap else ler_item(s, 0, geometria_completa=False)
        cor = item.cor if item is not None else ""
        caixa = _tentar(lambda s=s: _caixa_forma(s))
        if caixa is None:
            continue
        esq, topo_y, dir_, baixo = caixa
        objetos.append({"nome": nome_forma(s) or "", "x": esq, "y": baixo, "w": dir_ - esq, "h": topo_y - baixo,
                        "adesivo": bitmap or _tentar(lambda: s.PowerClip) is not None, "imagem": _tem_bitmap(s),
                        "contorno": bool(cor), "base": bool(item is not None and item.preenchido and
                            (cf.ptm.identificar_material(cor) or {}).get("tipo") == "BASE")})
    return {"indice": indice, "nome": _tentar(lambda: str(pagina.Name)) or "", "objetos": objetos}


def avisos_de_adesivos(ponte: Any, svg: Any = None) -> List[str]:
    """Os adesivos do desenho que não vão aparecer no 3D. Só lê; as outras páginas só quando a ativa é a cópia
    'PathDraw SVG'."""
    indice = int(_tentar(lambda: ponte.pagina.Index, 1) or 1)
    paginas = [_pagina_para_adesivos(ponte.pagina, indice)]
    if paginas[0]["nome"] == cad.PAGINA_SVG:
        total = int(_tentar(lambda: ponte.doc.Pages.Count, 1) or 1)
        paginas += [_pagina_para_adesivos(ponte.doc.Pages.Item(n), n) for n in range(1, total + 1) if n != indice]
    return cad.avisos(paginas, indice, svg)


def selecionar(ponte: Any, ids: List[Any]) -> int:
    """Seleciona no Corel as formas com esses StaticID; devolve quantas."""
    alvo = {str(i) for i in ids}
    achadas = [s for s, _ in formas_da_pagina(ponte) if str(_tentar(lambda: int(s.StaticID))) in alvo]
    ponte.doc.ClearSelection()
    for s in achadas:
        _tentar(lambda s=s: s.AddToSelection())
    _tentar(lambda: ponte.app.Refresh())
    return len(achadas)


def _livre(forma: Any) -> bool:
    return not _tentar(lambda: bool(forma.Locked), False) and _tentar(lambda: bool(forma.Layer.Editable), True)


def _apagavel(forma: Any) -> bool:
    return (_livre(forma) and _tentar(lambda: int(forma.Type)) in TIPOS_VETOR
            and _tentar(lambda: forma.PowerClip) is None
            and not _tentar(lambda: int(forma.Effects.Count), 0))


def powerclips_pendentes(ponte: Any) -> List[Any]:
    """Os PowerClips da página cujo conteúdo ainda não é um bitmap só."""
    return [s for s, _ in formas_da_pagina(ponte) if ac_corel.precisa_bitmap(s)]


def _caixa_forma(s: Any) -> Tuple[float, float, float, float]:
    esq, topo = float(s.LeftX), float(s.TopY)
    return esq, topo, esq + float(s.SizeWidth), topo - float(s.SizeHeight)


def caixas_da_selecao(ponte: Any) -> List[Tuple[float, float, float, float]]:
    """Caixas dos objetos hoje selecionados no Corel (folhas; vazio se nada está selecionado)."""
    colecao = _tentar(lambda: ponte.doc.SelectionRange)
    if colecao is None:
        return []
    caixas = []
    for s, _ in percorrer(_itens(colecao)):
        camada = _tentar(lambda s=s: s.Layer)
        if camada is not None and (_tentar(lambda: bool(camada.IsSpecialLayer), False)
                                   or _tentar(lambda: bool(camada.Master), False)
                                   or not _tentar(lambda: bool(camada.Visible), True)):
            continue         # camada oculta (ex.: 'Ignorar seleção') não conta, como em formas_da_pagina
        caixa = _tentar(lambda s=s: _caixa_forma(s))
        if caixa is not None:
            caixas.append(caixa)
    return caixas


def caixa_do_trofeu(ponte: Any, sem_base: bool = False, usar_selecao: bool = True) -> Any:
    """(esquerda, topo, direita, baixo) em que a base se apoia, ou None. Com objetos selecionados no Corel
    (e usar_selecao) vale o retângulo deles; sem seleção, o das peças da página com material
    (sem_base: ignora as peças de base)."""
    caixas = []
    for n, (s, _) in enumerate(formas_da_pagina(ponte), start=1):
        item = ler_item(s, n, geometria_completa=False)      # só a cor do contorno e a caixa interessam aqui
        material = cf.ptm.identificar_material(item.cor) if item is not None else None
        if material and not (sem_base and material.get("tipo") == "BASE"):
            caixas.append(_caixa_forma(s))
    return bases.escolher_referencia(caixas_da_selecao(ponte) if usar_selecao else [], caixas)[0]


def tem_base(ponte: Any) -> bool:
    return any((cf.ptm.identificar_material(i.cor) or {}).get("tipo") == "BASE" for i in ler_itens(ponte, geometria_completa=False))


def _camadas_comuns(pagina: Any) -> List[Any]:
    return [c for c in _itens(pagina.Layers)
            if not _tentar(lambda: bool(c.IsSpecialLayer), False) and not _tentar(lambda: bool(c.Master), False)]


def _area(s: Any) -> float:
    return (_tentar(lambda: float(s.SizeWidth), 0.0) or 0.0) * (_tentar(lambda: float(s.SizeHeight), 0.0) or 0.0)


def _cor_de_preenchimento(app: Any, s: Any) -> Tuple[Any, str]:
    """(RGB ou None, de onde veio) do preenchimento de UM objeto: sólido = a cor; gradiente = a média das
    paradas. Sem preenchimento, bitmap ou ilegível: (None, motivo). Só lê."""
    if _tentar(lambda: int(s.Type)) == CDR_BITMAP:
        return None, "bitmap"
    info = ac_corel.ler_preenchimento(app, s)
    if info.gradiente and info.paradas:
        return ac.cor_media_gradiente(info.paradas), "média do gradiente"
    if info.tipo == ac_corel._enum("cdrUniformFill"):
        cmyk = _tentar(lambda: ac_corel.cmyk_de_cor(app, s.Fill.UniformColor))   # CMYK exato (sem passar por RGB)
        if cmyk is not None:
            return tuple(cmyk), "cor sólida"
        rgb = _tentar(lambda: ac_corel._rgb_de(app, s.Fill.UniformColor))
        if rgb is not None:
            return tuple(rgb), "cor sólida"
    return None, "sem cor sólida"


def _cor_do_objeto(app: Any, s: Any, prof: int = 0) -> Tuple[Any, str]:
    """Cor de fundo de um objeto de nível mais alto. PowerClip: o preenchimento do recipiente (nos adesivos é
    a cópia da base, com a cor original); se o recipiente não tem cor, o maior objeto de DENTRO que tenha
    (o bitmap não conta: a cor original não está mais lá). Grupo: o maior filho com cor."""
    pc = _tentar(lambda: s.PowerClip)
    if pc is not None:
        cor, fonte = _cor_de_preenchimento(app, s)
        if cor is not None:
            return cor, "preenchimento do PowerClip: " + fonte
        dentro = sorted(_tentar(lambda: _itens(pc.Shapes), []) or [], key=_area, reverse=True)
        for d in dentro:
            c, f = _cor_de_preenchimento(app, d)
            if c is not None:
                return c, "maior objeto dentro do PowerClip: " + f
        return None, "PowerClip sem cor legível"
    if _tentar(lambda: int(s.Type)) == CDR_GRUPO and prof < 3:
        for f in sorted(_filhos_do_grupo(s), key=_area, reverse=True):
            c, fonte = _cor_do_objeto(app, f, prof + 1)
            if c is not None:
                return c, "maior parte do grupo: " + fonte
        return None, "grupo sem cor legível"
    return _cor_de_preenchimento(app, s)


def cor_do_fundo(ponte: Any, formas: List[Any]) -> Tuple[Any, str]:
    """(RGB, descrição) do preenchimento da base criada na conversão: a cor do objeto de FUNDO entre as
    `formas` (regra em catalogo.base.escolher_fundo: o de maior área; PowerClip empata a favor dele)."""
    candidatos = []
    for s in formas:
        cor, fonte = _cor_do_objeto(ponte.app, s)
        candidatos.append({"area": _area(s), "powerclip": _tentar(lambda s=s: s.PowerClip) is not None,
                           "cor": cor, "fonte": fonte})
    return bases.escolher_fundo(candidatos)


def _fundo_cmyk(app: Any, cor_fundo: Any) -> Tuple[int, int, int, int]:
    """O preenchimento da base em CMYK: 4 valores já são CMYK; 3 valores são RGB e passam pela conversão do Corel."""
    if len(cor_fundo) == 4:
        return tuple(int(round(v)) for v in cor_fundo)          # type: ignore[return-value]
    t = ac_corel.cmyk_de_cor(app, app.CreateRGBColor(*cor_fundo))
    if t is None:
        raise RuntimeError("não consegui converter a cor do fundo %s para CMYK" % (tuple(cor_fundo),))
    return t


def criar_base(ponte: Any, retangulos: List[dict], nome: str, cor_fundo: Any = (0, 0, 0)) -> Tuple[int, int, int, int]:
    """Retângulos com o contorno da base e o preenchimento `cor_fundo` (RGB de 3 valores ou CMYK de 4; preto se
    não for dada), SEMPRE em CMYK (o 3D converte depois para RGB), ATRÁS de tudo (na camada mais de baixo que se
    pode editar). `retangulos` vem do de trás para o da frente. Se algo falhar (inclusive converter para CMYK),
    apaga o que criou. Devolve o CMYK do preenchimento."""
    app = ponte.app
    fundo = _fundo_cmyk(app, cor_fundo)
    contornos = {r["cor"]: ac_corel.cmyk_do_hex(app, r["cor"]) for r in retangulos}
    camadas = [c for c in _camadas_comuns(ponte.pagina)
               if _tentar(lambda: bool(c.Visible), True) and _tentar(lambda: bool(c.Editable), True)]
    if not camadas:
        raise RuntimeError("não há camada visível e destravada para receber a base")
    camada = camadas[-1]                                   # Layers: a primeira é a de cima
    comuns = _tentar(lambda: _camadas_comuns(ponte.pagina), []) or []
    nomes = [_tentar(lambda c=c: str(c.Name)) for c in comuns]
    escolhida = _tentar(lambda: str(camada.Name))
    abaixo = set(nomes[nomes.index(escolhida) + 1:]) if escolhida in nomes else set()
    if abaixo and any(_tem_bitmap(s) and _tentar(lambda s=s: str(s.Layer.Name)) in abaixo
                      for s, _ in formas_da_pagina(ponte)):
        raise RuntimeError("há um adesivo numa camada travada por baixo, e a base o esconderia: destrave a camada")
    criados: List[Any] = []
    try:
        for r in retangulos:
            esq, topo, dir_, baixo = r["caixa"]
            forma = camada.CreateRectangle(esq, topo, dir_, baixo)
            criados.append(forma)
            forma.Fill.ApplyUniformFill(app.CreateCMYKColor(*fundo))
            ac_corel._contorno_cmyk(forma, contornos[r["cor"]])
            forma.Name = MARCA_BASE + nome
        for forma in reversed(criados):                    # o de trás vai por último para o fundo
            forma.OrderToBack()
    except Exception:
        for forma in criados:
            _tentar(lambda forma=forma: forma.Delete())
        raise
    return fundo


def medir_base_selecionada(ponte: Any) -> dict:
    """Os valores de predefinição medidos da base selecionada, em relação ao troféu da página. Só lê.
    ValueError com a explicação se a seleção não servir."""
    colecao = _tentar(lambda: ponte.doc.SelectionRange)
    selecao = [s for s, _ in percorrer(_itens(colecao))] if colecao is not None else []
    retangulos = []
    for n, s in enumerate(selecao, start=1):
        item = ler_item(s, n)
        if item is None or (cf.ptm.identificar_material(item.cor) or {}).get("tipo") != "BASE":
            raise ValueError("selecione só a base (1 ou 2 retângulos com contorno de cor de base)")
        retangulos.append({"cor": item.cor, "caixa": _caixa_forma(s)})
    trofeu = caixa_do_trofeu(ponte, sem_base=True, usar_selecao=False)     # a seleção aqui é a própria base
    if trofeu is None:
        raise ValueError("não achei o troféu (peças com material) na página")
    return bases.medir(trofeu, retangulos)


def criar_base_agora(ponte: Any, nome: str, valores: Any) -> List[str]:
    """Cria a base da predefinição já, num passo de desfazer. ValueError se não houver o que fazer."""
    if tem_base(ponte):
        raise ValueError("a página já tem base: apague a que está lá (ou Ctrl+Z) para criar outra")
    trofeu = caixa_do_trofeu(ponte)
    if trofeu is None:
        raise ValueError("não há peça com material na página")
    retangulos = bases.calcular(trofeu, valores)
    ponte.doc.BeginCommandGroup(NOME_DESFAZER)
    try:
        criar_base(ponte, retangulos, nome)
    finally:
        ponte.doc.EndCommandGroup()
    _tentar(lambda: ponte.app.Refresh())
    return _linhas_base(nome, retangulos)


def criar_base_na_conversao(ponte: Any, base: Any, formas: Any = None) -> Tuple[bool, str, List[str]]:
    """Opção 'criar a base ao converter para SVG': só cria se NENHUM objeto do desenho tem contorno de base.
    base: (nome, valores) ou None. O preenchimento da base é a cor do FUNDO do troféu entre `formas` (os
    objetos de trabalho; sem elas, a seleção atual). Devolve (criada, aviso, linhas); um passo de desfazer."""
    app = ponte.app
    # tela/eventos desligados durante a etapa e religados SEMPRE no finally (como no adesivo)
    estado = {n: _tentar(lambda n=n: getattr(app, n)) for n in ("Optimization", "EventsEnabled", "ScreenUpdating")}
    for n, v in (("Optimization", True), ("EventsEnabled", False), ("ScreenUpdating", False)):
        if estado[n] is not None:
            _tentar(lambda n=n, v=v: setattr(app, n, v))
    try:
        with rt.etapa("base: ver se já existe base"):
            ja_tem = tem_base(ponte)
        criar, aviso = bases.decidir_base_na_conversao(ja_tem, base)
        if not criar:
            return False, aviso, []
        nome, valores = base
        with rt.etapa("base: caixa do troféu"):
            trofeu = caixa_do_trofeu(ponte)
        if trofeu is None:
            return False, "Base não criada: não achei peça com material nem objeto selecionado.", []
        try:
            retangulos = bases.calcular(trofeu, valores)
            if formas is None:
                colecao = _tentar(lambda: ponte.doc.SelectionRange)
                formas = _itens(colecao) if colecao is not None else []
            with rt.etapa("base: cor do fundo", total=len(list(formas))):
                cor, descricao = cor_do_fundo(ponte, list(formas))
            ponte.doc.BeginCommandGroup(NOME_DESFAZER)
            try:
                with rt.etapa("base: criar os retângulos"):
                    fundo = criar_base(ponte, retangulos, nome, cor)
            finally:
                ponte.doc.EndCommandGroup()
        except Exception as e:
            return False, "ERRO: não criei a base (%s)" % e, []
    finally:
        for n, v in estado.items():
            if v is not None:
                _tentar(lambda n=n, v=v: setattr(app, n, v))
    _tentar(lambda: ponte.app.Refresh())
    return True, "", _linhas_base(nome, retangulos) + [
        "Base: preenchimento = %s; gravado em CMYK %d,%d,%d,%d, contornos também em CMYK" % ((descricao,) + tuple(fundo))]


def _linhas_base(nome: str, retangulos: List[dict]) -> List[str]:
    return ["Base criada automaticamente (%s): %s, %.1f x %.1f mm" % (
        nome, r["material"], r["caixa"][2] - r["caixa"][0], r["caixa"][1] - r["caixa"][3]) for r in retangulos]


def _gradientes(ponte: Any) -> List[Tuple[Any, Any, str, Any]]:
    """[(forma, item, linha de diagnóstico, Preenchimento)] de cada folha (grupos inclusive, bitmap não)."""
    saida = []
    for n, (s, _) in enumerate(formas_da_pagina(ponte), start=1):
        item = ler_item(s, n)
        if item is None:
            continue
        info = ac_corel.ler_preenchimento(ponte.app, s)
        saida.append((s, item, "peça %s (Type %s): %s" % (
            item.rotulo, _tentar(lambda s=s: int(s.Type), "?"), info.texto()), info))
    return saida


def _a_achatar(forma: Any, item: Any, info: Any) -> bool:
    """Gradiente que a preparação converte: não é texto (a limpeza o converte antes) nem adesivo (PowerClip
    ou contorno magenta)."""
    return (info.gradiente and not item.texto and item.cor != ac.HEX_ADESIVO
            and _tentar(lambda: forma.PowerClip) is None and _livre(forma))


def transparentes(ponte: Any) -> Tuple[set, int]:
    """(ids das folhas transparentes da página, quantas não deu para ler)."""
    return ac_corel.ids_transparentes(_itens(ponte.pagina.Shapes))


def _a_contornar(lidas: List[Tuple[Any, Any, str, Any]], transp: set) -> List[Tuple[Any, Any]]:
    """[(forma, item)] das peças transparentes que recebem o contorno de acrílico transparente (ou um aviso).
    Gradiente com cores legíveis é tratado em achatar_gradientes. Metades separadas: vale a do contorno."""
    saida, vistos = [], set()
    for forma, item, _, info in lidas:
        if (item.ident not in transp or item.texto or item.linha or (info.gradiente and info.paradas)
                or (not item.cor and not item.preenchido) or _tentar(lambda: forma.PowerClip) is not None
                or not _livre(forma)):
            continue
        if not item.cor and item.chave is not None:
            forma, item = next(((s, i) for s, i, _, _ in lidas if i is not item and i.chave == item.chave and i.cor),
                               (forma, item))
        if item.cor != "?" and item.ident not in vistos and (
                ac.contorno_do_transparente(item.cor) and item.cor != ac.HEX_ADESIVO
                or ac.aviso_transparente(item.cor)):
            vistos.add(item.ident)
            saida.append((forma, item))
    return saida


def _contornar_transparentes(a_contornar: List[Tuple[Any, Any]], log: List[str]) -> None:
    for forma, item in a_contornar:
        alvo = ac.contorno_do_transparente(item.cor)
        if not alvo:
            log.append("%s: %s" % (item.rotulo, ac.aviso_transparente(item.cor)))
            continue
        try:
            ac_corel._contorno(forma, ac.hex_para_rgb(alvo))
            log.append("%s: %s" % (item.rotulo, ac.TEXTO_TRANSPARENTE))
        except Exception as e:
            log.append("ERRO: sem contorno de acrílico transparente em %s (%s)" % (item.rotulo, e))


def achatar_gradientes(ponte: Any, lidas: List[Tuple[Any, Any, str, Any]], log: List[str],
                       transp: Any = ()) -> int:
    """Cada gradiente vira cor chapada (média) com contorno de acrílico. Quem chama abre o passo de desfazer.
    Devolve quantas falharam."""
    falhas = 0
    for k, (forma, item, _, info) in enumerate(lidas, 1):
        rt.item(k, len(lidas), "gradiente")
        if not _a_achatar(forma, item, info):
            continue
        # metades separadas (preenchimento sem contorno + contorno igual por cima): o contorno vai na outra
        metade = None
        if not item.cor and item.chave is not None:
            metade = next((s for s, i, _, _ in lidas if i is not item and i.chave == item.chave and i.cor), None)
        try:
            feito = ac_corel.gradiente_em_acrilico(ponte.app, forma, info, metade, item.ident in transp)
            if feito:            # '' = a metade de contorno é magenta (adesivo)
                log.append("%s: %s" % (item.rotulo, feito))
        except Exception as e:
            falhas += 1
            log.append("ERRO: o gradiente de %s não foi convertido (%s)" % (item.rotulo, e))
    return falhas


def preparar(ponte: Any, bitmap: Any = None, base: Any = None, limpeza: bool = False) -> dict:
    """A preparação num passo de desfazer só: limpeza, gradientes em cor chapada (acrílico), adesivos em
    bitmap e base automática. bitmap: {'dpi', 'modo_cor'} ou None. base: (nome, valores) ou None.
    Devolve {'linhas', 'diagnostico' (preenchimento lido por peça), 'falhas' (adesivos), 'gradientes'
    (que falharam), 'base' (nome criado ou ''), 'erro' (da base)}."""
    log: List[str] = []
    saida = {"linhas": log, "diagnostico": [], "falhas": 0, "gradientes": 0, "base": "", "erro": ""}
    with rt.etapa("preparação: conferir base e ler preenchimentos"):
        falta_base = base is not None and not tem_base(ponte)
        lidas = _gradientes(ponte)
        rt.nota("%d objeto(s) lido(s)" % len(lidas))
        transp, sem_leitura = transparentes(ponte)
    saida["diagnostico"] = [x[2] for x in lidas]
    if sem_leitura:
        saida["diagnostico"].append("Aviso: em %d peça(s) %s" % (sem_leitura, ac.TEXTO_SEM_TRANSPARENCIA))
    tem_gradiente = any(_a_achatar(f, i, info) for f, i, _, info in lidas)
    if not (limpeza or falta_base or tem_gradiente or _a_contornar(lidas, transp)
            or (bitmap and powerclips_pendentes(ponte))):
        return saida
    doc = ponte.doc
    doc.BeginCommandGroup(NOME_DESFAZER)
    try:
        if limpeza:
            with rt.etapa("preparação: limpeza"):
                _limpar(ponte, log)
                lidas = _gradientes(ponte)       # a limpeza junta metades e converte texto: lê de novo
                transp = transparentes(ponte)[0]
        with rt.etapa("preparação: achatar gradientes", total=len(lidas)):
            saida["gradientes"] = achatar_gradientes(ponte, lidas, log, transp)
            _contornar_transparentes(_a_contornar(lidas, transp), log)
        if bitmap:
            pendentes = powerclips_pendentes(ponte)
            with rt.etapa("preparação: adesivo/PowerClip em bitmap", total=len(pendentes)):
                _, saida["falhas"] = ac_corel.powerclips_em_bitmap(
                    ponte, pendentes, bitmap["dpi"], bitmap["modo_cor"], log.append)
        if falta_base:
            nome, valores = base
            trofeu = caixa_do_trofeu(ponte)
            if trofeu is None:
                log.append("Base automática não criada: não há peça com material na página.")
            else:
                try:
                    retangulos = bases.calcular(trofeu, valores)
                    criar_base(ponte, retangulos, nome)
                    saida["base"] = nome
                    log.extend(_linhas_base(nome, retangulos))
                except Exception as e:
                    saida["erro"] = str(e)
                    log.append("ERRO: não criei a base (%s)" % e)
    finally:
        doc.EndCommandGroup()
    _tentar(lambda: ponte.app.Refresh())
    return saida


def ignorar_selecao(ponte: Any) -> int:
    """Move a seleção para uma camada oculta e que não imprime (fora do SVG e das contas). Nada é
    apagado; um Ctrl+Z (ou arrastar de volta no Gerenciador de objetos) desfaz."""
    colecao = _tentar(lambda: ponte.doc.SelectionRange)
    if colecao is None:
        colecao = ponte.app.ActiveSelectionRange
    formas = _itens(colecao)
    if not formas:
        return 0
    pagina = ponte.pagina
    ativa = _tentar(lambda: pagina.ActiveLayer)
    ponte.doc.BeginCommandGroup(NOME_DESFAZER_IGNORAR)
    try:
        camada = next((c for c in _itens(pagina.Layers)
                       if _tentar(lambda: str(c.Name), "") == NOME_CAMADA_FORA), None)
        if camada is None:
            camada = pagina.CreateLayer(NOME_CAMADA_FORA)
        camada.Visible = True
        try:
            for s in formas:
                s.MoveToLayer(camada)
        finally:
            camada.Printable = False
            camada.Visible = False
            if ativa is not None:
                _tentar(lambda: ativa.Activate())
    finally:
        ponte.doc.EndCommandGroup()
    _tentar(lambda: ponte.app.Refresh())
    return len(formas)


def limpar(ponte: Any) -> List[str]:
    """Texto em curvas, junta as metades (preenchimento + contorno), apaga linhas soltas e objetos
    invisíveis e achata os gradientes. Um Ctrl+Z desfaz tudo. Toda ação (e toda falha) sai no log."""
    return preparar(ponte, limpeza=True)["linhas"]


def _limpar(ponte: Any, log: List[str]) -> None:
    """A limpeza, sem abrir passo de desfazer (quem chama abre)."""
    for n, (s, _) in enumerate(formas_da_pagina(ponte), start=1):
        if _tentar(lambda: int(s.Type)) == CDR_TEXTO and _livre(s):
            nome = nome_forma(s) or "objeto %d" % n
            try:
                s.ConvertToCurves()
                log.append("Texto em curvas: %s" % nome)
            except Exception as e:
                log.append("ERRO: não converti o texto %s (%s)" % (nome, e))

    lidas = []
    for n, (s, pai) in enumerate(formas_da_pagina(ponte), start=1):
        item = ler_item(s, n)
        if item is not None:
            lidas.append((item, s, _tentar(lambda: int(pai.StaticID)) if pai is not None else None))

    com_material = {i.chave for i, _, _ in lidas if cf.ptm.identificar_material(i.cor)} - {None}
    usadas: set = set()
    for item, contorno, pai in lidas:
        if (not cf.ptm.identificar_material(item.cor) or item.preenchido or item.chave is None
                or not _livre(contorno)):
            continue
        for outro, metade, pai2 in lidas:
            if (outro.chave == item.chave and pai2 == pai and not outro.cor and outro.preenchido
                    and outro.ident not in usadas and _apagavel(metade)):
                try:
                    contorno.Fill.CopyAssign(metade.Fill)
                    if int(contorno.Fill.Type) == SEM_PREENCHIMENTO:
                        raise RuntimeError("o preenchimento não foi copiado")
                    log.append("Juntei o preenchimento de %s no contorno de %s (apaguei %s)" % (
                        outro.rotulo, item.rotulo, outro.rotulo))
                    usadas.add(outro.ident)
                    metade.Delete()
                except Exception as e:
                    log.append("ERRO: não juntei %s com %s (%s)" % (outro.rotulo, item.rotulo, e))
                break

    for item, s, _ in lidas:
        if item.ident in usadas or item.texto or not _apagavel(s):
            continue
        invisivel = not item.cor and not item.preenchido
        # '?' = contorno que não deu para ler: nunca é motivo para apagar
        linha = cf.classificar(item, com_material) == "linha" and item.cor != "?"
        if invisivel or linha:
            tipo = "objeto invisível" if invisivel else "linha solta"
            try:
                log.append("Apaguei %s: %s (%.1f x %.1f mm)" % (tipo, item.rotulo, item.largura_mm,
                                                                item.altura_mm))
                s.Delete()
            except Exception as e:
                log[-1] = "ERRO: não apaguei %s %s (%s)" % (tipo, item.rotulo, e)


def exportar_svg(ponte: Any, destino: str, mostrar_janela: bool = False) -> bool:
    """Exporta a página ativa para 'destino'. False se o usuário cancelou a janela do Corel."""
    with rt.etapa("exportação do SVG"):
        with rt.com("ExportEx (prepara o filtro)"):
            filtro = ponte.doc.ExportEx(destino, _constante("cdrSVG", CDR_SVG),
                                        _constante("cdrCurrentPage", CDR_PAGINA_ATUAL))
        if mostrar_janela and filtro.HasDialog and not filtro.ShowDialog():
            return False
        with rt.com("Finish (grava o SVG)"):
            filtro.Finish()
    return True
