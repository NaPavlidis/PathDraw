"""Registro de erros do Trace-Draw (usado pela janela e pelo launcher).

- Grava cada erro em logs/erro-AAAAMMDD-HHMMSS.log, com a versão (commit), o
  sistema e o traceback. A pasta logs/ está no .gitignore (fica só no PC).
- Higieniza o texto antes de gravar: caminhos do PC viram
  <CAMINHO>/<nome-do-arquivo>, nomes de usuário viram <USUARIO>, e-mails
  viram <EMAIL>, tokens viram <TOKEN> e os nomes dos tamanhos salvos no
  config.local.json viram <CONFIG>.
- git(): roda o git sem janela de cmd e sem perguntar senha no terminal (o
  Git Credential Manager ainda pode mostrar a janela de login dele).

Não usa Tkinter nem COM, para poder ser testado sem janela.
"""
import datetime
import getpass
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import traceback

PASTA_PROJETO = os.path.dirname(os.path.abspath(__file__))
PASTA_LOGS = os.path.join(PASTA_PROJETO, "logs")
ARQUIVO_CONFIG_LOCAL = "config.local.json"

# Sem pergunta de senha no terminal (não há terminal: a janela roda sem console)
_SEM_PERGUNTA = {"GIT_TERMINAL_PROMPT": "0"}

CREATE_NO_WINDOW = 0x08000000      # processo de console sem janela de console (Windows)
SW_HIDE = 0


def opcoes_sem_janela(esconder=True, sistema=None, modulo=None):
    """Argumentos do subprocess para não abrir a janela preta do cmd no Windows:
    creationflags=CREATE_NO_WINDOW e, com esconder=True, startupinfo com SW_HIDE.
    Fora do Windows, {}."""
    sistema = os.name if sistema is None else sistema
    modulo = modulo or subprocess
    if sistema != "nt":
        return {}
    opcoes = {"creationflags": getattr(modulo, "CREATE_NO_WINDOW", CREATE_NO_WINDOW)}
    if esconder:
        try:
            info = modulo.STARTUPINFO()
            info.dwFlags |= getattr(modulo, "STARTF_USESHOWWINDOW", 1)
            info.wShowWindow = SW_HIDE
            opcoes["startupinfo"] = info
        except (AttributeError, TypeError):
            pass
    return opcoes


# ---------------------------------------------------------------- git

def tem_git():
    return shutil.which("git") is not None


def git(pasta, *args, entrada=None, timeout=60):
    """Roda git na pasta. Devolve (código, stdout, stderr) em texto."""
    env = os.environ.copy()
    env.update(_SEM_PERGUNTA)
    try:
        r = subprocess.run(["git", "-C", pasta] + list(args), input=entrada, capture_output=True,
                           timeout=timeout, env=env, stdin=None if entrada is not None else subprocess.DEVNULL,
                           **opcoes_sem_janela())
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return 1, "", str(e)
    return (r.returncode, r.stdout.decode("utf-8", "replace").strip(),
            r.stderr.decode("utf-8", "replace").strip())


def eh_clone_git(pasta=PASTA_PROJETO):
    """True se o git está instalado e a pasta é a raiz de um clone."""
    if not tem_git():
        return False
    codigo, raiz, _ = git(pasta, "rev-parse", "--show-toplevel")
    if codigo != 0 or not raiz:
        return False
    try:
        return os.path.samefile(raiz, pasta)
    except OSError:
        return os.path.normcase(os.path.abspath(raiz)) == os.path.normcase(os.path.abspath(pasta))


# ---------------------------------------------------------------- versão

def versao_atual(pasta=PASTA_PROJETO):
    """Versão instalada: {'sha', 'curto', 'data', 'fonte'} (fonte: git ou desconhecida)."""
    if eh_clone_git(pasta):
        codigo, saida, _ = git(pasta, "log", "-1", "--format=%H%x09%cs")
        if codigo == 0 and "\t" in saida:
            sha, data = saida.split("\t", 1)
            return {"sha": sha, "curto": sha[:7], "data": data, "fonte": "git"}
    return {"sha": "", "curto": "desconhecida", "data": "", "fonte": "desconhecida"}


