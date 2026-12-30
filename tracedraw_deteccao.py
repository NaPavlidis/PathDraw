"""Detecção do TraceDraw no PC, em QUALQUER forma de instalação (Python puro; toda a E/S passa por `Sistema`,
que os testes trocam por um falso).

Duas perguntas:
  1. ONDE está o `mcp-window.json` (a conexão da janela aberta)? Pastas de preferências possíveis, na ordem:
     TRACEDRAW_CONFIG_DIR; a pasta indicada pelo usuário (`tracedraw_pasta` no config.local.json); %APPDATA%\\TraceDraw;
     na Store (MSIX) a escrita em %APPDATA% é virtualizada para
     %LOCALAPPDATA%\\Packages\\<PackageFamilyName>\\LocalCache\\Roaming\\TraceDraw (glob `*TraceDraw*` e o nome exato
     vindo do Get-AppxPackage); a pasta portátil `tracedraw-settings` ao lado de cada exe achado.
     Entre vários arquivos vale o MAIS RECENTE cujo pid está vivo e cuja porta responde.
  2. QUAL instalação existe? setup (Program Files, %LOCALAPPDATA%\\Programs, registro Uninstall/.tdraw), portátil (exe
     configurado), Store (Get-AppxPackage, sem listar WindowsApps; alias tracedraw-cli.exe), winget e chocolatey.
Só `abrir` abre o TraceDraw (chamada pelo cartão do launcher, tracedraw_abrir.py); a detecção só lê.
"""

from __future__ import annotations

import glob as _glob
import json
import os
import re
import shutil
import socket
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple

ARQUIVO_LINK = "mcp-window.json"
ARQUIVO_PREFERENCIAS = "settings.json"
PASTA_PORTATIL = "tracedraw-settings"
CHAVE_PASTA = "tracedraw_pasta"       # config.local.json: pasta indicada pelo usuário
CHAVE_EXE = "tracedraw_exe"
NOMES_EXE = ("tracedraw.exe", "tracedraw")
ALIAS_STORE = "tracedraw-cli.exe"


