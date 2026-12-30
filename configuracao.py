"""Tamanhos de chapa e opções lembradas do PathDraw (sem janela, sem COM).

- O tamanho tem 3 opções: A4 (210×297), a página atual do Corel (a página
  inteira, lida na hora de simular/encaixar) e Personalizado (largura x altura).
- Tamanhos salvos: dentro de Personalizado, o usuário dá um nome e salva na
  lista; eles ficam no config.local.json (no .gitignore, só no PC).
- Os predefinidos das versões antigas (A3 a A0, 600 × 400...) saíram da tela:
  quem tinha um deles escolhido passa para Personalizado com o mesmo valor.
- O estado da barra lateral (recolhida ou não e as seções abertas).
- Opções lembradas entre as execuções: tamanho escolhido, espaçamento,
  margem, rotação, seleção/página inteira, páginas novas/mesma página,
  ajustar o tamanho da página, o tipo de encaixe (contorno ou retângulo), a
  precisão, o limite de tempo, se as partes de um grupo se separam, a sobra
  (retangular ou máximo aproveitamento), o lado da sobra e se a sobra é
  marcada no Corel.
- Validação do que é digitado (vírgula ou ponto decimal, faixas de valores),
  com mensagens prontas para mostrar.

Usado pela janela web (app_web.py) e pela janela Tkinter (pathdraw_app.py) do programa.
"""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

ARQUIVO_CONFIG = "config.local.json"
PASTA_PROJETO = os.path.dirname(os.path.abspath(__file__))

# A escolha do tamanho tem só 3 opções: A4, a página atual do Corel e Personalizado (os campos
# largura x altura). Os tamanhos salvos pelo usuário ficam dentro de Personalizado (id 'pers:...').
ID_A4 = "a4"                    # A4 em pé, 210 x 297 mm
ID_PAGINA = "pagina"            # a página INTEIRA do documento ativo do Corel, lida na hora
ID_DIGITADO = "digitado"        # "Personalizado": vale o que está nos campos largura x altura
TAMANHO_A4 = (210.0, 297.0)
OPCOES_TAMANHO = (ID_A4, ID_PAGINA, ID_DIGITADO)

# Os predefinidos das versões antigas (saíram da tela). Quem tinha um deles escolhido passa para
# Personalizado com o mesmo valor; 'pre:A4' vira a opção A4.
PREDEFINIDOS_ANTIGOS: Dict[str, Tuple[float, float]] = {
    "pre:A4": (210.0, 297.0), "pre:A3": (297.0, 420.0), "pre:A2": (420.0, 594.0),
    "pre:A1": (594.0, 841.0), "pre:A0": (841.0, 1189.0), "pre:600×400": (600.0, 400.0),
    "pre:1000×600": (1000.0, 600.0), "pre:1200×900": (1200.0, 900.0), "pre:1300×900": (1300.0, 900.0),
}

# As seções da barra lateral (sanfona) e se cada uma começa aberta
# (só "predef" abre aberta; a janela abre sempre assim, o que se muda depois vale até fechar o app)
SECOES: Dict[str, bool] = {"predef": True, "corel": False, "pecas": False, "tamanho": False, "opcoes": False,
                       "paginas": False, "acabamento": False, "catalogo": False}
# Os grupos recolhidos de 'Enviar ao catálogo' (estes, ao contrário das seções, voltam como o usuário deixou)
GRUPOS_CATALOGO: Dict[str, bool] = {"ajustes": False, "corrigir": False, "predefinicoes": False}
MAXIMO_MM = 20000.0             # maior lado aceito para a chapa (20 m)
MAXIMO_ESPACO = 1000.0          # maior espaçamento/margem aceito (mm)
MAX_PERSONALIZADOS = 40
MAX_NOME = 40

