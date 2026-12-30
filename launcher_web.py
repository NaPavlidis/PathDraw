"""Launcher do PathDraw no visual novo (pywebview + WebView2, o mesmo estilo de ui_web/).

Faz o mesmo que a janela Tkinter do launcher.py, com as mesmas funções de lá:
  1. procura atualização no GitHub e, se achar e o usuário ainda NÃO clicou em "Abrir o app", baixa e
     aplica sozinha, mostrando o progresso na tela (se a atualização mudou o próprio launcher, ele se
     reinicia sozinho: veja launcher.decidir_reinicio). Se já clicou, fica para a próxima abertura;
     clicar durante a atualização espera ela terminar e então abre; se falhar, só avisa e deixa abrir;
  2. instala as dependências (pip: requirements-base.txt, com o pywin32, o requirements.txt, com o
     pywebview e o shapely, e o requirements-opcional.txt, se existir, que só grava o log se falhar);
  3. confere o CorelDRAW e o pywin32 (nunca abre o CorelDRAW) e o TraceDraw, que abre junto se estiver
     instalado e fechado (uma vez; caixinha no cartão; regras no tracedraw_abrir.py);
  4. envia os logs de erro novos para a branch 'logs';
e "Abrir o app" abre o programa como um processo independente e fecha o launcher sozinho (se ele
não abrir, o launcher fica aberto, mostra o erro e grava o log). O launcher NÃO abre o programa
sozinho: só no clique.

A tela fica em ui_web/launcher.html (+ launcher.js, launcher.css e o tema.css/estilo.css do programa). O
pywebview só é importado dentro de iniciar(): a ApiLauncher pode ser usada (e testada) sem janela.
Se o pywebview faltar ou a janela falhar, o launcher.py abre a janela Tkinter (reserva obrigatória:
é o launcher que instala o pywebview).
"""
import json
import os
import queue
import threading
import traceback

import launcher
import registro_erros as reg
import tema_janela
import tracedraw_abrir

PASTA_WEB = os.path.join(reg.PASTA_PROJETO, "ui_web")
PAGINA = os.path.join(PASTA_WEB, "launcher.html")
ORIGEM = "launcher"

TEXTO_ABRIR = launcher.Launcher.TEXTO_ABRIR
TEXTO_ABRINDO = "Abrindo o app..."
PERGUNTA_ATUALIZAR = ("Baixar a versão nova do GitHub agora?\n"
                      "A sua configuração (config.local.json) não será mudada.")
LARGURA_LOGO_LARGO = 1200          # px: o PathDraw só tem um ícone, igual nas duas larguras
# Janela do tamanho do conteúdo (cabeçalho, 4 cartões compactos e o botão); o bloco de detalhes
# só aparece enquanto o launcher trabalha. A tela é responsiva: pode aumentar ou diminuir.
TAMANHO_JANELA = (560, 440)
TAMANHO_MINIMO = (420, 360)


