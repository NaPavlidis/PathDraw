"""Trace-Draw: a janela do programa (launcher e ferramenta numa janela só, Windows).

Ao abrir:
  1. procura atualização no GitHub pelo git (o repositório é privado: só o git, com o login
     guardado pelo Git Credential Manager na instalação; não há download por zip);
  2. instala as dependências (pip: primeiro o requirements-base.txt, com o pywin32; depois o
     requirements.txt, que acrescenta o pywebview; se só o pywebview falhar, avisa e a janela
     continua na Tkinter);
  3. confere o CorelDRAW (aberto? documento? quantas peças selecionadas?).
Se uma atualização ("Atualizar agora") mudar arquivos do programa (ARQUIVOS_LAUNCHER), ele mostra
"Atualizado, reiniciando…" por ~1 s, abre uma nova instância (mesmo Python, mesmos argumentos,
sem janela de cmd) e fecha esta. A nova recebe --reiniciado=<sha>: no máximo 1 reinício por
atualização.

A tela principal escolhe o tamanho da chapa (predefinidos, a página atual ou digitado, com os
tamanhos próprios salvos no config.local.json), o espaçamento, a margem, a rotação, seleção ou
página inteira e páginas novas ou a mesma página; "Simular" calcula e mostra a pré-visualização
sem mexer no Corel e "ENCAIXAR" move as peças (Ctrl+Z desfaz tudo de uma vez).

Janela: o visual novo (launcher_web.py, pywebview); se o pywebview faltar ou a janela web falhar,
a janela Tkinter daqui, com as mesmas funções. Com --tk, abre direto a Tkinter.
A lógica fica no Controlador (sem janela), usado pelas duas, e pode ser testada sem janela.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import traceback

import configuracao
import corel
import registro_erros as reg
import servico
import tema_janela
from tema_janela import TEMA

try:
    import tkinter as tk
    from tkinter import messagebox
except ImportError:     # permite importar a lógica sem Tkinter (testes)
    tk = None
    messagebox = None

PASTA = reg.PASTA_PROJETO
REPO = "NaPavlidis/Trace-Draw"
RAMO = "main"
URL_REPO = f"https://github.com/{REPO}.git"
VERSAO_APP = "1.0"

COR_FUNDO = TEMA['fundo']
COR_BARRA = TEMA['barra']
COR_CARTAO = TEMA['superficie_opaca']
COR_CAMPO = TEMA['campo']
COR_BOTAO = TEMA['elevado']
COR_BOTAO_HOVER = TEMA['elevado_hover']
COR_DESTAQUE = TEMA['destaque']
COR_SOBRE_DESTAQUE = TEMA['sobre_destaque']
COR_MARCA = TEMA['marca']
COR_SOBRE_MARCA = TEMA['sobre_marca']
COR_OK = TEMA['sucesso']
COR_AVISO = TEMA['aviso']
COR_ERRO = TEMA['erro']
COR_TEXTO = TEMA['texto']
COR_SUAVE = TEMA['texto_suave']
COR_APAGADO = TEMA['texto_apagado']
COR_LINHA = TEMA['divisor']


# ---------------------------------------------------------------- versões (só git)

def comparar_contagens(a_frente, atras):
    """Resultado do 'git rev-list --left-right --count HEAD...<remoto>'."""
    if atras == 0:
        return "a_frente" if a_frente > 0 else "atualizado"
    return "divergente" if a_frente > 0 else "disponivel"


MSG_SEM_GIT = ("Esta pasta não é um clone do git (ou o git não está instalado): a atualização "
               "automática não funciona. Rode o instalar.bat para instalar do jeito certo.")
MSG_SEM_ACESSO = ("Não deu para procurar atualização (sem internet ou sem o login do GitHub). "
                  "O repositório é privado: se o login expirou, rode o instalar.bat de novo.")


def _remoto_git(pasta):
    codigo, _, _ = reg.git(pasta, "remote", "get-url", "origin")
    return "origin" if codigo == 0 else URL_REPO


def verificar_atualizacao(pasta=PASTA):
    """Devolve um dict com 'status', 'mensagem', 'local' e os dados do commit remoto."""
    local = reg.versao_atual(pasta)
    info = {"local": local, "remoto_sha": "", "remoto_data": "", "remoto_msg": "", "atras": 0, "modo": "git"}
    if not reg.eh_clone_git(pasta):
        info.update(status="sem_git", mensagem=MSG_SEM_GIT)
        return info
    _, ramo, _ = reg.git(pasta, "rev-parse", "--abbrev-ref", "HEAD")
    info["ramo"] = ramo
    codigo, _, _ = reg.git(pasta, "fetch", "-q", "--no-tags", _remoto_git(pasta), RAMO, timeout=120)
    if codigo != 0:
        info.update(status="erro", mensagem=MSG_SEM_ACESSO)
        return info
    _, sha, _ = reg.git(pasta, "rev-parse", "FETCH_HEAD")
    _, linha, _ = reg.git(pasta, "log", "-1", "--format=%cs%x09%s", sha)
    data, _, msg = linha.partition("\t")
    info.update(remoto_sha=sha, remoto_data=data, remoto_msg=msg)
    _, contagem, _ = reg.git(pasta, "rev-list", "--left-right", "--count", f"HEAD...{sha}")
    try:
        a_frente, atras = (int(x) for x in contagem.split())
    except ValueError:
        info.update(status="erro", mensagem="Não deu para comparar as versões.")
        return info
    info["atras"] = atras
    status = comparar_contagens(a_frente, atras)
    if ramo != RAMO and status != "atualizado":
        info.update(status="outra_branch",
                    mensagem=f"Você está na branch '{ramo}'. A atualização automática só funciona na main.")
        return info
    mensagens = {
        "atualizado": "Você está na versão mais nova.",
        "disponivel": "Há uma atualização: " + (msg or sha[:7]),
        "a_frente": "A sua cópia tem commits que ainda não estão no GitHub.",
        "divergente": "A sua cópia e o GitHub têm mudanças diferentes. Atualize pelo git (pull) manualmente.",
    }
    info["status"] = status
    info["mensagem"] = mensagens[status]
    if status == "disponivel" and atras:
        info["mensagem"] += f" ({atras} commit(s) novo(s))"
    return info


def atualizar_git(info=None, pasta=PASTA):
    """git pull --ff-only. O config.local.json e os logs estão no .gitignore: não mudam.
    Devolve (ok, mensagem)."""
    codigo, saida, erro = reg.git(pasta, "pull", "--ff-only", "--no-rebase", _remoto_git(pasta), RAMO, timeout=180)
    if codigo != 0:
        return False, "O git não conseguiu atualizar:\n" + (erro or saida)
    return True, "Atualizado pelo git."


# ---------------------------------------------------------------- reiniciar depois de atualizar
# O launcher é a própria ferramenta: se a atualização mudar o código, a tela ou os ícones, a
# janela aberta ficou velha e se reinicia sozinha.
ARQUIVOS_LAUNCHER = ("launcher.py", "launcher.pyw", "launcher_web.py", "registro_erros.py", "tema_janela.py",
                     "configuracao.py", "servico.py", "corel.py", "trace_draw.py")
PASTAS_LAUNCHER = ("nesting", "ui_web", "assets/icones")
FLAG_REINICIADO = "--reiniciado"
TEXTO_REINICIANDO = "Atualizado, reiniciando…"
ESPERA_REINICIAR = 1.0
ARGV = []                       # argumentos com que a janela foi aberta (o reinício repete)
MSG_SEM_MUDANCA = "Pronto. Nada da janela mudou nesta atualização."
MSG_REABRIR = "Pronto. Feche e abra o Trace-Draw de novo para usar a versão nova."


def _ler_bytes(caminho):
    try:
        with open(caminho, "rb") as f:
            return f.read()
    except OSError:
        return None


def assinatura_launcher(pasta=PASTA):
    """{caminho relativo: sha1 do conteúdo} dos arquivos do programa (None se não existe)."""
    import hashlib
    nomes = list(ARQUIVOS_LAUNCHER)
    for sub in PASTAS_LAUNCHER:
        base = os.path.join(pasta, *sub.split("/"))
        if os.path.isdir(base):
            for raiz, pastas, arquivos in os.walk(base):
                pastas[:] = [p for p in pastas if p != "__pycache__"]
                for a in arquivos:
                    if not a.endswith((".pyc", ".pyo")):
                        nomes.append(os.path.relpath(os.path.join(raiz, a), pasta).replace("\\", "/"))
    resultado = {}
    for nome in sorted(set(nomes)):
        conteudo = _ler_bytes(os.path.join(pasta, *nome.split("/")))
        resultado[nome] = None if conteudo is None else hashlib.sha1(conteudo).hexdigest()
    return resultado


def arquivos_launcher_mudados(antes, depois):
    return sorted(n for n in set(antes) | set(depois) if antes.get(n) != depois.get(n))


def valor_reiniciado(argv=None):
    """None sem a flag; '' com '--reiniciado'; o sha com '--reiniciado=<sha>'."""
    for a in (ARGV if argv is None else argv):
        if a == FLAG_REINICIADO:
            return ""
        if a.startswith(FLAG_REINICIADO + "="):
            return a.split("=", 1)[1]
    return None


def pode_reiniciar(sha, argv=None):
    """No máximo 1 reinício por atualização."""
    feito = valor_reiniciado(argv)
    if feito is None:
        return True
    sha = (sha or "").strip().lower()
    feito = feito.strip().lower()
    if not feito or not sha:
        return False
    return not (sha.startswith(feito) or feito.startswith(sha))


def decidir_reinicio(antes, depois, sha, argv=None):
    """('reiniciar', mudados), ('bloqueado', mudados) ou ('nada', [])."""
    mudados = arquivos_launcher_mudados(antes, depois)
    if not mudados:
        return "nada", []
    return ("reiniciar" if pode_reiniciar(sha, argv) else "bloqueado"), mudados


def python_janela():
    """pythonw.exe (sem janela de console) ao lado do Python atual, se existir."""
    exe = sys.executable
    pasta, nome = os.path.split(exe)
    if os.name == "nt" and nome.lower() == "python.exe" and os.path.isfile(os.path.join(pasta, "pythonw.exe")):
        return os.path.join(pasta, "pythonw.exe")
    return exe


def python_console():
    """python.exe no lugar do pythonw.exe (o pip precisa de console, que fica escondido)."""
    exe = sys.executable
    pasta, nome = os.path.split(exe)
    if nome.lower() == "pythonw.exe" and os.path.isfile(os.path.join(pasta, "python.exe")):
        return os.path.join(pasta, "python.exe")
    return exe


def opcoes_independente():
    """Opções do Popen para a nova instância seguir rodando depois que esta fechar (sem console)."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}
    return {"start_new_session": True}


