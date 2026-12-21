"""Ponte entre o PathDraw e o CorelDRAW, via COM (pywin32).

Tudo o que fala com o Corel fica aqui, para o resto do programa (o núcleo
`nesting/`) continuar em Python puro e testável sem o Corel.

Sistema de coordenadas do Corel: x para a direita, y para CIMA. O núcleo usa
y para BAIXO a partir do canto superior esquerdo da chapa; a conversão é
feita em `PonteCorel.aplicar`.

Mover e girar não dependem do "ponto de referência" do documento: giramos a
forma (Rotate, em torno do próprio centro), lemos de novo o canto superior
esquerdo (LeftX/TopY) e deslocamos com Move(dx, dy), que é relativo.
"""

from __future__ import annotations

import contextlib
import datetime
import math
import os
import platform
import re
import struct
import subprocess
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import registro_tempo as rt
from nesting import Peca, Resultado
from nesting.centralizar import deslocamento_centro
from nesting.contorno import Cancelado
from nesting.geometria import (TOLERANCIA_PADRAO, achatar_bezier, area_assinada, caixa, limpar_anel,
                               montar_poligonos, retangulo)

CDR_MILIMETRO = 3  # cdrUnit.cdrMillimeter
CDR_GRUPO = 7      # cdrShapeType.cdrGroupShape
CDR_SEGMENTO_CURVA = 1  # cdrSegmentType.cdrCurveSegment (0 = reta)
TOLERANCIA_CURVAS = TOLERANCIA_PADRAO  # mm: erro máximo ao transformar curvas em polilinhas
NOME_DESFAZER = "PathDraw: encaixar peças"
NOME_CAMADA_SOBRA = "Sobra"     # a camada do retângulo que marca a sobra (opção "marcar a sobra")
AVISO_SOBRA_CENTRALIZADA = ("A sobra não foi marcada: com o conjunto centralizado na página, ela deixa de ser "
                            "um retângulo só.")
LARGURA_LINHA_SOBRA = 0.2       # mm: o contorno fino desse retângulo


def _mm_texto(v: float) -> str:
    """600.0 -> '600'; 412.5 -> '412,5'."""
    return ("%.1f" % float(v)).rstrip("0").rstrip(".").replace(".", ",")

# Identificador COM genérico (aponta para a versão instalada mais nova, pelo CurVer do registro).
# Os específicos (CorelDRAW.Application.27 = CorelDRAW 2025, .26 = 2024, .25 = 2023, ...) são
# lidos do registro do Windows (HKEY_CLASSES_ROOT): vale para qualquer versão, inclusive as
# futuras. A lista fixa abaixo (30 a 17) é só a reserva, para o caso de o registro não poder ser
# lido.
PROGID_GENERICO = "CorelDRAW.Application"
VERSOES_RESERVA = tuple(range(30, 16, -1))
PROGIDS_RESERVA = ["%s.%d" % (PROGID_GENERICO, v) for v in VERSOES_RESERVA]
PROGIDS = [PROGID_GENERICO] + PROGIDS_RESERVA      # compatibilidade (ordem da reserva)

PROCESSO_COREL = "coreldrw.exe"                     # o executável de todas as versões


class ErroCorel(RuntimeError):
    """Erro com mensagem pronta para mostrar ao usuário. Na falha de conexão, `diagnostico`
    traz os detalhes (dict, vira JSON) e `diagnostico_texto` o texto para copiar."""

    def __init__(self, mensagem: str, diagnostico: Optional[Dict[str, Any]] = None):
        super().__init__(mensagem)
        self.diagnostico = diagnostico
        self.diagnostico_texto = texto_diagnostico(diagnostico) if diagnostico else ""


def _importar_win32com() -> Any:
    """Importa o win32com.client. Se o pywin32 acabou de ser instalado (pelo pip da janela, com
    o programa já aberto), as pastas dele só entram no sys.path pelo arquivo .pth: processa as
    pastas site-packages de novo e tenta outra vez. ImportError se não houver pywin32."""
    try:
        import win32com.client  # type: ignore
        return win32com
    except ImportError:
        pass
    import importlib
    import site
    pastas = []
    try:
        pastas += list(site.getsitepackages())
    except Exception:
        pass
    try:
        pastas.append(site.getusersitepackages())
    except Exception:
        pass
    for pasta in pastas:
        _tentar(lambda: site.addsitedir(pasta))
    importlib.invalidate_caches()
    import win32com.client  # type: ignore  # noqa: F811
    return win32com


MSG_NAO_ABERTO = "O CorelDRAW não está aberto. Abra o CorelDRAW com o desenho e clique em Atualizar."
MSG_SEM_RESPOSTA = ("O CorelDRAW está aberto, mas não respondeu ao PathDraw. Veja o diagnóstico "
                    "(botão \"Copiar diagnóstico\") e as dicas.")
MSG_SEM_CONEXAO = ("Não consegui conectar ao CorelDRAW. Abra o CorelDRAW com o desenho e clique em "
                   "Atualizar; se continuar, veja o diagnóstico (botão \"Copiar diagnóstico\").")
MSG_SEM_PYWIN32 = "Não achei o pywin32. Instale com:  py -m pip install -r requirements.txt"

DICAS = (
    "O CorelDRAW precisa estar aberto (de preferência já com o desenho) antes de clicar em Atualizar.",
    "O componente \"Visual Basic for Applications\" (VBA) pode precisar estar instalado no CorelDRAW: "
    "Painel de Controle > Programas > CorelDRAW > Modificar > Utilitários > marque "
    "\"Visual Basic for Applications\" e conclua.",
    "Não rode o CorelDRAW e o PathDraw com privilégios diferentes (um como administrador e o outro "
    "não): o Windows bloqueia a conversa entre os dois. Abra os dois do jeito normal.",
    "Depois de instalar o VBA ou de mudar a forma de abrir, feche e abra o CorelDRAW de novo.",
)

# HRESULTs mais comuns ao conectar, com uma explicação curta
HRESULTS = {
    0x800401E3: ("MK_E_UNAVAILABLE", "nenhum CorelDRAW aberto se registrou com este nome"),
    0x800401F3: ("CO_E_CLASSSTRING", "este nome (ProgID) não está registrado neste Windows"),
    0x80040154: ("REGDB_E_CLASSNOTREG", "a classe não está registrada (instalação incompleta ou outra arquitetura, 32/64 bits)"),
    0x80080005: ("CO_E_SERVER_EXEC_FAILURE", "o Windows não conseguiu iniciar ou falar com o CorelDRAW (privilégios diferentes?)"),
    0x80070005: ("E_ACCESSDENIED", "acesso negado (um dos dois está como administrador?)"),
    0x8001010A: ("RPC_E_SERVERCALL_RETRYLATER", "o CorelDRAW está ocupado (uma janela aberta nele?); tente de novo"),
    0x80010001: ("RPC_E_CALL_REJECTED", "o CorelDRAW recusou a chamada (ocupado ou com uma janela aberta)"),
    0x800706BA: ("RPC_S_SERVER_UNAVAILABLE", "o CorelDRAW fechou ou não respondeu"),
    0x800401F0: ("CO_E_NOTINITIALIZED", "o COM não foi iniciado nesta thread (erro interno)"),
    0x80004002: ("E_NOINTERFACE", "o objeto não tem a interface esperada"),
    0x80020009: ("DISP_E_EXCEPTION", "o CorelDRAW respondeu com um erro"),
}


# ---------------------------------------------------------------- registro do Windows

_RE_PROGID = re.compile(r"^CorelDRAW\.Application(?:\.(\d+(?:\.\d+)*))?$", re.IGNORECASE)
_CACHE_REGISTRO: Dict[str, Any] = {}
LIMITE_CHAVES = 1_000_000           # proteção: o HKEY_CLASSES_ROOT tem dezenas de milhares de chaves


