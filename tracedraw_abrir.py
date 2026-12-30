"""O cartão do TraceDraw no launcher: conferir e abrir (Python puro; a MESMA lógica nas janelas web e Tk).

Regras:
  - ao abrir o launcher, se há uma instalação e o TraceDraw está fechado, abre UMA vez (opção 'Abrir o TraceDraw junto',
    ligada por padrão, em `tracedraw_abrir_junto` do config.local.json). Se o usuário fechar depois, não reabre;
  - nunca abre uma segunda janela: confere de novo os processos logo antes de abrir e só há uma abertura por vez;
    sem conseguir ler a lista de processos, não abre sozinho;
  - depois de abrir, espera a conexão numa thread própria (o launcher segue livre).
O CorelDRAW nunca é aberto por aqui nem por nenhum outro caminho do launcher.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import tracedraw_deteccao as det

CHAVE_JUNTO = "tracedraw_abrir_junto"      # config.local.json: abrir o TraceDraw junto com o launcher
ARQUIVO_CONFIG_LOCAL = "config.local.json"
FLAG_JA_TRATADO = "--tracedraw-ja-tratado"  # o launcher reiniciado por uma atualização não abre de novo
TEXTO_ABRINDO = "Abrindo o TraceDraw..."
TEXTO_FALHOU = "Não deu para abrir o TraceDraw."
ESPERA = 30.0                              # segundos esperando a conexão depois de abrir
INTERVALO = 1.5
MINIMO_MCP_DESLIGADO = 8.0                 # aberto há este tempo e com a opção desligada: não adianta esperar mais


def _ler(pasta: str) -> Optional[Dict[str, Any]]:
    """O config.local.json ({} se não existe; None se existe e não dá para ler)."""
    caminho = os.path.join(pasta, ARQUIVO_CONFIG_LOCAL)
    if not os.path.isfile(caminho):
        return {}
    try:
        with open(caminho, "r", encoding="utf-8-sig") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) else None
    except (OSError, ValueError):
        return None


def abrir_junto(pasta: str) -> bool:
    return (_ler(pasta) or {}).get(CHAVE_JUNTO) is not False


def guardar_abrir_junto(ligado: bool, pasta: str) -> str:
    """Grava só esta chave, sem perder as outras (troca atômica). Devolve '' ou o erro."""
    dados = _ler(pasta)
    if dados is None:
        return "Não deu para guardar a opção: o config.local.json está com erro."
    dados[CHAVE_JUNTO] = bool(ligado)
    caminho = os.path.join(pasta, ARQUIVO_CONFIG_LOCAL)
    try:
        with open(caminho + ".novo", "w", encoding="utf-8", newline="\n") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(caminho + ".novo", caminho)
    except OSError:
        return "Não deu para guardar a opção no config.local.json."
    return ""


class Cartao:
    """`publicar(dados)` mostra o cartão: {'situacao', 'texto', 'ok' (None = neutro), 'detalhes', 'pode_abrir',
    'abrir_junto'}. `avaliar(sis=, instalacoes=)` = launcher.verificar_tracedraw (só lê). `ao_tratar()` é chamado
    quando a abertura desta vez já foi resolvida (abriu ou já estava aberto)."""

    def __init__(self, publicar: Callable[[Dict[str, Any]], None], avaliar: Callable[..., Dict[str, Any]], pasta: str,
                 sis: Optional[det.Sistema] = None, ja_tratado: bool = False, ao_tratar: Optional[Callable[[], None]] = None,
                 registrar: Optional[Callable[[str, str], Any]] = None, espera: float = ESPERA,
                 intervalo: float = INTERVALO):
        self._publicar, self._avaliar, self.pasta = publicar, avaliar, pasta
        self.sis = sis or det.Sistema()
        self._decidido = ja_tratado
        self._ao_tratar, self._registrar = ao_tratar, registrar
        self.espera, self.intervalo = espera, intervalo
        self._trava = threading.Lock()
        self._abrindo = False
        self._registradas: set = set()
        self.threads: List[threading.Thread] = []

    # ------------------------------------------------------------ mostrar
    def _mostrar(self, r: Dict[str, Any]) -> None:
        situacao = r.get("situacao", "")
        detalhes = r.get("detalhes", "")
        if situacao in ("falhou_abrir", "nao_respondeu") and situacao not in self._registradas:
            self._registradas.add(situacao)          # problema de verdade: vai para o log (uma vez por abertura)
            if self._registrar:
                self._registrar("TraceDraw: " + r["texto"], detalhes)
        self._publicar({"situacao": situacao, "texto": r["texto"], "ok": r.get("ok"), "detalhes": detalhes,
                        "pode_abrir": situacao in ("fechado", "falhou_abrir", "indefinido") and bool(r.get("instalacoes")),
                        "abrir_junto": abrir_junto(self.pasta)})

    def _mostrar_abrindo(self) -> None:
        self._mostrar({"situacao": "abrindo", "texto": TEXTO_ABRINDO, "ok": None})

    # ------------------------------------------------------------ conferir
    def conferir(self, ao_abrir_launcher: bool = False) -> None:
        """Confere e mostra. Só com ao_abrir_launcher, e só na primeira vez, pode abrir o TraceDraw."""
        with self._trava:
            primeira = ao_abrir_launcher and not self._decidido
            if primeira:
                self._decidido = True
        if self._abrindo:
            self._mostrar_abrindo()
            return
        r = self._avaliar(sis=self.sis)
        if primeira and r.get("aberto"):
            self._tratado()
        if primeira and r.get("situacao") == "fechado" and abrir_junto(self.pasta) and self._comecar():
            # abre já (o launcher pode fechar logo em seguida); só a espera pela conexão vai para outra thread
            if self._iniciar(r["instalacoes"], sozinho=True):
                self._thread(lambda: self._esperar(r["instalacoes"]))
            return
        with self._trava:
            mostrar = not self._abrindo              # o botão 'Abrir TraceDraw' pode ter sido clicado enquanto conferia
        if mostrar:
            self._mostrar(r)

    def _tratado(self) -> None:
        if self._ao_tratar:
            self._ao_tratar()

    # ------------------------------------------------------------ abrir
    def abrir_agora(self) -> bool:
        """O botão 'Abrir TraceDraw'. False se já há uma abertura em andamento."""
        if not self._comecar():
            return False

        def tarefa() -> None:
            instalacoes = self._avaliar(sis=self.sis).get("instalacoes") or []
            if self._iniciar(instalacoes, sozinho=False):
                self._esperar(instalacoes)
        self._thread(tarefa)
        return True

    def _comecar(self) -> bool:
        with self._trava:
            if self._abrindo:
                return False
            self._abrindo = True
        self._mostrar_abrindo()
        return True

    def _terminar(self, r: Dict[str, Any]) -> None:
        self._abrindo = False
        self._mostrar(r)

    def _falhou(self, r: Dict[str, Any], motivo: str) -> None:
        self._terminar(dict(r, situacao="falhou_abrir", texto=TEXTO_FALHOU, ok=False,
                            detalhes="Falhou ao abrir: %s\n%s" % (motivo, r.get("detalhes", ""))))

    def _iniciar(self, instalacoes: List[Dict[str, Any]], sozinho: bool) -> bool:
        """Confere de novo se está fechado e abre. True = abriu e falta esperar a conexão."""
        r: Dict[str, Any] = {"texto": TEXTO_FALHOU}
        try:
            r = self._avaliar(sis=self.sis, instalacoes=instalacoes)
            if r.get("aberto") or not instalacoes or (sozinho and r.get("aberto") is not False):
                if r.get("aberto"):
                    self._tratado()
                self._terminar(r)
                return False
            ok, detalhe = det.abrir(instalacoes, self.sis)
        except Exception as erro:  # noqa: BLE001 - o launcher nunca para por causa do TraceDraw
            ok, detalhe = False, "%s: %s" % (type(erro).__name__, erro)
        if not ok:
            self._falhou(r, detalhe)
            return False
        self._tratado()
        return True

    def _esperar(self, instalacoes: List[Dict[str, Any]]) -> None:
        """Espera a conexão (até `espera` s). Sumiu da lista depois de aparecer = o usuário fechou: não reabre."""
        inicio = time.monotonic()
        visto, sumiu = None, 0
        r: Dict[str, Any] = {"texto": TEXTO_FALHOU}
        while True:
            time.sleep(self.intervalo)
            agora = time.monotonic()
            try:
                r = self._avaliar(sis=self.sis, instalacoes=instalacoes)
            except Exception as erro:  # noqa: BLE001
                r = {"texto": TEXTO_FALHOU, "detalhes": str(erro)}
            if r.get("situacao") in ("conectado", "antiga"):
                break
            if r.get("aberto"):
                visto, sumiu = visto or agora, 0
                if (r.get("situacao") == "mcp_desligado" and r.get("opcao_desligada")
                        and agora - visto >= MINIMO_MCP_DESLIGADO):
                    break
            elif visto and r.get("aberto") is False:
                sumiu += 1
                if sumiu >= 2:
                    break
            if agora - inicio >= self.espera:
                break
        if not visto and not r.get("aberto") and r.get("situacao") != "indefinido":
            self._falhou(r, "o TraceDraw não apareceu em %d s" % round(self.espera))
        else:
            self._terminar(r)

    # ------------------------------------------------------------ opção e threads
    def guardar_opcao(self, ligado: bool) -> str:
        """A caixinha 'Abrir o TraceDraw junto' (vale na próxima abertura do launcher). Devolve '' ou o erro."""
        return guardar_abrir_junto(ligado, self.pasta)

    def _thread(self, alvo: Callable[[], None]) -> None:
        def rodar() -> None:
            try:
                alvo()
            except Exception as erro:  # noqa: BLE001
                self._falhou({"texto": TEXTO_FALHOU}, "%s: %s" % (type(erro).__name__, erro))
        t = threading.Thread(target=rodar, name="abrir-tracedraw", daemon=True)
        self.threads.append(t)
        t.start()
