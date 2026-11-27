"""PathDraw: o launcher (Windows). Os atalhos do instalador abrem este launcher.

Ele só prepara e abre o programa, em ordem, sozinho:
  1. procura atualização no GitHub pelo git (o repositório é privado: só o git, com o login
     guardado pelo Git Credential Manager na instalação; não há download por zip) e, se houver,
     instala (git pull --ff-only). Se a atualização mudou o próprio launcher (ARQUIVOS_LAUNCHER),
     ele mostra "Atualizado, reiniciando…", abre uma nova instância (mesmo Python, mesmos
     argumentos, sem janela de cmd, com --reiniciado=<sha>: no máximo 1 reinício por atualização)
     e fecha esta;
  2. instala as dependências (pip: primeiro o requirements-base.txt, com o pywin32; depois o
     requirements.txt, que acrescenta o pywebview);
  3. abre o programa (pathdraw_app.py) num processo separado, sem janela de cmd, e espera o
     sinal de que a janela dele apareceu; aí o launcher se fecha.
Se o programa não abrir (fechou logo ao abrir, por exemplo), o launcher fica aberto e mostra o
erro, com "Tentar de novo". Se o pip não instalar o pywin32 (e ele não estiver instalado), o
launcher para e oferece "Tentar de novo" ou "Abrir mesmo assim". Os avisos que não impedem de
abrir (sem internet, atualização que falhou, só a janela nova sem instalar) seguem para o
programa, que os mostra nos detalhes.

Janela: o visual novo (launcher_web.py, pywebview), o mesmo do programa; se o pywebview faltar
(a 1ª vez, antes do pip) ou a janela web falhar, a janela Tkinter daqui. Com --tk, Tkinter (e o
programa também abre com --tk). A lógica fica no ControladorLauncher (sem janela), testável.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
import traceback

import registro_erros as reg
import tema_janela
from tema_janela import TEMA

try:
    import tkinter as tk
except ImportError:     # permite importar a lógica sem Tkinter (testes)
    tk = None

PASTA = reg.PASTA_PROJETO
REPO = "NaPavlidis/PathDraw"            # era NaPavlidis/Trace-Draw (o GitHub redireciona o nome antigo)
RAMO = "main"
URL_REPO = f"https://github.com/{REPO}.git"
VERSAO_APP = "1.0"
ARQUIVO_PROGRAMA = "pathdraw_app.py"
FLAG_SINAL = "--sinal"                  # o mesmo do pathdraw_app.FLAG_SINAL
VAR_AVISOS = "PATHDRAW_AVISOS"          # o mesmo do pathdraw_app.VAR_AVISOS
ESPERA_PROGRAMA = 60.0                  # segundos esperando a janela do programa aparecer
ESPERA_FECHAR = 0.15                    # o launcher mostra "Aberto" um instante antes de fechar
INTERVALO_SINAL = 0.1                   # de quanto em quanto tempo olha se o programa já abriu
TIMEOUT_FETCH = 10                      # segundos do 'git fetch' (sem internet não prende a abertura)
TIMEOUT_PULL = 60
ESPERA_ATUALIZACAO = 0.5               # o quanto a abertura espera a checagem de atualização (em paralelo)
FLAG_ATUALIZAR_DEPOIS = "--atualizar-em-segundo-plano"
ARQUIVO_DEPENDENCIAS_OK = "dependencias.ok"      # em logs/: o selo de 'pip já rodou com estes requirements'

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

# a detecção da janela web fica no tema_janela (o programa usa a mesma)
webview2_instalado = tema_janela.webview2_instalado
motivo_sem_web = tema_janela.motivo_sem_web
_CHAVE_WEBVIEW2 = tema_janela._CHAVE_WEBVIEW2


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
    codigo, _, _ = reg.git(pasta, "fetch", "-q", "--no-tags", _remoto_git(pasta), RAMO, timeout=TIMEOUT_FETCH)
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
    codigo, saida, erro = reg.git(pasta, "pull", "--ff-only", "--no-rebase", _remoto_git(pasta), RAMO, timeout=TIMEOUT_PULL)
    if codigo != 0:
        return False, "O git não conseguiu atualizar:\n" + (erro or saida)
    return True, "Atualizado pelo git."


def atualizar_em_segundo_plano(pasta=PASTA, verificar=None, atualizar=None):
    """O que roda no processo à parte (--atualizar-em-segundo-plano): confere e, se houver, instala a
    atualização sem janela e sem ninguém esperando. Vale na próxima abertura. Devolve o status."""
    info = (verificar or verificar_atualizacao)(pasta)
    if info.get("status") == "disponivel":
        ok, msg = (atualizar or atualizar_git)(info, pasta)
        if not ok:
            reg.gravar_log("launcher", "atualização em segundo plano falhou", msg)
            return "falhou"
        return "atualizado"
    return info.get("status", "")


def iniciar_atualizacao_depois(pasta=PASTA, popen=None):
    """Abre o processo independente que termina a atualização (a checagem em paralelo demorou mais
    que ESPERA_ATUALIZACAO). Devolve True se abriu."""
    popen = popen or subprocess.Popen
    comando = [python_janela(), os.path.join(pasta, "launcher.py"), FLAG_ATUALIZAR_DEPOIS]
    try:
        popen(comando, cwd=pasta, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True, **opcoes_independente())
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return True


# ---------------------------------------------------------------- reiniciar depois de atualizar
# Só os arquivos do próprio launcher: se o programa mudou, ele já abre na versão nova (é um
# processo novo); se o launcher mudou, a janela aberta ficou velha e se reinicia sozinha.
ARQUIVOS_LAUNCHER = ("launcher.py", "launcher.pyw", "launcher_web.py", "registro_erros.py", "tema_janela.py",
                     "ui_web/launcher.html", "ui_web/launcher.js", "ui_web/launcher.css", "ui_web/tema.css")
PASTAS_LAUNCHER = ("assets/icones",)
FLAG_REINICIADO = "--reiniciado"
TEXTO_REINICIANDO = "Atualizado, reiniciando…"
ESPERA_REINICIAR = 1.0
ARGV = []                       # argumentos com que o launcher foi aberto (o reinício repete)
MSG_REABRIR = "O launcher foi atualizado: feche e abra o PathDraw de novo para usar a versão nova dele."


def _ler_bytes(caminho):
    try:
        with open(caminho, "rb") as f:
            return f.read()
    except OSError:
        return None


def assinatura_launcher(pasta=PASTA):
    """{caminho relativo: sha1 do conteúdo} dos arquivos do launcher (None se não existe)."""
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
    """Opções do Popen para o novo processo seguir rodando depois que este fechar (sem console)."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}
    return {"start_new_session": True}


