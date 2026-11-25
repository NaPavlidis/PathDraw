"""Ponte entre o Trace-Draw e o CorelDRAW, via COM (pywin32).

Tudo o que fala com o Corel fica aqui, para o resto do programa (o núcleo
`nesting/`) continuar em Python puro e testável sem o Corel.

Sistema de coordenadas do Corel: x para a direita, y para CIMA. O núcleo usa
y para BAIXO a partir do canto superior esquerdo da chapa; a conversão é
feita em `PonteCorel.aplicar`.

Mover e girar não dependem do "ponto de referência" do documento: giramos a
forma (Rotate, em torno do próprio centro), lemos de novo o canto superior
esquerdo (LeftX/TopY) e deslocamos com Move(dx, dy), que é relativo.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, List, Optional, Sequence, Tuple

from nesting import Peca, Resultado

CDR_MILIMETRO = 3  # cdrUnit.cdrMillimeter
NOME_DESFAZER = "Trace-Draw: encaixar peças"

# Identificadores COM tentados, do genérico para versões específicas
# (25 = CorelDRAW 2023, 24 = 2022, 23 = 2021, 22 = 2020, ... 17 = X7).
PROGIDS = ["CorelDRAW.Application"] + [
    "CorelDRAW.Application.%d" % v for v in range(27, 16, -1)
]


class ErroCorel(RuntimeError):
    """Erro com mensagem pronta para mostrar ao usuário."""


def conectar(progids: Sequence[str] = PROGIDS) -> Any:
    """Conecta ao CorelDRAW que já está aberto e devolve o objeto Application."""
    try:
        import win32com.client  # type: ignore
    except ImportError:
        raise ErroCorel(
            "Não achei o pywin32. Instale com:  py -m pip install -r requirements.txt"
        )
    for progid in progids:
        try:
            return win32com.client.GetActiveObject(progid)
        except Exception:
            continue
    # Nenhum Corel aberto respondeu: tenta pelo Dispatch (que conecta ao
    # aberto ou abre um novo, conforme a instalação).
    try:
        return win32com.client.Dispatch("CorelDRAW.Application")
    except Exception as erro:
        raise ErroCorel(
            "Não consegui conectar ao CorelDRAW. Abra o CorelDRAW com o desenho "
            "antes de rodar o Trace-Draw. (detalhe: %s)" % erro
        )


def _itens(colecao: Any) -> List[Any]:
    """Lista os itens de uma coleção COM do Corel (índices começam em 1)."""
    if colecao is None:
        return []
    n = int(colecao.Count)
    return [colecao.Item(i) for i in range(1, n + 1)]


def _tentar(funcao, padrao=None):
    try:
        return funcao()
    except Exception:
        return padrao


class PonteCorel:
    def __init__(self, app: Any):
        self.app = app
        doc = _tentar(lambda: app.ActiveDocument)
        if doc is None:
            raise ErroCorel("Não há documento aberto no CorelDRAW.")
        self.doc = doc
        self.avisos: List[str] = []

    # ------------------------------------------------------------ unidades
    @contextmanager
    def em_milimetros(self) -> Iterator[None]:
        """Troca a unidade do documento para mm e devolve a original no fim."""
        antiga = self.doc.Unit
        self.doc.Unit = CDR_MILIMETRO
        try:
            yield
        finally:
            _tentar(lambda: setattr(self.doc, "Unit", antiga))

    # ------------------------------------------------------------- leitura
    @property
    def pagina(self) -> Any:
        return self.doc.ActivePage

    def tamanho_pagina(self, pagina: Any = None) -> Tuple[float, float]:
        pagina = pagina or self.pagina
        return float(pagina.SizeWidth), float(pagina.SizeHeight)

    def canto_superior_esquerdo(self, pagina: Any = None) -> Tuple[float, float]:
        """(x, y) do canto superior esquerdo da página, em coordenadas do Corel."""
        pagina = pagina or self.pagina
        esq = _tentar(lambda: float(pagina.LeftX))
        topo = _tentar(lambda: float(pagina.TopY))
        if esq is None or topo is None:
            caixa = _tentar(lambda: pagina.BoundingBox)
            if caixa is not None:
                esq = _tentar(lambda: float(caixa.Left), esq)
                topo = _tentar(lambda: float(caixa.Top), topo)
        if esq is None:
            esq = 0.0
        if topo is None:
            topo = float(pagina.SizeHeight)
        return esq, topo

    def ler_formas(self, pagina_inteira: bool = False) -> List[Any]:
        """Formas de nível mais alto (um grupo conta como uma peça só).

        Ignora formas travadas e as que estão em camadas especiais/mestras
        (guias, grade, camada da página mestra).
        """
        if pagina_inteira:
            colecao = self.pagina.Shapes
        else:
            colecao = _tentar(lambda: self.doc.SelectionRange)
            if colecao is None:
                colecao = self.app.ActiveSelectionRange
        formas = []
        travadas = 0
        for s in _itens(colecao):
            if _tentar(lambda: bool(s.Locked), False):
                travadas += 1
                continue
            camada = _tentar(lambda: s.Layer)
            if camada is not None and (
                _tentar(lambda: bool(camada.IsSpecialLayer), False)
                or _tentar(lambda: bool(camada.Master), False)
            ):
                continue
            formas.append(s)
        if travadas:
            self.avisos.append("%d forma(s) travada(s) foram ignoradas." % travadas)
        return formas

    def pecas(self, formas: Sequence[Any], pode_girar: bool = True) -> List[Peca]:
        """Uma Peca por forma; o id é a posição da forma na lista."""
        return [
            Peca(id=i, largura=float(s.SizeWidth), altura=float(s.SizeHeight), pode_girar=pode_girar)
            for i, s in enumerate(formas)
        ]

    # ---------------------------------------------------------- aplicação
    def aplicar(
        self,
        resultado: Resultado,
        formas: Sequence[Any],
        ajustar_pagina: bool = False,
        mesma_pagina: bool = False,
        distancia_chapas: float = 20.0,
    ) -> List[Any]:
        """Move e gira as formas conforme o resultado, num único passo de desfazer.

        ajustar_pagina: muda o tamanho da página atual para o da chapa.
        mesma_pagina: chapas extras ficam lado a lado na mesma página (à
        direita, separadas por `distancia_chapas` mm) em vez de páginas novas.
        Devolve a lista de páginas usadas (uma por chapa).
        Deve ser chamado dentro de `em_milimetros()`.
        """
        doc, app = self.doc, self.app
        otimizacao = _tentar(lambda: app.Optimization)
        eventos = _tentar(lambda: app.EventsEnabled)
        doc.BeginCommandGroup(NOME_DESFAZER)
        try:
            _tentar(lambda: setattr(app, "Optimization", True))
            _tentar(lambda: setattr(app, "EventsEnabled", False))

            principal = self.pagina
            if ajustar_pagina:
                principal.SetSize(resultado.chapa_largura, resultado.chapa_altura)
            paginas = [principal]
            if not mesma_pagina and resultado.n_chapas > 1:
                paginas += self._novas_paginas(
                    resultado.n_chapas - 1, resultado.chapa_largura, resultado.chapa_altura
                )

            for c in resultado.colocacoes:
                forma = formas[c.peca_id]
                if mesma_pagina:
                    pagina = principal
                    deslocamento = c.chapa * (resultado.chapa_largura + distancia_chapas)
                else:
                    pagina = paginas[c.chapa]
                    deslocamento = 0.0
                    if c.chapa > 0:
                        forma.MoveToLayer(self._camada_de(pagina))
                esq, topo = self.canto_superior_esquerdo(pagina)
                if c.girada:
                    forma.Rotate(90)
                alvo_x = esq + deslocamento + c.x
                alvo_y = topo - c.y
                forma.Move(alvo_x - float(forma.LeftX), alvo_y - float(forma.TopY))
            return paginas
        finally:
            _tentar(lambda: setattr(app, "EventsEnabled", eventos if eventos is not None else True))
            _tentar(lambda: setattr(app, "Optimization", otimizacao if otimizacao is not None else False))
            doc.EndCommandGroup()
            _tentar(lambda: app.Refresh())
            _tentar(lambda: app.ActiveWindow.Refresh())

    def _novas_paginas(self, quantidade: int, largura: float, altura: float) -> List[Any]:
        doc = self.doc
        antes = int(doc.Pages.Count)
        _tentar(lambda: doc.AddPagesEx(quantidade, largura, altura))
        if int(doc.Pages.Count) < antes + quantidade:  # versão sem AddPagesEx
            doc.AddPages(quantidade)
        novas = [doc.Pages.Item(antes + k) for k in range(1, quantidade + 1)]
        for p in novas:
            w, h = self.tamanho_pagina(p)
            if abs(w - largura) > 0.01 or abs(h - altura) > 0.01:
                p.SetSize(largura, altura)
        return novas

    def _camada_de(self, pagina: Any) -> Any:
        camada = _tentar(lambda: pagina.ActiveLayer)
        if camada is not None:
            return camada
        for c in _itens(pagina.Layers):
            if not _tentar(lambda: bool(c.IsSpecialLayer), False) and not _tentar(
                lambda: bool(c.Master), False
            ):
                return c
        raise ErroCorel("A página nova não tem camada para receber as peças.")


def tamanho_chapa(ponte: PonteCorel, chapa: Optional[Tuple[float, float]]) -> Tuple[float, float]:
    """Tamanho pedido ou, sem pedido, o da página atual."""
    return chapa if chapa else ponte.tamanho_pagina()
