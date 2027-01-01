"""Nenhum adesivo do desenho pode faltar no SVG nem ficar atrás da base. Python puro (os dois motores usam).

Página = {'indice', 'nome', 'objetos': [...]}, só o que está em camada visível, de BAIXO para CIMA, grupos abertos.
Objeto = {'nome', 'x', 'y', 'w', 'h' (mm, y para cima), 'adesivo' (PowerClip ou imagem), 'imagem' (tem bitmap;
PowerClip só com vetor é enfeite, como as faixas da base em perspectiva, e não conta),
'contorno' (tem contorno), 'base' (contorno de chapa de base e preenchido)}."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

PAGINA_SVG = "PathDraw SVG"       # a cópia feita pelo botão SVG e pelo 'pronto'
TOLERANCIA_MM = 1.5
LADO_MIN_MM = 5.0
FOLGA_DA_AREA = 0.2
ENCOBERTO = 0.5                  # fração do adesivo coberta pela base para ele contar como escondido
TIPO_AVISO = "adesivo_faltando"

Pagina = Dict[str, Any]
Objeto = Dict[str, Any]
Caixa = Tuple[float, float, float, float]


def _caixa(o: Objeto) -> Caixa:
    return float(o["x"]), float(o["y"]), float(o["x"]) + float(o["w"]), float(o["y"]) + float(o["h"])


def _cruza(a: Caixa, b: Caixa) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def adesivos(pagina: Pagina) -> List[Objeto]:
    """Os adesivos da página. Fora da área das peças com contorno (foto de referência ao lado) não conta."""
    pecas = [_caixa(o) for o in pagina["objetos"] if o.get("contorno") and not o.get("adesivo")]
    corpo = any(o.get("contorno") and not o.get("adesivo") and not o.get("base") for o in pagina["objetos"])
    area = (min(c[0] for c in pecas), min(c[1] for c in pecas), max(c[2] for c in pecas),
            max(c[3] for c in pecas)) if corpo else None        # só as chapas da base não dizem onde fica o troféu
    if area:          # folga: a plaquinha pode ficar pendurada abaixo do corpo, numa base sem contorno
        fx, fy = (area[2] - area[0]) * FOLGA_DA_AREA, (area[3] - area[1]) * FOLGA_DA_AREA
        area = (area[0] - fx, area[1] - fy, area[2] + fx, area[3] + fy)
    return [o for o in pagina["objetos"] if o.get("adesivo") and o.get("imagem") and min(float(o["w"]), float(o["h"])) >= LADO_MIN_MM
            and (area is None or _cruza(_caixa(o), area) > 0)]


def _mesmo_tamanho(a: Objeto, b: Objeto) -> bool:
    return abs(float(a["w"]) - float(b["w"])) <= TOLERANCIA_MM and abs(float(a["h"]) - float(b["h"])) <= TOLERANCIA_MM


def _mesmo_lugar(a: Objeto, b: Objeto) -> bool:
    return _mesmo_tamanho(a, b) and all(abs(i - j) <= TOLERANCIA_MM for i, j in zip(_caixa(a), _caixa(b)))


def _parear(a: List[Objeto], b: List[Objeto], igual: Any) -> Tuple[List[Objeto], List[Objeto]]:
    """(o que sobrou de `a`, o que sobrou de `b`) depois de casar um a um."""
    livres, sem = list(b), []
    for x in a:
        for k, y in enumerate(livres):
            if igual(x, y):
                del livres[k]
                break
        else:
            sem.append(x)
    return sem, livres


def origem(paginas: Sequence[Pagina], ativa: Pagina) -> Optional[Pagina]:
    """A página de onde saiu a 'PathDraw SVG' ativa: a que tem mais adesivos no mesmo lugar (senão a primeira).
    Página ativa que não é cópia = None."""
    if ativa["nome"] != PAGINA_SVG:
        return None
    outras = sorted((p for p in paginas if p["nome"] != PAGINA_SVG), key=lambda p: p["indice"])
    if not outras:
        return None
    copia = adesivos(ativa)

    def iguais(p: Pagina) -> int:
        return len(copia) - len(_parear(copia, adesivos(p), _mesmo_lugar)[0])
    return max(outras, key=iguais)           # empate: a primeira


def _reduzido(a: Objeto, b: Objeto) -> bool:
    """`b` é `a` reduzido por igual (a plaquinha que não cabe na frente da base nova, até a metade)."""
    escala = float(b["w"]) / max(float(a["w"]), 0.1)
    return 0.5 <= escala < 1.0 and abs(float(a["h"]) * escala - float(b["h"])) <= TOLERANCIA_MM


def fora_da_copia(de: Pagina, para: Pagina) -> List[Objeto]:
    """Os adesivos de `de` que não estão em `para`: casa por lugar; depois por tamanho (a plaquinha muda de lugar);
    depois por redução proporcional."""
    sem, livres = _parear(adesivos(de), adesivos(para), _mesmo_lugar)
    sem, livres = _parear(sem, livres, _mesmo_tamanho)
    return _parear(sem, livres, _reduzido)[0]


def escondidos(pagina: Pagina) -> List[Objeto]:
    """Adesivos com uma chapa de base POR CIMA."""
    objetos = pagina["objetos"]
    saida = []
    for o in adesivos(pagina):
        k = next(i for i, x in enumerate(objetos) if x is o)
        c = _caixa(o)
        area = (c[2] - c[0]) * (c[3] - c[1])
        if any(x.get("base") and _cruza(c, _caixa(x)) > ENCOBERTO * area for x in objetos[k + 1:]):
            saida.append(o)
    return saida


def imagens_do_svg(svg: str) -> List[Tuple[float, float]]:
    """(largura, altura) de cada <image>, em mm (pela viewBox e pela largura do <svg>)."""
    raiz = re.search(r"<svg\b[^>]*>", svg)
    escala = 1.0
    if raiz:
        caixa = re.search(r'\sviewBox="([^"]*)"', raiz.group(0))
        largura = re.search(r'\swidth="([\d.]+)mm"', raiz.group(0))
        if caixa and largura:
            v = re.split(r"[\s,]+", caixa.group(1).strip())
            if len(v) == 4 and float(v[2]) > 0:
                escala = float(largura.group(1)) / float(v[2])
    saida = []
    for tag in re.findall(r"<image\b[^>]*>", svg):
        w, h = (re.search(r'\s%s="([-\d.eE+]+)"' % n, tag) for n in ("width", "height"))
        if not w or not h:
            saida.append((0.0, 0.0))
            continue
        m = re.search(r'\stransform="matrix\(([^)]*)\)"', tag)
        v = [float(x) for x in re.split(r"[\s,]+", m.group(1).strip()) if x] if m else []
        sx, sy = ((v[0] ** 2 + v[1] ** 2) ** 0.5, (v[2] ** 2 + v[3] ** 2) ** 0.5) if len(v) == 6 else (1.0, 1.0)
        saida.append((float(w.group(1)) * sx * escala, float(h.group(1)) * sy * escala))
    return saida


def fora_do_svg(pagina: Pagina, svg: str) -> List[Objeto]:
    """Adesivos com imagem que não têm <image> no SVG. Só quando há MENOS imagens do que adesivos; quais: os que
    não casam pelo tamanho."""
    esperados = adesivos(pagina)
    imagens = [{"w": w, "h": h} for w, h in imagens_do_svg(svg)]
    falta = len(esperados) - len(imagens)
    if falta <= 0:
        return []
    return _parear(esperados, imagens, _mesmo_tamanho)[0][-falta:]


def descrever(o: Objeto, pagina: Pagina) -> str:
    """'de 110 x 30 mm, embaixo no meio' (e o nome, se tiver)."""
    caixas = [_caixa(x) for x in pagina["objetos"] if x.get("contorno") or x.get("adesivo")]
    esq, base = min(c[0] for c in caixas), min(c[1] for c in caixas)
    dir_, topo = max(c[2] for c in caixas), max(c[3] for c in caixas)
    c = _caixa(o)
    x = ((c[0] + c[2]) / 2 - esq) / max(dir_ - esq, 0.1)
    y = ((c[1] + c[3]) / 2 - base) / max(topo - base, 0.1)
    onde = "%s %s" % ("embaixo" if y < 0.34 else "em cima" if y > 0.66 else "no meio da altura",
                      "à esquerda" if x < 0.34 else "à direita" if x > 0.66 else "ao centro")
    nome = str(o.get("nome") or "").strip()
    return "%sde %.0f x %.0f mm, %s" % ("'%s' " % nome[:40] if nome else "", float(o["w"]), float(o["h"]), onde)


def avisos(paginas: Sequence[Pagina], indice_ativo: int, svg: Optional[str] = None) -> List[str]:
    """Um texto por adesivo que não vai aparecer no 3D (cada adesivo uma vez)."""
    ativa = next((p for p in paginas if p["indice"] == indice_ativo), None)
    if ativa is None:
        return []
    ja: List[Objeto] = []
    saida: List[str] = []

    def anotar(lista: Sequence[Objeto], pagina: Pagina, modelo: str) -> None:
        for o in lista:
            if not any(_mesmo_lugar(o, x) for x in ja):
                ja.append(o)
                saida.append(modelo % descrever(o, pagina))
    de = origem(paginas, ativa)
    if de is not None:
        anotar(fora_da_copia(de, ativa), de, "Falta o adesivo %%s: está na página '%s' e não na '%s'"
               % (de["nome"].replace("%", "%%") or str(de["indice"]), PAGINA_SVG))
    anotar(escondidos(ativa), ativa, "O adesivo %s está atrás da base: traga-o para a frente")
    if svg is not None:
        anotar(fora_do_svg(ativa, svg), ativa, "Falta no SVG o adesivo %s")
    return saida


def acrescentar(conferencia: Dict[str, Any], textos: Sequence[str]) -> Dict[str, Any]:
    """Põe os avisos (vermelhos, no começo) numa conferência de catalogo.conferencia.conferir."""
    novos = [{"nivel": "vermelho", "tipo": TIPO_AVISO, "texto": t, "ids": []} for t in textos
             if not any(a["texto"] == t for a in conferencia["avisos"])]
    if novos:
        conferencia["avisos"][:0] = novos
        conferencia["semaforo"] = "vermelho"
    return conferencia