def comando_reinicio(sha, argv=None, executavel=None, script=None, pasta=PASTA):
    """Mesmo interpretador (sem console) e mesmos argumentos, com --reiniciado=<sha>."""
    argv = list(ARGV if argv is None else argv)
    script = script or (sys.argv[0] if sys.argv and sys.argv[0] else "")
    if not script or not os.path.isfile(script):
        script = os.path.join(pasta, "launcher.py")
    resto = [a for a in argv if a != FLAG_REINICIADO and not a.startswith(FLAG_REINICIADO + "=")]
    flag = f"{FLAG_REINICIADO}={sha[:12]}" if sha else FLAG_REINICIADO
    return [executavel or python_janela(), os.path.abspath(script)] + resto + [flag]


def reiniciar_launcher(sha, argv=None, popen=None, pasta=PASTA):
    """Abre uma nova instância (processo independente, sem janela de cmd). Devolve (ok, mensagem)."""
    popen = popen or subprocess.Popen
    comando = comando_reinicio(sha, argv, pasta=pasta)
    try:
        popen(comando, cwd=pasta, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True, **opcoes_independente())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return False, f"Não deu para reiniciar o Trace-Draw: {e}"
    return True, "Trace-Draw reiniciado."


# ---------------------------------------------------------------- dependências

AVISO_INTERFACE = "A janela nova não pôde ser instalada; o Trace-Draw abre na versão clássica."


def _pip(requisitos, pasta, executar):
    """Roda 'pip install -r <requisitos>' sem janela de cmd. None se deu certo, ou o texto do erro."""
    comando = [python_console(), "-m", "pip", "install", "--disable-pip-version-check", "-r", requisitos]
    try:
        r = executar(comando, capture_output=True, text=True, encoding="utf-8", errors="replace",
                     timeout=900, cwd=pasta, stdin=subprocess.DEVNULL, **reg.opcoes_sem_janela())
    except (OSError, subprocess.SubprocessError) as e:
        return f"Não deu para rodar o pip: {e}"
    if r.returncode != 0:
        return (r.stderr or r.stdout or "")[-3000:]
    return None


def instalar_dependencias(pasta=PASTA, executar=subprocess.run):
    """Primeiro as essenciais (requirements-base.txt: o pywin32), depois o requirements.txt (o
    pywebview, da janela nova). Se só o pywebview falhar, avisa e segue (a janela Tkinter faz o
    mesmo). Devolve (ok, mensagem)."""
    base = os.path.join(pasta, "requirements-base.txt")
    completo = os.path.join(pasta, "requirements.txt")
    if os.path.isfile(base):
        erro = _pip(base, pasta, executar)
        if erro is not None:
            return False, "O pip não instalou as dependências essenciais (pywin32):\n" + erro
    if not os.path.isfile(completo):
        return True, ("Dependências instaladas." if os.path.isfile(base) else "Sem requirements.txt: nada para instalar.")
    erro = _pip(completo, pasta, executar)
    if erro is not None:
        if os.path.isfile(base):
            return False, (AVISO_INTERFACE + "\nAs dependências essenciais foram instaladas. "
                           "Erro do pip na janela nova (pywebview):\n" + erro)
        return False, "O pip falhou:\n" + erro
    return True, "Dependências instaladas."


