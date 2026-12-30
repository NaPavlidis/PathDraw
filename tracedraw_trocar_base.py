"""Botão 'Trocar base' no TraceDraw: tira do LAYOUT a base fictícia e põe a da predefinição escolhida.

Dois passos, sempre nesta ordem:
    previa(cliente, base)     só LÊ e SELECIONA no desenho o que sairia; devolve o plano e o texto da confirmação
    aplicar(cliente, plano)   confere que o desenho é o MESMO da prévia e, num único run_script (= um Ctrl+Z),
                              apaga a base antiga e cria a nova atrás de tudo; falhou no meio = `undo`
A regra que acha a base é pura (`catalogo/trocar_base.py`); as medidas da nova são de `catalogo.base.calcular`.
Nada aqui salva o arquivo. O CorelDRAW não tem este botão (motor.MotorCorel.INDISPONIVEL).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence, Set

import motor_tracedraw as td
import registro_tempo as rt
import tracedraw_acabamento as tda
from catalogo import trocar_base as tb
from nesting import acabamento as ac

TOLERANCIA_MM = 0.05
MAX_LISTA = 12
MSG_SEM_BASE = ("Não achei uma base separada para trocar na primeira página (a base pode fazer parte do desenho). "
                "Nada foi mudado. Se ela existir, selecione só a base no desenho e clique de novo.")
MSG_JA_TEM = ("A primeira página já tem base de material (contorno de cor de base). Nada foi mudado. Para trocá-la, "
              "selecione essa base no desenho e clique de novo.")
MSG_MUDOU = "O desenho mudou depois da prévia. Nada foi trocado: clique em Trocar base de novo."

JS_LER = tda.JS_ARVORE + r"""
const D = ActiveDocument; let tres = null;
const sel = D.Selection.ids;
D.Pages.forEach(p => { if (!tres && p.Index > 1 && /(^|[^a-z0-9])3d([^a-z0-9]|$)/i.test(p.Name)) tres = __arvore(p); });
print(JSON.stringify({primeira: __arvore(D.Pages.Item(1)), tres: tres, selecao: sel}));
"""

JS_SELECIONAR = r"""
const IDS = %(ids)s;
ActiveDocument.Pages.Item(1).Activate();
new ShapeRange(IDS).CreateSelection();
print(JSON.stringify({selecao: ActiveDocument.Selection.ids}));
"""

# Tudo é conferido ANTES da primeira mudança ('recusa'); depois dela, um erro volta com 'mudou' e o Python desfaz.
JS_TROCAR = r"""
const P = %(p)s; const T = P.tolerancia;
function igual(o) {
  const b = new Shape(o.id).Bounds;
  return Math.abs(b.left - o.x) <= T && Math.abs(b.bottom - o.y) <= T &&
         Math.abs(b.width - o.w) <= T && Math.abs(b.height - o.h) <= T;
}
function topo(pg) { let r = []; pg.Layers.forEach(l => { r = r.concat(l.Shapes.ids); }); return r; }
function trocar() {
  const pg = ActiveDocument.Pages.Item(1);
  if (ActiveDocument.Name !== P.documento || pg.id !== P.pagina || JSON.stringify(topo(pg)) !== JSON.stringify(P.topo))
    return {recusa: 'mudou'};
  // 'grupos': com tudo num grupo único, mover o grupo não muda as caixas de dentro, só a dele
  try { if (!P.saem.concat(P.ficam, P.grupos).every(igual)) return {recusa: 'mudou'}; } catch (e) { return {recusa: 'mudou'}; }
  let camada = null, presa = false;
  pg.Layers.forEach(l => {
    if (camada || !l.Visible) return;
    if (l.Locked) { if (l.Shapes.ids.length) presa = true; } else camada = l;
  });
  if (!camada || presa) return {recusa: 'camada'};
  let mudou = false;
  try {
    pg.Activate();
    mudou = true;
    P.saem.forEach(o => new Shape(o.id).Delete());
    const novos = P.chapas.map(r => {
      const s = camada.CreateRectangle(r.x, r.y, r.w, r.h);
      s.Fill.ApplyUniformFill(new Color(r.fundo));
      s.Outline.SetProperties(Math.max(s.Outline.Width || 0, P.largura), new Color(r.contorno));
      s.Name = r.nome;
      return s;
    });
    novos.slice().reverse().forEach(s => s.OrderToBack());
    const ids = novos.map(s => s.id), saiu = new Set(P.saem.map(o => o.id));
    const depois = topo(pg), antes = P.topo.filter(i => !saiu.has(i));
    if (JSON.stringify(depois.filter(i => !ids.includes(i))) !== JSON.stringify(antes)) throw new Error('outros objetos mudaram');
    const visiveis = []; pg.Layers.forEach(l => { if (l.Visible) l.Shapes.ids.forEach(i => visiveis.push(i)); });
    if (JSON.stringify(visiveis.slice(0, ids.length)) !== JSON.stringify(ids)) throw new Error('a base não ficou atrás de tudo');
    if (!P.ficam.every(igual)) throw new Error('uma peça saiu do lugar');
    ActiveDocument.ClearSelection();
    return {ids: ids};
  } catch (e) { return {erro: String(e), mudou: mudou}; }
}
print(JSON.stringify(trocar()));
"""


def _com_efeito(cliente: td.ClienteMcp) -> Set[int]:
    """Ids da primeira página que têm efeito (o run_script não os mostra; a ferramenta document_info, sim)."""
    with rt.com("MCP document_info"):
        info = json.loads(cliente.ferramenta("document_info") or "{}")
    achados: Set[int] = set()
    paginas = info.get("pages") or [{}]
    pilha = [o for cam in paginas[0].get("layers") or [] for o in cam.get("objects") or []]
    while pilha:
        o = pilha.pop()
        if o.get("effects"):
            achados.add(int(o["id"]))
        pilha += o.get("children") or []
    return achados


def _itens(arv: tda.Arvore) -> List[Dict[str, Any]]:
    return tb.nivel([i for i in arv.topo if arv.visivel(i)], arv.objetos)


def _tem_base(arv: tda.Arvore, itens: Sequence[Dict[str, Any]]) -> bool:
    return any(o.get("tipo") != tda.TIPO_BITMAP and tda.material(tda.cor_contorno(o)).get("tipo") == "BASE"
               for o in arv.folhas([o["id"] for o in itens]))


def _so_caixa(o: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": int(o["id"]), "x": o["x"], "y": o["y"], "w": o["w"], "h": o["h"]}


def _tamanho(c: Sequence[float]) -> str:
    return "%.0f x %.0f mm" % (c[2] - c[0], c[1] - c[3])


def previa(cliente: td.ClienteMcp, nome: str, valores: Any, usar_3d: bool = False) -> Dict[str, Any]:
    """{'plano', 'texto' (a pergunta), 'linhas'}. Não muda o desenho: só a seleção e a página ativa.
    tb.ErroTroca com o motivo quando não há o que trocar."""
    with rt.etapa("trocar base: ler a página"):
        with rt.com("MCP ler a página"):
            r = cliente.script_json(JS_LER)
        arv = tda.Arvore(r["primeira"])
        itens = _itens(arv)
        if not itens:
            raise tb.ErroTroca("a primeira página está vazia")
    with rt.etapa("trocar base: achar a base antiga"):
        selecao = [int(i) for i in r.get("selecao") or []]
        mantidos: List[int] = []
        if selecao:
            saem_ids = tb.da_selecao(selecao, itens)
        else:
            if _tem_base(arv, itens):
                raise tb.ErroTroca(MSG_JA_TEM)
            achado = tb.detectar(itens, _com_efeito(cliente) if tb.cobrem_tudo(itens) else ())
            saem_ids, mantidos = achado["base"] + achado["sombra"], achado["mantidos"]
            if not saem_ids:
                raise tb.ErroTroca(MSG_SEM_BASE)
        saem, ficam = tb.separar(itens, saem_ids)
        if _tem_base(arv, ficam):
            raise tb.ErroTroca(MSG_JA_TEM)
        visiveis = [i for i in arv.topo if arv.visivel(i)]
        # tudo num grupo único: a camada é a do grupo
        if any(arv.camada_de[i].get("travada") for i in visiveis if i in saem_ids or len(visiveis) == 1):
            raise tb.ErroTroca("a base antiga está numa camada travada: destrave a camada e tente de novo")
        pe = tb.trofeu(itens, saem_ids)
        medida = None
        if r.get("tres"):
            try:
                medida = tb.medir_pagina_3d(_itens(tda.Arvore(r["tres"])))
            except tb.ErroTroca:
                medida = None
        medido = bool(usar_3d and medida)
        chapas = tb.chapas(pe, tb.com_medida(valores, medida) if medido else valores)
    with rt.etapa("trocar base: selecionar a prévia"):
        with rt.com("MCP selecionar"):
            cliente.script_json(tda._js(JS_SELECIONAR, ids=saem_ids))

    lista = ["- " + tb.descrever(o) + (" (sombra que cobre tudo)" if not selecao and o["id"] in achado["sombra"] else "")
             for o in saem]
    if len(lista) > MAX_LISTA:
        lista = lista[:MAX_LISTA] + ["- e mais %d" % (len(saem) - MAX_LISTA)]
    novas = ["- %s (%s), %s" % ("chapa interna, preta" if k else "chapa de trás, dourada", c["material"],
                                _tamanho(c["caixa"])) for k, c in enumerate(chapas)]
    if medido:
        origem = "tamanho medido da página '%s'" % (r["tres"]["pagina"].get("nome") or "3d")
    elif usar_3d:
        origem = "proporção da predefinição: não achei uma base medível numa página '3d'"
    elif medida:
        origem = "proporção da predefinição; há uma página '3d' com base: marque a opção para usar o tamanho dela"
    else:
        origem = "proporção da predefinição"
    linhas = (["Sai (%s, já selecionado no desenho):" % ("a sua seleção" if selecao else "achado pela posição")] + lista
              + ["Entra: base '%s' (%s):" % (nome, origem)] + novas)
    if mantidos:
        linhas.append("Fica: " + "; ".join(tb.descrever(o) for o in ficam if o["id"] in mantidos))
    plano = {"nome": nome, "documento": arv.dados.get("documento"), "pagina": arv.pagina.get("id"), "topo": arv.topo,
             "saem": [_so_caixa(o) for o in saem], "ficam": [_so_caixa(o) for o in ficam],
             "grupos": [_so_caixa(arv.obj(i)) for i in arv.topo], "chapas": chapas}
    return {"plano": plano, "linhas": linhas,
            "texto": "Confira no desenho o que está selecionado: é isso que será apagado.\n\n" + "\n".join(linhas)
                     + "\n\nUm Ctrl+Z no TraceDraw desfaz tudo. O arquivo não é salvo."}


def _params(plano: Dict[str, Any]) -> Dict[str, Any]:
    chapas = []
    for c in plano["chapas"]:
        d = tda.dados_da_base([c], plano["nome"], c["fundo"])
        chapas.append(dict(d["rets"][0], fundo=d["fundo"]))
    return dict({k: plano[k] for k in ("documento", "pagina", "topo", "saem", "ficam", "grupos")}, chapas=chapas,
                largura=ac.LARGURA_CONTORNO_MM, tolerancia=TOLERANCIA_MM)


def aplicar(cliente: td.ClienteMcp, plano: Dict[str, Any]) -> Dict[str, Any]:
    """Troca o que a prévia mostrou. {'linhas', 'arvore'}; tb.ErroTroca se recusou ou desfez."""
    with rt.etapa("trocar base: trocar"):
        with rt.com("MCP trocar a base"):
            r = cliente.script_json(tda._js(JS_TROCAR, p=_params(plano)))
        if r.get("recusa") == "camada":
            raise tb.ErroTroca("a camada de baixo está travada ou não há camada livre para a base: destrave e tente "
                               "de novo. Nada foi mudado")
        if r.get("recusa"):
            raise tb.ErroTroca(MSG_MUDOU)
        if r.get("erro"):
            if r.get("mudou"):
                with rt.com("MCP undo"):
                    cliente.ferramenta("undo")
                if tda.ler(cliente).topo != plano["topo"]:
                    raise tb.ErroTroca("a troca falhou (%s) e não consegui desfazer sozinho: use Ctrl+Z no TraceDraw"
                                       % r["erro"])
            raise tb.ErroTroca("a troca falhou (%s): o desenho ficou como estava" % r["erro"])
    with rt.etapa("trocar base: reler para a conferência"):
        arv = tda.ler(cliente)
    return {"arvore": arv, "linhas": ["Base antiga apagada: %d objeto(s)" % len(plano["saem"])]
            + tda.linhas_base(plano["nome"], plano["chapas"])}
