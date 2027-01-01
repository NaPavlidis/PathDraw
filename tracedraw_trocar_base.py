"""Botão 'Tirar base em perspectiva' no TraceDraw (nos nomes internos, "trocar base"): tira do LAYOUT a base fictícia
e põe a da predefinição escolhida. `verificar` só diz se há o que tirar (aviso da tela e exportar).

Dois passos, sempre nesta ordem:
    previa(cliente, ...)      só LÊ e SELECIONA no desenho o que sairia; devolve o plano e o texto da confirmação
    aplicar(cliente, plano)   confere que o desenho é o MESMO da prévia e, num único run_script (= um Ctrl+Z),
                              apaga a base antiga e cria a nova atrás de tudo; falhou no meio = `undo`
A regra que acha a base e as medidas da nova são puras (`catalogo/trocar_base.py`): proporção automática (padrão) ou
a predefinição (`catalogo.base.calcular`), retangular ou redonda, centrada no pé. A plaquinha que estava sobre a base
antiga anda junto. As CORES das chapas são automáticas (tracedraw_cores_base.py) ou as escolhidas na prévia.
Nada aqui salva o arquivo (isso é do `tracedraw_pronto.py`). O CorelDRAW não tem este botão (motor.MotorCorel.INDISPONIVEL).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import motor_tracedraw as td
import registro_tempo as rt
import tracedraw_acabamento as tda
import tracedraw_cores_base as tcb
from catalogo import trocar_base as tb
from nesting import acabamento as ac

TOLERANCIA_MM = 0.05
MAX_LISTA = 12
MAX_CURVAS = 40                 # da base antiga, para reconhecer a forma
MSG_SEM_BASE = ("Não achei uma base separada para trocar na primeira página (a base pode fazer parte do desenho). "
                "Nada foi mudado. Se ela existir, selecione só a base no desenho e clique de novo.")
MSG_JA_TEM = ("A primeira página já tem base de material (contorno de cor de base). Nada foi mudado. Para trocá-la, "
              "selecione essa base no desenho e clique de novo.")
MSG_MUDOU = "O desenho mudou depois da prévia. Nada foi trocado: clique em Tirar base em perspectiva de novo."
ENCONTRADA, REAL, NENHUMA = "encontrada", "real", "nenhuma"      # o que `verificar` devolve em 'estado'

JS_VERIFICAR = tda.JS_ARVORE + r"""
const i = ActivePage.Index;
print(JSON.stringify({primeira: __arvore(ActiveDocument.Pages.Item(1)), ativa: i, aberta: i > 1 ? __arvore(ActivePage) : null}));
"""

# Volta a página ativa e a seleção de antes da prévia (só se ainda for o mesmo documento).
JS_RESTAURAR = r"""
const P = %(p)s;
if (ActiveDocument.Name === P.documento) {
  ActiveDocument.Pages.Item(P.pagina).Activate();
  const ids = P.selecao.filter(i => { try { return !!new Shape(i).Type; } catch (e) { return false; } });
  if (ids.length) new ShapeRange(ids).CreateSelection(); else ActiveDocument.ClearSelection();
}
print(JSON.stringify({ok: true}));
"""

JS_LER =tda.JS_ARVORE + r"""
const D = ActiveDocument; let tres = null;
const sel = D.Selection.ids;
D.Pages.forEach(p => { if (!tres && p.Index > 1 && /(^|[^a-z0-9])3d([^a-z0-9]|$)/i.test(p.Name)) tres = __arvore(p); });
print(JSON.stringify({primeira: __arvore(D.Pages.Item(1)), tres: tres, selecao: sel, ativa: ActivePage.Index}));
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
  try { if (!P.saem.concat(P.ficam, P.movem, P.grupos).every(igual)) return {recusa: 'mudou'}; } catch (e) { return {recusa: 'mudou'}; }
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
      const s = r.redonda ? camada.CreateEllipse(r.x, r.y, r.w, r.h) : camada.CreateRectangle(r.x, r.y, r.w, r.h);
      s.Fill.ApplyUniformFill(new Color(r.fundo));
      s.Outline.SetProperties(Math.max(s.Outline.Width || 0, P.largura), new Color(r.contorno));
      s.Name = r.nome;
      return s;
    });
    novos.slice().reverse().forEach(s => s.OrderToBack());
    P.movem.forEach(o => new Shape(o.id).Move(P.dx, P.dy));
    const ids = novos.map(s => s.id), saiu = new Set(P.saem.map(o => o.id));
    const depois = topo(pg), antes = P.topo.filter(i => !saiu.has(i));
    if (JSON.stringify(depois.filter(i => !ids.includes(i))) !== JSON.stringify(antes)) throw new Error('outros objetos mudaram');
    const visiveis = []; pg.Layers.forEach(l => { if (l.Visible) l.Shapes.ids.forEach(i => visiveis.push(i)); });
    if (JSON.stringify(visiveis.slice(0, ids.length)) !== JSON.stringify(ids)) throw new Error('a base não ficou atrás de tudo');
    if (!P.ficam.every(igual)) throw new Error('uma peça saiu do lugar');
    if (!P.movem.every(o => igual({id: o.id, x: o.x + P.dx, y: o.y + P.dy, w: o.w, h: o.h})))
      throw new Error('a plaquinha não ficou no lugar');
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


