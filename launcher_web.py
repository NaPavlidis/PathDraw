"""Janela do launcher do Trace-Draw no visual novo (pywebview + WebView2), o mesmo do programa.

Faz o mesmo que a janela Tkinter do launcher.py: as duas usam o mesmo
launcher.ControladorLauncher (atualização, dependências e abrir o programa). Aqui fica só a ponte
com a tela: a classe Api (js_api) e o envio dos eventos para o ui_web/launcher.js.

O pywebview só é importado dentro de iniciar(): a Api pode ser usada (e testada) sem janela. Se o
pywebview faltar ou a janela falhar, o launcher.py abre a janela Tkinter.
"""
import json
import os
import queue
import threading
import traceback

import launcher
import registro_erros as reg
import tema_janela

PASTA_WEB = os.path.join(reg.PASTA_PROJETO, "ui_web")
PAGINA = os.path.join(PASTA_WEB, "launcher.html")
TAMANHO_JANELA = (640, 500)
TAMANHO_MINIMO = (480, 380)


class Api:
    """Métodos chamados pelo launcher.js (window.pywebview.api.<método>). Os eventos chegam à
    tela por window.traceDraw.evento({...}). Só os métodos públicos ficam visíveis para o JS."""

    def __init__(self, funcoes=None, pasta=None, argv=None):
        self._janela = None
        self._fila = queue.Queue()
        self._eventos = []                 # sem janela (testes), os eventos ficam aqui
        self._fechada = False
        kw = {"pasta": pasta} if pasta else {}
        self._c = launcher.ControladorLauncher(self._fila.put, funcoes, argv=launcher.ARGV if argv is None else argv, **kw)
        threading.Thread(target=self._enviar_fila, name="eventos-launcher", daemon=True).start()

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
                janela.evaluate_js("window.traceDraw && window.traceDraw.evento(%s)"
                                   % json.dumps(dados, ensure_ascii=False))
            except Exception as e:
                reg.gravar_log("launcher web", f"Não deu para atualizar a tela: {e}", traceback.format_exc())

    def _esperar(self, timeout=20):
        """Testes: espera a sequência e a fila terminarem e devolve os eventos."""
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

    def iniciar(self):
        return self._c.iniciar()

    def tentar_de_novo(self):
        return self._c.tentar_de_novo()

    def abrir_mesmo_assim(self):
        return self._c.abrir_mesmo_assim()

    def abrir_pasta_logs(self):
        return self._c.abrir_pasta_logs()

    def fechar(self):
        return self._c.fechar()

    def registrar_erro(self, resumo, detalhes=""):
        return self._c.registrar_erro(resumo, detalhes)


class InterfaceIndisponivel(RuntimeError):
    """A janela web não pode ser usada: o launcher.py abre a janela Tkinter."""


def iniciar(api=None, webview=None):
    """Abre a janela (bloqueia até ela fechar). Levanta exceção se o pywebview ou o WebView2 não
    funcionarem, para o launcher.py abrir a janela Tkinter."""
    if webview is None:
        import webview
    if not os.path.isfile(PAGINA):
        raise InterfaceIndisponivel(f"não achei a tela ({os.path.relpath(PAGINA, reg.PASTA_PROJETO)})")
    api = api or Api()
    largura, altura = TAMANHO_JANELA
    janela = webview.create_window(tema_janela.NOME_APP, url=PAGINA, js_api=api, width=largura, height=altura,
                                   min_size=TAMANHO_MINIMO, background_color=tema_janela.TEMA["fundo"])
    api._ligar_janela(janela)
    problema = []

    def ao_mostrar():
        renderizador = str(getattr(webview, "renderer", "") or "")
        if tema_janela.eh_windows() and renderizador and renderizador != "edgechromium":
            problema.append(f"o pywebview abriu com o motor '{renderizador}' (sem o WebView2)")
            janela.destroy()
            return
        tema_janela.preparar_hwnd(tema_janela.hwnd_pywebview(janela))

    janela.events.shown += ao_mostrar
    opcoes = {"gui": "edgechromium"} if tema_janela.eh_windows() else {}
    webview.start(**opcoes)
    if problema:
        raise InterfaceIndisponivel(problema[0])
    return api
