"""Launcher do PathDraw (Windows). Os atalhos do instalador abrem este launcher.

Ao abrir:
  1. procura atualização no GitHub (git, se a pasta for um clone; senão a API e o zip da main);
  2. instala as dependências (pip: primeiro o requirements-base.txt, com o pywin32, depois o
     requirements.txt, que acrescenta o pywebview e o shapely; se só esses extras falharem, avisa e
     o programa abre na janela clássica e/ou encaixando por retângulo; por fim o
     requirements-opcional.txt, se existir: se ele falhar, só grava o log e segue);
  3. confere se o CorelDRAW está instalado e se o pywin32 (a ponte com ele) carrega;
  4. envia os logs de erro novos para a branch 'logs' (se houver git com credencial).
Se uma atualização ("Atualizar agora") mudar arquivos do próprio launcher (ARQUIVOS_LAUNCHER: o
código, o tema, as telas e os ícones), ele mostra "Atualizado, reiniciando…" por ~1 s, abre uma
nova instância (mesmo Python, mesmos argumentos, sem janela de cmd) e fecha esta. A nova recebe
--reiniciado=<sha>: no máximo 1 reinício por atualização.
Depois é só clicar em "Abrir o app": o programa (pathdraw_app.py) abre como um processo
independente e o launcher se fecha sozinho. Se ele não abrir, o launcher fica aberto, mostra o erro
e grava o log. O launcher NÃO abre o programa sozinho. O TraceDraw, se estiver instalado e fechado, abre
junto com o launcher (uma vez; opção no cartão: tracedraw_abrir.py). O CorelDRAW nunca é aberto daqui.

O repositório é PRIVADO: o git usa o login que o Git Credential Manager guardou na instalação. O
download por zip (API do GitHub) só serve para repositório público; aqui, sem login, ele recebe
404 e o launcher avisa que é preciso a pasta ser um clone git (instalar.bat).

Janela: o visual novo (launcher_web.py, pywebview, o mesmo estilo do programa); se o pywebview não
estiver instalado (a 1ª vez: é o próprio launcher que o instala) ou a janela web falhar, a janela
Tkinter daqui, com as mesmas funções. Com --tk, abre direto a Tkinter.

A lógica fica em funções sem Tkinter, para poder ser testada sem janela.
"""
import io
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile

import registro_erros as reg
import tema_janela
import tracedraw_abrir
from tema_janela import TEMA

try:
    import tkinter as tk
    from tkinter import messagebox
except ImportError:     # permite importar a lógica sem Tkinter (testes)
    tk = None
    messagebox = None

PASTA = reg.PASTA_PROJETO
# Repositório renomeado (nome antigo -> PathDraw): o GitHub redireciona o nome antigo
# (clones antigos, com o origin no endereço antigo, continuam atualizando)
REPO = "NaPavlidis/PathDraw"
RAMO = "main"
URL_REPO = f"https://github.com/{REPO}.git"
URL_API_COMMIT = f"https://api.github.com/repos/{REPO}/commits/{RAMO}"
URL_ZIP = "https://codeload.github.com/" + REPO + "/zip/{sha}"
ARQUIVO_PROGRAMA = "pathdraw_app.py"

# Configuração do usuário (no .gitignore), config.json antigo (só para a migração; o PathDraw
# não tem), modelo versionado (idem) e cópia de segurança do config.json antigo
CONFIG_LOCAL = reg.ARQUIVO_CONFIG_LOCAL
CONFIG_BASE = reg.ARQUIVO_CONFIG_BASE
CONFIG_EXEMPLO = reg.ARQUIVO_CONFIG_EXEMPLO
CONFIG_BACKUP = "config.json.bak"
# Na atualização pelo zip estes nunca são sobrescritos (o zip da main não tem o config.json)
PRESERVAR = {CONFIG_BASE}
IGNORAR_NO_ZIP = {".git", "logs", ".venv", "venv", "__pycache__", reg.ARQUIVO_VERSAO,
                  CONFIG_LOCAL, CONFIG_BACKUP}

# Mesma paleta do programa (tema_janela.TEMA, a mesma do ui_web/tema.css)
COR_FUNDO = TEMA['fundo']
COR_BARRA = TEMA['barra']
COR_CARTAO = TEMA['superficie_opaca']   # meio-termo entre a superfície e a barra
COR_CAMPO = TEMA['campo']
COR_BOTAO = TEMA['elevado']
COR_BOTAO_HOVER = TEMA['elevado_hover']
COR_DESTAQUE = TEMA['destaque']
COR_SOBRE_DESTAQUE = TEMA['sobre_destaque']
COR_TITULO = TEMA['marca']
COR_SOBRE_TITULO = TEMA['sobre_marca']
COR_OK = TEMA['sucesso']
COR_AVISO = TEMA['aviso']
COR_TEXTO = TEMA['texto']
COR_SUAVE = TEMA['texto_suave']
COR_APAGADO = TEMA['texto_apagado']