def _caminhos(cliente: td.ClienteMcp, ids: Sequence[int]) -> Dict[int, List[List[Tuple[float, float]]]]:
    if not ids:
        return {}
    import tracedraw_adesivo as tad
    return {i: [p for p, _ in td.subcaminhos_svg(d, 0.05) if len(p) > 2]
            for i, d in tad.ler_caminhos(cliente, ids).items()}


def _medir_pe(cliente: td.ClienteMcp, arv: tda.Arvore, itens: Sequence[Dict[str, Any]],
              fora: Sequence[int]) -> Optional[Tuple[float, float, float]]:
    """tb.medir_pe das peças que encostam na base; None se alguma não puder ser lida (símbolo, grupo transformado)."""
    folhas: List[int] = []
    for o in tb.pecas_do_pe(itens, fora):
        if o.get("tipo") == tda.TIPO_GRUPO:
            dentro = arv.folhas([o["id"]])
            c = tb.bases.caixa_envolvente([tb.caixa(f) for f in dentro])
            if c is None or max(abs(a - b) for a, b in zip(c, tb.caixa(o))) > tb.TOLERANCIA_GRUPO_MM:
                return None
            folhas += [int(f["id"]) for f in dentro if tb.e_peca(f)]
        else:
            folhas.append(int(o["id"]))
    lidos = _caminhos(cliente, folhas)
    if not folhas or any(not lidos.get(i) for i in folhas):
        return None
    return tb.medir_pe([a for i in folhas for a in lidos[i]])


def _forma(cliente: td.ClienteMcp, arv: tda.Arvore, ids: Sequence[int]) -> str:
    folhas = arv.folhas(ids)
    return tb.detectar_forma(folhas, _caminhos(cliente, [int(o["id"]) for o in folhas if o.get("tipo") == "Curve"
                                                         or o.get("quadro")][:MAX_CURVAS]))


def verificar(cliente: td.ClienteMcp) -> Dict[str, Any]:
    """{'estado': ENCONTRADA | REAL | NENHUMA, 'pagina_ativa'} da primeira página, pela mesma regra da prévia e sem
    olhar a seleção. Com outra página aberta que já tem base de verdade (a 'PathDraw SVG'): REAL. Só lê: não muda a seleção nem a página, e não lê curva nenhuma."""
    with rt.etapa("base em perspectiva: verificar"):
        with rt.com("MCP ler a página"):
            r = cliente.script_json(JS_VERIFICAR)
        arv = tda.Arvore(r["primeira"])
        varios: List[Dict[str, Any]] = []
        try:
            itens = _itens(arv)
            if _tem_base(arv, itens) or (r.get("aberta") and tda.tem_base(tda.Arvore(r["aberta"]))):
                estado = REAL
            else:
                efeito = _com_efeito(cliente) if tb.cobrem_tudo(itens) else ()
                achado = tb.detectar(itens, efeito)
                estado = ENCONTRADA if achado["base"] else NENHUMA
                if not achado["base"]:
                    varios = tb.trofeus(itens, efeito, arv.objetos)
        except tb.ErroTroca:                # tudo num grupo transformado: não dá para ler as posições
            estado = NENHUMA
        rt.nota("base em perspectiva: %s%s" % (estado, " (%d troféus)" % len(varios) if varios else ""))
    saida = {"estado": estado, "pagina_ativa": int(r.get("ativa") or 1)}
    if varios:
        saida["trofeus"] = [{"n": n, "caixa": t["caixa"], "tem_base": bool(t["base"])} for n, t in enumerate(varios, 1)]
    return saida


