"""'Enviar ao catálogo': junta a lógica pura (catalogo/) com a ponte COM (corel_catalogo.py).
Um documento por vez; sem rede: o servidor acha os arquivos na pasta sincronizada."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from typing import Any, Callable, Dict, Optional
from urllib.parse import unquote

import corel
import corel_catalogo
import corel_materiais
from catalogo import adesivos as cad, caminhos, conferencia as cf, ficha, materiais as mt, pronto as arq
from nesting import acabamento as ac

Conectar = Optional[Callable[[], Any]]
PREVIA_PENDENTE = ("Há uma prévia de materiais na página: clique em 'Aplicar' ou 'Descartar prévia' "
                   "(ou Ctrl+Z no Corel) antes.")


def _com_corel(acao: Callable[[Any], Dict[str, Any]], conectar: Conectar) -> Dict[str, Any]:
    with corel.com_na_thread():
        try:
            ponte = corel.PonteCorel((conectar or (lambda: corel.conectar(abrir=False)))())
            with ponte.em_milimetros():
                return acao(ponte)
        except (corel.ErroCorel, caminhos.ErroCatalogo) as e:
            return {"ok": False, "mensagem": str(e)}


def _caminho_documento(ponte: Any) -> str:
    nome = str(corel._tentar(lambda: ponte.doc.FullFileName) or "")
    return nome if os.path.dirname(nome.replace("\\", "/")) else ""


def _raiz(ponte_doc: str, pasta_programa: str) -> str:
    """A raiz do catálogo para gravar: três níveis acima do .cdr; sem documento salvo, a configurada."""
    return caminhos.do_documento(ponte_doc)["raiz"] or caminhos.detectar_raiz(caminhos.ler_config(pasta_programa))


def cartao(pasta_programa: str, conectar: Conectar = None) -> Dict[str, Any]:
    """Código, modalidade e medidas do documento ativo (tudo editável na tela)."""
    def acao(ponte: Any) -> Dict[str, Any]:
        doc = _caminho_documento(ponte)
        d = caminhos.do_documento(doc)
        corpo = cf.corpo(corel_catalogo.ler_itens(ponte))
        avisos = []
        if not doc:
            avisos.append("O documento ainda não foi salvo: salve o .cdr na pasta do troféu.")
        elif caminhos.e_copia_de_seguranca(os.path.basename(doc.replace("\\", "/"))):
            avisos.append("Atenção: o documento aberto é uma cópia de segurança.")
        if doc and not caminhos.raiz_do_caminho(doc):
            avisos.append("O documento não está dentro de uma pasta CATALOGO.")
        if (corel._tentar(lambda: int(ponte.doc.Pages.Count), 1) or 1) > 1:
            avisos.append("O documento tem várias páginas: só a página atual é conferida e exportada.")
        return {"ok": True, "mensagem": " ".join(avisos), "documento": doc, "codigo": d["codigo"],
                "modalidade": d["modalidade"],
                "largura_mm": round(corpo.largura_mm, 1) if corpo else 0,
                "altura_mm": round(corpo.altura_mm, 1) if corpo else 0}
    return _com_corel(acao, conectar)


def conferir(conectar: Conectar = None, base: Any = None) -> Dict[str, Any]:
    """base: (nome, valores) da predefinição escolhida, para avisar que ela será criada ao exportar."""
    def acao(ponte: Any) -> Dict[str, Any]:
        conf = cf.conferir(corel_catalogo.ler_itens(ponte), base_nome=base[0] if base else "")
        cad.acrescentar(conf, corel_catalogo.avisos_de_adesivos(ponte))
        return dict(conf, ok=True, mensagem="")
    return _com_corel(acao, conectar)


def criar_base_agora(base: Any, conectar: Conectar = None) -> Dict[str, Any]:
    if not base:
        return {"ok": False, "mensagem": "Escolha uma predefinição de base (está em 'Não criar base')."}

    def acao(ponte: Any) -> Dict[str, Any]:
        if corel_materiais.previas(ponte):
            return {"ok": False, "mensagem": PREVIA_PENDENTE}
        try:
            linhas = corel_catalogo.criar_base_agora(ponte, base[0], base[1])
        except Exception as e:
            return {"ok": False, "mensagem": "Não criei a base: %s." % e}
        return {"ok": True, "linhas": linhas, "conferencia": cf.conferir(corel_catalogo.ler_itens(ponte)),
                "mensagem": "Base '%s' criada: veja no CorelDRAW. Um Ctrl+Z desfaz." % base[0]}
    return _com_corel(acao, conectar)


def medir_base(conectar: Conectar = None) -> Dict[str, Any]:
    """Os 'valores' da base selecionada no Corel (não muda nada)."""
    def acao(ponte: Any) -> Dict[str, Any]:
        try:
            return {"ok": True, "valores": corel_catalogo.medir_base_selecionada(ponte), "mensagem": ""}
        except ValueError as e:
            return {"ok": False, "mensagem": "Não medi a base: %s." % e}
    return _com_corel(acao, conectar)


def selecionar(ids, conectar: Conectar = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        n = corel_catalogo.selecionar(ponte, list(ids or []))
        return {"ok": n > 0, "mensagem": "%d peça(s) selecionada(s) no CorelDRAW." % n if n else
                "Não achei a peça na página atual: confira de novo."}
    return _com_corel(acao, conectar)


def opcoes_bitmap(dados: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A opção 'adesivo sempre em bitmap' (ligada se não vier nada) com o DPI e o modo de cor do adesivo.
    None = desligada. Valor inválido: ErroCatalogo."""
    if dados.get("adesivo_bitmap", True) is False:
        return None
    try:
        return {"dpi": ac.ler_dpi(dados.get("dpi") or ac.DPI_PADRAO),
                "modo_cor": ac.ler_modo_cor(dados.get("modo_cor") or "auto")}
    except ac.ErroAcabamento as e:
        raise caminhos.ErroCatalogo(str(e))


