"""Andamento da barra de progresso dos botões ADESIVOS e SVG (Python puro, sem COM).

Reaproveita as etapas e contagens que o log de tempo (`registro_tempo`) já marca: este módulo é ligado como
`REGISTRO.observador` durante a ação e traduz "etapa começou / terminou / objeto i de n" em fração 0..1 com PESOS
por etapa (o que demora mais pesa mais), mais o texto da etapa atual. Só etapas folha (as que trabalham) pesam;
as etapas "embrulho" ficam de fora. Etapa planejada que não roda (ex.: nenhum PowerClip) é dada como feita ao
fechar o grupo dela, e a fração nunca diminui.

Custo: um dicionário e uma conta por objeto; quem limita a frequência dos eventos para a tela é o Controlador.
"""
from typing import Callable, Dict, List, Optional, Tuple

Aviso = Callable[[float, str], None]

# (nome da etapa no log, peso, texto mostrado, rótulo da contagem "i/n" ou None)
_CONECTAR = [("conectar ao CorelDRAW", 2, "Conectando ao CorelDRAW", None),
             ("ler a seleção", 3, "Lendo a seleção", None)]

PLANO_ADESIVO: List[Tuple[str, float, str, Optional[str]]] = _CONECTAR + [
    ("revertendo símbolos", 2, "Revertendo símbolos", "objeto"),
    ("separando efeitos Contorno", 2, "Separando efeitos Contorno", "objeto"),
    ("lendo caixas e agrupando pilhas", 3, "Agrupando as pilhas", None),
    ("adesivo/PowerClip: pilhas", 88, "Montando o adesivo (PowerClip)", "pilha"),
]

PLANO_SVG_COPIA: List[Tuple[str, float, str, Optional[str]]] = _CONECTAR + [
    ("SVG: copiar para página nova", 15, "Copiando objetos para a página nova", "objeto"),
]
PLANO_SVG_ADESIVO: List[Tuple[str, float, str, Optional[str]]] = [
    ("adesivo-svg: detectar PowerClips", 3, "Detectando PowerClips", None),
    ("adesivo-svg: modo de cor do documento", 1, "Lendo o modo de cor", None),
    ("adesivo-svg: ler caixas e StaticIDs", 3, "Lendo caixas dos objetos", None),
    ("adesivo-svg: ordem de empilhamento", 1, "Lendo a ordem dos objetos", None),
    ("adesivo-svg: sobreposição e dentro/fora (por caixa)", 5, "Conferindo sobreposição", None),
    ("adesivo-svg: montar PowerClips (bitmap)", 35, "Convertendo PowerClips em bitmap", "PowerClip"),
]
PLANO_SVG_BASE: List[Tuple[str, float, str, Optional[str]]] = [
    ("base: ver se já existe base", 1, "Conferindo a base", None),
    ("base: caixa do troféu", 1, "Medindo a base", None),
    ("base: cor do fundo", 1, "Lendo a cor do fundo", None),
    ("base: criar os retângulos", 2, "Criando a base", None),
]
PLANO_SVG_CORES: List[Tuple[str, float, str, Optional[str]]] = [
    ("cores do SVG + conversão CMYK", 30, "Pintando e convertendo as cores", "objeto"),
]

# etapa "embrulho" -> etapas folha que ela contém (se o embrulho fecha, as que não rodaram contam como feitas)
GRUPOS = {"SVG: transformar em adesivo": [p[0] for p in PLANO_SVG_ADESIVO],
          "SVG: criar a base": [p[0] for p in PLANO_SVG_BASE]}

# limite da fração enquanto o trabalho não terminou: o 100% só sai com `concluir()`
TETO = 0.99