def _achou(achado: Dict[str, Any]) -> bool:
    """Há o que fazer: base (ou troféus lado a lado, cada um com a sua)."""
    varios = achado.get("trofeus")
    return achado["estado"] != NENHUMA or bool(varios) and all(t["tem_base"] for t in varios)


def desfazer_passos(cliente: td.ClienteMcp, passos: int) -> None:
    for _ in range(passos):
        cliente.ferramenta("undo")


def achar_abrindo_grupos(cliente: td.ClienteMcp, achado: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """Quando `verificar` não acha: desenho em grupos movidos/esticados (as caixas de dentro vêm sem a transformação) ou
    base agrupada com o corpo. Abre os grupos da 1ª página, um nível por vez, e procura de novo. Achou: (achado novo,
    passos de Ctrl+Z que ficaram). Não achou ou não deu para abrir: desfaz tudo e devolve (o achado de antes, 0)."""
    if _achou(achado):
        return achado, 0
    passos = 0
    with rt.etapa("base em perspectiva: abrir grupos"):
        try:
            cliente.script_json("ActiveDocument.Pages.Item(1).Activate(); print('{}');")
            for _ in range(6):
                arv = tda.ler(cliente)
                grupos = [int(i) for i in arv.topo if arv.visivel(i) and arv.obj(i).get("tipo") == tda.TIPO_GRUPO]
                if not grupos:
                    break
                cliente.script_json(tda.JS_DESAGRUPAR % {"ids": grupos})
                passos += 1
            if passos:
                novo = verificar(cliente)
                if _achou(novo):
                    return novo, passos
        except Exception as e:                  # na dúvida fica como estava
            rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        desfazer_passos(cliente, passos)
    return achado, 0


def restaurar(cliente: td.ClienteMcp, voltar: Dict[str, Any]) -> Dict[str, Any]:
    """A página ativa e a seleção de antes da prévia (`plano['voltar']`). Não muda o desenho."""
    with rt.com("MCP selecionar"):
        return cliente.script_json(tda._js(JS_RESTAURAR, p=voltar))


def restaurar_depois_de_falhar(cliente: td.ClienteMcp, voltar: Dict[str, Any]) -> None:
    """`restaurar` sem levantar erro: só se perde a seleção, não vale trocar a mensagem da falha por outra."""
    try:
        restaurar(cliente, voltar)
    except Exception as e:
        rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))


