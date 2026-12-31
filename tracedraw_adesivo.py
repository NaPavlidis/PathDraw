"""ADESIVO no TraceDraw (pelo MCP), com as MESMAS regras do Corel (`corel_acabamento`).

ADESIVOS: os objetos são agrupados em PILHAS só pelas caixas (`nesting.acabamento.agrupar_pilhas`); cada pilha
INTEIRA (a base, que é o objeto de baixo, mais letras e o que estiver por cima) vira UM bitmap no dpi escolhido,
dentro de um quadro de recorte (o PowerClip do TraceDraw) com o formato da base. O contorno da base continua o
original (o magenta só entra no SVG). 'Transformar em adesivo' (botão SVG, na cópia): todo PowerClip segue a mesma
regra; o que está POR CIMA e TODO dentro do contorno dele entra; o que passa para fora, mesmo que só uma parte,
fica à parte como peça própria.

O TraceDraw não converte em bitmap com dpi por script; o contorno, por pilha:
    molde+PNG  UM run_script cria, para cada pilha, um quadro de recorte retangular com a caixa EXATA da base
               (sem contorno nem preenchimento) e cópias da pilha dentro (a cópia da base sem contorno; sem
               preenchimento, ganha branco, como no Corel), seleciona o molde e grava o PNG no dpi pedido ALI
               MESMO (`__call('export', {selection, dpi})`: o documento do script). Na janela real, o export pela
               ferramenta MCP (seleção da janela, documento só da seleção) deu PNG só com a base branca e o
               ADESIVOS saiu com retângulos brancos (2026-12-17); a ferramenta ficou só como reserva.
    conferir   cada PNG é lido aqui (`nesting.png_conteudo`, Python puro e rápido): tamanho = base no dpi, algum
               pixel visível e, se a pilha tem objetos por cima, algum pixel de cor diferente da base (as letras
               apareceram). Ruim: refeito pela ferramenta `export` e conferido de novo; ainda ruim = a pilha não
               é montada (os originais ficam) e o relatório diz o porquê.
    desfazer   a ferramenta `undo` tira os moldes (conferido: a página volta a ter só o que tinha; se não, os
               objetos novos são apagados e há um aviso)
    montar     UM run_script (= um Ctrl+Z): ImportBitmap de cada PNG, SetSize/SetPosition na caixa da base,
               conferida a 0,1 mm; o bitmap entra no quadro da PRÓPRIA base (mantém a ordem de empilhamento; o
               TraceDraw não tem OrderFrontOf), contorno e preenchimento originais regravados, conteúdo antigo e
               os outros objetos da pilha apagados. Pilha com erro: o que ela criou sai e os originais ficam.
    conferir   `JS_CONFERIR` (só leitura): cada base é PowerClip com UM bitmap na caixa dela e os objetos da
               pilha sumiram. Se alguma não bate, `undo` da montagem inteira (o desenho volta ao original,
               conferido pelos ids) e mensagem 'ADESIVOS NÃO APLICADO'.

Dentro/fora do contorno (só no SVG): triagem pela caixa antes (fora da caixa = fora; recipiente retangular com a
caixa cabendo = dentro, sem ler a forma), depois a forma (`PathData`, um run_script para todos os candidatos)
com o shapely, se estiver instalado, ou a lógica pura de `nesting.acabamento`. O TraceDraw não tem
soldar/interseção/aparar: a geometria é feita aqui, só para o teste.

Limites: o bitmap sai em RGB (PNG; o TraceDraw não faz bitmap CMYK); símbolos e efeitos entram como são vistos
(o PNG é o desenho renderizado, então não precisam ser revertidos).
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import motor_tracedraw as td
import registro_tempo as rt
import tracedraw_acabamento as tda
from nesting import acabamento as ac
from nesting import png_conteudo as pngc
from nesting.contorno import checar_cancelamento
from nesting.geometria import ponto_dentro

Log = Callable[[str], None]
Caixa = ac.Caixa

TOLERANCIA_ALINHAMENTO_MM = 0.1     # caixa do bitmap x caixa da base (o pedido: conferir ao 0,1 mm)
NOME_MOLDE = "PathDraw molde (temporário)"
LIMIAR_LEITURA_EM_DUAS_ETAPAS = 6   # a partir de quantos objetos candidatos vale ler os PowerClips antes dos objetos
LEITURA_LONGA_S = 5.0               # leitura de curvas/nós acima disso é marcada no log (com as formas lidas)
TIPO_SIMBOLO = "Symbol"            # instância de símbolo (o `Type` do TraceDraw)
JANELA_ANTES_MM = 100.0            # medição de símbolo: a janela começa tanto antes do canto lido...
JANELA_MEDIR_MM = 600.0            # ...e tem este lado (o desenho que passar dela = erro, não montagem errada)
DPI_GROSSO = 10.0                  # 1ª passada (acha o desenho)
DPI_FINO = 254.0                   # 2ª passada (0,1 mm por pixel), limitada a PX_MAX_FINO pixels no lado maior
PX_MAX_FINO = 1500.0
MARGEM_FINA_MM = 3.0

# os mesmos motivos do Corel (corel_acabamento), para o relatório sair igual
MOTIVO_FORA = "passa para fora do contorno do adesivo (mesmo que só uma parte)"
MOTIVO_BAIXO = "está por baixo do PowerClip (só entra o que está por cima)"
MOTIVO_TRAVADO = "está travado ou em camada travada"
MOTIVO_FALHA = "a montagem do adesivo falhou (o PowerClip ficou como era)"


# ---------------------------------------------------------------- geometria (Python puro)
try:   # opcional (o launcher instala; sem ele, a lógica pura de nesting.acabamento)
    from shapely.geometry import LineString, Polygon            # type: ignore
    from shapely.ops import unary_union                          # type: ignore
    TEM_SHAPELY = True
except Exception:                                                # pragma: no cover - depende da instalação
    TEM_SHAPELY = False


def aneis_do_caminho(d: str) -> List[List[Tuple[float, float]]]:
    """Os anéis (subcaminhos achatados, y para cima) do PathData; os de menos de 2 pontos saem."""
    saida = []
    for pontos, _fechado in td.subcaminhos_svg(d or ""):
        p = list(pontos)
        if len(p) > 1 and p[0] == p[-1]:
            p = p[:-1]
        if len(p) >= 2:
            saida.append(p)
    return saida


def _area(anel: Sequence[Tuple[float, float]]) -> float:
    n = len(anel)
    return abs(sum(anel[i][0] * anel[(i + 1) % n][1] - anel[(i + 1) % n][0] * anel[i][1] for i in range(n))) / 2.0


def poligonos_de_aneis(aneis: Sequence[Sequence[Tuple[float, float]]]) -> List[Tuple[List, List]]:
    """[(externo, [furos])] pela regra par-ímpar: um anel dentro de um número ímpar de outros é furo do menor que
    o contém; par = contorno externo (ilha dentro de furo inclusive)."""
    fechados = [list(a) for a in aneis if len(a) >= 3 and _area(a) > 1e-9]
    pontos = [_ponto_de_teste(a) for a in fechados]
    contem = [[j for j in range(len(fechados)) if j != i and ponto_dentro(pontos[i], fechados[j])]
              for i in range(len(fechados))]
    externos: Dict[int, List] = {}
    for i, pais in enumerate(contem):
        if len(pais) % 2 == 0:
            externos[i] = []
    for i, pais in enumerate(contem):
        if len(pais) % 2 == 1:
            candidatos = [j for j in pais if j in externos]
            if candidatos:
                externos[min(candidatos, key=lambda j: _area(fechados[j]))].append(fechados[i])
    return [(fechados[i], furos) for i, furos in sorted(externos.items())]


def _ponto_de_teste(anel: Sequence[Tuple[float, float]]) -> Tuple[float, float]:
    """Um ponto logo dentro do anel (meio de um lado, deslocado para dentro), para o teste par-ímpar."""
    n = len(anel)
    for i in range(n):
        (x1, y1), (x2, y2) = anel[i], anel[(i + 1) % n]
        comp = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if comp < 1e-6:
            continue
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        nx, ny = -(y2 - y1) / comp, (x2 - x1) / comp
        eps = min(1e-3, comp / 10.0)
        for s in (1.0, -1.0):
            p = (mx + s * nx * eps, my + s * ny * eps)
            if ponto_dentro(p, anel):
                return p
    return anel[0]


def _dentro_shapely(aneis_obj: Sequence, poligonos_rec: Sequence, tol: float) -> bool:
    area = unary_union([Polygon(ext, furos) for ext, furos in poligonos_rec]).buffer(tol)
    for a in aneis_obj:
        g = LineString(list(a) + [a[0]]) if len(a) >= 3 else LineString(a)
        if not area.covers(g):
            return False
    return True


def dentro_do_adesivo(caixa_obj: Caixa, caixa_rec: Caixa, aneis_obj: Sequence, poligonos_rec: Sequence,
                      tol: float = ac.TOLERANCIA_DENTRO_MM, usar_shapely: Optional[bool] = None) -> Tuple[bool, str]:
    """A regra do Corel (`ac.objeto_dentro_do_adesivo`): pela caixa primeiro, sem forma legível só a caixa; com
    forma, todo o contorno do objeto dentro do recipiente (folga `tol`; furos = fora). Com o shapely (se houver)
    o mesmo teste é exato nos lados (não só nas amostras)."""
    if usar_shapely is None:
        usar_shapely = TEM_SHAPELY
    if not usar_shapely or not aneis_obj or not poligonos_rec:
        return ac.objeto_dentro_do_adesivo(caixa_obj, caixa_rec, aneis_obj, poligonos_rec, tol)
    if (caixa_obj[0] < caixa_rec[0] - tol or caixa_obj[2] > caixa_rec[2] + tol
            or caixa_obj[1] > caixa_rec[1] + tol or caixa_obj[3] < caixa_rec[3] - tol):
        return False, "passa do retângulo do adesivo"
    try:
        ok = _dentro_shapely(aneis_obj, poligonos_rec, tol)
    except Exception:            # geometria que o shapely recusa: a lógica pura
        return ac.objeto_dentro_do_adesivo(caixa_obj, caixa_rec, aneis_obj, poligonos_rec, tol)
    return (True, "dentro do contorno") if ok else (False, "passa do contorno do adesivo")


def uniao_em_caminho(caminhos: Sequence[str]) -> str:
    """O 'soldar' do Corel para a base em GRUPO: a união dos contornos das partes, como caminho SVG (y para cima,
    o mesmo sistema do PathData). Precisa do shapely (ValueError sem ele ou sem forma legível)."""
    if not TEM_SHAPELY:
        raise ValueError("a base é um grupo e soldar as partes precisa do shapely (reinstale pelo launcher)")
    partes = []
    for d in caminhos:
        for ext, furos in poligonos_de_aneis(aneis_do_caminho(d)):
            partes.append(Polygon(ext, furos).buffer(0))
    if not partes:
        raise ValueError("a base é um grupo sem forma legível")
    uniao = unary_union(partes)
    polis = list(getattr(uniao, "geoms", [uniao]))
    texto = []
    for p in polis:
        for anel in [p.exterior] + list(p.interiors):
            pts = list(anel.coords)[:-1]
            if len(pts) >= 3:
                texto.append("M%s Z" % " L".join("%.4f,%.4f" % (x, y) for x, y in pts))
    if not texto:
        raise ValueError("a união das partes da base ficou vazia")
    return " ".join(texto)


def alinhado(a: Caixa, b: Caixa, tol: float = TOLERANCIA_ALINHAMENTO_MM) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def descrever(o: Dict[str, Any]) -> str:
    esq, topo, dir_, base = tda.caixa(o)
    nome = (o.get("nome") or "").strip()
    return "%s%s %.1fx%.1f mm em (%.1f; %.1f)" % (o.get("tipo") or "?", " '%s'" % nome if nome else "",
                                                 dir_ - esq, topo - base, esq, base)


# ---------------------------------------------------------------- os scripts
# Os moldes: um quadro retangular com a caixa da base e cópias da pilha dentro (da base ao topo).
JS_MOLDES = r"""
const P = %(pilhas)s;
const DPI = %(dpi)s;
const saida = [];
P.forEach(p => {
  let m = null;
  try {
    m = new Layer(p.camada).CreateClipFrame(p.x, p.y, p.w, p.h);
    m.Name = P_NOME;
    m.Outline.SetNoOutline(); m.Fill.ApplyNoFill();
    p.ids.forEach((id, k) => {
      const c = new Shape(id).Duplicate(0, 0);
      if (k === 0 && !p.simbolo) {
        try { c.Outline.SetNoOutline(); } catch (e) {}
        if (p.grupo) { try { c.Children.forEach(ch => { try { ch.Outline.SetNoOutline(); } catch (e) {} }); } catch (e) {} }
        if (p.branco) { try { c.Fill.ApplyUniformFill(Color.RGB(255, 255, 255)); } catch (e) {} }
      }
      c.PlaceInsideFrame(m, false);
    });
    const b = m.Bounds;
    const r = {molde: m.id, x: b.left, y: b.bottom, w: b.width, h: b.height, png: null};
    // o PNG sai AQUI, no documento do próprio script (o export da ferramenta MCP usa a seleção da janela e um
    // documento de seleção sem o contexto do desenho: na janela real saiu em branco)
    try { m.CreateSelection(); __call('export', {path: p.png, format: 'png', selection: true, dpi: DPI}); r.png = p.png; }
    catch (e) { r.erro_export = String(e); }
    saida.push(r);
  } catch (e) { saida.push({molde: m ? m.id : null, erro: String(e)}); }
});
print(JSON.stringify(saida));
""".replace("P_NOME", json.dumps(NOME_MOLDE))

# A medição de instâncias de símbolo: o script lê dela só a caixa de reserva (10 x 10 mm), mas o TraceDraw a
# desenha do tamanho do símbolo. Uma cópia dentro de um quadro de recorte (sem contorno/preenchimento) é
# exportada como PNG; a caixa dos pixels visíveis é o desenho de verdade. Os quadros somem pelo `undo`.
JS_MEDIR = r"""
const M = %(itens)s;
const saida = [];
M.forEach(it => {
  let q = null;
  try {
    q = new Layer(it.camada).CreateClipFrame(it.x, it.y, it.w, it.h);
    q.Name = P_NOME;
    q.Outline.SetNoOutline(); q.Fill.ApplyUniformFill(Color.RGB(it.fundo, it.fundo, it.fundo));
    new Shape(it.id).Duplicate(0, 0).PlaceInsideFrame(q, false);
    q.CreateSelection();
    __call('export', {path: it.png, format: 'png', selection: true, dpi: it.dpi});
    saida.push({id: it.id, quadro: q.id, png: it.png});
  } catch (e) { saida.push({id: it.id, quadro: q ? q.id : null, erro: String(e)}); }
});
print(JSON.stringify(saida));
""".replace("P_NOME", json.dumps(NOME_MOLDE))

JS_SELECIONAR = r"""
new Shape(%(id)s).CreateSelection();
print(JSON.stringify(ActiveDocument.Selection.ids));
"""

JS_IDS = r"""
const ids = [];
ActivePage.Layers.forEach(l => l.Shapes.ids.forEach(i => ids.push(i)));
print(JSON.stringify(ids));
"""

# tudo o que está na página e dentro dos grupos: [id, grupo em que está (0 = nível mais alto)]
JS_ESTRUTURA = r"""
const e = [];
function ver(i, pai, prof) {
  e.push([i, pai]);
  const s = new Shape(i);
  if (prof < 20 && s.Type === 'Group') s.Children.map(c => c.id).forEach(f => ver(f, i, prof + 1));
}
ActivePage.Layers.forEach(l => l.Shapes.ids.forEach(i => ver(i, 0, 0)));
print(JSON.stringify(e));
"""

# O grupo desloca, gira, escala ou espelha o que tem dentro? O script só dá as medidas de DENTRO do grupo; então abre uma
# CÓPIA dele e compara o contorno de cada PowerClip com o do original. As cópias somem pelo `undo`.
JS_GRUPOS = r"""
const G = %(ids)s;
const T = %(tol)s;
function quadros(i, r) { const s = new Shape(i);
  if (s.Type === 'Group') s.Children.map(c => c.id).forEach(f => quadros(f, r)); else if (s.IsClipFrame) r.push(i); return r; }