def misturar(cor_a, cor_b, t):
    """Cor entre cor_a (t=0) e cor_b (t=1), em '#RRGGBB' (para o degradê embaixo do cabeçalho)."""
    t = max(0.0, min(1.0, float(t)))
    a = [int(cor_a.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(cor_b.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


# ---------------------------------------------------------------- versões

def comparar_shas(local, remoto):
    """Compara o commit instalado com o da main. 'atualizado', 'disponivel' ou 'erro'."""
    remoto = (remoto or "").strip().lower()
    local = (local or "").strip().lower()
    if not remoto:
        return "erro"
    if len(local) >= 7 and (remoto.startswith(local) or local.startswith(remoto)):
        return "atualizado"
    return "disponivel"


def comparar_contagens(a_frente, atras):
    """Resultado do 'git rev-list --left-right --count HEAD...main'."""
    if atras == 0:
        return "a_frente" if a_frente > 0 else "atualizado"
    return "divergente" if a_frente > 0 else "disponivel"


def _remoto_git(pasta):
    codigo, _, _ = reg.git(pasta, "remote", "get-url", "origin")
    return "origin" if codigo == 0 else URL_REPO


MSG_SEM_ACESSO_ZIP = ("Não deu para procurar atualização: o repositório é privado e esta pasta não é um "
                      "clone do git (sem o login do GitHub não há como baixar). Rode o instalar.bat "
                      "para instalar do jeito certo.")


def consultar_api(timeout=15):
    """Último commit da main pela API do GitHub: {'sha', 'data', 'mensagem'}."""
    pedido = urllib.request.Request(URL_API_COMMIT, headers={
        "User-Agent": "PathDraw-launcher", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(pedido, timeout=timeout) as r:
        dados = json.loads(r.read().decode("utf-8"))
    commit = dados.get("commit", {})
    return {"sha": dados["sha"],
            "data": (commit.get("committer", {}).get("date") or "")[:10],
            "mensagem": (commit.get("message") or "").splitlines()[0] if commit.get("message") else ""}


def verificar_atualizacao(pasta=PASTA):
    """Devolve um dict com 'modo' (git/zip), 'status', 'mensagem' e os dados do commit remoto."""
    local = reg.versao_atual(pasta)
    info = {"local": local, "remoto_sha": "", "remoto_data": "", "remoto_msg": "", "atras": 0}

    if reg.eh_clone_git(pasta):
        info["modo"] = "git"
        _, ramo, _ = reg.git(pasta, "rev-parse", "--abbrev-ref", "HEAD")
        info["ramo"] = ramo
        codigo, _, erro = reg.git(pasta, "fetch", "-q", "--no-tags", _remoto_git(pasta), RAMO, timeout=120)
        if codigo != 0:
            info.update(status="erro", mensagem="Não deu para procurar atualização (sem internet ou sem o login do GitHub?).")
            return info
        _, sha, _ = reg.git(pasta, "rev-parse", "FETCH_HEAD")
        _, linha, _ = reg.git(pasta, "log", "-1", "--format=%cs%x09%s", sha)
        data, _, msg = linha.partition("\t")
        info.update(remoto_sha=sha, remoto_data=data, remoto_msg=msg)
        codigo, contagem, _ = reg.git(pasta, "rev-list", "--left-right", "--count", f"HEAD...{sha}")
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
        info["status"] = status
    else:
        info["modo"] = "zip"
        try:
            remoto = consultar_api()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):       # repositório privado: sem login a API não o enxerga
                info.update(status="erro", mensagem=MSG_SEM_ACESSO_ZIP)
            else:
                info.update(status="erro", mensagem=f"Não deu para procurar atualização (sem internet?): {e}")
            return info
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            info.update(status="erro", mensagem=f"Não deu para procurar atualização (sem internet?): {e}")
            return info
        info.update(remoto_sha=remoto["sha"], remoto_data=remoto["data"], remoto_msg=remoto["mensagem"])
        info["status"] = comparar_shas(local["sha"], remoto["sha"])

    mensagens = {
        "atualizado": "Você está na versão mais nova.",
        "disponivel": "Há uma atualização: " + (info["remoto_msg"] or info["remoto_sha"][:7]),
        "a_frente": "A sua cópia tem commits que ainda não estão no GitHub.",
        "divergente": "A sua cópia e o GitHub têm mudanças diferentes. Atualize pelo git (pull) manualmente.",
        "erro": "Não deu para comparar as versões.",
    }
    info["mensagem"] = mensagens[info["status"]]
    if info["status"] == "disponivel" and info["atras"]:
        info["mensagem"] += f" ({info['atras']} commit(s) novo(s))"
    return info


# ---------------------------------------------------------------- atualizar

def _ler_bytes(caminho):
    try:
        with open(caminho, "rb") as f:
            return f.read()
    except OSError:
        return None


def proteger_config(pasta=PASTA):
    """Antes do git pull: tira do caminho as mudanças locais do config.json sem perder nada.

    - config.json sem mudanças locais: não faz nada.
    - config.local.json ainda não existe: copia o config.json (os valores do usuário) para ele.
    - config.local.json já existe e o config.json tem outro conteúdo: guarda o config.json em
      config.json.bak, para nada se perder.
    Depois descarta a mudança local do config.json (volta à versão do commit). Assim o git pull
    funciona também quando o GitHub apagou o config.json: o pull só apaga o config.json sem
    mudanças, e os valores do usuário já estão a salvo.
    No PathDraw o config.json nem existe (só o config.local.json): então não há nada a proteger.
    Devolve (ok, lista de avisos).
    """
    codigo, saida, _ = reg.git(pasta, "ls-tree", "--name-only", "HEAD", "--", CONFIG_BASE)
    if codigo != 0 or not saida.strip():
        return True, []                      # config.json não está no commit atual: nada a proteger
    codigo, _, _ = reg.git(pasta, "diff", "--quiet", "HEAD", "--", CONFIG_BASE)
    if codigo == 0:
        return True, []                      # sem mudanças locais
    avisos = []
    caminho_base = os.path.join(pasta, CONFIG_BASE)
    try:
        existia_base = os.path.isfile(caminho_base)
        local, criado = reg.garantir_config_local(pasta)
        if criado and existia_base:
            avisos.append(f"Os seus valores do {CONFIG_BASE} foram copiados para o {CONFIG_LOCAL}.")
        elif criado:
            avisos.append(f"O {CONFIG_LOCAL} foi criado a partir do {CONFIG_EXEMPLO}.")
        else:
            atual = _ler_bytes(caminho_base)
            if atual is not None and atual != _ler_bytes(local):
                with open(os.path.join(pasta, CONFIG_BACKUP), "wb") as f:
                    f.write(atual)
                avisos.append(f"O {CONFIG_BASE} alterado foi guardado em {CONFIG_BACKUP} "
                              f"(a configuração usada é a do {CONFIG_LOCAL}).")
    except OSError as e:
        return False, [f"Não deu para guardar o {CONFIG_BASE} antes de atualizar: {e}"]
    codigo, saida, erro = reg.git(pasta, "checkout", "HEAD", "--", CONFIG_BASE)
    if codigo != 0:
        return False, [f"Não deu para descartar a mudança local do {CONFIG_BASE}:\n" + (erro or saida)]
    return True, avisos


def atualizar_git(pasta=PASTA):
    """git pull --ff-only, protegendo antes o config do usuário. Devolve (ok, mensagem)."""
    ok, avisos = proteger_config(pasta)
    if not ok:
        return False, "\n".join(avisos)
    try:
        # config.json sem mudanças locais: o config.local.json nasce dele (ou do exemplo) antes do pull
        origem = reg.origem_config(pasta)
        if reg.garantir_config_local(pasta)[1]:
            avisos.append(f"O {CONFIG_LOCAL} foi criado a partir do {os.path.basename(origem)}.")
    except OSError as e:
        return False, f"Não deu para criar o {CONFIG_LOCAL} antes de atualizar: {e}"
    codigo, saida, erro = reg.git(pasta, "pull", "--ff-only", "--no-rebase", _remoto_git(pasta), RAMO, timeout=180)
    if codigo != 0:
        return False, "\n".join(avisos + ["O git não conseguiu atualizar:\n" + (erro or saida)])
    return True, "\n".join(avisos + ["Atualizado pelo git."])


def _caminho_seguro(nome_no_zip):
    """Tira a pasta de topo do zip e recusa caminhos absolutos ou com '..'."""
    partes = nome_no_zip.replace("\\", "/").split("/")[1:]
    if not partes or partes[-1] == "":
        return None
    if any(p in ("", ".", "..") or ":" in p for p in partes):
        return None
    if partes[0] in IGNORAR_NO_ZIP or partes[-1] == "__pycache__":
        return None
    return partes


def aplicar_zip(dados_zip, pasta=PASTA):
    """Copia o conteúdo do zip da main para a pasta. Devolve a lista de arquivos alterados."""
    alterados = []
    with zipfile.ZipFile(io.BytesIO(dados_zip)) as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            partes = _caminho_seguro(item.filename)
            if partes is None:
                continue
            relativo = "/".join(partes)
            destino = os.path.join(pasta, *partes)
            if relativo in PRESERVAR and os.path.exists(destino):
                continue
            conteudo = z.read(item)
            if os.path.isfile(destino):
                with open(destino, "rb") as f:
                    if f.read() == conteudo:
                        continue        # igual: não regrava (evita mexer no .bat aberto)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            temporario = destino + ".novo"
            with open(temporario, "wb") as f:
                f.write(conteudo)
            os.replace(temporario, destino)
            alterados.append(relativo)
    return alterados


def gravar_versao_zip(sha, data, pasta=PASTA):
    with open(os.path.join(pasta, reg.ARQUIVO_VERSAO), "w", encoding="utf-8") as f:
        json.dump({"sha": sha, "data": data}, f)


def atualizar_zip(info, pasta=PASTA, timeout=60):
    pedido = urllib.request.Request(URL_ZIP.format(sha=info["remoto_sha"]),
                                    headers={"User-Agent": "PathDraw-launcher"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as r:
            dados = r.read()
    except (urllib.error.URLError, OSError) as e:
        return False, f"Não deu para baixar a atualização: {e}"
    try:
        reg.garantir_config_local(pasta)     # os valores do usuário saem do config.json antes
    except OSError as e:
        return False, f"Não deu para criar o {CONFIG_LOCAL} antes de atualizar: {e}"
    alterados = aplicar_zip(dados, pasta)
    gravar_versao_zip(info["remoto_sha"], info["remoto_data"], pasta)
    return True, f"Atualizado pelo zip ({len(alterados)} arquivo(s) novo(s) ou alterado(s))."


def atualizar(info, pasta=PASTA):
    if info.get("modo") == "git":
        return atualizar_git(pasta)
    return atualizar_zip(info, pasta)


# ---------------------------------------------------------------- reiniciar depois de atualizar
# Arquivos que o próprio launcher carrega (código, tema, telas e ícones). Se a atualização mudar
# algum deles, o launcher que está aberto ficou velho: ele se reinicia sozinho.
ARQUIVOS_LAUNCHER = ("launcher.py", "launcher.pyw", "launcher_web.py", "registro_erros.py", "tema_janela.py",
                     "ui_web/launcher.html", "ui_web/launcher.js", "ui_web/launcher.css",
                     "ui_web/tema.css", "ui_web/estilo.css", "tracedraw_abrir.py", "tracedraw_deteccao.py")
PASTAS_LAUNCHER = ("assets/icones",)
FLAG_REINICIADO = "--reiniciado"
TEXTO_REINICIANDO = "Atualizado, reiniciando…"
ESPERA_REINICIAR = 1.0          # segundos mostrando TEXTO_REINICIANDO antes de reiniciar
# argumentos com que o launcher foi aberto (main guarda; o reinício repete os mesmos)
ARGV = []


def assinatura_launcher(pasta=PASTA):
    """{caminho relativo: sha1 do conteúdo} dos arquivos do launcher (None se o arquivo não existe).
    Tirada antes e depois da atualização: vale igual para o git pull e para o zip."""
    import hashlib
    nomes = list(ARQUIVOS_LAUNCHER)
    for sub in PASTAS_LAUNCHER:
        base = os.path.join(pasta, *sub.split("/"))
        if os.path.isdir(base):
            for raiz, pastas, arquivos in os.walk(base):
                pastas[:] = [p for p in pastas if p != "__pycache__"]
                for a in arquivos:
                    nomes.append(os.path.relpath(os.path.join(raiz, a), pasta).replace("\\", "/"))
    resultado = {}
    for nome in sorted(set(nomes)):
        conteudo = _ler_bytes(os.path.join(pasta, *nome.split("/")))
        resultado[nome] = None if conteudo is None else hashlib.sha1(conteudo).hexdigest()
    return resultado


def arquivos_launcher_mudados(antes, depois):
    """Arquivos do launcher que a atualização criou, mudou ou apagou."""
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
    """No máximo 1 reinício por atualização: um launcher aberto pelo reinício da atualização
    <sha> (--reiniciado=<sha>) não se reinicia de novo para ela; com '--reiniciado' sem sha, nunca."""
    feito = valor_reiniciado(argv)
    if feito is None:
        return True
    sha = (sha or "").strip().lower()
    feito = feito.strip().lower()
    if not feito or not sha:
        return False
    return not (sha.startswith(feito) or feito.startswith(sha))


def comando_reinicio(sha, argv=None, executavel=None, script=None, pasta=PASTA):
    """Mesmo interpretador e mesmos argumentos, sem a flag antiga e com --reiniciado=<sha>."""
    argv = list(ARGV if argv is None else argv)
    script = script or (sys.argv[0] if sys.argv and sys.argv[0] else "")
    if not script or not os.path.isfile(script):
        script = os.path.join(pasta, "launcher.py")
    resto = [a for a in argv if a != FLAG_REINICIADO and not a.startswith(FLAG_REINICIADO + "=")]
    flag = f"{FLAG_REINICIADO}={sha[:12]}" if sha else FLAG_REINICIADO
    return [executavel or sys.executable, os.path.abspath(script)] + resto + [flag]


def reiniciar_launcher(sha, argv=None, popen=None, pasta=PASTA):
    """Abre uma nova instância do launcher (processo independente, sem janela de cmd). Quem
    chamou fecha a janela dele depois. Devolve (ok, mensagem)."""
    popen = popen or subprocess.Popen
    comando = comando_reinicio(sha, argv, pasta=pasta)
    try:
        popen(comando, cwd=pasta, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True, **opcoes_independente())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return False, f"Não deu para reiniciar o launcher: {e}"
    return True, "Launcher reiniciado."


def decidir_reinicio(antes, depois, sha, argv=None):
    """Depois de uma atualização: ('reiniciar', mudados), ('bloqueado', mudados) ou ('nada', [])."""
    mudados = arquivos_launcher_mudados(antes, depois)
    if not mudados:
        return "nada", []
    return ("reiniciar" if pode_reiniciar(sha, argv) else "bloqueado"), mudados


MSG_SEM_MUDANCA = "Pronto. O launcher não mudou nesta atualização; a versão nova já vale para o app."
MSG_REABRIR = "Pronto. Feche e abra o launcher de novo para usar a versão nova dele."
MSG_AUTO = "Atualização encontrada: baixando e aplicando agora..."
MSG_AUTO_FALHOU = "Não deu para atualizar agora. Dá para abrir a versão atual do app."
MSG_ESPERA_ATUALIZACAO = "Aguardando a atualização terminar para abrir o app..."


def deve_autoatualizar(info, abrindo):
    """Autoatualização: só com atualização disponível e se o usuário AINDA NÃO clicou em Abrir o app.
    Se já clicou (ou o app está abrindo), a atualização fica para a próxima abertura do launcher."""
    return bool(info) and info.get("status") == "disponivel" and not abrindo


# ---------------------------------------------------------------- textos curtos
def resumir(texto, limite=220, linhas=3):
    """(resumo, detalhes): um texto curto fica como está, sem detalhes; um longo (ou com traceback) vira a primeira
    linha, e o texto inteiro vai para os detalhes recolhidos. Nada longo aparece solto na tela."""
    texto = str(texto).strip()
    cheias = [l.strip() for l in texto.splitlines() if l.strip()]
    if len(texto) <= limite and len(cheias) <= linhas and "Traceback" not in texto:
        return texto, ""
    frase = cheias[0]
    if len(frase) > limite:
        frase = frase[:limite].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"
    return frase.rstrip(":"), texto


def resumir_cartao(texto):
    """O estado de um cartão: uma linha só."""
    return resumir(texto, limite=200, linhas=1)


# ---------------------------------------------------------------- dependências e CorelDRAW

def python_console():
    """python.exe no lugar do pythonw.exe (o pip precisa de console, que fica escondido)."""
    exe = sys.executable
    pasta, nome = os.path.split(exe)
    if nome.lower() == "pythonw.exe" and os.path.isfile(os.path.join(pasta, "python.exe")):
        return os.path.join(pasta, "python.exe")
    return exe


AVISO_INTERFACE = ("Um extra não pôde ser instalado (pywebview: a janela nova; shapely: o encaixe pelo "
                   "contorno). O PathDraw abre mesmo assim: sem o pywebview, na versão clássica; sem o "
                   "shapely, encaixando por retângulo.")


def _pip(requisitos, pasta, executar):
    """Roda 'pip install -r <requisitos>'. Devolve None se deu certo, ou o texto do erro."""
    comando = [python_console(), "-m", "pip", "install", "--disable-pip-version-check", "-r", requisitos]
    try:
        # stdin fechado: sem console (pythonw), um pip que esperasse entrada travaria para sempre
        r = executar(comando, capture_output=True, text=True, encoding="utf-8", errors="replace",
                     timeout=900, cwd=pasta, stdin=subprocess.DEVNULL, **reg.opcoes_sem_janela())
    except (OSError, subprocess.SubprocessError) as e:
        return f"Não deu para rodar o pip: {e}"
    if r.returncode != 0:
        return (r.stderr or r.stdout or "")[-3000:]
    return None


AVISO_OPCIONAL = "Um pacote opcional não foi instalado (requirements-opcional.txt): o PathDraw funciona sem ele."


def _instalar_opcionais(pasta, executar, registrar):
    """Instala o requirements-opcional.txt (se existir; o PathDraw hoje não tem). Se falhar, só
    grava o log e segue. Devolve o aviso para a mensagem, ou '' se deu certo."""
    opcional = os.path.join(pasta, "requirements-opcional.txt")
    if not os.path.isfile(opcional):
        return ""
    erro = _pip(opcional, pasta, executar)
    if erro is None:
        return ""
    try:
        (registrar or reg.gravar_log)("launcher", "pip install do opcional falhou", AVISO_OPCIONAL + "\n" + erro)
    except Exception:
        pass
    return AVISO_OPCIONAL


def instalar_dependencias(pasta=PASTA, executar=subprocess.run, registrar=None):
    """Instala primeiro as dependências essenciais (requirements-base.txt: o pywin32), depois o
    resto do requirements.txt (o pywebview, da janela nova, e o shapely, do encaixe pelo contorno)
    e por fim o requirements-opcional.txt (se existir). Se só os extras falharem, avisa e segue: o
    programa abre na Tkinter e/ou encaixando por retângulo. Se só o opcional falhar, grava o log
    (registrar, por padrão o registro_erros.gravar_log) e segue sem erro."""
    base = os.path.join(pasta, "requirements-base.txt")
    completo = os.path.join(pasta, "requirements.txt")
    if os.path.isfile(base):
        erro = _pip(base, pasta, executar)
        if erro is not None:
            return False, "O pip não instalou as dependências essenciais (pywin32):\n" + erro
    if not os.path.isfile(completo):
        if os.path.isfile(base):
            aviso = _instalar_opcionais(pasta, executar, registrar)
            return True, "Dependências instaladas." + (f"\n{aviso}" if aviso else "")
        return True, "Sem requirements.txt: nada para instalar."
    erro = _pip(completo, pasta, executar)
    if erro is not None:
        if os.path.isfile(base):
            aviso = _instalar_opcionais(pasta, executar, registrar)
            return False, (AVISO_INTERFACE + "\nAs dependências essenciais foram instaladas. "
                           + (f"{aviso} " if aviso else "")
                           + "Erro do pip nos extras (pywebview/shapely):\n" + erro)
        return False, "O pip falhou:\n" + erro
    aviso = _instalar_opcionais(pasta, executar, registrar)
    return True, "Dependências instaladas." + (f"\n{aviso}" if aviso else "")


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


def _registro_corel():
    import corel
    return corel.ler_registro()


MSG_COREL_INSTALADO = "Instalado. Abra manualmente quando for usar."


def verificar_corel(pasta=PASTA, registro=None, pywin32=None):
    """Confere o CorelDRAW (só LÊ o registro do Windows) e o pywin32. Nunca cria CorelDRAW.Application: o usuário abre
    o Corel à mão. Devolve (ok, mensagem)."""
    if not (pywin32 or pywin32_carrega)():
        return False, ("O pywin32 (a ponte com o CorelDRAW) não carregou. Use \"Instalar de novo\" "
                       "no cartão Dependências.")
    try:
        achado = (registro or _registro_corel)()
    except Exception as e:
        return False, f"Não deu para conferir o CorelDRAW: {e}"
    if not achado.get("disponivel"):
        return False, f"Não deu para conferir o CorelDRAW: {achado.get('erro') or 'sem acesso ao registro do Windows'}."
    progids = achado.get("progids") or []
    if not progids:
        return False, "O CorelDRAW não foi encontrado neste PC."
    return True, MSG_COREL_INSTALADO


def verificar_tracedraw(pasta=PASTA, verificar=None, sis=None, instalacoes=None):
    """Confere o TraceDraw (opcional): instalado? aberto? opção MCP ligada? a janela responde? Devolve o dict de
    motor_tracedraw.avaliar (uma frase curta em 'texto', o diagnóstico em 'detalhes'). Só lê arquivos, a lista de
    processos e 127.0.0.1: quem abre o TraceDraw é o tracedraw_abrir.Cartao. Nunca levanta."""
    try:
        import motor_tracedraw
        cfg = {}
        try:
            with open(os.path.join(pasta, CONFIG_LOCAL), "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            pass
        return (verificar or motor_tracedraw.avaliar)(cfg if isinstance(cfg, dict) else {}, sis=sis,
                                                      instalacoes=instalacoes)
    except Exception as e:
        return {"situacao": "erro", "texto": "Não deu para conferir o TraceDraw.", "ok": False, "aberto": None,
                "detalhes": f"{type(e).__name__}: {e}", "instalacoes": list(instalacoes or [])}


def cartao_tracedraw(publicar, avaliar=None, pasta=PASTA, **opcoes):
    """O cartão do TraceDraw (conferir e abrir), igual nas janelas web e Tk. Depois que a abertura desta vez foi
    resolvida, um reinício do launcher (atualização) leva o aviso e não abre de novo."""
    def ao_tratar():
        if tracedraw_abrir.FLAG_JA_TRATADO not in ARGV:
            ARGV.append(tracedraw_abrir.FLAG_JA_TRATADO)
    return tracedraw_abrir.Cartao(publicar, avaliar or verificar_tracedraw, pasta,
                                  ja_tratado=tracedraw_abrir.FLAG_JA_TRATADO in ARGV, ao_tratar=ao_tratar,
                                  registrar=lambda resumo, detalhes: reg.gravar_log("launcher", resumo, detalhes),
                                  **opcoes)


def guardar_pasta_tracedraw(pasta_tracedraw, pasta=PASTA):
    """O botão 'Indicar pasta' do cartão do TraceDraw: guarda a pasta escolhida no config.local.json
    (chave tracedraw_pasta; vazio = esquecer). Devolve (ok, erro)."""
    import motor_tracedraw
    return motor_tracedraw.gravar_pasta_manual(pasta_tracedraw, pasta)


# Segundos esperando o programa: se ele ainda estiver aberto depois disso, abriu bem
ESPERA_ABRIR = 4.0
# Saída do programa (prints e erros do Python antes de a janela abrir), para mostrar se ele falhar
ARQUIVO_SAIDA_APP = os.path.join(tempfile.gettempdir(), "pathdraw-app-saida.txt")


def python_janela():
    """pythonw.exe (sem a janela preta do console) ao lado do Python atual, se existir."""
    exe = sys.executable
    pasta, nome = os.path.split(exe)
    if os.name == "nt" and nome.lower() == "python.exe" and os.path.isfile(os.path.join(pasta, "pythonw.exe")):
        return os.path.join(pasta, "pythonw.exe")
    return exe


def opcoes_independente():
    """Opções do Popen para o programa seguir rodando depois que o launcher fechar."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}
    return {"start_new_session": True}


def _ler_saida(caminho, limite=3000):
    try:
        with open(caminho, "r", encoding="utf-8", errors="replace") as f:
            return f.read()[-limite:].strip()
    except OSError:
        return ""


def preparar_config(pasta=PASTA):
    """Usado pelo instalador (--preparar-config): cria o config.local.json, se houver de onde (o
    PathDraw não tem config.json nem config.exemplo.json: o programa grava o dele ao salvar os
    tamanhos), e diz o pythonw para o atalho e se o pywin32, o pywebview e o CorelDRAW estão ok.
    Devolve um dict com o resultado."""
    resultado = {"config": reg.caminho_config_local(pasta), "criado": False, "corel_ok": False, "corel": "",
                 "erro": "", "pythonw": python_janela(), "pywin32": False, "pywebview": False}
    try:
        _, resultado["criado"] = reg.garantir_config_local(pasta)
    except OSError as e:
        resultado["erro"] = f"Não deu para criar o {CONFIG_LOCAL}: {e}"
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
    ok, msg = verificar_corel(pasta)
    resultado.update(corel_ok=ok, corel=msg)
    return resultado


def abrir_app(pasta=PASTA, espera=ESPERA_ABRIR, comando=None, arquivo_saida=None):
    """Abre o programa como um processo independente e confere se ele abriu.

    Espera alguns segundos: se o programa ainda estiver rodando (ou fechou sem erro), deu certo.
    Se não deu para iniciar, ou se ele fechou com erro logo no começo, devolve a mensagem de
    erro com a saída dele. Devolve (ok, mensagem).
    """
    arquivo_saida = arquivo_saida or ARQUIVO_SAIDA_APP
    if comando is None:
        # pathdraw_app.py abre a janela web (pywebview) e cai sozinho na Tkinter se ela falhar
        script = os.path.join(pasta, ARQUIVO_PROGRAMA)
        if not os.path.isfile(script):
            return False, f"Não achei o {ARQUIVO_PROGRAMA} na pasta do programa. Rode o instalador de novo."
        comando = [python_janela(), script] + [a for a in ARGV if a == "--tk"]
    try:
        saida = open(arquivo_saida, "wb")
    except OSError:
        saida = None
    try:
        try:
            processo = subprocess.Popen(comando, cwd=pasta, stdin=subprocess.DEVNULL,
                                        stdout=saida or subprocess.DEVNULL,
                                        stderr=subprocess.STDOUT if saida else subprocess.DEVNULL,
                                        close_fds=True, **opcoes_independente())
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return False, f"Não deu para iniciar o app: {e}"
        try:
            codigo = processo.wait(timeout=espera)
        except subprocess.TimeoutExpired:
            return True, "App aberto."
    finally:
        if saida:
            saida.close()
    if codigo == 0:
        return True, "O app abriu e já foi fechado."
    texto = _ler_saida(arquivo_saida)
    return False, (f"O app fechou logo ao abrir (código {codigo})."
                   + (f"\n\nMensagem do app:\n{texto}" if texto else ""))


def abrir_pasta(caminho):
    os.makedirs(caminho, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(caminho)


def texto_logs_guardados(pendentes, erro):
    """O cartão dos logs quando o envio falhou: (texto, ok, detalhes)."""
    return (f"{len(pendentes)} log(s) de erro guardado(s) neste PC, ainda não enviado(s).", False,
            f"Pasta: {reg.PASTA_LOGS}\nNão foram enviados: {erro}.")


def erro_ao_abrir(msg, caminho):
    """O aviso 'O app não abriu': (frase curta, detalhes recolhidos)."""
    curto = resumir(msg, linhas=1)[0]
    return curto, (msg.strip() + (f"\n\nDetalhes em {caminho}" if caminho else ""))


# ---------------------------------------------------------------- janela

class DetalhesTk:
    """'Ver detalhes' recolhido (Tk): um link que mostra o texto inteiro, com rolagem e 'Copiar'. Sem texto, some."""

    def __init__(self, pai, fontes, fundo, ao_mudar=None):
        self.texto, self.aberto, self._ao_mudar = "", False, ao_mudar
        self._pai = pai
        self.link = tk.Label(pai, text="Ver detalhes", fg=COR_SUAVE, bg=fundo, font=fontes["selo"], cursor="hand2",
                             anchor="w")
        self.link.bind("<Button-1>", lambda _e: self.alternar())
        self.quadro = tk.Frame(pai, bg=COR_CAMPO, padx=8, pady=6)
        self.btn_copiar = tk.Button(self.quadro, text="Copiar", bg=COR_BOTAO, fg=COR_TEXTO, bd=0, relief="flat",
                                    activebackground=COR_BOTAO_HOVER, activeforeground=COR_TEXTO, cursor="hand2",
                                    highlightthickness=0, font=fontes["selo"], padx=10, pady=1, command=self.copiar)
        self.btn_copiar.pack(side="bottom", anchor="e", pady=(4, 0))
        self.rolagem = tk.Scrollbar(self.quadro)
        self.rolagem.pack(side="right", fill="y")
        self.txt = tk.Text(self.quadro, height=7, width=20, bg=COR_CAMPO, fg=COR_SUAVE, font=fontes["mono"], bd=0,
                           padx=0, pady=0, wrap="word", highlightthickness=0, selectbackground=COR_TITULO,
                           selectforeground=COR_SOBRE_TITULO, yscrollcommand=self.rolagem.set)
        self.txt.pack(side="left", fill="both", expand=True)
        self.rolagem.configure(command=self.txt.yview)

    def definir(self, texto):
        texto = str(texto or "").strip()
        if texto == self.texto:
            return
        antes, self.texto = self.texto, texto
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("end", texto)
        self.txt.configure(state="disabled")
        self.btn_copiar.configure(text="Copiar")
        if texto and not antes:
            self.link.pack(anchor="w", pady=(2, 0))
        elif not texto:
            if self.aberto:
                self.alternar()
            self.link.pack_forget()

    def alternar(self):
        self.aberto = not self.aberto
        self.link.configure(text="Ocultar detalhes" if self.aberto else "Ver detalhes")
        if self.aberto:
            self.quadro.pack(fill="x", pady=(4, 0), after=self.link)
        else:
            self.quadro.pack_forget()
        if self._ao_mudar:
            self._ao_mudar()

    def copiar(self):
        self._pai.clipboard_clear()
        self._pai.clipboard_append(self.texto)
        self.btn_copiar.configure(text="Copiado")


class Launcher(tk.Tk if tk else object):
    TEXTO_ABRIR = "▶  Abrir o app"
    TAMANHO = (560, 400)            # área da janela (o Tk não conta a barra de título)
    TAMANHO_MINIMO = (420, 320)
    ESPERA_SUMIR_MS = 1200          # depois de terminar sem mensagem, o bloco de detalhes some

    def __init__(self):
        super().__init__()
        self.title(f"{tema_janela.NOME_APP} - Launcher")
        # do tamanho do conteúdo (como o launcher web); o bloco de detalhes só aparece trabalhando
        self.geometry(f"{self.TAMANHO[0]}x{self.TAMANHO[1]}")
        self.minsize(*self.TAMANHO_MINIMO)
        self.configure(bg=COR_FUNDO)
        self.report_callback_exception = reg.gancho_tk("launcher")
        titulo, corpo, mono = tema_janela.familias_fontes(self)
        # Mesmas fontes do programa (tamanhos em pixels, como no modelo)
        self.fontes = {"marca": (titulo, -16, "bold"), "cartao": (corpo, -12, "bold"),
                       "texto": (corpo, -14), "suave": (corpo, -13), "botao": (corpo, -14, "bold"),
                       "abrir": (titulo, -16, "bold"), "mono": (mono, -12), "selo": (mono, -12),
                       "icone": (corpo, -16)}
        # Ícone (vale também para as mensagens) e barra de título nas cores do tema
        tema_janela.preparar_janela(self)
        self.fila = queue.Queue()
        self.info_atualizacao = None
        self.ocupado = False
        self.abrindo = False
        self._trava = threading.Lock()    # decide, sem corrida, "atualiza agora" x "o usuário já clicou em Abrir"
        self._atualizando = False
        self._fim_atualizacao = threading.Event()
        self._fim_atualizacao.set()       # ligado = nenhuma atualização em andamento
        self._msgs_na_tarefa = False     # a tarefa atual escreveu mensagem: o bloco fica na tela
        self._sumir = None
        self._detalhes_visiveis = False
        self._txt_visivel = False         # a caixa de texto só entra no bloco com a 1ª mensagem
        self.cartao_td = cartao_tracedraw(lambda dados: self._ui(self._mostrar_tracedraw, dados))
        self._montar()
        self._caber()
        self.after(100, self._ler_fila)
        self._em_segundo_plano(self._verificar_tudo)

    # ---- montagem
    def _montar(self):
        f = self.fontes
        # Faixa de 56 px igual à do programa, com a cor do fundo da página (sem barra separada):
        # logo (o ícone) e nome, selo e a versão à direita
        barra = tk.Frame(self, bg=COR_BARRA, height=56, padx=20)
        barra.pack(fill="x")
        barra.pack_propagate(False)
        self._img_logo = tema_janela.imagem_cabecalho(self, 30)
        if self._img_logo is not None:
            tk.Label(barra, image=self._img_logo, bg=COR_BARRA).pack(side="left", padx=(0, 10))
        tk.Label(barra, text=tema_janela.NOME_APP, fg=COR_DESTAQUE, bg=COR_BARRA, font=f["marca"]).pack(side="left")
        tk.Label(barra, text="LAUNCHER", fg=COR_SUAVE, bg=COR_BOTAO, font=f["selo"], padx=8, pady=2).pack(side="left", padx=(12, 0))
        self.lbl_versao = tk.Label(barra, text="", fg=COR_SUAVE, bg=COR_BARRA, font=f["mono"], anchor="e")
        self.lbl_versao.pack(side="right")
        # linha embaixo da faixa: degradê que some no meio (no centro tem a cor do fundo)
        self.linha_topo = tk.Canvas(self, height=1, bg=COR_FUNDO, bd=0, highlightthickness=0)
        self.linha_topo.pack(fill="x")
        self.linha_topo.bind("<Configure>", self._desenhar_linha_topo)

        corpo = tk.Frame(self, bg=COR_FUNDO, padx=20, pady=12)
        corpo.pack(fill="both", expand=True)
        self.corpo = corpo

        self.lbl_atualizacao, linha = self._cartao(corpo, "⬆ Versão")
        self.btn_atualizar = self._botao(linha, "Atualizar agora", self._clicar_atualizar, destaque=True)
        self.btn_atualizar.configure(state="disabled")
        self._botao(linha, "Procurar de novo", lambda: self._em_segundo_plano(self._verificar_versao))

        self.lbl_dependencias, linha = self._cartao(corpo, "📦 Dependências")
        self._botao(linha, "Instalar de novo", lambda: self._em_segundo_plano(self._verificar_dependencias))

        self.lbl_corel, linha = self._cartao(corpo, "🎨 CorelDRAW")
        self._botao(linha, "Conferir de novo", lambda: self._em_segundo_plano(self._verificar_corel))

        self.lbl_tracedraw, linha = self._cartao(corpo, "✏ TraceDraw (opcional)")
        # duas fileiras: três botões numa só esmagariam o texto do cartão
        cima, baixo = tk.Frame(linha, bg=COR_CARTAO), tk.Frame(linha, bg=COR_CARTAO)
        cima.pack(anchor="e")
        baixo.pack(anchor="e", pady=(6, 0))
        self._botao(cima, "Conferir de novo", lambda: self._em_segundo_plano(self._verificar_tracedraw))
        self._botao(cima, "Indicar pasta...", self._indicar_pasta_tracedraw)
        # só aparece com o TraceDraw fechado (ou se não deu para abrir): _mostrar_tracedraw
        self.btn_abrir_td = self._botao(baixo, "Abrir TraceDraw", self.cartao_td.abrir_agora)
        self.btn_abrir_td.pack_forget()
        self.var_abrir_td = tk.BooleanVar(self, value=tracedraw_abrir.abrir_junto(self.cartao_td.pasta))
        tk.Checkbutton(self.lbl_tracedraw.textos, text="Abrir o TraceDraw junto", variable=self.var_abrir_td,
                       command=self._guardar_abrir_junto, bg=COR_CARTAO, fg=COR_SUAVE, activebackground=COR_CARTAO,
                       activeforeground=COR_TEXTO, selectcolor=COR_CAMPO, font=f["selo"], bd=0, highlightthickness=0,
                       cursor="hand2", anchor="w", padx=0, pady=0).pack(side="bottom", anchor="w", pady=(2, 0))

        self.lbl_logs, linha = self._cartao(corpo, "📝 Logs de erro")
        self._botao(linha, "Abrir pasta de logs", lambda: abrir_pasta(reg.PASTA_LOGS))
        self._botao(linha, "Enviar agora", lambda: self._em_segundo_plano(self._enviar_logs))

        # Ação principal: botão azul (primary) que escurece no hover, como o "Próximo" do programa.
        # Responsivo: largura proporcional à janela (com mínimo e máximo) e fonte que acompanha.
        self.acao = tk.Frame(corpo, bg=COR_FUNDO, height=48)
        self.acao.pack(fill="x", pady=(6, 0))
        self.acao.pack_propagate(False)
        self.btn_abrir = tk.Button(self.acao, text=self.TEXTO_ABRIR, bg=COR_DESTAQUE, fg=COR_SOBRE_DESTAQUE,
                                   activebackground=COR_TITULO, activeforeground=COR_SOBRE_TITULO,
                                   disabledforeground=COR_APAGADO, bd=0, relief="flat", cursor="hand2",
                                   highlightthickness=0, font=f["abrir"], command=self._clicar_abrir)
        self.btn_abrir.place(relx=0.5, rely=0, anchor="n", relheight=1, width=self.medidas_abrir(self.TAMANHO[0])[0])
        self._hover(self.btn_abrir, (COR_DESTAQUE, COR_SOBRE_DESTAQUE), (COR_TITULO, COR_SOBRE_TITULO))
        corpo.bind("<Configure>", self._ajustar_layout)

        # Detalhes (log de atualização/pip): só aparece enquanto o launcher trabalha (pack/pack_forget)
        self.detalhes = tk.Frame(corpo, bg=COR_CAMPO, padx=12, pady=8)
        cab = tk.Frame(self.detalhes, bg=COR_CAMPO)
        cab.pack(fill="x")
        self.lbl_tarefa = tk.Label(cab, text="Trabalhando...", fg=COR_SUAVE, bg=COR_CAMPO, font=f["cartao"], anchor="w")
        self.lbl_tarefa.pack(side="left", fill="x", expand=True)
        self.btn_ocultar = tk.Label(cab, text="Ocultar", fg=COR_TEXTO, bg=COR_BOTAO, font=f["selo"], padx=10, pady=1,
                                    cursor="hand2")
        self.btn_ocultar.bind("<Button-1>", lambda _e: self._ocultar_detalhes())
        self.txt = tk.Text(self.detalhes, height=5, bg=COR_CAMPO, fg=COR_SUAVE, font=f["mono"], bd=0,
                           padx=0, pady=4, wrap="word", highlightthickness=0,
                           selectbackground=COR_TITULO, selectforeground=COR_SOBRE_TITULO)
        self.txt.configure(state="disabled")
        self.mais_detalhes = DetalhesTk(self.detalhes, f, COR_CAMPO, self._caber)

    def _caber(self):
        """A janela cresce (nunca encolhe) até caber o conteúdo, sem passar da tela."""
        self.update_idletasks()
        precisa = min(self.winfo_reqheight(), self.winfo_screenheight() - 80)
        if precisa > max(self.winfo_height(), self.TAMANHO[1]):
            self.geometry(f"{max(self.winfo_width(), self.TAMANHO[0])}x{precisa}")

    @staticmethod
    def medidas_abrir(largura):
        """(largura do botão, tamanho da fonte em px) para a janela com 'largura' px: 70% da
        largura, entre 220 e 560 px; a fonte vai de 16 a 22 px (como o clamp() do launcher.css)."""
        botao = int(max(220, min(560, largura * 0.7)))
        fonte = int(round(max(16, min(22, 12 + largura * 0.014))))
        return botao, fonte

    def _ajustar_layout(self, evento=None):
        largura = getattr(evento, "width", 0) or self.TAMANHO[0]
        botao, fonte = self.medidas_abrir(largura)
        self.btn_abrir.place_configure(width=min(botao, max(1, largura - 40)))
        titulo = self.fontes["abrir"][0]
        self.btn_abrir.configure(font=(titulo, -fonte, "bold"))
        self.acao.configure(height=fonte + 26)
        for rotulo in (self.lbl_atualizacao, self.lbl_dependencias, self.lbl_corel, self.lbl_tracedraw, self.lbl_logs):
            rotulo.configure(wraplength=max(160, largura - 300))

    def _desenhar_linha_topo(self, evento=None):
        """Degradê de 1 px: surface-container-high nas pontas e a cor do fundo no centro."""
        c = self.linha_topo
        largura = getattr(evento, "width", 0) or 0
        c.delete("all")
        if largura <= 0:
            return
        passos = 48
        for i in range(passos):
            t = abs((i + 0.5) / passos - 0.5) * 2          # 1 nas pontas, 0 no meio
            c.create_rectangle(largura * i / passos, 0, largura * (i + 1) / passos + 1, 1,
                               fill=misturar(COR_FUNDO, COR_BOTAO, t), width=0)

    def _cartao(self, pai, titulo):
        # Cartão compacto como o do launcher web: fundo surface-container-low, sem contorno;
        # título e estado à esquerda, botões à direita
        f = self.fontes
        cartao = tk.Frame(pai, bg=COR_CARTAO, padx=14, pady=8, highlightthickness=0)
        cartao.pack(fill="x", pady=(0, 6))
        linha = tk.Frame(cartao, bg=COR_CARTAO)
        linha.pack(side="right", padx=(12, 0))
        textos = tk.Frame(cartao, bg=COR_CARTAO)
        textos.pack(side="left", fill="x", expand=True)
        tk.Label(textos, text=titulo, fg=COR_DESTAQUE, bg=COR_CARTAO, font=f["cartao"]).pack(anchor="w")
        estado = tk.Label(textos, text="Aguarde...", fg=COR_SUAVE, bg=COR_CARTAO, font=f["suave"],
                          anchor="w", justify="left", wraplength=260)
        estado.pack(fill="x", pady=(2, 0))
        estado.textos = textos
        estado.detalhes = DetalhesTk(textos, f, COR_CARTAO, self._caber)
        return estado, linha

    def _botao(self, pai, texto, comando, destaque=False):
        # destaque: botão principal (primary); senão, secundário (surface-container-high), sem contorno
        normal = (COR_DESTAQUE, COR_SOBRE_DESTAQUE) if destaque else (COR_BOTAO, COR_TEXTO)
        hover = (COR_TITULO, COR_SOBRE_TITULO) if destaque else (COR_BOTAO_HOVER, COR_TEXTO)
        b = tk.Button(pai, text=texto, bg=normal[0], fg=normal[1],
                      activebackground=hover[0], activeforeground=hover[1],
                      disabledforeground=COR_APAGADO, bd=0, relief="flat", cursor="hand2", padx=12, pady=4,
                      highlightthickness=0, font=self.fontes["botao"], command=comando)
        b.pack(side="left", padx=(6, 0))
        self._hover(b, normal, hover)
        return b

    @staticmethod
    def _hover(botao, normal, hover):
        """Troca as cores com o mouse em cima (como os botões do programa); desativado, não muda."""
        def entrar(_evento):
            if str(botao.cget("state")) != "disabled":
                botao.configure(bg=hover[0], fg=hover[1])

        def sair(_evento):
            botao.configure(bg=normal[0], fg=normal[1])

        botao.bind("<Enter>", entrar)
        botao.bind("<Leave>", sair)

    # ---- comunicação com as threads (Tkinter só na thread principal)
    def _ui(self, funcao, *args):
        self.fila.put((funcao, args))

    def _ler_fila(self):
        try:
            while True:
                funcao, args = self.fila.get_nowait()
                funcao(*args)
        except queue.Empty:
            pass
        self.after(100, self._ler_fila)

    def _em_segundo_plano(self, tarefa):
        if self.ocupado:
            self._mostrar("Aguarde: ainda estou terminando a tarefa anterior.")
            return
        self.ocupado = True
        self._inicio_tarefa()           # chamado na thread do Tk (botões e começo)

        def rodar():
            try:
                tarefa()
            except Exception as e:
                caminho = reg.gravar_excecao("launcher", type(e), e, e.__traceback__)
                self._ui(self._mostrar, f"Erro inesperado: {e}" + (f"\nDetalhes em {caminho}" if caminho else ""))
            finally:
                self._ui(self._fim_tarefa)
                self.ocupado = False

        threading.Thread(target=rodar, daemon=True).start()

    # ---- bloco de detalhes: aparece enquanto trabalha; com mensagem nova, fica até "Ocultar"
    def _mostrar_detalhes(self):
        if self._sumir is not None:
            try:
                self.after_cancel(self._sumir)
            except Exception:
                pass
            self._sumir = None
        if not self._detalhes_visiveis:
            self.detalhes.pack(fill="x", pady=(10, 0))
            self._detalhes_visiveis = True

    def _ocultar_detalhes(self):
        self._sumir = None
        if self._detalhes_visiveis:
            self.detalhes.pack_forget()
            self._detalhes_visiveis = False

    def _inicio_tarefa(self):
        self._msgs_na_tarefa = False
        self.lbl_tarefa.configure(text="Trabalhando...")
        self.btn_ocultar.pack_forget()
        self._mostrar_detalhes()

    def _fim_tarefa(self):
        self.lbl_tarefa.configure(text="Concluído." if not self._msgs_na_tarefa else "Detalhes")
        self.btn_ocultar.pack(side="right")
        if not self._msgs_na_tarefa:
            self._sumir = self.after(self.ESPERA_SUMIR_MS, self._ocultar_detalhes)

    def _mostrar(self, texto):
        """Uma mensagem no bloco de detalhes: curta; o texto longo fica em 'Ver detalhes', recolhido."""
        texto, longo = resumir(texto)
        if longo:
            self.mais_detalhes.definir((self.mais_detalhes.texto + "\n\n" + longo).strip())
        self._msgs_na_tarefa = True
        if not self._txt_visivel:
            self.txt.pack(fill="both", expand=True)
            self._txt_visivel = True
        self._mostrar_detalhes()
        if not self.ocupado:
            self.btn_ocultar.pack(side="right")
        self.txt.configure(state="normal")
        self.txt.insert("end", texto.rstrip() + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _status(self, rotulo, texto, ok=None, detalhes="", neutro=False):
        """O estado de um cartão: uma frase; o resto fica recolhido. neutro = informação, não o que está fazendo agora."""
        texto, longo = resumir_cartao(texto)
        cor = COR_SUAVE if ok is None else (COR_OK if ok else COR_AVISO)
        icone = "" if ok is None else ("✅ " if ok else "⚠ ")
        rotulo.configure(text=icone + texto, fg=cor)
        rotulo.detalhes.definir(detalhes or longo)
        if ok is None and self.ocupado and not neutro:
            self.lbl_tarefa.configure(text=texto)          # o que está fazendo agora

    # ---- tarefas
    def _verificar_tudo(self):
        self._verificar_versao()
        resultado = self._autoatualizar()
        if resultado == "reiniciou":
            return
        if resultado != "atualizou":          # a atualização já conferiu o pip
            self._verificar_dependencias()
        self._verificar_corel()
        self.cartao_td.conferir(ao_abrir_launcher=True)      # fechado e instalado: abre junto (uma vez)
        self._enviar_logs()

    def _autoatualizar(self):
        """Achou atualização e o usuário ainda não clicou em Abrir o app: atualiza sozinho, na própria
        tarefa de verificação. Se ele já clicou, fica para a próxima abertura (o botão Atualizar agora
        continua ativo). Devolve 'nao', 'atualizou', 'reiniciou' ou 'falhou'; nunca levanta exceção."""
        info = self.info_atualizacao
        with self._trava:
            if not deve_autoatualizar(info, self.abrindo):
                return "nao"
            self._atualizando = True
            self._fim_atualizacao.clear()
        try:
            self._ui(self.btn_atualizar.configure, {"state": "disabled"})
            self._ui(self._mostrar, MSG_AUTO)
            return self._executar_atualizacao(info)
        except Exception as e:
            caminho = reg.gravar_excecao("launcher", type(e), e, e.__traceback__)
            self._ui(self._status, self.lbl_atualizacao, MSG_AUTO_FALHOU, False)
            self._ui(self._mostrar, f"Erro na atualização: {e}" + (f"\nDetalhes em {caminho}" if caminho else ""))
            self._ui(self.btn_atualizar.configure, {"state": "normal"})
            return "falhou"
        finally:
            self._atualizando = False
            self._fim_atualizacao.set()

    def _executar_atualizacao(self, info):
        """Baixa e aplica a atualização e confere o pip. Devolve 'atualizou', 'reiniciou' ou 'falhou'."""
        self._ui(self._status, self.lbl_atualizacao, "Atualizando...")
        antes = assinatura_launcher()
        ok, msg = atualizar(info)
        self._ui(self._mostrar, msg)
        if not ok:
            caminho = reg.gravar_log("launcher", "atualização falhou", msg)
            self._ui(self._status, self.lbl_atualizacao, MSG_AUTO_FALHOU, False)
            if caminho:
                self._ui(self._mostrar, f"Detalhes em {caminho}")
            self._ui(self.btn_atualizar.configure, {"state": "normal"})
            return "falhou"
        self._verificar_versao()
        self._verificar_dependencias()
        decisao, mudados = decidir_reinicio(antes, assinatura_launcher(), info.get("remoto_sha"))
        if decisao == "reiniciar" and not self.abrindo:
            self._ui(self._reiniciar, info.get("remoto_sha"), mudados)
            return "reiniciou"
        if decisao == "reiniciar":
            # o usuário clicou em Abrir durante a atualização: abre o app e não reinicia o launcher
            self._ui(self._mostrar, MSG_REABRIR)
        else:
            self._ui(self._mostrar, MSG_REABRIR if decisao == "bloqueado" else MSG_SEM_MUDANCA)
        return "atualizou"

    def _verificar_versao(self):
        self._ui(self.btn_atualizar.configure, {"state": "disabled"})
        self._ui(self._status, self.lbl_atualizacao, "Procurando atualização no GitHub...")
        info = verificar_atualizacao()
        self.info_atualizacao = info
        local = info["local"]
        origem = {"git": "clone git", "zip": "baixada em zip"}.get(local["fonte"], "sem informação de versão")
        self._ui(self.lbl_versao.configure, {"text": f"Versão atual: {reg.texto_versao(local)}  ·  {origem}"})
        ok = info["status"] in ("atualizado", "a_frente")
        self._ui(self._status, self.lbl_atualizacao, info["mensagem"], ok)
        if info["status"] == "disponivel":
            self._ui(self.btn_atualizar.configure, {"state": "normal"})

    def _verificar_dependencias(self):
        self._ui(self._status, self.lbl_dependencias, "Instalando/conferindo (pip)...")
        ok, msg = instalar_dependencias()
        self._ui(self._status, self.lbl_dependencias, msg.splitlines()[0].rstrip(":"), ok,
                 "" if ok else msg)
        if not ok:
            caminho = reg.gravar_log("launcher", "pip install falhou", msg)
            self._ui(self._mostrar, msg + (f"\nDetalhes em {caminho}" if caminho else ""))

    def _verificar_corel(self):
        ok, msg = verificar_corel()
        self._ui(self._status, self.lbl_corel, msg, ok)

    def _verificar_tracedraw(self):
        self.cartao_td.conferir()

    def _mostrar_tracedraw(self, d):
        self._status(self.lbl_tracedraw, d["texto"], d["ok"], d["detalhes"], neutro=True)
        self.var_abrir_td.set(d["abrir_junto"])
        if d["pode_abrir"]:
            self.btn_abrir_td.pack(side="left", padx=(6, 0))
        else:
            self.btn_abrir_td.pack_forget()

    def _guardar_abrir_junto(self):
        erro = self.cartao_td.guardar_opcao(bool(self.var_abrir_td.get()))
        if erro:
            self._mostrar(erro)
            self.var_abrir_td.set(tracedraw_abrir.abrir_junto(self.cartao_td.pasta))

    def _indicar_pasta_tracedraw(self):
        from tkinter import filedialog
        escolhida = filedialog.askdirectory(title="Pasta de preferências do TraceDraw (a que tem o mcp-window.json)")
        if not escolhida:
            return
        ok, erro = guardar_pasta_tracedraw(escolhida)
        if not ok:
            self._ui(self._status, self.lbl_tracedraw, erro, False)
            return
        self._em_segundo_plano(self._verificar_tracedraw)

    def _enviar_logs(self):
        pendentes = reg.logs_pendentes()
        if not reg.logs_locais():
            self._ui(self._status, self.lbl_logs, "Nenhum erro registrado.", True)
            return
        if not pendentes:
            self._ui(self._status, self.lbl_logs, "Nenhum erro novo. Os anteriores já foram enviados.", True)
            return
        self._ui(self._status, self.lbl_logs, f"Enviando {len(pendentes)} log(s) de erro para o GitHub...")
        enviados, erro = reg.enviar_logs()
        if enviados:
            self._ui(self._status, self.lbl_logs,
                     f"{len(enviados)} log(s) de erro enviado(s) para o GitHub (branch '{reg.RAMO_LOGS}').", True)
        else:
            self._ui(self._status, self.lbl_logs, *texto_logs_guardados(pendentes, erro))

    # ---- botões
    def _clicar_atualizar(self):
        info = self.info_atualizacao
        if not info or info.get("status") != "disponivel":
            return
        if not messagebox.askyesno("Atualizar", "Baixar a versão nova do GitHub agora?\nA sua configuração (config.local.json) não será mudada."):
            return

        def tarefa():
            with self._trava:
                self._atualizando = True
                self._fim_atualizacao.clear()
            try:
                self._executar_atualizacao(info)
            finally:
                self._atualizando = False
                self._fim_atualizacao.set()

        self._em_segundo_plano(tarefa)

    def _reiniciar(self, sha, mudados):
        """A atualização mudou o launcher: mostra o aviso por ~1 s, abre a nova instância e fecha esta."""
        self._mostrar(f"{TEXTO_REINICIANDO} ({len(mudados)} arquivo(s) do launcher mudaram)")
        self._status(self.lbl_atualizacao, TEXTO_REINICIANDO, True)

        def agora():
            ok, msg = reiniciar_launcher(sha)
            if not ok:
                reg.gravar_log("launcher", "reinício depois da atualização falhou", msg)
                self._mostrar(msg + "\n" + MSG_REABRIR)
                return
            self._fechar_quando_livre(True)

        self.after(int(ESPERA_REINICIAR * 1000), agora)

    def _clicar_abrir(self):
        """Abre o app; se ele abrir, o launcher se fecha sozinho. Se não, fica aberto com o erro."""
        with self._trava:
            if self.abrindo:
                return
            self.abrindo = True               # daqui em diante, nenhuma autoatualização começa
            esperar = self._atualizando
        self.btn_abrir.configure(state="disabled", text="Abrindo o app...")
        self._mostrar(MSG_ESPERA_ATUALIZACAO if esperar else "Abrindo o app...")

        def tarefa():
            try:
                self._fim_atualizacao.wait()  # atualização em andamento: espera terminar e então abre
                if esperar:
                    self._ui(self._mostrar, "Abrindo o app...")
                ok, msg = abrir_app()
            except Exception as e:
                ok, msg = False, f"Erro inesperado ao abrir o app: {e}\n\n{traceback.format_exc()}"
            self._ui(self._resultado_abrir, ok, msg)

        threading.Thread(target=tarefa, daemon=True).start()

    def _resultado_abrir(self, ok, msg):
        self.abrindo = False
        if ok:
            self._mostrar(msg + " Fechando o launcher...")
            self._fechar_quando_livre()
            return
        self.btn_abrir.configure(state="normal", text=self.TEXTO_ABRIR)
        caminho = reg.gravar_log("launcher", "o app não abriu", msg)
        curto, detalhes = erro_ao_abrir(msg, caminho)
        self._mostrar("O app não abriu. " + curto)
        self._janela_erro("O app não abriu", curto, detalhes)

    def _janela_erro(self, titulo, curto, detalhes):
        """Aviso de erro com a frase curta e os detalhes recolhidos (o messagebox não sabe recolher)."""
        j = tk.Toplevel(self, bg=COR_FUNDO, padx=20, pady=16)
        j.title(titulo)
        j.transient(self)
        tk.Label(j, text="⚠ " + titulo, fg=COR_AVISO, bg=COR_FUNDO, font=self.fontes["marca"], anchor="w").pack(fill="x")
        tk.Label(j, text=curto, fg=COR_TEXTO, bg=COR_FUNDO, font=self.fontes["texto"], anchor="w", justify="left",
                 wraplength=460).pack(fill="x", pady=(8, 4))
        DetalhesTk(j, self.fontes, COR_FUNDO).definir(detalhes)
        rodape = tk.Frame(j, bg=COR_FUNDO)
        rodape.pack(side="bottom", fill="x", pady=(12, 0))
        self._botao(rodape, "OK", j.destroy, destaque=True).pack_configure(side="right")
        j.bind("<Escape>", lambda _e: j.destroy())
        tema_janela.preparar_janela(j)
        return j

    def _fechar_quando_livre(self, avisou=False):
        """Fecha o launcher; se ainda houver uma tarefa rodando (pip, atualização), espera ela acabar."""
        if self.ocupado:
            if not avisou:
                self._mostrar("O launcher fecha quando terminar a tarefa em andamento.")
            self.after(500, self._fechar_quando_livre, True)
            return
        self.destroy()


def abrir_launcher_web():
    """Janela no visual novo (launcher_web.py, pywebview). Levanta exceção se não der."""
    import launcher_web
    launcher_web.iniciar()


def abrir_launcher_tk():
    """Janela Tkinter (a de sempre): reserva obrigatória, porque é o launcher que instala o pywebview."""
    if tk is None:
        print("O Tkinter não está instalado neste Python.")
        sys.exit(1)
    Launcher().mainloop()


# a detecção do WebView2 fica no tema_janela (o programa usa a mesma)
webview2_instalado = tema_janela.webview2_instalado
_CHAVE_WEBVIEW2 = tema_janela._CHAVE_WEBVIEW2


def motivo_sem_web(importar=None, webview2_instalado=None, webview2=None):
    """None se a janela web pode ser tentada; senão, (motivo, detalhes) para o log.
    (webview2 é o nome antigo de webview2_instalado: os dois valem.)"""
    importar = importar or __import__
    webview2_instalado = webview2_instalado or webview2
    try:
        importar("webview")
    except Exception as e:
        return (f"o pywebview não está instalado ou não carregou ({type(e).__name__}: {e})", traceback.format_exc())
    if webview2_instalado is None:
        webview2_instalado = tema_janela.webview2_instalado
    if not webview2_instalado():
        return ("o WebView2 (motor do Edge usado pela janela) não está instalado neste Windows",
                "Instale o 'Microsoft Edge WebView2 Runtime' (gratuito, da Microsoft).")
    return None


def main(argv=None, abrir_web=abrir_launcher_web, abrir_tk=abrir_launcher_tk, sem_web=motivo_sem_web):
    """Abre o launcher: o visual novo (pywebview) ou, se ele faltar ou falhar, a janela Tkinter.
    Devolve 'web', 'tk' ou 'config' (--preparar-config)."""
    argv = sys.argv[1:] if argv is None else argv
    ARGV[:] = list(argv)            # para o reinício depois de uma atualização (mesmos argumentos)
    if "--preparar-config" in argv or "--info-instalador" in argv:
        # Chamado pelo instalador (instalar.ps1): resposta em JSON só com ASCII, para o PowerShell ler
        # sem problema de acentos. O --info-instalador é o nome que o instalador antigo usava.
        print(json.dumps(preparar_config(), ensure_ascii=True))
        return "config"
    reg.instalar_ganchos("launcher")
    os.chdir(PASTA)
    if "--tk" not in argv:
        problema = sem_web()
        if problema is None:
            try:
                abrir_web()
                return "web"
            except Exception as e:
                problema = (f"a janela web do launcher não abriu ({type(e).__name__}: {e})", traceback.format_exc())
        # Sem o pywebview (ainda não instalado) é o caminho normal da 1ª vez: sem log de erro
        if not problema[0].startswith("o pywebview não está instalado"):
            reg.gravar_log("launcher", "Launcher web indisponível: " + problema[0],
                           "O launcher abriu a janela Tkinter (reserva).\n\n" + problema[1])
    abrir_tk()
    return "tk"


if __name__ == "__main__":
    main()
