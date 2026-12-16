"""Log de tempo em tempo real do PathDraw (núcleo, Python puro, sem COM).

Serve para descobrir ONDE o programa demora ou trava. Cada execução (encaixar, adesivo, SVG,
catálogo...) vira um arquivo `logs/tempo-AAAAMMDD-HHMMSS-<ação>.log`, gravado linha a linha (dá para
abrir no Bloco de Notas enquanto roda), e as mesmas linhas vão ao vivo para a tela por um `sink`.

Uso:
    registro_tempo.iniciar("SVG")                 # abre a execução (fora de uma execução tudo é no-op)
    with registro_tempo.etapa("cores", total=800):    # etapa/subetapa: início, fim e duração (ms)
        for i, forma in enumerate(formas, 1):
            registro_tempo.item(i, 800, "convertendo cor")   # objeto atual (só 1 atribuição por objeto)
            with registro_tempo.com("ConvertToCMYK"):        # chamada pesada ao Corel (> 2 s = LENTO)
                ...
    registro_tempo.fim()                          # resumo com as 5 etapas mais lentas

Níveis: 'normal' (etapas, chamadas COM lentas, batimento, resumo; NADA por objeto) e 'detalhado'
(também uma linha por objeto e por chamada COM). Padrão por enquanto: 'detalhado'.
O batimento (heartbeat) sai a cada ~5 s numa thread própria: mostra a etapa, o objeto e há quanto
tempo está nele, então dá para ver onde travou mesmo que a etapa nunca termine.
"""
from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

NIVEIS = ("normal", "detalhado")
NIVEL_PADRAO = "detalhado"
LIMITE_LENTO_S = 2.0          # chamada COM (ou objeto) acima disto é marcada LENTO
INTERVALO_BATIMENTO_S = 5.0
INTERVALO_TELA_S = 0.25       # a tela recebe as linhas em lotes, no máximo a cada tanto
MAX_ARQUIVOS = 20
PREFIXO = "tempo-"
MAX_LINHAS_MEMORIA = 5000     # o que a tela pode pedir de volta (aba aberta depois)