def versao_do_progid(progid: str) -> Tuple[int, ...]:
    """'CorelDRAW.Application.27' -> (27,); o genérico -> (); outro nome -> ()."""
    m = _RE_PROGID.match(progid or "")
    if not m or not m.group(1):
        return ()
    return tuple(int(p) for p in m.group(1).split("."))


def nome_versao(maior: Any) -> str:
    """Nome comercial pela versão principal: 17 = X7, 18 = X8, 19 = 2017 ... 27 = 2025."""
    try:
        v = int(maior)
    except (TypeError, ValueError):
        return "CorelDRAW"
    if v in (17, 18):
        return "CorelDRAW X%d" % (v - 10)
    if 19 <= v <= 27:
        return "CorelDRAW %d" % (v + 1998)
    return "CorelDRAW (versão %d)" % v


def _ler_valor(winreg: Any, caminho: str) -> str:
    """Valor padrão da chave HKEY_CLASSES_ROOT\\<caminho>, ou '' se não existir."""
    try:
        return str(winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, caminho) or "")
    except (OSError, TypeError, ValueError):
        return ""


def ler_registro(winreg: Any = None, usar_cache: bool = True) -> Dict[str, Any]:
    """Varre o HKEY_CLASSES_ROOT atrás de TODOS os ProgIDs 'CorelDRAW.Application*'.

    Devolve {'disponivel', 'erro', 'progids': [{'progid', 'versao', 'clsid', 'servidor',
    'curver'}]}, com os específicos do mais novo para o mais velho e o genérico (se existir)
    no fim. Nunca levanta erro. Sem winreg (fora do Windows), disponivel=False.
    O resultado fica guardado (a instalação do Corel não muda com o programa aberto).
    """
    if winreg is None:
        if usar_cache and "padrao" in _CACHE_REGISTRO:
            return _CACHE_REGISTRO["padrao"]
        try:
            import winreg as modulo  # type: ignore
        except ImportError:
            return {"disponivel": False, "erro": "o registro do Windows não existe neste sistema",
                    "progids": []}
        resultado = ler_registro(modulo)
        if usar_cache and resultado["disponivel"]:
            _CACHE_REGISTRO["padrao"] = resultado
        return resultado
    nomes: List[str] = []
    try:
        i = 0
        while i < LIMITE_CHAVES:
            try:
                nome = winreg.EnumKey(winreg.HKEY_CLASSES_ROOT, i)
            except OSError as erro:
                # o fim da lista é ERROR_NO_MORE_ITEMS (259); acesso negado e outros são erro
                if isinstance(erro, PermissionError) or getattr(erro, "winerror", None) not in (None, 259):
                    raise
                break
            i += 1
            if nome[:9].lower() == "coreldraw" and _RE_PROGID.match(nome):
                nomes.append(nome)
    except Exception as erro:  # noqa: BLE001 - o registro pode falhar de jeitos variados
        return {"disponivel": False, "erro": "não deu para ler o registro (%s)" % erro, "progids": []}
    itens = []
    for nome in sorted(set(nomes), key=lambda n: (versao_do_progid(n) or (-1,), n), reverse=True):
        clsid = _ler_valor(winreg, nome + "\\CLSID")
        servidor = _ler_valor(winreg, "CLSID\\%s\\LocalServer32" % clsid) if clsid else ""
        itens.append({"progid": nome, "versao": ".".join(map(str, versao_do_progid(nome))),
                      "clsid": clsid, "servidor": servidor, "curver": _ler_valor(winreg, nome + "\\CurVer")})
    return {"disponivel": True, "erro": "", "progids": itens}


def limpar_cache_registro() -> None:
    _CACHE_REGISTRO.clear()


# ---------------------------------------------------------------- sistema

def corel_rodando(executar: Callable[..., Any] = subprocess.run, sistema: Optional[str] = None) -> Optional[bool]:
    """True/False se há um CorelDRW.exe rodando; None se não deu para saber.
    Fora do Windows, False. Usa o tasklist (sem janela de cmd)."""
    if (os.name if sistema is None else sistema) != "nt":
        return False
    try:
        import registro_erros as reg
        r = executar(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                     timeout=20, stdin=subprocess.DEVNULL, **reg.opcoes_sem_janela())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if getattr(r, "returncode", 1) != 0:
        return None
    return PROCESSO_COREL in (r.stdout or "").lower()