def previa(cliente: td.ClienteMcp, nome: str = "", valores: Any = None, usar_3d: bool = True,
           forma: str = tb.AUTO, cores: Optional[Dict[str, Any]] = None, usar_selecao: bool = True) -> Dict[str, Any]:
    """{'plano', 'texto' (a pergunta), 'linhas', 'forma', 'documento', 'cores'}. Não muda o desenho: só a seleção e a página
    ativa. `nome` vazio = proporção automática; senão a predefinição (`nome`, `valores`). `forma`: 'auto' (a da base
    antiga), 'reta' ou 'redonda'. `cores`: {'interna', 'externa'} = '#rrggbb' à mão ou '' (automática).
    `usar_selecao`: a seleção do usuário é a base (o botão); False = procura sempre (exportar).
    tb.ErroTroca com o motivo quando não há o que trocar."""
    with rt.etapa("trocar base: ler a página"):
        with rt.com("MCP ler a página"):
            r = cliente.script_json(JS_LER)
        arv = tda.Arvore(r["primeira"])
        itens = _itens(arv)
        if not itens:
            raise tb.ErroTroca("a primeira página está vazia")
    with rt.etapa("trocar base: achar a base antiga"):
        selecionados = [int(i) for i in r.get("selecao") or []]
        selecao = selecionados if usar_selecao else []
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
        # o que sai é apagado: um adesivo agrupado com a base (ou selecionado junto) nunca vai embora com ela
        presos = [o for o in arv.folhas(saem_ids) if tda.tem_bitmap(arv, o)]
        if presos:
            raise tb.ErroTroca("há um adesivo junto com a base que ia ser apagada (%s): desagrupe ou tire-o da "
                               "seleção e tente de novo" % "; ".join(tb.descrever(o) for o in presos[:3]))
        if _tem_base(arv, ficam):
            raise tb.ErroTroca(MSG_JA_TEM)
        visiveis = [i for i in arv.topo if arv.visivel(i)]
        # tudo num grupo único: a camada é a do grupo
        if any(arv.camada_de[i].get("travada") for i in visiveis if i in saem_ids or len(visiveis) == 1):
            raise tb.ErroTroca("a base antiga está numa camada travada: destrave a camada e tente de novo")
        corpo = tb.trofeu(itens, saem_ids)
        cobrem = set(tb.cobrem_tudo(itens))
        desenhadas = [o for o in saem if o["id"] not in cobrem] or saem
        antiga = tb.bases.caixa_envolvente([tb.caixa(o) for o in desenhadas])
        achada = _forma(cliente, arv, [o["id"] for o in desenhadas])
        usada = forma if forma in (tb.RETA, tb.REDONDA) else achada
        pe = _medir_pe(cliente, arv, itens, saem_ids)
        centro = (pe[0] + pe[1]) / 2.0 if pe else (antiga[0] + antiga[2]) / 2.0
        pe_y = pe[2] if pe else corpo[3]
        medida = None
        if r.get("tres"):
            try:
                medida = tb.medir_pagina_3d(_itens(tda.Arvore(r["tres"])))
            except tb.ErroTroca:
                medida = None
        medido = bool(usar_3d and medida)
        if nome:
            meia = (corpo[2] - corpo[0]) / 2.0
            chapas = tb.bases.calcular((centro - meia, corpo[1], centro + meia, pe_y),
                                       tb.com_medida(valores, medida) if medido else valores)
            if usada == tb.REDONDA:
                chapas = tb.arredondar(chapas, pe_y)
        else:
            chapas = tb.chapas_automaticas(centro, pe_y, pe[1] - pe[0] if pe else 0.0, antiga[2] - antiga[0], usada,
                                           medida["exata"] if medido else None, medida["pe"] if medido else 0.0)
        placa = tb.sobre_a_base(itens, saem_ids, antiga, pe_y)
        dx, dy = tb.acompanhar(placa, antiga, pe_y, chapas)
        movem = {o["id"] for o in placa}
    with rt.etapa("trocar base: cores da base"):
        pintura = tcb.escolher(cliente, arv, [int(o["id"]) for o in ficam if o["id"] not in movem], len(chapas), cores)
        chapas = [dict(c, fundo=p["cor"]["v"]) for c, p in zip(chapas, pintura["chapas"])]
    with rt.etapa("trocar base: selecionar a prévia"):
        with rt.com("MCP selecionar"):
            cliente.script_json(tda._js(JS_SELECIONAR, ids=saem_ids))

    lista = ["- " + tb.descrever(o) + (" (sombra que cobre tudo)" if not selecao and o["id"] in achado["sombra"] else "")
             for o in saem]
    if len(lista) > MAX_LISTA:
        lista = lista[:MAX_LISTA] + ["- e mais %d" % (len(saem) - MAX_LISTA)]
    padrao = "proporção da predefinição" if nome else "proporção automática"
    nome = nome or tb.NOME_AUTOMATICA
    novas = ["- %s (%s), %s" % (p["nome"], c["material"], _tamanho(c["caixa"])) for c, p in zip(chapas, pintura["chapas"])]
    if medido:
        origem = "tamanho medido da página '%s'" % (r["tres"]["pagina"].get("nome") or "3d")
    elif usar_3d:
        origem = padrao
    elif medida:
        origem = padrao + "; há uma página '3d' com base: marque a opção para usar o tamanho dela"
    else:
        origem = padrao
    linhas = (["Sai (%s, já selecionado no desenho):" % ("a sua seleção" if selecao else "achado pela posição")] + lista
              + ["Forma: %s (%s)" % (tb.NOMES_FORMA[usada], "a da base antiga" if usada == achada else
                                     "escolhida por você; a antiga parece %s" % tb.NOMES_FORMA[achada])]
              + ["Entra: base '%s' (%s):" % (nome, origem)] + novas + pintura["linhas"])
    if pe:
        linhas.append("Centro: o pé do troféu, que tem %.0f mm de largura" % (pe[1] - pe[0]))
    else:
        linhas.append("ATENÇÃO: não consegui medir o pé do troféu; usei o centro da base antiga. Confira a posição")
    if placa:
        linhas.append("Vai junto para a frente da base nova: " + "; ".join(tb.descrever(o) for o in placa))
    resto = [o for o in ficam if o["id"] in mantidos and o["id"] not in movem]
    if resto:
        linhas.append("Fica: " + "; ".join(tb.descrever(o) for o in resto))
    plano = {"nome": nome, "documento": arv.dados.get("documento"), "pagina": arv.pagina.get("id"), "topo": arv.topo,
             "saem": [_so_caixa(o) for o in saem], "ficam": [_so_caixa(o) for o in ficam if o["id"] not in movem],
             "movem": [_so_caixa(o) for o in placa], "dx": dx, "dy": dy,
             "grupos": [_so_caixa(arv.obj(i)) for i in arv.topo], "chapas": chapas,
             "altura": tb.altura_sem_base(itens, saem_ids, movem), "linhas_cores": pintura["linhas"],
             "voltar": {"documento": arv.dados.get("documento"), "pagina": int(r.get("ativa") or 1),
                        "selecao": selecionados}}
    return {"plano": plano, "linhas": linhas, "forma": usada, "documento": arv.dados.get("documento"),
            "cores": [{"chapa": p["chapa"], "nome": p["nome"], "hex": p["cor"]["hex"], "manual": p["manual"]}
                      for p in pintura["chapas"]],
            "texto": "Confira no desenho o que está selecionado: é isso que será apagado.\n\n" + "\n".join(linhas)}