def texto_versao(v):
    return f"{v['curto']} ({v['data']})" if v.get("data") else v["curto"]


# ---------------------------------------------------------------- higienização

# Caminho com letra de unidade (C:\..., F:/..., e C:\\... dentro de repr). Vai até aspas, fim de
# linha ou o começo de outro caminho; espaços entram, porque pastas do Windows têm espaço.
_RE_UNIDADE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:(?:\\|/)(?:(?![A-Za-z]:[\\/])[^\r\n\"'<>|*?])*")
# Caminho de rede \\servidor\pasta\...
_RE_UNC = re.compile(r"\\{2,4}[A-Za-z0-9._$-]+\\{1,2}[^\r\n\"'<>|*?]*")
# Caminhos de usuário em Linux/macOS (sem espaço)
_RE_UNIX = re.compile(r"(?<![\w.:/>])/(?:home|Users|root|mnt|media|tmp|var|opt|srv)(?:/[^\s\"'<>|:]*)?")
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_RE_TOKEN = re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")
_RE_URL_CREDENCIAL = re.compile(r"(https?://)[^/\s:@]+(?::[^/\s@]*)?@")


def _nome_final(caminho):
    sobra = caminho[len(caminho.rstrip()):]      # espaço depois do caminho volta para o texto
    partes = [p for p in re.split(r"[\\/]+", caminho.rstrip()) if p.strip()]
    if len(partes) <= 1:          # só a unidade ("C:") ou nada
        return "<CAMINHO>" + sobra
    return "<CAMINHO>/" + partes[-1].strip() + sobra


def _textos(valor, saida):
    if isinstance(valor, str):
        if len(valor.strip()) >= 3:
            saida.append(valor)
    elif isinstance(valor, dict):
        for v in valor.values():
            _textos(v, saida)
    elif isinstance(valor, list):
        for v in valor:
            _textos(v, saida)


# textos do config que não identificam ninguém (ids e valores fixos)
_TEXTOS_LIVRES = {"pagina", "digitado"}


def _valores_config(pasta):
    """Textos livres do config.local.json (ex.: os nomes dos tamanhos salvos)."""
    try:
        with open(os.path.join(pasta, ARQUIVO_CONFIG_LOCAL), "r", encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        return []
    valores = []
    _textos(dados, valores)
    return sorted({v for v in valores if v not in _TEXTOS_LIVRES and not v.startswith(("pre:", "pers:"))})


def _nomes_usuario():
    nomes = set()
    for var in ("USERNAME", "USER", "LOGNAME", "COMPUTERNAME", "USERDOMAIN"):
        valor = os.environ.get(var)
        if valor:
            nomes.add(valor)
    try:
        nomes.add(getpass.getuser())
    except Exception:
        pass
    casa = os.path.basename(os.path.expanduser("~").rstrip("\\/"))
    if casa:
        nomes.add(casa)
    return sorted((n for n in nomes if len(n) >= 3), key=len, reverse=True)


def higienizar(texto, pasta=PASTA_PROJETO, valores_config=None, nomes_usuario=None):
    """Tira do texto tudo o que identifica o PC: caminhos, usuário, e-mail, tokens e config."""
    if texto is None:
        return ""
    texto = str(texto)
    if valores_config is None:
        valores_config = _valores_config(pasta)
    if nomes_usuario is None:
        nomes_usuario = _nomes_usuario()

    texto = _RE_TOKEN.sub("<TOKEN>", texto)
    texto = _RE_URL_CREDENCIAL.sub(r"\1", texto)
    texto = _RE_UNIDADE.sub(lambda m: _nome_final(m.group(0)), texto)
    texto = _RE_UNC.sub(lambda m: _nome_final(m.group(0)), texto)
    texto = _RE_UNIX.sub(lambda m: _nome_final(m.group(0)), texto)
    texto = _RE_EMAIL.sub("<EMAIL>", texto)
    for valor in sorted(valores_config, key=len, reverse=True):
        texto = re.sub(re.escape(valor), "<CONFIG>", texto, flags=re.IGNORECASE)
    for nome in nomes_usuario:
        texto = re.sub(r"(?<![A-Za-z0-9])" + re.escape(nome) + r"(?![A-Za-z0-9])", "<USUARIO>",
                       texto, flags=re.IGNORECASE)
    return texto


# ---------------------------------------------------------------- gravar

def descricao_sistema():
    return (f"{platform.system()} {platform.release()} ({platform.version()}), "
            f"Python {platform.python_version()}")


def _nome_livre(pasta_logs, agora, prefixo="erro-"):
    base = prefixo + agora.strftime("%Y%m%d-%H%M%S")
    nome = base + ".log"
    n = 2
    while os.path.exists(os.path.join(pasta_logs, nome)):
        nome = f"{base}-{n}.log"
        n += 1
    return nome


def gravar_log(origem, resumo, detalhes="", pasta=PASTA_PROJETO, pasta_logs=None, agora=None):
    """Grava um log higienizado e devolve o caminho do arquivo (ou None se não conseguir)."""
    pasta_logs = pasta_logs or os.path.join(pasta, "logs")
    agora = agora or datetime.datetime.now()
    try:
        versao = texto_versao(versao_atual(pasta))
    except Exception:
        versao = "desconhecida"
    texto = (
        "Trace-Draw - registro de erro\n"
        f"Data: {agora.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"Origem: {origem}\n"
        f"Versão: {versao}\n"
        f"Sistema: {descricao_sistema()}\n"
        f"Resumo: {resumo}\n"
        "\n"
        f"{detalhes}\n"
    )
    texto = higienizar(texto, pasta)
    try:
        os.makedirs(pasta_logs, exist_ok=True)
        caminho = os.path.join(pasta_logs, _nome_livre(pasta_logs, agora))
        with open(caminho, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto)
        return caminho
    except OSError:
        return None


def gravar_excecao(origem, tipo, valor, tb, pasta=PASTA_PROJETO):
    detalhes = "".join(traceback.format_exception(tipo, valor, tb))
    return gravar_log(origem, f"{tipo.__name__}: {valor}", detalhes, pasta)


def instalar_ganchos(origem, pasta=PASTA_PROJETO):
    """Grava em log toda exceção não tratada (thread principal e outras threads)."""
    anterior = sys.excepthook

    def gancho(tipo, valor, tb):
        if not issubclass(tipo, KeyboardInterrupt):
            gravar_excecao(origem, tipo, valor, tb, pasta)
        anterior(tipo, valor, tb)

    sys.excepthook = gancho

    anterior_thread = threading.excepthook

    def gancho_thread(args):
        if args.exc_type is not SystemExit:
            gravar_excecao(f"{origem} (thread {getattr(args.thread, 'name', '?')})",
                           args.exc_type, args.exc_value, args.exc_traceback, pasta)
        anterior_thread(args)

    threading.excepthook = gancho_thread


def gancho_tk(origem, pasta=PASTA_PROJETO):
    """Função para Tk.report_callback_exception (erros dentro de botões e eventos)."""
    def relatar(tipo, valor, tb):
        gravar_excecao(origem, tipo, valor, tb, pasta)
        traceback.print_exception(tipo, valor, tb)
    return relatar


def logs_locais(pasta_logs=PASTA_LOGS):
    try:
        return sorted(n for n in os.listdir(pasta_logs) if n.startswith("erro-") and n.endswith(".log"))
    except OSError:
        return []