def como_administrador() -> Optional[bool]:
    """True se o PathDraw está rodando como administrador (Windows); None se não der para saber."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return None


def bits_python() -> int:
    return struct.calcsize("P") * 8


def _versao_pywin32() -> str:
    try:
        from importlib import metadata
        return metadata.version("pywin32")
    except Exception:
        return ""


# ---------------------------------------------------------------- erros COM

def hresult_de(erro: BaseException) -> Optional[int]:
    """O HRESULT de um erro COM (pywintypes.com_error), sem sinal (0x8xxxxxxx), ou None."""
    hr = getattr(erro, "hresult", None)
    if hr is None and getattr(erro, "args", None) and isinstance(erro.args[0], int):
        hr = erro.args[0]
    if not isinstance(hr, int) or isinstance(hr, bool):
        return None
    if hr < 0 or hr >= 0x80000000 or type(erro).__name__ == "com_error":
        return hr & 0xFFFFFFFF
    return None


def texto_erro(erro: BaseException) -> str:
    """Texto do erro: para o com_error, a descrição do Windows (e a do Corel, se houver)."""
    args = getattr(erro, "args", ()) or ()
    if type(erro).__name__ == "com_error" or (len(args) >= 2 and hresult_de(erro) is not None):
        partes = [str(args[1])] if len(args) > 1 and args[1] else []
        if len(args) > 2 and args[2] and isinstance(args[2], tuple) and len(args[2]) > 2 and args[2][2]:
            partes.append(str(args[2][2]))
        if partes:
            return " - ".join(partes)
    return str(erro) or type(erro).__name__


def explicar_hresult(hr: Optional[int]) -> str:
    if hr is None:
        return ""
    nome, explicacao = HRESULTS.get(hr, ("", ""))
    return "0x%08X%s" % (hr, " %s: %s" % (nome, explicacao) if nome else "")


# ---------------------------------------------------------------- conexão

def plano_tentativas(registro: Dict[str, Any], pode_dispatch: bool) -> List[Tuple[str, str]]:
    """A ordem das tentativas: [(método, progid)].

    1. GetActiveObject do genérico; 2. Dispatch do genérico (só com pode_dispatch: o Dispatch
    conecta ao Corel aberto, mas abriria um novo se não houver); 3. cada ProgID do registro, do
    mais novo para o mais velho (GetActiveObject e, com pode_dispatch, Dispatch); 4. a reserva
    (30 a 17) que não estava no registro, só com GetActiveObject (com o Dispatch também, se o
    registro não pôde ser lido)."""
    passos = [("GetActiveObject", PROGID_GENERICO)]
    if pode_dispatch:
        passos.append(("Dispatch", PROGID_GENERICO))
    vistos = {PROGID_GENERICO.lower()}
    for item in registro.get("progids", []):
        progid = item["progid"]
        if progid.lower() in vistos:
            continue
        vistos.add(progid.lower())
        passos.append(("GetActiveObject", progid))
        if pode_dispatch:
            passos.append(("Dispatch", progid))
    sem_registro = not registro.get("disponivel")
    for progid in PROGIDS_RESERVA:
        if progid.lower() in vistos:
            continue
        passos.append(("GetActiveObject", progid))
        if pode_dispatch and sem_registro:
            passos.append(("Dispatch", progid))
    return passos


def versao_app(app: Any) -> Dict[str, Any]:
    """{'versao': '27.1.0.128', 'maior': 27, 'nome': 'CorelDRAW 2025'} (o que der para ler)."""
    maior = _tentar(lambda: int(app.VersionMajor))
    texto = _tentar(lambda: str(app.Version)) or ""
    if not re.match(r"^\d+(\.\d+)*$", texto.strip()):
        partes = [maior] + [_tentar(lambda n=n: int(getattr(app, n))) for n in ("VersionMinor", "VersionBuild")]
        texto = ".".join(str(p) for p in partes if p is not None)
    texto = texto.strip()
    if maior is None and texto:
        maior = _tentar(lambda: int(texto.split(".")[0]))
    return {"versao": texto, "maior": maior, "nome": nome_versao(maior) if maior else "CorelDRAW"}


def _validar(app: Any) -> None:
    """Confere que o objeto responde (um proxy COM quebrado falha aqui, não no meio do encaixe).
    Objetos sem o atributo (testes) passam."""
    if app is None:
        raise ErroCorel("o COM devolveu um objeto vazio")
    try:
        app.VersionMajor
    except AttributeError:
        pass


def diagnostico_base(registro: Dict[str, Any], rodando: Optional[bool]) -> Dict[str, Any]:
    return {
        "data": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "python": platform.python_version(), "python_bits": bits_python(),
        "windows": platform.platform(), "pywin32": _versao_pywin32(),
        "administrador": como_administrador(), "corel_rodando": rodando,
        "registro": registro, "tentativas": [], "dicas": list(DICAS),
    }


def conectar_detalhado(progids: Optional[Sequence[str]] = None, abrir: bool = True,
                       win32: Any = None, winreg: Any = None,
                       rodando: Optional[Callable[[], Optional[bool]]] = None) -> Tuple[Any, Dict[str, Any]]:
    """Conecta ao CorelDRAW e devolve (app, info). info: {'progid', 'metodo', 'versao', 'maior',
    'nome', 'tentativas'}.

    abrir=False (a janela do PathDraw): o Dispatch só é tentado se há um CorelDRW.exe rodando
    (ou se não deu para saber), para nunca abrir um Corel novo sem querer.
    progids: lista própria de ProgIDs (só GetActiveObject, sem registro); para testes e casos
    especiais. Falhando tudo, levanta ErroCorel com o diagnóstico.
    """
    if win32 is None:
        try:
            win32 = _importar_win32com().client
        except ImportError:
            raise ErroCorel(MSG_SEM_PYWIN32)
    esta_rodando = (rodando or corel_rodando)()
    pode_dispatch = abrir or esta_rodando is not False
    if progids is not None:
        registro = {"disponivel": False, "erro": "lista de ProgIDs fixa", "progids": []}
        passos = [("GetActiveObject", p) for p in progids]
    else:
        registro = ler_registro(winreg)
        passos = plano_tentativas(registro, pode_dispatch)
    tentativas: List[Dict[str, Any]] = []
    for metodo, progid in passos:
        try:
            app = getattr(win32, metodo)(progid)
            _validar(app)
        except Exception as erro:  # noqa: BLE001 - cada falha vira uma linha do diagnóstico
            hr = hresult_de(erro)
            tentativas.append({"metodo": metodo, "progid": progid, "ok": False, "hresult": hr,
                               "hresult_texto": explicar_hresult(hr), "erro": texto_erro(erro)})
            continue
        tentativas.append({"metodo": metodo, "progid": progid, "ok": True, "hresult": None,
                           "hresult_texto": "", "erro": ""})
        info = {"progid": progid, "metodo": metodo, "tentativas": tentativas}
        info.update(versao_app(app))
        return app, info
    diag = diagnostico_base(registro, esta_rodando)
    diag["tentativas"] = tentativas
    diag["abrir"] = bool(abrir)
    if esta_rodando is False:
        mensagem = MSG_NAO_ABERTO
    elif esta_rodando:
        mensagem = MSG_SEM_RESPOSTA
    else:
        mensagem = MSG_SEM_CONEXAO
    raise ErroCorel(mensagem, diag)


def conectar(progids: Optional[Sequence[str]] = None, abrir: bool = True, **kw: Any) -> Any:
    """Conecta ao CorelDRAW e devolve o objeto Application (veja conectar_detalhado)."""
    return conectar_detalhado(progids, abrir, **kw)[0]


def _sim_nao(valor: Optional[bool]) -> str:
    return "não deu para saber" if valor is None else ("sim" if valor else "não")


def texto_diagnostico(diag: Optional[Dict[str, Any]]) -> str:
    """O diagnóstico em texto, para copiar e mandar a quem ajuda."""
    if not diag:
        return ""
    linhas = ["PathDraw - diagnóstico da conexão com o CorelDRAW",
              "Data: %s" % diag.get("data", ""),
              "Python: %s (%s bits)%s" % (diag.get("python", "?"), diag.get("python_bits", "?"),
                                          "  <- 32 bits: prefira o Python 64 bits" if diag.get("python_bits") == 32 else ""),
              "Windows: %s" % diag.get("windows", ""),
              "pywin32: %s" % (diag.get("pywin32") or "versão desconhecida"),
              "PathDraw como administrador: %s" % _sim_nao(diag.get("administrador")),
              "CorelDRAW aberto (CorelDRW.exe rodando): %s" % _sim_nao(diag.get("corel_rodando")),
              ""]
    registro = diag.get("registro") or {}
    if not registro.get("disponivel"):
        linhas.append("Registro do Windows: não lido (%s)" % (registro.get("erro") or "?"))
    elif not registro.get("progids"):
        linhas.append("Registro do Windows (HKEY_CLASSES_ROOT): NENHUM ProgID 'CorelDRAW.Application*' encontrado.")
        linhas.append("  -> o CorelDRAW não registrou a automação COM (instale o VBA no CorelDRAW e reabra).")
    else:
        linhas.append("ProgIDs no registro (HKEY_CLASSES_ROOT):")
        for item in registro["progids"]:
            extra = []
            if item.get("versao"):
                extra.append(nome_versao(item["versao"].split(".")[0]))
            if item.get("curver"):
                extra.append("CurVer = " + item["curver"])
            extra.append("CLSID " + item["clsid"] if item.get("clsid") else "sem CLSID")
            if item.get("clsid"):
                extra.append("servidor: " + item["servidor"] if item.get("servidor")
                             else "servidor (LocalServer32) não encontrado nesta visão do registro")
            linhas.append("  - %s (%s)" % (item["progid"], "; ".join(extra)))
    linhas.append("")
    linhas.append("Tentativas (em ordem):")
    reserva = [t for t in diag.get("tentativas", []) if t["progid"] in PROGIDS_RESERVA
               and not any(i["progid"].lower() == t["progid"].lower() for i in registro.get("progids", []))]
    for n, t in enumerate([t for t in diag.get("tentativas", []) if t not in reserva], 1):
        linhas.append("  %d. %s('%s'): %s" % (n, t["metodo"], t["progid"], "OK" if t["ok"] else "falhou"))
        if not t["ok"]:
            if t.get("hresult_texto"):
                linhas.append("     HRESULT %s" % t["hresult_texto"])
            linhas.append("     erro: %s" % t.get("erro", ""))
    if reserva:
        grupos: Dict[str, List[str]] = {}
        for t in reserva:
            chave = "%s: %s" % (t["metodo"], t.get("hresult_texto") or t.get("erro") or "falhou")
            grupos.setdefault(chave, []).append(t["progid"].rsplit(".", 1)[-1])
        linhas.append("  Reserva (versões 30 a 17 fora do registro):")
        for chave, versoes in grupos.items():
            linhas.append("     %s -> %s" % (", ".join(versoes), chave))
    if not diag.get("tentativas"):
        linhas.append("  (nenhuma)")
    linhas.append("")
    linhas.append("Dicas:")
    for dica in diag.get("dicas", DICAS):
        linhas.append("  - " + dica)
    return "\n".join(linhas)


@contextmanager
def com_na_thread() -> Iterator[None]:
    """Inicia o COM na thread atual (as tarefas da janela rodam fora da thread
    principal, e cada thread precisa do CoInitialize). Sem pywin32, não faz nada."""
    try:
        import pythoncom  # type: ignore
    except ImportError:
        pythoncom = None
    iniciou = False
    if pythoncom is not None:
        try:
            pythoncom.CoInitialize()
            iniciou = True
        except Exception:
            iniciou = False
    try:
        yield
    finally:
        if iniciou:
            _tentar(pythoncom.CoUninitialize)


def _itens(colecao: Any) -> List[Any]:
    """Lista os itens de uma coleção COM do Corel (índices começam em 1)."""
    if colecao is None:
        return []
    n = int(colecao.Count)
    return [colecao.Item(i) for i in range(1, n + 1)]


def _tentar(funcao, padrao=None):
    try:
        return funcao()
    except Exception:
        return padrao


@contextlib.contextmanager
def sem_redesenho(app: Any):
    """Optimization ligado e EventsEnabled/ScreenUpdating desligados durante o bloco; o que existe nesta
    versão do Corel é SEMPRE devolvido ao valor de antes no fim (mesmo com erro)."""
    estado = {n: _tentar(lambda n=n: getattr(app, n)) for n in ("Optimization", "EventsEnabled", "ScreenUpdating")}
    try:
        for n, v in (("Optimization", True), ("EventsEnabled", False), ("ScreenUpdating", False)):
            if estado[n] is not None:
                _tentar(lambda n=n, v=v: setattr(app, n, v))
        yield
    finally:
        for n, v in estado.items():
            if v is not None:
                _tentar(lambda n=n, v=v: setattr(app, n, v))


def chave_forma(forma: Any) -> Optional[str]:
    """Um identificador estável da forma no documento (Shape.StaticID), ou None se o Corel não
    tiver. Serve para o cache da geometria e para lembrar a quantidade de cada peça."""
    sid = _tentar(lambda: int(forma.StaticID))
    return None if sid is None else "s%d" % sid


def nome_forma(forma: Any) -> str:
    """O nome da forma no Gerenciador de objetos do Corel ('' se não tiver)."""
    nome = _tentar(lambda: str(forma.Name or "")) or ""
    return re.sub(r"\s+", " ", nome).strip()[:60]


class PecaLida:
    """O que foi lido de uma forma: o contorno em mm (y para baixo, posição atual no documento),
    as linhas abertas, a espessura do contorno e se a curva foi achada."""

    __slots__ = ("indice", "chave", "nome", "poligonos", "linhas", "espessura", "achou", "do_cache",
                 "esq", "topo")

    def __init__(self, indice, chave, nome, poligonos, linhas, espessura, achou, do_cache=False,
                 esq=0.0, topo=0.0):
        self.indice, self.chave, self.nome = indice, chave, nome
        self.poligonos, self.linhas, self.espessura, self.achou = poligonos, linhas, espessura, achou
        self.do_cache = do_cache
        # LeftX/TopY da forma no momento da leitura (o contorno está nessa posição). Guardados
        # aqui para não ler o COM de novo depois: a forma pode ter sido apagada no meio.
        self.esq, self.topo = esq, topo

    def caixa(self) -> Tuple[float, float, float, float]:
        pontos = [p for e, _f in self.poligonos for p in e] + [p for l in self.linhas for p in l]
        return caixa([pontos])


def _deslocar(poligonos, linhas, dx: float, dy: float):
    if not dx and not dy:
        return poligonos, linhas
    mover = lambda anel: [(x + dx, y + dy) for x, y in anel]  # noqa: E731
    return ([(mover(e), [mover(f) for f in furos]) for e, furos in poligonos], [mover(l) for l in linhas])


class CacheGeometria:
    """Guarda o contorno lido de cada forma (pelo Shape.StaticID), para não ler os nós do Corel
    de novo a cada Simular/Encaixar (e nunca uma vez por cópia).

    A entrada vale enquanto a forma tiver o mesmo tamanho e o mesmo giro; se ela só foi movida,
    o contorno guardado é deslocado. Formas sem StaticID são sempre lidas. `leituras` conta as
    formas lidas de verdade (os testes conferem)."""

    LIMITE = 5000

    def __init__(self) -> None:
        self._itens: Dict[Any, Any] = {}
        self.leituras = 0
        self.acertos = 0

    def limpar(self) -> None:
        self._itens.clear()

    def __len__(self) -> int:
        return len(self._itens)

    @staticmethod
    def _validade(forma: Any) -> Tuple[Any, ...]:
        giro = _tentar(lambda: round(float(forma.RotationAngle), 3))
        return (round(float(forma.SizeWidth), 3), round(float(forma.SizeHeight), 3), giro)

    def obter(self, chave: Any, forma: Any, posicao: Optional[Tuple[float, float]] = None):
        """(poligonos, linhas, espessura, achou) com a posição atual, ou None. `posicao` = (LeftX, TopY) já lidos
        pelo chamador (poupa duas chamadas COM por forma); sem ela, lê da forma."""
        item = self._itens.get(chave)
        if item is None:
            return None
        validade, esq, topo, poligonos, linhas, espessura, achou = item
        if self._validade(forma) != validade:
            del self._itens[chave]
            return None
        x_atual, y_atual = posicao if posicao is not None else (float(forma.LeftX), float(forma.TopY))
        dx = x_atual - esq
        dy = -(y_atual - topo)                 # y do núcleo = -y do Corel
        poligonos, linhas = _deslocar(poligonos, linhas, dx, dy)
        self.acertos += 1
        return poligonos, linhas, espessura, achou

    def guardar(self, chave: Any, forma: Any, poligonos, linhas, espessura, achou,
                posicao: Optional[Tuple[float, float]] = None) -> None:
        if len(self._itens) >= self.LIMITE:
            self._itens.clear()
        x_atual, y_atual = posicao if posicao is not None else (float(forma.LeftX), float(forma.TopY))
        self._itens[chave] = (self._validade(forma), x_atual, y_atual,
                              poligonos, linhas, espessura, achou)


class PonteCorel:
    def __init__(self, app: Any):
        self.app = app
        doc = _tentar(lambda: app.ActiveDocument)
        if doc is None:
            raise ErroCorel("Não há documento aberto no CorelDRAW.")
        self.doc = doc
        self.avisos: List[str] = []
        # v2: índice da forma -> (ref_x - LeftX, ref_y - TopY) no Corel (veja pecas_contorno)
        self.referencias: Dict[Any, Tuple[float, float]] = {}

    @property
    def chave_documento(self) -> str:
        return str(_tentar(lambda: self.doc.FullFileName) or _tentar(lambda: self.doc.Title) or "")

    # ------------------------------------------------------------ unidades
    @contextmanager
    def em_milimetros(self) -> Iterator[None]:
        """Troca a unidade do documento para mm e devolve a original no fim."""
        antiga = self.doc.Unit
        self.doc.Unit = CDR_MILIMETRO
        try:
            yield
        finally:
            _tentar(lambda: setattr(self.doc, "Unit", antiga))

    # ------------------------------------------------------------- leitura
    @property
    def pagina(self) -> Any:
        return self.doc.ActivePage

    def tamanho_pagina(self, pagina: Any = None) -> Tuple[float, float]:
        pagina = pagina or self.pagina
        return float(pagina.SizeWidth), float(pagina.SizeHeight)

    def canto_superior_esquerdo(self, pagina: Any = None) -> Tuple[float, float]:
        """(x, y) do canto superior esquerdo da página, em coordenadas do Corel."""
        pagina = pagina or self.pagina
        esq = _tentar(lambda: float(pagina.LeftX))
        topo = _tentar(lambda: float(pagina.TopY))
        if esq is None or topo is None:
            caixa = _tentar(lambda: pagina.BoundingBox)
            if caixa is not None:
                esq = _tentar(lambda: float(caixa.Left), esq)
                topo = _tentar(lambda: float(caixa.Top), topo)
        if esq is None:
            esq = 0.0
        if topo is None:
            topo = float(pagina.SizeHeight)
        return esq, topo

    def ler_formas(self, pagina_inteira: bool = False) -> List[Any]:
        """Formas de nível mais alto (um grupo conta como uma peça só).

        Ignora formas travadas e as que estão em camadas especiais/mestras
        (guias, grade, camada da página mestra).
        """
        if pagina_inteira:
            colecao = self.pagina.Shapes
        else:
            colecao = _tentar(lambda: self.doc.SelectionRange)
            if colecao is None:
                colecao = self.app.ActiveSelectionRange
        formas = []
        travadas = 0
        for s in _itens(colecao):
            if _tentar(lambda: bool(s.Locked), False):
                travadas += 1
                continue
            camada = _tentar(lambda: s.Layer)
            if camada is not None and (
                _tentar(lambda: bool(camada.IsSpecialLayer), False)
                or _tentar(lambda: bool(camada.Master), False)
            ):
                continue
            formas.append(s)
        if travadas:
            self.avisos.append("%d forma(s) travada(s) foram ignoradas." % travadas)
        return formas

    def copiar_para_pagina_nova(self, formas: Sequence[Any], nome: str = "") -> Tuple[Any, List[Any]]:
        """Copia `formas` (de nível mais alto) para uma PÁGINA NOVA, do mesmo tamanho, no mesmo lugar e na
        mesma ordem de empilhamento; os originais não são tocados. A página nova fica ativa e as cópias
        ficam selecionadas. Devolve (página nova, cópias). Se algo falhar, apaga as cópias e a página nova
        (ErroCorel). Chamar dentro de em_milimetros()."""
        origem = self.pagina
        ordem = list(formas)
        cache_sid: Dict[int, Any] = {}

        def sid(s: Any) -> Any:                       # StaticID lido UMA vez por objeto (era 3 a 4 vezes)
            if id(s) not in cache_sid:      # guarda o próprio objeto: o id() dele não é reaproveitado
                cache_sid[id(s)] = (s, _tentar(lambda s=s: int(s.StaticID), id(s)))
            return cache_sid[id(s)][1]

        ids = {i: k for k, i in enumerate(sid(s) for s in ordem)}
        # de BAIXO para CIMA: Page.Shapes tem a de cima primeiro; o que não estiver lá vai ao fim
        na_pagina = [s for s in reversed(_tentar(lambda: _itens(origem.Shapes), []) or [])
                     if sid(s) in ids]
        vistos = {sid(s) for s in na_pagina}
        na_pagina += [s for s in ordem if sid(s) not in vistos]
        largura, altura = self.tamanho_pagina(origem)
        corner_o = self.canto_superior_esquerdo(origem)
        copias: List[Any] = []
        nova: Any = None
        try:
            nova = self._novas_paginas(1, largura, altura)[0]
            camada = self._camada_de(nova)
            corner_n = self.canto_superior_esquerdo(nova)
            with sem_redesenho(self.app):               # sem redesenho/eventos a cada objeto copiado
                for k, s in enumerate(na_pagina, 1):
                    rt.item(k, len(na_pagina), "copiando objeto")
                    esq, topo = float(s.LeftX), float(s.TopY)
                    with rt.com("Duplicate (cópia p/ página nova)"):
                        c = s.Duplicate(0, 0)
                    copias.append(c)
                    c.MoveToLayer(camada)
                    dx = (esq - corner_o[0] + corner_n[0]) - float(c.LeftX)
                    dy = (topo - corner_o[1] + corner_n[1]) - float(c.TopY)
                    if abs(dx) > 0.001 or abs(dy) > 0.001:
                        c.Move(dx, dy)
        except Exception as erro:
            for c in copias:
                _tentar(lambda c=c: c.Delete())
            if nova is not None:
                _tentar(lambda: nova.Delete())
            _tentar(lambda: origem.Activate())
            raise ErroCorel("Não consegui copiar a seleção para uma página nova (%s). Nada foi alterado." % erro)
        if nome:
            _tentar(lambda: setattr(nova, "Name", nome))
        _tentar(lambda: nova.Activate())
        _tentar(lambda: self.doc.ClearSelection())
        for c in copias:
            _tentar(lambda c=c: c.AddToSelection())
        return nova, copias

    def separar_grupos(self, formas: Sequence[Any]) -> List[Any]:
        """Troca cada grupo pelas formas de dentro dele (um nível), para cada parte
        virar uma peça. As formas que não são grupo ficam como estão."""
        saida: List[Any] = []
        for s in formas:
            filhos = _filhos_do_grupo(s)
            if filhos:
                saida.extend(f for f in filhos if not _tentar(lambda f=f: bool(f.Locked), False))
            else:
                saida.append(s)
        return saida

    def pecas(self, formas: Sequence[Any], pode_girar: bool = True) -> List[Peca]:
        """Uma Peca por forma; o id é a posição da forma na lista."""
        return [
            Peca(id=i, largura=float(s.SizeWidth), altura=float(s.SizeHeight), pode_girar=pode_girar)
            for i, s in enumerate(formas)
        ]

    # ------------------------------------------------- contorno real (v2)
    def pecas_contorno(
        self,
        formas: Sequence[Any],
        pode_girar: bool = True,
        tolerancia: float = TOLERANCIA_CURVAS,
        contar_espessura: bool = True,
        progresso: Optional[Callable[[int, int], None]] = None,
        cancelar: Optional[Callable[[], bool]] = None,
        cache: Optional[CacheGeometria] = None,
    ) -> List[Any]:
        """Uma PecaContorno por forma (o id é a posição na lista), com o contorno
        em mm (y para baixo, como o núcleo usa) e os furos.

        Só LÊ: usa shape.DisplayCurve (ou shape.Curve) e, num grupo, junta as
        partes. Sem curva legível (imagem, OLE...), usa o retângulo da forma e
        deixa um aviso. Guarda, para cada peça, onde fica o ponto de referência
        (o centro da caixa do contorno) em relação ao canto da forma: é em
        torno dele que a peça gira em aplicar(). Deve ser chamado dentro de
        em_milimetros().
        """
        lidas = self.ler_pecas(formas, tolerancia, cache=cache, progresso=progresso, cancelar=cancelar)
        return self.pecas_de_lidas(formas, lidas, pode_girar, contar_espessura)

    def pecas_de_lidas(self, formas: Sequence[Any], lidas: Sequence[PecaLida], pode_girar: bool = True,
                       contar_espessura: bool = True) -> List[Any]:
        """As PecaContorno (id = índice da forma) a partir do que já foi lido (sem falar com o
        Corel, a não ser LeftX/TopY de cada forma), e o ponto de referência de cada uma."""
        from nesting.contorno import PecaContorno

        self.referencias = {}
        saida: List[Any] = []
        for lida in lidas:
            x0, y0, x1, y1 = lida.caixa()
            ref = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            # ponto de referência no Corel (y para cima) menos o canto superior esquerdo da forma
            # (da leitura: sem tocar no COM aqui, a forma pode já ter sido apagada)
            self.referencias[lida.indice] = (ref[0] - lida.esq, -ref[1] - lida.topo)
            saida.append(PecaContorno(id=lida.indice, poligonos=lida.poligonos, linhas=lida.linhas,
                                      pode_girar=pode_girar,
                                      folga=lida.espessura / 2.0 if contar_espessura else 0.0, referencia=ref))
        return saida

    def ler_pecas(self, formas: Sequence[Any], tolerancia: float = TOLERANCIA_CURVAS,
                  cache: Optional[CacheGeometria] = None,
                  progresso: Optional[Callable[[int, int], None]] = None,
                  cancelar: Optional[Callable[[], bool]] = None) -> List[PecaLida]:
        """Lê o contorno de cada forma UMA vez (com o cache, nem isso: só confere o tamanho e a
        posição). Sem curva legível (imagem, OLE...), usa o retângulo da forma e deixa um aviso.
        Só LÊ. Deve ser chamado dentro de em_milimetros()."""
        saida: List[PecaLida] = []
        sem_curva = 0
        total = len(formas)
        doc = self.chave_documento
        for i, s in enumerate(formas):
            if cancelar is not None and cancelar():
                raise Cancelado()
            chave = chave_forma(s)
            item = None
            esq, topo = float(s.LeftX), float(s.TopY)    # lidos UMA vez por forma (o cache e a PecaLida reusam)
            chave_cache = (doc, chave, round(float(tolerancia), 4)) if chave is not None else None
            if cache is not None and chave_cache is not None:
                item = cache.obter(chave_cache, s, (esq, topo))
            do_cache = item is not None
            if item is None:
                item = ler_contorno_forma(s, tolerancia)
                if cache is not None:
                    cache.leituras += 1
                    if chave_cache is not None:
                        cache.guardar(chave_cache, s, *item, posicao=(esq, topo))
            poligonos, linhas, espessura, achou = item
            if not achou or (not poligonos and not linhas):
                sem_curva += 1
                poligonos = [(_retangulo_forma(s), [])]
                linhas = []
            saida.append(PecaLida(i, chave, nome_forma(s), poligonos, linhas, espessura, achou, do_cache,
                                  esq=esq, topo=topo))
            if progresso is not None:
                _tentar(lambda: progresso(i + 1, total))
        if sem_curva:
            self.avisos.append("%d peça(s) sem contorno legível (imagem, objeto especial) foram "
                               "encaixadas pelo retângulo." % sem_curva)
        return saida

    # ---------------------------------------------------------- aplicação
    def aplicar(
        self,
        resultado: Resultado,
        formas: Sequence[Any],
        ajustar_pagina: bool = False,
        mesma_pagina: bool = False,
        distancia_chapas: float = 20.0,
        progresso: Optional[Callable[[int, int], None]] = None,
        exemplares: Optional[Dict[Any, Sequence[int]]] = None,
        paginas_por_peca: bool = False,
        marcar_sobra: bool = False,
        centralizar_h: bool = False,
        centralizar_v: bool = False,
    ) -> List[Any]:
        """Move e gira as formas conforme o resultado, num único passo de desfazer.

        marcar_sobra: em cada chapa com sobra (resultado.sobra_chapa), um retângulo de
        contorno fino, sem preenchimento, numa camada "Sobra" da página (que não imprime).

        ajustar_pagina: muda o tamanho da página atual para o da chapa.
        mesma_pagina: chapas extras ficam lado a lado na mesma página (à
        direita, separadas por `distancia_chapas` mm) em vez de páginas novas.
        progresso: chamado como progresso(feitas, total) a cada peça (e a cada cópia criada).
        exemplares: peca_id -> índices das formas que já existem dessa peça (peças iguais
        agrupadas; padrão: só a própria forma). A colocação com copia=k usa a k-ésima; as que
        passarem disso são CRIADAS (Shape.Duplicate da primeira, antes de mexer em qualquer uma).
        centralizar_h / centralizar_v: o conjunto encaixado de cada página vai, como um bloco,
        para o centro dela nesse eixo (com mesma_pagina, o conjunto de todas as chapas é um bloco
        só). A marca da sobra não é desenhada nesse caso (a sobra deixa de ser um retângulo só).
        paginas_por_peca: cada chapa vai para uma página NOVA, com o nome de
        resultado.nomes_chapas (a página atual não muda); é o "uma peça por página".
        Devolve a lista de páginas usadas (uma por chapa).
        Deve ser chamado dentro de `em_milimetros()`.
        """
        doc, app = self.doc, self.app
        exemplares = exemplares or {}
        otimizacao = _tentar(lambda: app.Optimization)
        eventos = _tentar(lambda: app.EventsEnabled)
        doc.BeginCommandGroup(NOME_DESFAZER)
        try:
            _tentar(lambda: setattr(app, "Optimization", True))
            _tentar(lambda: setattr(app, "EventsEnabled", False))

            principal = self.pagina
            if paginas_por_peca:
                mesma_pagina = False
                paginas = self._novas_paginas(resultado.n_chapas, resultado.chapa_largura,
                                              resultado.chapa_altura) if resultado.n_chapas else []
                for k, p in enumerate(paginas):
                    nome = resultado.nome_chapa(k)
                    _tentar(lambda p=p, nome=nome: setattr(p, "Name", nome))
            else:
                if ajustar_pagina:
                    principal.SetSize(resultado.chapa_largura, resultado.chapa_altura)
                paginas = [principal]
                if not mesma_pagina and resultado.n_chapas > 1:
                    paginas += self._novas_paginas(
                        resultado.n_chapas - 1, resultado.chapa_largura, resultado.chapa_altura
                    )

            # as formas de cada colocação: as que já existem e, depois delas, as cópias novas
            precisa: Dict[Any, int] = {}
            for c in resultado.colocacoes:
                precisa[c.peca_id] = max(precisa.get(c.peca_id, 0), c.copia + 1)
            n_copias = sum(max(0, q - len(exemplares.get(pid, [pid]))) for pid, q in precisa.items())
            total = len(resultado.colocacoes) + n_copias
            feitas = [0]

            def avancar() -> None:
                feitas[0] += 1
                if progresso is not None:
                    _tentar(lambda: progresso(feitas[0], total))

            instancias: Dict[Any, List[Tuple[Any, Any]]] = {}
            for pid, q in precisa.items():
                existentes = list(exemplares.get(pid, [pid]))
                lista = [(formas[j], j) for j in existentes[:q]]
                base = existentes[0]
                for _ in range(q - len(lista)):
                    # a cópia nasce no mesmo lugar da original (ainda não mexida): o mesmo ponto de
                    # referência e o mesmo giro valem para ela
                    with rt.com("Duplicate (cópia da peça)"):
                        lista.append((formas[base].Duplicate(0, 0), base))
                    avancar()
                instancias[pid] = lista

            centralizar = centralizar_h or centralizar_v
            centro: Dict[int, Tuple[float, float]] = {}     # chapa -> (dx, dy), y para baixo
            if centralizar:
                passo = resultado.chapa_largura + distancia_chapas if mesma_pagina else 0.0
                blocos: Dict[int, List[Any]] = {}            # página -> as colocações dela
                for c in resultado.colocacoes:
                    blocos.setdefault(0 if mesma_pagina else c.chapa, []).append(c)
                for k, bloco in blocos.items():
                    pw, ph = self.tamanho_pagina(principal if mesma_pagina else paginas[k])
                    d = deslocamento_centro(
                        [(c.chapa * passo + c.x, c.y, c.largura, c.altura) for c in bloco],
                        pw, ph, centralizar_h, centralizar_v)
                    for c in bloco:
                        centro[c.chapa] = d

            for c in resultado.colocacoes:
                forma, ref_de = instancias[c.peca_id][c.copia]
                if mesma_pagina:
                    pagina = principal
                    deslocamento = c.chapa * (resultado.chapa_largura + distancia_chapas)
                else:
                    pagina = paginas[c.chapa]
                    deslocamento = 0.0
                    if c.chapa > 0 or paginas_por_peca:
                        forma.MoveToLayer(self._camada_de(pagina))
                esq, topo = self.canto_superior_esquerdo(pagina)
                dx, dy = centro.get(c.chapa, (0.0, 0.0))
                esq, topo = esq + dx, topo - dy
                if c.ref_x is not None and ref_de in self.referencias:
                    with rt.com("mover/girar pelo contorno"):
                        self._mover_pelo_contorno(forma, c, esq + deslocamento, topo, self.referencias[ref_de])
                else:
                    with rt.com("mover/girar peça"):
                        if c.girada:
                            forma.Rotate(90)
                        alvo_x = esq + deslocamento + c.x
                        alvo_y = topo - c.y
                        forma.Move(alvo_x - float(forma.LeftX), alvo_y - float(forma.TopY))
                avancar()
            if marcar_sobra and centralizar:
                self.avisos.append(AVISO_SOBRA_CENTRALIZADA)
            elif marcar_sobra:
                self._marcar_sobras(resultado, paginas, principal, mesma_pagina, distancia_chapas)
            return paginas
        finally:
            _tentar(lambda: setattr(app, "EventsEnabled", eventos if eventos is not None else True))
            _tentar(lambda: setattr(app, "Optimization", otimizacao if otimizacao is not None else False))
            doc.EndCommandGroup()
            _tentar(lambda: app.Refresh())
            _tentar(lambda: app.ActiveWindow.Refresh())

    def _mover_pelo_contorno(self, forma: Any, c: Any, base_x: float, topo: float,
                             referencia: Optional[Tuple[float, float]] = None) -> None:
        """v2: gira a forma c.angulo graus em torno do ponto de referência (o
        mesmo do cálculo) e leva esse ponto para (c.ref_x, c.ref_y) da chapa."""
        dx0, dy0 = referencia if referencia is not None else self.referencias[c.peca_id]
        ref = (float(forma.LeftX) + dx0, float(forma.TopY) + dy0)   # onde o ponto está agora
        angulo = float(c.angulo or 0.0) % 360.0
        if abs(angulo) > 1e-9 and abs(angulo - 360.0) > 1e-9:
            ref = girar_forma(forma, angulo, ref)
        alvo = (base_x + float(c.ref_x), topo - float(c.ref_y))
        forma.Move(alvo[0] - ref[0], alvo[1] - ref[1])

    def _marcar_sobras(self, resultado: Resultado, paginas: Sequence[Any], principal: Any, mesma_pagina: bool,
                       distancia_chapas: float) -> int:
        """Um retângulo na sobra de cada chapa (camada "Sobra"). Devolve quantos criou. Um erro
        aqui não desfaz o encaixe: vira um aviso."""
        criados = 0
        for i in range(resultado.n_chapas):
            s = resultado.sobra_chapa(i)
            if not s:
                continue
            pagina = principal if mesma_pagina else paginas[i]
            deslocamento = i * (resultado.chapa_largura + distancia_chapas) if mesma_pagina else 0.0
            try:
                camada = self._camada_sobra(pagina)
                esq, topo = self.canto_superior_esquerdo(pagina)
                x0 = esq + deslocamento + s["x"]
                y0 = topo - s["y"]
                r = camada.CreateRectangle(x0, y0, x0 + s["largura"], y0 - s["altura"])
            except Exception as erro:  # noqa: BLE001 - versão do Corel sem camadas/retângulo
                self.avisos.append("Não deu para marcar a sobra no Corel (%s); o encaixe foi feito." % erro)
                return criados
            _tentar(lambda: r.Fill.ApplyNoFill())
            _tentar(lambda: setattr(r.Outline, "Width", LARGURA_LINHA_SOBRA))
            _tentar(lambda: r.Outline.Color.RGBAssign(220, 38, 38))
            _tentar(lambda: setattr(r, "Name", "Sobra %s x %s mm" % (_mm_texto(s["largura"]),
                                                                    _mm_texto(s["altura"]))))
            criados += 1
        return criados

    def _camada_sobra(self, pagina: Any) -> Any:
        """A camada "Sobra" da página (criada se não existir; não imprime)."""
        for c in _itens(pagina.Layers):
            if _tentar(lambda: str(c.Name), "") == NOME_CAMADA_SOBRA:
                return c
        ativa = _tentar(lambda: pagina.ActiveLayer)
        camada = pagina.CreateLayer(NOME_CAMADA_SOBRA)
        _tentar(lambda: setattr(camada, "Printable", False))
        if ativa is not None:      # a camada em que o usuário desenha continua a mesma
            _tentar(lambda: ativa.Activate())
        return camada

    def _novas_paginas(self, quantidade: int, largura: float, altura: float) -> List[Any]:
        doc = self.doc
        antes = int(doc.Pages.Count)
        with rt.com("AddPagesEx (%d página(s))" % quantidade):
            _tentar(lambda: doc.AddPagesEx(quantidade, largura, altura))
        if int(doc.Pages.Count) < antes + quantidade:  # versão sem AddPagesEx
            doc.AddPages(quantidade)
        novas = [doc.Pages.Item(antes + k) for k in range(1, quantidade + 1)]
        for p in novas:
            w, h = self.tamanho_pagina(p)
            if abs(w - largura) > 0.01 or abs(h - altura) > 0.01:
                p.SetSize(largura, altura)
        return novas

    def _camada_de(self, pagina: Any) -> Any:
        camada = _tentar(lambda: pagina.ActiveLayer)
        if camada is not None:
            return camada
        for c in _itens(pagina.Layers):
            if not _tentar(lambda: bool(c.IsSpecialLayer), False) and not _tentar(
                lambda: bool(c.Master), False
            ):
                return c
        raise ErroCorel("A página nova não tem camada para receber as peças.")


# ---------------------------------------------------------------- giro (v2)

def girar_ponto(ponto: Tuple[float, float], angulo: float, centro: Tuple[float, float]) -> Tuple[float, float]:
    """Gira um ponto no sentido anti-horário (o do Corel, com y para cima)."""
    a = math.radians(angulo)
    cs, sn = math.cos(a), math.sin(a)
    x, y = ponto[0] - centro[0], ponto[1] - centro[1]
    return (centro[0] + x * cs - y * sn, centro[1] + x * sn + y * cs)


def girar_forma(forma: Any, angulo: float, ref: Tuple[float, float]) -> Tuple[float, float]:
    """Gira a forma `angulo` graus (anti-horário) em torno de `ref` e devolve
    onde `ref` ficou (o próprio ref, quando o RotateEx funciona).

    RotateEx(ângulo, x, y) gira em torno de um ponto dado. Se ele faltar, usa
    Rotate (em torno do centro de rotação da forma, que por padrão é o centro
    da caixa) e calcula para onde o ponto de referência foi."""
    try:
        forma.RotateEx(angulo, ref[0], ref[1])
        return ref
    except AttributeError:
        pass
    except Exception as erro:  # noqa: BLE001 - versão do Corel sem RotateEx (erro COM)
        if hresult_de(erro) is None:
            raise
    cx = _tentar(lambda: float(forma.RotationCenterX))
    cy = _tentar(lambda: float(forma.RotationCenterY))
    if cx is None or cy is None:
        cx = float(forma.LeftX) + float(forma.SizeWidth) / 2.0
        cy = float(forma.TopY) - float(forma.SizeHeight) / 2.0
    forma.Rotate(angulo)
    return girar_ponto(ref, angulo, (cx, cy))


# ---------------------------------------------------------------- leitura dos contornos (v2)

def _filhos_do_grupo(forma: Any) -> List[Any]:
    """As formas de dentro de um grupo ([] se não for grupo)."""
    if _tentar(lambda: int(forma.Type)) != CDR_GRUPO:
        return []
    return _tentar(lambda: _itens(forma.Shapes), []) or []


def _xy(no: Any) -> Tuple[float, float]:
    return float(no.PositionX), float(no.PositionY)


def ler_curva(curva: Any, tolerancia: float = TOLERANCIA_CURVAS) -> Tuple[List[List[Tuple[float, float]]],
                                                                          List[List[Tuple[float, float]]]]:
    """Lê uma Curve do Corel: (anéis fechados, linhas abertas), já em mm com y
    para BAIXO (o y do Corel com o sinal trocado). As Béziers viram polilinha
    com erro máximo `tolerancia` (mm)."""
    aneis: List[List[Tuple[float, float]]] = []
    linhas: List[List[Tuple[float, float]]] = []
    for sp in _itens(curva.SubPaths):
        segmentos = _itens(sp.Segments)
        pontos: List[Tuple[float, float]] = []
        for k, seg in enumerate(segmentos):
            if k == 0:
                pontos.append(_xy(seg.StartNode))
            fim = _xy(seg.EndNode)
            if _tentar(lambda: int(seg.Type), 0) == CDR_SEGMENTO_CURVA:
                c1 = (float(seg.StartingControlPointX), float(seg.StartingControlPointY))
                c2 = (float(seg.EndingControlPointX), float(seg.EndingControlPointY))
                pontos.extend(achatar_bezier(pontos[-1], c1, c2, fim, tolerancia))
            else:
                pontos.append(fim)
        if not segmentos:
            no = _tentar(lambda: sp.StartNode)
            if no is not None:
                pontos.append(_xy(no))
        if not pontos:
            continue
        pontos = [(x, -y) for x, y in pontos]
        fechado = bool(_tentar(lambda: sp.Closed, False))
        if not fechado and len(pontos) > 2:
            fechado = abs(pontos[0][0] - pontos[-1][0]) < 1e-6 and abs(pontos[0][1] - pontos[-1][1]) < 1e-6
        anel = limpar_anel(pontos)
        if fechado and len(anel) >= 3 and abs(area_assinada(anel)) > 1e-9:
            aneis.append(anel)
        else:
            linhas.append(pontos)
    return aneis, linhas


def _espessura(forma: Any) -> float:
    """Espessura do contorno (outline) da forma, em mm (0 sem contorno)."""
    contorno = _tentar(lambda: forma.Outline)
    if contorno is None:
        return 0.0
    if _tentar(lambda: int(contorno.Type)) == 0:   # cdrNoOutline
        return 0.0
    return max(0.0, _tentar(lambda: float(contorno.Width), 0.0) or 0.0)


def _retangulo_forma(forma: Any) -> List[Tuple[float, float]]:
    """O retângulo da forma em mm, y para baixo."""
    esq, topo = float(forma.LeftX), float(forma.TopY)
    w, h = float(forma.SizeWidth), float(forma.SizeHeight)
    return retangulo(esq, -topo, esq + max(w, 0.01), -topo + max(h, 0.01))


def ler_contorno_forma(forma: Any, tolerancia: float = TOLERANCIA_CURVAS,
                       profundidade: int = 0) -> Tuple[List[Any], List[Any], float, bool]:
    """(polígonos com furos, linhas abertas, espessura do contorno, achou_curva).

    Grupo: junta as partes (cada parte é montada sozinha, para um objeto por
    cima de outro não virar furo). Outras formas: DisplayCurve (a curva do
    que aparece na tela; serve para retângulos, elipses, textos...) ou Curve.
    Uma parte de grupo sem curva entra pelo retângulo dela. Não muda nada no
    documento.
    """
    filhos = _filhos_do_grupo(forma) if profundidade < 20 else []
    if filhos:
        poligonos: List[Any] = []
        linhas: List[Any] = []
        espessura = 0.0
        for f in filhos:
            p, l, e, achou = ler_contorno_forma(f, tolerancia, profundidade + 1)
            if not achou or (not p and not l):
                p, l = [(_retangulo_forma(f), [])], []
            poligonos += p
            linhas += l
            espessura = max(espessura, e)
        return poligonos, linhas, espessura, True
    curva = _tentar(lambda: forma.DisplayCurve)
    if curva is None:
        curva = _tentar(lambda: forma.Curve)
    if curva is None:
        return [], [], _espessura(forma), False
    aneis, linhas = ler_curva(curva, tolerancia)
    return montar_poligonos(aneis), linhas, _espessura(forma), True


def tamanho_chapa(ponte: PonteCorel, chapa: Optional[Tuple[float, float]]) -> Tuple[float, float]:
    """Tamanho pedido ou, sem pedido, o da página atual."""
    return chapa if chapa else ponte.tamanho_pagina()


def estado(conectar_corel: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
    """Situação do CorelDRAW para a janela do PathDraw (nunca levanta erro).

    Devolve {'aberto', 'documento', 'nome_documento', 'versao' (principal, ex. '27'),
    'versao_nome' (ex. 'CorelDRAW 2025 (27.1.0.128)'), 'progid' e 'conexao' (como conectou),
    'diagnostico' (texto, só quando não conectou), 'selecionadas', 'na_pagina',
    'pagina' ([largura, altura] em mm ou None), 'mensagem', 'ok'}.
    Só lê: não abre o Corel nem mexe no desenho (a unidade do documento é
    trocada para mm durante a leitura e devolvida no fim).
    """
    info: Dict[str, Any] = {
        "aberto": False, "documento": False, "nome_documento": "", "versao": "",
        "versao_nome": "", "progid": "", "conexao": "", "diagnostico": "",
        "selecionadas": 0, "na_pagina": 0, "pagina": None, "mensagem": "", "ok": False,
    }
    conexao: Dict[str, Any] = {}
    try:
        if conectar_corel is None:
            app, conexao = conectar_detalhado(abrir=False)
        else:
            app = conectar_corel()
    except ErroCorel as erro:
        info["mensagem"] = str(erro)
        info["diagnostico"] = erro.diagnostico_texto
        return info
    except Exception as erro:  # COM com erro inesperado
        info["mensagem"] = "Não consegui falar com o CorelDRAW (%s)." % erro
        return info
    if app is None:
        info["mensagem"] = MSG_NAO_ABERTO
        return info
    info["aberto"] = True
    if not conexao:
        conexao = versao_app(app)
    maior = conexao.get("maior")
    if maior:
        info["versao"] = str(maior)
        info["versao_nome"] = "%s (%s)" % (conexao["nome"], conexao.get("versao") or maior)
    info["progid"] = conexao.get("progid", "")
    if info["progid"]:
        info["conexao"] = "%s('%s')" % (conexao.get("metodo", ""), info["progid"])
    try:
        ponte = PonteCorel(app)
    except ErroCorel:
        info["mensagem"] = "CorelDRAW aberto, mas sem documento. Abra o desenho e clique em Atualizar."
        return info
    info["documento"] = True
    info["nome_documento"] = str(_tentar(lambda: ponte.doc.Title) or _tentar(lambda: ponte.doc.Name) or "")
    try:
        with ponte.em_milimetros():
            info["pagina"] = [round(v, 2) for v in ponte.tamanho_pagina()]
            info["selecionadas"] = len(ponte.ler_formas(pagina_inteira=False))
            info["na_pagina"] = len(ponte.ler_formas(pagina_inteira=True))
    except Exception as erro:
        info["mensagem"] = "Não consegui ler o documento do CorelDRAW (%s)." % erro
        return info
    info["ok"] = True
    if info["selecionadas"]:
        info["mensagem"] = "%d peça(s) selecionada(s)." % info["selecionadas"]
    else:
        info["mensagem"] = "Nenhuma peça selecionada (a página tem %d)." % info["na_pagina"]
    return info
