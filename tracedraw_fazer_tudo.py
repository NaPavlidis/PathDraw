"""Botão 'Fazer tudo' (só TraceDraw): um clique para o troféu ABERTO. Só encadeia o que já existe:

    ler o documento (catalogo/caminhos) -> procurar a base (tracedraw_trocar_base.verificar) -> trocar a base, materiais,
    adesivo, conferência, SVG no catálogo e CDR 25 novo (tracedraw_pronto.executar)

Sem prévia: o clique é a confirmação. Cada pedido recomeça do zero (nada fica guardado entre as perguntas) e as perguntas
vêm ANTES de qualquer mudança no desenho; a da conferência vermelha vem depois, com o desenho já de volta ao original:
    'codigo'       código ou modalidade não identificados      -> volta com codigo e modalidade
    'varios_trofeus' sem base e há troféus lado a lado ('trofeus': n, caixa, tem_base) -> volta com sem_base = True
    'sobrescrever' | 'existe' | 'vermelho'                     -> as mesmas de tracedraw_base_exportar
Não achou base: CRIA a Automática 3+6 mm no pé (`ttb.previa_criar`; nada sai do desenho), menos em MEDALHA, que vai sem.
`sem_base` = exportar sem base nenhuma. Já tem base de verdade: segue sem trocar. Num '-pronto.cdr' o que vale é a página 'PathDraw SVG' (com as correções do
usuário), que é refeita e não fica em dobro no CDR novo. Falhou ou cancelou: o desenho, a página e a seleção voltam."""
from __future__ import annotations

import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import registro_tempo as rt
import servico_catalogo as sc
import tracedraw_acabamento as tda
import tracedraw_base_exportar as tbe
import tracedraw_catalogo as tcat
import tracedraw_pronto as tp
import tracedraw_trocar_base as ttb
from catalogo import caminhos, pronto as arq
from nesting.contorno import Cancelado, checar_cancelamento

tb = ttb.tb
MSG_CANCELADO = "Cancelado: o desenho está como antes e nada foi gravado."
MSG_MUDOU = "O desenho aberto mudou: clique em 'Fazer tudo' de novo."
MSG_CODIGO = "Não sei de que troféu é este desenho. Confira o código e a modalidade (os nomes das pastas no catálogo)."
MSG_CRIADA = "base criada: o desenho não tinha base"
MSG_DUVIDA = "o desenho pode já ter uma base na imagem: confira se não ficou com duas"
MSG_VARIOS = ("Há %d troféus lado a lado neste desenho:\n%s\n\nO PathDraw ainda não escolhe um deles: deixe só o "
              "troféu que vai exportar, ou exporte o desenho inteiro sem trocar a base.")
# o que aparece na barra a partir daqui já não se cancela (está gravando)
TEXTOS_GRAVANDO = ("Gravando o SVG", "Salvando o CDR", "Pronto")

JS_PAGINAS = r"""
const D = ActiveDocument; const ps = []; D.Pages.forEach(p => ps.push({indice: p.Index, id: p.id, nome: p.Name}));
print(JSON.stringify({documento: D.Name, pagina: ActivePage.Index, selecao: D.Selection.ids, paginas: ps}));
"""
JS_ATIVAR = "ActiveDocument.Pages.Item(%(n)s).Activate(); print('{}');"


class _Parou(Exception):
    def __init__(self, etapa: str, erro: Exception) -> None:
        super().__init__("Parei na etapa '%s': %s." % (etapa, str(erro).rstrip(".") or type(erro).__name__))


def _identificar(original: str, titulo: str, raiz: str) -> Tuple[str, str, bool]:
    """(código, modalidade, certeza). Certeza = o arquivo está em CATALOGO/modalidade/código. Fora dali, um palpite pelo
    nome do arquivo (só se houver uma pasta única com ele), que o usuário confirma."""
    d = caminhos.do_documento(original)
    if raiz and d["raiz"] and arq.mesmo_arquivo(d["raiz"], raiz):
        return d["codigo"], d["modalidade"], True
    nome = re.sub(r"\.cdr$", "", titulo.strip(), flags=re.I)
    nome = nome[:-len(arq.SUFIXO_CDR)] if nome.lower().endswith(arq.SUFIXO_CDR) else nome
    achados = [(c, m) for m in (caminhos._dirs(raiz) if raiz else []) for c in caminhos._dirs(os.path.join(raiz, m))
               if c.lower() == nome.lower()]
    return achados[0] + (False,) if len(achados) == 1 else ("", "", False)


