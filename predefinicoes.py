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
from catalogo import base as bases

ARQUIVO = "predefinicoes.local.json"
VERSAO = 1
MAX_NOME = configuracao.MAX_NOME
MAX_PREDEFINICOES = 30

# o que entra na predefinição: as opções do encaixe (as mesmas que o config.local.json lembra)...
CHAVES_ENCAIXE = ("tamanho", "largura", "altura", "espaco", "margem", "rotacao", "pagina_inteira",
                  "mesma_pagina", "ajustar_pagina", "modo", "precisao", "limite_tempo", "separar_grupos",
                  "separar_paginas", "agrupar_iguais", "max_chapas", "sobra", "lado_sobra", "marcar_sobra",
                  "centralizar_h", "centralizar_v")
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
    _normalizar_bases(estado, dados)
    return estado


# ------------------------------------------------------------------ predefinições de base (catálogo)
def _normalizar_bases(estado: Dict[str, Any], dados: Any) -> None:
    """'bases' [{nome, valores}] e 'base_atual' (nome; "" = não criar base). Sem nada: as iniciais."""
    dados = dados if isinstance(dados, dict) else {}
    estado["bases"] = []
    for item in dados.get("bases") if isinstance(dados.get("bases"), list) else []:
        try:
            nome = limpar_nome(item.get("nome"))
        except (ErroPredefinicao, AttributeError):
            continue
        if _achar_base(estado, nome) is None and len(estado["bases"]) < MAX_PREDEFINICOES:
            estado["bases"].append({"nome": nome, "valores": bases.normalizar(item.get("valores"))})
    estado["bases"] = estado["bases"] or bases.iniciais()
    atual = dados.get("base_atual", bases.PADRAO_NOME)
    achada = _achar_base(estado, atual)
    estado["base_atual"] = "" if atual == "" else (achada or estado["bases"][0])["nome"]
    padrao = _achar_base(estado, dados.get("base_padrao"))
    estado["base_padrao"] = padrao["nome"] if padrao else ""      # a que volta escolhida ao abrir o programa


def _achar_base(estado: Dict[str, Any], nome: Any) -> Optional[Dict[str, Any]]:
    chave = str(nome or "").strip().casefold()
    return next((b for b in estado["bases"] if b["nome"].casefold() == chave), None)


def base_atual(estado: Dict[str, Any]) -> Optional[Tuple[str, Dict[str, Any]]]:
    """(nome, valores) da base escolhida, ou None (não criar)."""
    b = _achar_base(estado, estado.get("base_atual")) if estado.get("base_atual") else None
    return (b["nome"], dict(b["valores"])) if b else None


def base_escolher(estado: Dict[str, Any], nome: Any) -> str:
    if not str(nome or ""):
        estado["base_atual"] = ""
        return "Base automática desligada."
    b = _achar_base(estado, nome)
    if b is None:
        raise ErroPredefinicao("Essa predefinição de base não existe mais.")
    estado["base_atual"] = b["nome"]
    return "Base escolhida: \"%s\"." % b["nome"]


def base_padrao(estado: Dict[str, Any], nome: Any, marcar: Any) -> str:
    """Marca (ou desmarca) a base que vem escolhida ao abrir; marcar também a escolhe agora."""
    b = _achar_base(estado, nome)
    if b is None:
        raise ErroPredefinicao("Essa predefinição de base não existe mais.")
    if marcar:
        estado["base_padrao"] = estado["base_atual"] = b["nome"]
        return "\"%s\" é a base padrão." % b["nome"]
    if estado.get("base_padrao") == b["nome"]:
        estado["base_padrao"] = ""
    return "\"%s\" deixou de ser a padrão." % b["nome"]


def _base_nova(estado: Dict[str, Any], nome: str, valores: Any) -> Dict[str, Any]:
    if len(estado["bases"]) >= MAX_PREDEFINICOES:
        raise ErroPredefinicao("A lista de bases está cheia. Exclua alguma antes.")
    b = {"nome": nome, "valores": bases.normalizar(valores)}
    estado["bases"].append(b)
    estado["base_atual"] = nome
    return b


