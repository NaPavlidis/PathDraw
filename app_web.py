"""Janela do programa PathDraw no visual novo (pywebview + WebView2).

Faz o mesmo que a janela Tkinter do pathdraw_app.py: as duas usam o mesmo
pathdraw_app.Controlador (estado do CorelDRAW, tamanhos, simular e encaixar). Aqui fica só a
ponte com a tela: a classe Api (js_api) e o envio dos eventos para o app.js.

A tela fica em ui_web/app.html (+ app.js, estilo.css e tema.css, os mesmos estilos do
launcher). O pywebview só é importado dentro de iniciar(): a Api pode ser usada (e testada) sem
janela. Se o pywebview faltar ou a janela falhar, o pathdraw_app.py abre a janela Tkinter.
"""
import json
import os
import queue
import threading
import traceback

import registro_erros as reg
import tema_janela
import pathdraw_app as programa

PASTA_WEB = os.path.join(reg.PASTA_PROJETO, "ui_web")
PAGINA = os.path.join(PASTA_WEB, "app.html")
TAMANHO_JANELA = (1120, 780)
TAMANHO_MINIMO = (720, 560)


class Api:
    """Métodos chamados pelo app.js (window.pywebview.api.<método>). As tarefas demoradas rodam
    em threads (no Controlador); o resultado chega à tela por window.pathDraw.evento({...}).
    Só os métodos públicos daqui ficam visíveis para o JavaScript."""

    def __init__(self, funcoes=None, pasta=None):
        self._janela = None
        self._fila = queue.Queue()
        self._eventos = []                 # sem janela (testes), os eventos ficam aqui
        self._fechada = False
        self._fundo = tema_janela.fundo_translucido_pywebview   # testes trocam
        kw ={"pasta": pasta} if pasta else {}
        self._c = programa.Controlador(self._fila.put, funcoes, **kw)
        threading.Thread(target=self._enviar_fila, name="eventos-janela", daemon=True).start()

    # ------------------------------------------------------------ eventos
    def _ligar_janela(self, janela):
        self._janela = janela

    def _enviar_fila(self):
        while True:
            dados = self._fila.get()
            if dados is None:
                return
            janela = self._janela
            if janela is None:
                self._eventos.append(dados)
                continue
            if self._fechada:
                continue
            if dados.get("tipo") == "fechar":
                self._fechada = True
                try:
                    janela.destroy()
                except Exception:
                    pass
                continue
            try:
                janela.evaluate_js("window.pathDraw && window.pathDraw.evento(%s)"
                                   % json.dumps(dados, ensure_ascii=False))
            except Exception as e:
                reg.gravar_log("janela web", f"Não deu para atualizar a tela: {e}", traceback.format_exc())

    def _esperar(self, timeout=20):
        """Testes: espera as tarefas e a fila terminarem e devolve os eventos."""
        self._c.esperar(timeout)
        self._fila.put({"tipo": "_fim"})
        for _ in range(int(timeout * 100)):
            if self._eventos and self._eventos[-1].get("tipo") == "_fim":
                self._eventos.pop()
                break
            threading.Event().wait(0.01)
        return list(self._eventos)

    # ------------------------------------------------------------ chamadas da tela
    def estado_inicial(self):
        return self._c.estado_inicial()

    def verificar_tudo(self):
        return self._c.verificar_tudo()

    # ------------------------------------------------------------ fundo translúcido (Windows 11)
    def ativar_fundo_translucido(self):
        """Liga o Acrylic do Windows 11 atrás da página (tema_janela.fundo_translucido_pywebview).
        Só com ok=True a tela passa o fundo para translúcido; senão fica a cor sólida."""
        if self._janela is None:
            return {"ok": False, "motivo": "sem janela"}
        try:
            return self._fundo(self._janela)
        except Exception as e:
            return {"ok": False, "motivo": str(e)}

    def abrir_pasta_logs(self):
        return self._c.abrir_pasta_logs()

    def log_estado(self):
        return self._c.log_estado()

    def log_nivel(self, nivel):
        return self._c.log_nivel(nivel)

    def log_copiar(self):
        return self._c.log_copiar()

    def log_abrir_pasta(self):
        return self._c.log_abrir_pasta()

    def atualizar_corel(self):
        return self._c.atualizar_corel()

    def escolher_motor(self, nome):
        """Seletor 'Corel / TraceDraw' (salvo no config.local.json)."""
        return self._c.escolher_motor(nome)

    def copiar_diagnostico(self):
        return self._c.copiar_diagnostico()

    def tamanhos(self):
        return self._c.tamanhos()

    def validar_tamanho(self, largura, altura):
        return self._c.validar_tamanho(largura, altura)

    def salvar_tamanho(self, nome, largura, altura):
        return self._c.salvar_tamanho(nome, largura, altura)

    def remover_tamanho(self, id_tamanho):
        return self._c.remover_tamanho(id_tamanho)

    def guardar_opcoes(self, opcoes):
        return self._c.guardar_opcoes(opcoes)

    def predefinicoes(self):
        return self._c.predefinicoes()

    def predefinicao_aplicar(self, nome):
        return self._c.predefinicao_aplicar(nome)

    def predefinicao_nenhuma(self):
        return self._c.predefinicao_nenhuma()

    def predefinicao_salvar(self, nome, opcoes):
        return self._c.predefinicao_salvar(nome, opcoes)

    def predefinicao_salvar_como(self, nome, opcoes):
        return self._c.predefinicao_salvar_como(nome, opcoes)

    def predefinicao_renomear(self, nome, novo, opcoes=None):
        return self._c.predefinicao_renomear(nome, novo, opcoes)

    def predefinicao_excluir(self, nome):
        return self._c.predefinicao_excluir(nome)

    def _dialogo_arquivo(self, salvar, nome_sugerido=""):
        """Abre o diálogo de salvar/abrir do Windows e devolve o caminho (ou None se cancelou).
        Os testes trocam esta função."""
        import webview
        tipos = ("Predefinições do PathDraw (*.json)", "Todos os arquivos (*.*)")
        if self._janela is None:
            return None
        enum = getattr(webview, "FileDialog", None)
        tipo = (enum.SAVE if salvar else enum.OPEN) if enum else (webview.SAVE_DIALOG if salvar else webview.OPEN_DIALOG)
        r = self._janela.create_file_dialog(tipo, save_filename=nome_sugerido, file_types=tipos) if salvar \
            else self._janela.create_file_dialog(tipo, allow_multiple=False, file_types=tipos)
        if not r:
            return None
        return r if isinstance(r, str) else r[0]

    def predefinicoes_exportar(self, nome=None):
        """'Exportar': todas (nome vazio) ou só a 'nome'; pergunta onde salvar no diálogo do Windows."""
        import predefinicoes
        nome = nome or None
        try:                                     # confere antes de abrir o diálogo
            predefinicoes.exportar_dados(self._c.predef, nome)
        except predefinicoes.ErroPredefinicao as e:
            return self._c._predef_resposta(False, str(e))
        destino = self._dialogo_arquivo(True, predefinicoes.NOME_SUGERIDO)
        if not destino:
            r = self._c._predef_resposta(True, "")
            r["cancelado"] = True
            return r
        if not os.path.splitext(destino)[1]:
            destino += ".json"
        return self._c.predefinicoes_exportar(destino, nome)

    def predefinicoes_importar_escolher(self):
        """'Importar', 1º passo: diálogo de abrir, valida e devolve os nomes que já existem."""
        origem = self._dialogo_arquivo(False)
        if not origem:
            r = self._c._predef_resposta(True, "")
            r["cancelado"] = True
            return r
        return self._c.predefinicoes_importar_ler(origem)

    def predefinicoes_importar_aplicar(self, decisoes=None):
        return self._c.predefinicoes_importar_aplicar(decisoes)

    def ler_pecas(self, opcoes):
        return self._c.ler_pecas(opcoes)

    def aplicar_quantidade_todas(self, valor, atuais=None):
        return self._c.aplicar_quantidade_todas(valor, atuais)

    def organizar_adesivo(self, opcoes=None):
        return self._c.organizar_adesivo(opcoes)

    def preparar_svg(self, opcoes=None):
        return self._c.preparar_svg(opcoes)

    def catalogo(self, acao, dados=None):
        return self._c.catalogo(acao, dados)

    def _dialogo_pasta(self):
        """Diálogo de escolher pasta do Windows (None se cancelou). Os testes trocam esta função."""
        import webview
        if self._janela is None:
            return None
        enum = getattr(webview, "FileDialog", None)
        r = self._janela.create_file_dialog(enum.FOLDER if enum else webview.FOLDER_DIALOG)
        if not r:
            return None
        return r if isinstance(r, str) else r[0]

    def catalogo_escolher_pasta(self):
        pasta = self._dialogo_pasta()
        return self._c.catalogo("pasta", {"pasta": pasta}) if pasta else {"ok": True, "cancelado": True}

    def base_trocar_escolher_pasta(self):
        """'Salvar em' do Tirar base em perspectiva: só devolve a pasta ('' = cancelou)."""
        return {"ok": True, "pasta": self._dialogo_pasta() or ""}

    def simular(self, opcoes):
        return self._c.simular(opcoes)

    def encaixar(self, opcoes):
        return self._c.encaixar(opcoes)

    def cancelar(self):
        return self._c.cancelar()

    def registrar_erro(self, resumo, detalhes=""):
        return self._c.registrar_erro(resumo, detalhes)


