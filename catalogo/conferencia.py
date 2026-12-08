"""Conferência antes de exportar, com a mesma regra de cores do PathToMesh (vendor/pathtomesh). Sem COM.

Uma só regra (`conferir`) sobre uma lista de `Item`, com dois leitores: o SVG (`itens_do_svg`, aqui) e as
formas do Corel (corel_catalogo.py), que permite clicar no aviso e selecionar a peça."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from catalogo.base import MARCA as MARCA_BASE
from vendor.pathtomesh import infos_svg as ptm

VERDE, AMARELO, VERMELHO = "verde", "amarelo", "vermelho"
ORDEM = {VERDE: 0, AMARELO: 1, VERMELHO: 2}
DISTANCIA_QUASE = 12.0       # distância RGB até a cor da tabela para ser "quase certa"
CORPO_MIN_MM = 30.0          # como no PathToMesh: menor que isso é furo/ruído, não corpo
ALTURA_MIN_MM, ALTURA_MAX_MM = 50.0, 1000.0
TIPOS_CORPO = ("ACRILICO", "MDF")
SOLTOS = ("solto", "invisivel", "linha")


@dataclass
class Item:
    ident: Any                       # StaticID no Corel; id/posição no SVG
    rotulo: str
    cor: str = ""                    # contorno "#rrggbb" minúsculo; "" = sem contorno
    preenchido: bool = False
    chave: Any = None                # geometria: igual = metades do mesmo objeto
    linha: bool = False              # um segmento solto
    texto: bool = False              # texto ainda não convertido em curvas
    largura_mm: float = 0.0
    altura_mm: float = 0.0


def pior(a: str, b: str) -> str:
    return a if ORDEM[a] >= ORDEM[b] else b


def cor_quase_certa(cor: str) -> Optional[str]:
    """A cor da tabela a até DISTANCIA_QUASE de 'cor' (e diferente dela), ou None."""
    if not re.fullmatch(r"#[0-9a-f]{6}", cor or "") or cor in ptm.MAPA_MATERIAIS:
        return None
    rgb = [int(cor[i:i + 2], 16) for i in (1, 3, 5)]

    def distancia(outra: str) -> float:
        return sum((v - int(outra[i:i + 2], 16)) ** 2 for v, i in zip(rgb, (1, 3, 5))) ** 0.5

    perto = min(ptm.MAPA_MATERIAIS, key=distancia)
    return perto if distancia(perto) <= DISTANCIA_QUASE else None


def classificar(item: Item, com_material: set) -> str:
    """'material', 'gemea', 'texto', 'linha', 'invisivel', 'solto', 'quase' ou 'sem_material'."""
    if item.texto:
        return "texto"
    if ptm.identificar_material(item.cor):
        return "material"
    if item.chave is not None and item.chave in com_material:
        return "gemea"               # metade de preenchimento de uma peça reconhecida
    if item.linha:
        return "linha"
    if not item.cor:
        return "solto" if item.preenchido else "invisivel"
    return "quase" if cor_quase_certa(item.cor) else "sem_material"


def materiais(itens: Sequence[Item]) -> List[Dict[str, Any]]:
    qtd: Dict[tuple, int] = {}
    for item in itens:
        info = None if item.texto else ptm.identificar_material(item.cor)
        if info:
            chave = (info["nome_material"], info["tipo"])
            qtd[chave] = qtd.get(chave, 0) + 1
    return [{"material": n, "tipo": t, "qtd": q} for (n, t), q in qtd.items()]


def corpo(itens: Sequence[Item]) -> Optional[Item]:
    """A maior peça de corpo (MDF/acrílico, os dois lados > 30 mm)."""
    candidatos = []
    for item in itens:
        info = ptm.identificar_material(item.cor)
        if info and info["tipo"] in TIPOS_CORPO and min(item.largura_mm, item.altura_mm) > CORPO_MIN_MM:
            candidatos.append(item)
    return max(candidatos, key=lambda i: max(i.largura_mm, i.altura_mm), default=None)


def conferir(itens: Sequence[Item], medir: bool = True, base_nome: str = "") -> Dict[str, Any]:
    """{'semaforo', 'avisos': [{'nivel','tipo','texto','ids'}], 'materiais', 'resina', 'soltos'}.
    base_nome: a predefinição de base escolhida (avisa que será criada se não houver base)."""
    itens = list(itens)
    com_material = {i.chave for i in itens if not i.texto and ptm.identificar_material(i.cor)} - {None}
    avisos: List[Dict[str, Any]] = []

    def aviso(nivel: str, tipo: str, texto: str, ids: Sequence[Any] = ()) -> None:
        avisos.append({"nivel": nivel, "tipo": tipo, "texto": texto, "ids": list(ids)})

    soltos = 0
    for item in itens:
        classe = classificar(item, com_material)
        if classe in SOLTOS:
            soltos += 1
        if classe == "solto":
            aviso(AMARELO, classe, "Elemento solto (sem contorno): %s" % item.rotulo, [item.ident])
        elif classe == "invisivel":
            aviso(AMARELO, classe, "Elemento invisível (sem contorno e sem preenchimento): %s" % item.rotulo,
                  [item.ident])
        elif classe == "linha":
            aviso(AMARELO, classe, "Linha solta: %s" % item.rotulo, [item.ident])
        elif classe == "texto":
            aviso(AMARELO, classe, "Texto ainda não convertido em curvas: %s" % item.rotulo, [item.ident])
        elif classe == "quase":
            certa = cor_quase_certa(item.cor)
            aviso(VERMELHO, classe, "Cor quase certa: %s tem %s; a da tabela é %s (%s)" % (
                item.rotulo, item.cor, certa, ptm.MAPA_MATERIAIS[certa]["nome_material"]), [item.ident])
        elif classe == "sem_material":
            aviso(VERMELHO, classe, "Sem material reconhecido: %s (contorno %s)" % (item.rotulo, item.cor),
                  [item.ident])
    lista = materiais(itens)
    if not lista:
        aviso(VERMELHO, "vazio", "Nenhuma peça com material reconhecido.")
    resina = [i.ident for i in itens if not i.texto
              and (ptm.identificar_material(i.cor) or {}).get("tipo") == "RESINA"]
    if resina:
        aviso(AMARELO, "resina", "Há resina: o servidor precisa do modelo em _config/resina/.", resina)
    if medir and lista:
        maior = corpo(itens)
        if maior is None:
            aviso(AMARELO, "tamanho", "Tamanho estranho: não achei peça de corpo (MDF ou acrílico acima de 30 mm).")
        else:
            lado = max(maior.largura_mm, maior.altura_mm)
            if not ALTURA_MIN_MM <= lado <= ALTURA_MAX_MM:
                aviso(AMARELO, "tamanho", "Tamanho estranho: o corpo mede %.0f mm." % lado, [maior.ident])
    if base_nome and lista and not any((ptm.identificar_material(i.cor) or {}).get("tipo") == "BASE" for i in itens):
        aviso(AMARELO, "sem_base", "sem base: será criada %s" % base_nome)
    criadas = [i for i in itens if i.rotulo.startswith(MARCA_BASE)]
    if criadas:
        aviso(VERDE, "base_auto", "base criada automaticamente: %s" % criadas[0].rotulo[len(MARCA_BASE):],
              [i.ident for i in criadas])
    semaforo = VERDE
    for a in avisos:
        semaforo = pior(semaforo, a["nivel"])
    avisos.sort(key=lambda a: -ORDEM[a["nivel"]])
    return {"semaforo": semaforo, "avisos": avisos, "materiais": lista, "resina": bool(resina), "soltos": soltos}


RE_RETA = re.compile(r"\s*M\s*[-\d.eE]+[ ,]*[-\d.eE]+\s*[lL]\s*[-\d.eE]+[ ,]*[-\d.eE]+\s*")


def _linha_svg(tag: str, elem: Any) -> bool:
    if tag == "line":
        return True
    if tag == "polyline":
        return len(re.findall(r"[-+]?\d*\.?\d+", elem.attrib.get("points", ""))) == 4
    return tag == "path" and bool(RE_RETA.fullmatch(elem.attrib.get("d", "")))


def itens_do_svg(caminho_ou_texto: str) -> List[Item]:
    """As peças de um SVG como o PathToMesh as lê (clipPath/mask não contam)."""
    if caminho_ou_texto.lstrip().startswith("<"):
        raiz = ET.fromstring(caminho_ou_texto.encode("utf-8"))
    else:
        raiz = ET.parse(caminho_ou_texto).getroot()
    itens = []
    for n, (tag, elem) in enumerate(ptm.listar_pecas_svg(raiz), start=1):
        estilo = re.search(r"(?:^|;)\s*fill:\s*([^;]+)", elem.attrib.get("style", ""))
        fill = estilo.group(1).strip() if estilo else elem.attrib.get("fill", "black")
        rotulo = elem.attrib.get("id") or "%s %d" % (tag, n)
        itens.append(Item(rotulo, rotulo, ptm.obter_cor_contorno(elem), fill != "none" and tag != "line",
                          ptm.chave_geometria(tag, elem), _linha_svg(tag, elem)))
    return itens