PADROES: Dict[str, Any] = {
    "tamanho": ID_PAGINA,       # id do tamanho escolhido (veja lista_tamanhos)
    "largura": 600.0,           # o que estava digitado nos campos
    "altura": 400.0,
    "espaco": 3.0,
    "margem": 5.0,
    "rotacao": True,
    "pagina_inteira": False,
    "mesma_pagina": False,
    "ajustar_pagina": True,
    "modo": "contorno",         # "contorno" (v2, economiza mais) ou "retangulo" (v1, rápido)
    "precisao": "equilibrado",  # do encaixe pelo contorno: rapido / equilibrado / maximo
    "limite_tempo": 60.0,       # segundos para o encaixe pelo contorno procurar algo melhor
    "separar_grupos": False,    # False = um grupo é uma peça só
    "separar_paginas": False,   # True = cada peça distinta (com as cópias) nas suas próprias páginas
    "agrupar_iguais": False,    # True = peças iguais da seleção viram uma peça com quantidade
    "max_chapas": 0,            # 0 = sem limite de chapas
    "sobra": "retangular",      # "retangular" (o conjunto o mais retangular possível) ou "maximo"
    "lado_sobra": "direita",    # onde fica a sobra retangular: direita / embaixo / esquerda / cima
    "marcar_sobra": False,      # True = ao encaixar, um retângulo fino na sobra (camada "Sobra" do Corel)
    "centralizar_h": False,     # True = depois do encaixe, o conjunto no centro da página (horizontal)
    "centralizar_v": False,     # idem, na vertical
    "barra_recolhida": False,   # a barra lateral da janela recolhida (a prévia ocupa a largura)
    "procurar_base_exportar": True,   # TraceDraw: ao exportar para o catálogo, procurar a base em perspectiva
    "secoes": dict(SECOES),     # seção da barra lateral -> aberta (True) ou recolhida (False)
    "grupos_catalogo": dict(GRUPOS_CATALOGO),   # grupo de 'Enviar ao catálogo' -> aberto ou recolhido
}
MODOS = ("contorno", "retangulo")
PRECISOES = ("rapido", "equilibrado", "maximo")
SOBRAS = ("retangular", "maximo")
LADOS_SOBRA = ("direita", "embaixo", "esquerda", "cima")
LIMITE_TEMPO_MIN, LIMITE_TEMPO_MAX = 1.0, 3600.0
MAX_CHAPAS = 999
CHAVES_SIM_NAO = ("rotacao", "pagina_inteira", "mesma_pagina", "ajustar_pagina", "separar_grupos",
                  "separar_paginas", "agrupar_iguais", "marcar_sobra",
                  "centralizar_h", "centralizar_v", "barra_recolhida", "procurar_base_exportar")
# as escolhas de uma lista de opções: chave -> (opções, nome na mensagem de erro)
ESCOLHAS = {"modo": (MODOS, "Encaixe"), "precisao": (PRECISOES, "Precisão"), "sobra": (SOBRAS, "Sobra"),
            "lado_sobra": (LADOS_SOBRA, "Lado da sobra")}


def ler_secoes(valor: Any, base: Optional[Dict[str, bool]] = None,
               padrao: Dict[str, bool] = SECOES) -> Dict[str, bool]:
    """O estado das seções da barra lateral (ou de outra lista de grupos, em 'padrao'): {nome: aberta}.
    Só os nomes conhecidos e só valores True/False contam; o resto fica como em 'base' (ou o padrão)."""
    saida = dict(base if isinstance(base, dict) else padrao)
    for nome in padrao:
        saida.setdefault(nome, padrao[nome])
        if isinstance(valor, dict) and isinstance(valor.get(nome), bool):
            saida[nome] = valor[nome]
    return {nome: bool(saida[nome]) for nome in padrao}


