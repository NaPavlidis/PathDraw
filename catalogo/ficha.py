"""Ficha do PathDraw dentro do SVG (contrato v1) e checagem do formato exportado. Sem COM.

<metadata id="pathdraw-ficha">{"versao":1,...}</metadata> logo depois da tag <svg>. Os caracteres <, > e &
vão como \\u003c, \\u003e e \\u0026: o XML fica válido e o texto continua sendo JSON puro."""
from __future__ import annotations

import datetime
import json
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List

VERSAO = 1
ID = "pathdraw-ficha"
RE_FICHA = re.compile(r'[ \t]*<metadata id="%s">.*?</metadata>\r?\n?' % ID, re.S)
RE_RAIZ = re.compile(r"<svg\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>")


def _numero(valor: Any) -> float:
    try:
        v = float(str(valor).strip().replace(",", ".") or 0)
    except ValueError:
        return 0.0
    return round(v, 2) if 0 < v < 1e6 else 0.0


def montar(codigo: str, modalidade: str, altura_mm: Any, largura_mm: Any, materiais: List[Dict[str, Any]],
           resina: bool, conferencia: str, avisos: List[str], gerado_por: str, gerado_em: str = "") -> Dict[str, Any]:
    return {"versao": VERSAO, "codigo": codigo, "modalidade": modalidade,
            "altura_mm": _numero(altura_mm), "largura_mm": _numero(largura_mm),
            "materiais": materiais, "resina": bool(resina), "conferencia": conferencia,
            "avisos": [str(a) for a in avisos], "gerado_por": gerado_por,
            "gerado_em": gerado_em or datetime.datetime.now().astimezone().isoformat(timespec="seconds")}


def inserir(svg: str, dados: Dict[str, Any]) -> str:
    """O texto do SVG com a ficha (troca a anterior, se houver). O resto não muda."""
    svg = RE_FICHA.sub("", svg)
    raiz = RE_RAIZ.search(svg)
    if not raiz or raiz.group(0).endswith("/>"):
        raise ValueError("O arquivo exportado não é um SVG com conteúdo.")
    texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
    texto = texto.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    resto = svg[raiz.end():]
    quebra = "\r\n" if "\r\n" in svg else "\n"
    return svg[:raiz.end()] + quebra + ' <metadata id="%s">%s</metadata>' % (ID, texto) + resto


def ler(svg: str) -> Dict[str, Any]:
    """A ficha do SVG ({} se não houver ou for inválida)."""
    try:
        for e in ET.fromstring(svg.encode("utf-8")):
            if e.tag.split("}")[-1] == "metadata" and e.get("id") == ID:
                return json.loads(e.text or "")
    except (ET.ParseError, ValueError):
        pass
    return {}


def problemas_do_formato(svg: str) -> List[str]:
    """O SVG precisa sair como os do catálogo: width/height em mm, viewBox e cores nos atributos
    (o PathToMesh não lê cores em classes CSS)."""
    try:
        raiz = ET.fromstring(svg.encode("utf-8"))
    except ET.ParseError as e:
        return ["o arquivo não é um SVG válido (%s)" % e]
    ruins = []
    if not all(raiz.get(a, "").endswith("mm") for a in ("width", "height")):
        ruins.append("width/height não estão em milímetros")
    if len(raiz.get("viewBox", "").split()) != 4:
        ruins.append("falta o viewBox")
    if any(e.tag.split("}")[-1] == "style" and "stroke" in "".join(e.itertext()) for e in raiz.iter()):
        ruins.append("as cores saíram em classes CSS; escolha 'atributos de apresentação' no estilo")
    return ruins