def _base_de_verdade(arv: Any) -> List[Dict[str, Any]]:
    return [o for o in arv.folhas_da_pagina() if o.get("tipo") != tda.TIPO_BITMAP
            and tda.material(tda.cor_contorno(o)).get("tipo") == "BASE"]


def _pagina_a_usar(cliente: Any, paginas: Dict[str, Any], real: bool) -> Tuple[Any, Dict[str, Any]]:
    """(a página que vira o SVG, já ativa, {'altura', 'placa', ...} para o tp.executar). Com base de verdade: a 'PathDraw
    SVG' mais nova, a aberta ou a primeira, a que tiver a base. Sem: a aberta."""
    prontas = [p["indice"] for p in paginas["paginas"] if p["nome"] == tda.NOME_PAGINA_SVG]
    ordem = list(dict.fromkeys((prontas[-1:] + [paginas["pagina"], 1]) if real else [paginas["pagina"]]))
    for n in ordem:
        cliente.script_json(JS_ATIVAR % {"n": int(n)})
        arv = tda.ler(cliente)
        if not real or tda.tem_base(arv):
            break
    sem: Dict[str, Any] = {"altura": 0.0, "placa": [], "adesivo": True, "pagina_velha": None, "avisos": []}
    if real and n in prontas:              # materiais e fundo já decididos (ou corrigidos à mão): ficam
        sem.update(pagina_velha=arv.pagina.get("id"), adesivo=bool(tcat._pendentes(arv)))
        return arv, sem
    try:
        itens = ttb._itens(arv)
        base = {int(o["id"]) for o in _base_de_verdade(arv)}
        fora = [int(o["id"]) for o in itens if {int(f["id"]) for f in arv.folhas([o["id"]])} & base]
        placa: List[Dict[str, Any]] = []
        if fora:
            antiga = tb.bases.caixa_envolvente([tb.caixa(o) for o in itens if int(o["id"]) in fora])
            pe = ttb._medir_pe(cliente, arv, itens, fora)
            placa = tb.sobre_a_base(itens, fora, antiga, pe[2] if pe else tb.trofeu(itens, fora)[3])
        sem["altura"] = tb.altura_sem_base(itens, fora, {int(o["id"]) for o in placa})
        sem["placa"] = [tb.caixa(o) for o in placa]
        if not fora and tb.fundo_de_6(sem["altura"]):
            sem["avisos"].append("O fundo foi para MDF 6 mm pela altura do desenho inteiro, que inclui a base desenhada")
    except tb.ErroTroca as e:
        sem["avisos"].append("Não medi a altura do troféu (%s): confira se o fundo é de 3 ou 6 mm" % str(e).rstrip("."))
    return arv, sem


def _cores(arvore: Any, previa: Any) -> str:
    if previa:
        return "; ".join("%s %s" % (c["nome"].lower(), c["hex"]) for c in previa)
    return "; ".join("%s %s" % (tda.material(tda.cor_contorno(o)).get("nome_material"),
                                (o.get("fc") or {}).get("hex") or "sem preenchimento") for o in _base_de_verdade(arvore))


def _resumo(r: Dict[str, Any], trocou: bool, real: bool, cores: str, avisos: List[str],
            criou: bool = False) -> List[str]:
    base = ("base criada (o desenho não tinha)" if criou else
            "base em perspectiva trocada pela de verdade" if trocou else
            "a base de verdade que já existia ficou" if real else "base NÃO trocada")
    conferir = list(avisos)
    altura, largura = r["medidas"]["altura_mm"], r["medidas"]["largura_mm"]
    if not (altura and largura):
        conferir.append("não achei a peça do corpo para medir o troféu: a ficha foi sem altura e largura")
    if r["sem_material"]:
        conferir.append("%d peça(s) sem material reconhecido" % len(r["sem_material"]))
    if r["duvidas"]:
        conferir.append("material de %d peça(s) que foram para MDF 3 mm" % len(r["duvidas"]))
    conferir += [x[len("ATENÇÃO: "):] for x in r["linhas"] if x.startswith("ATENÇÃO: ") and "SEM material" not in x]
    if any(x.startswith("Imagem solta") for x in r["linhas"]):
        conferir.append("imagem solta, sem material")
    conferir += [x for x in r["avisos"] if not x.startswith("base criada automaticamente")][:3]      # já está em 'Feito'
    return (["Feito: %s; materiais e adesivo aplicados." % base, "SVG: " + r["svg"],
             "CDR 25 (aberto agora): " + r["cdr"], "Cores da base: " + (cores or "não há base de verdade"),
             "Medidas na ficha: altura %s, largura %s mm" % tuple(str(x).replace(".", ",") for x in (altura, largura))]
            + (["Confira: %s." % x.rstrip(".") for x in conferir] or ["Nada a conferir: conferência verde."]))