def base_criar(estado: Dict[str, Any], nome: Any, valores: Any) -> str:
    """Como base_salvar, mas nunca grava por cima (usada pela base medida no Corel)."""
    n = limpar_nome(nome)
    if _achar_base(estado, n) is not None:
        raise ErroPredefinicao("Já existe uma base \"%s\": escolha outro nome." % n)
    _base_nova(estado, n, valores)
    return "Base \"%s\" criada." % n


def base_duplicar(estado: Dict[str, Any], nome: Any) -> str:
    b = _achar_base(estado, nome)
    if b is None:
        raise ErroPredefinicao("Essa predefinição de base não existe mais.")
    k, novo = 1, ""
    while not novo or _achar_base(estado, novo) is not None:
        sufixo = " (cópia)" if k == 1 else " (cópia %d)" % k
        novo = limpar_nome(b["nome"][:MAX_NOME - len(sufixo)].rstrip() + sufixo)
        k += 1
        if k > MAX_PREDEFINICOES + 2:
            raise ErroPredefinicao("Não achei um nome livre para a cópia.")
    _base_nova(estado, novo, b["valores"])
    return "Base \"%s\" criada." % novo


def base_renomear(estado: Dict[str, Any], nome: Any, novo: Any) -> str:
    b = _achar_base(estado, nome)
    if b is None:
        raise ErroPredefinicao("Essa predefinição de base não existe mais.")
    n = limpar_nome(novo)
    outra = _achar_base(estado, n)
    if outra is not None and outra is not b:
        raise ErroPredefinicao("Já existe uma base \"%s\": escolha outro nome." % n)
    antigo, b["nome"] = b["nome"], n
    for chave in ("base_atual", "base_padrao"):
        if estado.get(chave) == antigo:
            estado[chave] = n
    return "Base \"%s\" agora é \"%s\"." % (antigo, n)


def base_salvar(estado: Dict[str, Any], nome: Any, valores: Any) -> str:
    """Cria a predefinição de base, ou grava por cima se o nome já existe; ela vira a escolhida."""
    n = limpar_nome(nome)
    b = _achar_base(estado, n)
    if b is None:
        if len(estado["bases"]) >= MAX_PREDEFINICOES:
            raise ErroPredefinicao("A lista de bases está cheia. Exclua alguma antes.")
        b = {"nome": n, "valores": {}}
        estado["bases"].append(b)
    b["valores"] = bases.normalizar(valores)
    estado["base_atual"] = b["nome"]
    return "Base \"%s\" salva." % b["nome"]


def base_excluir(estado: Dict[str, Any], nome: Any) -> str:
    b = _achar_base(estado, nome)
    if b is None:
        raise ErroPredefinicao("Essa predefinição de base não existe mais.")
    if len(estado["bases"]) == 1:
        raise ErroPredefinicao("Deixe pelo menos uma base (ou escolha 'Não criar base').")
    estado["bases"].remove(b)
    if estado.get("base_padrao") == b["nome"]:
        estado["base_padrao"] = ""
    if estado.get("base_atual") == b["nome"]:
        estado["base_atual"] = estado["bases"][0]["nome"]
    return "Base \"%s\" excluída." % b["nome"]


def bases_resumo(estado: Dict[str, Any]) -> Dict[str, Any]:
    """O que a tela mostra: as bases com os valores, a escolhida e as cores possíveis."""
    return {"bases": copy.deepcopy(estado["bases"]), "base_atual": estado["base_atual"],
            "base_padrao": estado.get("base_padrao", ""),
            "cores_base": [{"cor": c, "nome": bases.ptm.MAPA_MATERIAIS[c]["nome_material"]}
                           for c in bases.CORES_BASE]}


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
    estado = _normalizar_estado(dados)
    if estado["base_padrao"]:
        estado["base_atual"] = estado["base_padrao"]
    return estado, None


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