def abrir_pasta(caminho):
    os.makedirs(caminho, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(caminho)


# ---------------------------------------------------------------- controlador (sem janela)

MSG_ESPERE_FECHAR = "Espere o Trace-Draw terminar de mexer no CorelDRAW antes de fechar a janela."
PERGUNTA_ATUALIZAR = ("Baixar a versão nova do GitHub agora?\n"
                      "Os seus tamanhos salvos e as opções (config.local.json) não mudam.")


class Controlador:
    """A lógica da janela, igual na web e na Tkinter. Tudo o que a tela precisa mostrar sai por
    emitir({'tipo': ...}); as tarefas demoradas rodam em threads, em duas faixas independentes:
    'sistema' (atualização e pip) e 'corel' (estado do Corel, simular e encaixar). Uma tarefa por
    faixa de cada vez.

    Eventos: status (cartao: atualizacao|dependencias), versao, botao, mensagem, ocupado (faixa),
    corel (estado + tamanhos), progresso, resultado, erro, fechar.
    """

    FAIXAS = ("sistema", "corel")

    def __init__(self, emitir, funcoes=None, pasta=PASTA):
        self._emitir_fn = emitir
        self.pasta = pasta
        self._f = dict(verificar_atualizacao=verificar_atualizacao, atualizar=atualizar_git,
                       instalar_dependencias=instalar_dependencias, assinatura=assinatura_launcher,
                       reiniciar=reiniciar_launcher, estado_corel=corel.estado, rodar=servico.rodar,
                       abrir_pasta=abrir_pasta, gravar_log=reg.gravar_log, gravar_excecao=reg.gravar_excecao)
        self._f.update(funcoes or {})
        self._trava = threading.Lock()
        self._ocupado = {f: False for f in self.FAIXAS}
        self._threads = []
        self.cfg, self.aviso_config = configuracao.carregar(pasta)
        self.estado_corel = None
        self.info_atualizacao = None
        self.espera_reiniciar = ESPERA_REINICIAR
        self.fechando = False
        self._ultimo_progresso = (-1.0, "")

    # ------------------------------------------------------------ eventos e threads
    def emitir(self, dados):
        try:
            self._emitir_fn(dados)
        except Exception:
            pass

    def _status(self, cartao, texto, ok=None):
        self.emitir({"tipo": "status", "cartao": cartao, "texto": texto, "ok": ok})

    def _mostrar(self, texto):
        self.emitir({"tipo": "mensagem", "texto": str(texto).rstrip()})

    def _log(self, resumo, detalhes):
        try:
            return self._f["gravar_log"]("janela", resumo, detalhes)
        except Exception:
            return None

    def ocupado(self, faixa):
        return self._ocupado.get(faixa, False)

    def _em_segundo_plano(self, faixa, tarefa, texto="Trabalhando..."):
        with self._trava:
            if self._ocupado[faixa] or self.fechando:
                ocupado = True
            else:
                ocupado = False
                self._ocupado[faixa] = True
        if ocupado:
            self._mostrar("Aguarde: ainda estou terminando a tarefa anterior.")
            return {"ok": False, "ocupado": True}
        self.emitir({"tipo": "ocupado", "faixa": faixa, "ativo": True, "texto": texto})

        def rodar():
            try:
                tarefa()
            except Exception as e:
                caminho = None
                try:
                    caminho = self._f["gravar_excecao"]("janela", type(e), e, e.__traceback__)
                except Exception:
                    pass
                detalhe = f"\nDetalhes em {caminho}" if caminho else ""
                self._mostrar(f"Erro inesperado: {e}{detalhe}")
                if faixa == "corel":
                    self.emitir({"tipo": "erro", "titulo": "Erro inesperado",
                                 "mensagem": f"{e}\n\nSe alguma peça já tinha sido movida, aperte Ctrl+Z "
                                             f"uma vez no CorelDRAW para desfazer.{detalhe}"})
            finally:
                with self._trava:
                    self._ocupado[faixa] = False
                self.emitir({"tipo": "ocupado", "faixa": faixa, "ativo": False})

        t = threading.Thread(target=rodar, name=f"tarefa-{faixa}", daemon=True)
        self._threads.append(t)
        t.start()
        return {"ok": True}

    def esperar(self, timeout=20):
        """Testes: espera as threads terminarem."""
        for _ in range(5):
            for t in list(self._threads):
                t.join(timeout)
            if not any(t.is_alive() for t in self._threads):
                break

    # ------------------------------------------------------------ começo
    def _pagina(self):
        e = self.estado_corel
        return tuple(e["pagina"]) if e and e.get("pagina") else None

    def tamanhos(self):
        return {"tamanhos": configuracao.lista_tamanhos(self.cfg, self._pagina()),
                "selecionado": self.cfg.get("tamanho", configuracao.ID_PAGINA)}

    def estado_inicial(self):
        dados = {"nome_app": tema_janela.NOME_APP, "versao_app": VERSAO_APP,
                 "icone": tema_janela.icone_data_uri(), "pergunta_atualizar": PERGUNTA_ATUALIZAR,
                 "msg_desfazer": servico.MSG_DESFAZER, "opcoes": configuracao.opcoes_da_tela(self.cfg),
                 "cores_pecas": list(tema_janela.CORES_PECAS), "aviso_config": self.aviso_config or ""}
        dados.update(self.tamanhos())
        return dados

    def verificar_tudo(self):
        r = self._em_segundo_plano("sistema", self._verificar_sistema, "Conferindo a versão e as dependências...")
        self.atualizar_corel()
        return r

    # ------------------------------------------------------------ versão e dependências
    def _verificar_sistema(self):
        self._verificar_versao()
        self._verificar_dependencias()

    def _verificar_versao(self):
        self.emitir({"tipo": "botao", "botao": "atualizar", "ativo": False})
        self._status("atualizacao", "Procurando atualização no GitHub...")
        info = self._f["verificar_atualizacao"]()
        self.info_atualizacao = info
        local = info["local"]
        origem = "clone git" if local.get("fonte") == "git" else "sem informação de versão"
        self.emitir({"tipo": "versao", "texto": f"v{VERSAO_APP} · {reg.texto_versao(local)} · {origem}"})
        self._status("atualizacao", info["mensagem"], info["status"] in ("atualizado", "a_frente"))
        if info["status"] == "disponivel":
            self.emitir({"tipo": "botao", "botao": "atualizar", "ativo": True})

    def _verificar_dependencias(self):
        self._status("dependencias", "Instalando/conferindo (pip)...")
        ok, msg = self._f["instalar_dependencias"]()
        self._status("dependencias", msg.splitlines()[0], ok)
        if not ok:
            caminho = self._log("pip install falhou", msg)
            self._mostrar(msg + (f"\nDetalhes em {caminho}" if caminho else ""))

    def procurar_atualizacao(self):
        return self._em_segundo_plano("sistema", self._verificar_versao, "Procurando atualização...")

    def instalar_dependencias(self):
        return self._em_segundo_plano("sistema", self._verificar_dependencias, "Instalando as dependências...")

    def pode_atualizar(self):
        info = self.info_atualizacao
        return {"ok": bool(info and info.get("status") == "disponivel")}

    def atualizar(self):
        """Chamado depois que o usuário confirmou."""
        info = self.info_atualizacao
        if not info or info.get("status") != "disponivel":
            return {"ok": False}

        def tarefa():
            self._status("atualizacao", "Atualizando...")
            antes = self._f["assinatura"]()
            ok, msg = self._f["atualizar"](info)
            self._mostrar(msg)
            if not ok:
                caminho = self._log("atualização falhou", msg)
                self._status("atualizacao", "A atualização falhou. Veja os detalhes abaixo.", False)
                if caminho:
                    self._mostrar(f"Detalhes em {caminho}")
                return
            self._verificar_versao()
            self._verificar_dependencias()
            sha = info.get("remoto_sha")
            decisao, mudados = decidir_reinicio(antes, self._f["assinatura"](), sha)
            if decisao != "reiniciar":
                self._mostrar(MSG_REABRIR if decisao == "bloqueado" else MSG_SEM_MUDANCA)
                return
            if self.ocupado("corel"):
                self._mostrar("O Trace-Draw reinicia quando terminar o encaixe em andamento.")
                while self.ocupado("corel"):
                    threading.Event().wait(0.3)
            self.fechando = True
            self._status("atualizacao", TEXTO_REINICIANDO, True)
            self._mostrar(f"{TEXTO_REINICIANDO} ({len(mudados)} arquivo(s) mudaram)")
            threading.Event().wait(self.espera_reiniciar)
            ok, msg = self._f["reiniciar"](sha)
            if not ok:
                self.fechando = False
                self._log("reinício depois da atualização falhou", msg)
                self._mostrar(msg + "\n" + MSG_REABRIR)
                return
            self.emitir({"tipo": "fechar"})

        return self._em_segundo_plano("sistema", tarefa, "Atualizando...")

    def abrir_pasta_logs(self):
        try:
            self._f["abrir_pasta"](reg.PASTA_LOGS)
            return {"ok": True}
        except OSError as e:
            self._mostrar(f"Não deu para abrir a pasta de logs: {e}")
            return {"ok": False}

    # ------------------------------------------------------------ CorelDRAW
    def _ler_corel(self):
        with corel.com_na_thread():
            estado = self._f["estado_corel"]()
        self.estado_corel = estado
        dados = {"tipo": "corel", "estado": estado}
        dados.update(self.tamanhos())
        self.emitir(dados)
        return estado

    def atualizar_corel(self):
        return self._em_segundo_plano("corel", self._ler_corel, "Conferindo o CorelDRAW...")

    def _progresso(self, fracao, texto):
        """Barra de progresso: manda no máximo um evento a cada 1% (ou quando a etapa muda)."""
        fracao = max(0.0, min(1.0, float(fracao)))
        etapa = texto.split(" (")[0]
        ultima, etapa_antes = self._ultimo_progresso
        if fracao < 1.0 and etapa == etapa_antes and abs(fracao - ultima) < 0.01:
            return
        self._ultimo_progresso = (fracao, etapa)
        self.emitir({"tipo": "progresso", "fracao": round(fracao, 3), "texto": texto})

    def _rodar(self, dados, simular):
        try:
            op = configuracao.ler_opcoes(dados, self.cfg, self._pagina())
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        configuracao.lembrar(self.cfg, op)
        erro = configuracao.gravar(self.cfg, self.pasta)
        if erro:
            self._mostrar(erro)

        def tarefa():
            self._ultimo_progresso = (-1.0, "")
            saida = self._f["rodar"](op, simular, progresso=self._progresso)
            saida["tipo"] = "resultado"
            self.emitir(saida)
            if not saida["ok"] and saida["mensagem"] and saida.get("n_pecas_lidas", 0) and not simular:
                self._log("encaixe não aplicado", saida["mensagem"])
            if not simular:
                self._ler_corel()        # o número de peças e o tamanho da página podem ter mudado

        texto = "Simulando..." if simular else "Encaixando..."
        return self._em_segundo_plano("corel", tarefa, texto)

    def simular(self, dados=None):
        return self._rodar(dados, True)

    def encaixar(self, dados=None):
        return self._rodar(dados, False)

    # ------------------------------------------------------------ tamanhos e opções
    def validar_tamanho(self, largura, altura):
        try:
            w, h = configuracao.validar_tamanho(largura, altura)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        return {"ok": True, "mensagem": "", "largura": w, "altura": h, "texto": configuracao.nome_padrao(w, h)}

    def _gravar(self):
        erro = configuracao.gravar(self.cfg, self.pasta)
        if erro:
            self._mostrar(erro)
        return erro

    def salvar_tamanho(self, nome, largura, altura):
        try:
            item, msg = configuracao.salvar_personalizado(self.cfg, nome, largura, altura)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        self.cfg["tamanho"] = item["id"]
        erro = self._gravar()
        r = {"ok": erro is None, "mensagem": erro or msg}
        r.update(self.tamanhos())
        return r

    def remover_tamanho(self, id_tamanho):
        try:
            msg = configuracao.remover_personalizado(self.cfg, id_tamanho)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        erro = self._gravar()
        r = {"ok": erro is None, "mensagem": erro or msg}
        r.update(self.tamanhos())
        return r

    def guardar_opcoes(self, dados):
        mudados = configuracao.guardar_campos(self.cfg, dados)
        if mudados:
            self._gravar()
        return {"ok": True, "mudados": mudados}

    def pode_fechar(self):
        """False (e um aviso na tela) enquanto a faixa do Corel trabalha: fechar no meio deixaria o
        passo de desfazer do CorelDRAW aberto."""
        if self.ocupado("corel") and not self.fechando:
            self.emitir({"tipo": "aviso", "titulo": "Aguarde", "mensagem": MSG_ESPERE_FECHAR})
            return False
        return True

    def registrar_erro(self, resumo, detalhes=""):
        caminho = self._log("(tela) " + str(resumo)[:500], str(detalhes)[:20000])
        return {"ok": bool(caminho)}


# ---------------------------------------------------------------- janela Tkinter (reserva)

class LauncherTk(tk.Tk if tk else object):
    """A janela clássica, com as mesmas funções essenciais da web (o Controlador é o mesmo)."""

    TAMANHO = (1060, 760)
    TAMANHO_MINIMO = (860, 620)

    def __init__(self, controlador=None):
        super().__init__()
        self.title(f"{tema_janela.NOME_APP} - encaixe de peças no CorelDRAW")
        self.geometry(f"{self.TAMANHO[0]}x{self.TAMANHO[1]}")
        self.minsize(*self.TAMANHO_MINIMO)
        self.configure(bg=COR_FUNDO)
        self.report_callback_exception = reg.gancho_tk("janela tk")
        titulo, corpo, mono = tema_janela.familias_fontes(self)
        self.fontes = {"marca": (titulo, -17, "bold"), "cartao": (corpo, -13, "bold"), "texto": (corpo, -14),
                       "suave": (corpo, -13), "botao": (corpo, -13, "bold"), "grande": (titulo, -17, "bold"),
                       "mono": (mono, -12), "selo": (mono, -11)}
        tema_janela.preparar_janela(self)
        self.fila = queue.Queue()
        self.c = controlador or Controlador(self.fila.put)
        self._ids_tamanhos = []
        self._tamanhos = []
        self._previa = None
        self._montar()
        self._carregar_opcoes(self.c.estado_inicial())
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self.after(80, self._ler_fila)
        self.c.verificar_tudo()

    # ------------------------------------------------------------ montagem
    def _rotulo(self, pai, texto="", cor=COR_SUAVE, fonte="suave", bg=COR_CARTAO, **kw):
        return tk.Label(pai, text=texto, fg=cor, bg=bg, font=self.fontes[fonte], anchor="w", justify="left", **kw)

    def _botao(self, pai, texto, comando, destaque=False, fonte="botao"):
        normal = (COR_DESTAQUE, COR_SOBRE_DESTAQUE) if destaque else (COR_BOTAO, COR_TEXTO)
        hover = (COR_MARCA, COR_SOBRE_MARCA) if destaque else (COR_BOTAO_HOVER, COR_TEXTO)
        b = tk.Button(pai, text=texto, bg=normal[0], fg=normal[1], activebackground=hover[0],
                      activeforeground=hover[1], disabledforeground=COR_APAGADO, bd=0, relief="flat",
                      cursor="hand2", padx=12, pady=5, highlightthickness=0, font=self.fontes[fonte], command=comando)
        b.bind("<Enter>", lambda _e: str(b.cget("state")) != "disabled" and b.configure(bg=hover[0], fg=hover[1]))
        b.bind("<Leave>", lambda _e: b.configure(bg=normal[0], fg=normal[1]))
        return b

    def _cartao(self, pai, titulo):
        cartao = tk.Frame(pai, bg=COR_CARTAO, padx=14, pady=10)
        cartao.pack(fill="x", pady=(0, 8))
        self._rotulo(cartao, titulo, COR_DESTAQUE, "cartao").pack(anchor="w")
        return cartao

    def _entrada(self, pai, variavel, largura=8):
        e = tk.Entry(pai, textvariable=variavel, width=largura, bg=COR_CAMPO, fg=COR_TEXTO, insertbackground=COR_TEXTO,
                     relief="flat", bd=0, highlightthickness=1, highlightbackground=COR_CAMPO,
                     highlightcolor=COR_DESTAQUE, font=self.fontes["texto"])
        return e

    def _marcar(self, pai, texto, variavel, valor=None):
        comum = dict(text=texto, bg=COR_CARTAO, fg=COR_TEXTO, activebackground=COR_CARTAO, activeforeground=COR_TEXTO,
                     selectcolor=COR_CAMPO, highlightthickness=0, bd=0, font=self.fontes["suave"], anchor="w",
                     command=self._guardar)
        if valor is None:
            return tk.Checkbutton(pai, variable=variavel, **comum)
        return tk.Radiobutton(pai, variable=variavel, value=valor, **comum)

    def _montar(self):
        f = self.fontes
        barra = tk.Frame(self, bg=COR_BARRA, height=56, padx=20)
        barra.pack(fill="x")
        barra.pack_propagate(False)
        self._img_logo = tema_janela.imagem_cabecalho(self, 30)
        if self._img_logo is not None:
            tk.Label(barra, image=self._img_logo, bg=COR_BARRA).pack(side="left", padx=(0, 10))
        tk.Label(barra, text=tema_janela.NOME_APP, fg=COR_DESTAQUE, bg=COR_BARRA, font=f["marca"]).pack(side="left")
        tk.Label(barra, text="ENCAIXE", fg=COR_SUAVE, bg=COR_BOTAO, font=f["selo"], padx=8, pady=2).pack(side="left", padx=(12, 0))
        self.lbl_versao = tk.Label(barra, text="", fg=COR_SUAVE, bg=COR_BARRA, font=f["mono"])
        self.lbl_versao.pack(side="right")
        linha = tk.Canvas(self, height=1, bg=COR_FUNDO, bd=0, highlightthickness=0)
        linha.pack(fill="x")
        linha.bind("<Configure>", lambda e: self._degrade(linha, e.width))

        corpo = tk.Frame(self, bg=COR_FUNDO, padx=16, pady=12)
        corpo.pack(fill="both", expand=True)
        esquerda = tk.Frame(corpo, bg=COR_FUNDO, width=440)
        esquerda.pack(side="left", fill="y")
        direita = tk.Frame(corpo, bg=COR_FUNDO)
        direita.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # CorelDRAW
        c = self._cartao(esquerda, "CorelDRAW")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self.lbl_corel = self._rotulo(lin, "Aguarde...", wraplength=300)
        self.lbl_corel.pack(side="left", fill="x", expand=True)
        self.btn_corel = self._botao(lin, "Atualizar", self.c.atualizar_corel)
        self.btn_corel.pack(side="right")

        # Chapa
        c = self._cartao(esquerda, "Tamanho da chapa / página")
        self.lst = tk.Listbox(c, height=7, bg=COR_CAMPO, fg=COR_TEXTO, selectbackground=COR_MARCA,
                              selectforeground=COR_SOBRE_MARCA, bd=0, highlightthickness=0, activestyle="none",
                              font=f["suave"], exportselection=False)
        self.lst.pack(fill="x", pady=(6, 6))
        self.lst.bind("<<ListboxSelect>>", self._escolheu_tamanho)
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self.var_largura, self.var_altura, self.var_nome = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._rotulo(lin, "L").pack(side="left")
        self._entrada(lin, self.var_largura, 7).pack(side="left", padx=(4, 6))
        self._rotulo(lin, "×  A").pack(side="left")
        self._entrada(lin, self.var_altura, 7).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "mm").pack(side="left")
        for v in (self.var_largura, self.var_altura):
            v.trace_add("write", self._digitou_tamanho)
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(6, 0))
        self._rotulo(lin, "Nome").pack(side="left")
        self._entrada(lin, self.var_nome, 14).pack(side="left", padx=(4, 6))
        self._botao(lin, "Salvar na lista", self._salvar_tamanho).pack(side="left")
        self.btn_remover = self._botao(lin, "Remover", self._remover_tamanho)
        self.btn_remover.pack(side="left", padx=(6, 0))
        self.lbl_tamanho = self._rotulo(c, "", wraplength=400)
        self.lbl_tamanho.pack(fill="x", pady=(4, 0))

        # Opções
        c = self._cartao(esquerda, "Opções")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(4, 2))
        self.var_espaco, self.var_margem = tk.StringVar(), tk.StringVar()
        self._rotulo(lin, "Espaço entre peças").pack(side="left")
        self._entrada(lin, self.var_espaco, 5).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "mm     Margem").pack(side="left")
        self._entrada(lin, self.var_margem, 5).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "mm").pack(side="left")
        for v in (self.var_espaco, self.var_margem):
            v.trace_add("write", lambda *_: self._guardar())
        self.var_rotacao = tk.BooleanVar()
        self._marcar(c, "Pode girar as peças 90°", self.var_rotacao).pack(anchor="w")
        self.var_pagina_inteira = tk.BooleanVar()
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._marcar(lin, "Só a seleção", self.var_pagina_inteira, False).pack(side="left")
        self._marcar(lin, "Página inteira", self.var_pagina_inteira, True).pack(side="left", padx=(12, 0))
        self.var_mesma_pagina = tk.BooleanVar()
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._marcar(lin, "Chapas extras em páginas novas", self.var_mesma_pagina, False).pack(side="left")
        self._marcar(lin, "Na mesma página", self.var_mesma_pagina, True).pack(side="left", padx=(12, 0))
        self.var_ajustar = tk.BooleanVar()
        self._marcar(c, "Mudar a página para o tamanho da chapa", self.var_ajustar).pack(anchor="w")

        acoes = tk.Frame(esquerda, bg=COR_FUNDO)
        acoes.pack(fill="x", pady=(4, 0))
        self.btn_simular = self._botao(acoes, "Simular", lambda: self._rodar(True), fonte="grande")
        self.btn_simular.pack(side="left", ipady=4)
        self.btn_encaixar = self._botao(acoes, "ENCAIXAR", lambda: self._rodar(False), destaque=True, fonte="grande")
        self.btn_encaixar.pack(side="left", fill="x", expand=True, padx=(8, 0), ipady=4)

        # Resultado e pré-visualização
        c = tk.Frame(direita, bg=COR_CARTAO, padx=14, pady=10)
        c.pack(fill="both", expand=True)
        self._rotulo(c, "Resultado", COR_DESTAQUE, "cartao").pack(anchor="w")
        self.barra_prog = tk.Canvas(c, height=6, bg=COR_CAMPO, bd=0, highlightthickness=0)
        self.barra_prog.pack(fill="x", pady=(6, 2))
        self.lbl_prog = self._rotulo(c, "Escolha as opções e clique em Simular ou ENCAIXAR.")
        self.lbl_prog.pack(fill="x")
        self.lbl_resultado = self._rotulo(c, "", COR_TEXTO, "texto", wraplength=520)
        self.lbl_resultado.pack(fill="x", pady=(6, 4))
        self.canvas = tk.Canvas(c, bg=COR_CAMPO, bd=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._desenhar_previa())

        # Sistema: versão, dependências e logs
        rodape = tk.Frame(self, bg=COR_FUNDO, padx=16)
        rodape.pack(side="bottom", fill="x", pady=(0, 10), before=corpo)
        c = tk.Frame(rodape, bg=COR_CARTAO, padx=12, pady=6)
        c.pack(fill="x")
        self.lbl_atualizacao = self._rotulo(c, "Versão: aguarde...")
        self.lbl_atualizacao.grid(row=0, column=0, sticky="w")
        self.btn_atualizar = self._botao(c, "Atualizar agora", self._clicar_atualizar, destaque=True)
        self.btn_atualizar.configure(state="disabled")
        self.btn_atualizar.grid(row=0, column=1, padx=(6, 0))
        self._botao(c, "Procurar de novo", self.c.procurar_atualizacao).grid(row=0, column=2, padx=(6, 0))
        self.lbl_dependencias = self._rotulo(c, "Dependências: aguarde...")
        self.lbl_dependencias.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self._botao(c, "Instalar de novo", self.c.instalar_dependencias).grid(row=1, column=1, padx=(6, 0), pady=(4, 0))
        self._botao(c, "Pasta de logs", self.c.abrir_pasta_logs).grid(row=1, column=2, padx=(6, 0), pady=(4, 0))
        c.grid_columnconfigure(0, weight=1)
        self.txt = tk.Text(rodape, height=3, bg=COR_CAMPO, fg=COR_SUAVE, font=f["mono"], bd=0, padx=8, pady=4,
                           wrap="word", highlightthickness=0)
        self.txt.configure(state="disabled")
        self._txt_visivel = False

    @staticmethod
    def _degrade(canvas, largura):
        canvas.delete("all")
        passos = 48
        for i in range(passos):
            t = abs((i + 0.5) / passos - 0.5) * 2
            canvas.create_rectangle(largura * i / passos, 0, largura * (i + 1) / passos + 1, 1,
                                    fill=tema_janela.misturar(COR_FUNDO, COR_BOTAO, t), width=0)

    # ------------------------------------------------------------ opções e tamanhos
    def _carregar_opcoes(self, inicio):
        op = inicio["opcoes"]
        self._carregando = True
        self.var_largura.set(op["largura"])
        self.var_altura.set(op["altura"])
        self.var_espaco.set(op["espaco"])
        self.var_margem.set(op["margem"])
        self.var_rotacao.set(op["rotacao"])
        self.var_pagina_inteira.set(op["pagina_inteira"])
        self.var_mesma_pagina.set(op["mesma_pagina"])
        self.var_ajustar.set(op["ajustar_pagina"])
        self._selecionado = op["tamanho"]
        self._carregando = False
        self._mostrar_tamanhos(inicio["tamanhos"], inicio["selecionado"])
        if inicio.get("aviso_config"):
            self._mostrar(inicio["aviso_config"])

    def _mostrar_tamanhos(self, tamanhos, selecionado):
        self._tamanhos = tamanhos
        self._ids_tamanhos = [t["id"] for t in tamanhos]
        self.lst.delete(0, "end")
        for t in tamanhos:
            marca = "★ " if t["tipo"] == "personalizado" else ""
            self.lst.insert("end", f"{marca}{t['nome']}  —  {t['medidas']}")
        self._selecionado = selecionado
        if selecionado in self._ids_tamanhos:
            i = self._ids_tamanhos.index(selecionado)
            self.lst.selection_set(i)
            self.lst.see(i)
        self._atualizar_remover()

    def _atualizar_remover(self):
        estado = "normal" if str(self._selecionado).startswith("pers:") else "disabled"
        self.btn_remover.configure(state=estado)

    def _escolheu_tamanho(self, _evento=None):
        sel = self.lst.curselection()
        if not sel:
            return
        item = self._tamanhos[sel[0]]
        self._selecionado = item["id"]
        if item["largura"]:
            self._carregando = True
            self.var_largura.set(configuracao.formatar_mm(item["largura"]))
            self.var_altura.set(configuracao.formatar_mm(item["altura"]))
            self._carregando = False
        self.lbl_tamanho.configure(text="", fg=COR_SUAVE)
        self._atualizar_remover()
        self._guardar()

    def _digitou_tamanho(self, *_):
        if getattr(self, "_carregando", False):
            return
        self._selecionado = configuracao.ID_DIGITADO
        self.lst.selection_clear(0, "end")
        r = self.c.validar_tamanho(self.var_largura.get(), self.var_altura.get())
        self.lbl_tamanho.configure(text=("Tamanho digitado: " + r["texto"]) if r["ok"] else r["mensagem"],
                                   fg=COR_SUAVE if r["ok"] else COR_AVISO)
        self._atualizar_remover()
        self._guardar()

    def _salvar_tamanho(self):
        r = self.c.salvar_tamanho(self.var_nome.get(), self.var_largura.get(), self.var_altura.get())
        self.lbl_tamanho.configure(text=r["mensagem"], fg=COR_OK if r["ok"] else COR_AVISO)
        if r.get("tamanhos"):
            self.var_nome.set("")
            self._mostrar_tamanhos(r["tamanhos"], r["selecionado"])

    def _remover_tamanho(self):
        r = self.c.remover_tamanho(self._selecionado)
        self.lbl_tamanho.configure(text=r["mensagem"], fg=COR_OK if r["ok"] else COR_AVISO)
        if r.get("tamanhos"):
            self._mostrar_tamanhos(r["tamanhos"], r["selecionado"])

    def opcoes(self):
        return {"tamanho": self._selecionado, "largura": self.var_largura.get(), "altura": self.var_altura.get(),
                "espaco": self.var_espaco.get(), "margem": self.var_margem.get(),
                "rotacao": bool(self.var_rotacao.get()), "pagina_inteira": bool(self.var_pagina_inteira.get()),
                "mesma_pagina": bool(self.var_mesma_pagina.get()), "ajustar_pagina": bool(self.var_ajustar.get())}

    def _guardar(self, *_):
        if not getattr(self, "_carregando", False):
            self.c.guardar_opcoes(self.opcoes())

    def _rodar(self, simular):
        r = self.c.simular(self.opcoes()) if simular else self.c.encaixar(self.opcoes())
        if not r.get("ok") and r.get("mensagem"):
            self.lbl_prog.configure(text="⚠ " + r["mensagem"], fg=COR_AVISO)

    # ------------------------------------------------------------ eventos do controlador
    def _ler_fila(self):
        try:
            while True:
                d = self.fila.get_nowait()
                if d.get("tipo") == "fechar":
                    self.destroy()
                    return
                self.tratar(d)
        except queue.Empty:
            pass
        self.after(80, self._ler_fila)

    def _ao_fechar(self):
        """Não fecha no meio de um encaixe (o Corel ficaria com o passo de desfazer aberto)."""
        if self.c.pode_fechar():
            self.destroy()

    def tratar(self, d):
        """Mostra na janela um evento do Controlador (só na thread do Tk)."""
        tipo = d.get("tipo")
        if tipo == "status":
            rotulo = self.lbl_atualizacao if d["cartao"] == "atualizacao" else self.lbl_dependencias
            prefixo = "Versão: " if d["cartao"] == "atualizacao" else "Dependências: "
            ok = d.get("ok")
            icone = "" if ok is None else ("✅ " if ok else "⚠ ")
            rotulo.configure(text=icone + prefixo + d["texto"], fg=COR_SUAVE if ok is None else (COR_OK if ok else COR_AVISO))
        elif tipo == "versao":
            self.lbl_versao.configure(text=d["texto"])
        elif tipo == "botao":
            self.btn_atualizar.configure(state="normal" if d["ativo"] else "disabled")
        elif tipo == "mensagem":
            self._mostrar(d["texto"])
        elif tipo == "ocupado" and d.get("faixa") == "corel":
            estado = "disabled" if d["ativo"] else "normal"
            for b in (self.btn_simular, self.btn_encaixar, self.btn_corel):
                b.configure(state=estado)
            if d["ativo"] and d.get("texto") != "Conferindo o CorelDRAW...":
                self._barra(0.0)
                self.lbl_prog.configure(text=d.get("texto", ""), fg=COR_SUAVE)
        elif tipo == "corel":
            self._mostrar_corel(d["estado"])
            ids = [t["id"] for t in d["tamanhos"]]
            manter = self._selecionado in ids or self._selecionado == configuracao.ID_DIGITADO
            self._mostrar_tamanhos(d["tamanhos"], self._selecionado if manter else d["selecionado"])
        elif tipo == "progresso":
            self._barra(d["fracao"])
            self.lbl_prog.configure(text=d["texto"], fg=COR_SUAVE)
        elif tipo == "resultado":
            self._mostrar_resultado(d)
        elif tipo == "erro":
            if messagebox:
                messagebox.showerror(d.get("titulo", "Erro"), d.get("mensagem", ""), parent=self)
        elif tipo == "aviso":
            self.lbl_prog.configure(text="⚠ " + d.get("mensagem", ""), fg=COR_AVISO)
        elif tipo == "fechar":
            self.destroy()

    def _mostrar_corel(self, e):
        if e.get("ok"):
            nome = e.get("nome_documento") or "documento sem nome"
            pagina = configuracao.nome_padrao(*e["pagina"]) + " mm" if e.get("pagina") else "?"
            texto = f"✅ Conectado · {nome} · página {pagina}\n{e['mensagem']}"
            cor = COR_OK if e.get("selecionadas") else COR_AVISO
        else:
            texto, cor = "⚠ " + e.get("mensagem", ""), COR_AVISO
        self.lbl_corel.configure(text=texto, fg=cor)

    def _barra(self, fracao):
        c = self.barra_prog
        c.delete("all")
        largura = max(1, c.winfo_width())
        c.create_rectangle(0, 0, largura * max(0.0, min(1.0, fracao)), 6, fill=COR_DESTAQUE, width=0)

    def _mostrar_resultado(self, d):
        self._barra(1.0 if d.get("ok") else 0.0)
        cor = COR_OK if d.get("ok") else COR_AVISO
        self.lbl_prog.configure(text=("✅ " if d.get("ok") else "⚠ ") + d.get("mensagem", ""), fg=cor)
        linhas = []
        r = d.get("resumo")
        if r:
            linhas.append(f"{r['n_pecas']} peça(s) em {r['n_chapas']} chapa(s) · aproveitamento médio {r['aproveitamento']}%")
            for ch in r["chapas"]:
                linhas.append(f"  Chapa {ch['numero']}: {ch['pecas']} peça(s), {ch['aproveitamento']}%")
            if r["nao_couberam"]:
                linhas.append(f"⚠ {r['nao_couberam']} peça(s) maiores que a chapa ficaram onde estavam.")
        for a in d.get("avisos", []):
            linhas.append("⚠ " + a)
        self.lbl_resultado.configure(text="\n".join(linhas))
        self._previa = d.get("previa")
        self._desenhar_previa()

    def _desenhar_previa(self):
        c = self.canvas
        c.delete("all")
        if not self._previa:
            return
        largura = max(50, c.winfo_width() - 24)
        altura = max(80, c.winfo_height() - 40)
        n = len(self._previa["chapas"])
        linhas = max(1, -(-n // min(n, 3))) if n else 1
        caixas = servico.layout_previa(self._previa, largura, altura_max_px=altura / linhas - 30)
        cores = tema_janela.CORES_PECAS
        for k, cx in enumerate(caixas):
            x0, y0 = 12 + cx["x"], 22 + cx["y"]
            c.create_text(x0, y0 - 4, text=f"Chapa {cx['numero']}", anchor="sw", fill=COR_SUAVE, font=self.fontes["selo"])
            c.create_rectangle(x0, y0, x0 + cx["w"], y0 + cx["h"], fill="#0F2233", width=0)
            m = self._previa["margem"] * cx["escala"]
            if m >= 2:
                c.create_rectangle(x0 + m, y0 + m, x0 + cx["w"] - m, y0 + cx["h"] - m, outline=COR_LINHA, dash=(3, 3))
            for i, (a, b, e, f) in enumerate(cx["pecas"]):
                c.create_rectangle(12 + a, 22 + b, 12 + e, 22 + f, fill=cores[i % len(cores)], width=0)

    # ------------------------------------------------------------ mensagens e botões
    def _mostrar(self, texto):
        if not self._txt_visivel:
            self.txt.pack(fill="x", pady=(6, 0))
            self._txt_visivel = True
        self.txt.configure(state="normal")
        self.txt.insert("end", str(texto).rstrip() + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _clicar_atualizar(self):
        if not self.c.pode_atualizar()["ok"]:
            return
        if messagebox and not messagebox.askyesno("Atualizar", PERGUNTA_ATUALIZAR, parent=self):
            return
        self.c.atualizar()


# ---------------------------------------------------------------- abrir

def abrir_web():
    """Janela no visual novo (launcher_web.py, pywebview). Levanta exceção se não der."""
    import launcher_web
    launcher_web.iniciar()


def abrir_tk():
    """Janela Tkinter: reserva obrigatória (é o próprio Trace-Draw que instala o pywebview)."""
    if tk is None:
        print("O Tkinter não está instalado neste Python.")
        sys.exit(1)
    LauncherTk().mainloop()


_CHAVE_WEBVIEW2 = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_CHAVE_WEBVIEW2_32 = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_instalado(winreg=None):
    """True se o runtime do WebView2 está instalado (Windows). Fora do Windows (ou sem o winreg),
    True: quem decide é o pywebview."""
    if winreg is None:
        if sys.platform != "win32":
            return True
        try:
            import winreg
        except ImportError:
            return True
    for raiz, chave in ((winreg.HKEY_LOCAL_MACHINE, _CHAVE_WEBVIEW2_32), (winreg.HKEY_LOCAL_MACHINE, _CHAVE_WEBVIEW2),
                        (winreg.HKEY_CURRENT_USER, _CHAVE_WEBVIEW2)):
        try:
            with winreg.OpenKey(raiz, chave) as k:
                versao, _ = winreg.QueryValueEx(k, "pv")
            if versao and str(versao) != "0.0.0.0":
                return True
        except OSError:
            continue
    return False


def motivo_sem_web(importar=None, webview2=None):
    """None se a janela web pode ser tentada; senão, (motivo, detalhes) para o log."""
    importar = importar or __import__
    try:
        importar("webview")
    except Exception as e:
        return (f"o pywebview não está instalado ou não carregou ({type(e).__name__}: {e})", traceback.format_exc())
    if not (webview2 or webview2_instalado)():
        return ("o WebView2 (motor do Edge usado pela janela) não está instalado neste Windows",
                "Instale o 'Microsoft Edge WebView2 Runtime' (gratuito, da Microsoft).")
    return None


def info_instalador():
    """Usado pelo instalar.ps1: o pythonw para o atalho e se o pywin32/pywebview carregam."""
    resultado = {"pythonw": python_janela(), "pywin32": False, "pywebview": False}
    try:
        corel._importar_win32com()
        resultado["pywin32"] = True
    except Exception:
        pass
    try:
        __import__("webview")
        resultado["pywebview"] = True
    except Exception:
        pass
    return resultado


def main(argv=None, abrir_web=abrir_web, abrir_tk=abrir_tk, sem_web=motivo_sem_web):
    """Abre a janela: a web (pywebview) ou, se ela faltar ou falhar, a Tkinter.
    Devolve 'web', 'tk' ou 'info' (--info-instalador)."""
    argv = sys.argv[1:] if argv is None else argv
    ARGV[:] = list(argv)
    if "--info-instalador" in argv:
        # resposta em JSON só com ASCII, para o PowerShell ler sem problema de acentos
        print(json.dumps(info_instalador(), ensure_ascii=True))
        return "info"
    reg.instalar_ganchos("janela")
    os.chdir(PASTA)
    if "--tk" not in argv:
        problema = sem_web()
        if problema is None:
            try:
                abrir_web()
                return "web"
            except Exception as e:
                problema = (f"a janela web não abriu ({type(e).__name__}: {e})", traceback.format_exc())
        # Sem o pywebview (ainda não instalado) é o caminho normal da 1ª vez: sem log de erro
        if not problema[0].startswith("o pywebview não está instalado"):
            reg.gravar_log("janela", "Janela web indisponível: " + problema[0],
                           "O Trace-Draw abriu a janela Tkinter (reserva).\n\n" + problema[1])
    abrir_tk()
    return "tk"


if __name__ == "__main__":
    main()
