"""O programa de desenho por trás do PathDraw: a interface `Motor` e a escolha entre o CorelDRAW e o TraceDraw.

O núcleo (nesting/) não sabe com quem fala. O serviço (servico.py) pede ao motor uma PONTE já conectada e usa
sempre as mesmas operações do encaixe:

    ponte.avisos                     lista de avisos para o relatório
    ponte.em_milimetros()            bloco 'with' com o documento em mm
    ponte.ler_formas(pagina_inteira) as formas (seleção ou página), de nível mais alto
    ponte.separar_grupos(formas)     cada grupo vira as formas de dentro (um nível)
    ponte.tamanho_pagina()           (largura, altura) da página ativa, em mm
    ponte.pecas(formas, pode_girar)  as caixas (encaixe por retângulo)
    ponte.ler_pecas(formas, ...)     os contornos (corel.PecaLida), uma leitura por forma
    ponte.pecas_de_lidas(...)        as PecaContorno do núcleo
    ponte.aplicar(resultado, ...)    move e gira tudo num único passo de desfazer

As formas devolvidas têm StaticID e Name (corel.chave_forma/nome_forma funcionam com as duas pontes).

`MotorCorel` só embrulha o corel.py atual: NADA muda no comportamento do Corel. `motor_tracedraw.MotorTraceDraw`
fala com a janela aberta do TraceDraw (MCP por HTTP local). O TraceDraw faz o ENCAIXE, o SVG e a base
(tracedraw_acabamento.py), o ADESIVO (ADESIVOS e 'Transformar em adesivo', tracedraw_adesivo.py), o 'Enviar ao
catálogo' e o 'Material sugerido' (tracedraw_catalogo.py): todas as funções. EM_BREVE/msg_em_breve ficam para um
motor futuro que não faça alguma função (texto genérico).

A escolha fica no config.local.json, chave 'motor' ('corel' | 'tracedraw'); o padrão é o Corel.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, Optional

import corel

COREL = "corel"
TRACEDRAW = "tracedraw"
NOMES = (COREL, TRACEDRAW)
PADRAO = COREL
CHAVE_CONFIG = "motor"
ROTULOS = {COREL: "CorelDRAW", TRACEDRAW: "TraceDraw"}
EM_BREVE = "ainda não existe neste programa de desenho"   # hoje nada usa: o TraceDraw faz tudo
MSG_TROCAR_BASE = ("Achar e tirar a base em perspectiva só existe no TraceDraw; no CorelDRAW, apague a base desenhada e "
                   "use Criar base agora.")
MSG_FAZER_TUDO = "Fazer tudo só existe no TraceDraw. No CorelDRAW, vá por partes, com os botões abaixo."
# as funções do PathDraw e quem já faz cada uma
FUNCOES = ("encaixe", "adesivo", "svg", "base", "catalogo", "materiais")


def ler_nome(valor: Any) -> str:
    """'corel' ou 'tracedraw'; qualquer outra coisa vira o padrão (Corel)."""
    v = str(valor or "").strip().lower()
    return v if v in NOMES else PADRAO


def nome_da_config(cfg: Optional[Dict[str, Any]]) -> str:
    return ler_nome((cfg or {}).get(CHAVE_CONFIG))


def msg_em_breve(funcao: str = "") -> str:
    """O texto de quando a função ainda não existe no TraceDraw."""
    nomes = {"adesivo": "ADESIVOS", "svg": "SVG", "base": "a base", "catalogo": "enviar ao catálogo",
             "materiais": "o material sugerido"}
    alvo = nomes.get(funcao, "esta função")
    return ("%s: %s. Para esta função, escolha o CorelDRAW." % (alvo[0].upper() + alvo[1:], EM_BREVE))


def trocar_nome(texto: str, motor: "Motor") -> str:
    """As mensagens do serviço falam em CorelDRAW; com outro motor, o nome dele."""
    if motor is None or motor.nome == COREL:
        return texto
    return re.sub(r"\bCorel\b", motor.rotulo, texto.replace("CorelDRAW", motor.rotulo))


class Motor:
    """A interface: o que o serviço precisa de um programa de desenho."""

    nome = ""
    rotulo = ""
    Erro = corel.ErroCorel          # erros que viram ok=False com a mensagem (não exceção inesperada)
    SEM_IGUAL: Dict[str, str] = {}  # opções da tela sem igual neste programa: id do campo -> motivo (desligadas)
    INDISPONIVEL: Dict[str, str] = {}   # botões que só outro programa tem: id do botão -> aviso (desligados)

    def suporta(self, funcao: str) -> bool:
        return funcao == "encaixe"

    @contextmanager
    def na_thread(self) -> Iterator[None]:
        """O que a thread precisa para falar com o programa (o COM do Windows, no Corel)."""
        yield

    def conectar(self, conectar_app: Optional[Callable[[], Any]] = None) -> Any:
        """A ponte já conectada (veja o topo do arquivo). Erro de conexão: self.Erro com a mensagem."""
        raise NotImplementedError

    def estado(self, conectar_app: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
        """A situação para a janela (mesmo formato de corel.estado); nunca levanta erro."""
        raise NotImplementedError


class MotorCorel(Motor):
    """O CorelDRAW por COM, exatamente como antes (corel.py)."""

    nome = COREL
    rotulo = ROTULOS[COREL]
    Erro = corel.ErroCorel
    INDISPONIVEL = {"btn-cat-base-trocar": MSG_TROCAR_BASE, "btn-cat-tudo": MSG_FAZER_TUDO}

    def suporta(self, funcao: str) -> bool:
        return True

    @contextmanager
    def na_thread(self) -> Iterator[None]:
        with corel.com_na_thread():
            yield

    def conectar(self, conectar_app: Optional[Callable[[], Any]] = None) -> Any:
        conectar_app = conectar_app or (lambda: corel.conectar(abrir=False))
        return corel.PonteCorel(conectar_app())

    def estado(self, conectar_app: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
        return corel.estado(conectar_app)


_CACHE: Dict[str, Motor] = {}


def obter(nome: Any = None) -> Motor:
    """O motor pelo nome ('corel' / 'tracedraw'; inválido ou vazio = Corel)."""
    nome = ler_nome(nome)
    if nome not in _CACHE:
        if nome == TRACEDRAW:
            import motor_tracedraw
            _CACHE[nome] = motor_tracedraw.MotorTraceDraw()
        else:
            _CACHE[nome] = MotorCorel()
    return _CACHE[nome]