def _pe_criado(cliente: td.ClienteMcp, arv: tda.Arvore,
               partes: Sequence[Sequence[Dict[str, Any]]]) -> Tuple[float, float, float]:
    """(esquerda, direita, y) do pé de um desenho sem base: o contorno de baixo de cada parte do corpo que chega ao
    chão, juntos; peça sem contorno legível (bitmap, grupo transformado) vale pela caixa."""
    todas = [o for p in partes for o in p]
    tudo = tb.bases.caixa_envolvente([tb.caixa(o) for o in todas])
    chao = tudo[3] + max(tb.FAIXA_PE_MM, tb.MESMO_CHAO * (tudo[1] - tudo[3]))
    no_chao: List[List[Dict[str, Any]]] = []
    for parte in partes:
        baixo = min(tb.caixa(o)[3] for o in parte)
        if baixo > chao:
            continue
        no_pe: List[Dict[str, Any]] = []
        for o in (o for o in parte if tb.caixa(o)[3] <= baixo + tb.FAIXA_PE_MM):
            dentro = arv.folhas([o["id"]]) if o.get("tipo") == tda.TIPO_GRUPO and not o.get("quadro") else []
            c = tb.bases.caixa_envolvente([tb.caixa(f) for f in dentro])
            certo = c is not None and max(abs(a - b) for a, b in zip(c, tb.caixa(o))) <= tb.TOLERANCIA_GRUPO_MM
            no_pe += dentro if certo else [o]
        no_chao.append(no_pe)
    lidos = _caminhos(cliente, [int(o["id"]) for p in no_chao for o in p
                                if o.get("tipo") not in (tda.TIPO_BITMAP, tda.TIPO_GRUPO)])
    pes = []
    for no_pe in no_chao:
        aneis: List[Any] = []
        for o in no_pe:
            e, t, d, b = tb.caixa(o)
            aneis += lidos.get(int(o["id"])) or [[(e, b), (d, b), (d, t), (e, t)]]
        pes.append(tb.medir_pe(aneis))
    pes = [p for p in pes if p]
    if not pes:
        raise tb.ErroTroca("não consegui medir o pé do troféu")
    return min(p[0] for p in pes), max(p[1] for p in pes), min(p[2] for p in pes)


