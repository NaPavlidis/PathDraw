"""Motor TraceDraw: o ENCAIXE do PathDraw na janela aberta do TraceDraw, pelo MCP.

Conexão (a mesma que a ponte oficial `tracedraw --mcp-window` faz): com a opção do TraceDraw
"Let AI agents on this computer edit the open drawing (MCP)" ligada (Options > Global > General), a janela
escuta numa porta de 127.0.0.1 e grava `mcp-window.json` (porta, token, pid) na pasta de preferências
(Windows: %APPDATA%\\TraceDraw; cópia portátil: a pasta `tracedraw-settings` ao lado do tracedraw.exe). Cada
mensagem JSON-RPC 2.0 vai num POST http://127.0.0.1:<porta>/mcp com `Authorization: Bearer <token>`, SEM proxy e
SEM o header Origin (a janela recusa os dois casos com 403). A janela some com o arquivo quando fecha ou quando a
opção é desligada.

Velocidade: cada etapa é UM `run_script` (custo fixo de ~6 ms cada): ler a seleção inteira (caixas, PathData,
id, nome, cor, contorno) num script e aplicar todas as posições e rotações do encaixe em outro. O script inteiro
é UM passo de desfazer no TraceDraw (Ctrl+Z uma vez).

Coordenadas do TraceDraw: mm, y para CIMA, origem no canto inferior esquerdo da página. O núcleo usa y para baixo
(y do núcleo = -y do TraceDraw, como no Corel), então os contornos (corel.PecaLida) e os pontos de referência
seguem a mesma conta da ponte do Corel.

Limitações conhecidas (TraceDraw v0.61): não há como mover objetos entre páginas por script, então as chapas
extras ficam LADO A LADO na mesma página (com aviso); o resto (base, SVG, adesivo...) fica para depois.
Python puro (urllib); o transporte por stdio (`tracedraw --mcp`, sem janela) serve aos testes.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import corel
import motor as motor_base
import registro_tempo as rt
import tracedraw_deteccao as det
from nesting import Peca, Resultado
from nesting.centralizar import deslocamento_centro
from nesting.contorno import Cancelado
from nesting.geometria import (TOLERANCIA_PADRAO, achatar_bezier, area_assinada, limpar_anel,
                               montar_poligonos, retangulo)

ARQUIVO_LINK = "mcp-window.json"
ARQUIVO_PREFERENCIAS = "settings.json"
PASTA_PORTATIL = "tracedraw-settings"
CHAVE_OPCAO = "mcp_window"
TIMEOUT_PADRAO = 60.0          # segundos por pedido (a janela espera até 120 s pelo próprio quadro)
TIMEOUT_CONFERIR = 5.0         # a conferência da janela/launcher é rápida
DISTANCIA_CHAPAS = 20.0        # mm entre chapas lado a lado (o mesmo do Corel)
NOME_CAMADA_SOBRA = corel.NOME_CAMADA_SOBRA
LARGURA_LINHA_SOBRA = corel.LARGURA_LINHA_SOBRA
VERSAO_PROTOCOLO = "2024-11-05"

NOME_OPCAO = "Let AI agents on this computer edit the open drawing"
MSG_FECHADO = ("O TraceDraw não está aberto, ou a opção \"%s\" está desligada. Abra o TraceDraw, ligue a opção "
               "em Options > Global > General e clique em Atualizar." % NOME_OPCAO)
MSG_OPCAO_DESLIGADA = ("A opção \"%s\" do TraceDraw está desligada. Ligue em Options > Global > General "
                       "(o PathDraw só fala com o desenho aberto com ela ligada) e clique em Atualizar." % NOME_OPCAO)
MSG_SEM_RESPOSTA = ("O TraceDraw não respondeu a tempo (a janela pode estar ocupada com uma caixa de diálogo "
                    "aberta). Feche os diálogos do TraceDraw e tente de novo.")
MSG_RECUSOU = ("O TraceDraw recusou a conexão (token trocado). Desligue e ligue de novo a opção \"%s\" ou "
               "reabra o TraceDraw." % NOME_OPCAO)
# só no plano B: as páginas das chapas falharam (o %s é o motivo), tudo foi desfeito e refeito lado a lado
AVISO_LADO_A_LADO = ("Não consegui separar as chapas em páginas no TraceDraw (%s). Desfiz essa tentativa e deixei "
                     "as chapas lado a lado na mesma página; nenhuma peça foi perdida.")
MSG_SEM_DOCUMENTO = "Não há desenho aberto no TraceDraw."
MSG_ANTIGA = ("Esta versão do TraceDraw%s é antiga demais para o PathDraw: ela responde pelo MCP, mas não tem a "
              "ferramenta run_script. Atualize o TraceDraw (Microsoft Store ou instalador) e abra de novo.")
ARQUIVO_CONFIG_LOCAL = "config.local.json"


class ErroTraceDraw(corel.ErroCorel):
    """Erro do TraceDraw com a mensagem para o usuário (vira ok=False, como os erros do Corel)."""


def _uma_linha(erro: Any, limite: int = 120) -> str:
    """O erro numa linha curta (para a mensagem; o texto inteiro vai no diagnóstico ou no log)."""
    linha = (str(erro).strip().splitlines() or [""])[0]
    return linha if len(linha) <= limite else linha[:limite - 1].rstrip() + "…"


class _PaginasNaoBateu(ErroTraceDraw):
    """O script terminou, mas as páginas criadas não bateram com o esperado (então se desfaz)."""


# ---------------------------------------------------------------- onde estão as coisas no PC
def pasta_preferencias(ambiente: Optional[Dict[str, str]] = None, exe: Optional[str] = None,
                       sistema: Optional[str] = None) -> Optional[str]:
    """A pasta de preferências do TraceDraw (a mesma regra do programa): TRACEDRAW_CONFIG_DIR; a pasta portátil
    ao lado do executável; no Windows %APPDATA%\\TraceDraw; no macOS ~/Library/Application Support/TraceDraw;
    senão $XDG_CONFIG_HOME/tracedraw (ou ~/.config/tracedraw)."""
    amb = os.environ if ambiente is None else ambiente
    sistema = sistema or ("windows" if os.name == "nt" else ("macos" if os.uname().sysname == "Darwin"
                                                               else "linux"))
    if amb.get("TRACEDRAW_CONFIG_DIR"):
        return amb["TRACEDRAW_CONFIG_DIR"]
    if exe:
        portatil = os.path.join(os.path.dirname(exe), PASTA_PORTATIL)
        if os.path.isdir(portatil):
            return portatil
    if sistema == "windows":
        return os.path.join(amb["APPDATA"], "TraceDraw") if amb.get("APPDATA") else None
    if sistema == "macos":
        return os.path.join(amb["HOME"], "Library", "Application Support", "TraceDraw") if amb.get("HOME") else None
    base = amb.get("XDG_CONFIG_HOME") or (os.path.join(amb["HOME"], ".config") if amb.get("HOME") else None)
    return os.path.join(base, "tracedraw") if base else None


def _ler_json(caminho: str) -> Optional[Any]:
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def ler_link(pasta: Optional[str]) -> Optional[Dict[str, Any]]:
    """{'port', 'token', 'pid'} do mcp-window.json, ou None (TraceDraw fechado ou opção desligada)."""
    if not pasta:
        return None
    dados = _ler_json(os.path.join(pasta, ARQUIVO_LINK))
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


def opcao_ligada(pasta: Optional[str]) -> Optional[bool]:
    """A opção MCP nas preferências (settings.json): True/False, ou None se não deu para ler."""
    if not pasta:
        return None
    dados = _ler_json(os.path.join(pasta, ARQUIVO_PREFERENCIAS))
    if not isinstance(dados, dict):
        return None
    return bool(dados.get(CHAVE_OPCAO, False))


def _registro_comando(winreg: Any = None) -> Optional[str]:
    """O tracedraw.exe do comando 'abrir' do .tdraw no registro do Windows (instalador), ou None."""
    try:
        if winreg is None:
            import winreg as _w  # type: ignore
            winreg = _w
    except ImportError:
        return None
    for raiz in (getattr(winreg, "HKEY_CURRENT_USER", None), getattr(winreg, "HKEY_LOCAL_MACHINE", None)):
        if raiz is None:
            continue
        try:
            with winreg.OpenKey(raiz, r"Software\Classes\TraceDraw.Document\shell\open\command") as chave:
                valor, _ = winreg.QueryValueEx(chave, "")
        except OSError:
            continue
        m = re.match(r'\s*"([^"]+)"|\s*(\S+)', str(valor or ""))
        if m:
            return m.group(1) or m.group(2)
    return None


def achar_executavel(cfg: Optional[Dict[str, Any]] = None, ambiente: Optional[Dict[str, str]] = None,
                     existe: Callable[[str], bool] = os.path.isfile, which: Callable[[str], Optional[str]] = shutil.which,
                     registro: Callable[[], Optional[str]] = _registro_comando) -> Optional[str]:
    """O tracedraw.exe: 'tracedraw_exe' do config.local.json, PATHDRAW_TRACEDRAW, o PATH, o registro (instalador)
    e as pastas padrão (Arquivos de Programas e %LOCALAPPDATA%\\Programs). None = não achou."""
    amb = os.environ if ambiente is None else ambiente
    candidatos = [str((cfg or {}).get("tracedraw_exe") or ""), amb.get("PATHDRAW_TRACEDRAW", "")]
    for nome in ("tracedraw.exe", "tracedraw"):
        try:
            candidatos.append(which(nome) or "")
        except Exception:
            pass
    try:
        candidatos.append(registro() or "")
    except Exception:
        pass
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        if amb.get(var):
            candidatos.append(os.path.join(amb[var], "TraceDraw", "tracedraw.exe"))
    if amb.get("LOCALAPPDATA"):
        candidatos.append(os.path.join(amb["LOCALAPPDATA"], "Programs", "TraceDraw", "tracedraw.exe"))
    for c in candidatos:
        if c and existe(c):
            return c
    return None


# ---------------------------------------------------------------- transporte e cliente MCP
class TransporteHttp:
    """POST http://127.0.0.1:<porta>/mcp com o token; sem proxy e sem Origin (a janela recusaria)."""

    def __init__(self, porta: int, token: str, timeout: float = TIMEOUT_PADRAO):
        self.url = "http://127.0.0.1:%d/mcp" % int(porta)
        self.token = token
        self.timeout = float(timeout)
        # ProxyHandler({}) = nunca usa proxy (nem o do sistema/variáveis de ambiente)
        self._abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def enviar(self, mensagem: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        corpo = json.dumps(mensagem).encode("utf-8")
        pedido = urllib.request.Request(self.url, data=corpo, method="POST", headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self.token})
        try:
            with self._abridor.open(pedido, timeout=self.timeout) as resposta:
                status = resposta.status
                texto = resposta.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as erro:
            if erro.code == 403:
                raise ErroTraceDraw(MSG_RECUSOU)
            if erro.code == 503:
                raise ErroTraceDraw(MSG_SEM_RESPOSTA)
            raise ErroTraceDraw("O TraceDraw respondeu com erro HTTP %d." % erro.code)
        except (TimeoutError, OSError) as erro:
            texto_erro = str(getattr(erro, "reason", erro))
            if "timed out" in texto_erro.lower() or isinstance(erro, TimeoutError):
                raise ErroTraceDraw(MSG_SEM_RESPOSTA)
            raise ErroTraceDraw(MSG_FECHADO)
        if status == 202 or not texto.strip():
            return None
        try:
            return json.loads(texto)
        except ValueError:
            raise ErroTraceDraw("O TraceDraw mandou uma resposta que não entendi.")

    def fechar(self) -> None:
        pass