# ------------------------------------------------------------------ exportar / importar
FORMATO_ARQUIVO = "PathDraw-predefinicoes"
NOME_SUGERIDO = "PathDraw-predefinicoes.json"
MAX_BYTES_IMPORTAR = 1024 * 1024
ACOES_CONFLITO = ("substituir", "manter", "pular")


def exportar_dados(estado: Dict[str, Any], nome: Any = None) -> Dict[str, Any]:
    """O conteúdo do arquivo de exportação: todas as predefinições, ou só a 'nome'. Só opções
    (nada de caminhos do PC, nem a 'última usada')."""
    if nome is None:
        itens = estado["predefinicoes"]
    else:
        p = _achar(estado, nome)
        if p is None:
            raise ErroPredefinicao("Essa predefinição não existe mais.")
        itens = [p]
    if not itens:
        raise ErroPredefinicao("Não há predefinições para exportar.")
    return {"formato": FORMATO_ARQUIVO, "versao": VERSAO,
            "predefinicoes": [{"nome": p["nome"], "valores": copy.deepcopy(p["valores"])} for p in itens]}


def texto_exportacao(dados: Dict[str, Any]) -> str:
    return json.dumps(dados, indent=2, ensure_ascii=False) + "\n"


def gravar_exportacao(estado: Dict[str, Any], destino: str, nome: Any = None) -> str:
    """Grava o .json legível em 'destino' (troca atômica). Devolve a mensagem de sucesso."""
    dados = exportar_dados(estado, nome)
    tmp = destino + ".novo"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto_exportacao(dados))
        os.replace(tmp, destino)
    except OSError as erro:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise ErroPredefinicao("Não deu para gravar o arquivo: %s" % (erro.strerror or erro))
    n = len(dados["predefinicoes"])
    return "%d predefinição(ões) exportada(s)." % n if n != 1 else "Predefinição \"%s\" exportada." % dados["predefinicoes"][0]["nome"]


def ler_importacao(texto: Any) -> List[Dict[str, Any]]:
    """Valida o conteúdo de um arquivo de predefinições e devolve [{nome, valores}] já normalizados
    (campos desconhecidos ignorados, faltantes no padrão). Arquivo inválido: ErroPredefinicao,
    sem alterar nada."""
    try:
        dados = json.loads(texto)
    except (ValueError, TypeError):
        raise ErroPredefinicao("Esse arquivo não é um arquivo de predefinições do PathDraw (não é um JSON válido).")
    if not isinstance(dados, dict) or dados.get("formato") != FORMATO_ARQUIVO:
        raise ErroPredefinicao("Esse arquivo não é um arquivo de predefinições do PathDraw.")
    versao = dados.get("versao")
    if isinstance(versao, bool) or not isinstance(versao, int) or versao < 1:
        raise ErroPredefinicao("O arquivo de predefinições tem uma versão que não consigo ler.")
    lista = dados.get("predefinicoes")
    if not isinstance(lista, list):
        raise ErroPredefinicao("O arquivo de predefinições está incompleto (sem a lista de predefinições).")
    itens: List[Dict[str, Any]] = []
    vistos = set()
    for item in lista:
        if not isinstance(item, dict):
            continue
        try:
            nome = limpar_nome(item.get("nome"))
        except ErroPredefinicao:
            continue
        if nome.casefold() in vistos:
            continue
        vistos.add(nome.casefold())
        itens.append({"nome": nome, "valores": normalizar_valores(item.get("valores"))})
    if not itens:
        raise ErroPredefinicao("O arquivo não tem nenhuma predefinição para importar.")
    return itens