function abrir(i) { const s = new Shape(i); if (s.Type !== 'Group') return;
  const f = s.Children.map(c => c.id); s.Ungroup(); f.forEach(abrir); }
function nums(i) { return (new Shape(i).PathData.match(/-?\d+(\.\d+)?(e-?\d+)?/gi) || []).map(Number); }
const saida = [];
G.forEach(g => {
  let d = null;
  try {
    d = new Shape(g).Duplicate(0, 0);
    const a = quadros(g, []), b = quadros(d.id, []);
    abrir(d.id);
    const igual = a.length === b.length && a.every((i, k) => { const p = nums(i), q = nums(b[k]);
      return p.length === q.length && p.every((v, n) => Math.abs(v - q[n]) <= T); });
    saida.push({id: g, copia: d.id, muda: !igual});
  } catch (e) { saida.push({id: g, copia: d ? d.id : null, muda: true, erro: String(e)}); }
});
print(JSON.stringify(saida));
"""

# a contagem da conferência: quantos objetos de nível mais alto e quantas instâncias de símbolo a página tem
JS_CONTAR = r"""
let n = 0, simbolos = 0;
ActivePage.Layers.forEach(l => l.Shapes.ids.forEach(i => {
  n++; try { if (new Shape(i).Type === 'Symbol') simbolos++; } catch (e) {}
}));
print(JSON.stringify({n: n, simbolos: simbolos}));
"""

DEGENERADO_MM = 0.5                  # PowerClip com uma medida abaixo disso não é peça: não dá para montar bitmap


def powerclips_sem_tamanho(arv: tda.Arvore, ids: Sequence[int]) -> List[int]:
    return [i for i in ids if arv.obj(i).get("quadro")
            and min(float(arv.obj(i).get("w") or 0), float(arv.obj(i).get("h") or 0)) < DEGENERADO_MM]


def aviso_sem_tamanho(arv: tda.Arvore, i: int, feito: str) -> str:
    o = arv.obj(i)
    medidas = tuple(("%.1f" % float(o.get(k) or 0)).replace(".", ",") for k in ("w", "h"))
    return "ATENÇÃO: PowerClip sem tamanho (%s x %s mm) %s: confira se não faz falta" % (medidas + (feito,))


JS_APAGAR = r"""
const A = %(ids)s;
let n = 0;
A.forEach(i => { try { new Shape(i).Delete(); n++; } catch (e) {} });
print(JSON.stringify({apagados: n}));
"""

JS_CAMINHOS = r"""
const A = %(ids)s;
const out = {};
A.forEach(i => { try { out[i] = new Shape(i).PathData; } catch (e) { out[i] = null; } });
print(JSON.stringify(out));
"""

# A montagem: o bitmap na caixa da base, dentro do quadro da própria base. Tudo num run_script (um Ctrl+Z).
JS_MONTAR = r"""
const D = %(dados)s;
const T = D.tol, TP = D.tol_pos;
const res = [], novos = [];
function perto(b, p, t) { return Math.abs(b.left - p.x) <= t && Math.abs(b.bottom - p.y) <= t &&
                                  Math.abs(b.width - p.w) <= t && Math.abs(b.height - p.h) <= t; }
