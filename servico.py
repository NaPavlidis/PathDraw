"""Encaixar e simular a partir da janela do PathDraw (sem janela aqui).

Liga as opções da tela (já validadas por configuracao.ler_opcoes) ao núcleo
(nesting/) e à ponte com o CorelDRAW (corel.py), e devolve tudo em dicts
simples, prontos para virar JSON: o resumo do resultado e a pré-visualização
das chapas (as caixas e, no encaixe pelo contorno, os contornos reais).

Encaixe pelo contorno (v2) é o padrão; sem o shapely, cai para o encaixe por
retângulo (v1) com um aviso. O cálculo pode ser cancelado (cancelar()).

Usado pela janela web (app_web.py) e pela Tkinter (pathdraw_app.py), sempre
numa thread separada (por isso o corel.com_na_thread()).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

import configuracao
import corel
import motor as motores
import progresso_etapas
import registro_tempo as rt
from nesting import ErroEncaixe, Resultado, encaixar, verificar
from nesting import contorno, quantidades

Progresso = Callable[[float, str], None]

MSG_DESFAZER = "Para desfazer tudo, aperte Ctrl+Z uma vez no CorelDRAW."
MSG_DESFAZER_SVG = ("Para descartar o resultado, apague a página nova (os originais não foram tocados); "
                    "o Ctrl+Z desfaz uma etapa por vez (conversão, base, cópia).")
NOME_PAGINA_SVG = "PathDraw SVG"
NOME_DESFAZER_COPIA = "PathDraw: copiar para página nova"


def _tentar_nome_pagina(pagina: Any) -> str:
    try:
        return str(pagina.Name)
    except Exception:
        return "página de origem"
MSG_SEM_PECAS_SELECAO = ("Nenhuma peça selecionada. Selecione as peças no CorelDRAW (ou marque "
                         "\"Página inteira\") e tente de novo.")
MSG_SEM_PECAS_PAGINA = "A página atual do CorelDRAW não tem peças para encaixar."
MSG_CANCELADO = "Cancelado: nada foi movido no CorelDRAW."
TEXTO_MOVENDO = "Movendo as peças no CorelDRAW"   # nesta fase não dá mais para cancelar

# Fatias da barra de progresso: ler as peças, calcular, mover no Corel
FATIA_LER = 0.10
FATIA_LER_CONTORNO = 0.20      # ler os contornos demora mais (cada nó é uma chamada ao Corel)
FATIA_CALCULO_ENCAIXAR = 0.55
CASAS_PREVIA = 1               # casas decimais dos contornos na pré-visualização (mm)


def _r(v: float) -> float:
    return round(float(v), 2)


def previa(res: Resultado, mesma_pagina: bool = False) -> Dict[str, Any]:
    """Dados da pré-visualização: uma entrada por chapa, com as peças.

    Coordenadas em mm, origem no canto superior esquerdo da chapa, y para
    baixo (as do núcleo): a tela só precisa escalar.
    """
    chapas: List[Dict[str, Any]] = []
    nomes = getattr(res, "nomes_pecas", None) or {}
    for i in range(res.n_chapas):
        lw, lh = res.envolvente(i)
        chapas.append({
            "numero": i + 1,
            "nome": res.nome_chapa(i),
            "aproveitamento": round(res.aproveitamento(i) * 100, 1),
            "ocupa": [_r(lw), _r(lh)],
            "sobra": sobra_previa(res, i),
            "pecas": [_peca_previa(c, nomes) for c in res.da_chapa(i)],
        })
    return {
        "largura": _r(res.chapa_largura), "altura": _r(res.chapa_altura),
        "margem": _r(res.margem), "espaco": _r(res.espaco),
        "mesma_pagina": bool(mesma_pagina) and not res.separado, "separado": bool(res.separado),
        "modo": res.modo, "sobra_modo": getattr(res, "sobra", "") or "",
        "lado_sobra": getattr(res, "lado_sobra", "") or "", "chapas": chapas,
    }


def sobra_previa(res: Resultado, indice: int) -> Optional[Dict[str, Any]]:
    """A sobra retangular da chapa para a tela: {'lado', 'x', 'y', 'w', 'h'} em mm (origem no
    canto superior esquerdo da chapa) ou None (sem sobra ou resultado sem a informação)."""
    if not getattr(res, "sobra", ""):
        return None
    s = res.sobra_chapa(indice)
    if not s:
        return None
    return {"lado": s["lado"], "x": _r(s["x"]), "y": _r(s["y"]), "w": _r(s["largura"]), "h": _r(s["altura"])}


def _peca_previa(c: Any, nomes: Optional[Dict[Any, str]] = None) -> Dict[str, Any]:
    """Uma peça da prévia: a caixa (x, y, w, h) e, no encaixe pelo contorno, os
    anéis do contorno real ('contorno': [externo, furo, ...] por parte, em mm na
    chapa) e o caminho SVG pronto ('d', com a regra par-ímpar para os furos)."""
    p = {"id": c.peca_id, "x": _r(c.x), "y": _r(c.y), "w": _r(c.largura), "h": _r(c.altura),
         "girada": bool(c.girada), "angulo": round(float(getattr(c, "angulo", 0.0) or 0.0), 2),
         "copia": int(getattr(c, "copia", 0) or 0)}
    if nomes and nomes.get(c.peca_id):
        p["nome"] = nomes[c.peca_id]
    aneis = getattr(c, "contorno", None)
    if aneis:
        p["contorno"] = [[[round(x, CASAS_PREVIA), round(y, CASAS_PREVIA)] for x, y in anel] for anel in aneis]
        p["d"] = caminho_svg(p["contorno"])
    return p


def caminho_svg(aneis: List[List[List[float]]]) -> str:
    """'M x y L x y ... Z' para cada anel (a tela usa fill-rule evenodd)."""
    partes = []
    for anel in aneis:
        if len(anel) < 3:
            continue
        pts = ["%g %g" % (x, y) for x, y in anel]
        partes.append("M" + " L".join(pts) + " Z")
    return " ".join(partes)


def resumo(res: Resultado) -> Dict[str, Any]:
    postas = res.colocadas_por_peca()
    faltas = res.faltaram()
    pecas = []
    for pid in list(res.pedidas) + [p for p in res.encher if p not in res.pedidas]:
        pecas.append({"id": pid, "nome": res.nome_peca(pid), "pedidas": res.pedidas.get(pid),
                      "encher": pid in res.encher, "colocadas": postas.get(pid, 0),
                      "faltaram": faltas.get(pid, 0)})
    return {
        "modo": res.modo,
        # base do aproveitamento: no retângulo, a área das CAIXAS (parece maior do que é);
        # no contorno, a área real das peças (contorno menos furos)
        "base_aproveitamento": "contorno" if res.modo == "contorno" else "caixas",
        "segundos": round(float(res.segundos or 0.0), 1),
        "n_chapas": res.n_chapas,
        "n_pecas": len(res.colocacoes),
        "n_copias": sum(1 for c in res.colocacoes if getattr(c, "copia", 0)),
        "aproveitamento": round(res.aproveitamento() * 100, 1),
        "chapas": [
            {"numero": i + 1, "nome": res.nome_chapa(i), "pecas": len(res.da_chapa(i)),
             "aproveitamento": round(res.aproveitamento(i) * 100, 1), "sobra": sobra_previa(res, i)}
            for i in range(res.n_chapas)
        ],
        # a sobra da última chapa (a que sobra de verdade para um próximo encaixe)
        "sobra_modo": getattr(res, "sobra", "") or "",
        "lado_sobra": getattr(res, "lado_sobra", "") or "",
        "sobra": sobra_previa(res, res.n_chapas - 1) if res.n_chapas else None,
        "nao_couberam": len(res.nao_couberam),
        "quantidades": res.tem_quantidades(),
        "pecas": pecas,
        "faltaram": sum(faltas.values()) if res.tem_quantidades() else 0,
        "separado": bool(res.separado),
        "texto": res.relatorio(),
    }


def layout_previa(dados: Dict[str, Any], largura_px: float, altura_max_px: float = 260.0,
                  folga_px: float = 12.0) -> List[Dict[str, Any]]:
    """Onde desenhar cada chapa numa área de 'largura_px' (janela Tkinter; a
    tela web faz a mesma conta no app.js). As chapas ficam em fila, da
    esquerda para a direita, quebrando a linha quando não cabem.

    Devolve, por chapa: {'numero', 'x', 'y', 'escala', 'w', 'h', 'pecas':
    [(x0, y0, x1, y1), ...]} em pixels.
    """
    W, H = float(dados["largura"]), float(dados["altura"])
    n = len(dados["chapas"])
    if n == 0 or W <= 0 or H <= 0 or largura_px <= 0:
        return []
    por_linha = 1 if n == 1 else min(n, 3)
    w_px = (largura_px - folga_px * (por_linha - 1)) / por_linha
    escala = min(w_px / W, altura_max_px / H)
    w_px, h_px = W * escala, H * escala
    saida = []
    for k, chapa in enumerate(dados["chapas"]):
        col, lin = k % por_linha, k // por_linha
        x0 = col * (w_px + folga_px)
        y0 = lin * (h_px + folga_px + 18)
        pecas = [(x0 + p["x"] * escala, y0 + p["y"] * escala,
                  x0 + (p["x"] + p["w"]) * escala, y0 + (p["y"] + p["h"]) * escala)
                 for p in chapa["pecas"]]
        # contornos reais (v2): por peça, a lista de anéis em pixels; None = desenhar a caixa
        contornos = [[[(x0 + x * escala, y0 + y * escala) for x, y in anel] for anel in p["contorno"]]
                     if p.get("contorno") else None for p in chapa["pecas"]]
        saida.append({"numero": chapa["numero"], "x": x0, "y": y0, "escala": escala,
                      "w": w_px, "h": h_px, "pecas": pecas, "contornos": contornos})
    return saida


def modo_efetivo(op: Dict[str, Any]) -> str:
    """'contorno' ou 'retangulo': o contorno só se o shapely estiver instalado."""
    modo = op.get("modo", "contorno")
    if modo == "contorno" and not contorno.DISPONIVEL:
        return "retangulo"
    return "retangulo" if modo == "retangulo" else "contorno"


class Lote:
    """As peças de um encaixe: as formas lidas, os grupos de peças iguais e, por peça distinta
    (o id é o índice da primeira forma do grupo), a chave, o nome, a quantidade e as formas que
    já existem dela (exemplares)."""

    def __init__(self) -> None:
        self.formas: List[Any] = []
        self.lidas: Optional[List[Any]] = None
        self.grupos: List[List[int]] = []          # todos os grupos de formas iguais (detectados)
        self.agrupado = False                      # True = cada grupo é uma peça com quantidade
        self.ids: List[int] = []                   # as peças distintas usadas no encaixe
        self.chaves: Dict[int, str] = {}
        self.nomes: Dict[int, str] = {}
        self.quantidades: Dict[int, Any] = {}
        self.exemplares: Dict[int, List[int]] = {}

    @property
    def grupos_iguais(self) -> List[List[int]]:
        return [g for g in self.grupos if len(g) > 1]


def chave_peca(lida: Any, indice: int) -> str:
    """A chave de uma peça na lista da tela: o StaticID do Corel ou, sem ele, a posição."""
    chave = getattr(lida, "chave", None) if lida is not None else None
    return chave or "i%d" % indice


def montar_lote(ponte: "corel.PonteCorel", formas: List[Any], op: Dict[str, Any],
                cache: Optional["corel.CacheGeometria"] = None,
                progresso: Optional[Callable[[int, int], None]] = None,
                cancelar: Optional[Callable[[], bool]] = None, ler_contornos: Optional[bool] = None) -> Lote:
    """Lê as peças (o contorno só uma vez por forma, com o cache), acha as iguais e monta as
    peças distintas com as quantidades de op['quantidades'] ({chave: n ou 'encher'})."""
    lote = Lote()
    lote.formas = list(formas)
    if ler_contornos is None:
        ler_contornos = modo_efetivo(op) == "contorno" or bool(op.get("agrupar_iguais"))
    if ler_contornos:
        cfg = contorno.precisao(op.get("precisao"))
        lote.lidas = ponte.ler_pecas(formas, tolerancia=cfg.tolerancia, cache=cache, progresso=progresso,
                                     cancelar=cancelar)
        assinaturas = [quantidades.Assinatura(l.indice, l.poligonos, l.linhas) for l in lote.lidas]
        lote.grupos = quantidades.agrupar_iguais(assinaturas)
    else:
        lote.grupos = [[i] for i in range(len(formas))]
    lote.agrupado = bool(op.get("agrupar_iguais")) and any(len(g) > 1 for g in lote.grupos)
    grupos = lote.grupos if lote.agrupado else [[i] for i in range(len(formas))]
    pedidas = op.get("quantidades") or {}
    por_indice = op.get("quantidades_por_indice") or {}   # linha de comando: {índice | '*': q}
    for g in grupos:
        rep = g[0]
        lida = lote.lidas[rep] if lote.lidas else None
        # a mesma chave da lista da tela (o StaticID), também no encaixe por retângulo (sem ler a curva)
        chave = chave_peca(lida, rep) if lida is not None else (corel.chave_forma(formas[rep]) or "i%d" % rep)
        lote.ids.append(rep)
        lote.chaves[rep] = chave
        nome = (getattr(lida, "nome", "") if lida is not None else "") or corel.nome_forma(formas[rep])
        lote.nomes[rep] = nome or "Peça %d" % (rep + 1)
        lote.exemplares[rep] = list(g)
        padrao = len(g)                 # agrupadas: as que já existem (nada muda sem mexer)
        valor = pedidas.get(chave, por_indice.get(rep, por_indice.get("*", padrao)))
        lote.quantidades[rep] = quantidades.ler_quantidade(valor)
    return lote


def calcular(ponte: "corel.PonteCorel", formas: List[Any], op: Dict[str, Any], largura: float, altura: float,
             avisar: Progresso, inicio: float, fatia: float,
             cancelar: Optional[Callable[[], bool]] = None,
             cache: Optional["corel.CacheGeometria"] = None, lote: Optional[Lote] = None) -> Any:
    """Lê as peças (retângulo ou contorno) e calcula o encaixe, com as quantidades, as peças
    iguais agrupadas e, se pedido, cada peça nas suas próprias chapas. Devolve
    (resultado, problemas, avisos, lote). A barra vai de `inicio` a `inicio + fatia`."""
    avisos: List[str] = []
    modo = modo_efetivo(op)
    if op.get("modo", "contorno") == "contorno" and modo != "contorno":
        avisos.append(contorno.AVISO_SEM_SHAPELY)
    precisa_ler = modo == "contorno" or bool(op.get("agrupar_iguais"))
    leitura = fatia * 0.3 if precisa_ler else 0.0   # da fatia, a leitura dos contornos fica com 30%

    def na_leitura(lidas: int, total: int) -> None:
        rt.item(lidas, total, "lendo contorno")
        avisar(inicio + leitura * lidas / max(1, total), "Lendo os contornos... (%d/%d)" % (lidas, total))

    if lote is None:
        if precisa_ler:
            avisar(inicio, "Lendo os contornos...")
        lote = montar_lote(ponte, formas, op, cache=cache, progresso=na_leitura, cancelar=cancelar)
    max_chapas = int(op.get("max_chapas") or 0) or None
    separar = bool(op.get("separar_paginas"))
    n_total = sum(1 for i in lote.ids if lote.quantidades[i] != 0)
    n_inst = sum(int(q) for q in lote.quantidades.values() if q != quantidades.ENCHER)
    descricao = "%d peça(s)" % n_inst if n_inst == n_total else "%d peça(s) (%d distintas)" % (n_inst, n_total)
    if any(q == quantidades.ENCHER for q in lote.quantidades.values()):
        descricao += " + encher a chapa"

    if modo == "retangulo":
        todas = {p.id: p for p in ponte.pecas(formas, pode_girar=op["rotacao"])}
        pecas = [todas[i] for i in lote.ids]
        texto = "Calculando o encaixe de %s..." % descricao
        funcao = encaixar
        extra: Dict[str, Any] = {}
    else:
        cfg = contorno.precisao(op.get("precisao"))
        todas = {p.id: p for p in ponte.pecas_de_lidas(formas, lote.lidas, pode_girar=op["rotacao"],
                                                   # espaço 0 = peças encostadas (guilhotina): a espessura do
                                                   # contorno não conta, como no modo retângulo
                                                   contar_espessura=op["espaco"] > 0)}
        pecas = [todas[i] for i in lote.ids]
        texto = "Encaixando pelo contorno %s (precisão %s)..." % (descricao, cfg.nome)
        funcao = contorno.encaixar_contorno
        extra = {"precisao_nome": op.get("precisao") or contorno.PRECISAO_PADRAO,
                 "limite_tempo": float(op.get("limite_tempo") or contorno.LIMITE_TEMPO_PADRAO)}
    avisar(inicio + leitura, texto)

    def no_calculo(feitas: int, total: int) -> None:
        rt.item(feitas, total, "encaixando peça")
        if cancelar is not None and cancelar():
            raise contorno.Cancelado()
        avisar(inicio + leitura + (fatia - leitura) * feitas / max(1, total), "%s (%d%%)"
               % (texto, int(100 * feitas / max(1, total))))

    comum = dict(espaco=op["espaco"], margem=op["margem"], rotacao=op["rotacao"], max_chapas=max_chapas,
                 cancelar=cancelar, sobra=op.get("sobra") or "retangular", lado=op.get("lado_sobra") or "direita")
    if separar:
        limite = extra.pop("limite_tempo", None)
        res = quantidades.encaixar_separado(funcao, pecas, largura, altura, quantidades=lote.quantidades,
                                            nomes=lote.nomes, progresso=no_calculo, limite_tempo=limite,
                                            **comum, **extra)
    else:
        res = funcao(pecas, largura, altura, quantidades=lote.quantidades, progresso=no_calculo,
                     **comum, **extra)
    res.nomes_pecas = dict(lote.nomes)
    avisos += [a for a in res.avisos if a not in avisos]
    # peças iguais agrupadas com quantidade menor que as que já existem: as que sobram ficam
    postas = res.colocadas_por_peca()
    for pid in lote.ids:
        q = lote.quantidades[pid]
        usadas = postas.get(pid, 0) if q == quantidades.ENCHER else int(q)
        sobra = len(lote.exemplares[pid]) - usadas
        if lote.agrupado and len(lote.exemplares[pid]) > 1 and sobra > 0:
            avisos.append("%d forma(s) igual(is) a \"%s\" não entraram no encaixe e ficaram onde estavam."
                          % (sobra, lote.nomes[pid]))
    problemas = verificar(res) if modo == "retangulo" else contorno.verificar_contorno(res, pecas)
    return res, problemas, avisos, lote


def _do_motor(motor: Optional["motores.Motor"], progresso: Optional[Progresso]):
    """(motor, avisar): sem motor, o CorelDRAW (como sempre foi); com outro motor, as mensagens da barra
    levam o nome dele no lugar de 'CorelDRAW'."""
    motor = motor or motores.obter(motores.COREL)
    avisar0 = progresso or (lambda fracao, texto: None)
    if motor.nome == motores.COREL:
        return motor, avisar0
    return motor, (lambda fracao, texto: avisar0(fracao, motores.trocar_nome(texto, motor)))


def ler_lista(op: Dict[str, Any], conectar: Optional[Callable[[], Any]] = None,
              progresso: Optional[Progresso] = None, cancelar: Optional[Callable[[], bool]] = None,
              cache: Optional["corel.CacheGeometria"] = None,
              motor: Optional["motores.Motor"] = None) -> Dict[str, Any]:
    """Lê a seleção (ou a página) e devolve a lista das peças distintas para a tela:
    {'ok', 'mensagem', 'avisos', 'n_formas', 'agrupado', 'grupos_iguais' (quantos grupos de
    peças iguais existem), 'iguais_total' (quantas formas estão nesses grupos), 'pecas': [{'chave',
    'nome', 'largura', 'altura', 'd' (miniatura: caminho SVG em mm, origem no canto da peça),
    'iguais' (formas iguais nesta linha), 'quantidade' (o padrão)}]}. Só LÊ o Corel (ou o motor escolhido)."""
    motor, avisar = _do_motor(motor, progresso)
    saida: Dict[str, Any] = {"ok": False, "mensagem": "", "avisos": [], "n_formas": 0, "agrupado": False,
                             "grupos_iguais": 0, "iguais_total": 0, "pecas": []}
    with motor.na_thread():
        try:
            avisar(0.0, "Conectando ao CorelDRAW...")
            ponte = motor.conectar(conectar)
            with ponte.em_milimetros():
                avisar(0.05, "Lendo as peças...")
                formas = ponte.ler_formas(pagina_inteira=op["pagina_inteira"])
                if op.get("separar_grupos"):
                    formas = ponte.separar_grupos(formas)
                saida["n_formas"] = len(formas)
                if not formas:
                    saida["avisos"] = list(ponte.avisos)
                    saida["mensagem"] = motores.trocar_nome(
                        MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO, motor)
                    return saida

                def na_leitura(lidas: int, total: int) -> None:
                    avisar(0.05 + 0.9 * lidas / max(1, total), "Lendo os contornos... (%d/%d)" % (lidas, total))

                lote = montar_lote(ponte, formas, op, cache=cache, progresso=na_leitura, cancelar=cancelar,
                                   ler_contornos=True)
                saida["avisos"] = list(ponte.avisos)
        except contorno.Cancelado:
            saida["cancelado"] = True
            saida["mensagem"] = "Leitura cancelada."
            return saida
        except (corel.ErroCorel, quantidades.ErroQuantidade) as erro:
            saida["mensagem"] = str(erro)
            return saida
    iguais = lote.grupos_iguais
    saida["grupos_iguais"] = len(iguais)
    saida["iguais_total"] = sum(len(g) for g in iguais)
    saida["agrupado"] = lote.agrupado
    for pid in lote.ids:
        lida = lote.lidas[pid]
        x0, y0, x1, y1 = lida.caixa()
        saida["pecas"].append({
            "chave": lote.chaves[pid], "nome": lote.nomes[pid],
            "largura": _r(x1 - x0), "altura": _r(y1 - y0),
            "d": miniatura(lida.poligonos, lida.linhas, x0, y0),
            "iguais": len(lote.exemplares[pid]),
            "quantidade": lote.quantidades[pid],
        })
    n = len(saida["pecas"])
    saida["ok"] = True
    if lote.agrupado:
        saida["mensagem"] = "%d peça(s) distinta(s) em %d forma(s)." % (n, len(formas))
    else:
        saida["mensagem"] = "%d peça(s) lida(s)." % n
    if iguais and not lote.agrupado:
        saida["mensagem"] += " Há %d grupo(s) de peças iguais (%d formas)." % (len(iguais), saida["iguais_total"])
    avisar(1.0, "Peças lidas.")
    return saida


MAX_PONTOS_MINIATURA = 160


def miniatura(poligonos: List[Any], linhas: List[Any], x0: float, y0: float) -> str:
    """Caminho SVG da peça (em mm, origem no canto superior esquerdo da caixa), com no máximo
    MAX_PONTOS_MINIATURA pontos por anel (a miniatura é pequena)."""
    partes = []
    for externo, furos in poligonos:
        for anel in [externo] + list(furos):
            if len(anel) < 3:
                continue
            passo = max(1, len(anel) // MAX_PONTOS_MINIATURA)
            pts = ["%.1f %.1f" % (x - x0, y - y0) for x, y in anel[::passo]]
            partes.append("M" + " L".join(pts) + " Z")
    for linha in linhas:
        if len(linha) >= 2:
            passo = max(1, len(linha) // MAX_PONTOS_MINIATURA)
            partes.append("M" + " L".join("%.1f %.1f" % (x - x0, y - y0) for x, y in linha[::passo]))
    return " ".join(partes)


def rodar(op: Dict[str, Any], simular: bool, conectar: Optional[Callable[[], Any]] = None,
          progresso: Optional[Progresso] = None,
          cancelar: Optional[Callable[[], bool]] = None,
          cache: Optional["corel.CacheGeometria"] = None,
          motor: Optional["motores.Motor"] = None) -> Dict[str, Any]:
    """Lê as peças do Corel, calcula o encaixe e (se não for simulação) move.

    op: as opções de configuracao.ler_opcoes. Devolve {'ok', 'simulado',
    'cancelado', 'mensagem', 'avisos', 'resumo', 'previa', 'n_pecas_lidas', 'pagina'}
    ('pagina': [largura, altura] da página lida na hora, quando a chapa é a página atual).
    Erros do Corel e do encaixe viram ok=False com a mensagem; erros
    inesperados sobem (quem chama grava o log). cancelar() devolvendo True
    interrompe a leitura e o cálculo (depois que as peças começam a ser
    movidas, não dá mais para cancelar: o Ctrl+Z desfaz).
    motor: o programa de desenho (motor.Motor); sem ele, o CorelDRAW, como sempre.
    """
    motor, avisar = _do_motor(motor, progresso)
    saida: Dict[str, Any] = {"ok": False, "simulado": bool(simular), "cancelado": False, "mensagem": "",
                             "avisos": [], "resumo": None, "previa": None, "n_pecas_lidas": 0,
                             "pagina": None}
    try:
        saida = _rodar(op, simular, conectar, avisar, cancelar, cache, motor, saida)
    finally:
        saida["mensagem"] = motores.trocar_nome(saida.get("mensagem") or "", motor)
    return saida


def _rodar(op, simular, conectar, avisar, cancelar, cache, motor, saida) -> Dict[str, Any]:
    nome = lambda texto: motores.trocar_nome(texto, motor)  # noqa: E731 - etapas do log com o nome do motor
    leitura = FATIA_LER_CONTORNO if modo_efetivo(op) == "contorno" else FATIA_LER
    fatia_calculo = (1.0 - leitura) if simular else FATIA_CALCULO_ENCAIXAR
    with motor.na_thread():
        try:
            avisar(0.0, "Conectando ao CorelDRAW...")
            with rt.etapa(nome("conectar ao CorelDRAW")):
                ponte = motor.conectar(conectar)
            with ponte.em_milimetros():
                avisar(0.02, "Lendo as peças...")
                with rt.etapa("encaixe: ler as peças"):
                    formas = ponte.ler_formas(pagina_inteira=op["pagina_inteira"])
                    if op.get("separar_grupos"):
                        formas = ponte.separar_grupos(formas)
                rt.nota("%d peça(s) lida(s)" % len(formas))
                saida["n_pecas_lidas"] = len(formas)
                if not formas:
                    saida["avisos"] = list(ponte.avisos)
                    saida["mensagem"] = MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO
                    return saida
                # 'Página atual': a página INTEIRA do documento ativo, lida agora (vale mesmo se
                # a página mudou depois da última leitura do estado do Corel)
                largura, altura = corel.tamanho_chapa(ponte, op["chapa"])
                if not op["chapa"]:
                    saida["pagina"] = [round(largura, 2), round(altura, 2)]
                    try:
                        configuracao.conferir_margem(op["margem"], largura, altura)
                    except configuracao.ErroValor as erro:
                        saida["avisos"] = list(ponte.avisos)
                        saida["mensagem"] = str(erro)
                        return saida
                with rt.etapa("encaixe: contornos e cálculo", total=len(formas)):
                    res, problemas, avisos, lote = calcular(ponte, formas, op, largura, altura, avisar,
                                                            0.04, leitura - 0.04 + fatia_calculo, cancelar,
                                                            cache=cache)
                saida["avisos"] = list(ponte.avisos) + avisos
                if problemas:  # não deveria acontecer; protege o desenho
                    saida["mensagem"] = ("Erro interno no encaixe; nada foi movido.\n"
                                         + "\n".join("- " + p for p in problemas[:10]))
                    return saida
                saida["resumo"] = resumo(res)
                saida["previa"] = previa(res, op["mesma_pagina"])
                if simular:
                    saida["ok"] = True
                    saida["mensagem"] = "Simulação: nada foi movido no CorelDRAW."
                    avisar(1.0, "Simulação pronta.")
                    return saida
                if not res.colocacoes:
                    saida["mensagem"] = ("Nenhuma peça coube na chapa; nada foi movido. Escolha um tamanho de página "
                                         "maior, diminua a margem e o espaço entre peças ou ligue \"Pode girar as peças\".")
                    return saida
                if cancelar is not None and cancelar():
                    raise contorno.Cancelado()
                inicio = leitura + fatia_calculo
                avisar(inicio, TEXTO_MOVENDO + "...")

                def no_mover(movidas: int, total: int) -> None:
                    rt.item(movidas, total, "movendo peça")
                    avisar(inicio + (1.0 - inicio) * movidas / max(1, total),
                           TEXTO_MOVENDO + "... (%d/%d)" % (movidas, total))

                avisos_antes = len(ponte.avisos)
                with rt.etapa(nome("encaixe: mover as peças no Corel"), total=len(res.colocacoes)):
                    ponte.aplicar(res, formas,
                                  ajustar_pagina=bool(op["chapa"]) and op["ajustar_pagina"],
                                  mesma_pagina=op["mesma_pagina"], progresso=no_mover,
                                  exemplares=lote.exemplares, paginas_por_peca=bool(op.get("separar_paginas")),
                                  marcar_sobra=bool(op.get("marcar_sobra")),
                                  centralizar_h=bool(op.get("centralizar_h")),
                                  centralizar_v=bool(op.get("centralizar_v")))
                rt.sem_item()
                saida["avisos"] += ponte.avisos[avisos_antes:]
                saida["ok"] = True
                saida["mensagem"] = "Pronto. " + MSG_DESFAZER
                avisar(1.0, "Pronto.")
                return saida
        except contorno.Cancelado:
            saida["cancelado"] = True
            saida["resumo"] = saida["previa"] = None
            saida["mensagem"] = MSG_CANCELADO
            return saida
        except (corel.ErroCorel, ErroEncaixe, quantidades.ErroQuantidade) as erro:
            saida["mensagem"] = str(erro)
            return saida


# ------------------------------------------------------------------ acabamento (adesivo e SVG do PathToMesh)
def ler_opcoes_acabamento(dados: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Opções das duas funções: dpi (300), modo_cor (auto|cmyk|rgb), pagina_inteira e, só do SVG,
    regras_antigas (desligada: fundo por tamanho e gradiente) com limite_mdf6 (320 mm; só vale com ela ligada).
    Valor inválido levanta nesting.acabamento.ErroAcabamento (mensagem em português)."""
    from nesting import acabamento as ac
    d = dict(dados or {})
    return {"dpi": ac.ler_dpi(d.get("dpi", ac.DPI_PADRAO)),
            "modo_cor": ac.ler_modo_cor(d.get("modo_cor", "auto")),
            "limite_mdf6": ac.ler_limite_mdf6(d.get("limite_mdf6", ac.LIMITE_MDF_6_PADRAO)),
            "regras_antigas": d.get("regras_antigas", False) in (True, "true", "True", 1, "1"),
            "pagina_inteira": bool(d.get("pagina_inteira", False)),
            "criar_base": d.get("criar_base", False) in (True, "true", "True", 1, "1"),
            "adesivo_no_svg": d.get("adesivo_no_svg", False) in (True, "true", "True", 1, "1")}