def ler_arquivo_importacao(caminho_arquivo: str) -> List[Dict[str, Any]]:
    try:
        if os.path.getsize(caminho_arquivo) > MAX_BYTES_IMPORTAR:
            raise ErroPredefinicao("Esse arquivo é grande demais para ser um arquivo de predefinições.")
        with open(caminho_arquivo, "r", encoding="utf-8-sig") as f:
            texto = f.read()
    except UnicodeDecodeError:
        raise ErroPredefinicao("Esse arquivo não é um arquivo de predefinições do PathDraw.")
    except OSError as erro:
        raise ErroPredefinicao("Não deu para abrir o arquivo: %s" % (erro.strerror or erro))
    return ler_importacao(texto)


def conflitos(estado: Dict[str, Any], itens: List[Dict[str, Any]]) -> List[str]:
    """Nomes do arquivo que já existem na lista (sem diferenciar maiúsculas)."""
    return [i["nome"] for i in itens if _achar(estado, i["nome"]) is not None]


def _nome_livre(estado: Dict[str, Any], nome: str) -> str:
    n = 2
    while True:
        sufixo = " (%d)" % n
        candidato = nome[:MAX_NOME - len(sufixo)].rstrip() + sufixo
        if _achar(estado, candidato) is None:
            return candidato
        n += 1


def importar(estado: Dict[str, Any], itens: List[Dict[str, Any]], decisoes: Optional[Dict[str, str]] = None) -> str:
    """Põe as predefinições lidas na lista. 'decisoes' diz, para cada nome repetido, 'substituir',
    'manter' (a nova vira 'Nome (2)') ou 'pular'. Tudo ou nada: se não couber, nada muda."""
    decisoes = {str(k).casefold(): v for k, v in (decisoes or {}).items()}
    plano = []
    for item in itens:
        existe = _achar(estado, item["nome"]) is not None
        acao = decisoes.get(item["nome"].casefold()) if existe else "novo"
        if existe and acao not in ACOES_CONFLITO:
            raise ErroPredefinicao("Falta decidir o que fazer com \"%s\"." % item["nome"])
        plano.append((item, acao))
    novas = sum(1 for _, a in plano if a in ("novo", "manter"))
    if len(estado["predefinicoes"]) + novas > MAX_PREDEFINICOES:
        raise ErroPredefinicao("A lista passaria de %d predefinições. Exclua alguma antes de importar." % MAX_PREDEFINICOES)
    n_novas = n_subst = n_puladas = 0
    for item, acao in plano:
        valores = copy.deepcopy(item["valores"])
        if acao == "pular":
            n_puladas += 1
        elif acao == "substituir":
            _achar(estado, item["nome"])["valores"] = valores
            n_subst += 1
        else:
            nome = item["nome"] if acao == "novo" else _nome_livre(estado, item["nome"])
            estado["predefinicoes"].append({"nome": nome, "valores": valores})
            n_novas += 1
    partes = []
    if n_novas:
        partes.append("%d nova(s)" % n_novas)
    if n_subst:
        partes.append("%d substituída(s)" % n_subst)
    if n_puladas:
        partes.append("%d pulada(s)" % n_puladas)
    return "Importação concluída: " + ", ".join(partes) + "."


def alterada(estado: Dict[str, Any], valores_atuais: Dict[str, Any]) -> bool:
    """True se os valores atuais diferem dos da predefinição selecionada (False sem seleção)."""
    p = _achar(estado, estado.get("atual"))
    if p is None:
        return False
    return _diferem(normalizar_valores(valores_atuais), p["valores"])


def iguais(estado: Dict[str, Any], valores_atuais: Dict[str, Any]) -> List[str]:
    """Nomes das predefinições cujos valores batem com os atuais (destaque da faixa de acesso rápido)."""
    atuais = normalizar_valores(valores_atuais)
    return [p["nome"] for p in estado["predefinicoes"] if not _diferem(atuais, p["valores"])]


def _diferem(atuais: Dict[str, Any], valores: Dict[str, Any]) -> bool:
    for chave in CHAVES_ENCAIXE + CHAVES_ACABAMENTO:
        a, b = atuais.get(chave), valores.get(chave)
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