D.pilhas.forEach(p => {
  let bmp = null, colocado = false, etapa = 'importando o PNG', criado = null, grupo = null;
  try {
    let base = new Shape(p.base);
    if (p.d) {          // base em grupo: o recipiente é a união das partes (o 'soldar' do Corel)
      etapa = 'soldando as partes da base';
      grupo = base;
      base = criado = new Layer(p.camada).CreatePath(p.d);
      if (p.estilo.ow > 0 && p.estilo.oc) base.Outline.SetProperties(p.estilo.ow, new Color(p.estilo.oc));
      else base.Outline.SetNoOutline();
      if (p.estilo.fc) base.Fill.ApplyUniformFill(new Color(p.estilo.fc)); else base.Fill.ApplyNoFill();
      etapa = 'importando o PNG';
    } else if (p.simbolo) {   // instância de símbolo não vira quadro (ficaria 10x10): quadro novo na caixa medida
      etapa = 'criando o quadro do símbolo';
      grupo = base;
      base = criado = new Layer(p.camada).CreateClipFrame(p.x, p.y, p.w, p.h);
      base.Outline.SetNoOutline(); base.Fill.ApplyNoFill();
      etapa = 'importando o PNG';
    }
    bmp = new Layer(p.camada).ImportBitmap(p.png);
    etapa = 'ajustando o bitmap';
    bmp.SetSize(p.w, p.h); bmp.SetPosition(p.x, p.y);
    if (!perto(bmp.Bounds, p, T)) throw new Error('o bitmap não ficou na caixa da base');
    const ehQuadro = !!base.IsClipFrame;
    const antigos = ehQuadro ? base.FrameContents.map(s => s.id) : [];
    let ow = 0, oc = null, ft = 'none', fc = null;
    if (!ehQuadro) {
      try { ow = base.Outline.Width || 0; if (ow > 0) oc = base.Outline.Color; } catch (e) {}
      try { ft = base.Fill.Type; if (ft === 'uniform') fc = base.Fill.UniformColor; } catch (e) {}
    }
    etapa = 'powerclip';
    bmp.PlaceInsideFrame(base, false); colocado = true;
    if (!ehQuadro) {        // a forma virou quadro: contorno e preenchimento originais de volta
      if (ow > 0 && oc) base.Outline.SetProperties(ow, oc);
      if (fc) base.Fill.ApplyUniformFill(fc);
    }
    etapa = 'conferindo o bitmap';
    if (base.FrameContents.map(s => s.id).indexOf(bmp.id) < 0) throw new Error('o bitmap não entrou no PowerClip');
    let b = bmp.Bounds, local = null;
    if (ehQuadro && !perto(b, p, T)) {
      // PowerClip que já foi movido/escalado: as caixas de DENTRO vêm nas coordenadas dele, não nas da página. Fora
      // dele a caixa tem de ser a da base; então a posição está certa e "corrigir" deslocaria o bitmap em dobro.
      bmp.ExtractFromFrame();
      const fora = perto(bmp.Bounds, p, T);
      bmp.PlaceInsideFrame(base, false);
      b = bmp.Bounds;
      if (fora) { local = b; b = {left: p.x, bottom: p.y, width: p.w, height: p.h}; }
    }
    if (!perto(b, p, T)) { bmp.Move(p.x - b.left, p.y - b.bottom); b = bmp.Bounds; }
    if (!perto(b, p, T)) throw new Error('o bitmap dentro do PowerClip não ficou com a caixa da base');
    if (!perto(base.Bounds, p, TP)) throw new Error('o resultado ficou fora da posição original');
    etapa = 'apagando o resto da pilha';
    antigos.forEach(i => { try { new Shape(i).Delete(); } catch (e) {} });
    const ficaram = [];
    p.membros.forEach(i => { try { new Shape(i).Delete(); } catch (e) { ficaram.push(i); } });
    if (grupo) { try { grupo.Delete(); } catch (e) { ficaram.push(grupo.id); } }
    if (base.FrameContents.length !== 1) throw new Error('o PowerClip novo não ficou só com o bitmap');
    if (p.nome !== null) base.Name = p.nome;
    novos.push(base.id);
    const bb = base.Bounds;
    res.push({ok: true, base: base.id, bitmap: bmp.id, ehQuadro: ehQuadro, ficaram: ficaram,
              bmp: {x: b.left, y: b.bottom, w: b.width, h: b.height},
              dentro: local ? {x: local.left, y: local.bottom, w: local.width, h: local.height} : null,
              caixa: {x: bb.left, y: bb.bottom, w: bb.width, h: bb.height}});
  } catch (e) {
    if (bmp) {
      if (colocado) { try { bmp.ExtractFromFrame(); } catch (e2) {} }
      try { bmp.Delete(); } catch (e2) {}
    }
    if (criado) { try { criado.Delete(); } catch (e2) {} }
    res.push({ok: false, erro: "etapa '" + etapa + "': " + String(e), virou_quadro: colocado && !criado});
  }
});
try { const sel = D.selecionar.filter(i => { try { new Shape(i).Bounds; return true; } catch (e) { return false; } });
      novos.forEach(i => { if (sel.indexOf(i) < 0) sel.push(i); });
      if (sel.length) new ShapeRange(sel).CreateSelection(); } catch (e) {}