class ApiLauncher:
    """Métodos chamados pelo launcher.js (window.pywebview.api.<método>). As tarefas demoradas
    rodam numa thread; o resultado chega à tela por window.pdLauncher.evento({...})."""

    def __init__(self, tarefas=None, abrir_pasta=None, tracedraw=None):
        self._janela = None
        self._fila = queue.Queue()
        self._eventos = []                 # sem janela (testes), os eventos ficam aqui
        self._ocupado = False
        self._abrindo = False
        self._trava = threading.Lock()     # decide, sem corrida, "atualiza agora" x "o usuário já clicou em Abrir"
        self._atualizando = False
        self._fim_atualizacao = threading.Event()
        self._fim_atualizacao.set()        # ligado = nenhuma atualização em andamento
        self._fechar_pedido = False
        self._info_atualizacao = None
        self._threads = []
        # funções do launcher.py (os testes trocam por funções de mentira)
        self._f = dict(verificar_atualizacao=launcher.verificar_atualizacao,
                       instalar_dependencias=launcher.instalar_dependencias,
                       verificar_corel=launcher.verificar_corel,
                       verificar_tracedraw=launcher.verificar_tracedraw,
                       guardar_pasta_tracedraw=launcher.guardar_pasta_tracedraw,
                       atualizar=launcher.atualizar, abrir_app=launcher.abrir_app,
                       logs_locais=reg.logs_locais, logs_pendentes=reg.logs_pendentes,
                       enviar_logs=reg.enviar_logs, assinatura=launcher.assinatura_launcher,
                       reiniciar=launcher.reiniciar_launcher)
        self._espera_reiniciar = launcher.ESPERA_REINICIAR
        self._fechada = False              # depois do "fechar", os eventos que sobram são descartados
        self._f.update(tarefas or {})
        self._abrir_pasta = abrir_pasta or launcher.abrir_pasta
        # tracedraw: opções do cartão (os testes passam um Windows falso, a pasta e os tempos)
        self._cartao_td = launcher.cartao_tracedraw(self._mostrar_tracedraw, self._f["verificar_tracedraw"],
                                                    **(tracedraw or {}))
        threading.Thread(target=self._enviar_fila, name="eventos-launcher", daemon=True).start()

    # ------------------------------------------------------------ janela e eventos
    def _ligar_janela(self, janela):
        self._janela = janela

    def _enviar(self, dados):
        self._fila.put(dados)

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
                janela.evaluate_js("window.pdLauncher && window.pdLauncher.evento(%s)"
                                   % json.dumps(dados, ensure_ascii=False))
            except Exception as e:
                reg.gravar_log(f"{ORIGEM} (interface web)", f"Não deu para atualizar a tela: {e}", traceback.format_exc())

    def _esperar(self, timeout=10):
        """Testes: espera as tarefas e a fila terminarem e devolve os eventos."""
        for t in list(self._threads):
            t.join(timeout)
        for t in list(self._cartao_td.threads):
            t.join(timeout)
        self._fila.put({"tipo": "_fim"})
        for _ in range(int(timeout * 100)):
            if self._eventos and self._eventos[-1].get("tipo") == "_fim":
                self._eventos.pop()
                break
            threading.Event().wait(0.01)
        return list(self._eventos)

    def _status(self, cartao, texto, ok=None, detalhes="", **mais):
        """O estado de um cartão: uma frase; o texto longo vai em 'detalhes' (recolhido na tela)."""
        texto, longo = launcher.resumir_cartao(texto)
        dados = {"tipo": "status", "cartao": cartao, "texto": texto, "ok": ok}
        if detalhes or longo:
            dados["detalhes"] = detalhes or longo
        dados.update(mais)
        self._enviar(dados)

    def _mostrar(self, texto):
        """Uma mensagem no bloco de detalhes: curta; o texto longo vai recolhido."""
        texto, longo = launcher.resumir(texto)
        self._enviar(dict({"tipo": "mensagem", "texto": texto}, **({"detalhes": longo} if longo else {})))

    def _botao(self, botao, ativo, texto=None):
        dados = {"tipo": "botao", "botao": botao, "ativo": bool(ativo)}
        if texto is not None:
            dados["texto"] = texto
        self._enviar(dados)

    def _em_segundo_plano(self, tarefa):
        """Como o _em_segundo_plano da janela Tk: uma tarefa por vez, erros viram log."""
        if self._ocupado:
            self._mostrar("Aguarde: ainda estou terminando a tarefa anterior.")
            return {"ok": False, "ocupado": True}
        self._ocupado = True
        # a tela mostra o bloco de detalhes só enquanto há uma tarefa rodando (evento "ocupado")
        self._enviar({"tipo": "ocupado", "ativo": True})

        def rodar():
            try:
                tarefa()
            except Exception as e:
                caminho = reg.gravar_excecao(ORIGEM, type(e), e, e.__traceback__)
                self._mostrar(f"Erro inesperado: {e}" + (f"\nDetalhes em {caminho}" if caminho else ""))
            finally:
                self._enviar({"tipo": "ocupado", "ativo": False})   # antes de liberar: o "fechar" vem depois
                self._ocupado = False

        t = threading.Thread(target=rodar, name="tarefa-launcher", daemon=True)
        self._threads.append(t)
        t.start()
        return {"ok": True}

    # ------------------------------------------------------------ começo
    def estado_inicial(self):
        icone = tema_janela.icone_data_uri()
        return {"nome_app": tema_janela.NOME_APP,
                "logos": {"normal": icone, "largo": icone},
                "limite_logo": LARGURA_LOGO_LARGO,
                "texto_abrir": TEXTO_ABRIR,
                "abrir_junto": tracedraw_abrir.abrir_junto(self._cartao_td.pasta),
                "pergunta_atualizar": PERGUNTA_ATUALIZAR}

    def verificar_tudo(self):
        return self._em_segundo_plano(self._verificar_tudo)

    # ------------------------------------------------------------ tarefas (as mesmas da janela Tk)
    def _verificar_tudo(self):
        self._verificar_versao()
        resultado = self._autoatualizar()
        if resultado == "reiniciou":
            return
        if resultado != "atualizou":          # a atualização já conferiu o pip
            self._verificar_dependencias()
        self._verificar_corel()
        self._cartao_td.conferir(ao_abrir_launcher=True)      # fechado e instalado: abre junto (uma vez)
        self._enviar_logs()

    def _verificar_versao(self):
        self._botao("atualizar", False)
        self._status("atualizacao", "Procurando atualização no GitHub...")
        info = self._f["verificar_atualizacao"]()
        self._info_atualizacao = info
        local = info["local"]
        origem = {"git": "clone git", "zip": "baixada em zip"}.get(local["fonte"], "sem informação de versão")
        self._enviar({"tipo": "versao", "texto": f"Versão atual: {reg.texto_versao(local)}  ·  {origem}"})
        ok = info["status"] in ("atualizado", "a_frente")
        self._status("atualizacao", info["mensagem"], ok)
        if info["status"] == "disponivel":
            self._botao("atualizar", True)

    def _verificar_dependencias(self):
        self._status("dependencias", "Instalando/conferindo (pip)...")
        ok, msg = self._f["instalar_dependencias"]()
        self._status("dependencias", msg.splitlines()[0].rstrip(":"), ok, "" if ok else msg)
        if not ok:
            caminho = reg.gravar_log(ORIGEM, "pip install falhou", msg)
            self._mostrar(msg + (f"\nDetalhes em {caminho}" if caminho else ""))

    def _verificar_corel(self):
        ok, msg = self._f["verificar_corel"]()
        self._status("corel", msg, ok)

    def _verificar_tracedraw(self):
        """O TraceDraw é opcional: sem ele o cartão só informa (o Corel continua valendo). Só confere: não abre."""
        self._cartao_td.conferir()

    def _mostrar_tracedraw(self, d):
        self._status("tracedraw", d["texto"], d["ok"], d["detalhes"], neutro=d["ok"] is None,
                     pode_abrir=d["pode_abrir"], abrir_junto=d["abrir_junto"])

    def _enviar_logs(self):
        pendentes = self._f["logs_pendentes"]()
        if not self._f["logs_locais"]():
            self._status("logs", "Nenhum erro registrado.", True)
            return
        if not pendentes:
            self._status("logs", "Nenhum erro novo. Os anteriores já foram enviados.", True)
            return
        self._status("logs", f"Enviando {len(pendentes)} log(s) de erro para o GitHub...")
        enviados, erro = self._f["enviar_logs"]()
        if enviados:
            self._status("logs", f"{len(enviados)} log(s) de erro enviado(s) para o GitHub (branch '{reg.RAMO_LOGS}').", True)
        else:
            self._status("logs", *launcher.texto_logs_guardados(pendentes, erro))

    # ------------------------------------------------------------ botões
    def procurar_atualizacao(self):
        return self._em_segundo_plano(self._verificar_versao)

    def instalar_dependencias(self):
        return self._em_segundo_plano(self._verificar_dependencias)

    def conferir_corel(self):
        return self._em_segundo_plano(self._verificar_corel)

    def conferir_tracedraw(self):
        return self._em_segundo_plano(self._verificar_tracedraw)

    def abrir_tracedraw(self):
        """Botão 'Abrir TraceDraw' (só com ele fechado): numa thread própria, sem ocupar o launcher."""
        return {"ok": self._cartao_td.abrir_agora()}

    def guardar_abrir_junto(self, ligado):
        """A caixinha 'Abrir o TraceDraw junto' (vale na próxima abertura do launcher)."""
        erro = self._cartao_td.guardar_opcao(bool(ligado))
        if erro:
            self._mostrar(erro)
        return {"ok": not erro}

    def _dialogo_pasta(self):
        """Diálogo de escolher pasta (None se cancelou). Os testes trocam esta função."""
        import webview
        if self._janela is None:
            return None
        enum = getattr(webview, "FileDialog", None)
        r = self._janela.create_file_dialog(enum.FOLDER if enum else webview.FOLDER_DIALOG)
        if not r:
            return None
        return r if isinstance(r, str) else r[0]

    def indicar_pasta_tracedraw(self):
        """Botão 'Indicar pasta': guarda a pasta de preferências do TraceDraw e confere de novo."""
        try:
            pasta = self._dialogo_pasta()
        except Exception as e:
            self._status("tracedraw", f"Não deu para abrir o seletor de pastas: {e}", False)
            return {"ok": False}
        if not pasta:
            return {"ok": False}
        ok, erro = self._f["guardar_pasta_tracedraw"](pasta)
        if not ok:
            self._status("tracedraw", erro, False)
            return {"ok": False}
        self._em_segundo_plano(self._verificar_tracedraw)
        return {"ok": True}

    def enviar_logs(self):
        return self._em_segundo_plano(self._enviar_logs)

    def abrir_pasta_logs(self):
        try:
            self._abrir_pasta(reg.PASTA_LOGS)
            return {"ok": True}
        except OSError as e:
            self._mostrar(f"Não deu para abrir a pasta de logs: {e}")
            return {"ok": False}

    def pode_atualizar(self):
        """O JS pergunta antes de abrir a confirmação (só com atualização disponível)."""
        info = self._info_atualizacao
        return {"ok": bool(info and info.get("status") == "disponivel")}

    def atualizar(self):
        """Chamado depois que o usuário confirmou no modal da tela (atualização adiada ou que falhou)."""
        info = self._info_atualizacao
        if not info or info.get("status") != "disponivel":
            return {"ok": False}

        def tarefa():
            with self._trava:
                self._atualizando = True
                self._fim_atualizacao.clear()
            try:
                self._executar_atualizacao(info)
            finally:
                self._atualizando = False
                self._fim_atualizacao.set()

        return self._em_segundo_plano(tarefa)

    def _autoatualizar(self):
        """Achou atualização e o usuário ainda não clicou em Abrir o app: atualiza sozinho, na própria
        tarefa de verificação (a tela mostra o progresso como na atualização manual). Se ele já clicou,
        não atualiza no meio: fica para a próxima abertura (o botão Atualizar agora continua ativo).
        Devolve 'nao', 'atualizou', 'reiniciou' ou 'falhou'; nunca levanta exceção (não bloqueia)."""
        info = self._info_atualizacao
        with self._trava:
            if not launcher.deve_autoatualizar(info, self._abrindo):
                return "nao"
            self._atualizando = True
            self._fim_atualizacao.clear()
        try:
            self._botao("atualizar", False)
            self._mostrar(launcher.MSG_AUTO)
            return self._executar_atualizacao(info)
        except Exception as e:
            caminho = reg.gravar_excecao(ORIGEM, type(e), e, e.__traceback__)
            self._status("atualizacao", launcher.MSG_AUTO_FALHOU, False)
            self._mostrar(f"Erro na atualização: {e}" + (f"\nDetalhes em {caminho}" if caminho else ""))
            self._botao("atualizar", True)
            return "falhou"
        finally:
            self._atualizando = False
            self._fim_atualizacao.set()

    def _executar_atualizacao(self, info):
        """Baixa e aplica a atualização e confere o pip. Devolve 'atualizou', 'reiniciou' ou 'falhou'."""
        self._status("atualizacao", "Atualizando...")
        antes = self._f["assinatura"]()
        ok, msg = self._f["atualizar"](info)
        self._mostrar(msg)
        if not ok:
            caminho = reg.gravar_log(ORIGEM, "atualização falhou", msg)
            self._status("atualizacao", launcher.MSG_AUTO_FALHOU, False)
            if caminho:
                self._mostrar(f"Detalhes em {caminho}")
            self._botao("atualizar", True)
            return "falhou"
        self._verificar_versao()
        self._verificar_dependencias()
        sha = info.get("remoto_sha")
        decisao, mudados = launcher.decidir_reinicio(antes, self._f["assinatura"](), sha)
        if decisao != "reiniciar":
            self._mostrar(launcher.MSG_REABRIR if decisao == "bloqueado" else launcher.MSG_SEM_MUDANCA)
            return "atualizou"
        if self._abrindo:
            # o usuário clicou em Abrir durante a atualização: abre o app e não reinicia o launcher
            self._mostrar(launcher.MSG_REABRIR)
            return "atualizou"
        # a atualização mudou o próprio launcher: aviso por ~1 s, nova instância e fecha esta
        self._status("atualizacao", launcher.TEXTO_REINICIANDO, True)
        self._mostrar(f"{launcher.TEXTO_REINICIANDO} ({len(mudados)} arquivo(s) do launcher mudaram)")
        threading.Event().wait(self._espera_reiniciar)
        ok, msg = self._f["reiniciar"](sha)
        if not ok:
            reg.gravar_log(ORIGEM, "reinício depois da atualização falhou", msg)
            self._mostrar(msg + "\n" + launcher.MSG_REABRIR)
            return "atualizou"
        self._fechar_pedido = True
        self._enviar({"tipo": "fechar"})
        return "reiniciou"

    def abrir_app(self):
        """Abre o programa; se ele abrir, o launcher se fecha sozinho. Se não, fica aberto com o erro.
        Se uma atualização está em andamento, espera ela terminar e então abre."""
        with self._trava:
            if self._abrindo:
                return {"ok": False}
            self._abrindo = True               # daqui em diante, nenhuma autoatualização começa
            esperar = self._atualizando
        self._botao("abrir", False, TEXTO_ABRINDO)
        self._mostrar(launcher.MSG_ESPERA_ATUALIZACAO if esperar else "Abrindo o app...")

        def tarefa():
            try:
                self._fim_atualizacao.wait()   # atualização em andamento: espera terminar e então abre
                if esperar:
                    self._mostrar("Abrindo o app...")
                ok, msg = self._f["abrir_app"]()
            except Exception as e:
                ok, msg = False, f"Erro inesperado ao abrir o app: {e}\n\n{traceback.format_exc()}"
            self._resultado_abrir(ok, msg)

        t = threading.Thread(target=tarefa, name="abrir-app", daemon=True)
        self._threads.append(t)
        t.start()
        return {"ok": True}

    def _resultado_abrir(self, ok, msg):
        self._abrindo = False
        if ok:
            self._mostrar(msg + " Fechando o launcher...")
            self._fechar_quando_livre()
            return
        self._botao("abrir", True, TEXTO_ABRIR)
        caminho = reg.gravar_log(ORIGEM, "o app não abriu", msg)
        curto, detalhes = launcher.erro_ao_abrir(msg, caminho)
        self._mostrar("O app não abriu. " + curto)
        self._enviar({"tipo": "erro", "titulo": "O app não abriu", "mensagem": curto, "detalhes": detalhes})

    def _fechar_quando_livre(self, intervalo=0.5):
        """Fecha o launcher; se ainda houver uma tarefa rodando (pip, atualização), espera ela acabar."""
        if self._ocupado:
            self._mostrar("O launcher fecha quando terminar a tarefa em andamento.")
            while self._ocupado:
                threading.Event().wait(intervalo)
        self._fechar_pedido = True
        self._enviar({"tipo": "fechar"})

    # ------------------------------------------------------------ erros do JavaScript
    def registrar_erro(self, resumo, detalhes=""):
        caminho = reg.gravar_log(f"{ORIGEM} (interface web)", str(resumo)[:500], str(detalhes)[:20000])
        return {"ok": bool(caminho)}


class InterfaceIndisponivel(RuntimeError):
    """A janela web não pode ser usada: o launcher.py abre a janela Tkinter."""


def iniciar(api=None, webview=None):
    """Abre a janela do launcher (bloqueia até ela fechar). Levanta exceção se o pywebview ou o
    WebView2 não funcionarem, para o launcher.py abrir a janela Tkinter."""
    if webview is None:
        import webview
    if not os.path.isfile(PAGINA):
        raise InterfaceIndisponivel(f"não achei a tela do launcher ({os.path.relpath(PAGINA, reg.PASTA_PROJETO)})")
    api = api or ApiLauncher()
    largura, altura = TAMANHO_JANELA
    janela = webview.create_window(f"{tema_janela.NOME_APP} - Launcher", url=PAGINA, js_api=api,
                                   width=largura, height=altura, min_size=TAMANHO_MINIMO,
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

    janela.events.shown += ao_mostrar
    opcoes = {"gui": "edgechromium"} if tema_janela.eh_windows() else {}
    webview.start(**opcoes)
    if problema:
        raise InterfaceIndisponivel(problema[0])
    return api
