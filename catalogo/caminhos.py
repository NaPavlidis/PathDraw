"""Pasta CATALOGO/<MODALIDADE>/<CÓDIGO>/<CÓDIGO>.cdr -> .../<CÓDIGO>/SVG/<CÓDIGO>.svg. Sem COM.

O código é o nome da PASTA do troféu e a modalidade o nome da pasta pai. Os caminhos podem vir do
Windows (barra invertida); os testes rodam fora dele."""
from __future__ import annotations

import json
import ntpath
import os
import posixpath
from typing import Any, Dict, List, Optional

PREFIXOS_COPIA = ("cópia_de_segurança_de_", "copia_de_seguranca_de_", "backup_of_", "~")
ARQUIVO_CONFIG = "catalogo.local.json"
NOME_PASTA_PADRAO = "CATALOGO"
CARACTERES_PROIBIDOS = '<>:"/\\|?*'
FOLGA_SEGUNDOS = 2.0      # sincronização/FAT arredondam a data do arquivo


class ErroCatalogo(ValueError):
    """Mensagem pronta para o usuário."""


def _mod(caminho: str):
    return ntpath if "\\" in caminho or (len(caminho) > 1 and caminho[1] == ":") else posixpath


def e_copia_de_seguranca(nome: str) -> bool:
    return nome.strip().lower().startswith(PREFIXOS_COPIA)


def do_documento(caminho: str) -> Dict[str, str]:
    """Do caminho do .cdr: {'codigo', 'modalidade', 'pasta_trofeu', 'raiz'} (vazios se não der)."""
    vazio = {"codigo": "", "modalidade": "", "pasta_trofeu": "", "raiz": ""}
    caminho = (caminho or "").strip()
    if not caminho:
        return vazio
    m = _mod(caminho)
    trofeu = m.dirname(caminho)
    modalidade = m.dirname(trofeu)
    raiz = m.dirname(modalidade)
    codigo, nome_mod = m.basename(trofeu), m.basename(modalidade)
    if not codigo or not nome_mod:
        return vazio
    return {"codigo": codigo, "modalidade": nome_mod, "pasta_trofeu": trofeu, "raiz": raiz}


def validar_nome(valor: Any, rotulo: str) -> str:
    texto = str(valor or "").strip()
    if not texto:
        raise ErroCatalogo("%s: preencha o campo." % rotulo)
    if any(c in CARACTERES_PROIBIDOS or ord(c) < 32 for c in texto) or texto.strip(". ") == "":
        raise ErroCatalogo("%s: não use %s." % (rotulo, " ".join(CARACTERES_PROIBIDOS)))
    return texto.rstrip(". ")


def _subpasta(pasta: str, nome: str) -> str:
    """pasta/nome, reaproveitando uma pasta que já exista com outra caixa (ex.: 'svg')."""
    try:
        for existente in os.listdir(pasta):
            if existente.lower() == nome.lower() and os.path.isdir(os.path.join(pasta, existente)):
                return os.path.join(pasta, existente)
    except OSError:
        pass
    return os.path.join(pasta, nome)


def destino_svg(raiz: str, modalidade: Any, codigo: Any) -> str:
    codigo = validar_nome(codigo, "Código")
    modalidade = validar_nome(modalidade, "Modalidade")
    if not raiz or not os.path.isdir(raiz):
        raise ErroCatalogo("Pasta CATALOGO não encontrada: salve o .cdr dentro dela ou escolha a pasta.")
    trofeu = os.path.join(raiz, modalidade, codigo)
    if not os.path.isdir(trofeu):
        raise ErroCatalogo("A pasta do troféu não existe: %s. Confira o código e a modalidade." % trofeu)
    return os.path.join(_subpasta(trofeu, "SVG"), codigo + ".svg")


def raiz_do_caminho(caminho: str) -> str:
    """A pasta chamada CATALOGO acima do arquivo ('' se não houver)."""
    if not caminho:
        return ""
    m = _mod(caminho)
    atual = m.dirname(caminho)
    while atual and m.dirname(atual) != atual:
        if m.basename(atual).upper() == NOME_PASTA_PADRAO:
            return atual
        atual = m.dirname(atual)
    return ""


def candidatos_padrao() -> List[str]:
    casa = os.path.expanduser("~")
    bases = [casa] + [os.path.join(casa, p) for p in ("Desktop", "Documents", "OneDrive", "Área de Trabalho")]
    return [os.path.join(b, NOME_PASTA_PADRAO) for b in bases]


def detectar_raiz(configurada: str = "", documento: str = "", candidatos: Optional[List[str]] = None) -> str:
    """A configurada (se existir), senão a CATALOGO do documento aberto, senão os lugares comuns."""
    for pasta in [configurada, raiz_do_caminho(documento)] + list(candidatos_padrao() if candidatos is None
                                                                  else candidatos):
        if pasta and os.path.isdir(pasta):
            return pasta
    return ""


def ler_config(pasta_programa: str) -> str:
    try:
        with open(os.path.join(pasta_programa, ARQUIVO_CONFIG), encoding="utf-8") as f:
            return str(json.load(f).get("pasta_catalogo") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def gravar_config(pasta_programa: str, pasta_catalogo: str) -> None:
    with open(os.path.join(pasta_programa, ARQUIVO_CONFIG), "w", encoding="utf-8") as f:
        json.dump({"pasta_catalogo": pasta_catalogo}, f, ensure_ascii=False, indent=1)


def _dirs(pasta: str) -> List[str]:
    try:
        return sorted(n for n in os.listdir(pasta)
                      if not n.startswith(("_", ".")) and os.path.isdir(os.path.join(pasta, n)))
    except OSError:
        return []


def _cdr_do_trofeu(pasta: str, codigo: str) -> str:
    """O .cdr com o nome da pasta; sem ele, o .cdr mais novo. Cópias de segurança não contam."""
    try:
        cdrs = [n for n in os.listdir(pasta) if n.lower().endswith(".cdr") and not e_copia_de_seguranca(n)
                and os.path.isfile(os.path.join(pasta, n))]
    except OSError:
        return ""
    for n in cdrs:
        if n[:-4].strip().lower() == codigo.strip().lower():
            return os.path.join(pasta, n)
    return max((os.path.join(pasta, n) for n in cdrs), key=os.path.getmtime, default="")


def o_que_falta(raiz: str) -> List[Dict[str, str]]:
    """Troféus com .cdr sem SVG ('sem_svg') ou com SVG mais antigo que o .cdr ('antigo')."""
    if not raiz or not os.path.isdir(raiz):
        raise ErroCatalogo("Pasta CATALOGO não encontrada. Escolha a pasta.")
    saida: List[Dict[str, str]] = []
    for modalidade in _dirs(raiz):
        for codigo in _dirs(os.path.join(raiz, modalidade)):
            trofeu = os.path.join(raiz, modalidade, codigo)
            cdr = _cdr_do_trofeu(trofeu, codigo)
            if not cdr:
                continue
            svg = os.path.join(_subpasta(trofeu, "SVG"), codigo + ".svg")
            try:
                if not os.path.isfile(svg):
                    motivo = "sem_svg"
                elif os.path.getmtime(svg) + FOLGA_SEGUNDOS < os.path.getmtime(cdr):
                    motivo = "antigo"
                else:
                    continue
            except OSError:
                continue
            saida.append({"modalidade": modalidade, "codigo": codigo, "cdr": cdr, "motivo": motivo})
    return saida