PLANO_TD_SVG: List[Tuple[str, float, str, Optional[str]]] = [
    ("conectar ao TraceDraw", 2, "Conectando ao TraceDraw", None),
    ("SVG: copiar para página nova", 15, "Copiando objetos para a página nova", None),
    ("SVG: ler paradas dos gradientes", 5, "Lendo as cores dos gradientes", None),
]
PLANO_TD_FIM: List[Tuple[str, float, str, Optional[str]]] = [
    ("SVG: exportar", 10, "Exportando o SVG", None),
]
# o bitmap no TraceDraw (tracedraw_adesivo): moldes e PNG (um run_script), conferir os PNG, desfazer os moldes,
# montar, conferir a montagem
PLANO_TD_BITMAP: List[Tuple[str, float, str, Optional[str]]] = [
    ("adesivo: medir símbolos pelo desenho", 5, "Medindo os símbolos", None),
    ("adesivo: moldes e PNG das pilhas", 45, "Gerando o bitmap", None),
    ("adesivo: conferir os PNG", 15, "Conferindo o bitmap", "pilha"),
    ("adesivo: desfazer os moldes", 3, "Limpando os temporários", None),
    ("adesivo: montar PowerClips (bitmap)", 22, "Montando o adesivo (PowerClip)", None),
    ("adesivo: conferir a montagem", 3, "Conferindo o resultado", None),
]
PLANO_TD_ADESIVO: List[Tuple[str, float, str, Optional[str]]] = [
    ("conectar ao TraceDraw", 2, "Conectando ao TraceDraw", None),
    ("ler a seleção", 3, "Lendo a seleção", None),
    ("lendo caixas e agrupando pilhas", 2, "Agrupando as pilhas", None),
] + PLANO_TD_BITMAP
PLANO_TD_SVG_ADESIVO: List[Tuple[str, float, str, Optional[str]]] = [
    ("adesivo-svg: detectar PowerClips", 1, "Detectando PowerClips", None),
    ("adesivo-svg: sobreposição e dentro/fora (por caixa)", 4, "Conferindo sobreposição", None),
] + PLANO_TD_BITMAP + [
    ("adesivo-svg: reler a página", 2, "Relendo a página", None),
]

# 'Transformar em adesivo' no TraceDraw também é embrulhado por "SVG: transformar em adesivo"
GRUPOS["SVG: transformar em adesivo"] = GRUPOS["SVG: transformar em adesivo"] + [
    p[0] for p in PLANO_TD_SVG_ADESIVO if p[0] not in GRUPOS["SVG: transformar em adesivo"]]


# 'Enviar ao catálogo' e 'Material sugerido' no TraceDraw (tracedraw_catalogo.py): as etapas que ele marca no log
_TD_CONECTAR = [("conectar ao TraceDraw", 2, "Conectando ao TraceDraw", None)]
_TD_PREPARAR_INICIO = [("preparação: conferir base e ler preenchimentos", 5, "Lendo o documento", None)]
_TD_LIMPEZA = [("preparação: limpeza", 10, "Limpando (texto em curvas, invisíveis, linhas soltas)", None)]
_TD_PREPARAR_FIM = ([("preparação: achatar gradientes", 10, "Achatando os gradientes", None)] + PLANO_TD_BITMAP
                    + [("preparação: base automática", 4, "Criando a base automática", None)])