class InterfaceIndisponivel(RuntimeError):
    """A janela web não pode ser usada: o pathdraw_app.py abre a janela Tkinter."""


def iniciar(api=None, webview=None):
    """Abre a janela (bloqueia até ela fechar). Levanta exceção se o pywebview ou o WebView2 não
    funcionarem, para o pathdraw_app.py abrir a janela Tkinter."""
    if webview is None:
        import webview
    if not os.path.isfile(PAGINA):
        raise InterfaceIndisponivel(f"não achei a tela ({os.path.relpath(PAGINA, reg.PASTA_PROJETO)})")
    api = api or Api()
    largura, altura = TAMANHO_JANELA
    janela = webview.create_window(f"{tema_janela.NOME_APP} - encaixe de peças no CorelDRAW", url=PAGINA,
                                   js_api=api, width=largura, height=altura, min_size=TAMANHO_MINIMO,
                                   background_color=tema_janela.TEMA["fundo"])
    api._ligar_janela(janela)
    problema = []

    def ao_mostrar():
        renderizador = str(getattr(webview, "renderer", "") or "")
        if tema_janela.eh_windows() and renderizador and renderizador != "edgechromium":
            problema.append(f"o pywebview abriu com o motor '{renderizador}' (sem o WebView2)")
            janela.destroy()
            return
        tema_janela.preparar_hwnd(tema_janela.hwnd_pywebview(janela))
        api._c.janela_pronta()             # o launcher espera este sinal para se fechar

    def ao_fechar():
        # no meio de um encaixe, não fecha (o passo de desfazer do Corel ficaria aberto)
        return api._c.pode_fechar()

    janela.events.shown += ao_mostrar
    try:
        janela.events.closing += ao_fechar
    except Exception:
        pass
    opcoes = {"gui": "edgechromium"} if tema_janela.eh_windows() else {}
    webview.start(**opcoes)
    if problema:
        raise InterfaceIndisponivel(problema[0])
    return api