def previa_criar(cliente: td.ClienteMcp, forma: str = tb.AUTO,
                 cores: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """O plano de CRIAR a base na primeira página de um desenho que não tem (nada sai do desenho; quem aplica é o
    `aplicar`). {'plano', 'cores', 'duvida' (pode já haver uma base na imagem), 'passos' (Ctrl+Z dos grupos abertos,
    para quem desistir)}. Falhou: os grupos voltam."""
    passos = 0
    with rt.etapa("criar base: ler a página"):
        cliente.script_json("ActiveDocument.Pages.Item(1).Activate(); print('{}');")
    try:
        while True:
            arv = tda.ler(cliente)
            try:
                itens = _itens(arv)
                break
            except tb.ErroTroca:            # tudo num grupo transformado: abre um nível e lê de novo
                grupos = [int(i) for i in arv.topo if arv.visivel(i) and arv.obj(i).get("tipo") == tda.TIPO_GRUPO]
                if not grupos or passos >= 6:
                    raise
                cliente.script_json(tda.JS_DESAGRUPAR % {"ids": grupos})
                passos += 1
        if not itens:
            raise tb.ErroTroca("a primeira página está vazia")
        with rt.etapa("criar base: medir o pé"):
            efeito = _com_efeito(cliente)
            sombras = {i for i in tb.cobrem_tudo(itens) if i in efeito} | set(tb.sobras_com_efeito(itens, efeito))
            partes = tb.corpo_para_criar(itens, sombras)
            caixa_corpo = tb.bases.caixa_envolvente([tb.caixa(o) for p in partes for o in p])
            usada = tb.REDONDA if forma == tb.REDONDA else tb.RETA
            pe = _pe_criado(cliente, arv, partes)
            chapas = tb.chapas_criadas(caixa_corpo, pe, usada)
            try:
                altura = tb.altura_sem_base(itens, sombras, ())
            except tb.ErroTroca:            # só imagem
                altura = caixa_corpo[1] - caixa_corpo[3]
        with rt.etapa("criar base: cores da base"):
            ids = [int(o["id"]) for o in itens if int(o["id"]) not in sombras]
            pintura = tcb.escolher(cliente, arv, ids, len(chapas), cores)
            chapas = [dict(c, fundo=p["cor"]["v"]) for c, p in zip(chapas, pintura["chapas"])]
    except Exception:
        desfazer_passos(cliente, passos)
        raise
    nome = tb.NOME_AUTOMATICA
    plano = {"nome": nome, "documento": arv.dados.get("documento"), "pagina": arv.pagina.get("id"), "topo": arv.topo,
             "saem": [], "ficam": [_so_caixa(o) for o in itens], "movem": [], "dx": 0.0, "dy": 0.0,
             "grupos": [_so_caixa(arv.obj(i)) for i in arv.topo], "chapas": chapas, "altura": altura,
             "linhas_cores": pintura["linhas"],
             "voltar": {"documento": arv.dados.get("documento"), "pagina": 1, "selecao": []}}
    duvida = bool(passos or sombras) or tb.pode_ja_ter_base(itens, arv.folhas(ids))
    return {"plano": plano, "passos": passos, "duvida": duvida,
            "cores": [{"chapa": p["chapa"], "nome": p["nome"], "hex": p["cor"]["hex"], "manual": p["manual"]}
                      for p in pintura["chapas"]]}


def _params(plano: Dict[str, Any]) -> Dict[str, Any]:
    chapas = []
    for c in plano["chapas"]:
        d = tda.dados_da_base([c], plano["nome"], c["fundo"])
        chapas.append(dict(d["rets"][0], fundo=d["fundo"], redonda=c.get("forma") == tb.REDONDA))
    return dict({k: plano[k] for k in ("documento", "pagina", "topo", "saem", "ficam", "movem", "dx", "dy", "grupos")},
                chapas=chapas,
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
    return {"arvore": arv, "linhas": ["Base antiga apagada: %d objeto(s)" % len(plano["saem"]) if plano["saem"]
                                      else "Base criada: o desenho não tinha base"]
            + tda.linhas_base(plano["nome"], plano["chapas"]) + plano["linhas_cores"]}