def acabamento(funcao: str, dados: Optional[Dict[str, Any]] = None,
               conectar: Optional[Callable[[], Any]] = None,
               progresso: Optional[Progresso] = None,
               motor: Optional["motores.Motor"] = None,
               cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """`cancelar()` (opcional, o botão Cancelar): conferido só ENTRE pilhas/etapas, nunca no meio de uma chamada;
    ao cancelar, o que já foi feito nesta execução é desfeito (`_desfazer_cancelado`) e a saída traz
    cancelado=True e a mensagem "Cancelado...". Sem `cancelar` o fluxo e o tempo são os de sempre.
    Roda 'adesivo' (organizar adesivo/gravação) ou 'svg' (pronto para o SVG do PathToMesh) na seleção.
    Devolve {'ok', 'mensagem', 'linhas' (o relatório, uma por peça), 'avisos'}. Erro de valor/Corel vira ok=False.
    motor: sem ele (ou Corel), o CorelDRAW exatamente como antes; o TraceDraw vai para `_acabamento_td`.

    A barra de progresso segue as etapas do log de tempo (`progresso_etapas`, pesos por etapa): o Andamento é
    ligado como observador do registro de tempo só durante a ação e sempre desligado no fim (erro inclusive)."""
    from nesting import acabamento as ac
    avisar = progresso or (lambda fracao, texto: None)
    td = motor is not None and motor.nome != motores.COREL
    if td:
        avisar = (lambda a0: lambda fracao, texto: a0(fracao, motores.trocar_nome(texto, motor)))(avisar)
    rodar = (lambda an: _acabamento_td(funcao, dados, motor, avisar, an, cancelar)) if td else (
        lambda an: _acabamento(funcao, dados, conectar, avisar, an, cancelar))
    try:
        op0 = ler_opcoes_acabamento(dados)
        andamento = progresso_etapas.Andamento(
            avisar, progresso_etapas.plano(funcao, op0["adesivo_no_svg"], op0["criar_base"],
                                           motor=motor.nome if td else motores.COREL))
    except ac.ErroAcabamento:
        return rodar(None)
    progresso_etapas.ligar(rt.REGISTRO, andamento)
    try:
        return rodar(andamento)
    finally:
        progresso_etapas.ligar(rt.REGISTRO, None)


def _cancelado_acabamento(saida: Dict[str, Any], passos: int, desfazer: Callable[[int], Any],
                          avisar: Progresso) -> Dict[str, Any]:
    """Fecha um ADESIVOS/SVG cancelado: desfaz os `passos` de desfazer que a execução já tinha dado (0 = nada mudou,
    então não desfaz nada, para nunca desfazer algo do usuário), avisa na barra e no log de tempo."""
    saida["cancelado"] = True
    saida["ok"] = False
    passos = max(0, int(passos))
    if passos == 0:
        texto = "Cancelado: nada foi mudado no desenho."
    else:
        try:
            desfazer(passos)
            texto = "Cancelado: o que já tinha sido feito nesta execução foi desfeito (%d passo(s) de desfazer)." % passos
        except Exception as erro:
            texto = ("Cancelado, mas não deu para desfazer sozinho (%s): use Ctrl+Z %d vez(es) para voltar ao "
                     "original." % (erro, passos))
    saida["mensagem"] = texto
    saida["linhas"] = [texto]
    rt.nota("CANCELADO pelo usuário: " + texto)
    avisar(0.0, "Cancelado.")
    return saida


def _acabamento_td(funcao, dados, motor, avisar, andamento, cancelar=None) -> Dict[str, Any]:
    """ADESIVOS, SVG (com 'Transformar em adesivo' e a base na conversão) no TraceDraw: mesmas regras do Corel, um
    run_script por etapa (tracedraw_acabamento.py e tracedraw_adesivo.py)."""
    import tracedraw_acabamento as tda
    from nesting import acabamento as ac
    saida: Dict[str, Any] = {"ok": False, "mensagem": "", "linhas": [], "avisos": []}
    try:
        op = ler_opcoes_acabamento(dados)
    except ac.ErroAcabamento as erro:
        saida["mensagem"] = str(erro)
        return saida
    nome = lambda texto: motores.trocar_nome(texto, motor)  # noqa: E731
    if funcao == "adesivo" and not motor.suporta("adesivo"):
        return dict(saida, em_breve=True, mensagem=motores.msg_em_breve("adesivo"))
    with motor.na_thread():
        try:
            avisar(0.0, nome("Conectando ao CorelDRAW..."))
            with rt.etapa(nome("conectar ao CorelDRAW")):
                ponte = motor.conectar()
            extra = {} if cancelar is None else {"cancelar": cancelar}   # sem cancelar: chamada idêntica à de antes
            if funcao == "adesivo":
                import tracedraw_adesivo as tad
                with rt.etapa("adesivo"):
                    ra = tad.organizar_adesivo(ponte.cliente, pagina_inteira=op["pagina_inteira"], dpi=op["dpi"],
                                               modo_cor=op["modo_cor"], **extra)
            else:
                r = tda.preparar_svg(ponte.cliente, pagina_inteira=op["pagina_inteira"],
                                     criar_base_op=op["criar_base"], base=(dados or {}).get("base"),
                                     regras_antigas=op["regras_antigas"], limite=op["limite_mdf6"],
                                     nome_pagina=NOME_PAGINA_SVG, adesivo_no_svg=op["adesivo_no_svg"],
                                     dpi=op["dpi"], modo_cor=op["modo_cor"], **extra)
        except contorno.Cancelado as c:
            def desfazer(n):
                for _ in range(n):
                    ponte.cliente.ferramenta("undo")
            return _cancelado_acabamento(saida, c.passos, desfazer, avisar)
        except motor.Erro as erro:
            saida["mensagem"] = str(erro)
            return saida
    if funcao == "adesivo":
        saida["avisos"] = list(ra["avisos"])
        if not ra["lidas"]:
            saida["mensagem"] = nome(MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO)
            return saida
        saida["ok"] = ra["feitas"] > 0
        saida["linhas"] = ra["linhas"]
        saida["mensagem"] = ("Adesivo: %d pilha(s) feita(s), %d com erro (as com erro ficaram como eram). " % (
            ra["feitas"], ra["falhas"])) + nome(MSG_DESFAZER)
        if ra.get("desfeito"):
            saida["mensagem"] = (
                "ADESIVOS NÃO APLICADO: a conferência depois de montar achou adesivo errado, então a montagem foi "
                "desfeita" + (" e o desenho voltou ao original." if ra.get("voltou", True) else
                              ", mas o desenho NÃO voltou igual: confira e use Ctrl+Z.") +
                " Veja o relatório e mande o log ao suporte.")
        elif ra["falhas"] and not ra["feitas"]:
            saida["mensagem"] = ("ADESIVOS NÃO APLICADO: nenhuma pilha passou na conferência (o desenho não foi "
                                 "mexido). Veja o motivo no relatório e mande o log ao suporte.")
        if saida["ok"]:
            andamento.concluir() if andamento else avisar(1.0, "Pronto.")
        return saida
    saida["avisos"] = list(r["avisos"])
    if not r["copiadas"]:
        saida["mensagem"] = nome(MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO)
        return saida
    saida["ok"] = r["ok"]
    resumo = ("Pronto para SVG numa PÁGINA NOVA ('%s', já ativa; os originais ficaram intactos na '%s'): %d peça(s) "
              "pintada(s), %d não tratada(s)." % (NOME_PAGINA_SVG, r["origem"], r["tratadas"], r["nao_tratadas"]))
    if r["base_criada"]:
        resumo += " Base criada (um Ctrl+Z a mais desfaz a base)."
    if r.get("resumo_adesivo"):
        resumo += " " + r["resumo_adesivo"]
    if r["aviso_base"]:
        resumo += " " + r["aviso_base"]
    if r["arquivo"]:
        resumo += " SVG exportado em %s." % r["arquivo"]
    if r["cores_exatas"] is False:
        resumo += " ATENÇÃO: alguma cor de material não saiu exata no SVG (veja o relatório)."
    saida["linhas"] = ["Cópia: %d objeto(s) copiado(s) para a página nova '%s'; os originais continuam intactos na "
                       "página '%s'." % (r["copiadas"], NOME_PAGINA_SVG, r["origem"])] + r["linhas"]
    saida["arquivo"] = r["arquivo"]
    saida["mensagem"] = resumo + " " + nome(MSG_DESFAZER_SVG)
    if saida["ok"]:
        andamento.concluir() if andamento else avisar(1.0, "Pronto.")
    return saida


def _acabamento(funcao, dados, conectar, avisar, andamento, cancelar=None) -> Dict[str, Any]:
    import corel_acabamento
    from nesting import acabamento as ac
    conectar = conectar or (lambda: corel.conectar(abrir=False))
    saida: Dict[str, Any] = {"ok": False, "mensagem": "", "linhas": [], "avisos": []}
    try:
        op = ler_opcoes_acabamento(dados)
    except ac.ErroAcabamento as erro:
        saida["mensagem"] = str(erro)
        return saida
    with corel.com_na_thread():
        try:
            avisar(0.0, "Conectando ao CorelDRAW...")
            with rt.etapa("conectar ao CorelDRAW"):
                ponte = corel.PonteCorel(conectar())
            with ponte.em_milimetros():
                with rt.etapa("ler a seleção"):
                    formas = ponte.ler_formas(pagina_inteira=op["pagina_inteira"])
                rt.nota("%d objeto(s) lido(s)" % len(formas))
                saida["avisos"] = list(ponte.avisos)
                if not formas:
                    saida["mensagem"] = MSG_SEM_PECAS_PAGINA if op["pagina_inteira"] else MSG_SEM_PECAS_SELECAO
                    return saida
                extra = {} if cancelar is None else {"cancelar": cancelar}   # sem cancelar: chamadas idênticas às de antes
                passos = 0                    # passos de desfazer já dados nesta execução (para o Cancelar)
                contorno.checar_cancelamento(cancelar)
                if funcao == "adesivo":
                    with rt.etapa("adesivo", total=len(formas)):
                        r = corel_acabamento.organizar_adesivo(ponte, formas, op["dpi"], op["modo_cor"], **extra)
                    saida["ok"] = r["feitas"] > 0
                    resumo = "Adesivo: %d pilha(s) feita(s), %d com erro (as com erro ficaram como eram)." % (
                        r["feitas"], r["falhas"])
                else:
                    # tudo (base, magenta, conversão) acontece numa CÓPIA, em página nova; os originais ficam
                    # como estão na página de origem. A página nova fica ativa no fim.
                    pagina_origem = _tentar_nome_pagina(ponte.pagina)
                    ponte.doc.BeginCommandGroup(NOME_DESFAZER_COPIA)
                    try:
                        with rt.etapa("SVG: copiar para página nova", total=len(formas)):
                            _, formas = ponte.copiar_para_pagina_nova(formas, NOME_PAGINA_SVG)
                    finally:
                        ponte.doc.EndCommandGroup()
                    passos = 1                # a cópia para a página nova é 1 passo de desfazer
                    contorno.checar_cancelamento(cancelar, passos)
                    linhas_pagina = ["Cópia: %d objeto(s) copiado(s) para a página nova '%s'; os originais "
                                     "continuam intactos na página '%s'." % (
                                         len(formas), NOME_PAGINA_SVG, pagina_origem)]
                    linhas_adesivo, resumo_adesivo = [], ""
                    if op["adesivo_no_svg"]:   # 'Transformar em adesivo': só nas cópias, antes das cores
                        with rt.etapa("SVG: transformar em adesivo", total=len(formas)):
                            try:
                                ra = corel_acabamento.adesivo_para_svg(ponte, formas, op["dpi"], op["modo_cor"],
                                                                       **extra)
                            except contorno.Cancelado as c:
                                c.passos += passos
                                raise
                        formas = ra["formas"]
                        linhas_adesivo, resumo_adesivo = ra["linhas"], ra["resumo"]
                        if ra["feitos"]:
                            passos += 1       # a montagem dos PowerClips é 1 passo de desfazer
                        contorno.checar_cancelamento(cancelar, passos)
                    aviso_base, linhas_base = "", []
                    if op["criar_base"]:      # a base apoia-se nas cópias (selecionadas na página nova)
                        contorno.checar_cancelamento(cancelar, passos)
                        import corel_catalogo
                        with rt.etapa("SVG: criar a base"):
                            _, aviso_base, linhas_base = corel_catalogo.criar_base_na_conversao(
                                ponte, (dados or {}).get("base"), formas)
                    if not op["criar_base"]:  # depois da base, quantos passos há não é conhecido: aí não cancela
                        contorno.checar_cancelamento(cancelar, passos)
                    with rt.etapa("SVG: cores e CMYK", total=len(formas)):
                        r = corel_acabamento.preparar_svg(ponte, formas, op["limite_mdf6"],
                                                          regras_antigas=op["regras_antigas"])
                    saida["ok"] = r["tratadas"] > 0
                    resumo = ("Pronto para SVG numa PÁGINA NOVA ('%s', já ativa; os originais ficaram intactos "
                              "na '%s'): %d peça(s) pintada(s), %d não tratada(s)." % (
                                  NOME_PAGINA_SVG, pagina_origem, r["tratadas"], r["nao_tratadas"]))
                    if linhas_base:
                        resumo += " Base criada (um Ctrl+Z a mais desfaz a base)."
                    if resumo_adesivo:
                        resumo += " " + resumo_adesivo
                    r = dict(r, linhas=linhas_pagina + linhas_adesivo + linhas_base
                             + ([aviso_base] if aviso_base else []) + list(r["linhas"]))
                    if aviso_base:
                        resumo += " " + aviso_base
                    if not op["pagina_inteira"]:     # só a seleção pode deixar adesivo para trás (KAR25004)
                        import corel_catalogo
                        for falta in corel._tentar(lambda: corel_catalogo.avisos_de_adesivos(ponte), []) or []:
                            r["linhas"].append("ATENÇÃO: " + falta)
                            resumo += " ATENÇÃO: " + falta + "."
                saida["linhas"] = r["linhas"]
                saida["mensagem"] = resumo + " " + (MSG_DESFAZER if funcao == "adesivo" else MSG_DESFAZER_SVG)
                if saida["ok"]:      # 100% só quando deu certo; erro volta ao estado normal pela tela
                    andamento.concluir() if andamento else avisar(1.0, "Pronto.")
                return saida
        except contorno.Cancelado as c:
            return _cancelado_acabamento(saida, c.passos, lambda n: ponte.doc.Undo(n), avisar)
        except corel.ErroCorel as erro:
            saida["mensagem"] = str(erro)
            return saida
