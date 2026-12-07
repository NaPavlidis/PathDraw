"""'Enviar ao catálogo': junta a lógica pura (catalogo/) com a ponte COM (corel_catalogo.py).
Um documento por vez; sem rede: o servidor acha os arquivos na pasta sincronizada."""
from __future__ import annotations

import os
import shutil
import tempfile
from typing import Any, Callable, Dict, Optional

import corel
import corel_catalogo
from catalogo import caminhos, conferencia as cf, ficha

Conectar = Optional[Callable[[], Any]]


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


def conferir(conectar: Conectar = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        return dict(cf.conferir(corel_catalogo.ler_itens(ponte)), ok=True, mensagem="")
    return _com_corel(acao, conectar)


def selecionar(ids, conectar: Conectar = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        n = corel_catalogo.selecionar(ponte, list(ids or []))
        return {"ok": n > 0, "mensagem": "%d peça(s) selecionada(s) no CorelDRAW." % n if n else
                "Não achei a peça na página atual: confira de novo."}
    return _com_corel(acao, conectar)


def limpar(conectar: Conectar = None) -> Dict[str, Any]:
    def acao(ponte: Any) -> Dict[str, Any]:
        linhas = corel_catalogo.limpar(ponte)
        return {"ok": True, "linhas": linhas, "mensagem": (
            "Limpeza: %d ação(ões). Um Ctrl+Z desfaz tudo." % len(linhas) if linhas else "Nada para limpar.")}
    return _com_corel(acao, conectar)


def _publicar(pasta_temp: str, nome: str, texto: str, destino: str) -> None:
    """Copia as imagens exportadas e grava o SVG por último, de uma vez (a pasta é sincronizada)."""
    pasta = os.path.dirname(destino)
    os.makedirs(pasta, exist_ok=True)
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


def exportar(dados: Dict[str, Any], pasta_programa: str, versao: str = "",
             conectar: Conectar = None) -> Dict[str, Any]:
    """dados: codigo, modalidade, altura_mm, largura_mm, documento (o do cartão), sobrescrever,
    aceitar_vermelho, janela_corel.
    Quando falta uma confirmação devolve {'ok': False, 'confirmar': 'sobrescrever'|'vermelho'} sem gravar."""
    def acao(ponte: Any) -> Dict[str, Any]:
        documento = _caminho_documento(ponte)
        if "documento" in dados and dados["documento"] != documento:
            # o cartão é de outro .cdr: gravar agora trocaria o SVG de um troféu pelo de outro
            return {"ok": False, "mensagem": "O documento ativo mudou: clique em 'Ler documento' de novo."}
        raiz = _raiz(documento, pasta_programa)
        destino = caminhos.destino_svg(raiz, dados.get("modalidade"), dados.get("codigo"))
        codigo = caminhos.validar_nome(dados.get("codigo"), "Código")
        if os.path.exists(destino) and not dados.get("sobrescrever"):
            return {"ok": False, "confirmar": "sobrescrever", "mensagem": "Já existe: %s. Sobrescrever?" % destino}
        conf = cf.conferir(corel_catalogo.ler_itens(ponte))
        if conf["semaforo"] == cf.VERMELHO and not dados.get("aceitar_vermelho"):
            return {"ok": False, "confirmar": "vermelho", "conferencia": conf,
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
        return {"ok": True, "destino": destino, "semaforo": semaforo, "avisos": avisos,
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
