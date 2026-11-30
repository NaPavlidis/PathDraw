"""Predefinições (conjuntos de configurações) do PathDraw: 'Adesivo', 'MDF' e as do usuário.

Núcleo em Python puro (sem janela, sem COM). Cada predefinição guarda TODAS as opções do
encaixe (chapa, espaçamento e margem, inclusive 0, rotação, modo, precisão, sobra...) e as
opções do ADESIVOS e do SVG (dpi, modo de cor, regras antigas, limite). O arquivo
`predefinicoes.local.json` fica na mesma pasta do `config.local.json` (os dois no .gitignore,
então sobrevivem às atualizações) e lembra qual foi a última predefinição usada.

Quem só tem o config.local.json (versões antigas) continua igual: sem arquivo, as duas
predefinições iniciais nascem na hora e nenhuma fica selecionada.
"""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import configuracao

ARQUIVO = "predefinicoes.local.json"
VERSAO = 1
MAX_NOME = configuracao.MAX_NOME
MAX_PREDEFINICOES = 30

# o que entra na predefinição: as opções do encaixe (as mesmas que o config.local.json lembra)...
CHAVES_ENCAIXE = ("tamanho", "largura", "altura", "espaco", "margem", "rotacao", "pagina_inteira",
                  "mesma_pagina", "ajustar_pagina", "modo", "precisao", "limite_tempo", "separar_grupos",
                  "separar_paginas", "agrupar_iguais", "max_chapas", "sobra", "lado_sobra", "marcar_sobra")
# ...e as do ADESIVOS e do SVG (a 'pagina_inteira' delas é a mesma do encaixe)
CHAVES_ACABAMENTO = ("dpi", "modo_cor", "limite_mdf6", "regras_antigas")
PADRAO_ACABAMENTO: Dict[str, Any] = {"dpi": 300, "modo_cor": "auto", "limite_mdf6": 320.0, "regras_antigas": False}


class ErroPredefinicao(ValueError):
    """Pedido inválido (nome repetido, vazio, inexistente...); a mensagem vai para a tela."""


# ------------------------------------------------------------------ valores
def _acabamento_valido(dados: Any) -> Dict[str, Any]:
    """As opções do adesivo/SVG validadas; o que estiver errado volta para o padrão."""
    from nesting import acabamento as ac
    dados = dados if isinstance(dados, dict) else {}
    saida = dict(PADRAO_ACABAMENTO)
    for chave, ler in (("dpi", ac.ler_dpi), ("modo_cor", ac.ler_modo_cor), ("limite_mdf6", ac.ler_limite_mdf6)):
        if chave in dados:
            try:
                saida[chave] = ler(dados[chave])
            except Exception:
                pass
    if "regras_antigas" in dados:
        saida["regras_antigas"] = dados["regras_antigas"] in (True, "true", "True", 1, "1")
    return saida


def valores_padrao(margem: Optional[float] = None) -> Dict[str, Any]:
    """Valores com os padrões atuais do programa (margem opcional)."""
    cfg = configuracao.normalizar({})
    v = {c: copy.deepcopy(cfg[c]) for c in CHAVES_ENCAIXE}
    if margem is not None:
        v["margem"] = float(margem)
    v.update(PADRAO_ACABAMENTO)
    return v