def _ms(segundos: float) -> str:
    ms = segundos * 1000.0
    if ms >= 60000:
        return "%d min %04.1f s" % (int(ms // 60000), (ms % 60000) / 1000.0)
    if ms >= 1000:
        return "%.2f s" % (ms / 1000.0)
    return "%d ms" % round(ms)


class _Etapa:
    __slots__ = ("nome", "caminho", "inicio", "total", "fim")

    def __init__(self, nome: str, caminho: str, inicio: float, total: Optional[int]) -> None:
        self.nome, self.caminho, self.inicio, self.total, self.fim = nome, caminho, inicio, total, None


class Registro:
    def __init__(self) -> None:
        self._trava = threading.RLock()
        self.nivel = NIVEL_PADRAO
        self.sink: Optional[Callable[[List[str]], None]] = None
        self.pasta: Optional[str] = None
        self.intervalo_batimento = INTERVALO_BATIMENTO_S
        self.limite_lento = LIMITE_LENTO_S
        self.relogio: Callable[[], float] = time.perf_counter
        self.max_arquivos = MAX_ARQUIVOS
        self.linhas: List[str] = []
        self.caminho: Optional[str] = None
        self._ativo = False
        self._profundidade = 0     # iniciar() aninhado: só o de fora abre e fecha
        self._arquivo: Any = None
        self._t0 = 0.0
        self._pilha: List[_Etapa] = []
        self._feitas: List[_Etapa] = []
        self._lentas_com: List[Any] = []
        self._item: Optional[Any] = None       # (rotulo, i, total, desde)
        self._com: Optional[Any] = None        # (rotulo, desde)
        self._pendentes: List[str] = []
        self._parar = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ultimo_batimento = 0.0
        self.contagem_com = 0
        # Observador do andamento (barra de progresso): observador(evento, nome, i, total), com evento
        # 'inicio'/'fim' (etapa) ou 'item'. Funciona mesmo sem log ativo; erro nele nunca atrapalha o trabalho.
        self.observador: Optional[Callable[[str, str, Optional[int], Optional[int]], None]] = None

    def _avisar(self, evento: str, nome: str, i: Optional[int], total: Optional[int]) -> None:
        obs = self.observador
        if obs is not None:
            try:
                obs(evento, nome, i, total)
            except Exception:
                pass

    # ------------------------------------------------------------ configuração
    def definir_nivel(self, nivel: str) -> str:
        self.nivel = nivel if nivel in NIVEIS else NIVEL_PADRAO
        return self.nivel

    @property
    def detalhado(self) -> bool:
        return self.nivel == "detalhado"

    @property
    def ativo(self) -> bool:
        return self._ativo

    # ------------------------------------------------------------ saída
    def _escrever(self, tipo: str, texto: str) -> None:
        agora = self.relogio()
        linha = "%s +%s  %-8s %s" % (datetime.now().strftime("%H:%M:%S.%f")[:-3],
                                     _ms(agora - self._t0).rjust(9), tipo, texto)
        with self._trava:
            self.linhas.append(linha)
            if len(self.linhas) > MAX_LINHAS_MEMORIA:
                del self.linhas[:len(self.linhas) - MAX_LINHAS_MEMORIA]
            self._pendentes.append(linha)
            if self._arquivo is not None:
                try:
                    self._arquivo.write(linha + "\n")
                    self._arquivo.flush()
                except OSError:
                    self._arquivo = None

    def _despachar(self) -> None:
        with self._trava:
            lote, self._pendentes = self._pendentes, []
        if lote and self.sink is not None:
            try:
                self.sink(lote)
            except Exception:
                pass

    def _rotacionar(self) -> None:
        try:
            nomes = sorted(n for n in os.listdir(self.pasta) if n.startswith(PREFIXO) and n.endswith(".log"))
            for n in nomes[:max(0, len(nomes) - self.max_arquivos)]:
                try:
                    os.remove(os.path.join(self.pasta, n))
                except OSError:
                    pass
        except OSError:
            pass

    # ------------------------------------------------------------ execução
    def iniciar(self, acao: str = "execucao", pasta: Optional[str] = None) -> Optional[str]:
        """Abre uma execução (cria o arquivo, liga o batimento). Chamada aninhada só conta. Devolve o caminho."""
        with self._trava:
            if self._ativo:
                self._profundidade += 1
                return self.caminho
            self._ativo = True
            self._profundidade = 1
            self._t0 = self.relogio()
            self._pilha, self._feitas, self._lentas_com = [], [], []
            self._item = self._com = None
            self.contagem_com = 0
            self.linhas = []
            self._pendentes = []
            self.caminho = None
            self._arquivo = None
            pasta = pasta or self.pasta
            if pasta:
                try:
                    os.makedirs(pasta, exist_ok=True)
                    seguro = "".join(c if c.isalnum() else "-" for c in acao.lower()).strip("-") or "execucao"
                    base = "%s%s-%s" % (PREFIXO, datetime.now().strftime("%Y%m%d-%H%M%S"), seguro)
                    caminho, n = os.path.join(pasta, base + ".log"), 1
                    while os.path.exists(caminho):
                        n += 1
                        caminho = os.path.join(pasta, "%s-%d.log" % (base, n))
                    self._arquivo = open(caminho, "w", encoding="utf-8", buffering=1)
                    self.caminho = caminho
                    self.pasta = pasta
                    self._rotacionar()
                except OSError:
                    self._arquivo = None
            self._escrever("EXECUÇÃO", "%s (nível %s; batimento a cada %g s; LENTO > %g s)" % (
                acao, self.nivel, self.intervalo_batimento, self.limite_lento))
            self._parar.clear()
            self._ultimo_batimento = self.relogio()
            self._thread = threading.Thread(target=self._vigiar, name="log-tempo", daemon=True)
            self._thread.start()
            return self.caminho

    def _vigiar(self) -> None:
        while not self._parar.wait(INTERVALO_TELA_S if self.sink else 0.1):
            if self.relogio() - self._ultimo_batimento >= self.intervalo_batimento:
                self._batimento()
            self._despachar()

    def _batimento(self) -> None:
        with self._trava:
            if not self._ativo:
                return
            agora = self.relogio()
            self._ultimo_batimento = agora
            etapa = self._pilha[-1] if self._pilha else None
            partes = ["♥ ainda trabalhando"]
            if etapa:
                partes.append("etapa '%s' há %s" % (etapa.caminho, _ms(agora - etapa.inicio)))
            if self._item:
                rotulo, i, total, desde = self._item
                partes.append("objeto %s há %s" % (self._rotulo_item(rotulo, i, total), _ms(agora - desde)))
            if self._com:
                partes.append("chamada COM '%s' há %s" % (self._com[0], _ms(agora - self._com[1])))
            self._escrever("BATIMENTO", " · ".join(partes))

    @staticmethod
    def _rotulo_item(rotulo: str, i: int, total: Optional[int]) -> str:
        return "%s %d/%d" % (rotulo, i, total) if total else "%s %d" % (rotulo, i)

    def fim(self) -> Optional[str]:
        """Fecha a execução: fecha etapas esquecidas, escreve o resumo (5 etapas mais lentas) e devolve o texto."""
        with self._trava:
            if not self._ativo:
                return None
            self._profundidade -= 1
            if self._profundidade > 0:
                return None
            while self._pilha:
                self._fechar_etapa("interrompida")
            self._fechar_item()
            total = self.relogio() - self._t0
            lentas = sorted(self._feitas, key=lambda e: (e.fim or 0) - e.inicio, reverse=True)[:5]
            self._escrever("RESUMO", "execução concluída em %s; %d chamada(s) COM cronometrada(s)"
                           % (_ms(total), self.contagem_com))
            for k, e in enumerate(lentas, 1):
                self._escrever("RESUMO", "%d. %s: %s" % (k, e.caminho, _ms((e.fim or 0) - e.inicio)))
            if self._lentas_com:
                self._escrever("RESUMO", "chamadas COM LENTAS: %d (a pior: %s, %s)" % (
                    len(self._lentas_com), max(self._lentas_com, key=lambda x: x[1])[0],
                    _ms(max(x[1] for x in self._lentas_com))))
            texto = "\n".join(self.linhas)
            self._ativo = False
            self._parar.set()
            if self._arquivo is not None:
                try:
                    self._arquivo.close()
                except OSError:
                    pass
                self._arquivo = None
        self._despachar()
        return texto

    # ------------------------------------------------------------ etapas
    def _abrir_etapa(self, nome: str, total: Optional[int]) -> Optional[_Etapa]:
        self._avisar("inicio", nome, None, total)
        with self._trava:
            if not self._ativo:      # sem log: só um marcador, para o observador receber o 'fim'
                return _Etapa(nome, nome, 0.0, total) if self.observador is not None else None
            caminho = (self._pilha[-1].caminho + " > " + nome) if self._pilha else nome
            e = _Etapa(nome, caminho, self.relogio(), total)
            self._pilha.append(e)
            self._escrever("INÍCIO", "%s%s" % (caminho, " (%d objetos)" % total if total is not None else ""))
            return e

    def _fechar_etapa(self, nota: str = "") -> None:
        with self._trava:
            if not self._pilha:
                return
            self._fechar_item()
            e = self._pilha.pop()
            e.fim = self.relogio()
            self._feitas.append(e)
            dur = e.fim - e.inicio
            self._escrever("FIM", "%s: %s%s%s" % (e.caminho, _ms(dur), " (%s)" % nota if nota else "",
                                                  "  LENTO" if dur >= self.limite_lento else ""))
        self._avisar("fim", e.nome, None, e.total)

    def abrir(self, nome: str, total: Optional[int] = None) -> Optional[_Etapa]:
        """Forma sem `with` (para laços grandes sem reindentar): guarde o retorno e chame fechar(e) num finally."""
        return self._abrir_etapa(nome, total)

    def fechar(self, e: Optional[_Etapa]) -> None:
        if e is None:
            return
        with self._trava:
            if e not in self._pilha:
                if not self._ativo:
                    self._avisar("fim", e.nome, None, e.total)
                return
            # fecha também subetapas que ficaram abertas por exceção
            while self._pilha and self._pilha[-1] is not e:
                self._fechar_etapa("interrompida")
            if self._pilha:
                self._fechar_etapa()

    @contextmanager
    def etapa(self, nome: str, total: Optional[int] = None):
        e = self._abrir_etapa(nome, total)
        try:
            yield
        finally:
            self.fechar(e)

    # ------------------------------------------------------------ objeto atual
    def _fechar_item(self) -> None:
        if self._item is None:
            return
        rotulo, i, total, desde = self._item
        dur = self.relogio() - desde
        self._item = None
        if dur >= self.limite_lento:
            self._escrever("LENTO", "objeto %s: %s" % (self._rotulo_item(rotulo, i, total), _ms(dur)))
        elif self.detalhado:
            self._escrever("OBJETO", "%s: %s" % (self._rotulo_item(rotulo, i, total), _ms(dur)))

    def item(self, i: int, total: Optional[int] = None, rotulo: str = "objeto") -> None:
        """Marca o objeto atual. Barato: sem log por objeto no nível normal (só LENTO e o batimento)."""
        if self.observador is not None:
            self._avisar("item", rotulo, i, total)
        if not self._ativo:
            return
        with self._trava:
            self._fechar_item()
            self._item = (rotulo, i, total, self.relogio())

    def sem_item(self) -> None:
        if self._ativo:
            with self._trava:
                self._fechar_item()

    # ------------------------------------------------------------ chamadas COM
    @contextmanager
    def com(self, rotulo: str):
        """Cronometra uma chamada pesada ao Corel; >= limite_lento vira LENTO (em qualquer nível)."""
        if not self._ativo:
            yield
            return
        t = self.relogio()
        self._com = (rotulo, t)
        try:
            yield
        finally:
            dur = self.relogio() - t
            self._com = None
            self.contagem_com += 1
            if dur >= self.limite_lento:
                self._lentas_com.append((rotulo, dur))
                self._escrever("LENTO", "COM %s: %s" % (rotulo, _ms(dur)))
            elif self.detalhado:
                self._escrever("COM", "%s: %s" % (rotulo, _ms(dur)))

    def nota(self, texto: str) -> None:
        if self._ativo:
            self._escrever("INFO", texto)


# instância única do programa + atalhos de módulo
REGISTRO = Registro()
iniciar = REGISTRO.iniciar
fim = REGISTRO.fim
etapa = REGISTRO.etapa
abrir = REGISTRO.abrir
fechar = REGISTRO.fechar
item = REGISTRO.item
sem_item = REGISTRO.sem_item
com = REGISTRO.com
nota = REGISTRO.nota
definir_nivel = REGISTRO.definir_nivel