PLANO_TD_CATALOGO: Dict[str, List[Tuple[str, float, str, Optional[str]]]] = {
    "cartao": _TD_CONECTAR + [("catálogo: ler o documento", 5, "Lendo o documento", None)],
    "conferir": _TD_CONECTAR + [("catálogo: ler a página", 5, "Conferindo o troféu", None)],
    "selecionar": _TD_CONECTAR + [("catálogo: selecionar", 3, "Selecionando", None)],
    "ignorar": _TD_CONECTAR + [("catálogo: ler a página", 3, "Lendo a seleção", None),
                               ("catálogo: mover para a camada oculta", 5, "Tirando a seleção do SVG", None)],
    "abrir": _TD_CONECTAR + [("catálogo: abrir o arquivo", 10, "Abrindo no TraceDraw", None)],
    "limpar": (_TD_CONECTAR + [("catálogo: ler a página", 2, "Lendo a página", None)] + _TD_PREPARAR_INICIO
               + _TD_LIMPEZA + _TD_PREPARAR_FIM),
    "exportar": (_TD_CONECTAR + [("catálogo: ler a página", 2, "Lendo a página", None)] + _TD_PREPARAR_INICIO
                 + _TD_PREPARAR_FIM + [("catálogo: conferir", 3, "Conferindo o troféu", None),
                                       ("exportação do SVG", 10, "Exportando o SVG", None)]),
    "sugerir": _TD_CONECTAR + [("materiais: ler a página", 5, "Lendo a página", None),
                               ("materiais: ler as peças", 20, "Lendo as peças", "peça"),
                               ("materiais: prévia", 10, "Desenhando a prévia", None)],
    "aplicar_materiais": _TD_CONECTAR + [("materiais: ler a página", 5, "Lendo a página", None),
                                         ("materiais: aplicar", 15, "Aplicando os materiais", None),
                                         ("catálogo: conferir", 3, "Conferindo o troféu", None)],
    "descartar_previa": _TD_CONECTAR + [("materiais: ler a página", 3, "Lendo a página", None),
                                        ("materiais: apagar a prévia", 5, "Apagando a prévia", None)],
    # 'Tirar base em perspectiva' (tracedraw_trocar_base.py): a prévia e, depois da confirmação, a troca
    "base_trocar": _TD_CONECTAR + [("trocar base: ler a página", 8, "Lendo a primeira página", None),
                                   ("trocar base: achar a base antiga", 4, "Procurando a base antiga", None),
                                   ("trocar base: cores da base", 5, "Lendo as cores do troféu", None),
                                   ("trocar base: selecionar a prévia", 2, "Selecionando o que sairia", None)],
    "base_trocar_aplicar": _TD_CONECTAR + [("trocar base: trocar", 8, "Tirando a base em perspectiva", None),
                                           ("trocar base: reler para a conferência", 6, "Conferindo o troféu", None)],
}
# exportar com a base em perspectiva (tracedraw_base_exportar.py): procurar antes; e tirar (sem 'pronto') e exportar
PLANO_TD_CATALOGO["exportar_procurar"] = (PLANO_TD_CATALOGO["exportar"][:1] + [
    ("base em perspectiva: verificar", 2, "Procurando a base em perspectiva", None)] + PLANO_TD_CATALOGO["exportar"][1:])
PLANO_TD_CATALOGO["exportar_tirar"] = PLANO_TD_CATALOGO["base_trocar_aplicar"] + PLANO_TD_CATALOGO["exportar"][1:]
# 'Tirar base em perspectiva' com 'Deixar pronto para o PathToMesh' (tracedraw_pronto.py)
PLANO_TD_CATALOGO["base_trocar_pronto"] = (
    PLANO_TD_CATALOGO["base_trocar_aplicar"] + PLANO_TD_SVG[1:2]
    + [("SVG: abrir grupos e limpar", 5, "Limpando a cópia (texto em curvas)", None)] + PLANO_TD_SVG_ADESIVO
    + PLANO_TD_SVG[2:] + PLANO_SVG_CORES + [("SVG: plaquinha na base", 3, "Posicionando a plaquinha", None)] + PLANO_TD_FIM
    + [("pronto: conferir o SVG", 4, "Conferindo o SVG para o PathToMesh", None),
       ("pronto: gravar o SVG", 2, "Gravando o SVG", None), ("pronto: salvar o CDR", 10, "Salvando o CDR 25", None)])
# 'Fazer tudo' (tracedraw_fazer_tudo.py): ler, procurar a base, a prévia sem janela e o mesmo caminho do 'pronto'
PLANO_TD_CATALOGO["fazer_tudo"] = (
    PLANO_TD_CATALOGO["cartao"] + PLANO_TD_CATALOGO["exportar_procurar"][1:2] + PLANO_TD_CATALOGO["base_trocar"][1:]
    + PLANO_TD_CATALOGO["base_trocar_pronto"][1:])
GRUPOS["fazer tudo: sem troca"] = [p[0] for p in PLANO_TD_CATALOGO["base_trocar"][1:]
                                   + PLANO_TD_CATALOGO["base_trocar_aplicar"][1:]]
# sem PowerClip pendente, as etapas do bitmap não rodam: o embrulho as dá como feitas
GRUPOS["preparação: adesivo/PowerClip em bitmap"] = [p[0] for p in PLANO_TD_BITMAP]


def plano_catalogo(acao: str, motor: str = "tracedraw"):
    """Etapas da ação do catálogo/materiais no TraceDraw; None = sem barra (no Corel, ou ação só de arquivo)."""
    if motor != "tracedraw" or acao not in PLANO_TD_CATALOGO:
        return None
    return list(PLANO_TD_CATALOGO[acao])