def comando_reinicio(sha, argv=None, executavel=None, script=None, pasta=PASTA):
    """Mesmo interpretador (sem console) e mesmos argumentos, com --reiniciado=<sha>."""
    argv = list(ARGV if argv is None else argv)
    script = script or (sys.argv[0] if sys.argv and sys.argv[0] else "")
    if not script or not os.path.isfile(script) or os.path.basename(script).startswith(("pathdraw", "trace_draw")):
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
        return False, f"Não deu para reiniciar o launcher: {e}"
    return True, "Launcher reiniciado."


# ---------------------------------------------------------------- dependências

AVISO_INTERFACE = ("Um extra não pôde ser instalado (pywebview: a janela nova; shapely: o encaixe pelo "
                   "contorno). O PathDraw abre mesmo assim: sem o pywebview, na versão clássica; sem o "
                   "shapely, encaixando por retângulo.")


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
    pywebview, da janela nova, e o shapely, do encaixe pelo contorno). Se só os extras falharem,
    avisa e segue (a janela Tkinter faz o mesmo; sem o shapely, o encaixe é por retângulo).
    Devolve (ok, mensagem)."""
    base = os.path.join(pasta, "requirements-base.txt")
    completo = os.path.join(pasta, "requirements.txt")
    if dependencias_em_dia(pasta):
        return True, "Dependências em dia."
    ok, msg = _instalar(pasta, executar, base, completo)
    if ok and msg == "Dependências instaladas.":
        _gravar_selo_dependencias(pasta)
    return ok, msg


def _assinatura_dependencias(pasta):
    """Selo: o conteúdo dos requirements + o Python. Muda quando um deles muda."""
    import hashlib
    h = hashlib.sha1(sys.version.encode("utf-8") + sys.executable.encode("utf-8", "replace"))
    for nome in ("requirements-base.txt", "requirements.txt"):
        h.update(_ler_bytes(os.path.join(pasta, nome)) or b"-")
    return h.hexdigest()


def _modulos_dependencias(pasta):
    """Os módulos que o pip instalaria (pywin32 só no Windows)."""
    modulos = ["win32com"] if os.name == "nt" else []
    texto = (_ler_bytes(os.path.join(pasta, "requirements.txt")) or b"").decode("utf-8", "replace").lower()
    if "pywebview" in texto:
        modulos.append("webview")
    if "shapely" in texto:
        modulos.append("shapely")
    return modulos


def dependencias_em_dia(pasta=PASTA):
    """True se o pip já rodou com sucesso para estes requirements e este Python e os módulos ainda
    carregam: aí o pip (vários segundos a cada abertura) não precisa rodar de novo."""
    import importlib.util
    selo = (_ler_bytes(os.path.join(pasta, "logs", ARQUIVO_DEPENDENCIAS_OK)) or b"").decode("ascii", "ignore").strip()
    if not selo or selo != _assinatura_dependencias(pasta):
        return False
    try:
        return all(importlib.util.find_spec(m) is not None for m in _modulos_dependencias(pasta))
    except (ImportError, ValueError):
        return False


def _gravar_selo_dependencias(pasta):
    try:
        os.makedirs(os.path.join(pasta, "logs"), exist_ok=True)
        with open(os.path.join(pasta, "logs", ARQUIVO_DEPENDENCIAS_OK), "w", encoding="ascii") as f:
            f.write(_assinatura_dependencias(pasta))
    except OSError:
        pass


def _instalar(pasta, executar, base, completo):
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
                           "Erro do pip nos extras (pywebview/shapely):\n" + erro)
        return False, "O pip falhou:\n" + erro
    return True, "Dependências instaladas."


def pywin32_carrega():
    """True se o pywin32 (a ponte com o Corel) carrega neste Python. Fora do Windows, True."""
    if os.name != "nt":
        return True
    try:
        import corel
        corel._importar_win32com()
        return True
    except Exception:
        return False


def abrir_pasta(caminho):
    os.makedirs(caminho, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(caminho)


# ---------------------------------------------------------------- abrir o programa

def comando_programa(sinal, argv=None, executavel=None, pasta=PASTA):
    """[pythonw, pathdraw_app.py, --sinal=<arquivo>] (+ --tk se o launcher abriu com --tk)."""
    argv = list(ARGV if argv is None else argv)
    extras = [a for a in argv if a == "--tk"]
    return [executavel or python_janela(), os.path.join(pasta, ARQUIVO_PROGRAMA), f"{FLAG_SINAL}={sinal}"] + extras


def _final_do_arquivo(caminho, limite=3000):
    try:
        with open(caminho, "r", encoding="utf-8", errors="replace") as f:
            texto = f.read()
    except OSError:
        return ""
    return texto[-limite:].strip()


def abrir_programa(avisos="", pasta=PASTA, popen=None, argv=None, timeout=ESPERA_PROGRAMA, intervalo=INTERVALO_SINAL,
                   relogio=time.monotonic, dormir=time.sleep, executavel=None):
    # intervalo curto: percebe o sinal do programa em até 100 ms
    """Abre o programa num processo separado (sem janela de cmd) e espera a janela dele aparecer.

    O programa grava o arquivo de sinal (--sinal) quando a janela aparece. Se ele fechar antes
    disso, devolve (False, erro com o fim da saída dele, gravada em logs/programa-saida.txt). Se
    passar do tempo e ele ainda estiver rodando, considera aberto. Devolve (ok, mensagem)."""
    popen = popen or subprocess.Popen
    pasta_logs = os.path.join(pasta, "logs")
    try:
        os.makedirs(pasta_logs, exist_ok=True)
    except OSError as e:
        return False, f"Não deu para criar a pasta de logs: {e}"
    sinal = os.path.join(pasta_logs, "programa-aberto.sinal")
    saida = os.path.join(pasta_logs, "programa-saida.txt")
    try:
        if os.path.exists(sinal):
            os.remove(sinal)
    except OSError:
        pass
    env = os.environ.copy()
    env.pop(VAR_AVISOS, None)
    env.pop("TRACE_DRAW_AVISOS", None)     # o nome antigo, para não chegar um aviso velho
    if avisos:
        env[VAR_AVISOS] = avisos
    env.setdefault("PYTHONIOENCODING", "utf-8")
    comando = comando_programa(sinal, argv, executavel, pasta)
    try:
        with open(saida, "w", encoding="utf-8") as arquivo_saida:
            processo = popen(comando, cwd=pasta, stdin=subprocess.DEVNULL, stdout=arquivo_saida,
                             stderr=arquivo_saida, close_fds=True, env=env, **opcoes_independente())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return False, f"Não deu para abrir o PathDraw: {e}"
    inicio = relogio()
    while True:
        if os.path.exists(sinal):
            return True, "O PathDraw abriu."
        codigo = processo.poll()
        if codigo is not None:
            if os.path.exists(sinal):
                return True, "O PathDraw abriu."
            detalhe = _final_do_arquivo(saida)
            return False, (f"O PathDraw fechou logo ao abrir (código {codigo})."
                           + (f"\n\nO que ele mostrou:\n{detalhe}" if detalhe else
                              "\nEle não mostrou nenhuma mensagem. Veja a pasta de logs."))
        if relogio() - inicio >= timeout:
            return True, "O PathDraw está abrindo (a janela demorou para aparecer)."
        dormir(intervalo)


# ---------------------------------------------------------------- controlador do launcher (sem janela)

ETAPAS = (("atualizacao", "Atualização"), ("dependencias", "Dependências"), ("programa", "PathDraw"))


class ControladorLauncher:
    """A sequência do launcher, igual na web e na Tkinter. A tela recebe por emitir({...}):
    etapa (etapa, texto, estado: andamento|ok|aviso|erro), versao, mensagem, botoes (visivel,
    abrir) e fechar. A sequência roda numa thread; uma de cada vez."""

    def __init__(self, emitir, funcoes=None, pasta=PASTA, argv=None):
        self._emitir_fn = emitir
        self.pasta = pasta
        self.argv = argv
        self._f = dict(verificar_atualizacao=verificar_atualizacao, atualizar=atualizar_git,
                       instalar_dependencias=instalar_dependencias, assinatura=assinatura_launcher,
                       reiniciar=reiniciar_launcher, abrir_programa=abrir_programa, pywin32_ok=pywin32_carrega,
                       abrir_pasta=abrir_pasta, gravar_log=reg.gravar_log, gravar_excecao=reg.gravar_excecao,
                       dormir=time.sleep, atualizar_depois=lambda: iniciar_atualizacao_depois(self.pasta))
        self._f.update(funcoes or {})
        self._trava = threading.Lock()
        self.rodando = False
        self._threads = []
        self.avisos = []
        self.espera_reiniciar = ESPERA_REINICIAR
        self.espera_fechar = ESPERA_FECHAR
        self.espera_atualizacao = ESPERA_ATUALIZACAO

    # ------------------------------------------------------------ eventos
    def emitir(self, dados):
        try:
            self._emitir_fn(dados)
        except Exception:
            pass

    def _etapa(self, etapa, texto, estado="andamento"):
        self.emitir({"tipo": "etapa", "etapa": etapa, "texto": texto, "estado": estado})

    def _mostrar(self, texto):
        self.emitir({"tipo": "mensagem", "texto": str(texto).rstrip()})

    def _botoes(self, visivel, abrir=False):
        self.emitir({"tipo": "botoes", "visivel": bool(visivel), "abrir": bool(abrir)})

    def _log(self, resumo, detalhes):
        try:
            return self._f["gravar_log"]("launcher", resumo, detalhes)
        except Exception:
            return None

    def _avisar(self, texto):
        if texto not in self.avisos:
            self.avisos.append(texto)

    def estado_inicial(self):
        return {"nome_app": tema_janela.NOME_APP, "versao_app": VERSAO_APP, "icone": tema_janela.icone_data_uri(),
                "etapas": [{"id": i, "nome": n} for i, n in ETAPAS]}

    # ------------------------------------------------------------ threads
    def _em_segundo_plano(self, tarefa):
        with self._trava:
            if self.rodando:
                return {"ok": False, "ocupado": True}
            self.rodando = True
        self._botoes(False)

        def rodar():
            try:
                tarefa()
            except Exception as e:
                caminho = None
                try:
                    caminho = self._f["gravar_excecao"]("launcher", type(e), e, e.__traceback__)
                except Exception:
                    pass
                self._mostrar(f"Erro inesperado: {e}" + (f"\nDetalhes em {caminho}" if caminho else ""))
                self._botoes(True, abrir=True)
            finally:
                with self._trava:
                    self.rodando = False

        t = threading.Thread(target=rodar, name="launcher", daemon=True)
        self._threads.append(t)
        t.start()
        return {"ok": True}

    def esperar(self, timeout=20):
        """Testes: espera a thread terminar."""
        for t in list(self._threads):
            t.join(timeout)

    def iniciar(self):
        """Começa a sequência: atualização, dependências e abrir o programa."""
        return self._em_segundo_plano(self._sequencia)

    def tentar_de_novo(self):
        return self.iniciar()

    def abrir_mesmo_assim(self):
        return self._em_segundo_plano(self._abrir)

    def abrir_pasta_logs(self):
        try:
            self._f["abrir_pasta"](reg.PASTA_LOGS)
            return {"ok": True}
        except OSError as e:
            self._mostrar(f"Não deu para abrir a pasta de logs: {e}")
            return {"ok": False}

    def fechar(self):
        self.emitir({"tipo": "fechar"})
        return {"ok": True}

    def registrar_erro(self, resumo, detalhes=""):
        caminho = self._log("(tela) " + str(resumo)[:500], str(detalhes)[:20000])
        return {"ok": bool(caminho)}

    # ------------------------------------------------------------ sequência
    def _sequencia(self):
        self.avisos = []
        self._etapa("atualizacao", "Procurando atualização no GitHub...")
        # a checagem roda em paralelo (thread daemon) e a abertura só espera um instante por ela;
        # se a rede demorar, o programa abre e a atualização termina num processo à parte
        thread, caixa = self._checar_em_paralelo()
        thread.join(self.espera_atualizacao)
        if thread.is_alive():
            self._f["atualizar_depois"]()
            self._etapa("atualizacao", "Conferindo a atualização em segundo plano (vale na próxima abertura).", "ok")
        else:
            if "erro" in caixa:
                raise caixa["erro"]
            if self._atualizacao(caixa["info"]) == "reiniciou":
                return
        if not self._dependencias():
            self._etapa("programa", "Não abri: falta a dependência essencial (veja os detalhes).", "erro")
            self._botoes(True, abrir=True)
            return
        self._abrir()

    def _checar_em_paralelo(self):
        caixa = {}

        def alvo():
            try:
                caixa["info"] = self._f["verificar_atualizacao"]()
            except BaseException as e:      # volta para a sequência, que mostra o erro
                caixa["erro"] = e

        t = threading.Thread(target=alvo, name="atualizacao", daemon=True)
        t.start()
        return t, caixa

    def _atualizacao(self, info):
        local = info.get("local") or {}
        if local:
            self.emitir({"tipo": "versao", "texto": f"v{VERSAO_APP} · {reg.texto_versao(local)}"})
        status = info.get("status")
        if status in ("atualizado", "a_frente"):
            self._etapa("atualizacao", info["mensagem"], "ok")
            return "seguir"
        if status != "disponivel":
            self._etapa("atualizacao", info["mensagem"], "aviso")
            self._avisar("Atualização: " + info["mensagem"])
            return "seguir"
        self._etapa("atualizacao", "Instalando a atualização...")
        antes = self._f["assinatura"]()
        ok, msg = self._f["atualizar"](info)
        if not ok:
            caminho = self._log("atualização falhou", msg)
            self._etapa("atualizacao", "A atualização falhou; vou abrir a versão que já está instalada.", "aviso")
            self._mostrar(msg + (f"\nDetalhes em {caminho}" if caminho else ""))
            self._avisar("A atualização falhou (o PathDraw abriu na versão que já estava instalada).")
            return "seguir"
        sha = info.get("remoto_sha", "")
        decisao, mudados = decidir_reinicio(antes, self._f["assinatura"](), sha, self.argv)
        if decisao == "reiniciar":
            self._etapa("atualizacao", TEXTO_REINICIANDO, "ok")
            self._mostrar(f"{TEXTO_REINICIANDO} ({len(mudados)} arquivo(s) do launcher mudaram)")
            self._f["dormir"](self.espera_reiniciar)
            ok, msg = self._f["reiniciar"](sha)
            if ok:
                self.emitir({"tipo": "fechar"})
                return "reiniciou"
            self._log("reinício depois da atualização falhou", msg)
            self._mostrar(msg)
            self._avisar(MSG_REABRIR)
        elif decisao == "bloqueado":
            self._avisar(MSG_REABRIR)
        self._etapa("atualizacao", "Atualizado: " + (info.get("remoto_msg") or sha[:7] or "versão nova"), "ok")
        return "seguir"

    def _dependencias(self):
        self._etapa("dependencias", "Instalando/conferindo (pip)...")
        ok, msg = self._f["instalar_dependencias"]()
        if ok:
            self._etapa("dependencias", msg.splitlines()[0], "ok")
            return True
        caminho = self._log("pip install falhou", msg)
        detalhe = f"\nDetalhes em {caminho}" if caminho else ""
        if msg.startswith(AVISO_INTERFACE):
            self._etapa("dependencias", AVISO_INTERFACE, "aviso")
            self._mostrar(msg + detalhe)
            self._avisar(AVISO_INTERFACE)
            return True
        if self._f["pywin32_ok"]():
            texto = "O pip falhou, mas o pywin32 já está instalado: sigo com ele."
            self._etapa("dependencias", texto, "aviso")
            self._mostrar(msg + detalhe)
            self._avisar("Dependências: " + texto)
            return True
        self._etapa("dependencias", msg.splitlines()[0], "erro")
        self._mostrar(msg + detalhe)
        return False

    def _abrir(self):
        self._etapa("programa", "Abrindo o PathDraw...")
        ok, msg = self._f["abrir_programa"]("\n".join(self.avisos))
        if ok:
            self._etapa("programa", msg, "ok")
            self._f["dormir"](self.espera_fechar)
            self.emitir({"tipo": "fechar"})
            return True
        caminho = self._log("o programa não abriu", msg)
        self._etapa("programa", "O PathDraw não abriu. Veja o erro abaixo.", "erro")
        self._mostrar(msg + (f"\nDetalhes em {caminho}" if caminho else ""))
        self._botoes(True, abrir=False)
        return False


# ---------------------------------------------------------------- janela Tkinter (reserva)

CORES_ESTADO = {"andamento": COR_DESTAQUE, "ok": COR_OK, "aviso": COR_AVISO, "erro": COR_ERRO}


class LauncherTk(tk.Tk if tk else object):
    """A janela clássica do launcher (a 1ª vez abre nela, antes de o pip instalar o pywebview)."""

    TAMANHO = (620, 460)

    def __init__(self, controlador=None):
        super().__init__()
        self.title(f"{tema_janela.NOME_APP} - abrindo")
        self.geometry(f"{self.TAMANHO[0]}x{self.TAMANHO[1]}")
        self.minsize(480, 360)
        self.configure(bg=COR_FUNDO)
        self.report_callback_exception = reg.gancho_tk("launcher tk")
        titulo, corpo, mono = tema_janela.familias_fontes(self)
        self.fontes = {"marca": (titulo, -17, "bold"), "cartao": (corpo, -13, "bold"), "suave": (corpo, -13),
                       "botao": (corpo, -13, "bold"), "mono": (mono, -12), "selo": (mono, -11), "luz": (corpo, -14)}
        tema_janela.preparar_janela(self)
        self.fila = queue.Queue()
        self.c = controlador or ControladorLauncher(self.fila.put, argv=ARGV)
        self._montar(self.c.estado_inicial())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(80, self._ler_fila)
        self.after(120, self.c.iniciar)

    def _botao(self, pai, texto, comando, destaque=False):
        normal = (COR_DESTAQUE, COR_SOBRE_DESTAQUE) if destaque else (COR_BOTAO, COR_TEXTO)
        hover = (COR_MARCA, COR_SOBRE_MARCA) if destaque else (COR_BOTAO_HOVER, COR_TEXTO)
        b = tk.Button(pai, text=texto, bg=normal[0], fg=normal[1], activebackground=hover[0],
                      activeforeground=hover[1], disabledforeground=COR_APAGADO, bd=0, relief="flat",
                      cursor="hand2", padx=12, pady=5, highlightthickness=0, font=self.fontes["botao"], command=comando)
        b.bind("<Enter>", lambda _e: b.configure(bg=hover[0], fg=hover[1]))
        b.bind("<Leave>", lambda _e: b.configure(bg=normal[0], fg=normal[1]))
        return b

    def _montar(self, inicio):
        f = self.fontes
        barra = tk.Frame(self, bg=COR_BARRA, height=56, padx=20)
        barra.pack(fill="x")
        barra.pack_propagate(False)
        self._img_logo = tema_janela.imagem_cabecalho(self, 30)
        if self._img_logo is not None:
            tk.Label(barra, image=self._img_logo, bg=COR_BARRA).pack(side="left", padx=(0, 10))
        tk.Label(barra, text=tema_janela.NOME_APP, fg=COR_DESTAQUE, bg=COR_BARRA, font=f["marca"]).pack(side="left")
        tk.Label(barra, text="LAUNCHER", fg=COR_SUAVE, bg=COR_BOTAO, font=f["selo"], padx=8, pady=2).pack(side="left", padx=(12, 0))
        self.lbl_versao = tk.Label(barra, text="", fg=COR_SUAVE, bg=COR_BARRA, font=f["mono"])
        self.lbl_versao.pack(side="right")
        linha = tk.Canvas(self, height=1, bg=COR_FUNDO, bd=0, highlightthickness=0)
        linha.pack(fill="x")
        linha.bind("<Configure>", lambda e: tema_janela.degrade_tk(linha, e.width))

        corpo = tk.Frame(self, bg=COR_FUNDO, padx=16, pady=12)
        corpo.pack(fill="both", expand=True)
        cartao = tk.Frame(corpo, bg=COR_CARTAO, padx=14, pady=10)
        cartao.pack(fill="x")
        self.luzes, self.rotulos = {}, {}
        for etapa in inicio["etapas"]:
            lin = tk.Frame(cartao, bg=COR_CARTAO)
            lin.pack(fill="x", pady=3)
            self.luzes[etapa["id"]] = tk.Label(lin, text="●", fg=COR_APAGADO, bg=COR_CARTAO, font=f["luz"])
            self.luzes[etapa["id"]].pack(side="left", anchor="n")
            tk.Label(lin, text=etapa["nome"], fg=COR_DESTAQUE, bg=COR_CARTAO, font=f["cartao"], width=13,
                     anchor="w").pack(side="left", anchor="n", padx=(6, 0))
            self.rotulos[etapa["id"]] = tk.Label(lin, text="Aguarde...", fg=COR_SUAVE, bg=COR_CARTAO, font=f["suave"],
                                                 anchor="w", justify="left", wraplength=380)
            self.rotulos[etapa["id"]].pack(side="left", fill="x", expand=True)

        self.botoes = tk.Frame(corpo, bg=COR_FUNDO)
        self.btn_tentar = self._botao(self.botoes, "Tentar de novo", self.c.tentar_de_novo, destaque=True)
        self.btn_tentar.pack(side="left")
        self.btn_abrir = self._botao(self.botoes, "Abrir mesmo assim", self.c.abrir_mesmo_assim)
        self.btn_abrir.pack(side="left", padx=(6, 0))
        self._botao(self.botoes, "Fechar", self.destroy).pack(side="right")
        self._botao(self.botoes, "Pasta de logs", self.c.abrir_pasta_logs).pack(side="right", padx=(0, 6))
        self._botoes_visiveis = False
        self.txt = tk.Text(corpo, height=8, bg=COR_CAMPO, fg=COR_SUAVE, font=f["mono"], bd=0, padx=8, pady=4,
                           wrap="word", highlightthickness=0)
        self.txt.configure(state="disabled")
        self._txt_visivel = False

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

    def tratar(self, d):
        """Mostra na janela um evento do ControladorLauncher (só na thread do Tk)."""
        tipo = d.get("tipo")
        if tipo == "etapa":
            cor = CORES_ESTADO.get(d["estado"], COR_SUAVE)
            self.luzes[d["etapa"]].configure(fg=cor)
            self.rotulos[d["etapa"]].configure(text=d["texto"], fg=COR_SUAVE if d["estado"] == "andamento" else cor)
        elif tipo == "versao":
            self.lbl_versao.configure(text=d["texto"])
        elif tipo == "mensagem":
            self._mostrar(d["texto"])
        elif tipo == "botoes":
            if d["visivel"] and not self._botoes_visiveis:
                self.botoes.pack(fill="x", pady=(10, 0))
            elif not d["visivel"] and self._botoes_visiveis:
                self.botoes.pack_forget()
            self._botoes_visiveis = d["visivel"]
            self.btn_abrir.configure(state="normal" if d.get("abrir") else "disabled")
        elif tipo == "fechar":
            self.destroy()

    def _mostrar(self, texto):
        if not self._txt_visivel:
            self.txt.pack(fill="both", expand=True, pady=(10, 0))
            self._txt_visivel = True
        self.txt.configure(state="normal")
        self.txt.insert("end", str(texto).rstrip() + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")


# ---------------------------------------------------------------- abrir

def abrir_web():
    """Janela do launcher no visual novo (launcher_web.py, pywebview). Levanta exceção se não der."""
    import launcher_web
    launcher_web.iniciar()


def abrir_tk():
    """Janela Tkinter do launcher (a reserva; a 1ª vez, antes do pip, é ela)."""
    if tk is None:
        print("O Tkinter não está instalado neste Python.")
        sys.exit(1)
    LauncherTk().mainloop()


def info_instalador():
    """Usado pelo instalar.ps1: o pythonw para o atalho e se o pywin32/pywebview carregam."""
    resultado = {"pythonw": python_janela(), "pywin32": False, "pywebview": False}
    try:
        import corel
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


def main(argv=None, abrir_web=abrir_web, abrir_tk=abrir_tk, sem_web=None):
    """Abre a janela do launcher: a web (pywebview) ou, se ela faltar ou falhar, a Tkinter.
    Devolve 'web', 'tk' ou 'info' (--info-instalador)."""
    argv = sys.argv[1:] if argv is None else argv
    ARGV[:] = list(argv)
    if FLAG_ATUALIZAR_DEPOIS in argv:       # processo à parte, sem janela
        atualizar_em_segundo_plano()
        return "atualizacao"
    if "--info-instalador" in argv:
        # resposta em JSON só com ASCII, para o PowerShell ler sem problema de acentos
        print(json.dumps(info_instalador(), ensure_ascii=True))
        return "info"
    sem_web = sem_web or motivo_sem_web
    reg.instalar_ganchos("launcher")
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
            reg.gravar_log("launcher", "Janela web indisponível: " + problema[0],
                           "O launcher abriu a janela Tkinter (reserva).\n\n" + problema[1])
    abrir_tk()
    return "tk"


if __name__ == "__main__":
    main()
