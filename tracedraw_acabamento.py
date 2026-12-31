"""BASE e SVG do PathDraw no TraceDraw (pelo MCP), com as MESMAS regras do Corel.

As regras são as do Corel, reaproveitadas das partes puras: `catalogo/base.py` (caixa do troféu, cor do fundo,
retângulos da base, medir a base) e `nesting/acabamento.py` (SVG: PowerClip = contorno magenta, sem contorno =
branco, sem preenchimento = preto, gradiente = média com contorno de acrílico, regras antigas). Este módulo só
LÊ o desenho e APLICA o resultado, cada etapa num único `run_script` (= um Ctrl+Z no TraceDraw):

    ler               uma leitura da página ativa inteira (árvore: grupos, quadros de recorte, cores, caixas)
    copiar            SVG: `Page.Duplicate()` da página ativa, renomeada 'PathDraw SVG'; na cópia só ficam os
                      objetos escolhidos (a ordem da cópia é a mesma da original); a página nova fica ativa, com
                      as cópias selecionadas; a mesma chamada já devolve a árvore da página nova
    base              os retângulos da base, na camada de baixo, atrás de tudo
    pintar            todas as cores do SVG de uma vez
    export            a ferramenta `export` do MCP grava o SVG da página nova (e, só se houver gradiente, um SVG
                      temporário antes, para ler as paradas: o run_script do TraceDraw não as mostra)

Cores no TraceDraw (Color.v): {'model': 'rgb'|'cmyk'|'gray'|'spot'|..., componentes 0..1}. O TraceDraw não
converte cores por script: RGB -> CMYK é feito aqui (`rgb_para_cmyk`, fórmula simples sem perfil ICC); o que já é
CMYK nunca é tocado. O SVG do TraceDraw sai em RGB e a ida CMYK -> RGB não devolve o hex exato; por isso, SÓ NO
TRACEDRAW, as cores de MATERIAL do PathToMesh (contornos e preenchimentos #fefefe, #e6e7e8, #ed3237, as bases...)
são gravadas em RGB EXATO (o SVG exportado é conferido). O magenta do adesivo é CMYK 0,100,0,0 (sai #ec008c no
SVG, que o PathToMesh aceita).

'Transformar em adesivo' (PowerClip em bitmap) fica em `tracedraw_adesivo.py`, chamado logo depois da cópia.
Limites (TraceDraw v0.61): gradiente só tem as paradas lidas pelo SVG exportado.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import motor_tracedraw as td
import registro_tempo as rt
from catalogo import adesivos as cad
from catalogo import base as bases
from catalogo import conferencia as cf
from catalogo import trocar_base as tb
from catalogo.base import MARCA as MARCA_BASE
from nesting import acabamento as ac
from nesting.contorno import Cancelado, checar_cancelamento
from vendor.pathtomesh import infos_svg as ptm

Cmyk = Tuple[int, int, int, int]
MAGENTA_CMYK: Cmyk = (0, 100, 0, 0)
TOLERANCIA_HEX = 6              # por canal: cor CMYK/spot cuja tela cai tão perto de uma cor da tabela "é" ela
PASTA_SAIDA = "svg_tracedraw"   # onde o SVG exportado é gravado (ao lado do programa; no .gitignore)
NOME_PAGINA_SVG = "PathDraw SVG"
TIPO_GRUPO, TIPO_QUADRO, TIPO_BITMAP, TIPO_TEXTO = "Group", "ClipFrame", "Bitmap", "Text"
SEM_MUDANCA_COR = "cores já em CMYK (as de material ficam em RGB exato)"
MSG_JA_TEM_BASE ="a página já tem base: apague a que está lá (ou Ctrl+Z) para criar outra"


class ErroPeca(Exception):
    pass


# ---------------------------------------------------------------- cores (Python puro)
def rgb_para_cmyk(rgb: Sequence[int]) -> Cmyk:
    """CMYK (0-100, inteiros) de um RGB 0-255, sem perfil: K = 1 - max; cinza neutro sai só com preto."""
    r, g, b = (max(0.0, min(1.0, float(v) / 255.0)) for v in rgb)
    k = 1.0 - max(r, g, b)
    if k >= 1.0 - 1e-9:
        return (0, 0, 0, 100)
    c, m, y = ((1.0 - v - k) / (1.0 - k) for v in (r, g, b))
    return tuple(int(round(max(0.0, min(1.0, v)) * 100)) for v in (c, m, y, k))   # type: ignore[return-value]


def cor_rgb(rgb: Sequence[int]) -> Dict[str, Any]:
    """O Color.v do TraceDraw de um RGB 0-255 (exato: o SVG devolve o mesmo hex)."""
    r, g, b = (int(v) for v in rgb)
    return {"model": "rgb", "r": r / 255.0, "g": g / 255.0, "b": b / 255.0}


def cor_cmyk(cmyk: Sequence[int]) -> Dict[str, Any]:
    c, m, y, k = (int(v) for v in cmyk)
    return {"model": "cmyk", "c": c / 100.0, "m": m / 100.0, "y": y / 100.0, "k": k / 100.0}


def _modelo(v: Optional[Dict[str, Any]]) -> str:
    return str((v or {}).get("model") or "").lower()


def cmyk_lido(v: Dict[str, Any]) -> Optional[Cmyk]:
    """Os 4 valores (0-100) de uma cor que já é CMYK; None se não for."""
    if _modelo(v) != "cmyk":
        return None
    return tuple(int(round(float(v.get(n) or 0.0) * 100)) for n in "cmyk")   # type: ignore[return-value]


def cmyk_da_cor(cor: Dict[str, Any]) -> Cmyk:
    """CMYK de uma cor lida ({'v', 'hex'}): CMYK = os valores; spot = a tinta de processo na tinta; cinza = só
    preto; o resto (RGB, HSB, Lab...) pelo hex da tela."""
    v = cor.get("v") or {}
    m = _modelo(v)
    if m == "cmyk":
        return cmyk_lido(v)            # type: ignore[return-value]
    if m == "spot":
        t = max(0.0, min(1.0, float(v.get("tint", 1.0) or 0.0)))
        return tuple(int(round(float(v.get(n) or 0.0) * t * 100)) for n in "cmyk")   # type: ignore[return-value]
    if m == "gray":
        return (0, 0, 0, int(round((1.0 - max(0.0, min(1.0, float(v.get("v") or 0.0)))) * 100)))
    return rgb_para_cmyk(ac.hex_para_rgb(cor.get("hex") or "#000000"))


def material_proximo(hex_cor: str, tolerancia: int = TOLERANCIA_HEX) -> str:
    """A cor da tabela do PathToMesh a até `tolerancia` por canal ('' = nenhuma)."""
    if not hex_cor:
        return ""
    h = hex_cor.lower()
    if h in ptm.MAPA_MATERIAIS:
        return h
    try:
        rgb = ac.hex_para_rgb(h)
    except ac.ErroAcabamento:
        return ""
    for alvo in ptm.MAPA_MATERIAIS:
        if max(abs(a - b) for a, b in zip(rgb, ac.hex_para_rgb(alvo))) <= tolerancia:
            return alvo
    return ""


def hex_normalizado(cor: Optional[Dict[str, Any]]) -> str:
    """O '#rrggbb' para COMPARAR com a tabela (a mesma ideia do Corel): magenta CMYK 0,100,0,0 = #ec268f; outra
    cor CMYK/spot cujo hex cai perto de uma cor da tabela vira essa cor; RGB e o resto: o hex como está."""
    if not cor:
        return ""
    v, h = cor.get("v") or {}, str(cor.get("hex") or "").lower()
    if cmyk_lido(v) == MAGENTA_CMYK:
        return ac.HEX_ADESIVO
    if _modelo(v) in ("cmyk", "spot"):
        return material_proximo(h) or h
    return h


def material(hex_cor: str) -> Dict[str, Any]:
    return ptm.identificar_material(hex_cor) or {} if hex_cor else {}


def alvo_svg(cor: Optional[Dict[str, Any]], magenta_rgb: bool = False) -> Tuple[Optional[Dict[str, Any]], str]:
    """A cor final de um preenchimento/contorno no SVG do TraceDraw: (Color.v a gravar ou None = fica, nota).
    Magenta do adesivo = CMYK 0,100,0,0 (`magenta_rgb`: RGB exato #ec268f, como as outras cores de material); cor de
    MATERIAL = RGB exato; já CMYK = fica; o resto vira CMYK."""
    if not cor:
        return None, ""
    v, h = cor.get("v") or {}, str(cor.get("hex") or "").lower()
    normal = hex_normalizado(cor)
    if normal == ac.HEX_ADESIVO and not magenta_rgb:
        if cmyk_lido(v) == MAGENTA_CMYK:
            return None, ""
        return cor_cmyk(MAGENTA_CMYK), "magenta do adesivo em CMYK 0,100,0,0"
    mat = normal if normal in ptm.MAPA_MATERIAIS else ""
    if mat:
        if _modelo(v) == "rgb" and h == mat:
            return None, ""
        return cor_rgb(ac.hex_para_rgb(mat)), "cor de material %s gravada em RGB exato" % mat
    if _modelo(v) == "cmyk":
        return None, ""
    return cor_cmyk(cmyk_da_cor(cor)), "convertido para CMYK"


def cor_de_v(v: Dict[str, Any]) -> Dict[str, Any]:
    """Uma cor que ESTE módulo vai gravar, no formato lido ({'v', 'hex'}) (o hex do RGB é exato; o do CMYK é só
    para comparar)."""
    if _modelo(v) == "rgb":
        return {"v": v, "hex": ac.rgb_para_hex([round(float(v[n]) * 255) for n in "rgb"])}
    c, m, y, k = (float(v.get(n) or 0.0) for n in "cmyk")
    rgb = [round(255 * (1 - x) * (1 - k)) for x in (c, m, y)]
    return {"v": v, "hex": ac.rgb_para_hex(rgb)}


# ---------------------------------------------------------------- os scripts
# Lê a árvore de uma página: camadas (visível/travada, ids de cima), e cada objeto com caixa, cores, filhos.
JS_ARVORE = r"""
function __cor(c) { if (!c) return null; let h = ''; try { h = c.Hex; } catch (e) {} return {v: c.v, hex: h}; }
function __ler(id, out, prof) {
  const s = new Shape(id); const b = s.Bounds;
  const o = {id: id, tipo: s.Type, nome: s.Name || '', x: b.left, y: b.bottom, w: b.width, h: b.height, filhos: []};
  try { o.ft = s.Fill.Type; } catch (e) { o.ft = 'none'; }
  if (o.ft === 'uniform') { try { o.fc = __cor(s.Fill.UniformColor); } catch (e) {} }
  try { o.ow = s.Outline.Width || 0; } catch (e) { o.ow = 0; }
  if (o.ow > 0) { try { o.oc = __cor(s.Outline.Color); } catch (e) {} }
  try { o.quadro = !!s.IsClipFrame; } catch (e) { o.quadro = false; }
  try { const t = s.Transparency; o.tr = typeof t === 'number' ? t : null; } catch (e) { o.tr = null; }
  if (prof < 20) {
    if (o.tipo === 'Group') { try { o.filhos = s.Children.map(c => c.id); } catch (e) {} }
    else if (o.quadro) { try { o.filhos = s.FrameContents.map(c => c.id); } catch (e) {} }
  }
  out[id] = o;
  o.filhos.forEach(f => __ler(f, out, prof + 1));
}
function __arvore(pg) {
  const camadas = [], objetos = {};
  pg.Layers.forEach(l => { const ids = l.Shapes.ids;
    camadas.push({id: l.id, nome: l.Name, visivel: l.Visible, travada: l.Locked, ids: ids});
    ids.forEach(i => __ler(i, objetos, 0)); });
  return {pagina: {id: pg.id, nome: pg.Name, w: pg.SizeWidth, h: pg.SizeHeight, indice: pg.Index},
          documento: ActiveDocument.Name, selecao: ActiveDocument.Selection.ids, camadas: camadas, objetos: objetos};
}
"""

JS_LER = JS_ARVORE + r"""
print(JSON.stringify(__arvore(ActivePage)));
"""

# A árvore de TODAS as páginas (conferência dos adesivos: a cópia 'PathDraw SVG' contra a de onde saiu).
JS_PAGINAS_ARVORE = JS_ARVORE + r"""
const R = []; ActiveDocument.Pages.forEach(p => R.push(__arvore(p)));
print(JSON.stringify({paginas: R, ativa: ActivePage.Index}));
"""

# SVG: cópia da página ativa (Page.Duplicate guarda a ordem), só com os objetos escolhidos, página nova ativa.
JS_COPIAR = JS_ARVORE + r"""
const P = %(params)s;
const p0 = ActivePage;
const orig = [];
p0.Layers.forEach(l => { const vis = l.Visible, trav = l.Locked; l.Shapes.ids.forEach(i => orig.push([i, vis, trav])); });
const sel = new Set(ActiveDocument.Selection.ids);
let travadas = 0;
const escolhidos = new Set();
orig.forEach(o => {
  const quer = P.pagina_inteira ? o[1] : sel.has(o[0]);
  if (!quer) return;
  if (o[2]) { travadas++; return; }
  escolhidos.add(o[0]);
});
if (!escolhidos.size) {
  print(JSON.stringify({copiadas: 0, travadas: travadas, origem: p0.Name}));
} else {
  const p1 = p0.Duplicate();
  p1.Name = P.nome;
  const novos = [];
  p1.Layers.forEach(l => l.Shapes.ids.forEach(i => novos.push(i)));
  if (novos.length !== orig.length) { p1.Delete(); throw new Error('a cópia da página não bateu com a original'); }
  const copias = [], fora = [], mapa = {};
  orig.forEach((o, k) => {
    if (escolhidos.has(o[0])) {
      const a = new Shape(o[0]).Bounds, b = new Shape(novos[k]).Bounds;
      if (Math.abs(a.left - b.left) > 0.01 || Math.abs(a.bottom - b.bottom) > 0.01 ||
          Math.abs(a.width - b.width) > 0.01 || Math.abs(a.height - b.height) > 0.01) fora.push(o[0]);
      copias.push(novos[k]); mapa[o[0]] = novos[k];
    } else { new Shape(novos[k]).Delete(); }
  });
  if (fora.length) { p1.Delete(); throw new Error('a cópia não ficou no mesmo lugar (' + fora.length + ' objeto(s))'); }
  p1.Activate();
  new ShapeRange(copias).CreateSelection();
  print(JSON.stringify({copiadas: copias.length, travadas: travadas, origem: p0.Name, copias: copias, mapa: mapa,
                        arvore: __arvore(p1)}));
}
"""

# A base: retângulos na camada de baixo (a primeira de Layers) visível e destravada, atrás de tudo.
JS_BASE = r"""
const B = %(dados)s;
const pg = ActivePage;
let camada = null;
const temAdesivo = id => { const s = new Shape(id);
  try { if (s.IsClipFrame) return true; } catch (e) {}
  return s.Type === 'Bitmap' || (s.Type === 'Group' && s.Children.some(c => temAdesivo(c.id))); };
let coberto = false;       // adesivo em camada travada abaixo ficaria atrás da base nova
pg.Layers.forEach(l => { if (camada || !l.Visible) return;
  if (!l.Locked) camada = l; else if (l.Shapes.ids.some(temAdesivo)) coberto = true; });
if (!camada) throw new Error('não há camada visível e destravada para receber a base');
if (coberto) throw new Error('há um adesivo numa camada travada por baixo, e a base o esconderia: destrave a camada');
const criados = [];
try {
  B.rets.forEach(r => {
    const s = camada.CreateRectangle(r.x, r.y, r.w, r.h);
    criados.push(s);
    s.Fill.ApplyUniformFill(new Color(B.fundo));
    s.Outline.SetProperties(Math.max(s.Outline.Width || 0, B.largura), new Color(r.contorno));
    s.Name = r.nome;
  });
  criados.slice().reverse().forEach(s => s.OrderToBack());
} catch (e) { criados.forEach(s => { try { s.Delete(); } catch (e2) {} }); throw e; }
print(JSON.stringify({ids: criados.map(s => s.id)}));
"""

# 'pronto' (Trocar base): na cópia, os grupos que têm PowerClip dentro são abertos (o adesivo só olha o nível de cima).
JS_DESAGRUPAR = r"""
const IDS = %(ids)s;
function cx(ids) { let r = null; ids.forEach(i => { const b = new Shape(i).Bounds;
  const q = [b.left, b.bottom, b.left + b.width, b.bottom + b.height];
  r = r ? [Math.min(r[0], q[0]), Math.min(r[1], q[1]), Math.max(r[2], q[2]), Math.max(r[3], q[3])] : q; }); return r; }
function topo() { let r = []; ActivePage.Layers.forEach(l => { r = r.concat(l.Shapes.ids); }); return r; }
const a = cx(topo());
IDS.forEach(i => new Shape(i).Ungroup());
const b = cx(topo());
if (a.some((v, k) => Math.abs(v - b[k]) > 0.1)) throw new Error('as peças saíram do lugar ao desagrupar');
print(JSON.stringify({n: IDS.length}));
"""

# As cores do SVG, todas de uma vez: [{id, fill: Color.v|null, stroke: {w, cor}|null}].
JS_PINTAR = r"""
const OPS = %(ops)s;
const erros = {};
let feitas = 0;
OPS.forEach(o => {
  try {
    const s = new Shape(o.id);
    if (o.fill) s.Fill.ApplyUniformFill(new Color(o.fill));
    // 'limpo': contorno atrás do preenchimento, caligráfico etc. sairia no SVG como área pintada, sem a cor do contorno
    if (o.stroke && o.stroke.limpo) s.Outline.SetNoOutline();
    if (o.stroke) s.Outline.SetProperties(o.stroke.w, new Color(o.stroke.cor));
    feitas++;
  } catch (e) { erros[o.id] = String(e); }
});
print(JSON.stringify({feitas: feitas, erros: erros}));
"""


def _js(modelo: str, **valores: Any) -> str:
    return modelo % {k: json.dumps(v) for k, v in valores.items()}


# ---------------------------------------------------------------- a árvore lida
class Arvore:
    """A página lida (só dados). Objetos por id; `topo` = os de nível mais alto, de baixo para cima."""

    def __init__(self, dados: Dict[str, Any]):
        self.dados = dados
        self.pagina = dados.get("pagina") or {}
        self.objetos: Dict[int, Dict[str, Any]] = {int(k): v for k, v in (dados.get("objetos") or {}).items()}
        self.camadas = list(dados.get("camadas") or [])
        self.selecao = [int(i) for i in dados.get("selecao") or []]
        self.camada_de: Dict[int, Dict[str, Any]] = {}
        self.topo: List[int] = []
        for cam in self.camadas:
            for i in cam.get("ids") or []:
                self.camada_de[int(i)] = cam
                self.topo.append(int(i))

    def obj(self, i: int) -> Dict[str, Any]:
        return self.objetos[int(i)]

    def visivel(self, i: int) -> bool:
        return bool((self.camada_de.get(int(i)) or {}).get("visivel", True))

    def pais(self) -> Dict[int, int]:
        """{id: id do grupo em que está (0 = nível mais alto)} de tudo o que está na página e dentro dos grupos (o
        conteúdo dos quadros de recorte não entra)."""
        saida: Dict[int, int] = {}
        fila = [(i, 0) for i in self.topo]
        while fila:
            i, pai = fila.pop()
            saida[int(i)] = int(pai)
            o = self.objetos.get(int(i)) or {}
            if o.get("tipo") == TIPO_GRUPO:
                fila += [(int(f), int(i)) for f in o.get("filhos") or []]
        return saida

    def transparentes(self) -> Tuple[set, set]:
        """(ids transparentes, ids cuja transparência o TraceDraw não respondeu). Vale a do próprio objeto
        (Shape.Transparency: 0 = opaco) ou a de um grupo em que ele está."""
        pais = self.pais()
        transparentes, ilegiveis = set(), set()
        for i in pais:
            j, ruim = i, False
            while j:
                o = self.objetos.get(j) or {}
                if float(o.get("tr") or 0.0) > 0:
                    transparentes.add(i)
                    break
                ruim = ruim or ("tr" in o and o["tr"] is None)
                j = pais.get(j, 0)
            else:
                if ruim:
                    ilegiveis.add(i)
        return transparentes, ilegiveis

    def camada(self, i: int) -> Dict[str, Any]:
        """A camada do objeto, também do que está dentro de grupo (`camada_de` só tem o nível mais alto)."""
        pais, i = self.pais(), int(i)
        while pais.get(i):
            i = pais[i]
        return self.camada_de.get(i) or {}

    def grupos_com_quadro(self) -> List[int]:
        """Os grupos do nível mais alto (em camada visível e destravada) que têm PowerClip dentro."""
        return [i for i in self.topo if self.obj(i).get("tipo") == TIPO_GRUPO and self.visivel(i)
                and not self.camada_de[i].get("travada") and any(o.get("quadro") for o in self.folhas([i]))]

    def folhas(self, ids: Sequence[int]) -> List[Dict[str, Any]]:
        """As folhas (grupos abertos; quadro de recorte = uma folha, como o PowerClip no Corel)."""
        saida: List[Dict[str, Any]] = []
        for i in ids:
            o = self.objetos.get(int(i))
            if o is None:
                continue
            if o.get("tipo") == TIPO_GRUPO:
                saida += self.folhas(o.get("filhos") or [])
            else:
                saida.append(o)
        return saida

    def folhas_da_pagina(self) -> List[Dict[str, Any]]:
        return self.folhas([i for i in self.topo if self.visivel(i)])

    def folhas_da_selecao(self) -> List[Dict[str, Any]]:
        return self.folhas([i for i in self.selecao if i in self.camada_de and self.visivel(i)])

    def tem_gradiente(self, ids: Sequence[int]) -> bool:
        pilha = list(ids)
        while pilha:
            o = self.objetos.get(int(pilha.pop()))
            if o is None:
                continue
            if o.get("ft") == "fountain":
                return True
            pilha += o.get("filhos") or []
        return False


def caixa(o: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """(esquerda, topo, direita, baixo), y para cima (como no Corel)."""
    x, y, w, h = (float(o.get(n) or 0.0) for n in ("x", "y", "w", "h"))
    return x, y + h, x + w, y


def cor_contorno(o: Dict[str, Any]) -> str:
    """O hex normalizado do contorno ('' = sem contorno)."""
    if float(o.get("ow") or 0.0) <= 0:
        return ""
    return hex_normalizado(o.get("oc"))


def tem_base(arv: Arvore) -> bool:
    return any(material(cor_contorno(o)).get("tipo") == "BASE" for o in arv.folhas_da_pagina()
               if o.get("tipo") != TIPO_BITMAP)


def tem_bitmap(arv: Arvore, o: Dict[str, Any], prof: int = 0) -> bool:
    return o.get("tipo") == TIPO_BITMAP or (prof < 20 and any(
        tem_bitmap(arv, arv.obj(i), prof + 1) for i in o.get("filhos") or [] if int(i) in arv.objetos))


def pagina_para_adesivos(arv: Arvore, fora: str = "") -> Dict[str, Any]:
    """A página no formato de catalogo.adesivos (camadas visíveis, menos a `fora`; de baixo para cima)."""
    objetos = []
    for o in arv.folhas([i for i in arv.topo if arv.visivel(i) and arv.camada_de[i].get("nome") != fora]):
        cor = cor_contorno(o)
        objetos.append({"nome": o.get("nome") or "", "x": o.get("x") or 0.0, "y": o.get("y") or 0.0,
                        "w": o.get("w") or 0.0, "h": o.get("h") or 0.0,
                        "adesivo": bool(o.get("quadro")) or o.get("tipo") == TIPO_BITMAP, "imagem": tem_bitmap(arv, o),
                        "contorno": bool(cor), "base": material(cor).get("tipo") == "BASE" and o.get("ft") != "none"})
    return {"indice": int(arv.pagina.get("indice") or 1), "nome": arv.pagina.get("nome") or "", "objetos": objetos}


def avisos_de_adesivos(cliente: Any, arv: Optional[Arvore] = None, svg: Optional[str] = None,
                       fora: str = "") -> List[str]:
    """Os adesivos do desenho que não vão aparecer no 3D (`arv` = a página ativa; None = ler). Só lê, num pedido;
    as outras páginas só quando a ativa é a cópia 'PathDraw SVG'."""
    if arv is not None and (arv.pagina.get("nome") or "") != cad.PAGINA_SVG:
        paginas, ativa = [pagina_para_adesivos(arv, fora)], int(arv.pagina.get("indice") or 1)
    else:
        with rt.com("MCP ler as páginas (adesivos)"):
            todas = cliente.script_json(JS_PAGINAS_ARVORE)
        paginas = [pagina_para_adesivos(Arvore(p), fora) for p in todas["paginas"]]
        ativa = int(todas["ativa"])
    return cad.avisos(paginas, ativa, svg)


def caixa_do_trofeu(arv: Arvore, sem_base: bool = False, usar_selecao: bool = True) -> Any:
    """A mesma regra do Corel: caixa dos objetos selecionados (folhas visíveis); sem seleção, a das peças da
    página com material (sem_base: tira as de base)."""
    caixas = []
    for o in arv.folhas_da_pagina():
        if o.get("tipo") == TIPO_BITMAP:
            continue
        mat = material(cor_contorno(o))
        if mat and not (sem_base and mat.get("tipo") == "BASE"):
            caixas.append(caixa(o))
    selecao = [caixa(o) for o in arv.folhas_da_selecao()] if usar_selecao else []
    return bases.escolher_referencia(selecao, caixas)[0]


def _area(o: Dict[str, Any]) -> float:
    return float(o.get("w") or 0.0) * float(o.get("h") or 0.0)


def _cor_de_preenchimento(o: Dict[str, Any], paradas: Dict[int, List[Tuple[float, ac.Cor]]]) -> Tuple[Any, str]:
    if o.get("tipo") == TIPO_BITMAP:
        return None, "bitmap"
    if o.get("ft") == "fountain":
        p = paradas.get(int(o["id"]))
        if p:
            return ac.cor_media_gradiente(p), "média do gradiente"
        return None, "gradiente sem paradas legíveis"
    if o.get("ft") == "uniform" and o.get("fc"):
        return cmyk_da_cor(o["fc"]), "cor sólida"
    return None, "sem cor sólida"


def _cor_do_objeto(arv: Arvore, o: Dict[str, Any], paradas: Dict[int, Any], prof: int = 0) -> Tuple[Any, str]:
    if o.get("quadro"):
        cor, fonte = _cor_de_preenchimento(o, paradas)
        if cor is not None:
            return cor, "preenchimento do PowerClip: " + fonte
        for d in sorted((arv.obj(i) for i in o.get("filhos") or [] if int(i) in arv.objetos), key=_area, reverse=True):
            c, f = _cor_de_preenchimento(d, paradas)
            if c is not None:
                return c, "maior objeto dentro do PowerClip: " + f
        return None, "PowerClip sem cor legível"
    if o.get("tipo") == TIPO_GRUPO and prof < 3:
        for f in sorted((arv.obj(i) for i in o.get("filhos") or [] if int(i) in arv.objetos), key=_area, reverse=True):
            c, fonte = _cor_do_objeto(arv, f, paradas, prof + 1)
            if c is not None:
                return c, "maior parte do grupo: " + fonte
        return None, "grupo sem cor legível"
    return _cor_de_preenchimento(o, paradas)


def cor_do_fundo(arv: Arvore, ids: Sequence[int], paradas: Optional[Dict[int, Any]] = None) -> Tuple[Any, str]:
    """(CMYK de 4 ou RGB de 3, descrição): a regra do Corel (catalogo.base.escolher_fundo)."""
    candidatos = []
    for i in ids:
        o = arv.obj(i)
        cor, fonte = _cor_do_objeto(arv, o, paradas or {})
        candidatos.append({"area": _area(o), "powerclip": bool(o.get("quadro")), "cor": cor, "fonte": fonte})
    return bases.escolher_fundo(candidatos)


def fundo_cmyk(cor: Sequence[int]) -> Cmyk:
    return tuple(int(round(v)) for v in cor) if len(cor) == 4 else rgb_para_cmyk(cor)   # type: ignore[return-value]


def dados_da_base(retangulos: List[Dict[str, Any]], nome: str, fundo: Any) -> Dict[str, Any]:
    """O que o JS_BASE recebe: contornos de MATERIAL em RGB exato (só no TraceDraw), preenchimento em CMYK (4 valores)
    ou um Color.v pronto (a cor exata de uma peça, no 'Trocar base')."""
    rets = []
    for r in retangulos:
        esq, topo, dir_, baixo = r["caixa"]
        rets.append({"x": esq, "y": baixo, "w": dir_ - esq, "h": topo - baixo, "nome": MARCA_BASE + nome,
                     "contorno": cor_rgb(ac.hex_para_rgb(r["cor"]))})
    return {"rets": rets, "fundo": fundo if isinstance(fundo, dict) else cor_cmyk(fundo),
            "largura": ac.LARGURA_CONTORNO_MM}


def linhas_base(nome: str, retangulos: List[Dict[str, Any]]) -> List[str]:
    return ["Base criada automaticamente (%s): %s, %.1f x %.1f mm" % (
        nome, r["material"], r["caixa"][2] - r["caixa"][0], r["caixa"][1] - r["caixa"][3]) for r in retangulos]


def itens_conferencia(arv: Arvore) -> List[Any]:
    """Os itens da conferência do catálogo (sem a geometria fina que só o Corel lê)."""
    itens = []
    for n, o in enumerate(arv.folhas_da_pagina(), start=1):
        if o.get("tipo") == TIPO_BITMAP:
            continue
        itens.append(cf.Item(o["id"], o.get("nome") or "objeto %d" % n, cor_contorno(o),
                             o.get("ft") not in (None, "none") or bool(o.get("quadro")),
                             largura_mm=float(o.get("w") or 0.0), altura_mm=float(o.get("h") or 0.0),
                             texto=o.get("tipo") == TIPO_TEXTO))
    return itens


# ---------------------------------------------------------------- gradientes pelo SVG
def _cor_css(texto: str) -> Optional[ac.Cor]:
    t = (texto or "").strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{6}|[0-9a-f]{3})", t)
    if m:
        return ac.hex_para_rgb(t)
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", t)
    if m:
        return tuple(int(v) for v in m.groups())       # type: ignore[return-value]
    return None


def paradas_do_svg(texto: str) -> Dict[int, List[Tuple[float, ac.Cor]]]:
    """{id do objeto: [(posição 0-100, RGB)]} de cada objeto com fill="url(#...)" no SVG exportado."""
    raiz = ET.fromstring(texto)
    gradientes: Dict[str, Tuple[List[Tuple[float, ac.Cor]], str]] = {}
    for el in raiz.iter():
        nome = el.tag.split("}")[-1]
        if nome not in ("linearGradient", "radialGradient") or not el.get("id"):
            continue
        stops = []
        for st in el:
            if st.tag.split("}")[-1] != "stop":
                continue
            estilo = dict(p.split(":", 1) for p in (st.get("style") or "").split(";") if ":" in p)
            cor = _cor_css(st.get("stop-color") or estilo.get("stop-color", ""))
            off = (st.get("offset") or "0").strip()
            try:
                pos = float(off[:-1]) if off.endswith("%") else float(off) * 100.0
            except ValueError:
                continue
            if cor is not None:
                stops.append((max(0.0, min(100.0, pos)), cor))
        href = el.get("{http://www.w3.org/1999/xlink}href") or el.get("href") or ""
        gradientes[el.get("id")] = (stops, href.lstrip("#"))

    def resolver(gid: str, prof: int = 0) -> List[Tuple[float, ac.Cor]]:
        stops, href = gradientes.get(gid, ([], ""))
        return stops if stops or not href or prof > 10 else resolver(href, prof + 1)

    saida: Dict[int, List[Tuple[float, ac.Cor]]] = {}
    for el in raiz.iter():
        m = re.match(r"url\(#([^)]+)\)", (el.get("fill") or "").strip())
        if m and el.get("id", "").isdigit():
            p = resolver(m.group(1))
            if p:
                saida[int(el.get("id"))] = p
    return saida


# ---------------------------------------------------------------- o plano das cores do SVG (puro)
class Plano:
    """As operações de cor (uma por objeto) e o relatório, como o `preparar_svg` do Corel."""

    def __init__(self, arv: Arvore, paradas: Dict[int, Any], regras_antigas: bool = False,
                 limite: float = ac.LIMITE_MDF_6_PADRAO, magenta_rgb: bool = False, mdf: bool = False,
                 fundo_6: Optional[int] = None):
        """`mdf` (só o 'Trocar base'): contorno que não é de material conhecido vira MDF 3 mm; `fundo_6`: o id da
        peça que vai em MDF 6 mm."""
        self.mdf, self.fundo_6 = mdf, fundo_6
        self.magenta_rgb = magenta_rgb
        self.magenta = cor_rgb(ac.hex_para_rgb(ac.HEX_ADESIVO)) if magenta_rgb else cor_cmyk(MAGENTA_CMYK)
        self.arv, self.paradas = arv, paradas
        self.transparentes, self.ilegiveis = arv.transparentes()
        self.regras_antigas, self.limite = regras_antigas, limite
        self.ops: List[Dict[str, Any]] = []
        self.linhas: List[str] = []
        self.peca_de_op: Dict[int, int] = {}     # id do objeto pintado -> índice da peça de cima
        self.materiais: Dict[str, int] = {}      # hex de material que tem de sair exato no SVG -> quantas vezes
        self.tratadas = self.nao = 0

    def _op(self, peca: int, o: Dict[str, Any], fill: Optional[Dict[str, Any]],
            stroke: Optional[Tuple[float, Dict[str, Any]]], limpo: bool = False) -> None:
        if fill is None and stroke is None:
            return
        self.ops.append({"id": int(o["id"]), "fill": fill,
                         "stroke": dict({"w": stroke[0], "cor": stroke[1]}, **({"limpo": True} if limpo else {}))
                         if stroke else None})
        self.peca_de_op[int(o["id"])] = peca

    def _anotar_material(self, cor: Optional[Dict[str, Any]]) -> None:
        if cor and _modelo(cor.get("v")) == "rgb" and cor.get("hex") in ptm.MAPA_MATERIAIS:
            self.materiais[cor["hex"]] = self.materiais.get(cor["hex"], 0) + 1

    def _cmyk_final(self, o: Dict[str, Any], fill: Optional[Dict[str, Any]], contorno: Optional[Dict[str, Any]],
                    largura: float, mudou_contorno: bool, com_contorno: bool = True
                    ) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[float, Dict[str, Any]]], List[str]]:
        """O último passo de cada peça (como `_cmyk_na_folha`): as cores que ficam, em CMYK (material em RGB)."""
        notas: List[str] = []
        f_final: Optional[Dict[str, Any]] = None
        if fill is not None:
            novo, nota = alvo_svg(fill, self.magenta_rgb)
            f_final = novo or (fill["v"] if fill.get("_novo") else None)
            if nota:
                notas.append("preenchimento: " + nota)
            self._anotar_material(cor_de_v(f_final) if f_final else fill)
        s_final = None
        if com_contorno and contorno is not None:
            novo, nota = alvo_svg(contorno, self.magenta_rgb)
            if novo is not None or mudou_contorno:
                # contorno posto pelo PathDraw: pelo menos LARGURA_CONTORNO_MM; só a cor mudou: a mesma largura
                w = largura if mudou_contorno else (float(o.get("ow") or 0.0) or largura)
                s_final = (w, novo or contorno["v"])
            if nota:
                notas.append("contorno: " + nota)
            self._anotar_material(cor_de_v(s_final[1]) if s_final else contorno)
        return f_final, s_final, notas

    def peca(self, i: int, o: Dict[str, Any], rotulo: str) -> None:
        try:
            t, n = self._tratar(i, o, rotulo)
            self.tratadas += t
            self.nao += n
        except (ErroPeca, ac.ErroAcabamento) as e:
            self.nao += 1
            self.linhas.append("peça %s: caso não tratado (%s)" % (rotulo, e))

    def _tratar(self, i: int, o: Dict[str, Any], rotulo: str) -> Tuple[int, int]:
        reg = self.linhas.append
        largura = max(float(o.get("ow") or 0.0), ac.LARGURA_CONTORNO_MM)
        if o.get("quadro"):
            fill = o.get("fc") if o.get("ft") == "uniform" else None
            f_final, _, notas = self._cmyk_final(o, fill, None, largura, False, com_contorno=False)
            self._op(i, o, f_final, (largura, self.magenta))
            if self.magenta_rgb:
                self._anotar_material(cor_de_v(self.magenta))
            dentro = self._conteudo(i, o.get("filhos") or [], 0)
            if dentro:
                notas.append("%d cor(es) do conteúdo convertida(s) para CMYK" % dentro)
            reg("peça %s: PowerClip, contorno MAGENTA %s (%s) (aparência do conteúdo intacta%s)" % (
                rotulo, "RGB exato" if self.magenta_rgb else "CMYK %d,%d,%d,%d" % MAGENTA_CMYK, ac.HEX_ADESIVO,
                "; " + "; ".join(notas) if notas else ""))
            return 1, 0
        if o.get("tipo") == TIPO_GRUPO:
            t = n = 0
            for k, fid in enumerate(o.get("filhos") or []):
                if int(fid) not in self.arv.objetos:
                    continue
                try:
                    a, b = self._tratar(i, self.arv.obj(fid), "%s > %d" % (rotulo, k + 1))
                except (ErroPeca, ac.ErroAcabamento) as e:
                    a, b = 0, 1
                    reg("peça %s > %d: caso não tratado (%s)" % (rotulo, k + 1, e))
                t, n = t + a, n + b
            return t, n
        if o.get("tipo") == TIPO_BITMAP:
            reg("peça %s: bitmap, cores não mexidas" % rotulo)
            return 1, 0
        notas: List[str] = []
        ft = o.get("ft") or "none"
        fill = o.get("fc") if ft == "uniform" else None
        contorno = o.get("oc") if float(o.get("ow") or 0.0) > 0 else None
        mudou_contorno = False
        transp = int(o["id"]) in self.transparentes
        if int(o["id"]) in self.ilegiveis:
            reg("peça %s: %s" % (rotulo, ac.TEXTO_SEM_TRANSPARENCIA))
        if ft == "fountain":
            p = self.paradas.get(int(o["id"]))
            texto = "preenchimento lido: Fill.Type=fountain, gradiente (por SVG exportado), %d parada(s)" % len(p or [])
            if p:
                media = ac.cor_media_gradiente(p)
                texto += " [%s], média %s" % (" ".join(ac.rgb_para_hex(c) for _, c in p), ac.rgb_para_hex(media))
            reg("peça %s: %s" % (rotulo, texto))
            if not p:
                atual = hex_normalizado(contorno)
                posto = ac.contorno_do_transparente(atual) if transp else None
                if self.mdf and not transp and not material(atual):
                    posto = ac.HEX_MDF_3
                if self.mdf and posto:
                    cor = cor_rgb(ac.hex_para_rgb(posto))
                    self._op(i, o, None, (largura, cor), limpo=True)
                    self._anotar_material(cor_de_v(cor))
                    if transp:
                        reg("peça %s: %s" % (rotulo, ac.TEXTO_TRANSPARENTE))
                raise ErroPeca("gradiente sem cores legíveis: ajuste à mão")
            atual = hex_normalizado(contorno) if contorno else ""
            alvo = ac.contorno_do_gradiente(media, atual, transp)
            if transp and ac.contorno_do_transparente(atual):
                reg("peça %s: %s" % (rotulo, ac.TEXTO_TRANSPARENTE))
            elif transp and ac.aviso_transparente(atual):
                reg("peça %s: %s" % (rotulo, ac.aviso_transparente(atual)))
            if alvo is not None:
                fill = dict(cor_de_v(cor_rgb(media)), _novo=True)
                if alvo != atual:
                    contorno, mudou_contorno = cor_de_v(cor_rgb(ac.hex_para_rgb(alvo))), True
                reg("peça %s: gradiente virou cor chapada %s (média), contorno %s (acrílico/material)" % (
                    rotulo, ac.rgb_para_hex(media), alvo))
                f_final, s_final, n2 = self._cmyk_final(o, fill, contorno, largura, mudou_contorno)
                self._op(i, o, f_final, s_final, limpo=self.mdf)
                reg("peça %s: %s" % (rotulo, "; ".join(n2) if n2 else SEM_MUDANCA_COR))
                return 1, 0
            notas.append("adesivo (contorno magenta): gradiente mantido")
        else:
            reg("peça %s: preenchimento lido: Fill.Type=%s, sem gradiente" % (rotulo, ft))
            if self.regras_antigas and ft == "uniform" and not transp:
                ab = ac.regra_fundo(float(o.get("w") or 0.0), float(o.get("h") or 0.0), "uniforme", self.limite)
                fill = dict(cor_de_v(cor_rgb(ab.preenchimento)), _novo=True)
                contorno, mudou_contorno = cor_de_v(cor_rgb(ab.contorno)), True
                reg("peça %s: [regra antiga] %s" % (rotulo, ab.texto))
                f_final, s_final, n2 = self._cmyk_final(o, fill, contorno, largura, True)
                self._op(i, o, f_final, s_final)
                reg("peça %s: %s" % (rotulo, "; ".join(n2) if n2 else SEM_MUDANCA_COR))
                return 1, 0
        decisao = ac.decidir_svg(False, contorno is not None, ft != "none")
        if decisao["contorno"] is not None and not transp:
            contorno, mudou_contorno = cor_de_v(cor_rgb(decisao["contorno"])), True
            notas.append("sem contorno: contorno BRANCO %s" % ac.HEX_CONTORNO_PADRAO)
        if decisao["preenchimento"] is not None:
            fill = dict(cor_de_v(cor_rgb(decisao["preenchimento"])), _novo=True)
            notas.append("sem preenchimento: preenchimento PRETO %s" % ac.HEX_PREENCHIMENTO_PADRAO)
        if transp:
            atual = hex_normalizado(contorno) if contorno else ""
            alvo = ac.contorno_do_transparente(atual)
            if alvo:
                contorno, mudou_contorno = cor_de_v(cor_rgb(ac.hex_para_rgb(alvo))), True
                notas.append(ac.TEXTO_TRANSPARENTE)
            elif ac.aviso_transparente(atual):
                notas.append(ac.aviso_transparente(atual))
        elif self.mdf:
            atual = hex_normalizado(contorno)
            alvo = (ac.HEX_MDF_6 if int(o["id"]) == self.fundo_6 else
                    ac.HEX_MDF_3 if not material(atual) else atual)
            if alvo != atual:
                contorno, mudou_contorno = cor_de_v(cor_rgb(ac.hex_para_rgb(alvo))), True
                notas.append("contorno %s: %s" % (atual, "fundo em MDF 6 mm" if alvo == ac.HEX_MDF_6 else
                                                  "cor sem material conhecido, vai como MDF 3 mm"))
        reg("peça %s: %s" % (rotulo, "; ".join(notas) if notas else "já tem contorno e preenchimento, cores mantidas"))
        f_final, s_final, n2 = self._cmyk_final(o, fill, contorno, largura, mudou_contorno)
        self._op(i, o, f_final, s_final, limpo=self.mdf)
        reg("peça %s: %s" % (rotulo, "; ".join(n2) if n2 else SEM_MUDANCA_COR))
        return 1, 0

    def _conteudo(self, i: int, ids: Sequence[int], nivel: int) -> int:
        """Conteúdo vetorial do PowerClip: as cores para CMYK (melhor esforço; bitmap e gradiente ficam)."""
        feitas = 0
        for fid in ids:
            if int(fid) not in self.arv.objetos or nivel > 5:
                continue
            d = self.arv.obj(fid)
            if d.get("tipo") == TIPO_GRUPO or d.get("quadro"):
                feitas += self._conteudo(i, d.get("filhos") or [], nivel + 1)
                if not d.get("quadro"):
                    continue
            if d.get("tipo") == TIPO_BITMAP:
                continue
            fill = d.get("fc") if d.get("ft") == "uniform" else None
            contorno = d.get("oc") if float(d.get("ow") or 0.0) > 0 else None
            f_final, s_final, _ = self._cmyk_final(d, fill, contorno, float(d.get("ow") or 0.0), False)
            feitas += (f_final is not None) + (s_final is not None)
            self._op(i, d, f_final, s_final)
        return feitas


# ---------------------------------------------------------------- conferência do SVG exportado
def hex_do_svg(texto: str) -> Dict[str, int]:
    """{hex minúsculo: quantas vezes} das cores de fill/stroke/stop-color do SVG."""
    contagem: Dict[str, int] = {}
    for m in re.finditer(r'(?:fill|stroke|stop-color)\s*[=:]\s*"?\s*(#[0-9a-fA-F]{6})', texto):
        h = m.group(1).lower()
        contagem[h] = contagem.get(h, 0) + 1
    return contagem


def conferir_materiais(texto: str, esperados: Dict[str, int]) -> Tuple[bool, List[str]]:
    """As cores de material gravadas em RGB saem EXATAS no SVG? (ok, linhas do relatório)."""
    achados = hex_do_svg(texto)
    faltam = sorted(h for h in esperados if h not in achados)
    linhas = []
    if esperados:
        linhas.append("SVG exportado: cores de material exatas: %s" % ", ".join(
            "%s (%s)" % (h, (ptm.MAPA_MATERIAIS.get(h) or {}).get("nome_material", "?"))
            for h in sorted(esperados) if h not in faltam) if len(faltam) < len(esperados) else
            "SVG exportado: nenhuma cor de material saiu exata")
    for h in faltam:
        linhas.append("ERRO: a cor de material %s não saiu exata no SVG exportado" % h)
    magentas = sorted(h for h in achados if material_proximo(h, 40) == ac.HEX_ADESIVO)
    if magentas:
        linhas.append("SVG exportado: magenta do adesivo saiu como %s" % ", ".join(magentas))
    return not faltam, linhas


# ---------------------------------------------------------------- as ações
def _nome_arquivo(titulo: str, agora: Optional[datetime.datetime] = None) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(titulo or "")[0]).strip("._") or "desenho"
    return "%s-%s.svg" % (base[:60], (agora or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S"))


def ler(cliente: td.ClienteMcp) -> Arvore:
    with rt.com("MCP ler a página"):
        return Arvore(cliente.script_json(JS_LER))


def criar_base(cliente: td.ClienteMcp, retangulos: List[Dict[str, Any]], nome: str, fundo: Cmyk) -> List[int]:
    with rt.com("MCP criar a base %d" % len(retangulos)):
        r = cliente.script_json(_js(JS_BASE, dados=dados_da_base(retangulos, nome, fundo)))
    return [int(i) for i in r.get("ids") or []]


def criar_base_agora(cliente: td.ClienteMcp, nome: str, valores: Any) -> Tuple[List[str], Arvore]:
    """'Criar base agora' (a regra do Corel: preenchimento preto, não cria se já houver base). ValueError com o
    motivo. Um run_script de leitura e um de criação (= um Ctrl+Z)."""
    with rt.etapa("base: ler a página"):
        arv = ler(cliente)
    if tem_base(arv):
        raise ValueError(MSG_JA_TEM_BASE)
    trofeu = caixa_do_trofeu(arv)
    if trofeu is None:
        raise ValueError("não há peça com material na página")
    retangulos = bases.calcular(trofeu, valores)
    with rt.etapa("base: criar os retângulos"):
        criar_base(cliente, retangulos, nome, rgb_para_cmyk(bases.COR_FUNDO_PADRAO))
    with rt.etapa("base: reler para a conferência"):
        arv = ler(cliente)
    return linhas_base(nome, retangulos), arv


def medir_base(cliente: td.ClienteMcp) -> Dict[str, Any]:
    """Os valores da predefinição medidos da base selecionada (só lê). ValueError com a explicação."""
    arv = ler(cliente)
    retangulos = []
    for o in arv.folhas_da_selecao():
        cor = cor_contorno(o)
        if o.get("tipo") == TIPO_BITMAP or material(cor).get("tipo") != "BASE":
            raise ValueError("selecione só a base (1 ou 2 retângulos com contorno de cor de base)")
        retangulos.append({"cor": cor, "caixa": caixa(o)})
    trofeu = caixa_do_trofeu(arv, sem_base=True, usar_selecao=False)
    if trofeu is None:
        raise ValueError("não achei o troféu (peças com material) na página")
    return bases.medir(trofeu, retangulos)


def _exportar(cliente: td.ClienteMcp, caminho: str, indice_pagina: int) -> str:
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    cliente.ferramenta("export", path=caminho, page_index=int(indice_pagina))
    with open(caminho, "r", encoding="utf-8") as f:
        return f.read()


def ler_paradas(cliente: td.ClienteMcp, indice_pagina: int) -> Dict[int, Any]:
    """As paradas dos gradientes da página (só o SVG exportado as mostra; o arquivo temporário é apagado)."""
    tmp = os.path.join(tempfile.mkdtemp(prefix="pathdraw-grad-"), "paradas.svg")
    try:
        with rt.com("MCP export (paradas)"):
            return paradas_do_svg(_exportar(cliente, tmp, indice_pagina))
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
        try:
            os.rmdir(os.path.dirname(tmp))
        except OSError:
            pass


def _abrir_para_pronto(cliente: td.ClienteMcp, arv: Arvore, linhas: List[str]) -> Arvore:
    """A cópia do 'Trocar base' antes do adesivo: abre os grupos com PowerClip dentro e faz a limpeza do catálogo
    (texto em curvas, objetos invisíveis e linhas soltas fora). Devolve a página relida."""
    def tem_quadro(i: int) -> bool:
        o = arv.objetos.get(int(i)) or {}
        return bool(o.get("quadro")) or (o.get("tipo") == TIPO_GRUPO and any(tem_quadro(f) for f in o["filhos"]))

    for _ in range(10):
        grupos = [i for i in arv.topo if arv.visivel(i) and arv.obj(i).get("tipo") == TIPO_GRUPO and tem_quadro(i)]
        if not grupos:
            break
        with rt.com("MCP desagrupar"):
            cliente.script_json(_js(JS_DESAGRUPAR, ids=grupos))
        linhas.append("Grupo com PowerClip dentro: %d desagrupado(s) na cópia" % len(grupos))
        arv = ler(cliente)
    import tracedraw_catalogo as tcat
    tcat._limpeza(cliente, arv, linhas)
    return ler(cliente)


def _tela(o: Dict[str, Any]) -> str:
    """O hex do contorno como está no layout ('' = sem contorno)."""
    return str((o.get("oc") or {}).get("hex") or "").lower() if float(o.get("ow") or 0.0) > 0 else ""


def _descrever(o: Dict[str, Any], n: int) -> str:
    return "%s, %.0f x %.0f mm (contorno %s)" % (o.get("nome") or "peça %d" % n, float(o.get("w") or 0.0),
                                                 float(o.get("h") or 0.0), _tela(o) or "nenhum")


def sem_material_no_layout(arv: Arvore, formas: Sequence[int], fundo_6: Optional[int] = None
                           ) -> Tuple[List[str], List[str]]:
    """(peças cujo contorno não diz o material e que por isso vão como MDF 3 mm, imagens soltas a conferir). Gradiente
    (acrílico) e adesivo têm regra própria; o fundo que vai em 6 mm (`fundo_6`) tem linha própria."""
    para_mdf, imagens = [], []
    transparentes = arv.transparentes()[0]            # essas vão como acrílico transparente, não como MDF
    for n, o in enumerate(arv.folhas(formas), start=1):
        if o.get("tipo") == TIPO_BITMAP and not o.get("quadro"):
            imagens.append(_descrever(o, n))
        elif not (o.get("quadro") or o.get("ft") == "fountain" or int(o["id"]) == fundo_6
                  or int(o["id"]) in transparentes
                  or _tela(o) in ptm.MAPA_MATERIAIS):
            # outra cor que a tolerância do CMYK reconhece (acrílico, base...) segue com o material dela
            if (material(cor_contorno(o)) or {"nome_material": "MDF_3mm"})["nome_material"] == "MDF_3mm":
                para_mdf.append(_descrever(o, n))
    return para_mdf, imagens


def decidir_fundo(arv: Arvore, formas: Sequence[int], altura: float) -> Tuple[Optional[int], List[str]]:
    """(id da peça de fundo que vai em MDF 6 mm ou None, linhas do relatório). `altura`: a do troféu sem a base."""
    folhas = arv.folhas(formas)
    base = {int(o["id"]) for o in folhas if material(cor_contorno(o)).get("tipo") == "BASE"}
    linhas = ["Altura do troféu sem a base: %.3f mm (acima de %.0f mm o fundo é MDF 6 mm)" % (
        altura, tb.ALTURA_FUNDO_6_MM)]
    if not tb.fundo_de_6(altura):
        return None, linhas + ["Fundo: não passa de %.0f mm, nenhuma peça foi para MDF 6 mm" % tb.ALTURA_FUNDO_6_MM]
    fundo = tb.peca_de_fundo(formas, arv.objetos, base)
    if fundo is None:
        return None, linhas + ["ATENÇÃO: não achei a peça de fundo para pôr em MDF 6 mm: ajuste à mão"]
    o = arv.obj(fundo)
    nome = _descrever(o, next((n for n, f in enumerate(folhas, start=1) if int(f["id"]) == fundo), 0))
    mat = material(cor_contorno(o))
    if fundo in arv.transparentes()[0]:
        return None, linhas + ["ATENÇÃO: o fundo, %s, é transparente e não foi para MDF 6 mm (%s): confira" % (
            nome, "acrílico transparente " + ac.HEX_ACRILICO_TRANSPARENTE
            if ac.contorno_do_transparente(cor_contorno(o)) else "fica com o material dele")]
    if mat and mat.get("tipo") != "MDF":
        return None, linhas + ["ATENÇÃO: o fundo, %s, já é %s e não foi trocado para MDF 6 mm: confira" % (
            nome, mat["nome_material"])]
    if o.get("ft") == "fountain":
        return None, linhas + ["ATENÇÃO: o fundo, %s, tem gradiente (acrílico) e não foi trocado para MDF 6 mm: confira"
                               % nome]
    return fundo, linhas + ["Fundo em MDF 6 mm: " + nome]


def preparar_svg(cliente: td.ClienteMcp, pagina_inteira: bool = False, criar_base_op: bool = False,
                 base: Any = None, regras_antigas: bool = False, limite: float = ac.LIMITE_MDF_6_PADRAO,
                 pasta_saida: str = "", nome_pagina: str = NOME_PAGINA_SVG, adesivo_no_svg: bool = False,
                 dpi: int = ac.DPI_PADRAO, modo_cor: str = "auto",
                 cancelar: Optional[Callable[[], bool]] = None, pronto: bool = False,
                 altura: float = 0.0, placa: Sequence[Tuple[float, float, float, float]] = ()) -> Dict[str, Any]:
    """O botão SVG no TraceDraw. `pronto` (só o 'Trocar base'): abre os grupos com PowerClip, faz a limpeza do
    catálogo, grava o contorno do adesivo em #ec268f exato, põe em MDF 3 mm a peça sem material conhecido e em MDF 6 mm
    o fundo do troféu alto (`altura` = a do troféu sem a base) e devolve também 'duvidas' (peças que foram para 3 mm),
    'imagens_soltas', 'fundo' (linhas), 'falhas_adesivo' e 'pagina'; `placa` = as caixas do que foi para a frente da base
    nova (tracedraw_plaquinha tira a plaquinha de dentro do corpo; 'plaquinha' = linhas). `cancelar()` (opcional): só entre as etapas (cópia, adesivo, gradientes, base,
    cores); levanta nesting.contorno.Cancelado com `.passos` = quantos run_script (um undo cada) já mudaram o
    desenho. Depois de pintar as cores já não cancela (exportar é a última etapa). Sem `cancelar` nada muda. Devolve {'ok', 'tratadas', 'nao_tratadas', 'linhas', 'avisos', 'arquivo',
    'copiadas', 'origem', 'base_criada', 'aviso_base', 'cores_exatas', 'resumo_adesivo'}. Cada etapa = um
    run_script (= um Ctrl+Z). `adesivo_no_svg`: 'Transformar em adesivo' (tracedraw_adesivo) logo depois da
    cópia, antes da base e das cores, como no Corel."""
    saida: Dict[str, Any] = {"ok": False, "tratadas": 0, "nao_tratadas": 0, "linhas": [], "avisos": [],
                             "arquivo": "", "copiadas": 0, "origem": "", "base_criada": False, "aviso_base": "",
                             "cores_exatas": None, "resumo_adesivo": ""}
    with rt.etapa("SVG: copiar para página nova"):
        with rt.com("MCP copiar para página nova"):
            r = cliente.script_json(_js(JS_COPIAR, params={"pagina_inteira": bool(pagina_inteira),
                                                           "nome": nome_pagina}))
    saida["copiadas"], saida["origem"] = int(r.get("copiadas") or 0), str(r.get("origem") or "")
    if r.get("travadas"):
        saida["avisos"].append("%d forma(s) em camada travada foram ignoradas." % int(r["travadas"]))
    if not saida["copiadas"]:
        return saida
    rt.nota("%d objeto(s) copiado(s)" % saida["copiadas"])
    arv = Arvore(r["arvore"])
    formas = [int(i) for i in r.get("copias") or []]
    indice = int(arv.pagina.get("indice") or 1) - 1
    pasta_saida = pasta_saida or os.path.join(os.path.dirname(os.path.abspath(__file__)), PASTA_SAIDA)

    if pronto:
        with rt.etapa("SVG: abrir grupos e limpar"):
            arv = _abrir_para_pronto(cliente, arv, saida["linhas"])
            formas = [i for i in arv.topo if arv.visivel(i)]
        saida["pagina"] = indice
    passos = 1                         # a cópia já é 1 passo de desfazer (um run_script)
    checar_cancelamento(cancelar, passos)
    if adesivo_no_svg:
        import tracedraw_adesivo as tad
        with rt.etapa("SVG: transformar em adesivo", total=len(formas)):
            try:
                ra = tad.adesivo_para_svg(cliente, arv, formas, dpi, modo_cor, cancelar=cancelar)
            except Cancelado as c:
                c.passos += passos         # a própria etapa não mudou nada; sobra só o que veio antes (a cópia)
                raise
            formas = list(ra["formas"])
            mudancas = bool(ra["feitos"]) + bool(ra.get("apagados"))      # cada uma é um run_script
            if mudancas:
                passos += mudancas
                with rt.etapa("adesivo-svg: reler a página"):
                    arv = ler(cliente)
        saida["linhas"] += ra["linhas"]
        saida["avisos"] += [x for x in ra["linhas"] if x.startswith("ATENÇÃO: PowerClip sem tamanho")]
        if pronto:
            saida["falhas_adesivo"], saida["adesivos"] = ra["falhas"], ra["powerclips"]
            saida["adesivos_ruins"] = ra["ruins"]
        saida["resumo_adesivo"] = ra["resumo"]
        checar_cancelamento(cancelar, passos)

    paradas: Dict[int, Any] = {}
    if arv.tem_gradiente(formas):
        checar_cancelamento(cancelar, passos)
        with rt.etapa("SVG: ler paradas dos gradientes"):
            try:
                paradas = ler_paradas(cliente, indice)
            except (td.ErroTraceDraw, OSError, ET.ParseError) as e:
                saida["avisos"].append("Não deu para ler as cores dos gradientes (%s)." % e)

    if criar_base_op:
        checar_cancelamento(cancelar, passos)
        with rt.etapa("SVG: criar a base"):
            with rt.etapa("base: ver se já existe base"):
                ja_tem = tem_base(arv)
            criar, aviso = bases.decidir_base_na_conversao(ja_tem, base)
            if criar:
                nome, valores = base
                with rt.etapa("base: caixa do troféu"):
                    trofeu = caixa_do_trofeu(arv)
                if trofeu is None:
                    aviso = "Base não criada: não achei peça com material nem objeto selecionado."
                else:
                    try:
                        retangulos = bases.calcular(trofeu, valores)
                        with rt.etapa("base: cor do fundo", total=len(formas)):
                            cor, descricao = cor_do_fundo(arv, formas, paradas)
                        fundo = fundo_cmyk(cor)
                        with rt.etapa("base: criar os retângulos"):
                            criar_base(cliente, retangulos, nome, fundo)
                        saida["base_criada"] = True
                        saida["linhas"] += linhas_base(nome, retangulos) + [
                            "Base: preenchimento = %s; gravado em CMYK %d,%d,%d,%d; contornos de material em RGB "
                            "exato (no TraceDraw)" % ((descricao,) + tuple(fundo))]
                        for r_ in retangulos:
                            saida.setdefault("_mat_base", []).append(r_["cor"])
                    except (ValueError, td.ErroTraceDraw) as e:
                        aviso = "ERRO: não criei a base (%s)" % e
            saida["aviso_base"] = aviso
            if aviso:
                saida["linhas"].append(aviso)

    checar_cancelamento(cancelar, passos + (1 if saida["base_criada"] else 0))
    with rt.etapa("cores do SVG + conversão CMYK", total=len(formas)):
        fundo_6 = None
        if pronto:
            fundo_6, saida["fundo"] = decidir_fundo(arv, formas, altura)
            saida["duvidas"], saida["imagens_soltas"] = sem_material_no_layout(arv, formas, fundo_6)
        plano = Plano(arv, paradas, regras_antigas, limite, magenta_rgb=pronto, mdf=pronto, fundo_6=fundo_6)
        for k, fid in enumerate(formas):
            rt.item(k + 1, len(formas), "convertendo cor")
            o = arv.obj(fid)
            plano.peca(k, o, ac.nome_peca(o.get("nome") or "", k))
        if plano.ops:
            with rt.com("MCP pintar %d" % len(plano.ops)):
                rp = cliente.script_json(_js(JS_PINTAR, ops=plano.ops))
            ruins = sorted({plano.peca_de_op.get(int(i), -1) for i in (rp.get("erros") or {})})
            for k in ruins:
                if k >= 0:
                    plano.tratadas, plano.nao = max(0, plano.tratadas - 1), plano.nao + 1
                    plano.linhas.append("peça %d: caso não tratado (o TraceDraw recusou a cor)" % (k + 1))
    saida["linhas"] += plano.linhas
    saida["tratadas"], saida["nao_tratadas"] = plano.tratadas, plano.nao
    esperados = dict(plano.materiais)
    for h in saida.pop("_mat_base", []):
        esperados[h] = esperados.get(h, 0) + 1

    if pronto and placa:
        import tracedraw_plaquinha
        with rt.etapa("SVG: plaquinha na base"):
            saida["plaquinha"] = tracedraw_plaquinha.colocar(cliente, placa)

    with rt.etapa("SVG: exportar"):
        caminho = os.path.join(pasta_saida, _nome_arquivo(str(arv.dados.get("documento") or "")))
        try:
            with rt.com("MCP export SVG"):
                texto = _exportar(cliente, caminho, indice)
            saida["arquivo"] = caminho
            ok, linhas = conferir_materiais(texto, esperados)
            saida["cores_exatas"] = ok
            saida["linhas"] += ["SVG exportado em %s" % caminho] + linhas
            # só a seleção pode deixar adesivo para trás (o 'pronto' copia tudo e confere na sua etapa)
            if not (pronto or pagina_inteira):
                faltam = avisos_de_adesivos(cliente, None, texto)
                saida["avisos"] += faltam
                saida["linhas"] += ["ATENÇÃO: " + x for x in faltam]
        except (td.ErroTraceDraw, OSError) as e:
            saida["avisos"].append("O SVG não foi exportado (%s)." % e)
    saida["ok"] = plano.tratadas > 0
    return saida