def plano(funcao: str, adesivo_no_svg: bool = False, criar_base: bool = False, motor: str = "corel"):
    """Etapas planejadas para a ação ('adesivo' ou 'svg') com as opções escolhidas. motor='tracedraw': o ADESIVOS
    do TraceDraw (moldes, PNG, montagem) ou o SVG (cópia, adesivo, paradas dos gradientes, base, cores, export)."""
    if motor == "tracedraw":
        if funcao == "adesivo":
            return list(PLANO_TD_ADESIVO)
        return (PLANO_TD_SVG[:2] + (PLANO_TD_SVG_ADESIVO if adesivo_no_svg else []) + PLANO_TD_SVG[2:]
                + (PLANO_SVG_BASE if criar_base else []) + PLANO_SVG_CORES + PLANO_TD_FIM)
    if funcao == "adesivo":
        return list(PLANO_ADESIVO)
    p = list(PLANO_SVG_COPIA)
    if adesivo_no_svg:
        p += PLANO_SVG_ADESIVO
    if criar_base:
        p += PLANO_SVG_BASE
    return p + PLANO_SVG_CORES


class Andamento:
    """Recebe os eventos do log de tempo (`observador`) e chama `avisar(fracao, texto)`."""

    def __init__(self, avisar: Aviso, etapas, inicio: float = 0.0) -> None:
        self.avisar = avisar
        self._info: Dict[str, Tuple[float, str, Optional[str]]] = {n: (w, t, r) for n, w, t, r in etapas}
        self._total = float(sum(w for _, w, _, _ in etapas)) or 1.0
        self._feito = 0.0                         # peso das etapas já encerradas
        self._fechadas = set()
        self._atual: Optional[str] = None
        self._itens = 0.0                         # fração (0..1) já feita da etapa atual
        self._ultima = max(0.0, inicio)
        self._ultimo_texto = ""

    # ---- cálculo
    def fracao(self) -> float:
        peso_atual = self._info[self._atual][0] * self._itens if self._atual else 0.0
        f = (self._feito + peso_atual) / self._total
        self._ultima = max(self._ultima, min(TETO, f))      # nunca volta
        return self._ultima

    def _texto(self, i: Optional[int] = None, n: Optional[int] = None) -> str:
        if self._atual is None:
            return self._ultimo_texto
        _, texto, rotulo = self._info[self._atual]
        if rotulo and i and n:
            return "%s (%d/%d)" % (texto, i, n)
        return texto + "..."

    def _emitir(self, i: Optional[int] = None, n: Optional[int] = None) -> None:
        self._ultimo_texto = self._texto(i, n)
        self.avisar(self.fracao(), self._ultimo_texto)

    # ---- o observador do log de tempo
    def __call__(self, evento: str, nome: str, i: Optional[int], total: Optional[int]) -> None:
        if evento == "inicio":
            if nome in self._info and nome not in self._fechadas:
                self._atual, self._itens = nome, 0.0
                self._emitir()
        elif evento == "item":
            if self._atual is not None and total and i:
                # o item i é anunciado ao COMEÇAR: i-1 já foram feitos
                self._itens = min(1.0, max(0.0, (i - 1) / float(total)))
                self._emitir(i, total)
        elif evento == "fim":
            if nome in self._info:
                if nome not in self._fechadas:
                    self._fechadas.add(nome)
                    self._feito += self._info[nome][0]
                if self._atual == nome:
                    self._atual, self._itens = None, 0.0
                self.avisar(self.fracao(), self._ultimo_texto)
            elif nome in GRUPOS:
                for filha in GRUPOS[nome]:
                    if filha in self._info and filha not in self._fechadas:
                        self._fechadas.add(filha)
                        self._feito += self._info[filha][0]
                self.avisar(self.fracao(), self._ultimo_texto)

    def concluir(self, texto: str = "Pronto.") -> None:
        self._ultima = 1.0
        self.avisar(1.0, texto)


def ligar(registro, andamento: Optional[Andamento]) -> None:
    """Liga/desliga o observador no registro de tempo (chame com None no `finally`)."""
    registro.observador = andamento