def ler_max_chapas(valor: Any) -> int:
    """Máximo de chapas (0 ou vazio = sem limite)."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return 0
    if isinstance(valor, bool):
        raise ErroValor("Máximo de chapas: valor inválido.")
    try:
        v = float(str(valor).strip().replace(",", "."))
    except ValueError:
        raise ErroValor("Máximo de chapas: digite um número inteiro (vazio = sem limite).")
    if v != v or v < 0 or v != int(v) or v > MAX_CHAPAS:
        raise ErroValor("Máximo de chapas: um número inteiro de 0 a %d (0 ou vazio = sem limite)." % MAX_CHAPAS)
    return int(v)


def ler_quantidades(valor: Any) -> Dict[str, Any]:
    """As quantidades da lista de peças: {chave: número ou 'encher'}. ErroValor se alguma for
    inválida (a mensagem diz qual)."""
    from nesting.quantidades import ErroQuantidade, ler_quantidade
    if not valor:
        return {}
    if not isinstance(valor, dict):
        raise ErroValor("Quantidades: formato inválido.")
    saida: Dict[str, Any] = {}
    for chave, q in valor.items():
        try:
            saida[str(chave)] = ler_quantidade(q)
        except ErroQuantidade as erro:
            raise ErroValor(str(erro))
    return saida


def ler_escolha(valor: Any, opcoes: Tuple[str, ...], nome: str) -> str:
    """Uma das opções (sem diferença de maiúsculas/acentos simples); ErroValor se não for."""
    t = str(valor if valor is not None else "").strip().lower().replace("á", "a").replace("â", "a").replace("ã", "a")
    t = t.replace("ê", "e").replace("é", "e")
    if t not in opcoes:
        raise ErroValor("%s: use %s." % (nome, " ou ".join(opcoes)))
    return t


class ErroValor(ValueError):
    """Valor digitado inválido; a mensagem é mostrada ao usuário."""


# ------------------------------------------------------------------ números
def formatar_mm(valor: float) -> str:
    """600.0 -> '600'; 2.5 -> '2,5' (vírgula, como se escreve no Brasil)."""
    texto = ("%.2f" % float(valor)).rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def ler_numero(texto: Any, nome: str, minimo: float = 0.0, maximo: float = MAXIMO_MM,
               aceita_zero: bool = True) -> float:
    """Converte o que foi digitado em número (aceita '2,5', '2.5', ' 3 mm ')."""
    if isinstance(texto, bool):
        raise ErroValor("%s: valor inválido." % nome)
    if isinstance(texto, (int, float)):
        valor = float(texto)
    else:
        t = str(texto if texto is not None else "").strip().lower()
        t = re.sub(r"\s*mm$", "", t).replace(" ", "")
        if not t:
            raise ErroValor("%s: digite um número." % nome)
        if t.count(",") + t.count(".") > 1:
            raise ErroValor("%s: use só uma vírgula ou um ponto (ex.: 2,5)." % nome)
        try:
            valor = float(t.replace(",", "."))
        except ValueError:
            raise ErroValor("%s: '%s' não é um número." % (nome, str(texto).strip()))
    if valor != valor or valor in (float("inf"), float("-inf")):
        raise ErroValor("%s: valor inválido." % nome)
    if not aceita_zero and valor <= 0:
        raise ErroValor("%s: precisa ser maior que zero." % nome)
    if valor < minimo:
        raise ErroValor("%s: não pode ser negativo." % nome)
    if valor > maximo:
        raise ErroValor("%s: no máximo %s mm." % (nome, formatar_mm(maximo)))
    return valor


def ler_limite_tempo(valor: Any) -> float:
    """Limite de tempo do encaixe pelo contorno, em segundos (1 a 3600)."""
    if isinstance(valor, bool):
        raise ErroValor("Limite de tempo: valor inválido.")
    if isinstance(valor, (int, float)):
        v = float(valor)
    else:
        t = re.sub(r"\s*(s|seg|segundos?)$", "", str(valor if valor is not None else "").strip().lower())
        try:
            v = float(t.replace(",", "."))
        except ValueError:
            raise ErroValor("Limite de tempo: digite os segundos (ex.: 60).")
    if v != v or v < LIMITE_TEMPO_MIN or v > LIMITE_TEMPO_MAX:
        raise ErroValor("Limite de tempo: de %d a %d segundos." % (LIMITE_TEMPO_MIN, LIMITE_TEMPO_MAX))
    return round(v, 1)


def validar_tamanho(largura: Any, altura: Any) -> Tuple[float, float]:
    """(largura, altura) em mm, ou ErroValor com a mensagem."""
    w = ler_numero(largura, "Largura", aceita_zero=False)
    h = ler_numero(altura, "Altura", aceita_zero=False)
    if w < 1 or h < 1:
        raise ErroValor("A chapa precisa ter pelo menos 1 mm de cada lado.")
    return round(w, 2), round(h, 2)


def ler_tamanho_texto(texto: str) -> Tuple[float, float]:
    """'600x400', '600 × 400', '1220,5*2440' -> (largura, altura)."""
    partes = re.split(r"\s*[xX*×]\s*", str(texto or "").strip())
    if len(partes) != 2:
        raise ErroValor("Use largura × altura em mm, ex.: 600 x 400.")
    return validar_tamanho(partes[0], partes[1])


def nome_padrao(largura: float, altura: float) -> str:
    return "%s × %s" % (formatar_mm(largura), formatar_mm(altura))


def limpar_nome(nome: Any, largura: float, altura: float) -> str:
    """Nome de um tamanho salvo: sem quebras de linha nem espaços sobrando."""
    texto = re.sub(r"\s+", " ", str(nome or "")).strip()
    if not texto:
        return nome_padrao(largura, altura)
    if len(texto) > MAX_NOME:
        raise ErroValor("O nome pode ter no máximo %d letras." % MAX_NOME)
    return texto


def id_personalizado(largura: float, altura: float) -> str:
    return "pers:%sx%s" % (formatar_mm(largura).replace(",", "."), formatar_mm(altura).replace(",", "."))


def migrar_tamanho(id_tamanho: Any) -> Tuple[Optional[str], Optional[Tuple[float, float]]]:
    """Um id das versões antigas -> (id novo, medidas para pôr nos campos ou None).
    'pre:A4' -> A4; os outros predefinidos antigos -> Personalizado com o mesmo valor.
    (None, None) se não for um predefinido antigo."""
    t = str(id_tamanho or "").replace(" ", "")
    if t == "pre:A4":
        return ID_A4, None
    medidas = PREDEFINIDOS_ANTIGOS.get(t)
    if medidas is None and t.startswith("pre:"):     # 'pre:600x400' escrito com x
        medidas = PREDEFINIDOS_ANTIGOS.get(t.replace("x", "×").replace("X", "×"))
    if medidas is None:
        return None, None
    return ID_DIGITADO, medidas


# ------------------------------------------------------------------ arquivo
def caminho_config(pasta: str = PASTA_PROJETO) -> str:
    return os.path.join(pasta, ARQUIVO_CONFIG)


def _normalizar_personalizados(lista: Any) -> List[Dict[str, Any]]:
    saida: List[Dict[str, Any]] = []
    vistos = set()
    if not isinstance(lista, list):
        return saida
    for item in lista:
        if not isinstance(item, dict):
            continue
        try:
            w, h = validar_tamanho(item.get("largura"), item.get("altura"))
            nome = limpar_nome(item.get("nome"), w, h)
        except ErroValor:
            continue
        chave = (w, h)
        if chave in vistos:
            continue
        vistos.add(chave)
        saida.append({"nome": nome, "largura": w, "altura": h})
        if len(saida) >= MAX_PERSONALIZADOS:
            break
    return saida


def normalizar(dados: Any) -> Dict[str, Any]:
    """Configuração completa e válida: o que estiver errado volta para o padrão."""
    dados = dados if isinstance(dados, dict) else {}
    cfg = copy.deepcopy(PADROES)
    for chave in CHAVES_SIM_NAO:
        if isinstance(dados.get(chave), bool):
            cfg[chave] = dados[chave]
    for chave, (opcoes, nome) in ESCOLHAS.items():
        try:
            cfg[chave] = ler_escolha(dados.get(chave), opcoes, nome)
        except ErroValor:
            pass
    try:
        cfg["limite_tempo"] = ler_limite_tempo(dados.get("limite_tempo"))
    except ErroValor:
        pass
    try:
        cfg["max_chapas"] = ler_max_chapas(dados.get("max_chapas"))
    except ErroValor:
        pass
    for chave, maximo in (("espaco", MAXIMO_ESPACO), ("margem", MAXIMO_ESPACO),
                          ("largura", MAXIMO_MM), ("altura", MAXIMO_MM)):
        try:
            cfg[chave] = ler_numero(dados.get(chave), chave, maximo=maximo,
                                    aceita_zero=chave in ("espaco", "margem"))
        except ErroValor:
            pass
    cfg["personalizados"] = _normalizar_personalizados(dados.get("personalizados"))
    cfg["secoes"] = ler_secoes(dados.get("secoes"))
    cfg["grupos_catalogo"] = ler_secoes(dados.get("grupos_catalogo"), padrao=GRUPOS_CATALOGO)
    tamanho = dados.get("tamanho")
    novo, medidas = migrar_tamanho(tamanho)
    if novo is not None:                       # predefinido antigo (A3, A2, 600 × 400...)
        cfg["tamanho"] = novo
        if medidas is not None:
            cfg["largura"], cfg["altura"] = medidas
    elif isinstance(tamanho, str) and tamanho_existe(cfg, tamanho):
        cfg["tamanho"] = tamanho
    # chaves que outras versões gravaram e esta não conhece ficam guardadas
    for chave, valor in dados.items():
        if chave not in cfg:
            cfg[chave] = valor
    return cfg


def carregar(pasta: str = PASTA_PROJETO) -> Tuple[Dict[str, Any], Optional[str]]:
    """(configuração, aviso). Sem arquivo: os padrões. Arquivo com erro: os
    padrões e um aviso (o arquivo ruim é guardado como .bak ao gravar)."""
    caminho = caminho_config(pasta)
    if not os.path.isfile(caminho):
        return normalizar({}), None
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError) as erro:
        return normalizar({}), ("O %s tem um erro e foi ignorado (os padrões estão valendo): %s"
                                % (ARQUIVO_CONFIG, erro))
    if not isinstance(dados, dict):
        return normalizar({}), "O %s não está no formato esperado e foi ignorado." % ARQUIVO_CONFIG
    return normalizar(dados), None


def gravar(cfg: Dict[str, Any], pasta: str = PASTA_PROJETO) -> Optional[str]:
    """Grava a configuração (troca atômica). Devolve None ou a mensagem de erro."""
    caminho = caminho_config(pasta)
    try:
        if os.path.isfile(caminho):
            try:
                with open(caminho, "r", encoding="utf-8") as f:
                    json.load(f)
            except ValueError:  # arquivo estragado: guarda antes de trocar
                os.replace(caminho, caminho + ".bak")
        temporario = caminho + ".novo"
        with open(temporario, "w", encoding="utf-8", newline="\n") as f:
            json.dump(normalizar(cfg), f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(temporario, caminho)
        return None
    except OSError as erro:
        return "Não deu para gravar o %s: %s" % (ARQUIVO_CONFIG, erro)


# ------------------------------------------------------------------ lista de tamanhos
def opcoes_tamanho(cfg: Dict[str, Any], pagina: Optional[Tuple[float, float]] = None) -> List[Dict[str, Any]]:
    """As 3 opções do tamanho, nesta ordem: A4, Página atual do Corel e Personalizado.

    Cada item: {'id', 'nome', 'largura', 'altura', 'tipo', 'medidas'}. A página atual tem
    largura/altura None se o Corel não estiver conectado; Personalizado traz o que está nos
    campos (os salvos vêm de salvos()).
    """
    w, h = cfg.get("largura", PADROES["largura"]), cfg.get("altura", PADROES["altura"])
    return [
        {"id": ID_A4, "nome": "A4 (210×297)", "tipo": "a4", "largura": TAMANHO_A4[0],
         "altura": TAMANHO_A4[1], "medidas": nome_padrao(*TAMANHO_A4)},
        {"id": ID_PAGINA, "nome": "Página atual do Corel", "tipo": "pagina",
         "largura": pagina[0] if pagina else None, "altura": pagina[1] if pagina else None,
         "medidas": nome_padrao(*pagina) if pagina else "do CorelDRAW"},
        {"id": ID_DIGITADO, "nome": "Personalizado", "tipo": "digitado", "largura": None, "altura": None,
         "medidas": nome_padrao(w, h)},
    ]


def salvos(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Os tamanhos salvos pelo usuário (aparecem só dentro de Personalizado)."""
    return [{"id": id_personalizado(p["largura"], p["altura"]), "nome": p["nome"],
             "tipo": "personalizado", "largura": p["largura"], "altura": p["altura"],
             "medidas": nome_padrao(p["largura"], p["altura"])}
            for p in cfg.get("personalizados", [])]