class TransporteStdio:
    """`tracedraw --mcp` (sem janela, um documento próprio): JSON-RPC uma linha por mensagem. Usado nos testes."""

    def __init__(self, comando: Sequence[str], timeout: float = TIMEOUT_PADRAO):
        self.timeout = float(timeout)
        self.p = subprocess.Popen(list(comando), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1)
        self._fila: "queue.Queue[Optional[str]]" = queue.Queue()
        threading.Thread(target=self._ler, name="tracedraw-stdio", daemon=True).start()

    def _ler(self) -> None:
        for linha in self.p.stdout:
            self._fila.put(linha)
        self._fila.put(None)

    def enviar(self, mensagem: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            self.p.stdin.write(json.dumps(mensagem) + "\n")
            self.p.stdin.flush()
        except OSError:
            raise ErroTraceDraw(MSG_FECHADO)
        if "id" not in mensagem:
            return None
        try:
            linha = self._fila.get(timeout=self.timeout)
        except queue.Empty:
            raise ErroTraceDraw(MSG_SEM_RESPOSTA)
        if linha is None:
            raise ErroTraceDraw(MSG_FECHADO)
        return json.loads(linha)

    def fechar(self) -> None:
        try:
            self.p.stdin.close()
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()


class ClienteMcp:
    """JSON-RPC 2.0 por cima de um transporte: initialize uma vez, tools/call, run_script."""

    def __init__(self, transporte: Any):
        self.t = transporte
        self._n = 0
        self.servidor: Dict[str, Any] = {}
        self.chamadas = 0                  # quantos pedidos foram feitos (os testes conferem o lote)

    def rpc(self, metodo: str, params: Optional[Dict[str, Any]] = None) -> Any:
        self._n += 1
        self.chamadas += 1
        resposta = self.t.enviar({"jsonrpc": "2.0", "id": self._n, "method": metodo, "params": params or {}})
        if resposta is None:
            raise ErroTraceDraw("O TraceDraw não respondeu ao pedido '%s'." % metodo)
        if "error" in resposta:
            erro = resposta["error"] or {}
            texto = str(erro.get("message") or erro)
            if erro.get("code") == -32000 and "Options" in texto:
                raise ErroTraceDraw(MSG_FECHADO)
            raise ErroTraceDraw("O TraceDraw recusou '%s': %s" % (metodo, texto))
        return resposta.get("result")

    def iniciar(self) -> Dict[str, Any]:
        r = self.rpc("initialize", {"protocolVersion": VERSAO_PROTOCOLO, "capabilities": {},
                                    "clientInfo": {"name": "PathDraw", "version": "1"}}) or {}
        self.servidor = dict(r.get("serverInfo") or {})
        try:
            self.t.enviar({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except ErroTraceDraw:
            pass
        return self.servidor

    def conferir_ferramentas(self) -> List[str]:
        """tools/list: confere que `run_script` existe (não depende da versão do TraceDraw). Versão antiga = erro
        claro. Devolve os nomes das ferramentas ([] se o servidor não listou)."""
        try:
            r = self.rpc("tools/list") or {}
        except ErroTraceDraw as erro:
            if "recusou 'tools/list'" in str(erro):
                raise ErroTraceDraw(MSG_ANTIGA % self._versao_texto())
            raise
        ferramentas = r.get("tools")
        if not isinstance(ferramentas, list):
            return []
        nomes = [str(t.get("name")) for t in ferramentas if isinstance(t, dict)]
        if "run_script" not in nomes:
            raise ErroTraceDraw(MSG_ANTIGA % self._versao_texto())
        return nomes

    def _versao_texto(self) -> str:
        v = str(self.servidor.get("version") or "")
        return (" (versão %s)" % v) if v else ""

    def ferramenta(self, nome: str, **argumentos: Any) -> str:
        r = self.rpc("tools/call", {"name": nome, "arguments": argumentos}) or {}
        texto = "".join(c.get("text", "") for c in r.get("content", []) if isinstance(c, dict))
        if r.get("isError"):
            raise ErroTraceDraw("O TraceDraw deu erro no script: %s" % texto.strip()[:500])
        return texto

    def script_json(self, fonte: str) -> Any:
        """Roda o script (que termina com print(JSON.stringify(...))) e devolve o JSON da última linha."""
        texto = self.ferramenta("run_script", source=fonte)
        linhas = [l for l in texto.splitlines() if l.strip()]
        if not linhas:
            raise ErroTraceDraw("O script do TraceDraw não devolveu nada.")
        try:
            return json.loads(linhas[-1])
        except ValueError:
            raise ErroTraceDraw("O script do TraceDraw devolveu algo inesperado: %s" % linhas[-1][:200])

    def fechar(self) -> None:
        self.t.fechar()


def cliente_da_janela(pasta: Optional[str] = None, timeout: float = TIMEOUT_PADRAO,
                      exe: Optional[str] = None) -> ClienteMcp:
    """O cliente da janela aberta (lê o mcp-window.json). Sem o arquivo: ErroTraceDraw com a mensagem certa
    (opção desligada, se as preferências disserem; senão TraceDraw fechado ou opção desligada)."""
    pasta = pasta if pasta is not None else pasta_preferencias(exe=exe)
    link = ler_link(pasta)
    if link is None:
        raise ErroTraceDraw(MSG_OPCAO_DESLIGADA if opcao_ligada(pasta) is False else MSG_FECHADO)
    return ClienteMcp(TransporteHttp(link["port"], link["token"], timeout))


# ---------------------------------------------------------------- detecção em qualquer instalação
def ler_config_local(pasta_programa: Optional[str] = None) -> Dict[str, Any]:
    """O config.local.json do PathDraw ({} se não existir)."""
    pasta_programa = pasta_programa or os.path.dirname(os.path.abspath(__file__))
    dados = det.Sistema().ler_json(os.path.join(pasta_programa, ARQUIVO_CONFIG_LOCAL))
    return dados if isinstance(dados, dict) else {}


def gravar_pasta_manual(pasta: str, pasta_programa: Optional[str] = None) -> Tuple[bool, str]:
    """Guarda a pasta que o usuário indicou ('' = esquecer), sem mexer nas outras chaves do config.local.json."""
    pasta_programa = pasta_programa or os.path.dirname(os.path.abspath(__file__))
    caminho = os.path.join(pasta_programa, ARQUIVO_CONFIG_LOCAL)
    dados = ler_config_local(pasta_programa)
    if pasta:
        dados[det.CHAVE_PASTA] = pasta
    else:
        dados.pop(det.CHAVE_PASTA, None)
    try:
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
    except OSError as erro:
        return False, "Não deu para guardar a pasta (%s)." % erro
    return True, ""


# Uma frase por situação, sem caminhos. Na janela do PathDraw (com "clique em Atualizar")...
FRASES_APP = {
    "nao_instalado": "O TraceDraw não foi encontrado neste PC.",
    "fechado": "O TraceDraw está fechado. Abra o TraceDraw e clique em Atualizar.",
    "mcp_desligado": ("O TraceDraw está aberto, mas a conexão está desligada. Ligue em Options > Global > General "
                      "e clique em Atualizar."),
    "nao_respondeu": ("O TraceDraw está aberto, mas não respondeu. Feche as caixas de diálogo dele e clique em "
                      "Atualizar."),
    "indefinido": ("O TraceDraw está fechado ou com a conexão desligada (Options > Global > General). Confira e "
                   "clique em Atualizar."),
}
# ... e no cartão do launcher ('abrindo' e 'falhou_abrir' são do tracedraw_abrir.py). O diagnóstico completo fica só
# nos detalhes recolhidos e no log.
FRASES_CARTAO = {
    "nao_instalado": "Não encontrado neste PC. É opcional.",
    "fechado": "Instalado e fechado.",
    "conectado": "Aberto e conectado%s.",
    "mcp_desligado": "Aberto, mas com a conexão desligada. Ligue no TraceDraw em Options > Global > General.",
    "nao_respondeu": "Aberto, mas não respondeu. Feche as caixas de diálogo dele e confira de novo.",
    "antiga": "Aberto, mas a versão%s é antiga demais. Atualize o TraceDraw.",
    "indefinido": "Instalado. Não deu para saber se está aberto.",
}
SITUACOES_NEUTRAS = ("nao_instalado", "fechado", "indefinido")      # não são erro nem sucesso


def mensagem_falha(d: "det.Deteccao", sis: Optional["det.Sistema"] = None) -> str:
    """O que dizer quando não há conexão: uma frase curta (o diagnóstico completo é o `texto_detalhes`)."""
    aberto = det.esta_aberto(d, sis or det.Sistema())
    return FRASES_APP[det.situacao_sem_conexao(d, aberto)]


def texto_detalhes(d: "det.Deteccao", extra: str = "") -> str:
    """O diagnóstico completo (detalhes recolhidos e log): instalações, cada pasta olhada e o que conferir."""
    partes = [extra] if extra else []
    partes.append(det.texto_diagnostico(d))
    if d.conexao is None:
        if d.opcao_desligada:
            partes.append("A opção \"%s\" está DESLIGADA nas preferências (Options > Global > General)." % NOME_OPCAO)
        partes.append("O que conferir: o TraceDraw está aberto? A opção \"%s\" está ligada (Options > Global > "
                      "General)? Se estiver tudo certo, use \"Indicar pasta\" no cartão do TraceDraw do launcher e "
                      "escolha a pasta de preferências do TraceDraw." % NOME_OPCAO)
    return "\n".join(partes)


def cliente_detectado(cfg: Optional[Dict[str, Any]] = None, timeout: float = TIMEOUT_PADRAO,
                      sis: Optional["det.Sistema"] = None) -> Tuple[ClienteMcp, "det.Deteccao"]:
    """O cliente da janela aberta, onde quer que o TraceDraw esteja instalado. Sem conexão: ErroTraceDraw com
    uma frase curta e o texto completo em `.diagnostico`."""
    cfg = ler_config_local() if cfg is None else cfg
    d = det.detectar(cfg, sis)
    if d.conexao is None:
        erro = ErroTraceDraw(mensagem_falha(d, sis))
        erro.diagnostico = texto_detalhes(d)      # type: ignore[attr-defined]
        raise erro
    c = d.conexao
    return ClienteMcp(TransporteHttp(c["port"], c["token"], timeout)), d


# ---------------------------------------------------------------- caminho SVG -> polilinhas
_RE_TOKENS = re.compile(r"[MmLlHhVvCcSsQqTtZzAa]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _quad_para_cubica(p0, q, p3):
    return ((p0[0] + 2.0 * (q[0] - p0[0]) / 3.0, p0[1] + 2.0 * (q[1] - p0[1]) / 3.0),
            (p3[0] + 2.0 * (q[0] - p3[0]) / 3.0, p3[1] + 2.0 * (q[1] - p3[1]) / 3.0))


def subcaminhos_svg(d: str, tolerancia: float = TOLERANCIA_PADRAO) -> List[Tuple[List[Tuple[float, float]], bool]]:
    """[(pontos, fechado)] do caminho SVG (M/L/H/V/C/S/Q/T/Z, absolutos e relativos), com as Béziers achatadas
    (erro máximo `tolerancia` mm). Coordenadas como vieram (as do TraceDraw: y para cima). Arco (A) vira reta até
    o ponto final (o TraceDraw não escreve arcos)."""
    tokens = _RE_TOKENS.findall(d or "")
    saida: List[Tuple[List[Tuple[float, float]], bool]] = []
    pontos: List[Tuple[float, float]] = []
    atual = (0.0, 0.0)
    inicio = (0.0, 0.0)
    ultimo_ctrl: Optional[Tuple[float, float]] = None
    ultimo_cmd = ""
    i, cmd = 0, ""

    def num() -> float:
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    def fechar_sub(fechado: bool) -> None:
        nonlocal pontos
        if pontos:
            saida.append((pontos, fechado))
        pontos = []

    while i < len(tokens):
        t = tokens[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                fechar_sub(True)
                atual = inicio
                ultimo_cmd, ultimo_ctrl = cmd, None
                continue
        elif not cmd:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = atual if rel else (0.0, 0.0)
        try:
            if c == "M":
                fechar_sub(False)
                atual = (ox + num(), oy + num())
                inicio = atual
                pontos = [atual]
                cmd = "l" if rel else "L"          # pares seguintes ao M são linhas
                ultimo_ctrl = None
            elif c == "L":
                atual = (ox + num(), oy + num())
                pontos.append(atual)
                ultimo_ctrl = None
            elif c == "H":
                atual = ((atual[0] if rel else 0.0) + num(), atual[1])
                pontos.append(atual)
                ultimo_ctrl = None
            elif c == "V":
                atual = (atual[0], (atual[1] if rel else 0.0) + num())
                pontos.append(atual)
                ultimo_ctrl = None
            elif c in "CS":
                if c == "C":
                    c1 = (ox + num(), oy + num())
                else:
                    c1 = ((2 * atual[0] - ultimo_ctrl[0], 2 * atual[1] - ultimo_ctrl[1])
                          if ultimo_ctrl and ultimo_cmd.upper() in "CS" else atual)
                c2 = (ox + num(), oy + num())
                fim = (ox + num(), oy + num())
                if not pontos:
                    pontos = [atual]
                pontos.extend(achatar_bezier(atual, c1, c2, fim, tolerancia))
                atual, ultimo_ctrl = fim, c2
            elif c in "QT":
                if c == "Q":
                    q = (ox + num(), oy + num())
                else:
                    q = ((2 * atual[0] - ultimo_ctrl[0], 2 * atual[1] - ultimo_ctrl[1])
                         if ultimo_ctrl and ultimo_cmd.upper() in "QT" else atual)
                fim = (ox + num(), oy + num())
                c1, c2 = _quad_para_cubica(atual, q, fim)
                if not pontos:
                    pontos = [atual]
                pontos.extend(achatar_bezier(atual, c1, c2, fim, tolerancia))
                atual, ultimo_ctrl = fim, q
            elif c == "A":
                for _ in range(5):
                    num()
                atual = (ox + num(), oy + num())
                pontos.append(atual)
                ultimo_ctrl = None
            else:
                i += 1
        except (IndexError, ValueError):
            break
        ultimo_cmd = cmd
    fechar_sub(False)
    return saida


def contorno_do_caminho(d: str, tolerancia: float = TOLERANCIA_PADRAO) -> Tuple[List[Any], List[Any]]:
    """(anéis fechados, linhas abertas) em mm com y para BAIXO (o y do TraceDraw com o sinal trocado), como
    corel.ler_curva devolve."""
    aneis: List[List[Tuple[float, float]]] = []
    linhas: List[List[Tuple[float, float]]] = []
    for pontos, fechado in subcaminhos_svg(d, tolerancia):
        pontos = [(x, -y) for x, y in pontos]
        if not fechado and len(pontos) > 2:
            fechado = abs(pontos[0][0] - pontos[-1][0]) < 1e-6 and abs(pontos[0][1] - pontos[-1][1]) < 1e-6
        anel = limpar_anel(pontos)
        if fechado and len(anel) >= 3 and abs(area_assinada(anel)) > 1e-9:
            aneis.append(anel)
        elif len(pontos) >= 2:
            linhas.append(pontos)
    return aneis, linhas


# ---------------------------------------------------------------- as formas lidas
class FormaTD:
    """Uma forma lida do TraceDraw (só dados; nada fica 'vivo'). Os nomes LeftX/TopY/SizeWidth/SizeHeight/
    StaticID/Name imitam os do Corel para corel.chave_forma/nome_forma e o cache funcionarem igual.
    LeftX/TopY = canto superior esquerdo da caixa (y para cima, como no Corel)."""

    __slots__ = ("id", "Name", "tipo", "LeftX", "TopY", "SizeWidth", "SizeHeight", "partes", "espessura",
                 "cor", "filhos")
    Locked = False
    RotationAngle = None

    def __init__(self, dados: Dict[str, Any]):
        self.id = int(dados["id"])
        self.Name = str(dados.get("nome") or "")
        self.tipo = str(dados.get("tipo") or "")
        x, y = float(dados.get("x") or 0.0), float(dados.get("y") or 0.0)
        self.SizeWidth = float(dados.get("w") or 0.0)
        self.SizeHeight = float(dados.get("h") or 0.0)
        self.LeftX, self.TopY = x, y + self.SizeHeight
        # o caminho de cada parte (um grupo: um por objeto de dentro, para um não virar furo do outro)
        self.partes: List[str] = [p for p in (dados.get("partes") or []) if isinstance(p, str)]
        self.espessura = max(0.0, float(dados.get("esp") or 0.0))
        self.cor = str(dados.get("cor") or "")
        self.filhos = int(dados.get("filhos") or 0)

    @property
    def StaticID(self) -> int:
        return self.id

    def __repr__(self) -> str:
        return "FormaTD(%d, %s)" % (self.id, self.tipo)


# ---------------------------------------------------------------- os scripts (um por etapa)
# Lê as formas (seleção, página inteira ou os filhos de grupos) numa chamada só. Ignora as de camada travada
# (como o Corel ignora as travadas) e as que não estão na página ativa.
JS_LER = r"""
const P = %(params)s;
const pg = ActivePage;
const camada = {};
pg.Layers.forEach(l => { const t = l.Locked; l.Shapes.ids.forEach(id => { camada[id] = t; }); });
function partes(s, prof) {
  if (s.Type === 'Group' && prof < 20) {
    let out = [];
    s.Children.forEach(c => { out = out.concat(partes(new Shape(c.id), prof + 1)); });
    return out;
  }
  try { const d = s.PathData; return d ? [d] : []; } catch (e) { return []; }
}
function ler(id, filho) {
  const s = new Shape(id);
  const b = s.Bounds;
  const f = {id: id, nome: s.Name, tipo: s.Type, x: b.left, y: b.bottom, w: b.width, h: b.height};
  if (P.caminhos) f.partes = partes(s, 0);
  try { f.esp = s.Outline.Width || 0; } catch (e) { f.esp = 0; }
  try { f.cor = s.Fill.UniformColor.Hex; } catch (e) { f.cor = ''; }
  if (f.tipo === 'Group') { try { f.filhos = s.Children.length; } catch (e) { f.filhos = 0; } }
  return f;
}
let ids, travadas = 0, fora = 0, saida = [];
if (P.filhos_de) {
  ids = [];
  P.filhos_de.forEach(g => { new Shape(g).Children.forEach(c => ids.push(c.id)); });
} else if (P.pagina_inteira) {
  ids = Object.keys(camada).map(Number);
} else {
  ids = ActiveDocument.Selection.ids;
}
ids.forEach(id => {
  if (!P.filhos_de) {
    if (!(id in camada)) { fora++; return; }
    if (camada[id]) { travadas++; return; }
  }
  saida.push(ler(id));
});
const ids_pagina = Object.keys(camada);
print(JSON.stringify({pagina: {w: pg.SizeWidth, h: pg.SizeHeight, nome: pg.Name}, documento: ActiveDocument.Name,
  selecionadas: ActiveDocument.Selection.ids.length, na_pagina: ids_pagina.length,
  formas: saida, travadas: travadas, fora: fora}));
"""

# Aplica o encaixe inteiro: cópias, giros, movimentos e a marca da sobra (um passo de desfazer).
JS_APLICAR = r"""
const D = %(dados)s;
const pg = ActivePage;
if (D.ajustar) pg.SetSize(D.w, D.h);
const novos = {};
D.copias.forEach(c => { novos[c.chave] = new Shape(c.de).Duplicate(0, 0).id; });
let feitas = 0;
const t0 = Date.now();
const grupos = [];                       // chapa -> ids das formas dela (peças e sobra)
D.itens.forEach(it => {
  const s = new Shape(it.id !== null ? it.id : novos[it.chave]);
  (grupos[it.chapa] = grupos[it.chapa] || []).push(s.id);
  if (it.modo === 'caixa') {
    if (it.ang) s.Rotate(it.ang);
    const b = s.Bounds;
    s.Move(it.ax - b.left, it.ay - b.top);
  } else {
    const b = s.Bounds;
    let rx = b.left + it.rx, ry = b.top + it.ry;
    if (it.ang) {
      const cx = b.centerX, cy = b.centerY, a = it.ang * Math.PI / 180;
      s.Rotate(it.ang);
      const dx = rx - cx, dy = ry - cy;
      rx = cx + dx * Math.cos(a) - dy * Math.sin(a);
      ry = cy + dx * Math.sin(a) + dy * Math.cos(a);
    }
    s.Move(it.ax - rx, it.ay - ry);
  }
  feitas++;
});
let sobras = 0, erro_sobra = '';
if (D.sobras.length) {
  try {
    const ativa = pg.ActiveLayer;
    const cam = pg.Layers.Find(D.camada_sobra) || pg.CreateLayer(D.camada_sobra);
    D.sobras.forEach(r => {
      const q = cam.CreateRectangle(r.x, r.y, r.w, r.h);
      q.Fill.ApplyNoFill();
      q.Outline.SetProperties(D.linha_sobra, Color.RGB(220, 38, 38));
      q.Name = r.nome;
      (grupos[r.chapa] = grupos[r.chapa] || []).push(q.id);
      sobras++;
    });
    ativa.Activate();
  } catch (e) { erro_sobra = String(e); }
}
const t1 = Date.now();
// Uma página por chapa: Page.Duplicate copia a página inteira (nomes, cores, grupos, quadros de recorte e
// instâncias de símbolo vêm juntos); na cópia ficam só as formas daquela chapa, levadas de volta ao canto da
// página; no fim saem da página de origem. Tudo conferido (contagem e caixas); qualquer falha lança o erro
// e o PathDraw desfaz o script inteiro (um undo) e refaz lado a lado.
let paginas = 0, t2 = t1, t3 = t1;
if (D.paginas) try {
  const G = D.paginas;
  const contar = () => { let n = 0, np = 0; ActiveDocument.Pages.forEach(p => { np++; p.Layers.forEach(l => { n += l.Shapes.ids.length; }); }); return [n, np]; };
  const [total0, pags0] = contar();
  const orig = [];
  pg.Layers.forEach(l => l.Shapes.ids.forEach(i => orig.push(i)));
  const destino = {};
  let movidas = 0;
  grupos.forEach((g, k) => (g || []).forEach(i => { if (i in destino) throw new Error('forma repetida em duas chapas'); destino[i] = k; movidas++; }));
  if (movidas !== feitas + sobras) throw new Error('as chapas não somam as formas (' + movidas + ' de ' + (feitas + sobras) + ')');
  const antes = {};
  orig.forEach(i => { if (i in destino) { const b = new Shape(i).Bounds; antes[i] = [b.left, b.bottom, b.width, b.height]; } });
  for (let k = D.n_chapas - 1; k >= G.primeira; k--) {   // de trás para a frente: cada cópia nasce logo depois da origem
    const p1 = pg.Duplicate();
    const nv = [];
    p1.Layers.forEach(l => l.Shapes.ids.forEach(i => nv.push(i)));
    if (nv.length !== orig.length) throw new Error('a cópia da página ' + (k + 1) + ' não bateu com a original');
    p1.SetSize(G.w, G.h);
    const dx = -k * G.passo, dy = G.h - pg.SizeHeight;
    let mantidas = 0;
    orig.forEach((o, j) => {
      const s = new Shape(nv[j]);
      if (destino[o] !== k) { s.Delete(); return; }
      s.Move(dx, dy);
      const b = s.Bounds, a = antes[o];
      if (Math.abs(b.left - (a[0] + dx)) > 0.01 || Math.abs(b.bottom - (a[1] + dy)) > 0.01 ||
          Math.abs(b.width - a[2]) > 0.01 || Math.abs(b.height - a[3]) > 0.01)
        throw new Error('uma forma saiu do lugar na página ' + (k + 1));
      mantidas++;
    });
    if (mantidas !== (grupos[k] || []).length) throw new Error('faltou forma na página ' + (k + 1));
    p1.Name = G.nomes[k];
    paginas++;
  }
  t2 = Date.now();
  orig.forEach(o => { if (destino[o] >= G.primeira) new Shape(o).Delete(); });
  const [total1, pags1] = contar();
  if (total1 !== total0 || pags1 !== pags0 + paginas) throw new Error('a conta não fechou (formas ' + total0 + ' -> ' + total1 + ')');
  if (G.primeira === 0) {                  // 'uma peça por página': a origem ficou vazia; mostra a chapa 1
    const alvo = pg.Index + 1;
    ActiveDocument.Pages.forEach(p => { if (p.Index === alvo) p.Activate(); });
  }
  t3 = Date.now();
} catch (e) { throw new Error('PAGINAS: ' + (e && e.message ? e.message : String(e))); }
print(JSON.stringify({feitas: feitas, copias: Object.keys(novos).length, sobras: sobras, erro_sobra: erro_sobra,
  paginas: paginas, ms_mover: t1 - t0, ms_paginas: t2 - t1, ms_limpar: t3 - t2}));
"""


def _js(modelo: str, **valores: Any) -> str:
    return modelo % {k: json.dumps(v) for k, v in valores.items()}


def _mm(v: float) -> str:
    return corel._mm_texto(v)


# ---------------------------------------------------------------- a ponte do encaixe
class PonteTraceDraw:
    """A ponte do encaixe no TraceDraw (as mesmas operações que o serviço usa da corel.PonteCorel)."""

    def __init__(self, cliente: ClienteMcp):
        self.cliente = cliente
        self.avisos: List[str] = []
        self.referencias: Dict[Any, Tuple[float, float]] = {}
        self.pagina_lida: Optional[Tuple[float, float]] = None
        self.ultima_leitura: Dict[str, Any] = {}

    @contextmanager
    def em_milimetros(self) -> Iterator[None]:
        yield                                   # o TraceDraw já trabalha em mm

    def _ler(self, **params: Any) -> Dict[str, Any]:
        params.setdefault("caminhos", True)
        with rt.com("MCP ler a seleção"):
            dados = self.cliente.script_json(_js(JS_LER, params=params))
        pg = dados.get("pagina") or {}
        if pg.get("w") and pg.get("h"):
            self.pagina_lida = (float(pg["w"]), float(pg["h"]))
        self.ultima_leitura = dados
        return dados

    def tamanho_pagina(self, pagina: Any = None) -> Tuple[float, float]:
        if self.pagina_lida is None:
            self._ler(pagina_inteira=False, caminhos=False)
        return self.pagina_lida or (210.0, 297.0)

    def ler_formas(self, pagina_inteira: bool = False) -> List[FormaTD]:
        """As formas de nível mais alto da seleção (ou da página ativa) com caixa, caminho, id, nome e cor, num
        único run_script. As de camada travada ficam de fora (aviso), como no Corel."""
        dados = self._ler(pagina_inteira=bool(pagina_inteira))
        if dados.get("travadas"):
            self.avisos.append("%d forma(s) em camada travada foram ignoradas." % int(dados["travadas"]))
        return [FormaTD(f) for f in dados.get("formas") or []]

    def separar_grupos(self, formas: Sequence[FormaTD]) -> List[FormaTD]:
        """Cada grupo vira as formas de dentro (um nível); uma leitura só para todos os grupos."""
        grupos = [f.id for f in formas if f.tipo == "Group"]
        if not grupos:
            return list(formas)
        filhos: Dict[int, List[FormaTD]] = {}
        dados = self._ler(filhos_de=grupos)
        lidos = [FormaTD(f) for f in dados.get("formas") or []]
        k = 0
        for g in formas:                     # os filhos vêm na ordem dos grupos
            if g.tipo == "Group":
                filhos[g.id] = lidos[k:k + g.filhos]
                k += g.filhos
        saida: List[FormaTD] = []
        for f in formas:
            saida.extend(filhos.get(f.id) or []) if f.tipo == "Group" else saida.append(f)
        return saida

    def pecas(self, formas: Sequence[FormaTD], pode_girar: bool = True) -> List[Peca]:
        return [Peca(id=i, largura=float(s.SizeWidth), altura=float(s.SizeHeight), pode_girar=pode_girar)
                for i, s in enumerate(formas)]

    def ler_pecas(self, formas: Sequence[FormaTD], tolerancia: float = TOLERANCIA_PADRAO, cache: Any = None,
                  progresso: Optional[Callable[[int, int], None]] = None,
                  cancelar: Optional[Callable[[], bool]] = None) -> List[corel.PecaLida]:
        """Os contornos, a partir dos caminhos já lidos (sem falar com o TraceDraw de novo)."""
        saida: List[corel.PecaLida] = []
        sem_curva = 0
        total = len(formas)
        for i, s in enumerate(formas):
            if cancelar is not None and cancelar():
                raise Cancelado()
            poligonos: List[Any] = []
            linhas: List[Any] = []
            for d in s.partes:               # cada parte é montada sozinha (como as partes de um grupo no Corel)
                aneis, abertas = contorno_do_caminho(d, tolerancia)
                poligonos += montar_poligonos(aneis)
                linhas += abertas
            achou = bool(poligonos or linhas)
            if not achou:
                sem_curva += 1
                esq, topo = s.LeftX, s.TopY
                poligonos = [(retangulo(esq, -topo, esq + max(s.SizeWidth, 0.01), -topo + max(s.SizeHeight, 0.01)),
                              [])]
            saida.append(corel.PecaLida(i, corel.chave_forma(s), corel.nome_forma(s), poligonos, linhas,
                                        s.espessura, achou, False, esq=s.LeftX, topo=s.TopY))
            if progresso is not None:
                try:
                    progresso(i + 1, total)
                except Exception:
                    pass
        if sem_curva:
            self.avisos.append("%d peça(s) sem contorno legível (imagem, objeto especial) foram "
                               "encaixadas pelo retângulo." % sem_curva)
        return saida

    # a mesma conta da ponte do Corel (só usa self.referencias e o que foi lido)
    pecas_de_lidas = corel.PonteCorel.pecas_de_lidas

    def aplicar(self, resultado: Resultado, formas: Sequence[FormaTD], ajustar_pagina: bool = False,
                mesma_pagina: bool = False, distancia_chapas: float = DISTANCIA_CHAPAS,
                progresso: Optional[Callable[[int, int], None]] = None,
                exemplares: Optional[Dict[Any, Sequence[int]]] = None, paginas_por_peca: bool = False,
                marcar_sobra: bool = False, centralizar_h: bool = False, centralizar_v: bool = False) -> List[Any]:
        """Move e gira tudo num único run_script (um passo de desfazer). Como no Corel, cada chapa vai para a
        sua página: a chapa 1 na página ativa e as outras em páginas novas (depois da ativa), do tamanho da
        chapa; com 'uma peça por página' todas vão para páginas novas, com o nome da chapa. Com `mesma_pagina`
        ficam lado a lado na página ativa. As páginas são feitas no mesmo script (Page.Duplicate e limpeza); se
        algo falhar, desfaz tudo e refaz lado a lado, com aviso. Devolve [página ativa]."""
        exemplares = exemplares or {}
        paginas_por_peca = bool(paginas_por_peca)
        paginar = resultado.n_chapas > 0 and (paginas_por_peca or (resultado.n_chapas > 1 and not mesma_pagina))
        try:
            return self._aplicar(resultado, formas, ajustar_pagina, paginar, paginas_por_peca, distancia_chapas,
                                 progresso, exemplares, marcar_sobra, centralizar_h, centralizar_v)
        except ErroTraceDraw as e:
            # só desfaz (undo) quando o script chegou a mexer no desenho e falhou na parte das páginas
            if not paginar or ("PAGINAS:" not in str(e) and not isinstance(e, _PaginasNaoBateu)):
                raise
            motivo = str(e).split("PAGINAS:")[-1].strip()
        # falhou com páginas: desfaz o script inteiro (1 undo) e refaz lado a lado
        rt.nota("páginas das chapas falharam (%s): desfazendo e refazendo lado a lado" % motivo[:200])
        try:
            self.cliente.ferramenta("undo")
        except Exception as e2:
            raise ErroTraceDraw("Não consegui criar as páginas das chapas (%s) e também não consegui desfazer. "
                                "Use Ctrl+Z no TraceDraw para voltar ao estado anterior. (%s)" % (motivo, e2))
        self.avisos.append(AVISO_LADO_A_LADO % motivo)
        return self._aplicar(resultado, formas, ajustar_pagina, False, paginas_por_peca, distancia_chapas,
                             progresso, exemplares, marcar_sobra, centralizar_h, centralizar_v)

    def _aplicar(self, resultado: Resultado, formas: Sequence[FormaTD], ajustar_pagina: bool, paginar: bool,
                 paginas_por_peca: bool, distancia_chapas: float, progresso: Optional[Callable[[int, int], None]],
                 exemplares: Dict[Any, Sequence[int]], marcar_sobra: bool, centralizar_h: bool,
                 centralizar_v: bool) -> List[Any]:
        cw, ch = float(resultado.chapa_largura), float(resultado.chapa_altura)
        pw, ph = self.tamanho_pagina()
        if ajustar_pagina and not paginas_por_peca:
            pw, ph = cw, ch
        passo = resultado.chapa_largura + distancia_chapas

        precisa: Dict[Any, int] = {}
        for c in resultado.colocacoes:
            precisa[c.peca_id] = max(precisa.get(c.peca_id, 0), c.copia + 1)
        copias: List[Dict[str, Any]] = []
        instancias: Dict[Any, List[Tuple[Optional[int], str, Any]]] = {}
        for pid, q in precisa.items():
            existentes = list(exemplares.get(pid, [pid]))
            lista = [(formas[j].id, "", j) for j in existentes[:q]]
            base = existentes[0]
            for k in range(q - len(lista)):
                chave = "c%s_%d" % (pid, k)
                copias.append({"chave": chave, "de": formas[base].id})
                lista.append((None, chave, base))
            instancias[pid] = lista

        centralizar = centralizar_h or centralizar_v
        centros: Dict[int, Tuple[float, float]] = {}   # chapa -> (dx, dy), y para baixo
        if centralizar and resultado.colocacoes:
            if paginar:             # cada chapa é centrada na sua página (a chapa 1 na ativa, as outras do tamanho da chapa)
                blocos: Dict[int, List[Any]] = {}
                for c in resultado.colocacoes:
                    blocos.setdefault(c.chapa, []).append(c)
                for k, bloco in blocos.items():
                    w_k, h_k = (pw, ph) if (k == 0 and not paginas_por_peca) else (cw, ch)
                    centros[k] = deslocamento_centro([(c.x, c.y, c.largura, c.altura) for c in bloco],
                                                     w_k, h_k, centralizar_h, centralizar_v)
            else:                   # lado a lado: o conjunto de todas as chapas é um bloco só
                bloco_todo = deslocamento_centro([(c.chapa * passo + c.x, c.y, c.largura, c.altura)
                                                  for c in resultado.colocacoes], pw, ph, centralizar_h, centralizar_v)
                centros = {k: bloco_todo for k in range(resultado.n_chapas)}

        itens: List[Dict[str, Any]] = []
        for c in resultado.colocacoes:
            fid, chave, ref_de = instancias[c.peca_id][c.copia]
            esq, topo = centros.get(c.chapa, (0.0, 0.0))[0], ph - centros.get(c.chapa, (0.0, 0.0))[1]
            base_x = esq + c.chapa * passo
            if c.ref_x is not None and ref_de in self.referencias:
                rx, ry = self.referencias[ref_de]
                angulo = float(c.angulo or 0.0) % 360.0
                if abs(angulo) < 1e-9 or abs(angulo - 360.0) < 1e-9:
                    angulo = 0.0
                itens.append({"id": fid, "chave": chave, "chapa": c.chapa, "modo": "contorno", "rx": rx, "ry": ry,
                              "ang": angulo, "ax": base_x + float(c.ref_x), "ay": topo - float(c.ref_y)})
            else:
                itens.append({"id": fid, "chave": chave, "chapa": c.chapa, "modo": "caixa",
                              "ang": 90.0 if c.girada else 0.0, "ax": base_x + c.x, "ay": topo - c.y})

        sobras: List[Dict[str, Any]] = []
        if marcar_sobra and centralizar:
            self.avisos.append(corel.AVISO_SOBRA_CENTRALIZADA)
        elif marcar_sobra:
            for i in range(resultado.n_chapas):
                s = resultado.sobra_chapa(i)
                if not s:
                    continue
                sobras.append({"x": i * passo + s["x"], "y": ph - s["y"] - s["altura"], "w": s["largura"],
                               "h": s["altura"], "chapa": i, "nome": "Sobra %s x %s mm" % (_mm(s["largura"]),
                                                                                           _mm(s["altura"]))})
        n_paginas = resultado.n_chapas if paginar else 0
        total = len(itens) + len(copias) + n_paginas        # a barra conta as peças e uma etapa por página

        def barra(feito: int) -> None:
            if progresso is not None:
                try:
                    progresso(feito, total)
                except Exception:
                    pass

        barra(0)
        dados = {"ajustar": bool(ajustar_pagina) and not paginas_por_peca, "w": cw, "h": ch, "copias": copias,
                 "itens": itens, "sobras": sobras, "camada_sobra": NOME_CAMADA_SOBRA,
                 "linha_sobra": LARGURA_LINHA_SOBRA, "n_chapas": resultado.n_chapas,
                 "paginas": ({"primeira": 0 if paginas_por_peca else 1, "w": cw, "h": ch, "passo": passo,
                              "nomes": [resultado.nome_chapa(k) for k in range(resultado.n_chapas)]}
                             if paginar else None)}
        with rt.com("MCP aplicar o encaixe %d" % total):     # rótulo + número: passa na higienização do log
            r = self.cliente.script_json(_js(JS_APLICAR, dados=dados))
        rt.nota("encaixe no TraceDraw: mover/girar %d ms, páginas novas %d ms (%d), limpar a origem %d ms"
                % (r.get("ms_mover", 0), r.get("ms_paginas", 0), r.get("paginas", 0), r.get("ms_limpar", 0)))
        if paginar and r.get("paginas") != resultado.n_chapas - (0 if paginas_por_peca else 1):
            raise _PaginasNaoBateu("o número de páginas criadas não bateu (%s)" % r.get("paginas"))
        if r.get("erro_sobra"):
            self.avisos.append("Não deu para marcar a sobra no TraceDraw (%s); o encaixe foi feito."
                               % r["erro_sobra"])
        barra(total)
        return [None]


# ---------------------------------------------------------------- o motor
class MotorTraceDraw(motor_base.Motor):
    """O TraceDraw pela janela aberta (MCP por HTTP local). `fabrica` troca o cliente (testes)."""

    nome = motor_base.TRACEDRAW
    rotulo = motor_base.ROTULOS[motor_base.TRACEDRAW]
    Erro = ErroTraceDraw

    def __init__(self, fabrica: Optional[Callable[[], ClienteMcp]] = None, pasta: Optional[str] = None,
                 cfg: Optional[Dict[str, Any]] = None, sis: Optional["det.Sistema"] = None):
        self.fabrica = fabrica
        self.pasta = pasta              # pasta de preferências fixa (testes); sem ela, detecta em todo o PC
        self.cfg = cfg                  # None = lê o config.local.json a cada conexão
        self.sis = sis
        self.deteccao: Optional["det.Deteccao"] = None

    FUNCOES = ("encaixe", "svg", "base", "adesivo", "catalogo", "materiais")   # tudo (tracedraw_catalogo.py)
    # opções da tela que não têm igual no TraceDraw: ficam desligadas com o motivo (id do campo -> motivo)
    SEM_IGUAL = {"ck-cat-janela": "O TraceDraw exporta o SVG sem janela de opções (só existe no CorelDRAW)."}

    def suporta(self, funcao: str) -> bool:
        return funcao in self.FUNCOES

    def _cliente(self, timeout: float = TIMEOUT_PADRAO) -> ClienteMcp:
        if self.fabrica is not None:
            return self.fabrica()
        if self.pasta is not None:
            return cliente_da_janela(self.pasta, timeout)
        cliente, self.deteccao = cliente_detectado(self.cfg, timeout, self.sis)
        return cliente

    def conectar(self, conectar_app: Optional[Callable[[], Any]] = None) -> PonteTraceDraw:
        try:
            cliente = conectar_app() if conectar_app is not None else self._cliente()
            cliente.iniciar()
            cliente.conferir_ferramentas()
        except ErroTraceDraw:
            raise
        except Exception as erro:  # noqa: BLE001 - sempre uma mensagem clara (nunca "Erro inesperado" sem contexto)
            raise ErroTraceDraw("Não consegui falar com o TraceDraw (%s: %s). Confira se ele está aberto e com a "
                                "conexão ligada (Options > Global > General) e clique em Atualizar."
                                % (type(erro).__name__, _uma_linha(erro)))
        return PonteTraceDraw(cliente)

    def estado(self, conectar_app: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
        info: Dict[str, Any] = {
            "aberto": False, "documento": False, "nome_documento": "", "versao": "", "versao_nome": "",
            "progid": "", "conexao": "", "diagnostico": "", "selecionadas": 0, "na_pagina": 0, "pagina": None,
            "mensagem": "", "ok": False, "motor": self.nome,
        }
        try:
            cliente = conectar_app() if conectar_app is not None else self._cliente(TIMEOUT_CONFERIR)
            servidor = cliente.iniciar()
            cliente.conferir_ferramentas()
        except ErroTraceDraw as erro:
            info["mensagem"] = str(erro)
            info["diagnostico"] = getattr(erro, "diagnostico", "")
            return info
        except Exception as erro:  # noqa: BLE001 - nunca levanta
            info["mensagem"] = "Não consegui falar com o TraceDraw (%s)." % _uma_linha(erro)
            info["diagnostico"] = "%s: %s" % (type(erro).__name__, erro)
            return info
        info["aberto"] = True
        versao = str(servidor.get("version") or "")
        info["versao"] = versao
        info["versao_nome"] = ("TraceDraw %s" % versao).strip()
        url = getattr(cliente.t, "url", "")
        info["conexao"] = "MCP %s" % url if url else "MCP"
        if self.deteccao is not None and self.deteccao.conexao:
            info["diagnostico"] = "conexão em %s (%s)" % (self.deteccao.conexao["pasta"],
                                                          self.deteccao.conexao["origem"])
        try:
            ponte = PonteTraceDraw(cliente)
            dados = ponte._ler(pagina_inteira=False, caminhos=False)
        except ErroTraceDraw as erro:
            info["mensagem"] = "Não consegui ler o desenho do TraceDraw (%s)." % erro
            return info
        info["documento"] = True
        info["nome_documento"] = str(dados.get("documento") or "")
        if ponte.pagina_lida:
            info["pagina"] = [round(v, 2) for v in ponte.pagina_lida]
        info["selecionadas"] = len(dados.get("formas") or [])
        info["na_pagina"] = int(dados.get("na_pagina") or 0)
        info["ok"] = True
        if info["selecionadas"]:
            info["mensagem"] = "%d peça(s) selecionada(s)." % info["selecionadas"]
        else:
            info["mensagem"] = "Nenhuma peça selecionada (a página tem %d)." % info["na_pagina"]
        return info


# ---------------------------------------------------------------- conferência (launcher)
def verificar(cfg: Optional[Dict[str, Any]] = None, ambiente: Optional[Dict[str, str]] = None,
              achar: Callable[..., Optional[str]] = achar_executavel,
              pasta: Optional[str] = None, testar_conexao: bool = True) -> Tuple[bool, str]:
    """Conferência no padrão da do Corel: instalado? opção MCP ligada? a janela responde? (ok, mensagem).
    ok=True só com tudo certo; o texto diz o que falta. Sem `pasta` nem `achar` próprios, usa a detecção completa
    (`verificar_detectando`); com eles, a conferência simples de uma pasta só (testes)."""
    if pasta is None and achar is achar_executavel:
        return verificar_detectando(cfg, det.Sistema(ambiente) if ambiente is not None else None, testar_conexao)
    try:
        exe = achar(cfg, ambiente) if ambiente is not None else achar(cfg)
    except Exception:
        exe = None
    pasta = pasta if pasta is not None else pasta_preferencias(ambiente, exe=exe)
    ligada = opcao_ligada(pasta)
    link = ler_link(pasta)
    if not exe and link is None and ligada is None:
        return False, ("O TraceDraw não foi encontrado neste PC (só é preciso para usar o PathDraw com o "
                       "TraceDraw; o CorelDRAW continua funcionando). Baixe em github.com/tracedraw/tracedraw.")
    instalado = "TraceDraw encontrado" if exe else "TraceDraw (preferências encontradas)"
    if ligada is False and link is None:
        return False, "%s, mas a opção \"%s\" está desligada (Options > Global > General)." % (instalado, NOME_OPCAO)
    if link is None:
        return False, ("%s; a opção MCP %s. Abra o TraceDraw para o PathDraw conectar."
                       % (instalado, "está ligada" if ligada else "não foi conferida"))
    if not testar_conexao:
        return True, "%s, opção MCP ligada (porta %d)." % (instalado, link["port"])
    try:
        cliente = ClienteMcp(TransporteHttp(link["port"], link["token"], TIMEOUT_CONFERIR))
        servidor = cliente.iniciar()
    except ErroTraceDraw as erro:
        return False, "%s e opção MCP ligada, mas a janela não respondeu: %s" % (instalado, erro)
    versao = servidor.get("version") or ""
    return True, "%s%s, opção MCP ligada e a janela respondeu (porta %d)." % (
        instalado, (" (versão %s)" % versao) if versao else "", link["port"])


def verificar_detectando(cfg: Optional[Dict[str, Any]] = None, sis: Optional["det.Sistema"] = None,
                         testar_conexao: bool = True) -> Tuple[bool, str]:
    """(ok, a frase curta do cartão). Nunca levanta e nunca abre o TraceDraw."""
    r = avaliar(cfg, sis, testar_conexao=testar_conexao)
    return r["ok"] is True, r["texto"]


def avaliar(cfg: Optional[Dict[str, Any]] = None, sis: Optional["det.Sistema"] = None,
            instalacoes: Optional[List[Dict[str, Any]]] = None, testar_conexao: bool = True) -> Dict[str, Any]:
    """A situação do TraceDraw para o cartão do launcher: {'situacao' (chave de FRASES_CARTAO), 'texto' (uma frase),
    'ok' (True, False ou None = neutro), 'detalhes' (diagnóstico completo), 'aberto' (True/False/None), 'versao',
    'instalacoes', 'opcao_desligada'}. Só lê: nunca abre o TraceDraw."""
    cfg = ler_config_local() if cfg is None else cfg
    sis = sis or det.Sistema()
    d = det.detectar(cfg, sis, instalacoes=instalacoes)
    situacao, versao, extra, aberto = "", "", "", None
    if d.conexao is not None:
        c = d.conexao
        extra = "Conexão: %s (%s), porta %d." % (c["pasta"], c["origem"], c["port"])
        cliente = ClienteMcp(TransporteHttp(c["port"], c["token"], TIMEOUT_CONFERIR))
        try:
            if testar_conexao:
                versao = str(cliente.iniciar().get("version") or "")
                cliente.conferir_ferramentas()
            situacao, aberto = "conectado", True
        except Exception as erro:  # noqa: BLE001 - o que responde na porta pode nem ser o TraceDraw
            extra += "\nA janela respondeu mal: %s" % erro
            if isinstance(erro, ErroTraceDraw) and str(erro) == MSG_ANTIGA % cliente._versao_texto():
                situacao, aberto = "antiga", True
    if not situacao:
        aberto = det.esta_aberto(d, sis)
        situacao = det.situacao_sem_conexao(d, aberto)
    texto = FRASES_CARTAO[situacao]
    if "%s" in texto:
        texto %= (" (versão %s)" if situacao == "conectado" else " %s") % versao if versao else ""
    extra = "Aberto agora: %s\n%s" % ({True: "sim", False: "não"}.get(aberto, "não deu para saber"), extra)
    return {"situacao": situacao, "texto": texto, "detalhes": texto_detalhes(d, extra.strip()), "aberto": aberto,
            "ok": True if situacao == "conectado" else (None if situacao in SITUACOES_NEUTRAS else False),
            "versao": versao, "instalacoes": d.instalacoes, "opcao_desligada": d.opcao_desligada}
