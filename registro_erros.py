"""Registro de erros do PathDraw (usado pela janela e pelo launcher).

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
ARQUIVO_VERSAO = ".versao"          # gravado pelo launcher quando atualiza sem git (zip)
ARQUIVO_ENVIADOS = ".enviados"      # dentro de logs/: nomes dos logs já enviados
RAMO_LOGS = "logs"

# Configuração: o programa e o launcher leem e gravam só o config.local.json (no .gitignore, nunca
# vai para o GitHub). Os outros dois nomes existem para o mesmo fluxo de atualização do PathToMesh
# (migração de um config.json antigo e modelo versionado); o PathDraw não tem nenhum dos dois, e
# então o config.local.json nasce do próprio programa, ao salvar os tamanhos e opções.
ARQUIVO_CONFIG_LOCAL = "config.local.json"
ARQUIVO_CONFIG_BASE = "config.json"
ARQUIVO_CONFIG_EXEMPLO = "config.exemplo.json"

# Identidade neutra para os commits de log (não expõe o nome nem o e-mail do usuário)
_AUTOR_LOGS = {
    "GIT_AUTHOR_NAME": "Launcher PathDraw",
    "GIT_AUTHOR_EMAIL": "launcher@pathdraw.invalid",
    "GIT_COMMITTER_NAME": "Launcher PathDraw",
    "GIT_COMMITTER_EMAIL": "launcher@pathdraw.invalid",
}

# Sem pergunta de senha no terminal (não há terminal: a janela roda sem console). O Git Credential
# Manager ainda pode abrir a janela de login dele: o repositório é privado e é ele que guarda o login.
_SEM_PERGUNTA = {"GIT_TERMINAL_PROMPT": "0"}
# Só no envio dos logs (tarefa de fundo, sem ninguém esperando): sem janela de login, o push só falha
_SEM_LOGIN = {"GCM_INTERACTIVE": "never"}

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


def git(pasta, *args, entrada=None, env_extra=None, timeout=60):
    """Roda git na pasta. Devolve (código, stdout, stderr) em texto."""
    env = os.environ.copy()
    env.update(_SEM_PERGUNTA)
    if env_extra:
        env.update(env_extra)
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
    """Versão instalada: {'sha', 'curto', 'data', 'fonte'} (fonte: git, zip ou desconhecida)."""
    if eh_clone_git(pasta):
        codigo, saida, _ = git(pasta, "log", "-1", "--format=%H%x09%cs")
        if codigo == 0 and "\t" in saida:
            sha, data = saida.split("\t", 1)
            return {"sha": sha, "curto": sha[:7], "data": data, "fonte": "git"}
    try:
        with open(os.path.join(pasta, ARQUIVO_VERSAO), "r", encoding="utf-8") as f:
            dados = json.load(f)
        sha = str(dados.get("sha", ""))
        if re.fullmatch(r"[0-9a-f]{7,40}", sha):
            return {"sha": sha, "curto": sha[:7], "data": str(dados.get("data", "")), "fonte": "zip"}
    except (OSError, ValueError, AttributeError):
        pass
    return {"sha": "", "curto": "desconhecida", "data": "", "fonte": "desconhecida"}


def texto_versao(v):
    return f"{v['curto']} ({v['data']})" if v.get("data") else v["curto"]


# ---------------------------------------------------------------- configuração

def caminho_config_local(pasta=PASTA_PROJETO):
    return os.path.join(pasta, ARQUIVO_CONFIG_LOCAL)


def origem_config(pasta=PASTA_PROJETO):
    """De onde o config.local.json nasce: o config.json antigo (valores do usuário), se existir;
    senão o config.exemplo.json. None se nenhum dos dois existir (é o caso do PathDraw)."""
    for nome in (ARQUIVO_CONFIG_BASE, ARQUIVO_CONFIG_EXEMPLO):
        caminho = os.path.join(pasta, nome)
        if os.path.isfile(caminho):
            return caminho
    return None


def garantir_config_local(pasta=PASTA_PROJETO):
    """Cria o config.local.json, se ainda não existir, copiando o config.json antigo (se houver)
    ou o config.exemplo.json. Nunca sobrescreve. Sem nenhum dos dois, não cria nada.

    Devolve (caminho do config.local.json, True se acabou de ser criado).
    """
    local = caminho_config_local(pasta)
    if os.path.exists(local):
        return local, False
    base = origem_config(pasta)
    if base is None:
        return local, False
    with open(base, "rb") as f:
        conteudo = f.read()
    try:
        with open(local, "xb") as f:      # "x": se outro processo criou antes, não sobrescreve
            f.write(conteudo)
    except FileExistsError:
        return local, False
    return local, True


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
        "PathDraw - registro de erro\n"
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


# ---------------------------------------------------------------- enviar
# Envia os logs novos para a branch 'logs' do GitHub (nunca a main), sem mexer na branch de
# trabalho, no índice nem nos arquivos do usuário: monta o commit com os comandos internos do git
# (hash-object, mktree, commit-tree) e faz push direto para refs/heads/logs.

IDADE_TEMPO_ABANDONADO_S = 600     # tempo-*.log sem RESUMO só sobe depois de tanto tempo parado


# Rótulos de chamadas COM que o programa conhece; o que vem depois deles pode ter nome de objeto/cliente
_PREFIXOS_COM = sorted((
    "Duplicate (base) pilha", "Duplicate (cópia p/ página nova)", "Duplicate (cópia da peça)", "Duplicate pilha",
    "ConvertToBitmapEx pilha", "AddToPowerClip (2ª tentativa) pilha", "AddToPowerClip pilha",
    "mover/girar pelo contorno", "mover/girar peça", "AddPagesEx", "ler curvas/nós", "cores_para_cmyk",
    "ExportEx (prepara o filtro)", "Finish (grava o SVG)",
    "MCP ler a seleção", "MCP aplicar o encaixe",          # motor TraceDraw (um run_script por etapa)
    "MCP ler a página", "MCP copiar para página nova", "MCP criar a base", "MCP pintar", "MCP export SVG",
    "MCP export (paradas)",                                # base e SVG no TraceDraw
    "MCP document_info", "MCP selecionar", "MCP trocar a base", "MCP undo",    # Trocar base
    "MCP desagrupar", "MCP salvar o CDR",
), key=len, reverse=True)
_RE_SOBRA_SEGURA = re.compile(r"^\s*(\d+)?(?:\s*\((\d+ (?:dpi|página\(s\)))\))?\s*$")
_RE_LINHA_TEMPO = re.compile(r"^(?P<cab>\S+\s+\+\s*[\d.]+(?: min [\d.]+)? ?(?:ms|s)?\s+)(?P<tipo>\S+)(?P<sp>\s+)(?P<txt>.*)$")
_RE_ENTRE_ASPAS = re.compile(r"'[^']*'|\"[^\"]*\"")


def _rotulo_com_seguro(rotulo):
    """Rótulo de chamada COM sem nomes: só prefixo conhecido + números; o resto vira <OBJ>."""
    for pref in _PREFIXOS_COM:
        if rotulo.startswith(pref):
            sobra = rotulo[len(pref):]
            m = _RE_SOBRA_SEGURA.match(sobra)
            if m:
                return pref + sobra.rstrip()
            return pref + " <OBJ>"
    primeira = rotulo.split(" ", 1)[0]
    return primeira + (" <OBJ>" if primeira != rotulo else "")


def _linha_tempo_segura(linha):
    """Higieniza UMA linha do log de tempo: nomes de arquivo/objeto viram contagens/<OBJ>."""
    m = _RE_LINHA_TEMPO.match(linha)
    if not m:
        return None                     # linha que não é do formato do log: descarta
    cab, tipo, sp, txt = m.group("cab"), m.group("tipo"), m.group("sp"), m.group("txt")
    if tipo == "COM" and ": " in txt:
        rotulo, dur = txt.rsplit(": ", 1)
        txt = _rotulo_com_seguro(rotulo) + ": " + dur
    elif tipo == "LENTO" and txt.startswith("COM ") and ": " in txt:
        rotulo, dur = txt.rsplit(": ", 1)
        txt = "COM " + _rotulo_com_seguro(rotulo[4:]) + ": " + dur
    elif tipo == "BATIMENTO":
        e = re.search(r"etapa '([^']*)' há ([^·]+)", txt)
        txt = "♥ etapa '%s' há %s" % (e.group(1), e.group(2).strip()) if e else "♥"
    elif tipo == "EXCEÇÃO":
        txt = txt.split(":", 1)[0]
    elif tipo == "INFO":
        txt = _RE_ENTRE_ASPAS.sub("<TXT>", txt)
    elif tipo in ("OBJETO", "FIM", "INÍCIO"):
        # rótulos de objeto/etapa são fixos no código; só tira o que sobrar entre aspas
        txt = _RE_ENTRE_ASPAS.sub("<TXT>", txt)
    return cab + tipo + sp + txt


def higienizar_tempo(texto, pasta=PASTA_PROJETO):
    """Higieniza um log de tempo inteiro antes de ir para o servidor (sem caminhos, usuário nem nomes)."""
    saida = ["PathDraw - log de tempo (higienizado)"]
    for linha in str(texto or "").splitlines():
        seg = _linha_tempo_segura(linha.rstrip())
        if seg is not None:
            saida.append(higienizar(seg, pasta))
    return "\n".join(saida) + "\n"


def _tempo_pronto(caminho, agora=None):
    """tempo-*.log só sobe quando a execução acabou (tem RESUMO no fim) ou está parado há muito tempo."""
    try:
        idade = (agora if agora is not None else datetime.datetime.now().timestamp()) - os.path.getmtime(caminho)
        if idade >= IDADE_TEMPO_ABANDONADO_S:
            return True
        with open(caminho, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4096))
            return b"RESUMO" in f.read()
    except OSError:
        return False


def logs_locais(pasta_logs=PASTA_LOGS):
    try:
        return sorted(n for n in os.listdir(pasta_logs)
                      if n.endswith(".log") and n.startswith(("erro-", "tempo-")))
    except OSError:
        return []


def _ja_enviados(pasta_logs):
    try:
        with open(os.path.join(pasta_logs, ARQUIVO_ENVIADOS), "r", encoding="utf-8") as f:
            return {linha.strip() for linha in f if linha.strip()}
    except OSError:
        return set()


def logs_pendentes(pasta_logs=PASTA_LOGS):
    enviados = _ja_enviados(pasta_logs)
    return [n for n in logs_locais(pasta_logs) if n not in enviados
            and (n.startswith("erro-") or _tempo_pronto(os.path.join(pasta_logs, n)))]


def _marcar_enviados(pasta_logs, nomes):
    with open(os.path.join(pasta_logs, ARQUIVO_ENVIADOS), "a", encoding="utf-8") as f:
        for n in nomes:
            f.write(n + "\n")


def _ler_arvore(pasta, ref):
    """Entradas de uma árvore: lista de (modo, tipo, sha, nome)."""
    codigo, saida, erro = git(pasta, "ls-tree", "-z", ref)
    if codigo != 0:
        raise RuntimeError(erro or "git ls-tree falhou")
    entradas = []
    for item in saida.split("\0"):
        if not item.strip():
            continue
        cabeca, nome = item.split("\t", 1)
        modo, tipo, sha = cabeca.split()
        entradas.append((modo, tipo, sha, nome))
    return entradas


def _criar_arvore(pasta, entradas):
    entrada = "".join(f"{m} {t} {s}\t{n}\0" for m, t, s, n in entradas).encode("utf-8")
    codigo, sha, erro = git(pasta, "mktree", "-z", entrada=entrada)
    if codigo != 0:
        raise RuntimeError(erro or "git mktree falhou")
    return sha


def _criar_blob(pasta, conteudo_bytes):
    codigo, sha, erro = git(pasta, "hash-object", "-w", "--stdin", entrada=conteudo_bytes)
    if codigo != 0:
        raise RuntimeError(erro or "git hash-object falhou")
    return sha


_LEIAME_LOGS = (
    "# Logs de erro e de tempo\n\n"
    "Branch só com os logs (`erro-*.log` e `tempo-*.log`) enviados pelo PathDraw (pasta `logs/`).\n"
    "Os logs são higienizados (sem caminhos do PC, nomes de usuário nem a configuração).\n"
    "Não faça merge desta branch na main.\n"
)


_TRAVA_ENVIO = threading.Lock()


def enviar_em_segundo_plano(pasta=PASTA_PROJETO, funcao=None):
    """Envio silencioso (o programa chama depois de gravar um log de erro): roda enviar_logs - a
    MESMA função que o launcher usa - numa thread de fundo, sem travar a tela e sem pedir login
    (sem credencial o push falha em silêncio e o log fica para o próximo envio). Um envio de cada
    vez: se já há um em andamento, não faz nada (o log novo vai junto no próximo).
    Devolve a thread (ou None se já havia envio em andamento)."""
    if not _TRAVA_ENVIO.acquire(blocking=False):
        return None

    def rodar():
        try:
            (funcao or enviar_logs)(pasta)
        except Exception:
            pass
        finally:
            _TRAVA_ENVIO.release()

    t = threading.Thread(target=rodar, name="envio-logs", daemon=True)
    try:
        t.start()
    except RuntimeError:
        _TRAVA_ENVIO.release()
        return None
    return t


def enviar_logs(pasta=PASTA_PROJETO, remoto="origin", ramo=RAMO_LOGS):
    """Envia os logs pendentes para a branch de logs. Devolve (enviados, erro)."""
    pasta_logs = os.path.join(pasta, "logs")
    pendentes = logs_pendentes(pasta_logs)
    if not pendentes:
        return [], None
    if not eh_clone_git(pasta):
        return [], "sem git (ou a pasta não é um clone do repositório)"
    codigo, _, _ = git(pasta, "remote", "get-url", remoto)
    if codigo != 0:
        return [], f"o clone não tem o remoto '{remoto}'"

    try:
        for tentativa in range(2):
            codigo, saida, erro = git(pasta, "ls-remote", "--heads", remoto, ramo, env_extra=_SEM_LOGIN, timeout=60)
            if codigo != 0:
                return [], "não deu para falar com o GitHub: " + higienizar(erro, pasta)
            pai = None
            if saida.strip():
                codigo, _, erro = git(pasta, "fetch", "-q", "--no-tags", remoto, f"refs/heads/{ramo}",
                                      env_extra=_SEM_LOGIN, timeout=120)
                if codigo != 0:
                    return [], "não deu para baixar a branch de logs: " + higienizar(erro, pasta)
                _, pai, _ = git(pasta, "rev-parse", "FETCH_HEAD")

            raiz = _ler_arvore(pasta, pai) if pai else []
            entradas_logs = []
            for modo, tipo, sha, nome in raiz:
                if nome == "logs" and tipo == "tree":
                    entradas_logs = _ler_arvore(pasta, sha)
            nomes_remotos = {e[3] for e in entradas_logs}

            enviados = []
            for nome in pendentes:
                with open(os.path.join(pasta_logs, nome), "r", encoding="utf-8", errors="replace") as f:
                    bruto = f.read()
                # higieniza de novo, por segurança; o log de tempo ainda troca nomes por <OBJ>/contagens
                conteudo = higienizar_tempo(bruto, pasta) if nome.startswith("tempo-") else higienizar(bruto, pasta)
                destino, n = nome, 2
                while destino in nomes_remotos:
                    destino = nome[:-4] + f"-{n}.log"
                    n += 1
                nomes_remotos.add(destino)
                blob = _criar_blob(pasta, conteudo.encode("utf-8"))
                entradas_logs.append(("100644", "blob", blob, destino))
                enviados.append(nome)

            arvore_logs = _criar_arvore(pasta, entradas_logs)
            nova_raiz = [e for e in raiz if e[3] != "logs"]
            nova_raiz.append(("040000", "tree", arvore_logs, "logs"))
            if not any(e[3] == "README.md" for e in nova_raiz):
                nova_raiz.append(("100644", "blob", _criar_blob(pasta, _LEIAME_LOGS.encode("utf-8")), "README.md"))
            arvore = _criar_arvore(pasta, nova_raiz)

            args = ["commit-tree", arvore, "-m", f"Logs (erro/tempo): {len(enviados)} novo(s)"]
            if pai:
                args += ["-p", pai]
            codigo, commit, erro = git(pasta, *args, env_extra=_AUTOR_LOGS)
            if codigo != 0:
                return [], "não deu para montar o commit de logs: " + higienizar(erro, pasta)

            codigo, _, erro = git(pasta, "push", "-q", "--no-verify", remoto, f"{commit}:refs/heads/{ramo}",
                                  env_extra=_SEM_LOGIN, timeout=180)
            if codigo == 0:
                _marcar_enviados(pasta_logs, enviados)
                return enviados, None
            if tentativa == 0 and ("rejected" in erro or "fetch first" in erro or "non-fast-forward" in erro):
                continue        # alguém enviou logs ao mesmo tempo: tenta de novo por cima
            return [], "o GitHub recusou o envio (sem credencial ou sem permissão): " + higienizar(erro, pasta)
        return [], "o GitHub recusou o envio"
    except (OSError, RuntimeError, ValueError) as e:
        return [], "erro ao preparar o envio: " + higienizar(str(e), pasta)