def lista_tamanhos(cfg: Dict[str, Any], pagina: Optional[Tuple[float, float]] = None) -> List[Dict[str, Any]]:
    """As 3 opções seguidas dos tamanhos salvos (a janela Tkinter mostra tudo numa lista)."""
    return opcoes_tamanho(cfg, pagina) + salvos(cfg)


def tamanho_existe(cfg: Dict[str, Any], id_tamanho: str) -> bool:
    return id_tamanho in OPCOES_TAMANHO or any(s["id"] == id_tamanho for s in salvos(cfg))


def achar_tamanho(cfg: Dict[str, Any], id_tamanho: str,
                  pagina: Optional[Tuple[float, float]] = None) -> Optional[Dict[str, Any]]:
    for item in lista_tamanhos(cfg, pagina):
        if item["id"] == id_tamanho:
            return item
    return None


def salvar_personalizado(cfg: Dict[str, Any], nome: Any, largura: Any, altura: Any) -> Tuple[Dict[str, Any], str]:
    """Põe um tamanho na lista dos salvos (dentro de Personalizado). Devolve (item, mensagem);
    ErroValor se não der. O mesmo tamanho de um já salvo só troca o nome.
    """
    w, h = validar_tamanho(largura, altura)
    nome_limpo = limpar_nome(nome, w, h)
    lista = cfg.setdefault("personalizados", [])
    for p in lista:
        if (p["largura"], p["altura"]) == (w, h):
            p["nome"] = nome_limpo
            return achar_tamanho(cfg, id_personalizado(w, h)), "Nome do tamanho %s trocado." % nome_padrao(w, h)
    if len(lista) >= MAX_PERSONALIZADOS:
        raise ErroValor("A lista já tem %d tamanhos seus. Remova algum antes de salvar outro."
                        % MAX_PERSONALIZADOS)
    lista.append({"nome": nome_limpo, "largura": w, "altura": h})
    return achar_tamanho(cfg, id_personalizado(w, h)), "Tamanho %s salvo na lista." % nome_limpo


