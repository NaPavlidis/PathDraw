"""Ponte COM fina das duas funções de acabamento (a lógica pura está em nesting/acabamento.py):

1. organizar_adesivo: agrupa os objetos em PILHAS (um em cima/dentro do outro; objetos separados formam
   pilhas separadas). Em cada pilha: copia a peça de BAIXO (a base, só a forma, no mesmo lugar), converte
   TODOS os objetos da pilha num só bitmap (fundo opaco, sem transparência: o PowerClip já recorta) e põe esse bitmap em PowerClip dentro da
   cópia da base, sem deslocar nada. Resultado: um objeto por pilha. Os originais só são apagados depois
   de o resultado ser conferido; se algo falhar, o original fica intacto e o que foi criado é apagado.
2. preparar_svg: cores do PathToMesh. PowerClip: só o contorno vira MAGENTA. Os demais: sem contorno ->
   contorno branco; sem preenchimento -> preenchimento preto; cores que já existem não mudam. Gradiente
   vira cor chapada (média) com contorno de acrílico. A regra antiga (fundo por tamanho) fica como opção
   desligada (`regras_antigas`).

Tudo dentro de um BeginCommandGroup/EndCommandGroup (um Ctrl+Z desfaz). Chamar dentro de
PonteCorel.em_milimetros(). Os números das enumerações do Corel são lidos de win32com.client.constants
quando existem; os padrões abaixo são a reserva (a confirmar no Windows).
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

import registro_tempo as rt
from corel import CDR_GRUPO, _filhos_do_grupo, _itens, _tentar, nome_forma, sem_redesenho
from nesting import acabamento as ac
from nesting.contorno import checar_cancelamento

NOME_DESFAZER_ADESIVO = "PathDraw: organizar adesivo"
NOME_DESFAZER_SVG = "PathDraw: pronto para SVG"
NOME_DESFAZER_ADESIVO_SVG = "PathDraw: transformar em adesivo (SVG)"
TOLERANCIA_BITMAP_MM = 0.2      # quanto a caixa do bitmap pode diferir da do recipiente do adesivo

# reserva das enumerações do Corel (a confirmar no Windows; as constantes do win32com têm prioridade)
PADROES_ENUM = {
    "cdrCMYKColorImage": 5, "cdrRGBColorImage": 4, "cdrNormalAntiAliasing": 1,
    "cdrBitmapShape": 5, "cdrNoFill": 0, "cdrUniformFill": 1, "cdrFountainFill": 2,
    "cdrOutline": 1, "cdrNoOutline": 0, "cdrTriggerNone": 0,
    # cdrColorType (Color.Type): reserva só se o typelib não responder; a confirmar no Windows. Os valores
    # antigos (CMYK=5, RGB=4) estavam errados: no Corel real o CMYK não era reconhecido e era reconvertido.
    "cdrColorCMYK": 2, "cdrColorCMYK255": 3, "cdrColorCMY": 4, "cdrColorRGB": 5,
}

# Na coleção Shapes da página, o item 1 é o objeto de CIMA (a confirmar no Windows; se for o contrário,
# troque para False: só isso muda a escolha da base).
PRIMEIRO_ITEM_E_O_TOPO = True

CDR_TEXTO = 6      # cdrTextShape (texto artístico e de parágrafo)
TIPOS_OPACOS = (CDR_TEXTO, CDR_GRUPO)
CDR_GRUPO_CONTORNO = 13   # cdrContourGroupShape: o grupo gerado pelo efeito Contorno (visto nos logs do usuário)
MAX_ANINHAMENTO_SIMBOLO = 20    # símbolo dentro de símbolo/grupo: limite de segurança contra laço

# Só os valores CONFIRMADOS no CorelDRAW do usuário; qualquer outro vira "Tipo N" no rótulo.
NOMES_TIPO = {6: "Texto", 7: "Grupo", 23: "Símbolo"}

# Tipos de objeto comuns (1..7: retângulo, elipse, curva, polígono, bitmap, texto, grupo): nunca são símbolo
# e não gastam a sondagem. 23 = símbolo confirmado no Corel do usuário; 21 também é aceito (pedido).
TIPOS_COMUNS = (1, 2, 3, 4, 5, 6, 7)
_TIPOS_SIMBOLO = {23, 21}       # cache do lote: tipos descobertos/aceitos como instância de símbolo
_TIPOS_NAO_SIMBOLO: set = set()  # cache: tipos sondados cujo shape.Symbol veio vazio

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


def _e_simbolo(forma: Any) -> bool:
    """Instância de símbolo? Lê Shape.Type (uma chamada; não lê curvas). Tipo 1-7: não. Tipo já aceito
    (23, 21, a constante do typelib ou descoberto antes): sim. Tipo desconhecido: UMA sondagem de
    shape.Symbol (existe e não é None => símbolo), guardada em cache para o resto do lote."""
    tipo = _tentar(lambda: int(forma.Type))
    if tipo is None or tipo in TIPOS_COMUNS:
        return False
    if tipo in _TIPOS_SIMBOLO:
        return True
    if tipo in _TIPOS_NAO_SIMBOLO:
        return False
    try:
        from win32com.client import constants
        if tipo == int(constants.cdrSymbolShape):
            _TIPOS_SIMBOLO.add(tipo)
            return True
    except Exception:
        pass
    try:
        simb = forma.Symbol
    except Exception:
        return False              # sem Symbol (ou falha de leitura): não é símbolo; sem cache negativo
    if simb is not None:
        _TIPOS_SIMBOLO.add(tipo)
        return True
    _TIPOS_NAO_SIMBOLO.add(tipo)
    return False


def reiniciar_cache_tipos() -> None:
    """Esquece o que foi descoberto por sondagem (o aceito de fábrica, 23 e 21, fica)."""
    _TIPOS_SIMBOLO.intersection_update({23, 21})
    _TIPOS_NAO_SIMBOLO.clear()


def _reverter_uma(forma: Any) -> List[Any]:
    """Reverte UMA instância de símbolo em objetos comuns (a definição na biblioteca do documento e as
    outras instâncias não são tocadas) e devolve as shapes resultantes, no lugar da instância.
    Shape.Symbol.RevertToShapes() é o nome pedido; se esta versão não o tiver, tenta Shape.RevertToShapes()."""
    try:
        res = forma.Symbol.RevertToShapes()
    except Exception:
        res = forma.RevertToShapes()
    if res is None:
        raise ErroPeca("a reversão do símbolo não devolveu objetos")
    if hasattr(res, "Count") and hasattr(res, "Item"):
        itens = _itens(res)
    else:
        itens = [res]
    if not itens:
        raise ErroPeca("a reversão do símbolo não devolveu objetos")
    return itens


class _Renovador:
    """Depois que uma instância é revertida, as referências COM capturadas antes podem ficar inválidas
    (E_FAIL). Por isso tudo é guardado por StaticID e a referência é PEGA DE NOVO na página (varredura
    única, refeita só depois de cada reversão e só quando alguém precisa dela)."""

    def __init__(self, ponte: Any) -> None:
        self.ponte = ponte
        self.mapa: Optional[Dict[Any, Any]] = None
        self.houve_reversao = False

    def revertido(self) -> None:
        self.houve_reversao = True
        self.mapa = None

    def _varrer(self) -> Dict[Any, Any]:
        mapa: Dict[Any, Any] = {}

        def desce(lista: List[Any], prof: int) -> None:
            for s in lista:
                mapa[_sid(s)] = s
                if prof < MAX_ANINHAMENTO_SIMBOLO:
                    desce(_filhos_do_grupo(s), prof + 1)
        desce(_tentar(lambda: _itens(self.ponte.pagina.Shapes), []) or [], 0)
        return mapa

    def achar(self, sid: Any, reserva: Any) -> Any:
        """A referência atual da forma de StaticID `sid` (a `reserva` se não houve reversão ou não achou)."""
        if not self.houve_reversao:
            return reserva
        if self.mapa is None:
            self.mapa = self._varrer()
        return self.mapa.get(sid, reserva)


def _reverter_arvore(ren: _Renovador, sid: Any, reserva: Any, log: Log, falhos: List[Any], profundidade: int,
                     feitos: List[int]) -> List[Tuple[Any, Any]]:
    """Devolve [(StaticID, referência)] do que fica no lugar da forma: ela mesma (comum ou grupo, com os
    símbolos de dentro já revertidos) ou as shapes da reversão (revertidas de novo se forem símbolo).
    Cada forma é achada de novo pelo StaticID antes de ser usada. Se a reversão falhar, devolve a própria
    forma e anota o StaticID em `falhos` (o original fica intacto)."""
    forma = ren.achar(sid, reserva)
    if profundidade > MAX_ANINHAMENTO_SIMBOLO:
        falhos.append(sid)
        log("Aviso: símbolo aninhado fundo demais; o objeto foi deixado como estava.")
        return [(sid, forma)]
    tipo = _tentar(lambda: int(forma.Type))
    if _e_simbolo(forma):
        try:
            novos = _reverter_uma(forma)
            # os StaticID dos novos são lidos já, antes de qualquer outra reversão
            ids_novos = [_sid(n) for n in novos]
        except Exception as e:
            falhos.append(sid)
            log("Aviso: etapa 'revertendo símbolo' falhou (%s: %s); a pilha dele será pulada." % (
                type(e).__name__, e))
            return [(sid, forma)]
        ren.revertido()
        feitos[0] += 1
        saida: List[Tuple[Any, Any]] = []
        for n, i in zip(novos, ids_novos):
            saida.extend(_reverter_arvore(ren, i, n, log, falhos, profundidade + 1, feitos))
        return saida
    if tipo == CDR_GRUPO:
        # desce só para achar símbolos; os filhos revertidos continuam dentro do grupo
        antes = len(falhos)
        filhos = _filhos_do_grupo(forma)
        ids_filhos = [_sid(c) for c in filhos]               # antes de reverter qualquer filho
        for c, i in zip(filhos, ids_filhos):
            _reverter_arvore(ren, i, c, log, falhos, profundidade + 1, feitos)
        if len(falhos) > antes:
            falhos.append(sid)
    return [(sid, forma)]


def reverter_simbolos(formas: List[Any], log: Log, ponte: Any = None) -> Tuple[List[Any], List[Any], int]:
    """Troca cada instância de símbolo da seleção pelos objetos comuns (mesma posição e ordem), mantendo a
    ordem da lista. Primeiro TODAS as reversões (por StaticID, pegando a referência de novo a cada uma);
    só depois a lista final é recapturada. Devolve (nova lista, instâncias que falharam, quantas foram
    revertidas). `ponte` None: sem recaptura (referências usadas como vieram)."""
    ren = _Renovador(ponte)
    if ponte is None:
        ren.achar = lambda sid, reserva: reserva          # type: ignore[assignment]
    sids = [_sid(f) for f in formas]                       # todos lidos ANTES da primeira reversão
    falhos: List[Any] = []
    feitos = [0]
    ordem: List[Tuple[Any, Any]] = []
    for f, s in zip(formas, sids):
        ordem.extend(_reverter_arvore(ren, s, f, log, falhos, 0, feitos))
    if not feitos[0]:
        return [f for _, f in ordem], [f for s, f in ordem if s in falhos], 0
    # recaptura final: referências novas de tudo o que fica na lista
    nova = [ren.achar(s, f) for s, f in ordem] if ponte is not None else [f for _, f in ordem]
    return nova, [ren.achar(s, f) for s, f in ordem if s in falhos], feitos[0]


def _e_efeito_contorno(efeito: Any) -> bool:
    """O efeito é um Contorno (Contour)? Com o typelib, pela constante; sem ele, pela propriedade .Contour."""
    try:
        from win32com.client import constants
        return int(efeito.Type) == int(constants.cdrContour)
    except Exception:
        return _tentar(lambda: efeito.Contour) is not None


def _efeitos_contorno(forma: Any, profundidade: int = 0) -> List[Any]:
    """Os efeitos Contorno da forma e das formas de dentro dela (grupos). Só lê."""
    efeitos = _tentar(lambda: _itens(forma.Effects), []) or []
    tipo = _tentar(lambda: int(forma.Type))
    if not efeitos and tipo == CDR_GRUPO_CONTORNO:
        # o grupo gerado, selecionado sem o objeto de controle
        efeitos = [e for e in [_tentar(lambda: forma.Effect)] if e is not None]
    achados = [e for e in efeitos if _e_efeito_contorno(e)]
    if tipo == CDR_GRUPO and profundidade < MAX_ANINHAMENTO_SIMBOLO:
        for filho in _filhos_do_grupo(forma):
            achados.extend(_efeitos_contorno(filho, profundidade + 1))
    return achados


def separar_contornos(formas: List[Any], log: Log, ponte: Any) -> Tuple[List[Any], List[Any], int]:
    """Separa (Effect.Separate) os efeitos Contorno da seleção, para o objeto de controle e o contorno
    gerado virarem objetos comuns e entrarem os DOIS nas pilhas. O que surgir na página entra na lista.
    Devolve (nova lista, formas que não separaram, quantos efeitos foram separados)."""
    com_efeito = [(f, e) for f, e in ((f, _efeitos_contorno(f)) for f in formas) if e]
    if not com_efeito:
        return formas, [], 0
    # o grupo gerado (Type 13) fica por último: separar pelo objeto de controle já o resolve
    com_efeito.sort(key=lambda fe: _tentar(lambda: int(fe[0].Type)) == CDR_GRUPO_CONTORNO)

    def pagina() -> Dict[Any, Any]:
        return {_sid(s): s for s in _itens(ponte.pagina.Shapes)}

    sids = [_sid(f) for f in formas]
    antes = pagina()
    falhos: List[Any] = []
    feitos = 0
    gerados: List[Any] = []        # o contorno gerado já está na página, mesmo sem estar selecionado
    for forma, efeitos in com_efeito:
        sid = sids[next(i for i, f in enumerate(formas) if f is forma)]
        e_grupo = _tentar(lambda: int(forma.Type)) == CDR_GRUPO_CONTORNO
        if e_grupo and feitos and (sid not in pagina() or _tentar(lambda: int(forma.Type)) != CDR_GRUPO_CONTORNO):
            continue                                   # já separado pelo objeto de controle
        for efeito in efeitos:
            try:
                grupo = _tentar(lambda: efeito.Contour.ContourGroup)
                sid_grupo = None if grupo is None else _sid(grupo)
                faixa = efeito.Separate()
                gerados.extend(_tentar(lambda: [_sid(s) for s in _itens(faixa)], []) or [])
                if sid_grupo is not None:
                    gerados.append(sid_grupo)
                feitos += 1
            except Exception as e:
                if e_grupo and feitos:
                    continue
                falhos.append(sid)
                log("Aviso: etapa 'separando contorno' falhou (%s: %s); a pilha dele será pulada." % (
                    type(e).__name__, e))
    depois = pagina()                                  # referências novas
    nova = ac.montar_lista_apos_separar(sids, list(antes), list(depois), gerados)
    return [depois[s] for s in nova], [depois[s] for s in nova if s in falhos], feitos


def _preparar_copia(copia: Any, criados: List[Any], log: Log, rotulo: str) -> List[Any]:
    """Prepara UMA cópia (nunca o original) para o bitmap: texto vira curvas e a caneta de contorno vira
    objeto. Devolve TODOS os objetos resultantes, de baixo para cima. Se o Corel recusar, a cópia segue
    como está (o bitmap também desenha texto e contorno)."""
    tipo = _tentar(lambda: int(copia.Type))
    if tipo == CDR_TEXTO:
        _tentar(lambda: copia.ConvertToCurves())
    if tipo == CDR_GRUPO or not _tem_contorno(copia):
        return [copia]
    atras = bool(_tentar(lambda: copia.Outline.BehindFill, False))
    try:
        traco = copia.Outline.ConvertToObject()
    except Exception as e:
        log("Aviso: %s: não converti a caneta de contorno em objeto (%s); ela vai direto para o bitmap." % (
            rotulo, type(e).__name__))
        return [copia]
    if traco is None:
        return [copia]
    criados.append(traco)
    partes = [traco, copia] if atras else [copia, traco]
    # sem preenchimento, o Corel pode trocar a cópia pelo traço: só segue o que ainda existe
    return [p for p in partes if p is traco or _tentar(lambda p=p: p.StaticID) is not None]


def _e_powerclip(forma: Any) -> bool:
    return _tentar(lambda: forma.PowerClip) is not None


# ------------------------------------------------------------------ função 1: adesivo
def modo_cor_documento(doc: Any, modo: str, log: Log) -> str:
    """'cmyk' ou 'rgb': o pedido, ou (auto) o do documento; se não der para ler, CMYK (com aviso)."""
    if modo in ("cmyk", "rgb"):
        return modo
    # o nome muda conforme a versão do Corel: tenta cada um (e, no ColorContext, seus campos) com try
    candidatos = [(doc, "ColorMode"), (doc, "PrimaryColorMode"), (doc, "ColorSpace"), (doc, "ColorContext")]
    ctx = _tentar(lambda: doc.ColorContext)
    if ctx is not None:
        candidatos += [(ctx, n) for n in ("ColorSpace", "ColorMode", "PrimaryColorMode", "Type", "Name")]
    for obj, nome in candidatos:
        bruto = _tentar(lambda obj=obj, nome=nome: getattr(obj, nome))
        if bruto is None:
            continue
        v = str(bruto).lower()
        if "rgb" in v:
            return "rgb"
        if "cmyk" in v:
            return "cmyk"
        try:                                      # valor numérico: compara com as constantes do typelib
            from win32com.client import constants
            n = int(bruto)
            for cn, r in (("cdrColorRGB", "rgb"), ("cdrColorCMYK", "cmyk"),
                          ("cdrRGBColorImage", "rgb"), ("cdrCMYKColorImage", "cmyk")):
                if n == int(getattr(constants, cn)):
                    return r
        except Exception:
            pass
    log("Aviso: o modo de cor do documento não pôde ser lido; o bitmap sai em CMYK "
        "(use o modo de cor 'rgb' se o documento for RGB).")
    return "cmyk"


def _ordem_de_baixo_para_cima(ponte: Any, formas: List[Any], reg: Log,
                              sids: Optional[List[Any]] = None) -> List[Any]:
    """As formas na ordem de empilhamento, da de BAIXO para a de CIMA (lida da coleção Shapes da página).
    Quem não for achado lá mantém a ordem da seleção, depois dos achados.
    `sids`: os StaticID das `formas` já lidos (evita ler de novo)."""
    sids = sids if sids is not None else [_sid(f) for f in formas]
    pos: Dict[Any, int] = {}
    colecao = _tentar(lambda: _itens(ponte.pagina.Shapes), []) or []
    n = len(colecao)
    for k, s in enumerate(colecao):
        pos[_sid(s)] = (n - k) if PRIMEIRO_ITEM_E_O_TOPO else (k + 1)    # 1 = a de baixo
    achadas = [(s, f) for s, f in zip(sids, formas) if s in pos]
    if len(achadas) < len(formas):
        reg("Aviso: a ordem de empilhamento de %d objeto(s) não pôde ser lida; vale a ordem da seleção." % (
            len(formas) - len(achadas)))
    achadas.sort(key=lambda sf: pos[sf[0]])
    return [f for _, f in achadas] + [f for s, f in zip(sids, formas) if s not in pos]


def _conteudo_powerclip(forma: Any) -> List[Any]:
    """Os objetos dentro do PowerClip da forma ([] se não for recipiente ou estiver vazio)."""
    pc = _tentar(lambda: forma.PowerClip)
    if pc is None:
        return []
    return _tentar(lambda: _itens(pc.Shapes), None) or _tentar(lambda: _itens(pc), []) or []


def _apagar_contando(formas: List[Any]) -> int:
    """Apaga e devolve quantas NÃO deu para apagar."""
    erros = 0
    for s in formas:
        try:
            s.Delete()
        except Exception:
            erros += 1
    return erros


def _limpar_powerclip(forma: Any, log: Log, rotulo: str, criados: Optional[List[Any]] = None,
                      rodadas: int = 6) -> int:
    """Apaga TODO o conteúdo de PowerClip da CÓPIA da base (inclusive PowerClip aninhado e conteúdo
    travado), para ela receber só o bitmap novo. Devolve quantos objetos foram apagados. Se sobrar
    conteúdo, levanta ErroPeca (a pilha falha e o original fica intacto: melhor que um adesivo com lixo
    dentro). Nunca mexe no original: só é chamada na cópia."""
    total = 0
    sobras = 0
    for _ in range(rodadas):
        pc = _tentar(lambda: forma.PowerClip)
        antes = _conteudo_powerclip(forma)
        if pc is None or not antes:
            break
        # conteúdo travado: destrava (o nome da propriedade varia entre versões)
        for nome in ("ContentsLocked", "ContentLocked", "Locked"):
            _tentar(lambda nome=nome: setattr(pc, nome, False))
        for s in antes:
            _tentar(lambda s=s: setattr(s, "Locked", False))
        # 1) tira o conteúdo do recipiente e apaga o que saiu (o que saiu pode ser PowerClip também:
        #    apagar o recipiente aninhado leva o conteúdo dele junto)
        saiu = _tentar(lambda: _itens(pc.ExtractShapes()), None)
        if saiu:
            if criados is not None:
                criados.extend(saiu)               # se a pilha falhar, a limpeza geral tenta apagar de novo
            sobras += _apagar_contando(saiu)
        # 2) o que ainda ficou: tenta ClearContents e, por fim, apagar os itens um a um
        if _conteudo_powerclip(forma):
            _tentar(lambda: pc.ClearContents())
        resto = _conteudo_powerclip(forma)
        if resto:
            sobras += _apagar_contando(resto)
        depois = _conteudo_powerclip(forma)
        total += len(antes) - len(depois)
        if len(depois) >= len(antes):
            break                                  # nada mudou: não adianta repetir
    if _conteudo_powerclip(forma) or sobras:
        log("Aviso: %s: não consegui apagar o conteúdo antigo do PowerClip da cópia da base "
            "(travado ou formato não tratado)." % rotulo)
        raise ErroPeca("o PowerClip da base tem conteúdo antigo que não pôde ser apagado")
    if total:
        log("Aviso: %s: a base tinha PowerClip; %d objeto(s) antigo(s) foram tirados da CÓPIA "
            "(o bitmap já os inclui; o original da base não foi tocado)." % (rotulo, total))
    return total


def _forma_unica(copia: Any, criados: List[Any], log: Log, rotulo: str) -> Any:
    """A cópia da base como UM objeto (o recipiente do PowerClip), SEM conteúdo de PowerClip antigo.
    Grupo: as partes são soldadas."""
    if _tentar(lambda: int(copia.Type)) != CDR_GRUPO:
        _limpar_powerclip(copia, log, rotulo, criados)
        return copia
    folhas = _itens(copia.UngroupAll())
    criados.extend(folhas)
    for fl in folhas:
        _limpar_powerclip(fl, log, rotulo, criados)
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
    # A seleção do usuário foi guardada UMA vez no início do lote e é restaurada no fim (organizar_adesivo):
    # aqui só se usa a seleção como ferramenta, sempre começando do zero, e se deixa limpa.
    try:
        _tentar(lambda: doc.ClearSelection())
        for c in copias:
            c.AddToSelection()
        return app.ActiveSelectionRange.Group()
    finally:
        _tentar(lambda: doc.ClearSelection())


def descrever_forma(forma: Any, caixa: Optional[ac.Caixa] = None) -> str:
    """'Nome' (ou o tipo, se não tiver nome) + posição e tamanho em mm: 'Curva @ 10.0,50.0 20.0x30.0'.
    `caixa` (já lida): evita reler posição e tamanho no Corel."""
    nome = nome_forma(forma)
    if not nome:
        tipo = _tentar(lambda: int(forma.Type))
        nome = NOMES_TIPO.get(tipo) or ("Tipo %d" % tipo if tipo is not None else "objeto")
    if caixa is not None:
        return "%s @ %.1f,%.1f %.1fx%.1f" % (nome, caixa[0], caixa[1], caixa[2] - caixa[0], caixa[1] - caixa[3])
    try:
        x, y = float(forma.LeftX), float(forma.TopY)
    except Exception:
        try:
            x, y = float(forma.PositionX), float(forma.PositionY)
        except Exception:
            return nome
    tam = _tentar(lambda: " %.1fx%.1f" % (float(forma.SizeWidth), float(forma.SizeHeight)), "") or ""
    return "%s @ %.1f,%.1f%s" % (nome, x, y, tam)


def _desfazer_simbolo(recipiente: Any, criados: List[Any], log: Log, rotulo: str) -> Any:
    """Se a cópia da base ainda é uma instância de símbolo, reverte-a e devolve a forma única comum
    (várias partes são soldadas). Se já é comum, devolve o mesmo objeto."""
    if not _e_simbolo(recipiente):
        return recipiente
    novos = _reverter_uma(recipiente)
    criados.extend(novos)
    log("Aviso: %s: a cópia da base ainda era símbolo; foi revertida antes do PowerClip." % rotulo)
    if len(novos) == 1:
        unico = novos[0]
        if _e_simbolo(unico):
            return _desfazer_simbolo(unico, criados, log, rotulo)
        return _forma_unica(unico, criados, log, rotulo)
    res = novos[0]
    for outra in novos[1:]:
        novo = outra.Weld(res, False, False)
        if novo is None:
            raise ErroPeca("não consegui unir (soldar) as partes da base revertida")
        criados.append(novo)
        res = novo
    return res


def _mesma_caixa(a: ac.Caixa, b: ac.Caixa, tol: float = TOLERANCIA_BITMAP_MM) -> bool:
    return all(abs(x - y) <= tol + 1e-9 for x, y in zip(a, b))


def _medidas(caixa: ac.Caixa) -> Tuple[float, float]:
    return caixa[2] - caixa[0], caixa[1] - caixa[3]


def _ajustar_bitmap(bmp: Any, alvo: ac.Caixa, criados: List[Any], log: Log, rotulo: str) -> Any:
    """Deixa o bitmap com EXATAMENTE a caixa do recipiente (`alvo`). Maior: recorta onde ele está (não
    centraliza antes: o que sobra pode estar de um lado só). Diferença pequena que reste: ajusta o
    tamanho. Diferença grande: ErroPeca (o original fica). Devolve o bitmap (o recorte pode trocá-lo)."""
    largura, altura = _medidas(alvo)
    w, h = _medidas(_caixa(bmp))
    if max(w - largura, h - altura) > TOLERANCIA_BITMAP_MM:
        log("Aviso: %s: o bitmap saiu %.1f x %.1f mm e o recipiente mede %.1f x %.1f mm; recortando." % (
            rotulo, w, h, largura, altura))
        try:
            janela = bmp.Layer.CreateRectangle(*alvo)
            criados.append(janela)
            recorte = janela.Intersect(bmp, False, False)
            if recorte is not None:
                criados.append(recorte)
                bmp = recorte
                _tentar(lambda: recorte.Bitmap.Crop())      # descarta os pixels de fora, se a versão tiver
        except Exception as e:
            log("Aviso: %s: o CorelDRAW não recortou o bitmap (%s)." % (rotulo, type(e).__name__))
        w, h = _medidas(_caixa(bmp))
    sobra = max(abs(w - largura), abs(h - altura))
    if sobra > TOLERANCIA_BITMAP_MM:
        if sobra > max(1.0, 0.02 * max(largura, altura)):
            raise ErroPeca("o bitmap ficou %.1f x %.1f mm e o recipiente mede %.1f x %.1f mm" % (
                w, h, largura, altura))
        bmp.SetSize(largura, altura)
        log("Aviso: %s: tamanho do bitmap ajustado em %.2f mm para ficar igual ao do recipiente." % (rotulo, sobra))
    dx, dy = ac.delta_centralizar(alvo, _caixa(bmp))
    if abs(dx) > 1e-4 or abs(dy) > 1e-4:
        bmp.Move(dx, dy)
    final = _caixa(bmp)
    if not _mesma_caixa(final, alvo):
        raise ErroPeca("a caixa do bitmap não ficou igual à do recipiente (%s x %s)" % (
            tuple(round(v, 2) for v in final), tuple(round(v, 2) for v in alvo)))
    return bmp


def _uma_pilha(ponte: Any, pilha: List[Any], dpi: int, modo: str, log: Log, rotulo: str,
               caixas: Optional[List[ac.Caixa]] = None, no_lugar: bool = False,
               nome_original: bool = False) -> Tuple[str, Any]:
    """`pilha` vem da de BAIXO (a base) para a de CIMA. Devolve (mensagem, objeto resultante).
    Não depende da seleção atual nem de índices de Shapes: só das referências recebidas.
    `caixas`: as caixas da pilha (na mesma ordem), já lidas no início do lote (sem reler no Corel).
    `no_lugar`: o resultado fica na MESMA ordem de empilhamento do original; `nome_original` (catálogo)
    mantém também o nome dele.
    O bitmap é o que se VÊ da duplicata inteira (sem o contorno da base) e tem a mesma caixa da base;
    o recipiente novo é só o formato da base, com o contorno original (sem magenta)."""
    doc = ponte.doc
    base = pilha[0]
    if caixas is None:
        caixas = [_caixa(f) for f in pilha]
    caixa_base = caixas[0]
    criados: List[Any] = []
    etapa = "copiando base"
    try:
        # (a) a cópia da base: só a forma, no mesmo lugar (recipiente do PowerClip)
        with rt.com("Duplicate (base) pilha %s" % rotulo.split(" (")[0]):
            copia_base = base.Duplicate(0, 0)
        criados.append(copia_base)
        recipiente = _forma_unica(copia_base, criados, log, rotulo)
        recipiente = _desfazer_simbolo(recipiente, criados, log, rotulo)
        # (b) cópias de TODOS os objetos da pilha (da base ao topo, para manter a ordem) viram UM bitmap
        etapa = "copiando objetos"
        copias = []
        for f in pilha:
            with rt.com("Duplicate pilha %s" % rotulo.split(" (")[0]):
                c = f.Duplicate(0, 0)
            criados.append(c)
            if f is base:
                if _tem_contorno(c):
                    c.Outline.Type = _enum("cdrNoOutline")      # o contorno fica só no recipiente
                # sem preenchimento, o bitmap sairia do tamanho do que há dentro: o fundo branco o completa
                if _tentar(lambda c=c: int(c.Fill.Type)) == _enum("cdrNoFill"):
                    _tentar(lambda c=c: c.Fill.ApplyUniformFill(ponte.app.CreateRGBColor(255, 255, 255)))
            partes = _preparar_copia(c, criados, log, rotulo)
            copias.extend(partes)
            # as cópias vão para a frente, uma a uma, da base ao topo: a ordem do grupo fica igual à da pilha
            # (não dependemos de onde o Duplicate põe a cópia)
            for p in partes:
                _tentar(lambda p=p: p.OrderToFront())
        if len(copias) > 1:
            etapa = "agrupando"
            alvo = _agrupar(ponte, copias, pilha)
            criados.append(alvo)
        else:
            alvo = copias[0]
        etapa = "convertendo bitmap"
        tipo = _enum("cdrCMYKColorImage" if modo == "cmyk" else "cdrRGBColorImage")
        with rt.com("ConvertToBitmapEx pilha %s (%d dpi)" % (rotulo.split(" (")[0], dpi)):
            bmp = alvo.ConvertToBitmapEx(tipo, False, False, dpi, _enum("cdrNormalAntiAliasing"), False, False, 100)
        bmp = bmp if bmp is not None else alvo
        criados.append(bmp)
        etapa = "ajustando o bitmap"
        bmp = _ajustar_bitmap(bmp, caixa_base, criados, log, rotulo)
        # (c) o bitmap em PowerClip dentro da cópia da base
        etapa = "powerclip"
        try:
            with rt.com("AddToPowerClip pilha %s" % rotulo.split(" (")[0]):
                bmp.AddToPowerClip(recipiente, _enum("cdrTriggerNone"))
        except Exception:
            # E_FAIL com a base ainda símbolo: reverte a cópia e tenta UMA vez de novo
            if not _e_simbolo(recipiente):
                raise
            recipiente = _desfazer_simbolo(recipiente, criados, log, rotulo)
            with rt.com("AddToPowerClip (2ª tentativa) pilha %s" % rotulo.split(" (")[0]):
                bmp.AddToPowerClip(recipiente, _enum("cdrTriggerNone"))
        final = _caixa(recipiente)
        if not ac.posicao_igual(caixa_base, final):
            raise ErroPeca("o resultado ficou fora da posição original (%s -> %s)" % (
                tuple(round(v, 2) for v in caixa_base), tuple(round(v, 2) for v in final)))
        etapa = "conferindo o bitmap"
        dentro = _conteudo_powerclip(recipiente)
        if len(dentro) != 1:
            raise ErroPeca("o PowerClip novo não ficou só com o bitmap")
        if not _mesma_caixa(_caixa(dentro[0]), final):          # o Corel pode ter reposicionado
            dentro[0].Move(*ac.delta_centralizar(final, _caixa(dentro[0])))
            if not _mesma_caixa(_caixa(dentro[0]), final):
                raise ErroPeca("o bitmap dentro do PowerClip não ficou com a caixa do recipiente")
        # o contorno NÃO é mexido: o recipiente é cópia da base e mantém o contorno original
        # (o magenta só entra ao converter para SVG)
        if no_lugar:
            etapa = "mantendo a ordem"
            recipiente.OrderFrontOf(base)
        recipiente.Name = (nome_original and nome_forma(base)) or ac.MARCA_ADESIVO
    except Exception as e:
        _apagar(list(reversed(criados)))
        tipos = [_tentar(lambda f=f: int(f.Type)) for f in pilha]
        raise ErroPeca("etapa '%s': %s: %s [Type dos objetos: %s]" % (
            etapa, type(e).__name__, e, ", ".join("?" if t is None else str(t) for t in tipos))) from e
    # resultado conferido: agora sim os originais saem e o que sobrou das cópias também
    # o resultado e o bitmap (dentro do PowerClip) não se apagam. Compara pela referência (barato); só
    # alvo/copia_base, que podem ser o MESMO objeto do Corel com outra referência, conferem o StaticID.
    manter_ref = {id(recipiente), id(bmp)}
    manter_sid = {_sid(recipiente), _sid(bmp)}
    _apagar([s for s in criados if id(s) not in manter_ref
             and not ((s is alvo or s is copia_base) and _sid(s) in manter_sid)])
    for f in pilha:
        _tentar(lambda f=f: f.Delete())
    return ("pilha %s: %d objeto(s) viraram 1 bitmap %d dpi %s em PowerClip dentro da cópia da base" % (
        rotulo, len(pilha), dpi, modo.upper())), recipiente


def organizar_adesivo(ponte: Any, formas: List[Any], dpi: int = ac.DPI_PADRAO, modo_cor: str = "auto",
                      log: Optional[Log] = None,
                      tol_sobreposicao: float = ac.TOLERANCIA_SOBREPOSICAO_MM,
                      cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Função 1, em LOTE robusto. `cancelar()` (opcional) é conferido só ENTRE etapas e entre pilhas; se der True
    levanta nesting.contorno.Cancelado (com `.passos` = passos de desfazer a refazer, 0 se nada mudou) depois de
    fechar o grupo de desfazer e religar o Corel. Sem `cancelar` nada muda. Devolve {'feitas' (pilhas), 'falhas' (pilhas), 'falhas_lista' (rótulos das
    pilhas com erro), 'linhas'}. Um passo de desfazer.
    - A lista de formas, as caixas e as pilhas são capturadas UMA vez, no início (referências, não índices
      de Shapes); cada pilha é processada isolada, sem ler a seleção atual nem a coleção Shapes.
    - Falha numa pilha: o que ela criou é apagado, o original fica e as outras seguem.
    - Optimization/EventsEnabled/ScreenUpdating ficam desligados no lote e são religados num finally.
    - No fim a seleção é restaurada: os resultados novos + os originais das pilhas que falharam.
    - `tol_sobreposicao` (mm): só conta como sobreposição quem invade mais que isso; encostar não junta."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    app, doc = ponte.app, ponte.doc
    reiniciar_cache_tipos()
    modo = modo_cor_documento(doc, ac.ler_modo_cor(modo_cor), reg)
    formas = list(formas)                              # captura única: nada novo entra nesta lista
    estado = {nome: _tentar(lambda nome=nome: getattr(app, nome)) for nome in
              ("Optimization", "EventsEnabled", "ScreenUpdating")}
    # o desfazer começa ANTES da reversão dos símbolos: tudo fica num passo só
    doc.BeginCommandGroup(NOME_DESFAZER_ADESIVO)
    try:
        return _organizar(ponte, formas, dpi, modo, reg, linhas, estado, tol_sobreposicao, cancelar)
    finally:
        doc.EndCommandGroup()
        _tentar(lambda: app.Refresh())


def _organizar(ponte: Any, formas: List[Any], dpi: int, modo: str, reg: Log, linhas: List[str],
               estado: Dict[str, Any], tol_sobreposicao: float,
               cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    app, doc = ponte.app, ponte.doc
    for nome, valor in (("Optimization", True), ("EventsEnabled", False), ("ScreenUpdating", False)):
        if estado[nome] is not None:               # só mexe no que existe nesta versão
            _tentar(lambda nome=nome, valor=valor: setattr(app, nome, valor))
    feitas = falhas = 0
    lista_falhas: List[str] = []
    resultados: List[Any] = []
    intactos: List[Any] = []
    n_rev = n_sep = 0

    def parar() -> None:
        # só há o que desfazer (1 passo: o grupo) se algo foi mesmo mudado; falha isolada já se limpa sozinha
        checar_cancelamento(cancelar, 1 if (n_rev or n_sep or feitas) else 0)
    try:
        parar()
        # símbolos da seleção viram objetos comuns (só instâncias da seleção; a definição fica)
        with rt.etapa("revertendo símbolos", total=len(formas)):
            formas, simbolos_falhos, n_rev = reverter_simbolos(formas, reg, ponte)
        if n_rev or simbolos_falhos:
            reg("%d símbolo(s) revertido(s) em objetos comuns%s." % (
                n_rev, "; %d não reverteu" % len(simbolos_falhos) if simbolos_falhos else ""))
        # efeito Contorno: controle e contorno gerado viram objetos comuns, os dois dentro das pilhas
        parar()
        sids_simbolos = {_sid(f) for f in simbolos_falhos}
        with rt.etapa("separando efeitos Contorno", total=len(formas)):
            formas, contornos_falhos, n_sep = separar_contornos(formas, reg, ponte)
        if n_sep:
            reg("%d efeito(s) Contorno separado(s)." % n_sep)
            simbolos_falhos = [f for f in formas if _sid(f) in sids_simbolos]
        parar()
        ids_falhos = {id(f) for f in simbolos_falhos}
        ids_contorno = {id(f) for f in contornos_falhos}
        with rt.etapa("lendo caixas e agrupando pilhas", total=len(formas)):
            caixas = [_caixa(f) for f in formas]
            pilhas = ac.agrupar_pilhas(caixas, tol_sobreposicao)    # SÓ caixas: nenhuma curva/contorno é lida aqui
            if any(len(p) > 1 for p in pilhas):
                sids = [_sid(f) for f in formas]               # cada StaticID é lido UMA vez
                pos_ordem = {id(f): k for k, f in enumerate(_ordem_de_baixo_para_cima(ponte, formas, reg, sids))}
            else:
                pos_ordem = {id(f): k for k, f in enumerate(formas)}
        reg("%d objeto(s) em %d pilha(s)." % (len(formas), len(pilhas)))
        etapa_pilhas = rt.abrir("adesivo/PowerClip: pilhas", total=len(pilhas))
        for n, indices in enumerate(pilhas):
            parar()                                    # entre pilhas, nunca no meio de uma
            rt.item(n + 1, len(pilhas), "PowerClip")
            rotulo = "%d" % (n + 1)
            try:
                ordenados = sorted(indices, key=lambda i: pos_ordem.get(id(formas[i]), 0))
                membros = [formas[i] for i in ordenados]
                rotulo = "%d (%s)" % (n + 1, "; ".join(descrever_forma(formas[i], caixas[i]) for i in ordenados))
                if any(id(formas[i]) in ids_falhos for i in indices):
                    raise ErroPeca("etapa 'revertendo símbolo': um símbolo da pilha não pôde ser revertido")
                if any(id(formas[i]) in ids_contorno for i in indices):
                    raise ErroPeca("etapa 'separando contorno': um efeito Contorno da pilha não pôde ser separado")
                # a pilha INTEIRA entra: base (mesmo que já seja PowerClip) + textos, curvas e o que estiver por cima
                msg, resultado = _uma_pilha(ponte, membros, dpi, modo, reg, rotulo, [caixas[i] for i in ordenados])
                reg(msg)
                resultados.append(resultado)
                feitas += 1
            except Exception as e:
                falhas += 1
                lista_falhas.append(rotulo)
                intactos.extend(formas[i] for i in indices)
                reg("pilha %s: ERRO, o original foi mantido (%s: %s)" % (rotulo, type(e).__name__, e))
        rt.fechar(etapa_pilhas)
    finally:
        rt.sem_item()
        for nome, valor in estado.items():
            if valor is not None:
                _tentar(lambda nome=nome, valor=valor: setattr(app, nome, valor))
        _tentar(lambda: doc.ClearSelection())
        for s in resultados + intactos:
            _tentar(lambda s=s: s.AddToSelection())
    reg("%d pilha(s): %d ok, %d erro%s" % (feitas + falhas, feitas, falhas,
                                           " (com erro: %s)" % "; ".join(lista_falhas) if lista_falhas else ""))
    return {"feitas": feitas, "falhas": falhas, "falhas_lista": lista_falhas, "linhas": linhas}


# ------------------------------------------------------------------ SVG com "Transformar em adesivo"
MOTIVO_FORA = "passa para fora do contorno do adesivo (mesmo que só uma parte)"
MOTIVO_BAIXO = "está por baixo do PowerClip (só entra o que está por cima)"
MOTIVO_SIMBOLO = "é um símbolo (não entra; use o ADESIVOS antes para reverter)"
MOTIVO_TRAVADO = "está travado ou em camada travada"
MOTIVO_FALHA = "a montagem do adesivo falhou (o PowerClip ficou como era)"


def _geometria_y_para_cima(forma: Any) -> Tuple[List[Any], List[Any]]:
    """(anéis, polígonos com furos) do contorno da forma, em mm com y PARA CIMA (o mesmo sistema das caixas).
    Qualquer falha na leitura = ([], []): quem chama cai na caixa."""
    from corel import ler_contorno_forma
    try:
        poligonos, _linhas, _esp, achou = ler_contorno_forma(forma)
    except Exception:
        return [], []
    if not achou or not poligonos:
        return [], []

    def vira(anel: Any) -> List[Tuple[float, float]]:
        return [(x, -y) for x, y in anel]

    polis = [(vira(ext), [vira(f) for f in furos]) for ext, furos in poligonos]
    aneis = [a for ext, furos in polis for a in [ext] + furos]
    return aneis, polis


def adesivo_para_svg(ponte: Any, formas: List[Any], dpi: int = ac.DPI_PADRAO, modo_cor: str = "auto",
                     log: Optional[Log] = None, tol: float = ac.TOLERANCIA_DENTRO_MM,
                     tol_sobreposicao: float = ac.TOLERANCIA_SOBREPOSICAO_MM,
                     cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Opção 'Transformar em adesivo' do botão SVG (roda na CÓPIA, antes das cores do SVG). `cancelar()`: só
    entre etapas e entre PowerClips; levanta Cancelado (`.passos` = 1 se algum PowerClip já foi montado).
    A regra do ADESIVOS em TODOS os PowerClips: os objetos POR CIMA do PowerClip que estão TOTALMENTE dentro do
    contorno dele (o recipiente; geometria da forma, folga `tol` mm) entram, e a pilha vira 1 bitmap em
    PowerClip no recipiente (`_uma_pilha`). Objeto que passa para fora, ainda que só uma parte, NÃO entra:
    continua como peça à parte. Um objeto vai para o PowerClip mais alto abaixo dele que o contém.
    Devolve {'formas' (a lista nova: o resultado no lugar do PowerClip, sem os objetos que entraram),
    'powerclips', 'feitos', 'falhas', 'entraram', 'a_parte' ({motivo: quantos}), 'linhas', 'resumo'}.
    Um passo de desfazer."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    formas = list(formas)
    saida: Dict[str, Any] = {"formas": formas, "powerclips": 0, "feitos": 0, "falhas": 0, "entraram": 0,
                             "a_parte": {}, "linhas": linhas, "resumo": ""}
    with rt.etapa("adesivo-svg: detectar PowerClips", total=len(formas)):
        pcs = [f for f in formas if _e_powerclip(f)]
    saida["powerclips"] = len(pcs)
    if not pcs:
        saida["resumo"] = "Transformar em adesivo: nenhum PowerClip na cópia; nada a transformar."
        reg(saida["resumo"])
        return saida
    app, doc = ponte.app, ponte.doc
    reiniciar_cache_tipos()
    with rt.etapa("adesivo-svg: modo de cor do documento"):
        modo = modo_cor_documento(doc, ac.ler_modo_cor(modo_cor), reg)
    with rt.etapa("adesivo-svg: ler caixas e StaticIDs", total=len(formas)):
        caixas = {id(f): _caixa(f) for f in formas}
        sids = [_sid(f) for f in formas]
    with rt.etapa("adesivo-svg: ordem de empilhamento"):
        ordem = _ordem_de_baixo_para_cima(ponte, formas, reg, sids)
    pos = {id(f): k for k, f in enumerate(ordem)}
    checar_cancelamento(cancelar)                      # ainda nada foi mudado no desenho
    membros: Dict[int, List[Any]] = {id(p): [] for p in pcs}
    reservado: Dict[int, int] = {}                     # objeto -> PowerClip que o levou
    motivo: Dict[int, str] = {}                        # objeto -> por que fica à parte
    tocam = set()                                      # objetos que se sobrepõem a algum PowerClip
    ids_pc = {id(p) for p in pcs}
    estado = {nome: _tentar(lambda nome=nome: getattr(app, nome)) for nome in
              ("Optimization", "EventsEnabled", "ScreenUpdating")}
    doc.BeginCommandGroup(NOME_DESFAZER_ADESIVO_SVG)
    resultados: Dict[int, Any] = {}
    try:
        for nome, valor in (("Optimization", True), ("EventsEnabled", False), ("ScreenUpdating", False)):
            if estado[nome] is not None:
                _tentar(lambda nome=nome, valor=valor: setattr(app, nome, valor))
        # Leitura de curvas/nós é a parte CARA (várias chamadas COM por segmento): só acontece quando a caixa
        # já deixou o objeto como candidato, no máximo UMA vez por objeto (cache), e é cronometrada.
        geo_cache: Dict[int, Tuple[List[Any], List[Any]]] = {}
        stats = {"leituras": 0, "atalho_retangulo": 0, "fora_pela_caixa": 0, "pares_testados": 0,
                 "pares_cruzam": 0, "tempo_geometria": 0.0}

        def geometria(forma: Any, nome: str) -> Tuple[List[Any], List[Any]]:
            if id(forma) not in geo_cache:
                t0 = time.perf_counter()
                with rt.com("ler curvas/nós (%s)" % nome):
                    geo_cache[id(forma)] = _geometria_y_para_cima(forma)
                stats["leituras"] += 1
                stats["tempo_geometria"] += time.perf_counter() - t0
            return geo_cache[id(forma)]

        with rt.etapa("adesivo-svg: sobreposição e dentro/fora (por caixa)", total=len(pcs)):
          for pc in sorted(pcs, key=lambda p: pos.get(id(p), 0), reverse=True):      # do mais alto para o mais baixo
            caixa_pc = caixas[id(pc)]
            for f in formas:
                if f is pc or id(f) in ids_pc or id(f) in reservado:
                    continue
                stats["pares_testados"] += 1
                if not ac.caixas_se_cruzam(caixa_pc, caixas[id(f)], tol_sobreposicao):
                    continue
                stats["pares_cruzam"] += 1
                tocam.add(id(f))
                if pos.get(id(f), 0) < pos.get(id(pc), 0):
                    motivo.setdefault(id(f), MOTIVO_BAIXO)
                    continue
                if _e_simbolo(f):
                    motivo[id(f)] = MOTIVO_SIMBOLO
                    continue
                if _tentar(lambda f=f: bool(f.Locked), False) or not _tentar(lambda f=f: bool(f.Layer.Editable), True):
                    motivo[id(f)] = MOTIVO_TRAVADO
                    continue
                caixa_f = caixas[id(f)]
                tol_c = tol
                if (caixa_f[0] < caixa_pc[0] - tol_c or caixa_f[2] > caixa_pc[2] + tol_c
                        or caixa_f[1] > caixa_pc[1] + tol_c or caixa_f[3] < caixa_pc[3] - tol_c):
                    stats["fora_pela_caixa"] += 1          # a caixa já passa do recipiente: nem lê curva alguma
                    motivo[id(f)] = MOTIVO_FORA
                    continue
                poligonos_pc = geometria(pc, descrever_forma(pc, caixa_pc))[1]
                ret_pc = ac.caixa_se_retangulo(poligonos_pc)
                if ret_pc is not None and ac.caixa_dentro(caixa_f, ret_pc):
                    stats["atalho_retangulo"] += 1         # recipiente retangular e a caixa cabe: dentro, sem ler f
                    membros[id(pc)].append(f)
                    reservado[id(f)] = id(pc)
                    motivo.pop(id(f), None)
                    continue
                aneis_f, _ = geometria(f, descrever_forma(f, caixa_f))
                dentro, como = ac.objeto_dentro_do_adesivo(caixa_f, caixa_pc, aneis_f, poligonos_pc, tol)
                if dentro:
                    membros[id(pc)].append(f)
                    reservado[id(f)] = id(pc)
                    motivo.pop(id(f), None)
                    if "só pelo retângulo" in como:
                        reg("Aviso: %s: %s." % (descrever_forma(f, caixa_f), como))
                else:
                    motivo[id(f)] = MOTIVO_FORA
        rt.nota("adesivo-svg: %(pares_testados)d pares por caixa, %(pares_cruzam)d se cruzam, "
                "%(fora_pela_caixa)d fora só pela caixa, %(atalho_retangulo)d dentro pelo atalho do retângulo, "
                "%(leituras)d leitura(s) de curva/nós (%(tempo_geometria).2f s)" % stats)
        entraram_ok = set()
        etapa_pcs = rt.abrir("adesivo-svg: montar PowerClips (bitmap)", total=len(pcs))
        checar_cancelamento(cancelar)                  # antes de montar: nada foi mudado ainda
        for n, pc in enumerate(pcs, start=1):
            checar_cancelamento(cancelar, 1 if saida["feitos"] else 0)   # entre PowerClips
            rt.item(n, len(pcs), "PowerClip")
            seus = sorted(membros[id(pc)], key=lambda f: pos.get(id(f), 0))
            rotulo = "%d (%s)" % (n, descrever_forma(pc, caixas[id(pc)]))
            try:
                if _tentar(lambda pc=pc: bool(pc.Locked), False) or not _tentar(lambda pc=pc: bool(pc.Layer.Editable), True):
                    raise ErroPeca("o PowerClip ou a camada está travado")
                pilha = [pc] + seus
                msg, resultado = _uma_pilha(ponte, pilha, dpi, modo, reg, rotulo,
                                            [caixas[id(f)] for f in pilha], no_lugar=True, nome_original=True)
                reg(msg + ("; entraram: %s" % "; ".join(descrever_forma(f, caixas[id(f)]) for f in seus)
                           if seus else "; nenhum objeto por cima entrou"))
                resultados[id(pc)] = resultado
                entraram_ok.update(id(f) for f in seus)
                saida["feitos"] += 1
            except Exception as e:
                saida["falhas"] += 1
                reg("PowerClip %s: ERRO, ficou como era (%s: %s)" % (rotulo, type(e).__name__, e))
                for f in seus:
                    motivo[id(f)] = MOTIVO_FALHA
        rt.fechar(etapa_pcs)
        rt.sem_item()
        a_parte: Dict[str, int] = {}
        for f in formas:
            if id(f) in ids_pc or id(f) in entraram_ok:
                continue
            if id(f) in motivo:
                a_parte[motivo[id(f)]] = a_parte.get(motivo[id(f)], 0) + 1
                reg("à parte: %s: %s" % (descrever_forma(f, caixas[id(f)]), motivo[id(f)]))
        saida["entraram"] = len(entraram_ok)
        saida["a_parte"] = a_parte
        livres = sum(1 for f in formas if id(f) not in ids_pc and id(f) not in tocam)
        novas = []
        for f in formas:
            if id(f) in entraram_ok:
                continue
            novas.append(resultados.get(id(f), f))
        saida["formas"] = novas
        partes = ["%d objeto(s) entraram no PowerClip" % len(entraram_ok)]
        if a_parte:
            partes.append("%d ficaram à parte (%s)" % (sum(a_parte.values()), "; ".join(
                "%d: %s" % (q, m) for m, q in a_parte.items())))
        else:
            partes.append("nenhum ficou à parte por causa do contorno")
        if livres:
            partes.append("%d não encostam em nenhum PowerClip (convertidos normalmente)" % livres)
        saida["resumo"] = "Transformar em adesivo: %d PowerClip(s) (%d ok, %d com erro); %s." % (
            len(pcs), saida["feitos"], saida["falhas"], "; ".join(partes))
        reg(saida["resumo"])
    finally:
        for nome, valor in estado.items():
            if valor is not None:
                _tentar(lambda nome=nome, valor=valor: setattr(app, nome, valor))
        doc.EndCommandGroup()
        _tentar(lambda: app.Refresh())
    return saida


# ------------------------------------------------------------------ catálogo: adesivo sempre em bitmap
def precisa_bitmap(forma: Any) -> bool:
    """É um PowerClip cujo conteúdo ainda não é um bitmap só, com a mesma caixa do recipiente?"""
    dentro = _conteudo_powerclip(forma)
    if not dentro:
        return False
    if len(dentro) > 1 or _tentar(lambda: int(dentro[0].Type)) != _enum("cdrBitmapShape"):
        return True
    return not _tentar(lambda: _mesma_caixa(_caixa(dentro[0]), _caixa(forma)), True)


def powerclips_em_bitmap(ponte: Any, formas: List[Any], dpi: int, modo_cor: str,
                         log: Log) -> Tuple[int, int]:
    """A ação do ADESIVOS em cada PowerClip, um por um (pilha de um objeto só: as peças que estão por
    cima têm material próprio e não entram). Quem chama abre o BeginCommandGroup. (feitos, falhas)."""
    if not formas:
        return 0, 0
    reiniciar_cache_tipos()
    modo = modo_cor_documento(ponte.doc, ac.ler_modo_cor(modo_cor), log)
    feitos = falhas = 0
    for n, forma in enumerate(formas, start=1):
        rt.item(n, len(formas), "PowerClip em bitmap")
        rotulo = "%d (%s)" % (n, descrever_forma(forma))
        try:
            if _tentar(lambda: bool(forma.Locked), False) or not _tentar(lambda: bool(forma.Layer.Editable), True):
                raise ErroPeca("o objeto ou a camada está travado")
            # "a base tinha PowerClip" é o normal aqui (e "base" confundiria com a do troféu)
            _uma_pilha(ponte, [forma], dpi, modo, lambda t: None if "a base tinha PowerClip" in t else log(t),
                       rotulo, no_lugar=True, nome_original=True)
            log("Adesivo em bitmap: %s, %d dpi %s" % (rotulo, dpi, modo.upper()))
            feitos += 1
        except Exception as e:
            log("ERRO: adesivo %s não virou bitmap; o original foi mantido (%s)" % (rotulo, e))
            falhas += 1
    rt.sem_item()
    return feitos, falhas


# ------------------------------------------------------------------ CMYK (base e SVG)
# Regra do SVG (na cópia): TODA cor de preenchimento chapado e de contorno que não seja CMYK (RGB, HSB, Lab,
# escala de cinza, Pantone/spot...) vira CMYK pela conversão do próprio Corel; o que já é CMYK não é tocado.
# Bitmaps não entram. O magenta do adesivo é CMYK exato 0,100,0,0.
Cmyk = Tuple[int, int, int, int]
MAGENTA_CMYK: Cmyk = (0, 100, 0, 0)
TOLERANCIA_HEX_CMYK = 6     # por canal: cor CMYK lida de volta em RGB ainda "é" a cor da tabela do PathToMesh
_CMYK_PARA_HEX: Dict[Cmyk, str] = {MAGENTA_CMYK: ac.HEX_ADESIVO}
_HEX_PARA_CMYK: Dict[str, Cmyk] = {ac.HEX_ADESIVO: MAGENTA_CMYK}


_log_cmyk = logging.getLogger("pathdraw.cmyk")
_CONVERSAO_CMYK: Dict[Tuple[int, str], Any] = {}     # (Color.Type, hex) -> CMYK já convertido nesta execução
_CONVERSAO_ATIVA = [False]                            # só vale dentro de preparar_svg (um documento, um perfil)


def _tipos_cmyk() -> Tuple[int, int]:
    return _enum("cdrColorCMYK"), _enum("cdrColorCMYK255")


def _e_cmyk(cor: Any) -> bool:
    """A cor já é CMYK (cdrColorCMYK ou cdrColorCMYK255)? Tipo ilegível: tenta o nome do modelo
    (Name/Model com 'CMYK'); na dúvida, False. Nunca levanta."""
    tipo = _tentar(lambda: int(cor.Type))
    if tipo is not None:
        return tipo in _tipos_cmyk()
    for campo in ("Model", "Name"):
        texto = _tentar(lambda campo=campo: str(getattr(cor, campo)))
        if texto and "cmyk" in texto.lower():
            return True
    return False


def _ler_cmyk(cor: Any) -> Optional[Cmyk]:
    lido = _tentar(lambda: (float(cor.CMYKCyan), float(cor.CMYKMagenta),
                            float(cor.CMYKYellow), float(cor.CMYKBlack)))
    if lido is None:
        return None
    if _tentar(lambda: int(cor.Type)) == _enum("cdrColorCMYK255"):
        lido = tuple(v * 100.0 / 255.0 for v in lido)
    return tuple(int(round(v)) for v in lido)    # type: ignore[return-value]


def _converter_cmyk(cor: Any, origem: str) -> bool:
    """ConvertToCMYK protegido: só converte se a cor NÃO for CMYK. True = a cor está em CMYK ao fim.
    Erro do Corel vira aviso claro no log e não derruba a etapa."""
    if _e_cmyk(cor):
        return True
    try:
        cor.ConvertToCMYK()
        return True
    except Exception as e:
        _log_cmyk.warning("AVISO: o CorelDRAW não converteu a cor (%s) para CMYK; sigo sem converter (%s)",
                          origem, e)
        return False


def cmyk_de_cor(app: Any, cor: Any) -> Optional[Cmyk]:
    """CMYK (0-100) de uma cor do Corel SEM mexer nela: já CMYK = lê; senão converte uma CÓPIA."""
    if _e_cmyk(cor):
        lido = _ler_cmyk(cor)
        if lido is not None:
            return lido

    def por_createcolor() -> Any:
        novo = app.CreateColor()
        novo.CopyAssign(cor)
        _converter_cmyk(novo, "cópia")
        return novo

    def por_getcopy() -> Any:
        novo = cor.GetCopy()
        _converter_cmyk(novo, "cópia")
        return novo
    copia = _tentar(por_createcolor)
    t = _ler_cmyk(copia) if copia is not None and _e_cmyk(copia) else None
    if t is None:
        copia = _tentar(por_getcopy)
        t = _ler_cmyk(copia) if copia is not None and _e_cmyk(copia) else None
    return t


def cmyk_do_hex(app: Any, hex_cor: str) -> Cmyk:
    """CMYK de uma cor '#rrggbb' (conversão do Corel, guardada: a mesma cor dá sempre o mesmo CMYK).
    O magenta do adesivo é CMYK 0,100,0,0. ErroPeca se o Corel não converter."""
    chave = hex_cor.strip().lower()
    if chave not in _HEX_PARA_CMYK:
        t = cmyk_de_cor(app, app.CreateRGBColor(*ac.hex_para_rgb(chave)))
        if t is None:
            raise ErroPeca("não consegui converter %s para CMYK" % chave)
        _HEX_PARA_CMYK[chave] = t
        _CMYK_PARA_HEX.setdefault(t, chave)
    return _HEX_PARA_CMYK[chave]


def _hex_cru(cor: Any) -> str:
    texto = (_tentar(lambda: str(cor.HexValue)) or "").strip().lower().lstrip("#")
    return "#" + texto if len(texto) == 6 else ""


def hex_normalizado(cor: Any) -> str:
    """'#rrggbb' de uma cor do Corel para COMPARAR com a tabela de materiais ('' = ilegível). Cor CMYK:
    (1) o CMYK que o próprio PathDraw gravou volta ao hex de origem (magenta 0,100,0,0 = #ec268f);
    (2) senão, o hex lido que cai a até TOLERANCIA_HEX_CMYK por canal de uma cor da tabela vira essa cor
    (a ida e volta CMYK->RGB não é exata). Cor que não é CMYK: o hex como está."""
    cru = _hex_cru(cor)
    if not _e_cmyk(cor):
        return cru
    t = _ler_cmyk(cor)
    if t is not None and t in _CMYK_PARA_HEX:
        return _CMYK_PARA_HEX[t]
    if cru:
        from vendor.pathtomesh import infos_svg as ptm
        rgb = ac.hex_para_rgb(cru)
        for alvo in ptm.MAPA_MATERIAIS:
            if max(abs(a - b) for a, b in zip(rgb, ac.hex_para_rgb(alvo))) <= TOLERANCIA_HEX_CMYK:
                return alvo
    return cru


def _contorno_cmyk(forma: Any, cmyk: Cmyk) -> None:
    largura = _tentar(lambda: float(forma.Outline.Width), 0.0) or 0.0
    forma.Outline.Type = _enum("cdrOutline")
    forma.Outline.Width = max(largura, ac.LARGURA_CONTORNO_MM)
    forma.Outline.Color.CMYKAssign(*cmyk)


def _cor_no_lugar_para_cmyk(app: Any, cor: Any) -> bool:
    """Converte `cor` (o objeto Color da forma) para CMYK no lugar. True = converteu; False = já era CMYK."""
    tipo = _tentar(lambda: int(cor.Type))
    if tipo is not None and tipo in _tipos_cmyk():
        return False
    if tipo is None and _e_cmyk(cor):
        return False
    cru = _hex_cru(cor)
    chave = (tipo, cru) if (tipo is not None and cru and _CONVERSAO_ATIVA[0]) else None
    t = _CONVERSAO_CMYK.get(chave) if chave else None       # mesma cor (tipo+hex) já convertida: sem ir ao Corel
    if t is None:
        t = cmyk_de_cor(app, cor)
        if t is not None and chave:
            _CONVERSAO_CMYK[chave] = t
    if t is None:
        raise ErroPeca("o CorelDRAW não converteu a cor para CMYK")
    cor.CMYKAssign(*t)
    if not _e_cmyk(cor):
        raise ErroPeca("a cor não ficou em CMYK")
    if cru:
        _CMYK_PARA_HEX.setdefault(t, cru)
    return True


def _paradas_para_cmyk(app: Any, forma: Any) -> int:
    """Gradiente que fica (adesivo): converte as cores das paradas, sem tocar na posição. Só tenta (best effort)."""
    fonte = _tentar(lambda: forma.Fill.Fountain)
    if fonte is None:
        return 0
    cores = [_tentar(lambda: fonte.StartColor), _tentar(lambda: fonte.EndColor)]
    colecao = _tentar(lambda: fonte.Colors)
    for i in range(1, (_tentar(lambda: int(colecao.Count), 0) or 0) + 1):
        cores.append(_tentar(lambda i=i: colecao.Item(i).Color))
    feitas = 0
    for c in cores:
        if c is not None and _tentar(lambda c=c: _cor_no_lugar_para_cmyk(app, c)):
            feitas += 1
    return feitas


def cores_para_cmyk(app: Any, forma: Any, contorno: bool = True) -> List[str]:
    """Preenchimento chapado e contorno de UMA forma (não grupo) para CMYK. Devolve as notas do que mudou.
    Bitmap fora; sem preenchimento/contorno = nada a fazer. ErroPeca se uma cor não converter."""
    if _tentar(lambda: int(forma.Type)) == _enum("cdrBitmapShape"):
        return []
    notas: List[str] = []
    tipo = _tentar(lambda: int(forma.Fill.Type))
    if tipo == _enum("cdrUniformFill"):
        if _cor_no_lugar_para_cmyk(app, forma.Fill.UniformColor):
            notas.append("preenchimento convertido para CMYK")
    elif tipo == _enum("cdrFountainFill"):
        n = _paradas_para_cmyk(app, forma)
        if n:
            notas.append("gradiente mantido: %d cor(es) das paradas convertida(s) para CMYK" % n)
    elif tipo not in (None, _enum("cdrNoFill")):
        notas.append("preenchimento tipo %s não é cor chapada: não convertido" % tipo)
    if contorno and _tem_contorno(forma) and _cor_no_lugar_para_cmyk(app, forma.Outline.Color):
        notas.append("contorno convertido para CMYK")
    return notas


def _cores_do_powerclip_para_cmyk(app: Any, forma: Any, nivel: int = 0) -> int:
    """Conteúdo vetorial do PowerClip (best effort; bitmap fora). Devolve quantas cores converteu."""
    pc = _tentar(lambda: forma.PowerClip)
    if pc is None or nivel > 5:
        return 0
    feitas = 0
    for d in _tentar(lambda: _itens(pc.Shapes), []) or []:
        if _tentar(lambda d=d: int(d.Type)) == CDR_GRUPO:
            filhos = _filhos_do_grupo(d)
        else:
            filhos = [d]
        for f in filhos:
            feitas += len(_tentar(lambda f=f: cores_para_cmyk(app, f), []) or [])
            feitas += _cores_do_powerclip_para_cmyk(app, f, nivel + 1)
    return feitas


# ------------------------------------------------------------------ função 2: cores do PathToMesh
def _rgb_de(app: Any, cor: Any) -> ac.Cor:
    """RGB de uma cor do Corel, convertendo uma CÓPIA (se a cópia falhar, nunca usa a cor vazia dela)."""
    def por_createcolor() -> Any:
        novo = app.CreateColor()
        novo.CopyAssign(cor)
        novo.ConvertToRGB()
        return novo

    def por_getcopy() -> Any:
        novo = cor.GetCopy()
        novo.ConvertToRGB()
        return novo

    c = _tentar(por_createcolor) or _tentar(por_getcopy) or cor
    return int(c.RGBRed), int(c.RGBGreen), int(c.RGBBlue)


def _paradas(app: Any, fill: Any) -> List[Tuple[float, ac.Cor]]:
    """[(posição 0-100, RGB)] do gradiente. Em Fill.Fountain.Colors o Corel pode trazer só as cores do MEIO
    (as pontas ficam em StartColor/EndColor) ou todas: as pontas só entram se faltarem. Cor ilegível é
    pulada; lista vazia = não deu para ler nada."""
    fonte = _tentar(lambda: fill.Fountain)
    if fonte is None:
        return []
    cores = _tentar(lambda: fonte.Colors)
    quantas = _tentar(lambda: int(cores.Count), 0) or 0
    saida: List[Tuple[float, ac.Cor]] = []

    def meio(i: int) -> Tuple[float, ac.Cor]:
        item = cores.Item(i)
        return float(item.Position), _rgb_de(app, item.Color)

    for i in range(1, quantas + 1):
        parada = _tentar(lambda i=i: meio(i))
        if parada is not None:
            saida.append(parada)
    for posicao, nome, falta in ((0.0, "StartColor", not any(p <= 0 for p, _ in saida)),
                                 (100.0, "EndColor", not any(p >= 100 for p, _ in saida))):
        if falta:
            rgb = _tentar(lambda nome=nome: _rgb_de(app, getattr(fonte, nome)))
            if rgb is not None:
                saida.append((posicao, rgb))
    return sorted(saida, key=lambda p: p[0])


class Preenchimento(NamedTuple):
    tipo: Optional[int]                     # Fill.Type como o Corel respondeu (None = não deu para ler)
    gradiente: bool
    paradas: List[Tuple[float, ac.Cor]]
    sinal: str                              # como o gradiente foi reconhecido

    def texto(self) -> str:
        t = "preenchimento lido: Fill.Type=%s" % ("?" if self.tipo is None else self.tipo)
        if not self.gradiente:
            return t + ", sem gradiente"
        t += ", gradiente (por %s), %d parada(s)" % (self.sinal, len(self.paradas))
        if self.paradas:
            t += " [%s], média %s" % (" ".join(ac.rgb_para_hex(c) for _, c in self.paradas),
                                     ac.rgb_para_hex(ac.cor_media_gradiente(self.paradas)))
        return t


def ler_preenchimento(app: Any, forma: Any) -> Preenchimento:
    """Dois sinais: (1) Fill.Type == cdrFountainFill; (2) para um tipo que não é 'nenhum' nem 'uniforme'
    (ou que não deu para ler), um Fill.Fountain com cores do meio ou com pontas diferentes. Em 'uniforme'
    o Fountain não é consultado: o Corel pode devolver um objeto com valores padrão."""
    tipo = _tentar(lambda: int(forma.Fill.Type))
    fill = _tentar(lambda: forma.Fill)
    if tipo in (_enum("cdrFountainFill"), PADROES_ENUM["cdrFountainFill"]):
        return Preenchimento(tipo, True, _paradas(app, fill), "Fill.Type")
    if tipo not in (_enum("cdrNoFill"), _enum("cdrUniformFill")) and fill is not None:
        paradas = _paradas(app, fill)
        if len(paradas) > 2 or (len(paradas) == 2 and paradas[0][1] != paradas[1][1]):
            return Preenchimento(tipo, True, paradas, "Fill.Fountain")
    return Preenchimento(tipo, False, [], "")


def cor_contorno_hex(app: Any, forma: Any) -> str:
    """'#rrggbb' do contorno ('' = sem contorno ou ilegível)."""
    if not _tem_contorno(forma):
        return ""
    normal = hex_normalizado(forma.Outline.Color)       # contorno CMYK: compara já normalizado
    if normal:
        return normal
    return _tentar(lambda: ac.rgb_para_hex(_rgb_de(app, forma.Outline.Color))) or ""


def achatar_gradiente(app: Any, forma: Any, paradas: List[Tuple[float, ac.Cor]]) -> str:
    """Preenchimento uniforme com a média das paradas. Devolve a cor; erro se o gradiente continuar lá."""
    if not paradas:
        raise ErroPeca("gradiente sem cores legíveis: ajuste à mão")
    media = ac.cor_media_gradiente(paradas)
    forma.Fill.ApplyUniformFill(app.CreateRGBColor(*media))
    if _tentar(lambda: int(forma.Fill.Type)) == _enum("cdrFountainFill"):
        raise ErroPeca("o CorelDRAW não trocou o gradiente por cor chapada")
    return ac.rgb_para_hex(media)


def transparencia(forma: Any) -> Optional[bool]:
    """Transparency.Type (0 = cdrNoTransparency); None = o Corel não respondeu."""
    tipo = _tentar(lambda: int(forma.Transparency.Type))
    return None if tipo is None else tipo != 0


def ids_transparentes(formas: List[Any], herdada: bool = False) -> Tuple[set, int]:
    """(StaticIDs das folhas transparentes, por elas ou por um grupo; quantas não deu para ler)."""
    ids: set = set()
    ilegiveis = 0
    for forma in formas:
        t = herdada or transparencia(forma)
        if _tentar(lambda: int(forma.Type)) == CDR_GRUPO:
            dentro, n = ids_transparentes(_filhos_do_grupo(forma), bool(t))
            ids |= dentro
            ilegiveis += n
        elif t:
            ids.add(_tentar(lambda: int(forma.StaticID)))
        elif t is None:
            ilegiveis += 1
    return ids - {None}, ilegiveis


def gradiente_em_acrilico(app: Any, forma: Any, info: Preenchimento, contorno_em: Any = None,
                          transparente: bool = False) -> str:
    """Achata o gradiente de `forma` e põe o contorno de acrílico (em `contorno_em`, a metade de contorno
    da mesma peça, se for outro objeto). Devolve a descrição; '' = é adesivo, nada mudou."""
    if not info.paradas:
        raise ErroPeca("gradiente sem cores legíveis: ajuste à mão")
    alvo_forma = forma if contorno_em is None else contorno_em
    atual = cor_contorno_hex(app, alvo_forma)
    alvo = ac.contorno_do_gradiente(ac.cor_media_gradiente(info.paradas), atual, transparente)
    if alvo is None:
        return ""
    cor = achatar_gradiente(app, forma, info.paradas)
    if alvo != atual:
        _contorno(alvo_forma, ac.hex_para_rgb(alvo))
    texto = "gradiente virou cor chapada %s (média), contorno %s (acrílico/material)" % (cor, alvo)
    if transparente and ac.contorno_do_transparente(atual):
        texto += "; " + ac.TEXTO_TRANSPARENTE
    elif transparente and ac.aviso_transparente(atual):
        texto += "; " + ac.aviso_transparente(atual)
    return texto


def _pintar(forma: Any, ab: ac.Acabamento) -> None:
    """Regra ANTIGA (fundo por tamanho): pinta preenchimento e contorno."""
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


def _tratar_svg(app: Any, forma: Any, rotulo: str, regras_antigas: bool, limite: float, reg: Log,
                herdada: bool = False) -> Tuple[int, int]:
    """Devolve (tratadas, não tratadas) contando as formas de verdade (grupo = as partes dele)."""
    if _e_powerclip(forma):
        _contorno_cmyk(forma, MAGENTA_CMYK)
        extra = cores_para_cmyk(app, forma, contorno=False)
        dentro = _cores_do_powerclip_para_cmyk(app, forma)
        if dentro:
            extra.append("%d cor(es) do conteúdo convertida(s) para CMYK" % dentro)
        reg("peça %s: PowerClip, contorno MAGENTA CMYK %d,%d,%d,%d (%s) (aparência do conteúdo intacta%s)" % (
            (rotulo,) + MAGENTA_CMYK + (ac.HEX_ADESIVO, "; " + "; ".join(extra) if extra else "")))
        return 1, 0
    if _tentar(lambda: int(forma.Type)) == CDR_GRUPO:
        t = n = 0
        do_grupo = herdada or bool(transparencia(forma))
        for k, f in enumerate(_filhos_do_grupo(forma)):
            a, b = _tratar_svg(app, f, "%s > %d" % (rotulo, k + 1), regras_antigas, limite, reg, do_grupo)
            t, n = t + a, n + b
        return t, n
    notas: List[str] = []
    info = ler_preenchimento(app, forma)
    reg("peça %s: %s" % (rotulo, info.texto()))
    lida = herdada or transparencia(forma)
    if lida is None:
        reg("peça %s: %s" % (rotulo, ac.TEXTO_SEM_TRANSPARENCIA))
    transp = bool(lida)
    if info.gradiente:
        feito = gradiente_em_acrilico(app, forma, info, transparente=transp)
        if feito:
            reg("peça %s: %s" % (rotulo, feito))
            if not _tem_contorno(forma):
                raise ErroPeca("o contorno não foi aplicado")
            _cmyk_na_folha(app, forma, rotulo, reg)
            return 1, 0
        notas.append("adesivo (contorno magenta): gradiente mantido")
    elif regras_antigas and info.tipo == _enum("cdrUniformFill") and not transp:
        ab = ac.regra_fundo(float(forma.SizeWidth), float(forma.SizeHeight), "uniforme", limite)
        _pintar(forma, ab)
        reg("peça %s: [regra antiga] %s" % (rotulo, ab.texto))
        _cmyk_na_folha(app, forma, rotulo, reg)
        return 1, 0
    decisao = ac.decidir_svg(False, _tem_contorno(forma), _tem_preenchimento(forma))
    if transp:
        atual = cor_contorno_hex(app, forma)
        alvo = ac.contorno_do_transparente(atual)
        if alvo:
            _contorno(forma, ac.hex_para_rgb(alvo))
            notas.append(ac.TEXTO_TRANSPARENTE)
        elif ac.aviso_transparente(atual):
            notas.append(ac.aviso_transparente(atual))
    elif decisao["contorno"] is not None:
        _contorno(forma, decisao["contorno"])
        notas.append("sem contorno: contorno BRANCO %s" % ac.HEX_CONTORNO_PADRAO)
    if decisao["preenchimento"] is not None:
        forma.Fill.ApplyUniformFill(app.CreateRGBColor(*decisao["preenchimento"]))
        notas.append("sem preenchimento: preenchimento PRETO %s" % ac.HEX_PREENCHIMENTO_PADRAO)
    reg("peça %s: %s" % (rotulo, "; ".join(notas) if notas else "já tem contorno e preenchimento, cores mantidas"))
    _cmyk_na_folha(app, forma, rotulo, reg)
    return 1, 0


def _cmyk_na_folha(app: Any, forma: Any, rotulo: str, reg: Log) -> None:
    """Último passo de cada peça do SVG: preenchimento chapado e contorno em CMYK (erro = peça não tratada)."""
    with rt.com("cores_para_cmyk %s" % rotulo):
        notas = cores_para_cmyk(app, forma)
    reg("peça %s: %s" % (rotulo, "; ".join(notas) if notas else "cores já em CMYK"))


def preparar_svg(ponte: Any, formas: List[Any], limite: float = ac.LIMITE_MDF_6_PADRAO,
                 log: Optional[Log] = None, regras_antigas: bool = False) -> Dict[str, Any]:
    """Função 2. Devolve {'tratadas', 'nao_tratadas', 'linhas'}. Um passo de desfazer.
    Gradiente SEMPRE vira cor chapada com contorno de acrílico (menos em adesivo/PowerClip);
    `regras_antigas` (desligada por padrão) liga o fundo por tamanho (`limite`) das cores uniformes."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    app = ponte.app
    tratadas = nao = 0
    ponte.doc.BeginCommandGroup(NOME_DESFAZER_SVG)
    etapa_cores = rt.abrir("cores do SVG + conversão CMYK", total=len(formas))
    _CONVERSAO_CMYK.clear()        # a conversão guardada vale só para esta execução
    _CONVERSAO_ATIVA[0] = True
    try:
        with sem_redesenho(app):
            for i, forma in enumerate(list(formas)):
                rt.item(i + 1, len(formas), "convertendo cor")
                rotulo = ac.nome_peca(nome_forma(forma), i)
                try:
                    a, b = _tratar_svg(app, forma, rotulo, regras_antigas, limite, reg)
                    tratadas += a
                    nao += b
                except Exception as e:
                    nao += 1
                    reg("peça %s: caso não tratado (%s)" % (rotulo, e))
    finally:
        _CONVERSAO_ATIVA[0] = False
        _CONVERSAO_CMYK.clear()
        rt.fechar(etapa_cores)
        ponte.doc.EndCommandGroup()
        _tentar(lambda: app.Refresh())
    return {"tratadas": tratadas, "nao_tratadas": nao, "linhas": linhas}