def fazer(dados: Dict[str, Any], pasta_programa: str, versao: str, motor: Any, base: Any,
          preferencias: Callable[[], str], cancelar: Optional[Callable[[], bool]] = None,
          titulo_cartao: str = "") -> Dict[str, Any]:
    """`dados`: troca (os ajustes, como em tbe), dpi, modo_cor, cartao ({codigo, modalidade, altura_mm, largura_mm}: só o
    que o usuário mudou no cartão; vale se o desenho aberto ainda é o do cartão, `titulo_cartao`) e as respostas das
    perguntas. {'ok', 'mensagem', 'resumo', 'linhas', 'cartao', 'documento'...} ou {'confirmar'}."""
    return tcat._com_td(lambda c: _fazer(c, dados, pasta_programa, versao, base, preferencias(), cancelar, titulo_cartao),
                        motor)


def _fazer(cliente: Any, dados: Dict[str, Any], pasta_programa: str, versao: str, base: Any, preferencias: str,
           cancelar: Any, titulo_cartao: str) -> Dict[str, Any]:
    voltar: Any = None
    abertos = 0                     # passos de Ctrl+Z dos grupos abertos para achar a base
    nome_etapa = "ler o documento"

    def desistir(r: Dict[str, Any]) -> Dict[str, Any]:
        """A página e a seleção de antes. Só se perde a seleção: não vale trocar a mensagem por outro erro."""
        if abertos:
            try:
                ttb.desfazer_passos(cliente, abertos)
            except Exception as e:
                rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        if voltar:
            try:
                ttb.restaurar(cliente, voltar)
            except Exception as e:
                rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        return r

    try:
        checar_cancelamento(cancelar)
        with rt.etapa("catálogo: ler o documento"):
            original, titulo = tp.documento(cliente, preferencias)
            arv = tda.ler(cliente)
            if tcat._previas(arv):
                return {"ok": False, "mensagem": tcat.PREVIA_PENDENTE}
            if dados.setdefault("desenho", [original, titulo]) != [original, titulo]:
                return {"ok": False, "mensagem": MSG_MUDOU}
            raiz = caminhos.raiz_do_caminho(original) or caminhos.detectar_raiz(caminhos.ler_config(pasta_programa))
            codigo, modalidade, certo = _identificar(original, titulo, raiz)
            do_cartao = dados.get("cartao") if titulo and titulo == titulo_cartao else None
            do_cartao = do_cartao if isinstance(do_cartao, dict) else {}
            codigo = str(dados.get("codigo") or do_cartao.get("codigo") or codigo)
            modalidade = str(dados.get("modalidade") or do_cartao.get("modalidade") or modalidade)
            certo = certo or bool(dados.get("codigo")) or bool(do_cartao.get("codigo") and do_cartao.get("modalidade"))
            pergunta = {"ok": False, "confirmar": "codigo", "codigo": codigo, "modalidade": modalidade}
            if raiz and not (certo and codigo and modalidade):
                return dict(pergunta, mensagem=MSG_CODIGO)
            try:
                destino = caminhos.destino_svg(raiz, modalidade, codigo)
            except caminhos.ErroCatalogo as e:
                if not raiz:
                    raise
                return dict(pergunta, mensagem=str(e))
            medidas = {k: do_cartao[k] for k in ("altura_mm", "largura_mm") if do_cartao.get(k)}
        checar_cancelamento(cancelar)

        nome_etapa = "procurar a base"
        achado = ttb.verificar(cliente)
        if not dados.get("sem_base"):
            achado, abertos = ttb.achar_abrindo_grupos(cliente, achado)
        estado = achado["estado"]
        trocar, real = estado == ttb.ENCONTRADA, estado == ttb.REAL
        criar = medalha = False
        if not (trocar or real or dados.get("sem_base")):
            varios = achado.get("trofeus")
            medalha = modalidade.strip().upper().startswith("MEDALHA")     # medalha não tem base
            if varios:
                return desistir({"ok": False, "confirmar": "varios_trofeus", "trofeus": varios,
                                 "mensagem": MSG_VARIOS % (len(varios), "\n".join(
                                     "%d (da esquerda): %.0f x %.0f mm, %s" % (
                                         t["n"], t["caixa"]["w"], t["caixa"]["h"],
                                         "base reconhecida" if t["tem_base"] else "sem base reconhecida")
                                     for t in varios))})
            criar = not medalha

        nome_etapa = "ver onde gravar"
        troca = dict(dados.get("troca") or {}, pronto=True, dpi=dados.get("dpi"), modo_cor=dados.get("modo_cor"))
        if os.path.exists(destino) and not dados.get("sobrescrever"):
            return desistir(tcat.pergunta_sobrescrever(destino))
        gravar = tbe.destinos_prontos(troca, original, titulo, destino)
        if os.path.exists(gravar["cdr"]):
            if dados.get("existente") == "outro_nome":
                gravar = dict(arq.outro_nome(gravar), svg=destino)
            elif dados.get("existente") != "substituir":
                return desistir({"ok": False, "confirmar": "existe",
                                 "mensagem": "Já existe:\n%s\n\nO que fazer com o CDR novo?" % gravar["cdr"]})
        opcoes = sc.opcoes_bitmap(dict(troca, adesivo_bitmap=True))

        nome_etapa = "preparar a troca da base" if trocar else "criar a base" if criar else "ler a página"
        paginas = cliente.script_json(JS_PAGINAS)
        voltar = {k: paginas[k] for k in ("documento", "pagina", "selecao")}
        previa = plano = sem_troca = None
        avisos: List[str] = []
        if trocar:
            if paginas["pagina"] != 1:
                avisos.append("usei a primeira página, a da base em perspectiva; estava aberta a página %d" % paginas["pagina"])
            previa = tbe.montar_previa(cliente, troca, base, preferencias, destino)
            plano = previa["plano"]
        elif criar:
            if paginas["pagina"] != 1:
                avisos.append("criei a base na primeira página; estava aberta a página %d" % paginas["pagina"])
            previa = ttb.previa_criar(cliente, str(troca.get("forma") or "auto"), troca.get("cores"))
            abertos += previa["passos"]
            plano = previa["plano"]
            avisos.append(MSG_CRIADA)
            if previa["duvida"]:
                plano["conferir"] = [MSG_DUVIDA]
        else:
            with rt.etapa("fazer tudo: sem troca"):
                _, sem_troca = _pagina_a_usar(cliente, paginas, real)
            avisos += sem_troca["avisos"]
            if medalha:
                avisos.append("medalha não tem base: exportei sem criar")
        checar_cancelamento(cancelar)

        nome_etapa = ""                 # daqui em diante quem diz a etapa e desfaz é o tp.executar
        r = tp.executar(cliente, plano, gravar, original, opcoes["dpi"], opcoes["modo_cor"], versao,
                        catalogo=dict(medidas, codigo=codigo, modalidade=modalidade,
                                      aceitar_vermelho=dados.get("aceitar_vermelho")),
                        sem_troca=sem_troca, cancelar=cancelar)
    except Cancelado:
        return desistir({"ok": False, "cancelado": True, "mensagem": MSG_CANCELADO})
    except tp.ConferenciaVermelha as e:
        return desistir({"ok": False, "confirmar": "vermelho", "conferencia": e.conferencia, "mensagem": "A conferência está "
                         "VERMELHA (há peça que não vai aparecer no 3D). O desenho voltou ao que era e nada foi gravado. "
                         "Fazer tudo mesmo assim?"})
    except Exception as e:
        rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        if nome_etapa:
            texto = "%s O desenho está como antes e nada foi gravado." % _Parou(nome_etapa, e)
        else:
            texto = tbe._frase(e)
        return desistir({"ok": False, "mensagem": texto, "linhas": getattr(e, "linhas", [])})
    if cancelar is not None and cancelar():
        avisos.append("o Cancelar chegou quando os arquivos já estavam sendo gravados, então terminei")
    resumo = _resumo(r, trocar, real, _cores(r["arvore"], previa and previa["cores"]), avisos, criar)
    return {"ok": True, "destino": destino, "semaforo": r["semaforo"], "avisos": r["avisos"], "conferencia": r["conferencia"],
            "linhas": r["linhas"], "detalhes": r["detalhes"], "documento": tcat.documento_aberto(cliente), "titulo": tcat._info(cliente).get("title") or "",
            "tem_base": trocar or real or criar, "base_criada": criar, "resumo": resumo, "cartao": dict(r["medidas"], codigo=codigo, modalidade=modalidade),
            "mensagem": "Pronto: %s enviado ao catálogo (%s)." % (codigo, r["semaforo"])}