def capturar(dados: Any, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Os valores da tela (como a janela os manda: textos com vírgula etc.) -> valores validados
    de uma predefinição. Campo inválido ou ausente fica como em 'cfg' (ou no padrão)."""
    base = configuracao.normalizar(cfg if isinstance(cfg, dict) else {})
    configuracao.guardar_campos(base, dados)
    v = {c: copy.deepcopy(base[c]) for c in CHAVES_ENCAIXE}
    if isinstance(dados, dict) and "agrupar_iguais" in dados and isinstance(dados["agrupar_iguais"], bool):
        v["agrupar_iguais"] = dados["agrupar_iguais"]
    # 'personalizado' que sumiu da lista: vira Personalizado com as mesmas medidas
    if not configuracao.tamanho_existe(base, v["tamanho"]):
        v["tamanho"] = configuracao.ID_DIGITADO
    v.update(_acabamento_valido(dados))
    return v


def normalizar_valores(valores: Any) -> Dict[str, Any]:
    """Valores lidos do arquivo: o que faltar ou estiver errado volta para o padrão."""
    v = capturar(valores if isinstance(valores, dict) else {}, valores_padrao())
    # o tamanho 'pers:...' é conferido na hora de aplicar (a lista de tamanhos é do config)
    if isinstance(valores, dict) and isinstance(valores.get("tamanho"), str):
        if valores["tamanho"].startswith("pers:") or valores["tamanho"] in configuracao.OPCOES_TAMANHO:
            v["tamanho"] = valores["tamanho"]
    return v


def iniciais() -> List[Dict[str, Any]]:
    """'Adesivo' (margem 0 no encaixe) e 'MDF' (os padrões atuais)."""
    return [{"nome": "Adesivo", "valores": valores_padrao(margem=0.0)},
            {"nome": "MDF", "valores": valores_padrao()}]


# ------------------------------------------------------------------ nomes
def limpar_nome(nome: Any) -> str:
    texto = re.sub(r"\s+", " ", str(nome or "")).strip()
    if not texto:
        raise ErroPredefinicao("Digite um nome para a predefinição.")
    if len(texto) > MAX_NOME:
        raise ErroPredefinicao("O nome pode ter no máximo %d letras." % MAX_NOME)
    return texto


def _achar(estado: Dict[str, Any], nome: Any) -> Optional[Dict[str, Any]]:
    chave = str(nome or "").strip().casefold()
    for p in estado["predefinicoes"]:
        if p["nome"].casefold() == chave:
            return p
    return None


# ------------------------------------------------------------------ arquivo
def caminho(pasta: str = configuracao.PASTA_PROJETO) -> str:
    return os.path.join(pasta, ARQUIVO)


def _normalizar_estado(dados: Any) -> Dict[str, Any]:
    estado: Dict[str, Any] = {"versao": VERSAO, "predefinicoes": [], "atual": None}
    lista = dados.get("predefinicoes") if isinstance(dados, dict) else None
    if isinstance(lista, list):
        for item in lista:
            if not isinstance(item, dict):
                continue
            try:
                nome = limpar_nome(item.get("nome"))
            except ErroPredefinicao:
                continue
            if _achar(estado, nome) is None and len(estado["predefinicoes"]) < MAX_PREDEFINICOES:
                estado["predefinicoes"].append({"nome": nome, "valores": normalizar_valores(item.get("valores"))})
    elif not isinstance(dados, dict) or "predefinicoes" not in dados:
        estado["predefinicoes"] = iniciais()
    atual = dados.get("atual") if isinstance(dados, dict) else None
    achada = _achar(estado, atual) if isinstance(atual, str) else None
    estado["atual"] = achada["nome"] if achada else None
    return estado


def carregar(pasta: str = configuracao.PASTA_PROJETO) -> Tuple[Dict[str, Any], Optional[str]]:
    """(estado, aviso). Sem arquivo (ou com erro): as duas iniciais; o erro vira aviso."""
    arq = caminho(pasta)
    if not os.path.isfile(arq):
        return _normalizar_estado({}), None
    try:
        with open(arq, "r", encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError) as erro:
        return _normalizar_estado({}), "O %s tem um erro e foi ignorado: %s" % (ARQUIVO, erro)
    if not isinstance(dados, dict):
        return _normalizar_estado({}), "O %s não está no formato esperado e foi ignorado." % ARQUIVO
    return _normalizar_estado(dados), None


def gravar(estado: Dict[str, Any], pasta: str = configuracao.PASTA_PROJETO) -> Optional[str]:
    """Grava (troca atômica; arquivo estragado vira .bak). None ou a mensagem de erro."""
    arq = caminho(pasta)
    try:
        if os.path.isfile(arq):
            try:
                with open(arq, "r", encoding="utf-8") as f:
                    json.load(f)
            except ValueError:
                os.replace(arq, arq + ".bak")
        tmp = arq + ".novo"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(_normalizar_estado(estado), f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, arq)
        return None
    except OSError as erro:
        return "Não deu para gravar o %s: %s" % (ARQUIVO, erro)


# ------------------------------------------------------------------ operações
def nomes(estado: Dict[str, Any]) -> List[str]:
    return [p["nome"] for p in estado["predefinicoes"]]


def obter(estado: Dict[str, Any], nome: Any) -> Dict[str, Any]:
    p = _achar(estado, nome)
    if p is None:
        raise ErroPredefinicao("Essa predefinição não existe mais.")
    return copy.deepcopy(p["valores"])


def escolher(estado: Dict[str, Any], nome: Any) -> Dict[str, Any]:
    """Marca como a última usada e devolve os valores a aplicar."""
    p = _achar(estado, nome)
    if p is None:
        raise ErroPredefinicao("Essa predefinição não existe mais.")
    estado["atual"] = p["nome"]
    return copy.deepcopy(p["valores"])


def desmarcar(estado: Dict[str, Any]) -> None:
    estado["atual"] = None


def salvar(estado: Dict[str, Any], nome: Any, valores: Dict[str, Any]) -> str:
    """'Salvar': sobrescreve a predefinição existente com os valores atuais."""
    p = _achar(estado, nome)
    if p is None:
        raise ErroPredefinicao("Escolha uma predefinição para salvar (ou use \"Salvar como…\").")
    p["valores"] = normalizar_valores(valores)
    estado["atual"] = p["nome"]
    return "Predefinição \"%s\" salva." % p["nome"]


def salvar_como(estado: Dict[str, Any], nome: Any, valores: Dict[str, Any]) -> str:
    """'Salvar como…': cria uma nova (nome novo; nome já usado é recusado, para não sobrescrever sem querer)."""
    n = limpar_nome(nome)
    if _achar(estado, n) is not None:
        raise ErroPredefinicao("Já existe uma predefinição chamada \"%s\"." % n)
    if len(estado["predefinicoes"]) >= MAX_PREDEFINICOES:
        raise ErroPredefinicao("A lista já tem %d predefinições. Exclua alguma antes." % MAX_PREDEFINICOES)
    estado["predefinicoes"].append({"nome": n, "valores": normalizar_valores(valores)})
    estado["atual"] = n
    return "Predefinição \"%s\" criada." % n


def renomear(estado: Dict[str, Any], nome: Any, novo: Any) -> str:
    p = _achar(estado, nome)
    if p is None:
        raise ErroPredefinicao("Essa predefinição não existe mais.")
    n = limpar_nome(novo)
    outra = _achar(estado, n)
    if outra is not None and outra is not p:
        raise ErroPredefinicao("Já existe uma predefinição chamada \"%s\"." % n)
    era_atual = estado.get("atual") == p["nome"]
    p["nome"] = n
    if era_atual:
        estado["atual"] = n
    return "Predefinição renomeada para \"%s\"." % n


def excluir(estado: Dict[str, Any], nome: Any) -> str:
    p = _achar(estado, nome)
    if p is None:
        raise ErroPredefinicao("Essa predefinição não existe mais.")
    estado["predefinicoes"].remove(p)
    if estado.get("atual") == p["nome"]:
        estado["atual"] = None
    return "Predefinição \"%s\" excluída." % p["nome"]


def alterada(estado: Dict[str, Any], valores_atuais: Dict[str, Any]) -> bool:
    """True se os valores atuais diferem dos da predefinição selecionada (False sem seleção)."""
    p = _achar(estado, estado.get("atual"))
    if p is None:
        return False
    atuais = normalizar_valores(valores_atuais)
    for chave in CHAVES_ENCAIXE + CHAVES_ACABAMENTO:
        a, b = atuais.get(chave), p["valores"].get(chave)
        if isinstance(a, float) or isinstance(b, float):
            try:
                if abs(float(a) - float(b)) > 1e-9:
                    return True
                continue
            except (TypeError, ValueError):
                return True
        if a != b:
            return True
    return False


def resumo(estado: Dict[str, Any]) -> Dict[str, Any]:
    """O que a tela mostra: nomes na ordem e a selecionada."""
    return {"nomes": nomes(estado), "atual": estado.get("atual")}


def aplicar_na_config(cfg: Dict[str, Any], valores: Dict[str, Any]) -> Dict[str, Any]:
    """Põe os valores de encaixe da predefinição na configuração (para gravar e para a tela).
    Tamanho personalizado que não está mais na lista vira Personalizado com as medidas."""
    for chave in CHAVES_ENCAIXE:
        if chave in valores:
            cfg[chave] = copy.deepcopy(valores[chave])
    if not configuracao.tamanho_existe(cfg, cfg.get("tamanho", configuracao.ID_PAGINA)):
        cfg["tamanho"] = configuracao.ID_DIGITADO
    return cfg


def para_tela(cfg: Dict[str, Any], valores: Dict[str, Any]) -> Dict[str, Any]:
    """Os valores no formato da tela (números com vírgula) + as opções do adesivo/SVG."""
    tela = configuracao.opcoes_da_tela(cfg)
    tela["dpi"] = str(valores.get("dpi", PADRAO_ACABAMENTO["dpi"]))
    tela["modo_cor"] = valores.get("modo_cor", PADRAO_ACABAMENTO["modo_cor"])
    tela["limite_mdf6"] = configuracao.formatar_mm(valores.get("limite_mdf6", PADRAO_ACABAMENTO["limite_mdf6"]))
    tela["regras_antigas"] = bool(valores.get("regras_antigas", False))
    return tela