def limpar(conectar: Conectar = None, dados: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        if corel_materiais.previas(ponte):
            return {"ok": False, "mensagem": PREVIA_PENDENTE}
        prep = corel_catalogo.preparar(ponte, opcoes_bitmap(dados or {}), limpeza=True)
        linhas = prep["linhas"]
        return {"ok": True, "linhas": linhas, "diagnostico": prep["diagnostico"], "mensagem": (
            "Limpeza: %d ação(ões). Um Ctrl+Z desfaz tudo." % len(linhas) if linhas else "Nada para limpar.")}
    return _com_corel(acao, conectar)


def ignorar_selecao(conectar: Conectar = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        try:
            n = corel_catalogo.ignorar_selecao(ponte)
        except Exception as e:
            return {"ok": False, "mensagem": "Não consegui tirar a seleção do SVG: %s" % e}
        return {"ok": n > 0, "mensagem": (
            "%d objeto(s) movidos para a camada oculta '%s' (fora do SVG). Um Ctrl+Z desfaz." % (
                n, corel_catalogo.NOME_CAMADA_FORA) if n else
            "Selecione no CorelDRAW a base desenhada em perspectiva e clique de novo.")}
    return _com_corel(acao, conectar)


def _identidade(ponte: Any) -> str:
    """Para saber se a tabela de materiais ainda é do documento ativo (salvo ou não)."""
    return _caminho_documento(ponte) or str(corel._tentar(lambda: ponte.doc.Name) or "")


def sugerir_materiais(pasta_programa: str, conectar: Conectar = None) -> Dict[str, Any]:
    """Tabela peça -> material com o motivo, e a prévia no Corel. Não muda as peças."""
    def acao(ponte: Any) -> Dict[str, Any]:
        _, log = corel_materiais.descartar(ponte)       # prévia anterior não entra na conta
        diagnostico: list = []
        pecas, fora = corel_materiais.ler_pecas(ponte, diagnostico)
        linhas = mt.sugerir(pecas, mt.ler_regras(pasta_programa))
        log += corel_materiais.mostrar_previa(ponte, linhas)
        mensagem = ("%d peça(s). Corrija na lista e clique em 'Aplicar'; as peças ainda não mudaram."
                    % len(linhas) if linhas else "Não achei peças na página atual.")
        if fora:
            mensagem += " %d objeto(s) de fora (texto, linha solta, invisível ou travado)." % fora
        return {"ok": True, "materiais_pecas": linhas, "tabela": mt.tabela(), "linhas": log,
                "diagnostico": diagnostico,
                "documento": _identidade(ponte), "mensagem": mensagem}
    return _com_corel(acao, conectar)


def aplicar_materiais(pasta_programa: str, sugestao: Optional[Dict[str, Any]], escolhas: Any,
                      conectar: Conectar = None) -> Dict[str, Any]:
    """sugestao: o resultado de sugerir_materiais; escolhas: {id: cor da tabela ou '' (não mexer)}."""
    if not sugestao or not sugestao.get("materiais_pecas"):
        return {"ok": False, "mensagem": "Clique em 'Sugerir materiais' antes de aplicar."}
    if not isinstance(escolhas, dict) or any(c and c not in cf.ptm.MAPA_MATERIAIS for c in escolhas.values()):
        return {"ok": False, "mensagem": "Escolha de material inválida."}
    tabela = sugestao["materiais_pecas"]

    def acao(ponte: Any) -> Dict[str, Any]:
        if (_identidade(ponte) != sugestao.get("documento")
                or corel_materiais.faltando(ponte, [x["id"] for x in tabela])):
            return {"ok": False, "mensagem": "O documento ou a página mudou: clique em 'Sugerir materiais' de novo."}
        log, erros = corel_materiais.aplicar(ponte, tabela, escolhas)
        certas = [x for x in tabela if str(x["id"]) not in erros]
        regras, aprendi = mt.aprender(mt.ler_regras(pasta_programa), certas, escolhas)
        if aprendi:
            try:
                mt.gravar_regras(pasta_programa, regras)
            except OSError as e:
                aprendi = ["ERRO: não gravei as regras aprendidas (%s)" % e]
        return {"ok": True, "linhas": log + aprendi, "mensagem": (
            "Materiais aplicados%s. Um Ctrl+Z volta à prévia; outro tira a prévia."
            % (" com %d erro(s)" % len(erros) if erros else "")),
            "conferencia": cf.conferir(corel_catalogo.ler_itens(ponte))}
    return _com_corel(acao, conectar)


def descartar_previa(conectar: Conectar = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        n, log = corel_materiais.descartar(ponte)
        return {"ok": True, "linhas": log, "mensagem": "Prévia descartada: nada mudou nas peças." if n else
                "Não havia prévia na página atual."}
    return _com_corel(acao, conectar)


def regras_materiais(pasta_programa: str, apagar: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Lista as regras aprendidas; com apagar={'tipo','valor'} tira uma antes."""
    regras = mt.ler_regras(pasta_programa)
    if apagar:
        regras = mt.apagar(regras, str(apagar.get("tipo")), str(apagar.get("valor")))
        try:
            mt.gravar_regras(pasta_programa, regras)
        except OSError as e:
            return {"ok": False, "mensagem": "Não consegui gravar as regras: %s" % e}
    return {"ok": True, "regras": [dict(r, texto=mt.descrever_regra(r)) for r in regras],
            "mensagem": "%d regra(s) aprendida(s)." % len(regras)}


def _publicar(pasta_temp: str, nome: str, texto: str, destino: str) -> None:
    """Copia as imagens exportadas e grava o SVG por último, de uma vez (a pasta é sincronizada). No catálogo nunca
    vai imagem embutida (viram arquivos em `<código>_Images/`) nem sobra imagem de um SVG anterior."""
    pasta = os.path.dirname(destino)
    os.makedirs(pasta, exist_ok=True)
    codigo = os.path.splitext(nome)[0]
    texto, embutidas = arq.separar_imagens(texto, codigo)
    sub = codigo + "_Images"
    if embutidas:
        os.makedirs(os.path.join(pasta_temp, sub), exist_ok=True)
        for arquivo, dados in embutidas.items():
            with open(os.path.join(pasta_temp, sub, arquivo), "wb") as f:
                f.write(dados)
    novas = set(os.listdir(os.path.join(pasta_temp, sub))) if os.path.isdir(os.path.join(pasta_temp, sub)) else set()
    for item in os.listdir(pasta_temp):
        origem = os.path.join(pasta_temp, item)
        if item == nome:
            continue
        if os.path.isdir(origem):
            shutil.copytree(origem, os.path.join(pasta, item), dirs_exist_ok=True)
        else:
            shutil.copy2(origem, os.path.join(pasta, item))
    parcial = destino + ".parcial"
    try:
        with open(parcial, "w", encoding="utf-8", newline="") as f:
            f.write(texto)
        os.replace(parcial, destino)
    finally:
        if os.path.exists(parcial):
            os.remove(parcial)
    antigas = os.path.join(pasta, sub)
    if os.path.isdir(antigas):          # só as geradas pela exportação (<código>_ImgIDn) que o SVG novo não usa
        usadas = unquote(texto)
        for item in os.listdir(antigas):
            if (re.fullmatch(re.escape(codigo) + r"_ImgID\d+\.(png|jpe?g)", item, re.I) and item not in novas
                    and item not in usadas):
                os.remove(os.path.join(antigas, item))


def exportar(dados: Dict[str, Any], pasta_programa: str, versao: str = "",
             conectar: Conectar = None, base: Any = None) -> Dict[str, Any]:
    """dados: codigo, modalidade, altura_mm, largura_mm, documento (o do cartão), sobrescrever,
    aceitar_base, aceitar_vermelho, janela_corel, adesivo_bitmap, dpi, modo_cor.
    base: (nome, valores) da predefinição de base, ou None (não criar).
    Antes de conferir, prepara a página (adesivos em bitmap e base) num passo de desfazer.
    Quando falta uma confirmação devolve {'ok': False, 'confirmar': 'sobrescrever'|'base'|'vermelho'} sem gravar."""
    def acao(ponte: Any) -> Dict[str, Any]:
        documento = _caminho_documento(ponte)
        if "documento" in dados and dados["documento"] != documento:
            # o cartão é de outro .cdr: gravar agora trocaria o SVG de um troféu pelo de outro
            return {"ok": False, "mensagem": "O documento ativo mudou: clique em 'Ler documento' de novo."}
        if corel_materiais.previas(ponte):
            return {"ok": False, "mensagem": PREVIA_PENDENTE}
        raiz = _raiz(documento, pasta_programa)
        destino = caminhos.destino_svg(raiz, dados.get("modalidade"), dados.get("codigo"))
        codigo = caminhos.validar_nome(dados.get("codigo"), "Código")
        if os.path.exists(destino) and not dados.get("sobrescrever"):
            return {"ok": False, "confirmar": "sobrescrever", "mensagem": "Já existe: %s. Sobrescrever?" % destino}
        prep = corel_catalogo.preparar(ponte, opcoes_bitmap(dados), base)
        linhas = prep["linhas"]
        if prep["erro"]:
            return {"ok": False, "linhas": linhas, "mensagem": "Nada foi gravado: não consegui criar a base (%s). "
                    "Para exportar sem ela, escolha 'Não criar base'." % prep["erro"]}
        conf = cad.acrescentar(cf.conferir(corel_catalogo.ler_itens(ponte)), corel_catalogo.avisos_de_adesivos(ponte))
        if prep["gradientes"]:
            conf["avisos"].append({"nivel": cf.AMARELO, "tipo": "gradiente", "ids": [],
                                   "texto": "%d gradiente(s) não viraram cor chapada (veja o log)."
                                            % prep["gradientes"]})
            conf["semaforo"] = cf.pior(conf["semaforo"], cf.AMARELO)
        if prep["falhas"]:
            conf["avisos"].append({"nivel": cf.AMARELO, "tipo": "bitmap", "ids": [],
                                   "texto": "%d adesivo(s) não viraram bitmap (veja o log)." % prep["falhas"]})
            conf["semaforo"] = cf.pior(conf["semaforo"], cf.AMARELO)
        if prep["base"] and not dados.get("aceitar_base"):
            return {"ok": False, "confirmar": "base", "conferencia": conf, "linhas": linhas,
                    "diagnostico": prep["diagnostico"],
                    "mensagem": "Criei a base automática '%s': veja no CorelDRAW. Exportar com ela? "
                                "(Um Ctrl+Z no Corel desfaz a preparação.)" % prep["base"]}
        if conf["semaforo"] == cf.VERMELHO and not dados.get("aceitar_vermelho"):
            return {"ok": False, "confirmar": "vermelho", "conferencia": conf, "linhas": linhas,
                    "diagnostico": prep["diagnostico"],
                    "mensagem": "A conferência está VERMELHA (há peça que não vai aparecer no 3D). "
                                "Exportar mesmo assim?"}
        with tempfile.TemporaryDirectory(prefix="pathdraw-svg-") as temp:
            nome = codigo + ".svg"
            saida = os.path.join(temp, nome)
            try:
                if not corel_catalogo.exportar_svg(ponte, saida, bool(dados.get("janela_corel"))):
                    return {"ok": False, "mensagem": "Exportação cancelada."}
                with open(saida, encoding="utf-8-sig", newline="") as f:
                    texto = f.read()
            except Exception as e:
                return {"ok": False, "mensagem": "O CorelDRAW não exportou o SVG: %s" % e}
            ruins = ficha.problemas_do_formato(texto)
            if ruins:
                return {"ok": False, "mensagem": "Nada foi gravado: %s. Marque 'Mostrar as opções de SVG do "
                        "Corel' e exporte de novo." % "; ".join(ruins)}
            antes_do_svg = len(conf["avisos"])
            cad.acrescentar(conf, corel_catalogo.avisos_de_adesivos(ponte, texto))
            if len(conf["avisos"]) > antes_do_svg and not dados.get("aceitar_vermelho"):
                return {"ok": False, "confirmar": "vermelho", "conferencia": conf, "linhas": linhas,
                        "diagnostico": prep["diagnostico"],
                        "mensagem": "Falta adesivo no SVG (%s). Exportar mesmo assim?" % conf["avisos"][0]["texto"]}
            # a verdade sobre materiais é o SVG (é o que o servidor lê); os avisos são os da conferência
            do_svg = cf.conferir(cf.itens_do_svg(texto), medir=False)
            semaforo = cf.pior(conf["semaforo"], do_svg["semaforo"])
            avisos = [a["texto"] for a in conf["avisos"]]
            if semaforo != conf["semaforo"]:
                avisos += ["No SVG: " + a["texto"] for a in do_svg["avisos"] if a["nivel"] == semaforo]
            d = ficha.montar(codigo, caminhos.validar_nome(dados.get("modalidade"), "Modalidade"),
                             dados.get("altura_mm"), dados.get("largura_mm"), do_svg["materiais"],
                             do_svg["resina"], semaforo, avisos, "PathDraw %s" % (versao or "?"))
            try:
                _publicar(temp, nome, ficha.inserir(texto, d), destino)
            except (OSError, ValueError) as e:
                return {"ok": False, "mensagem": "Não consegui gravar %s: %s" % (destino, e)}
        return {"ok": True, "destino": destino, "semaforo": semaforo, "avisos": avisos, "conferencia": conf,
                "linhas": linhas, "diagnostico": prep["diagnostico"],
                "mensagem": "SVG enviado ao catálogo (%s): %s" % (semaforo, destino)}
    return _com_corel(acao, conectar)


def faltam(pasta_programa: str, documento: str = "") -> Dict[str, Any]:
    raiz = caminhos.detectar_raiz(caminhos.ler_config(pasta_programa), documento)
    try:
        itens = caminhos.o_que_falta(raiz)
    except caminhos.ErroCatalogo as e:
        return {"ok": False, "mensagem": str(e), "raiz": raiz, "itens": []}
    return {"ok": True, "raiz": raiz, "itens": itens,
            "mensagem": "%d troféu(s) sem SVG ou com SVG antigo." % len(itens)}


def definir_pasta(pasta_programa: str, pasta_catalogo: str) -> Dict[str, Any]:
    pasta_catalogo = str(pasta_catalogo or "").strip()
    if pasta_catalogo and not os.path.isdir(pasta_catalogo):
        return {"ok": False, "mensagem": "Essa pasta não existe: %s" % pasta_catalogo}
    try:
        caminhos.gravar_config(pasta_programa, pasta_catalogo)
    except OSError as e:
        return {"ok": False, "mensagem": "Não consegui gravar a configuração: %s" % e}
    return faltam(pasta_programa)


def abrir_cdr(caminho: str, pasta_programa: str, conectar: Conectar = None) -> Dict[str, Any]:
    """Abre um .cdr da lista do que falta (só arquivos dentro da pasta CATALOGO)."""
    raiz = caminhos.detectar_raiz(caminhos.ler_config(pasta_programa))
    real = os.path.realpath(caminho or "")
    if not (os.path.isfile(real) and real.lower().endswith(".cdr")
            and (not raiz or real.startswith(os.path.realpath(raiz) + os.sep))):
        return {"ok": False, "mensagem": "Arquivo não encontrado na pasta CATALOGO: %s" % caminho}
    with corel.com_na_thread():
        try:
            app = (conectar or (lambda: corel.conectar(abrir=False)))()
            app.OpenDocument(caminho)
        except Exception as e:
            return {"ok": False, "mensagem": "O CorelDRAW não abriu o arquivo: %s" % e}
    return {"ok": True, "mensagem": "Aberto no CorelDRAW: %s" % os.path.basename(caminho)}