# ---------------------------------------------------------------- a E/S (trocada nos testes)
class Sistema:
    """Tudo o que toca o PC. Cada método é pequeno e nunca levanta."""

    def __init__(self, ambiente: Optional[Dict[str, str]] = None, sistema: Optional[str] = None):
        self.amb: Dict[str, str] = dict(os.environ if ambiente is None else ambiente)
        self.nome = sistema or ("windows" if os.name == "nt" else ("macos" if os.uname().sysname == "Darwin"
                                                                    else "linux"))

    def e_arquivo(self, c: str) -> bool:
        return os.path.isfile(c)

    def e_pasta(self, c: str) -> bool:
        return os.path.isdir(c)

    def glob(self, padrao: str) -> List[str]:
        try:
            return sorted(_glob.glob(padrao))
        except Exception:
            return []

    def ler_json(self, c: str) -> Any:
        try:
            with open(c, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def modificado(self, c: str) -> float:
        try:
            return os.path.getmtime(c)
        except OSError:
            return 0.0

    def which(self, nome: str) -> Optional[str]:
        try:
            return shutil.which(nome)
        except Exception:
            return None

    def pid_vivo(self, pid: Any) -> Optional[bool]:
        """True/False, ou None se não deu para saber (sem pid no arquivo)."""
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            return None
        if pid <= 0:
            return None
        try:
            if os.name == "nt":
                import ctypes
                k = ctypes.windll.kernel32  # type: ignore[attr-defined]
                h = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
                if not h:
                    return k.GetLastError() == 5             # 5 = acesso negado: existe
                try:
                    codigo = ctypes.c_ulong()
                    ok = k.GetExitCodeProcess(h, ctypes.byref(codigo))
                    return bool(ok) and codigo.value == 259  # STILL_ACTIVE
                finally:
                    k.CloseHandle(h)
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except Exception:
            return None

    def porta_responde(self, porta: int, timeout: float = 1.0) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", int(porta)), timeout=timeout):
                return True
        except (OSError, ValueError):
            return False

    def processos(self) -> Optional[Dict[int, str]]:
        """{pid: nome do exe} de tudo o que está rodando no Windows, ou None se não deu para saber."""
        if self.nome != "windows" or os.name != "nt":
            return None
        try:
            r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                               timeout=20, stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            return None
        return ler_tasklist(r.stdout or "") if r.returncode == 0 else None

    def iniciar(self, comando: List[str], pasta: str = "") -> Tuple[bool, str]:
        """Abre um programa independente deste (fechar o launcher não o fecha), sem ativar a janela dele se o
        programa respeitar o pedido do Windows (SW_SHOWNOACTIVATE). Devolve (ok, erro)."""
        if self.nome != "windows" or os.name != "nt":
            return False, "só dá para abrir o TraceDraw no Windows"
        try:
            info = subprocess.STARTUPINFO()  # type: ignore[attr-defined]
            info.dwFlags |= subprocess.STARTF_USESHOWWINDOW  # type: ignore[attr-defined]
            info.wShowWindow = 4                             # SW_SHOWNOACTIVATE
            subprocess.Popen(comando, cwd=pasta or None, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, startupinfo=info,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200))
            return True, ""
        except Exception as erro:
            return False, str(erro)

    def powershell(self, comando: str, timeout: float = 15.0) -> str:
        if self.nome != "windows":
            return ""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, creationflags=flags)
            return r.stdout or ""
        except Exception:
            return ""

    def registro_desinstalar(self) -> List[Dict[str, str]]:
        """Entradas Uninstall do Windows com 'TraceDraw' no nome: [{nome, local, versao, exe}] e o .tdraw."""
        saida: List[Dict[str, str]] = []
        try:
            import winreg  # type: ignore
        except ImportError:
            return saida
        raizes = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                  (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                  (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")]
        for raiz, caminho in raizes:
            try:
                with winreg.OpenKey(raiz, caminho) as chave:
                    n = winreg.QueryInfoKey(chave)[0]
                    for i in range(n):
                        try:
                            with winreg.OpenKey(chave, winreg.EnumKey(chave, i)) as sub:
                                def val(k: str) -> str:
                                    try:
                                        return str(winreg.QueryValueEx(sub, k)[0] or "")
                                    except OSError:
                                        return ""
                                nome = val("DisplayName")
                                if "tracedraw" in nome.lower():
                                    saida.append({"nome": nome, "local": val("InstallLocation"),
                                                  "versao": val("DisplayVersion"), "icone": val("DisplayIcon")})
                        except OSError:
                            continue
            except OSError:
                continue
        for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(raiz, r"Software\Classes\TraceDraw.Document\shell\open\command") as chave:
                    valor = str(winreg.QueryValueEx(chave, "")[0] or "")
                m = re.match(r'\s*"([^"]+)"|\s*(\S+)', valor)
                if m:
                    saida.append({"nome": "TraceDraw (.tdraw)", "local": "", "versao": "",
                                  "icone": m.group(1) or m.group(2)})
            except OSError:
                continue
        return saida


def ler_tasklist(texto: str) -> Optional[Dict[int, str]]:
    """A saída de `tasklist /FO CSV /NH` -> {pid: nome}. Nada legível = None (não dá para concluir nada)."""
    saida: Dict[int, str] = {}
    for linha in texto.splitlines():
        m = re.match(r'\s*"([^"]+)","(\d+)"', linha)
        if m:
            saida[int(m.group(2))] = m.group(1)
    return saida or None


# ---------------------------------------------------------------- instalações
def _versao_da_pasta(texto: str) -> str:
    """'EmpresaX.TraceDraw_0.61.0.0_x64__abc' -> '0.61.0.0'."""
    m = re.search(r"_(\d+(?:\.\d+)+)_", texto or "")
    return m.group(1) if m else ""


def _juntar(sis: Sistema, *partes: str) -> str:
    # o separador do Windows também nos testes feitos em Linux
    if sis.nome == "windows" and os.name != "nt":
        return "\\".join(p.rstrip("\\/") if i < len(partes) - 1 else p for i, p in enumerate(partes))
    return os.path.join(*partes)


def _pasta_de(sis: Sistema, caminho: str) -> str:
    if sis.nome == "windows" and os.name != "nt":
        return caminho.rsplit("\\", 1)[0] if "\\" in caminho else os.path.dirname(caminho)
    return os.path.dirname(caminho)


def pacotes_store(sis: Sistema) -> List[Dict[str, str]]:
    """Get-AppxPackage *TraceDraw*: [{familia, versao, local, nome}] (sem listar a pasta WindowsApps)."""
    texto = sis.powershell(
        "Get-AppxPackage *TraceDraw* | Select-Object Name,PackageFamilyName,Version,InstallLocation "
        "| ConvertTo-Json -Compress")
    texto = (texto or "").strip()
    if not texto:
        return []
    try:
        dados = json.loads(texto)
    except ValueError:
        return []
    if isinstance(dados, dict):
        dados = [dados]
    saida = []
    for d in dados if isinstance(dados, list) else []:
        if not isinstance(d, dict):
            continue
        saida.append({"nome": str(d.get("Name") or ""), "familia": str(d.get("PackageFamilyName") or ""),
                      "versao": str(d.get("Version") or ""), "local": str(d.get("InstallLocation") or "")})
    return saida


def achar_instalacoes(cfg: Optional[Dict[str, Any]] = None, sis: Optional[Sistema] = None,
                      usar_powershell: bool = True) -> List[Dict[str, Any]]:
    """Todas as instalações achadas: [{forma, exe, versao, local, familia}] (sem repetir). `forma`: 'configurado'
    (caminho do config.local.json / PATHDRAW_TRACEDRAW: setup ou portátil), 'setup', 'portatil', 'store', 'winget',
    'chocolatey', 'registro', 'path'. `exe` pode ser '' (Store: o exe fica em WindowsApps, que não é listável)."""
    sis = sis or Sistema()
    cfg = cfg or {}
    amb = sis.amb
    achadas: List[Dict[str, Any]] = []
    vistos = set()

    def adicionar(forma: str, exe: str = "", versao: str = "", local: str = "", familia: str = "") -> None:
        chave = (exe or local or familia).lower()
        if not chave or chave in vistos:
            return
        if forma == "store" and not exe and any(a["forma"] == "store" for a in achadas):
            return                        # alias/pasta do pacote só valem se a Store ainda não foi achada
        vistos.add(chave)
        achadas.append({"forma": forma, "exe": exe, "versao": versao, "local": local, "familia": familia})

    def pasta_portatil(exe: str) -> bool:
        return sis.e_pasta(_juntar(sis, _pasta_de(sis, exe), PASTA_PORTATIL))

    for origem in (str(cfg.get(CHAVE_EXE) or ""), amb.get("PATHDRAW_TRACEDRAW", "")):
        if origem and sis.e_arquivo(origem):
            adicionar("portatil" if pasta_portatil(origem) else "configurado", origem, local=_pasta_de(sis, origem))
    for nome in NOMES_EXE:
        c = sis.which(nome)
        if c:
            adicionar("path", c, local=_pasta_de(sis, c))
    # padrão do setup
    base: List[str] = []
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        if amb.get(var):
            base.append(_juntar(sis, amb[var], "TraceDraw", "tracedraw.exe"))
    if amb.get("LOCALAPPDATA"):
        base.append(_juntar(sis, amb["LOCALAPPDATA"], "Programs", "TraceDraw", "tracedraw.exe"))
    for c in base:
        if sis.e_arquivo(c):
            adicionar("setup", c, local=_pasta_de(sis, c))
    # registro (Uninstall e .tdraw)
    for e in sis.registro_desinstalar():
        icone = (e.get("icone") or "").split(",")[0].strip().strip('"')
        exe = icone if icone.lower().endswith(".exe") and sis.e_arquivo(icone) else ""
        if not exe and e.get("local"):
            c = _juntar(sis, e["local"], "tracedraw.exe")
            exe = c if sis.e_arquivo(c) else ""
        adicionar("registro", exe, e.get("versao", ""), e.get("local", "") or (_pasta_de(sis, exe) if exe else ""))
    # winget / chocolatey
    if amb.get("LOCALAPPDATA"):
        for c in sis.glob(_juntar(sis, amb["LOCALAPPDATA"], "Microsoft", "WinGet", "Packages", "*TraceDraw*",
                                   "tracedraw.exe")):
            adicionar("winget", c, local=_pasta_de(sis, c))
    if amb.get("ChocolateyInstall"):
        for c in sis.glob(_juntar(sis, amb["ChocolateyInstall"], "lib", "*tracedraw*", "tools", "tracedraw.exe")):
            adicionar("chocolatey", c, local=_pasta_de(sis, c))
    # Store (MSIX)
    if usar_powershell:
        for p in pacotes_store(sis):
            exe = _juntar(sis, p["local"], "tracedraw.exe") if p["local"] else ""
            adicionar("store", exe, p["versao"] or _versao_da_pasta(p["local"]), p["local"], p["familia"])
    if amb.get("LOCALAPPDATA"):
        alias = _juntar(sis, amb["LOCALAPPDATA"], "Microsoft", "WindowsApps", ALIAS_STORE)
        if sis.e_arquivo(alias):
            adicionar("store", "", local=alias)            # o alias é a prova da Store; o exe não é listável
        for pacote in sis.glob(_juntar(sis, amb["LOCALAPPDATA"], "Packages", "*TraceDraw*")):
            adicionar("store", "", local=pacote, familia=pacote.replace("\\", "/").rsplit("/", 1)[-1])
    return achadas


# ---------------------------------------------------------------- onde procurar o mcp-window.json
def _com_subpastas(sis: Sistema, pasta: str) -> List[str]:
    """A pasta indicada à mão: ela mesma, <pasta>\\TraceDraw, <pasta>\\tracedraw-settings e a Roaming da Store."""
    return [pasta, _juntar(sis, pasta, "TraceDraw"), _juntar(sis, pasta, PASTA_PORTATIL),
            _juntar(sis, pasta, "LocalCache", "Roaming", "TraceDraw"),
            _juntar(sis, pasta, "Roaming", "TraceDraw")]


def pastas_de_conexao(cfg: Optional[Dict[str, Any]] = None, sis: Optional[Sistema] = None,
                      instalacoes: Optional[List[Dict[str, Any]]] = None) -> List[Tuple[str, str]]:
    """[(pasta, origem)] onde o mcp-window.json pode estar, sem repetir, na ordem de prioridade."""
    sis = sis or Sistema()
    cfg = cfg or {}
    amb = sis.amb
    saida: List[Tuple[str, str]] = []
    vistos = set()

    def add(pasta: str, origem: str) -> None:
        if pasta and pasta.lower() not in vistos:
            vistos.add(pasta.lower())
            saida.append((pasta, origem))

    if amb.get("TRACEDRAW_CONFIG_DIR"):
        add(amb["TRACEDRAW_CONFIG_DIR"], "TRACEDRAW_CONFIG_DIR")
    manual = str(cfg.get(CHAVE_PASTA) or "")
    if manual:
        for p in _com_subpastas(sis, manual):
            add(p, "pasta indicada por você")
    if sis.nome == "windows":
        if amb.get("APPDATA"):
            add(_juntar(sis, amb["APPDATA"], "TraceDraw"), "%APPDATA%\\TraceDraw")
        if amb.get("LOCALAPPDATA"):
            for p in sis.glob(_juntar(sis, amb["LOCALAPPDATA"], "Packages", "*TraceDraw*", "LocalCache", "Roaming",
                                      "TraceDraw")):
                add(p, "Store (MSIX, virtualizada)")
            for i in instalacoes or []:
                if i.get("familia"):
                    add(_juntar(sis, amb["LOCALAPPDATA"], "Packages", i["familia"], "LocalCache", "Roaming",
                                "TraceDraw"), "Store (MSIX, virtualizada)")
    elif sis.nome == "macos":
        if amb.get("HOME"):
            add(_juntar(sis, amb["HOME"], "Library", "Application Support", "TraceDraw"), "preferências do macOS")
    else:
        base = amb.get("XDG_CONFIG_HOME") or (os.path.join(amb["HOME"], ".config") if amb.get("HOME") else "")
        if base:
            add(os.path.join(base, "tracedraw"), "preferências do Linux")
    for i in instalacoes or []:
        if i.get("exe"):
            add(_juntar(sis, _pasta_de(sis, i["exe"]), PASTA_PORTATIL), "pasta portátil ao lado de %s" % i["exe"])
    return saida


def _ler_link(sis: Sistema, pasta: str) -> Optional[Dict[str, Any]]:
    dados = sis.ler_json(_juntar(sis, pasta, ARQUIVO_LINK))
    if not isinstance(dados, dict):
        return None
    try:
        porta = int(dados.get("port"))
    except (TypeError, ValueError):
        return None
    token = dados.get("token")
    if not (0 < porta < 65536) or not isinstance(token, str) or not token:
        return None
    return {"port": porta, "token": token, "pid": dados.get("pid")}


def opcao_ligada(sis: Sistema, pasta: str) -> Optional[bool]:
    dados = sis.ler_json(_juntar(sis, pasta, ARQUIVO_PREFERENCIAS))
    if not isinstance(dados, dict):
        return None
    return bool(dados.get("mcp_window", False))


class Deteccao:
    """O resultado: instalações, pastas olhadas (com o que havia em cada uma) e a conexão escolhida (ou None)."""

    def __init__(self) -> None:
        self.instalacoes: List[Dict[str, Any]] = []
        self.pastas: List[Dict[str, Any]] = []
        self.conexao: Optional[Dict[str, Any]] = None      # {port, token, pid, pasta, origem}
        self.opcao_desligada = False                       # alguma pasta tem settings.json com a opção desligada

    def pastas_texto(self) -> str:
        return "; ".join(p["pasta"] for p in self.pastas) or "(nenhuma pasta conhecida)"


def detectar(cfg: Optional[Dict[str, Any]] = None, sis: Optional[Sistema] = None,
             usar_powershell: bool = True, instalacoes: Optional[List[Dict[str, Any]]] = None) -> Deteccao:
    """Acha instalações e a melhor conexão: entre os mcp-window.json existentes, o mais recente com pid vivo e
    porta respondendo; se nenhum responde, o mais recente com pid vivo (a porta pode demorar), senão nenhum.
    `instalacoes`: as já achadas há pouco (não procura de novo; usado enquanto o TraceDraw abre)."""
    sis = sis or Sistema()
    d = Deteccao()
    d.instalacoes = achar_instalacoes(cfg, sis, usar_powershell) if instalacoes is None else list(instalacoes)
    candidatos = []
    for pasta, origem in pastas_de_conexao(cfg, sis, d.instalacoes):
        arquivo = _juntar(sis, pasta, ARQUIVO_LINK)
        link = _ler_link(sis, pasta)
        info: Dict[str, Any] = {"pasta": pasta, "origem": origem, "existe_pasta": sis.e_pasta(pasta),
                                "tem_link": sis.e_arquivo(arquivo), "link": bool(link), "pid_vivo": None,
                                "porta": None, "opcao": opcao_ligada(sis, pasta)}
        if info["opcao"] is False:
            d.opcao_desligada = True
        if link:
            info["pid_vivo"] = sis.pid_vivo(link.get("pid"))
            info["porta"] = sis.porta_responde(link["port"])
            info["mtime"] = sis.modificado(arquivo)
            candidatos.append((info, link))
        d.pastas.append(info)
    # (pid não morto, porta responde, mais recente)
    candidatos = [(i, l) for i, l in candidatos if i["pid_vivo"] is not False]
    candidatos.sort(key=lambda c: (bool(c[0]["porta"]), c[0].get("mtime", 0.0)), reverse=True)
    for info, link in candidatos:
        if info["porta"]:
            d.conexao = dict(link, pasta=info["pasta"], origem=info["origem"])
            break
    return d


# ---------------------------------------------------------------- aberto ou fechado
def esta_aberto(d: Deteccao, sis: Sistema) -> Optional[bool]:
    """O TraceDraw está aberto? Pela lista de processos do Windows (com o MCP desligado também conta) E pelo arquivo de
    conexão com o pid vivo. O Windows reaproveita pids: um arquivo velho cujo pid hoje é de outro programa só conta se
    a porta dele responder. None = não deu para saber (a lista falhou e não há arquivo de conexão vivo)."""
    procs = sis.processos()
    nomes = {NOMES_EXE[0]} | {re.split(r"[\\/]", exe)[-1].lower()
                              for exe in (exe_para_abrir(i, sis) for i in d.instalacoes) if exe}
    if procs is not None and any(n.lower() in nomes for n in procs.values()):
        return True
    for p in d.pastas:
        if p["link"] and p["pid_vivo"] is True and (procs is None or p["porta"]):
            return True
    return None if procs is None else False


def situacao_sem_conexao(d: Deteccao, aberto: Optional[bool]) -> str:
    """Sem conversa com a janela: 'nao_instalado', 'fechado', 'mcp_desligado', 'nao_respondeu' ou 'indefinido'."""
    if aberto:
        if any(p["link"] and p["pid_vivo"] is not False for p in d.pastas):
            return "nao_respondeu"             # a opção está ligada (o arquivo existe), mas a porta não responde
        opcoes = [p["opcao"] for p in d.pastas if p["opcao"] is not None]
        return "nao_respondeu" if opcoes and all(opcoes) else "mcp_desligado"      # a opção vem desligada
    if not d.instalacoes:
        return "nao_instalado"
    return "indefinido" if aberto is None else "fechado"


# ---------------------------------------------------------------- abrir o TraceDraw
# da forma mais direta para a menos direta (o PATH pode ser só o atalho do Chocolatey/winget)
ORDEM_ABRIR = ("configurado", "portatil", "setup", "registro", "winget", "chocolatey", "path", "store")


def exe_para_abrir(i: Dict[str, Any], sis: Sistema) -> str:
    """O executável do TraceDraw desta instalação, ou ''. O caminho que o usuário configurou vale com qualquer nome; nas
    outras formas só `tracedraw`: o ícone do registro Uninstall pode ser o DESINSTALADOR (unins000.exe)."""
    exe = i.get("exe") or ""
    if i["forma"] == "store":
        return ""                              # o exe da Store não abre direto: só pelo AUMID
    if i["forma"] in ("configurado", "portatil") or re.search(r"(^|[\\/])tracedraw(\.exe|\.cmd|\.bat)?$", exe, re.I):
        return exe
    vizinho = _juntar(sis, i["local"], "tracedraw.exe") if i.get("local") else ""
    return vizinho if vizinho and sis.e_arquivo(vizinho) else ""


def aumids_store(sis: Sistema, familias: List[str]) -> List[str]:
    """Os AppUserModelID (<PackageFamilyName>!<App>) do TraceDraw da Store. Só devolve o que o Windows informou:
    um AUMID inventado faria o Explorer abrir outra coisa."""
    texto = sis.powershell("Get-StartApps | Where-Object { $_.AppID -like '*TraceDraw*!*' } "
                           "| ForEach-Object { $_.AppID }")
    ids = [l.strip() for l in (texto or "").splitlines() if "!" in l]
    if not ids:
        texto = sis.powershell("Get-AppxPackage *TraceDraw* | ForEach-Object { $f = $_.PackageFamilyName; "
                               "(Get-AppxPackageManifest $_).Package.Applications.Application "
                               "| ForEach-Object { $f + '!' + $_.Id } }")
        ids = [l.strip() for l in (texto or "").splitlines() if "!" in l]
    ids = [i for i in ids if re.match(r"^[\w.\-]+![\w.\-]+$", i) and "cli" not in i.split("!", 1)[1].lower()]
    donos = [f.lower() for f in familias if f]
    return sorted(set(ids), key=lambda i: (i.split("!", 1)[0].lower() not in donos, i))


def abrir(instalacoes: List[Dict[str, Any]], sis: Sistema) -> Tuple[bool, str]:
    """Abre o TraceDraw (sem documento) pela primeira instalação que funcionar. Quem chama já conferiu que ele não está
    aberto. Devolve (ok, o que foi tentado/erro, para os detalhes)."""
    erros = []
    ordem = {f: n for n, f in enumerate(ORDEM_ABRIR)}
    for i in sorted(instalacoes, key=lambda i: ordem.get(i["forma"], len(ordem))):
        exe = exe_para_abrir(i, sis)
        if exe:
            ok, erro = sis.iniciar([exe], _pasta_de(sis, exe))
            if ok:
                return True, exe
            erros.append("%s: %s" % (exe, erro))
    da_store = [i for i in instalacoes if i["forma"] == "store"]
    if da_store:
        ids = aumids_store(sis, [i.get("familia") or "" for i in da_store])
        for aumid in ids[:1]:
            ok, erro = sis.iniciar(["explorer.exe", "shell:AppsFolder\\" + aumid])
            if ok:
                return True, aumid
            erros.append("%s: %s" % (aumid, erro))
        if not ids:
            erros.append("Microsoft Store: o Windows não informou o AppUserModelID do TraceDraw")
    return False, "\n".join(erros) or "nenhuma instalação com um executável conhecido"


# ---------------------------------------------------------------- texto para o usuário
NOMES_FORMA = {"setup": "instalador (setup)", "portatil": "versão portátil", "store": "Microsoft Store",
               "winget": "winget", "chocolatey": "Chocolatey", "registro": "instalação registrada no Windows",
               "path": "no PATH", "configurado": "caminho configurado"}


def descrever_instalacoes(instalacoes: List[Dict[str, Any]]) -> str:
    if not instalacoes:
        return "nenhuma instalação do TraceDraw encontrada"
    partes = []
    for i in instalacoes:
        t = NOMES_FORMA.get(i["forma"], i["forma"])
        if i.get("versao"):
            t += " v%s" % i["versao"]
        onde = i.get("exe") or i.get("local")
        if onde:
            t += " em %s" % onde
        partes.append(t)
    return "; ".join(partes)


def descrever_pastas(d: Deteccao) -> str:
    linhas = []
    for p in d.pastas:
        if p["link"]:
            estado = "arquivo de conexão achado"
            if p["pid_vivo"] is False:
                estado += " (o programa já fechou: arquivo velho)"
            elif p["porta"] is False:
                estado += " (a porta não responde)"
        elif p["tem_link"]:
            estado = "arquivo de conexão ilegível"
        elif p["existe_pasta"]:
            estado = "pasta existe, sem arquivo de conexão" + (" (opção MCP desligada)" if p["opcao"] is False else "")
        else:
            estado = "pasta não existe"
        linhas.append("%s [%s]: %s" % (p["pasta"], p["origem"], estado))
    return "\n".join(linhas)


def texto_diagnostico(d: Deteccao) -> str:
    """O bloco que o usuário manda de volta quando ainda falha: instalações + cada pasta olhada."""
    return "Instalações: %s\nPastas procuradas:\n%s" % (descrever_instalacoes(d.instalacoes), descrever_pastas(d))