print(JSON.stringify(res));
"""

# A conferência depois de montar (só leitura): cada base é PowerClip com UM bitmap na caixa dela e os objetos da
# pilha (letras, desenhos) foram consumidos. Devolve, por pilha, a lista de problemas (vazia = ok).
JS_CONFERIR = r"""
const C = %(conf)s;
const T = %(tol)s;
function existe(i) { try { new Shape(i).Bounds; return true; } catch (e) { return false; } }
print(JSON.stringify(C.map(c => {
  const prob = [];
  try {
    const b = new Shape(c.base);
    if (!b.IsClipFrame) prob.push('a base não virou PowerClip');
    else {
      const fc = b.FrameContents;
      if (fc.length !== 1 || fc[0].id !== c.bitmap) prob.push('o PowerClip não tem só o bitmap (' + fc.length + ' objeto(s) dentro)');
      else {
        const s = fc[0], bb = s.Bounds;
        if (s.Type !== 'Bitmap') prob.push('o conteúdo do PowerClip não é bitmap (' + s.Type + ')');
        if (Math.abs(bb.left - c.x) > T || Math.abs(bb.bottom - c.y) > T || Math.abs(bb.width - c.w) > T ||
            Math.abs(bb.height - c.h) > T) prob.push('o bitmap não está na caixa da base');
      }
    }
  } catch (e) { prob.push('a base sumiu (' + String(e) + ')'); }
  const ficaram = c.membros.filter(existe);
  if (ficaram.length) prob.push(ficaram.length + ' objeto(s) da pilha não foram consumidos');
  return prob;
})));
"""


def _js(modelo: str, **valores: Any) -> str:
    return modelo % {k: json.dumps(v) for k, v in valores.items()}


# ---------------------------------------------------------------- a máquina de bitmaps (molde, export, montar)
def _caixa_xywh(o: Dict[str, Any]) -> Dict[str, float]:
    return {"x": float(o.get("x") or 0.0), "y": float(o.get("y") or 0.0),
            "w": float(o.get("w") or 0.0), "h": float(o.get("h") or 0.0)}


def _sem_preenchimento(o: Dict[str, Any]) -> bool:
    """A base precisa do fundo branco no molde? Só forma comum sem preenchimento (o quadro de recorte guarda o
    preenchimento por dentro e o TraceDraw não o mostra no script: não se mexe; instância de símbolo também não:
    ela se desenha sozinha)."""
    return not o.get("quadro") and o.get("tipo") != TIPO_SIMBOLO and (o.get("ft") or "none") == "none"


def tem_simbolo(arv: tda.Arvore, i: int) -> bool:
    """O objeto é uma instância de símbolo ou um grupo que tem uma (a caixa lida dele não é a do desenho)."""
    return any(f.get("tipo") == TIPO_SIMBOLO for f in arv.folhas([int(i)]))


def agrupar_pilhas_com_simbolos(caixas: Sequence[ac.Caixa], ancora: Sequence[bool],
                                tol: float = ac.TOLERANCIA_SOBREPOSICAO_MM) -> List[List[int]]:
    """Como `ac.agrupar_pilhas`, mas duas instâncias de símbolo (âncoras) NUNCA ficam na mesma pilha, nem por um
    terceiro: com a regra comum (transitiva) as caixas medidas encadeavam as 16 placas numa pilha só e o bitmap
    único, recortado na base da primeira, engolia as outras 15 (ADESIVOS de 2026-12-18). Cada âncora abre a sua
    pilha; cada objeto solto vai para a pilha (de âncora) com quem tem mais área em comum, também por um objeto já
    colocado (letra sobre letra); o que não toca nenhuma âncora se agrupa pela regra comum. Sem âncora, é a regra
    comum. Devolve índices em ordem crescente por pilha; pilhas na ordem do primeiro objeto."""
    n = len(caixas)
    if not any(ancora):
        return ac.agrupar_pilhas(caixas, tol)

    def area(a: ac.Caixa, b: ac.Caixa) -> float:
        return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[1], b[1]) - max(a[3], b[3]))

    dono: Dict[int, int] = {i: i for i in range(n) if ancora[i]}
    soltos = [i for i in range(n) if not ancora[i]]
    mudou = True
    while mudou and soltos:
        mudou = False
        for i in list(soltos):
            melhor, a_melhor = None, 0.0
            for j, d in dono.items():
                if ac.caixas_se_cruzam(caixas[i], caixas[j], tol):
                    a = area(caixas[i], caixas[j])
                    # a âncora vale mais que um objeto já colocado quando a área é igual
                    if a > a_melhor or (a == a_melhor and melhor is not None and ancora[j] and not ancora[melhor[0]]):
                        melhor, a_melhor = (j, d), a
            if melhor is not None:
                dono[i] = melhor[1]
                soltos.remove(i)
                mudou = True
    grupos: Dict[int, List[int]] = {}
    for i, d in dono.items():
        grupos.setdefault(d, []).append(i)
    if soltos:
        for g in ac.agrupar_pilhas([caixas[i] for i in soltos], tol):
            grupos[soltos[g[0]]] = [soltos[k] for k in g]
    return sorted((sorted(g) for g in grupos.values()), key=lambda g: g[0])


def _medir_passo(cliente: td.ClienteMcp, antes: set, itens: List[Dict[str, Any]], reg: Log,
                 rotulo: str) -> List[Dict[str, Any]]:
    """Um run_script (quadros + PNG) seguido do `undo` que tira os quadros. Cada item é medido sobre fundo branco E
    sobre fundo preto (um desenho branco some no branco; um preto, no preto): a caixa é a união das duas.
    Devolve, por item, {'erro': texto|None, 'caixa': (x, y, w, h)|None}."""
    dobrados = []
    for it in itens:
        for n, fundo in enumerate((255, 0)):
            dobrados.append(dict(it, fundo=fundo, png=it["png"].replace(".png", "-%d.png" % n)))
    with rt.com("MCP medir %d símbolo(s): %s" % (len(itens), rotulo)):
        feitos = cliente.script_json(_js(JS_MEDIR, itens=dobrados))
    _tirar_moldes(cliente, antes, [f.get("quadro") for f in feitos], reg)
    saida = []
    for k, it in enumerate(itens):
        caixas, erro = [], None
        for it2, f in zip(dobrados[2 * k:2 * k + 2], feitos[2 * k:2 * k + 2]):
            try:
                if f.get("erro"):
                    raise ValueError("etapa 'medir': %s" % f["erro"])
                c = _caixa_do_png(f.get("png"), it2)
                if c is not None:
                    caixas.append(c)
            except ValueError as e:
                erro = str(e)
        if erro or not caixas:
            saida.append({"erro": erro, "caixa": None})
            continue
        x0 = min(c[0] for c in caixas)
        y0 = min(c[1] for c in caixas)
        x1 = max(c[0] + c[2] for c in caixas)
        y1 = max(c[1] + c[3] for c in caixas)
        saida.append({"erro": None, "caixa": (x0, y0, x1 - x0, y1 - y0)})
    return saida


def _caixa_do_png(caminho: Optional[str], item: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    """A caixa em mm (x, y de baixo, w, h) dos pixels desenhados (cor diferente do fundo do quadro) do PNG do
    quadro de medição; None = nada desenhado; ValueError = o desenho encosta na borda do quadro (pode estar
    cortado) ou o PNG não lê."""
    if not caminho or not os.path.isfile(caminho):
        raise ValueError("o PNG da medição não foi gravado")
    try:
        with open(caminho, "rb") as f:
            dados = f.read()
        info = pngc.conferir(dados, None)
        caixa = pngc.caixa_visivel(dados, (item["fundo"],) * 3)
    except (OSError, pngc.PngInvalido) as e:
        raise ValueError("o PNG da medição não pôde ser lido (%s)" % e)
    if caixa is None:
        return None
    pw, ph = int(info["w"]), int(info["h"])
    x0, y0, x1, y1 = caixa
    if x0 <= 0 or y0 <= 0 or x1 >= pw or y1 >= ph:
        raise ValueError("o desenho passa da janela de medição de %.0f mm" % item["w"])
    sx, sy = item["w"] / pw, item["h"] / ph
    return (item["x"] + x0 * sx, item["y"] + item["h"] - y1 * sy, (x1 - x0) * sx, (y1 - y0) * sy)


def corrigir_caixas_de_simbolos(cliente: td.ClienteMcp, arv: tda.Arvore, ids: Sequence[int],
                                reg: Log) -> Dict[int, str]:
    """A instância de símbolo (e o grupo com uma) tem, para o script, a caixa de reserva 10 x 10 mm, mas é
    DESENHADA maior: o molde saía como um quadradinho e o original sumia (ADESIVOS de 2026-12-17). Aqui a caixa
    verdadeira é medida pelo desenho (duas passadas: janela grande em dpi baixo, depois a janela justa em dpi
    alto) e gravada em `arv` (as cópias de trabalho dos quadros somem pelo undo; o documento não muda). Devolve
    {id: motivo} dos que não deu para medir: esses NÃO podem ser montados."""
    alvos = [int(i) for i in ids if tem_simbolo(arv, int(i))]
    falhas: Dict[int, str] = {}
    if not alvos:
        return falhas
    antes = set(arv.topo)
    pasta = tempfile.mkdtemp(prefix="pathdraw-medir-")
    try:
        with rt.etapa("adesivo: medir símbolos pelo desenho", total=len(alvos)):
            itens = []
            for k, i in enumerate(alvos):
                o = arv.obj(i)
                itens.append({"id": i, "camada": (arv.camada_de.get(i) or {}).get("id"),
                              "x": float(o.get("x") or 0.0) - JANELA_ANTES_MM,
                              "y": float(o.get("y") or 0.0) - JANELA_ANTES_MM,
                              "w": JANELA_MEDIR_MM, "h": JANELA_MEDIR_MM, "dpi": DPI_GROSSO,
                              "png": os.path.join(pasta, "g-%03d.png" % k)})
            grossas: Dict[int, Tuple[float, float, float, float]] = {}
            for it, f in zip(itens, _medir_passo(cliente, antes, itens, reg, "janela grande")):
                if f["caixa"] is None:
                    falhas[it["id"]] = f["erro"] or "o símbolo não desenha nada"
                else:
                    grossas[it["id"]] = f["caixa"]
            finos = []
            for k, i in enumerate(i for i in alvos if i in grossas):
                x, y, w, h = grossas[i]
                lado = max(w, h) + 2 * MARGEM_FINA_MM
                finos.append({"id": i, "camada": (arv.camada_de.get(i) or {}).get("id"),
                              "x": x - MARGEM_FINA_MM, "y": y - MARGEM_FINA_MM, "w": w + 2 * MARGEM_FINA_MM,
                              "h": h + 2 * MARGEM_FINA_MM,
                              "dpi": min(DPI_FINO, PX_MAX_FINO * 25.4 / lado),
                              "png": os.path.join(pasta, "f-%03d.png" % k)})
            fino_de: Dict[int, Tuple[float, float, float, float]] = {}
            if finos:
                for it, f in zip(finos, _medir_passo(cliente, antes, finos, reg, "janela justa")):
                    if f["caixa"] is not None:
                        fino_de[it["id"]] = f["caixa"]
            for i, c in grossas.items():
                real = fino_de.get(i) or c
                o = arv.obj(i)
                antiga = tda.caixa(o)
                o["x"], o["y"], o["w"], o["h"] = real
                reg("Aviso: %s: a caixa lida era %.1fx%.1f mm (reserva do símbolo); o desenho tem %.1fx%.1f mm em "
                    "(%.1f; %.1f)." % (o.get("tipo") or "?", antiga[2] - antiga[0], antiga[1] - antiga[3],
                                       real[2], real[3], real[0], real[1]))
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    return falhas


def abrir_grupos_transformados(cliente: td.ClienteMcp, arv: tda.Arvore, reg: Log) -> Tuple[tda.Arvore, int]:
    """PowerClip dentro de um grupo que foi movido, girado, escalado ou espelhado: o script vê as medidas de dentro do
    grupo, não as da página, e o bitmap sairia deslocado. Esses grupos (só eles) são abertos; os outros ficam. Devolve
    (a página relida, quantos passos de Ctrl+Z foram dados)."""
    alvos = arv.grupos_com_quadro()
    if not alvos:
        return arv, 0
    with rt.com("MCP medir %d grupo(s) com PowerClip" % len(alvos)):
        medidos = cliente.script_json(_js(JS_GRUPOS, ids=alvos, tol=TOLERANCIA_ALINHAMENTO_MM))
    _tirar_moldes(cliente, set(arv.topo), [m.get("copia") for m in medidos], reg)
    abrir = {int(m["id"]) for m in medidos if m.get("muda")}
    if not abrir:
        return arv, 0
    n, passos = len(abrir), 0
    for _ in range(20):                    # um nível de grupo por vez
        agora = [i for i in arv.grupos_com_quadro() if i in abrir]
        if not agora:
            break
        dentro = {int(f) for i in agora for f in arv.obj(i).get("filhos") or []}
        with rt.com("MCP desagrupar"):
            cliente.script_json(_js(tda.JS_DESAGRUPAR, ids=agora))
        passos += 1
        abrir |= dentro
        arv = tda.ler(cliente)
    reg("Aviso: %d grupo(s) com adesivo dentro estavam movidos, girados ou esticados e foram desagrupados." % n)
    return arv, passos


def pilhas_em_bitmap(cliente: td.ClienteMcp, arv: tda.Arvore, pilhas: List[Dict[str, Any]], dpi: int,
                     reg: Log, selecionar_extra: Sequence[int] = (),
                     cancelar: Optional[Callable[[], bool]] = None) -> List[Dict[str, Any]]:
    """`cancelar()` (opcional): conferido só entre as pilhas da conferência dos PNG e antes da montagem (que é um
    run_script único e não se interrompe). Os moldes já são desfeitos antes de levantar Cancelado (`.passos` = 0:
    o desenho volta ao que era). Sem `cancelar` nada muda.
    Cada pilha {'ids': [base, ..., topo] (de baixo para cima), 'nome': str|None, 'rotulo'} vira 1 bitmap no
    quadro da base. Devolve, na mesma ordem, {'ok', 'erro', 'bitmap', 'caixa'}; com a chave 'desfeito' quando a
    conferência depois de montar falhou e a montagem foi desfeita. Um run_script de montagem só (os moldes são
    desfeitos antes)."""
    resultados: List[Dict[str, Any]] = [{"ok": False, "erro": ""} for _ in pilhas]
    if not pilhas:
        return resultados
    antes = set(arv.topo)
    checar_cancelamento(cancelar)                      # nada foi criado ainda
    pasta = tempfile.mkdtemp(prefix="pathdraw-adesivo-")
    try:
        dados = []
        for k, p in enumerate(pilhas):
            base = arv.obj(p["ids"][0])
            cam = arv.camada(p["ids"][0])
            simbolo = tem_simbolo(arv, p["ids"][0])
            dados.append(dict(_caixa_xywh(base), ids=[int(i) for i in p["ids"]], camada=cam.get("id"),
                              branco=_sem_preenchimento(base),
                              n_inst=sum(1 for i in p["ids"] if tem_simbolo(arv, i)),
                              n_simb=sum(1 for i in p["ids"] if arv.obj(i).get("tipo") == TIPO_SIMBOLO),
                              grupo=base.get("tipo") == tda.TIPO_GRUPO and not simbolo, simbolo=simbolo, d=None,
                              estilo=None, png=os.path.join(pasta, "pilha-%03d.png" % (k + 1))))
        with rt.etapa("adesivo: moldes e PNG das pilhas", total=len(pilhas)):
            _bases_em_grupo(cliente, arv, dados, resultados, reg)
            validas = [k for k in range(len(pilhas)) if not resultados[k]["erro"]]
            moldes: List[Dict[str, Any]] = [{} for _ in pilhas]
            if validas:
                with rt.com("MCP criar %d molde(s) e exportar os PNG (%d dpi)" % (len(validas), dpi)):
                    feitos = cliente.script_json(_js(JS_MOLDES, pilhas=[dados[k] for k in validas], dpi=float(dpi)))
                for k, m in zip(validas, feitos):
                    moldes[k] = m
        pngs: List[Optional[str]] = [None] * len(pilhas)
        etapa = rt.abrir("adesivo: conferir os PNG", total=len(pilhas))
        via_ferramenta = 0
        cancelado = False
        try:
            for k, m in enumerate(moldes):
                if cancelar is not None and cancelar():
                    cancelado = True                   # entre pilhas: sai do laço, tira os moldes e para
                    break
                rt.item(k + 1, len(pilhas), "pilha")
                if k not in validas:
                    continue
                if m.get("erro") or not m.get("molde"):
                    resultados[k]["erro"] = "etapa 'molde': %s" % (m.get("erro") or "sem molde")
                    continue
                alvo = (dados[k]["x"], dados[k]["y"] + dados[k]["h"], dados[k]["x"] + dados[k]["w"], dados[k]["y"])
                feito = (m["x"], m["y"] + m["h"], m["x"] + m["w"], m["y"])
                if not alinhado(alvo, feito):
                    resultados[k]["erro"] = "etapa 'molde': o molde não ficou com a caixa da base"
                    continue
                problema = _conferir_png(m.get("png"), dados[k], arv, len(pilhas[k]["ids"]), dpi) if m.get("png") \
                    else "o export no script falhou (%s)" % (m.get("erro_export") or "?")
                if problema:
                    # reserva: a ferramenta `export` da seleção (o caminho antigo), conferida do mesmo jeito
                    caminho = dados[k]["png"]
                    try:
                        with rt.com("MCP export PNG pilha %d pela ferramenta (%d dpi)" % (k + 1, dpi)):
                            cliente.script_json(_js(JS_SELECIONAR, id=int(m["molde"])))
                            cliente.ferramenta("export", path=caminho, selection=True, dpi=float(dpi))
                        via_ferramenta += 1
                        segundo = _conferir_png(caminho, dados[k], arv, len(pilhas[k]["ids"]), dpi)
                    except td.ErroTraceDraw as e:
                        segundo = "a ferramenta export falhou (%s)" % e
                    if segundo:
                        resultados[k]["erro"] = "etapa 'conferir o PNG': %s; pela ferramenta: %s" % (problema, segundo)
                        continue
                pngs[k] = dados[k]["png"]
        finally:
            rt.fechar(etapa)
            rt.sem_item()
        if via_ferramenta:
            rt.nota("adesivo: %d PNG(s) refeitos pela ferramenta export" % via_ferramenta)
        with rt.etapa("adesivo: desfazer os moldes"):
            _tirar_moldes(cliente, antes, [m.get("molde") for m in moldes], reg)
        if cancelado:
            checar_cancelamento(lambda: True)
        checar_cancelamento(cancelar)                  # antes da montagem (única e não interrompível)
        montar =[k for k in range(len(pilhas)) if pngs[k]]
        if montar:
            selecionar = [int(pilhas[k]["ids"][0]) for k in montar] + [int(i) for i in selecionar_extra]
            for k in range(len(pilhas)):
                if k not in montar:
                    selecionar += [int(i) for i in pilhas[k]["ids"]]
            d = {"tol": TOLERANCIA_ALINHAMENTO_MM, "tol_pos": ac.TOLERANCIA_POSICAO_MM, "selecionar": selecionar,
                 "pilhas": [dict(dados[k], base=dados[k]["ids"][0], membros=dados[k]["ids"][1:], png=pngs[k],
                                 nome=pilhas[k].get("nome")) for k in montar]}
            with rt.etapa("adesivo: montar PowerClips (bitmap)", total=len(montar)):
                with rt.com("MCP montar %d PowerClip(s)" % len(montar)):
                    r = cliente.script_json(_js(JS_MONTAR, dados=d))
            for k, rk in zip(montar, r):
                resultados[k] = dict(rk, erro=rk.get("erro", ""))
                if rk.get("ok"):
                    alvo = (dados[k]["x"], dados[k]["y"] + dados[k]["h"], dados[k]["x"] + dados[k]["w"],
                            dados[k]["y"])
                    b = rk["bmp"]
                    resultados[k]["desvio_mm"] = max(abs(x - y) for x, y in zip(
                        alvo, (b["x"], b["y"] + b["h"], b["x"] + b["w"], b["y"])))
            with rt.etapa("adesivo: conferir a montagem"):
                _conferir_montagem(cliente, dados, resultados, montar, antes, reg, arv.pais(),
                                   simbolos_antes=sum(1 for i in antes if arv.obj(i).get("tipo") == TIPO_SIMBOLO))
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    return resultados


def _fundo_da_base(o: Dict[str, Any]) -> Optional[Tuple[int, int, int]]:
    """A cor que o bitmap mostra onde não há nada por cima da base: branco (base sem preenchimento ganha branco no
    molde) ou a cor uniforme dela; None quando não se sabe (degradê, quadro sem cor lida): compara com o branco."""
    if _sem_preenchimento(o):
        return (255, 255, 255)
    if (o.get("ft") or "") == "uniform":
        return pngc.hex_para_rgb((o.get("fc") or {}).get("hex") or "")
    return None


def _conferir_png(caminho: Optional[str], dado: Dict[str, Any], arv: tda.Arvore, n_objetos: int,
                  dpi: int) -> str:
    """'' se o PNG da pilha está bom: existe, tem o tamanho da base no dpi, tem pixel visível e, se a pilha tem
    objetos por cima da base, algum pixel de cor diferente da base (as letras/desenhos apareceram). Senão, o
    problema em palavras."""
    if not caminho or not os.path.isfile(caminho) or os.path.getsize(caminho) == 0:
        return "o PNG não foi gravado"
    try:
        with open(caminho, "rb") as f:
            info = pngc.conferir(f.read(), _fundo_da_base(arv.obj(dado["ids"][0])))
    except (OSError, pngc.PngInvalido) as e:
        return "o PNG não pôde ser lido (%s)" % e
    esp_w, esp_h = dado["w"] * dpi / 25.4, dado["h"] * dpi / 25.4
    if abs(info["w"] - esp_w) > 2 + esp_w * 0.01 or abs(info["h"] - esp_h) > 2 + esp_h * 0.01:
        return "o PNG saiu com %dx%d px; a base pede %.0fx%.0f px" % (info["w"], info["h"], esp_w, esp_h)
    if not info["visivel"]:
        return "o PNG saiu vazio (transparente)"
    if n_objetos > 1 and not info["diferente"]:
        return ("o PNG saiu só com a cor da base: as letras/desenhos de cima não apareceram no bitmap")
    return ""


def _conferir_montagem(cliente: td.ClienteMcp, dados: List[Dict[str, Any]], resultados: List[Dict[str, Any]],
                       montar: Sequence[int], antes: set, reg: Log, pais: Dict[int, int],
                       simbolos_antes: int = -1) -> None:
    """Depois de montar: cada PowerClip tem UM bitmap na caixa da base e os objetos da pilha foram consumidos. Se
    alguma pilha não bate, a montagem INTEIRA é desfeita (o desenho volta ao original) e todas ficam com erro.
    `pais` (Arvore.pais): onde cada objeto estava antes, inclusive dentro de grupo; um PowerClip em grupo continua no
    grupo, não no nível mais alto (30/12/2026: procurado só no nível mais alto, ele 'sumia' e a exportação parava)."""
    feitas = [k for k in montar if resultados[k].get("ok")]
    if not feitas:
        return
    conf = []
    for k in feitas:
        ids = dados[k]["ids"]
        base = int(resultados[k]["base"])
        conf.append(dict(resultados[k].get("dentro") or _caixa_xywh(dados[k]), base=base, bitmap=int(resultados[k]["bitmap"]),
                         membros=[int(i) for i in ids[1:]] + ([int(ids[0])] if base != int(ids[0]) else [])))
    with rt.com("MCP conferir %d PowerClip(s)" % len(conf)):
        problemas = cliente.script_json(_js(JS_CONFERIR, conf=conf, tol=TOLERANCIA_ALINHAMENTO_MM))
    ruins = [(k, p) for k, p in zip(feitas, problemas) if p]
    # a página inteira, grupos inclusive: o que existe agora tem de ser exatamente (o de antes - o que as pilhas montadas
    # consumiram) + os PowerClips novos, cada um no mesmo grupo de antes; objeto a mais = solto/quadrado esquecido; a
    # menos = original perdido
    consumidos = {int(i) for k in feitas for i in dados[k]["ids"]}
    for i in sorted(pais):                              # quem está dentro de um grupo consumido foi junto
        p = i
        while pais.get(p):
            p = pais[p]
            if p in consumidos:
                consumidos.add(i)
                break
    onde = {i: p for i, p in pais.items() if i not in consumidos}
    onde.update({int(resultados[k]["base"]): pais.get(int(resultados[k]["base"]), 0) for k in feitas})
    achados = {int(i): int(p) for i, p in cliente.script_json(JS_ESTRUTURA)}
    soltos, sumiram = sorted(set(achados) - set(onde)), sorted(set(onde) - set(achados))
    trocados = sorted(i for i, p in onde.items() if i in achados and achados[i] != p)
    esperado = [i for i, p in onde.items() if not p]    # os do nível mais alto (os que o JS_CONTAR conta)
    geral = []
    # contagem de objetos e de instâncias, antes x depois: uma pilha só pode consumir UMA instância (a da base)
    juntas = [k + 1 for k in feitas if dados[k].get("n_inst", 0) > 1]
    if juntas:
        geral.append("a(s) pilha(s) %s juntaram mais de uma instância de símbolo" % ", ".join(map(str, juntas[:8])))
    contagem = cliente.script_json(JS_CONTAR)
    if int(contagem.get("n", -1)) != len(esperado):
        geral.append("a página tinha %d objeto(s) e devia ter %d" % (int(contagem.get("n", -1)), len(esperado)))
    if simbolos_antes >= 0:
        consumidas = sum(dados[k].get("n_simb", 0) for k in feitas)
        if int(contagem.get("simbolos", -1)) != simbolos_antes - consumidas:
            geral.append("a página tinha %d instância(s) de símbolo e devia ter %d (%d antes, %d viraram bitmap)" % (
                int(contagem.get("simbolos", -1)), simbolos_antes - consumidas, simbolos_antes, consumidas))
    if soltos:
        geral.append("%d objeto(s) soltos na página (ids %s)" % (len(soltos), ", ".join(map(str, soltos[:8]))))
    if sumiram:
        geral.append("%d objeto(s) sumiram (ids %s)" % (len(sumiram), ", ".join(map(str, sumiram[:8]))))
    if trocados:
        geral.append("%d objeto(s) mudaram de grupo (ids %s)" % (len(trocados), ", ".join(map(str, trocados[:8]))))
    if not ruins and not geral:
        return
    with rt.com("MCP undo (montagem com problema)"):
        cliente.ferramenta("undo")
    voltou = set(cliente.script_json(JS_IDS)) == antes
    motivo = "; ".join("pilha %d: %s" % (k + 1, ", ".join(p)) for k, p in ruins[:5] if p)
    if len(ruins) > 5:
        motivo += "; e mais %d pilha(s)" % (len(ruins) - 5)
    if geral:
        motivo = "; ".join(([motivo] if motivo else []) + geral)
    reg("ADESIVOS NÃO APLICADO: a conferência depois de montar falhou (%s). A montagem foi DESFEITA%s." % (
        motivo, "; o desenho voltou ao original" if voltou
        else "; ATENÇÃO: o desenho não voltou igual ao original, confira e use Ctrl+Z"))
    por_pilha = dict(ruins)
    # 'culpada': a pilha que deu o problema (as outras só foram desfeitas junto); não dá para saber = todas
    culpadas = set(por_pilha) | {k for k in feitas if int(resultados[k]["base"]) in sumiram + trocados
                                 or dados[k].get("n_inst", 0) > 1}
    for k in montar:
        resultados[k] = {"ok": False, "desfeito": True, "voltou": voltou, "motivo": motivo,
                         "culpada": k in culpadas or not culpadas,
                         "erro": "conferência depois de montar falhou (%s); montagem desfeita" % (
                             ", ".join(por_pilha.get(k) or geral or ["outra pilha falhou"]))}


def _bases_em_grupo(cliente: td.ClienteMcp, arv: tda.Arvore, dados: List[Dict[str, Any]],
                    resultados: List[Dict[str, Any]], reg: Log) -> None:
    """Base em GRUPO: o recipiente será a união das partes (o Corel solda); um run_script lê as formas de todas.
    Sem shapely ou sem forma: a pilha fica com erro (o original não é tocado)."""
    grupos = [k for k, d in enumerate(dados) if d["grupo"]]
    if not grupos:
        return
    folhas = {k: [o for o in arv.folhas([dados[k]["ids"][0]])] for k in grupos}
    caminhos = ler_caminhos(cliente, sorted({int(o["id"]) for k in grupos for o in folhas[k]}))
    for k in grupos:
        try:
            dados[k]["d"] = uniao_em_caminho([caminhos.get(int(o["id"]), "") for o in folhas[k]])
        except ValueError as e:
            resultados[k]["erro"] = "etapa 'soldando as partes da base': %s" % e
            continue
        com_contorno = [o for o in folhas[k] if float(o.get("ow") or 0.0) > 0 and o.get("oc")]
        com_fill = [o for o in folhas[k] if o.get("ft") == "uniform" and o.get("fc")]
        dados[k]["estilo"] = {"ow": float(com_contorno[0]["ow"]) if com_contorno else 0.0,
                              "oc": com_contorno[0]["oc"]["v"] if com_contorno else None,
                              "fc": com_fill[0]["fc"]["v"] if com_fill else None}
        reg("Aviso: a base da pilha %d é um grupo; o recipiente virou uma forma só (partes soldadas)." % (k + 1))


def _tirar_moldes(cliente: td.ClienteMcp, antes: set, moldes: Sequence[Optional[int]], reg: Log) -> None:
    """Desfaz o run_script dos moldes (a página volta a ser o que era). Se o `undo` não bater, refaz e apaga o
    que é novo (fica um passo a mais no Ctrl+Z, com aviso)."""
    if not any(m for m in moldes):
        with rt.com("MCP ler os ids (antes do undo dos moldes)"):
            igual = set(cliente.script_json(JS_IDS)) == antes
        if igual:
            return          # nada foi criado: o undo desfaria o que é do usuário
    with rt.com("MCP undo (moldes)"):
        cliente.ferramenta("undo")
    # (esta leitura não tinha marca no log e escondia ~19 s da medição do usuário: agora aparece)
    with rt.com("MCP ler os ids (depois do undo dos moldes)"):
        depois = set(cliente.script_json(JS_IDS))
    if depois == antes:
        return
    with rt.com("MCP redo (moldes)"):
        cliente.ferramenta("redo")
    with rt.com("MCP ler os ids (depois do redo dos moldes)"):
        sobra = sorted(set(cliente.script_json(JS_IDS)) - antes)
    if sobra:
        cliente.script_json(_js(JS_APAGAR, ids=sobra))
    reg("Aviso: os moldes temporários foram apagados um a um (o Ctrl+Z tem um passo a mais).")


# ---------------------------------------------------------------- ADESIVOS
def _escolhidos(arv: tda.Arvore, pagina_inteira: bool) -> Tuple[List[int], int]:
    """Os objetos de nível mais alto da seleção (ou da página), em camada visível; (ids, travados)."""
    base = arv.topo if pagina_inteira else [i for i in arv.selecao if i in arv.camada_de]
    ids, travados = [], 0
    for i in base:
        cam = arv.camada_de.get(int(i)) or {}
        if not cam.get("visivel", True):
            continue
        if cam.get("travada"):
            travados += 1
            continue
        ids.append(int(i))
    return ids, travados


def organizar_adesivo(cliente: td.ClienteMcp, pagina_inteira: bool = False, dpi: int = ac.DPI_PADRAO,
                      modo_cor: str = "auto", log: Optional[Log] = None,
                      tol_sobreposicao: float = ac.TOLERANCIA_SOBREPOSICAO_MM,
                      cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """O botão ADESIVOS no TraceDraw. `cancelar()`: só entre etapas/pilhas, nunca no meio de uma chamada (levanta
    nesting.contorno.Cancelado; a montagem é um run_script único, então até ela nada foi mudado no desenho). Devolve {'feitas', 'falhas', 'falhas_lista', 'linhas', 'lidas', 'avisos'}
    (as mesmas chaves do Corel, mais quantos objetos foram lidos). Um Ctrl+Z desfaz tudo."""
    linhas: List[str] = []
    avisos: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    saida: Dict[str, Any] = {"feitas": 0, "falhas": 0, "falhas_lista": [], "linhas": linhas, "lidas": 0,
                             "avisos": avisos}
    with rt.etapa("ler a seleção"):
        with rt.com("MCP ler a página"):
            arv = tda.ler(cliente)
        ids, travados = _escolhidos(arv, pagina_inteira)
    if travados:
        avisos.append("%d forma(s) em camada travada foram ignoradas." % travados)
    saida["lidas"] = len(ids)
    for i in powerclips_sem_tamanho(arv, ids):       # no desenho do usuário: fica como está
        avisos.append(aviso_sem_tamanho(arv, i, "ignorado"))
        reg(avisos[-1])
        ids.remove(i)
    if not ids:
        return saida
    if ac.ler_modo_cor(modo_cor) == "cmyk":
        reg("Aviso: o TraceDraw grava o bitmap em RGB (PNG); o modo CMYK fica para o CorelDRAW.")
    checar_cancelamento(cancelar)
    nao_medidos = corrigir_caixas_de_simbolos(cliente, arv, ids, reg)
    checar_cancelamento(cancelar)
    if nao_medidos:
        for i, motivo in sorted(nao_medidos.items()):
            saida["falhas"] += 1
            saida["falhas_lista"].append(descrever(arv.obj(i)))
            reg("%s: ERRO, o original foi mantido (etapa 'medir o símbolo': %s)" % (descrever(arv.obj(i)), motivo))
        ids = [i for i in ids if i not in nao_medidos]
        if not ids:
            return saida
    with rt.etapa("lendo caixas e agrupando pilhas", total=len(ids)):
        caixas = [tda.caixa(arv.obj(i)) for i in ids]
        grupos = agrupar_pilhas_com_simbolos(caixas, [tem_simbolo(arv, i) for i in ids], tol_sobreposicao)
        ordem = {i: k for k, i in enumerate(arv.topo)}
    reg("%d objeto(s) em %d pilha(s)." % (len(ids), len(grupos)))
    pilhas = []
    for n, g in enumerate(grupos):
        membros = sorted((ids[i] for i in g), key=lambda i: ordem.get(i, 0))
        rotulo = "%d (%s)" % (n + 1, "; ".join(descrever(arv.obj(i)) for i in membros))
        pilhas.append({"ids": membros, "nome": ac.MARCA_ADESIVO, "rotulo": rotulo})
    res = pilhas_em_bitmap(cliente, arv, pilhas, int(dpi), reg, cancelar=cancelar)
    if any(r.get("desfeito") for r in res):
        saida["desfeito"] = True
        saida["voltou"] = all(r.get("voltou", True) for r in res if r.get("desfeito"))
    for p, r in zip(pilhas, res):
        if r.get("ok"):
            saida["feitas"] += 1
            reg("pilha %s: %d objeto(s) viraram 1 bitmap %d dpi RGB em PowerClip na base (alinhado a %.3f mm)" % (
                p["rotulo"], len(p["ids"]), int(dpi), r.get("desvio_mm", 0.0)))
        else:
            saida["falhas"] += 1
            saida["falhas_lista"].append(p["rotulo"])
            extra = " (a base virou quadro vazio: Ctrl+Z para voltar)" if r.get("virou_quadro") else ""
            reg("pilha %s: ERRO, o original foi mantido (%s)%s" % (p["rotulo"], r.get("erro") or "?", extra))
    reg("%d pilha(s): %d ok, %d erro%s" % (len(pilhas), saida["feitas"], saida["falhas"],
                                           " (com erro: %s)" % "; ".join(saida["falhas_lista"])
                                           if saida["falhas_lista"] else ""))
    return saida


# ---------------------------------------------------------------- 'Transformar em adesivo' (SVG)
def decidir_membros(arv: tda.Arvore, formas: Sequence[int], caminhos: Callable[[Sequence[int]], Dict[int, str]],
                    tol: float = ac.TOLERANCIA_DENTRO_MM, tol_sobreposicao: float = ac.TOLERANCIA_SOBREPOSICAO_MM,
                    usar_shapely: Optional[bool] = None) -> Dict[str, Any]:
    """A regra do Corel (`adesivo_para_svg`), sem tocar no desenho: para cada PowerClip (do mais alto ao mais
    baixo), quem está POR CIMA e TODO dentro do contorno entra; um objeto vai para o PowerClip mais alto que o
    contém. `caminhos(ids)` devolve o PathData dos ids pedidos (uma chamada só, para todos os candidatos).
    Devolve {'pcs', 'membros' {pc: [ids de baixo p/ cima]}, 'motivo' {id: texto}, 'tocam', 'avisos', 'stats'}."""
    formas = [int(i) for i in formas]
    ordem = {i: k for k, i in enumerate(arv.topo)}
    pos = lambda i: ordem.get(int(i), 0)   # noqa: E731
    pcs = [i for i in formas if arv.obj(i).get("quadro")]
    caixas = {i: tda.caixa(arv.obj(i)) for i in formas}
    travada = {i: bool((arv.camada_de.get(i) or {}).get("travada")) for i in formas}
    stats = {"pares_testados": 0, "pares_cruzam": 0, "fora_pela_caixa": 0, "atalho_retangulo": 0, "leituras": 0,
             "tempo_geometria": 0.0}
    altos = sorted(pcs, key=pos, reverse=True)
    # 1) triagem só pelas caixas: quem precisa da forma (o PowerClip e os objetos com a caixa dentro da dele)
    precisa = set()
    pares: Dict[int, List[int]] = {}               # PowerClip -> objetos candidatos (caixa dentro da dele)
    for pc in altos:
        cp = caixas[pc]
        for f in formas:
            if f == pc or f in pcs or not ac.caixas_se_cruzam(cp, caixas[f], tol_sobreposicao) or pos(f) < pos(pc):
                continue
            cf = caixas[f]
            if not (cf[0] < cp[0] - tol or cf[2] > cp[2] + tol or cf[1] > cp[1] + tol or cf[3] < cp[3] - tol):
                precisa.update((pc, f))
                pares.setdefault(pc, []).append(f)
    t0 = time.perf_counter()
    d: Dict[int, str] = {}
    lidos: List[int] = []                          # os ids lidos (para o log: quais formas pesam)
    candidatos = precisa - set(pares)
    if precisa and len(candidatos) >= LIMIAR_LEITURA_EM_DUAS_ETAPAS:
        # Muitos candidatos: lê SÓ os PowerClips primeiro; quem tem recipiente retangular decide o objeto pela caixa
        # (o atalho do retângulo, abaixo), então esse objeto nem é lido. Só os que a caixa não decide são lidos.
        d.update(caminhos(sorted(pares)))
        lidos.extend(sorted(pares))
        faltam = set()
        for pc, fs in pares.items():
            ret_pc = ac.caixa_se_retangulo(poligonos_de_aneis(aneis_do_caminho(d.get(pc) or "")))
            for f in fs:
                if ret_pc is None or not ac.caixa_dentro(caixas[f], ret_pc):
                    faltam.add(f)
        if faltam:
            d.update(caminhos(sorted(faltam)))
            lidos.extend(sorted(faltam))
    elif precisa:                                  # poucos candidatos: uma chamada só, como sempre
        d = caminhos(sorted(precisa))
        lidos = sorted(precisa)
    stats["tempo_geometria"] = time.perf_counter() - t0
    stats["lidos"] = lidos
    stats["candidatos"] = len(candidatos)
    geo: Dict[int, List] = {}

    def aneis(i: int) -> List:
        if i not in geo:
            geo[i] = aneis_do_caminho(d.get(i) or "")
            stats["leituras"] += 1
        return geo[i]

    membros: Dict[int, List[int]] = {pc: [] for pc in pcs}
    reservado: Dict[int, int] = {}
    motivo: Dict[int, str] = {}
    tocam = set()
    avisos: List[str] = []
    for pc in altos:
        cp = caixas[pc]
        for f in formas:
            if f == pc or f in pcs or f in reservado:
                continue
            stats["pares_testados"] += 1
            if not ac.caixas_se_cruzam(cp, caixas[f], tol_sobreposicao):
                continue
            stats["pares_cruzam"] += 1
            tocam.add(f)
            if pos(f) < pos(pc):
                motivo.setdefault(f, MOTIVO_BAIXO)
                continue
            if travada[f]:
                motivo[f] = MOTIVO_TRAVADO
                continue
            cf = caixas[f]
            if cf[0] < cp[0] - tol or cf[2] > cp[2] + tol or cf[1] > cp[1] + tol or cf[3] < cp[3] - tol:
                stats["fora_pela_caixa"] += 1
                motivo[f] = MOTIVO_FORA
                continue
            polis = poligonos_de_aneis(aneis(pc))
            ret = ac.caixa_se_retangulo(polis)
            if ret is not None and ac.caixa_dentro(cf, ret):
                stats["atalho_retangulo"] += 1
                dentro, como = True, "dentro (recipiente retangular)"
            else:
                dentro, como = dentro_do_adesivo(cf, cp, aneis(f), polis, tol, usar_shapely)
            if dentro:
                membros[pc].append(f)
                reservado[f] = pc
                motivo.pop(f, None)
                if "só pelo retângulo" in como:
                    avisos.append("Aviso: %s: %s." % (descrever(arv.obj(f)), como))
            else:
                motivo[f] = MOTIVO_FORA
    for pc in pcs:
        membros[pc].sort(key=pos)
    return {"pcs": pcs, "membros": membros, "motivo": motivo, "tocam": tocam, "avisos": avisos, "stats": stats}


def ler_caminhos(cliente: td.ClienteMcp, ids: Sequence[int]) -> Dict[int, str]:
    with rt.com("MCP ler PathData de %d objeto(s)" % len(ids)):
        r = cliente.script_json(_js(JS_CAMINHOS, ids=[int(i) for i in ids]))
    return {int(k): v for k, v in (r or {}).items() if v}


def adesivo_para_svg(cliente: td.ClienteMcp, arv: tda.Arvore, formas: Sequence[int], dpi: int = ac.DPI_PADRAO,
                     modo_cor: str = "auto", log: Optional[Log] = None, tol: float = ac.TOLERANCIA_DENTRO_MM,
                     tol_sobreposicao: float = ac.TOLERANCIA_SOBREPOSICAO_MM,
                     cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """'Transformar em adesivo' do botão SVG no TraceDraw (na cópia, antes da base e das cores). `cancelar()`: só
    entre etapas (levanta Cancelado, `.passos` = 0: esta função só muda o desenho na montagem final). As mesmas chaves
    do Corel: {'formas' (ids que seguem: o PowerClip no lugar, sem os que entraram), 'powerclips', 'feitos',
    'falhas', 'entraram', 'a_parte', 'linhas', 'resumo'}. Um Ctrl+Z (a montagem)."""
    linhas: List[str] = []

    def reg(t: str) -> None:
        linhas.append(t)
        if log:
            log(t)

    formas = [int(i) for i in formas]
    saida: Dict[str, Any] = {"formas": formas, "powerclips": 0, "feitos": 0, "falhas": 0, "entraram": 0,
                             "a_parte": {}, "linhas": linhas, "resumo": "", "ruins": []}
    sem_tamanho = powerclips_sem_tamanho(arv, formas)
    if sem_tamanho:           # estas `formas` são a CÓPIA: sai dela para não virar peça; o original fica inteiro
        for i in sem_tamanho:
            reg(aviso_sem_tamanho(arv, i, "ignorado (não vai para o SVG)"))
        with rt.com("MCP tirar PowerClip sem tamanho da cópia"):
            cliente.script_json(_js(JS_APAGAR, ids=sem_tamanho))
        formas = [i for i in formas if i not in sem_tamanho]
        saida["formas"], saida["apagados"] = formas, len(sem_tamanho)
        arv = tda.ler(cliente)     # a conferência da montagem compara com a página JÁ sem eles
    with rt.etapa("adesivo-svg: detectar PowerClips", total=len(formas)):
        pcs = [i for i in formas if arv.obj(i).get("quadro")]
    saida["powerclips"] = len(pcs)
    if not pcs:
        saida["resumo"] = "Transformar em adesivo: nenhum PowerClip na cópia; nada a transformar."
        reg(saida["resumo"])
        return saida
    if ac.ler_modo_cor(modo_cor) == "cmyk":
        reg("Aviso: o TraceDraw grava o bitmap em RGB (PNG); o modo CMYK fica para o CorelDRAW.")
    checar_cancelamento(cancelar)
    for i, motivo in sorted(corrigir_caixas_de_simbolos(cliente, arv, formas, reg).items()):
        reg("Aviso: %s: a caixa do símbolo não pôde ser medida (%s); vale a caixa lida." % (
            descrever(arv.obj(i)), motivo))
    checar_cancelamento(cancelar)
    with rt.etapa("adesivo-svg: sobreposição e dentro/fora (por caixa)", total=len(pcs)):
        dec = decidir_membros(arv, formas, lambda ids: ler_caminhos(cliente, ids), tol, tol_sobreposicao)
    rt.nota("adesivo-svg: %(pares_testados)d pares por caixa, %(pares_cruzam)d se cruzam, %(fora_pela_caixa)d fora "
            "só pela caixa, %(atalho_retangulo)d dentro pelo atalho do retângulo, %(leituras)d forma(s) lida(s) "
            "(%(tempo_geometria).2f s)" % dec["stats"])
    lidos = dec["stats"].get("lidos") or []
    if lidos:     # quais formas dispararam leitura de curvas/nós (para achar as de leitura longa no log)
        nomes = "; ".join("%d %s" % (i, descrever(arv.obj(i))) for i in lidos[:12])
        rt.nota("adesivo-svg: leitura de curvas/nós de %d forma(s) em %.2f s: %s%s" % (
            len(lidos), dec["stats"]["tempo_geometria"], nomes, " ..." if len(lidos) > 12 else ""))
        if dec["stats"]["tempo_geometria"] >= LEITURA_LONGA_S:
            reg("Aviso: leitura longa de curvas/nós (%.1f s) em %d forma(s): %s%s" % (
                dec["stats"]["tempo_geometria"], len(lidos), nomes, " ..." if len(lidos) > 12 else ""))
    for a in dec["avisos"]:
        reg(a)
    motivo = dict(dec["motivo"])
    pilhas = []
    for n, pc in enumerate(pcs, start=1):
        pilhas.append({"ids": [pc] + dec["membros"][pc], "nome": None,
                       "rotulo": "%d (%s)" % (n, descrever(arv.obj(pc)))})
    res = pilhas_em_bitmap(cliente, arv, pilhas, int(dpi), reg, cancelar=cancelar)
    entraram = set()
    for p, r in zip(pilhas, res):
        seus = p["ids"][1:]
        if r.get("ok"):
            saida["feitos"] += 1
            entraram.update(seus)
            reg("pilha %s: %d objeto(s) viraram 1 bitmap %d dpi RGB em PowerClip na base%s" % (
                p["rotulo"], len(p["ids"]), int(dpi),
                "; entraram: %s" % "; ".join(descrever(arv.obj(f)) for f in seus) if seus
                else "; nenhum objeto por cima entrou"))
        else:
            saida["falhas"] += 1
            if r.get("culpada", True):
                o = arv.obj(p["ids"][0])
                saida["ruins"].append("%s (%.0f x %.0f mm)" % (o.get("nome") or "adesivo", o["w"], o["h"]))
            reg("PowerClip %s: ERRO, ficou como era (%s)" % (p["rotulo"], r.get("erro") or "?"))
            for f in seus:
                motivo[f] = MOTIVO_FALHA
    a_parte: Dict[str, int] = {}
    for f in formas:
        if f in pcs or f in entraram or f not in motivo:
            continue
        a_parte[motivo[f]] = a_parte.get(motivo[f], 0) + 1
        reg("à parte: %s: %s" % (descrever(arv.obj(f)), motivo[f]))
    saida["entraram"], saida["a_parte"] = len(entraram), a_parte
    saida["formas"] = [f for f in formas if f not in entraram]
    livres = sum(1 for f in formas if f not in pcs and f not in dec["tocam"])
    partes = ["%d objeto(s) entraram no PowerClip" % len(entraram)]
    if a_parte:
        partes.append("%d ficaram à parte (%s)" % (sum(a_parte.values()), "; ".join(
            "%d: %s" % (q, m) for m, q in a_parte.items())))
    else:
        partes.append("nenhum ficou à parte por causa do contorno")
    if livres:
        partes.append("%d não encostam em nenhum PowerClip (convertidos normalmente)" % livres)
    saida["resumo"] = "Transformar em adesivo: %d PowerClip(s) (%d ok, %d com erro); %s." % (
        len(pcs), saida["feitos"], saida["falhas"], "; ".join(partes))
    reg(saida["resumo"])
    return saida