def remover_personalizado(cfg: Dict[str, Any], id_tamanho: str) -> str:
    """Tira um tamanho salvo da lista. ErroValor se não for um deles. Se ele era o escolhido,
    a escolha fica em Personalizado com as mesmas medidas nos campos."""
    if not str(id_tamanho).startswith("pers:"):
        raise ErroValor("Só os tamanhos que você salvou podem ser removidos.")
    lista = cfg.get("personalizados", [])
    for i, p in enumerate(lista):
        if id_personalizado(p["largura"], p["altura"]) == id_tamanho:
            del lista[i]
            if cfg.get("tamanho") == id_tamanho:
                cfg["tamanho"] = ID_DIGITADO
                cfg["largura"], cfg["altura"] = p["largura"], p["altura"]
            return "Tamanho %s removido da lista." % p["nome"]
    raise ErroValor("Esse tamanho não está mais na lista.")


# ------------------------------------------------------------------ opções de um encaixe
def ler_opcoes(dados: Any, cfg: Optional[Dict[str, Any]] = None,
               pagina: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """Valida as opções vindas da janela. Devolve um dict com:
    chapa ((largura, altura) ou None = página atual), espaco, margem, rotacao,
    pagina_inteira, mesma_pagina, ajustar_pagina, tamanho (id) e os campos
    largura/altura digitados. ErroValor com a mensagem se algo estiver errado.

    Tamanho: 'tamanho' = id da lista (os personalizados são procurados em
    cfg); com 'tamanho' = 'digitado' (ou um id que não existe mais), vale o
    que está nos campos largura/altura. pagina: tamanho da página do Corel,
    para conferir a margem quando a chapa é a página atual.
    """
    dados = dados if isinstance(dados, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    op: Dict[str, Any] = {}
    op["espaco"] = ler_numero(dados.get("espaco", PADROES["espaco"]), "Espaçamento", maximo=MAXIMO_ESPACO)
    op["margem"] = ler_numero(dados.get("margem", PADROES["margem"]), "Margem", maximo=MAXIMO_ESPACO)
    for chave in CHAVES_SIM_NAO:
        op[chave] = bool(dados.get(chave, PADROES[chave]))
    for chave, (opcoes, nome) in ESCOLHAS.items():
        op[chave] = ler_escolha(dados.get(chave, PADROES[chave]), opcoes, nome)
    op["limite_tempo"] = ler_limite_tempo(dados.get("limite_tempo", PADROES["limite_tempo"]))
    op["max_chapas"] = ler_max_chapas(dados.get("max_chapas", PADROES["max_chapas"]))
    op["quantidades"] = ler_quantidades(dados.get("quantidades"))
    id_tamanho = str(dados.get("tamanho") or ID_DIGITADO)
    novo, medidas = migrar_tamanho(id_tamanho)
    if novo is not None:                       # id de uma versão antiga ('pre:A3'...)
        id_tamanho = novo
    campos = None                              # (largura, altura) a lembrar nos campos
    if id_tamanho == ID_PAGINA:
        op["chapa"] = None                     # a página inteira, lida na hora (servico.rodar)
        op["tamanho"] = ID_PAGINA
    elif id_tamanho == ID_A4:
        op["chapa"] = TAMANHO_A4
        op["tamanho"] = ID_A4
    elif medidas is not None:
        op["chapa"] = campos = medidas
        op["tamanho"] = ID_DIGITADO
    else:
        item = None if id_tamanho == ID_DIGITADO else achar_tamanho(cfg, id_tamanho)
        if item is not None and item["largura"]:
            op["chapa"] = campos = (item["largura"], item["altura"])
            op["tamanho"] = id_tamanho
        else:
            op["chapa"] = campos = validar_tamanho(dados.get("largura"), dados.get("altura"))
            op["tamanho"] = ID_DIGITADO
    if campos is None:   # A4 e página atual não mudam o que está nos campos de Personalizado
        try:
            campos = validar_tamanho(dados.get("largura"), dados.get("altura"))
        except ErroValor:
            campos = (cfg.get("largura", PADROES["largura"]), cfg.get("altura", PADROES["altura"]))
    op["largura"], op["altura"] = campos
    w, h = op["chapa"] or (pagina or (None, None))
    if w is not None:
        conferir_margem(op["margem"], w, h)
    return op


def conferir_margem(margem: float, largura: float, altura: float) -> None:
    """ErroValor se a margem não deixar espaço na chapa (vale também para a página atual)."""
    if 2 * margem >= largura or 2 * margem >= altura:
        raise ErroValor("A margem de %s mm não deixa espaço na chapa de %s."
                        % (formatar_mm(margem), nome_padrao(largura, altura)))


def guardar_campos(cfg: Dict[str, Any], dados: Any) -> List[str]:
    """Guarda na configuração cada campo válido vindo da tela (enquanto o
    usuário mexe); um campo inválido mantém o valor anterior. Devolve a lista
    dos campos que mudaram."""
    mudados: List[str] = []
    if not isinstance(dados, dict):
        return mudados
    for chave in CHAVES_SIM_NAO:
        if chave in dados and isinstance(dados[chave], bool) and cfg.get(chave) != dados[chave]:
            cfg[chave] = dados[chave]
            mudados.append(chave)
    leitores = [(chave, (lambda v, o=opcoes, n=nome: ler_escolha(v, o, n)))
                for chave, (opcoes, nome) in ESCOLHAS.items()]
    for chave, ler in leitores + [("limite_tempo", ler_limite_tempo), ("max_chapas", ler_max_chapas)]:
        if chave in dados:
            try:
                valor = ler(dados[chave])
            except ErroValor:
                continue
            if cfg.get(chave) != valor:
                cfg[chave] = valor
                mudados.append(chave)
    for chave, maximo, zero in (("espaco", MAXIMO_ESPACO, True), ("margem", MAXIMO_ESPACO, True),
                                ("largura", MAXIMO_MM, False), ("altura", MAXIMO_MM, False)):
        if chave in dados:
            try:
                valor = ler_numero(dados[chave], chave, maximo=maximo, aceita_zero=zero)
            except ErroValor:
                continue
            if cfg.get(chave) != valor:
                cfg[chave] = valor
                mudados.append(chave)
    for chave, padrao in (("secoes", SECOES), ("grupos_catalogo", GRUPOS_CATALOGO)):
        if chave in dados:
            abertas = ler_secoes(dados[chave], cfg.get(chave), padrao)
            if abertas != cfg.get(chave):
                cfg[chave] = abertas
                mudados.append(chave)
    tamanho = dados.get("tamanho")
    if isinstance(tamanho, str):
        novo, _medidas = migrar_tamanho(tamanho)
        tamanho = novo or tamanho
    if isinstance(tamanho, str) and tamanho != cfg.get("tamanho") and tamanho_existe(cfg, tamanho):
        cfg["tamanho"] = tamanho
        mudados.append("tamanho")
    return mudados


def opcoes_da_tela(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """As opções lembradas, no formato que a tela usa (números com vírgula)."""
    return {
        "tamanho": cfg.get("tamanho", ID_PAGINA),
        "largura": formatar_mm(cfg.get("largura", PADROES["largura"])),
        "altura": formatar_mm(cfg.get("altura", PADROES["altura"])),
        "espaco": formatar_mm(cfg.get("espaco", PADROES["espaco"])),
        "margem": formatar_mm(cfg.get("margem", PADROES["margem"])),
        "rotacao": bool(cfg.get("rotacao", True)),
        "pagina_inteira": bool(cfg.get("pagina_inteira", False)),
        "mesma_pagina": bool(cfg.get("mesma_pagina", False)),
        "ajustar_pagina": bool(cfg.get("ajustar_pagina", True)),
        "modo": cfg.get("modo", PADROES["modo"]),
        "precisao": cfg.get("precisao", PADROES["precisao"]),
        "limite_tempo": formatar_mm(cfg.get("limite_tempo", PADROES["limite_tempo"])),
        "separar_grupos": bool(cfg.get("separar_grupos", False)),
        "separar_paginas": bool(cfg.get("separar_paginas", False)),
        "agrupar_iguais": bool(cfg.get("agrupar_iguais", False)),
        "max_chapas": str(int(cfg.get("max_chapas") or 0) or ""),
        "sobra": cfg.get("sobra", PADROES["sobra"]),
        "lado_sobra": cfg.get("lado_sobra", PADROES["lado_sobra"]),
        "marcar_sobra": bool(cfg.get("marcar_sobra", False)),
        "centralizar_h": bool(cfg.get("centralizar_h", False)),
        "centralizar_v": bool(cfg.get("centralizar_v", False)),
        "barra_recolhida": bool(cfg.get("barra_recolhida", False)),
        "procurar_base_exportar": bool(cfg.get("procurar_base_exportar", True)),
        "secoes": ler_secoes(cfg.get("secoes")),
        "grupos_catalogo": ler_secoes(cfg.get("grupos_catalogo"), padrao=GRUPOS_CATALOGO),
    }


def lembrar(cfg: Dict[str, Any], op: Dict[str, Any]) -> Dict[str, Any]:
    """Copia as opções de um encaixe para a configuração (para a próxima vez)."""
    for chave in ("espaco", "margem", "rotacao", "pagina_inteira", "mesma_pagina",
                  "ajustar_pagina", "largura", "altura", "modo", "precisao", "limite_tempo",
                  "separar_grupos", "separar_paginas", "agrupar_iguais", "max_chapas", "sobra", "lado_sobra",
                  "marcar_sobra", "centralizar_h", "centralizar_v"):
        if chave in op:
            cfg[chave] = op[chave]
    tamanho = op.get("tamanho")
    if tamanho and tamanho_existe(cfg, tamanho):
        cfg["tamanho"] = tamanho
    return cfg
